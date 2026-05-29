"""CLI entry point for Hermes Session Manager."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        prog="hermes-monitor",
        description="Real-time session monitor for Hermes Agent",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("HERMES_MONITOR_HOST", "0.0.0.0"),
        help="Host to bind (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("HERMES_MONITOR_PORT", "8080")),
        help="Port to bind (default: 8080)",
    )
    parser.add_argument(
        "--log-dir",
        default=os.environ.get("HERMES_LOG_DIR", str(Path.home() / ".hermes" / "logs")),
        help="Path to Hermes log directory",
    )
    parser.add_argument(
        "--max-events",
        type=int,
        default=int(os.environ.get("HERMES_MONITOR_MAX_EVENTS", "500")),
        help="Max events to keep in memory",
    )
    parser.add_argument(
        "--idle-timeout",
        type=int,
        default=int(os.environ.get("HERMES_MONITOR_IDLE_TIMEOUT", "60")),
        help="Seconds before marking session idle",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Enable auto-reload (development)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 1.0.0",
    )
    args = parser.parse_args()

    os.environ["HERMES_LOG_DIR"] = args.log_dir

    import uvicorn

    from hermes_session_manager.server import app

    print(f"Hermes Session Manager starting on http://{args.host}:{args.port}")
    print(f"Log directory: {args.log_dir}")
    print(f"Open http://localhost:{args.port} in your browser")

    uvicorn.run(
        "hermes_session_manager.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
