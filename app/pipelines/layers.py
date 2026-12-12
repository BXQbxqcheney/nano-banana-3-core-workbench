"""Photo layer decomposition: detect -> SAM masks -> cutouts + inpainted background + OCR text layers."""

from __future__ import annotations

import threading
from typing import Any, Callable

import numpy as np
from PIL import Image

from .detection import DetectionBackend
from .inpaint import InpaintBackend
from .ocr import OcrBackend
from .segmentation import SegmentationBackend

Progress = Callable[[str, float, str], None]


class LayerDecomposeBackend:
    def __init__(
        self,
        detector: DetectionBackend | None = None,
        segmenter: SegmentationBackend | None = None,
        ocr: OcrBackend | None = None,
        inpainter: InpaintBackend | None = None,
    ) -> None:
        self.detector = detector or DetectionBackend()
        self.segmenter = segmenter or SegmentationBackend()
        self.ocr = ocr or OcrBackend()
        self.inpainter = inpainter or InpaintBackend()
        self._lock = threading.Lock()

    def decompose(
        self,
        image: Image.Image,
        objects: list[str],
        max_layers: int = 6,
        text_layers: bool = True,
        progress: Progress | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            rgb = image.convert("RGB")
            background = np.array(rgb).copy()
            layers: list[dict[str, Any]] = []
            inpaint_engines: list[str] = []
            object_holes: list[np.ndarray] = []
            text_holes: list[np.ndarray] = []
            detections = []
            if objects:
                prompt = ". ".join([item.strip() for item in objects if item.strip()]) + "."
                if progress:
                    progress("detect", 0.1, "GroundingDINO 检测对象")
                detections = self.detector.detect(rgb, prompt)
            detections = sorted(detections, key=lambda item: item.get("score", 0), reverse=True)[: max(1, max_layers)]
            for index, detection in enumerate(detections):
                if progress:
                    progress("segment", 0.2 + 0.5 * index / max(1, len(detections)), f"分割 {detection['label']}")
                mask = self.segmenter.predict_box(rgb, detection["box"])
                mask_np = np.array(mask)
                layer = rgb.convert("RGBA")
                layer.putalpha(mask)
                layers.append(
                    {
                        "name": detection["label"],
                        "kind": "object",
                        "image": layer,
                        "bbox": [round(float(x), 1) for x in detection["box"]],
                        "score": round(float(detection.get("score", 0)), 3),
                    }
                )
                object_holes.append(mask_np)

            if object_holes:
                if progress:
                    progress("inpaint", 0.72, "背景补全（对象合并蒙版）")
                union = np.max(object_holes, axis=0)
                background = self.inpainter.inpaint(background, union)
                inpaint_engines.append(self.inpainter.engine)

            text_items: list[dict[str, Any]] = []
            if text_layers:
                if progress:
                    progress("ocr", 0.75, "RapidOCR 检测文字")
                text_items = self.ocr.detect(rgb)
            for index, item in enumerate(text_items[:8]):
                x1, y1, x2, y2 = [int(round(v)) for v in item["box"]]
                pad = 4
                x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
                x2, y2 = min(rgb.width, x2 + pad), min(rgb.height, y2 + pad)
                if x2 <= x1 or y2 <= y1:
                    continue
                crop = rgb.crop((x1, y1, x2, y2)).convert("RGBA")
                layers.append(
                    {
                        "name": item["text"],
                        "kind": "text",
                        "image": crop,
                        "bbox": [x1, y1, x2, y2],
                        "score": round(float(item["score"]), 3),
                        "text": item["text"],
                    }
                )
                mask = np.zeros((rgb.height, rgb.width), dtype=np.uint8)
                mask[y1:y2, x1:x2] = 255
                text_holes.append(mask)
                background = self.inpainter.inpaint(background, mask)
                inpaint_engines.append(self.inpainter.engine)

            background_image = Image.fromarray(background, "RGB")
            composite = background_image.copy()
            for layer in layers:
                if layer["kind"] == "object":
                    composite.paste(layer["image"], (0, 0), layer["image"])
                else:
                    x1, y1, _, _ = layer["bbox"]
                    composite.paste(layer["image"], (x1, y1), layer["image"])
            if progress:
                progress("compose", 0.95, "组装图层")
            all_holes = object_holes + text_holes
            inpaint_mask = Image.fromarray(np.max(all_holes, axis=0)) if all_holes else None
            return {
                "background": background_image,
                "layers": layers,
                "composite": composite,
                "inpaint_mask": inpaint_mask,
                "meta": {
                    "objects": [layer["name"] for layer in layers if layer["kind"] == "object"],
                    "texts": [layer["text"] for layer in layers if layer["kind"] == "text"],
                    "layer_count": len(layers) + 1,
                    "background_inpaint": sorted(set(inpaint_engines)) or ["none"],
                },
            }
