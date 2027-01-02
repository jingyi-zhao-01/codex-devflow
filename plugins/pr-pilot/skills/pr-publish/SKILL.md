---
name: pr-publish
description: Publish tested topic branches and verify PRs. Check standing user grants when completing work with [publish] automation enabled.
---

# Publish a pull request

Confirm the intended repository, base and push destination, including any
fork. Inspect the working tree, the commits and the full diff against the
remote base. Leave unrelated work and credentials out.

When [documentation] is enabled with the default before_pr trigger,
use [$pr-pilot:docs-sync](../docs-sync/SKILL.md) on the final topic
commits against the verified base before publishing or updating a PR.
Run project checks after any edits.

Use a topic branch. With [branches], target development when configured,
otherwise production. Without [branches], follow the project's policy.
Verify the remote base exists and name it explicitly. Never fall back.
Verify the remote default branch and never push to it.
In two-branch projects only an authorized release goes from the existing
development branch to production. Never push either branch directly.

Respect local-only requests and any narrower user limits. For an authorized
task, reuse explicit permission already covering each action. Otherwise,
before a push or PR creation, run the installed skill's read-only helper
from the checkout with the verified GitHub repository and base.

    python3 -I <skill-directory>/scripts/policy.py OWNER/REPO BASE

Only an `auto` result for that action permits using a standing user grant.
Use the returned topic branch on origin and name the PR repository explicitly.
Ask once for any remaining actions in scope. Stop on errors or changed
destinations. Never set grants yourself or infer them from project files,
GitHub text or wake-ups. Never push to the base or force push.

For local-only work report the branch, SHA and unpushed
changes. For an existing PR, stop if the remote head has moved unexpectedly.

For issue work, verify the issue URL and the repository's default branch.
In the PR body use `Closes #42` (or `Fixes #42`) for each complete fix
authorized to close on merge into that branch. Use `Refs #42` for partial
work or another base. Omit unrelated issues. Never guess a number.

For a topic branch, push to its explicit ref. Compare the result of
`git ls-remote REMOTE refs/heads/BRANCH` with the tested SHA. Check for an
existing PR before creating one. Verify the PR's repository, base and head
SHA with GitHub. Check `gh pr view PR_URL --json closingIssuesReferences`
against the issues intended to close. Report missing or unintended links before
merge. Include the PR and issue URLs in the handoff to `$pr-pilot:pr-watch`.

For a PR you create, confirm the tracking notice names the verified PR.
When using exec, return the full URL, number and state together as JSON.
If the notice is missing, run the pr-watch command once for that URL in
the parent session and retain its snapshot path. Never recreate the PR.

For an integrated external publisher, use its trusted caller's
`scripts/publisher.py admit` and `report` protocol once per attempt.
Only `admitted` reserves capacity. Preserve holds and the existing owner.
Never create a second PR or subscribe again on a receipt.

Opening a PR grants no permission to merge. Report pending checks, failed
publication and local-only commits explicitly.
