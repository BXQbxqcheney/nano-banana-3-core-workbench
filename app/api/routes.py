"""HTTP routes for the local workbench (M1 skeleton).

Implemented now: health, auth handshake/logout, config/settings, key pool,
task query/cancel/SSE, safe file download. Feature endpoints are stubs that
return a structured ``not_implemented`` error until their milestone lands.
"""

from __future__ import annotations

import asyncio
import base64
import html
import io
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageChops

from fastapi import APIRouter, Body, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .. import APP_NAME, __version__
from ..auth import COOKIE_CSRF, COOKIE_SESSION, COOKIE_STARTUP
from ..config import masked_config, merge_settings, save_config, validate_config
from ..provider import ProviderClient
from ..ratelimit import RequestGate
from ..tasks import TaskLimitError

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
TASK_DIR = DATA_DIR / "tasks"
PDF_DIR = DATA_DIR / "pdf"
TASK_ID_RE = re.compile(r"^[a-f0-9]{12}$")


def _task_output_dir(task_id: str) -> Path:
    if not TASK_ID_RE.fullmatch(task_id):
        raise ValueError("invalid task id")
    root = TASK_DIR.resolve()
    target = (TASK_DIR / task_id / "outputs").resolve()
    if root not in target.parents and target.parent != root:
        raise ValueError("task output path escapes root")
    return target


def _spawn(state: Any, coro: Any) -> Any:
    task = asyncio.create_task(coro)
    state.background.add(task)
    task.add_done_callback(state.background.discard)
    return task


def _error(status_code: int, code: str, message: str, detail: Any = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "detail": detail}},
    )


def _state(request: Request) -> Any:
    return request.app.state


def _set_auth_cookies(response: Response, session: str, csrf: str, ttl: int) -> None:
    response.set_cookie(
        COOKIE_SESSION,
        session,
        max_age=ttl,
        httponly=True,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        COOKIE_CSRF,
        csrf,
        max_age=ttl,
        httponly=False,
        samesite="strict",
        path="/",
    )
    response.delete_cookie(COOKIE_STARTUP, path="/")


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(COOKIE_SESSION, path="/")
    response.delete_cookie(COOKIE_CSRF, path="/")
    response.delete_cookie(COOKIE_STARTUP, path="/")


@router.get("/api/health")
async def health(request: Request) -> dict[str, Any]:
    state = _state(request)
    pools = state.key_pools.snapshot()
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": __version__,
        "provider_ready": any(snapshot for snapshot in pools.values()),
        "providers": list(pools.keys()),
        "models_ready": state.models.ready(),
        "gpu": {"available": None, "name": None, "tier": state.config.local.tier},
        "rate_limit": state.gate.snapshot(),
        "tasks": state.tasks.stats(),
        "time": time.time(),
    }


@router.post("/api/v1/auth/start")
async def auth_start(request: Request) -> JSONResponse:
    state = _state(request)
    startup = request.cookies.get(COOKIE_STARTUP, "")
    if not state.auth.consume_startup(startup):
        return _error(401, "reopen_page", "启动令牌缺失、过期或已使用，请重新打开页面")
    session_token, csrf_token = state.auth.create_session()
    response = JSONResponse({"ok": True, "csrf_token": csrf_token})
    _set_auth_cookies(response, session_token, csrf_token, state.config.server.session_ttl)
    return response


@router.post("/api/v1/auth/logout")
async def auth_logout(request: Request) -> JSONResponse:
    state = _state(request)
    token = request.cookies.get(COOKIE_SESSION, "")
    state.auth.revoke_session(token)
    response = JSONResponse({"ok": True})
    _clear_auth_cookies(response)
    return response


@router.get("/api/v1/config")
async def get_config(request: Request) -> dict[str, Any]:
    state = _state(request)
    return masked_config(state.config)


@router.post("/api/v1/settings")
async def update_settings(request: Request, payload: dict[str, Any] = Body(...)) -> JSONResponse:
    state = _state(request)
    try:
        updated = merge_settings(state.config, payload)
    except Exception as exc:  # noqa: BLE001 - return a readable validation error
        return _error(422, "invalid_request", f"设置解析失败：{type(exc).__name__}: {exc}")
    errors = validate_config(updated)
    if errors:
        return _error(422, "invalid_request", "；".join(errors), {"errors": errors})
    try:
        save_config(updated)
    except Exception as exc:  # noqa: BLE001
        return _error(500, "internal_error", f"保存配置失败：{type(exc).__name__}: {exc}")
    state.config = updated
    state.key_pools.rebuild(updated.providers)
    state.gate = RequestGate(
        max_concurrency=updated.rate_limit.max_concurrency,
        batch_size=updated.rate_limit.batch_size,
        cooldown_seconds=updated.rate_limit.cooldown_seconds,
    )
    pool = state.key_pools.get(updated.providers[0].name) if updated.providers else None
    state.provider = (
        ProviderClient(updated.providers[0], pool, state.gate)
        if updated.providers and pool is not None
        else None
    )
    return JSONResponse({"ok": True, "config": masked_config(updated)})


@router.get("/api/v1/keys")
async def get_keys(request: Request) -> dict[str, Any]:
    state = _state(request)
    return {"providers": state.key_pools.snapshot()}


@router.post("/api/v1/keys/reset")
async def reset_keys(request: Request, payload: dict[str, Any] = Body(default={})) -> JSONResponse:
    if not payload.get("confirm"):
        return _error(400, "invalid_request", "需要 confirm=true 才能重置 Key 冷却")
    state = _state(request)
    count = state.key_pools.reset_all()
    return JSONResponse({"ok": True, "reset": count})


@router.get("/api/v1/history")
async def history_list(request: Request) -> dict[str, Any]:
    state = _state(request)
    return {"sessions": state.history.list_sessions()}


