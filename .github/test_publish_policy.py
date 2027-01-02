"""Run the publication decision against a disposable Git config and origin."""
from contextlib import chdir
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

from version import git

policy = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                            "plugins/pr-pilot/skills/pr-publish/scripts/policy.py"))["policy"]
KEY = "devflow.github.com/org/project.publish"
CONFIG = """[branches]
production = "main"
[publish]
auto_push = true
auto_create_pr = true
require_confirmation = false
"""


class PublishPolicy(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(root))
        self.enterContext(patch.dict(os.environ, HOME=root, GIT_CONFIG_GLOBAL=f"{root}/global"))
        git("init", "-q", "-b", "topic")
        git("remote", "add", "origin", "git@github.com:Org/Project.git")
        self.project = Path(".devflow.toml")
        self.project.write_text(CONFIG)

    def check(self, push="confirm", create="confirm"):
        self.assertEqual(policy("org/project", "main"),
                         dict(repository="org/project", head="topic", base="main", push=push, create_pr=create))

    def test_user_grants_are_independent_and_revocable(self):
        git("config", "--local", KEY, "both")
        self.check()
        git("config", "--global", KEY, "push")
        self.check("auto")
        git("config", "--global", KEY, "create")
        self.check(create="auto")
        git("config", "--global", KEY, "both")
        self.check("auto", "auto")
        git("config", "--global", "--unset-all", KEY)
        self.check()

    def test_project_can_only_restrict(self):
        git("config", "--global", KEY, "both")
        self.project.write_text(CONFIG.replace("auto_push = true", "auto_push = false"))
        self.check(create="auto")
        self.project.write_text(CONFIG.replace("false", "true"))
        self.check()
        self.project.write_text("")
        self.check()
        self.project.write_text('[publish]\nauto_push = "true"')
        with self.assertRaisesRegex(ValueError, "publish.auto_push"):
            policy("org/project", "main")

    def test_destination_and_branch(self):
        git("config", "--global", KEY, "both")
        with self.assertRaises(ValueError):
            policy("org/project", "dev")
        git("remote", "set-url", "--push", "origin", "https://github.com/other/project")
        self.check()
        git("remote", "set-url", "--add", "--push", "origin", "https://github.com/org/project")
        self.check()
        git("symbolic-ref", "HEAD", "refs/heads/main")
        with self.assertRaisesRegex(ValueError, "topic"):
            policy("org/project", "main")
