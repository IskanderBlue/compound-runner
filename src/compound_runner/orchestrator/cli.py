"""CLI for nightly orchestration runner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .runner import NightlyOrchestrator, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run sequential nightly orchestration")
    parser.add_argument("--config", type=Path, required=True, help="Path to orchestration config JSON")
    parser.add_argument(
        "--logs-repo-root",
        type=Path,
        required=True,
        help="Private logs repo root for run artifacts",
    )
    parser.add_argument("--run-id", type=str, help="Optional run_id override")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Public repo root")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    config = load_config(args.config)
    orchestrator = NightlyOrchestrator(repo_root=args.repo_root)
    result, context = orchestrator.run(
        config=config,
        logs_repo_root=args.logs_repo_root,
        run_id=args.run_id,
    )
    print(
        json.dumps(
            {
                "run_id": result.run_id,
                "outcome": result.outcome,
                "run_summary": str(context.artifact_path("run-summary.json")),
            }
        )
    )
    return 0 if result.outcome == "pr_opened" else 2


if __name__ == "__main__":
    raise SystemExit(main())
