"""Isolated hooks and fake executables. No GitHub writes or live queues."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACE = runpy.run_path(str(HERE / "pace.py"))
THREAD = "00000000-0000-4000-8000-000000000123"
REPO = "org/repo"
MCP = "mcp__codex_apps__github_create_pull_request"


class PaceTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / ".devflow.toml"
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), PLUGIN_ROOT=str(ROOT),
                                    PATH=str(self.home) + os.pathsep + os.environ["PATH"]))

    def pre(self, command=None, session="test", tool=MCP, **args):
        if command:
            tool, args = "Bash", {"command": command}
        else:
            args.setdefault("repository_full_name", REPO)
        matcher = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"][0]["matcher"]
        self.assertRegex(tool, matcher)
        event = dict(session_id=session, hook_event_name="PreToolUse", cwd=str(self.home),
                     tool_name=tool, tool_input=args)
        output = subprocess.check_output([os.environ.get("PR_TEST_BIN", HERE / "tool-hook")],
                                         input=json.dumps(event), text=True, timeout=3)
        return json.loads(output)["hookSpecificOutput"]["permissionDecisionReason"] if output else None

    def test_project_scope_and_invalid_values(self):
        self.assertIsNone(self.pre())
        for setting in ("max_open=0", "max_per_hour=true", "min_interval_seconds=-1", "typo=2"):
            self.file.write_text("[pull_requests]\n" + setting)
            self.assertIn(".devflow.toml", self.pre())
        for setting in ('mode="other"', 'mode=true', 'interval_seconds=0', 'interval_seconds=1.5'):
            self.file.write_text("[watch]\n" + setting)
            self.assertIn(".devflow.toml", self.pre())
        for setting in ('pr_checks=1', 'branch_recovery="yes"', 'branch_failure=[]', 'typo=true'):
            self.file.write_text("[wake]\n" + setting)
            self.assertIn(".devflow.toml", self.pre())
        self.file.write_text("[review]\nignore_coderabbit_minor=1")
        self.assertIn(".devflow.toml", self.pre())
        self.file.write_text("[watch]\ntimeout_hours=1\npoll_interval_seconds=3")
        child = self.home / "sub"
        child.mkdir()
        self.assertEqual(PACE["settings"](child)["watch"], dict(mode="eager", interval_seconds=300, timeout_hours=1, poll_interval_seconds=3))
        (child / ".git").mkdir()
        self.assertEqual(PACE["settings"](child)["watch"]["timeout_hours"], 24)

    def test_single_branch_routes(self):
        self.file.write_text("[branches]\nproduction='trunk'")
        self.assertIsNone(self.pre("gh pr create -B trunk -H topic"))
        self.assertIsNone(self.pre("gh pr edit 1 --base trunk"))
        self.assertIsNone(self.pre(base_branch="trunk", head_branch="topic"))
        self.assertIsNone(self.pre(tool=MCP.replace("create", "update"), base="trunk"))
        for cmd in ["gh pr create", "gh pr create --base main", "gh pr edit 1 -Bdev"]:
            self.assertIn("--base trunk", self.pre(cmd))
        self.assertIn("--base trunk", self.pre(base="dev"))
        self.assertIn("--base trunk", self.pre())

    def test_branch_routes(self):
        self.file.write_text("[branches]\ndevelopment='dev'\nproduction='main'")
        update = MCP.replace("create", "update")
        for cmd in ["gh pr create", "gh pr create -Bmain -Htopic", "gh pr create --base main",
                    "gh pr edit 1 --base main", "gh pr new --base=stable", "gh pr create -Bdev -Bmain",
                    "gh pr create --body '--base=dev'", "gh pr create --base main --head fork:dev",
                    "gh pr create -B main --title '--head=dev'", "gh pr create --base dev -dBmain"]:
            self.assertIn("--base dev", self.pre(cmd), cmd)
        for cmd in ["gh pr create --base dev", "gh pr new -Bdev --title '--base=main'",
                    "gh pr create --base=main -Hdev", "gh pr edit 1 -B dev", "gh pr edit 1 --title news"]:
            self.assertIsNone(self.pre(cmd), cmd)
        self.assertIsNone(self.pre(base_branch="dev"))
        self.assertIsNone(self.pre(base="main", head="dev"))
        self.assertIsNone(self.pre(tool=update, body="text"))
        self.assertIn("Conflicting", self.pre(base="main", base_branch="dev"))
        for args in [{}, dict(base="main", head="other"), dict(head_branch="dev", base_branch="main",
                     head_repo="fork"), dict(tool=update, base_branch="main")]:
            self.assertIn("--base dev", self.pre(**args))
        self.assertFalse((self.home / ".local/state").exists())

    def test_branch_config_and_quota(self):
        for value in ["", "development='dev'", "development='x'\nproduction='x'",
                      "development=true\nproduction='main'", "development='*'\nproduction='main'",
                      "development='dev'\nproduction='main'\ntypo=true"]:
            self.file.write_text("[branches]\n" + value)
            self.assertIn(".devflow.toml", self.pre())
        self.file.write_text("[branches]\ndevelopment='integration'\nproduction='stable'\n"
                             "[pull_requests]\nmax_per_hour=1")
        self.assertIn("--base integration", self.pre(base="main"))
        self.assertIsNone(self.pre(base="integration"))
        self.assertIn("throttled", self.pre(base="integration"))

    def test_shared_quota_across_cli_connector_and_sessions(self):
        self.file.write_text("[pull_requests]\nmax_per_hour=2")
        self.assertIsNone(self.pre("gh pr create --dry-run"))
        self.assertIn("separate", self.pre("gh pr create; gh pr create"))
        def one(i):
            return self.pre("gh -R ORG/REPO pr create --fill" if i % 2 else None, session=f"s{i}")
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(one, range(10)))
        self.assertEqual(results.count(None), 2, results)
        self.assertIsNone(self.pre("gh pr create -R org/other --fill"))
        self.assertIn("throttled", self.pre("gh pr create --repo=org/repo"))

    def test_windows(self):
        self.file.write_text("[pull_requests]\nmax_per_hour=2\nmin_interval_seconds=300")
        rules = PACE["settings"](self.home)
        delay = PACE["delay"]
        state = dict(create=[100])
        self.assertEqual(delay(state, "create", rules, 101), 299)
        self.assertEqual(delay(state, "create", rules, 400), 0)
        state["create"].append(400)
        self.assertEqual(delay(state, "create", rules, 401), 3299)
        self.assertEqual(delay(state, "create", rules, 3700), 0)
        rules["pull_requests"].update(max_open=2, min_interval_seconds=0)
        self.assertIsNone(delay(state, "create", rules, 3700))
        state.update(checked=3700, refreshed=3700, open=1, create=[3701])
        self.assertGreater(delay(state, "create", rules, 3702), 0)

    def test_watch_settings_reach_worker(self):
        self.file.write_text("[watch]\nmode='interval'\ninterval_seconds=90\npoll_interval_seconds=7\ntimeout_hours=2\n[wake]\npr_checks=false\n[review]\nignore_coderabbit_minor=true\n[merge]\nenabled=true")
        child = self.home / "sub"
        child.mkdir()
        hook = runpy.run_path(str(HERE / "async_pr.py"))
        with patch("subprocess.Popen") as spawn, patch("shutil.which", return_value="gh"):
            hook["main"](dict(hook_event_name="PostToolUse", session_id="test", cwd=str(self.home.parent),
                              tool_name="Bash", tool_input={"command": f"cd {child} && gh pr create"},
                              tool_response="https://github.com/org/repo/pull/1"))
        options = json.loads(spawn.call_args.kwargs["env"]["DEVFLOW_WATCH"])
        self.assertEqual(options, dict(mode="interval", interval_seconds=90, poll_interval_seconds=7, timeout_hours=2, merge=True, pr_checks=False, ignore_coderabbit_minor=True))

    def test_merge_url_after_flags_shares_target_quota(self):
        self.file.write_text("[merge]\nenabled=true\nmax_per_batch=1\ninterval_seconds=60")
        url = "https://github.com/Other/Target/pull/42"
        flags = "--squash --match-head-commit " + "a"*40
        merge = MCP.replace("create", "merge")
        with patch.dict(os.environ, GH_REPO=REPO):
            self.assertIsNone(self.pre(f"gh pr merge {flags} {url}"))
            self.assertIn("throttled", self.pre(tool=merge, repository_full_name="other/target",
                                                expected_head_sha="b"*40))
            self.assertIn("throttled", self.pre(f"gh pr merge {flags} -- {url}"))
            self.assertIsNone(self.pre(f"gh pr merge {flags} --body {url} 7"))
            self.assertIn("throttled", self.pre(tool=merge, expected_head_sha="c"*40))

    def test_merge_batch_requires_pin_and_opt_in(self):
        self.file.write_text("[merge]\nenabled=false")
        self.assertIsNone(self.pre("gh pr merge 1"))
        self.file.write_text("[merge]\nenabled=true\nmax_per_batch=1\ninterval_seconds=60")
        self.assertIsNone(self.pre("gh pr merge 1 --disable-auto"))
        self.assertIn("pinned", self.pre("gh pr merge 1 --disable-auto=false"))
        self.assertIn("pinned", self.pre("gh pr merge 1 --body '--disable-auto'"))
        self.assertIn("pinned", self.pre("gh pr merge 1"))
        self.assertIsNone(self.pre("gh pr merge https://github.com/org/repo/pull/1 --match-head-commit " + "a"*40))
        self.assertIsNone(self.pre("gh pr merge 1 --disable-auto=true"))
        self.assertIn("throttled", self.pre(tool=MCP.replace("create", "merge"), expected_head_sha="b"*40))
        policy = PACE["settings"](self.home)
        self.assertEqual(PACE["delay"](dict(merge=[10]), "merge", policy, 70), 0)

    def test_open_check_returns_before_github_then_wakes_once(self):
        self.file.write_text("[pull_requests]\nmax_open=1\n[watch]\npoll_interval_seconds=2")
        for name, script in {"gh": """
echo "$*" >> "$HOME/calls"
for n in 1 2 3 4 5 6 7 8; do
    test -f "$HOME/go" && break
    sleep 0.25
done
echo '{"data":{"repository":{"pullRequests":{"totalCount":0}}}}'
""", "codex": 'echo "$*" >> "$HOME/wakes"'}.items():
            exe = self.home / name
            exe.write_text("#!/bin/sh\n" + script)
            exe.chmod(0o700)
        for _ in range(2):
            self.assertIn("Checking open PR", self.pre(session=THREAD, body="PR description"))
        wake = self.home / "wakes"
        self.assertFalse(wake.exists())
        (self.home / "go").touch()
        for _ in range(60):
            if wake.exists() and "queue --thread" in wake.read_text():
                break
            time.sleep(.05)
        self.assertEqual((self.home / "calls").read_text().count("graphql"), 1)
        self.assertEqual(wake.read_text().count("queue --thread " + THREAD), 1)
        self.assertNotIn("PR description", wake.read_text())
        self.assertIsNone(self.pre())
        self.assertIn("throttled", self.pre())
