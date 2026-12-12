"""BiRefNet matting backend (local, lazy-loaded).

Weights live in ``models/m000`` (the first manifest slot, BiRefNet General).
The model uses ``trust_remote_code=True`` because BiRefNet ships its own
architecture file; treat downloaded model code as untrusted and pin the source.
"""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torchvision import transforms
from transformers import AutoModelForImageSegmentation

from ..model_paths import birefnet_dir

MODEL_DIR = birefnet_dir()


class MattingBackend:
    def __init__(self, device: str | None = None, input_size: int = 1024) -> None:
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.input_size = input_size
        self._model = None
        self._lock = threading.Lock()
        self._transform = transforms.Compose(
            [
                transforms.Resize((input_size, input_size)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ]
        )

    def available(self) -> bool:
        return MODEL_DIR.is_dir() and (MODEL_DIR / "model.safetensors").is_file()

    def _load(self) -> None:
        if self._model is not None:
            return
        if not self.available():
            raise RuntimeError("BiRefNet 权重未下载（models/m000/model.safetensors）")
        self._model = (
            AutoModelForImageSegmentation.from_pretrained(
                str(MODEL_DIR), trust_remote_code=True, local_files_only=True
            )
            .eval()
            .to(self.device)
        )

    def predict(self, image: Image.Image) -> Image.Image:
        """Return an RGBA image with a BiRefNet alpha channel."""
        with self._lock:
            self._load()
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            original_size = rgb.size
            tensor = self._transform(rgb).unsqueeze(0).to(self.device)
            with torch.no_grad():
                output = self._model(tensor)
            prediction = output[-1] if isinstance(output, (list, tuple)) else output
            alpha = prediction[0].sigmoid().cpu().permute(1, 2, 0).numpy()[..., 0]
            alpha_image = Image.fromarray((alpha * 255).astype(np.uint8), "L").resize(
                original_size, Image.LANCZOS
            )
            rgba = rgb.convert("RGBA")
            rgba.putalpha(alpha_image)
            return rgba
