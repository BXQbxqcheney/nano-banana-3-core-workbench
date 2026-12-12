"""Download local model snapshots into the models root.

Two sources are supported:
  * ModelScope snapshots for the core vision models;
  * fixed direct URLs for DSINE weights and LaMa ONNX.

The models root resolves in order: ``NB_MODELS_DIR`` environment variable,
the legacy ``G:/modle`` volume when it exists, otherwise ``<project>/models``.
No destination or URL is built from user input. Direct downloads are restricted
to HTTPS on an explicit host allowlist, with every redirect re-validated.
Existing files are reused unless --force is given. DSINE code is a Git
repository; see README for the clone command.

Examples:
  python scripts/download_weights.py --list
  python scripts/download_weights.py --model unlimited-svg-q4
  python scripts/download_weights.py --model dsine-weights --model lama
  python scripts/download_weights.py --all
  python scripts/download_weights.py --copy-existing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def models_root() -> Path:
    env = os.getenv("NB_MODELS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    legacy = Path("G:/modle")
    if legacy.is_dir():
        return legacy
    return (PROJECT_ROOT / "models").resolve()


ROOT = models_root()

MODELS = {
    "unlimited-svg": {
        "repo": "baidu/Unlimited-SVG",
        "dir": str(ROOT / "unlimited-svg"),
    },
    "unlimited-svg-q4": {
        "repo": "woaidamoxing123/Unlimited-SVG-Q4-GGUF",
        "dir": str(ROOT / "unlimited-svg-q4"),
    },
    "birefnet": {
        "repo": "modelscope/BiRefNet",
        "dir": str(ROOT / "birefnet"),
    },
    "sam-vit-base": {
        "repo": "facebook/sam-vit-base",
        "dir": str(ROOT / "sam-vit-base"),
    },
    "grounding-dino-tiny": {
        "repo": "IDEA-Research/grounding-dino-tiny",
        "dir": str(ROOT / "grounding-dino-tiny"),
    },
    "depth-anything-v2-small": {
        "repo": "depth-anything/Depth-Anything-V2-Small-hf",
        "dir": str(ROOT / "depth-anything-v2-small"),
    },
    "see-through-layerdiff": {
        "repo": "ljsabc/seethroughv0.0.2_layerdiff3d_nf4",
        "dir": str(ROOT / "see-through" / "ms-nf4-layerdiff"),
    },
    "see-through-marigold": {
        "repo": "ljsabc/seethroughv0.0.1_marigold_nf4",
        "dir": str(ROOT / "see-through" / "ms-nf4-marigold"),
    },
}

DIRECT_MODELS = {
    "dsine-weights": {
        "url": "https://huggingface.co/camenduru/DSINE/resolve/main/dsine.pt",
        "dest": str(ROOT / "dsine" / "checkpoints" / "exp001_cvpr2024" / "dsine.pt"),
        "sha256": "",
    },
    "lama": {
        "url": "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
        "dest": str(ROOT / "lama" / "lama_fp32.onnx"),
        "sha256": "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
    },
}

COPY_PAIRS = {
    "birefnet": (r"models/m000", str(ROOT / "birefnet")),
    "sam-vit-base": (r"models/sam-vit-base", str(ROOT / "sam-vit-base")),
    "grounding-dino-tiny": (r"models/grounding-dino-tiny", str(ROOT / "grounding-dino-tiny")),
    "depth-anything-v2-small": (r"models/depth-anything-v2-small", str(ROOT / "depth-anything-v2-small")),
}

ALLOWED_DOWNLOAD_HOSTS = {
    "huggingface.co",
    "cdn-lfs.huggingface.co",
    "cdn-lfs-us-1.huggingface.co",
    "cas-bridge.xethub.hf.co",
}


def _validated_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise RuntimeError(f"refusing non-HTTPS download: {url}")
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise RuntimeError(f"refusing download host: {host}")
    return url


def _fetch(url: str) -> bytes:
    import httpx

    current = _validated_url(url)
    with httpx.Client(follow_redirects=False, timeout=600) as client:
        for _ in range(4):
            response = client.get(current)
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    response.raise_for_status()
                    raise RuntimeError("redirect without location")
                current = _validated_url(urljoin(current, location))
                continue
            response.raise_for_status()
            return response.content
    raise RuntimeError("too many redirects")


def download_one(name: str) -> dict:
    from modelscope.hub.api import HubApi

    info = MODELS[name]
    target = Path(info["dir"])
    target.mkdir(parents=True, exist_ok=True)
    api = HubApi()
    path = api.download_model(info["repo"], local_dir=str(target))
    return {"model": name, "repo": info["repo"], "local_dir": str(path)}


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_direct(name: str, force: bool = False) -> dict:
    info = DIRECT_MODELS[name]
    destination = Path(info["dest"])
    expected = info["sha256"]
    if destination.is_file() and not force:
        digest = _sha256_file(destination)
        if not expected or digest == expected:
            return {"model": name, "path": str(destination), "cached": True, "sha256": digest}
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = _fetch(info["url"])
    actual = _sha256_bytes(payload)
    if expected and actual != expected:
        raise RuntimeError(f"{name} sha256 mismatch: {actual}")
    destination.write_bytes(payload)
    return {"model": name, "path": str(destination), "bytes": len(payload), "sha256": actual}


def copy_existing() -> list[str]:
    copied: list[str] = []
    for name, (source, destination) in COPY_PAIRS.items():
        source_path = Path(source)
        destination_path = Path(destination)
        if not source_path.is_dir():
            continue
        destination_path.mkdir(parents=True, exist_ok=True)
        for item in source_path.iterdir():
            if item.is_file() and not (destination_path / item.name).exists():
                shutil.copy2(item, destination_path / item.name)
                copied.append(str(destination_path / item.name))
    return copied


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", choices=sorted(set(MODELS) | set(DIRECT_MODELS)))
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--copy-existing", action="store_true")
    args = parser.parse_args()

    if args.list:
        for name, info in MODELS.items():
            print(f"{name}: {info['repo']} -> {info['dir']}")
        for name, info in DIRECT_MODELS.items():
            print(f"{name}: {info['url']} -> {info['dest']}")
        return 0

    if args.copy_existing:
        copied = copy_existing()
        print(json.dumps({"copied": len(copied)}, ensure_ascii=False))
        return 0

    names = args.model or (sorted(set(MODELS) | set(DIRECT_MODELS)) if args.all else [])
    if not names:
        print("choose --model, --all, --list or --copy-existing", file=sys.stderr)
        return 2

    failed = 0
    for name in names:
        try:
            if name in MODELS:
                print(json.dumps(download_one(name), ensure_ascii=False))
            else:
                print(json.dumps(download_direct(name, force=args.force), ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(json.dumps({"model": name, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
