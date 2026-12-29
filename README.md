# Rolling Slots for Codex

每个会话的开发槽位有硬上限，默认 3 个。空出一个就接下一项。修复优先，其次交叉审查，再接新任务。
GitHub PR 的 CI 和 Review 由后台进程跟踪，等待期间不占开发槽位。

## 交给另一台 Codex

把下面这句话发给工作机上的 Codex 即可。

> 请从 https://github.com/jingyi-zhao-01/codex-rolling-slots 克隆到长期保留的目录，阅读 AGENTS.md，运行 ./install 安装并检查 Rolling Slots。需要我审核钩子时提醒我，不要代我授权。

需要能读取此私有仓库，以及支持插件、钩子和 `codex queue --resume` 的 Codex CLI、Python 3.11+ 和已登录
github.com 的 GitHub CLI。已在 Linux、Codex CLI 0.180.0 验证。使用 POSIX 文件锁，
macOS 和 WSL 可运行同一套脚本。无需 pip、Node、systemd 或桌面组件。
如工作机无法访问源仓库，可在公司政策允许的前提下把仓库源码包解压到固定目录，运行同一安装脚本。

手动安装也只需在希望保留插件源码的目录运行以下命令。

```sh
gh repo clone jingyi-zhao-01/codex-rolling-slots
cd codex-rolling-slots
./install
```

首次安装后在 Codex 的 [`/hooks`](https://learn.chatgpt.com/docs/hooks) 中审核
来自 `rolling-slots@codex-rolling-slots` 的钩子，再开一个新会话。
`./install --check` 只做检测，返回 0 表示插件已加载、钩子已信任且 gh 认证可用。
返回 2 表示需要审核或检查 GitHub 访问。工作区的插件、代理和网络策略仍适用。
已手工配置同名 gate 的电脑请避免重复启用。

## 配置并发硬上限

在用户的 `$CODEX_HOME/config.toml`（默认 `~/.codex/config.toml`）中编辑已有的
`[agents]` 段。以下示例为每个会话最多 6 个子代理，主 Agent 单独计算。

```toml
[agents]
max_concurrent_threads_per_session = 6
```

使用正整数，省略时插件默认 3，兼容旧键 `max_threads`。
插件与 [Codex 原生配置](https://learn.chatgpt.com/docs/config-file/config-reference) 共用该设置。
修改后开新会话使两者一致。`./install --check` 会显示插件读取的上限。
安装不会改写你的并发设置。并发受项目和运行环境更低的限制约束。

新建、复用和补位都检查容量。超过上限的任务留在队列，进行中下调数值时已有工作自然收尾，
占用低于新上限才继续补位。大项目有独立任务就滚动填满，任务不足或受依赖限制时允许空闲。
可选安装 `jq`，普通工具调用就能跳过 Python 调度器。缺少 `jq` 时自动回退。

## 直接使用

- `$rolling-slots:rolling-slots 用最多 3 个子代理并行处理这几项独立任务，做完交叉审查，CI 期间继续下一项。`
- `$rolling-slots:rolling-slots 后台跟进 https://github.com/OWNER/REPO/pull/123 的 CI 和 Review，发现失败或修改请求时汇报，先不要改代码。`

启用钩子后，Agent 会在会话开始时获得使用说明。首次滚动任务批次启动该会话的调度。
父 Agent 负责派工，子 Agent 不能继续派工，个人和项目的更低并发限制优先。
原作者负责修复，其他槽位负责审查。完整协议见 [SKILL.md](plugins/rolling-slots/skills/rolling-slots/SKILL.md)。

## 后台跟进的边界

- 父 Agent 直接执行 `gh pr create` 或通过支持的 GitHub 连接器建 PR，成功返回标准
  github.com PR 链接后自动启动监听。已有 PR 或包装过的命令可让 Agent 按技能手动挂接。
  启用期间会拦截识别到的前台 `gh run watch`、`gh pr checks --watch` 和 `gh event listen`。
- 每条 PR 最多一个后台进程。先读当前快照，再监听流水线、提交、审查、评论和 PR 状态事件。
  每两分钟重新核对，事件接口不可用时约每分钟读取一次。关闭、合并或运行约 24 小时后退出。
  只支持 github.com。需要后台进程和网络权限。不会发评论、解决讨论、推送或合并。
- 检查失败或全部通过、新提交、审查、PR 评论和关闭等变化会唤醒原会话。相同状态去重。
  监听和唤醒在独立后台执行，GitHub、CLI 队列或模型响应变慢不会占用开发槽位。
  自动消息只包含经过校验的 PR 链接和固定提示，Agent 再核对最新提交、日志和审查讨论。
- 唤醒时会尝试启动本地 Codex app-server 守护进程，并通过
  [`codex queue --resume`](https://learn.chatgpt.com/docs/developer-commands) 给原会话排队。
  守护进程可能在监听结束后继续运行。自动跟进会消耗模型额度。忙碌的会话可先完成当前轮次。
  只有真实会话 UUID 支持自动唤醒。若工作机策略阻止守护进程启动，消息可能仅入队，
  下次打开会话或调用工具时检查本地快照。
- 快照在 `~/.local/state/codex-rolling-slots/`，包括 PR URL、提交、检查名和审查状态，
  不写入评论正文或凭据。排队中的任务提示和会话记录保存在本机插件数据目录。
  停用插件后已经启动的监听器仍会运行到退出条件。

## 维护

在原目录运行 `git pull --ff-only && ./install` 更新。更改过的钩子可能需要重新审核。
卸载用 `codex plugin remove rolling-slots@codex-rolling-slots`。
本地测试使用模拟的 gh，不需要访问 GitHub。

```sh
python3 -m unittest discover -s plugins/rolling-slots/skills/rolling-slots/scripts
```
