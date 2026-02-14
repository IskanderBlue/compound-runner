"""CLI for nightly orchestration runner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from compound_runner.phases.policy import load_phase_settings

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
    parser.add_argument("--phase-config", type=Path, help="Path to phase config JSON")
    parser.add_argument("--phase", type=str, help="Phase name (phase0, phase1, phase2, phase3)")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    config = load_config(args.config)
    phase_settings = None
    if args.phase_config or args.phase:
        if not args.phase_config or not args.phase:
            parser.error("--phase-config and --phase must be provided together")
        phase_settings = load_phase_settings(args.phase_config, args.phase)

    orchestrator = NightlyOrchestrator(repo_root=args.repo_root)
    result, context = orchestrator.run(
        config=config,
        logs_repo_root=args.logs_repo_root,
        run_id=args.run_id,
        phase=phase_settings,
    )
    print(
        json.dumps(
            {
                "run_id": result.run_id,
                "outcome": result.outcome,
                "phase": result.phase,
                "run_summary": str(context.artifact_path("run-summary.json")),
            }
        )
    )
    return 0 if result.outcome in {"pr_opened", "dry_run"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
