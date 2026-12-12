from __future__ import annotations

from pathlib import Path

from app.config import (
    AppConfig,
    load_config,
    mask_key,
    masked_config,
    merge_settings,
    normalize_base_url,
    parse_config,
    save_config,
    validate_config,
)


def test_normalize_base_url() -> None:
    assert normalize_base_url("https://api.example.com/v1/") == "https://api.example.com/v1"
    assert normalize_base_url("https://api.example.com/v1/images/generations") == "https://api.example.com/v1"
    assert normalize_base_url("https://api.example.com/v1/chat/completions") == "https://api.example.com/v1"


def test_parse_and_validate() -> None:
    cfg = parse_config(
        {
            "server": {"port": 9000},
            "providers": [
                {
                    "name": "p",
                    "base_url": "https://api.example.com/v1",
                    "api_keys": ["sk-test-123456"],
                    "model": "m",
                    "edit_style": "edits_multipart",
                }
            ],
            "rate_limit": {"max_concurrency": 20, "batch_size": 20, "cooldown_seconds": 60},
        }
    )
    assert cfg.server.port == 9000
    assert cfg.providers[0].edit_style == "edits_multipart"
    assert validate_config(cfg) == []


def test_validate_rejects_missing_provider_fields() -> None:
    cfg = parse_config({"providers": [{"name": "p", "api_keys": []}]})
    errors = validate_config(cfg)
    assert any("base_url" in item for item in errors)
    assert any("api_key" in item for item in errors)


def test_mask_and_settings_preserve_masked_keys() -> None:
    cfg = parse_config(
        {
            "providers": [
                {
                    "name": "p",
                    "base_url": "https://api.example.com/v1",
                    "api_keys": ["sk-original-123456"],
                    "model": "m",
                }
            ]
        }
    )
    masked = masked_config(cfg)
    assert masked["providers"][0]["api_keys"] == [mask_key("sk-original-123456")]
    merged = merge_settings(
        cfg,
        {
            "providers": [
                {
                    "name": "p",
                    "base_url": "https://api.example.com/v1",
                    "api_keys": [mask_key("sk-original-123456")],
                    "model": "m",
                }
            ]
        },
    )
    assert merged.providers[0].api_keys == ["sk-original-123456"]


def test_key_file_loading_and_save_roundtrip() -> None:
    tmp = Path("tests/.tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    key_file = tmp / "keys.txt"
    key_file.write_text("sk-file-1\nsk-file-2\n", encoding="utf-8")
    cfg = parse_config(
        {
            "providers": [
                {
                    "name": "p",
                    "base_url": "https://api.example.com/v1",
                    "key_file": str(key_file),
                    "model": "m",
                }
            ]
        }
    )
    assert cfg.providers[0].api_keys == ["sk-file-1", "sk-file-2"]

    target = tmp / "config.yaml"
    save_config(cfg, target)
    loaded = load_config(target)
    assert loaded.providers[0].name == "p"
    assert loaded.rate_limit.max_concurrency == 20
    target.unlink(missing_ok=True)
    key_file.unlink(missing_ok=True)


def test_app_config_defaults() -> None:
    cfg = AppConfig()
    assert cfg.rate_limit.max_concurrency == 20
    assert cfg.rate_limit.batch_size == 20
    assert cfg.rate_limit.cooldown_seconds == 60
