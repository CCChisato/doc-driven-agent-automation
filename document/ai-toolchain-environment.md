# AI/Agent 工具链环境勘测

> 更新日期：2026-08-06
> 位置：`D:\TeableDB\document\ai-toolchain-environment.md`
> 目的：记录本机（某主机名）AI/Agent 工具链的配置文件位置、功能与相互影响，指导未来更新与故障排查，避免从零调查或误改环境。

## 1. 结论摘要

- 本机 AI 工具链分三层：**业务服务层**（TeableDB：Rust MCP + Flask，见 `architecture.md`/`runbook.md` 等）、**AI 客户端层**（Codex CLI/桌面版、历史遗留的 Claude Code）、**编排层**（Multica daemon + 自定义 runtime profile）。
- Codex CLI 的一切（配置、会话、技能、日志）都由环境变量 `CODEX_HOME` 决定：全局默认是 `C:\Users\<用户名>\.codex`；Multica 的 DeepSeek profile 则指向独立的 `C:\Users\<用户名>\.multica\codex-deepseek`。
- cc-switch（CCSwitch）是**全局 provider 切换器**：切换 provider 时会**改写** `~/.codex/config.toml` 与 `~/.codex/auth.json`（以及 `~/.claude/settings.json`）。当前全局生效的是「公司」provider（中转站 `http://<中转站地址>:<端口>`，模型 `gpt-5.6-terra`）。
- Multica 的 DeepSeek profile **独立于 cc-switch**，由 `codex-deepseek.cmd` 指定 `CODEX_HOME` 实现，不受全局切换影响。
- 历史坑（2026-08-05 已修复）：`codex-deepseek.cmd` 覆盖 `CODEX_HOME` 导致 Multica daemon 找不到会话记录、无法固定/续接会话；修复方式是保留任务 `CODEX_HOME` 并用目录联接（junction）桥接 `sessions`。详见第 10 节。

## 2. 总体拓扑

```mermaid
flowchart LR
    subgraph CC["cc-switch（全局切换器）"]
        DB[("~/.cc-switch/cc-switch.db")]
    end
    subgraph MULT["Multica 编排层"]
        DAEMON["multica daemon :19514"]
        WRAP["~/.multica/bin/codex-deepseek.cmd"]
        PHOME["~/.multica/codex-deepseek<br/>（DeepSeek profile CODEX_HOME）"]
    end
    subgraph CODEX["Codex CLI"]
        GHOME["~/.codex（全局 CODEX_HOME）"]
    end
    subgraph BIZ["TeableDB 业务层"]
        RUST["Rust MCP :8800"]
        FLASK["Flask :8799"]
    end
    CC -->|改写 config.toml/auth.json| GHOME
    DAEMON -->|每任务注入 CODEX_HOME| WRAP
    WRAP -->|CODEX_HOME 指向| PHOME
    DAEMON -.->|app-server stdio 协议| CODEX
    CODEX -->|DeepSeek API| DS["api.deepseek.com"]
    CODEX -->|公司中转站| RELAY["<中转站地址>:<端口>"]
    RUST -->|守护/调度| FLASK
```

## 3. Codex CLI 与 Codex 桌面版

### 3.1 Codex CLI
- 可执行文件：`C:\Users\<用户名>\.local\bin\codex.exe`（版本 `codex-cli 0.146.0-alpha.9.2`，单文件约 358 MB；PATH 中已含 `%USERPROFILE%\.local\bin`）。
- 升级方式：`codex update`（会替换 `.local\bin\codex.exe`）。
- 全局 `CODEX_HOME`：`C:\Users\<用户名>\.codex\`
  - `config.toml`：**由 cc-switch 管理**。当前内容 = `model_provider="custom"`、`model="gpt-5.6-terra"`、`base_url=http://<中转站地址>:<端口>/`（公司中转站）、`requires_openai_auth=true`；另含 `notify`（computer-use 回调）、`[desktop] followUpQueueMode`、`[windows] sandbox="elevated"`、`[mcp_servers.node_repl]`、`[marketplaces.openai-bundled]`、`[plugins.*]`、`[projects.'d:\teabledb'] trust_level="trusted"`。
  - `auth.json`：`OPENAI_API_KEY`（sk-…，由 cc-switch 写入）。
  - `sessions\`、`archived_sessions\`：桌面版/CLI 会话记录（rollout `*.jsonl`），索引 `session_index.jsonl`。
  - `skills\`：`.system`（imagegen、openai-docs、plugin-creator、review-agent、skill-creator、skill-installer）+ 业务技能 `jd-report-delivery-check`（`scripts/check_report.py`、`scripts/recover_report.py`，见 `agent.md`）。
  - `plugins\`、`rules\`（default.rules）、`.tmp\`（bundled-marketplaces 等）、`.sandbox\`、`.sandbox-bin\`（codex-command-runner、沙箱）、`node_repl\`、`computer-use\`、`process_manager\`。
  - SQLite 状态库：`logs_2.sqlite`、`state_5.sqlite`、`goals_1.sqlite`、`memories_1.sqlite`。
  - `.codex-global-state.json`：桌面版全局状态（含 prompt 历史等，**敏感**，勿外传）。
- 命令行参数要点：`-c key=value` 只做**配置项覆盖**（非配置文件路径）；`-p/--profile <name>` 叠加 `$CODEX_HOME/<name>.config.toml`；`app-server --listen stdio://` 是 Multica 驱动用的协议入口；`wire_api` 只支持 `responses`（`chat` 已被移除，见 GitHub discussion 7782）。

