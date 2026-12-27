"""Command classification policy for safe unattended automation."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import StrEnum
from posixpath import normpath
from typing import Literal

Shell = Literal["bash", "powershell"]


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


# A command with one of these can hold more than one command: an operator, a
# substitution ``$(...)`` or a group ``(...)``.
SHELL_META_PATTERN = re.compile(r"(\|\||&&|[|;><`\n]|\$\(|^\s*\()")
GRAPHQL_MERGE_MUTATION_PATTERN = re.compile(
    r"(mergePullRequest|enablePullRequestAutoMerge)",
    re.IGNORECASE,
)
GH_REST_MERGE_PATTERN = re.compile(r"repos/[^/]+/[^/]+/pulls/\d+/merge", re.IGNORECASE)
DROP_PATTERN = re.compile(r"\bDROP\s+(DATABASE|SCHEMA)\b", re.IGNORECASE)

# git options that come before the subcommand and take the next word as their value.
_GIT_VALUE_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"})
_WORD = r"""(?:"[^"]*"|'[^']*'|[^\s"'])+"""
# "git" and the options before the subcommand, in the text of a command.
_GIT_PREFIX = (
    r"""(?i:\bgit(?:\.exe)?)["']?\s+"""
    rf"(?:(?:-[Cc]|--(?:git-dir|work-tree|namespace|config-env))\s+{_WORD}\s+|-{_WORD}\s+)*"
)

# Subcommands that change the working tree or the history, and the two that can
# write an old version of a file over the present one (show, cat-file).
_SOFT_GIT_SUBCOMMANDS = {
    "checkout": "SOFT_GIT_CHECKOUT",
    "checkout-index": "SOFT_GIT_CHECKOUT",
    "switch": "SOFT_GIT_SWITCH",
    "restore": "SOFT_GIT_RESTORE",
    "rebase": "SOFT_GIT_REBASE",
    "merge": "SOFT_GIT_MERGE",
    "cherry-pick": "SOFT_GIT_CHERRY_PICK",
    "revert": "SOFT_GIT_REVERT",
    "show": "SOFT_GIT_SHOW",
    "cat-file": "SOFT_GIT_SHOW",
}
_SOFT_GIT_TEXT_PATTERN = re.compile(
    rf"{_GIT_PREFIX}({'|'.join(sorted(_SOFT_GIT_SUBCOMMANDS, key=len, reverse=True))})(?![\w-])"
)
_GIT_STASH_TEXT_PATTERN = re.compile(rf"{_GIT_PREFIX}stash\b(?!\s+(?:list|show)\b)")
_GIT_RESET_HARD_TEXT_PATTERN = re.compile(rf"{_GIT_PREFIX}reset\b.*--hard\b")
_GIT_PUSH_MAIN_TEXT_PATTERN = re.compile(rf"{_GIT_PREFIX}push\b.*\bmain\b")
# A push in the text of a command, with its arguments.
_GIT_PUSH_TEXT_PATTERN = re.compile(rf"{_GIT_PREFIX}push(?![\w-])([^|;&\n(){{}}]*)")
# git push options that take the next word as their value.
_GIT_PUSH_VALUE_OPTIONS = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
# git push options that send more branches than the command names.
_GIT_PUSH_ALL_OPTIONS = frozenset({"--all", "--branches", "--mirror"})
_BRANCH_NAME_PATTERN = re.compile(r"[\w./-]+")

_ENV_ASSIGNMENT_PATTERN = re.compile(r"[A-Za-z_]\w*=")
_PYTHON_PROGRAM_PATTERN = re.compile(r"python[\d.]*|pythonw|py")
_PIP_PROGRAM_PATTERN = re.compile(r"pip[\d.]*")

_CATASTROPHIC_TARGETS = frozenset({"/", "~", ".", "..", "*", "$home", "$env:userprofile"})
_DRIVE_ROOT_PATTERN = re.compile(r"[A-Za-z]:")
_WILDCARD_PATTERN = re.compile(r"[*?\[]")
# A delete in .tmp is a hard block and not a soft block: the agent corrects the
# command from this text, and no person has to answer.
_TMP_DELETE_HELP = (
    "Other sessions use .tmp too, so name each file or folder that you made, with a path relative "
    "to the repository: `rm -rf .tmp/topic .tmp/notes.json`. Do not delete .tmp itself, and do not "
    "put a wildcard directly below it. `.tmp/topic/*` is permitted. Do not ask the user."
)

