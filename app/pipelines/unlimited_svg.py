"""Official Baidu Unlimited-SVG backend (image-to-SVG).

Preferred runtime on the 8GB target is the official model's Q4_K_M GGUF
(baidu/Unlimited-SVG) running through a patched llama.cpp ``llama-mtmd-cli``.
The BF16 Transformers path is kept as a fallback for larger GPUs. Callers treat
failures as optional and fall back to embedded raster layers.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import xml.etree.ElementTree as StdET
from pathlib import Path
from tempfile import TemporaryDirectory

from defusedxml import ElementTree
from PIL import Image, ImageOps

from ..model_paths import svg_cli_candidates, unlimited_svg_dir, unlimited_svg_q4_dir

TMP_DIR = Path(__file__).resolve().parents[2] / "data" / "tmp"
MAX_SVG_BYTES = 20_000_000
CLI_TIMEOUT_SECONDS = 900


def _q4_model_path() -> Path:
    return Path(unlimited_svg_q4_dir(), "Unlimited-SVG-Q4_K_M.gguf")


def _q4_mmproj_path() -> Path:
    return Path(unlimited_svg_q4_dir(), "mmproj-Unlimited-SVG-BF16.gguf")


class UnlimitedSVGError(RuntimeError):
    pass


def _prepare_image(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return ImageOps.pad(
        ImageOps.exif_transpose(white),
        (2048, 2048),
        method=Image.Resampling.BICUBIC,
        color=(127, 127, 127),
    )


def _validate_svg(raw: str) -> str:
    match = re.search(r"<svg\b.*?</svg>", raw or "", re.DOTALL)
    if match is None:
        raise UnlimitedSVGError("Unlimited-SVG 没有返回完整 SVG")
    svg = match.group()
    if len(svg.encode("utf-8")) > MAX_SVG_BYTES or "<!DOCTYPE" in svg or "<!ENTITY" in svg:
        raise UnlimitedSVGError("Unlimited-SVG 输出过大或包含不安全 XML")
    if re.search(r"<script\b|foreignObject|\son\w+\s*=|javascript:", svg, re.IGNORECASE):
        raise UnlimitedSVGError("Unlimited-SVG 输出包含不安全内容")
    ElementTree.fromstring(svg)
    return svg


def _prepare_object(image: Image.Image) -> tuple[Image.Image, tuple[float, float, float] | None]:
    """Crop a transparent object layer to a square and remember its placement.

    The model expects a 2048 square; feeding it a full canvas with a small
    object wastes resolution. We crop around the alpha bbox (with margin),
    flatten on white, and return the translate/scale needed to put the vector
    back where the raster object was.
    """
    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    if bbox is None:
        return _prepare_image(image), None
    x1, y1, x2, y2 = bbox
    width, height = x2 - x1, y2 - y1
    if width < 2 or height < 2:
        return _prepare_image(image), None
    margin = max(8, int(max(width, height) * 0.08))
    side = max(width, height) + 2 * margin
    center_x, center_y = (x1 + x2) / 2, (y1 + y2) / 2
    x0 = int(round(center_x - side / 2))
    y0 = int(round(center_y - side / 2))
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(white, (-x0, -y0))
    prepared = ImageOps.pad(
        canvas,
        (2048, 2048),
        method=Image.Resampling.BICUBIC,
        color=(127, 127, 127),
    )
    return prepared, (float(x0), float(y0), float(side))


def _is_background_element(element: StdET.Element, canvas_size: float) -> bool:
    name = element.tag.rsplit("}", 1)[-1]
    element_id = (element.get("id") or "").lower()
    if element_id in {"background", "bg"} or element.get("data-kind") == "background":
        return True
    fill = (element.get("fill") or "").strip().lower()
    if fill not in {"#fff", "#ffffff", "white"}:
        return False
    if name == "rect":
        try:
            width = float(re.sub(r"[^0-9.]", "", element.get("width") or "0"))
            height = float(re.sub(r"[^0-9.]", "", element.get("height") or "0"))
        except ValueError:
            return False
        return width >= canvas_size * 0.95 and height >= canvas_size * 0.95
    if name == "path":
        path = (element.get("d") or "").replace(" ", "").upper()
        return path.startswith("M00H") and "V" in path and "H0" in path
    return False


def _place_object_svg(svg: str, placement: tuple[float, float, float]) -> str:
    """Strip the model's white backdrop and place vectors at the layer bbox."""
    root = ElementTree.fromstring(svg)
    view_box = root.get("viewBox") or ""
    parts = [item for item in re.split(r"[\s,]+", view_box.strip()) if item]
    if len(parts) >= 4:
        try:
            canvas_size = float(parts[2])
        except ValueError:
            canvas_size = 1024.0
    else:
        canvas_size = 1024.0
    for parent in list(root.iter()):
        for child in list(parent):
            if _is_background_element(child, canvas_size):
                parent.remove(child)
    if len(root) == 0:
        raise UnlimitedSVGError("Unlimited-SVG 只返回了背景，未得到对象矢量")
    StdET.register_namespace("", "http://www.w3.org/2000/svg")
    body = "".join(StdET.tostring(child, encoding="unicode") for child in root)
    x0, y0, side = placement
    scale = side / canvas_size
    wrapped = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {canvas_size:g} {canvas_size:g}">'
        f'<g transform="translate({x0:.2f},{y0:.2f}) scale({scale:.6f})">{body}</g></svg>'
    )
    return _validate_svg(wrapped)


