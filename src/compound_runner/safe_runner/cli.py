"""CLI for safe-runner policy wrapper."""

from __future__ import annotations

import argparse
from pathlib import Path

from .runner import SafeRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="safe-runner policy wrapper")
    parser.add_argument(
        "--task-md",
        type=Path,
        help="Path to task markdown containing allowed_commands preapprovals",
    )
    parser.add_argument(
        "--commands-log",
        type=Path,
        help="Path to append command decision log (jsonl)",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command to execute")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.error("missing command to execute")

    command_parts = list(args.command)
    if command_parts and command_parts[0] == "--":
        command_parts = command_parts[1:]
    if not command_parts:
        parser.error("missing command to execute")

    command = " ".join(command_parts)
    runner = SafeRunner(task_md_path=args.task_md, commands_log_path=args.commands_log)
    result = runner.run(command)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="")
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
