#!/usr/bin/env python3
"""Amp permission delegate bridging Amp's delegate protocol to safe-runner policy.

Amp delegate contract:
- AGENT_TOOL_NAME env var identifies the tool (e.g. "Bash").
- Tool arguments arrive as JSON on stdin (e.g. {"cmd": "git push origin main"}).
- Exit 0 = allow, 1 = ask (interactive prompt), 2 = reject.
- stderr on exit 2 is passed back to the model.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from datetime import UTC, datetime
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[2] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from compound_runner.observability.redaction import redact_payload
from compound_runner.safe_runner.policy import Classification, classify_command
from compound_runner.safe_runner.task_contract import load_allowed_command_templates


def _log_event(payload: dict[str, object]) -> None:
    log_path = os.environ.get("COMMANDS_LOG")
    if not log_path:
        return
    redacted, _summary = redact_payload(payload)
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(redacted, ensure_ascii=True))
        f.write("\n")


def main() -> int:
    tool_name = os.environ.get("AGENT_TOOL_NAME", "")
    if tool_name != "Bash":
        return 0

    try:
        tool_args = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        print("Failed to parse tool arguments from stdin.", file=sys.stderr)
        return 2

    command = tool_args.get("cmd", "")
    if not command:
        return 0

    timestamp = datetime.now(UTC).isoformat()
    decision = classify_command(command)

    if decision.classification == Classification.HARD_BLOCK:
        _log_event({
            "ts": timestamp,
            "command": command,
            "classification": decision.classification.value,
            "reason_code": decision.reason_code,
            "outcome": "delegate_reject",
        })
        print(
            f"Blocked by safe-runner policy: {decision.reason_code}. "
            f"{decision.details or 'Hard-block denylist.'}",
            file=sys.stderr,
        )
        return 2

    if decision.classification == Classification.SOFT_BLOCK:
        task_md = os.environ.get("TASK_MD")
        approved = False
        if task_md:
            try:
                templates = set(load_allowed_command_templates(Path(task_md)))
                argv = tuple(shlex.split(command))
                approved = argv in templates
            except (ValueError, OSError):
                approved = False

        if not approved:
            _log_event({
                "ts": timestamp,
                "command": command,
                "classification": decision.classification.value,
                "reason_code": "SOFT_BLOCK_NOT_PREAPPROVED",
                "outcome": "delegate_reject",
            })
            print(
                "Soft-block command not preapproved in task allowed_commands.",
                file=sys.stderr,
            )
            return 2

    _log_event({
        "ts": timestamp,
        "command": command,
        "classification": decision.classification.value,
        "reason_code": decision.reason_code,
        "outcome": "delegate_allow",
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
