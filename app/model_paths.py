"""Model directory resolution.

Weights live outside the repo. Default root is the project-local ``models/``
directory; set ``NB_MODELS_DIR`` to point anywhere else (for example a large
secondary volume). Each model directory is a fixed literal to avoid building
paths from request data.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def models_root() -> Path:
    return Path(os.getenv("NB_MODELS_DIR") or (BASE_DIR / "models")).expanduser().resolve()


def birefnet_dir() -> Path:
    return Path(models_root(), "birefnet")


def sam_dir() -> Path:
    return Path(models_root(), "sam-vit-base")


def grounding_dir() -> Path:
    return Path(models_root(), "grounding-dino-tiny")


def depth_dir() -> Path:
    return Path(models_root(), "depth-anything-v2-small")


def dsine_dir() -> Path:
    return Path(models_root(), "dsine")


def dsine_code_dir() -> Path:
    return Path(dsine_dir(), "code")


def dsine_checkpoint() -> Path:
    return Path(dsine_dir(), "checkpoints", "exp001_cvpr2024", "dsine.pt")


def dsine_runtime_weights() -> Path:
    """Prefer a local fast copy; canonical weights stay under the models root."""
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        cached = Path(local_app_data) / "NanoBanana3" / "dsine" / "dsine.safetensors"
        if cached.is_file():
            return cached
    return dsine_checkpoint().with_name("dsine.safetensors")


def lama_dir() -> Path:
    return Path(models_root(), "lama")


def lama_model() -> Path:
    return Path(lama_dir(), "lama_fp32.onnx")


def see_through_dir() -> Path:
    return Path(models_root(), "see-through")


def see_through_code_dir() -> Path:
    return Path(see_through_dir(), "code")


def see_through_python() -> Path:
    override = os.getenv("NB_SEE_THROUGH_PYTHON")
    if override:
        return Path(override).expanduser()
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "NanoBanana3" / "see-through-venv" / "Scripts" / "python.exe"
    return Path(see_through_dir(), "venv", "Scripts", "python.exe")


def see_through_hf_cache() -> Path:
    return Path(see_through_dir(), "hf-cache")


def see_through_layerdiff_dir() -> Path:
    return Path(see_through_dir(), "ms-nf4-layerdiff")


def see_through_marigold_dir() -> Path:
    return Path(see_through_dir(), "ms-nf4-marigold")


def unlimited_svg_dir() -> Path:
    return Path(models_root(), "unlimited-svg")


def unlimited_svg_q4_dir() -> Path:
    return Path(models_root(), "unlimited-svg-q4")


def svg_cli_dir() -> Path:
    return Path(models_root(), "llama-svg")


def svg_cli_candidates() -> list[Path]:
    """Candidate llama-mtmd-cli locations, most portable first.

    Some Windows machines refuse to CreateProcess an unsigned binary stored on
    a secondary volume for non-elevated callers. The installer also places the
    same CLI under LOCALAPPDATA so the server can always launch it; weights
    stay under the models root either way.
    """
    candidates: list[Path] = []
    override = os.getenv("NB_SVG_CLI")
    if override:
        candidates.append(Path(override).expanduser())
    candidates.append(Path(svg_cli_dir(), "llama-mtmd-cli.exe"))
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "NanoBanana3" / "llama-svg" / "llama-mtmd-cli.exe")
    return candidates
