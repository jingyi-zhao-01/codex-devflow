"""Preflight the selected plugins, then install through the local Codex marketplace."""
import argparse
import json
import os
import platform
from pathlib import Path
import re
import runpy
import shutil
import signal
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MARKET = "codex-rolling-slots"
ENGINES = {"rolling-slots": "rolling-hook", "pr-pilot": "pr-hook"}
PLUGINS = (*ENGINES, "product-engineer", "arch-diagram")


def probe(*command, token=""):
    try:
        r = sp.run(command, capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and token in r.stdout
    except (OSError, sp.TimeoutExpired):
        return False


def preflight(names):
    errors = []
    print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}")
    if os.name != "posix" or sys.version_info < (3, 11):
        sys.exit("Use Python 3.11+ on a POSIX system (Linux, macOS or WSL).")
    if not shutil.which("codex"):
        errors.append("Install Codex CLI and put codex on PATH.")
    else:
        commands = ["plugin marketplace add", "plugin add", "app-server"]
        if "pr-pilot" in names:
            commands += ["queue", "app-server daemon start"]
        for cmd in commands:
            if not probe("codex", *cmd.split(), "--help", token="--resume" if cmd == "queue" else ""):
                errors.append(f"Update Codex CLI for codex {cmd}" + (" --resume" if cmd == "queue" else ""))
    if "rolling-slots" in names:
        limits = runpy.run_path(str(ROOT / "plugins/rolling-slots/skills/rolling-slots/scripts/slots"))
        try:
            cap, fresh, mode = limits["dispatch_policy"]()
            print("Auto delegation reminder:", limits["project_dispatch"]().get("auto_delegate", False))
            print("Rolling worker cap:", cap, "Fresh reviewer:", fresh, "Dispatch mode:", mode)
        except (OSError, ValueError) as error:
            errors.append(f"Fix [agents] in config.toml or [dispatch] in .devflow.toml: {error}")
    if "pr-pilot" in names:
        pace = runpy.run_path(str(ROOT / "plugins/pr-pilot/skills/pr-watch/scripts/pace.py"))
        watch = {}
        issues = {}
        try:
            policy = pace["settings"]()
            watch = policy["watch"]
            issues = policy["issues"]
            print("Documentation:", policy["documentation"])
            print("PR routes:", policy["branches"] or "off")
            print("Delivery checks:", policy["delivery"] or "off")
            print("GitHub Issues:", issues)
            if policy["follow_upstream"]:
                print("Upstream PR discovery:", "on" if pace["matches"]("main", watch.get("branches", []))
                      else "off (add main to watch.branches)")
            print("Publishing preferences (user grants separate):", policy["publish"])
            print("PR creation limits:", {k: v for k, v in policy["pull_requests"].items() if v is not None} or "off")
            print("PR watch:", watch, "Merge pacing:", policy["merge"])
            print("Wake on:", policy["wake"], "Review:", policy["review"])
        except (OSError, ValueError) as error:
            errors.append(f"Fix .devflow.toml: {error}")
        if not shutil.which("gh"):
            errors.append("Install GitHub CLI (gh) for PR Pilot or select ./install rolling-slots.")
        else:
            if not probe("gh", "auth", "status", "--hostname", "github.com"):
                errors.append("Check network and gh auth login --hostname github.com for PR Pilot.")
            if not probe("gh", "pr", "view", "--help", token="mergeStateStatus"):
                errors.append("Update GitHub CLI for gh pr view --json mergeStateStatus.")
            if issues.get("enabled") and not probe("gh", "issue", "list", "--help", token="updatedAt"):
                errors.append("Update GitHub CLI for issue monitoring with gh issue list.")
            if watch.get("branches") and not probe("gh", "run", "list", "--help", token="workflowDatabaseId"):
                errors.append("Update GitHub CLI for branch monitoring with gh run list.")
            if watch.get("mode") == "eager" and not probe("gh", "event", "listen", "--help", token="--resource"):
                print("gh event listen unavailable. PR Pilot will poll in the background.")
            if not probe("gh", "pr", "merge", "--help", token="--match-head-commit"):
                print("Update gh before using commit-pinned merge.")
        if not shutil.which("git"):
            print("Git unavailable. Local fixes and conflict resolution need Git.")
        print("PR notifications may resume Codex and consume model quota.")
    return errors


def check_marketplace(name=MARKET, root=ROOT):
    import tomllib

    config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    if not config.is_file():
        return
    try:
        market = tomllib.loads(config.read_text()).get("marketplaces", {}).get(name, {})
    except (ValueError, AttributeError) as error:
        sys.exit(f"Invalid {config}: {error}")
    if market and (not isinstance(market, dict) or market.get("source_type") != "local" or
                   not isinstance(market.get("source"), str) or Path(market["source"]).resolve() != root):
        sys.exit(f"{name} already uses another source. Upgrade in place or run "
                 f"'codex plugin marketplace remove {name}' before switching directories.")


