"""Exercise the opt-in marketplace without a live account or any user plugins."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PERSONAL = runpy.run_path(str(ROOT / "scripts/personal.py"))
INSTALL = runpy.run_path(str(ROOT / "scripts/install.py"))


class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.home / "extensions"
        self.source.mkdir()

    def build(self):
        plugin = Path(self.enterContext(tempfile.TemporaryDirectory()))
        return plugin, PERSONAL["build"](self.source, plugin)

    def test_rules_only_and_trust_check(self):
        self.assertNotIn("personal", INSTALL["PLUGINS"])
        rules = self.source / "rules"
        rules.mkdir()
        (rules / "20-b.md").write_text("second")
        (rules / "10-a.md").write_text("first")
        plugin, version = self.build()
        config = json.loads((plugin / "hooks/hooks.json").read_text())
        cmd = config["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        data = json.loads(subprocess.check_output(["sh", "-c", cmd], env=dict(os.environ, PLUGIN_ROOT=str(plugin))))
        self.assertEqual(data["hookSpecificOutput"]["additionalContext"], "first\n\nsecond")
        hook = dict(eventName="sessionStart", pluginId="personal@devflow-personal", enabled=True,
                    sourcePath=str(plugin / "hooks/hooks.json"), trustStatus="untrusted")
        with patch("subprocess.Popen") as process, patch("signal.signal"):
            server = process.return_value.__enter__.return_value
            server.stdout = iter([json.dumps(dict(id=1, result={})),
                                  json.dumps(dict(id=2, result=dict(data=[dict(skills=[])]))),
                                  json.dumps(dict(id=3, result=dict(data=[dict(hooks=[hook])])))])
            self.assertFalse(INSTALL["inspect"](["personal"], personal=plugin))
        (rules / "10-a.md").write_text("changed")
        self.assertNotEqual(version, self.build()[1])

    def test_private_marketplace_and_native_hooks(self):
        for folder in ("skills/local", "hooks", "rules"):
            (self.source / folder).mkdir(parents=True)
        (self.source / "skills/local/SKILL.md").write_text("---\nname: local\ndescription: A test.\n---\nTest")
        (self.source / "rules/work.md").write_text("work")
        hook = {"hooks": [{"type": "command", "command": "echo custom"}]}
        (self.source / "hooks/hooks.json").write_text(json.dumps({"hooks": {"SessionStart": [hook]}}))
        (self.source / ".env").write_text("excluded")
        plugin, version = self.build()
        market = self.home / "market"
        for _ in range(2):
            PERSONAL["publish_local"](plugin, market, version)
        listing = json.loads((market / ".agents/plugins/marketplace.json").read_text())
        root = market / listing["plugins"][0]["source"]["path"]
        self.assertTrue((root / "skills/local/SKILL.md").is_file())
        self.assertFalse((root / ".env").exists())
        groups = json.loads((root / "hooks/hooks.json").read_text())["hooks"]["SessionStart"]
        self.assertEqual(groups[0], hook)
        self.assertEqual(len(groups), 2)

    def test_reject_empty_symlink_and_bad_hook_groups(self):
        with self.assertRaises(ValueError):
            self.build()
        (self.source / "rules").mkdir()
        (self.source / "rules/link.md").symlink_to(self.home / "outside")
        with self.assertRaisesRegex(ValueError, "Symlinks"):
            self.build()
        (self.source / "rules/link.md").unlink()
        (self.source / "hooks").mkdir()
        (self.source / "hooks/hooks.json").write_text('{"hooks":{"SessionStart":[{}]}}')
        with self.assertRaisesRegex(ValueError, "groups"):
            self.build()
