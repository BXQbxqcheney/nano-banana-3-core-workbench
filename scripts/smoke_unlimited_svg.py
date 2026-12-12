"""Standalone smoke test for Baidu Unlimited-SVG on G:/modle.

The backend prefers the official Q4_K_M GGUF through the patched
llama-mtmd-cli, and falls back to BF16 Transformers only on larger GPUs.

Run from the project root:
  python -I scripts/smoke_unlimited_svg.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.pipelines.unlimited_svg import UnlimitedSVGBackend

OUT = Path("data/unlimited_svg_test.svg")
INPUT = Path("data/unlimited_svg_input.png")


def main() -> int:
    image = Image.new("RGB", (512, 512), (245, 240, 230))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((72, 72, 440, 440), radius=48, fill=(35, 90, 200))
    draw.ellipse((176, 176, 336, 336), fill=(255, 220, 80))
    INPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(INPUT)

    backend = UnlimitedSVGBackend()
    print("available", backend.available())
    started = time.time()
    svg = backend.generate(image)
    OUT.write_text(svg, encoding="utf-8")
    print(
        "engine",
        backend.engine,
        "svg_chars",
        len(svg),
        "seconds",
        round(time.time() - started, 1),
    )
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
