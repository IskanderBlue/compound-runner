from compound_runner.safe_runner.policy import Classification, classify_command


def test_blocks_git_push_refspec_to_main() -> None:
    decision = classify_command("git push origin feature:main")
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GIT_PUSH_MAIN_REFSPEC"


def test_blocks_gh_pr_merge() -> None:
    decision = classify_command("gh pr merge 123 --squash")
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GH_PR_MERGE"


def test_blocks_graphql_merge_mutation() -> None:
    decision = classify_command(
        "gh api graphql -f query='mutation { mergePullRequest(input:{pullRequestId:\"x\"}) { clientMutationId } }'"
    )
    assert decision.classification == Classification.HARD_BLOCK
    assert decision.reason_code == "HARD_GH_API_GRAPHQL_MERGE_MUTATION"
