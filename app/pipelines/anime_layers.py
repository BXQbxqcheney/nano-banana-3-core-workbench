"""See-through anime layer decomposition (optional, separate environment).

The official pipeline runs in an isolated Python venv because it pins
torch 2.8/cu128, transformers 5 and diffusers 0.37. This backend invokes it as
a fixed subprocess, then converts the optimized PNG+JSON parts into the same
layer dict shape used by the photo pipeline.

Weights and code stay under G:/modle/see-through; the venv lives in
LOCALAPPDATA because Windows may refuse to execute a venv Python stored on G:.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from ..model_paths import (
    see_through_code_dir,
    see_through_hf_cache,
    see_through_layerdiff_dir,
    see_through_marigold_dir,
    see_through_python,
)

TMP_DIR = Path(__file__).resolve().parents[2] / "data" / "tmp" / "see_through"
PROGRESS = Callable[[str, float, str], None]
TAG_ORDER = [
    "back hair",
    "hairb",
    "tail",
    "wings",
    "objects",
    "bottomwear",
    "legwear",
    "footwear",
    "topwear",
    "handwear",
    "neckwear",
    "neck",
    "head",
    "ears",
    "earwear",
    "face",
    "eyebrow",
    "eyewhite",
    "irides",
    "eyelash",
    "nose",
    "mouth",
    "eyewear",
    "headwear",
    "front hair",
    "hairf",
]


class AnimeLayersError(RuntimeError):
    pass


def _tag_rank(tag: str) -> tuple[int, str]:
    try:
        return TAG_ORDER.index(tag), tag
    except ValueError:
        return len(TAG_ORDER), tag


class AnimeLayersBackend:
    def __init__(self) -> None:
        self.engine = "see-through"

    def available(self) -> bool:
        return (
            see_through_python().is_file()
            and (see_through_code_dir() / "inference" / "scripts" / "inference_psd_quantized.py").is_file()
            and (see_through_layerdiff_dir() / "model_index.json").is_file()
            and (see_through_marigold_dir() / "model_index.json").is_file()
        )

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        cache = str(see_through_hf_cache())
        env.update(
            {
                "HF_HOME": cache,
                "HF_HUB_CACHE": str(Path(cache) / "hub"),
                "TRANSFORMERS_CACHE": str(Path(cache) / "hub"),
                "PYTHONPATH": str(see_through_code_dir()),
                "CUDA_VISIBLE_DEVICES": "0",
            }
        )
        return env

    def decompose(
        self,
        image: Image.Image,
        resolution: int = 768,
        steps: int = 20,
        progress: PROGRESS | None = None,
    ) -> dict[str, Any]:
        if not self.available():
            raise AnimeLayersError("See-through 环境未安装（venv 或代码缺失）")
        code_dir = see_through_code_dir()
        script = code_dir / "inference" / "scripts" / "inference_psd_quantized.py"
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        job = TMP_DIR / uuid.uuid4().hex
        job.mkdir(parents=True, exist_ok=True)
        source = job / "source.png"
        image.convert("RGB").save(source)
        save_dir = job / "out"
        command = [
            str(see_through_python()),
            str(script),
            "--srcp",
            str(source),
            "--save_dir",
            str(save_dir),
            "--resolution",
            str(resolution),
            "--resolution_depth",
            str(min(resolution, 640)),
            "--num_inference_steps",
            str(steps),
            "--repo_id_layerdiff",
            str(see_through_layerdiff_dir()),
            "--repo_id_depth",
            str(see_through_marigold_dir()),
            "--quant_mode",
            "nf4",
            "--cpu_offload",
            "--skip_depth",
        ]
        if progress:
            progress("see-through", 0.1, "See-through 动漫分层推理（NF4/CPU offload）")
        started = time.time()
        try:
            completed = subprocess.run(
                command,
                cwd=str(code_dir),
                env=self._env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=1800,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AnimeLayersError("See-through 推理超时") from exc
        except OSError as exc:
            raise AnimeLayersError(f"See-through 启动失败：{exc}") from exc
        warnings: list[str] = []
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip().splitlines()[-3:]
            warnings.append("See-through 后处理未完成：" + " | ".join(detail))
        if progress:
            progress("see-through", 0.9, "读取 See-through 图层")

        optimized = save_dir / Path(source).stem / "optimized"
        parts: list[dict[str, Any]] = []
        if optimized.is_dir():
            for meta_path in optimized.glob("*.json"):
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                tag = str(meta.get("tag") or meta_path.stem)
                png_path = optimized / f"{tag}.png"
                if not png_path.is_file() or not meta.get("xyxy"):
                    continue
                parts.append({"tag": tag, "meta": meta, "png": png_path})
        if not parts:
            raw_dir = save_dir / Path(source).stem
            for png_path in sorted(raw_dir.glob("*.png")):
                tag = png_path.stem
                if tag.startswith("src_") or tag.endswith("_depth") or tag in ("reconstruction", "src_img"):
                    continue
                try:
                    cutout = Image.open(png_path).convert("RGBA")
                except Exception:  # noqa: BLE001
                    continue
                bbox = cutout.getchannel("A").getbbox()
                if bbox is None:
                    continue
                parts.append({"tag": tag, "raw": True, "png": png_path, "meta": {"xyxy": bbox}})
        if not parts:
            raise AnimeLayersError("See-through 没有可读取的图层 PNG/JSON")

        width, height = image.size
        square = max(width, height)
        scale = square / float(resolution)
        pad_x = (square - width) / 2.0
        pad_y = (square - height) / 2.0
        layers: list[dict[str, Any]] = []
        composite = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        for part in sorted(parts, key=lambda item: _tag_rank(item["tag"])):
            if part.get("raw"):
                cutout = Image.open(part["png"]).convert("RGBA").resize(
                    (int(square), int(square)), Image.Resampling.LANCZOS
                )
                full = cutout.crop(
                    (int(pad_x), int(pad_y), int(pad_x) + width, int(pad_y) + height)
                )
                bbox = full.getchannel("A").getbbox()
                if bbox is None:
                    continue
                bx1, by1, bx2, by2 = bbox
                layers.append(
                    {
                        "name": part["tag"],
                        "kind": "object",
                        "image": full,
                        "bbox": [bx1, by1, bx2, by2],
                        "score": 1.0,
                    }
                )
                composite.alpha_composite(full)
                continue
            x1, y1, x2, y2 = [float(value) for value in part["meta"]["xyxy"]]
            bx1 = int(round(x1 * scale - pad_x))
            by1 = int(round(y1 * scale - pad_y))
            bx2 = int(round(x2 * scale - pad_x))
            by2 = int(round(y2 * scale - pad_y))
            bx1, by1 = max(0, bx1), max(0, by1)
            bx2, by2 = min(width, bx2), min(height, by2)
            if bx2 <= bx1 or by2 <= by1:
                continue
            cutout = Image.open(part["png"]).convert("RGBA")
            if cutout.size != (bx2 - bx1, by2 - by1):
                cutout = cutout.resize((bx2 - bx1, by2 - by1), Image.Resampling.LANCZOS)
            full = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            full.alpha_composite(cutout, (bx1, by1))
            layers.append(
                {
                    "name": part["tag"],
                    "kind": "object",
                    "image": full,
                    "bbox": [bx1, by1, bx2, by2],
                    "score": 1.0,
                }
            )
            composite.alpha_composite(full)
        if not layers:
            raise AnimeLayersError("See-through 图层坐标全部越界")
        background = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        return {
            "background": background,
            "layers": layers,
            "composite": composite,
            "meta": {
                "engine": "see-through",
                "model": "seethroughv0.0.2_layerdiff3d_nf4",
                "resolution": resolution,
                "steps": steps,
                "layer_count": len(layers),
                "tags": [layer["name"] for layer in layers],
                "seconds": round(time.time() - started, 1),
                "warnings": warnings,
            },
        }
