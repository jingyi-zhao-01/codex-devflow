"""Test preflight, plugin isolation and merge readiness without GitHub credentials."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
INSTALL = runpy.run_path(str(ROOT / "scripts/install.py"))
CHECK = runpy.run_path(str(ROOT / "plugins/pr-pilot/skills/pr-merge/scripts/ready.py"))["check"]


class PluginTests(unittest.TestCase):
    def test_readme_matches_project_policy(self):
        # Forks can change their own policy without rewriting the upstream example.
        pace = runpy.run_path(str(ROOT / "plugins/pr-pilot/skills/pr-watch/scripts/pace.py"))
        policy = pace["settings"](ROOT)
        repo = os.getenv("GITHUB_REPOSITORY")
        if repo == "jingyi-zhao-01/codex-devflow" or (not repo and not policy["follow_upstream"]):
            config = (ROOT / ".devflow.toml").read_text()
            self.assertIn(textwrap.indent(config, "    "), (ROOT / "README.md").read_text())
            with tempfile.TemporaryDirectory() as empty:
                self.assertEqual(policy["wake"], pace["settings"](empty)["wake"])

    def test_marketplace_isolation(self):
        plugins = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())["plugins"]
        self.assertEqual({p["name"] for p in plugins}, set(INSTALL["PLUGINS"]))
        for item in plugins:
            plugin = ROOT / item["source"]["path"]
            manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
            self.assertEqual(manifest["name"], item["name"])
            skills = {p.parent.name for p in (plugin / "skills").glob("*/SKILL.md")}
            if item["name"] in ("product-engineer", "arch-diagram"):
                self.assertEqual(skills, {item["name"]})
                self.assertNotIn("hooks", manifest)
                self.assertNotIn(item["name"], INSTALL["ENGINES"])
                continue
            events = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]
            if item["name"] == "rolling-slots":
                self.assertEqual(skills, {"rolling-slots"})
                self.assertNotIn("UserPromptSubmit", events)
            else:
                self.assertEqual(skills, {"docs-sync", "issue-watch", "issue-resolve", "pr-publish", "pr-watch", "pr-merge", "ci-fix", "review-fix", "conflict-fix"})
                self.assertEqual(set(events), {"PreToolUse", "PostToolUse", "UserPromptSubmit"})

    def test_arch_diagram_frames_and_arrows(self):
        root = ROOT / "plugins/arch-diagram/skills/arch-diagram"
        validate = runpy.run_path(str(root / "scripts/validate.py"))["validate"]
        example = (root / "SKILL.md").read_text().split("```text\n")[1].split("```")[0]
        validate(example)
        validate("┌─────┐\n│服务e\u0301│\n└──┬──┘\n   ▼")
        for broken in ("┌──┐\n│中 │\n└──┘", "┌──┐\n│  │", "── ▶", "│\n ▼", "a\tb"):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                validate(broken)

    def test_product_engineer_check_without_hooks(self):
        skill = dict(name="product-engineer:product-engineer", enabled=True,
                     pluginId="product-engineer@codex-rolling-slots",
                     path=str(ROOT / "plugins/product-engineer/skills/product-engineer/SKILL.md"))
        with patch("subprocess.Popen") as process, patch("signal.signal"):
            server = process.return_value.__enter__.return_value
            server.stdout = iter([json.dumps(dict(id=1, result={})),
                                  json.dumps(dict(id=2, result=dict(data=[dict(skills=[skill])]))),
                                  json.dumps(dict(id=3, result=dict(data=[dict(hooks=[])])))])
            self.assertTrue(INSTALL["inspect"](["product-engineer"]))

    def test_preflight_is_scoped(self):
        preflight = INSTALL["preflight"]
        with patch.dict("os.environ", CODEX_HOME="/nonexistent"), \
             patch("shutil.which", side_effect=lambda c: None if c == "gh" else c), \
             patch.dict(preflight.__globals__, probe=lambda *cmd, **kw: "queue" not in cmd):
            self.assertFalse(preflight(["rolling-slots"]))
            self.assertFalse(preflight(["product-engineer"]))
            self.assertFalse(preflight(["arch-diagram"]))
            errors = " ".join(preflight(["pr-pilot"]))
            self.assertIn("gh", errors)
            self.assertIn("queue --resume", errors)

    def test_failed_preflight_before_writes(self):
        main = INSTALL["main"]
        with patch.object(sys, "argv", ["install", "all"]), patch("shutil.which", return_value=None), \
             patch.dict("os.environ", CODEX_HOME="/nonexistent"), patch("subprocess.run") as run:
            self.assertEqual(main(), 1)
            run.assert_not_called()

    def test_upgrade_detects_marketplace_move_without_replacing_it(self):
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", CODEX_HOME=home):
            config = Path(home) / "config.toml"
            original = '[marketplaces.codex-rolling-slots]\nsource_type="local"\nsource="/old"'
            config.write_text(original)
            with self.assertRaisesRegex(SystemExit, "marketplace remove"):
                INSTALL["check_marketplace"]()
            self.assertEqual(config.read_text(), original)
            config.write_text(original.replace("/old", str(ROOT)))
            INSTALL["check_marketplace"]()

    def test_doctor_does_not_install_or_build(self):
        main = INSTALL["main"]
        with patch.object(sys, "argv", ["install", "pr-pilot", "--doctor"]), \
             patch("shutil.which", return_value="/bin/tool"), patch("subprocess.run") as run, \
             patch.object(Path, "is_file", return_value=False), patch.object(Path, "exists", return_value=False):
            run.return_value = subprocess.CompletedProcess([], 0, "--resume --resource mergeStateStatus --match-head-commit")
            self.assertEqual(main(), 0)
            for call in run.call_args_list:
                args = list(call.args[0])
                self.assertTrue("--help" in args or "--version" in args or args[:3] == ["gh", "auth", "status"])

    def test_merge_requires_current_clean_reviewed_head(self):
        page = dict(nodes=[], pageInfo=dict(hasNextPage=False))
        commit = dict(oid="a", statusCheckRollup=dict(state="SUCCESS"))
        pr = dict(state="OPEN", isDraft=False, headRefOid="a", baseRefName="main", mergeable="MERGEABLE",
                  mergeStateStatus="CLEAN", reviewDecision="APPROVED", labels=page, reviewThreads=page,
                  commits=dict(nodes=[dict(commit=commit)]))
        self.assertIsNone(CHECK(pr, "main", "a"))
        single = {"production": "main"}
        self.assertIsNone(CHECK(dict(pr, headRefName="topic"), "main", "a", single))
        self.assertIn("--base main", CHECK(dict(pr, baseRefName="dev"), "dev", "a", single))
        old = dict(isResolved=False, isOutdated=True)
        threads = dict(page, nodes=[old])
        self.assertIn("review-fix", CHECK(dict(pr, reviewThreads=threads), "main", "a"))
        threads["nodes"].append(dict(isResolved=False, isOutdated=False))
        self.assertIn("Unresolved", CHECK(dict(pr, reviewThreads=threads), "main", "a"))
        for thread in threads["nodes"]:
            thread["isResolved"] = True
        self.assertIsNone(CHECK(dict(pr, reviewThreads=threads), "main", "a"))
        route = {"development": "dev", "production": "main"}
        release = dict(pr, headRefName="dev", isCrossRepository=False)
        self.assertIsNone(CHECK(release, "main", "a", route))
        for candidate in (pr, dict(release, isCrossRepository=True), dict(release, headRefName="feature")):
            self.assertIn("--base dev", CHECK(candidate, "main", "a", route))
        for blocked in [dict(state="CLOSED"), dict(isDraft=True), dict(headRefOid="b"),
                        dict(baseRefName="other"), dict(mergeable="CONFLICTING"),
                        dict(mergeStateStatus="UNKNOWN"), dict(reviewDecision="CHANGES_REQUESTED"),
                        dict(labels=dict(page, nodes=[dict(name="do-not-merge")])),
                        dict(reviewThreads=dict(page, pageInfo=dict(hasNextPage=True))),
                        dict(reviewThreads=dict(page, nodes=[dict(isResolved=False)])),
                        dict(commits=dict(nodes=[dict(commit=dict(commit, statusCheckRollup=None))]))]:
            with self.subTest(blocked=blocked):
                self.assertTrue(CHECK(pr | blocked, "main", "a"))
