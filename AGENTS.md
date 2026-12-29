# Installing this plugin for a Codex user

When the user asks for installation, use a stable checkout of this repository.
Run `./install` from its root with the target user's normal Codex environment.
It uses a matching bundled binary or builds with Cargo when available.
It registers the local marketplace, installs the plugin and checks discovery,
GitHub access and hook trust. Keep the checkout for updates. Explain that PR changes can start the local
Codex daemon and queue a model turn for the original thread. Use the user's
agents.max_concurrent_threads_per_session for the hard cap, default 3.
Only change the setting when requested. Do not copy files
to global skill directories, change global instructions or edit trust hashes.

If prompted, tell the user once to review Rolling Slots in `/hooks` and start
a fresh session. Never approve hooks on their behalf. Run `./install --check`
to verify readiness. Exit 2 means review or GitHub authentication is pending.
Use `$rolling-slots:rolling-slots` in a new session. The full dispatch and PR
protocol is in `plugins/rolling-slots/skills/rolling-slots/SKILL.md`.

For source changes, run `python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts`.
For native changes also run both suites and the benchmark under the README Rust instructions.
Report which engine the installed plugin uses.
Keep the watcher read-only. Do not use real PR writes to test this plugin.
