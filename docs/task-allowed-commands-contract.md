# Task `allowed_commands` Contract

Task definitions that preapprove soft-block commands must contain exactly one fenced code block named `allowed_commands`.

## Parser spec
- The fence header must be exactly ```` ```allowed_commands ````.
- Exactly one `allowed_commands` block is required.
- Each non-empty, non-comment line inside the block is one explicit argv template.
- Templates are parsed with shell-like quoting.
- Wildcards and shell control/meta operators are rejected: `* ? [ ] | && || ; > < \``

## Valid example

```md
## Task
Apply one dependency update and validate tests.

```allowed_commands
pip install requests==2.32.3
python -m pip uninstall -y urllib3
python manage.py makemigrations billing
```
```

## Invalid example

```md
## Task
Apply schema updates.

```allowed_commands
python manage.py *
pip install "requests>=2.0" && pytest
```
```

Why invalid:
- `python manage.py *` contains a wildcard.
- `&&` is a shell control operator rather than an explicit argv template.
