"""GroundingDINO text-target detection backend.

Turns a prompt like "espresso machine. ceramic mug." into boxes, which are then
fed to SAM for masks. Weights live in ``models/grounding-dino-tiny``.
"""

from __future__ import annotations

import threading
from pathlib import Path

import torch
from PIL import Image
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

from ..model_paths import grounding_dir

MODEL_DIR = grounding_dir()


class DetectionBackend:
    def __init__(self, device: str | None = None) -> None:
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._model = None
        self._processor = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return MODEL_DIR.is_dir() and (MODEL_DIR / "model.safetensors").is_file()

    def _load(self) -> None:
        if self._model is not None:
            return
        if not self.available():
            raise RuntimeError("GroundingDINO 权重未下载（models/grounding-dino-tiny/model.safetensors）")
        self._processor = AutoProcessor.from_pretrained(str(MODEL_DIR), local_files_only=True)
        self._model = (
            AutoModelForZeroShotObjectDetection.from_pretrained(str(MODEL_DIR), local_files_only=True)
            .eval()
            .to(self.device)
        )

    def detect(self, image: Image.Image, text: str, box_threshold: float = 0.25) -> list[dict]:
        if not text.strip():
            return []
        with self._lock:
            self._load()
            rgb = image.convert("RGB")
            inputs = self._processor(images=rgb, text=text, return_tensors="pt").to(self.device)
            with torch.no_grad():
                outputs = self._model(**inputs)
            result = self._processor.post_process_grounded_object_detection(
                outputs,
                inputs.input_ids,
                box_threshold=box_threshold,
                text_threshold=0.2,
                target_sizes=[rgb.size[::-1]],
            )[0]
            boxes = result.get("boxes", [])
            labels = result.get("labels", [])
            scores = result.get("scores", [])
            detections: list[dict] = []
            for index in range(len(boxes)):
                box = [float(x) for x in boxes[index].tolist()]
                detections.append(
                    {
                        "label": str(labels[index]) if index < len(labels) else "object",
                        "box": box,
                        "score": float(scores[index]) if index < len(scores) else 0.0,
                    }
                )
            return detections
