"""Local admission for GitHub writes. Only the detached waiter contacts GitHub."""
from contextlib import contextmanager, nullcontext
import fcntl
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time
import tomllib


THREAD = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


BRANCH_KEYS = {"branches", "pr_base_branches", "pr_head_branches"}


def matches(branch, patterns):
    return isinstance(branch, str) and any(fnmatchcase(branch, pattern) for pattern in patterns)


def project_config(cwd=None):
    start = Path(cwd or os.getcwd()).resolve()
    config = {}
    for directory in (start, *start.parents):
        path = directory / ".devflow.toml"
        if path.exists():
            config = tomllib.loads(path.read_text())
            break
        if (directory / ".git").exists():
            break
    return config


def settings(cwd=None):
    config = project_config(cwd)
    defaults = {
        "watch": {"mode": "eager", "interval_seconds": 300, "poll_interval_seconds": 60, "timeout_hours": 24},
        "issues": {"enabled": False, "resolve": False, "numbers": None},
        "review": {"ignore_coderabbit_minor": False},
        "wake": {"branch_failure": True, "branch_recovery": True, "pr_checks": True},
        "publish": {"auto_push": False, "auto_create_pr": False, "require_confirmation": True},
        "pull_requests": {"max_open": None, "max_per_hour": None, "min_interval_seconds": None},
        "merge": {"enabled": False, "interval_seconds": 600, "max_per_batch": 2},
    }
    docs_options = {
        "trigger": ("before_pr", "ci_only"),
        "mode": ("on_change", "always"),
        "readme": ("auto", "suggest", "off"),
        "guide": ("auto", "suggest", "off"),
        "agents": ("suggest", "off"),
    }
    defaults["documentation"] = {
        "enabled": False, "require_check": False, "paths": ["*"],
        **{key: choices[0] for key, choices in docs_options.items()},
    }
    for section, values in defaults.items():
        options = config.get(section, {})
        allowed = values.keys() | BRANCH_KEYS if section == "watch" else values.keys()
        if not isinstance(options, dict) or options.keys() - allowed:
            raise ValueError(f"Invalid [{section}] in .devflow.toml")
        for key, value in options.items():
            if section == "documentation" and key in docs_options:
                valid = value in docs_options[key]
            elif key == "paths":
                valid = isinstance(value, list) and bool(value) and all(
                    isinstance(pattern, str) and pattern.strip() for pattern in value)
            elif key in BRANCH_KEYS:
                valid = isinstance(value, list) and all(
                    isinstance(v, str) and re.fullmatch(r"[^\s~^:?\[\\\x00-\x1f\x7f]+", v)
                    and not v.startswith(("-", "/")) and not v.endswith(("/", "."))
                    and not any(x in v for x in ("..", "//", "@{")) for v in value)
            elif key == "numbers":
                valid = isinstance(value, list) and all(type(n) is int and n > 0 for n in value)
            elif key == "mode":
                valid = value in ("eager", "interval")
            elif type(values[key]) is bool:
                valid = type(value) is bool
            else:
                valid = type(value) is int and (0 if key == "min_interval_seconds" else 1) <= value <= 2**31 - 1
            if not valid:
                raise ValueError(f"Invalid {section}.{key} in .devflow.toml")
            values[key] = value
    route = config.get("branches", {})
    if "branches" in config:
        if not isinstance(route, dict) or route.keys() not in ({"production"}, {"development", "production"}):
            raise ValueError("Set production and optionally development in [branches] in .devflow.toml")
        for branch in route.values():
            if (not isinstance(branch, str) or not re.fullmatch(r"[\w][\w./-]*", branch)
                    or branch == "HEAD" or branch.startswith("refs/") or branch.endswith((".", "/"))
                    or any(p.startswith(".") or p.endswith(".lock") or not p for p in branch.split("/"))
                    or ".." in branch):
                raise ValueError("Expected literal branch names in [branches] in .devflow.toml")
        if route.get("development") == route["production"]:
            raise ValueError("Use distinct branches in .devflow.toml")
    defaults["branches"] = route
    delivery = config.get("delivery")
    if delivery is not None:
        def text(s):
            return isinstance(s, str) and s.strip() == s and bool(s)

        if (not isinstance(delivery, dict) or delivery.keys() - {"workflow", "jobs", "video_artifact"}
                or not text(delivery.get("workflow"))
                or not re.fullmatch(r"[\w.-]+\.ya?ml", delivery["workflow"])):
            raise ValueError("Set a workflow filename in [delivery] in .devflow.toml")
        jobs = delivery.get("jobs", {})
        if (not isinstance(jobs, dict) or ("jobs" in delivery and not jobs)
                or not all(text(n) and isinstance(labels, list) and all(map(text, labels))
                           for n, labels in jobs.items())
                or ("video_artifact" in delivery and not text(delivery["video_artifact"]))
                or not (jobs or delivery.get("video_artifact"))):
            raise ValueError("Expected named jobs with runner labels or video_artifact in [delivery]")
    upstream = config.get("upstream", {})
    defaults["follow_upstream"] = isinstance(upstream, dict) and upstream.get("enabled") is True
    defaults["delivery"] = delivery
    return defaults


