"""RapidOCR text detection backend (Apache-2.0 ONNX runtime)."""

from __future__ import annotations

import re
import threading
from typing import Any

import numpy as np
from PIL import Image


def _normalize_text(text: str) -> str:
    """Restore a space at letter/digit boundaries that OCR commonly drops."""
    normalized = re.sub(r"(?<![A-Za-z])([A-Z]{4,})(\d)", r"\1 \2", text)
    normalized = re.sub(r"(\d)([A-Z]{4,})(?![A-Za-z])", r"\1 \2", normalized)
    return normalized


class OcrBackend:
    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        if self._engine is not None:
            return
        from rapidocr_onnxruntime import RapidOCR

        self._engine = RapidOCR()

    def detect(self, image: Image.Image, min_score: float = 0.5) -> list[dict[str, Any]]:
        with self._lock:
            self._load()
            result, _ = self._engine(np.array(image.convert("RGB")))
        items: list[dict[str, Any]] = []
        for raw in result or []:
            try:
                polygon, text, score = raw[0], str(raw[1]), float(raw[2])
            except (IndexError, TypeError, ValueError):
                continue
            text = _normalize_text(text)
            if score < min_score or not text.strip():
                continue
            xs = [float(point[0]) for point in polygon]
            ys = [float(point[1]) for point in polygon]
            items.append(
                {
                    "text": text,
                    "score": score,
                    "box": [min(xs), min(ys), max(xs), max(ys)],
                    "polygon": [[float(p[0]), float(p[1])] for p in polygon],
                }
            )
        return items
