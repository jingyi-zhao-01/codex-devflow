"""Read-only preflight. Leave enforcement of branch rules to GitHub."""
import json
import re
from pathlib import Path
import runpy
import subprocess
import sys

pace = runpy.run_path(str(Path(__file__).resolve().parents[2] / "pr-watch/scripts/pace.py"))

QUERY = """query($owner:String!, $repo:String!, $number:Int!) {
  repository(owner:$owner, name:$repo) {
    pullRequest(number:$number) {
      state isDraft baseRefName headRefName isCrossRepository headRefOid mergeable mergeStateStatus reviewDecision
      labels(first:100) { nodes { name } pageInfo { hasNextPage } }
      reviewThreads(first:100) {
        nodes { id isResolved isOutdated comments(last:1) { totalCount nodes { id updatedAt } } }
        pageInfo { hasNextPage }
      }
      commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
    }
  }
}"""


def fetch(url, timeout=30):
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/pull/([1-9][0-9]*)", url)
    if not match:
        raise ValueError("Invalid PR URL")
    data = json.loads(subprocess.check_output([
        "gh", "api", "--hostname", "github.com", "graphql", "-f", "query=" + QUERY,
        "-f", "owner=" + match[1], "-f", "repo=" + match[2], "-F", "number=" + match[3]], timeout=timeout))
    if data.get("errors"):
        raise ValueError("Incomplete GitHub data")
    return data["data"]["repository"]["pullRequest"]


def unresolved(page):
    if page["pageInfo"]["hasNextPage"] is not False or not isinstance(page["nodes"], list):
        raise ValueError("Incomplete review threads")
    return [t for t in page["nodes"] if t["isResolved"] is not True]


def check(pr, base, head, route=None):
    if pr["state"] != "OPEN" or pr["isDraft"] is not False:
        return "PR is not open for merge"
    if pr["headRefOid"] != head or pr["baseRefName"] != base:
        return "Head or base changed"
    try:
        pace["check_route"](route, base, pr.get("headRefName"), pr.get("isCrossRepository") is False)
    except ValueError as error:
        return str(error)
    if pr["labels"]["pageInfo"]["hasNextPage"] is not False:
        return "Incomplete label data"
    if any(x["name"].lower() == "do-not-merge" for x in pr["labels"]["nodes"]):
        return "Merge held by label"
    try:
        threads = unresolved(pr["reviewThreads"])
    except ValueError as error:
        return str(error)
    if threads:
        if all(t.get("isOutdated") is True for t in threads):
            return "Outdated threads still open. Verify fixes and replies with $pr-pilot:review-fix."
        return "Unresolved review thread"
    if pr["mergeable"] != "MERGEABLE" or pr["mergeStateStatus"] != "CLEAN":
        return "Merge status blocked or unknown"
    if pr["reviewDecision"] not in (None, "APPROVED"):
        return "Review pending"
    commit = pr["commits"]["nodes"][0]["commit"]
    if commit["oid"] != head or (commit["statusCheckRollup"] or {}).get("state") != "SUCCESS":
        return "Checks missing or not successful"


if __name__ == "__main__":
    if len(sys.argv) != 4 or not re.fullmatch("[0-9a-f]{40}", sys.argv[3]):
        sys.exit("Usage: ready.py https://github.com/OWNER/REPO/pull/NUMBER BASE_BRANCH REVIEWED_SHA")
    try:
        reason = check(fetch(sys.argv[1]), sys.argv[2], sys.argv[3], pace["settings"]()["branches"])
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError, AttributeError):
        sys.exit("Could not verify GitHub merge state")
    if reason:
        sys.exit(reason)
    print("Ready at", sys.argv[3])
