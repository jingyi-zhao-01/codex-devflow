---
name: pr-publish
description: Deliver authorized local changes through a GitHub pull request and verify the remote head.
---

# Publish a pull request

Confirm the intended repository, base and push destination, including any
fork. Inspect the working tree, the commits and the full diff against the
remote base. Leave unrelated work and credentials out. Run project checks.

Use a topic branch. Never push to the base, force push, or publish without
authorization. For local-only work report the branch, SHA and unpushed
changes. For an existing PR, stop if the remote head has moved unexpectedly.

Push the reviewed commit to its explicit topic ref. Compare the result of
`git ls-remote REMOTE refs/heads/BRANCH` with the tested SHA. Check for an
existing PR before creating one. Verify the PR's repository, base and head
SHA with GitHub. Report its URL and hand off to `$pr-pilot:pr-watch`.

Opening a PR grants no permission to merge. Report pending checks, failed
publication and local-only commits explicitly.
