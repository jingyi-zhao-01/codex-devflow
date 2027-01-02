"""Exercise both hook paths with private state and fake GitHub and Codex CLIs."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
BRANCH = runpy.run_path(str(HERE / "branches.py"))
WATCH = runpy.run_path(str(HERE / "pr-watch"))
THREAD = "00000000-0000-4000-8000-000000000001"
FAIL = dict(databaseId=42, workflowDatabaseId=9, attempt=1, event="push",
            headBranch="main", conclusion="failure", updatedAt="2099-01-01T00:00:00Z")


class BranchTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(root)
        self.config = self.home / ".devflow.toml"
        self.enterContext(patch.dict(os.environ, HOME=root, CODEX_HOME=root, PLUGIN_DATA=root,
                                     PLUGIN_ROOT=str(HERE.parents[2]), GH_REPO="example/test",
                                     PATH=root + os.pathsep + os.environ["PATH"]))

    def test_settings(self):
        settings = BRANCH["pace"]["settings"]
        self.assertNotIn("branches", settings(self.home)["watch"])
        for value in ['"main"', '[false]', '[""]', '["../main"]', '["bad name"]', '["[abc]"]']:
            self.config.write_text("[watch]\nbranches=" + value)
            with self.assertRaisesRegex(ValueError, "watch.branches"):
                settings(self.home)
        self.config.write_text('[watch]\nbranches=["main","release/*"]')
        matches = BRANCH["pace"]["matches"]
        patterns = settings(self.home)["watch"]["branches"]
        self.assertTrue(matches("release/v1", patterns))
        self.assertFalse(matches("Main", patterns))
        self.assertFalse(matches("main", []))

    def test_upstream_discovery_only_on_start_and_new_sync(self):
        follow = BRANCH["follow_upstream"]
        self.assertFalse(BRANCH["pace"]["settings"](self.home)["follow_upstream"])
        self.config.write_text('[upstream]\nenabled=true')
        self.assertTrue(BRANCH["pace"]["settings"](self.home)["follow_upstream"])
        run = dict(FAIL, conclusion="success", event="schedule", workflowName="DevFlow upstream")
        head = dict(ref="devflow/upstream-" + "a" * 40, repo=dict(full_name="example/test"))
        pr = dict(head=head, user=dict(login="github-actions[bot]"), number=12)
        rows = [dict(pr, user=dict(login="human"), number=13),
                dict(pr, head=dict(head, repo=dict(full_name="other/test")), number=14),
                dict(pr, head=dict(head, ref="other"), number=15), pr]
        with patch("subprocess.check_output", side_effect=["[]", json.dumps(rows)]) as api, \
             patch("subprocess.Popen") as worker, patch("shutil.which", return_value="gh"):
            previous = None
            for runs in ([], [dict(run, workflowName="CI")], [run], [run]):
                previous = follow(self.home, "example/test", THREAD, runs, previous)
            self.assertEqual(api.call_count, 2)
            worker.assert_called_once()
            url = "https://github.com/example/test/pull/12"
            self.assertIn(url, worker.call_args.args[0])
            self.assertTrue((WATCH["pr"]["status_path"](url).with_suffix(".threads") / THREAD).exists())

    def test_post_merge_failure_on_configured_branch(self):
        self.config.write_text('[watch]\nbranches=["dev"]\npr_base_branches=["dev"]')
        policy = BRANCH["pace"]["settings"](self.home)
        self.assertTrue(policy["wake"]["branch_failure"])
        runs = [FAIL, dict(FAIL, headBranch="dev", event="pull_request", databaseId=43),
                dict(FAIL, headBranch="dev", event="push", databaseId=44)]
        self.assertEqual(BRANCH["changes"](runs, policy["watch"]["branches"], 100, {}),
                         [("failure", 44, 1)])

    def test_only_new_failures_and_recovery(self):
        latest = {}
        def changes(*runs):
            return BRANCH["changes"](runs, ["main"], 100, latest)
        self.assertFalse(changes(dict(FAIL, event="pull_request_target"), dict(FAIL, headBranch="dev"),
                                 dict(FAIL, updatedAt="1970-01-01T00:00:10Z"), dict(FAIL, event="merge_group")))
        self.assertEqual(changes(FAIL, FAIL), [("failure", 42, 1)])
        self.assertEqual(changes(dict(FAIL, attempt=2)), [("failure", 42, 2)])
        success = dict(FAIL, conclusion="success")
        self.assertFalse(changes(dict(success, databaseId=41), dict(success, workflowDatabaseId=10)))
        self.assertEqual(changes(dict(success, attempt=3)), [("recovery", 42, 3)])
        self.assertFalse(changes(FAIL, dict(success, databaseId=43)))

    @patch("subprocess.Popen")
    @patch("shutil.which", return_value="gh")
    def test_pr_subscriptions_are_independent(self, *_):
        pr = WATCH["pr"]
        url = "https://github.com/example/test/pull/1"
        path = pr["status_path"](url)
        other = THREAD[:-1] + "2"
        for thread, base in [(THREAD, "main"), (other, "dev")]:
            self.config.write_text(f'[watch]\npr_base_branches=["{base}"]\npr_head_branches=["feature/*"]')
            pr["main"](dict(session_id=thread, cwd=str(self.home), hook_event_name="PostToolUse",
                            tool_name="Bash", tool_input={"command": "gh pr create"}, tool_response=url))
        row = dict(state="OPEN", sha="abc", reviews=[], decision="", checks=[("unit", "FAILURE")],
                   base="main", head="feature/x", checked=time.time())
        path.write_text(json.dumps(row))
        with patch.dict(pr["pace"], wake=lambda *args: True):
            sent = {}
            WATCH["notify"](path, url, row, sent)
            self.assertEqual(list(sent), [THREAD])
        self.assertFalse(pr["selected"](path, THREAD, dict(row, head="fix/x")))
        for thread in (THREAD, other):
            result = pr["main"](dict(session_id=thread, cwd=str(self.home), hook_event_name="UserPromptSubmit"))
            self.assertEqual(bool(result), thread == THREAD)

    def test_branch_wake_switches(self):
        watch = BRANCH["watch"]
        for failure, recovery, expected in [(True, False, "failure"), (False, True, "recovery"), (False, False, None)]:
            self.config.write_text(f"[watch]\nbranches=['main']\n[wake]\nbranch_failure={str(failure).lower()}"
                                   f"\nbranch_recovery={str(recovery).lower()}")
            def fetch(*_):
                self.config.write_text("[watch]\nbranches=[]")
                return [FAIL, dict(FAIL, databaseId=43, conclusion="success")]
            with patch.dict(watch.__globals__, fetch=fetch), patch("time.sleep"), \
                 patch.dict(BRANCH["pace"], wake=lambda _, msg: messages.append(msg)):
                messages = []
                watch(self.home, "example/test", THREAD, self.home / "status.json")
            for kind in ("failure", "recovery"):
                self.assertEqual(str(messages).count(kind + " https://"), int(expected == kind))

    def test_failure_retry_and_recovery(self):
        nested = self.home / "src"
        nested.mkdir()
        gh = """
