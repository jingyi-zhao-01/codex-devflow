---
name: arch-diagram
description: Draw or update software architecture diagrams, deployment boundaries, agent workflows, call chains, data flows and repository trees in chat or GitHub documentation. Use for requests such as 画架构图, 画一下调用链 or 更新 README 的架构图. Prefer Unicode text and use D2 with ELK for complex systems. Skip unrelated README edits, code fixes and TUI application development.
---

# Draw the system

Trace one concrete path through the relevant entry point, code and configuration.
Separate what runs on the host, in a sandbox and on external services. Check
the selected revision and deployment defaults before drawing a feature as live.
Label proposals and optional paths. Omit secrets and private endpoint details.

Follow the requested format. Use Mermaid only on explicit request.
Answer inline for a discussion. Edit files when the task calls for it.

## Start with Unicode

For a tree, pipeline or small system, use a fenced `text` block. Put the
main flow top to bottom or left to right. Nest components inside their
execution boundary. Keep external services outside. Label arrows only
where the direction alone leaves the relationship unclear.

```text
       GitHub PR
           │
           ▼
┌──────────────────────┐
│ Linux worker         │
│  Agent ──────────────┼──▶ Model API
│    │                 │
│    ▼                 │
│  Sandbox             │
└──────────┬───────────┘
           ▼
       Run files
```

Use spaces and single-line box characters. Aim for 80 display columns.
Allow two cells for wide characters. Avoid emoji inside aligned labels.
For boxed diagrams, pipe just the diagram body to
`python3 scripts/validate.py` relative to this skill directory. Check
the rendered text for arrow direction, wrapping and unintended crossings.
The script checks rectangular frames and arrow stems, not the meaning of edges.

## Switch to D2 for dense relationships

When nested services, shared dependencies or return paths force repeated
crossings or excessive width, use D2 with ELK. Split independent views
if a single diagram still hides the main path. Keep the repository's
palette and typography consistent. Otherwise use neutral containers,
one accent for the main path and a consistent line weight.

Keep editable source next to the SVG. Follow the project's existing paths
and render command when available. For a new diagram, run these commands in its directory.

```sh
d2 fmt architecture.d2
d2 --layout elk --pad 24 architecture.d2 architecture.svg
```

Open the SVG at its intended width. Fix clipped labels, overlapping arrows
and illegible text, then render again. Embed the SVG with descriptive alt
text and link the source in Markdown. For chat, use temporary files.
If D2 is unavailable, provide the source and state which render checks remain.
