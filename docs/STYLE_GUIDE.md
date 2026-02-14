# Compound Runner Style Guide

This document captures coding and repository conventions for `compound-runner`.

## Scope
- Applies to Python code in `src/compound_runner/`, scripts in `scripts/`, and tests in `tests/`.
- This guide adapts relevant conventions from `CodeChronicle` while excluding framework-specific sections that do not apply here.

## Project Structure
```text
compound-runner/
├── config/                  # Runtime config (for example quality gates)
├── docs/                    # Policy and design docs
├── scripts/compound/        # Executable wrappers and launch scripts
├── src/compound_runner/     # Python package code
│   ├── safe_runner/         # Policy enforcement and command execution
│   └── quality_gates/       # Gate execution and limit checks
└── tests/                   # Pytest suite
```

## Python Conventions

### Import Order
1. Standard library
2. Third-party dependencies
3. Local package imports

### Naming
- Files/modules: `snake_case.py`
- Classes/dataclasses/enums: `PascalCase`
- Functions/variables: `snake_case`
- Constants: `UPPER_SNAKE_CASE`

### Type Hints
- Use type hints for public function signatures.
- Prefer concrete container types (`list[str]`, `tuple[str, ...]`, `dict[str, object]`) over untyped containers.

### Data Models
- Prefer `@dataclass(frozen=True, slots=True)` for immutable result/summary records.
- Keep CLI parsing separate from core logic so behavior is testable without shell execution.

### Errors and Failure Modes
- Fail closed for policy/security decisions.
- Raise specific exceptions for contract/config parse errors.
- Return explicit non-zero exit codes for blocked policy paths and failed required gates.

### Logging and Artifacts
- Prefer machine-readable JSON artifacts for automation outputs.
- Keep artifact schema stable and additive.
- Avoid printing secrets or raw credentials in logs/errors.

## Safe-Runner and Gate Conventions
- Treat task markdown (`allowed_commands`) as read-only runtime input.
- Match command policies on argv tokens first; shell-regex fallback only when tokenization is unavailable.
- New denylist rules must include:
  - A reason code
  - Unit tests for allowed and blocked behavior
- Gate changes should be config-driven in `config/quality-gates.json` where possible.

## Testing Conventions
- Use `pytest`.
- Test files: `test_*.py`.
- Test names should describe behavior (`test_soft_block_requires_preapproval`).
- Cover both positive and negative policy paths.
- When mocking subprocess calls, assert both exit behavior and reason/outcome fields.

## Script Conventions
- Keep wrapper scripts thin: bootstrap path/env and call package CLI.
- Put business logic in `src/compound_runner/`, not in shell wrappers.
- Use ASCII in scripts/docs unless non-ASCII is required.

## Git Conventions
- Use descriptive, multiline commit messages for non-trivial changes.
- Keep commits scoped to one work package or coherent unit of behavior.
- Do not mix unrelated refactors with policy/behavior changes.

## Documentation Conventions
- Update `README.md` for any new user-facing command/script.
- Add or update `docs/*.md` for policy/contract/schema changes.
- When adding JSON artifacts, document required top-level fields and exit semantics.
