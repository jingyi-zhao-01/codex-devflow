Jingyi’s DevFlow
================

Jingyi’s DevFlow 是一套有明确主张、可按项目配置的 Codex 开发工作流。它包含四个可独立安装的插件。

Product Engineer 每次只问一个问题，帮你把模糊的想法收敛成可验收的第一版。

Architecture Diagrams 用等宽字符画出系统边界，复杂关系用 D2 排版。

Rolling Slots 按并发上限分配任务，默认每个会话最多 3 个子代理。
PR Pilot 在后台跟踪 GitHub PR，在 CI、审查或合并状态变化时唤醒原会话。等待 CI 和审查期间不占用子代理槽位。

快速开始
--------

- **第一次使用**　[下载最新稳定版][release]，按[安装说明](#安装)完成设置。若发布包还没有需要的插件，请使用包含它的源码。
- **梳理需求**　用 `$product-engineer:product-engineer` [一起确定第一版做什么](#梳理需求)。
- **画架构图**　用 `$arch-diagram:arch-diagram` [画出服务边界和数据流](#画架构图)。
- **配置项目**　将 [devflow.example.toml](devflow.example.toml) 复制到目标仓库根目录，命名为 `.devflow.toml`。已有配置时按需修改。
- **交给另一台 Codex**　把下面的安装请求发给它，安装步骤见 [AGENTS.md](AGENTS.md)。
- **分派任务**　用 `$rolling-slots:rolling-slots` [安排并行开发和交叉审查](#派工示例)。
- **跟进 PR**　用 `$pr-pilot:pr-watch` [监听检查和审查](#跟进已有的-pr)，单条 PR 也可用。
- **查看性能**　[CI 运行摘要][actions] 和 [最新发布的 benchmark.json][report] 提供实测结果。[本地复现](#测试和基准)。
- **参与开发**　阅读[调度协议][skill]、[监听协议][watch]和[参考资料](#references)。

技能按任务选择。单装 Rolling Slots 不会启动 PR 监听，单装 PR Pilot 不会接管子代理派工。

> 请从 https://github.com/jingyi-zhao-01/codex-devflow 安装 Jingyi’s DevFlow 的全部插件。
> 阅读 AGENTS.md，选择适合本机的稳定版本，保留安装目录。运行 ./install 和 ./install --check，
> 告诉我当前引擎和并发上限。需要审核钩子时提醒我，由我本人授权。

安装
----

在解压目录或仓库根目录运行以下命令。每个命令都可加 `--doctor` 只检查环境，或加 `--check` 核对已安装的插件。
不传插件名时安装当前版本包含的全部插件。

| 安装命令 | 功能 | 依赖 |
| --- | --- | --- |
| `./install product-engineer` | 交互式梳理产品需求 | Python 3.11+、POSIX、支持插件的 Codex CLI |
| `./install arch-diagram` | 架构图、调用链和目录树 | Python 3.11+、POSIX、支持插件的 Codex CLI，复杂图另需 D2 |
| `./install rolling-slots` | 派工、补位和交叉审查 | Python 3.11+、POSIX、支持插件和钩子的 Codex CLI |
| `./install pr-pilot` | 监听 PR 和按授权推进合并 | 同样的基础环境、已登录 github.com 的 gh、Codex 队列恢复和守护进程 |
| `./install` | 全部安装 | 以上依赖的并集 |

本仓库和示例的 `.devflow.toml` 都在 `[dependencies.plugins]` 下设置了
`superpowers = true`。从项目目录运行全量安装时，安装器会检查本机记录，缺失时通过
`codex plugin add superpowers@openai-curated-remote` 补装。该插件会影响同一 Codex
账号的其他项目。已有或已禁用的插件保持原状，市场不可用时仅提示。
设为 `false` 或省略该项即可跳过，单独安装 DevFlow 插件也会跳过。
`--doctor` 和 `--check` 只检查，不会下载或启用插件。

例如在没有 GitHub 登录的机器上，运行 `./install rolling-slots --doctor`，
通过后运行 `./install rolling-slots`。安装器会在注册插件前报告缺失的必需依赖，不会代装系统软件或修改授权。
PR Pilot 的本地修复需要 Git，缺少事件接口时后台定期检查。合并时需要支持 `--match-head-commit` 的 gh。

已在 Linux 和 Codex CLI 0.180.0 上验证。macOS 和 WSL 用户可按源码安装步骤操作。
安装目录是 Codex 本地插件市场的来源，请保留该目录。

### 在工作环境里扩展个人副本

公开仓库的 GitHub Fork 也是公开的。需要保密时，在工作账号下建立空的私有仓库，
保留原仓库的提交历史并将 origin 改为私有地址。首次推送前核对地址和可见性。
完整命令见 [README](README.md) 的 Personal Extensions 一节。

在私有副本里按需添加文件。只写一条规则也能使用。

- `extensions/rules/*.md` 按文件名排序，在会话启动时提供简短规则。
- `extensions/skills/triage/SKILL.md` 按需加载，可用 `$personal:triage` 调用。
- `extensions/hooks/hooks.json` 声明 Codex 原生钩子。脚本放在同目录。

```sh
export CODEX_HOME="$HOME/.codex-work"
mkdir -p "$CODEX_HOME"
./install personal --doctor
./install personal
```

普通安装不会加载个人扩展。使用同一份工作配置启动 Codex，在 `/hooks` 审核钩子，
再开新会话运行 `./install personal --check`。修改扩展后重新安装。
规则对这份配置下的所有项目生效，扩展文件会缓存在本机。请勿写入凭据。

默认忽略 `extensions/`。跨设备同步时，仅在确认私有远端后将选定文件加入版本控制。
在私有仓库的 main 上启用 Actions 和创建 PR 的权限，将 `.devflow.toml` 中的
`[upstream]` 设为 `enabled = true`，保留原上游地址。同步只在副本中开 PR。
上游改动触及 `extensions/` 或发生合并冲突时会停止，等待人工处理。

### 从 0.4 升级

优先在原安装目录更新源码。若要切换到新解压目录，先运行 `./install --doctor`。
提示旧市场来源冲突时，确认要切换后运行 `codex plugin marketplace remove codex-rolling-slots`，
再从新目录安装。安装器不会自动移除已有市场。

升级并安装全部插件请运行 `./install`，再审核钩子并开新会话。旧技能名 `$rolling-slots:pr-watch`
改为 `$pr-pilot:pr-watch`。只装 PR Pilot 时先停用旧版组合插件，避免重复监听。
已启动的旧监听器可能继续运行至退出。快照沿用原路径。

### Linux x86_64 安装包

默认下载 Stable。如需 Nightly，从 [Releases](https://github.com/jingyi-zhao-01/codex-devflow/releases) 选择预发布，在 `gh release download` 后添加完整标签。
在一个空目录中执行。安装包包含两个静态链接的 Rust 程序，校验清单同时覆盖安装包和基准报告。以下默认安装全部插件，可替换最后一行。

```sh
gh release download -R jingyi-zhao-01/codex-devflow \
  -p 'codex-rolling-slots-*-linux-x86_64.tar.gz' -p benchmark.json -p SHA256SUMS &&
sha256sum -c SHA256SUMS &&
tar -xzf codex-rolling-slots-*-linux-x86_64.tar.gz &&
cd codex-rolling-slots &&
./install
```

### 从源码安装

```sh
git clone https://github.com/jingyi-zhao-01/codex-devflow.git &&
cd codex-devflow &&
./install
```

有 Cargo 时，安装器用 Rust 1.89+ 编译调度程序，首次构建需要下载依赖或使用本地缓存。
没有匹配的预编译文件和 Cargo 时，使用 Python 调度。无需 pip、Node 或 systemd。可选装 `jq` 加速普通工具调用。

### 确认安装

在 Codex 的 [`/hooks`][hooks] 中审核所选插件的钩子，
然后开一个新会话。手工配置过同名钩子时请避免重复启用。

在安装目录运行对应的检测命令，例如 `./install pr-pilot --check`。PR Pilot 和 Rolling Slots 会显示 `Installed engine`，Rolling Slots 还显示 `Rolling worker cap`。
返回码 0 表示插件已加载、钩子已受信任且所需依赖可用。返回码 2 时，按提示检查
`/hooks` 或 `gh auth status`。

梳理需求
--------

[Product Engineer](plugins/product-engineer/skills/product-engineer/SKILL.md) 只提供一个技能，无需审核钩子、登录 GitHub 或配置 `.devflow.toml`。单独安装并检查后，开一个新的 Codex 会话。

```sh
./install product-engineer --doctor
./install product-engineer
./install product-engineer --check
```

描述一个还没想清楚的需求时，Codex 可能自动选中它。想明确启用时，可以这样说。

> $product-engineer:product-engineer 我总是错过需要我处理的 PR，帮我想清楚第一版应该做什么。

它会先了解现有流程，每轮只问一个问题，等你回答再继续。例如「上次错过的 PR 当时需要你做什么？」
遇到关键取舍时，它会给出建议和理由。需要体验才能判断时，它会先征求你的同意再做原型。
最后一起确认第一版的范围、暂时不做的事和验收例子。确认范围后由你决定是否开发。
明确的修复、已定方案或「跳过探索」会跳过访谈。

画架构图
--------

[Architecture Diagrams](plugins/arch-diagram/skills/arch-diagram/SKILL.md) 是独立技能，无需钩子、GitHub 登录或项目配置。

```sh
./install arch-diagram --doctor
./install arch-diagram
./install arch-diagram --check
```

安装后开新会话。说「画一下服务调用链」或「更新 README 的架构图」时，Codex 可以自动选用它。也可以点名调用。

> $arch-diagram:arch-diagram 画出一次 PR 检查在哪执行、证据存在哪，标清 runner 的边界。

默认用 Markdown 的 `text` 代码块和 Unicode 框线，附带的 Python 脚本会检查矩形边界和箭头连接。
多层嵌套或连线交叉影响阅读时，技能改用 D2 和 ELK，检查渲染结果，并将 `.d2` 源文件与 SVG 放在一起。
只在明确指定时使用 Mermaid。普通代码修改和无关的 README 编辑无需画图。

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

### 首次派工

本仓库开启了 `dispatch.auto_delegate = true`。每次父代理收到提示时，`UserPromptSubmit`
提醒它把可以独立完成的非简单任务一起派发。父代理决定如何拆分，简单检查和有先后依赖的
步骤可以留在本地。提醒本身不会创建任务、占用槽位或授予权限。

其他项目默认关闭。先升级 Rolling Slots，在 `/hooks` 审核新增钩子，再从项目目录启动新会话。
在 `[dispatch]` 下设置 `auto_delegate = true`，并在项目的 `AGENTS.md` 中明确要求派工，例如

> 当 `dispatch.auto_delegate` 为 true 且会话允许时，使用 `$rolling-slots:rolling-slots`
> 把可以独立完成的非简单任务派给子代理。

设为 `false` 或省略此项可关闭提醒，不影响 `mode`。旧版插件无法识别新字段。

本仓库在 `.devflow.toml` 的 `[dispatch]` 中设置了 `mode = "enforced"`。启用 Rolling Slots
钩子后，首次派工就要用 `spawn_agent` 提交 JSON 任务数组。普通文本派工会被拒绝，
钩子会提示父代理如何重试。父代理仍可自行完成简单任务。

其他项目默认使用 `"opt-in"`，首次提交滚动任务前可以照常派工。会话一旦建立队列，
即使队列清空也继续受调度器约束。旧版插件无法识别 `mode`，添加此项前请先升级。
运行 `./install rolling-slots --doctor` 可查看生效模式。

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

### PR 目标分支

本仓库只有一个长期分支。工作分支直接以 `--base main` 创建 PR。

```toml
[branches]
production = "main"
```

其他项目可以配置独立的开发分支。

```toml
[branches]
development = "dev"
production = "main"
```

双分支模式下，两个名称必须不同，按字面匹配。其他项目可省略整个节，保留原流程。
`watch.branches` 只选择监听范围。用 `./install pr-pilot --doctor` 查看当前策略。

- 配置了 `development` 时，开发 PR 显式指定 `--base dev`。远端缺少目标时停止，禁止回退到默认分支。
- 双分支模式下，发布需单独授权，使用同仓库的 `--head dev --base main`。合并仍需明确授权。
- 本地钩子在限流前检查直接调用的 `gh pr create`、`new`、`edit` 和支持的连接器。
  修改已有 PR 的目标时，单分支模式只允许 `production`，双分支模式只允许 `development`。
  合并预检会从 GitHub 核实来源和目标。
  取消自动合并不占用合并额度。
- 本地钩子不覆盖任意脚本、原始 API 和网页。DevFlow 在 GitHub 上要求
  `main` 通过 `route-to-main` 和 `ci`。修改分支名时同步工作流和保护规则。
  复制 TOML 不会自动修改 GitHub 的仓库设置。

### 按项目设置 PR 节奏

入门示例 [devflow.example.toml](devflow.example.toml) 最多使用 2 个槽位，每 10 分钟检查一次已订阅的 PR。
本仓库的 [`.devflow.toml`](.devflow.toml) 使用 3 个槽位，按 GitHub 事件跟进 PR。下表列出本仓库的配置。
在目标仓库运行 `/安装目录/install --doctor` 查看配置。插件从工作目录向上查找到 Git 根目录，
使用最近的配置文件。缺省时不限制新建 PR，合并调度关闭。

| 配置 | 本仓库 | 行为 |
| --- | --- | --- |
| `dispatch.mode` | `"enforced"` | 首次派工就要求提交滚动任务，其他项目默认为 `"opt-in"` |
| `dispatch.auto_delegate` | true | 提醒父代理主动派工，其他项目默认关闭 |
| `dispatch.slots` | 3 | 每会话上限，与 Codex 用户上限取较小值 |
| `pull_requests.max_open` | 10 | 目标仓库全部开放 PR，含草稿，达到上限先处理积压 |
| `pull_requests.max_per_hour` | 6 | 滚动 60 分钟内最多放行 6 次新建操作 |
| `pull_requests.min_interval_seconds` | 300 | 两次新建至少间隔 5 分钟，0 关闭间隔限制 |
| `watch.mode` | `"eager"` | PR 事件触发，改成 `"interval"` 后按固定间隔检查 |
| `watch.interval_seconds` | 300 | 仅用于 PR 的 `interval` 模式 |
| `watch.branches` | `["main"]` | 独立 GitHub Actions 分支，省略或设为 `[]` 时关闭 |
| `watch.pr_base_branches` | 未设置 | 按 PR 目标分支筛选通知 |
| `watch.pr_head_branches` | 未设置 | 按 PR 来源分支筛选通知 |
| `watch.poll_interval_seconds` | 60 | 分支轮询、容量复查和 PR 事件不可用时的复查间隔 |
| `watch.timeout_hours` | 24 | 单个监听器或后台限速等待的最长运行时间 |
| `wake.branch_failure` | true | 监听分支的工作流失败、超时、启动失败或要求人工处理时唤醒 |
| `wake.branch_recovery` | true | 同一分支同一工作流失败后，重试或后续运行成功时唤醒 |
| `wake.pr_checks` | true | 已订阅 PR 的检查失败或全部完成时唤醒 |
| `issues.enabled` | true | 启用独立 Issue 订阅，其他仓库默认关闭 |
| `issues.resolve` | true | 启用修复流程，其他仓库默认只报告，仍需用户授权 |
| `issues.numbers` | 未设置 | 省略时订阅全部 Issue，指定编号时仅订阅对应 Issue，空数组停用 |
| `review.ignore_coderabbit_minor` | true | 仅忽略 CodeRabbit 的 Minor 和 Nitpick，其他项目缺省为 false |
| `merge.enabled` | true | 本仓库启用合并调度，其他项目默认关闭。仍需明确授权并复核 SHA 和分支保护 |
| `merge.interval_seconds` | 600 | 已授权合并的滚动时间窗口 |
| `merge.max_per_batch` | 2 | 启用后每个窗口最多放行 2 次合并尝试 |

数字用正整数，只有新建间隔可为 0。项目配置不会授予 GitHub 写权限。合并调度关闭时仍可按用户明确指示手动合并。
PR 监听器在启动时读取 `merge.enabled`。`eager` 控制检查时机。经授权后，Codex 可在预检通过后直接合并，无需开启 GitHub 自动合并。
使用直接的 `gh pr create`、`gh pr merge` 或支持的 GitHub 连接器，每次工具调用只提交一项写操作。
分叉仓库请显式传 `-R OWNER/REPO`。限速不覆盖任意脚本、其他机器、网页、普通 `git push` 或外部自动化。

同一系统用户的会话按 GitHub 仓库共享本地额度。放行即计数，包括执行失败的尝试。
首次获取开放数量或快照过期时，钩子暂缓新建，后台刷新。快照最长复用 60 秒，
刚放行的新建请求保守预留 5 分钟。其他客户端同时创建 PR 时，GitHub 的实时数量可能超出本机估计。
等待期间继续处理已有 PR，原会话收到通知后再检查并重试。后台不会重放命令。

### 选择跟进频率和分支

例如，下面的配置每 10 分钟跟进一次 PR，每分钟检查一次指定分支的 CI/CD。

```toml
[watch]
mode = "interval"
interval_seconds = 600
branches = ["main", "release/*"]
poll_interval_seconds = 60
pr_base_branches = ["main"]
pr_head_branches = ["feature/*", "fix/*"]
```

PR 订阅时立即检查一次。默认的 `eager` 收到事件就复查，最长等两个轮询间隔，
事件不可用时回退到轮询。`interval` 不订阅事件，从启动时刻按固定间隔复查，慢请求错过的轮次直接跳过。
两次检查之间出现又消失的失败可能被漏掉。状态未变不会唤醒模型。同一 PR 共享首次启动时的模式和间隔，直到监听器退出。

两个 PR 分支过滤器按会话在订阅时读取，省略表示不限，空数组表示不通知。同时设置时需同时匹配。
分支名区分大小写，`*` 能跨越斜杠。过滤器只筛选已订阅 PR 的通知，不扫描全部 PR。

`branches` 单独控制 GitHub Actions。项目中的首个父会话提示会启动每仓库一个后台监听器，
它在新失败和后续恢复时唤醒该会话，交给 `$pr-pilot:ci-fix` 核实。跳过 PR 和合并队列事件。
单一精确分支读取该分支最近 100 次运行，多个分支或通配符读取全仓库最近 100 次再筛选，繁忙仓库可能漏报。
每轮重读分支列表，设为 `[]` 可停止。到达 `timeout_hours` 后退出，下次项目内提示可重新启动。
状态文件位于 `~/.local/state/codex-rolling-slots/branches/`。

例如，项目合入 `dev` 时，将 `[watch]` 下的 `branches` 设为 `["dev"]`。合并后只要 GitHub Actions
在 `dev` 上实际运行，即使没有订阅原 PR，分支监听器也能发现新失败。监听配置不会改变工作流触发条件。
合并前需订阅该 PR，`pr_base_branches = ["dev"]` 只过滤已订阅的 PR。PR 评论由 PR 监听器处理。

### 订阅 GitHub Issues

```toml
[issues]
enabled = true
resolve = true
numbers = [42, 57]
```

删除 `numbers` 一行即可订阅全仓库。项目内下一次父会话提示启动独立后台监听器，按
`watch.poll_interval_seconds` 读取最近更新的 100 条 Issue，包含已关闭的 Issue。
仅监听启动后新建或 `updatedAt` 变化的 Issue，同一版本去重，轮询窗口之外的更新可能漏报。
设为 `enabled = false` 在下轮停止。到达 `watch.timeout_hours` 后退出。
状态位于 `~/.local/state/codex-rolling-slots/issues/`。

队列仅接收已验证的 Issue 链接和固定提示。省略 `resolve` 或设为 `false` 时，
[`$pr-pilot:issue-watch`](plugins/pr-pilot/skills/issue-watch/SKILL.md) 只核实并报告。

### 解决 Issue

设置 `resolve = true`，更新会唤醒 [`$pr-pilot:issue-resolve`](plugins/pr-pilot/skills/issue-resolve/SKILL.md)。
也可以直接指定已有 Issue，例如「用 $pr-pilot:issue-resolve 修复 #42 并提 PR，不合并」。
先核实最新状态，优先复用已有 PR。在用户授权内复现、测试、修复，通过 `pr-publish`
提交 PR，交给 `pr-watch` 跟进 CI 和评审，等待期间释放槽位。配置和 Issue 内容均不授予写入权限。

### PR 与 Issue 的关联和关闭

| 场景 | 工作流 |
| --- | --- |
| 完整修复且获准解决，目标为默认分支 | 在 PR 正文写 `Closes #42` 或 `Fixes #42`。多个 Issue 各写一次关键词。发布时核对关联。 |
| 部分修复或目标为非默认分支（如 `dev`） | 写 `Refs #42` 供追踪。最终修复进入默认分支的 PR 再写关闭关键词。 |
| 直接关闭 PR，未合并 | 不会触发 Issue 自动关闭。核实并报告剩余工作。 |
| 合入默认分支 | GitHub 默认自动关闭已关联的 Issue。逐条检查真实状态，仍开放时报告，不手动补关。 |

发布后和合并前分别核对目标分支和应关闭的 Issue URL，发现遗漏或多余关联时暂停合并。
不要猜测编号。只写在提交消息里的关键词不能保证 PR 显示关联。

```sh
gh pr view PR_URL --json baseRefName,closingIssuesReferences
gh issue view ISSUE_URL --json url,state,stateReason
```

参见 [GitHub 关联规则](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)
和[仓库自动关闭设置](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/managing-auto-closing-issues)。

### CI/CD 失败唤醒

在项目根目录的 `.devflow.toml` 中声明以下开关，默认均为 `true`。例如，只关掉分支恢复通知可以这样写。

```toml
[wake]
branch_failure = true
branch_recovery = false
pr_checks = true
```

前两项需要配置 `watch.branches`，每轮重新读取。PR 监听器启动时读取 `pr_checks`，同一 PR 共享。
关闭它只取消由检查本身触发的唤醒，审查、提交、合并就绪等变化仍可唤醒。开关不影响快照更新。
在目标项目运行 `/安装目录/install pr-pilot --doctor` 可查看生效值。

GitHub Actions 提供运行结果，本机监听器调用 `codex queue --resume`。无需把 Codex 凭据放入 GitHub。
请保持本机在线、`gh` 已登录且监听器仍在运行。队列拒收分支通知时，监听器会重试。
唤醒可能消耗模型额度，不授予推送、重新部署或合并权限。

### CodeRabbit 轻微问题

```toml
[review]
ignore_coderabbit_minor = true
```

PR 监听器启动时读取此项。只有确认全部是 Minor 或 Nitpick 的 CodeRabbit 评论和 `COMMENTED` 审查才静默。
混合严重度、无法确认完整行内评论、人工评论和明确要求修改的审查仍会跟进。不会自动解决讨论或跳过合并保护。

### 独立审查和交付检查

在已有的 `[dispatch]` 中添加 `fresh_reviewer = true`，每次审查都会新建一个没有继承上下文的代理。
审查和开发共享并发上限。审查提示里要写明任务、提交和验证方式，原开发者仍负责修复。
默认允许开发者互审。

严格项目可按需启用以下检查。作业名称、runner 标签和视频制品名称由项目指定。

```toml
[branches]
production = "stable"
development = "integration"

[delivery]
workflow = "verify.yml"
jobs = { browser = ["self-hosted", "lab"], lint = [] }
video_artifact = "demo-{sha}-{attempt}"
```

`jobs` 和 `video_artifact` 至少选一项。空标签列表允许任意 runner。
合并前会核对同仓库的最新 `pull_request` 运行、PR、目标分支、提交和本次重跑的结果。
视频内容由可信工作流检查，插件校验制品元数据。缺失、过期、版本不符或数据不完整都会阻止合并。

外部发布器可使用 [README 中的 JSON 协议](README.md) 先申请额度，再提交回执。
同一请求只计一次，已有跟进者保留所有权。暂停时传 `"hold": true`，解除后重新提交回执。
严格检查和外部移交的 PR 需要在所属会话中运行 `pr-merge`，结果限 60 秒内使用一次。
配置和回执都不能授权写入。

跟进已有的 PR
-------------

在 Codex 中把链接换成目标 PR。

```text
$pr-pilot:pr-watch 后台跟进 https://github.com/OWNER/REPO/pull/123
检查失败或有人要求修改时，核对最新提交后告诉我原因。先不要改代码、回复评论或合并。
```

如果要让 AI 推进 PR，请明确授权范围。以下示例授权修复和推送，保留最后的合并决定。

```text
$pr-pilot:pr-watch 跟进 https://github.com/OWNER/REPO/pull/123 到可合并。
允许在该 PR 分支修复已确认的问题、测试并推送。遇到歧义或同一故障修复两次仍失败就报告。
不要代我审批、回复、解决讨论或合并。
```

PR Pilot 按需加载 `ci-fix`、`review-fix`、`conflict-fix` 和 `pr-merge`。
监听器只读。修复次数是给代理的操作指引。合并前的[只读检查](plugins/pr-pilot/skills/pr-merge/scripts/ready.py)
核对目标分支、已审查的 SHA、CI、审查结果、未解决讨论和 `do-not-merge` 标签。
数据不全时停止。只有用户明确授权，Codex 才可按仓库策略使用 `--match-head-commit` 合并。
安装插件本身不会授权写入或启用自动合并。

GitHub 显示 `CLEAN` 时，标记为 `Outdated` 的讨论仍可能未解决。监听器在 `CLEAN`
或 `BLOCKED` 时检查前 100 条讨论。同一提交上的新回复或讨论解决也能触发唤醒。
讨论超过 100 条时预检停止。用 `review-fix` 核对当前代码、回归测试和最新回复。
已修复就报告证据，避免重复改代码。仅在明确授权后逐条解决讨论，随后重新预检。

父代理直接运行 `gh pr create` 或通过支持的 GitHub 连接器创建 PR，钩子识别到返回的
github.com PR 链接后会自动开始监听。通过 `exec` 单次调用 GitHub 连接器时，将
`repository_full_name` 放在参数首位，返回包含 `url`、`number` 和 `state` 的 JSON。
确认监听提示中的链接与新 PR 一致。未收到提示时，用已核实的链接[手动挂接][watch]一次。
已有 PR 也可按这个步骤接入。

- **等待**　同一用户下每条 PR 最多一个监听进程，按所选模式在后台检查。
  钩子会拦截识别到的前台 `gh run watch`、
  `gh pr checks --watch` 和 `gh event listen`。
- **唤醒**　新提交、检查失败或全部通过、审查、评论、合并冲突和 PR 状态变化可触发通知。
  监听器尝试启动本地 Codex 守护进程，通过 `codex queue --resume` 唤醒原会话。
  自动跟进会消耗模型额度。通知只含已校验的 PR 链接和固定提示。
- **权限**　监听器对 GitHub 只读。它不会回复评论、解决讨论、推送代码或合并 PR。
  CI 通过后，父代理仍需核对最新提交和未解决的审查意见。
- **退出**　PR 关闭、合并或达到时限（默认 24 小时）后停止监听。停用插件不会立即终止已有监听器，
  Codex 守护进程也可能继续运行。

自动唤醒需要有效的会话 UUID、网络和后台进程权限。若消息只入队、会话未恢复，
请查看 `~/.local/state/codex-rolling-slots/` 中的 JSON 快照。快照包含提交、检查名和审查状态，
不含评论正文或凭据。若状态为 `UNAVAILABLE` 或开放 PR 的快照超过五分钟且超过三个检查间隔未更新，
请检查 `gh auth status` 后重新挂接监听。

开发与维护
----------

[调度器](native/src/schedule.rs) 用 Rust 处理任务分配和补位。
[原生钩子](native/src/main.rs) 与 Python 版共享本地 JSON 队列，按会话加锁并原子替换快照。
任务提示和会话状态保存在插件数据目录。[PR 监听器][listener] 用 Python 独立运行，
GitHub 的响应时间不会占用开发槽位。

源码安装可在原目录执行 `git pull --ff-only && ./install` 更新。安装包用户请下载完整的新版本。
变更过的钩子可能需要重新审核。可单独卸载 `codex plugin remove rolling-slots@codex-rolling-slots` 或 `codex plugin remove pr-pilot@codex-rolling-slots`。

### 测试和基准

在仓库根目录先测试 Python 版，再用同一套测试验证 Rust 版。测试模拟 GitHub 调用。

```sh
unset ROLLING_TEST_BIN PR_TEST_BIN
python3 -m unittest discover -s .github
python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts
python3 -m unittest discover -s plugins/pr-pilot/skills/pr-watch/scripts

cargo build --manifest-path native/Cargo.toml --release --locked
export PR_TEST_BIN="$PWD/native/target/release/pr-hook"
export ROLLING_TEST_BIN="$PWD/native/target/release/rolling-hook"
python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts
python3 -m unittest discover -s plugins/pr-pilot/skills/pr-watch/scripts
python3 -m unittest native.test_compat
python3 native/benchmark.py 35 native/target/benchmark.json
```

[基准脚本](native/benchmark.py) 每组预热一次，再测量 35 次，报告中位数和 p95，并写入 `native/target/benchmark.json`。
`old` 和 `rust` 包含 Shell、进程启动和文件读写，`direct` 直接执行 Rust 程序。
[CI][actions] 要求在 20 和 1,000 个任务的补位、领取场景中，Rust 钩子的中位数均低于同机 Python 版。
`idle prompt` 和 `shell pre + post` 单测 PR Pilot。`slots prompt` 测量开启自动派工提醒的耗时。`slots shell pre`、领取和补位单测 Rolling Slots。
`instruction_bytes` 记录仓库指令和各技能文件的字节数。它不代表任何一次对话的实际 token 用量。
基准只衡量本地钩子耗时，不含模型推理、GitHub 等待或从事件到会话恢复的时间。

### PR 文档检查

本仓库在 `[documentation]` 中启用了 [docs-sync](plugins/pr-pilot/skills/docs-sync/SKILL.md)。
发布前，`pr-publish` 会让它对照实际目标分支检查已提交的变更。其他项目默认关闭，可参考
[配置示例](devflow.example.toml) 和 [README](README.md) 接入自己的 PR 工作流。

```sh
python3 -I plugins/pr-pilot/skills/docs-sync/scripts/check.py --base origin/main
```

脚本只读，输出 JSON。`on_change` 按项目根目录下的路径匹配，`*` 可跨目录。
`always` 忽略路径筛选。两种模式都跳过仅改根目录 README、README.md、GUIDE.md 或 AGENTS.md 的 PR。
`auto` 允许 agent 在任务授权内同步说明，`suggest` 仅给建议，`off` 不处理。
AGENTS.md 只能建议或关闭，修改它不能通过文档检查。

CI 使用事件中的 base 和 head 比较差异。启用 `require_check` 时，命中规则但没有新增或修改
启用的 README 或 GUIDE.md，就要在 PR 正文单独写一行，例如
`Docs-Impact: none - 仅调整内部缓存，不影响命令用法或默认值。`
本地可加 `--body-file /path/to/pr-body.md` 验证正文。CI 校验是否有说明，内容准确性由评审确认。
设置 `trigger = "ci_only"` 可跳过发布前的本地检查。配置原文与 README 的一致性测试独立执行。

### 交付与发布

使用 [`$pr-pilot:pr-publish`](plugins/pr-pilot/skills/pr-publish/SKILL.md) 核对目标仓库和改动范围。
获准推送后只推工作分支，核对远端分支、PR 的目标分支、提交 SHA 和
[Issue 关联](#pr-与-issue-的关联和关闭)，再交给 PR Pilot 监听。
仅本地提交时明确说明尚未推送。DevFlow 的 [main 保护规则](.github/main.ruleset.json)
只允许通过 PR 使用 squash 或 rebase 合入，禁止强推、删除和合并提交。开 PR 不意味着授权合并。

#### 按仓库授权发布

`[publish]` 下的 `auto_push` 和 `auto_create_pr` 分别控制推送和创建 PR，省略时均为
`false`。`require_confirmation` 默认是 `true`。当前仓库配置允许复用长期授权。
项目配置本身没有写权限。用户明确要求仅本地处理时，始终以该要求为准。

用户可自行执行以下命令，为这个 GitHub 仓库授予长期权限。只授权推送用 `push`，
只授权开 PR 用 `create`。仓库名使用小写，授权对本机使用这份全局 Git 配置的副本生效。

```sh
git config --global devflow.github.com/jingyi-zhao-01/codex-devflow.publish both
```

撤销时运行 `git config --global --unset-all devflow.github.com/jingyi-zhao-01/codex-devflow.publish`。
发布前从工作分支运行以下命令，分别查看两项决策。

```sh
python3 -I plugins/pr-pilot/skills/pr-publish/scripts/policy.py jingyi-zhao-01/codex-devflow main
```

只有 `auto` 可以复用长期授权。`confirm` 需要本次任务已有授权或用户确认。
长期授权要求配置 `[branches]`，origin 拉取和推送地址须唯一且与 PR 目标仓库一致。
该检查只用于 `pr-publish`，不改变 Git 命令、Codex 审批和合并权限。

PR 和 `main` 推送都会运行[工作流](.github/workflows/ci.yml)。
发布前的 `Verify CI failure wake-up in the release bundle` 步骤用打包后的插件、模拟 GitHub 事件和本地假队列，
验证原会话唤醒、重复失败去重、队列拒收后重试、恢复和开关。检查失败会阻止发布，不会向真实会话发消息。

### Nightly 和 Stable

- **Nightly**　工作流在每天 08:00 UTC 检查 `main`，也可在 Actions 手动运行
  `CI and release`，选择 `main` 并留空 `promote`。同一提交只发布一次。
  预发布标签为 `vX.Y.Z-nightly.YYYYMMDD.g提交短码`，不改变 Latest。
- **每周 Stable**　周日 08:00 UTC 的同一次工作流在 CI 和 Nightly 发布任务成功后，
  自动晋升本次验证的 `main` 提交对应的 Nightly。已有相同稳定标签时跳过，不回退到旧构建。
  要暂停自动晋升，创建 `release-blocker` 标签并用它标记未关闭的 Issue 或 PR。
  关闭对应条目或移除标签后，下个周日恢复。查询失败时停止晋升。暂停期间仍可发布 Nightly。
- **手动 Stable**　手动运行同一工作流，在 `promote` 填写完整 Nightly 标签。
  手动晋升不受上述标签限制。两种晋升方式都使用相同的产物校验。
  [发布脚本](.github/release.py) 核对原提交属于 `main`、版本符合规则、文件校验值一致，
  使用原提交和原文件发布 `vX.Y.Z` 并更新 Latest。不会重新编译。
- **发布工具**　GitHub Actions 管理日程，[release-action](https://github.com/ncipollo/release-action)
  生成发布说明并上传文件。修改插件的监听周期不会改变发布时间。

[版本脚本](.github/version.py) 按上个稳定标签以来最高级别的提交决定是否发布。

| 提交示例 | 版本变化 |
| --- | --- |
| `feat(api)!: remove legacy input` 或正文中独立一行 `BREAKING CHANGE: ...` | 主版本 |
| `feat: add queue metrics` | 次版本 |
| `fix(hook): handle timeout`、`perf: reduce startup`、`revert: undo change` | 补丁版本 |

其他提交只跑检查。使用 squash 合并时请把类型写进合并提交标题。
四个插件独立安装、共用版本号。打包时同步四份插件清单和 Cargo 版本。Nightly 包内使用候选稳定版本号，选包时以完整标签区分构建。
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

[release]: https://github.com/jingyi-zhao-01/codex-devflow/releases/latest
[report]: https://github.com/jingyi-zhao-01/codex-devflow/releases/latest/download/benchmark.json
[actions]: https://github.com/jingyi-zhao-01/codex-devflow/actions/workflows/ci.yml
[skill]: plugins/rolling-slots/skills/rolling-slots/SKILL.md
[watch]: plugins/pr-pilot/skills/pr-watch/SKILL.md
[listener]: plugins/pr-pilot/skills/pr-watch/scripts/pr-watch
[hooks]: https://learn.chatgpt.com/docs/hooks
[config]: https://learn.chatgpt.com/docs/config-file/config-reference
[commands]: https://learn.chatgpt.com/docs/developer-commands
