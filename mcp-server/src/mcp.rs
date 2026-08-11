//! MCP（Model Context Protocol）实现
//!
//! 采用 Streamable HTTP 传输的最小子集：
//! - `POST /mcp` 接收 JSON-RPC 2.0 消息，回复 `application/json`
//! - 客户端声明 `Accept: text/event-stream` 时，回复以 SSE 事件包裹
//! - 支持 initialize / ping / tools/list / tools/call / 通知类消息

use std::sync::Arc;

use axum::body::Bytes;
use axum::extract::State;
use axum::http::{header, HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use serde_json::{json, Value};

use crate::scheduler::ScheduledTask;
use crate::services::{AppState, ServiceSpec};

const PROTOCOL_VERSION: &str = "2025-06-18";

/// GET /mcp：本服务器不主动推送消息，直接返回 405。
pub async fn mcp_get() -> Response {
    (
        StatusCode::METHOD_NOT_ALLOWED,
        [(header::ALLOW, "POST")],
        "MCP: 请使用 POST /mcp 发送 JSON-RPC 请求",
    )
        .into_response()
}

/// POST /mcp：MCP 入口。
pub async fn mcp_post(
    State(state): State<Arc<AppState>>,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let message: Value = match serde_json::from_slice(&body) {
        Ok(v) => v,
        Err(e) => return json_rpc_error(None, -32700, &format!("无效的 JSON-RPC 请求: {e}"), &headers),
    };

    let id = message.get("id").cloned();
    let method = message
        .get("method")
        .and_then(|m| m.as_str())
        .unwrap_or("")
        .to_string();
    let params = message
        .get("params")
        .cloned()
        .unwrap_or_else(|| json!({}));

    // 通知类消息不需要回复
    if method.starts_with("notifications/") {
        return StatusCode::ACCEPTED.into_response();
    }

    let outcome: Result<Value, (i64, String)> = match method.as_str() {
        "initialize" => Ok(handle_initialize(&message)),
        "ping" => Ok(json!({})),
        "tools/list" => Ok(tools_list()),
        "tools/call" => handle_tools_call(&state, &params).await,
        "shutdown" => Ok(json!(null)),
        other => Err((
            -32601,
            format!("未知方法: {other}（支持 initialize/ping/tools/list/tools/call）"),
        )),
    };

    match outcome {
        Ok(result) => json_rpc_response(id, result, &headers),
        Err((code, message)) => json_rpc_error(id, code, &message, &headers),
    }
}

fn handle_initialize(message: &Value) -> Value {
    let client_version = message
        .get("params")
        .and_then(|p| p.get("protocolVersion"))
        .and_then(|v| v.as_str())
        .unwrap_or(PROTOCOL_VERSION);
    json!({
        "protocolVersion": client_version,
        "capabilities": {
            "tools": {}
        },
        "serverInfo": {
            "name": "teable-mcp-server",
            "version": env!("CARGO_PKG_VERSION")
        }
    })
}

fn tools_list() -> Value {
    json!({
        "tools": [
            {
                "name": "runtime_info",
                "description": "查看全局运行时状态、启动时间、已注册服务与定时任务数量",
                "inputSchema": {"type": "object", "properties": {}}
            },
            {
                "name": "service_status",
                "description": "查询服务状态（默认健康检查；可指定服务名如 shadowbot-status）",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string", "description": "服务名，如 health-check / shadowbot-status"}
                    }
                }
            },
            {
                "name": "run_service",
                "description": "运行已注册服务（通过 Flask 执行层调用影刀/脚本）",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "service": {
                            "type": "string",
                            "enum": ServiceSpec::names(),
                            "description": "服务名"
                        },
                        "params": {
                            "type": "object",
                            "description": "传给目标服务的参数，例如 jd-download 的 max_wait；daily-report 由 Rust 严格编排"
                        },
                        "timeout": {"type": "number", "description": "等待秒数，默认 3600"}
                    },
                    "required": ["service"]
                }
            },
            {
                "name": "list_scheduled_tasks",
                "description": "列出全部定时任务（含下次执行时间与上次结果）",
                "inputSchema": {"type": "object", "properties": {}}
            },
            {
                "name": "create_scheduled_task",
                "description": "新建或更新定时任务（cron 为 6 段：秒 分 时 日 月 周，如 0 30 8 * * * 表示每天 08:30）",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "留空自动生成；传入已有 id 则更新"},
                        "name": {"type": "string", "description": "任务名称"},
                        "cron": {"type": "string", "description": "6 段 cron 表达式"},
                        "service": {"type": "string", "description": "要调用的服务名"},
                        "params": {"type": "object", "description": "传给服务的参数"},
                        "enabled": {"type": "boolean", "description": "是否启用，默认 true"}
                    },
                    "required": ["name", "cron", "service"]
                }
            },
            {
                "name": "delete_scheduled_task",
                "description": "删除定时任务",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"}
                    },
                    "required": ["id"]
                }
            }
        ]
    })
}

async fn handle_tools_call(state: &Arc<AppState>, params: &Value) -> Result<Value, (i64, String)> {
    let name = params
        .get("name")
        .and_then(|n| n.as_str())
        .ok_or((-32602, "缺少工具名 name".to_string()))?;
    let args = params
        .get("arguments")
        .cloned()
        .unwrap_or_else(|| json!({}));

    let result: Result<Value, String> = match name {
        "runtime_info" => Ok(runtime_info_payload(state)),
        "service_status" => service_status(state, &args).await,
        "run_service" => run_service_tool(state, &args).await,
        "list_scheduled_tasks" => list_tasks(state),
        "create_scheduled_task" => create_task(state, &args),
        "delete_scheduled_task" => delete_task(state, &args),
        other => Err(format!("未知工具: {other}")),
    };

    match result {
        Ok(value) => Ok(json!({
            "content": [{"type": "text", "text": serde_json::to_string_pretty(&value).unwrap_or_else(|_| value.to_string())}],
            "isError": false
        })),
        Err(err) => Ok(json!({
            "content": [{"type": "text", "text": err}],
            "isError": true
        })),
    }
}

