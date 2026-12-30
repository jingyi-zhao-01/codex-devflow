"""Exercise the native hook against existing Python queues and locks."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/rolling-slots"
GATE = PLUGIN / "skills/rolling-slots/scripts/gate"
BIN = Path(os.environ.get("ROLLING_TEST_BIN", ROOT / "native/target/release/rolling-hook")).resolve()


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(self.home), PLUGIN_DATA=str(self.home),
                                     PLUGIN_ROOT=str(PLUGIN)))
        self.path = self.home / "rolling-slots/session.json"
        self.path.parent.mkdir(mode=0o700)

    def invoke(self, command, **event):
        payload = dict(session_id="session", cwd=str(self.home), **event)
        result = subprocess.check_output(command, input=json.dumps(payload), text=True)
        return json.loads(result or "null")

    def test_cross_engine_lock(self):
        def claim(i):
            job = dict(id=str(i), stage="task", prompt="test")
            return self.invoke([BIN] if i % 2 else [GATE], hook_event_name="PreToolUse",
                               tool_name="spawn_agent", tool_use_id=str(i),
                               tool_input=dict(message=json.dumps([job])))["hookSpecificOutput"]
        with ThreadPoolExecutor(8) as pool:
            claims = list(pool.map(claim, range(8)))
        self.assertEqual(sum(x["permissionDecision"] == "allow" for x in claims), 1)
        self.assertEqual(len(json.loads(self.path.read_text())["jobs"]), 1)

    def test_old_and_new_refills_match(self):
        reference = runpy.run_path(str(GATE))["main"]
        rng = random.Random(7)
        for i in range(120):
            (self.home / ".devflow.toml").write_text(f"[dispatch]\nfresh_reviewer={'true' if i % 2 else 'false'}")
            names = list("abcdefgh"[:rng.randint(1, 8)])
            limit = rng.randint(1, 10)
            (self.home / "config.toml").write_text(f"[agents]\nmax_concurrent_threads_per_session={limit}\n")
            workers = {w: dict(agent=w) for w in names}
            jobs = {w: dict(id=w, stage="task", author=w, worker=w, prompt="busy") for w in names
                    if w == "a" or rng.randrange(2)}
            for j in range(rng.randrange(30)):
                stage = rng.choice(["task", "review", "fix"])
                jobs[str(j)] = job = dict(id=str(j), stage=stage, prompt="check")
                if stage != "task":
                    job["author"] = rng.choice(names)
            before = json.dumps(dict(workers=workers, jobs=jobs))
            self.path.write_text(before)
            event = dict(hook_event_name="SubagentStop", agent_id="a")
            result = reference(dict(session_id="session", cwd=str(self.home), **event))
            after = json.loads(self.path.read_text())
            self.path.write_text(before)
            self.assertEqual(self.invoke([BIN], **event), result, i)
            self.assertEqual(json.loads(self.path.read_text()), after, i)
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
