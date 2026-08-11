//! Flask 守护进程：Rust 服务器启动时自动唤醒 server.py，确认存活；
//! 之后周期性健康检查，异常（连续失败）时自动重启并记录状态。

use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use reqwest::Client;
use serde_json::{json, Value};
use tokio::process::Command;
use tokio::time::{interval, timeout};
use tracing::{error, info, warn};

const DEFAULT_FLASK_URL: &str = "http://127.0.0.1:8799";
const DEFAULT_WORKSPACE: &str = r"D:\TeableDB";
const DEFAULT_LOG_FILE: &str = r"D:\TeableDB\data\logs\flask_server.log";

/// Flask 子进程守护句柄。
pub struct FlaskSupervisor {
    flask_url: String,
    python_cmd: String,
    cwd: PathBuf,
    log_path: PathBuf,
    client: Client,
    child: Mutex<Option<tokio::process::Child>>,
    alive: AtomicBool,
    managed_by_us: AtomicBool,
    restarts: AtomicU32,
    consecutive_failures: AtomicU32,
    last_error: Mutex<String>,
}

impl FlaskSupervisor {
    pub fn new() -> Self {
        let flask_url = std::env::var("FLASK_URL")
            .unwrap_or_else(|_| DEFAULT_FLASK_URL.to_string());
        let python_cmd = std::env::var("PYTHON").unwrap_or_else(|_| "python".to_string());
        let cwd = PathBuf::from(
            std::env::var("FLASK_WORKSPACE")
                .unwrap_or_else(|_| DEFAULT_WORKSPACE.to_string()),
        );
        let log_path = PathBuf::from(
            std::env::var("FLASK_LOG_FILE")
                .unwrap_or_else(|_| DEFAULT_LOG_FILE.to_string()),
        );
        let client = Client::builder()
            .timeout(Duration::from_secs(5))
            .build()
            .expect("构建守护 HTTP 客户端失败");
        Self {
            flask_url,
            python_cmd,
            cwd,
            log_path,
            client,
            child: Mutex::new(None),
            alive: AtomicBool::new(false),
            managed_by_us: AtomicBool::new(false),
            restarts: AtomicU32::new(0),
            consecutive_failures: AtomicU32::new(0),
            last_error: Mutex::new(String::new()),
        }
    }

    /// 启动时调用：确认 Flask 存活，否则自动拉起并等待就绪。
    pub async fn ensure_alive(&self) -> Result<(), String> {
        match self.check_once().await {
            Ok(()) => {
                self.alive.store(true, Ordering::SeqCst);
                *self.last_error.lock().unwrap_or_else(|e| e.into_inner()) = String::new();
                info!("Flask 守护: server.py 已存活 ({})", self.flask_url);
                Ok(())
            }
            Err(e) => {
                warn!("Flask 守护: server.py 未存活 ({e})，尝试自动启动");
                let pid = self.spawn_flask().await?;
                info!("Flask 守护: 已启动 python server.py (pid={pid})，等待就绪...");
                let mut last_err = String::new();
                for _ in 0..6 {
                    tokio::time::sleep(Duration::from_secs(5)).await;
                    match self.check_once().await {
                        Ok(()) => {
                            self.alive.store(true, Ordering::SeqCst);
                            *self.last_error.lock().unwrap_or_else(|e| e.into_inner()) =
                                String::new();
                            info!("Flask 守护: server.py 启动成功 (pid={pid})");
                            return Ok(());
                        }
                        Err(e2) => {
                            self.alive.store(false, Ordering::SeqCst);
                            last_err = e2.clone();
                            error!("Flask 守护: 启动等待中健康检查失败: {e2}");
                        }
                    }
                }
                let msg =
                    format!("Flask 守护: server.py 启动后 30 秒内仍未就绪（最后错误: {last_err}）");
                *self.last_error.lock().unwrap_or_else(|e| e.into_inner()) = msg.clone();
                Err(msg)
            }
        }
    }

