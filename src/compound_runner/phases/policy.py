"""Phase 0-3 rollout settings loaded from config."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class PhaseSettings:
    phase: str
    write_mode: bool
    pr_mode: str
    enforcement: str


def load_phase_settings(config_path: Path, phase: str) -> PhaseSettings:
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    phases = payload.get("phases")
    if not isinstance(phases, dict):
        raise ValueError("phase config requires a 'phases' object")

    selected = phases.get(phase)
    if not isinstance(selected, dict):
        raise ValueError(f"phase '{phase}' not found in phase config")

    write_mode = selected.get("write_mode")
    pr_mode = selected.get("pr_mode")
    enforcement = selected.get("enforcement")
    if not isinstance(write_mode, bool):
        raise ValueError(f"{phase}.write_mode must be a boolean")
    if pr_mode not in {"disabled", "draft"}:
        raise ValueError(f"{phase}.pr_mode must be one of: disabled, draft")
    if enforcement not in {"dry_run", "strict"}:
        raise ValueError(f"{phase}.enforcement must be one of: dry_run, strict")

    return PhaseSettings(
        phase=phase,
        write_mode=write_mode,
        pr_mode=pr_mode,
        enforcement=enforcement,
    )
