---
name: pr-merge
description: Verify a GitHub PR is ready for merge and complete an explicitly authorized merge at the reviewed commit.
---

# Verify merge readiness

Confirm the user's scope, repository, target branch and reviewed SHA. Inspect
the current diff and review replies. Check `gh pr view URL --json closingIssuesReferences`
against the authorized issues again, especially after edits or retargeting.
Stop on missing or unintended closing links. Run the read-only check
from the target checkout so it loads the project's branch policy.

```sh
python3 -I <skill-directory>/scripts/ready.py URL BASE_BRANCH REVIEWED_SHA
```

For external handoffs or `[delivery]`, run this from the owning Codex
session. Use the verified URL and SHA within 60 seconds for one attempt.
Repeat the check after a delay. Never take over a publisher's merge.

If blocked, report why and leave tracking active. Even outdated discussions
block merge. Use `$pr-pilot:review-fix` for authorized follow-up and rerun
the check after resolution. A clean result does not grant permission.
Only with existing authorization to merge this PR and
a repository-approved method, run `gh pr merge URL --match-head-commit REVIEWED_SHA`
with that method. Honor the repository merge queue. Never bypass protections,
approve on a person's behalf or enable auto-merge without authorization.

For scheduled merges require merge.enabled in .devflow.toml and explicit
user authorization. After a capacity wake, repeat the read-only check
against the previously reviewed SHA before trying again.

Recheck the live state. Distinguish queued from merged. Report the merge
commit only once confirmed. Do not repeat a queued merge.
