## Task

Improve PDF mapping quality in `CodeChronicleMapping` with strict sequencing and validation.

run_branch: automation/codechroniclemapping-pdf-remap

### Scope Order
1. NBC
2. Two Ontario PDFs
3. Remaining national codes
4. Other provinces

### Required Fix Focus (from TODO)
- Fix title extraction bug where section IDs can be repeated as titles (example: `3.3.1.21` should have title `Exhaust Ventilation and Explosion Venting`).
- Capture section continuation across pages.
- Improve `bbox` capture so it includes section content region (at minimum first-page section body, not title-only).

### Mapping Success Criteria
- Existing repo tests pass (`pytest`).
- Lint passes (`ruff check src/ tests/`).
- Map schema validation passes (`chronicle-mapping validate <generated-map>`).
- No duplicate `sections[].id` values in generated maps.
- No section where `title` equals the section-number pattern when a textual heading exists.
- Continuation metadata is present and correct for sections spanning multiple pages.
- `bbox` quality check passes:
  - Non-zero area.
  - Not title-only for known long sections.
  - Multi-page sections represented with either multi-bbox coverage or explicit continuation fields.
- Regression check for known issue:
  - `3.3.1.21` title resolves to `Exhaust Ventilation and Explosion Venting`.

```allowed_commands
# One explicit argv template per line for approved soft-block commands.
python -m pip install -e .
pip install -e .
```
