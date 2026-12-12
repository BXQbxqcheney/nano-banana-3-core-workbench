"""OpenAI-compatible provider client.

Uses the shared KeyPool (least-used rotation) and RequestGate (max 20 in
flight, 60s rest after every 20 requests). Supports the three edit styles used
by the local presets: generations + extra_body.image, generations + top-level
image, and /images/edits multipart.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import ProviderConfig
from .keypool import KeyPool, NoAvailableKeyError
from .ratelimit import RequestGate


class ProviderError(Exception):
    def __init__(self, code: str, message: str, status: int = 502, retry_after: float | None = None) -> None:
        self.code = code
        self.status = status
        self.retry_after = retry_after
        super().__init__(message)


@dataclass
class ProviderResult:
    image: bytes
    meta: dict[str, Any]


def _data_uri(image: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"


def _public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local or ip.is_multicast:
            return False
    return True


def _error_message(payload: Any, status: int) -> str:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error.get("code") or f"HTTP {status}")
        if error:
            return str(error)[:300]
        if payload.get("message"):
            return str(payload["message"])[:300]
    return f"Provider 返回 HTTP {status}"


class ProviderClient:
    def __init__(
        self,
        config: ProviderConfig,
        pool: KeyPool,
        gate: RequestGate,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self.pool = pool
        self.gate = gate
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.config.timeout,
            follow_redirects=True,
            proxy=self.config.proxy or None,
            transport=self.transport,
        )

    async def _request_once(self, key: str, path: str, payload: dict[str, Any] | None, files: Any = None, data: Any = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {key}"}
        if files is None:
            headers["Content-Type"] = "application/json"
        async with self._client() as client:
            return await client.post(
                self.config.base_url.rstrip("/") + path,
                headers=headers,
                json=payload if files is None else None,
                files=files,
                data=data,
            )

    async def _request(self, path: str, payload: dict[str, Any] | None = None, files: Any = None, data: Any = None) -> tuple[bytes, dict[str, Any]]:
        attempts = max(1, min(len(self.pool), 5))
        last_error: ProviderError | None = None
        for _ in range(attempts):
            try:
                async with self.gate.slot():
                    key_state = self.pool.acquire()
                    try:
                        response = await self._request_once(key_state.value, path, payload, files, data)
                    finally:
                        self.pool.release(key_state)
            except NoAvailableKeyError as exc:
                raise ProviderError("all_keys_cooldown", str(exc), status=503, retry_after=exc.retry_after) from exc
            except httpx.HTTPError as exc:
                last_error = ProviderError("provider_unavailable", f"{type(exc).__name__}: {exc}", status=503)
                self.pool.report_server_error(key_state)
                continue

            try:
                body = response.json()
            except Exception:
                body = {"raw": response.text[:300]}
            if response.status_code == 200:
                self.pool.report_success(key_state)
                return await self._extract_image(body)
            message = _error_message(body, response.status_code)
            if response.status_code in (401, 403):
                self.pool.report_auth_error(key_state)
                last_error = ProviderError("provider_auth_error", message, status=502)
                continue
            if response.status_code == 429:
                self.pool.report_rate_limited(key_state)
                last_error = ProviderError("rate_limited", message, status=429, retry_after=60)
                continue
            if response.status_code >= 500:
                self.pool.report_server_error(key_state)
                last_error = ProviderError("provider_server_error", message, status=503)
                continue
            raise ProviderError("provider_rejected", message, status=422)
        raise last_error or ProviderError("provider_unavailable", "Provider 请求失败", status=503)

    async def _extract_image(self, payload: Any) -> tuple[bytes, dict[str, Any]]:
        if not isinstance(payload, dict):
            raise ProviderError("provider_bad_response", "Provider 响应不是 JSON 对象", status=502)
        data = payload.get("data") or []
        if not isinstance(data, list) or not data:
            raise ProviderError("provider_bad_response", "Provider 响应没有 data", status=502)
        item = data[0]
        if not isinstance(item, dict):
            raise ProviderError("provider_bad_response", "Provider data[0] 不是对象", status=502)
        meta = {
            "request_id": payload.get("task_id") or payload.get("id"),
            "created": payload.get("created"),
            "model": self.config.model,
        }
        if item.get("b64_json"):
            try:
                return base64.b64decode(item["b64_json"]), meta
            except Exception as exc:  # noqa: BLE001
                raise ProviderError("provider_bad_response", f"b64 解码失败：{exc}", status=502) from exc
        if item.get("url"):
            url = str(item["url"])
            if not _public_url(url):
                raise ProviderError("provider_bad_response", "Provider 返回了不允许的下载 URL", status=502)
            async with self._client() as client:
                response = await client.get(url)
                response.raise_for_status()
                return response.content, meta
        raise ProviderError("provider_bad_response", "Provider 响应没有图片", status=502)

    async def generate(self, prompt: str, size: str = "1024x1024", references: list[bytes] | None = None) -> ProviderResult:
        payload: dict[str, Any] = {"model": self.config.model, "prompt": prompt, "size": size, "n": 1}
        refs = references or []
        if self.config.edit_style == "edits_multipart" and refs:
            files = [("image", ("ref.png", refs[0], "image/png"))]
            data = {"model": self.config.model, "prompt": prompt, "size": size, "n": "1"}
            image, meta = await self._request("/images/edits", files=files, data=data)
        else:
            if refs:
                images = [_data_uri(ref) for ref in refs]
                if self.config.edit_style == "generations_image_field":
                    payload["image"] = images
                    payload["response_format"] = "b64_json"
                else:
                    payload["extra_body"] = {
                        "image": images[0] if len(images) == 1 else images,
                        "response_format": "b64_json",
                    }
            else:
                payload["response_format"] = "b64_json"
            image, meta = await self._request("/images/generations", payload=payload)
        return ProviderResult(image=image, meta=meta)

    async def edit(self, image: bytes, prompt: str, size: str = "1024x1024", mask: bytes | None = None) -> ProviderResult:
        if self.config.edit_style == "edits_multipart":
            files = [("image", ("input.png", image, "image/png"))]
            if mask:
                files.append(("mask", ("mask.png", mask, "image/png")))
            data = {"model": self.config.model, "prompt": prompt, "size": size, "n": "1"}
            result, meta = await self._request("/images/edits", files=files, data=data)
            return ProviderResult(result, meta)
        payload: dict[str, Any] = {"model": self.config.model, "prompt": prompt, "size": size, "n": 1}
        if self.config.edit_style == "generations_image_field":
            payload["image"] = [_data_uri(image)]
            payload["response_format"] = "b64_json"
        else:
            payload["extra_body"] = {"image": _data_uri(image), "response_format": "b64_json"}
        result, meta = await self._request("/images/generations", payload=payload)
        return ProviderResult(result, meta)

    @property
    def text_model_ready(self) -> bool:
        return bool(self.config.text_model)

    async def chat(self, system: str, user: str) -> str:
        """Call the configured text model (OpenAI-compatible chat completions).

        Uses the same key pool and request gate as image calls. Raises
        ``ProviderError("text_model_not_configured")`` when no text model is set.
        """
        if not self.config.text_model:
            raise ProviderError("text_model_not_configured", "未配置文本模型（分镜设计）", status=503)
        payload = {
            "model": self.config.text_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
        }
        attempts = max(1, min(len(self.pool), 5))
        last_error: ProviderError | None = None
        for _ in range(attempts):
            try:
                async with self.gate.slot():
                    key_state = self.pool.acquire()
                    try:
                        response = await self._request_once(key_state.value, "/chat/completions", payload)
                    finally:
                        self.pool.release(key_state)
            except NoAvailableKeyError as exc:
                raise ProviderError("all_keys_cooldown", str(exc), status=503, retry_after=exc.retry_after) from exc
            except httpx.HTTPError as exc:
                last_error = ProviderError("provider_unavailable", f"{type(exc).__name__}: {exc}", status=503)
                self.pool.report_server_error(key_state)
                continue

            try:
                body = response.json()
            except Exception:
                body = {"raw": response.text[:300]}
            if response.status_code == 200:
                self.pool.report_success(key_state)
                try:
                    content = body["choices"][0]["message"]["content"]
                except (KeyError, IndexError, TypeError) as exc:
                    raise ProviderError("provider_bad_response", "chat 响应缺少 choices[0].message.content", status=502) from exc
                return str(content)
            message = _error_message(body, response.status_code)
            if response.status_code in (401, 403):
                self.pool.report_auth_error(key_state)
                last_error = ProviderError("provider_auth_error", message, status=502)
                continue
            if response.status_code == 429:
                self.pool.report_rate_limited(key_state)
                last_error = ProviderError("rate_limited", message, status=429, retry_after=60)
                continue
            if response.status_code >= 500:
                self.pool.report_server_error(key_state)
                last_error = ProviderError("provider_server_error", message, status=503)
                continue
            raise ProviderError("provider_rejected", message, status=422)
        raise last_error or ProviderError("provider_unavailable", "Provider 请求失败", status=503)
