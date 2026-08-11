# 运行手册

## 常驻启动

从仓库根目录执行：

```bat
D:\TeableDB\start_unattended.bat
```

脚本会加载未跟踪的 `env.local.bat`（若存在）、增量构建 Rust 服务、将运行输出镜像写入 `data/logs/mcp_console.log`，并在 MCP 异常退出后等待 10 秒重启。MCP 会按需拉起和守护 Flask，Flask 日志为 `data/logs/flask_server.log`。

使用当前 Windows 用户启动，不能使用 SYSTEM：Chrome 登录态属于当前用户。Windows 必须在 08:40 前保持唤醒；启动器不会修改电源策略。启动 `start_unattended.bat` 后保留其黑色 `cmd` 窗口，可实时查看 Rust 的信息与错误输出；控制台镜像追加写入 `data/logs/mcp_console.log`。

## 健康检查

```powershell
Invoke-WebRequest http://127.0.0.1:8800/health -UseBasicParsing
Invoke-WebRequest http://127.0.0.1:8799/api/health -UseBasicParsing
```

查看 MCP 运行状态和任务：向 `http://127.0.0.1:8800/mcp` 发起 MCP `initialize` 后调用 `runtime_info`、`list_scheduled_tasks`。接口与调用格式见 [MCP 服务](mcp-server.md)。

## 日报验收与补救

正式交付必须同时存在昨天的 `日报-YYYYMMDD.xlsx` 和 `screenshots\日报-YYYYMMDD-报表.png`，且两者非空。检查可见启动器窗口或 `data/logs/mcp_console.log`，以及 `data/logs/flask_server.log` 中最后一个失败工序；不要运行 Playwright 下载器或旧的 `recover_report.py`。

若 8800 和 8799 健康，Agent 可通过 MCP 直接重跑完整严格链路：

```powershell
$request = @{
  jsonrpc = '2.0'
  id = 1
  method = 'tools/call'
  params = @{ name = 'run_service'; arguments = @{ service = 'daily-report'; params = @{} } }
} | ConvertTo-Json -Depth 8
Invoke-RestMethod -Uri 'http://127.0.0.1:8800/mcp' -Method Post -ContentType 'application/json' -Body $request
```

该命令会重新执行影刀默认横版、影刀某广告平台、严格制表、截图和影刀钉钉发送。若只需恢复某个已明确失败的步骤，按 [某电商平台日报管线](jd-report-pipeline.md) 的单工序边界调用 Flask；截图失败只重跑截图，禁止重跑上游。钉钉发送失败时保留日报和截图，排除群聊/客户端问题后只重跑 `jd-dingtalk-shadowbot-send`，不要重新下载或制表。

## 常见故障

| 现象 | 检查顺序 | 处理边界 |
| --- | --- | --- |
| MCP 未启动 | 可见启动器窗口、`mcp_console.log`、`cargo build`、8800 端口 | 从启动器重新启动；不要手工杀无关进程 |
| Flask 不健康 | `flask_server.log`、`python server.py` 导入错误 | 先修复依赖或代码，再由 MCP 守护恢复 |
| 影刀要求登录 | 影刀客户端状态、应用运行日志、页面是否已登录 | 在当前 Windows 用户的影刀浏览器中完成登录；禁止提交 Cookie |
| 下载成功但日报失败 | 原始文件表头、模板工作表、`JD.db` | 保留输入文件，修复兼容逻辑后用该文件重跑 |
| 日报已生成但截图失败 | Excel/WPS 进程、工作表名、截图日志 | 不重做日报；单独调用截图接口，截图成功前任务仍未完成 |
| 截图已生成但钉钉发送失败 | 影刀“钉钉群文件发送”日志、钉钉客户端登录态、置顶的“某企业数据群” | 不重做报表；只重跑钉钉发送服务，确认不会误发群聊 |
| cost/ROI 异常 | 本次时间戳 JSON、同日数据库快照、页面可见数值 | 不手改业务金额；修正后重采集，SQLite 金额不一致会明确阻断 |

## 安全与恢复限制

- 不提交 `.env`、`env.local.bat`、Chrome 档案、Cookie、钉钉凭证、日志或真实业务数据。
- 不手工篡改 `JD.db` 的金额。确需修复时，先记录原因和唯一记录 ID，再通过采集函数重新写入。
- 钉钉发送已接入 `daily-report` 的最后一步；它只消费截图成功后的本地 PNG，不能影响日报和截图落盘。