# The names of Remove-Item, and its parameters that take the next word as their value.
_REMOVE_ITEM_PROGRAMS = frozenset({"remove-item", "rm", "ri", "del", "erase", "rd", "rmdir"})
_REMOVE_ITEM_VALUE_PARAMETERS = frozenset({"-erroraction", "-ea", "-include", "-exclude", "-filter"})


def _as_allowed(reason_code: str = "ALLOW_DEFAULT") -> Decision:
    return Decision(classification=Classification.ALLOWED, reason_code=reason_code)


def _as_soft(reason_code: str) -> Decision:
    return Decision(classification=Classification.SOFT_BLOCK, reason_code=reason_code)


def _as_hard(reason_code: str, details: str | None = None) -> Decision:
    return Decision(classification=Classification.HARD_BLOCK, reason_code=reason_code, details=details)


def _tokenize(segment: str, shell: Shell) -> list[str]:
    """The words of one command: the program name without its folder, then the arguments.

    Leaves out what can come before the program (``VAR=value``, the call operator
    ``&``) and before a git subcommand (``-C <path>``). Raises ``ValueError`` when a
    quotation mark has no partner.
    """
    if shell == "powershell":
        lexer = shlex.shlex(segment, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.escape = "`"
        tokens = list(lexer)
    else:
        tokens = shlex.split(segment)
    while tokens and (tokens[0] == "&" or _ENV_ASSIGNMENT_PATTERN.match(tokens[0])):
        tokens = tokens[1:]
    if not tokens:
        return []

    program = re.split(r"[\\/]", tokens[0])[-1].lower().removesuffix(".exe")
    if _PYTHON_PROGRAM_PATTERN.fullmatch(program):
        program = "python"
    elif _PIP_PROGRAM_PATTERN.fullmatch(program):
        program = "pip"
    args = tokens[1:]
    if program == "git":
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in _GIT_VALUE_OPTIONS else args[1:]
    return [program, *args]


def _short_flags(args: list[str]) -> str:
    """The letters of all the short flags: ``-r -fv`` gives ``rfv``."""
    return "".join(arg[1:] for arg in args if arg.startswith("-") and not arg.startswith("--"))


def _normalize_path(path_token: str) -> str:
    """*path_token* with ``/`` and with each ``..`` resolved: ``.tmp/../src`` gives ``src``."""
    return normpath(path_token.replace("\\", "/"))


def _path_is_ephemeral(path: str) -> bool:
    """A cache folder, or a named entry of ``.tmp``.

    ``.tmp/*`` and ``.tmp/a_*`` can match the files of another session, so they are
    not ephemeral. ``.tmp/topic/*`` names its folder, so it is.
    """
    root, _, rest = path.partition("/")
    entry = rest.partition("/")[0]
    return root in {"__pycache__", ".pytest_cache"} or (
        root == ".tmp" and entry != "" and _WILDCARD_PATTERN.search(entry) is None
    )


def _path_is_unnamed_tmp(path: str) -> bool:
    """A path in a ``.tmp`` folder that is not ephemeral: ``.tmp``, ``.tmp/*``, ``C:/repo/.tmp/a``."""
    return ".tmp" in path.split("/") and not _path_is_ephemeral(path)


def _path_is_catastrophic(path: str) -> bool:
    """A root, a home or the current folder, or all of its contents: ``/*``, ``~/*``, ``*``."""
    if path.endswith("/*"):
        path = path.removesuffix("/*") or "/"
    path = re.sub(r"^\$\{([^}]*)\}", r"$\1", path).lower()
    return path in _CATASTROPHIC_TARGETS or _DRIVE_ROOT_PATTERN.fullmatch(path) is not None


def _classify_recursive_delete(targets: list[str]) -> Decision:
    paths = [_normalize_path(target) for target in targets]
    if any(_path_is_catastrophic(path) for path in paths):
        return _as_hard("HARD_RM_RF_CATASTROPHIC")
    if any(_path_is_unnamed_tmp(path) for path in paths):
        return _as_hard("HARD_RM_RF_TMP_NOT_NAMED", _TMP_DELETE_HELP)
    if any(not _path_is_ephemeral(path) for path in paths):
        return _as_soft("SOFT_RM_RF_NON_EPHEMERAL")
    return _as_allowed("ALLOW_RM_RF_EPHEMERAL")


def _classify_rm(tokens: list[str]) -> Decision:
    """Bash ``rm -r``. Without a terminal it shows no prompt, so it needs no ``-f`` to delete a folder."""
    if tokens[0] != "rm":
        return _as_allowed()
    args = tokens[1:]
    if "r" not in _short_flags(args).lower() and "--recursive" not in args:
        return _as_allowed()
    return _classify_recursive_delete([arg for arg in args if not arg.startswith("-")])


def _classify_remove_item(tokens: list[str]) -> Decision:
    """PowerShell ``Remove-Item -Recurse``. It needs no ``-Force`` to delete a folder."""
    if tokens[0] not in _REMOVE_ITEM_PROGRAMS:
        return _as_allowed()
    recursive = False
    targets: list[str] = []
    args = iter(tokens[1:])
    for arg in args:
        if not arg.startswith("-"):
            targets.extend(part for part in arg.split(",") if part)
        elif arg.lower() in _REMOVE_ITEM_VALUE_PARAMETERS:
            next(args, None)
        elif len(arg) > 1 and "-recurse".startswith(arg.lower()):
            recursive = True
    if not recursive:
        return _as_allowed()
    if not targets:
        # The pipeline gives the targets, so the policy cannot read them.
        return _as_soft("SOFT_RM_RF_NON_EPHEMERAL")
    return _classify_recursive_delete(targets)


# Words that can come before a command in the same segment.
_SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "!", "{"})
# Programs that start the command in their arguments.
_WRAPPER_PROGRAMS = frozenset(
    {"sudo", "doas", "env", "nohup", "nice", "time", "timeout", "command", "exec", "stdbuf", "xargs"}
)
_POSIX_SHELLS = frozenset({"bash", "sh", "zsh", "dash"})
_POWERSHELLS = frozenset({"powershell", "pwsh"})
_CMD_DELETE_PROGRAMS = frozenset({"rd", "rmdir", "del", "erase"})
_WRAPPED_PROGRAMS = (
    _WRAPPER_PROGRAMS | _POSIX_SHELLS | _POWERSHELLS | _CMD_DELETE_PROGRAMS | {"cmd", "rm", "remove-item", "ri", "find"}
)
# The start and the end of each command, which includes a group, a substitution and a
# script block. In bash, a brace without a space is an expansion: ``.tmp/{a,b}``.
_COMMAND_POSITION_PATTERNS: dict[Shell, re.Pattern[str]] = {
    "bash": re.compile(r"[()`&|;\n]|\{(?=\s)|(?<=\s)\}(?=\s|$)"),
    "powershell": re.compile(r"[(){}&|;\n]"),
}
_PYTHON_RMTREE_PATTERN = re.compile(
    r"""\b(?:python[\d.]*|py)(?:\.exe)?["']?\s[^|;\n]*?-c\b.*\brmtree\b""", re.IGNORECASE | re.DOTALL
)


