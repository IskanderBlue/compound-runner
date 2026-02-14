"""Task markdown contract parser for per-task allowed soft-block commands."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path


CODE_FENCE_PATTERN = re.compile(
    r"^```allowed_commands\s*\n(?P<body>.*?)\n```",
    re.MULTILINE | re.DOTALL,
)

FORBIDDEN_TEMPLATE_TOKENS = {"*", "?", "[", "]", "|", "&&", "||", ";", ">", "<", "`"}
RUN_BRANCH_PATTERN = re.compile(
    r"^\s*(?:run_branch|branch)\s*:\s*(?P<branch>[A-Za-z0-9._/-]+)\s*$",
    re.MULTILINE,
)


class TaskContractError(ValueError):
    """Raised when task markdown does not satisfy the `allowed_commands` contract."""


@dataclass(frozen=True, slots=True)
class CommandTemplate:
    """Explicit argv template entry loaded from a task contract."""

    argv: tuple[str, ...]
    source_line: int


def _parse_template_line(line: str, source_line: int) -> CommandTemplate:
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        raise TaskContractError(f"Invalid quoting in allowed_commands line {source_line}") from exc
    if not tokens:
        raise TaskContractError(f"Empty command template at line {source_line}")
    for token in tokens:
        if any(forbidden in token for forbidden in FORBIDDEN_TEMPLATE_TOKENS):
            raise TaskContractError(
                f"Disallowed wildcard or shell meta token in line {source_line}: {token!r}"
            )
    return CommandTemplate(argv=tuple(tokens), source_line=source_line)


def parse_allowed_commands_block(markdown: str) -> list[CommandTemplate]:
    """Parse exactly one ```allowed_commands``` fenced block from markdown."""

    matches = list(CODE_FENCE_PATTERN.finditer(markdown))
    if not matches:
        raise TaskContractError("Missing required ```allowed_commands``` fenced block")
    if len(matches) > 1:
        raise TaskContractError("Multiple ```allowed_commands``` blocks found; exactly one required")

    body = matches[0].group("body")
    templates: list[CommandTemplate] = []
    for idx, raw_line in enumerate(body.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        templates.append(_parse_template_line(line=line, source_line=idx))
    return templates


def get_allowed_commands_block_body(markdown: str) -> str:
    """Extract the raw body of the single required allowed_commands code fence."""

    matches = list(CODE_FENCE_PATTERN.finditer(markdown))
    if not matches:
        raise TaskContractError("Missing required ```allowed_commands``` fenced block")
    if len(matches) > 1:
        raise TaskContractError("Multiple ```allowed_commands``` blocks found; exactly one required")
    return matches[0].group("body")


def load_allowed_command_templates(task_md_path: Path) -> list[tuple[str, ...]]:
    """Load command templates from a task markdown contract file."""

    markdown = task_md_path.read_text(encoding="utf-8")
    templates = parse_allowed_commands_block(markdown)
    return [template.argv for template in templates]


def parse_requested_run_branch(markdown: str) -> str | None:
    """Parse optional run branch from task markdown.

    Accepted keys: `run_branch:` or `branch:`.
    """

    matches = list(RUN_BRANCH_PATTERN.finditer(markdown))
    if not matches:
        return None
    if len(matches) > 1:
        raise TaskContractError("Multiple run_branch/branch entries found; at most one allowed")

    branch = matches[0].group("branch")
    if branch in {"main", "master"}:
        raise TaskContractError("run_branch cannot target protected primary branch")
    if branch.startswith("-") or branch.endswith("/") or ".." in branch or "@{" in branch:
        raise TaskContractError(f"Invalid run_branch value: {branch!r}")
    return branch


def load_requested_run_branch(task_md_path: Path) -> str | None:
    """Load optional run branch from task markdown contract file."""

    markdown = task_md_path.read_text(encoding="utf-8")
    return parse_requested_run_branch(markdown)