### 3.2 Codex 桌面版（App）
- 安装：`C:\Program Files\WindowsApps\OpenAI.Codex_*`（已装 26.727.6591 / 26.730.7989 / 26.730.8199 三版）。
- 数据：`C:\Users\<用户名>\AppData\Local\OpenAI\Codex\`（`bin\<hash>\codex.exe`、`runtimes\cua_node\`：node_repl、computer-use、浏览器后端；`chrome-native-hosts-v2.json`）；`AppData\Roaming\Codex\web`（Web 资源）。
- 全局配置里 `CODEX_CLI_PATH` 指向桌面版自带的 `codex.exe`，`SKY_CUA_NATIVE_PIPE_DIRECTORY` 是 computer-use 的命名管道（桌面版更新后该值会变）。

## 4. Multica 平台

- CLI：`C:\Users\<用户名>\.multica\bin\multica.exe`（`multica 0.4.17`）。
- 主配置：`C:\Users\<用户名>\.multica\config.json`
  - `server_url`/`app_url` = `https://<平台域名>`；`workspace_id`；`token`（敏感，勿外传）。
  - `profile_command_overrides`：profile `<运行时ID>` → `C:\Users\<用户名>\.multica\bin\codex-deepseek.cmd`（即本 workspace 的 agent 走 DeepSeek profile）。
- daemon：`multica.exe daemon` 常驻（PID 见 `daemon.pid`，端口 `19514` = `MULTICA_DAEMON_PORT`）。
  - 日志：`C:\Users\<用户名>\.multica\daemon.log`（按大小轮转，旧日志为 `daemon-<时间戳>.log.gz`）、`daemon.err.log`、`daemon.id`。
  - 关键日志关键词：`task context`（含 `resume_session`）、`resuming session`、`codex thread resumed`、`skip pinning codex session`、`withholding resume pointer`、`task uses custom runtime profile command`。
- 自定义 runtime profile 脚本：`C:\Users\<用户名>\.multica\bin\codex-deepseek.cmd`
  - 职责：从注册表 `HKCU\Environment` 读 `DEEPSEEK_API_KEY`；设置 `CODEX_HOME=C:\Users\<用户名>\.multica\codex-deepseek`；调用 `C:\Users\<用户名>\.local\bin\codex.exe %*`。
  - **2026-08-05 已修补**（新增 junction 桥接），备份：`codex-deepseek.cmd.bak-20260805`。
