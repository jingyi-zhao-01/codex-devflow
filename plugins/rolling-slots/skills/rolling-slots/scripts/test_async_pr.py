"""Use isolated hook state. Never run the real listener in these tests."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


GATE = Path(__file__).with_name("gate")
URL = "https://github.com/example/test-repo/pull/123"
MCP = "mcp__codex_apps__github_create_pull_request"


class AsyncPRTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(self.home), PLUGIN_DATA=str(self.home), HOME=str(self.home)))
        self.hook = runpy.run_path(str(GATE))["main"]

    def pre(self, tool, data):
        event = dict(session_id="test", hook_event_name="PreToolUse", tool_name=tool,
                     tool_input=data, agent_id="worker")
        response = subprocess.run([GATE], input=json.dumps(event), text=True,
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

    @patch("subprocess.run")
    def test_enqueue_known_successes_only(self, enqueue):
        listener = GATE.with_name("pr-watch")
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
            self.assertEqual(call.args, ([sys.executable, "-I", listener, URL],))
            self.assertEqual(call.kwargs["timeout"], 3)

    @patch("subprocess.run")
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

    @patch("subprocess.run")
    def test_follow_existing_pr_and_notify_on_change_only(self, launch):
        path = runpy.run_path(str(GATE.with_name("async_pr.py")))["status_path"](URL)
        path.parent.mkdir(parents=True)
        self.post("Bash", {"command": f'python3 -I "{GATE.with_name("pr-watch")}" {URL}'}, str(path))
        launch.assert_not_called()
        event = dict(hook_event_name="UserPromptSubmit", session_id="test")
        row = dict(state="OPEN", checked=9999999999, checks=[["untrusted text", "SUCCESS"]])
        path.write_text(json.dumps(row))
        self.assertIsNone(self.hook(dict(event, session_id="other")))
        notice = str(self.hook(event))
        self.assertIn(URL, notice)
        self.assertNotIn("untrusted text", notice)
        path.write_text(json.dumps(dict(row, checked=9999999998)))
        self.assertIsNone(self.hook(event))
        path.write_text(json.dumps(dict(row, decision="CHANGES_REQUESTED")))
        self.assertIn(URL, str(self.hook(event)))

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
        with patch.dict(os.environ, PATH=str(self.home) + os.pathsep + os.environ["PATH"]):
            notice = self.post("Bash", {"command": "gh pr create"}, URL)
            self.assertIn("tracking started", str(notice))
            path = Path(subprocess.check_output([GATE.with_name("pr-watch"), URL], text=True).strip())
        self.assertFalse((self.home / "closed").exists())
        for _ in range(100):
            if path.exists() and json.loads(path.read_text())["state"] == "MERGED":
                break
            time.sleep(0.05)
        row = json.loads(path.read_text())
        self.assertEqual(row["state"], "MERGED")
        self.assertEqual(row["checks"], [["ci", "SUCCESS"]])
        self.assertEqual(row["reviews"], [["APPROVED", "now"]])
        self.assertNotIn("private", path.read_text())
        calls = (self.home / "calls").read_text()
        self.assertEqual(calls.count("event listen"), 1)
        self.assertIn("review.submitted", calls)
        self.assertIn("check_suite.status.changed", calls)