class UnlimitedSVGBackend:
    def __init__(self) -> None:
        self.engine = "unlimited-svg-q4"
        self._lock = threading.Lock()
        self._cli: Path | None = None

    def available(self) -> bool:
        return self._q4_available() or self._official_available()

    def _q4_available(self) -> bool:
        return (
            _q4_model_path().is_file()
            and _q4_mmproj_path().is_file()
            and any(candidate.is_file() for candidate in svg_cli_candidates())
        )

    def _official_available(self) -> bool:
        official_dir = unlimited_svg_dir()
        return official_dir.is_dir() and (official_dir / "model-00001-of-000001.safetensors").is_file()

    def generate(self, image: Image.Image) -> str:
        with self._lock:
            if self._q4_available():
                self.engine = "unlimited-svg-q4"
                return self._generate_q4(image)
            self.engine = "unlimited-svg-bf16"
            return self._generate_official(image)

    def _generate_q4(self, image: Image.Image) -> str:
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=str(TMP_DIR)) as directory:
            prepared = Path(directory) / "input.png"
            prepared_image, placement = _prepare_object(image)
            prepared_image.save(prepared)
            threads = str(max(1, min(16, os.cpu_count() or 4)))
            launch_errors: list[str] = []
            completed = None
            candidates = ([self._cli] if self._cli else []) + [
                candidate for candidate in svg_cli_candidates() if candidate != self._cli
            ]
            for cli in candidates:
                if not cli.is_file():
                    continue
                command = [
                    str(cli),
                    "-m",
                    str(_q4_model_path()),
                    "--mmproj",
                    str(_q4_mmproj_path()),
                    "--image",
                    str(prepared),
                    "-p",
                    " SVG:",
                    "--chat-template",
                    "deepseek-ocr",
                    "--temp",
                    "0",
                    "-n",
                    "16384",
                    "-c",
                    "32768",
                    "--flash-attn",
                    "off",
                    "-t",
                    threads,
                    "-ngl",
                    "0",
                ]
                try:
                    completed = subprocess.run(
                        command,
                        cwd=str(cli.parent),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=CLI_TIMEOUT_SECONDS,
                        check=False,
                    )
                    self._cli = cli
                    break
                except subprocess.TimeoutExpired as exc:
                    raise UnlimitedSVGError("Unlimited-SVG Q4 推理超时") from exc
                except OSError as exc:
                    launch_errors.append(f"{cli}: {exc}")
        if completed is None:
            raise UnlimitedSVGError("Unlimited-SVG Q4 启动失败：" + " | ".join(launch_errors))
        if completed.returncode != 0:
            detail = (completed.stderr or "").strip().splitlines()[-3:]
            raise UnlimitedSVGError("Unlimited-SVG Q4 推理失败：" + " | ".join(detail))
        svg = _validate_svg(completed.stdout)
        return _place_object_svg(svg, placement) if placement else svg

    def _generate_official(self, image: Image.Image) -> str:
        if not self._official_available():
            raise UnlimitedSVGError("Unlimited-SVG 权重与 Q4 CLI 均未安装")
        import torch
        from safetensors import safe_open
        from safetensors.torch import load_file
        from transformers import AutoModel, AutoTokenizer

        official_dir = unlimited_svg_dir()
        tokenizer = AutoTokenizer.from_pretrained(str(official_dir), trust_remote_code=True)
        options = {"low_cpu_mem_usage": True}
        weights = list(official_dir.glob("model*.safetensors"))
        if len(weights) == 1:
            with safe_open(weights[0], framework="pt", device="cpu") as shard:
                metadata = shard.metadata()
            if metadata is None:
                options = {"low_cpu_mem_usage": False, "state_dict": load_file(weights[0])}
        try:
            model = AutoModel.from_pretrained(
                str(official_dir),
                trust_remote_code=True,
                use_safetensors=True,
                torch_dtype=torch.bfloat16,
                attn_implementation="eager",
                **options,
            ).eval()
            model = model.cuda()
        except torch.cuda.OutOfMemoryError as exc:
            torch.cuda.empty_cache()
            raise UnlimitedSVGError("Unlimited-SVG 在 8GB 显存上 OOM；建议使用 Q4 GGUF") from exc
        except Exception as exc:  # noqa: BLE001
            raise UnlimitedSVGError(f"Unlimited-SVG 加载失败：{type(exc).__name__}: {exc}") from exc
        original_generate = model.generate

        def generate(*args, **kwargs):
            kwargs.pop("temperature", None)
            kwargs.update(max_new_tokens=30000, no_repeat_ngram_size=0, do_sample=False, repetition_penalty=1)
            return original_generate(*args, **kwargs)

        model.generate = generate
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=str(TMP_DIR)) as directory:
            prepared = Path(directory) / "input.png"
            prepared_image, placement = _prepare_object(image)
            prepared_image.save(prepared)
            try:
                with torch.inference_mode():
                    raw = model.infer(
                        tokenizer,
                        prompt="<image> SVG:",
                        image_file=str(prepared),
                        output_path=directory,
                        base_size=2048,
                        image_size=2048,
                        crop_mode=False,
                        eval_mode=True,
                    )
            except torch.cuda.OutOfMemoryError as exc:
                torch.cuda.empty_cache()
                raise UnlimitedSVGError("Unlimited-SVG 推理 OOM") from exc
        svg = _validate_svg(raw)
        return _place_object_svg(svg, placement) if placement else svg
