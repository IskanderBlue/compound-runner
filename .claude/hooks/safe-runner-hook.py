"""Claude Code PreToolUse hook that enforces safe-runner policy on Bash commands.

Reads the tool input from stdin, classifies the command using the safe-runner
policy engine, and outputs a permission decision as JSON on stdout.

- hard_block  → deny  (tool call blocked, reason shown to Claude)
- soft_block  → ask   (user prompted with reason)
- allowed     → no output, exit 0 (normal Claude Code permission flow)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Add the src directory to sys.path so we can import without installing.
_SRC_DIR = str(Path(__file__).resolve().parents[2] / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from compound_runner.safe_runner.policy import Classification, classify_command


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # If we can't parse input, don't block.

    command = payload.get("tool_input", {}).get("command")
    if not command:
        return 0

    shell = "powershell" if payload.get("tool_name") == "PowerShell" else "bash"
    decision = classify_command(command, shell)

    if decision.classification == Classification.HARD_BLOCK:
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": (
                        f"[safe-runner] HARD BLOCK ({decision.reason_code}): "
                        f"{decision.details or 'Blocked by hard denylist policy.'} "
                        f"Choose a different approach."
                    ),
                },
            },
            sys.stdout,
        )
        return 0

    if decision.classification == Classification.SOFT_BLOCK:
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": (
                        f"[safe-runner] SOFT BLOCK ({decision.reason_code}): "
                        f"This command requires explicit approval."
                    ),
                },
            },
            sys.stdout,
        )
        return 0

    # Classification.ALLOWED — let normal Claude Code permission flow handle it.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
