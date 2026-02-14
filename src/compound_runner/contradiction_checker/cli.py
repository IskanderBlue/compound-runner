"""CLI for instruction contradiction checking."""

from __future__ import annotations

import argparse
from pathlib import Path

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
        required=True,
        help="Path to write contradiction-report.json",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    existing_texts = []
    for path in args.existing:
        existing_texts.append((path.name, path.read_text(encoding="utf-8")))

    proposed_text = args.proposed.read_text(encoding="utf-8")
    checker = ContradictionChecker()
    report = checker.check(existing_texts=existing_texts, proposed_text=proposed_text)
    checker.write_report(report_path=args.report_path, report=report)
    return 2 if report.has_conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
