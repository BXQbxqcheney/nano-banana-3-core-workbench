"""FastAPI application factory: auth gate, routes, static shell, cleanup loop."""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import APP_NAME, APP_TITLE, __version__
from .api.routes import router
from .auth import COOKIE_CSRF, COOKIE_SESSION, COOKIE_STARTUP, AuthStore
from .config import AppConfig, load_config
from .history import HistoryStore
from .keypool import KeyPoolRegistry
from .model_registry import ModelRegistry
from .provider import ProviderClient
from .ratelimit import RequestGate
from .tasks import TaskRegistry

logger = logging.getLogger("nb-workbench")
BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
PUBLIC_API_PATHS = {"/api/health", "/api/v1/auth/start", "/api/docs", "/api/openapi.json"}
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
PAGE_PATHS = {"/", "/index.html"}
CLEANUP_INTERVAL = 300


def _json_error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message}})


def create_app(config: AppConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    os.environ["NB_MODELS_DIR"] = cfg.local.models_dir
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async def cleanup_loop() -> None:
            while True:
                await asyncio.sleep(CLEANUP_INTERVAL)
                try:
                    removed = app.state.tasks.cleanup_expired()
                    app.state.auth.cleanup()
                    if removed:
                        logger.info("清理过期任务 %d 个", removed)
                except Exception:  # noqa: BLE001 - cleanup must not kill the server
                    logger.exception("清理循环失败（忽略，下轮重试）")

        cleanup = asyncio.create_task(cleanup_loop())
        app.state.cleanup_task = cleanup
        try:
            yield
        finally:
            cleanup.cancel()

    app = FastAPI(
        title=f"{APP_TITLE}（本地优先）",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    if cfg.server.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.server.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    auth = AuthStore(
        db_path=DATA_DIR / "app.db",
        startup_ttl=cfg.server.startup_token_ttl,
        session_ttl=cfg.server.session_ttl,
    )
    pools = KeyPoolRegistry()
    pools.rebuild(cfg.providers)
    app.state.config = cfg
    app.state.auth = auth
    app.state.history = HistoryStore(DATA_DIR / "history.db")
    app.state.key_pools = pools
    app.state.gate = RequestGate(
        max_concurrency=cfg.rate_limit.max_concurrency,
        batch_size=cfg.rate_limit.batch_size,
        cooldown_seconds=cfg.rate_limit.cooldown_seconds,
    )
    app.state.models = ModelRegistry()
    app.state.tasks = TaskRegistry(max_running=4, ttl_seconds=86400)
    app.state.background = set()
    app.state.matting = None
    app.state.sam = None
    app.state.detector = None
    app.state.layer_backend = None
    app.state.perceive_backend = None
    app.state.unlimited_svg = None
    app.state.anime_layers = None
    pool = pools.get(cfg.providers[0].name) if cfg.providers else None
    app.state.provider = (
        ProviderClient(cfg.providers[0], pool, app.state.gate)
        if cfg.providers and pool is not None
        else None
    )

    @app.middleware("http")
    async def auth_gate(request: Request, call_next):
        path = request.url.path

        # Page load: issue a one-time startup token cookie for the auth handshake.
        if request.method == "GET" and path in PAGE_PATHS and not request.cookies.get(COOKIE_STARTUP):
            token = app.state.auth.issue_startup()
            response = await call_next(request)
            response.set_cookie(
                COOKIE_STARTUP,
                token,
                max_age=app.state.config.server.startup_token_ttl,
                httponly=True,
                samesite="strict",
                path="/",
            )
            return response

        if path.startswith("/api/") and path not in PUBLIC_API_PATHS:
            # API clients may use a bearer token instead of the browser session.
            if app.state.config.server.api_token:
                header = request.headers.get("authorization", "")
                if header.startswith("Bearer ") and hmac.compare_digest(
                    header[7:], app.state.config.server.api_token
                ):
                    return await call_next(request)

            session = request.cookies.get(COOKIE_SESSION, "")
            csrf = request.headers.get("x-csrf-token", "")
            if not session:
                return _json_error(401, "unauthorized", "未认证，请重新打开页面")
            require_csrf = request.method in MUTATING_METHODS
            if not app.state.auth.validate_session(session, csrf, require_csrf=require_csrf):
                return _json_error(403, "forbidden", "会话失效或 CSRF 校验失败")

            origin = request.headers.get("origin")
            if origin:
                host = request.headers.get("host", "")
                if urlparse(origin).netloc != host and origin not in app.state.config.server.cors_origins:
                    return _json_error(403, "forbidden", "Origin 不在允许列表")

        return await call_next(request)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("未处理异常：%s %s", request.method, request.url.path)
        return _json_error(500, "internal_error", f"{type(exc).__name__}: {exc}")

    @app.get("/start.cmd")
    async def download_start_cmd():
        return FileResponse(
            BASE_DIR / "start.cmd",
            media_type="text/plain; charset=utf-8",
            filename="start.cmd",
        )

    app.include_router(router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
