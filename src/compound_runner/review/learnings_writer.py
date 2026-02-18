"""Structured learnings writer for agent use during task execution."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


EXPLICIT_LEARNINGS_FILENAME = "explicit-learnings.jsonl"


@dataclass(frozen=True, slots=True)
class ExplicitLearning:
    text: str
    target_file: str
    timestamp: str
    source: str
    run_id: str

    def as_dict(self) -> dict[str, str]:
        return {
            "text": self.text,
            "target_file": self.target_file,
            "timestamp": self.timestamp,
            "source": self.source,
            "run_id": self.run_id,
        }


def append_learning(
    artifact_dir: Path,
    text: str,
    *,
    target_file: str = "AGENTS.md",
    run_id: str = "",
    source: str = "agent_explicit",
) -> ExplicitLearning:
    """Append one explicit learning to the run's artifact directory."""
    if target_file not in ("AGENTS.md", "CLAUDE.md"):
        raise ValueError(f"target_file must be AGENTS.md or CLAUDE.md, got: {target_file!r}")
    if not text.strip():
        raise ValueError("Learning text must not be empty")

    learning = ExplicitLearning(
        text=text.strip(),
        target_file=target_file,
        timestamp=datetime.now(UTC).isoformat(),
        source=source,
        run_id=run_id,
    )
    path = artifact_dir / EXPLICIT_LEARNINGS_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(learning.as_dict(), ensure_ascii=True))
        f.write("\n")
    return learning


def read_explicit_learnings(artifact_dir: Path) -> list[ExplicitLearning]:
    """Read all explicit learnings from a run's artifact directory."""
    path = artifact_dir / EXPLICIT_LEARNINGS_FILENAME
    if not path.exists():
        return []

    learnings: list[ExplicitLearning] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        learnings.append(ExplicitLearning(
            text=obj.get("text", ""),
            target_file=obj.get("target_file", "AGENTS.md"),
            timestamp=obj.get("timestamp", ""),
            source=obj.get("source", "agent_explicit"),
            run_id=obj.get("run_id", ""),
        ))
    return learnings
