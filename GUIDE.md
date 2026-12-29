Rolling Slots for Codex
=======================

Rolling Slots 是一个 Codex 插件。它让一组子代理轮流领取已就绪的任务，默认每个会话最多同时运行 3 个子代理。
GitHub PR 的检查和审查由后台进程跟踪。等待 CI 时，所有槽位都可以继续开发。

快速开始
--------

- **第一次使用**　[下载最新版本][release]，按[安装说明](#安装)完成设置。
- **交给另一台 Codex**　把下面的安装请求发给它，安装步骤见 [AGENTS.md](AGENTS.md)。
- **分派任务**　用 `$rolling-slots:rolling-slots` [安排并行开发和交叉审查](#派工示例)。
- **跟进 PR**　用 `$rolling-slots:pr-watch` [监听检查和审查](#跟进已有的-pr)，单条 PR 也可用。
- **查看性能**　[CI 运行摘要][actions] 和 [最新发布的 benchmark.json][report] 提供实测结果。[本地复现](#测试和基准)。
- **参与开发**　阅读[调度协议][skill]、[监听协议][watch]和[参考资料](#references)。

两个技能按任务选择。插件不会在会话启动时注入派工说明。技能选择与钩子独立，
已启用的钩子仍会执行并发检查和后台监听。

> 请从 https://github.com/jingyi-zhao-01/codex-rolling-slots 安装 Rolling Slots。
> 阅读 AGENTS.md，选择适合本机的稳定版本，保留安装目录。运行 ./install 和 ./install --check，
> 告诉我当前引擎和并发上限。需要审核钩子时提醒我，由我本人授权。

安装
----

需要 Python 3.11+、已登录 github.com 的 GitHub CLI，以及支持插件、钩子和
`codex queue --resume` 的 Codex CLI。脚本使用 POSIX 文件锁。
已在 Linux 和 Codex CLI 0.180.0 上验证。macOS 和 WSL 用户可按源码安装步骤操作。
安装目录是 Codex 本地插件市场的来源，请保留该目录。

### Linux x86_64 安装包

在一个空目录中执行。安装包包含静态链接的 Rust 程序，校验清单同时覆盖安装包和基准报告。

```sh
gh release download -R jingyi-zhao-01/codex-rolling-slots \
  -p 'codex-rolling-slots-*-linux-x86_64.tar.gz' -p benchmark.json -p SHA256SUMS &&
sha256sum -c SHA256SUMS &&
tar -xzf codex-rolling-slots-*-linux-x86_64.tar.gz &&
cd codex-rolling-slots &&
./install
```

### 从源码安装

```sh
gh repo clone jingyi-zhao-01/codex-rolling-slots &&
cd codex-rolling-slots &&
./install
```

有 Cargo 时，安装器用 Rust 1.89+ 编译调度程序，首次构建需要下载依赖或使用本地缓存。
没有匹配的预编译文件和 Cargo 时，使用 Python 调度。无需 pip、Node 或 systemd。可选装 `jq` 加速普通工具调用。

### 确认安装

在 Codex 的 [`/hooks`][hooks] 中审核 `rolling-slots@codex-rolling-slots` 的钩子，
然后开一个新会话。手工配置过同名钩子时请避免重复启用。

在安装目录运行 `./install --check`，查看 `Installed engine` 和 `Rolling worker cap`。
返回码 0 表示插件已加载、钩子已受信任且 GitHub 认证可用。返回码 2 时，按提示检查
`/hooks` 或 `gh auth status`。

派工示例
--------

在本仓库的 Codex 会话中试一次只读检查。下面有四项独立任务，默认配置下先运行三项，
有槽位空出后就能开始第四项。

```text
$rolling-slots:rolling-slots 请并行检查以下四项，只读，不改文件。
1. 核对 install 和插件清单的版本检查。
2. 检查 Rust 调度器如何处理并发上限。
3. 检查 PR 监听器在网络中断时的行为。
4. 核对 CI 发布的文件与 GUIDE.md 的下载命令。
每项给出文件位置和结论，最后汇总。
```

父代理负责拆分任务、派工和整合结果。子代理完成任务后可以直接接下一项。
调度器只处理已提交的任务，优先安排原作者修复，再安排其他代理交叉审查，最后领取新任务。
并行写入时应分开工作目录或使用独立的 Git worktree。批量派工和交接格式见 [SKILL.md][skill]。

### 设置并发上限

在 `$CODEX_HOME/config.toml`（默认 `~/.codex/config.toml`）中编辑已有的 `[agents]` 段。
以下配置允许每个会话最多运行 6 个子代理，父代理单独计算。

```toml
[agents]
max_concurrent_threads_per_session = 6
```

使用正整数。插件兼容旧键 `max_threads`，两者都未设置时取 3。安装器不会修改该值。
新建、复用和补位时都检查容量。下调上限后，已有任务自然收尾，占用降到上限以下才继续补位。
修改后请开新会话。项目和运行环境规定的更低上限仍然有效。

跟进已有的 PR
-------------

在 Codex 中把链接换成目标 PR。

```text
$rolling-slots:pr-watch 后台跟进 https://github.com/OWNER/REPO/pull/123
检查失败或有人要求修改时，核对最新提交后告诉我原因。先不要改代码、回复评论或合并。
```

父代理直接运行 `gh pr create` 或通过支持的 GitHub 连接器创建 PR，钩子识别到返回的
github.com PR 链接后会自动开始监听。已有 PR 或未识别的命令可按[手动监听步骤][watch]接入。

- **等待**　同一用户下每条 PR 最多一个监听进程。它读取快照、订阅事件，每两分钟重新核对。
  事件接口不可用时约每分钟重试。钩子会拦截识别到的前台 `gh run watch`、
  `gh pr checks --watch` 和 `gh event listen`。
- **唤醒**　新提交、检查失败或全部通过、审查、评论和 PR 状态变化可触发通知。
  监听器尝试启动本地 Codex 守护进程，通过 `codex queue --resume` 唤醒原会话。
  自动跟进会消耗模型额度。通知只含已校验的 PR 链接和固定提示。
- **权限**　监听器对 GitHub 只读。它不会回复评论、解决讨论、推送代码或合并 PR。
  CI 通过后，父代理仍需核对最新提交和未解决的审查意见。
- **退出**　PR 关闭、合并或运行约 24 小时后停止监听。停用插件不会立即终止已有监听器，
  Codex 守护进程也可能继续运行。

自动唤醒需要有效的会话 UUID、网络和后台进程权限。若消息只入队、会话未恢复，
请查看 `~/.local/state/codex-rolling-slots/` 中的 JSON 快照。快照包含提交、检查名和审查状态，
不含评论正文或凭据。若状态为 `UNAVAILABLE` 或开放 PR 的快照超过五分钟未更新，
请检查 `gh auth status` 后重新挂接监听。

开发与维护
----------

[调度器](native/src/schedule.rs) 用 Rust 处理任务分配和补位。
[原生钩子](native/src/main.rs) 与 Python 版共享本地 JSON 队列，按会话加锁并原子替换快照。
任务提示和会话状态保存在插件数据目录。[PR 监听器][listener] 用 Python 独立运行，
GitHub 的响应时间不会占用开发槽位。

源码安装可在原目录执行 `git pull --ff-only && ./install` 更新。安装包用户请下载完整的新版本。
变更过的钩子可能需要重新审核。卸载用 `codex plugin remove rolling-slots@codex-rolling-slots`。

### 测试和基准

在仓库根目录先测试 Python 版，再用同一套测试验证 Rust 版。测试模拟 GitHub 调用。

```sh
unset ROLLING_TEST_BIN
python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts

cargo build --manifest-path native/Cargo.toml --release --locked
export ROLLING_TEST_BIN="$PWD/native/target/release/rolling-hook"
python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts
python3 -m unittest native.test_compat
python3 native/benchmark.py 35 native/target/benchmark.json
```

[基准脚本](native/benchmark.py) 每组预热一次，再测量 35 次，报告中位数和 p95，并写入 `native/target/benchmark.json`。
`old` 和 `rust` 包含 Shell、进程启动和文件读写，`direct` 直接执行 Rust 程序。
[CI][actions] 要求在 20 和 1,000 个任务的补位、领取场景中，Rust 钩子的中位数均低于同机 Python 版。
`idle prompt` 测量未监听 PR 时一次普通提示的钩子耗时，钩子必须无输出。
`instruction_bytes` 记录仓库指令和各技能文件的字节数。它不代表任何一次对话的实际 token 用量。
基准只衡量本地钩子耗时，不含模型推理、GitHub 等待或从事件到会话恢复的时间。

### 发布

PR 和 `main` 推送都会运行[工作流](.github/workflows/ci.yml)。`main` 通过检查后，
[版本脚本](.github/version.py) 按上个稳定标签以来最高级别的提交决定是否发布。

| 提交示例 | 版本变化 |
| --- | --- |
| `feat(api)!: remove legacy input` 或正文中独立一行 `BREAKING CHANGE: ...` | 主版本 |
| `feat: add queue metrics` | 次版本 |
| `fix(hook): handle timeout`、`perf: reduce startup`、`revert: undo change` | 补丁版本 |

其他提交只跑检查。使用 squash 合并时请把类型写进合并提交标题。
CI 自动同步插件和 Cargo 版本，推送版本提交和 `vX.Y.Z` 标签，再发布安装包、基准报告与校验文件。
无需手工改版本。发布中断后可在 [Actions][actions] 中重跑失败的任务。

References
----------

### 运行接口

- [OpenAI Codex](https://github.com/openai/codex) 提供插件运行环境。
  [Hooks][hooks]、[配置项][config]和[开发者命令][commands]分别对应任务交接、并发限制和会话唤醒。
- [GitHub CLI](https://cli.github.com/manual/gh_pr_view) 提供 PR 快照和[检查结果](https://cli.github.com/manual/gh_pr_checks)。

### 设计与约定

- [OpenAI Symphony](https://github.com/openai/symphony) 的[编排规范](https://github.com/openai/symphony/blob/main/SPEC.md)
  描述了如何从问题跟踪系统取任务、分配独立工作区并协调代理。Rolling Slots 的任务由当前 Codex 会话提交，无需部署 Symphony。
- [Harness engineering](https://openai.com/index/harness-engineering/) 讨论如何为编码代理提供仓库内的操作指引和可执行的检查。
  本项目的入口是 [AGENTS.md](AGENTS.md)、[派工技能][skill]和 [PR 技能][watch]。
- [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) 和
  [Semantic Versioning](https://semver.org/) 是本项目提交格式与自动升版规则的参考。

[release]: https://github.com/jingyi-zhao-01/codex-rolling-slots/releases/latest
[report]: https://github.com/jingyi-zhao-01/codex-rolling-slots/releases/latest/download/benchmark.json
[actions]: https://github.com/jingyi-zhao-01/codex-rolling-slots/actions/workflows/ci.yml
[skill]: plugins/rolling-slots/skills/rolling-slots/SKILL.md
[watch]: plugins/rolling-slots/skills/pr-watch/SKILL.md
[listener]: plugins/rolling-slots/skills/pr-watch/scripts/pr-watch
[hooks]: https://learn.chatgpt.com/docs/hooks
[config]: https://learn.chatgpt.com/docs/config-file/config-reference
[commands]: https://learn.chatgpt.com/docs/developer-commands