def native_plan(name):
    binary = ENGINES[name]
    plugin = ROOT / "plugins" / name
    version = json.loads((plugin / ".codex-plugin/plugin.json").read_text())["version"]
    bundled = ROOT / "native" / f"{binary}-{platform.system().lower()}-{platform.machine()}"
    if bundled.is_file():
        if not probe(bundled, "--version", token=f"{binary} {version}\n"):
            sys.exit(f"Invalid bundle for {name}. Download a matching release.")
        return bundled
    if shutil.which("cargo") and shutil.which("rustc"):
        result = sp.run(["rustc", "--version"], capture_output=True, text=True, timeout=10)
        match = re.match(r"rustc (\d+)\.(\d+)", result.stdout)
        if match and tuple(map(int, match.groups())) >= (1, 89) and probe("cargo", "--version"):
            return ROOT / "native/target/release" / binary
        print("Rust 1.89+ and Cargo required to build native hooks.")
    existing = plugin / binary
    if existing.exists():
        if not probe(existing, "--version", token=f"{binary} {version}\n"):
            sys.exit(f"Stale {existing}. Use a fresh release directory or rebuild with Cargo.")
        return existing
    return None


def prepare_native(name, source):
    binary = ROOT / "plugins" / name / ENGINES[name]
    if not source or source == binary:
        return
    if source.parent.name == "release":
        sp.run(["cargo", "build", "--locked", "--release", "--bin", binary.name,
                "--target-dir", ROOT / "native/target"], cwd=ROOT / "native", check=True)
        version = json.loads((binary.parent / ".codex-plugin/plugin.json").read_text())["version"]
        if not probe(source, "--version", token=f"{binary.name} {version}\n"):
            sys.exit(f"Built engine does not match {name} {version}.")
    with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
        built = Path(tmp) / binary.name
        shutil.copy(source, built)
        built.replace(binary)


def inspect(names, personal=None):
    with sp.Popen(["codex", "app-server"], stdin=sp.PIPE, stdout=sp.PIPE,
                  stderr=sp.DEVNULL, text=True) as server:
        def request(method, params, number):
            print(json.dumps(dict(id=number, method=method, params=params)), file=server.stdin, flush=True)
            for line in server.stdout:
                reply = json.loads(line)
                if reply.get("id") == number:
                    if "error" in reply:
                        sys.exit(f"Codex rejected {method}. Check your CLI version and policy.")
                    return reply["result"]
            sys.exit("Codex app-server exited before replying.")

        def timeout(*_):
            raise TimeoutError("Codex plugin discovery timed out.")

        try:
            signal.signal(signal.SIGALRM, timeout)
            signal.alarm(30)
            request("initialize", {"clientInfo": {"name": "plugin-check", "version": "1"},
                                   "capabilities": {"experimentalApi": True}}, 1)
            print('{"method":"initialized","params":{}}', file=server.stdin, flush=True)
            installed = {}
            for number, kind in enumerate(("skills", "hooks"), 2):
                data = request(kind + "/list", {"cwds": [os.getcwd()]}, number)["data"][0]
                installed[kind] = [x for x in data[kind] if x["enabled"]]
        finally:
            signal.alarm(0)
            server.stdin.close()
            try:
                server.wait(timeout=3)
            except sp.TimeoutExpired:
                server.kill()

    ready = True
    # Older manual installs also watch PRs. Trust belongs to the user.
    if ENGINES.keys() & set(names) and any(
            not h.get("pluginId") and "rolling-slots/scripts/gate" in (h.get("command") or "")
            for h in installed["hooks"]):
        print("Manual rolling-slots hooks detected. Disable the old gate in /hooks when switching to plugins.")
        ready = False
    if "pr-pilot" in names and any(s["name"] == "rolling-slots:pr-watch" for s in installed["skills"]):
        print("Legacy PR hooks detected. Upgrade Rolling Slots or disable the old plugin.")
        ready = False
    for name in names:
        source = personal or ROOT / "plugins" / name
        plugin = f"{name}@devflow-personal" if personal else f"{name}@{MARKET}"
        hook_file = source / "hooks/hooks.json"
        events = json.loads(hook_file.read_text())["hooks"] if hook_file.is_file() else {}
        expected = {"skills": [f"{name}:{p.parent.name}" for p in (source / "skills").glob("*/SKILL.md")],
                    "hooks": [e[0].lower() + e[1:] for e, groups in events.items()
                              for group in groups for _ in group["hooks"]]}
        items = {kind: [x for x in installed[kind] if x.get("pluginId") == plugin] for kind in expected}
        for kind, key in (("skills", "name"), ("hooks", "eventName")):
            found = [x[key] for x in items[kind]]
            if sorted(found) != sorted(expected[kind]):
                sys.exit(f"{plugin}: expected {sorted(expected[kind])}, found {sorted(found)}. Check Codex settings.")
            if found:
                print(f"{name} enabled {kind}: {', '.join(sorted(found))}")
        if not items["skills"] and not items["hooks"]:
            sys.exit(f"No enabled skills or hooks for {plugin}")
        root = (Path(items["skills"][0]["path"]).parents[2] if items["skills"] else
                Path(items["hooks"][0]["sourcePath"]).parents[1])
        manifest = ".codex-plugin/plugin.json"
        version = json.loads((source / manifest).read_text())["version"]
        if json.loads((root / manifest).read_text())["version"] != version:
            sys.exit(f"Update {name} to {version} with ./install {name}.")
        pending = [h["eventName"] for h in items["hooks"] if h["trustStatus"] not in ("trusted", "managed")]
        if pending:
            print(f"Review {name} in /hooks: {', '.join(pending)}")
            ready = False
        if name not in ENGINES:
            continue
        native = root / ENGINES[name]
        if native.exists():
            if not probe(native, "--version", token=f"{native.name} {version}\n"):
                sys.exit(f"Installed {name} engine does not match {version}.")
            print(f"Installed engine {native.name} {version}")
        else:
            print("Installed engine Python" + (" + jq" if shutil.which("jq") else ""))
    return ready


