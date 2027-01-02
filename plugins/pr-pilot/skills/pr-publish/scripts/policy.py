"""Report standing publication permissions without changing Git or GitHub."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys

pace = runpy.run_path(str(Path(__file__).resolve().parents[2] / "pr-watch/scripts/pace.py"))


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=5).rstrip("\n")


def policy(repository, base):
    config = pace["settings"]()
    publish, branches = config["publish"], config["branches"]
    repo = pace["repository"](None, repository, [])
    head = git("branch", "--show-current")
    if not head or head == base or head in branches.values():
        raise ValueError("Use a topic branch")
    pace["check_route"](branches, base, head, True)
    result = dict(repository=repo, base=base, head=head, push="confirm", create_pr="confirm")
    if publish["require_confirmation"] or not branches:
        return result

    for options in ([], ["--push"]):
        urls = git("remote", "get-url", *options, "--all", "origin").splitlines()
        if len(urls) != 1 or not urls[0].startswith(("https://github.com/", "git@github.com:", "ssh://git@github.com/")):
            return result
        if pace["repository"](None, urls[0], []) != repo:
            return result

    # Only the user's Git config can supply a standing grant.
    grant = subprocess.run(["git", "config", "--global", "--no-includes", "--get",
                            f"devflow.github.com/{repo}.publish"],
                           capture_output=True, text=True, timeout=5)
    if grant.returncode:
        return result
    scope = grant.stdout.strip()
    if publish["auto_push"] and scope in ("push", "both"):
        result["push"] = "auto"
    if publish["auto_create_pr"] and scope in ("create", "both"):
        result["create_pr"] = "auto"
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("base")
    args = parser.parse_args()
    try:
        print(json.dumps(policy(args.repository, args.base)))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Cannot verify publication policy: {error}")
