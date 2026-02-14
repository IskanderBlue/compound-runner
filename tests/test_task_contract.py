from pathlib import Path

import pytest

from compound_runner.safe_runner.task_contract import (
    TaskContractError,
    load_allowed_command_templates,
    parse_requested_run_branch,
    parse_allowed_commands_block,
)


def test_parse_valid_allowed_commands_block() -> None:
    markdown = """
## Task

```allowed_commands
pip install requests==2.32.3
python manage.py makemigrations billing
```
"""
    templates = parse_allowed_commands_block(markdown)
    assert [template.argv for template in templates] == [
        ("pip", "install", "requests==2.32.3"),
        ("python", "manage.py", "makemigrations", "billing"),
    ]


def test_parse_rejects_invalid_template() -> None:
    markdown = """
```allowed_commands
python manage.py *
```
"""
    with pytest.raises(TaskContractError):
        parse_allowed_commands_block(markdown)


def test_parse_requires_exactly_one_block(tmp_path: Path) -> None:
    task_md = tmp_path / "task.md"
    task_md.write_text("# no block", encoding="utf-8")
    with pytest.raises(TaskContractError):
        load_allowed_command_templates(task_md)


def test_parse_optional_run_branch() -> None:
    markdown = """
run_branch: automation/mapping-updates

```allowed_commands
pip install requests==2.32.3
```
"""
    assert parse_requested_run_branch(markdown) == "automation/mapping-updates"


def test_parse_rejects_primary_run_branch() -> None:
    markdown = """
branch: main

```allowed_commands
pip install requests==2.32.3
```
"""
    with pytest.raises(TaskContractError):
        parse_requested_run_branch(markdown)
