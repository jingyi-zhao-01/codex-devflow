"""Exercise the documentation checker against local commits and simulated PR events."""
from contextlib import chdir
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from version import git

CHECK = Path(__file__).resolve().parents[1] / "plugins/pr-pilot/skills/docs-sync/scripts/check.py"


class DocsSync(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.org")
        git("config", "commit.gpgsign", "false")
        Path("README").write_text("Original")
        Path("cli").write_text("v1")
        self.policy = Path(".devflow.toml")
        self.policy.write_text('[documentation]\nenabled=true\npaths=["cli"]\nrequire_check=true\n')
        self.base = self.commit()

    def commit(self):
        git("add", "-A")
        git("commit", "-qm", "fixture")
        return git("rev-parse", "HEAD")

    def check(self, status, *args):
        run = subprocess.run([sys.executable, "-I", CHECK, *(args or ("--base", self.base))],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, int(status == "missing"), run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], status)
        return result

    def test_local(self):
        git("mv", "README", "AGENTS.md")
        self.commit()
        self.check("unaffected")
        Path("cli").rename("renamed")
        self.commit()
        self.assertEqual(self.check("missing")["paths"], ["cli"])
        Path("draft").write_text("Docs-Impact: none -   \nOther text")
        self.check("missing", "--base", self.base, "--body-file", "draft")
        Path("draft").write_text("Docs-Impact: none - internal only")
        self.check("explained", "--base", self.base, "--body-file", "draft")
        Path("GUIDE.md").write_text("Use the new CLI")
        self.commit()
        self.assertEqual(self.check("updated")["updated"], ["GUIDE.md"])
        self.assertEqual(Path("AGENTS.md").read_text(), "Original")

    def test_event_uses_pr_head_and_merge_base(self):
        git("switch", "-qc", "feature")
        Path("cli").write_text("v2")
        head = self.commit()
        git("switch", "-q", "main")
        Path("README").write_text("Unrelated change on main")
        base = self.commit()
        self.policy.write_text(self.policy.read_text() + 'trigger="ci_only"\n')
        self.check("disabled")
        pr = dict(base=dict(sha=base), head=dict(sha=head), body=None)
        for body, status in [(None, "missing"), ("Docs-Impact: none - tests only", "explained")]:
            Path("event").write_text(json.dumps({"pull_request": dict(pr, body=body)}))
            self.check(status, "--event", "event")

    def test_policy(self):
        Path("other").write_text("Change outside the CLI")
        Path("README.md").write_text("New")
        self.commit()
        self.policy.write_text("")
        self.check("disabled")
        self.policy.write_text('[documentation]\nenabled=true\nmode="always"\nreadme="off"\n')
        self.check("advisory")
        self.policy.write_text('[documentation]\nagents="auto"\n')
        run = subprocess.run([sys.executable, "-I", CHECK, "--base", self.base], capture_output=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"documentation.agents", run.stderr)
