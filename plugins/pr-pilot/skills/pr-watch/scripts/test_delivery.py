"""Exercise a strict project with local state and simulated GitHub responses."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PUBLISH = HERE.parents[1] / "pr-publish/scripts/publisher.py"
SESSION = "00000000-0000-4000-8000-000000000001"
OTHER = SESSION[:-1] + "2"
URL = "https://github.com/o/r/pull/42"
SHA = "a" * 40
STRICT = """
[branches]
production = "stable"
development = "integration"
[delivery]
workflow = "verify.yml"
video_artifact = "demo-{sha}-{attempt}"
jobs = { browser = ["self-hosted", "lab"] }
"""


class Delivery(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(self.home))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), DEVFLOW_PUBLISHER="local",
                                    GH_REPO="o/r", CODEX_THREAD_ID=SESSION))
        self.project = self.home / ".devflow.toml"
        self.project.write_text(STRICT)
        self.api = runpy.run_path(str(PUBLISH))
        self.ready, self.pace = self.api["ready"], self.api["pace"]
        self.publish = self.api["publish"]
        self.request = dict(id="task1", head="topic", base="integration", sha=SHA, repo="o/r", owner="pr-pilot")
        self.receipt = dict(self.request, url=URL)
        self.pr = dict(state="OPEN", headRefName="topic", baseRefName="integration", headRefOid=SHA,
                       isDraft=False, isCrossRepository=False, mergeable="MERGEABLE", mergeStateStatus="CLEAN",
                       reviewDecision=None, labels=dict(pageInfo=dict(hasNextPage=False), nodes=[]),
                       reviewThreads=dict(pageInfo=dict(hasNextPage=False), nodes=[]),
                       commits=dict(nodes=[dict(commit=dict(oid=SHA, statusCheckRollup=dict(state="SUCCESS")))]))
        self.run = dict(id=123, run_attempt=2, run_number=15, head_sha=SHA, head_branch="topic",
                        run_started_at="2026-01-01T12:00:00Z", status="completed", conclusion="success",
                        pull_requests=[dict(number=42, base=dict(ref="integration"), head=dict(sha=SHA))])
        self.job = dict(name="browser", run_id=123, run_attempt=2, head_sha=SHA, conclusion="success",
                        labels=["linux", "lab", "self-hosted"])
        self.video = dict(name=f"demo-{SHA}-2", workflow_run=dict(id=123, head_sha=SHA), expired=False,
                          size_in_bytes=123, created_at="2026-01-01T12:02:00Z")
        self.enterContext(patch("subprocess.check_output", side_effect=self.github))
        self.spawn = self.enterContext(patch("subprocess.Popen"))
        self.enterContext(patch("shutil.which", return_value="gh"))

    def github(self, args, **kwargs):
        self.assertEqual(args[:4], ["gh", "api", "--hostname", "github.com"])
        if args[4] == "graphql":
            return json.dumps(dict(data=dict(repository=dict(pullRequest=self.pr))))
        key, row = {
            f"workflows/verify.yml/runs?event=pull_request&head_sha={SHA}&per_page=100": ("workflow_runs", self.run),
            "runs/123/attempts/2/jobs?per_page=100": ("jobs", self.job),
            "runs/123/artifacts?per_page=100": ("artifacts", self.video),
        }[args[4].removeprefix("repos/o/r/actions/")]
        return json.dumps({key: [row], "total_count": 1})

    def merge(self, session=SESSION, sha=SHA, **event):
        self.api["watch"]["throttle"](dict(session_id=session, **event), "Bash",
                                     dict(command=f"gh pr merge {URL} --squash --match-head-commit {sha}"))

    def test_strict_evidence_and_one_use_preflight(self):
        verify = self.ready["verify"]
        with self.assertRaisesRegex(ValueError, "ready.py"):
            self.merge()
        for item, changes in [(self.run, dict(head_sha="old", pull_requests=[], conclusion="failure")),
                              (self.job, dict(name="other", labels=["lab"], run_attempt=1, conclusion="skipped")),
                              (self.video, dict(name="old", size_in_bytes=0, expired=True, workflow_run=dict(id=123, head_sha="old"),
                                                created_at="2025-12-12T10:00:00Z"))]:
            for field, bad in changes.items():
                with self.subTest(field=field), patch.dict(item, {field: bad}):
                    self.assertTrue(verify(URL, "integration", SHA))
        self.assertIsNone(verify(URL, "integration", SHA))
        with patch.dict(self.video, expired=True):
            self.assertTrue(verify(URL, "integration", SHA))
        with self.assertRaises(ValueError):
            self.merge()
        self.assertIsNone(verify(URL, "integration", SHA))
        for args in [dict(session=OTHER), dict(sha="b"*40)]:
            with self.assertRaises(ValueError):
                self.merge(**args)
        self.merge(review_only=True)
        self.api["watch"]["throttle"](dict(session_id=SESSION), "mcp__codex_apps__github_merge_pull_request",
                                     dict(repository_full_name="o/r", pr_number=42, expected_head_sha=SHA))
        with self.assertRaises(ValueError):
            self.merge()

    def test_invalid_delivery_and_defaults(self):
        for setting in ["workflow='x.yml'", "jobs={x=[]}", "workflow='x.yml'\njobs={x='bad'}",
                        "workflow='../x.yml'\nvideo_artifact='v'", "workflow='x.yml'\nvideo_artifact=''"]:
            self.project.write_text("[delivery]\n" + setting)
            with self.assertRaises(ValueError):
                self.pace["settings"]()
        self.project.unlink()
        self.assertIsNone(self.pace["settings"]()["delivery"])
        self.assertIsNone(self.ready["verify"](URL, "integration", SHA))
        self.assertFalse(self.pace["ledger"]("o/r").exists())

    def test_parallel_replay_and_shared_quota(self):
        self.project.write_text(STRICT + "\n[pull_requests]\nmax_per_hour=1")
        for plan in ("batch", "defer"):
            self.assertEqual(self.publish("admit", dict(self.request, plan=plan)), plan)
        self.assertEqual(self.publish("admit", dict(self.request, hold=True)), "hold")
        with self.assertRaises(ValueError):
            self.publish("admit", dict(self.request, base="stable"))
        self.assertEqual(self.publish("admit", self.request), "admitted")
        with self.assertRaisesRegex(ValueError, "Already admitted"):
            self.publish("admit", self.request)
        with self.assertRaisesRegex(ValueError, "throttled"):
            self.pace["admit"](dict(session_id=SESSION, review_only=True), "create", "o/r", self.pace["settings"]())
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.publish("report", self.receipt), range(4)))
        self.assertCountEqual(results, ["tracking", "existing", "existing", "existing"])
        self.assertEqual(self.spawn.call_count, 1)
        self.assertEqual(len(json.loads(self.pace["ledger"]("o/r").read_text())["create"]), 1)
        self.assertIsNone(self.ready["verify"](URL, "integration", SHA))
        self.merge()

    def test_existing_owner_and_holds(self):
        self.publish("admit", self.request)
        self.api["watch"]["listen"](URL, OTHER)
        self.pr["labels"]["nodes"] = [dict(name="do-not-merge")]
        self.assertEqual(self.publish("report", self.receipt), "hold")
        self.pr["labels"]["nodes"] = []
        self.assertEqual(self.publish("report", dict(self.receipt, hold=True)), "hold")
        self.assertEqual(self.publish("report", self.receipt), "existing")
        self.assertEqual(self.pace["owner"](URL), OTHER)
        self.assertEqual(self.spawn.call_count, 1)
        self.assertTrue(self.ready["verify"](URL, "integration", SHA))
        with self.assertRaises(ValueError):
            self.merge()

    def test_publisher_retains_ownership_and_untrusted_receipts_fail(self):
        request = dict(self.request, owner="publisher")
        receipt = dict(request, url=URL)
        with patch.dict(os.environ, DEVFLOW_PUBLISHER=""), self.assertRaises(ValueError):
            self.publish("admit", request)
        with self.assertRaises(ValueError):
            self.publish("report", receipt)
        self.publish("admit", request)
        for changes in [dict(url=URL.replace("o/r", "evil/r")), dict(sha="b"*40), dict(owner="pr-pilot")]:
            with self.assertRaises(ValueError):
                self.publish("report", dict(receipt, **changes))
        for changes in [dict(state="CLOSED"), dict(headRefOid="old"), dict(baseRefName="stable"),
                        dict(isCrossRepository=True), dict(headRefName="other")]:
            with patch.dict(self.pr, changes), self.assertRaises(ValueError):
                self.publish("report", receipt)
        self.assertEqual(self.publish("report", receipt), "publisher")
        with self.assertRaises(ValueError):
            self.api["watch"]["listen"](URL, SESSION)
        self.spawn.assert_not_called()

    def test_owner_applies_without_delivery_or_merge_pacing(self):
        self.project.unlink()
        self.publish("admit", self.request)
        self.assertEqual(self.publish("report", dict(self.receipt, hold=True)), "hold")
        with self.assertRaisesRegex(ValueError, "held"):
            self.merge()
        self.assertEqual(self.publish("report", self.receipt), "tracking")
        with self.assertRaisesRegex(ValueError, "owned"):
            self.merge(OTHER)
        self.assertIsNone(self.ready["verify"](URL, "integration", SHA))
        self.merge()
