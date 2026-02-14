"""CLI for generating public PR metadata body."""

from __future__ import annotations

import argparse
from pathlib import Path

from .bridge import GateSummary, PRMetadataBridge, RunMetadata


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate minimal public PR metadata body")
    parser.add_argument("--run-id", required=True, help="Run id for cross-referencing logs repo")
    parser.add_argument(
        "--gate-results",
        type=Path,
        required=True,
        help="Path to gate-results.json artifact",
    )
    parser.add_argument(
        "--repo-url",
        type=str,
        required=True,
        help="Repository URL used to link commit SHAs",
    )
    parser.add_argument(
        "--commit-sha",
        action="append",
        default=[],
        help="Commit SHA to include (pass multiple --commit-sha values)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output path for PR body markdown",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    gate_summary = GateSummary.from_gate_results_json(args.gate_results)
    metadata = RunMetadata(
        run_id=args.run_id,
        commit_shas=args.commit_sha,
        gate_summary=gate_summary,
    )
    body = PRMetadataBridge.render_body(metadata, repo_url=args.repo_url.rstrip("/"))
    PRMetadataBridge.write_body(args.output, body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
