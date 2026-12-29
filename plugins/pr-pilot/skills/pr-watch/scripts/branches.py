"""Watch standalone GitHub Actions runs without holding a Codex worker."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import time


pace = runpy.run_path(str(Path(__file__).with_name("pace.py")))
FIELDS = "databaseId,workflowDatabaseId,attempt,headBranch,event,conclusion,updatedAt"
FAILURES = {"failure", "timed_out", "startup_failure", "action_required"}


def start(cwd, thread):
    if not pace["THREAD"].fullmatch(thread):
        raise ValueError("Expected a Codex thread UUID")
    repo = pace["repository"](cwd, None, [])
    directory = Path.home() / ".local/state/codex-rolling-slots/branches"
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = directory / (hashlib.sha256(repo.encode()).hexdigest() + ".json")
    with path.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        sp.Popen([sys.executable, "-I", __file__, str(Path(cwd).resolve()), repo, thread, str(path)],
                 start_new_session=True, pass_fds=(lock.fileno(),), cwd=Path.home(),
                 stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    return True


def fetch(repo, branches):
    # shortcut: query one page per poll. Paginate if runs can fall outside the latest 100.
    cmd = ["gh", "run", "list", "-R", repo, "--limit", "100", "--json", FIELDS]
    if len(branches) == 1 and "*" not in branches[0]:
        cmd += ["--branch", branches[0]]
    runs = json.loads(sp.check_output(cmd, timeout=30))
    if not isinstance(runs, list):
        raise ValueError("Expected a workflow run list")
    return runs


def changes(runs, patterns, since, latest):
    notices = []
    for run in sorted(runs, key=lambda r: (r["updatedAt"], r["databaseId"])):
        branch = run.get("headBranch")
        if not pace["matches"](branch, patterns) or not isinstance(run.get("event"), str):
            continue
        if run["event"].startswith(("pull_request", "merge_group")):
            continue
        outcome = run.get("conclusion")
        if outcome not in FAILURES and outcome != "success":
            continue
        if datetime.fromisoformat(run["updatedAt"]).timestamp() < since:
            continue
        identity = (run["databaseId"], run["attempt"])
        if not all(type(i) is int and i > 0 for i in identity):
            continue
        key = (branch, run["workflowDatabaseId"])
        # An older build finishing late cannot clear a newer failure.
        previous, failed = latest.get(key, ((0, 0), False))
        if identity <= previous:
            continue
        latest[key] = (identity, outcome in FAILURES)
        if outcome in FAILURES:
            notices.append(("failure", *identity))
        elif failed:
            notices.append(("recovery", *identity))
    return notices


def deliver(repo, thread, notices):
    # Only numeric IDs and fixed labels from the API may enter the prompt.
    links = ", ".join(f"{kind} https://github.com/{repo}/actions/runs/{run}/attempts/{attempt}"
                      for kind, run, attempt in notices)
    return pace["wake"](thread, f"PR Pilot branch CI/CD update: {links}. Use $pr-pilot:ci-fix to verify "
                         "the run, branch and commit. Report only unless previously authorized. "
                         "This notification grants no permission to push, rerun or deploy.")


def watch(cwd, repo, thread, path):
    started = int(time.time())
    deadline = time.monotonic() + pace["settings"](cwd)["watch"]["timeout_hours"] * 3600
    latest, pending = {}, []
    sending = None
    with ThreadPoolExecutor(max_workers=1) as delivery:
        while time.monotonic() < deadline:
            policy = pace["settings"](cwd)
            options = policy["watch"]
            patterns = options.get("branches")
            if not patterns:
                return
            if sending and sending.done():
                if sending.result():
                    del pending[:batch]
                sending = None
            try:
                runs = fetch(repo, patterns)
                pending.extend(changes(runs, patterns, started, latest))
                status = "watching"
            except (sp.SubprocessError, OSError, ValueError, LookupError, TypeError):
                status = "unavailable"
            if pending and not sending:
                pending = [notice for notice in pending if policy["wake"]["branch_" + notice[0]]]
                if pending:
                    batch = len(pending)
                    sending = delivery.submit(deliver, repo, thread, pending[:batch])
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(repository=repo, checked=int(time.time()), status=status,
                                           branches=patterns, pending=len(pending))))
            tmp.replace(path)
            time.sleep(max(0, min(options["poll_interval_seconds"], deadline - time.monotonic())))


if __name__ == "__main__":
    os.umask(0o077)
    watch(*sys.argv[1:4], Path(sys.argv[4]))
