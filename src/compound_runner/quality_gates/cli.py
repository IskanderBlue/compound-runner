"""CLI for configurable quality gates."""

from __future__ import annotations

import argparse
from pathlib import Path

from compound_runner.observability.logs_repo import create_run_context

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
        help="Path to write machine-readable gate summary JSON",
    )
    parser.add_argument(
        "--logs-repo-root",
        type=Path,
        help="Private logs repo root; writes gate-results.json under logs/compound/YYYY-MM-DD/<run_id>/",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        help="Optional run id to propagate across artifacts",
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
    if not args.summary_path and not args.logs_repo_root:
        parser.error("one of --summary-path or --logs-repo-root is required")

    gates, limits = load_config(args.config)
    repo_root = args.repo_root.resolve()
    summary_path = args.summary_path
    if summary_path is None:
        run_context = create_run_context(
            repo_root=repo_root,
            logs_repo_root=args.logs_repo_root,
            run_id=args.run_id,
        )
        summary_path = run_context.artifact_path("gate-results.json")

    runner = QualityGatesRunner(repo_root=repo_root)
    summary = runner.run(gates=gates, limits=limits)
    runner.write_summary(summary_path=summary_path, summary=summary)
    return 0 if summary.pr_allowed else 2


if __name__ == "__main__":
    raise SystemExit(main())
