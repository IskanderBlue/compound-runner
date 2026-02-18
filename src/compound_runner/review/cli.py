"""CLI for compound review step."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from compound_runner.observability.logs_repo import create_run_context

from .runner import CompoundReviewRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run compound review: extract learnings and propose instruction updates"
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Public repo root (default: cwd or COMPOUND_REPO_ROOT env var)",
    )
    parser.add_argument(
        "--logs-repo-root",
        type=Path,
        default=None,
        help="Private logs repo root (default: COMPOUND_LOGS_REPO_ROOT env var)",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        default=None,
        help="Run id (default: COMPOUND_RUN_ID env var or auto-generated)",
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="ISO datetime cutoff override (replaces stored cursor and since-hours fallback)",
    )
    parser.add_argument(
        "--since-hours",
        type=int,
        default=None,
        help="Hours to look back if no cursor and no --since (default: 24)",
    )
    parser.add_argument(
        "--extractor-cmd",
        type=str,
        default=None,
        help="External extractor command (default: COMPOUND_REVIEW_EXTRACTOR_CMD or heuristic)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Extract and check but do not create branch/PR",
    )
    parser.add_argument(
        "--summary-path",
        type=Path,
        default=None,
        help="Path to write review-summary.json (default: logs repo artifact dir)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    repo_root = args.repo_root or Path(os.environ.get("COMPOUND_REPO_ROOT", str(Path.cwd())))
    logs_repo_root = args.logs_repo_root
    if logs_repo_root is None:
        env_val = os.environ.get("COMPOUND_LOGS_REPO_ROOT")
        if not env_val:
            parser.error("--logs-repo-root or COMPOUND_LOGS_REPO_ROOT env var is required")
        logs_repo_root = Path(env_val)

    run_id = args.run_id or os.environ.get("COMPOUND_RUN_ID")
    since_hours = args.since_hours or int(os.environ.get("COMPOUND_REVIEW_SINCE_HOURS", "24"))
    extractor_cmd = args.extractor_cmd or os.environ.get("COMPOUND_REVIEW_EXTRACTOR_CMD")

    since: datetime | None = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since)
        except ValueError:
            parser.error(f"--since must be a valid ISO datetime, got: {args.since}")

    dry_run = args.dry_run
    if os.environ.get("COMPOUND_WRITE_MODE", "").lower() == "false":
        dry_run = True

    runner = CompoundReviewRunner(repo_root=repo_root, logs_repo_root=logs_repo_root)
    run_context = create_run_context(
        repo_root=repo_root.resolve(),
        logs_repo_root=logs_repo_root.resolve(),
        run_id=run_id,
    )

    result = runner.run(
        run_id=run_context.run_id,
        since=since,
        since_hours=since_hours,
        extractor_cmd=extractor_cmd,
        dry_run=dry_run,
    )

    summary_path = args.summary_path or run_context.artifact_path("review-summary.json")
    runner.write_summary(summary_path, result)

    if result.contradiction_report:
        from compound_runner.contradiction_checker.checker import ContradictionChecker

        report_path = run_context.artifact_path("contradiction-report.json")
        ContradictionChecker.write_report(report_path, result.contradiction_report)

    print(json.dumps({
        "run_id": run_context.run_id,
        "runs_scanned": len(result.runs_scanned),
        "proposals": result.proposals_count,
        "safe": result.safe_count,
        "conflicts": result.conflict_count,
        "pr_url": result.pr_result.pr_url if result.pr_result else None,
        "review_summary": str(summary_path),
    }))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
