"""Probe Agnes image editing shapes (one key, one image).

Tries the common OpenAI-compatible edit encodings:
- generations + extra_body.image (Data URI)
- generations + top-level image array
- /images/edits multipart

Never prints raw keys. Saves a successful result under data/probe/.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import httpx

BASE = "https://api.agnes-ai.cn/v1"
MODEL = "agnes-image-2.1-flash"
KEY_FILE = Path("n-agnes-key.txt")
IMAGE = Path("data/probe/probe_0_top_level_b64.png")
OUT = Path("data/probe")
PROMPT = "Make the apple green while keeping the same shape, lighting, shadow and background."


def load_keys() -> list[str]:
    keys: list[str] = []
    for line in KEY_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        for part in re.split(r"[,\s]+", line.strip()):
            part = part.strip("[]\"'")
            if part.startswith("sk-"):
                keys.append(part)
    return keys


def mask(key: str) -> str:
    return f"{key[:3]}***{key[-2:]}" if len(key) > 8 else "***"


def save(payload: dict, name: str) -> None:
    data = payload.get("data") or []
    if not data:
        return
    item = data[0]
    if item.get("b64_json"):
        (OUT / name).write_bytes(base64.b64decode(item["b64_json"]))
        print("saved", OUT / name)
    elif item.get("url"):
        print("url", item["url"][:120])


def main() -> int:
    keys = load_keys()
    if not keys:
        print("no keys")
        return 2
    key = keys[0]
    b64 = base64.b64encode(IMAGE.read_bytes()).decode("utf-8")
    data_uri = f"data:image/png;base64,{b64}"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body_common = {
        "model": MODEL,
        "prompt": PROMPT,
        "size": "1024x1024",
        "n": 1,
    }
    styles = {
        "extra_body_image": {"extra_body": {"image": data_uri, "response_format": "b64_json"}},
        "extra_body_image_list": {"extra_body": {"image": [data_uri], "response_format": "b64_json"}},
        "top_level_image_list": {"image": [data_uri], "response_format": "b64_json"},
        "extra_body_only_image": {"extra_body": {"image": data_uri}},
    }
    print("key", mask(key))
    with httpx.Client(timeout=180, proxy="http://127.0.0.1:10808", follow_redirects=True) as client:
        for name, extra in styles.items():
            body = dict(body_common)
            body.update(extra)
            try:
                response = client.post(BASE + "/images/generations", headers=headers, json=body)
            except Exception as exc:  # noqa: BLE001
                print(name, "transport", type(exc).__name__, exc)
                continue
            try:
                payload = response.json()
            except Exception:
                payload = {"raw": response.text[:300]}
            error = payload.get("error")
            print(name, "http", response.status_code, "keys", sorted(payload.keys())[:8])
            if isinstance(error, dict):
                print("  error", str(error.get("message") or error.get("code") or "")[:180])
            if response.status_code == 200:
                save(payload, f"edit_{name}.png")
                return 0
        # multipart /images/edits fallback
        files = {"image": ("input.png", IMAGE.read_bytes(), "image/png")}
        data = {"model": MODEL, "prompt": PROMPT, "size": "1024x1024", "n": "1"}
        response = client.post(BASE + "/images/edits", headers={"Authorization": f"Bearer {key}"}, files=files, data=data)
        print("edits_multipart", "http", response.status_code)
        try:
            payload = response.json()
            print("  keys", sorted(payload.keys())[:8], "error", payload.get("error"))
            if response.status_code == 200:
                save(payload, "edit_edits_multipart.png")
                return 0
        except Exception:
            print("  raw", response.text[:200])
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
