"""Exercise the allocator shared by native Codex hooks."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class SlotTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.home / "config.toml"
        self.config.write_text("[agents]\nenabled=true\nmax_concurrent_threads_per_session=3\n")

    def test_read_user_limit(self):
        self.config.write_text("[agents]\nenabled=true\nmax_concurrent_threads_per_session=1\n")
        self.plan(workers=["a","b"], invalid=True)
        self.assertEqual(self.plan(dict(id="X", stage="task"), workers=["a"]), {"a": "X"})

    def test_legacy_limit_and_invalid_configuration(self):
        self.config.write_text("[agents]\nmax_threads=4\n")
        self.assertEqual(len(self.plan(*(dict(id=c, stage="task") for c in "ABCDE"),
                                       workers=list("abcd"))), 4)
        for value in ("0", "-1", "true", '"5"', "2.5"):
            self.config.write_text(f"[agents]\nmax_concurrent_threads_per_session={value}\n")
            self.plan(workers=["a"], invalid=True)
        self.config.write_text("[agents]\nenabled=false\n")
        self.plan(workers=["a"], invalid=True)

    def plan(self, *tasks, workers=("a", "b", "c"), invalid=False):
        result = subprocess.run(
            [Path(__file__).with_name("slots")], text=True, capture_output=True, cwd=self.home,
            env=dict(os.environ, CODEX_HOME=str(self.home)),
            input=json.dumps({"workers": workers, "tasks": tasks}),
        )
        if invalid:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_refill_on_one_completion_and_release_during_ci(self):
        queue = [dict(id=n, stage="task") for n in "ABCDE"]
        self.assertEqual(self.plan(*queue), {"a": "A", "b": "B", "c": "C"})
        for task, worker in zip(queue, "abc"):
            task["worker"] = worker
        self.assertEqual(self.plan(*queue), {})
        queue[1] = dict(id="B", stage="review", author="b")
        self.assertEqual(self.plan(*queue), {"b": "D"})
        queue[3]["worker"] = "b"
        queue[0] = dict(id="A", stage="ci")
        self.assertEqual(self.plan(*queue), {"a": "B"})
        queue[1] = dict(id="B", stage="pr")
        self.assertEqual(self.plan(*queue), {"a": "E"})

    def test_match_reviews_without_stranding_a_worker(self):
        self.assertEqual(self.plan(
            dict(id="X", stage="review", author="c"),
            dict(id="Y", stage="review", author="b"),
            dict(id="Z", stage="task", worker="c"),
        ), {"a": "Y", "b": "X"})

    def test_three_reviews_rotate_before_fresh_work(self):
        reviews = [dict(id=n, stage="review", author=n) for n in "abc"]
        jobs = self.plan(dict(id="new", stage="task"), *reviews)
        self.assertCountEqual(jobs, "abc")
        self.assertCountEqual(jobs.values(), "abc")
        self.assertTrue(all(w != task for w, task in jobs.items()))

    def test_waiting_parent_and_blocked_work_use_no_slots(self):
        waiting = [dict(id=s, stage=s) for s in ("blocked", "ci", "pr", "done")]
        self.assertEqual(self.plan(*waiting), {})
        self.assertEqual(self.plan(*waiting, dict(id="next", stage="task")), {"a": "next"})
        self.assertEqual(self.plan(dict(id="X", stage="review", author="a"), workers=["a"]), {})

    def test_fix_and_review_before_new_work(self):
        jobs = self.plan(
            dict(id="new", stage="task"),
            dict(id="blocked", stage="blocked"),
            dict(id="R", stage="review", author="a"),
            dict(id="F", stage="fix", author="a"),
            dict(id="old", stage="done"), workers=("a", "b"),
        )
        self.assertEqual(jobs, {"a": "F", "b": "R"})

    def test_reject_unsafe_snapshots(self):
        self.plan(workers=list("abcd"), invalid=True)
        self.plan(workers=["root"], invalid=True)
        self.plan(workers=["a", "a"], invalid=True)
        for tasks in [
            [dict(id="X", stage="task")] * 2,
            [dict(id=n, stage="task", worker="a") for n in "AB"],
            [dict(id="X", stage="review", worker="a", author="a")],
            [dict(id="X", stage="review")],
            [dict(id="X", stage="review", author="a ")],
            [dict(id="X", stage="review", author="/root/a")],
            [dict(id="X", stage="fix", worker="b", author="a")],
            [dict(id="X", stage="task", author="b", worker="a")],
            [dict(id="X", stage="ci", worker="a")],
            [dict(id="X", stage="unknown")],
        ]:
            with self.subTest(tasks=tasks):
                self.plan(*tasks, invalid=True)
