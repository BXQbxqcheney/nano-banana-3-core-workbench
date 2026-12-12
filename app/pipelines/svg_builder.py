"""Layered SVG builder: embedded raster layers + live editable text.

Objects/background are embedded as base64 PNG plates (faithful to NB3's layered
SVG approach); OCR text becomes real <text> elements. An optional vtracer path
can vectorize simple object plates, and an Unlimited-SVG hook is reserved for
when its weights are installed.
"""

from __future__ import annotations

import base64
import io
import re
from typing import Any
from xml.sax.saxutils import escape

import numpy as np
from defusedxml import ElementTree
from PIL import Image


def _png_data_uri(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _text_color(image: Image.Image, box: list[int]) -> str:
    x1, y1, x2, y2 = box
    crop = np.array(image.crop((x1, y1, x2, y2)).convert("RGB"))
    if crop.size == 0:
        return "#171717"
    if crop.shape[0] < 4 or crop.shape[1] < 4:
        pixels = crop.reshape(-1, 3).astype(np.float32)
        border = pixels
    else:
        border = np.concatenate(
            [
                crop[:2].reshape(-1, 3),
                crop[-2:].reshape(-1, 3),
                crop[:, :2].reshape(-1, 3),
                crop[:, -2:].reshape(-1, 3),
            ]
        ).astype(np.float32)
        pixels = crop.reshape(-1, 3).astype(np.float32)
    background = np.median(border, axis=0) if border.size else np.array([255, 255, 255], np.float32)
    distance = np.linalg.norm(pixels - background, axis=1)
    fallback = "#171717"
    for percentile in (50, 75, 90):
        threshold = max(12.0, float(np.percentile(distance, percentile)))
        chosen = pixels[distance >= threshold]
        if chosen.shape[0] < 8:
            continue
        quantized = (chosen // 16).astype(np.int32)
        keys = quantized[:, 0] * 256 + quantized[:, 1] * 16 + quantized[:, 2]
        values, counts = np.unique(keys, return_counts=True)
        modal = chosen[keys == values[int(np.argmax(counts))]]
        color = modal.mean(axis=0).astype(int)
        fallback = "#%02x%02x%02x" % (int(color[0]), int(color[1]), int(color[2]))
        if float(np.linalg.norm(color.astype(np.float32) - background)) > 20:
            return fallback
    return fallback


def _safe_inner_svg(svg_text: str) -> str:
    if len(svg_text.encode("utf-8")) > 20_000_000:
        raise ValueError("SVG too large")
    if "<!DOCTYPE" in svg_text or "<!ENTITY" in svg_text:
        raise ValueError("unsafe XML")
    ElementTree.fromstring(svg_text)
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", svg_text)
    body = re.sub(r"^<svg\b[^>]*>", "", body, count=1)
    body = re.sub(r"</svg>\s*$", "", body, count=1)
    if re.search(r"<script\b|foreignObject|\son\w+\s*=|javascript:", body, re.IGNORECASE):
        raise ValueError("unsafe SVG content")
    return body


def build_layered_svg(
    image: Image.Image,
    layers: list[dict[str, Any]],
    object_svgs: dict[int, str] | None = None,
) -> tuple[str, Image.Image]:
    width, height = image.size
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        "<defs></defs>",
    ]
    order = 0
    text_parts: list[str] = []
    for layer in layers:
        if layer["kind"] == "background":
            parts.append(
                f'<g id="layer-{order}" data-kind="background"><image href="{_png_data_uri(layer["image"])}" '
                f'x="0" y="0" width="{width}" height="{height}"/></g>'
            )
        elif layer["kind"] == "object":
            inner = ""
            if object_svgs and order in object_svgs:
                try:
                    inner = _safe_inner_svg(object_svgs[order])
                except Exception:
                    inner = ""
            if inner:
                parts.append(
                    f'<g id="layer-{order}" data-kind="object" data-name="{escape(str(layer["name"]))}">'
                    f"{inner}</g>"
                )
            else:
                parts.append(
                    f'<g id="layer-{order}" data-kind="object" data-name="{escape(str(layer["name"]))}">'
                    f'<image href="{_png_data_uri(layer["image"])}" x="0" y="0" width="{width}" height="{height}"/></g>'
                )
        elif layer["kind"] == "text":
            x1, y1, x2, y2 = [int(v) for v in layer["bbox"]]
            box_height = max(8, y2 - y1)
            font_size = max(8, int(box_height * 0.82))
            baseline = int(y2 - box_height * 0.12)
            fill = _text_color(image, [x1, y1, x2, y2])
            text_parts.append(
                f'<text id="text-{len(text_parts)}" x="{x1}" y="{baseline}" '
                f'font-family="Arial, Helvetica, sans-serif" font-size="{font_size}" fill="{fill}">'
                f"{escape(str(layer.get('text') or layer['name']))}</text>"
            )
        order += 1
    if text_parts:
        parts.append('<g id="layer-text" data-kind="text">' + "".join(text_parts) + "</g>")
    parts.append("</svg>")
    preview = image.copy()
    return "\n".join(parts), preview
