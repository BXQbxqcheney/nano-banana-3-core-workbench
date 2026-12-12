"""Entry point for the local workbench.

Usage:
  python run.py                 # http://127.0.0.1:8266
  python run.py --reload        # development mode
  python run.py --host 0.0.0.0 --port 8266  # LAN (set api_token in config.yaml)
"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from app import APP_NAME, __version__


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} {__version__}")
    parser.add_argument("--host", default=None, help="bind host (default: config or 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="bind port (default: config or 8266)")
    parser.add_argument("--reload", action="store_true", help="development reload")
    args = parser.parse_args()

    from app.config import load_config

    cfg = load_config()
    host = args.host or cfg.server.host
    port = args.port or cfg.server.port
    print(f"{APP_NAME} {__version__} -> http://{host}:{port}")
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=host,
        port=port,
        reload=args.reload,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
