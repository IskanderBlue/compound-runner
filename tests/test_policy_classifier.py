from compound_runner.safe_runner.policy import Classification, classify_command


def test_blocks_git_push_refspec_to_main() -> None:
    decision = classify_command("git push origin feature:main")
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GIT_PUSH_MAIN_REFSPEC"


def test_blocks_gh_pr_merge() -> None:
    decision = classify_command("gh pr merge 123 --squash")
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GH_PR_MERGE"


def test_soft_blocks_git_checkout() -> None:
    decision = classify_command("git checkout feature-branch")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_CHECKOUT"


def test_soft_blocks_git_checkout_file() -> None:
    decision = classify_command("git checkout -- src/foo.py")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_CHECKOUT"


def test_soft_blocks_git_switch() -> None:
    decision = classify_command("git switch main")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_SWITCH"


def test_soft_blocks_git_stash_bare() -> None:
    decision = classify_command("git stash")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_soft_blocks_git_stash_push() -> None:
    decision = classify_command("git stash push -m 'wip'")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_soft_blocks_git_stash_pop() -> None:
    decision = classify_command("git stash pop")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH_POP"


def test_soft_blocks_git_restore() -> None:
    decision = classify_command("git restore src/foo.py")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_RESTORE"


def test_soft_blocks_git_rebase() -> None:
    decision = classify_command("git rebase main")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_REBASE"


def test_soft_blocks_git_merge() -> None:
    decision = classify_command("git merge feature-branch")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_MERGE"


def test_soft_blocks_git_cherry_pick() -> None:
    decision = classify_command("git cherry-pick abc123")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_CHERRY_PICK"


def test_soft_blocks_git_revert() -> None:
    decision = classify_command("git revert abc123")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_REVERT"


def test_allows_git_stash_list() -> None:
    """git stash list is read-only and should be allowed."""
    decision = classify_command("git stash list")
    assert decision.classification == Classification.ALLOWED


def test_allows_git_log() -> None:
    decision = classify_command("git log --oneline -10")
    assert decision.classification == Classification.ALLOWED


def test_allows_git_diff() -> None:
    decision = classify_command("git diff HEAD~1")
    assert decision.classification == Classification.ALLOWED


def test_allows_git_status() -> None:
    decision = classify_command("git status")
    assert decision.classification == Classification.ALLOWED


def test_allows_git_add() -> None:
    decision = classify_command("git add src/foo.py")
    assert decision.classification == Classification.ALLOWED


def test_allows_git_commit() -> None:
    decision = classify_command("git commit -m 'fix bug'")
    assert decision.classification == Classification.ALLOWED


def test_soft_blocks_git_checkout_in_chained_command() -> None:
    """cd && git checkout must not bypass the soft-block."""
    decision = classify_command(
        "cd C:/Users/victu/Documents/repos/CodeChronicleMapping && git checkout src/foo.py"
    )
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_CHECKOUT"


def test_soft_blocks_git_restore_in_chained_command() -> None:
    decision = classify_command("cd /some/path && git restore .")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_RESTORE"


def test_soft_blocks_git_show_redirect() -> None:
    """git show HEAD:path > path overwrites a file — equivalent to git checkout."""
    decision = classify_command(
        "git show HEAD:src/chronicle_mapping/pdf_pipeline/line_collector.py"
        " > src/chronicle_mapping/pdf_pipeline/line_collector.py"
    )
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_SHOW_REDIRECT"


def test_soft_blocks_git_show_redirect_with_ref() -> None:
    decision = classify_command("git show main:README.md > README.md")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_SHOW_REDIRECT"


def test_soft_blocks_git_cat_file_redirect() -> None:
    decision = classify_command("git cat-file blob HEAD:foo.py > foo.py")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_SHOW_REDIRECT"


def test_allows_git_show_without_redirect() -> None:
    """Plain git show (no redirect) is read-only and safe."""
    decision = classify_command("git show HEAD:src/foo.py")
    assert decision.classification == Classification.ALLOWED


def test_soft_blocks_git_stash_in_chained_command() -> None:
    decision = classify_command("echo ok && git stash")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_hard_block_wins_over_soft_in_chain() -> None:
    """If a chain has both soft and hard violations, hard wins."""
    decision = classify_command("git checkout main && git push --force origin main")
    assert decision.classification == Classification.HARD_BLOCK


def test_allows_safe_commands_in_chain() -> None:
    decision = classify_command("cd /tmp && git status && git log --oneline -5")
    assert decision.classification == Classification.ALLOWED


def test_soft_blocks_git_stash_with_redirect() -> None:
    """`git stash 2>&1` previously bypassed the argv classifier because shlex
    kept `2>&1` as a token, masquerading as a stash subcommand."""
    decision = classify_command("git stash 2>&1")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_soft_blocks_git_stash_with_pipe() -> None:
    decision = classify_command("git stash 2>&1 | head -5")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_soft_blocks_git_stash_with_file_redirect() -> None:
    decision = classify_command("git stash > /tmp/x")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_STASH"


def test_allows_git_stash_list_with_pipe() -> None:
    """git stash list piped to head must still be allowed (read-only)."""
    decision = classify_command("git stash list | head")
    assert decision.classification == Classification.ALLOWED


def test_soft_blocks_git_checkout_with_redirect() -> None:
    decision = classify_command("git checkout main 2>&1")
    assert decision.classification == Classification.SOFT_BLOCK
    assert decision.reason_code == "SOFT_GIT_CHECKOUT"


def test_hard_blocks_git_reset_hard_with_redirect() -> None:
    decision = classify_command("git reset --hard HEAD~1 2>&1")
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GIT_RESET_HARD"


def test_blocks_graphql_merge_mutation() -> None:
    decision = classify_command(
        "gh api graphql -f query='mutation { mergePullRequest(input:{pullRequestId:\"x\"}) { clientMutationId } }'"
    )
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GH_API_GRAPHQL_MERGE_MUTATION"
