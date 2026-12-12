"""Natural-language task chains: LLM plan parsing + sequential execution.

The text model turns an instruction like「把图中衣服改成红色毛衣，把人像抠出
放到图2背景里，最后加法线形成 2.5D 并加入画廊」into a strict JSON plan:

    [{"action": "provider_edit", "prompt": "...", "image": "input1"},
     {"action": "cutout",        "image": "prev"},
     {"action": "compose",       "foreground": "prev", "background": "input2"},
     {"action": "gallery_2_5d",  "image": "prev"}]

``parse_plan`` validates/clamps that JSON; ``ChainRunner.run`` executes it
against local pipelines and the provider, threading outputs forward.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ALLOWED_ACTIONS = {
    "provider_edit",   # Provider 全图编辑（prompt 必填）
    "provider_generate",  # Provider 文生图（无输入图时）
    "cutout",          # BiRefNet 透明抠图
    "compose",         # 前景（透明 PNG）叠到背景
    "perceive",        # 深度 + 法线 + 实例
    "gallery_2_5d",    # 深度+法线 → 写入法线画廊
}
IMAGE_SLOTS = {"input1", "input2", "input3", "prev"}
MAX_STEPS = 8


def parse_plan(raw: str, image_count: int) -> list[dict[str, str]]:
    """Parse the LLM plan JSON; return [] when unusable. Idempotent + clamped."""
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
    plan: list[dict[str, str]] = []
    for item in data[:MAX_STEPS]:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "").strip()
        if action not in ALLOWED_ACTIONS:
            continue
        prompt = str(item.get("prompt") or "").strip()[:1200]
        image = str(item.get("image") or "").strip()
        foreground = str(item.get("foreground") or "").strip()
        background = str(item.get("background") or "").strip()
        label = str(item.get("label") or action).strip()[:80]
        step: dict[str, str] = {"action": action, "label": label}
        if prompt:
            step["prompt"] = prompt
        if image in IMAGE_SLOTS:
            step["image"] = image
        if foreground in IMAGE_SLOTS:
            step["foreground"] = foreground
        if background in IMAGE_SLOTS:
            step["background"] = background
        plan.append(step)
    return plan if plan else []


def plan_system_prompt(image_count: int) -> str:
    slots = ", ".join(f"input{i}" for i in range(1, image_count + 1)) or "（无输入图）"
    return (
        "你是图像工作台的任务规划器。把用户的自然语言指令拆解成可顺序执行的步骤 JSON 数组，"
        "只输出 JSON 数组，不要任何其他文字。可用 action："
        "provider_edit（按 prompt 改图，需 image）、provider_generate（文生图，需 prompt）、"
        "cutout（抠出主体为透明 PNG，需 image）、"
        "compose（把前景透明 PNG 叠到背景图上，需 foreground 与 background）、"
        "perceive（输出深度/法线/实例，需 image）、gallery_2_5d（生成法线并加入 2.5D 法线画廊，需 image）。"
        f"当前用户提供了 {image_count} 张输入图，引用槽位：{slots}；"
        "上一步结果用 prev 引用。每个元素格式："
        '{"action": "...", "label": "中文步骤名", "prompt": "编辑指令（仅 provider_edit 需要）", '
        '"image": "input1|prev", "foreground": "...", "background": "..."}。'
        "步骤数量不超过 8；不要发明其他 action。"
    )


def _decode(image_b64: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(image_b64))).convert("RGB")


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class ChainRunner:
    """Execute a normalized plan against provider + local pipelines."""

    def __init__(self, state, task) -> None:
        self.state = state
        self.task = task

    def stage(self, slug: str, progress: float, message: str) -> None:
        self.state.tasks.set_stage(self.task, slug, progress, message)

    async def run(self, plan: list[dict[str, str]], images: list[bytes], out_dir: Path) -> dict[str, Any]:
        slots: dict[str, Image.Image] = {}
        for index, blob in enumerate(images, start=1):
            slots[f"input{index}"] = Image.open(io.BytesIO(blob)).convert("RGB")
        prev_path: Path | None = None
        outputs: list[dict[str, str]] = []
        last_action = ""

        for index, step in enumerate(plan):
            action = step["action"]
            label = step.get("label") or action
            slug = f"step{index + 1}-{action}"
            progress = 0.05 + 0.9 * index / max(len(plan), 1)
            self.stage(slug, progress, f"{label}…")
            image = self._resolve(step.get("image"), slots)
            result_path = out_dir / f"step_{index + 1}_{action}.png"
            url_for = lambda name: f"/api/v1/files/{self.task.id}/{name}"  # noqa: E731

            if action == "provider_edit":
                if image is None:
                    raise ValueError(f"步骤 {index + 1}（{label}）缺少输入图")
                self.stage(slug, progress, f"{label}：调用 Provider 编辑…")
                result = await self.state.provider.edit(_png_bytes(image), step.get("prompt") or label)
                result_path.write_bytes(result.image)
                slots["prev"] = Image.open(io.BytesIO(result.image)).convert("RGB")
            elif action == "provider_generate":
                self.stage(slug, progress, f"{label}：调用 Provider 生图…")
                result = await self.state.provider.generate(step.get("prompt") or label)
                result_path.write_bytes(result.image)
                slots["prev"] = Image.open(io.BytesIO(result.image)).convert("RGB")
            elif action == "cutout":
                if image is None:
                    raise ValueError(f"步骤 {index + 1}（{label}）缺少输入图")
                self.stage(slug, progress, f"{label}：BiRefNet 抠图中…")
                backend = self.state.matting
                if backend is None:
                    from .matting import MattingBackend

                    backend = MattingBackend()
                    self.state.matting = backend
                cut = await asyncio.to_thread(backend.predict, image)
                result_path = out_dir / f"step_{index + 1}_{action}.png"
                result_path.write_bytes(_png_bytes(cut))
                slots["prev"] = cut
            elif action == "compose":
                fg = self._resolve(step.get("foreground"), slots)
                bg = self._resolve(step.get("background"), slots)
                if fg is None or bg is None:
                    raise ValueError(f"步骤 {index + 1}（{label}）缺少前景或背景")
                self.stage(slug, progress, f"{label}：合成前景到背景…")
                composed = self._compose(fg.convert("RGBA"), bg.copy())
                result_path.write_bytes(_png_bytes(composed))
                slots["prev"] = composed
            elif action == "perceive":
                if image is None:
                    image = slots.get("prev")
                if image is None:
                    raise ValueError(f"步骤 {index + 1}（{label}）缺少输入图")
                self.stage(slug, progress, f"{label}：深度 + 法线…")
                perception = self._make_perception()
                depth_color, normalized = await asyncio.to_thread(self._perceive_pack, perception, image)
                normals = perception.normals(image, normalized)
                depth_path = out_dir / f"step_{index + 1}_depth.png"
                normals_path = out_dir / f"step_{index + 1}_normals.png"
                depth_color.save(depth_path)
                normals.save(normals_path)
                slots["prev"] = image
                outputs.append({"name": depth_path.name, "kind": "image", "mime": "image/png", "url": url_for(depth_path.name)})
                outputs.append({"name": normals_path.name, "kind": "image", "mime": "image/png", "url": url_for(normals_path.name)})
                last_action = action
                self.stage(slug, progress + 0.9 / len(plan), f"{label}：完成")
                continue
            elif action == "gallery_2_5d":
                if image is None:
                    image = slots.get("prev")
                if image is None:
                    raise ValueError(f"步骤 {index + 1}（{label}）缺少输入图")
                self.stage(slug, progress, f"{label}：生成法线并加入画廊…")
                perception = self._make_perception()
                depth_color, normalized = await asyncio.to_thread(self._perceive_pack, perception, image)
                normals = perception.normals(image, normalized)
                normals_path = out_dir / f"step_{index + 1}_normals.png"
                normals.save(normals_path)
                slug_id, title = self._gallery_write(image, normals, depth_color, label)
                result_path = out_dir / f"step_{index + 1}_gallery.json"
                result_path.write_text(json.dumps({"slug": slug_id, "title": title}, ensure_ascii=False), encoding="utf-8")
                slots["prev"] = image
                outputs.append({"name": result_path.name, "kind": "json", "mime": "application/json", "url": url_for(result_path.name)})
                outputs.append({"name": normals_path.name, "kind": "image", "mime": "image/png", "url": url_for(normals_path.name)})
                last_action = action
                self.stage(slug, progress + 0.9 / len(plan), f"{label}：已加入画廊（{slug_id}）")
                continue
            else:
                raise ValueError(f"未知步骤类型：{action}")

            if result_path.exists():
                outputs.append({"name": result_path.name, "kind": "image", "mime": "image/png", "url": ""})
            prev_path = result_path
            last_action = action
            self.stage(slug, progress + 0.9 / len(plan), f"{label}：完成（{result_path.name}）")

        final = prev_path or (out_dir / f"step_{len(plan)}_{last_action}.png")
        if final is not None and Path(final).exists():
            Path(final).with_name("final.png").write_bytes(Path(final).read_bytes())
            outputs.append({"name": "final.png", "kind": "image", "mime": "image/png", "url": f"/api/v1/files/{self.task.id}/final.png"})
        return {"outputs": outputs, "final": "final.png", "planner": "llm"}

    # -- helpers ---------------------------------------------------------
    def _make_perception(self):
        from .perception import PerceptionBackend

        if getattr(self.state, "perceive_backend", None) is None:
            if self.state.detector is None:
                from .detection import DetectionBackend

                self.state.detector = DetectionBackend()
            if self.state.sam is None:
                from .segmentation import SegmentationBackend

                self.state.sam = SegmentationBackend()
            self.state.perceive_backend = PerceptionBackend(self.state.sam, self.state.detector)
        return self.state.perceive_backend

    @staticmethod
    def _perceive_pack(perception, image: Image.Image):
        depth_color, _, normalized = perception.depth(image)
        return depth_color, normalized

    @staticmethod
    def _resolve(slot: str | None, slots: dict[str, Image.Image]) -> Image.Image | None:
        if not slot:
            return None
        return slots.get(slot)

    @staticmethod
    def _compose(foreground: Image.Image, background: Image.Image) -> Image.Image:
        """Paste the transparent foreground onto the background, keeping the
        foreground's relative scale (70% of background height) and centering it."""
        target_h = max(160, int(background.height * 0.7))
        scale = target_h / max(foreground.height, 1)
        target_w = max(1, int(foreground.width * scale))
        fg = foreground.resize((target_w, target_h), Image.LANCZOS)
        x = max(0, (background.width - target_w) // 2)
        y = max(0, background.height - target_h - int(background.height * 0.08))
        background.paste(fg, (x, y), fg)
        return background

    def _gallery_write(self, image: Image.Image, normals: Image.Image, depth_color: Image.Image, label: str) -> tuple[str, str]:
        """Write gallery assets (color/normal/depth/heatmap) + append items.json."""
        from ..config import BASE_DIR as APP_BASE_DIR  # app/config.py BASE_DIR = project root

        root = Path(APP_BASE_DIR)
        gallery = root / "static" / "gallery"
        assets = gallery / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        slug = f"chain_{int(time.time())}"
        target = assets / slug
        target.mkdir(parents=True, exist_ok=True)

        side = 768
        color = image.copy()
        color.thumbnail((side, side), Image.LANCZOS)
        normal = normals.copy()
        normal.thumbnail((side, side), Image.LANCZOS)
        depth = depth_color.copy()
        depth.thumbnail((side, side), Image.LANCZOS)
        color.convert("RGB").save(target / "color.png")
        normal.save(target / "normal.png")
        depth.convert("RGB").save(target / "depth.png")
        # heatmap：把深度灰度转成彩色热力图
        arr = np.asarray(depth.convert("L"))
        heatmap = np.zeros((*arr.shape, 3), dtype=np.uint8)
        heatmap[..., 0] = 255 - arr
        heatmap[..., 1] = np.abs(arr - 128) * 2
        heatmap[..., 2] = arr
        Image.fromarray(heatmap).save(target / "heatmap.png")

        items_path = gallery / "items.json"
        data = json.loads(items_path.read_text(encoding="utf-8")) if items_path.is_file() else {"items": []}
        title = f"链式生成 · {label[:24]} · {time.strftime('%m-%d %H:%M')}"
        data["items"].append(
            {
                "slug": slug,
                "title": title,
                "source": "自然语言任务链",
                "width": color.width,
                "height": color.height,
                "normals": "dsine",
                "depth_scale": 0.5,
            }
        )
        items_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return slug, title
