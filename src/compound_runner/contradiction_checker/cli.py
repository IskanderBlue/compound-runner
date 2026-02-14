"""CLI for instruction contradiction checking."""

from __future__ import annotations

import argparse
from pathlib import Path

from compound_runner.observability.logs_repo import create_run_context

from .checker import ContradictionChecker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check instruction updates for contradictions")
    parser.add_argument(
        "--existing",
        type=Path,
        nargs="+",
        required=True,
        help="One or more existing instruction files (for example AGENTS.md CLAUDE.md)",
    )
    parser.add_argument(
        "--proposed",
        type=Path,
        required=True,
        help="Proposed instruction updates file",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        help="Path to write contradiction-report.json",
    )
    parser.add_argument(
        "--logs-repo-root",
        type=Path,
        help="Private logs repo root; writes contradiction-report.json under logs/compound/YYYY-MM-DD/<run_id>/",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        help="Optional run id to propagate across artifacts",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.report_path and not args.logs_repo_root:
        parser.error("one of --report-path or --logs-repo-root is required")

    repo_root = Path.cwd()
    existing_texts = []
    for path in args.existing:
        existing_texts.append((path.name, path.read_text(encoding="utf-8")))

    proposed_text = args.proposed.read_text(encoding="utf-8")
    report_path = args.report_path
    if report_path is None:
        run_context = create_run_context(
            repo_root=repo_root,
            logs_repo_root=args.logs_repo_root,
            run_id=args.run_id,
        )
        report_path = run_context.artifact_path("contradiction-report.json")

    checker = ContradictionChecker()
    report = checker.check(existing_texts=existing_texts, proposed_text=proposed_text)
    checker.write_report(report_path=report_path, report=report)
    return 2 if report.has_conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