def personal_install(args):
    personal = runpy.run_path(str(ROOT / "scripts/personal.py"))
    market = personal["MARKET"]
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
    root = home / market
    check_marketplace(market, root)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp)
        version = personal["build"](ROOT / "extensions", source)
        print(f"Personal extensions apply to sessions using {home}. Review hooks in /hooks.")
        if args.doctor:
            return 0
        if not args.check:
            personal["publish_local"](source, root, version)
            sp.run(["codex", "plugin", "marketplace", "add", str(root)], check=True, timeout=60)
            sp.run(["codex", "plugin", "add", f"personal@{market}"], check=True, timeout=60)
        ready = inspect(["personal"], personal=source)
        return 2 if args.check and not ready else 0


def superpowers_requested():
    pace = runpy.run_path(str(ROOT / "plugins/pr-pilot/skills/pr-watch/scripts/pace.py"))
    try:
        dependencies = pace["project_config"]().get("dependencies", {})
        enabled = dependencies.get("plugins", {}).get("superpowers", False)
    except (ValueError, AttributeError) as error:
        sys.exit(f"Invalid .devflow.toml dependencies: {error}")
    if type(enabled) is not bool:
        sys.exit("Set dependencies.plugins.superpowers to true or false in .devflow.toml.")
    return enabled


def superpowers(install):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    cache = home / "plugins/cache/openai-curated-remote/superpowers"
    if (cache / ".codex-remote-plugin-install.json").is_file() and any(
            cache.glob("*/.codex-plugin/plugin.json")):
        print("Superpowers already cached. Keeping current settings.")
        return
    try:
        result = sp.run(["codex", "plugin", "list", "--json"], check=True,
                        capture_output=True, text=True, timeout=15)
        plugins = json.loads(result.stdout)["installed"]
        if not isinstance(plugins, list) or not all(
                isinstance(p, dict) and isinstance(p.get("name"), str) for p in plugins):
            raise ValueError("Invalid Codex plugin list")
        for plugin in plugins:
            if plugin["name"] == "superpowers":
                print("Superpowers already installed. Keeping current settings.")
                return
        if not install:
            print("Optional Superpowers missing. Run ./install to add it.")
            return
        print("Installing optional Superpowers from the Codex marketplace.")
        sp.run(["codex", "plugin", "add", "superpowers@openai-curated-remote"],
               check=True, timeout=60)
    except (OSError, sp.SubprocessError, ValueError, KeyError, TypeError) as error:
        print(f"Optional Superpowers unavailable. Check /plugins. {error}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", choices=[*PLUGINS, "personal", "all"], nargs="?", default="all")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--doctor", action="store_true", help="check requirements without installing")
    mode.add_argument("--check", action="store_true", help="verify an existing installation")
    args = parser.parse_args()
    names = PLUGINS if args.plugin == "all" else [args.plugin]
    errors = preflight(names)
    if errors:
        print(*errors, sep="\n", file=sys.stderr)
        return 2 if args.check else 1
    if args.plugin == "personal":
        try:
            return personal_install(args)
        except (ValueError, KeyError, TypeError) as error:
            sys.exit(f"Invalid personal extensions: {error}")
    want_superpowers = args.plugin == "all" and superpowers_requested()
    if want_superpowers and (args.doctor or args.check):
        superpowers(install=False)
    if not args.check:
        check_marketplace()
        sources = {name: native_plan(name) for name in names if name in ENGINES}
        for name, source in sources.items():
            engine = "Python" + (" + jq" if shutil.which("jq") else "")
            if source:
                engine = f"build {source.name}" if source.parent.name == "release" else str(source)
            print(f"{name} engine: {engine}")
        if args.doctor:
            return 0
        for name, source in sources.items():
            prepare_native(name, source)
        sp.run(["codex", "plugin", "marketplace", "add", str(ROOT)], check=True, timeout=60)
        for name in names:
            sp.run(["codex", "plugin", "add", f"{name}@{MARKET}"], check=True, timeout=60)
        if want_superpowers:
            superpowers(install=True)
    ready = inspect(names)
    if ENGINES.keys() & set(names):
        print("Start a fresh session after reviewing hooks. Only the user can approve them.")
    elif not args.check:
        print(f"Start a fresh session to use {args.plugin}.")
    return 2 if args.check and not ready else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, sp.SubprocessError) as error:
        sys.exit(f"Installation check failed: {error}")
