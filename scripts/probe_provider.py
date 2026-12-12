"""Provider capability probe for the local workbench.

Reads API keys from a local key file or environment, never prints raw keys,
and tests a small text-to-image request against an OpenAI-compatible endpoint.

Usage:
  python scripts/probe_provider.py --key-file n-agnes-key.txt --limit 1
  python scripts/probe_provider.py --base-url https://api.example.com/v1 --model my-model
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

DEFAULT_BASE = "https://api.agnes-ai.cn/v1"
DEFAULT_MODEL = "agnes-image-2.1-flash"
DEFAULT_PROMPT = "A single red apple on a plain white background, product photo."


def load_keys(path: Path) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_text(encoding="utf-8", errors="replace")
    keys: list[str] = []
    for line in raw.splitlines():
        for part in re.split(r"[,\s]+", line.strip()):
            part = part.strip("[]\"'")
            if part.startswith("sk-"):
                keys.append(part)
    return keys


def mask_key(key: str) -> str:
    if len(key) <= 8:
        return "***"
    return f"{key[:3]}***{key[-2:]}"


def extract_image(payload: dict[str, Any]) -> tuple[bytes | None, str | None]:
    data = payload.get("data")
    if not isinstance(data, list) or not data:
        return None, None
    item = data[0]
    if not isinstance(item, dict):
        return None, None
    if item.get("b64_json"):
        try:
            return base64.b64decode(item["b64_json"]), "b64_json"
        except Exception:
            return None, "b64_json_decode_failed"
    if item.get("url"):
        return None, item["url"]
    return None, None


def post_once(
    client: httpx.Client,
    base_url: str,
    key: str,
    model: str,
    prompt: str,
    size: str,
    body_style: str,
) -> tuple[int, dict[str, Any], float]:
    url = base_url.rstrip("/") + "/images/generations"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body: dict[str, Any] = {"model": model, "prompt": prompt, "size": size, "n": 1}
    if body_style == "top_level_b64":
        body["response_format"] = "b64_json"
    elif body_style == "extra_body_b64":
        body["extra_body"] = {"response_format": "b64_json"}
    started = time.time()
    response = client.post(url, headers=headers, json=body)
    elapsed = time.time() - started
    try:
        payload = response.json()
    except Exception:
        payload = {"_raw": response.text[:500]}
    return response.status_code, payload, elapsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-file", default="n-agnes-key.txt")
    parser.add_argument("--base-url", default=os.getenv("PROVIDER_BASE_URL", DEFAULT_BASE))
    parser.add_argument("--model", default=os.getenv("PROVIDER_MODEL", DEFAULT_MODEL))
    parser.add_argument("--size", default="1024x1024")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--proxy", default=os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY") or "")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--out-dir", default="data/probe")
    args = parser.parse_args()

    keys = load_keys(Path(args.key_file))
    if not keys:
        keys = [k for k in [os.getenv("PROVIDER_API_KEY", "")] if k]
    if not keys:
        print("no keys found; pass --key-file or PROVIDER_API_KEY", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proxies = args.proxy or None
    styles = ["top_level_b64", "extra_body_b64", "default"]

    with httpx.Client(timeout=args.timeout, proxy=proxies, follow_redirects=True) as client:
        selected = keys[args.offset : args.offset + max(1, args.limit)]
        for index, key in enumerate(selected, start=args.offset):
            print(f"[key {index}] {mask_key(key)} len={len(key)}")
            for style in styles:
                try:
                    status, payload, elapsed = post_once(
                        client, args.base_url, key, args.model, DEFAULT_PROMPT, args.size, style
                    )
                except Exception as exc:
                    print(f"  style={style} transport_error={type(exc).__name__}: {exc}")
                    continue
                keys_preview = sorted(payload.keys())[:8]
                print(
                    f"  style={style} http={status} elapsed={elapsed:.2f}s "
                    f"keys={keys_preview}"
                )
                err = payload.get("error")
                if isinstance(err, dict):
                    print(
                        "  error="
                        f"{err.get('code') or err.get('type') or 'unknown'} "
                        f"{str(err.get('message') or '')[:160]}"
                    )
                elif isinstance(err, str):
                    print(f"  error={err[:160]}")
                if status == 200:
                    image, source = extract_image(payload)
                    if image:
                        path = out_dir / f"probe_{index}_{style}.png"
                        path.write_bytes(image)
                        print(f"  saved={path} bytes={len(image)}")
                    elif source and source.startswith("http"):
                        print(f"  image_url={source[:120]}")
                    else:
                        print("  no image found in response")
                    print("  probe_ok")
                    return 0
                if status in (401, 403):
                    print("  auth_error; try next key")
                    break
                if status == 429:
                    print("  rate_limited; try next key")
                    break
                # 400/422: try next body style
    print("probe_failed")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
