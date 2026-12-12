"""Convert the official DSINE checkpoint to safetensors (safe tensor-only load).

The official ``dsine.pt`` is a PyTorch checkpoint. This script loads it with
``weights_only=True`` (tensors and primitives only) and writes a safetensors
file next to it, which the runtime prefers.

Run:
  python scripts/convert_dsine.py
"""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE = Path(r"G:/modle/dsine/checkpoints/exp001_cvpr2024/dsine.pt")
DEST = SOURCE.with_suffix(".safetensors")


def main() -> int:
    if not SOURCE.is_file():
        print(f"missing: {SOURCE}", file=sys.stderr)
        return 1
    import torch
    from safetensors.torch import save_file

    checkpoint = torch.load(str(SOURCE), map_location="cpu", weights_only=True)
    state = checkpoint.get("model", checkpoint) if isinstance(checkpoint, dict) else checkpoint
    tensors = {key: value.contiguous() for key, value in state.items()}
    save_file(tensors, str(DEST))
    print(f"source={SOURCE}")
    print(f"destination={DEST}")
    print(f"tensors={len(tensors)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