def check_route(route, base, head, same_repo):
    if not route:
        return
    dev, prod = route.get("development"), route["production"]
    if base == (dev or prod):
        return
    if not dev:
        raise ValueError(f"Use --base {prod}.")
    if base == prod and head == dev and same_repo:
        return
    raise ValueError(f"Use --base {dev}. Only a same-repository release with --head {dev} --base {prod} is allowed.")


def pr_options(policy):
    return dict(policy["watch"], merge=policy["merge"]["enabled"], pr_checks=policy["wake"]["pr_checks"], **policy["review"])


def repository(cwd, explicit, words):
    repo = explicit
    for index, word in enumerate(words):
        if word in ("-R", "--repo"):
            repo = words[index + 1] if index + 1 < len(words) else ""
        elif word.startswith(("--repo=", "GH_REPO=")):
            repo = word.split("=", 1)[1]
        elif word.startswith("-R") and len(word) > 2:
            repo = word[2:]
    if repo is None:
        repo = os.environ.get("GH_REPO") or sp.check_output(
            ["git", "remote", "get-url", "origin"], cwd=cwd, text=True, timeout=1).strip()
    if not isinstance(repo, str):
        raise ValueError("Expected a GitHub repository")
    repo = re.sub(r"^(?:(?:https://|ssh://git@)?github\.com/|git@github\.com:)", "", repo)
    repo = repo.removesuffix(".git")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_.-]+", repo):
        raise ValueError("Specify the target GitHub repository with -R OWNER/REPO")
    return repo.lower()


@contextmanager
def locked(path):
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text()) if path.exists() else {}
        yield state
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)


def delay(state, action, policy, now):
    if action == "merge":
        batch = policy["merge"]
        recent = [t for t in state.get("merge", []) if t + batch["interval_seconds"] > now]
        state["merge"] = recent
        if len(recent) >= batch["max_per_batch"]:
            return recent[-batch["max_per_batch"]] + batch["interval_seconds"] - now
        return 0
    rules = policy["pull_requests"]
    interval = rules["min_interval_seconds"] or 0
    recent = [t for t in state.get("create", []) if t + max(3600, interval) > now]
    state["create"] = recent
    wait = max(0, recent[-1] + interval - now) if recent else 0
    count = rules["max_per_hour"]
    if count and len(recent) >= count:
        wait = max(wait, recent[-count] + 3600 - now)
    if wait or not rules["max_open"]:
        return wait
    # None requests a fresh count outside the lock. Keep unconfirmed creates
    # reserved for at least five minutes, even if GitHub is slow to index.
    checked = state.get("checked", 0)
    poll = policy["watch"]["poll_interval_seconds"]
    if not checked or now - state["refreshed"] >= min(poll, 60):
        return None
    pending = sum(t >= checked or now - t < 300 for t in recent)
    if state["open"] + pending >= rules["max_open"]:
        return max(1, state["refreshed"] + poll - now)
    return 0


def count_open(repo):
    owner, name = repo.split("/")
    result = json.loads(sp.check_output([
        "gh", "api", "--hostname", "github.com", "graphql",
        "-f", "query=query($o:String!,$r:String!){repository(owner:$o,name:$r){pullRequests(first:1,states:OPEN){totalCount}}}",
        "-f", "o=" + owner, "-f", "r=" + name], timeout=20))
    count = result["data"]["repository"]["pullRequests"]["totalCount"]
    if result.get("errors") or type(count) is not int or count < 0:
        raise ValueError("Invalid open PR count")
    return count


def pace_dir():
    return Path.home() / ".local/state/codex-rolling-slots/pace"


def ledger(repo):
    return pace_dir() / (hashlib.sha256(repo.lower().encode()).hexdigest() + ".json")


def owner(url):
    repo, number = url.removeprefix("https://github.com/").split("/pull/")
    path = ledger(repo)
    if path.exists():
        state = json.loads(path.read_text())
        return "hold" if number in state.get("holds", {}) else state.get("owners", {}).get(number)


