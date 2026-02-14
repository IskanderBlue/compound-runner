from pathlib import Path

from compound_runner.phases.policy import load_phase_settings


def test_load_phase_settings_from_config(tmp_path: Path) -> None:
    config = tmp_path / "phase-gates.json"
    config.write_text(
        """
{
  "phases": {
    "phase0": { "write_mode": false, "pr_mode": "disabled", "enforcement": "dry_run" },
    "phase2": { "write_mode": true, "pr_mode": "draft", "enforcement": "strict" }
  }
}
""".strip(),
        encoding="utf-8",
    )
    phase0 = load_phase_settings(config, "phase0")
    phase2 = load_phase_settings(config, "phase2")
    assert phase0.write_mode is False
    assert phase2.write_mode is True
    assert phase2.pr_mode == "draft"
