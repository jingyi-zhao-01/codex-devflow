"""Build an opt-in local Codex marketplace from the owner's extensions."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


MARKET = "devflow-personal"


def build(source, plugin):
    if source.is_symlink() or not source.is_dir():
        raise ValueError("Create extensions/ in your private checkout first.")
    for name in ("skills", "rules", "hooks"):
        folder = source / name
        if folder.is_symlink() or any(p.is_symlink() for p in folder.rglob("*")):
            raise ValueError(f"Symlinks are not supported in extensions/{name}")
        if name != "rules" and folder.is_dir():
            shutil.copytree(folder, plugin / name)

    manifest = dict(name="personal", description="My DevFlow skills, rules and hooks")
    skills = sorted((plugin / "skills").glob("*/SKILL.md"))
    if skills:
        for skill in skills:
            if not skill.is_file() or not skill.read_text().startswith("---\n"):
                raise ValueError(f"Expected skill front matter in {skill.parent.name}/SKILL.md")
        manifest["skills"] = "./skills/"
    hooks = plugin / "hooks/hooks.json"
    events = json.loads(hooks.read_text())["hooks"] if hooks.is_file() else {}
    if not isinstance(events, dict) or any(
            not event or not isinstance(groups, list) or not groups
            or any(not isinstance(group, dict) or not isinstance(group.get("hooks"), list)
                   or not group["hooks"] for group in groups)
            for event, groups in events.items()):
        raise ValueError("Expected Codex hook groups in extensions/hooks/hooks.json")
    rules = sorted((source / "rules").glob("*.md"))
    if rules:
        context = "\n\n".join(p.read_text().strip() for p in rules)
        output = dict(hookSpecificOutput=dict(hookEventName="SessionStart", additionalContext=context))
        (plugin / "rules.json").write_text(json.dumps(output))
        events.setdefault("SessionStart", []).append(dict(hooks=[
            dict(type="command", command='cat "${PLUGIN_ROOT}/rules.json"', timeout=5)]))
    if events:
        hooks.parent.mkdir(exist_ok=True)
        hooks.write_text(json.dumps(dict(hooks=events)))
        manifest["hooks"] = "./hooks/hooks.json"
    if not skills and not events:
        raise ValueError("Add a skill, a rules/*.md file or hooks/hooks.json under extensions/.")
    print(f"Personal extensions: {len(skills)} skills, {len(rules)} rules, hooks {sorted(events)}")

    digest = hashlib.sha256()
    for path in sorted(p for p in plugin.rglob("*") if p.is_file()):
        digest.update(os.fsencode(path.relative_to(plugin)) + b"\0")
        digest.update(bytes([bool(path.stat().st_mode & 0o111)]))
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    manifest["version"] = "0.0.0-local.g" + digest.hexdigest()[:16]
    (plugin / ".codex-plugin").mkdir()
    (plugin / ".codex-plugin/plugin.json").write_text(json.dumps(manifest))
    return manifest["version"]


def publish_local(plugin, root, version):
    # Only the manifest pointer changes on upgrade. Never edit the user's source.
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    listing = root / ".agents/plugins/marketplace.json"
    listing.parent.mkdir(parents=True, exist_ok=True)
    directory = "personal-" + version
    if not (root / directory).exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged = Path(tmp) / directory
            shutil.copytree(plugin, staged)
            staged.rename(root / directory)
    item = dict(name="personal", category="Productivity", source=dict(source="local", path="./" + directory),
                policy=dict(installation="AVAILABLE", authentication="ON_INSTALL"))
    with tempfile.NamedTemporaryFile("w", dir=listing.parent, delete=False) as tmp:
        json.dump(dict(name=MARKET, plugins=[item]), tmp)
    os.replace(tmp.name, listing)
