"""Exercise the full installer with isolated project and Codex state."""
from contextlib import chdir
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

MAIN = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/install.py"))["main"]
LIST = ["codex", "plugin", "list", "--json"]
ADD = ["codex", "plugin", "add", "superpowers@openai-curated-remote"]


class SuperpowersTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(root)))
        self.enterContext(patch.dict(MAIN.__globals__, preflight=lambda names: [],
                                     native_plan=lambda name: None, inspect=lambda names: True))
        self.run_cli = self.enterContext(patch("subprocess.run"))
        self.run_cli.return_value.stdout = '{"installed":[]}'
        self.config = root / ".devflow.toml"
        self.config.write_text("[dependencies.plugins]\nsuperpowers = true\n")

    def install(self, *args):
        self.run_cli.reset_mock()
        with patch.object(sys, "argv", ["install", *args]):
            self.assertEqual(MAIN(), 0)
        return [call.args[0] for call in self.run_cli.call_args_list]

    def test_full_install_only(self):
        self.assertEqual(self.install()[-2:], [LIST, ADD])
        for flag in ("--doctor", "--check"):
            self.assertEqual(self.install(flag), [LIST])
        self.assertNotIn(LIST, self.install("product-engineer"))
        for config in ("", "[dependencies.plugins]\nsuperpowers=false"):
            self.config.write_text(config)
            self.assertNotIn(LIST, self.install())
        self.config.write_text('[dependencies.plugins]\nsuperpowers="true"')
        with self.assertRaisesRegex(SystemExit, "true or false"):
            self.install()
        self.run_cli.assert_not_called()

    def test_existing_install_keeps_settings(self):
        for enabled in (True, False):
            self.run_cli.return_value.stdout = json.dumps(
                {"installed": [{"name": "superpowers", "enabled": enabled}]})
            self.assertNotIn(ADD, self.install())
        cache = Path("plugins/cache/openai-curated-remote/superpowers")
        manifest = cache / "7.1.0/.codex-plugin/plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{}")
        (cache / ".codex-remote-plugin-install.json").write_text("{}")
        self.assertEqual(self.install("--doctor"), [])
        self.assertNotIn(ADD, self.install())

    def test_unknown_state_and_install_failure_are_optional(self):
        for bad in ("{}", '{"installed":null}', '{"installed":[{}]}', "bad json"):
            self.run_cli.return_value.stdout = bad
            self.assertNotIn(ADD, self.install())

        def offline(command, **kwargs):
            if command == LIST:
                raise subprocess.TimeoutExpired(command, 15)

        self.run_cli.side_effect = offline
        self.assertNotIn(ADD, self.install())

        def unavailable(command, **kwargs):
            if command == ADD:
                raise subprocess.CalledProcessError(1, command)
            return subprocess.CompletedProcess(command, 0, '{"installed":[]}')

        self.run_cli.side_effect = unavailable
        self.assertIn(ADD, self.install())