def proof(sha, policy, session):
    return [sha, policy["branches"], policy["delivery"], session]


def record_check(url, sha, policy):
    repo, number = url.removeprefix("https://github.com/").split("/pull/")
    path = ledger(repo)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with locked(path) as state:
        session = os.environ.get("CODEX_THREAD_ID")
        if not session or number in state.get("holds", {}) or state.get("owners", {}).get(number) not in (None, session):
            raise ValueError("Missing session or another follow-up owner")
        if sha is None:
            state.get("verified", {}).pop(number, None)
        else:
            state.setdefault("verified", {})[number] = [time.time(), proof(sha, policy, session)]


def consume_check(state, merge, policy, session):
    number = merge.get("pr_number")
    if not str(number).isdigit() and (state.get("owners") or state.get("holds")):
        raise ValueError("Specify the PR number or URL")
    assigned = state.get("owners", {}).get(number)
    if number in state.get("holds", {}) or (assigned and assigned != session):
        raise ValueError("Follow-up held or owned by another publisher or session")
    if assigned or policy["delivery"]:
        stamp, checked = state.get("verified", {}).pop(number, (0, None))
        if not 0 <= time.time() - stamp < 60 or checked != proof(merge["--match-head-commit"], policy, session):
            raise ValueError("Run pr-merge ready.py for this PR, policy and reviewed SHA first")


def admit(event, action, repo, policy, request=None, merge=None):
    path = ledger(repo)
    directory = path.parent
    dry = event.get("review_only")
    if not dry:
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Dry runs must not change reservations or launch background work.
    snapshot = json.loads(path.read_text()) if dry and path.exists() else {}
    with nullcontext(snapshot) if dry else locked(path) as state:
        now = time.time()
        if merge:
            consume_check(state, merge, policy, event["session_id"])
            if not policy["merge"]["enabled"]:
                return
        if request and request["id"] in state.get("requests", {}):
            raise ValueError("Already admitted. Reconcile the original attempt before retrying.")
        wait = delay(state, action, policy, now)
        if wait == 0:
            state[action].append(now)
            if request:
                state.setdefault("requests", {})[request["id"]] = request
            return
    thread = event["session_id"]
    reason = "Checking open PR capacity" if wait is None else f"PR {action} throttled for {int(wait)+1}s"
    if event.get("review_only") or (wait and not THREAD.fullmatch(thread)):
        raise ValueError(reason + ". Retry later from the parent session.")
    # One waiter per session and operation. Never replay a command or PR body.
    with path.with_suffix(f".{action}-{thread}.wait").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            sp.Popen([sys.executable, "-I", __file__, str(path), repo, action, thread, json.dumps(policy)],
                     pass_fds=(lock.fileno(),), cwd=Path.home(), start_new_session=True,
                     stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    if not THREAD.fullmatch(thread):
        raise ValueError(reason + ". Retry later from the parent session.")
    raise ValueError(reason + ". Continue existing PRs or other work. Wait for the background notice, do not poll.")


def wait_for_capacity(path, repo, action, thread, policy):
    watch = policy["watch"]
    deadline = time.monotonic() + watch["timeout_hours"] * 3600
    while time.monotonic() < deadline:
        with locked(path) as state:
            wait = delay(state, action, policy, time.time())
        if wait is None:
            checked = time.time()
            try:
                count = count_open(repo)
            except (sp.SubprocessError, OSError, ValueError, TypeError, KeyError):
                wait = watch["poll_interval_seconds"]
            else:
                with locked(path) as state:
                    if checked > state.get("checked", 0):
                        state.update(checked=checked, refreshed=time.time(), open=count)
                continue
        if not wait:
            if not THREAD.fullmatch(thread):
                return
            message = (f"PR {action} capacity available for {repo}. Recheck current state and retry only "
                       "previously authorized work still pending. No new permissions. "
                       "For merges use $pr-pilot:pr-merge and verify the reviewed SHA.")
            if wake(thread, message):
                return
            wait = watch["poll_interval_seconds"]
        time.sleep(max(0, min(wait, deadline - time.monotonic())))


def wake(thread, message):
    try:
        sp.run(["codex", "app-server", "daemon", "start"], timeout=15)
    except (sp.SubprocessError, OSError):
        pass
    try:
        sp.run(["codex", "queue", "--thread", thread, "--resume", "--message", message],
               timeout=10, check=True)
        return True
    except (sp.SubprocessError, OSError):
        return False


if __name__ == "__main__":
    os.umask(0o077)
    wait_for_capacity(Path(sys.argv[1]), *sys.argv[2:5], json.loads(sys.argv[5]))
