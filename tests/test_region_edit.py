"""Unit tests for region compositing helpers."""

from __future__ import annotations

import numpy as np

from app.pipelines.region_edit import _alpha_from_mask, _match_background


def test_match_background_removes_white_seam() -> None:
    base = np.full((64, 64, 3), (245, 239, 226), dtype=np.uint8)
    edited = np.full((64, 64, 3), (255, 255, 255), dtype=np.uint8)
    edited[24:40, 24:40] = (20, 20, 20)
    mask = np.full((64, 64), 255, dtype=np.uint8)

    shifted = _match_background(edited, base, mask)
    assert np.allclose(shifted[0, 0], (245, 239, 226), atol=1)
    assert shifted[32, 32].max() < 60


def test_alpha_never_bleeds_outside_mask() -> None:
    mask = np.zeros((32, 32), dtype=np.uint8)
    mask[8:24, 8:24] = 255
    alpha = _alpha_from_mask(mask, erode_px=2, feather_px=4)
    assert alpha[mask == 0].max(initial=0) == 0
    assert alpha[16, 16] > 0
