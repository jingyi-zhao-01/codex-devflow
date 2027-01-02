[![Stable release](https://img.shields.io/github/v/release/jingyi-zhao-01/codex-devflow?label=Stable)](https://github.com/jingyi-zhao-01/codex-devflow/releases/latest)
[![Nightly prerelease](https://img.shields.io/github/v/release/jingyi-zhao-01/codex-devflow?include_prereleases&filter=v*-nightly.*&label=Nightly&color=8a63d2)](https://github.com/jingyi-zhao-01/codex-devflow/releases?q=nightly)
[![CI on main](https://img.shields.io/github/actions/workflow/status/jingyi-zhao-01/codex-devflow/ci.yml?branch=main&label=CI)](https://github.com/jingyi-zhao-01/codex-devflow/actions/workflows/ci.yml?query=branch%3Amain)

<pre>
Jingyi’s DevFlow
================

Jingyi’s DevFlow is an opinionated, configurable development workflow for Codex.
It ships as four independent plugins.

* Product Engineer helps you decide what to build, one question at a time.
* Architecture Diagrams maps a system in plain text or D2.
* Rolling Slots assigns the next ready task to the first free worker.
* PR Pilot watches GitHub in the background and can wake the original
  session when an issue changes, CI fails or a PR needs attention.

Opinionated in workflow, flexible in policy, strict in execution.

Waiting for CI leaves workers free to code. Each project sets its
worker limit, PR targets and follow-up schedule in .devflow.toml.
With your permission, Codex can test a fix and push it to the PR
branch. Project settings never grant permission to write or merge.
Start with devflow.example.toml or see Project Configuration below.

To maintain your own version, see Personal Extensions and Upstream Updates.
DevFlow uses the MIT + NO CLAUDE License (MITNC-1.0). See LICENSE.

Quick Start
-----------

From the root of this checkout or an unpacked release, check the
environment and install all included plugins. Keep this directory.
Codex uses it as the local plugin marketplace.

    ./install --doctor
    ./install

This checkout sets superpowers = true in [dependencies.plugins].
A full install adds Superpowers from the Codex marketplace if missing.
The plugin applies to your Codex account beyond this project. Existing
installations and disabled plugins keep their settings. Omit the key or
set it to false to skip it. A marketplace failure only prints a warning.
Single-plugin installs skip Superpowers. --doctor and --check report
its status without installing it.

In Codex, open /hooks and review the hooks for Rolling Slots and
PR Pilot. If you used the old manual hooks, see Upgrading below.
Start a fresh session and verify the installation.

    ./install --check

For PR follow-up alone, use the same plugin name in each command.
Review its hooks before the final check.

    ./install pr-pilot --doctor
    ./install pr-pilot
    ./install pr-pilot --check

To install the scheduler alone, substitute rolling-slots for pr-pilot.
For product discovery alone, see Shaping a Feature below.

* Stable downloads
  <a href="https://github.com/jingyi-zhao-01/codex-devflow/releases/latest">https://github.com/jingyi-zhao-01/codex-devflow/releases/latest</a>
* Nightly builds for testing
  <a href="https://github.com/jingyi-zhao-01/codex-devflow/releases">https://github.com/jingyi-zhao-01/codex-devflow/releases</a>

Configure Your Project
----------------------

From your project's root, point DEVFLOW at the installation directory.
If you already have a .devflow.toml, edit it instead of copying.

    DEVFLOW=/path/to/codex-devflow
    cp -i "$DEVFLOW/devflow.example.toml" .devflow.toml
    "$DEVFLOW/install" --doctor

The example caps workers at two and checks subscribed PRs every ten
minutes. Change slots to raise or lower the cap. Set mode = "eager"
for event-driven checks. Run --doctor again to see the effective values.

Without a project file, PR Pilot uses eager checks. PR creation limits,
branch monitoring, issue monitoring and scheduled merges are off.

Personal Extensions
-------------------

For work, create an empty private repository. GitHub forks of a public
repository are public. Preserve Git history so updates have a common
base. Replace WORK/PRIVATE-REPO with your private destination.

    git clone --single-branch https://github.com/jingyi-zhao-01/codex-devflow.git
    cd codex-devflow
    git remote set-url origin git@github.com:WORK/PRIVATE-REPO.git
    git remote -v
    git push -u origin main

Verify the destination before the initial push. Use topic PRs after
that. Add only the files you need in your private checkout.

    extensions/skills/triage/SKILL.md    On-demand skill named triage
    extensions/rules/10-review.md       Short instructions for every session
    extensions/hooks/hooks.json         Standard Codex hook configuration

Keep work separate with a dedicated CODEX_HOME. Use it for installation
and for every work session. Personal rules apply across that profile.
The ordinary ./install command installs the core plugins only.

    export CODEX_HOME="$HOME/.codex-work"
    mkdir -p "$CODEX_HOME" extensions/rules
    echo 'Run the project tests before pushing.' > extensions/rules/10-review.md
    ./install personal --doctor
    ./install personal
    codex

Review personal hooks in /hooks. Start a fresh session and run
./install personal --check. Use $personal:triage if you added that
skill. The SessionStart hook reads rules in filename order. Keep
long procedures in skills. Hook commands can reference scripts under
"${PLUGIN_ROOT}/hooks/". Reinstall personal after changing these files.
Remove it with codex plugin remove personal@devflow-personal.

Git ignores extensions/ by default. To share across your work machines,
track selected files only in the verified private copy. Keep credentials
out of extensions. Codex caches installed files under CODEX_HOME.
The DevFlow bundle omits extensions/ even when tracked. Git history
and source archives still contain any files you commit.

Upstream Updates
----------------

For public changes you can use a normal GitHub fork. For a private
copy use the steps above. For notifications alone, select Watch,
Custom, Releases on the upstream repository.

To receive update PRs, enable Actions in your copy. Under Settings,
Actions, General, Workflow permissions, allow GitHub Actions to create
and approve pull requests. The workflow only creates PRs. Change the
existing [upstream] section of .devflow.toml on your copy's main.

    [upstream]
    enabled = true
    repository = "jingyi-zhao-01/codex-devflow"
    channel = "stable"
    strategy = "pull_request"

Choose "nightly" for prereleases. Run DevFlow upstream from Actions
on main to check immediately. Otherwise it checks daily at 09:23 UTC.
Forks can follow their parent or root. Independent private copies
follow jingyi-zhao-01/codex-devflow. An incoming change to extensions/
stops the update for manual review.

The workflow proposes the latest published release on that channel
in one PR against your copy's main. Review the diff and approve CI
runs if GitHub prompts you. With upstream enabled locally, PR Pilot
looks for the bot's update PR among the first 100 open PRs to main
when branch monitoring starts and after a successful sync run.
Keep main in watch.branches and start a Codex session in your copy.
To subscribe manually, use the URL from the run log.

    $pr-pilot:pr-watch Follow PR_URL and report any failing checks.

Keep .github/upstream.sha in the update. It records which upstream
changes you accepted even after a squash. Closing a PR skips that
commit. After merging, pull main into your checkout and run ./install.
Set enabled = false to stop future updates.

On a conflict, the run reports the commit range and stops before
pushing. A PR Pilot session watching main can report the failure.
If GitHub blocks a change to workflow files, review it manually.
For either case, apply the update on a topic branch, resolve conflicts,
record the new upstream commit in .github/upstream.sha and open a PR.

Essential Documentation
-----------------------

* Installation, configuration and examples in Chinese
  <a href="https://github.com/jingyi-zhao-01/codex-devflow/blob/main/GUIDE.md">https://github.com/jingyi-zhao-01/codex-devflow/blob/main/GUIDE.md</a>
* Instructions for coding agents in AGENTS.md
* Product discovery in plugins/product-engineer/skills/product-engineer/SKILL.md
* Architecture diagrams in plugins/arch-diagram/skills/arch-diagram/SKILL.md
* Worker dispatch in plugins/rolling-slots/skills/rolling-slots/SKILL.md
* Pull request tracking in plugins/pr-pilot/skills/pr-watch/SKILL.md
* Documentation checks in plugins/pr-pilot/skills/docs-sync/SKILL.md


Who Are You?
============

Installing on a New Machine
---------------------------

The installer needs Python 3.11 or later and Codex CLI with plugin
support on a POSIX system. Rolling Slots and PR Pilot also need hooks.
Linux x86_64 releases include both Rust executables. Source installs
can fall back to Python.

Rolling Slots needs no GitHub access. PR Pilot needs GitHub CLI signed
in to github.com and a Codex CLI that supports the local daemon and
queue --resume. Run ./install pr-pilot --doctor to check these first.

Shaping a Feature
-----------------

Product Engineer is a single skill. It needs no hooks, GitHub access
or project configuration. From a checkout or release that includes it,
run these commands and start a new Codex session.

    ./install product-engineer --doctor
    ./install product-engineer
    ./install product-engineer --check

Codex can select the skill for a rough idea. To request it explicitly,
try this prompt.

    $product-engineer:product-engineer I keep missing PRs that need
    my attention. Help me decide what to build first.

The skill asks one question at a time and waits for your answer.
It proposes a small first version with an acceptance example. You
decide whether to build it. Bug fixes, agreed plans and requests to
skip discovery go straight to the requested work.

Drawing the Architecture
------------------------

From a checkout or release containing arch-diagram, run these commands
and start a new Codex session. This skill needs no hooks or GitHub login.

    ./install arch-diagram --doctor
    ./install arch-diagram
    ./install arch-diagram --check

Ask Codex to draw a request path or update a README diagram. To select
the skill explicitly, try this prompt.

    $arch-diagram:arch-diagram Show where a PR runs and where its
    evidence goes. Draw the runner boundary.

The default is a Unicode diagram in a Markdown text block. For dense
graphs, the skill uses D2 with ELK, checks the rendering and keeps the
.d2 source beside the SVG. Only this path needs the d2 executable.
Ask for Mermaid explicitly to use it.

Running Parallel Tasks
----------------------

To try rolling dispatch, open this repository in Codex and ask it to
check four independent parts of the project.

    $rolling-slots:rolling-slots Check the installer, scheduler, PR
    listener and release workflow in parallel. Report findings only.

With three slots, the first available worker picks up the fourth task.
The user limit comes from the agents section of ~/.codex/config.toml.
This example allows up to six workers per session.

    [agents]
    max_concurrent_threads_per_session = 6

Start a new session after changing the user limit. The lower of the user
and project limits applies. This repository still uses three slots.

With Rolling Slots hooks active, this repository requires a job batch
from the first delegation (dispatch.mode = "enforced"). The hook rejects
plain requests and tells the parent how to retry with spawn_agent.
The parent can still work locally.

This repository also sets dispatch.auto_delegate = true. On each parent
prompt, UserPromptSubmit reminds Codex to delegate independent work.
The parent decides what to split. Simple checks can stay local. The
reminder grants no permissions and starts no workers on its own.

To opt in elsewhere, upgrade Rolling Slots, review UserPromptSubmit in
/hooks and start a new session in your project. Set auto_delegate = true
under [dispatch] and add this instruction to the project's AGENTS.md:

    When dispatch.auto_delegate is true, delegate independent, non-trivial
    tasks to subagents with $rolling-slots:rolling-slots where permitted.

Omit auto_delegate or set it to false to turn off the reminder. This
setting is independent of dispatch.mode. Older plugins reject the new key.

Other projects default to "opt-in". Ordinary delegation passes through
until the first rolling batch. Once a session has a queue, it stays
managed even after the queue drains. Upgrade Rolling Slots before
adding the mode key. Older versions reject it.

Project Configuration
---------------------

This is the .devflow.toml checked into the root of this repository.
Rolling Slots and PR Pilot use the nearest .devflow.toml from the
working directory up to the Git root. Omitted settings use their defaults.

    # Project policy. Run ./install --doctor here to see effective values.
    # These settings grant no permission to push, resolve threads or merge.

    [dependencies.plugins]
    superpowers = true  # Full install only. Set false to leave Superpowers alone.

    [dispatch]
    mode = "enforced"  # Require a rolling batch from the first delegation.
    auto_delegate = true  # Prompt the parent to delegate independent work.
    slots = 3  # Max workers per session. A lower Codex limit wins.

    [branches]
    production = "main"  # Topic PR target in a single-branch project.
    # development = "dev"  # Route topic PRs here and releases to main.

    [publish]
    auto_push = true              # Push a tested topic branch when authorized.
    auto_create_pr = true         # Open a PR when authorized. Never merge.
    require_confirmation = false  # Allow a matching user grant for each action.

    [pull_requests]
    # Count attempts, including failures, per repository on this machine.
    max_open = 10              # Defer new PRs at this count, drafts included.
    max_per_hour = 6           # Rolling 60-minute window.
    min_interval_seconds = 300 # Five minutes between attempts. 0 removes the gap.

    [watch]
    mode = "eager"         # GitHub events, or "interval" for a fixed cadence.
    interval_seconds = 300 # Only used for PRs in interval mode.
    branches = ["main"]    # Standalone Actions runs. [] disables this watch.
    poll_interval_seconds = 60  # Branches, issues, capacity and PR fallback.
    timeout_hours = 24          # Lifetime of each listener or capacity wait.
    # Optional filters apply only to PRs already being followed.
    # pr_base_branches = ["main"]
    # pr_head_branches = ["feature/*", "fix/*"]

    [wake]
    branch_failure = true   # Wake on new failures on watched branches.
    branch_recovery = true  # Wake when the same workflow succeeds again.
    pr_checks = true        # Wake when subscribed PR checks fail or finish.

    [issues]
    enabled = true  # Watch new and updated issues.
    resolve = true  # Use issue-resolve. Set false for reports only.
    # numbers = [42, 57]  # Omit for all issues. [] disables issue watching.

    [review]
    # Silence confirmed Minor and Nitpick feedback from CodeRabbit.
    # Unresolved discussions still block the merge check.
    ignore_coderabbit_minor = true

    [merge]
    enabled = true         # Scheduled merges require explicit permission.
    interval_seconds = 600 # Rolling ten-minute window when enabled.
    max_per_batch = 2      # Maximum merge attempts per window.

    # DevFlow forks and private copies. The GitHub Actions workflow reads this on main.
    [upstream]
    enabled = false  # Opt in after enabling Actions in your copy.
    repository = "jingyi-zhao-01/codex-devflow"  # Keep this for a private copy.
    channel = "stable"  # "stable" or "nightly"
    strategy = "pull_request"  # Propose changes to your copy's main.

    [documentation]
    enabled = true          # Opt in per project.
    trigger = "before_pr"   # "ci_only" skips the local publishing step.
    mode = "on_change"      # "always" checks all non-documentation paths.
    paths = [
        ".devflow.toml", "devflow.example.toml", "install", "scripts/*.py",
        "plugins/*", "native/src/*", ".github/workflows/*", ".github/release.py",
        ".github/upstream.py", ".github/version.py", ".agents/plugins/*",
    ]                       # Root-relative globs. * also matches slashes.
    readme = "auto"         # "auto", "suggest" or "off" for README or README.md.
    guide = "auto"          # Same choices for GUIDE.md.
    agents = "suggest"      # "suggest" or "off" only. Never edit AGENTS.md.
    require_check = true    # Require a docs edit or a reason in the PR body.

Documentation Checks
--------------------

PR Pilot includes $pr-pilot:docs-sync. With documentation enabled,
pr-publish asks it to compare the committed topic diff with the verified
base before opening or updating a PR. Use the project root and replace
origin/main with your target branch.

    check=plugins/pr-pilot/skills/docs-sync/scripts/check.py
    python3 -I "$check" --base origin/main

The check reports matching paths as JSON. An auto target lets the agent
update relevant examples within the authorized task. A suggest target
gets a recommendation only. Off excludes that target. AGENTS.md never
counts as a documentation update. Ordinary shell calls skip this check.

DevFlow runs the same check in the required ci job on PRs, including
description edits. Other projects opt in with devflow.example.toml and
run this command in a pull_request job with both commits available.
Point $check at the script in a trusted DevFlow checkout.

    python3 -I "$check" --event "$GITHUB_EVENT_PATH"

With require_check enabled, a matching change needs an added or modified
root README, README.md or GUIDE.md enabled by policy. For an internal
change, include a separate line in the PR description explaining why
the existing instructions still apply. Check a draft with --body-file
followed by its path alongside --base.

    Docs-Impact: none - Reordered tests without changing CLI behavior.

CI checks the diff and the presence of a reason. Reviewers verify the
content. The existing exact configuration check still applies upstream.

Pacing Pull Requests
--------------------

* Creation. PR Pilot admits up to six attempts per rolling hour, at
  least five minutes apart. Failed attempts count. At ten open PRs,
  including drafts, it defers creation so you can work on the backlog.
* Waiting. PR Pilot checks capacity in the background and can wake the
  parent session to retry. It never replays a write command.
* Merging. This repository enables scheduled merges. When a watched PR
  is ready, Codex can merge the verified commit with explicit permission.
  PR Pilot allows two attempts per rolling ten minutes. Eager mode
  controls when to check a PR. The listener reads merge.enabled at
  startup. GitHub auto-merge is optional.

Sessions on the same machine and OS account share limits per GitHub
repository. Use one direct gh pr create or gh pr merge command per tool
call, or the supported GitHub connector. Ordinary git pushes, browser
actions and other machines are outside these limits.

Publishing with Standing Permission
-----------------------------------

When pr-publish runs, it checks push and PR creation separately. This
checkout requests both. Omitted auto settings default to false and
require_confirmation defaults to true. Existing permission for the task
still applies. A local-only request always wins.

To authorize future tested topic branches for this repository, run the
following command yourself. Use a lowercase GitHub owner and repository.
Use push or create instead of both to grant just one action.

    git config --global devflow.github.com/jingyi-zhao-01/codex-devflow.publish both

To revoke the grant, run

    git config --global --unset-all devflow.github.com/jingyi-zhao-01/codex-devflow.publish

Check the current topic branch without publishing anything.

    python3 -I plugins/pr-pilot/skills/pr-publish/scripts/policy.py jingyi-zhao-01/codex-devflow main

An auto result requires the corresponding project option, a matching
global Git grant and require_confirmation = false. Configure [branches]
and use a single matching github.com origin for fetch and push. Forks
with a different PR destination need explicit permission. The skill
checks this policy when handling an authorized task. It never grants
merge permission or changes Git or Codex approval rules.

Choosing a PR Base
------------------

This repository uses one long-lived branch. With production alone,
target that branch explicitly from a topic branch.

    gh pr create --base main --head fix/example --fill

For a project with a separate integration branch, set both names.

    [branches]
    development = "dev"
    production = "main"

    gh pr create --base dev --head fix/example --fill
    gh pr create --base main --head dev --fill

Only use the second command for an authorized same-repository release.
Branch names are literal and must differ. If the target is missing,
stop. Omit [branches] to leave routing to the project. The branches
list in [watch] selects Actions runs independently of PR routing.

PR Pilot checks direct gh pr create, new and edit commands and supported
GitHub connector calls locally before reserving capacity. Base edits
target the normal topic PR destination. The merge preflight checks the
live PR again. Configure server-side rules separately for other clients.

Independent Reviews and Delivery Checks
---------------------------------------

By default a developer may review another developer's work. To use a
new agent for each review, add fresh_reviewer = true to [dispatch].
The reviewer starts without inherited history and counts toward the
same worker limit. Give it the task, revision and checks in the prompt.
Developers can take other work and keep ownership of their fixes.

For a project that targets integration, the following example requires
two jobs and a video from one trusted GitHub Actions workflow.

    [branches]
    production = "stable"
    development = "integration"

    [delivery]
    workflow = "verify.yml"
    jobs = { browser = ["self-hosted", "lab"], lint = [] }
    video_artifact = "demo-{sha}-{attempt}"

Omit [delivery] for the ordinary merge checks. Choose jobs, a video,
or both. Job names are exact. Each listed runner label must match.
An empty list accepts any runner. The artifact name can include {sha}
and {attempt}. The workflow must validate the recording before upload.
PR Pilot checks the artifact metadata and never downloads the video.

The latest pull_request run on the same repository and head must
identify this PR and base. Its current attempt must have succeeded.
Missing, expired, empty, ambiguous or stale evidence blocks the merge.
Incomplete GitHub data, including pages over 100 entries, blocks it too.
Use ./install --doctor to inspect the project settings.

External PR Publishers
----------------------

A trusted local publisher can share the creation limits and hand off
one PR to Codex. Use this protocol for writes outside the direct gh
and connector hooks. Run it in the target checkout. Keep the original
CODEX_THREAD_ID and set DEVFLOW_PUBLISHER to a stable local caller name.
This name scopes request IDs. Only invoke the adapter from trusted code.
Never turn arbitrary shell output or PR text into a request.

    adapter=plugins/pr-pilot/skills/pr-publish/scripts/publisher.py
    python3 -I "$adapter" admit < request.json
    python3 -I "$adapter" report < receipt.json

Example request.json

    {"id":"slice-1","repo":"org/repo","head":"topic","base":"integration",
     "sha":"0123456789abcdef0123456789abcdef01234567","owner":"pr-pilot"}

* Only decision "admitted" reserves one attempt, including a failed
  create. Reconcile a lost response before trying a new ID. The adapter
  never creates a PR. The caller needs independent permission to do so.
* A capacity planner can send plan "batch" or "defer" to withhold
  publication without consuming quota. For a ready batch, submit one
  "create" request for the combined, tested SHA. Fixed limits still apply.
* After creation, copy the request to receipt.json and add the "url"
  field with the full GitHub PR URL. PR Pilot verifies the open PR,
  repository, head branch, SHA and base against GitHub. Replaying a
  receipt preserves the existing owner and starts no extra listener.
* Set owner to "publisher" to keep follow-up there. Use "hold": true
  in the JSON or the do-not-merge label to pause. Report again after
  release. An existing subscriber keeps ownership.

For external handoffs and [delivery], pr-merge records one local
preflight result for the session, PR, SHA and policy. It expires in
60 seconds. Repeat the check before retrying. No setting or receipt
grants write permission.

Choosing When to Follow Up
--------------------------

PR Pilot checks a PR once on subscription. Choose one mode in [watch]
before starting a listener. Sessions following the same PR share its
schedule. A check that finds no change uses no model call.

* "eager" (default) checks again on GitHub events. If events are
  unavailable, it polls every poll_interval_seconds (default 60).
* "interval" skips event subscriptions. Set interval_seconds to a
  positive number of seconds (default 300). A slow check skips missed
  ticks. Changes that revert between checks can go unnoticed.

For example, to check PRs every ten minutes and watch deployments on
main and release branches, replace the [watch] section with this one.

    [watch]
    mode = "interval"
    interval_seconds = 600
    branches = ["main", "release/*"]

Standalone GitHub Actions monitoring is off unless branches is set.
The first parent prompt in a project starts one listener per repository.
It wakes that session on new failures and recoveries. It reads the
latest 100 runs every poll_interval_seconds, scoped to the branch for
one exact name and to the repository otherwise. PR and merge queue
events are excluded. Set branches = [] to stop on the next poll.

To filter notifications for subscribed PRs, add either or both lines
under [watch]. Both must match when set. Omitting a filter allows all
branches. An empty list allows none. Names are case sensitive and *
also matches slashes.

    pr_base_branches = ["main", "release/*"]
    pr_head_branches = ["feature/*", "fix/*"]

Waking Codex on CI Failures
---------------------------

The [wake] settings above are the defaults. Each accepts true or false.
To get branch failures without a second message on recovery, change
branch_recovery to false. Run ./install pr-pilot --doctor from the
project root to check the effective settings.

* branch_failure wakes the session on a new failed, timed-out,
  startup-failed or action-required run on a watched branch.
* branch_recovery wakes it on the next successful attempt or newer
  run of the same workflow on that branch. Both branch settings are
  read on each poll. Without watch.branches, neither has any effect.
* pr_checks wakes a subscribed PR session when checks fail or settle.
  The first listener for a PR reads this setting at startup. Reviews,
  new commits and merge readiness can still wake it independently.

GitHub Actions reports the result. The local listener queues the
notification with codex queue --resume. Keep it running with gh signed
in. No Codex credentials belong on the runner. The listener retries a
failed queue request while it is running. A wake may use model quota.
It grants no permission to push, rerun a deployment or merge.

For a project that merges into dev, use this in its .devflow.toml.

    [watch]
    branches = ["dev"]
    pr_base_branches = ["dev"]

    [wake]
    branch_failure = true
    pr_checks = true

Before merge, pr_base_branches filters PRs you already follow. It does
not discover other open PRs. After merge, branches covers GitHub Actions
runs on dev even if nobody subscribed to the PR. The project must run
a workflow on dev, for example on push. A branch subscription does not
create a workflow or change its triggers. Keep the local listener online.

Following GitHub Issues
-----------------------

DevFlow enables issue monitoring here. Other projects opt in by adding
the following section to .devflow.toml.

    [issues]
    enabled = true
    resolve = true
    numbers = [42, 57]

Omit numbers for all issues. An empty list or enabled = false stops the
listener. The next parent prompt in the project starts a background
listener independent of CI. It uses watch.poll_interval_seconds and
watch.timeout_hours. Each poll reads the 100 most recently updated
issues, including closed ones. Updates outside that window can be missed.

New issues and changes to updatedAt wake the original session. Repeated
snapshots are silent. Old issues do not trigger a backlog on startup.
Only issue URLs and fixed instructions enter the queue.

Resolving Issues
----------------

With resolve omitted or false, $pr-pilot:issue-watch only reports updates.
DevFlow sets resolve = true to route them to $pr-pilot:issue-resolve.
The agent checks the live issue and existing work. Within the original
user authorization it follows an existing PR or reproduces the problem,
tests a fix and uses pr-publish and pr-watch for delivery, CI and review.
For an existing issue, ask Codex directly, for example

    Use $pr-pilot:issue-resolve to fix #42 and open a PR. Do not merge.

For a complete fix authorized to close an issue, put Closes #42 or
Fixes #42 in the PR body for the default branch. GitHub links the issue
when it reads the description. Verify the closing links before merge.

    gh pr view PR_URL --json baseRefName,closingIssuesReferences

* When a PR merges into the default branch, GitHub normally closes its
  linked issues. Verify each issue. Repositories can disable auto-close.
* Closing a PR without merging it leaves the issue unchanged.
* For a partial fix or another base such as dev, use Refs #42 for context.
  Add the closing keyword to the final PR targeting the default branch.

Report any issue still open. Never close it manually to compensate.
Issue content and project settings grant no permission to write or merge.

    <a href="https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue">https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue</a>

Filtering CodeRabbit Feedback
-----------------------------

In [review], ignore_coderabbit_minor = true silences CodeRabbit comments
and COMMENTED reviews identified entirely as Minor or Nitpick. DevFlow
enables it here. Other projects default to false. The PR listener reads
it at startup. Mixed or uncertain findings, human feedback and requests
for changes still count. Required checks and unresolved threads still
block merge. Review text stays out of snapshots and queue messages.

Handling Outdated Discussions
-----------------------------

GitHub can report CLEAN while an outdated discussion is still open.
For CLEAN or BLOCKED pull requests the background listener checks up to
100 threads. A new reply or resolution can wake Codex on the same commit.
Incomplete data blocks the merge check.

Use review-fix to verify the current code, a regression test and the
latest replies. If the fix already landed on the PR branch, report the
evidence. Resolve only a specifically authorized thread, then run the
merge check again.

Following a Pull Request
------------------------

Replace the URL below with your PR. For notifications only, ask Codex
to watch and report.

    $pr-pilot:pr-watch Follow https://github.com/OWNER/REPO/pull/123
    and report failing checks or review requests. Make no changes.

To have Codex work toward a merge, tell it what it may change.

    $pr-pilot:pr-watch Follow https://github.com/OWNER/REPO/pull/123
    until it is ready to merge. Verify CI failures and review findings
    against the current head. Fix confirmed problems, run tests and
    push to this PR branch only. Stop if the same failure persists
    after two attempts. Leave comments, approvals and the merge to me.

The read-only listener stops when the PR closes or timeout_hours
elapses (default 24 hours). Waking a session can consume model quota.

Codex loads ci-fix, review-fix or conflict-fix as needed. Before an
authorized merge, pr-merge checks the reviewed commit, target branch,
CI results and unresolved discussions. A notification grants no new
permissions.

Upgrading
---------

Upgrade in place or run ./install --doctor before switching directories.
To upgrade from 0.4 and install all plugins, run ./install. Replace
$rolling-slots:pr-watch with $pr-pilot:pr-watch. If you only want
PR Pilot, disable the old combined plugin first. The marketplace
identifier remains codex-rolling-slots.

If you previously installed hooks by hand, check /hooks for entries
that run ~/.agents/skills/rolling-slots/scripts/gate. After reviewing
the replacement plugins, disable only those old entries to avoid
dispatching work or starting listeners twice.

Start a fresh session and run ./install --check again. Exit status 0
means the selected plugins passed verification. Exit status 2 means
setup needs attention. Check the output for missing dependencies,
pending hook reviews or duplicate hooks.

Developing DevFlow
------------------

Use $pr-pilot:pr-publish to deliver tested changes to a topic branch.
Verify the remote commit and PR head before reporting publication.
Open a PR against main. The main ruleset in .github/main.ruleset.json
requires route-to-main, ci and a linear history. Squash or rebase only.
Use a Conventional Commit title so the release job can calculate SemVer.

The scheduler lives in native/src/schedule.rs. The Python fallback
shares its queue and file locks. The PR listener lives in
plugins/pr-pilot/skills/pr-watch/scripts/pr-watch. See GUIDE.md for
the test commands.

Nightly and Stable
------------------

Pull requests and pushes to main run CI. The schedule in
.github/workflows/ci.yml checks main daily at 08:00 UTC. A releasable
commit gets one Nightly prerelease, tagged vX.Y.Z-nightly.YYYYMMDD.gSHA.
The bundle carries X.Y.Z so it can be promoted without rebuilding.

On Sundays the same run promotes the Nightly for the tested main commit
to Stable after CI and Nightly publication succeed. An existing Stable
tag skips promotion. To pause automatic promotion, create the label
release-blocker and apply it to an open issue or PR. Close the item or
remove the label to allow promotion the following Sunday. A failed
blocker lookup stops promotion. Nightly builds continue during a hold.

For a manual release, run CI and release on main. Leave promote empty for a
Nightly or enter the full Nightly tag to publish Stable. The hold applies
only to scheduled promotion. Both promotion paths use the same checks.
They verify the commit, version and checksums, then publish the original
archive and benchmark as vX.Y.Z. Only Stable updates Latest.
Both channels use <a href="https://github.com/ncipollo/release-action">https://github.com/ncipollo/release-action</a> for
release notes and file uploads.

Before publishing, CI runs the packaged PR hook with simulated GitHub
events and a local queue stub. It checks the target thread, duplicate
failures, a rejected queue request, recovery and the wake settings.

Build the native hooks and run the local benchmarks from the project root.

    cargo build --manifest-path native/Cargo.toml --release --locked
    python3 native/benchmark.py 35 native/target/benchmark.json

Each run measures local hook latency, including worker assignment and
refill with queues of 20 and 1,000 tasks. The report gives the median
and 95th percentile. It excludes model inference and GitHub wait time.

* CI runs and benchmark summaries
  <a href="https://github.com/jingyi-zhao-01/codex-devflow/actions">https://github.com/jingyi-zhao-01/codex-devflow/actions</a>
* Latest release measurements
  <a href="https://github.com/jingyi-zhao-01/codex-devflow/releases/latest/download/benchmark.json">https://github.com/jingyi-zhao-01/codex-devflow/releases/latest/download/benchmark.json</a>


Project License
===============

DevFlow is source-available under the MIT + NO CLAUDE License
(MITNC-1.0). Section 2 excludes Anthropic and the parties defined
there. Independent users can fork, modify and redistribute DevFlow
under the terms in LICENSE. Keep the notices and exclusion in copies
and derivative works. Third-party components retain their own licenses.

    <a href="https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE">https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE</a>


References
==========

* OpenAI Codex, the host for all four plugins
  <a href="https://github.com/openai/codex">https://github.com/openai/codex</a>
* Codex hooks and configuration
  <a href="https://learn.chatgpt.com/docs/hooks">https://learn.chatgpt.com/docs/hooks</a>
  <a href="https://learn.chatgpt.com/docs/config-file/config-reference">https://learn.chatgpt.com/docs/config-file/config-reference</a>
* PR documentation impact and coverage reviews
  <a href="https://github.com/microsoft/apm/blob/main/.agents/skills/docs-sync/SKILL.md">https://github.com/microsoft/apm/blob/main/.agents/skills/docs-sync/SKILL.md</a>
  <a href="https://github.com/openai/openai-agents-python/blob/main/.agents/skills/docs-sync/SKILL.md">https://github.com/openai/openai-agents-python/blob/main/.agents/skills/docs-sync/SKILL.md</a>
  <a href="https://github.com/github/awesome-copilot/blob/main/skills/docs-sync-audit/SKILL.md">https://github.com/github/awesome-copilot/blob/main/skills/docs-sync-audit/SKILL.md</a>
* GitHub CLI, used to read pull request state
  <a href="https://cli.github.com/manual/gh_pr_view">https://cli.github.com/manual/gh_pr_view</a>

For background on agent orchestration and repository design, see the
Symphony specification and OpenAI's account of harness engineering.
Rolling Slots runs in an existing Codex session without a Symphony service.

* <a href="https://github.com/openai/symphony/blob/main/SPEC.md">https://github.com/openai/symphony/blob/main/SPEC.md</a>
* <a href="https://openai.com/index/harness-engineering/">https://openai.com/index/harness-engineering/</a>
</pre>
