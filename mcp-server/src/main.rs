//! TeableDB MCP 服务器
//!
//! 一个 Axum 服务：
//! - 全局 Tokio 运行时 + 共享 AppState（服务注册表、定时任务表）
//! - `POST /mcp` 暴露 MCP（Model Context Protocol）接口，供 AI 助手发现与调用工具
//! - 内置 cron 调度器，定时调用 Flask 服务执行业务管线
//!
//! 启动: cargo run
//! 环境变量: MCP_PORT(默认 8800), FLASK_URL(默认 http://127.0.0.1:8799)

mod mcp;
mod scheduler;
mod services;
mod supervisor;
mod daily_business;

use std::sync::Arc;

use axum::extract::State;
use axum::http::StatusCode;
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{json, Value};
use tokio::net::TcpListener;
use tracing::{error, info};

use services::{AppState, ServiceSpec};

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt()
        .with_max_level(tracing::Level::INFO)
        .init();

    let state = Arc::new(AppState::new());
    let app = Router::new()
        .route("/", get(index))
        .route("/health", get(health))
        .route("/api/runtime", get(runtime_ep))
        .route("/mcp", post(mcp::mcp_post).get(mcp::mcp_get))
        .with_state(state.clone());

    let port: u16 = std::env::var("MCP_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(8800);
    let addr = format!("127.0.0.1:{port}");
    // Bind the port first, then wake Flask, avoiding a half-started state
    // where Flask is up but the MCP port could not be bound.
    let listener = TcpListener::bind(&addr).await?;
    info!("TeableDB MCP 服务器已启动: http://{addr}/mcp");

    // Flask 守护：启动时自动唤醒 server.py 并确认存活（否则记录报告，后台循环负责重启）
    match state.supervisor.ensure_alive().await {
        Ok(()) => info!("Flask 守护就绪"),
        Err(e) => error!("Flask 守护启动报告: {e}"),
    }
    supervisor::spawn_supervisor(state.supervisor.clone());
    scheduler::spawn_scheduler(state.clone());

    axum::serve(listener, app).await?;
    Ok(())
}

async fn index(State(state): State<Arc<AppState>>) -> Json<Value> {
    Json(json!({
        "app": "TeableDB MCP 服务器",
        "mcp_endpoint": "/mcp",
        "runtime": "/api/runtime",
        "services": ServiceSpec::names(),
        "started_at": state.started_at,
    }))
}

async fn health() -> (StatusCode, Json<Value>) {
    (StatusCode::OK, Json(json!({"ok": true})))
}

async fn runtime_ep(State(state): State<Arc<AppState>>) -> Json<Value> {
    Json(mcp::runtime_info_payload(&state))
}
