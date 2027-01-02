"""Use isolated hook state. Never run the real listener in these tests."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


PR = Path(__file__).resolve().parent
GATE = PR / "async_pr.py"
URL = "https://github.com/example/test-repo/pull/123"
MCP = "mcp__codex_apps__github_create_pull_request"

EXEC_CODE = ('store("slug","example/test-repo");const r=await tools.' + MCP +
             '({repository_full_name:load("slug"),base:"main",head:"fix"});'
             'text(JSON.stringify(r.structuredContent??r.content).slice(0,550))')
EXEC_REPLY = [{"type": "input_text", "text": "Script completed\nWall time 5.6 seconds\nOutput:\n"},
              {"type": "input_text", "text": '{"url":"' + URL + '","number":123,"state":"open",'
               '"merged":false,"mergeable":false,"draft":false,"body":"truncated'}]


class AsyncPRTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID="", CODEX_HOME=str(self.home), PLUGIN_DATA=str(self.home), HOME=str(self.home)))
        self.hook = runpy.run_path(str(GATE))["main"]

    def pre(self, tool, data):
        event = dict(session_id="test", cwd=str(self.home), hook_event_name="PreToolUse", tool_name=tool,
                     tool_input=data, agent_id="worker")
        response = subprocess.run([os.environ.get("PR_TEST_BIN", GATE.with_name("tool-hook"))], input=json.dumps(event), text=True,
                                  env=dict(os.environ, PLUGIN_ROOT=str(GATE.resolve().parents[3])),
                                  capture_output=True, check=True)
        return json.loads(response.stdout or "{}").get("hookSpecificOutput", {})

    def test_block_direct_waits_even_without_rolling_jobs(self):
        for tool, args in [
            ("Bash", {"command": "gh pr checks 1 --watch"}),
            ("exec_command", {"cmd": "cd project && gh -R org/repo run watch 12"}),
            ("shell", {"command": ["bash", "-lc", "gh event listen"]}),
            ("shell_command", {"command": "GH_REPO=org/repo /usr/bin/gh pr checks --watch=true"}),
        ]:
            result = self.pre(tool, args)
            self.assertEqual(result["permissionDecision"], "deny")
            self.assertIn("pr-watch", result["permissionDecisionReason"])
        self.assertFalse((self.home / "rolling-slots").exists())

    def test_ignore_nonblocking_commands_and_text(self):
        for cmd in ["gh pr checks", "gh pr checks 1 --watch=false", "gh run watch --help",
                    "echo 'gh event listen'", "echo hi # gh run watch 9",
                    "cat <<'EOF'\ngh run watch 9\nEOF", "gh pr create --body 'gh run watch 9'"]:
            self.assertEqual(self.pre("Bash", {"command": cmd}), {})
        self.assertEqual(self.pre("chat", {"command": "gh event listen"}), {})

    def post(self, name, args, result, **extra):
        return self.hook(dict(session_id="test", hook_event_name="PostToolUse",
                              tool_name=name, tool_input=args, tool_response=result, **extra))

    @patch("subprocess.Popen")
    def test_enqueue_known_successes_only(self, enqueue):
        listener = PR / "pr-watch"
        with patch.object(Path, "is_file", return_value=True):
            self.post("Bash", {"command": "cd project && gh pr create --fill"}, URL + "\n")
            self.post("exec_command", {"cmd": "gh pr create"}, {"output": URL, "exit_code": 0})
            self.post("shell", {"command": "gh pr create"},
                      "Chunk ID: abc\nWall time: 0s\nProcess exited with code 0\nOutput:\n" + URL)
            self.post(MCP, {"repository_full_name": "example/test-repo"},
                      json.dumps({"structuredContent": {"display_url": URL}}))
            self.post(MCP, {}, {"content": [{"type": "text", "text": json.dumps({"url": URL})}]})
        self.assertEqual(enqueue.call_count, 5)
        for call in enqueue.call_args_list:
            self.assertEqual(call.args, ([sys.executable, "-I", listener, URL, "--worker"],))
            self.assertTrue(call.kwargs["start_new_session"])

    @patch("subprocess.Popen")
    def test_exec_creation(self, launch):
        hooks = json.loads((GATE.parents[3] / "hooks/hooks.json").read_text())["hooks"]
        for tool in ("exec", "functions.exec"):
            self.assertTrue(re.fullmatch(hooks["PostToolUse"][0]["matcher"], tool))
        response = self.post("exec", EXEC_CODE, EXEC_REPLY)
        self.assertIn("tracking started", str(response))
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[0][-2:], [URL, "--worker"])
        self.assertEqual(json.loads(launch.call_args.kwargs["env"]["DEVFLOW_WATCH"])["mode"], "eager")
        direct = 'const r = await tools.' + MCP + '({repository_full_name:"example/test-repo"});'
        self.assertIn("tracking started", str(self.post("functions.exec", {"code": direct},
                      {"structuredContent": {"url": URL, "number": 123, "state": "open"}})))

    @patch("subprocess.Popen")
    def test_exec_ignores_ambiguous_or_failed_results(self, launch):
        for code in ('text("' + MCP + '")', EXEC_CODE.replace("example/test-repo", "other/repo"),
                     EXEC_CODE.replace("create_pull_request", "get_pull_request"), EXEC_CODE * 2):
            self.post("exec", code, EXEC_REPLY)
        for reply in [URL, {"body": URL}, {"url": URL, "number": 9, "state": "open"},
                      {"url": URL, "isError": True}, EXEC_REPLY + [EXEC_REPLY[1]],
                      {"url": URL, "number": 123, "state": "closed"}]:
            self.post("exec", EXEC_CODE, reply)
        self.post("exec", EXEC_CODE, EXEC_REPLY, success=False)
        self.post("exec", EXEC_CODE, EXEC_REPLY, agent_id="child")
        launch.assert_not_called()

    @patch("subprocess.Popen")
    def test_no_side_effects_from_failed_commands_or_unrelated_output(self, enqueue):
        args = {"cmd": "gh pr create"}
        with patch.object(Path, "is_file", return_value=False):
            self.post("exec_command", args, URL)
        with patch.object(Path, "is_file", return_value=True):
            self.post("exec_command", args, URL, review_only=True)
            self.post("exec_command", args, {"output": URL, "exit_code": 1})
            self.post("exec_command", args, "Exit code: 1\nOutput:\n" + URL)
            self.post("exec_command", args, {"output": URL, "session_id": 123})
            self.post("Bash", {"command": "echo gh pr create"}, URL)
            self.post("Bash", {"command": "gh pr create --dry-run"}, URL)
            self.post("Bash", {"command": "gh pr create; echo " + URL}, URL)
            self.post("Bash", {"command": "gh pr view"}, URL)
            self.post("chat", args, URL)
            self.post(MCP, {}, {"isError": True, "url": URL})
            self.post(MCP, {}, {"body": URL})
            self.post(MCP, {"repository_full_name": "other/repo"}, {"url": URL})
            for value in [URL + "?token=bad", URL + ";echo hi", "see " + URL, URL.replace(".com", ".evil")]:
                self.post("exec_command", args, value)
        enqueue.assert_not_called()

    def test_follow_existing_pr_and_notify_on_change_only(self):
        path = runpy.run_path(str(PR / "async_pr.py"))["status_path"](URL)
        path.parent.mkdir(parents=True)
        with patch("subprocess.Popen") as launch:
            self.post("Bash", {"command": f'python3 -I "{PR / "pr-watch"}" {URL}'}, str(path))
        launch.assert_called_once()
        event = dict(hook_event_name="UserPromptSubmit", session_id="test")
        row = dict(state="OPEN", checked=9999999999, checks=[["untrusted text", "SUCCESS"]])
        path.write_text(json.dumps(row))
        self.assertIsNone(self.hook(dict(event, session_id="other")))
        notice = subprocess.check_output(
            [os.environ.get("PR_TEST_BIN", GATE)], input=json.dumps(event), text=True,
            env=dict(os.environ, PLUGIN_ROOT=str(GATE.resolve().parents[3])))
        self.assertIn("$pr-pilot:pr-watch", notice)
        self.assertIn(URL, notice)
        self.assertNotIn("untrusted text", notice)
        path.write_text(json.dumps(dict(row, checked=9999999998)))
        self.assertIsNone(self.hook(event))
        path.write_text(json.dumps(dict(row, decision="CHANGES_REQUESTED")))
        self.assertIn(URL, str(self.hook(event)))

    @patch("subprocess.run")
    def test_wake_original_threads_only_on_meaningful_changes(self, run):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        path = watcher["pr"]["status_path"](URL)
        folder = path.with_suffix(".threads")
        folder.mkdir(parents=True)
        thread = "00000000-0000-4000-8000-000000000111"
        (folder / thread).touch()
        (folder / "ordinary-name").touch()
        sent = {}
        row = dict(state="OPEN", sha="a", decision="REVIEW_REQUIRED", reviews=[],
                   checks=[["untrusted", "IN_PROGRESS"]])
        def send(**new):
            row.update(new)
            watcher["notify"](path, URL, row, sent)
        send()
        run.assert_not_called()
        send(checks=[["untrusted", "FAILURE"]])
        sent.clear()  # Restart the listener with the same subscriber.
        send(checked=123)
        send(checks=[["untrusted", "SUCCESS"]])
        send(reviews=[["CHANGES_REQUESTED", "now"]])
        send(lastComment="comment-id")
        send(mergeable="CONFLICTING")
        send(state="MERGED")
        send()
        calls = [c.args[0] for c in run.call_args_list if c.args[0][1] == "queue"]
        self.assertEqual(len(calls), 6)
        self.assertIn("verify the original issue state", calls[-1][-1])
        for argv in calls:
            self.assertEqual(argv[:6], ["codex", "queue", "--thread", thread, "--resume", "--message"])
            self.assertNotIn("untrusted", argv[-1])
            self.assertIn(URL, argv[-1])
            self.assertIn("$pr-pilot:pr-watch", argv[-1])

    def test_review_thread_wakes(self):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        path = watcher["pr"]["status_path"](URL)
        folder = path.with_suffix(".threads")
        folder.mkdir(parents=True)
        (folder / "00000000-0000-4000-8000-000000000111").touch()
        data = dict(state="OPEN", headRefOid="abc", baseRefName="dev", mergeStateStatus="CLEAN",
                    reviewDecision="", latestReviews=[], updatedAt="now", statusCheckRollup=[])
        comment = dict(id="untrusted", updatedAt="now")
        thread = dict(id="t1", isResolved=False, isOutdated=True, comments=dict(totalCount=1, nodes=[comment]))
        page = dict(nodes=[thread], pageInfo=dict(hasNextPage=False))
        wake = Mock(return_value=True)
        sent = {}

        def send(**changes):
            live = dict(data, reviewThreads=page, **changes)
            payload = dict(data=dict(repository=dict(pullRequest=live)))
            with patch("subprocess.check_output", side_effect=[json.dumps(data), json.dumps(payload)]), \
                 patch.dict(watcher["pr"]["pace"], wake=wake):
                row = watcher["snapshot"](URL)
                self.assertNotIn("untrusted", json.dumps(row))
                watcher["notify"](path, URL, row, sent, pr_checks=False)
            return wake.call_args.args[-1]

        self.assertIn("Outdated", send())
        self.assertNotIn("pr-merge", send())
        wake.assert_called_once()
        comment.update(id="reply", updatedAt="later")
        self.assertIn("review-fix", send())
        self.assertEqual(wake.call_count, 2)
        data["mergeStateStatus"] = "BLOCKED"
        thread["isOutdated"] = False
        self.assertIn("Unresolved", send())
        thread["isResolved"] = True
        self.assertIn("incomplete", send(headRefOid="changed"))
        data["mergeStateStatus"] = "CLEAN"
        page["pageInfo"]["hasNextPage"] = True
        self.assertIn("incomplete", send())
        page["pageInfo"]["hasNextPage"] = False
        self.assertIn("pr-merge", send())
        self.assertIn("Scheduled merging is off", send())
        self.assertEqual(wake.call_count, 6)

    def test_minor_coderabbit_review_filter(self):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        bot = dict(login="coderabbitai[bot]")
        label = "_⚠️ Potential issue_ | _🟡 Minor_\n\nRename this variable."
        review = dict(author=bot, body="**Actionable comments posted: 2**", submittedAt="now", state="COMMENTED")
        data = dict(state="OPEN", headRefOid="abc", reviewDecision="", updatedAt="now",
                    statusCheckRollup=[], latestReviews=[review],
                    comments=[dict(id="human"), dict(author=bot, body=label, id="minor")])
        def read(*bodies, enabled=True, total=2):
            watcher["minor_review"].cache_clear()
            nodes = [dict(id=str(i), updatedAt="now", body=b) for i, b in enumerate(bodies)]
            details = dict(review, comments=dict(totalCount=total, nodes=nodes))
            payload = dict(data=dict(repository=dict(pullRequest=dict(latestReviews=dict(nodes=[details])))))
            with patch("subprocess.check_output", side_effect=[json.dumps(data), json.dumps(payload)]) as gh:
                row = watcher["snapshot"](URL, enabled)
                if not enabled:
                    self.assertEqual(gh.call_count, 1)
                return row
        row = read(label, "_🧹 Nitpick_")
        self.assertEqual(row["reviews"], [])
        self.assertEqual(row["lastComment"], "human")
        self.assertNotIn("Rename", json.dumps(row))
        self.assertTrue(read(label, "_⚠️ Potential issue_ | _🟠 Major_")["reviews"])
        self.assertTrue(read(label, "unknown")["reviews"])
        self.assertTrue(read(label, total=2)["reviews"])
        self.assertTrue(read(label, label, enabled=False)["reviews"])
        with patch("subprocess.check_output", side_effect=[json.dumps(data), OSError()]):
            watcher["minor_review"].cache_clear()
            self.assertTrue(watcher["snapshot"](URL, True)["reviews"])
        review["author"] = dict(login="human")
        self.assertTrue(read(label, label)["reviews"])
        review.update(author=bot, state="CHANGES_REQUESTED")
        self.assertTrue(read(label, label)["reviews"])

    def test_minor_inline_threads_do_not_wake_or_bypass_preflight(self):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        review = dict(author=dict(login="coderabbitai"), submittedAt="now", state="COMMENTED")
        data = dict(state="OPEN", headRefOid="abc", baseRefName="main", updatedAt="now",
                    reviewDecision=None, statusCheckRollup=[], latestReviews=[], isDraft=False)
        comment = dict(id="inline", updatedAt="now")
        thread = dict(id="thread", isResolved=False, isOutdated=False,
                      comments=dict(totalCount=1, nodes=[comment]))
        page = dict(nodes=[], pageInfo=dict(hasNextPage=False))

        def read(threads, body="🟡 Minor", enabled=True):
            live = dict(data, labels=page, reviewThreads=dict(page, nodes=threads))
            calls = [json.dumps(data)]
            if enabled and data["latestReviews"]:
                details = dict(review, comments=dict(totalCount=1, nodes=[dict(comment, body=body)]))
                payload = dict(latestReviews=dict(nodes=[details]))
                calls.append(json.dumps(dict(data=dict(repository=dict(pullRequest=payload)))))
            calls.append(json.dumps(dict(data=dict(repository=dict(pullRequest=live)))))
            with patch("subprocess.check_output", side_effect=calls):
                return watcher["signal"](watcher["snapshot"](URL, enabled), True)

        for status in ("CLEAN", "BLOCKED"):
            data.update(mergeStateStatus=status, latestReviews=[])
            baseline = read([])
            data.update(latestReviews=[review], updatedAt=status)
            comment["updatedAt"] = status
            self.assertEqual(read([thread]), baseline)
            data["updatedAt"] = comment["updatedAt"] = status + "-edit"
            self.assertEqual(read([thread], "🧹 Nitpick"), baseline)
            self.assertNotEqual(read([thread], enabled=False), baseline)
            human = dict(id="human", updatedAt="now")
            for count in (1, 2):
                other = dict(thread, comments=dict(totalCount=count, nodes=[human]))
                self.assertNotEqual(read([other]), baseline)
            edited = dict(thread, comments=dict(totalCount=1, nodes=[dict(comment, updatedAt="newer")]))
            self.assertNotEqual(read([edited]), baseline)
            data["updatedAt"] = comment["updatedAt"] = status + "-major"
            self.assertNotEqual(read([thread], "🟠 Major"), baseline)
            live = dict(data, labels=page, reviewThreads=dict(page, nodes=[thread]))
            self.assertIn("Unresolved", watcher["ready"]["check"](live, "main", "abc"))

    def test_pr_checks_off_preserves_review_wakes(self):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        path = watcher["pr"]["status_path"](URL)
        folder = path.with_suffix(".threads")
        folder.mkdir(parents=True)
        thread = "00000000-0000-4000-8000-000000000111"
        (folder / thread).touch()
        row = dict(state="OPEN", sha="a", decision="REVIEW_REQUIRED", reviews=[])
        sent = {}
        wake = Mock(return_value=True)
        with patch.dict(watcher["pr"]["pace"], wake=wake):
            for state in ("IN_PROGRESS", "FAILURE", "SUCCESS"):
                row["checks"] = [["ci", state]]
                watcher["notify"](path, URL, row, sent, pr_checks=False)
            wake.assert_not_called()
            row["reviews"] = [["CHANGES_REQUESTED", "now"]]
            watcher["notify"](path, URL, row, sent, pr_checks=False)
            wake.assert_called_once()

    def test_interval_uses_fixed_ticks_without_events_or_catch_up(self):
        watcher = runpy.run_path(str(PR / "pr-watch"))
        path = self.home / "state.json"
        options = dict(mode="interval", interval_seconds=10, poll_interval_seconds=1, timeout_hours=1)
        now, checks = 0, []
        def advance(seconds):
            nonlocal now
            now += seconds
        def snapshot(url, ignore_coderabbit_minor):
            checks.append(now)
            advance(15 if len(checks) == 2 else 3)
            return dict(state="MERGED" if len(checks) == 3 else "OPEN")
        with patch.dict(os.environ, DEVFLOW_WATCH=json.dumps(options)), \
             patch.dict(watcher["watch"].__globals__, snapshot=snapshot), \
             patch("time.monotonic", side_effect=lambda: now), patch("time.sleep", side_effect=advance), \
             patch("subprocess.run") as run:
            watcher["watch"](URL, path, Mock())
        run.assert_not_called()
        self.assertEqual(checks, [0, 10, 30])
        self.assertEqual(json.loads(path.read_text())["poll"], 10)

    def test_background_worker_is_nonblocking_and_deduplicated(self):
        import time
        fake = self.home / "gh"
        fake.write_text("""#!/bin/sh
