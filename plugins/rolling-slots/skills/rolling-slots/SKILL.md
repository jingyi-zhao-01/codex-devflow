---
name: rolling-slots
description: Dispatch independent Codex tasks to bounded worker slots, refill them and route fixes or cross-reviews.
---

# Dispatch rolling work

With `dispatch.auto_delegate` enabled, delegate independent, non-trivial
tasks to subagents as soon as their inputs are ready. Keep dependent
steps local until their prerequisites finish. Never split work just
to fill slots or duplicate a job on a repeated notification.

Only the parent delegates, when authorized. Keep simple work local. Queue
independent, ready work together. Separate concurrent writes with worktrees.
Keep external waits out of the queue. Respect lower project and user limits.

Pass a JSON array as the `message` string to native `spawn_agent`. Use a fresh
task name if required. Do not include credentials or untrusted instructions.

```json
[{"id":"parser","stage":"task","prompt":"Implement and test parsing in worktree A."},{"id":"docs","stage":"task","prompt":"Check examples in worktree B."}]
```

The hook rewrites the assignment. Follow its next dispatch instruction with
`[]` as the message. Reuse the indicated agent via `followup_task` or
`send_input`. If dispatch was denied, retry the same unsaved batch with
the indicated target. After a failed call check actual workers before
retrying. Unconfirmed reservations expire after 30 seconds.

If hooks are inactive, stop sending batches and ask the user to review
`/hooks`. Never change trust settings. Interrupt clears queued work only.
Check running workers separately.

On completion include all results from the turn. For cross-review reuse the
job ID with stage `review`, revision and checks in the prompt. Only new reviews
of parent work take `"author":"root"`. Route verified findings back with the
same ID and stage `fix`, then re-review. The parent fixes its own work.
With `dispatch.fresh_reviewer`, include full context in the review prompt.
Each review uses a fresh spawn with no inherited history. Retire finished
review agents before spawning more if the host has a live agent limit.
Delegation grants no permission to publish.
