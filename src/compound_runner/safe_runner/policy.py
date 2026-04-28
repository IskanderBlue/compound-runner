"""Command classification policy for safe unattended automation."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath


class Classification(StrEnum):
    """Policy decision class."""

    ALLOWED = "allowed"
    SOFT_BLOCK = "soft_block"
    HARD_BLOCK = "hard_block"


@dataclass(frozen=True, slots=True)
class Decision:
    """Result of policy classification."""

    classification: Classification
    reason_code: str
    details: str | None = None


SHELL_META_PATTERN = re.compile(r"(\|\||&&|[|;><`])")
GRAPHQL_MERGE_MUTATION_PATTERN = re.compile(
    r"(mergePullRequest|enablePullRequestAutoMerge)",
    re.IGNORECASE,
)
GH_REST_MERGE_PATTERN = re.compile(r"repos/[^/]+/[^/]+/pulls/\d+/merge", re.IGNORECASE)
DROP_PATTERN = re.compile(r"\bDROP\s+(DATABASE|SCHEMA)\b", re.IGNORECASE)


def _as_allowed(reason_code: str = "ALLOW_DEFAULT") -> Decision:
    return Decision(classification=Classification.ALLOWED, reason_code=reason_code)


def _as_soft(reason_code: str) -> Decision:
    return Decision(classification=Classification.SOFT_BLOCK, reason_code=reason_code)


def _as_hard(reason_code: str, details: str | None = None) -> Decision:
    return Decision(classification=Classification.HARD_BLOCK, reason_code=reason_code, details=details)


def _looks_like_rm_rf(tokens: list[str]) -> bool:
    if not tokens or tokens[0] != "rm":
        return False
    flags = [token for token in tokens[1:] if token.startswith("-")]
    return any("r" in flag and "f" in flag for flag in flags)


def _path_is_ephemeral(path_token: str) -> bool:
    normalized = path_token.replace("\\", "/")
    safe_roots = (".tmp/", "__pycache__", ".pytest_cache/")
    return normalized.startswith(safe_roots) or f"/{normalized}".startswith(("/.tmp/", "/__pycache__", "/.pytest_cache/"))


def _classify_rm(tokens: list[str]) -> Decision:
    if not _looks_like_rm_rf(tokens):
        return _as_allowed()
    targets = [token for token in tokens[1:] if not token.startswith("-")]
    catastrophic = {"/", "~", "."}
    if any(target in catastrophic for target in targets):
        return _as_hard("HARD_RM_RF_CATASTROPHIC")
    if any(not _path_is_ephemeral(target) for target in targets):
        return _as_soft("SOFT_RM_RF_NON_EPHEMERAL")
    return _as_allowed("ALLOW_RM_RF_EPHEMERAL")


def _classify_git(tokens: list[str]) -> Decision:
    if len(tokens) < 2:
        return _as_allowed()
    subcmd = tokens[1]

    if subcmd == "reset" and "--hard" in tokens[2:]:
        return _as_hard("HARD_GIT_RESET_HARD")

    if subcmd == "clean":
        flags = "".join(token.replace("-", "") for token in tokens[2:] if token.startswith("-"))
        if "f" in flags and "d" in flags:
            return _as_hard("HARD_GIT_CLEAN_FD")

    if subcmd == "stash":
        if len(tokens) >= 3 and tokens[2] == "drop":
            return _as_soft("SOFT_GIT_STASH_DROP")
        if len(tokens) >= 3 and tokens[2] == "pop":
            return _as_soft("SOFT_GIT_STASH_POP")
        # bare `git stash` (no subcommand, or `git stash push`)
        if len(tokens) == 2 or (len(tokens) >= 3 and tokens[2] == "push"):
            return _as_soft("SOFT_GIT_STASH")
        return _as_allowed()

    if subcmd == "checkout":
        return _as_soft("SOFT_GIT_CHECKOUT")

    if subcmd == "switch":
        return _as_soft("SOFT_GIT_SWITCH")

    if subcmd == "restore":
        return _as_soft("SOFT_GIT_RESTORE")

    if subcmd == "rebase":
        return _as_soft("SOFT_GIT_REBASE")

    if subcmd == "merge":
        return _as_soft("SOFT_GIT_MERGE")

    if subcmd == "cherry-pick":
        return _as_soft("SOFT_GIT_CHERRY_PICK")

    if subcmd == "revert":
        return _as_soft("SOFT_GIT_REVERT")

    if subcmd == "branch" and "-D" in tokens[2:]:
        args = [token for token in tokens[2:] if token != "-D"]
        if "main" in args:
            return _as_hard("HARD_GIT_BRANCH_DELETE_MAIN")
        return _as_soft("SOFT_GIT_BRANCH_FORCE_DELETE")

    if subcmd != "push":
        return _as_allowed()

    if "--force" in tokens or "--force-with-lease" in tokens:
        return _as_hard("HARD_GIT_PUSH_FORCE")

    refs = [token for token in tokens[2:] if not token.startswith("-")]
    if len(refs) >= 2 and refs[1] == "main":
        return _as_hard("HARD_GIT_PUSH_MAIN_DIRECT")
    for ref in refs[1:]:
        if ref == ":main" or ref.endswith(":main"):
            return _as_hard("HARD_GIT_PUSH_MAIN_REFSPEC")
    return _as_allowed()


def _classify_gh(tokens: list[str], command: str) -> Decision:
    if len(tokens) >= 3 and tokens[1] == "pr" and tokens[2] == "merge":
        return _as_hard("HARD_GH_PR_MERGE")

    if len(tokens) >= 3 and tokens[1] == "api":
        if any(GH_REST_MERGE_PATTERN.search(token) for token in tokens[2:]):
            return _as_hard("HARD_GH_API_REST_MERGE")
        if "graphql" in tokens[2:] and GRAPHQL_MERGE_MUTATION_PATTERN.search(command):
            return _as_hard("HARD_GH_API_GRAPHQL_MERGE_MUTATION")
    return _as_allowed()


def _classify_pip(tokens: list[str]) -> Decision:
    if tokens[0] == "pip" and len(tokens) >= 2 and tokens[1] in {"install", "uninstall"}:
        return _as_soft("SOFT_PIP_MUTATION")
    if tokens[0] == "python" and len(tokens) >= 4 and tokens[1:4] == ["-m", "pip", "install"]:
        return _as_soft("SOFT_PIP_MUTATION")
    if tokens[0] == "python" and len(tokens) >= 4 and tokens[1:4] == ["-m", "pip", "uninstall"]:
        return _as_soft("SOFT_PIP_MUTATION")
    return _as_allowed()


def _classify_python(tokens: list[str]) -> Decision:
    if len(tokens) >= 4 and tokens[0] == "python" and tokens[1:3] == ["manage.py", "makemigrations"]:
        return _as_soft("SOFT_DJANGO_MAKEMIGRATIONS")
    return _as_allowed()


def _classify_curl(tokens: list[str], command: str) -> Decision:
    if tokens and tokens[0] == "curl" and ("| bash" in command or "| sh" in command):
        return _as_hard("HARD_CURL_PIPE_SHELL")
    return _as_allowed()


def _classify_chmod_icacls(tokens: list[str]) -> Decision:
    if tokens and tokens[0] == "chmod" and "-R" in tokens[1:]:
        return _as_hard("HARD_CHMOD_RECURSIVE")
    if tokens and tokens[0].lower() == "icacls":
        lower = " ".join(token.lower() for token in tokens[1:])
        if "/grant" in lower and ":f" in lower:
            return _as_hard("HARD_ICACLS_GRANT_FULL")
    return _as_allowed()


def _classify_sql(command: str) -> Decision:
    if DROP_PATTERN.search(command):
        return _as_hard("HARD_SQL_DROP")
    return _as_allowed()


def _classify_tokenized(tokens: list[str], command: str) -> Decision:
    for classifier in (
        lambda: _classify_git(tokens),
        lambda: _classify_gh(tokens, command),
        lambda: _classify_rm(tokens),
        lambda: _classify_pip(tokens),
        lambda: _classify_python(tokens),
        lambda: _classify_curl(tokens, command),
        lambda: _classify_chmod_icacls(tokens),
        lambda: _classify_sql(command),
    ):
        decision = classifier()
        if decision.classification != Classification.ALLOWED:
            return decision
    return _as_allowed()


_SHELL_SPLIT_PATTERN = re.compile(r"\s*(?:\|\||&&|[|;])\s*")


def _classify_shell_wrapped(command: str) -> Decision:
    # Fast-path regex checks that need to see the full command string.
    if GRAPHQL_MERGE_MUTATION_PATTERN.search(command) and "gh api graphql" in command:
        return _as_hard("HARD_GH_API_GRAPHQL_MERGE_MUTATION")
    if GH_REST_MERGE_PATTERN.search(command) and "gh api" in command:
        return _as_hard("HARD_GH_API_REST_MERGE")
    if re.search(r"\bgit\s+push\b.*\b(main|:main)\b", command):
        return _as_hard("HARD_GIT_PUSH_MAIN_REFSPEC")
    if re.search(r"\bgh\s+pr\s+merge\b", command):
        return _as_hard("HARD_GH_PR_MERGE")
    if re.search(r"\bcurl\b.*\|\s*(bash|sh)\b", command):
        return _as_hard("HARD_CURL_PIPE_SHELL")
    if DROP_PATTERN.search(command):
        return _as_hard("HARD_SQL_DROP")

    # git show/cat-file with output redirect overwrites working tree files,
    # equivalent to `git checkout -- <path>`.
    if re.search(r"\bgit\s+(show|cat-file)\b.*>", command):
        return _as_soft("SOFT_GIT_SHOW_REDIRECT")

    # Soft-block pre-pass: catch mutating git ops even when wrapped in shell
    # composition (`2>&1`, `| head`, redirects). These mirror the argv-based
    # rules in `_classify_git`, but argv-only matching is bypassed when shlex
    # tokenizes redirect operators (`2>&1`) as if they were subcommand args.
    if re.search(r"\bgit\s+stash\b(?!\s+(?:list|show))", command):
        return _as_soft("SOFT_GIT_STASH")
    if re.search(r"\bgit\s+checkout\b", command):
        return _as_soft("SOFT_GIT_CHECKOUT")
    if re.search(r"\bgit\s+switch\b", command):
        return _as_soft("SOFT_GIT_SWITCH")
    if re.search(r"\bgit\s+restore\b", command):
        return _as_soft("SOFT_GIT_RESTORE")
    if re.search(r"\bgit\s+reset\b.*\b--hard\b", command):
        return _as_hard("HARD_GIT_RESET_HARD")
    if re.search(r"\bgit\s+rebase\b", command):
        return _as_soft("SOFT_GIT_REBASE")
    if re.search(r"\bgit\s+merge\b", command):
        return _as_soft("SOFT_GIT_MERGE")
    if re.search(r"\bgit\s+cherry-pick\b", command):
        return _as_soft("SOFT_GIT_CHERRY_PICK")
    if re.search(r"\bgit\s+revert\b", command):
        return _as_soft("SOFT_GIT_REVERT")

    # Split on shell metacharacters and classify each segment individually
    # so that `cd foo && git checkout bar` still triggers soft-blocks.
    worst = _as_allowed("ALLOW_SHELL_WRAPPED")
    for segment in _SHELL_SPLIT_PATTERN.split(command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            tokens = shlex.split(segment)
        except ValueError:
            continue
        if not tokens:
            continue
        tokens = [str(PurePosixPath(token)) if "\\" in token else token for token in tokens]
        decision = _classify_tokenized(tokens=tokens, command=segment)
        if decision.classification == Classification.HARD_BLOCK:
            return decision
        if decision.classification == Classification.SOFT_BLOCK and worst.classification == Classification.ALLOWED:
            worst = decision
    return worst


def classify_command(command: str) -> Decision:
    """Classify an input command using argv-first policy matching."""

    if SHELL_META_PATTERN.search(command):
        return _classify_shell_wrapped(command)

    try:
        tokens = shlex.split(command)
    except ValueError:
        return _classify_shell_wrapped(command)

    if not tokens:
        return _as_allowed("ALLOW_EMPTY")

    # Normalize obvious path-only refs to avoid false negatives in token matching.
    tokens = [str(PurePosixPath(token)) if "\\" in token else token for token in tokens]
    return _classify_tokenized(tokens=tokens, command=command)
