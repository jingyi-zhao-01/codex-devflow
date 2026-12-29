"""Drive the production command with Codex hook payloads and isolated state."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


def job(key, stage="task", **extra):
    return dict(id=key, stage=stage, prompt="check " + key, **extra)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "config.toml").write_text("[agents]\nenabled=true\nmax_concurrent_threads_per_session=3\n")
        self.path = self.home / "rolling-slots/test.json"

    def hook(self, kind, **data):
        payload = dict(session_id="test", hook_event_name=kind, tool_use_id="call") | data
        result = subprocess.run([Path(__file__).with_name("gate")], input=json.dumps(payload),
            env=dict(os.environ, CODEX_HOME=str(self.home), PLUGIN_DATA=str(self.home)), text=True, capture_output=True, check=True)
        return json.loads(result.stdout or "{}")

    def pre(self, tasks, tool="spawn_agent", target=None, **kw):
        args = {"message": json.dumps(tasks)}
        if target:
            args["target"] = target
        return self.hook("PreToolUse", tool_name=tool, tool_input=args, **kw).get("hookSpecificOutput", {})

    def spawn(self, worker, tasks):
        out = self.pre(tasks)
        self.assertEqual(out["permissionDecision"], "allow", out)
        self.hook("PostToolUse", tool_name="spawn_agent", tool_response=json.dumps(dict(agent_id=worker)))
        return out["updatedInput"]["message"]

    def test_enforcement_and_isolation(self):
        self.assertIn("job A,", self.spawn("one", [job(c) for c in "ABCD"]))
        self.assertEqual(self.pre([], "collaborationwait_agent")["permissionDecision"], "deny")
        self.assertEqual(self.pre([], "Bash", session_id="other"), {})
        self.assertEqual(self.hook("Stop")["decision"], "block")
        self.spawn("two", [])
        self.spawn("three", [])
        self.assertEqual(self.pre([job("E")])["permissionDecision"], "deny")
        self.assertIn("job D,", self.hook("SubagentStop", agent_id="two")["reason"])
        for w in ("one", "two", "three"):
            self.assertEqual(self.hook("SubagentStop", agent_id=w), {})
        self.assertEqual(self.hook("Stop"), {})
        self.assertNotIn("check ", self.path.read_text())

    def test_authorship_priority_and_aliases(self):
        self.spawn("one", [job("A"), job("B")])
        self.spawn("two", [])
        for w in ("one", "two"):
            self.hook("SubagentStop", agent_id=w)
        for tool in ("multi_agent_v1send_input", "collaborationfollowup_task"):
            denied = self.pre([job("A", "review")], tool, "one")
            self.assertEqual(denied["permissionDecision"], "deny")
        tasks = [job("new"), job("A", "fix"), job("B", "review")]
        out = self.pre(tasks, "followup_task", "one")
        self.assertIn("job A, fix", out["updatedInput"]["message"])
        self.assertIn("job B, Read-only", self.hook("SubagentStop", agent_id="one")["reason"])

    def test_no_bypass(self):
        self.assertEqual(self.pre("raw"), {})
        self.assertEqual(self.pre([job("X")], agent_id="child")["permissionDecision"], "deny")
        self.assertFalse(self.path.exists())
        self.spawn("one", [job("started")])
        for jobs in ("raw", [job("X", "ci")], [job("X", "pr")], [job("X", "fix")],
                     [job("X", "review")], [job("X", worker="a")], [job("X"),job("X")]):
            self.assertEqual(self.pre(jobs)["permissionDecision"], "deny")
        for tool in ("resume_agent", "spawn_agents_on_csv", "collaborationsend_message"):
            self.assertEqual(self.pre([], tool)["permissionDecision"], "deny")

    def test_default_config_and_plugin_data(self):
        (self.home / "config.toml").unlink()
        self.assertIn("job A,", self.spawn("one", [job("A")]))
        self.assertEqual(len(json.loads(self.path.read_text())["workers"]), 3)

    def test_atomic_claim_and_dry_run(self):
        self.pre([job("X")], review_only=True)
        self.assertFalse(self.path.exists())
        with ThreadPoolExecutor(4) as pool:
            calls = list(pool.map(lambda i: self.pre([job("X")],tool_use_id=str(i)), range(4)))
        self.assertEqual(sum(c["permissionDecision"]=="allow" for c in calls), 1)

    def test_cancel_and_failed_spawn(self):
        self.pre([job("A"), job("B")])
        state = json.loads(self.path.read_text())
        state["workers"]["a"]["time"] = 0
        self.path.write_text(json.dumps(state))
        self.hook("Interrupt")
        self.assertEqual(self.hook("Stop"), {})
        self.assertIn("job C,", self.spawn("new", [job("C")]))

    def test_v2_identity_and_cancel(self):
        self.pre([job("Q"), job("next")], "collaborationspawn_agent")
        self.hook("PostToolUse", tool_name="collaborationspawn_agent",tool_response='{"task_name":"/root/foo"}')
        self.hook("SubagentStart",agent_id="id1")
        self.hook("Interrupt")
        self.assertEqual(self.hook("SubagentStop",agent_id="id1"), {})
        self.assertEqual(self.pre([job("Q","review")],"followup_task","/root/foo")["permissionDecision"],"deny")
