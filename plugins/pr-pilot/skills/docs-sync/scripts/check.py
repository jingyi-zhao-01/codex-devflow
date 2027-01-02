"""Read-only PR documentation check. Run from the repository root."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

pace = runpy.run_path(str(Path(__file__).resolve().parents[2] / "pr-watch/scripts/pace.py"))
DOCS = {"README": "readme", "README.md": "readme", "GUIDE.md": "guide"}


def check(policy, base, head, body):
    raw = subprocess.check_output([
        "git", "diff", "--no-renames", "--name-status", "-z", "--end-of-options",
        f"{base}...{head}", "--",
    ])
    fields = os.fsdecode(raw).split("\0")[:-1]
    changes = dict(zip(fields[1::2], fields[::2], strict=True))
    topics = [path for path in changes if path not in DOCS and path != "AGENTS.md"
              and (policy["mode"] == "always" or pace["matches"](path, policy["paths"]))]
    if not topics:
        return {"status": "unaffected"}
    updated = [path for path, key in DOCS.items()
               if policy[key] != "off" and changes.get(path) in ("A", "M")]
    result = {"paths": topics, "updated": updated,
              "targets": {k: policy[k] for k in ("readme", "guide", "agents")}}
    if updated:
        return dict(result, status="updated")
    if re.search(r"^Docs-Impact: none - [^\S\r\n]*\S", body, re.MULTILINE):
        return dict(result, status="explained")
    return dict(result, status="missing" if policy["require_check"] else "advisory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--base", help="Local PR base ref, e.g. origin/main")
    source.add_argument("--event", type=Path, help="GitHub pull_request event JSON")
    parser.add_argument("--body-file", type=Path, help="Local PR description for --base")
    args = parser.parse_args()
    if args.event and args.body_file:
        parser.error("--body-file requires --base")
    policy = pace["settings"]()["documentation"]
    if not policy["enabled"] or (args.base and policy["trigger"] == "ci_only"):
        print(json.dumps({"status": "disabled"}))
        return 0
    if args.event:
        pr = json.loads(args.event.read_text())["pull_request"]
        result = check(policy, pr["base"]["sha"], pr["head"]["sha"], pr.get("body") or "")
    else:
        result = check(policy, args.base, "HEAD", args.body_file.read_text() if args.body_file else "")
    print(json.dumps(result))
    if result["status"] == "missing":
        print("Update an enabled README or GUIDE.md, or explain in the PR body "
              "with 'Docs-Impact: none - <reason>'.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Cannot check documentation impact: {error}")
