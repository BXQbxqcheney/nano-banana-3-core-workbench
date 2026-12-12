"""Unit tests for the Unlimited-SVG Q4 post-processing (no model needed)."""

from __future__ import annotations

import pytest
from defusedxml import ElementTree
from PIL import Image, ImageDraw

from app.pipelines.unlimited_svg import (
    UnlimitedSVGError,
    _place_object_svg,
    _prepare_object,
    _validate_svg,
)


def _circle_layer() -> Image.Image:
    image = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((300, 400, 500, 600), fill=(200, 40, 30, 255))
    return image


def test_prepare_object_crops_around_alpha_bbox() -> None:
    prepared, placement = _prepare_object(_circle_layer())
    assert prepared.size == (2048, 2048)
    assert placement is not None
    x0, y0, side = placement
    assert side >= 200
    assert x0 < 300 and y0 < 400
    assert x0 + side > 500 and y0 + side > 600


def test_place_object_svg_strips_background_and_scales() -> None:
    raw = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">'
        '<g id="background"><path fill="#ffffff" d="M0 0H1024V1024H0Z"/></g>'
        '<g id="disc"><path fill="#df1b23" d="M512 262A250 250 0 1 1 512 762Z"/></g>'
        "</svg>"
    )
    result = _place_object_svg(raw, (100.0, 200.0, 400.0))
    root = ElementTree.fromstring(result)
    assert len(root) == 1
    assert root[0].get("transform") == "translate(100.00,200.00) scale(0.390625)"
    assert "background" not in result
    assert "disc" in result


def test_validate_svg_rejects_unsafe_payload() -> None:
    with pytest.raises(UnlimitedSVGError):
        _validate_svg('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    with pytest.raises(UnlimitedSVGError):
        _validate_svg("not an svg")