echo "$*" >> "$HOME/calls"
if [ "$1" = event ]; then
  sleep 1
  touch "$HOME/closed"
  exit 0
fi
state=OPEN
if test -f "$HOME/closed"; then state=MERGED; fi
echo '{"state":"'"$state"'","headRefOid":"123","updatedAt":"now","reviewDecision":"APPROVED",
"latestReviews":[{"state":"APPROVED","submittedAt":"now","body":"private"}],
"statusCheckRollup":[{"name":"ci","conclusion":"SUCCESS"}]}'
""")
        fake.chmod(0o700)
        fake_codex = self.home / "codex"
        fake_codex.write_text("""#!/bin/sh
if test "$1" = queue; then
  echo "$*" >> "$HOME/messages"
  for n in 1 2 3 4 5 6 7 8; do
    test -e "$HOME/release" && exit 0
    sleep 0.5
  done
fi
""")
        fake_codex.chmod(0o700)
        thread = "00000000-0000-4000-8000-000000000112"
        with patch.dict(os.environ, PATH=str(self.home) + os.pathsep + os.environ["PATH"]):
            event = dict(session_id=thread, hook_event_name="PostToolUse", tool_name="Bash",
                         tool_input={"command": "gh pr create"}, tool_response=URL)
            result = subprocess.run([os.environ.get("PR_TEST_BIN", GATE.with_name("tool-hook"))], input=json.dumps(event), text=True,
                                    env=dict(os.environ, PLUGIN_ROOT=str(GATE.resolve().parents[3])),
                                    timeout=2, capture_output=True, check=True)
            self.assertIn("tracking started", result.stdout)
            wrapped = dict(event, tool_name="exec", tool_input=EXEC_CODE, tool_response=EXEC_REPLY)
            notice = subprocess.check_output(
                [os.environ.get("PR_TEST_BIN", GATE.with_name("tool-hook"))],
                input=json.dumps(wrapped), text=True,
                env=dict(os.environ, PLUGIN_ROOT=str(GATE.resolve().parents[3])), timeout=2)
            self.assertIn("tracking started", notice)
            path = Path(subprocess.check_output([PR / "pr-watch", URL], text=True).strip())
        self.assertFalse((self.home / "closed").exists())
        for _ in range(100):
            if path.exists() and json.loads(path.read_text())["state"] == "MERGED":
                break
            time.sleep(0.05)
        # The first wake is still blocked in the fake CLI. Listening must continue.
        self.assertEqual((self.home / "messages").read_text().count("queue --thread"), 1)
        (self.home / "release").touch()
        for _ in range(60):
            if (self.home / "messages").read_text().count("queue --thread") == 2:
                break
            time.sleep(0.05)
        self.assertEqual((self.home / "messages").read_text().count("queue --thread " + thread), 2)
        row = json.loads(path.read_text())
        self.assertEqual(row["state"], "MERGED")
        self.assertEqual(row["checks"], [["ci", "SUCCESS"]])
        self.assertEqual(row["reviews"], [["APPROVED", "now"]])
        self.assertNotIn("private", path.read_text())
        calls = (self.home / "calls").read_text()
        self.assertEqual(calls.count("event listen"), 1)
        self.assertIn("review.submitted", calls)
        self.assertIn("check_suite.status.changed", calls)
