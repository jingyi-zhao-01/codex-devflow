//! Native hook for frequent events. The existing gate owns recovery.
mod schedule;
use anyhow::{Context, Result, ensure};
use schedule::State;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    env,
    fs::{self, File},
    io::{self, Read, Write},
    os::unix::fs::{DirBuilderExt, OpenOptionsExt},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::{SystemTime, UNIX_EPOCH},
};

#[derive(Default, Deserialize)]
struct Config {
    #[serde(default)]
    agents: Agents,
}
#[derive(Default, Deserialize)]
struct Agents {
    enabled: Option<bool>,
    max_concurrent_threads_per_session: Option<usize>,
    max_threads: Option<usize>,
}

#[derive(Deserialize)]
struct Project {
    #[serde(default)]
    dispatch: Dispatch,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "kebab-case")]
enum DispatchMode {
    #[default]
    OptIn,
    Enforced,
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Dispatch {
    #[serde(default)]
    mode: DispatchMode,
    slots: Option<usize>,
    #[serde(default)]
    fresh_reviewer: bool,
    #[serde(default)]
    auto_delegate: bool,
}

fn agent_limit(home: &Path) -> Result<usize> {
    let config: Config = match fs::read_to_string(home.join("config.toml")) {
        Ok(text) => toml::from_str(&text)
            .map_err(|_| anyhow::anyhow!("Cannot read agents configuration"))?,
        Err(e) if e.kind() == io::ErrorKind::NotFound => Config::default(),
        Err(e) => return Err(e.into()),
    };
    let a = config.agents;
    let n = a
        .max_concurrent_threads_per_session
        .or(a.max_threads)
        .unwrap_or(3);
    Ok(if a.enabled.unwrap_or(true) { n } else { 0 })
}

fn dispatch_policy(home: &Path, cwd: Option<&Path>) -> Result<(usize, bool)> {
    let n = agent_limit(home)?;
    ensure!(
        n > 0,
        "Rolling slots needs enabled agents and a positive worker limit"
    );
    let project = project_dispatch(cwd)?;
    let slots = project.slots.unwrap_or(n);
    ensure!(slots > 0, "dispatch.slots must be a positive integer");
    Ok((n.min(slots), project.fresh_reviewer))
}

fn project_dispatch(cwd: Option<&Path>) -> Result<Dispatch> {
    let start = match cwd {
        Some(path) => path.to_path_buf(),
        None => env::current_dir()?,
    };
    for dir in start.ancestors() {
        match fs::read_to_string(dir.join(".devflow.toml")) {
            Ok(text) => {
                let project: Project = toml::from_str(&text)
                    .map_err(|_| anyhow::anyhow!("Invalid .devflow.toml or [dispatch] settings"))?;
                return Ok(project.dispatch);
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => (),
            Err(e) => return Err(e.into()),
        }
        if dir.join(".git").try_exists()? {
            break;
        }
    }
    Ok(Dispatch::default())
}

enum Outcome {
    Python,
    Skip,
    Reply(Value),
}
use Outcome::*;

// Borrow potentially large tool output. Only a new worker identity needs decoding.
#[derive(Deserialize)]
struct Event<'a> {
    hook_event_name: String,
    session_id: String,
    cwd: Option<PathBuf>,
    tool_name: Option<String>,
    tool_use_id: Option<String>,
    agent_id: Option<String>,
    #[serde(default)]
    tool_input: Value,
    #[serde(borrow)]
    tool_response: Option<&'a serde_json::value::RawValue>,
    #[serde(default)]
    review_only: bool,
}

fn handle(e: &Event, kind: &str) -> Result<Outcome> {
    let raw = e.tool_name.as_deref().unwrap_or_default();
    let tool = ["multi_agent_v1", "multi_agent_v2", "collaboration"]
        .iter()
        .find_map(|prefix| raw.strip_prefix(prefix))
        .unwrap_or(raw)
        .trim_start_matches(['.', '_']);
    let args = &e.tool_input;
    let agent = e.agent_id.as_deref();
    let dispatch = matches!(tool, "spawn_agent" | "followup_task" | "send_input");
    let pre = kind == "PreToolUse";
    let post = kind == "PostToolUse";
    let session = e.session_id.as_str();
    ensure!(
        !session.is_empty()
            && session
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b)),
        "Invalid Codex session"
    );
    let home = PathBuf::from(env::var_os("HOME").context("No home directory")?);
    let codex = env::var_os("CODEX_HOME")
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(|| home.join(".codex"));
    if kind == "UserPromptSubmit" {
        if agent.is_some()
            || e.review_only
            || !project_dispatch(e.cwd.as_deref())?.auto_delegate
            || agent_limit(&codex)? == 0
        {
            return Ok(Skip);
        }
        return Ok(Reply(json!({"hookSpecificOutput": {
            "hookEventName": kind,
            "additionalContext": concat!(
                "When permitted, use $rolling-slots:rolling-slots to delegate independent, ",
                "non-trivial tasks together. Keep simple or sequential work local."
            )
        }})));
    }
    let folder = env::var_os("PLUGIN_DATA")
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(|| codex.clone())
        .join("rolling-slots");
    let base = folder.join(session);
    if pre || post {
        if matches!(
            tool,
            "interrupt_agent"
                | "stop_agent"
                | "close_agent"
                | "resume_agent"
                | "spawn_agents_on_csv"
                | "send_message"
        ) {
            return Ok(Python);
        }
        if !dispatch {
            if post || agent.is_some() || tool == "list_agents" {
                return Ok(Skip);
            }
            if !base.with_extension("pending").try_exists()? {
                return Ok(Skip);
            }
        }
    } else if !matches!(kind, "SubagentStart" | "SubagentStop" | "Stop") {
        return Ok(Python);
    }

    let path = base.with_extension("json");
    let message = args["message"].as_str().unwrap_or_default();
    if !path.try_exists()? {
        if !pre || !dispatch {
            return Ok(Skip);
        }
        let batch = tool == "spawn_agent"
            && message
                .trim_start()
                .strip_prefix('[')
                .is_some_and(|m| m.trim_start().starts_with(['{', ']']));
        if !batch {
            ensure!(
                matches!(
                    project_dispatch(e.cwd.as_deref())?.mode,
                    DispatchMode::OptIn
                ),
                r#"Use spawn_agent with message as JSON text [{{"id":"T1","stage":"task","prompt":"scope and checks"}}]. Submit all ready tasks together."#
            );
            return Ok(Skip);
        }
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(&folder)?;
    }
    let lock = File::options()
        .append(true)
        .create(true)
        .mode(0o600)
        .open(base.with_extension("lock"))?;
    lock.lock()?;
    let mut state: State = match fs::read(&path) {
        Ok(bytes) => serde_json::from_slice(&bytes)?,
        Err(e) if e.kind() == io::ErrorKind::NotFound => State::default(),
        Err(e) => return Err(e.into()),
    };
    let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs_f64();
    // Return to the reference recovery path before mutating any state.
    if state
        .workers
        .values()
        .any(|w| w["time"].as_f64().is_some_and(|t| now - t > 30.))
    {
        return Ok(Python);
    }
    let worker = state.identify(agent);
    let call = e.tool_use_id.as_deref();
    let result = match kind {
        "SubagentStart" => {
            if worker.is_some() || agent.is_none() {
                return Ok(Skip);
            }
            let Some(w) = state
                .workers
                .values_mut()
                .find(|w| w.get("spawn").is_some() && w.get("agent").is_none())
            else {
                return Ok(Skip);
            };
            w["agent"] = json!(agent);
            let rec = w.as_object_mut().context("Bad reservation")?;
            rec.remove("spawn");
            rec.remove("time");
            Skip
        }
        "PostToolUse" => {
            let Some(w) = state
                .workers
                .values_mut()
                .find(|w| call.is_some() && w["call"].as_str() == call)
            else {
                return Ok(Skip);
            };
            let rec = w.as_object_mut().context("Bad reservation")?;
            rec.remove("call");
            if tool == "spawn_agent" {
                let raw: Value = serde_json::from_str(
                    e.tool_response.context("Missing worker response")?.get(),
                )?;
                let mut response = &raw;
                let decoded: Value;
                if let Some(s) = response.as_str() {
                    decoded = serde_json::from_str(s)?;
                    response = &decoded
                }
                if let Some(id) = response["agent_id"].as_str().filter(|s| !s.is_empty()) {
                    rec.insert("agent".into(), json!(id));
                    rec.remove("spawn");
                }
                if let Some(name) = response["task_name"].as_str() {
                    rec.insert("path".into(), json!(name));
                }
            }
            if rec.contains_key("agent") {
                rec.remove("time");
            }
            match state.next(dispatch_policy(&codex, e.cwd.as_deref())?, None)? {
                Some((w, _)) => Reply(
                    json!({"hookSpecificOutput":{"hookEventName":kind,"additionalContext":state.needed(w,false)}}),
                ),
                None => Skip,
            }
        }
        "SubagentStop" => {
            let Some(w) = worker else { return Ok(Skip) };
            let (name, rec) = state.workers.get_index_mut(w).unwrap();
            let Some(job) = state
                .jobs
                .values_mut()
                .find(|j| j.worker.as_ref() == Some(name))
            else {
                return Ok(Skip);
            };
            let rec = rec.as_object_mut().context("Bad worker")?;
            rec.remove("call");
            rec.remove("time");
            job.worker = None;
            job.prompt = None;
            job.stage = "done".into();
            if name.starts_with("review_") {
                rec.clear();
            }
            match state.next(dispatch_policy(&codex, e.cwd.as_deref())?, Some(w))? {
                Some((w, j)) => Reply(
                    json!({"decision":"block","reason":state.claim(w,j)+"\nInclude prior job results from this turn in your final handoff."}),
                ),
                None => Skip,
            }
        }
        "Stop" => {
            let reason = if let Some((w, _)) =
                state.next(dispatch_policy(&codex, e.cwd.as_deref())?, None)?
            {
                state.needed(w, false)
            } else if state.jobs.values().any(|j| j.worker.is_some()) {
                "A rolling job is still running. Check native agent status and wait or interrupt if blocked.".into()
            } else {
                return Ok(Skip);
            };
            return Ok(Reply(json!({"decision":"block","reason":reason})));
        }
        _ if !dispatch => {
            if let Some((w, _)) = state.next(dispatch_policy(&codex, e.cwd.as_deref())?, None)? {
                anyhow::bail!("{}", state.needed(w, false))
            }
            return Ok(Skip);
        }
        _ => {
            ensure!(agent.is_none(), "Only the parent dispatches workers.");
            ensure!(
                args.get("items").is_none() && !args["interrupt"].as_bool().unwrap_or(false),
                "Use a JSON array in message."
            );
            state.enqueue(message)?;
            let (w, j) = state
                .next(dispatch_policy(&codex, e.cwd.as_deref())?, None)?
                .context(
                    "No eligible free worker. Wait for completion or use a different reviewer.",
                )?;
            if tool == "spawn_agent" {
                ensure!(
                    state.workers[w].get("agent").is_none(),
                    "{}",
                    state.needed(w, true)
                );
                ensure!(
                    !state.workers.values().any(|r| r.get("spawn").is_some()),
                    "Await SubagentStart before another spawn. Retry this request."
                );
                if let Some(name) = args["task_name"].as_str() {
                    ensure!(
                        state.identify(Some(name)).is_none(),
                        "Choose a fresh task_name."
                    );
                    state.workers[w]["name"] = json!(name);
                }
                state.workers[w]["spawn"] = json!(true);
            } else {
                let target = args["target"].as_str().or(args["id"].as_str());
                ensure!(
                    state.workers[w].get("agent").is_some() && state.identify(target) == Some(w),
                    "{}",
                    state.needed(w, true)
                );
            }
            state.workers[w]["call"] = json!(call.context("Missing call ID")?);
            state.workers[w]["time"] = json!(now);
            let mut updated = args.clone();
            if state.workers.get_index(w).unwrap().0.starts_with("review_") {
                updated["fork_turns"] = json!("none");
            }
            updated["message"] = json!(state.claim(w, j));
            Reply(
                json!({"hookSpecificOutput":{"hookEventName":kind,"permissionDecision":"allow","updatedInput":updated}}),
            )
        }
    };
    if !e.review_only {
        let mut tmp = tempfile::NamedTempFile::new_in(&folder)?;
        tmp.write_all(&serde_json::to_vec(&state)?)?;
        let hint = base.with_extension("pending");
        if state.pending() {
            File::options()
                .create(true)
                .append(true)
                .mode(0o600)
                .open(&hint)?;
        } else if let Err(err) = fs::remove_file(&hint)
            && err.kind() != io::ErrorKind::NotFound
        {
            return Err(err.into());
        }
        tmp.persist(path)?;
    }
    Ok(result)
}

fn main() -> Result<()> {
    if env::args_os().nth(1).is_some_and(|arg| arg == "--version") {
        println!("rolling-hook {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let mut bytes = vec![];
    io::stdin().read_to_end(&mut bytes)?;
    let event: Event = serde_json::from_slice(&bytes)?;
    let kind = event.hook_event_name.as_str();
    match handle(&event, kind) {
        Ok(Python) => {
            let gate = PathBuf::from(env::var_os("PLUGIN_ROOT").context("Missing plugin root")?)
                .join("skills/rolling-slots/scripts/gate");
            let mut child = Command::new("python3")
                .arg("-IS")
                .arg(gate)
                .stdin(Stdio::piped())
                .spawn()?;
            child.stdin.take().unwrap().write_all(&bytes)?;
            std::process::exit(child.wait()?.code().unwrap_or(1));
        }
        Ok(Reply(v)) => println!("{v}"),
        Ok(Skip) => {}
        Err(err) if kind == "PreToolUse" => println!(
            "{}",
            json!({"hookSpecificOutput":{"hookEventName":kind,"permissionDecision":"deny","permissionDecisionReason":format!("rolling-slots: {err}")}})
        ),
        Err(err) => return Err(err),
    }
    Ok(())
}
