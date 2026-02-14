"""CLI for configurable quality gates."""

from __future__ import annotations

import argparse
from pathlib import Path

from .runner import QualityGatesRunner, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run configurable quality gates")
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="Path to quality-gates JSON config",
    )
    parser.add_argument(
        "--summary-path",
        type=Path,
        required=True,
        help="Path to write machine-readable gate summary JSON",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root to evaluate (default: current directory)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    gates, limits = load_config(args.config)
    runner = QualityGatesRunner(repo_root=args.repo_root.resolve())
    summary = runner.run(gates=gates, limits=limits)
    runner.write_summary(summary_path=args.summary_path, summary=summary)
    return 0 if summary.pr_allowed else 2


if __name__ == "__main__":
    raise SystemExit(main())
