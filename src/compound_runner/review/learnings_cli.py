"""CLI for writing explicit learnings during task execution."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from compound_runner.observability.logs_repo import create_run_context

from .learnings_writer import append_learning


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Record an explicit learning during a task run"
    )
    parser.add_argument("text", help="The learning text to record")
    parser.add_argument(
        "--target",
        choices=["AGENTS.md", "CLAUDE.md"],
        default="AGENTS.md",
        help="Target instruction file (default: AGENTS.md)",
    )
    parser.add_argument("--run-id", type=str, default=None, help="Run id (default: COMPOUND_RUN_ID)")
    parser.add_argument(
        "--logs-repo-root",
        type=Path,
        default=None,
        help="Private logs repo root (default: COMPOUND_LOGS_REPO_ROOT)",
    )
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=None,
        help="Direct path to artifact directory (overrides logs-repo-root + run-id lookup)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    run_id = args.run_id or os.environ.get("COMPOUND_RUN_ID", "")

    artifact_dir = args.artifact_dir
    if artifact_dir is None:
        logs_repo_root = args.logs_repo_root
        if logs_repo_root is None:
            env_val = os.environ.get("COMPOUND_LOGS_REPO_ROOT")
            if not env_val:
                parser.error(
                    "--artifact-dir or --logs-repo-root or COMPOUND_LOGS_REPO_ROOT env var is required"
                )
            logs_repo_root = Path(env_val)

        repo_root = Path(os.environ.get("COMPOUND_REPO_ROOT", str(Path.cwd())))
        run_context = create_run_context(
            repo_root=repo_root.resolve(),
            logs_repo_root=logs_repo_root.resolve(),
            run_id=run_id or None,
        )
        artifact_dir = run_context.artifact_dir
        if not run_id:
            run_id = run_context.run_id

    learning = append_learning(
        artifact_dir=artifact_dir,
        text=args.text,
        target_file=args.target,
        run_id=run_id,
    )
    print(json.dumps(learning.as_dict()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
