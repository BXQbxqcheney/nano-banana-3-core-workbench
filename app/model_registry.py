"""Read-only model registry (M2 first increment).

Reads ``models/manifest.json`` and exposes model metadata/status. Weight
downloads are intentionally kept out of this module until the downloader's
path/security review lands; the API surfaces ``not_implemented`` for download.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model_paths import (
    birefnet_dir,
    dsine_code_dir,
    dsine_runtime_weights,
    lama_model,
    see_through_code_dir,
    see_through_layerdiff_dir,
    see_through_marigold_dir,
    see_through_python,
    unlimited_svg_q4_dir,
)

BASE_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = BASE_DIR / "models" / "manifest.json"


class ModelRegistry:
    def __init__(self) -> None:
        self._models = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not MANIFEST_PATH.is_file():
            return []
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            return []
        models: list[dict[str, Any]] = []
        for raw in data.get("models", []):
            if not isinstance(raw, dict):
                continue
            model_id = str(raw.get("id") or "")
            status = "source_pending" if raw.get("source_pending") else "not_downloaded"
            if model_id == "birefnet-general" and (birefnet_dir() / "model.safetensors").is_file():
                status = "ready"
            if (
                model_id == "dsine"
                and (dsine_code_dir() / "models" / "dsine" / "v02.py").is_file()
                and dsine_runtime_weights().is_file()
            ):
                status = "ready"
            if model_id == "lama" and lama_model().is_file():
                status = "ready"
            if (
                model_id == "see-through"
                and see_through_python().is_file()
                and (see_through_code_dir() / "inference" / "scripts" / "inference_psd_quantized.py").is_file()
                and (see_through_layerdiff_dir() / "model_index.json").is_file()
                and (see_through_marigold_dir() / "model_index.json").is_file()
            ):
                status = "ready"
            if model_id == "unlimited-svg":
                q4_dir = unlimited_svg_q4_dir()
                if (q4_dir / "Unlimited-SVG-Q4_K_M.gguf").is_file() and (
                    q4_dir / "mmproj-Unlimited-SVG-BF16.gguf"
                ).is_file():
                    status = "ready"
            models.append(
                {
                    "id": model_id,
                    "task": str(raw.get("task") or ""),
                    "display_name": str(raw.get("display_name") or raw.get("id") or ""),
                    "tier": str(raw.get("tier") or "8g"),
                    "runtime": str(raw.get("runtime") or ""),
                    "license": str(raw.get("license") or ""),
                    "license_url": str(raw.get("license_url") or ""),
                    "commercial_use": raw.get("commercial_use", False),
                    "requires_acceptance": bool(raw.get("requires_acceptance", False)),
                    "estimated_size_gb": float(raw.get("estimated_size_gb") or 0),
                    "source_pending": bool(raw.get("source_pending", False)),
                    "status": status,
                    "notes": str(raw.get("notes") or ""),
                }
            )
        return models

    def reload(self) -> None:
        self._models = self._load()

    def list_models(self) -> list[dict[str, Any]]:
        return list(self._models)

    def ready(self) -> bool:
        return any(model.get("status") == "ready" for model in self._models)

    def get(self, model_id: str) -> dict[str, Any] | None:
        for model in self._models:
            if model["id"] == model_id:
                return model
        return None
