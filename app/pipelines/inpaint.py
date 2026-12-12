"""Background inpainting for layer decomposition.

Uses a fast uniform-fill path when the ring around the hole is flat (posters,
product shots), and LaMa ONNX (Apache-2.0 weights, CPU) for textured scenes.
Falls back to OpenCV NS if the ONNX model is unavailable.
"""

from __future__ import annotations

import threading

import cv2
import numpy as np

from ..model_paths import lama_model


class InpaintBackend:
    def __init__(self) -> None:
        self._session = None
        self._lock = threading.Lock()
        self.engine = "opencv"

    def available(self) -> bool:
        return lama_model().is_file()

    def _load(self) -> None:
        if self._session is not None:
            return
        if not self.available():
            raise RuntimeError("LaMa ONNX 权重未下载")
        import onnxruntime as ort

        self._session = ort.InferenceSession(
            str(lama_model()), providers=["CPUExecutionProvider"]
        )

    @staticmethod
    def _uniform_fill(image: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, bool]:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
        ring = cv2.dilate(mask, kernel) & ~cv2.dilate(mask, np.ones((5, 5), np.uint8))
        pixels = image[ring > 0]
        if len(pixels) < 200:
            return image, False
        median = np.median(pixels, axis=0)
        spread = float(np.max(np.std(pixels.astype(np.float32), axis=0)))
        if spread > 6.0:
            return image, False
        fill = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
        result = image.copy()
        result[fill > 0] = median.astype(np.uint8)
        return result, True

    def _lama(self, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
        self._load()
        height, width = image.shape[:2]
        resized = cv2.resize(image, (512, 512), interpolation=cv2.INTER_AREA)
        resized_mask = cv2.resize(mask, (512, 512), interpolation=cv2.INTER_NEAREST)
        image_input = (
            resized.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        )
        mask_input = (resized_mask > 0).astype(np.float32)[None, None]
        output = self._session.run(
            None, {"image": image_input, "mask": mask_input}
        )[0][0]
        output = np.clip(output.transpose(1, 2, 0), 0, 255).astype(np.uint8)
        restored = cv2.resize(output, (width, height), interpolation=cv2.INTER_LANCZOS4)
        result = image.copy()
        result[mask > 0] = restored[mask > 0]
        return result

    @staticmethod
    def _edge_fill(image: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Fill a hole by interpolating from the nearest background left/right,
        then top/bottom. Works well for portraits/product shots on gradients."""
        height, width = image.shape[:2]
        hole = mask > 0
        source = image.astype(np.float32)
        result = source.copy()
        filled = np.zeros((height, width), dtype=bool)
        for y in range(height):
            known = ~hole[y]
            if known.sum() < 2:
                continue
            xs = np.flatnonzero(known)
            target = hole[y]
            for channel in range(3):
                line = np.interp(np.arange(width), xs, source[y, xs, channel])
                result[y, target, channel] = line[target]
            filled[y, target] = True
        rows = np.arange(height)
        for x in range(width):
            remaining = hole[:, x] & ~filled[:, x]
            if not remaining.any():
                continue
            known = ~hole[:, x]
            if known.sum() < 2:
                continue
            ys = np.flatnonzero(known)
            for channel in range(3):
                line = np.interp(rows, ys, source[ys, x, channel])
                result[remaining, x, channel] = line[remaining]
            filled[remaining, x] = True
        return np.clip(result, 0, 255).astype(np.uint8)

    def inpaint(self, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
        hole = np.where(mask > 127, 255, 0).astype(np.uint8)
        if not np.any(hole):
            return image
        filled, uniform = self._uniform_fill(image, hole)
        if uniform:
            self.engine = "uniform"
            return filled
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
        ring = cv2.dilate(hole, kernel) & ~cv2.dilate(hole, np.ones((5, 5), np.uint8))
        ring_pixels = image[ring > 0]
        spread = (
            float(np.max(np.std(ring_pixels.astype(np.float32), axis=0)))
            if len(ring_pixels) >= 200
            else 255.0
        )
        if spread <= 15.0 and float(np.mean(hole > 0)) >= 0.005:
            self.engine = "edge"
            work = cv2.dilate(hole, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
            return self._edge_fill(image, work)
        work = cv2.dilate(hole, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
        if self.available():
            with self._lock:
                try:
                    self.engine = "lama"
                    return self._lama(image, work)
                except Exception:  # noqa: BLE001 - optional model, fall back
                    self._session = None
        self.engine = "opencv"
        return cv2.inpaint(image, work, 3, cv2.INPAINT_NS)
