"""Compare the two shipped hook paths. All sessions use disposable local data."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
plugin = root / "plugins/rolling-slots"
scripts = plugin / "skills/rolling-slots/scripts"
binary = Path(os.environ.get("ROLLING_TEST_BIN", root / "native/target/release/rolling-hook")).resolve()
count = int(sys.argv[1]) if len(sys.argv) > 1 else 30
results = {}
pilot = root / "plugins/pr-pilot"
pr_binary = Path(os.environ.get("PR_TEST_BIN", binary.with_name("pr-hook"))).resolve()
tool = ["sh", str(scripts / "tool-hook")]
gate = ["python3", "-IS", str(scripts / "gate")]


def run(cmd, payload):
    return subprocess.run(cmd, input=payload, check=True, capture_output=True).stdout


def compare(label, original, events, setup=lambda: None, *, pr=False):
    source, engine = (pilot, pr_binary) if pr else (plugin, binary)
    hooks = json.loads((source / "hooks/hooks.json").read_text())["hooks"]
    os.environ["PLUGIN_ROOT"] = str(Path(temp) / "plugins" / source.name)
    native = [str(engine)]
    results[label] = {}
    data = [json.dumps({"session_id": "bench", **event}).encode() for event in events]
    configured = [["sh", "-c", hooks[e["hook_event_name"]][0]["hooks"][0]["command"]] for e in events]
    old = [["sh", "-c", 'exec "$@"', "bench", *cmd] for cmd in original]
    for mode, cmds in (("old", old), ("rust", configured), ("direct", [native] * len(data))):
        samples = []
        for _ in range(count + 1):
            setup()
            start = time.perf_counter_ns()
            outputs = [run(c, p) for c, p in zip(cmds, data)]
            samples.append((time.perf_counter_ns() - start) / 1e6)
            if label in ("shell pre + post", "idle prompt", "slots shell pre"):
                assert not any(outputs)
            if label == "slots prompt":
                assert b"$rolling-slots:rolling-slots" in outputs[0]
            if label.startswith("refill"):
                assert b"job 3," in outputs[0] and json.loads(path.read_text())["jobs"]["3"]["worker"] == "a"
            if label.startswith("claim"):
                assert b"updatedInput" in outputs[0]
        samples = sorted(samples[1:])
        median = statistics.median(samples)
        p95 = samples[(95 * count - 1) // 100]
        results[label][mode] = {"median_ms": median, "p95_ms": p95}
        print(f"{label:18} {mode:6} median {median:7.3f} ms  p95 {p95:7.3f} ms", flush=True)


with tempfile.TemporaryDirectory() as temp:
    for source, engine, name in ((plugin, binary, "rolling-hook"), (pilot, pr_binary, "pr-hook")):
        installed = Path(temp) / "plugins" / source.name
        installed.mkdir(parents=True)
        (installed / name).symlink_to(engine)
        (installed / "skills").symlink_to(source / "skills", target_is_directory=True)
    os.environ.update(HOME=temp, CODEX_HOME=temp, PLUGIN_DATA=temp)
    Path(temp, "config.toml").write_text("[agents]\nmax_concurrent_threads_per_session=3\n")
    path = Path(temp, "rolling-slots/bench.json")
    path.parent.mkdir()
    pr_tool = ["sh", str(pilot / "skills/pr-watch/scripts/tool-hook")]
    prompt = dict(hook_event_name="UserPromptSubmit", session_id="00000000-0000-4000-8000-000000000001",
                  cwd=temp, prompt="Hello")
    compare("idle prompt", [pr_tool], [prompt], pr=True)
    shell = dict(tool_name="Bash", tool_input=dict(command="git status"))
    compare("shell pre + post", [pr_tool, pr_tool], [dict(shell, hook_event_name=k) for k in ("PreToolUse", "PostToolUse")], pr=True)
    compare("slots shell pre", [tool], [dict(shell, hook_event_name="PreToolUse")])
    Path(temp, ".devflow.toml").write_text("[dispatch]\nauto_delegate=true\n")
    compare("slots prompt", [gate], [prompt])
    for n in (20, 1000):
        jobs = {str(i): dict(id=str(i), stage="task", prompt="check " + str(i)) for i in range(n)}
        for i, worker in enumerate("abc"):
            jobs[str(i)].update(worker=worker, author=worker)
        state = dict(workers={w: dict(agent=w) for w in "abc"}, jobs=jobs)
        before = json.dumps(state)
        compare(f"refill {n}", [gate], [dict(hook_event_name="SubagentStop", agent_id="a")], lambda: path.write_text(before))
        jobs["0"] = dict(id="0", stage="done", author="a")
        idle = json.dumps(state)
        compare(f"claim {n}", [tool], [dict(hook_event_name="PreToolUse", tool_name="followup_task",
                tool_use_id="next", tool_input=dict(target="a", message="[]"))], lambda: path.write_text(idle))

if len(sys.argv) > 2:
    files = [root / "AGENTS.md", *sorted((root / "plugins").glob("*/skills/*/SKILL.md"))]
    sizes = {str(f.relative_to(root)): f.stat().st_size for f in files}
    report = dict(samples=count, commit=os.getenv("GITHUB_SHA"), results=results, instruction_bytes=sizes)
    Path(sys.argv[2]).write_text(json.dumps(report, indent=2) + "\n")
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as out:
            print(f"### Hook latency in ms · median / p95 · {count} samples\n", file=out)
            print("| Scenario | Python | Rust | Direct | Median speedup |", file=out)
            print("|---|---:|---:|---:|---:|", file=out)
            for label, modes in results.items():
                times = " | ".join(f"{m['median_ms']:.3f} / {m['p95_ms']:.3f}" for m in modes.values())
                ratio = modes["old"]["median_ms"] / modes["rust"]["median_ms"]
                print(f"| {label} | {times} | {ratio:.2f}× |", file=out)
            print("\n### Instruction files (bytes on disk)\n", file=out)
            for name, size in sizes.items():
                print(f"- `{name}` {size} B", file=out)
    for label, modes in results.items():
        if label.startswith(("refill", "claim")) and modes["rust"]["median_ms"] >= modes["old"]["median_ms"]:
            sys.exit(f"{label} failed the Rust speedup check")
