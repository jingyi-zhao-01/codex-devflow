# Jingyi’s DevFlow

- On installation requests, follow [the guide](GUIDE.md#安装). Keep the directory,
  report the selected engines and any worker cap, and leave hook trust to the user.
- Use this repo's [.devflow.toml](.devflow.toml) for dispatch and PR pacing.
  Leave CI and capacity waits to PR Pilot. Keep workers free for ready work.
- Keep PR tracking read-only. Use simulated GitHub events in tests.
- For source changes run the [test and benchmark commands](GUIDE.md#测试和基准).
- Deliver authorized changes via [pr-publish](plugins/pr-pilot/skills/pr-publish/SKILL.md).
  Never push to main. Verify the remote PR head or report local-only work.
  Only squash or rebase an explicitly authorized merge.
