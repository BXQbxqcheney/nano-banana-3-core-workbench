"""SAM (ViT-B) point-prompt segmentation backend.

Used by F05 object-level selection: a click on the canvas produces a binary
mask, which then feeds the existing region-edit/composite pipeline.
Weights live in ``models/sam-vit-base`` (Apache-2.0, ModelScope mirror).
"""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import SamModel, SamProcessor

from ..model_paths import sam_dir

MODEL_DIR = sam_dir()


class SegmentationBackend:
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
            raise RuntimeError("SAM 权重未下载（models/sam-vit-base/model.safetensors）")
        self._model = SamModel.from_pretrained(str(MODEL_DIR), local_files_only=True).eval().to(self.device)
        self._processor = SamProcessor.from_pretrained(str(MODEL_DIR), local_files_only=True)

    def _predict(self, image: Image.Image, **prompts: object) -> Image.Image:
        with self._lock:
            self._load()
            rgb = image.convert("RGB")
            inputs = self._processor(images=rgb, return_tensors="pt", **prompts).to(self.device)
            with torch.no_grad():
                outputs = self._model(**inputs, multimask_output=False)
            masks = self._processor.image_processor.post_process_masks(
                outputs.pred_masks.cpu(),
                inputs["original_sizes"].cpu(),
                inputs["reshaped_input_sizes"].cpu(),
            )
            mask = masks[0][0][0].numpy().astype(np.uint8) * 255
            return Image.fromarray(mask, "L")

    def predict(self, image: Image.Image, points: list[list[float]]) -> Image.Image:
        """Return a full-canvas binary mask (L, 0/255) for the given positive points."""
        if not points:
            raise ValueError("至少需要一个点")
        return self._predict(image, input_points=[points])

    def predict_box(self, image: Image.Image, box: list[float]) -> Image.Image:
        """Return a full-canvas binary mask for a box prompt [x1, y1, x2, y2]."""
        if len(box) != 4:
            raise ValueError("box 必须是 [x1, y1, x2, y2]")
        return self._predict(image, input_boxes=[[box]])
