"""Stage the next stable version before building the release candidate."""
import json
from pathlib import Path
import re
import subprocess


STABLE = r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}"


def next_version(base, messages):
    major, minor, patch = map(int, base.split("."))
    bump = 0
    for message in messages:
        header = re.match(r"([a-z]+)(?:\([^)]+\))?(!)?: ", message)
        if (header and header[2]) or re.search(r"^BREAKING[ -]CHANGE: ", message, re.M):
            return f"{major + 1}.0.0"
        if header and header[1] == "feat":
            bump = 2
        elif header and header[1] in {"fix", "perf", "revert"}:
            bump = max(1, bump)
    if bump == 2:
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}" if bump else ""


def git(*args):
    return subprocess.check_output(["git", *args], text=True).rstrip()


def latest_stable():
    tags = git("tag", "--merged", "HEAD", "--sort=-v:refname").splitlines()
    return next((t for t in tags if re.fullmatch("v" + STABLE, t)), None)


def candidate(ref, current):
    tag = latest_stable()
    if not tag:
        return current
    if git("rev-list", "-1", tag) == git("rev-parse", ref):
        return tag[1:]
    messages = git("log", "--format=%B", "-z", tag + ".." + ref)
    return next_version(tag[1:], messages.split("\0"))


def prepare():
    plugin = Path("plugins/rolling-slots/.codex-plugin/plugin.json")
    current = json.loads(plugin.read_text())["version"]
    if not re.fullmatch(STABLE, current):
        raise ValueError("Expected a stable plugin version")
    version = candidate("HEAD", current)

    for path, prefix in [(Path("plugins/pr-pilot/.codex-plugin/plugin.json"), '"version": '),
                         (Path("plugins/product-engineer/.codex-plugin/plugin.json"), '"version": '),
                         (Path("plugins/arch-diagram/.codex-plugin/plugin.json"), '"version": '),
                         (plugin, '"version": '),
                         (Path("native/Cargo.toml"), '[package]\nname = "rolling-hook"\nversion = '),
                         (Path("native/Cargo.lock"), 'name = "rolling-hook"\nversion = ')]:
        content = path.read_text()
        key = prefix + f'"{current}"'
        if content.count(key) != 1:
            raise ValueError(f"Version mismatch in {path}")
        if version and current != version:
            path.write_text(content.replace(key, prefix + f'"{version}"'))
    return version


if __name__ == "__main__":
    print(prepare())
