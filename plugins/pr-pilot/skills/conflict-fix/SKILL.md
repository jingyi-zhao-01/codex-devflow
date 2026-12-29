---
name: conflict-fix
description: Resolve a verified merge conflict on a GitHub PR branch when the user authorizes changes.
---

# Handle a merge conflict

Confirm the live head, base branch, base commit and conflicting status.
Fetch both revisions into an isolated worktree. Preserve unrelated local
work. With authorization, merge the base into the PR branch and resolve
only conflicts whose intent is clear. Stop for ambiguous behavior, unexpected
files or a policy requiring a history rewrite.

Run the affected checks and verify both remote tips again. Push only to the
authorized PR branch without force. Report the tested revision and return
to the existing watch. Updating the PR branch does not authorize merging it.