def _classify_find(args: list[str]) -> Decision:
    """``find`` with ``-delete`` or ``-exec rm``. A filter can limit it, so only ``.tmp`` gets a hard block."""
    executes_rm = any(
        flag in {"-exec", "-execdir", "-ok", "-okdir"} and re.split(r"[\\/]", program)[-1] == "rm"
        for flag, program in zip(args, args[1:], strict=False)
    )
    if "-delete" not in args and not executes_rm:
        return _as_allowed()
    while args and args[0] in {"-H", "-L", "-P"}:
        args = args[1:]
    paths = []
    for arg in args:
        if arg.startswith("-") or arg in {"(", "!"}:
            break
        paths.append(_normalize_path(arg))
    if paths and all(_path_is_ephemeral(path) for path in paths):
        return _as_allowed("ALLOW_RM_RF_EPHEMERAL")
    if any(_path_is_unnamed_tmp(path) for path in paths):
        return _as_hard("HARD_RM_RF_TMP_NOT_NAMED", _TMP_DELETE_HELP)
    return _as_soft("SOFT_RM_RF_NON_EPHEMERAL")


def _classify_delete_tokens(tokens: list[str], shell: Shell) -> Decision:
    """Find a recursive delete in one command, also behind a prefix or in a nested shell."""
    while tokens and tokens[0] in _SHELL_KEYWORDS:
        tokens = tokens[1:]
    if not tokens:
        return _as_allowed()
    program = re.split(r"[\\/]", tokens[0])[-1].lower().removesuffix(".exe")
    args = tokens[1:]

    if program in _WRAPPER_PROGRAMS:
        if program == "xargs":
            args = [*args, "{}"]  # the input gives more targets, which the policy cannot read
        for index, arg in enumerate(args):
            if re.split(r"[\\/]", arg)[-1].lower().removesuffix(".exe") in _WRAPPED_PROGRAMS:
                return _classify_delete_tokens(args[index:], shell)
        return _as_allowed()

    if program in _POSIX_SHELLS:
        for index, arg in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-z]*c", arg):
                return classify_command(args[index + 1], "bash")
        return _as_allowed()
    if program in _POWERSHELLS:
        for index, arg in enumerate(args):
            if len(arg) > 1 and "-command".startswith(arg.lower()):
                return classify_command(" ".join(args[index + 1 :]), "powershell")
        return _as_allowed()
    if program == "cmd":
        for index, arg in enumerate(args):
            if arg.lower() in {"/c", "//c", "/k", "//k"}:
                return _classify_delete_tokens(" ".join(args[index + 1 :]).split(), shell)
        return _as_allowed()

    if program in _CMD_DELETE_PROGRAMS and any(arg.lower() in {"/s", "//s"} for arg in args):
        return _classify_recursive_delete([arg for arg in args if not re.fullmatch(r"//?[A-Za-z]", arg)])
    if program == "find":
        return _classify_find(args)
    if program in {"remove-item", "ri"} or shell == "powershell":
        return _classify_remove_item([program, *args])
    return _classify_rm([program, *args])


