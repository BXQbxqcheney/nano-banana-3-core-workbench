"""Unit tests for OCR text normalization."""

from app.pipelines.ocr import _normalize_text


def test_inserts_space_between_long_letter_run_and_digits() -> None:
    assert _normalize_text("OCTOBER14-16") == "OCTOBER 14-16"
    assert _normalize_text("2026PARIS") == "2026 PARIS"


def test_keeps_short_product_codes_together() -> None:
    assert _normalize_text("A4") == "A4"
    assert _normalize_text("H264") == "H264"