- Profile 数据目录（独立 CODEX_HOME）：`C:\Users\<用户名>\.multica\codex-deepseek\`
  - `config.toml`：DeepSeek provider（`model="deepseek-v4-flash"`、`base_url="https://api.deepseek.com"`、`env_key="DEEPSEEK_API_KEY"`、`wire_api="responses"`、`requires_openai_auth=false`）。
  - `sessions\`：**共享会话库**（所有 profile 运行的 rollout 都写到这里）；`session_index.jsonl` 索引。
  - `skills\.system`（同全局系统技能）、`logs_2.sqlite`、`state_5.sqlite`、`goals_1.sqlite`、`memories_1.sqlite`、`installation_id`。
- Multica 任务模型：
  - 每次任务 daemon 注入 `CODEX_HOME=<workspace>\<task-id>\codex-home`（含 daemon 生成的托管 `config.toml`：sandbox、memories、shell_environment_policy 等），并用 `app-server --listen stdio://` 驱动 codex。
  - `reuse_workdir=true` 时沿用原任务的 workdir/codex-home（如本 issue 一直复用 `...\<任务ID>\`）；否则每个任务新建目录。
  - 会话固定/续接：运行结束 daemon 在**任务 CODEX_HOME** 中找当前 session 的 rollout 并 pin；下次运行 `resume_session=true` → `resuming session <id>` → `codex thread resumed`。**被取消（cancelled）的运行不会 pin**，下次仍是新会话。

## 5. cc-switch（CCSwitch）

- 桌面版：`AppData\Roaming\com.ccswitch.desktop`（`.window-state.json`、`app_paths.json`）+ `AppData\Local\com.ccswitch.desktop`（EBWebView 缓存）。
- CLI：`@hobeeliu/cc-switch`，包装脚本 `C:\Users\<用户名>\AppData\Roaming\TRAE SOLO CN\ModularData\ai-agent\vm\tools\node\cc-switch.ps1`（依赖 TRAE SOLO CN 的 node 环境），`cc-switch` 命令可用。
- 数据：`C:\Users\<用户名>\.cc-switch\`
  - `cc-switch.db`（SQLite）：核心表 `providers`（8 条）、`profiles`、`proxy_config`（本地代理 `127.0.0.1:15721`，当前 proxy_enabled=0）、`provider_health`、`usage_daily_rollups`、`proxy_request_logs`、`mcp_servers`、`skills` 等。
  - `providers` 关键条目（app_type/名称）：
    - `codex/公司`：`OPENAI_API_KEY` + config `model_provider="custom"`、`base_url="http://<中转站地址>:<端口>/"`、模型 `gpt-5.6-terra` → **当前全局生效**。
    - `codex/DeepSeek`：`OPENAI_API_KEY`（deepseek 的 key）+ config `base_url="https://api.deepseek.com"`、模型 `deepseek-v4-flash`。
    - `codex/OpenAI Official`（空模板）、`claude/default`（DeepSeek anthropic 兼容端点 `https://api.deepseek.com/anthropic`）、`claude/Claude Official`、`claude-desktop/Claude Desktop Official`、`gemini/Google Official`、`grokbuild/Grok Official`。
  - `settings.json`：通用设置（含 `common_config_codex` = 附加到 codex 配置的公共片段）。
  - `model-pricing.json`、`backups\`（`db_backup_*.db`）、`logs\`。
- 工作方式：切换 provider = **改写** `~/.codex/config.toml` + `~/.codex/auth.json`（codex）、`~/.claude/settings.json`（claude）。因此**手工改 `~/.codex/config.toml` 后若再切换 provider 会被覆盖**。

## 6. DeepSeek API 与公司中转站

- DeepSeek：
  - API Key：`DEEPSEEK_API_KEY`（注册表 `HKCU\Environment`，仅用户级）。
  - 端点：`https://api.deepseek.com`（OpenAI 兼容 `/responses`，`wire_api="responses"`）。
  - 使用方：Multica profile（`env_key="DEEPSEEK_API_KEY"`）、cc-switch `codex/DeepSeek`、Claude Code 遗留配置（anthropic 兼容路径）。
  - 模型名：`deepseek-v4-flash`（默认）、`deepseek-v4-pro`（1M 上下文）。
- 公司中转站：
  - 地址：`http://<中转站地址>:<端口>`（内网/远程，本机无该端口监听）。
  - 用途：Codex 全局（cc-switch「公司」provider）服务 `gpt-5.6-terra`（`/responses`）。
  - 故障记录：2026-08-05 曾返回 `502 Bad Gateway: Upstream request failed, url: http://<中转站地址>:<端口>/responses`，是当时转用 DeepSeek 的直接原因。

## 7. Claude Code（历史遗留，当前未启用）