def _classify_deletes(command: str, shell: Shell) -> Decision:
    """Find a recursive delete at each command position in *command*."""
    command = _LINE_CONTINUATION_PATTERNS[shell].sub(" ", command)
    worst = _as_allowed()
    if _PYTHON_RMTREE_PATTERN.search(command):
        worst = _as_soft("SOFT_RM_RF_NON_EPHEMERAL")
    # The full command comes first: a split can cut the quoted script of a nested shell.
    for index, segment in enumerate((command, *_COMMAND_POSITION_PATTERNS[shell].split(command))):
        try:
            tokens = _tokenize(segment, shell)
        except ValueError:
            # The split cut a quoted string, for example `bash -c "cd x && rm -r src"`.
            tokens = re.sub("[\"']", "", segment).split()
        if index == 0 and (not tokens or tokens[0] not in _POSIX_SHELLS | _POWERSHELLS):
            continue
        decision = _classify_delete_tokens(tokens, shell)
        if decision.classification == Classification.HARD_BLOCK:
            return decision
        if decision.classification == Classification.SOFT_BLOCK:
            worst = decision
    return worst


def _classify_git(tokens: list[str]) -> Decision:
    if tokens[0] != "git" or len(tokens) < 2:
        return _as_allowed()
    subcmd, args = tokens[1], tokens[2:]
    flags = _short_flags(args)

    if subcmd in _SOFT_GIT_SUBCOMMANDS:
        return _as_soft(_SOFT_GIT_SUBCOMMANDS[subcmd])

    if subcmd == "reset" and "--hard" in args:
        return _as_hard("HARD_GIT_RESET_HARD")

    if subcmd == "clean":
        if "d" in flags and ("f" in flags or "--force" in args):
            return _as_hard("HARD_GIT_CLEAN_FD")
        return _as_soft("SOFT_GIT_CLEAN")

    if subcmd == "stash":
        action = args[0] if args else "push"
        if action in {"list", "show"}:
            return _as_allowed()
        return _as_soft({"drop": "SOFT_GIT_STASH_DROP", "pop": "SOFT_GIT_STASH_POP"}.get(action, "SOFT_GIT_STASH"))

    if subcmd == "branch":
        delete = "d" in flags or "--delete" in args
        force = "f" in flags or "--force" in args
        if "D" in flags or (delete and force):
            if "main" in args:
                return _as_hard("HARD_GIT_BRANCH_DELETE_MAIN")
            return _as_soft("SOFT_GIT_BRANCH_FORCE_DELETE")

    if subcmd == "push":
        return _classify_git_push(args)
    return _as_allowed()


