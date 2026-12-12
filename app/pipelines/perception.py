"""Dense perception: relative depth, instance masks, DSINE normals.

Depth uses Depth Anything V2 Small (Apache-2.0). Instances use SAM point/box
prompts (GroundingDINO for text targets). Normals use DSINE (non-commercial
research license) when its weights are installed; otherwise a depth-gradient
approximation is returned.
"""

from __future__ import annotations

import sys
import threading
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

import torch
import torch.nn.functional as F
from torchvision import transforms

from .detection import DetectionBackend
from .segmentation import SegmentationBackend
from ..model_paths import depth_dir, dsine_code_dir, dsine_runtime_weights

DEPTH_DIR = depth_dir()
DSINE_MAX_SIDE = 1536


def _dsine_padding(height: int, width: int) -> tuple[int, int, int, int]:
    """Return left/right/top/bottom padding so both sides are divisible by 32."""
    pad_w = (32 - width % 32) % 32
    pad_h = (32 - height % 32) % 32
    left = pad_w // 2
    top = pad_h // 2
    return left, pad_w - left, top, pad_h - top


def _intrinsics_from_fov(fov_degrees: float, height: int, width: int) -> torch.Tensor:
    focal = (max(height, width) / 2.0) / np.tan(np.deg2rad(fov_degrees) / 2.0)
    return torch.tensor(
        [
            [focal, 0.0, (width / 2.0) - 0.5],
            [0.0, focal, (height / 2.0) - 0.5],
            [0.0, 0.0, 1.0],
        ],
        dtype=torch.float32,
    )


