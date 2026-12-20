"""Launch the PharmaLens web application."""

from __future__ import annotations

import argparse
from pathlib import Path

from pharma_recommender.web_app import run_web_server


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Launch the Pharmaceutical Drug Price & Generic Substitute Recommender website"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument(
        "--store-dir",
        type=Path,
        default=Path("data/snapshots"),
        help="Snapshot repository directory (default: data/snapshots)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_web_server(
        host=args.host,
        port=args.port,
        store_dir=args.store_dir,
        web_dir=Path(__file__).resolve().parent / "web",
    )