    /// 一次健康检查：GET /api/health，要求 200 且 ok=true。
    pub async fn check_once(&self) -> Result<(), String> {
        let url = format!("{}/api/health", self.flask_url.trim_end_matches('/'));
        let res = timeout(Duration::from_secs(5), self.client.get(&url).send())
            .await
            .map_err(|_| "健康检查超时".to_string())?
            .map_err(|e| format!("健康检查请求失败: {e}"))?;
        if !res.status().is_success() {
            return Err(format!("健康检查 HTTP {}", res.status().as_u16()));
        }
        let text = res
            .text()
            .await
            .map_err(|e| format!("读取健康检查响应失败: {e}"))?;
        let body: Value = serde_json::from_str(&text).unwrap_or(Value::String(text));
        if body.get("ok").and_then(|v| v.as_bool()) != Some(true) {
            return Err(format!("健康检查返回异常: {body}"));
        }
        Ok(())
    }

    /// 拉起（或重启）python server.py，日志追加写入文件，返回 pid。
    pub async fn spawn_flask(&self) -> Result<u32, String> {
        let old_child = self
            .child
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take();
        if let Some(mut child) = old_child {
            let _ = child.kill().await;
            let _ = child.wait().await;
        }
        if let Some(parent) = self.log_path.parent() {
            std::fs::create_dir_all(parent).map_err(|e| format!("创建日志目录失败: {e}"))?;
        }
        let log = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.log_path)
            .map_err(|e| format!("打开 Flask 日志文件失败: {e}"))?;
        let mut cmd = Command::new(&self.python_cmd);
        cmd.arg("server.py")
            .current_dir(&self.cwd)
            .stdout(log.try_clone().map_err(|e| format!("日志句柄复制失败: {e}"))?)
            .stderr(log);
        let child = cmd
            .spawn()
            .map_err(|e| format!("启动 python server.py 失败: {e}"))?;
        let pid = child.id().unwrap_or(0);
        *self.child.lock().unwrap_or_else(|e| e.into_inner()) = Some(child);
        self.managed_by_us.store(true, Ordering::SeqCst);
        Ok(pid)
    }

    /// 守护状态快照（供 runtime_info / MCP 展示）。
    pub fn snapshot(&self) -> Value {
        let pid = {
            let mut guard = self.child.lock().unwrap_or_else(|e| e.into_inner());
            match guard.as_mut() {
                Some(child) => match child.try_wait() {
                    Ok(Some(_)) => None,
                    Ok(None) => child.id(),
                    Err(_) => child.id(),
                },
                None => None,
            }
        };
        let last_error = self.last_error.lock().map(|e| e.clone()).unwrap_or_default();
        json!({
            "flask_url": self.flask_url,
            "alive": self.alive.load(Ordering::SeqCst),
            "managed_by_us": self.managed_by_us.load(Ordering::SeqCst),
            "pid": pid,
            "restart_count": self.restarts.load(Ordering::SeqCst),
            "last_error": last_error,
        })
    }
}

/// 后台守护循环：每 30 秒健康检查，连续失败 3 次自动重启。
pub fn spawn_supervisor(sup: Arc<FlaskSupervisor>) {
    tokio::spawn(async move {
        let mut ticker = interval(Duration::from_secs(30));
        loop {
            ticker.tick().await;
            match sup.check_once().await {
                Ok(()) => {
                    sup.alive.store(true, Ordering::SeqCst);
                    sup.consecutive_failures.store(0, Ordering::SeqCst);
                    *sup.last_error.lock().unwrap_or_else(|e| e.into_inner()) = String::new();
                }
                Err(e) => {
                    sup.alive.store(false, Ordering::SeqCst);
                    let n = sup.consecutive_failures.fetch_add(1, Ordering::SeqCst) + 1;
                    *sup.last_error.lock().unwrap_or_else(|e| e.into_inner()) =
                        format!("连续 {n} 次健康检查失败: {e}");
                    error!("Flask 守护: 健康检查失败（第 {n} 次）: {e}");
                    if n >= 3 {
                        info!("Flask 守护: server.py 异常，尝试自动重启");
                        match sup.spawn_flask().await {
                            Ok(pid) => {
                                sup.restarts.fetch_add(1, Ordering::SeqCst);
                                sup.consecutive_failures.store(0, Ordering::SeqCst);
                                info!("Flask 守护: 已自动重启 server.py (pid={pid})");
                            }
                            Err(er) => {
                                *sup.last_error.lock().unwrap_or_else(|e| e.into_inner()) =
                                    format!("重启失败: {er}");
                                error!("Flask 守护: 重启失败: {er}");
                            }
                        }
                    }
                }
            }
        }
    });
}