def _push_destination(ref: str) -> str:
    """The remote branch of a refspec: ``HEAD:refs/heads/topic`` gives ``topic``."""
    return ref.rpartition(":")[2].removeprefix("refs/").removeprefix("heads/")


def _names_only_other_branches(args: list[str]) -> bool:
    """True when a push names each branch that it changes, and none of them is ``main``.

    A push with no branch, with ``HEAD`` or with a variable can go to ``main``: that
    depends on the current branch, which the command does not show.
    """
    words: list[str] = []
    is_value = False
    for arg in args:
        if arg == "&" or "<" in arg or ">" in arg:  # a redirection ends the arguments of git
            break
        if is_value:
            is_value = False
        elif arg in _GIT_PUSH_VALUE_OPTIONS:
            is_value = True
        elif arg in _GIT_PUSH_ALL_OPTIONS:
            return False
        elif not arg.startswith("-"):
            words.append(arg)
    destinations = [_push_destination(ref) for ref in words[1:]]  # the first word is the remote
    return bool(destinations) and all(
        _BRANCH_NAME_PATTERN.fullmatch(name) and name not in {"HEAD", "main"} for name in destinations
    )


def _classify_git_push(args: list[str]) -> Decision:
    refs = [arg for arg in args if not arg.startswith("-")][1:]  # the first word is the remote
    if (
        "f" in _short_flags(args)
        or any(arg.startswith("--force") for arg in args)
        or any(ref.startswith("+") for ref in refs)
    ):
        return _as_hard("HARD_GIT_PUSH_FORCE")
    if refs and refs[0] == "main":
        return _as_hard("HARD_GIT_PUSH_MAIN_DIRECT")
    if any(_push_destination(ref) == "main" for ref in refs):
        return _as_hard("HARD_GIT_PUSH_MAIN_REFSPEC")
    return _as_allowed() if _names_only_other_branches(args) else _as_soft("SOFT_GIT_PUSH_BRANCH_NOT_NAMED")


def _classify_gh(tokens: list[str], command: str) -> Decision:
    if tokens[0] == "gh" and len(tokens) >= 3 and tokens[1] == "pr" and tokens[2] == "merge":
        return _as_hard("HARD_GH_PR_MERGE")

    if tokens[0] == "gh" and len(tokens) >= 3 and tokens[1] == "api":
        if any(GH_REST_MERGE_PATTERN.search(token) for token in tokens[2:]):
            return _as_hard("HARD_GH_API_REST_MERGE")
        if "graphql" in tokens[2:] and GRAPHQL_MERGE_MUTATION_PATTERN.search(command):
            return _as_hard("HARD_GH_API_GRAPHQL_MERGE_MUTATION")
    return _as_allowed()


def _classify_pip(tokens: list[str]) -> Decision:
    if tokens[0] == "pip":
        args = tokens[1:]
    elif tokens[0] == "python" and "-m" in tokens and tokens[tokens.index("-m") + 1 :][:1] == ["pip"]:
        args = tokens[tokens.index("-m") + 2 :]
    else:
        return _as_allowed()
    action = next((arg for arg in args if not arg.startswith("-")), None)
    return _as_soft("SOFT_PIP_MUTATION") if action in {"install", "uninstall"} else _as_allowed()


def _classify_python(tokens: list[str]) -> Decision:
    if tokens[0] == "python" and tokens[1:3] == ["manage.py", "makemigrations"]:
        if {"--check", "--dry-run"} & set(tokens[3:]):
            return _as_allowed()  # these two write no migration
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


