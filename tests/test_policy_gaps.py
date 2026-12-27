"""Commands that passed the policy although a rule names them, and their allowed neighbours."""

import pytest

from compound_runner.safe_runner.policy import Classification, classify_command

SOFT = Classification.SOFT_BLOCK
HARD = Classification.HARD_BLOCK


@pytest.mark.parametrize(
    ("command", "classification", "reason_code"),
    [
        # git show and git cat-file, in each form
        ("git show HEAD:src/foo.py", SOFT, "SOFT_GIT_SHOW"),
        ("git show HEAD | head -5", SOFT, "SOFT_GIT_SHOW"),
        ("git cat-file -p HEAD", SOFT, "SOFT_GIT_SHOW"),
        # each form of a forced push
        ("git push -f origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push -uf origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push -f origin feature 2>&1", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push --force-with-lease=feature origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push origin +feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push origin HEAD:refs/heads/main", HARD, "HARD_GIT_PUSH_MAIN_REFSPEC"),
        ("git push origin HEAD:heads/main", HARD, "HARD_GIT_PUSH_MAIN_REFSPEC"),
        # a push that does not name its branch can go to main
        ("git push", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push -u origin HEAD", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin @", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin feature HEAD", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin $BRANCH", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push --all origin", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push --tags origin", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push -o ci.skip origin", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin 2>&1", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("git push origin > push.log", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("cd ../other && git push", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        # a substitution or a group, with no other shell operator
        ("echo $(git push origin)", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("(git push)", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("echo $(git checkout topic)", SOFT, "SOFT_GIT_CHECKOUT"),
        ("echo $(git push origin main)", HARD, "HARD_GIT_PUSH_MAIN_REFSPEC"),
        ("git push; git push --force origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        # rm with split or long flags
        ("rm -r -f src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -f -R src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm --recursive --force src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -r -f /", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf ./", HARD, "HARD_RM_RF_CATASTROPHIC"),
        # rm without the force flag
        ("rm -r src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm --recursive src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -r ~", HARD, "HARD_RM_RF_CATASTROPHIC"),
        # all the contents of a root or a home folder
        ("rm -rf /*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf ~/*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf C:/*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf ${HOME}", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ('rm -r "${HOME}"/*', HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("(rm -rf ${HOME}/*)", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf ${HOME}/topic", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -rf src/*", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # all the contents of the current folder
        ("rm -rf *", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf ./*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("cd src && rm -r *", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("rm -rf *.egg-info", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a wildcard that can match the files of another session in .tmp
        ("rm -rf .tmp/*", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("rm -rf .tmp/topic_*.json", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("rm -rf .tmp/topic .tmp/topic_?", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("rm -rf .tmp/*/logs", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("find .tmp/* -delete", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        # the other deletes in .tmp that the agent must correct
        ("rm -rf .tmp", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("rm -rf .tmp/* src", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("rm -rf /c/repo/.tmp/topic", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("bash -c 'rm -rf .tmp/*'", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("find .tmp -name '*.log' -delete", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        # a delete behind a prefix
        ("sudo rm -rf /", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("sudo -u root rm -r src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("timeout 10 /bin/rm -r src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("ls | xargs rm -rf", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("ls | xargs -n 1 rm -rf .tmp/topic", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a delete in a nested shell
        ("bash -c 'rm -rf src'", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("bash -lc 'rm -rf ~'", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ('bash -c "cd x && rm -rf src"', SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("powershell -NoProfile -c 'Remove-Item -Recurse src'", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ('pwsh -Command "ls; Remove-Item -Recurse src"', SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("cmd //c rmdir //s //q src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a delete in a group, a substitution or a block
        ("(rm -rf src)", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("{ rm -rf src; }", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("echo $(rm -rf src)", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ('echo "$(rm -rf /)"', HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("echo `rm -rf src`", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("if true; then rm -rf src; fi", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("for x in a b; do rm -rf $x; done", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("sleep 1 & rm -rf src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a delete by a different program
        ("find src -delete", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("find . -name '*.pyc' -delete", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("find src -exec rm -rf {} +", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("python -c \"import shutil; shutil.rmtree('src')\"", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a soft block does not hide a hard delete in a group
        ("git checkout topic && (rm -rf /)", HARD, "HARD_RM_RF_CATASTROPHIC"),
        # a path that leaves the temporary folder
        ("rm -rf .tmp/../src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -rf .tmp/topic/../../src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -rf .tmp/..", HARD, "HARD_RM_RF_CATASTROPHIC"),
        # pip through a path, a version or an option
        ("venv/Scripts/python.exe -m pip install ruff", SOFT, "SOFT_PIP_MUTATION"),
        ("venv/Scripts/pip.exe uninstall ruff", SOFT, "SOFT_PIP_MUTATION"),
        ("python3 -I -m pip install ruff", SOFT, "SOFT_PIP_MUTATION"),
        ("py -3.12 -m pip install ruff", SOFT, "SOFT_PIP_MUTATION"),
        ("PIP_NO_INPUT=1 pip install ruff", SOFT, "SOFT_PIP_MUTATION"),
        # options between git and the subcommand
        ("git -C ../other checkout main", SOFT, "SOFT_GIT_CHECKOUT"),
        ("git -C '../my repo' checkout main | head", SOFT, "SOFT_GIT_CHECKOUT"),
        ("git -c core.pager=cat --no-pager show HEAD", SOFT, "SOFT_GIT_SHOW"),
        ("git --git-dir ../x/.git --work-tree=../x restore . 2>&1", SOFT, "SOFT_GIT_RESTORE"),
        ("git -C ../other reset --hard | cat", HARD, "HARD_GIT_RESET_HARD"),
        ("git -C ../other push --force origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git.exe checkout main", SOFT, "SOFT_GIT_CHECKOUT"),
        # checkout-index without a shell operator
        ("git checkout-index -a -f", SOFT, "SOFT_GIT_CHECKOUT"),
        # the other commands that the repository rules forbid
        ("git clean -f", SOFT, "SOFT_GIT_CLEAN"),
        ("git clean -f -d", HARD, "HARD_GIT_CLEAN_FD"),
        ("git stash apply", SOFT, "SOFT_GIT_STASH"),
        ("git stash clear", SOFT, "SOFT_GIT_STASH"),
        ("git branch --delete --force topic", SOFT, "SOFT_GIT_BRANCH_FORCE_DELETE"),
        ("venv/Scripts/python.exe manage.py makemigrations", SOFT, "SOFT_DJANGO_MAKEMIGRATIONS"),
        # a command on a later line
        ("cd ../other\nrm -rf src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("cd ../other\ngit push -f origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("rm -r \\\n  -f src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        # a soft block does not hide a later hard block
        ("git checkout topic && git clean -fd", HARD, "HARD_GIT_CLEAN_FD"),
    ],
)
def test_blocks(command: str, classification: Classification, reason_code: str) -> None:
    decision = classify_command(command)
    assert (decision.classification, decision.reason_code) == (classification, reason_code)


def test_tmp_block_tells_the_agent_what_to_do() -> None:
    details = classify_command("rm -rf .tmp/*").details
    assert details is not None
    assert "name each file or folder" in details


@pytest.mark.parametrize(
    "command",
    [
        "git push -u origin feature",
        "git push origin feature 2>&1 | tail -3",
        "git push origin HEAD:feature",
        "git push origin 'feature/topic' && git status",
        "git push -o ci.skip origin feature",
        "git push origin --delete feature",
        "(git push origin feature)",
        "echo $(git status)",
        "git -C ../other status",
        "git -C ../other log -p -- src/foo.py | head",
        "git merge-base main HEAD | cat",
        "git show-ref --heads | cat",
        "git branch -d topic",
        "git stash show",
        "rm -r -f .tmp/topic",
        "rm -rf .tmp/topic/*",
        "rm -rf .tmp/topic/*.json",
        "rm -rf __pycache__/*",
        "rm .tmp/topic_*.json",
        "rm -rf src/../.tmp/topic",
        "rm -f src/foo.py",
        "rm --force src/foo.py",
        "rm -r .tmp/topic",
        "rm -rf .tmp/topic/{a,b}",
        "sudo rm -rf .tmp/topic",
        "bash -c 'rm -rf .tmp/topic'",
        "(cd src && ls); rm -r .tmp/topic",
        "find .tmp/topic -name '*.log' -delete",
        "find src -name '*.py' -exec grep -l rm {} +",
        "find src -name '*.py' | xargs grep -rn rm",
        "grep -rn 'rm -rf src' docs",
        "git commit -m 'block rm -r src'",
        "rmdir src",
        "python -c \"print('hello')\"",
        "grep -rn rmtree src",
        "venv/Scripts/python.exe -m pip list",
        "venv/Scripts/python.exe manage.py makemigrations --check --dry-run",
        "venv/Scripts/python.exe -m pytest tests -q\nls -la",
    ],
)
def test_allows(command: str) -> None:
    assert classify_command(command).classification == Classification.ALLOWED


@pytest.mark.parametrize(
    ("command", "classification", "reason_code"),
    [
        ("git checkout main", SOFT, "SOFT_GIT_CHECKOUT"),
        ('& "C:\\Program Files\\Git\\cmd\\git.exe" -C "C:\\my repo" checkout main', SOFT, "SOFT_GIT_CHECKOUT"),
        ("if ($x) { git restore . }", SOFT, "SOFT_GIT_RESTORE"),
        ("git status; git push -f origin feature", HARD, "HARD_GIT_PUSH_FORCE"),
        ("git push", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("if ($x) { git push origin }", SOFT, "SOFT_GIT_PUSH_BRANCH_NOT_NAMED"),
        ("venv\\Scripts\\python.exe -m pip install ruff", SOFT, "SOFT_PIP_MUTATION"),
        ("Remove-Item -Recurse -Force src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("remove-item -r .tmp\\..\\src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("Remove-Item -Recurse -Path .tmp\\a,src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("Get-ChildItem src | Remove-Item -Recurse", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("rm -Recurse -Force C:\\", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("Remove-Item -Recurse $HOME", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("Remove-Item -Recurse `\n  -Force src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("Remove-Item -Recurse C:\\*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("Remove-Item -Recurse *", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("Remove-Item -Recurse .tmp\\*", HARD, "HARD_RM_RF_TMP_NOT_NAMED"),
        ("Remove-Item -Recurse ${env:USERPROFILE}\\*", HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("if ($x) { Remove-Item -Recurse src }", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("ls | % {Remove-Item -Recurse $_}", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ("cmd /c rmdir /s /q src", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
        ('cmd /c "rd /s /q C:\\"', HARD, "HARD_RM_RF_CATASTROPHIC"),
        ("bash -c 'rm -r src'", SOFT, "SOFT_RM_RF_NON_EPHEMERAL"),
    ],
)
def test_blocks_in_powershell(command: str, classification: Classification, reason_code: str) -> None:
    decision = classify_command(command, shell="powershell")
    assert (decision.classification, decision.reason_code) == (classification, reason_code)


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item -Recurse -Force .tmp\\topic",
        "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue .tmp\\topic",
        "Remove-Item -Recurse -Confirm:$false -LiteralPath '.tmp\\topic'",
        "Remove-Item src\\foo.py",
        "if ($x) { Remove-Item -Recurse .tmp\\topic }",
        "cmd /c rmdir /s /q .tmp\\topic",
        "Get-ChildItem -Recurse src | Select-Object -First 5",
        "git status && git log --oneline -5",
        "$env:PYTHONPATH = 'src'; venv\\Scripts\\python.exe -m pytest tests",
    ],
)
def test_allows_in_powershell(command: str) -> None:
    assert classify_command(command, shell="powershell").classification == Classification.ALLOWED
