# Jingyi’s DevFlow

- [Install](GUIDE.md#安装) on request. Leave hook trust to the user.
- When `dispatch.auto_delegate` is true, delegate independent, non-trivial
  tasks to subagents with `$rolling-slots:rolling-slots` where permitted.
- Use [.devflow.toml](.devflow.toml). Track PRs read-only and simulate GitHub in tests.
- Run [tests and benchmarks](GUIDE.md#测试和基准) for source changes.
- [Publish](plugins/pr-pilot/skills/pr-publish/SKILL.md) through PRs only.
  Merge only with explicit authorization, by squash or rebase.
