from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

from version import next_version


class Versions(unittest.TestCase):
    def test_tag_is_the_release_base_without_a_bump_commit(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            for path in ("native/Cargo.toml", "native/Cargo.lock", "plugins/pr-pilot/.codex-plugin/plugin.json",
                         "plugins/product-engineer/.codex-plugin/plugin.json",
                         "plugins/arch-diagram/.codex-plugin/plugin.json",
                         "plugins/rolling-slots/.codex-plugin/plugin.json"):
                target = Path(tmp, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / path, target)
            def git(*args):
                subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                                "-c", "commit.gpgsign=false", *args], cwd=tmp, check=True)
            def stage():
                return subprocess.check_output([sys.executable, root / ".github/version.py"], cwd=tmp, text=True).strip()
            git("init", "-q")
            git("commit", "-qm", "base", "--allow-empty")
            git("tag", "v9.1.2")
            self.assertEqual(stage(), "9.1.2")
            git("commit", "-qm", "fix: example", "--allow-empty")
            self.assertEqual(stage(), "9.1.3")
            for manifest in Path(tmp, "plugins").glob("*/.codex-plugin/plugin.json"):
                self.assertEqual(json.loads(manifest.read_text())["version"], "9.1.3")

    def test_commit_priority(self):
        for messages, expected in [
            (["docs: example", "chore: deps", "ci: workflow", "plain"], ""),
            (["fix(hook): edge case"], "0.3.10"),
            (["perf: speed up"], "0.3.10"),
            (["revert: regression"], "0.3.10"),
            (["feat: add", "fix: repair"], "0.4.0"),
            (["feat: add", "refactor(api)!: remove"], "1.0.0"),
            (["fix: change\n\nBREAKING CHANGE: old format"], "1.0.0"),
        ]:
            with self.subTest(messages=messages):
                self.assertEqual(next_version("0.3.9", messages), expected)
