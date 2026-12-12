"""Application configuration: load/save YAML, normalize provider settings, mask secrets.

The config file is the single source of truth for runtime settings. Keys are
never returned to the browser in clear text; the settings API only exposes
masked values. Config paths are restricted to the project root to avoid
arbitrary file reads/writes.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config.yaml"
EDIT_STYLES = ("edits_multipart", "generations_extra_body", "generations_image_field")
LOCAL_TIERS = ("auto", "4g", "8g")
DEVICES = ("auto", "cuda", "cpu")
DOWNLOAD_SOURCES = ("modelscope", "huggingface")


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8266
    api_token: str = ""
    cors_origins: list[str] = field(default_factory=list)
    startup_token_ttl: int = 300
    session_ttl: int = 43200


@dataclass
class ProviderConfig:
    name: str = "default"
    base_url: str = ""
    api_keys: list[str] = field(default_factory=list)
    key_file: str = ""
    model: str = "agnes-image-2.1-flash"
    text_model: str = ""
    edit_style: str = "generations_extra_body"
    timeout: float = 120.0
    proxy: str = ""
    max_concurrency: int = 20
    capabilities: dict[str, Any] = field(default_factory=dict)


@dataclass
class RateLimitConfig:
    """Global provider request gate.

    Key pool fairness is handled by KeyPool; this gate enforces the global
    concurrency cap and the periodic rest window.
    """

    max_concurrency: int = 20
    batch_size: int = 20
    cooldown_seconds: int = 60


@dataclass
class LocalConfig:
    tier: str = "auto"
    device: str = "auto"
    models_dir: str = "models"
    download_source: str = "modelscope"
    max_image_side: int = 2048
    gpu_lock: bool = True


@dataclass
class FeatureConfig:
    enable_anime_layers: bool = True
    enable_svg_ai: bool = True
    enable_tryon_local: bool = True
    enable_storyboard_llm: bool = True


@dataclass
class AppConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    providers: list[ProviderConfig] = field(default_factory=list)
    local: LocalConfig = field(default_factory=LocalConfig)
    features: FeatureConfig = field(default_factory=FeatureConfig)
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)


def safe_config_path(path: str | Path | None = None) -> Path:
    """Resolve a config path and insist it stays inside the project root.

    Allowed examples: ``config.yaml``, ``.temp/test-config.yaml``.
    Rejected: absolute paths outside the project, ``..`` escapes, symlink escapes.
    """
    raw = Path(path or os.getenv("NB_CONFIG") or DEFAULT_CONFIG_PATH)
    resolved = raw.expanduser().resolve()
    root = BASE_DIR.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("config path must stay inside the project root")
    if resolved.suffix.lower() not in (".yaml", ".yml"):
        raise ValueError("config path must end with .yaml/.yml")
    return resolved


def load_key_file(path: str) -> list[str]:
    """Load ``sk-...`` keys from a local file; path must stay inside the project.

    This exists so a local key file can be referenced from config.yaml without
    copying the secret into a second file. The file itself remains gitignored.
    """
    if not path:
        return []
    raw_path = Path(path).expanduser()
    if not raw_path.is_absolute():
        raw_path = BASE_DIR / raw_path
    resolved = raw_path.resolve()
    root = BASE_DIR.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("key file must stay inside the project root")
    if not resolved.is_file():
        return []
    keys: list[str] = []
    for line in resolved.read_text(encoding="utf-8", errors="replace").splitlines():
        for part in re.split(r"[,\s]+", line.strip()):
            part = part.strip("[]\"'")
            if part.startswith("sk-"):
                keys.append(part)
    return keys


def normalize_base_url(url: str) -> str:
    """Strip common endpoint suffixes; keep the /v1 root."""
    value = (url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/images/generations", "/images/edits", "/completions"):
        if value.endswith(suffix):
            value = value[: -len(suffix)].rstrip("/")
    return value


def mask_key(key: str) -> str:
    """Return a display-safe key representation."""
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def is_masked_key(key: str) -> bool:
    return "..." in key or "***" in key


def _as_dict(data: Any) -> dict[str, Any]:
    return data if isinstance(data, dict) else {}


def _parse_provider(raw: Any, index: int) -> ProviderConfig:
    item = _as_dict(raw)
    keys = [str(k).strip() for k in item.get("api_keys", []) if str(k).strip()]
    key_file = str(item.get("key_file") or "")
    if not keys and key_file:
        try:
            keys = load_key_file(key_file)
        except ValueError:
            keys = []
    return ProviderConfig(
        name=str(item.get("name") or f"provider{index + 1}"),
        base_url=normalize_base_url(str(item.get("base_url") or "")),
        api_keys=keys,
        key_file=key_file,
        model=str(item.get("model") or "agnes-image-2.1-flash"),
        text_model=str(item.get("text_model") or ""),
        edit_style=str(item.get("edit_style") or "generations_extra_body"),
        timeout=float(item.get("timeout") or 120.0),
        proxy=str(item.get("proxy") or ""),
        max_concurrency=max(1, int(item.get("max_concurrency") or 20)),
        capabilities=_as_dict(item.get("capabilities")),
    )


def parse_config(raw: Any) -> AppConfig:
    data = _as_dict(raw)
    server_raw = _as_dict(data.get("server"))
    local_raw = _as_dict(data.get("local"))
    features_raw = _as_dict(data.get("features"))
    rate_raw = _as_dict(data.get("rate_limit"))
    providers_raw = data.get("providers") or []
    providers = [_parse_provider(p, i) for i, p in enumerate(providers_raw) if isinstance(p, dict)]
    return AppConfig(
        server=ServerConfig(
            host=str(server_raw.get("host") or "127.0.0.1"),
            port=int(server_raw.get("port") or 8266),
            api_token=str(server_raw.get("api_token") or ""),
            cors_origins=[str(x) for x in (server_raw.get("cors_origins") or [])],
            startup_token_ttl=max(60, int(server_raw.get("startup_token_ttl") or 300)),
            session_ttl=max(300, int(server_raw.get("session_ttl") or 43200)),
        ),
        providers=providers,
        local=LocalConfig(
            tier=str(local_raw.get("tier") or "auto"),
            device=str(local_raw.get("device") or "auto"),
            models_dir=str(local_raw.get("models_dir") or "models"),
            download_source=str(local_raw.get("download_source") or "modelscope"),
            max_image_side=max(512, int(local_raw.get("max_image_side") or 2048)),
            gpu_lock=bool(local_raw.get("gpu_lock", True)),
        ),
        features=FeatureConfig(
            enable_anime_layers=bool(features_raw.get("enable_anime_layers", True)),
            enable_svg_ai=bool(features_raw.get("enable_svg_ai", True)),
            enable_tryon_local=bool(features_raw.get("enable_tryon_local", True)),
            enable_storyboard_llm=bool(features_raw.get("enable_storyboard_llm", True)),
        ),
        rate_limit=RateLimitConfig(
            max_concurrency=max(1, min(20, int(rate_raw.get("max_concurrency") or 20))),
            batch_size=max(1, int(rate_raw.get("batch_size") or 20)),
            cooldown_seconds=max(0, int(rate_raw.get("cooldown_seconds") or 60)),
        ),
    )


def load_config(path: str | Path | None = None) -> AppConfig:
    target = safe_config_path(path)
    raw: dict[str, Any] = {}
    if target.is_file():
        with open(target, "r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
    cfg = parse_config(raw)

    # Environment overrides are for local/dev use and never persisted.
    if os.getenv("NB_HOST"):
        cfg.server.host = os.environ["NB_HOST"]
    if os.getenv("NB_PORT"):
        cfg.server.port = int(os.environ["NB_PORT"])
    if os.getenv("NB_API_TOKEN"):
        cfg.server.api_token = os.environ["NB_API_TOKEN"]
    proxy = os.getenv("NB_PROXY") or os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY") or ""
    if proxy:
        for provider in cfg.providers:
            provider.proxy = provider.proxy or proxy
    return cfg


def validate_config(cfg: AppConfig) -> list[str]:
    errors: list[str] = []
    if cfg.server.host not in ("127.0.0.1", "localhost", "0.0.0.0"):
        errors.append("server.host 只允许 127.0.0.1 / localhost / 0.0.0.0")
    if not (1 <= cfg.server.port <= 65535):
        errors.append("server.port 必须在 1–65535")
    if cfg.local.tier not in LOCAL_TIERS:
        errors.append(f"local.tier 必须是 {LOCAL_TIERS}")
    if cfg.local.device not in DEVICES:
        errors.append(f"local.device 必须是 {DEVICES}")
    if cfg.local.download_source not in DOWNLOAD_SOURCES:
        errors.append(f"local.download_source 必须是 {DOWNLOAD_SOURCES}")
    seen: set[str] = set()
    for provider in cfg.providers:
        if not provider.name:
            errors.append("provider.name 不能为空")
        if provider.name in seen:
            errors.append(f"provider.name 重复：{provider.name}")
        seen.add(provider.name)
        if not provider.base_url.startswith(("http://", "https://")):
            errors.append(f"provider {provider.name} 的 base_url 必须是 http(s)")
        if not provider.model:
            errors.append(f"provider {provider.name} 的 model 不能为空")
        if provider.edit_style not in EDIT_STYLES:
            errors.append(f"provider {provider.name} 的 edit_style 非法：{provider.edit_style}")
        if not provider.api_keys:
            errors.append(f"provider {provider.name} 至少需要一个 api_key")
    if cfg.server.host == "0.0.0.0" and not cfg.server.api_token:
        errors.append("开放 0.0.0.0 时必须设置 server.api_token")
    return errors


def save_config(cfg: AppConfig, path: str | Path | None = None) -> Path:
    target = safe_config_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(cfg)
    target.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    return target


def masked_config(cfg: AppConfig) -> dict[str, Any]:
    data = asdict(cfg)
    data["server"]["api_token"] = "***" if cfg.server.api_token else ""
    for provider in data["providers"]:
        provider["key_count"] = len(provider.get("api_keys", []))
        provider["api_keys"] = [mask_key(k) for k in provider.get("api_keys", [])]
        if provider.get("proxy"):
            provider["proxy"] = "***"
    return data


def merge_settings(current: AppConfig, patch: dict[str, Any]) -> AppConfig:
    """Apply a browser settings patch, preserving keys submitted as masks."""
    data = asdict(current)
    incoming = _as_dict(patch)

    if isinstance(incoming.get("server"), dict):
        for key, value in incoming["server"].items():
            if key in ("host", "port", "api_token", "cors_origins", "startup_token_ttl", "session_ttl"):
                if key == "api_token" and value == "***":
                    continue
                data["server"][key] = value

    if isinstance(incoming.get("local"), dict):
        for key, value in incoming["local"].items():
            if key in data["local"]:
                data["local"][key] = value

    if isinstance(incoming.get("features"), dict):
        for key, value in incoming["features"].items():
            if key in data["features"]:
                data["features"][key] = bool(value)

    if isinstance(incoming.get("rate_limit"), dict):
        for key, value in incoming["rate_limit"].items():
            if key in data["rate_limit"]:
                data["rate_limit"][key] = value

    if isinstance(incoming.get("providers"), list):
        existing = {p.name: p for p in current.providers}
        merged: list[dict[str, Any]] = []
        for index, raw in enumerate(incoming["providers"]):
            item = _as_dict(raw)
            name = str(item.get("name") or f"provider{index + 1}")
            old = existing.get(name)
            incoming_key_file = str(item.get("key_file") or "")
            keys = [str(k).strip() for k in item.get("api_keys", []) if str(k).strip()]
            resolved: list[str] = []
            for key_index, key in enumerate(keys):
                if is_masked_key(key) and old and key_index < len(old.api_keys):
                    resolved.append(old.api_keys[key_index])
                elif not is_masked_key(key):
                    resolved.append(key)
            if not keys and incoming_key_file:
                resolved = []  # let parse_config load from key_file
            elif not resolved and old:
                resolved = list(old.api_keys)
            merged.append(
                {
                    "name": name,
                    "base_url": normalize_base_url(str(item.get("base_url") or "")),
                    "api_keys": resolved,
                    "key_file": str(item.get("key_file") or ""),
                    "model": str(item.get("model") or ""),
                    "text_model": str(item.get("text_model") or ""),
                    "edit_style": str(item.get("edit_style") or "generations_extra_body"),
                    "timeout": float(item.get("timeout") or 120.0),
                    "proxy": str(item.get("proxy") or ""),
                    "max_concurrency": max(1, min(20, int(item.get("max_concurrency") or 20))),
                    "capabilities": _as_dict(item.get("capabilities")),
                }
            )
        data["providers"] = merged

    return parse_config(data)