def _classify_tokenized(tokens: list[str], command: str, shell: Shell) -> Decision:
    for classifier in (
        lambda: _classify_git(tokens),
        lambda: _classify_gh(tokens, command),
        lambda: _classify_remove_item(tokens) if shell == "powershell" else _classify_rm(tokens),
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


_SHELL_SPLIT_PATTERN = re.compile(r"\s*(?:\|\||&&|[|;\n])\s*")
_LINE_CONTINUATION_PATTERNS: dict[Shell, re.Pattern[str]] = {
    "bash": re.compile(r"\\\r?\n"),
    "powershell": re.compile(r"`\r?\n"),
}


def _classify_shell_wrapped(command: str, shell: Shell) -> Decision:
    command = _LINE_CONTINUATION_PATTERNS[shell].sub(" ", command)

    # Fast-path regex checks that need to see the full command string.
    if GRAPHQL_MERGE_MUTATION_PATTERN.search(command) and "gh api graphql" in command:
        return _as_hard("HARD_GH_API_GRAPHQL_MERGE_MUTATION")
    if GH_REST_MERGE_PATTERN.search(command) and "gh api" in command:
        return _as_hard("HARD_GH_API_REST_MERGE")
    if _GIT_PUSH_MAIN_TEXT_PATTERN.search(command):
        return _as_hard("HARD_GIT_PUSH_MAIN_REFSPEC")
    if _GIT_RESET_HARD_TEXT_PATTERN.search(command):
        return _as_hard("HARD_GIT_RESET_HARD")
    if re.search(r"\bgh\s+pr\s+merge\b", command):
        return _as_hard("HARD_GH_PR_MERGE")
    if re.search(r"\bcurl\b.*\|\s*(bash|sh)\b", command):
        return _as_hard("HARD_CURL_PIPE_SHELL")
    if DROP_PATTERN.search(command):
        return _as_hard("HARD_SQL_DROP")

    # Soft-block pre-pass on the text: finds a git command that is not at the start
    # of a segment, for example in `$(...)` or in a script block. A hard block in a
    # later segment still wins.
    worst = _as_allowed("ALLOW_SHELL_WRAPPED")
    if match := _SOFT_GIT_TEXT_PATTERN.search(command):
        worst = _as_soft(_SOFT_GIT_SUBCOMMANDS[match.group(1)])
    elif _GIT_STASH_TEXT_PATTERN.search(command):
        worst = _as_soft("SOFT_GIT_STASH")
    elif any(
        not _names_only_other_branches([word.strip("\"'") for word in match.group(1).split()])
        for match in _GIT_PUSH_TEXT_PATTERN.finditer(command)
    ):
        worst = _as_soft("SOFT_GIT_PUSH_BRANCH_NOT_NAMED")

    # Split on shell metacharacters and classify each segment individually
    # so that `cd foo && git checkout bar` still triggers soft-blocks.
    for segment in _SHELL_SPLIT_PATTERN.split(command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            tokens = _tokenize(segment, shell)
        except ValueError:
            continue
        if not tokens:
            continue
        decision = _classify_tokenized(tokens=tokens, command=segment, shell=shell)
        if decision.classification == Classification.HARD_BLOCK:
            return decision
        if decision.classification == Classification.SOFT_BLOCK and worst.classification == Classification.ALLOWED:
            worst = decision
    return worst


def classify_command(command: str, shell: Shell = "bash") -> Decision:
    """Classify an input command using argv-first policy matching.

    A PowerShell command always gets the check of its text too, because a script
    block (``if ($x) { ... }``) needs no shell operator.
    """

    decision = _classify_command_text(command, shell)
    if decision.classification == Classification.HARD_BLOCK:
        return decision
    delete = _classify_deletes(command, shell)
    if delete.classification == Classification.HARD_BLOCK or decision.classification == Classification.ALLOWED:
        return delete if delete.classification != Classification.ALLOWED else decision
    return decision


def _classify_command_text(command: str, shell: Shell) -> Decision:
    if shell == "powershell" or SHELL_META_PATTERN.search(command):
        return _classify_shell_wrapped(command, shell)

    try:
        tokens = _tokenize(command, shell)
    except ValueError:
        return _classify_shell_wrapped(command, shell)

    if not tokens:
        return _as_allowed("ALLOW_EMPTY")
    return _classify_tokenized(tokens=tokens, command=command, shell=shell)
