"""Region edit: local mask -> provider edit -> local composite.

The provider may change pixels outside the requested region; the final image
always restores the original pixels where the final alpha is zero. This is the
contract used by F04/F05/F07 and the mask-diff test.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from PIL import Image


class RegionEditError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass
class RegionEditResult:
    edited: Image.Image
    composite: Image.Image
    mask_debug: Image.Image
    diff: Image.Image
    meta: dict[str, Any]


def _encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def _decode_png(data: bytes, size: tuple[int, int]) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as exc:  # noqa: BLE001
        raise RegionEditError("provider_bad_response", f"编辑结果无法解码：{type(exc).__name__}") from exc
    if image.size != size:
        image = image.convert("RGB").resize(size, Image.LANCZOS)
    return image.convert("RGB")


def _color_match(edited: np.ndarray, base: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Match the edited crop's Lab mean/std to the base inside the mask."""
    pixels = mask > 0
    if pixels.sum() < 32:
        return edited
    src = cv2.cvtColor(base, cv2.COLOR_RGB2LAB).astype(np.float32)
    dst = cv2.cvtColor(edited, cv2.COLOR_RGB2LAB).astype(np.float32)
    for channel in range(3):
        src_values = src[..., channel][pixels]
        dst_values = dst[..., channel][pixels]
        src_mean, src_std = float(src_values.mean()), float(src_values.std() or 1.0)
        dst_mean, dst_std = float(dst_values.mean()), float(dst_values.std() or 1.0)
        dst[..., channel] = (dst[..., channel] - dst_mean) * (src_std / dst_std) + src_mean
    matched = cv2.cvtColor(dst.astype(np.uint8), cv2.COLOR_LAB2RGB)
    return matched


