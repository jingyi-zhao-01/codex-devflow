"""Read-only preflight. Leave enforcement of branch rules to GitHub."""
from datetime import datetime
import json
import os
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


def hold(pr):
    if pr["labels"]["pageInfo"]["hasNextPage"] is not False:
        return "Incomplete label data"
    if any(x["name"].lower() == "do-not-merge" for x in pr["labels"]["nodes"]):
        return "Merge held by label"


def check(pr, base, head, route=None):
    if pr["state"] != "OPEN" or pr["isDraft"] is not False:
        return "PR is not open for merge"
    if pr["headRefOid"] != head or pr["baseRefName"] != base:
        return "Head or base changed"
    try:
        pace["check_route"](route, base, pr.get("headRefName"), pr.get("isCrossRepository") is False)
    except ValueError as error:
        return str(error)
    if reason := hold(pr):
        return reason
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


def evidence(url, pr, rules):
    repo, number = url.removeprefix("https://github.com/").split("/pull/")
    sha = pr["headRefOid"]

    def page(endpoint, key):
        data = json.loads(subprocess.check_output([
            "gh", "api", "--hostname", "github.com", f"repos/{repo}/actions/{endpoint}"
            + ("&" if "?" in endpoint else "?") + "per_page=100"], timeout=20))
        if not isinstance(data[key], list) or len(data[key]) != data["total_count"]:
            raise ValueError("Incomplete Actions evidence")
        return data[key]

    runs = page(f"workflows/{rules['workflow']}/runs?event=pull_request&head_sha={sha}", "workflow_runs")
    candidates = [r for r in runs if r["head_sha"] == sha and r["head_branch"] == pr["headRefName"]]
    if not candidates or pr["isCrossRepository"] is not False:
        return "Missing workflow run for this PR and revision"
    run = max(candidates, key=lambda r: r["run_number"])
    if not any(p["number"] == int(number) and p["base"]["ref"] == pr["baseRefName"]
               and p["head"]["sha"] == sha for p in run["pull_requests"]):
        return "Latest workflow run does not identify this PR and base"
    if run["status"] != "completed" or run["conclusion"] != "success":
        return "Latest workflow run is not successful"
    rid, attempt = run["id"], run["run_attempt"]
    if rules.get("jobs"):
        jobs = page(f"runs/{rid}/attempts/{attempt}/jobs", "jobs")
        for name, labels in rules["jobs"].items():
            found = [j for j in jobs if j["name"] == name]
            if len(found) != 1:
                return f"Missing or ambiguous job: {name}"
            job = found[0]
            if (job["run_id"] != rid or job["run_attempt"] != attempt or job["head_sha"] != sha
                    or job["conclusion"] != "success" or not isinstance(job["labels"], list)
                    or not set(labels).issubset(job["labels"])):
                return f"Job or runner mismatch: {name}"
    if template := rules.get("video_artifact"):
        name = template.replace("{sha}", sha).replace("{attempt}", str(attempt))
        videos = [a for a in page(f"runs/{rid}/artifacts", "artifacts") if a["name"] == name]
        if len(videos) != 1:
            return "Missing or ambiguous video artifact"
        video = videos[0]
        if (video["expired"] is not False or video["size_in_bytes"] <= 0
                or video["workflow_run"]["id"] != rid or video["workflow_run"]["head_sha"] != sha
                or datetime.fromisoformat(video["created_at"]) < datetime.fromisoformat(run["run_started_at"])):
            return "Expired, empty or stale video artifact"


def verify(url, base, sha):
    policy = pace["settings"]()
    owner = pace["owner"](url)
    if owner and owner != os.environ.get("CODEX_THREAD_ID"):
        return "Another publisher or session owns follow-up"
    if owner or policy["delivery"]:
        pace["record_check"](url, None, policy)
    pr = fetch(url)
    if reason := check(pr, base, sha, policy["branches"]):
        return reason
    if policy["delivery"]:
        if reason := evidence(url, pr, policy["delivery"]):
            return reason
        if reason := check(fetch(url), base, sha, policy["branches"]):
            return reason
    if owner or policy["delivery"]:
        pace["record_check"](url, sha, policy)


if __name__ == "__main__":
    if len(sys.argv) != 4 or not re.fullmatch("[0-9a-f]{40}", sys.argv[3]):
        sys.exit("Usage: ready.py https://github.com/OWNER/REPO/pull/NUMBER BASE_BRANCH REVIEWED_SHA")
    try:
        reason = verify(*sys.argv[1:])
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError, AttributeError):
        sys.exit("Could not verify GitHub merge state")
    if reason:
        sys.exit(reason)
    print("Ready at", sys.argv[3])