- 数据目录：`C:\Users\<用户名>\.claude\`（settings.json、projects\、sessions\（当前为空）、plugins\、tasks\、telemetry\ 等）。
- `settings.json` 将 Claude 指向 DeepSeek：`ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic`、`ANTHROPIC_AUTH_TOKEN`（deepseek key）、模型 `deepseek-v4-pro/flash`。
- `claude` CLI 不在 PATH，无 Claude 桌面版 → **当前不参与运行**；保留说明是为了未来若重新启用时知晓其配置位置。

## 8. 辅助运行时与工具

| 组件 | 位置 / 版本 | 说明 |
| --- | --- | --- |
| Python | `AppData\Local\Programs\Python\Python311`（3.11.9） | Flask `server.py`、爬虫、技能脚本 |
| Rust | rustup：`C:\Users\<用户名>\.cargo\bin`（1.97.1，GNU 工具链）+ MinGW `C:\Users\<用户名>\w64devkit`（gcc 16.1.0，已补 `libgcc_eh.a`） | `mcp-server/`（Axum MCP 服务） |
| Node | `v22.16.0`（来自 TRAE SOLO CN 的 tools\node） | Codex node_repl/computer-use 运行时另有 `AppData\Local\OpenAI\Codex\runtimes\cua_node` |
| Git | `C:\Program Files\Git`（2.54.0.rc0.windows.1） | `D:\TeableDB` 仓库 |
| ShadowBot | `C:\Program Files\ShadowBot\shadowbot-6.2.23`（另有 `E:\ShadowBot`），`shadowbot.shell-cli.exe`；进程 ShadowBot.Shell/Explorer/ChromeBridge/UIAutomation.Provider | RPA 采集（某电商平台、某广告平台）；登录态敏感 |
| WPS | `AppData\Local\Kingsoft\WPS Office` | 报表截图使用 WPS 表格 COM（`ket.Application`），禁止回退 Excel.Application |
| Chrome 登录态 | `D:\TeableDB\data\chrome_profiles\` | 敏感，Git 已忽略 |
| TRAE SOLO CN / Trae CN | `AppData\Roaming\TRAE SOLO CN`、`AppData\Roaming\Trae CN` | AI IDE（提供 node 与 cc-switch CLI）；与本机自动化业务无直接依赖 |
| VS Code | `AppData\Local\Programs\Microsoft VS Code` | 已入 PATH |
| MySQL 客户端 | `D:\mysql\bin` | 已入 PATH |
| Clash Verge | 系统代理类工具 | 历史安装（readme 提到），不在本调查重点 |

环境变量要点（用户级 `HKCU\Environment`）：`Path`（含 `w64devkit\bin`、`.cargo\bin`、`.local\bin`、ShadowBot、Python311、Git、VS Code、`.multica\bin` 等）、`DEEPSEEK_API_KEY`、`SHADOWBOT_CULTURE=Zh_CN`、`SHADOWBOT_ROOT_X64`、`CLAUDE_CODE_GIT_BASH_PATH`。运行时由 Multica daemon 注入：`MULTICA_TASK_ID`、`MULTICA_TASK_SLOT`、`MULTICA_AGENT_ID`、`MULTICA_DAEMON_PORT`、`MULTICA_TOKEN`、`MULTICA_SERVER_URL`、`MULTICA_WORKSPACE_ID`、`CODEX_HOME`（任务级）。

## 9. 本机业务服务（TeableDB，简）

- 启动：`D:\TeableDB\start_unattended.bat`（常驻启动器，加载 `env.local.bat`、增量编译、守护重启）。
- 服务：Rust MCP `127.0.0.1:8800`（`mcp-server\target\debug\teable-mcp-server.exe`）、Flask `127.0.0.1:8799`（`python server.py`）。
- 日志：`data\logs\mcp_console.log`、`data\logs\flask_server.log`、`data\logs\launcher.pid`。
- 定时任务：`daily-report` cron `0 40 8 * * *`（内存态，重启后恢复代码默认值）；详见 `document/architecture.md`、`runbook.md`。
- 全局 Codex 技能：`jd-report-delivery-check`（`check_report.py` / `recover_report.py`）。

## 10. 历史问题专项：会话上下文无法恢复（2026-08-05 修复）

- 现象：Multica 的 DeepSeek profile 每次运行都是「新会话」，`本次是新会话，之前的对话上下文未能恢复`。
- 根因：
  1. Multica daemon 每次任务注入 `CODEX_HOME=<workspace>\<task-id>\codex-home`，期望 codex 把会话 rollout 写进该目录；运行结束时据此 pin 会话 ID，下次 `resume_session=true` 续接。
  2. `codex-deepseek.cmd` 把 `CODEX_HOME` 强制改为共享的 `.multica\codex-deepseek`（为了读到 DeepSeek 配置）。
  3. 结果 rollout 全落在共享目录，任务目录 `sessions` 为空 → daemon 报 `skip pinning codex session: rollout not present before run ended` 与 `withholding resume pointer and flagging continuity gap` → 每次 `resume_session=false`。
- 修复（无需重启服务，daemon 每次重新执行脚本）：
  - `codex-deepseek.cmd` 保留 daemon 注入的任务 `CODEX_HOME`（`%CODEX_HOME%`，失败时回退 `%CD%\..\codex-home`），并在启动 codex 前把任务目录 `sessions` 用 **junction** 桥接到共享 `sessions`（`mklink /J`；先 `rmdir` 掉 daemon 建的空目录）。DeepSeek 配置不变。备份 `codex-deepseek.cmd.bak-20260805`。
- 验证：
  - 2026-08-05 21:58 与 2026-08-06 15:25 的两次运行日志均为 `resume_session=true` → `resuming session session_id=<会话ID>` → `codex thread resumed thread_id=<会话ID>`，且无 `withholding`；会话 ID 未新建，rollout 持续追加。
  - 边界：运行被**取消**（cancelled）时不 pin，下一次仍是新会话（2026-08-06 15:10 的 `<运行ID>` 被取消，15:21 的 `<运行ID>` 未续接，属预期行为）。

## 11. 更新工具链时的注意事项

- **不要改 `codex-deepseek.cmd` 的 `CODEX_HOME` 覆盖逻辑**，否则会话续接会再次失效（第 10 节）。
- 调整 DeepSeek 模型/参数：只改 `C:\Users\<用户名>\.multica\codex-deepseek\config.toml`（如 `model`、`model_reasoning_effort`）；保持 `wire_api="responses"`。
- 切换 cc-switch 全局 provider 会改写 `~/.codex/config.toml` 与 `auth.json`；Multica 的 DeepSeek profile 不受影响。手工改全局配置前先想清楚会不会被下次切换覆盖。
- 升级 Codex CLI：`codex update` 更新 `.local\bin\codex.exe`；桌面版由 WindowsApps 更新。升级后检查 `config.toml` 中 `CODEX_CLI_PATH`、`SKY_CUA_NATIVE_PIPE_DIRECTORY`、`NODE_REPL_*` 等是否随版本变化（桌面版更新会改这些值）。
- 升级 Multica：替换 `.multica\bin\multica.exe` 后，保留 `config.json` 的 token 与 `profile_command_overrides`；daemon 重启会轮转 `daemon.log`。
- 新增技能：放 `~/.codex\skills\` 或 profile 的 `skills\`；不要提交密钥/Cookie/登录态。
- 会话数据：共享会话库在 `.multica\codex-deepseek\sessions`；任务目录 `sessions` 只是 junction，清理任务目录不会删共享会话（junction 本身）。
- 文档纪律（见 `document/agent-guide.md`）：改代码/配置必须同步更新对应文档；本文件在涉及 AI 工具链变更时也要更新。

## 12. 问题诊断速查表

| 现象 | 检查位置 | 处理 |
| --- | --- | --- |
| 会话无法恢复 / 每次都是新会话 | `.multica\daemon.log` 搜 `withholding resume pointer`、`resume_session` | 确认 `codex-deepseek.cmd` 的 junction 逻辑存在；确认任务 codex-home 的 `sessions` 是 Junction；确认上轮未 cancelled |
| DeepSeek 报错 | `.multica\codex-deepseek\config.toml`、`DEEPSEEK_API_KEY` | 检查 `wire_api`、key 是否有效 |
| 全局 Codex 报 502/超时 | `~/.codex/config.toml` 的 `base_url`、中转站 <中转站地址>:<端口> 可用性 | 用 cc-switch 切换 provider（如公司→DeepSeek） |
| codex 配置解析失败 | 对应 CODEX_HOME 的 `config.toml` | `wire_api` 必须 `responses`（`chat` 已废弃） |
| Multica daemon 异常 | `.multica\daemon.log`（`.log.gz` 历史）、`daemon.err.log` | 检查 `daemon.pid` 是否存活、端口 19514 |
| 业务服务异常 | `D:\TeableDB\data\logs\` | 见 `runbook.md` |

## 13. 敏感信息边界

以下位置含真实密钥/令牌，**禁止**写入文档、提交 Git 或对外发送：

- `~/.codex\auth.json`（OPENAI_API_KEY）
- `~/.multica\config.json`（token）
- 注册表 `HKCU\Environment` 的 `DEEPSEEK_API_KEY`
- `~/.claude\settings.json`（ANTHROPIC_AUTH_TOKEN）
- `~/.cc-switch\cc-switch.db` 的 `providers.settings_config`
- `D:\TeableDB\data\chrome_profiles\`（Chrome 登录态）、钉钉凭据（`DINGTALK_APP_KEY/SECRET`）

## 14. 相关文档索引

- 本机业务文档：`document/` 下的 `project-overview.md`、`architecture.md`、`runbook.md`、`agent-guide.md`、`api-reference.md`、`data-contracts.md`、`jd-report-pipeline.md`、`automation.md`、`mcp-server.md`、`dingtalk.md`、`tmall.md`、`work-archive-and-assessment.md`。
- 根目录 `readme.md` 为文档索引；`D:\TeableDB\architecture.md`、`agent.md` 为工作区说明与运行手册（业务侧）。
