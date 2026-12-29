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
      reviewThreads(first:100) { nodes { isResolved } pageInfo { hasNextPage } }
      commits(last:1) { nodes { commit { oid statusCheckRollup { state } } } }
    }
  }
}"""


def check(pr, base, head, route=None):
    if pr["state"] != "OPEN" or pr["isDraft"] is not False:
        return "PR is not open for merge"
    if pr["headRefOid"] != head or pr["baseRefName"] != base:
        return "Head or base changed"
    try:
        pace["check_route"](route, base, pr.get("headRefName"), pr.get("isCrossRepository") is False)
    except ValueError as error:
        return str(error)
    if pr["mergeable"] != "MERGEABLE" or pr["mergeStateStatus"] != "CLEAN":
        return "Merge status blocked or unknown"
    if pr["reviewDecision"] not in (None, "APPROVED"):
        return "Review pending"
    for key in ("labels", "reviewThreads"):
        if pr[key]["pageInfo"]["hasNextPage"] is not False:
            return "Incomplete review or label data"
    if any(x["name"].lower() == "do-not-merge" for x in pr["labels"]["nodes"]):
        return "Merge held by label"
    if any(x["isResolved"] is not True for x in pr["reviewThreads"]["nodes"]):
        return "Unresolved review thread"
    commit = pr["commits"]["nodes"][0]["commit"]
    if commit["oid"] != head or (commit["statusCheckRollup"] or {}).get("state") != "SUCCESS":
        return "Checks missing or not successful"


if __name__ == "__main__":
    match = len(sys.argv) == 4 and re.fullmatch(
        r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/pull/([1-9][0-9]*)", sys.argv[1])
    if not match or not re.fullmatch("[0-9a-f]{40}", sys.argv[3]):
        sys.exit("Usage: ready.py https://github.com/OWNER/REPO/pull/NUMBER BASE_BRANCH REVIEWED_SHA")
    try:
        data = json.loads(subprocess.check_output([
            "gh", "api", "--hostname", "github.com", "graphql", "-f", "query=" + QUERY,
            "-f", "owner=" + match[1], "-f", "repo=" + match[2], "-F", "number=" + match[3]], timeout=30))
        if data.get("errors"):
            sys.exit("GitHub returned incomplete data")
        reason = check(data["data"]["repository"]["pullRequest"], sys.argv[2], sys.argv[3], pace["settings"]()["branches"])
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError, AttributeError):
        sys.exit("Could not verify GitHub merge state")
    if reason:
        sys.exit(reason)
    print("Ready at", sys.argv[3])
