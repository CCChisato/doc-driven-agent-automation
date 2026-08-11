# operation-agent-server 配置调查与运维备份说明

生成时间（UTC）：2026-08-07

## 2026-08-07：Multica 公司 API 运行时切换

当前工作区的 Multica 自定义运行时 ID
`<运行时ID>` 已从个人 DeepSeek 运行时切换为
`Codex Company API`。本机命令覆写为
`C:\Users\<用户名>\.multica\bin\codex-company.cmd`，其独立
`CODEX_HOME` 为 `C:\Users\<用户名>\.multica\codex-company`。

该配置使用公司中转站的 Responses API、模型 `gpt-5.6-terra`；密钥仅保存在本机受限
配置中，不记录在本文档或项目仓库。已完成两项验证：公司 API 的 `/v1/models` 返回 HTTP
200；通过该运行时的最小 Codex 请求成功返回预期结果。Multica 守护进程已在切换后重启。

注意：`C:\Users\<用户名>\.multica\config.json` 必须以无 BOM 的 UTF-8 写入；带 BOM
会导致 Multica CLI 报“未配置服务器”。

## 结论

本机运行的是 Windows 主机。ChatGPT Desktop 与 Codex CLI 均由
`C:\Users\<用户名>\Codex\_internal\app\` 提供；配置根目录为用户级
`C:\Users\<用户名>\.codex`。本次 Multica 智能体不使用默认用户级根目录，
而是由进程环境变量 `CODEX_HOME` 显式重定向到任务级目录。Cockpit Tools 并无单独的
用户配置根目录，当前通过 Codex 的 `model_catalog_json` 配置项读取模型目录文件。

## 实际生效配置位置

| 使用方 | 可执行文件 / 运行入口 | 实际配置文件 | 说明 |
| --- | --- | --- | --- |
| Cockpit Tools | ChatGPT/Codex 运行时 | `C:\Users\<用户名>\.codex\cockpit-provider-model-catalog.json` | 由 `config.toml` 的 `model_catalog_json` 引用；任务级文件内容相同。 |
| ChatGPT App（桌面端） | `C:\Users\<用户名>\Codex\_internal\app\ChatGPT.exe` | `C:\Users\<用户名>\.codex\config.toml` | 含 `[desktop]` 桌面偏好和插件/MCP 配置。 |
| ChatGPT CLI / Codex CLI | `C:\Users\<用户名>\Codex\_internal\app\resources\codex.exe` | `C:\Users\<用户名>\.codex\config.toml` | 默认用户级 CLI 配置。 |
| Multica 智能体（本任务） | `D:\work\agent_runtime\multica.exe` 与 Codex 运行时 | `C:\Users\<用户名>\multica_workspaces\<工作区ID>\<任务ID>\codex-home\config.toml` | `CODEX_HOME` 已指向此目录；该文件中的 Multica 管理段由守护进程重建。 |
| Multica 守护进程 / CLI | `D:\work\agent_runtime\multica.exe` | `C:\Users\<用户名>\.multica\config.json` | 包含服务地址、工作区和身份凭据。 |

未发现 `C:\Users\<用户名>\AppData\Roaming\ChatGPT`、
`C:\Users\<用户名>\AppData\Local\ChatGPT`、`...\OpenAI` 等独立 ChatGPT
用户配置目录。本机桌面端配置应以 `.codex` 目录为准。

## 备份包内容与校验

备份根目录：`D:\work\operation-agent-server-config-backup-2026-08-07`

| 备份文件 | 原始文件 | SHA-256（原始文件） | 处理方式 |
| --- | --- | --- | --- |
| `chatgpt-codex-user-config.toml` | `C:\Users\<用户名>\.codex\config.toml` | `2F9602DE973DEEF4B3B2536F41545DE2326B375CC4DFA095C3A95CFB71BFB35A` | 脱敏：Bearer token 置换为占位符。 |
| `multica-agent-config.toml` | `...\<任务ID>\codex-home\config.toml` | `081CF9338AF157AF91D1F367C2451E2C1D0B345ED686BB9F82C265C99CC7AEB2` | 脱敏：Bearer token 置换为占位符。 |
| `cockpit-provider-model-catalog.json` | 两个 Codex 根目录中的同名文件 | `8A20F920982B3CFB42BD16FFE8EDCA457B6D100322468F0E6DC1430EFF507D9A` | 原样备份；两份源文件哈希相同。 |
| `multica-cli-config.json` | `C:\Users\<用户名>\.multica\config.json` | `6DFC5493E58F6C4BDB633A6CCD2961AF91BC4603A67A6A89DA78DA3CC0B84550` | 脱敏：token 置换为占位符。 |

## 安全边界

以下文件含登录或访问凭据，未被复制或随 Multica 附件发送：

- `C:\Users\<用户名>\.codex\auth.json`
- `...\<任务ID>\codex-home\auth.json`
- 原始（未脱敏）`config.toml` 和 `C:\Users\<用户名>\.multica\config.json`

恢复时先还原脱敏配置的非凭据项，再按当前运维流程重新登录或签发对应令牌；不要把
占位符替换为历史令牌。Multica 管理段标有 `multica-managed`，不得手工改动，否则守护
进程会在后续运行中覆盖。

## 日常运维操作

1. 查看 Codex 当前配置根：`$env:CODEX_HOME`。为空时默认检查 `%USERPROFILE%\.codex`。
2. 修改桌面端/CLI 非凭据设置前，先备份 `config.toml`；桌面端退出后再修改，重启生效。
3. Multica 相关问题优先检查 `%USERPROFILE%\.multica\config.json`、`daemon.log` 和
   `daemon.err.log`。不要在工单、聊天或附件中传递其中的 token。
4. Cockpit 模型可用性异常时，核对 `config.toml` 中 `model_catalog_json` 指向的目录文件是否
   存在、哈希是否变化，并确认本地服务地址可达。
5. 若任务级 `CODEX_HOME` 目录被清理，智能体将失去本任务的配置根；重新创建任务或由
   Multica 守护进程生成配置，不建议从旧任务目录直接复用凭据。

## 软件定位

- ChatGPT Desktop：`C:\Users\<用户名>\Codex\_internal\app\ChatGPT.exe`，产品版本 `151.0.7922.71`。
- Codex CLI：`C:\Users\<用户名>\Codex\_internal\app\resources\codex.exe`。
- Multica CLI：`D:\work\agent_runtime\multica.exe`。