echo "$*" >> "$HOME/queries"
if test -s "$HOME/notices"; then cat "$HOME/recovered"; else cat "$HOME/runs"; fi
"""
        codex = """
test "$1" = queue || exit 0
if ! test -e "$HOME/retry"; then echo "$*" > "$HOME/retry"; exit 1; fi
echo "$*" >> "$HOME/notices"
"""
        for name, script in [("gh", gh), ("codex", codex)]:
            cli = self.home / name
            cli.write_text("#!/bin/sh\n" + script)
            cli.chmod(0o700)
        (self.home / "runs").write_text(json.dumps([FAIL, FAIL, dict(FAIL, headBranch="other")]))
        (self.home / "recovered").write_text(json.dumps([dict(FAIL, conclusion="success", attempt=2)]))
        def hook(**extra):
            event = dict(session_id=THREAD, cwd=str(nested), hook_event_name="UserPromptSubmit", **extra)
            return subprocess.run([os.environ.get("PR_TEST_BIN", HERE / "tool-hook")], input=json.dumps(event),
                                  text=True, capture_output=True, check=True, timeout=5).stdout
        self.config.write_text('[watch]\nbranches=["main"]\npoll_interval_seconds=1')
        self.assertFalse(hook(agent_id="worker"))
        self.assertIn("started", hook())
        self.assertFalse(hook())
        notices = self.home / "notices"
        for _ in range(250):
            if notices.exists() and len(notices.read_text().splitlines()) >= 2:
                break
            time.sleep(.03)
        self.config.write_text('[watch]\nbranches=[]')
        self.assertIn("--branch main", (self.home / "queries").read_text())
        failure, recovery = notices.read_text().splitlines()
        self.assertEqual(failure, (self.home / "retry").read_text().strip())
        for msg, kind, attempt in [(failure, "failure", 1), (recovery, "recovery", 2)]:
            self.assertTrue(msg.startswith(f"queue --thread {THREAD} --resume --message "))
            self.assertIn(f"{kind} https://github.com/example/test/actions/runs/42/attempts/{attempt}", msg)
            self.assertEqual(msg.count("https://"), 1)
            self.assertIn("$pr-pilot:ci-fix", msg)
        lock = next((self.home / ".local/state/codex-rolling-slots/branches").glob("*.lock"))
        with lock.open() as fd:
            for _ in range(100):
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    time.sleep(.03)
            self.fail("Disabled branch listener did not exit")

    def test_issue_settings_and_deduplication(self):
        settings = BRANCH["pace"]["settings"]
        self.assertFalse(settings(self.home)["issues"]["enabled"])
        for value in ("enabled=1", "resolve=1", "numbers=3", "numbers=[0]", "numbers=[true]", "typo=true"):
            self.config.write_text("[issues]\n" + value)
            with self.assertRaises(ValueError):
                settings(self.home)
        latest = {}
        item = dict(number=7, updatedAt="2099-01-01T00:00:00Z")
        rows = [item, item, dict(item, number=8), dict(item, number=True),
                dict(item, number="attack"), dict(item, number=3, updatedAt="1970-01-01T00:00:01Z")]
        changes = BRANCH["issue_changes"]
        with patch("subprocess.check_output", return_value=json.dumps(rows)):
            self.assertEqual(changes("example/test", [7], 100, latest), [7])
            self.assertEqual(changes("example/test", None, 100, latest), [8])
            self.assertEqual(changes("example/test", None, 100, latest), [])
        with patch("subprocess.check_output", return_value=json.dumps([dict(item, updatedAt="2099-01-02T00:00:00Z")])):
            self.assertEqual(changes("example/test", None, 100, latest), [7])

    def test_issue_resolution_wake(self):
        self.config.write_text("[issues]\nenabled=true\nresolve=true")
        watch = BRANCH["watch"]
        def fetch(*_):
            self.config.write_text("[issues]\nenabled=false")
            return [7, 7]
        with patch.dict(watch.__globals__, issue_changes=fetch), patch("time.sleep"), \
             patch.dict(BRANCH["pace"], wake=lambda thread, msg: messages.append((thread, msg))):
            messages = []
            watch(self.home, "example/test", THREAD, self.home / "status.json", "issues")
        [(thread, message)] = messages
        self.assertEqual(thread, THREAD)
        self.assertEqual(message.count("https://github.com/example/test/issues/7"), 1)
        self.assertIn("$pr-pilot:issue-resolve", message)
        self.assertIn("no permission", message)

    def test_issue_listener(self):
        self.config.write_text("[watch]\npoll_interval_seconds=1\n[issues]\nenabled=true\nnumbers=[7]")
        (self.home / "items").write_text(json.dumps([
            dict(number=n, updatedAt="2099-01-01T00:00:00Z", title="do not send this") for n in (7, 8)]))
        for name, script in [("gh", 'echo "$*" >> "$HOME/queries"\ncat "$HOME/items"'),
                             ("codex", 'if test "$1" = queue; then echo "$*" >> "$HOME/notices"; fi')]:
            cli = self.home / name
            cli.write_text("#!/bin/sh\n" + script)
            cli.chmod(0o700)
        event = dict(session_id=THREAD, cwd=str(self.home), hook_event_name="UserPromptSubmit")
        def hook():
            return subprocess.check_output([os.environ.get("PR_TEST_BIN", HERE / "tool-hook")],
                                           input=json.dumps(event), text=True, timeout=5)
        self.assertIn("issues", hook())
        self.assertFalse(hook())
        queries = self.home / "queries"
        for _ in range(150):
            if queries.exists() and len(queries.read_text().splitlines()) >= 2:
                break
            time.sleep(.03)
        self.config.write_text("[issues]\nenabled=false")
        self.assertGreaterEqual(queries.read_text().count("issue list -R example/test"), 2)
        self.assertNotIn("run list", queries.read_text())
        message = (self.home / "notices").read_text()
        self.assertEqual(message.count(f"queue --thread {THREAD} --resume"), 1)
        self.assertIn("https://github.com/example/test/issues/7", message)
        self.assertIn("$pr-pilot:issue-watch", message)
        self.assertNotIn("issues/8", message)
        self.assertNotIn("do not send this", message)
