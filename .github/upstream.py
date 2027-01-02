"""Propose one published DevFlow release without checking out upstream code."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

from version import STABLE, git


MARKER = ".github/upstream.sha"
PREFIX = "devflow/upstream-"


def api(path, *args):
    return json.loads(subprocess.check_output(["gh", "api", path, *args]))


def release(repo, channel):
    nightly = channel == "nightly"
    pattern = rf"v{STABLE}" + (r"-nightly\.[0-9]{8}\.g[0-9a-f]{12}" if nightly else "")
    pages = api(f"repos/{repo}/releases?per_page=100", "--paginate", "--slurp")
    candidates = (r for page in pages for r in page if not r["draft"]
                  and r["prerelease"] == nightly and re.fullmatch(pattern, r["tag_name"]))
    return max(candidates, key=lambda r: r["published_at"], default=None)


def prepare(sha, common, url):
    # Squash and rebase lose ancestry. Keep the last applied upstream SHA in the PR.
    base = common
    if Path(MARKER).exists():
        previous = Path(MARKER).read_text().strip()
        if not re.fullmatch("[0-9a-f]{40}", previous):
            raise ValueError(f"Invalid {MARKER}")
        if subprocess.run(["git", "cat-file", "-e", previous]).returncode:
            git("fetch", "--no-tags", url, previous)
        shared = git("merge-base", previous, sha)
        if shared == sha:
            return None
        if shared != previous:
            raise ValueError("Upstream history diverged. Review the release manually.")
        if git("merge-base", common, previous) == common:
            base = previous
    if git("diff", "--name-only", "--no-renames", base, sha, "--", "extensions"):
        raise ValueError("An upstream change touches personal extensions. Review it manually.")
    result = subprocess.run(["git", "merge-tree", "--write-tree", "--merge-base=" + base,
                             "HEAD", sha], text=True, stdout=subprocess.PIPE)
    if result.returncode:
        print(result.stdout)
        raise ValueError(f"Cannot apply {base}..{sha} cleanly. Resolve on a topic branch.")
    blob = subprocess.check_output(["git", "hash-object", "-w", "--stdin"],
                                   input=sha + "\n", text=True).strip()
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"))
        subprocess.run(["git", "read-tree", result.stdout.strip()], env=env, check=True)
        subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"100644,{blob},{MARKER}"],
                       env=env, check=True)
        return subprocess.check_output(["git", "write-tree"], env=env, text=True).strip()


def update(fork, policy):
    if policy.get("enabled", False) is False:
        return
    repo, channel = policy["repository"], policy["channel"]
    if (policy["enabled"] is not True or channel not in ("stable", "nightly")
            or policy.get("strategy", "pull_request") != "pull_request"
            or policy.keys() - {"enabled", "repository", "channel", "strategy"}):
        raise ValueError("Check [upstream] in .devflow.toml")
    path = f"repos/{fork}"
    info = api(path)
    if info["fork"]:
        if repo not in (info["parent"]["full_name"], info["source"]["full_name"]):
            raise ValueError("Expected the parent or root repository of this fork")
    elif not info.get("private") or repo != "jingyi-zhao-01/codex-devflow":
        raise ValueError("Independent copies must be private and follow the original DevFlow repository")
    pulls = api(path + "/pulls?state=open&base=main&per_page=100", "--paginate", "--slurp")
    if any(pr["head"]["ref"].startswith(PREFIX) and pr["head"]["repo"]
           and pr["head"]["repo"]["id"] == info["id"] for page in pulls for pr in page):
        print("An upstream PR is still open")
        return
    item = release(repo, channel)
    if not item:
        print("No matching release")
        return
    tag = item["tag_name"]
    url = f"https://github.com/{repo}.git"
    git("fetch", "--no-tags", url, "refs/tags/" + tag)
    sha = git("rev-parse", "FETCH_HEAD^{commit}")
    common = git("merge-base", "HEAD", sha)
    if common == sha:
        print("Fork already contains", tag)
        return
    if sha != item["target_commitish"] or (channel == "nightly" and not sha.startswith(tag[-12:])):
        raise ValueError("Release tag does not match the published DevFlow commit")
    branch = PREFIX + sha
    owner = fork.split("/")[0]
    if api(f"{path}/pulls?state=closed&base=main&head={owner}:{branch}"):
        print("Release already handled")
        return
    tree = prepare(sha, common, url)
    if tree is None:
        print("Already up to date")
        return
    title = f"chore: sync DevFlow {tag}"
    ref = "refs/heads/" + branch
    if git("ls-remote", "--heads", "origin", ref):
        # A previous push may have succeeded before PR creation failed.
        git("fetch", "--no-tags", "origin", ref)
        if git("show", "-s", "--format=%T %P", "FETCH_HEAD") != tree + " " + git("rev-parse", "HEAD"):
            raise ValueError("Existing update branch differs. Review it manually.")
    else:
        commit = git("-c", "user.name=github-actions[bot]", "-c",
                     "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                     "commit-tree", tree, "-p", "HEAD", "-m", title)
        git("push", "origin", commit + ":" + ref)
    body = (f"https://github.com/{repo}/releases/tag/{tag}\n\nUpstream commit: {sha}\n\n"
            "Review the fork changes and run CI. To follow in Codex, give $pr-pilot:pr-watch this PR URL.")
    print(api(path + "/pulls", "-f", "base=main", "-f", "head=" + branch,
              "-f", "title=" + title, "-f", "body=" + body)["html_url"])


if __name__ == "__main__":
    update(os.environ["GITHUB_REPOSITORY"], tomllib.loads(Path(".devflow.toml").read_text()).get("upstream", {}))
