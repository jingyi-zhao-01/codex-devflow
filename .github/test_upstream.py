"""Run two release cycles against local Git repositories and a simulated GitHub API."""
from contextlib import chdir
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from upstream import MARKER, PREFIX, update
from version import git


class Updates(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.org")
        git("config", "commit.gpgsign", "false")
        git("config", "tag.gpgsign", "false")
        self.commit("base")
        self.base = git("rev-parse", "HEAD")
        git("clone", "-q", "--bare", ".", "origin.git")
        git("remote", "add", "origin", str(Path("origin.git").resolve()))
        git("config", f"url.{Path.cwd()}.insteadOf", "https://github.com/dev/flow.git")
        git("switch", "-qc", "upstream")
        self.sha = self.commit("first")
        git("tag", "v1.0.0")
        git("switch", "-q", "main")
        self.policy = dict(enabled=True, channel="stable", repository="dev/flow")
        self.info = dict(fork=True, id=1, parent=dict(full_name="dev/flow"), source=dict(full_name="dev/flow"))
        self.items = [dict(tag_name="v1.0.0", draft=False, prerelease=False,
                           published_at="2026-12-01", target_commitish=self.sha)]
        self.open, self.closed, self.posts = [], [], []
        self.api = self.enterContext(patch("upstream.api", side_effect=self.github))

    def commit(self, value, path="app"):
        Path(path).write_text(value)
        git("add", path)
        git("commit", "-qm", value)
        return git("rev-parse", "HEAD")

    def github(self, path, *args):
        if path == "repos/me/flow":
            return self.info
        if path.startswith(("repos/dev/flow/releases?", "repos/jingyi-zhao-01/codex-devflow/releases?")):
            return [[r] for r in self.items]
        if path.startswith("repos/me/flow/pulls?state=open"):
            return [self.open]
        if path.startswith("repos/me/flow/pulls?state=closed"):
            return self.closed
        self.assertEqual(path, "repos/me/flow/pulls")
        self.posts.append(args)
        return dict(html_url="https://github.com/me/flow/pull/1")

    def test_opt_in_and_target(self):
        update("me/flow", {})
        update("me/flow", {"enabled": False})
        self.api.assert_not_called()
        for change in (dict(enabled=1), dict(channel="main"), dict(strategy="push"), dict(repository="other/repo")):
            with self.assertRaises(ValueError):
                update("me/flow", self.policy | change)
        self.info["fork"] = False
        with self.assertRaises(ValueError):
            update("me/flow", self.policy)
        self.assertFalse(self.posts)

    def test_private_copy_keeps_personal_rules_and_only_writes_locally(self):
        self.info = dict(id=1, fork=False, private=True)
        with self.assertRaisesRegex(ValueError, "original"):
            update("me/flow", self.policy)
        repo = "jingyi-zhao-01/codex-devflow"
        git("config", "--add", f"url.{Path.cwd()}.insteadOf", f"https://github.com/{repo}.git")
        rule = "extensions/rules/work.md"
        Path(rule).parent.mkdir(parents=True)
        self.commit("local", rule)
        update("me/flow", self.policy | dict(repository=repo))
        tip = "origin/" + PREFIX + self.sha
        self.assertEqual(git("show", tip + ":" + rule), "local")
        self.assertEqual(git("show", tip + ":app"), "first")
        self.assertEqual(len(self.posts), 1)
        self.assertNotIn("local", str(self.posts))

    def test_reserved_extensions_fail_closed(self):
        git("switch", "-q", "upstream")
        Path("extensions").mkdir()
        sha = self.commit("incoming", "extensions/hook")
        git("tag", "v1.1.0")
        git("switch", "-q", "main")
        self.items[0].update(tag_name="v1.1.0", target_commitish=sha)
        with self.assertRaisesRegex(ValueError, "extensions"):
            update("me/flow", self.policy)
        self.assertFalse(self.posts)

    def test_nightly_after_squash_preserves_customizations(self):
        git("switch", "-q", "upstream")
        second = self.commit("second")
        tag = f"v1.1.0-nightly.20261202.g{second[:12]}"
        git("tag", tag)
        self.items.append(dict(tag_name=tag, published_at="2026-12-02", draft=False,
                               prerelease=True, target_commitish=second))
        git("switch", "-q", "main")
        self.commit("custom", "plugin")
        update("me/flow", self.policy)
        branch = PREFIX + self.sha
        self.assertIn("head=" + branch, self.posts[0])
        self.assertIn("base=main", self.posts[0])
        self.assertEqual(git("show", "origin/" + branch + ":" + MARKER), self.sha)
        self.assertEqual(git("status", "--porcelain", "-uno"), "")
        # Retry after the first push if the GitHub API lost the creation request.
        update("me/flow", self.policy)
        self.assertEqual(self.posts[0], self.posts[1])
        git("merge", "--squash", "origin/" + branch)
        git("commit", "-qm", "squashed")
        update("me/flow", self.policy)
        self.assertEqual(len(self.posts), 2)
        update("me/flow", self.policy | dict(channel="nightly"))
        tip = "origin/" + PREFIX + second
        self.assertEqual(git("show", tip + ":app"), "second")
        self.assertEqual(git("show", tip + ":plugin"), "custom")
        self.assertEqual(git("show", tip + ":" + MARKER), second)
        self.assertEqual(git("ls-remote", "origin", "refs/heads/main").split()[0], self.base)

    def test_skip_pending_declined_draft_and_older_releases(self):
        self.open = [dict(head=dict(ref=PREFIX + "old", repo=dict(id=1)))]
        update("me/flow", self.policy)
        self.open, self.closed = [], [{}]
        update("me/flow", self.policy)
        self.closed = []
        self.items[0]["draft"] = True
        update("me/flow", self.policy)
        git("tag", "v0.4.0", self.base)
        self.items.append(self.items[0] | dict(tag_name="v0.4.0", target_commitish="main", draft=False))
        update("me/flow", self.policy)
        self.assertFalse(self.posts)

    def test_mismatch_or_conflict_never_pushes(self):
        self.items[0]["target_commitish"] = self.base
        with self.assertRaisesRegex(ValueError, "tag"):
            update("me/flow", self.policy)
        self.items[0]["target_commitish"] = self.sha
        self.commit("conflict")
        with self.assertRaisesRegex(ValueError, "cleanly"):
            update("me/flow", self.policy)
        self.assertFalse(self.posts)
        self.assertEqual(git("ls-remote", "origin", "refs/heads/" + PREFIX + "*"), "")
