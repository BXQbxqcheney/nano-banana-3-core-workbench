"""Unit tests for SVG live-text color picking."""

from PIL import Image, ImageDraw

from app.pipelines.svg_builder import _text_color


def test_dark_text_on_light_background() -> None:
    image = Image.new("RGB", (120, 40), (245, 240, 230))
    ImageDraw.Draw(image).rectangle((12, 8, 108, 32), fill=(20, 30, 80))
    color = _text_color(image, [0, 0, 120, 40])
    assert color == "#141e50"


def test_light_text_with_dark_outline() -> None:
    image = Image.new("RGB", (120, 40), (181, 215, 218))
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 8, 110, 32), fill=(10, 10, 10))
    draw.rectangle((14, 12, 106, 28), fill=(255, 255, 255))
    color = _text_color(image, [0, 0, 120, 40])
    assert color == "#ffffff"
