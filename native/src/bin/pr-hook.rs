//! Avoid starting Python when a tool event cannot affect a PR.
use anyhow::{Context, Result};
use serde::Deserialize;
use serde_json::Value;
use std::{
    env, fs,
    io::{self, Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
};

fn project_config(cwd: &Path) -> bool {
    for dir in cwd.ancestors() {
        if dir.join(".devflow.toml").is_file() {
            return true;
        }
        if dir.join(".git").exists() {
            break;
        }
    }
    false
}

fn changed(dir: &Path, home: &Path) -> bool {
    let Ok(entries) = fs::read_dir(dir) else {
        return false;
    };
    let root = home.join(".local/state/codex-rolling-slots");
    for entry in entries.flatten() {
        let p = entry.path();
        if p.extension().is_some_and(|e| e == "watch") {
            let file = root.join(p.file_name().unwrap()).with_extension("json");
            if file.metadata().and_then(|v| v.modified()).ok()
                > p.metadata().and_then(|v| v.modified()).ok()
            {
                return true;
            }
        }
    }
    false
}

#[derive(Deserialize)]
struct Event {
    session_id: String,
    hook_event_name: String,
    cwd: Option<PathBuf>,
    tool_name: Option<String>,
    #[serde(default)]
    tool_input: Value,
}

fn main() -> Result<()> {
    if env::args_os().nth(1).is_some_and(|arg| arg == "--version") {
        println!("pr-hook {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let mut bytes = vec![];
    io::stdin().read_to_end(&mut bytes)?;
    let e: Event = serde_json::from_slice(&bytes)?;
    let cmd = e
        .tool_input
        .get("cmd")
        .or_else(|| e.tool_input.get("command"));
    let prompt = e.hook_event_name == "UserPromptSubmit"
        && e.session_id.len() == 36
        && e.cwd.as_deref().is_none_or(project_config);
    let wrapped = matches!(e.tool_name.as_deref(), Some("exec" | "functions.exec"))
        && e.hook_event_name == "PostToolUse"
        && [&e.tool_input, &e.tool_input["code"], &e.tool_input["input"]]
            .iter()
            .filter_map(|v| v.as_str())
            .any(|s| s.contains("create_pull_request"));
    let relevant = prompt
        || wrapped
        || e.tool_name.as_deref().is_some_and(|s| {
            s.ends_with("create_pull_request")
                || s.ends_with("update_pull_request")
                || s.ends_with("merge_pull_request")
        })
        || cmd.is_some_and(|v| {
            v.as_str()
                .is_none_or(|s| s.contains("gh") || s.contains("pr-watch"))
        });
    if !relevant {
        if e.hook_event_name == "PreToolUse" {
            return Ok(());
        }
        anyhow::ensure!(
            !e.session_id.is_empty()
                && e.session_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b)),
            "Invalid session"
        );
        let home = PathBuf::from(env::var_os("HOME").context("No home directory")?);
        let dir = ["PLUGIN_DATA", "CODEX_HOME"]
            .iter()
            .find_map(|k| env::var_os(k).filter(|s| !s.is_empty()))
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join(".codex"))
            .join("pr-pilot")
            .join(e.session_id + ".prs");
        if !dir.try_exists()? || (e.hook_event_name == "PostToolUse" && !changed(&dir, &home)) {
            return Ok(());
        }
    }
    let script = PathBuf::from(env::var_os("PLUGIN_ROOT").context("Missing plugin root")?)
        .join("skills/pr-watch/scripts/async_pr.py");
    let mut child = Command::new("python3")
        .arg("-IS")
        .arg(script)
        .stdin(Stdio::piped())
        .spawn()?;
    child.stdin.take().unwrap().write_all(&bytes)?;
    std::process::exit(child.wait()?.code().unwrap_or(1));
}