class PerceptionBackend:
    def __init__(
        self,
        segmenter: SegmentationBackend | None = None,
        detector: DetectionBackend | None = None,
    ) -> None:
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self._depth_model = None
        self._depth_processor = None
        self._dsine_model = None
        self.normals_method = "depth_gradient"
        self.segmenter = segmenter or SegmentationBackend()
        self.detector = detector or DetectionBackend()
        self._lock = threading.Lock()

    def _load_depth(self) -> None:
        if self._depth_model is not None:
            return
        if not (DEPTH_DIR / "model.safetensors").is_file():
            raise RuntimeError("Depth Anything V2 Small 权重未下载")
        self._depth_processor = AutoImageProcessor.from_pretrained(str(DEPTH_DIR), local_files_only=True)
        self._depth_model = (
            AutoModelForDepthEstimation.from_pretrained(str(DEPTH_DIR), local_files_only=True)
            .eval()
            .to(self.device)
        )

    def depth(self, image: Image.Image) -> tuple[Image.Image, Image.Image, np.ndarray]:
        with self._lock:
            self._load_depth()
            rgb = image.convert("RGB")
            inputs = self._depth_processor(images=rgb, return_tensors="pt").to(self.device)
            with torch.no_grad():
                outputs = self._depth_model(**inputs)
            post = self._depth_processor.post_process_depth_estimation(
                outputs, target_sizes=[rgb.size[::-1]]
            )[0]
            depth = post["predicted_depth"].squeeze().cpu().numpy().astype(np.float32)
        low, high = float(depth.min()), float(depth.max())
        normalized = (depth - low) / max(1e-6, high - low)
        color = cv2.applyColorMap((normalized * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        color = cv2.cvtColor(color, cv2.COLOR_BGR2RGB)
        depth_16 = (normalized * 65535).astype(np.uint16)
        return Image.fromarray(color, "RGB"), Image.fromarray(depth_16, "I;16"), normalized

    def _release_depth(self) -> None:
        self._depth_model = None
        self._depth_processor = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _dsine_available(self) -> bool:
        return (
            self.device == "cuda"
            and (dsine_code_dir() / "models" / "dsine" / "v02.py").is_file()
            and dsine_runtime_weights().is_file()
        )

    def _load_dsine(self) -> None:
        if self._dsine_model is not None:
            return
        if not self._dsine_available():
            raise RuntimeError("DSINE 权重未安装或 CUDA 不可用")
        code_root = str(dsine_code_dir())
        if code_root not in sys.path:
            sys.path.insert(0, code_root)
        import geffnet

        original_create = geffnet.create_model

        def create_without_download(*args: Any, **kwargs: Any) -> Any:
            kwargs["pretrained"] = False
            return original_create(*args, **kwargs)

        geffnet.create_model = create_without_download
        try:
            from models.dsine.v02 import DSINE_v02

            args = SimpleNamespace(
                NNET_encoder_B=5,
                NNET_decoder_NF=2048,
                NNET_decoder_BN=False,
                NNET_decoder_down=8,
                NNET_learned_upsampling=True,
                NNET_output_dim=3,
                NNET_feature_dim=64,
                NNET_hidden_dim=64,
                NRN_prop_ps=5,
                NRN_num_iter_train=5,
                NRN_num_iter_test=5,
                NRN_ray_relu=True,
            )
            model = DSINE_v02(args)
        finally:
            geffnet.create_model = original_create
        from safetensors.torch import load_file

        state = load_file(str(dsine_runtime_weights()))
        model.load_state_dict(state)
        self._dsine_model = model.eval().to(self.device)
        self.normals_method = "dsine"

    def _dsine_normals(self, image: Image.Image) -> Image.Image:
        with self._lock:
            self._release_depth()
            self._load_dsine()
            rgb = image.convert("RGB")
            scale = min(1.0, DSINE_MAX_SIDE / max(rgb.size))
            work = rgb
            if scale < 1.0:
                work = rgb.resize(
                    (max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale))),
                    Image.Resampling.LANCZOS,
                )
            height, width = work.height, work.width
            array = np.asarray(work, dtype=np.float32) / 255.0
            tensor = torch.from_numpy(array).permute(2, 0, 1).unsqueeze(0).to(self.device)
            left, right, top, bottom = _dsine_padding(height, width)
            tensor = F.pad(tensor, (left, right, top, bottom), mode="constant", value=0.0)
            tensor = transforms.Normalize(
                mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]
            )(tensor)
            intrins = _intrinsics_from_fov(60.0, height, width).unsqueeze(0).to(self.device)
            intrins[:, 0, 2] += left
            intrins[:, 1, 2] += top
            with torch.inference_mode():
                prediction = self._dsine_model(tensor, intrins=intrins.clone())[-1]
            prediction = prediction[
                :, :, top : top + height, left : left + width
            ].detach().cpu().permute(0, 2, 3, 1).numpy()[0]
            normals = ((prediction + 1.0) * 127.5).clip(0, 255).astype(np.uint8)
            result = Image.fromarray(normals, "RGB")
            if result.size != rgb.size:
                result = result.resize(rgb.size, Image.Resampling.LANCZOS)
            return result

    def release_normals(self) -> None:
        self._dsine_model = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _depth_normals(self, normalized_depth: np.ndarray) -> Image.Image:
        dy, dx = np.gradient(normalized_depth)
        scale = max(normalized_depth.shape) * 0.35
        normal = np.stack([-dx * scale, -dy * scale, np.ones_like(normalized_depth)], axis=-1)
        norm = np.linalg.norm(normal, axis=-1, keepdims=True)
        normal = normal / np.maximum(norm, 1e-6)
        rgb = ((normal + 1.0) * 127.5).clip(0, 255).astype(np.uint8)
        return Image.fromarray(rgb, "RGB")

    def normals(self, image: Image.Image, normalized_depth: np.ndarray) -> Image.Image:
        if self._dsine_available():
            try:
                return self._dsine_normals(image)
            except Exception:  # noqa: BLE001 - optional model, fall back to depth
                self.normals_method = "depth_gradient_fallback"
                self.release_normals()
        else:
            self.normals_method = "depth_gradient"
        return self._depth_normals(normalized_depth)

    def instances(
        self,
        image: Image.Image,
        points: list[list[float]] | None = None,
        targets: list[str] | None = None,
    ) -> tuple[Image.Image, list[dict[str, Any]]]:
        rgb = image.convert("RGB")
        masks: list[tuple[np.ndarray, str, float]] = []
        if targets:
            detections = self.detector.detect(rgb, ". ".join(targets) + ".")
            for detection in detections[:12]:
                mask = self.segmenter.predict_box(rgb, detection["box"])
                masks.append((np.array(mask) > 127, detection["label"], float(detection.get("score", 0))))
        else:
            prompt_points = points or [
                [rgb.width * (x + 1) / 6, rgb.height * (y + 1) / 6]
                for y in range(5)
                for x in range(5)
            ]
            for point in prompt_points[:25]:
                mask = self.segmenter.predict(rgb, [point])
                masks.append((np.array(mask) > 127, "object", 1.0))
        # Deduplicate by IoU, drop near-empty/near-full masks.
        kept: list[tuple[np.ndarray, str, float]] = []
        for mask, label, score in masks:
            area = mask.sum()
            ratio = area / float(mask.size)
            if ratio < 0.002 or ratio > 0.75:
                continue
            duplicate = False
            for existing, _, _ in kept:
                inter = np.logical_and(mask, existing).sum()
                union = np.logical_or(mask, existing).sum()
                if union and inter / union > 0.75:
                    duplicate = True
                    break
            if not duplicate:
                kept.append((mask, label, score))
        canvas = np.zeros((rgb.height, rgb.width, 3), dtype=np.uint8)
        palette = [
            (239, 68, 68), (59, 130, 246), (16, 185, 129), (245, 158, 11),
            (139, 92, 246), (236, 72, 153), (6, 182, 212), (132, 204, 22),
        ]
        items: list[dict[str, Any]] = []
        for index, (mask, label, score) in enumerate(kept):
            color = palette[index % len(palette)]
            canvas[mask] = color
            ys, xs = np.where(mask)
            box = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else [0, 0, 0, 0]
            items.append(
                {
                    "id": index,
                    "label": label,
                    "score": round(score, 3),
                    "area_ratio": round(float(mask.sum()) / mask.size, 4),
                    "bbox": box,
                    "color": "#%02x%02x%02x" % color,
                }
            )
        return Image.fromarray(canvas, "RGB"), items
