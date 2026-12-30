// Keep the Python gate's ordered snapshot format so upgrades can resume live work.
use anyhow::{Result, ensure};
use indexmap::IndexMap;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
pub struct State {
    pub workers: IndexMap<String, Value>,
    pub jobs: IndexMap<String, Job>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Job {
    pub id: String,
    pub stage: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub author: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub worker: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub prompt: Option<String>,
}

impl State {
    pub fn enqueue(&mut self, message: &str) -> Result<()> {
        let batch: Vec<Value> = serde_json::from_str(message)?;
        for item in batch {
            ensure!(
                item.get("worker").is_none(),
                "Worker assignment is automatic"
            );
            let named_author = item.get("author").is_some();
            let mut job: Job = serde_json::from_value(item)?;
            let id = &job.id;
            ensure!(
                (1..=96).contains(&id.len())
                    && id
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b)),
                "Invalid job ID"
            );
            ensure!(
                job.prompt
                    .as_ref()
                    .is_some_and(|p| !p.is_empty() && p.trim() == p),
                "Expected a nonempty prompt without surrounding whitespace"
            );
            let old = self.jobs.get(id);
            ensure!(
                old.is_none_or(|j| matches!(j.stage.as_str(), "done" | "blocked")),
                "{id} is already queued or running."
            );
            match (job.stage.as_str(), old) {
                ("task", None) => ensure!(!named_author, "Workers own their assigned tasks."),
                ("review", None) => ensure!(
                    job.author.as_deref() == Some("root"),
                    "Only a new parent review can specify author=root."
                ),
                ("review" | "fix", Some(previous)) => {
                    ensure!(
                        !named_author,
                        "The original author is recorded automatically."
                    );
                    ensure!(
                        job.stage != "fix" || previous.author.as_deref() != Some("root"),
                        "Parent must fix its own work."
                    );
                    job.author.clone_from(&previous.author);
                }
                _ => anyhow::bail!(
                    "Use new IDs for tasks and the original ID for review or fix. PR and CI waits stay with the parent."
                ),
            }
            self.jobs.insert(id.clone(), job);
        }
        Ok(())
    }

    pub fn identify(&self, target: Option<&str>) -> Option<usize> {
        let t = target.filter(|s| !s.is_empty())?;
        self.workers.values().position(|w| {
            ["agent", "path", "name"]
                .iter()
                .any(|k| w[k].as_str() == Some(t))
        })
    }

    pub fn pending(&self) -> bool {
        let mut active = 0;
        let mut waiting = false;
        for job in self.jobs.values() {
            active += usize::from(job.worker.is_some());
            waiting |=
                job.worker.is_none() && matches!(job.stage.as_str(), "fix" | "review" | "task");
        }
        waiting && active < self.workers.len()
    }

    // Only the first claim is consumed. A returning worker needs its own claim
    // even if another worker is first in priority order.
    pub fn next(
        &mut self,
        (limit, fresh): (usize, bool),
        returning: Option<usize>,
    ) -> Result<Option<(usize, usize)>> {
        let developers = self
            .workers
            .keys()
            .filter(|w| !w.starts_with("review_"))
            .count();
        let fresh = fresh || developers != self.workers.len();
        for n in developers..limit.min(self.jobs.len() + 1) {
            let name = if n < 26 {
                ((b'a' + n as u8) as char).to_string()
            } else {
                format!("slot{}", n + 1)
            };
            self.workers.insert(name, json!({}));
        }
        if fresh {
            let reviews = self.jobs.values().filter(|j| j.stage == "review").count();
            for n in 0..limit.min(reviews) {
                self.workers
                    .entry(format!("review_{n}"))
                    .or_insert_with(|| json!({}));
            }
            if let Some(w) = returning
                && self.workers.get_index(w).unwrap().0.starts_with("review_")
            {
                return Ok(None);
            }
        }
        let mut busy = vec![false; self.workers.len()];
        let mut capacity = limit;
        for job in self.jobs.values() {
            if let Some(name) = &job.worker {
                let idx = self
                    .workers
                    .get_index_of(name)
                    .ok_or_else(|| anyhow::anyhow!("Unknown worker"))?;
                ensure!(!busy[idx], "Duplicate worker reservation");
                busy[idx] = true;
                capacity = capacity.saturating_sub(1);
            }
        }
        if capacity == 0 {
            return Ok(None);
        }
        let mut idle: Vec<_> = (0..busy.len()).filter(|&i| !busy[i]).collect();
        idle.sort_by_key(|&i| (Some(i) != returning, self.workers[i].get("agent").is_none()));
        if idle.is_empty() {
            return Ok(None);
        }
        let mut seen = vec![false; busy.len()];
        let mut assigned = IndexMap::<usize, usize>::new();
        'priority: for stage in ["fix", "review", "task"] {
            for (i, j) in self.jobs.values().enumerate() {
                if j.stage != stage || j.worker.is_some() {
                    continue;
                }
                seen.fill(false);
                self.place(i, &idle, &mut assigned, &mut seen, fresh);
                if assigned.len() >= capacity.min(idle.len()) {
                    break 'priority;
                }
            }
        }
        Ok(match returning {
            Some(w) => assigned.get(&w).map(|&j| (w, j)),
            None => assigned.first().map(|(&w, &j)| (w, j)),
        })
    }

    // Try unused workers first, then rematch a reviewer if the next job needs their slot.
    fn place(
        &self,
        j: usize,
        idle: &[usize],
        assigned: &mut IndexMap<usize, usize>,
        seen: &mut [bool],
        fresh: bool,
    ) -> bool {
        let job = &self.jobs[j];
        for occupied in [false, true] {
            for &w in idle {
                if seen[w] || assigned.contains_key(&w) != occupied {
                    continue;
                }
                let name = self.workers.get_index(w).unwrap().0;
                if fresh && (job.stage == "review") != name.starts_with("review_") {
                    continue;
                }
                if let Some(author) = &job.author
                    && (job.stage == "review") == (name == author)
                {
                    continue;
                }
                seen[w] = true;
                if !occupied || self.place(assigned[&w], idle, assigned, seen, fresh) {
                    assigned.insert(w, j);
                    return true;
                }
            }
        }
        false
    }

    pub fn claim(&mut self, w: usize, j: usize) -> String {
        let name = self.workers.get_index(w).unwrap().0;
        let job = &mut self.jobs[j];
        job.worker = Some(name.clone());
        job.author.get_or_insert_with(|| name.clone());
        let mode = if job.stage == "review" {
            "Read-only independent review"
        } else {
            &job.stage
        };
        format!(
            "Rolling slot {name}, job {}, {mode}. Only this assignment. No delegation, PR creation or CI waiting. Return results to the parent.\n{}",
            job.id,
            job.prompt.as_deref().unwrap_or_default()
        )
    }

    pub fn needed(&self, w: usize, retry: bool) -> String {
        let action = match self.workers[w]["agent"].as_str() {
            Some(agent) => format!("followup_task or send_input to {agent}"),
            None => "spawn_agent with a fresh task_name if required".into(),
        };
        if retry {
            format!("Request declined. Retry the same batch via {action}.")
        } else {
            format!(
                "Rolling slots has ready work. Call {action} with message \"[]\" now. Do not resubmit jobs."
            )
        }
    }
}
