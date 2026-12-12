"""Install the patched llama-mtmd-cli into LOCALAPPDATA for this Windows host.

Some Windows volumes refuse to CreateProcess an unsigned binary for a
non-elevated server process (WinError 5). The model weights stay under the
models root (``NB_MODELS_DIR``, legacy ``G:/modle`` when present, otherwise
``<project>/models``); only this small runtime is mirrored to a user-local
directory where execution is allowed. Fixed paths only.

Build first (see docs/SPEC.md for the llama.cpp patch recipe), then run:
  python scripts/install_svg_cli.py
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


ROOT = models_root()
SOURCE_DIRS = (
    ROOT / "llama-svg",
    ROOT / "llama.cpp-src/llama.cpp-ce94c097bc2e6d8023728ce9f85de8247264d8b7/build/bin",
)
FILES = ("llama-mtmd-cli.exe", "libc++.dll", "libomp.dll", "libunwind.dll")


def main() -> int:
    local_app_data = os.getenv("LOCALAPPDATA")
    if not local_app_data:
        print("LOCALAPPDATA is not set", file=sys.stderr)
        return 2
    source = next((folder for folder in SOURCE_DIRS if (folder / FILES[0]).is_file()), None)
    if source is None:
        print("llama-mtmd-cli.exe not found; build it first", file=sys.stderr)
        return 1
    destination = Path(local_app_data) / "NanoBanana3" / "llama-svg"
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for name in FILES:
        item = source / name
        if not item.is_file():
            print(f"missing: {item}", file=sys.stderr)
            continue
        shutil.copy2(item, destination / name)
        copied.append(name)
    print(f"source={source}")
    print(f"destination={destination}")
    print("copied=" + ",".join(copied))
    return 0 if FILES[0] in copied else 1


if __name__ == "__main__":
    raise SystemExit(main())
