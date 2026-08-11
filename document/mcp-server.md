# MCP 服务与调度

## 服务

Rust 服务位于 `mcp-server/`，以 Axum/Tokio 运行。默认端口为 `8800`，可用 `MCP_PORT` 覆盖；Flask 地址由 `FLASK_URL` 指定，默认 `http://127.0.0.1:8799`。

| HTTP 端点 | 用途 |
| --- | --- |
| `GET /` | 服务信息 |
| `GET /health` | MCP 进程健康检查 |
| `GET /api/runtime` | 运行时、任务和 Flask 守护状态 |
| `POST /mcp` | Streamable HTTP MCP JSON-RPC 入口 |

MCP 客户端配置示例：

```toml
[mcp_servers.teable]
url = "http://127.0.0.1:8800/mcp"
```

## MCP 工具

| 工具 | 用途 |
| --- | --- |
| `runtime_info` | 启动时间、运行时长、服务清单、任务数量、Flask 守护状态 |
| `service_status` | 查询 Flask 服务状态 |
| `run_service` | 运行注册服务，包括 `daily-report` |
| `list_scheduled_tasks` | 查看内存任务、下次执行和上次结果 |
| `create_scheduled_task` | 创建/替换内存定时任务，使用六段 cron |
| `delete_scheduled_task` | 删除内存定时任务 |

服务注册表是 `mcp-server/src/services.rs`。新增或改名服务时，同步修改注册表、Flask 路由（如适用）、本文件、[API 参考](api-reference.md) 和 [Agent 开发指南](agent-guide.md)。

## 默认任务与守护

| ID | cron | 服务 | 说明 |
| --- | --- | --- |
| `health_check` | `0 */10 * * * *` | `health-check` | 每 10 分钟检查 Flask |
| `daily_report` | `0 40 8 * * *` | `daily-report` | 每日 08:40 生成某电商平台日报并落盘 |

cron 使用本地时区，内部记录转换为 UTC。调度器每 20 秒扫描一次；任务执行在锁外异步运行，结果写入 `last_status`。任务表只在内存中，MCP 重启后动态任务丢失，恢复上述默认任务。

Flask 守护在启动时检查 `/api/health`，不可用时以 `PYTHON server.py` 拉起，并持续健康检查。配置 `FLASK_WORKSPACE`、`FLASK_LOG_FILE` 可覆盖工作目录和日志路径。

## 编译与验证

```powershell
Set-Location D:\TeableDB\mcp-server
cargo build
```

本机使用 GNU Rust 工具链和 `C:\Users\<用户名>\w64devkit`。不要把 `target/` 提交到 Git。改动 cron 或每日任务时，先用独立低副作用服务验证调度，再允许其触发下载、写库或发送操作。