@router.post("/api/v1/history")
async def history_create(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    title = str(payload.get("title") or "新对话")
    session_id = state.history.create_session(title)
    return JSONResponse({"id": session_id})


@router.get("/api/v1/history/{session_id}")
async def history_get(request: Request, session_id: str) -> JSONResponse:
    state = _state(request)
    session = state.history.get_session(session_id)
    if session is None:
        return _error(404, "not_found", "历史会话不存在")
    return JSONResponse(session)


@router.post("/api/v1/history/{session_id}/messages")
async def history_add_message(request: Request, session_id: str) -> JSONResponse:
    state = _state(request)
    if state.history.get_session(session_id) is None:
        return _error(404, "not_found", "历史会话不存在")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    role = str(payload.get("role") or "")
    text = str(payload.get("text") or "")
    attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    outputs = payload.get("outputs") if isinstance(payload.get("outputs"), list) else []
    try:
        result = state.history.add_message(session_id, role, text, attachments, outputs)
    except ValueError as exc:
        return _error(422, "invalid_request", str(exc))
    return JSONResponse(result)


@router.delete("/api/v1/history/{session_id}")
async def history_delete(request: Request, session_id: str) -> JSONResponse:
    state = _state(request)
    if not state.history.delete_session(session_id):
        return _error(404, "not_found", "历史会话不存在")
    return JSONResponse({"ok": True})


@router.post("/api/v1/history/{session_id}/undo")
async def history_undo(request: Request, session_id: str) -> JSONResponse:
    state = _state(request)
    if state.history.get_session(session_id) is None:
        return _error(404, "not_found", "历史会话不存在")
    return JSONResponse(state.history.undo_last_turn(session_id))


@router.patch("/api/v1/history/{session_id}")
async def history_rename(request: Request, session_id: str) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    if not state.history.rename_session(session_id, str(payload.get("title") or "")):
        return _error(404, "not_found", "历史会话不存在或标题为空")
    return JSONResponse({"ok": True})


@router.get("/api/v1/models")
async def list_models(request: Request) -> dict[str, Any]:
    state = _state(request)
    return {"models": state.models.list_models()}


@router.post("/api/v1/models/{model_id}/download")
async def download_model(request: Request, model_id: str) -> JSONResponse:
    state = _state(request)
    model = state.models.get(model_id)
    if model is None:
        return _error(404, "model_not_found", f"模型 {model_id} 不在 manifest 中")
    if model.get("source_pending"):
        return _error(409, "model_source_missing", model.get("notes") or "下载源待 M0 核对")
    return _error(501, "not_implemented", "模型下载器将在 M2b 接入；当前可先手动放置权重")


@router.get("/api/v1/provider/caps")
async def provider_caps(request: Request) -> dict[str, Any]:
    state = _state(request)
    return {
        "providers": [
            {
                "name": provider.name,
                "model": provider.model,
                "capabilities": provider.capabilities,
                "verified": bool(provider.capabilities.get("verified")),
            }
            for provider in state.config.providers
        ],
        "probed_at": None,
    }


@router.post("/api/v1/provider/probe")
async def provider_probe(request: Request) -> JSONResponse:
    return _error(501, "not_implemented", "Provider 探针将在 M0 真实 Key 可用后开放")


@router.get("/api/v1/tasks/{task_id}")
async def get_task(request: Request, task_id: str) -> JSONResponse:
    state = _state(request)
    task = state.tasks.get(task_id)
    if task is None:
        return _error(404, "not_found", "任务不存在")
    return JSONResponse(task.public_view())


@router.get("/api/v1/tasks/{task_id}/events")
async def task_events(request: Request, task_id: str) -> StreamingResponse:
    state = _state(request)
    task = state.tasks.get(task_id)
    if task is None:
        return _error(404, "not_found", "任务不存在")
    last_event_id = request.headers.get("Last-Event-ID") or request.query_params.get("last_event_id") or "0"
    try:
        last_seq = int(last_event_id)
    except ValueError:
        last_seq = 0

    async def stream() -> Any:
        queue = state.tasks.subscribe(task, last_seq)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    if task.terminal:
                        break
                    continue
                payload = json.dumps(event.data, ensure_ascii=False)
                yield f"event: {event.event}\nid: {event.seq}\ndata: {payload}\n\n"
                if event.event in ("done", "error"):
                    break
        finally:
            state.tasks.unsubscribe(task, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/api/v1/tasks/{task_id}/cancel")
async def cancel_task(request: Request, task_id: str) -> JSONResponse:
    state = _state(request)
    task = state.tasks.get(task_id)
    if task is None:
        return _error(404, "not_found", "任务不存在")
    state.tasks.request_cancel(task)
    return JSONResponse({"ok": True, "status": task.status})


@router.get("/api/v1/files/{task_id}/{name}")
async def download_file(request: Request, task_id: str, name: str) -> Any:
    if not task_id or not task_id.replace("-", "").isalnum():
        return _error(400, "invalid_request", "task_id 非法")
    if name != Path(name).name or "/" in name or "\\" in name or ".." in name:
        return _error(400, "invalid_request", "文件名非法")
    root = (TASK_DIR / task_id / "outputs").resolve()
    if root != TASK_DIR.resolve() and TASK_DIR.resolve() not in root.parents:
        return _error(400, "invalid_request", "任务路径非法")
    target = (root / name).resolve()
    if root not in target.parents and target.parent != root:
        return _error(400, "invalid_request", "文件路径越界")
    if not target.is_file():
        return _error(404, "not_found", "文件不存在")
    return FileResponse(
        target,
        filename=name,
        content_disposition_type="inline" if name.lower().endswith(".html") else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


# ---- Feature endpoints: structured stubs until their milestone lands. ----


def _stub(feature: str) -> JSONResponse:
    return _error(501, "not_implemented", f"{feature} 将在后续里程碑实现")


@router.post("/api/v1/generate")
async def generate(request: Request) -> JSONResponse:
    state = _state(request)
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        return _error(400, "invalid_request", "prompt 不能为空")
    size = str(payload.get("size") or "1024x1024")
    references: list[bytes] = []
    for raw in (payload.get("references") or [])[:4]:
        try:
            references.append(base64.b64decode(str(raw), validate=True))
        except Exception:
            return _error(422, "invalid_image", "references 包含非法 base64")
    try:
        task = state.tasks.create("generate", prompt, {"size": size})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            state.tasks.set_stage(task, "provider", 0.1, "调用 Provider 生图")
            result = await state.provider.generate(prompt, size=size, references=references or None)
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / "generated.png"
            path.write_bytes(result.image)
            outputs = [
                {
                    "name": "generated.png",
                    "kind": "image",
                    "mime": "image/png",
                    "url": f"/api/v1/files/{task.id}/generated.png",
                }
            ]
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", "generate_failed")
            state.tasks.finish(
                task,
                "failed",
                error={"code": code, "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/edit")
async def edit(request: Request) -> JSONResponse:
    state = _state(request)
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    action = str(payload.get("action") or "edit")
    if action not in ("edit", "translate", "recolor", "restyle_text"):
        return _error(422, "invalid_request", f"未知 action：{action}")
    text_options = payload.get("text_options") if isinstance(payload.get("text_options"), dict) else {}
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        return _error(400, "invalid_request", "prompt 不能为空")
    if action == "translate":
        target = str(text_options.get("target_lang") or "zh-CN")
        prompt = f"{prompt}\nTranslate all text inside the masked region to {target}. Keep layout, font style, colors and background unchanged."
    elif action == "recolor":
        hex_color = str(text_options.get("hex") or "#1B4F9C")
        prompt = f"{prompt}\nRecolor the masked object to {hex_color}. Keep shape, lighting, shadows and background unchanged."
    elif action == "restyle_text":
        font_family = str(text_options.get("font_family") or "Arial")
        prompt = f"{prompt}\nRestyle the masked text using the font family {font_family}. Keep layout and background unchanged."
    edit_options = payload.get("options") if isinstance(payload.get("options"), dict) else {}
    if action in ("translate", "recolor", "restyle_text"):
        edit_options = dict(edit_options)
        edit_options["crop"] = True
    try:
        image_data = base64.b64decode(str(payload.get("image_base64") or ""), validate=True)
        mask_data = base64.b64decode(str(payload.get("mask_base64") or ""), validate=True)
    except Exception:
        return _error(422, "invalid_image", "image_base64/mask_base64 无法解码")
    if len(image_data) > 20 * 1024 * 1024 or len(mask_data) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片或蒙版超过 20MB")
    try:
        base_image = Image.open(io.BytesIO(image_data))
        base_image.load()
        base_image = base_image.convert("RGB")
        mask_image = Image.open(io.BytesIO(mask_data))
        mask_image.load()
        mask_image = mask_image.convert("L")
    except Exception as exc:  # noqa: BLE001
        return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")

    try:
        task = state.tasks.create("edit", prompt, {"mode": payload.get("mode", "hard"), "action": action})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            from ..pipelines.region_edit import RegionEditError, region_edit

            state.tasks.set_stage(task, "provider", 0.1, "调用 Provider 编辑")
            result = await region_edit(
                state.provider,
                base_image,
                mask_image,
                prompt,
                edit_options,
            )
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            result.edited.save(out_dir / "edited.png", "PNG")
            result.composite.save(out_dir / "composite.png", "PNG")
            result.mask_debug.save(out_dir / "mask_debug.png", "PNG")
            result.diff.save(out_dir / "diff.png", "PNG")
            state.tasks.set_stage(task, "save", 0.9, "保存合成结果")
            outputs = []
            for name, kind in (
                ("composite.png", "image"),
                ("edited.png", "image"),
                ("mask_debug.png", "image"),
                ("diff.png", "image"),
            ):
                outputs.append(
                    {
                        "name": name,
                        "kind": kind,
                        "mime": "image/png",
                        "url": f"/api/v1/files/{task.id}/{name}",
                    }
                )
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", "edit_failed")
            state.tasks.finish(
                task,
                "failed",
                error={"code": code, "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/transparent")
async def transparent(request: Request) -> JSONResponse:
    state = _state(request)
    content_type = request.headers.get("content-type", "")
    mode = "cutout"
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        mode = str(form.get("mode") or "cutout")
        if upload is None or not hasattr(upload, "read"):
            return _error(400, "invalid_request", "缺少 file 上传字段")
        data = await upload.read()
    elif content_type.startswith("application/json"):
        payload = await request.json()
        mode = str(payload.get("mode") or "cutout")
        raw = str(payload.get("image_base64") or "")
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1]
        try:
            data = base64.b64decode(raw, validate=True)
        except Exception:
            return _error(422, "invalid_image", "image_base64 无法解码")
    else:
        return _error(415, "unsupported_media_type", "请使用 multipart/form-data 或 application/json")

    if len(data) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片超过 20MB")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")

    if mode != "cutout":
        return _error(
            501,
            "not_implemented",
            "M3 先支持上传抠图；文生透明/二次抠图待 Provider 恢复后接入",
        )

    try:
        task = state.tasks.create("transparent", "", {"mode": mode})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            state.tasks.set_stage(task, "matting", 0.15, "BiRefNet 加载/推理中")
            backend = state.matting
            if backend is None:
                from ..pipelines.matting import MattingBackend

                backend = MattingBackend()
                state.matting = backend
            rgba = await asyncio.to_thread(backend.predict, image)
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / "transparent.png"
            rgba.save(path, "PNG")
            state.tasks.set_stage(task, "save", 0.9, "保存透明 PNG")
            outputs = [
                {
                    "name": "transparent.png",
                    "kind": "image",
                    "mime": "image/png",
                    "url": f"/api/v1/files/{task.id}/transparent.png",
                    "width": rgba.width,
                    "height": rgba.height,
                }
            ]
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            state.tasks.finish(
                task,
                "failed",
                error={"code": "matting_failed", "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/layers")
async def layers(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    mode = str(payload.get("mode") or "photo")
    if mode not in ("photo", "anime"):
        return _error(422, "invalid_request", "mode 必须是 photo 或 anime")
    resolution = max(512, min(1024, int(payload.get("resolution") or 768)))
    steps = max(10, min(40, int(payload.get("steps") or 20)))
    try:
        data = base64.b64decode(str(payload.get("image_base64") or ""), validate=True)
    except Exception:
        return _error(422, "invalid_image", "image_base64 无法解码")
    if len(data) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片超过 20MB")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")
    objects = [str(item).strip() for item in (payload.get("objects") or []) if str(item).strip()][:8]
    max_layers = max(1, min(8, int(payload.get("max_layers") or 6)))
    text_layers = bool(payload.get("text_layers", True))
    ai_background = bool(payload.get("ai_background", False))
    try:
        task = state.tasks.create("layers", " ".join(objects), {"mode": mode, "objects": objects, "resolution": resolution, "steps": steps})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            loop = asyncio.get_running_loop()

            def progress(stage: str, fraction: float, message: str) -> None:
                loop.call_soon_threadsafe(state.tasks.set_stage, task, stage, fraction, message)

            if mode == "anime":
                from ..pipelines.anime_layers import AnimeLayersBackend

                if state.anime_layers is None:
                    state.anime_layers = AnimeLayersBackend()
                result = await asyncio.to_thread(
                    state.anime_layers.decompose, image, resolution, steps, progress
                )
            else:
                backend = state.layer_backend
                if backend is None:
                    from ..pipelines.detection import DetectionBackend
                    from ..pipelines.layers import LayerDecomposeBackend
                    from ..pipelines.ocr import OcrBackend
                    from ..pipelines.segmentation import SegmentationBackend

                    if state.detector is None:
                        state.detector = DetectionBackend()
                    if state.sam is None:
                        state.sam = SegmentationBackend()
                    backend = LayerDecomposeBackend(state.detector, state.sam, OcrBackend())
                    state.layer_backend = backend
                result = await asyncio.to_thread(
                    backend.decompose, image, objects, max_layers, text_layers, progress
                )
            warnings: list[str] = []
            result["meta"]["background_engine"] = "local"
            if (
                mode == "photo"
                and ai_background
                and result.get("inpaint_mask") is not None
                and state.provider is not None
            ):
                try:
                    from ..pipelines.region_edit import region_edit

                    state.tasks.set_stage(task, "background", 0.8, "Provider 重建被遮挡背景")
                    prompt = (
                        "Remove every selected foreground object and all text from this crop. "
                        "Reconstruct the hidden background naturally (sky, ground, scenery, texture). "
                        "Do not add new objects or text. Keep lighting and style consistent."
                    )
                    edited = await region_edit(
                        state.provider,
                        image,
                        result["inpaint_mask"],
                        prompt,
                        {"crop": True, "crop_padding": 32, "feather_px": 8, "erode_px": 0},
                    )
                    background_image = edited.composite
                    composite = background_image.copy()
                    for layer in result["layers"]:
                        if layer["kind"] == "object":
                            composite.paste(layer["image"], (0, 0), layer["image"])
                        else:
                            x1, y1, _, _ = layer["bbox"]
                            composite.paste(layer["image"], (x1, y1), layer["image"])
                    result["background"] = background_image
                    result["composite"] = composite
                    result["meta"]["background_engine"] = "provider+local"
                except Exception as exc:  # noqa: BLE001 - optional provider enhancement
                    warnings.append(f"AI 背景补全失败，保留本地结果：{type(exc).__name__}: {exc}")
            if warnings:
                result["meta"]["warnings"] = warnings
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            result["background"].save(out_dir / "background.png", "PNG")
            result["composite"].save(out_dir / "composite.png", "PNG")
            manifest_layers: list[dict[str, Any]] = [
                {"id": "background", "name": "background", "kind": "background", "order": 0, "file": "background.png"}
            ]
            outputs: list[dict[str, Any]] = [
                {"name": "background.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/background.png"},
                {"name": "composite.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/composite.png"},
            ]
            object_index = 0
            text_index = 0
            for layer in result["layers"]:
                if layer["kind"] == "object":
                    name = f"layer_{object_index}.png"
                    object_index += 1
                else:
                    name = f"text_{text_index}.png"
                    text_index += 1
                layer["image"].save(out_dir / name, "PNG")
                manifest_layers.append(
                    {
                        "id": name[:-4],
                        "name": layer["name"],
                        "kind": layer["kind"],
                        "order": len(manifest_layers),
                        "file": name,
                        "bbox": layer.get("bbox"),
                        "text": layer.get("text"),
                        "score": layer.get("score"),
                    }
                )
                outputs.append(
                    {
                        "name": name,
                        "kind": "image",
                        "mime": "image/png",
                        "label": layer["name"],
                        "layer_kind": layer["kind"],
                        "url": f"/api/v1/files/{task.id}/{name}",
                    }
                )
            (out_dir / "layers.json").write_text(
                json.dumps({"layers": manifest_layers, "meta": result["meta"]}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            outputs.append({"name": "layers.json", "kind": "json", "mime": "application/json", "url": f"/api/v1/files/{task.id}/layers.json"})
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            state.tasks.finish(
                task,
                "failed",
                error={"code": "layers_failed", "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/svg")
async def svg(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    mode = str(payload.get("mode") or "i2svg")
    if mode not in ("i2svg", "t2svg"):
        return _error(422, "invalid_request", "mode 必须是 i2svg 或 t2svg")
    prompt = str(payload.get("prompt") or "").strip()
    if mode == "t2svg" and not prompt:
        return _error(400, "invalid_request", "t2svg 需要 prompt")
    if mode == "t2svg" and state.provider is None:
        return _error(503, "provider_unavailable", "未配置 Provider，无法 t2svg")
    image_data = b""
    if mode == "i2svg":
        try:
            image_data = base64.b64decode(str(payload.get("image_base64") or ""), validate=True)
        except Exception:
            return _error(422, "invalid_image", "image_base64 无法解码")
        try:
            image = Image.open(io.BytesIO(image_data))
            image.load()
            image = image.convert("RGB")
        except Exception as exc:  # noqa: BLE001
            return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")
    else:
        image = None
    objects = [str(item).strip() for item in (payload.get("objects") or []) if str(item).strip()][:8]
    text_layers = bool(payload.get("text_layers", True))
    use_unlimited_svg = bool(payload.get("use_unlimited_svg", False))
    try:
        task = state.tasks.create(
            "svg",
            prompt,
            {"mode": mode, "objects": objects, "engine": "unlimited-svg" if use_unlimited_svg else "embedded"},
        )
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            nonlocal image
            if mode == "t2svg":
                state.tasks.set_stage(task, "provider", 0.1, "Provider 生图")
                result = await state.provider.generate(prompt, size="1024x1024")
                image = Image.open(io.BytesIO(result.image))
                image.load()
                image = image.convert("RGB")
            backend = state.layer_backend
            if backend is None:
                from ..pipelines.layers import LayerDecomposeBackend

                backend = LayerDecomposeBackend()
                state.layer_backend = backend

            def progress(stage: str, fraction: float, message: str) -> None:
                loop.call_soon_threadsafe(state.tasks.set_stage, task, stage, fraction, message)

            loop = asyncio.get_running_loop()
            decomposed = await asyncio.to_thread(
                backend.decompose, image, objects, 6, text_layers, progress
            )
            from ..pipelines.svg_builder import build_layered_svg

            layers = [
                {"name": "background", "kind": "background", "image": decomposed["background"], "bbox": [0, 0, image.width, image.height]}
            ] + decomposed["layers"]
            object_svgs: dict[int, str] = {}
            warnings: list[str] = []
            svg_engine = "embedded"
            if use_unlimited_svg:
                state.tasks.set_stage(task, "vectorize", 0.72, "裁切对象层，运行百度 Unlimited-SVG Q4（CPU 约 1–3 分钟/对象）")
                state.layer_backend = None
                state.sam = None
                state.detector = None
                backend = None
                import gc

                import torch

                gc.collect()
                torch.cuda.empty_cache()
                try:
                    from ..pipelines.unlimited_svg import UnlimitedSVGBackend, UnlimitedSVGError

                    if state.unlimited_svg is None:
                        state.unlimited_svg = UnlimitedSVGBackend()
                    for index, layer in enumerate(layers):
                        if layer["kind"] != "object":
                            continue
                        state.tasks.set_stage(task, "vectorize", 0.78, f"Unlimited-SVG 矢量化 {layer['name']}")
                        try:
                            object_svgs[index] = await asyncio.to_thread(state.unlimited_svg.generate, layer["image"])
                        except UnlimitedSVGError as exc:
                            warnings.append(str(exc))
                            break
                    if object_svgs:
                        svg_engine = getattr(state.unlimited_svg, "engine", "unlimited-svg")
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"{type(exc).__name__}: {exc}")
            svg_text, preview = build_layered_svg(image, layers, object_svgs)
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "layered.svg").write_text(svg_text, encoding="utf-8")
            preview.save(out_dir / "preview.png", "PNG")
            (out_dir / "layers.json").write_text(
                json.dumps(
                    {
                        "layers": [
                            {key: value for key, value in layer.items() if key != "image"}
                            for layer in layers
                        ],
                        "meta": {**decomposed["meta"], "svg_engine": svg_engine, "warnings": warnings},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            outputs = [
                {"name": "layered.svg", "kind": "svg", "mime": "image/svg+xml", "url": f"/api/v1/files/{task.id}/layered.svg"},
                {"name": "preview.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/preview.png"},
                {"name": "layers.json", "kind": "json", "mime": "application/json", "url": f"/api/v1/files/{task.id}/layers.json"},
            ]
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            state.tasks.finish(
                task,
                "failed",
                error={"code": "svg_failed", "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/segment")
async def segment(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    raw_points = payload.get("points")
    raw_targets = payload.get("targets")
    if (not isinstance(raw_points, list) or not raw_points) and (
        not isinstance(raw_targets, list) or not raw_targets
    ):
        return _error(400, "invalid_request", "points 或 targets 不能为空")
    try:
        data = base64.b64decode(str(payload.get("image_base64") or ""), validate=True)
    except Exception:
        return _error(422, "invalid_image", "image_base64 无法解码")
    if len(data) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片超过 20MB")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")

    points: list[list[float]] = []
    if isinstance(raw_points, list):
        for point in raw_points[:16]:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                return _error(422, "invalid_request", "points 必须是 [[x,y], ...]")
            try:
                x, y = float(point[0]), float(point[1])
            except (TypeError, ValueError):
                return _error(422, "invalid_request", "points 坐标必须是数字")
            if not (0 <= x < image.width and 0 <= y < image.height):
                return _error(422, "invalid_request", "points 坐标超出图片范围")
            points.append([x, y])
    targets = [str(t).strip() for t in (raw_targets or []) if str(t).strip()][:8]

    try:
        task = state.tasks.create("segment", " ".join(targets), {"points": points, "targets": targets})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            backend = state.sam
            if backend is None:
                from ..pipelines.segmentation import SegmentationBackend

                backend = SegmentationBackend()
                state.sam = backend
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            outputs: list[dict[str, Any]] = []
            if targets:
                state.tasks.set_stage(task, "detect", 0.15, "GroundingDINO 检测目标")
                detector = state.detector
                if detector is None:
                    from ..pipelines.detection import DetectionBackend

                    detector = DetectionBackend()
                    state.detector = detector
                prompt = ". ".join(targets) + "."
                detections = await asyncio.to_thread(detector.detect, image, prompt)
                if not detections:
                    raise RuntimeError("没有检测到目标；请换更具体的描述")
                combined = Image.new("L", image.size, 0)
                import json as _json

                (out_dir / "detections.json").write_text(
                    _json.dumps(detections, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                for index, detection in enumerate(detections[:8]):
                    state.tasks.set_stage(task, "segment", 0.25 + 0.6 * index / max(1, len(detections[:8])), f"分割 {detection['label']}")
                    mask = await asyncio.to_thread(backend.predict_box, image, detection["box"])
                    mask.save(out_dir / f"mask_{index}.png", "PNG")
                    rgba = image.convert("RGBA")
                    rgba.putalpha(mask)
                    rgba.save(out_dir / f"cutout_{index}.png", "PNG")
                    combined = ImageChops.lighter(combined, mask)
                    outputs.append(
                        {
                            "name": f"cutout_{index}.png",
                            "kind": "image",
                            "mime": "image/png",
                            "label": detection["label"],
                            "score": detection["score"],
                            "url": f"/api/v1/files/{task.id}/cutout_{index}.png",
                        }
                    )
                combined.save(out_dir / "mask.png", "PNG")
                overlay = image.copy()
                red = Image.new("RGB", image.size, (239, 68, 68))
                overlay = Image.composite(red, overlay, combined)
                overlay.save(out_dir / "overlay.png", "PNG")
                outputs.insert(0, {"name": "mask.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/mask.png"})
                outputs.insert(1, {"name": "overlay.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/overlay.png"})
                outputs.append({"name": "detections.json", "kind": "json", "mime": "application/json", "url": f"/api/v1/files/{task.id}/detections.json"})
            else:
                state.tasks.set_stage(task, "segment", 0.2, "SAM 点选分割中")
                mask = await asyncio.to_thread(backend.predict, image, points)
                mask.save(out_dir / "mask.png", "PNG")
                overlay = image.copy()
                red = Image.new("RGB", image.size, (239, 68, 68))
                overlay = Image.composite(red, overlay, mask)
                overlay.save(out_dir / "overlay.png", "PNG")
                rgba = image.convert("RGBA")
                rgba.putalpha(mask)
                rgba.save(out_dir / "cutout.png", "PNG")
                outputs = [
                    {"name": "mask.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/mask.png"},
                    {"name": "overlay.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/overlay.png"},
                    {"name": "cutout.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/cutout.png"},
                ]
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            state.tasks.finish(
                task,
                "failed",
                error={"code": "segment_failed", "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/perceive")
async def perceive(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    tasks = [str(item) for item in (payload.get("tasks") or []) if str(item) in ("depth", "instances", "normals")]
    if not tasks:
        tasks = ["depth"]
    try:
        data = base64.b64decode(str(payload.get("image_base64") or ""), validate=True)
    except Exception:
        return _error(422, "invalid_image", "image_base64 无法解码")
    if len(data) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片超过 20MB")
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        return _error(422, "invalid_image", f"图片解码失败：{type(exc).__name__}")
    try:
        task = state.tasks.create("perceive", "", {"tasks": tasks})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            backend = state.perceive_backend
            if backend is None:
                from ..pipelines.detection import DetectionBackend
                from ..pipelines.perception import PerceptionBackend
                from ..pipelines.segmentation import SegmentationBackend

                if state.detector is None:
                    state.detector = DetectionBackend()
                if state.sam is None:
                    state.sam = SegmentationBackend()
                backend = PerceptionBackend(state.sam, state.detector)
                state.perceive_backend = backend

            def work() -> dict[str, Any]:
                result: dict[str, Any] = {}
                normalized = None
                if "depth" in tasks or "normals" in tasks:
                    color, depth16, normalized = backend.depth(image)
                    result["depth_color"] = color
                    result["depth_16"] = depth16
                if "normals" in tasks and normalized is not None:
                    result["normals"] = backend.normals(image, normalized)
                    backend.release_normals()
                if "instances" in tasks:
                    inst_image, items = backend.instances(
                        image,
                        payload.get("points") if isinstance(payload.get("points"), list) else None,
                        [str(t) for t in (payload.get("targets") or []) if str(t).strip()] or None,
                    )
                    result["instances"] = inst_image
                    result["items"] = items
                return result

            state.tasks.set_stage(task, "depth", 0.1, "深度/实例/法线计算中")
            result = await asyncio.to_thread(work)
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            outputs: list[dict[str, Any]] = []
            if "depth_color" in result:
                result["depth_color"].save(out_dir / "depth_color.png", "PNG")
                outputs.append({"name": "depth_color.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/depth_color.png"})
            if "depth_16" in result:
                result["depth_16"].save(out_dir / "depth_16bit.png", "PNG")
                outputs.append({"name": "depth_16bit.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/depth_16bit.png"})
                gray = np.array(result["depth_16"])
                if gray.dtype == np.uint16:
                    gray = (gray / 257.0).clip(0, 255).astype(np.uint8)
                else:
                    gray = gray.astype(np.uint8)
                Image.fromarray(gray, "L").save(out_dir / "depth_gray.png", "PNG")
                outputs.append({"name": "depth_gray.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/depth_gray.png"})
            image.save(out_dir / "source.png", "PNG")
            outputs.append({"name": "source.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/source.png"})
            if "normals" in result:
                result["normals"].save(out_dir / "normals.png", "PNG")
                outputs.append({"name": "normals.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/normals.png"})
            if "instances" in result:
                result["instances"].save(out_dir / "instances.png", "PNG")
                outputs.append({"name": "instances.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/instances.png"})
            meta = {"tasks": tasks, "instances": result.get("items", []), "normals": backend.normals_method}
            (out_dir / "perception.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            outputs.append({"name": "perception.json", "kind": "json", "mime": "application/json", "url": f"/api/v1/files/{task.id}/perception.json"})
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            state.tasks.finish(
                task,
                "failed",
                error={"code": "perception_failed", "message": f"{type(exc).__name__}: {exc}"},
            )

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/tryon")
async def tryon(request: Request) -> JSONResponse:
    state = _state(request)
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    mode = str(payload.get("mode") or "api")
    if mode != "api":
        return _error(501, "not_implemented", "本地 CatVTON 待 M8b 接入；当前请用 API 参考图模式")
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    try:
        person = base64.b64decode(str(payload.get("person_base64") or ""), validate=True)
        garment = base64.b64decode(str(payload.get("garment_base64") or ""), validate=True)
    except Exception:
        return _error(422, "invalid_image", "person_base64/garment_base64 无法解码")
    if len(person) > 20 * 1024 * 1024 or len(garment) > 20 * 1024 * 1024:
        return _error(413, "payload_too_large", "图片超过 20MB")
    prompt = str(payload.get("prompt") or "Put the garment from image 2 on the person in image 1. Keep the person's pose, body and background; realistic fit, fabric, lighting and shadows.").strip()
    try:
        task = state.tasks.create("tryon", prompt, {"mode": mode})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            state.tasks.set_stage(task, "provider", 0.1, "Provider 参考图试穿")
            result = await state.provider.generate(prompt, size="1024x1024", references=[person, garment])
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "tryon.png").write_bytes(result.image)
            outputs = [
                {"name": "tryon.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/tryon.png"}
            ]
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", "tryon_failed")
            state.tasks.finish(task, "failed", error={"code": code, "message": f"{type(exc).__name__}: {exc}"})

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


STORYBOARD_SYSTEM_PROMPT = (
    "你是专业分镜师。根据用户的故事梗概设计分镜脚本：保持角色、场景、画风与配色在所有镜头中一致，"
    "镜头语言有变化（远景/中景/特写），每个镜头的 prompt 用英文书写以利于生图模型理解。"
    "只输出 JSON 数组，不要输出任何其他文字。数组元素格式："
    '{"text": "镜头中文简介", "prompt": "English image prompt with consistent character, scene, style and lighting", "aspect_ratio": "16:9"}'
)


def parse_scene_plan(raw: str, count: int) -> list[dict[str, str]]:
    """Parse an LLM storyboard plan; return [] when the payload is unusable.

    Accepts a bare JSON array or a fenced code block, keeps only well-formed
    scene dicts, and clamps the result to ``count`` scenes.
    """
    if not raw:
        return []
    cleaned = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", cleaned, re.S)
    if fenced:
        cleaned = fenced.group(1)
    else:
        bracket = re.search(r"\[.*\]", cleaned, re.S)
        if bracket:
            cleaned = bracket.group(0)
    try:
        data = json.loads(cleaned)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    scenes: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()[:200]
        prompt = str(item.get("prompt") or "").strip()[:1200]
        aspect = str(item.get("aspect_ratio") or "16:9").strip()
        if not prompt:
            continue
        scenes.append({"text": text or f"Scene {len(scenes) + 1}", "prompt": prompt, "aspect_ratio": aspect})
    return scenes[:count]


PLAN_SYSTEM_PROMPT = (
    "你是图像工作台的任务规划器。把用户的自然语言指令拆解成可顺序执行的步骤 JSON 数组，"
    "只输出 JSON 数组，不要任何其他文字。可用 action："
    "provider_edit（按 prompt 改图，需 image）、provider_generate（文生图，需 prompt）、"
    "cutout（抠出主体为透明 PNG，需 image）、"
    "compose（把前景透明 PNG 叠到背景图上，需 foreground 与 background）、"
    "perceive（输出深度/法线/实例，需 image）、gallery_2_5d（生成法线并加入 2.5D 法线画廊，需 image）。"
    "上一步结果用 prev 引用。每个元素格式："
    '{"action": "...", "label": "中文步骤名", "prompt": "编辑指令（仅 provider_edit 需要）", '
    '"image": "input1|prev", "foreground": "...", "background": "..."}。'
    "步骤数量不超过 8；不要发明其他 action。"
)


@router.post("/api/v1/plan")
async def plan_chain(request: Request) -> JSONResponse:
    """自然语言 → 文本模型任务链（返回步骤 JSON，不执行）。"""
    state = _state(request)
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    if not state.provider.text_model_ready:
        return _error(503, "text_model_not_configured", "自然语言拆解需要配置文本模型（设置 → 文本模型）")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    instruction = str(payload.get("instruction") or "").strip()
    if not instruction:
        return _error(400, "invalid_request", "instruction 不能为空")
    image_count = int(payload.get("image_count") or 0)
    image_count = max(0, min(3, image_count))
    raw = await state.provider.chat(PLAN_SYSTEM_PROMPT, f"用户指令：{instruction}\n输入图数量：{image_count}")
    from ..pipelines.chain import parse_plan

    plan = parse_plan(raw, image_count)
    if not plan:
        return _error(422, "plan_parse_failed", "文本模型未能输出合法的任务链，请换更明确的指令或更换文本模型")
    return JSONResponse({"plan": plan, "planner": f"llm:{state.provider.config.text_model}"})


@router.post("/api/v1/chain")
async def chain_execute(request: Request) -> JSONResponse:
    """执行任务链：顺序运行 plan 步骤，产物写入任务目录，SSE 按步骤回传。"""
    state = _state(request)
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    raw_plan = payload.get("plan")
    images = payload.get("images")
    if not isinstance(raw_plan, list) or not raw_plan:
        return _error(400, "invalid_request", "plan 不能为空")
    if not isinstance(images, list) or not images:
        return _error(400, "invalid_request", "images 不能为空（至少 1 张输入图）")
    if len(images) > 3:
        return _error(400, "invalid_request", "images 最多 3 张")
    plan: list[dict[str, str]] = []
    for item in raw_plan[:8]:
        if isinstance(item, dict) and item.get("action"):
            plan.append({k: str(v) for k, v in item.items() if k in ("action", "prompt", "image", "foreground", "background", "label")})
    if not plan:
        return _error(400, "invalid_request", "plan 中没有合法步骤")

    images_b64: list[str] = []
    for item in images[:3]:
        text = str(item)
        text = text.split(",", 1)[1] if text.startswith("data:") else text
        images_b64.append(text)

    from ..pipelines.chain import ChainRunner, parse_plan as _pp

    if not _pp(json.dumps(plan), len(images_b64)):
        return _error(400, "invalid_request", "plan 步骤不合法")

    try:
        task = state.tasks.create("chain", json.dumps(plan, ensure_ascii=False), {"steps": len(plan)})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            decoded = [base64.b64decode(item) for item in images_b64]
            runner = ChainRunner(state, task)
            summary = await runner.run(plan, decoded, out_dir)
            outputs = summary["outputs"]
            if outputs and "url" in outputs[0]:
                for item in outputs:
                    if item["url"].startswith("/api/v1/files/"):
                        item["url"] = f"{item['url']}"
            state.tasks.set_stage(task, "save", 0.97, "任务链完成")
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", "chain_failed")
            state.tasks.finish(task, "failed", error={"code": code, "message": f"{type(exc).__name__}: {exc}"})

    _spawn(state, run())
    return JSONResponse({"task_id": task.id, "steps": len(plan)}, status_code=202)


@router.post("/api/v1/storyboard")
async def storyboard(request: Request) -> JSONResponse:
    state = _state(request)
    if state.provider is None:
        return _error(503, "provider_unavailable", "未配置可用的 OpenAI 兼容 Provider")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    if not isinstance(payload, dict):
        return _error(400, "invalid_request", "请求体必须是 JSON 对象")
    brief = str(payload.get("brief") or "").strip()
    raw_scenes = payload.get("scenes")
    scenes: list[dict[str, Any]] = []
    if isinstance(raw_scenes, list):
        for item in raw_scenes[:12]:
            if isinstance(item, dict) and str(item.get("prompt") or "").strip():
                scenes.append(
                    {
                        "text": str(item.get("text") or ""),
                        "prompt": str(item.get("prompt") or ""),
                        "aspect_ratio": str(item.get("aspect_ratio") or "16:9"),
                    }
                )
    if not scenes:
        if not brief:
            return _error(400, "invalid_request", "brief 或 scenes 不能同时为空")
        try:
            count = int(payload.get("scene_count") or 6)
        except (TypeError, ValueError):
            count = 6
        count = max(4, min(12, count))
        scenes = []
        planner = "template"
        if state.provider.text_model_ready:
            user_prompt = (
                f"故事梗概：{brief}\n"
                f"需要 {count} 个镜头。只输出 {count} 个元素的 JSON 数组，格式："
                '[{"text": "镜头中文简介", "prompt": "English image prompt...", "aspect_ratio": "16:9"}]'
            )
            try:
                raw_plan = await state.provider.chat(STORYBOARD_SYSTEM_PROMPT, user_prompt)
                scenes = parse_scene_plan(raw_plan, count)
            except Exception:  # noqa: BLE001 - planner failure falls back to the template plan
                scenes = []
            if scenes:
                planner = f"llm:{state.provider.config.text_model}"
        if not scenes:
            scenes = [
                {
                    "text": f"Scene {index + 1}",
                    "prompt": f"{brief}, scene {index + 1} of {count}, consistent character, style and lighting, storyboard panel",
                    "aspect_ratio": "16:9",
                }
                for index in range(count)
            ]
    else:
        planner = "explicit"
    try:
        task = state.tasks.create("storyboard", brief, {"scenes": len(scenes), "planner": planner})
    except TaskLimitError as exc:
        return _error(429, "rate_limited", str(exc))
    state.tasks.mark_running(task)

    async def run() -> None:
        try:
            out_dir = _task_output_dir(task.id)
            out_dir.mkdir(parents=True, exist_ok=True)
            images: list[bytes] = []
            for index, scene in enumerate(scenes):
                state.tasks.set_stage(task, "generate", 0.1 + 0.8 * index / len(scenes), f"生成场景 {index + 1}/{len(scenes)}")
                result = await state.provider.generate(scene["prompt"], size="1024x1024")
                images.append(result.image)
                (out_dir / f"scene_{index}.png").write_bytes(result.image)
            state.tasks.set_stage(task, "compose", 0.92, "组装故事板")
            html_parts = [
                "<!doctype html><meta charset='utf-8'><title>Storyboard</title>",
                "<style>body{font-family:Arial,sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#171717}"
                "img{max-width:100%;border-radius:8px;border:1px solid #ddd}"
                ".scene{margin:28px 0}.text{margin:8px 0;color:#444}</style>",
                f"<h1>{html.escape(brief or 'Storyboard')}</h1>",
            ]
            for index, (scene, image) in enumerate(zip(scenes, images)):
                encoded = base64.b64encode(image).decode("ascii")
                html_parts.append(
                    f"<div class='scene'><h2>{index + 1}. {html.escape(scene['text'])}</h2>"
                    f"<img src='data:image/png;base64,{encoded}' alt='scene {index + 1}'>"
                    f"<p class='text'>{html.escape(scene['prompt'])}</p></div>"
                )
            (out_dir / "storyboard.html").write_text("".join(html_parts), encoding="utf-8")
            (out_dir / "storyboard.json").write_text(
                json.dumps({"brief": brief, "scenes": scenes, "planner": planner}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            outputs = [
                {"name": f"scene_{index}.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{task.id}/scene_{index}.png"}
                for index in range(len(images))
            ]
            outputs.append({"name": "storyboard.html", "kind": "html", "mime": "text/html", "url": f"/api/v1/files/{task.id}/storyboard.html"})
            outputs.append({"name": "storyboard.json", "kind": "json", "mime": "application/json", "url": f"/api/v1/files/{task.id}/storyboard.json"})
            state.tasks.finish(task, "done", outputs=outputs)
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", "storyboard_failed")
            state.tasks.finish(task, "failed", error={"code": code, "message": f"{type(exc).__name__}: {exc}"})

    _spawn(state, run())
    return JSONResponse({"task_id": task.id}, status_code=202)


@router.post("/api/v1/pdf")
async def pdf_upload(request: Request) -> JSONResponse:
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith("multipart/form-data"):
        return _error(415, "unsupported_media_type", "请使用 multipart/form-data 上传 PDF")
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        return _error(400, "invalid_request", "缺少 file 上传字段")
    data = await upload.read()
    if len(data) > 50 * 1024 * 1024:
        return _error(413, "payload_too_large", "PDF 超过 50MB")
    try:
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        if doc.needs_pass:
            return _error(422, "pdf_invalid", "PDF 已加密，请先解除密码")
        page_count = min(len(doc), 20)
        PDF_DIR.mkdir(parents=True, exist_ok=True)
        pages = []
        for index in range(page_count):
            page = doc.load_page(index)
            pix = page.get_pixmap(dpi=120)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            name = f"page_{index}.png"
            image.save(PDF_DIR / name, "PNG")
            pages.append({"index": index, "name": name, "width": image.width, "height": image.height, "text": page.get_text()[:4000]})
        meta = {"pdf_id": "current", "page_count": page_count, "pages": pages, "selected": list(range(page_count))}
        (PDF_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        doc.close()
        return JSONResponse({"pdf_id": "current", "pages": pages}, status_code=201)
    except Exception as exc:  # noqa: BLE001
        return _error(422, "pdf_invalid", f"PDF 解析失败：{type(exc).__name__}: {exc}")


@router.get("/api/v1/pdf/{pdf_id}/pages/{page_index}/image")
async def pdf_page_image(request: Request, pdf_id: str, page_index: int) -> Any:
    if pdf_id != "current":
        return _error(404, "not_found", "仅支持 current PDF")
    meta_path = PDF_DIR / "meta.json"
    if not meta_path.is_file():
        return _error(404, "not_found", "尚未上传 PDF")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if page_index < 0 or page_index >= len(meta.get("pages", [])):
        return _error(404, "not_found", "页面不存在")
    page = meta["pages"][page_index]
    path = PDF_DIR / page["name"]
    if not path.is_file():
        return _error(404, "not_found", "页面图片不存在")
    return FileResponse(path, filename=page["name"], headers={"X-Content-Type-Options": "nosniff"})


@router.get("/api/v1/pdf/{pdf_id}/pages")
async def pdf_pages(request: Request, pdf_id: str) -> JSONResponse:
    if pdf_id != "current":
        return _error(404, "not_found", "仅支持 current PDF")
    meta_path = PDF_DIR / "meta.json"
    if not meta_path.is_file():
        return _error(404, "not_found", "尚未上传 PDF")
    return JSONResponse(json.loads(meta_path.read_text(encoding="utf-8")))


@router.post("/api/v1/pdf/{pdf_id}/pages")
async def pdf_pages_update(request: Request, pdf_id: str) -> JSONResponse:
    if pdf_id != "current":
        return _error(404, "not_found", "仅支持 current PDF")
    meta_path = PDF_DIR / "meta.json"
    if not meta_path.is_file():
        return _error(404, "not_found", "尚未上传 PDF")
    try:
        payload = await request.json()
    except Exception:
        return _error(400, "invalid_request", "请求体必须是 JSON")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("selected"), list):
        meta["selected"] = [int(i) for i in payload["selected"] if 0 <= int(i) < meta["page_count"]]
    rotate = payload.get("rotate") if isinstance(payload, dict) and isinstance(payload.get("rotate"), dict) else {}
    for index, degrees in rotate.items():
        try:
            page = meta["pages"][int(index)]
            path = PDF_DIR / page["name"]
            image = Image.open(path).rotate(int(degrees), expand=True)
            image.save(path, "PNG")
            page["width"], page["height"] = image.width, image.height
        except Exception:
            continue
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return JSONResponse(meta)


@router.get("/api/v1/sessions")
async def sessions_list_stub(request: Request) -> JSONResponse:
    return _stub("会话列表")


@router.post("/api/v1/sessions")
async def sessions_create_stub(request: Request) -> JSONResponse:
    return _stub("会话创建")


@router.post("/api/v1/sessions/{session_id}/turns")
async def sessions_turn_stub(request: Request, session_id: str) -> JSONResponse:
    return _stub("会话轮次")


@router.get("/api/v1/sessions/{session_id}")
async def sessions_get_stub(request: Request, session_id: str) -> JSONResponse:
    return _stub("会话查询")


@router.post("/api/v1/sessions/{session_id}/undo")
async def sessions_undo_stub(request: Request, session_id: str) -> JSONResponse:
    return _stub("会话撤销")


@router.delete("/api/v1/sessions/{session_id}")
async def sessions_delete_stub(request: Request, session_id: str) -> JSONResponse:
    return _stub("会话删除")


@router.post("/api/v1/fonts")
async def fonts_upload_stub(request: Request) -> JSONResponse:
    return _stub("字体上传")


@router.get("/api/v1/fonts")
async def fonts_list_stub(request: Request) -> JSONResponse:
    return _stub("字体列表")


@router.delete("/api/v1/fonts/{font_id}")
async def fonts_delete_stub(request: Request, font_id: str) -> JSONResponse:
    return _stub("字体删除")
