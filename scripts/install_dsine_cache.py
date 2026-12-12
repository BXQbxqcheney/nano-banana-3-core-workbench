"""Mirror the DSINE safetensors into LOCALAPPDATA for fast process startup.

Canonical weights stay under the models root (``NB_MODELS_DIR``, legacy
``G:/modle`` when present, otherwise ``<project>/models``). The first cold
read of the 278MB file from a secondary volume can take minutes, so the
runtime prefers a local copy (see model_paths.dsine_runtime_weights).

Run:
  python scripts/install_dsine_cache.py
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def models_root() -> Path:
    env = os.getenv("NB_MODELS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    legacy = Path("G:/modle")
    if legacy.is_dir():
        return legacy
    return (PROJECT_ROOT / "models").resolve()


SOURCE = models_root() / "dsine" / "checkpoints" / "exp001_cvpr2024" / "dsine.safetensors"


def main() -> int:
    if not SOURCE.is_file():
        print(f"missing: {SOURCE}", file=sys.stderr)
        return 1
    local_app_data = os.getenv("LOCALAPPDATA")
    if not local_app_data:
        print("LOCALAPPDATA is not set", file=sys.stderr)
        return 2
    destination = Path(local_app_data) / "NanoBanana3" / "dsine" / "dsine.safetensors"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SOURCE, destination)
    print(f"source={SOURCE}")
    print(f"destination={destination}")
    print(f"bytes={destination.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
