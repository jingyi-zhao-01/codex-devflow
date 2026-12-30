"""Local protocol for a trusted publisher. Never execute publisher input."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

skills = Path(__file__).resolve().parents[2]
watch = runpy.run_path(str(skills / "pr-watch/scripts/async_pr.py"))
ready = runpy.run_path(str(skills / "pr-merge/scripts/ready.py"))
pace = watch["pace"]


def publish(action, data):
    publisher = os.environ.get("DEVFLOW_PUBLISHER", "")
    session = os.environ.get("CODEX_THREAD_ID", "")
    if not re.fullmatch(r"[\w.-]{1,64}", publisher) or not pace["THREAD"].fullmatch(session):
        raise ValueError("Set DEVFLOW_PUBLISHER and CODEX_THREAD_ID in the trusted caller")
    required = {"id", "repo", "head", "base", "sha", "owner"}
    if action == "report":
        required.add("url")
    if (action not in ("admit", "report") or not isinstance(data, dict)
            or not required <= data.keys() <= required | {"hold", "plan"}
            or not all(isinstance(data[k], str) and data[k].strip() for k in required)
            or not re.fullmatch(r"[\w.-]{1,96}", data["id"])
            or not re.fullmatch(r"[0-9a-f]{40}", data["sha"])
            or data["owner"] not in ("publisher", "pr-pilot") or type(data.get("hold", False)) is not bool
            or data.get("plan", "create") not in ("create", "batch", "defer")
            or action == "report" and data.get("plan", "create") != "create"):
        raise ValueError("Invalid publisher request")
    repo = pace["repository"](None, None, [])
    if data["repo"].lower() != repo:
        raise ValueError("Repository mismatch")
    policy = pace["settings"]()
    pace["check_route"](policy["branches"], data["base"], data["head"], True)
    request = dict(id=publisher + "/" + data["id"], head=data["head"], base=data["base"],
                   sha=data["sha"], owner=data["owner"], session=session)
    if action == "admit":
        if data.get("hold"):
            return "hold"
        if data.get("plan", "create") != "create":
            return data["plan"]
        pace["admit"]({"session_id": session}, "create", repo, policy, request)
        return "admitted"

    url = data["url"]
    match = watch["URL"].fullmatch(url)
    if not match or match[1].lower() != repo:
        raise ValueError("Unexpected PR URL")
    path = pace["ledger"](repo)
    prior = json.loads(path.read_text()).get("requests", {}).get(request["id"]) if path.exists() else None
    if not prior or prior.pop("number", match[2]) != match[2] or prior != request:
        raise ValueError("Missing or mismatched admission")
    pr = ready["fetch"](url)
    if (pr["state"] != "OPEN" or pr["isCrossRepository"] is not False
            or (pr["headRefOid"], pr["headRefName"], pr["baseRefName"]) != (data["sha"], data["head"], data["base"])):
        raise ValueError("Live PR does not match admission")
    # Verify remotely before locking. Concurrent reports can claim follow-up only once.
    with pace["locked"](path) as state:
        number = match[2]
        saved = state["requests"][request["id"]]
        if saved.get("number", number) != number:
            raise ValueError("Admission already used for another PR")
        saved["number"] = number
        owners = state.setdefault("owners", {})
        if data.get("hold") or ready["hold"](pr):
            state.setdefault("holds", {}).setdefault(number, request["id"])
            state.get("verified", {}).pop(number, None)
            return "hold"
        if state.get("holds", {}).get(number) == request["id"]:
            del state["holds"][number]
        if number in state.get("holds", {}):
            return "hold"
        if number in owners:
            return "existing"
        subscribers = watch["status_path"](url).with_suffix(".threads")
        cutoff = time.time() - policy["watch"]["timeout_hours"] * 3600
        existing = [p for p in subscribers.glob("*") if pace["THREAD"].fullmatch(p.name)
                    and p.stat().st_mtime > cutoff]
        if existing:
            owners[number] = min(existing, key=lambda p: p.stat().st_mtime).name
            return "existing"
        if data["owner"] == "publisher":
            owners[number] = "publisher"
            return "publisher"
        watch["listen"](url, session, claiming=True)
        owners[number] = session
        return "tracking"


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps({"decision": publish(sys.argv[1], json.load(sys.stdin))}))
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError, AttributeError) as error:
        print(json.dumps({"decision": "blocked", "reason": str(error)}))
        sys.exit(1)