def _match_background(edited: np.ndarray, base: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Shift the edited crop's dominant background color onto the base.

    Provider crops often return a pure-white background while the source has a
    warm/off-white paper. A pixel-level blend would show a rectangular seam.
    The median inside the mask is dominated by background, so applying its
    per-channel delta preserves text/object contrast and removes the seam.
    """
    pixels = mask > 127
    if pixels.sum() < 32:
        return edited
    base_median = np.median(base[pixels].reshape(-1, 3).astype(np.float32), axis=0)
    edited_median = np.median(edited[pixels].reshape(-1, 3).astype(np.float32), axis=0)
    shifted = edited.astype(np.float32) + (base_median - edited_median)
    return np.clip(shifted, 0, 255).astype(np.uint8)


def _alpha_from_mask(mask: np.ndarray, erode_px: int, feather_px: int) -> np.ndarray:
    alpha = np.where(mask > 127, 255, 0).astype(np.uint8)
    if erode_px > 0:
        kernel = np.ones((erode_px * 2 + 1, erode_px * 2 + 1), np.uint8)
        alpha = cv2.erode(alpha, kernel)
    if feather_px > 0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), feather_px)
    # Never allow feathering to bleed outside the user's original mask.
    alpha = np.where(mask > 127, alpha, 0).astype(np.uint8)
    return alpha


async def region_edit(
    provider: Any,
    base_image: Image.Image,
    mask_image: Image.Image,
    prompt: str,
    options: dict[str, Any] | None = None,
) -> RegionEditResult:
    options = options or {}
    base = base_image.convert("RGB")
    mask = mask_image.convert("L")
    if base.size != mask.size:
        raise RegionEditError("invalid_mask", f"蒙版尺寸 {mask.size} 与底图 {base.size} 不一致")
    base_np = np.array(base)
    mask_np = np.array(mask)
    if not np.any(mask_np > 127):
        raise RegionEditError("invalid_mask", "蒙版没有可编辑区域（全黑）")

    bbox = mask.getbbox() or (0, 0, base.width, base.height)
    crop_mode = bool(options.get("crop", False))
    provider_input = base
    provider_size = "1024x1024"
    crop_info: dict[str, Any] | None = None
    if crop_mode:
        pad = max(8, int(options.get("crop_padding", 16)))
        x1 = max(0, bbox[0] - pad)
        y1 = max(0, bbox[1] - pad)
        x2 = min(base.width, bbox[2] + pad)
        y2 = min(base.height, bbox[3] + pad)
        crop = base.crop((x1, y1, x2, y2))
        side = max(crop.width, crop.height)
        margin = max(16, int(side * 0.18))
        canvas_size = side + margin * 2
        corners = [
            base.getpixel((max(0, x1 - 2), max(0, y1 - 2))),
            base.getpixel((min(base.width - 1, x2 + 1), max(0, y1 - 2))),
            base.getpixel((max(0, x1 - 2), min(base.height - 1, y2 + 1))),
            base.getpixel((min(base.width - 1, x2 + 1), min(base.height - 1, y2 + 1))),
        ]
        bg = tuple(int(sum(pixel[index] for pixel in corners) / 4) for index in range(3))
        canvas = Image.new("RGB", (canvas_size, canvas_size), bg)
        offset = ((canvas_size - crop.width) // 2, (canvas_size - crop.height) // 2)
        canvas.paste(crop, offset)
        provider_input = canvas
        crop_info = {
            "bbox": (x1, y1, x2, y2),
            "offset": offset,
            "crop_size": crop.size,
            "canvas_size": canvas_size,
        }
    elif max(base.size) > 2048:
        scale = 2048 / max(base.size)
        provider_input = base.resize((max(1, int(base.width * scale)), max(1, int(base.height * scale))), Image.LANCZOS)
    try:
        result = await provider.edit(_encode_png(provider_input), prompt, size=provider_size)
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, RegionEditError):
            raise
        raise RegionEditError("provider_failed", f"{type(exc).__name__}: {exc}") from exc
    if crop_info:
        canvas_size = crop_info["canvas_size"]
        edited_square = _decode_png(result.image, (canvas_size, canvas_size))
        offset_x, offset_y = crop_info["offset"]
        crop_width, crop_height = crop_info["crop_size"]
        edited_crop = edited_square.crop((offset_x, offset_y, offset_x + crop_width, offset_y + crop_height))
        x1, y1, _, _ = crop_info["bbox"]
        edited = base.copy()
        edited.paste(edited_crop.resize((crop_width, crop_height), Image.LANCZOS), (x1, y1))
    else:
        edited = _decode_png(result.image, base.size)

    edited_np = np.array(edited)
    color_match = bool(options.get("color_match", False))
    if color_match:
        edited_np = _color_match(edited_np, base_np, mask_np)
    background_match = bool(options.get("background_match", False))
    if background_match:
        edited_np = _match_background(edited_np, base_np, mask_np)

    erode_px = max(0, int(options.get("erode_px", 3)))
    feather_px = max(0, int(options.get("feather_px", 3)))
    alpha = _alpha_from_mask(mask_np, erode_px, feather_px)
    a = (alpha.astype(np.float32) / 255.0)[..., None]
    blended = base_np.astype(np.float32) * (1.0 - a) + edited_np.astype(np.float32) * a
    # Exact restoration outside the user's mask (final alpha is zero there).
    composite_np = np.where((mask_np > 127)[..., None], blended, base_np.astype(np.float32))
    composite_np = np.clip(composite_np, 0, 255).astype(np.uint8)
    diff_np = np.abs(composite_np.astype(np.int16) - base_np.astype(np.int16)).astype(np.uint8)
    diff_np = np.where((mask_np > 127)[..., None], diff_np, 0)

    mask_debug = Image.fromarray(alpha, "L")
    return RegionEditResult(
        edited=edited,
        composite=Image.fromarray(composite_np, "RGB"),
        mask_debug=mask_debug,
        diff=Image.fromarray(diff_np, "RGB"),
        meta={
            "erode_px": erode_px,
            "feather_px": feather_px,
            "color_match": color_match,
            "background_match": background_match,
            "mask_area": int((mask_np > 127).sum()),
            "outside_diff_max": int(np.abs(composite_np.astype(np.int16) - base_np.astype(np.int16))[mask_np <= 127].max(initial=0)),
        },
    )
