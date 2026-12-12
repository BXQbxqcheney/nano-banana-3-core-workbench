"""Unit tests for the background inpainting fallback paths."""

from __future__ import annotations

import numpy as np

from app.pipelines.inpaint import InpaintBackend


def test_uniform_background_is_filled_without_model() -> None:
    image = np.full((96, 96, 3), (240, 232, 218), dtype=np.uint8)
    mask = np.zeros((96, 96), dtype=np.uint8)
    mask[32:64, 32:64] = 255
    backend = InpaintBackend()
    result = backend.inpaint(image, mask)
    assert backend.engine == "uniform"
    assert np.array_equal(result[48, 48], image[0, 0])
    assert np.array_equal(result[0, 0], image[0, 0])
