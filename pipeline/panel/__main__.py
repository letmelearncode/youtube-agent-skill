"""CLI launcher for the local YouTube pipeline control panel.

    python -m pipeline.panel [--port 8765] [--config PATH]

Always binds strictly to 127.0.0.1 (never 0.0.0.0).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn

from pipeline.config import load_config
from pipeline.panel.app import create_app

LOCALHOST_ONLY = "127.0.0.1"
DEFAULT_PORT = 8765


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python -m pipeline.panel",
        description="Serve the local YouTube pipeline control panel on 127.0.0.1 only.",
    )
    ap.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"TCP port on 127.0.0.1 (default: {DEFAULT_PORT})",
    )
    ap.add_argument("--config", type=Path, default=None, help="path to config.toml")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.port < 1 or args.port > 65535:
        ap.error(f"--port must be between 1 and 65535, got {args.port}")
    config_path = args.config.expanduser() if args.config is not None else None
    cfg = load_config(config_path)
    app = create_app(cfg=cfg, config_path=config_path)
    uvicorn.run(app, host=LOCALHOST_ONLY, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
