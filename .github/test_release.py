"""Exercise release selection with real local Git tags and simulated GitHub assets."""
from contextlib import chdir
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from release import plan, release_blocked, weekly
from version import git


class Releases(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.org")
        git("config", "commit.gpgsign", "false")
        git("config", "tag.gpgsign", "false")
        self.commit("base")
        git("tag", "v1.2.0")
        self.sha = self.commit("feat: change")
        self.assets = ["codex-rolling-slots-1.3.0-linux-x86_64.tar.gz", "benchmark.json"]
        for asset in self.assets:
            Path(asset).write_text(asset)
        Path("SHA256SUMS").write_bytes(subprocess.check_output(["sha256sum", *self.assets]))
        self.assets.append("SHA256SUMS")
        self.files = {name: Path(name).read_bytes() for name in self.assets}
        self.info = dict(isDraft=False, isPrerelease=True, targetCommitish=self.sha)
        self.gh = self.enterContext(patch("release.gh", side_effect=self.github))

    def commit(self, title):
        git("commit", "-qm", title, "--allow-empty")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        return git("rev-parse", "HEAD")

    def github(self, action, tag, *args):
        if action == "view":
            return json.dumps(self.info)
        if action == "download":
            for name in args[1::2]:
                Path(name).write_bytes(self.files[name])

    def test_promote_original_assets_once_after_main_moves(self):
        nightly = plan(None, "1.3.0")
        tag = nightly["tag"]
        git("tag", tag, nightly["sha"])
        self.assertIsNone(plan(None, "1.3.0"))
        self.gh.assert_not_called()
        self.commit("fix: later")
        for name in self.files:
            Path(name).unlink()
        stable = plan(tag, None)
        self.assertEqual(stable, dict(tag="v1.3.0", sha=self.sha, assets=",".join(self.assets)))
        git("tag", stable["tag"], stable["sha"])
        self.assertEqual(self.files, {name: Path(name).read_bytes() for name in self.assets})
        with self.assertRaisesRegex(ValueError, "Tag exists"):
            plan(tag, None)

    def test_blockers_include_open_issues_and_prs_and_fail_closed(self):
        with patch("release.subprocess.check_output", side_effect=[
                b'[{"number": 1}]', b"[]", b"{}", subprocess.CalledProcessError(1, "gh")]) as api:
            self.assertTrue(release_blocked())
            self.assertIn("state=open&labels=release-blocker", api.call_args.args[0][2])
            self.assertFalse(release_blocked())
            with self.assertRaises(ValueError):
                release_blocked()
            with self.assertRaises(subprocess.CalledProcessError):
                release_blocked()

    def test_weekly_promotes_only_the_tested_nightly_once(self):
        tag = plan(None, "1.3.0")["tag"]
        git("tag", tag, self.sha)
        for asset in self.files:
            Path(asset).unlink()
        with patch("release.release_blocked", side_effect=[True, False]):
            self.assertIsNone(weekly("1.3.0"))
            self.gh.assert_not_called()
            stable = weekly("1.3.0")
        self.assertEqual(stable, dict(tag="v1.3.0", sha=self.sha, assets=",".join(self.assets)))
        git("tag", stable["tag"])
        self.assertIsNone(weekly("1.3.0"))

    def test_weekly_never_falls_back_to_an_older_nightly(self):
        git("tag", plan(None, "1.3.0")["tag"])
        self.commit("fix: new head")
        with self.assertRaisesRegex(ValueError, "tested commit"):
            weekly("1.3.0")
        self.gh.assert_not_called()

    def test_reject_invalid_stale_and_corrupt_candidates(self):
        with self.assertRaises(ValueError):
            plan("--latest", None)
        with self.assertRaises(ValueError):
            plan(None, "2.0.0")
        self.gh.assert_not_called()
        tag = plan(None, "1.3.0")["tag"]
        git("tag", tag, self.sha)
        self.info["isDraft"] = True
        with self.assertRaisesRegex(ValueError, "published Nightly"):
            plan(tag, None)
        self.info["isDraft"] = False
        self.files["benchmark.json"] = b"changed"
        with self.assertRaisesRegex(ValueError, "checksums"):
            plan(tag, None)
        self.commit("feat: newer")
        git("tag", "v1.4.0")
        with self.assertRaisesRegex(ValueError, "predates"):
            plan(tag, None)
        self.assertEqual(git("tag", "--list", "v1.3.0"), "")
