"""CLI for logs retention and history operations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .retention import append_history, prune_verbose_artifacts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Logs repo retention helpers")
    subparsers = parser.add_subparsers(dest="command", required=True)

    cleanup = subparsers.add_parser("cleanup", help="Prune old verbose artifacts")
    cleanup.add_argument("--logs-repo-root", type=Path, required=True)
    cleanup.add_argument("--keep-days", type=int, default=30)

    history = subparsers.add_parser("append-history", help="Append one history.jsonl record")
    history.add_argument("--logs-repo-root", type=Path, required=True)
    history.add_argument(
        "--entry-json",
        type=Path,
        required=True,
        help="Path to JSON file matching history schema",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "cleanup":
        result = prune_verbose_artifacts(logs_repo_root=args.logs_repo_root, keep_days=args.keep_days)
        print(json.dumps({"deleted_files": result.deleted_files, "deleted_dirs": result.deleted_dirs}))
        return 0

    entry = json.loads(args.entry_json.read_text(encoding="utf-8"))
    append_history(logs_repo_root=args.logs_repo_root, entry=entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
