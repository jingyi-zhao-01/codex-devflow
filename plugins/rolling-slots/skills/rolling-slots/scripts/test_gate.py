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
        payload = dict(session_id="test", hook_event_name=kind, tool_use_id="call", cwd=str(self.home)) | data
        script = "tool-hook" if kind in ("PreToolUse", "PostToolUse") else "gate"
        root = Path(__file__).resolve().parents[3]
        result = subprocess.run([os.environ.get("ROLLING_TEST_BIN", Path(__file__).with_name(script))], input=json.dumps(payload),
            env=dict(os.environ, PLUGIN_ROOT=str(root), CODEX_HOME=str(self.home), PLUGIN_DATA=str(self.home)), text=True, capture_output=True, check=True)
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
        self.assertEqual(self.pre([], "Bash")["permissionDecision"], "deny")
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

    def test_fresh_reviewers_never_take_development_or_another_review(self):
        (self.home / ".devflow.toml").write_text("[dispatch]\nslots=2\nfresh_reviewer=true")
        self.spawn("one", [job("A"), job("B")])
        self.spawn("two", [])
        for agent in ("one", "two"):
            self.hook("SubagentStop", agent_id=agent)
        work = [job("A", "review"), job("B", "review"), job("C")]
        self.assertEqual(self.pre(work, "followup_task", "two")["permissionDecision"], "deny")
        out = self.pre(work)["updatedInput"]
        self.assertEqual(out["fork_turns"], "none")
        self.assertIn("job A,", out["message"])
        self.hook("PostToolUse", tool_name="spawn_agent", tool_response=dict(agent_id="fresh"))
        self.assertIn("job B,", self.spawn("another", []))
        self.assertEqual(self.pre([], "followup_task", "one")["permissionDecision"], "deny")
        self.assertEqual(self.hook("SubagentStop", agent_id="fresh"), {})
        self.assertIn("job C,", self.pre([], "followup_task", "one")["updatedInput"]["message"])
        self.hook("SubagentStop", agent_id="another")
        self.hook("SubagentStop", agent_id="one")
        self.assertEqual(self.pre([job("A", "review")], "followup_task", "fresh")["permissionDecision"], "deny")
        self.assertIn("job A,", self.spawn("third", [job("A", "review")]))
        self.assertIn("job B, fix", self.pre([job("B", "fix")], "followup_task", "two")["updatedInput"]["message"])

    def test_developer_refills_while_review_waits(self):
        (self.home / ".devflow.toml").write_text("[dispatch]\nfresh_reviewer=true")
        self.spawn("one", [job("A"), job("B")])
        self.spawn("two", [])
        self.hook("SubagentStop", agent_id="one")
        self.spawn("reviewer", [job("A", "review"), job("parent", "review", author="root"), job("C")])
        self.assertIn("job C,", self.hook("SubagentStop", agent_id="two")["reason"])
        self.assertIn("job parent,", self.spawn("new-reviewer", []))
        self.hook("PostToolUse", tool_name="interrupt_agent", tool_input={"target": "new-reviewer"})
        self.assertIn("job parent,", self.spawn("replacement", [job("parent", "review")]))

    def test_enforced_first_dispatch(self):
        (self.home / ".devflow.toml").write_text('[dispatch]\nmode="enforced"\nslots=1')
        nested = self.home / "src"
        nested.mkdir()
        for tool in ("spawn_agent", "collaboration.spawn_agent", "multi_agent_v2_followup_task",
                     "send_input", "send_message", "resume_agent", "spawn_agents_on_csv"):
            with self.subTest(tool=tool):
                result = self.hook("PreToolUse", tool_name=tool, cwd=str(nested),
                                   tool_input={"message": "Check parser"})["hookSpecificOutput"]
                self.assertEqual(result["permissionDecision"], "deny")
                reason = result["permissionDecisionReason"]
                self.assertIn("spawn_agent", reason)
                self.assertIn('[{"id":"T1"', reason)
        self.assertEqual(self.pre([], "Bash"), {})
        self.assertEqual(self.pre([], "interrupt_agent"), {})
        self.assertFalse(self.path.exists())
        self.assertIn("job A,", self.spawn("one", [job("A"), job("B")]))
        self.assertEqual(self.pre([])["permissionDecision"], "deny")
        self.assertIn("job B,", self.hook("SubagentStop", agent_id="one")["reason"])

    def test_dispatch_mode_scope_and_validation(self):
        project = self.home / ".devflow.toml"
        project.write_text('[dispatch]\nmode="opt-in"')
        self.assertEqual(self.pre("plain"), {})
        self.assertEqual(self.pre([job("T")], session_id="batch")["permissionDecision"], "allow")
        for mode in ('"enforce"', 'true'):
            project.write_text("[dispatch]\nmode=" + mode)
            self.assertEqual(self.pre("plain")["permissionDecision"], "deny")
            self.assertEqual(self.pre([job("X")])["permissionDecision"], "deny")
        project.write_text('[dispatch]\nmode="enforced"')
        repo = self.home / "other"
        (repo / ".git").mkdir(parents=True)
        self.assertEqual(self.pre("plain", cwd=str(repo)), {})
        self.assertFalse(self.path.exists())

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

    def test_idle_session_has_no_injected_context(self):
        root = Path(__file__).resolve().parents[3]
        hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"]
        self.assertNotIn("SessionStart", hooks)
        self.assertEqual(self.hook("UserPromptSubmit", prompt="Hello"), {})
        self.assertFalse(self.path.parent.exists())

    def test_auto_delegate_only_prompts_the_parent_without_claiming_slots(self):
        project = self.home / ".devflow.toml"
        nested = self.home / "src"
        nested.mkdir()
        prompt = dict(cwd=str(nested), prompt="private user input")
        project.write_text('[dispatch]\nmode="enforced"\nauto_delegate=false')
        self.assertEqual(self.hook("UserPromptSubmit", **prompt), {})
        project.write_text('[dispatch]\nmode="enforced"\nauto_delegate=true')
        output = self.hook("UserPromptSubmit", **prompt)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptSubmit")
        self.assertIn("$rolling-slots:rolling-slots", output["additionalContext"])
        self.assertNotIn(prompt["prompt"], str(output))
        self.assertEqual(self.hook("UserPromptSubmit", agent_id="child", **prompt), {})
        self.assertEqual(self.hook("UserPromptSubmit", review_only=True, **prompt), {})
        (nested / ".git").mkdir()
        self.assertEqual(self.hook("UserPromptSubmit", **prompt), {})
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(self.pre("plain")["permissionDecision"], "deny")
        self.assertIn("job A,", self.spawn("one", [job("A")]))

    def test_auto_delegate_respects_disabled_agents_and_validates_booleans(self):
        project = self.home / ".devflow.toml"
        project.write_text('[dispatch]\nauto_delegate="true"')
        self.assertEqual(self.pre([job("A")])["permissionDecision"], "deny")
        project.write_text('[dispatch]\nauto_delegate=true')
        self.assertEqual(self.pre("plain"), {})
        self.assertIn("hookSpecificOutput", self.hook("UserPromptSubmit"))
        (self.home / "config.toml").write_text("[agents]\nenabled=false")
        self.assertEqual(self.hook("UserPromptSubmit"), {})

    def test_default_config_and_plugin_data(self):
        (self.home / "config.toml").unlink()
        self.assertIn("job A,", self.spawn("one", [job(c) for c in "ABCD"]))
        self.assertEqual(len(json.loads(self.path.read_text())["workers"]), 3)

    def set_limit(self, count):
        (self.home / "config.toml").write_text(f"[agents]\nmax_concurrent_threads_per_session={count}\n")

    def test_project_cap_only_lowers_user_limit(self):
        nested = self.home / "src"
        nested.mkdir()
        project = self.home / ".devflow.toml"
        project.write_text("[dispatch]\nslots=1")
        self.spawn("one", [job("A"), job("B")])
        self.assertEqual(self.pre([], cwd=str(nested))["permissionDecision"], "deny")
        self.assertIn("job B,", self.hook("SubagentStop", agent_id="one")["reason"])
        project.write_text("[dispatch]\nslots=10")
        self.set_limit(1)
        self.assertEqual(self.pre([job("C")])["permissionDecision"], "deny")
        for invalid in ("0", "true", "-1", '"2"'):
            project.write_text("[dispatch]\nslots=" + invalid)
            self.assertEqual(self.pre([job("D")], session_id="fresh")["permissionDecision"], "deny")

    def test_large_batch_and_hard_limit(self):
        self.set_limit(5)
        for n in range(5):
            self.spawn(f"agent{n}", [job(c) for c in "ABCDEFG"] if n == 0 else [])
        for tool in ("spawn_agent", "followup_task", "send_input"):
            self.assertEqual(self.pre([], tool, "agent0")["permissionDecision"], "deny")
        self.assertIn("job F,", self.hook("SubagentStop", agent_id="agent4")["reason"])
        self.assertIn("job G,", self.hook("SubagentStop", agent_id="agent2")["reason"])
        state = json.loads(self.path.read_text())
        self.assertEqual(sum("worker" in j for j in state["jobs"].values()), 5)

    def test_raise_limit_and_cross_review_above_three(self):
        self.set_limit(1)
        self.spawn("one", [job(c) for c in "ABCD"])
        self.set_limit(4)
        for name in ("two", "three", "four"):
            self.spawn(name, [])
        for name in ("one", "two", "three", "four"):
            self.assertEqual(self.hook("SubagentStop", agent_id=name), {})
        self.assertEqual(self.pre([job("D", "review")], "followup_task", "four")["permissionDecision"], "deny")
        reply = self.pre([job("D", "review")], "followup_task", "one")
        self.assertIn("job D, Read-only", reply["updatedInput"]["message"])

    def test_lower_limit_drains_before_refill(self):
        self.spawn("one", [job(c) for c in "ABCDE"])
        self.spawn("two", [])
        self.spawn("three", [])
        self.set_limit(1)
        self.assertEqual(self.hook("SubagentStop", agent_id="one"), {})
        self.assertEqual(self.pre([], "followup_task", "one")["permissionDecision"], "deny")
        self.assertEqual(self.hook("SubagentStop", agent_id="two"), {})
        self.assertIn("job D,", self.hook("SubagentStop", agent_id="three")["reason"])
        self.assertEqual(self.pre([], "followup_task", "two")["permissionDecision"], "deny")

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