/// 全局运行时信息（工具与 /api/runtime 共用）。
pub fn runtime_info_payload(state: &AppState) -> Value {
    let task_count = state.tasks.lock().map(|t| t.len()).unwrap_or(0);
    let uptime = state.started_instant.elapsed().as_secs();
    json!({
        "server": "teable-mcp-server",
        "version": env!("CARGO_PKG_VERSION"),
        "started_at": state.started_at,
        "uptime_secs": uptime,
        "flask_url": state.flask_url,
        "services": ServiceSpec::all().iter().map(|s| {
            json!({"name": s.name, "method": s.method, "path": s.path, "description": s.description})
        }).collect::<Vec<_>>(),
        "scheduled_task_count": task_count,
        "flask_supervisor": state.supervisor.snapshot(),
    })
}

async fn service_status(state: &AppState, args: &Value) -> Result<Value, String> {
    let name = args
        .get("service")
        .and_then(|s| s.as_str())
        .unwrap_or("health-check");
    let result = state.run_service(name, &json!({})).await?;
    Ok(json!({"service": name, "result": result}))
}

async fn run_service_tool(state: &AppState, args: &Value) -> Result<Value, String> {
    let name = args
        .get("service")
        .and_then(|s| s.as_str())
        .ok_or("缺少 service 参数")?;
    let params = args
        .get("params")
        .cloned()
        .unwrap_or_else(|| json!({}));
    let timeout = args
        .get("timeout")
        .and_then(|t| t.as_u64())
        .unwrap_or(3600);
    let future = state.run_service(name, &params);
    let result = tokio::time::timeout(std::time::Duration::from_secs(timeout), future)
        .await
        .map_err(|_| format!("服务 {name} 执行超时（{timeout}s）"))??;
    Ok(json!({"service": name, "result": result}))
}

fn list_tasks(state: &AppState) -> Result<Value, String> {
    let tasks = state.tasks.lock().map_err(|e| e.to_string())?;
    Ok(json!({
        "tasks": tasks.iter().map(ScheduledTask::to_json).collect::<Vec<_>>()
    }))
}

fn create_task(state: &AppState, args: &Value) -> Result<Value, String> {
    let name = args
        .get("name")
        .and_then(|v| v.as_str())
        .ok_or("缺少 name")?
        .to_string();
    let cron_expr = args
        .get("cron")
        .and_then(|v| v.as_str())
        .ok_or("缺少 cron 表达式")?
        .to_string();
    let service = args
        .get("service")
        .and_then(|v| v.as_str())
        .ok_or("缺少 service")?
        .to_string();
    if ServiceSpec::get(&service).is_none() {
        return Err(format!("未知服务: {service}"));
    }
    let params = args
        .get("params")
        .cloned()
        .unwrap_or_else(|| json!({}));
    let enabled = args
        .get("enabled")
        .and_then(|v| v.as_bool())
        .unwrap_or(true);
    let id = args
        .get("id")
        .and_then(|v| v.as_str())
        .map(|s| s.to_string())
        .unwrap_or_else(|| format!("task_{}", chrono::Utc::now().timestamp_millis()));

    let new_task = ScheduledTask::new(&id, &name, &cron_expr, &service, params, enabled)?;
    let mut tasks = state.tasks.lock().map_err(|e| e.to_string())?;
    if let Some(existing) = tasks.iter_mut().find(|t| t.id == id) {
        *existing = new_task.clone();
    } else {
        tasks.push(new_task.clone());
    }
    Ok(json!({"created_or_updated": id, "task": new_task.to_json()}))
}

fn delete_task(state: &AppState, args: &Value) -> Result<Value, String> {
    let id = args
        .get("id")
        .and_then(|v| v.as_str())
        .ok_or("缺少 id")?;
    let mut tasks = state.tasks.lock().map_err(|e| e.to_string())?;
    let before = tasks.len();
    tasks.retain(|t| t.id != id);
    if tasks.len() == before {
        Err(format!("未找到任务: {id}"))
    } else {
        Ok(json!({"deleted": id}))
    }
}

// ---------- JSON-RPC 响应 ----------

fn json_rpc_response(id: Option<Value>, result: Value, headers: &HeaderMap) -> Response {
    let payload = json!({
        "jsonrpc": "2.0",
        "id": id.unwrap_or(Value::Null),
        "result": result
    });
    render(payload, headers)
}

fn json_rpc_error(id: Option<Value>, code: i64, message: &str, headers: &HeaderMap) -> Response {
    let payload = json!({
        "jsonrpc": "2.0",
        "id": id.unwrap_or(Value::Null),
        "error": {"code": code, "message": message}
    });
    render(payload, headers)
}

fn render(payload: Value, headers: &HeaderMap) -> Response {
    let body = payload.to_string();
    let wants_sse = headers
        .get(header::ACCEPT)
        .and_then(|v| v.to_str().ok())
        .map(|a| a.contains("text/event-stream"))
        .unwrap_or(false);
    if wants_sse {
        let sse = format!("event: message\ndata: {body}\n\n");
        (
            StatusCode::OK,
            [(header::CONTENT_TYPE, "text/event-stream")],
            sse,
        )
            .into_response()
    } else {
        (
            StatusCode::OK,
            [(header::CONTENT_TYPE, "application/json")],
            body,
        )
            .into_response()
    }
}
