"""Select and verify assets for release-action. Only the Action publishes."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from version import STABLE, candidate, git, latest_stable


def gh(*args):
    return subprocess.check_output(["gh", "release", *args], text=True)


def plan(nightly, version):
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "origin/main"):
        raise ValueError("Only the current main workflow may publish")
    if nightly:
        match = re.fullmatch(rf"v({STABLE})-nightly\.[0-9]{{8}}\.g([a-f0-9]{{12}})", nightly)
        if not match:
            raise ValueError("Specify a Nightly tag")
        version = match[1]
        sha = git("rev-list", "-1", "refs/tags/" + nightly)
        info = json.loads(gh("view", nightly, "--json", "isDraft,isPrerelease,targetCommitish"))
        if (info["isDraft"] or not info["isPrerelease"] or not sha.startswith(match[2])
                or info["targetCommitish"] != sha or git("merge-base", head, sha) != sha):
            raise ValueError("Expected a published Nightly on main at the original commit")
        stable = latest_stable()
        if stable and git("merge-base", stable, sha) != git("rev-list", "-1", stable):
            raise ValueError("Nightly predates the latest Stable")
        tag = "v" + version
    else:
        if not re.fullmatch(STABLE, version):
            raise ValueError("Expected a SemVer candidate")
        sha = head
        if git("tag", "--points-at", sha, "v" + version, f"v{version}-nightly.*"):
            print("Already published this commit")
            return
        date = datetime.now(timezone.utc).strftime("%Y%m%d")
        tag = f"v{version}-nightly.{date}.g{sha[:12]}"
    if git("tag", "--list", tag) or candidate(sha, version) != version:
        raise ValueError("Tag exists or version changed")

    assets = [f"codex-rolling-slots-{version}-linux-x86_64.tar.gz", "benchmark.json"]
    if nightly:
        gh("download", nightly, "--pattern", assets[0], "--pattern", assets[1], "--pattern", "SHA256SUMS")
    if subprocess.check_output(["sha256sum", *assets]) != Path("SHA256SUMS").read_bytes():
        raise ValueError("Release checksums do not match")
    return dict(tag=tag, sha=sha, assets=",".join([*assets, "SHA256SUMS"]))


def release_blocked():
    blockers = json.loads(subprocess.check_output([
        "gh", "api", "repos/{owner}/{repo}/issues?state=open&labels=release-blocker&per_page=1",
    ]))
    if not isinstance(blockers, list):
        raise ValueError("Invalid release blocker response")
    return bool(blockers)


def weekly(version):
    if not re.fullmatch(STABLE, version):
        raise ValueError("Expected a SemVer candidate")
    if git("tag", "--list", f"v{version}"):
        print("Stable already published")
        return
    tags = git("tag", "--points-at", "HEAD", f"v{version}-nightly.*").splitlines()
    if len(tags) != 1:
        raise ValueError("Expected one Nightly for the tested commit")
    if release_blocked():
        print("Stable held by an open release-blocker")
        return
    return plan(tags[0], None)


if __name__ == "__main__":
    version = os.environ["VERSION"]
    result = weekly(version) if os.getenv("WEEKLY") == "true" else plan(os.environ.get("PROMOTE"), version)
    if result:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            for key, value in result.items():
                print(f"{key}={value}", file=output)
