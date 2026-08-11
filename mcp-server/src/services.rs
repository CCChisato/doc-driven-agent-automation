//! 服务注册表与 Flask 调用层

use std::sync::{Arc, Mutex};
use std::time::Instant;

use reqwest::Client;
use serde_json::{json, Value};
use tracing::info;

use crate::scheduler::{default_tasks, ScheduledTask};
use crate::supervisor::FlaskSupervisor;
use crate::daily_business;

/// 已注册服务：Rust 控制层通过它们调用 Flask 执行层。
#[derive(Clone)]
pub struct ServiceSpec {
    pub name: &'static str,
    pub description: &'static str,
    pub method: &'static str,
    pub path: &'static str,
}

impl ServiceSpec {
    pub fn all() -> Vec<ServiceSpec> {
        vec![
            ServiceSpec {
                name: "health-check",
                description: "Flask 服务健康检查",
                method: "GET",
                path: "/api/health",
            },
            ServiceSpec {
                name: "shadowbot-status",
                description: "查询影刀登录状态",
                method: "GET",
                path: "/api/shadowbot/status",
            },
            ServiceSpec {
                name: "jd-download",
                description: "影刀下载昨天默认横版，并验证本次新增文件与业务日期",
                method: "POST",
                path: "/api/jd/download",
            },
            ServiceSpec {
                name: "jd-report-build",
                description: "把下载数据写入日报模板生成日报",
                method: "POST",
                path: "/api/jd-report/build",
            },
            ServiceSpec {
                name: "jd-auto-report",
                description: "严格校验两个默认横版和京准通记录后生成正式日报",
                method: "POST",
                path: "/api/jd/auto-report",
            },
            ServiceSpec {
                name: "jd-report-from-db",
                description: "恢复指定业务日：只使用 JD.db 原始快照、京准通记录和模板生成正式日报",
                method: "POST",
                path: "/api/jd/report-from-db",
            },
            ServiceSpec {
                name: "jd-report-screenshot",
                description: "将日报“报表”工作表渲染为整页 PNG 截图",
                method: "POST",
                path: "/api/jd/report-screenshot",
            },
            ServiceSpec {
                name: "jd-files",
                description: "列出京东下载目录中的原始报表文件（含日期）",
                method: "GET",
                path: "/api/jd/files",
            },
            ServiceSpec {
                name: "jzt-shadowbot-cost-roi",
                description: "影刀读取京准通 yesterday cost/ROI，校验本次 JSON 后按日期唯一入库",
                method: "POST",
                path: "/api/jzt/shadowbot-cost-roi",
            },
            ServiceSpec {
                name: "jzt-import-capture",
                description: "复用已落盘的影刀京准通 JSON，校验并按日期唯一入库，不运行影刀",
                method: "POST",
                path: "/api/jzt/import-capture",
            },
            ServiceSpec {
                name: "jzt-manual-cost-roi",
                description: "人工复核回退：将 cost、快车订单金额和全站营销交易额可审计地写入 JD.db",
                method: "POST",
                path: "/api/jzt/manual-cost-roi",
            },
            ServiceSpec {
                name: "jd-backfill-reports",
                description: "扫描 JD.db，补齐所有输入齐全但缺失的京东日报和截图",
                method: "POST",
                path: "/api/jd/backfill-reports",
            },
            ServiceSpec {
                name: "dingtalk-upload",
                description: "上传文件到钉钉群（默认「某企业数据群」）",
                method: "POST",
                path: "/api/dingtalk/upload",
            },
            ServiceSpec {
                name: "jd-dingtalk-shadowbot-send",
                description: "影刀桌面端发送已落盘的京东日报截图到某企业数据群",
                method: "POST",
                path: "/api/jd/dingtalk-shadowbot-send",
            },
            ServiceSpec {
                name: "daily-report",
                description: "每日 08:40：影刀下载京东报表 -> 影刀采集 cost/ROI -> 生成日报 -> 截图 -> 钉钉发送",
                method: "POST",
                path: "/api/jd/daily-report",
            },
            ServiceSpec {
                name: "daily-report-from-jzt",
                description: "测试/恢复：跳过已成功的默认横版下载，从影刀京准通采集开始生成日报与截图",
                method: "POST",
                path: "/api/jd/daily-report-from-jzt",
            },
            ServiceSpec {
                name: "shadowbot-task-run",
                description: "运行影刀任务",
                method: "POST",
                path: "/api/shadowbot/task/run",
            },
            ServiceSpec {
                name: "shadowbot-task-status",
                description: "查询影刀任务状态",
                method: "GET",
                path: "/api/shadowbot/task/status",
            },
            ServiceSpec {
                name: "shadowbot-task-stop",
                description: "停止影刀任务",
                method: "POST",
                path: "/api/shadowbot/task/stop",
            },
        ]
    }

    pub fn get(name: &str) -> Option<ServiceSpec> {
        ServiceSpec::all().into_iter().find(|s| s.name == name)
    }

    pub fn names() -> Vec<String> {
        ServiceSpec::all().into_iter().map(|s| s.name.to_string()).collect()
    }
}

/// 全局共享状态。
pub struct AppState {
    /// Flask 执行层地址
    pub flask_url: String,
    /// 复用的 HTTP 客户端（超时 1 小时，容纳长管线）
    pub http: Client,
    /// 服务启动时间（字符串，供展示）
    pub started_at: String,
    /// 服务启动时刻（供计算 uptime）
    pub started_instant: Instant,
    /// 定时任务表
    pub tasks: Arc<Mutex<Vec<ScheduledTask>>>,
    /// Flask 守护（启动自动唤醒、异常自动重启）
    pub supervisor: Arc<FlaskSupervisor>,
}

impl AppState {
    pub fn new() -> Self {
        let flask_url =
            std::env::var("FLASK_URL").unwrap_or_else(|_| "http://127.0.0.1:8799".to_string());
        let http = Client::builder()
            .timeout(std::time::Duration::from_secs(3600))
            .build()
            .expect("构建 HTTP 客户端失败");
        let tasks = default_tasks();
        let supervisor = Arc::new(FlaskSupervisor::new());
        info!("已注册 {} 个服务，{} 个默认定时任务", ServiceSpec::all().len(), tasks.len());
        Self {
            flask_url,
            http,
            started_at: chrono::Local::now().format("%Y-%m-%d %H:%M:%S").to_string(),
            started_instant: Instant::now(),
            tasks: Arc::new(Mutex::new(tasks)),
            supervisor,
        }
    }

    /// 调用 Flask 执行层运行指定服务。
    pub async fn run_service(&self, name: &str, params: &Value) -> Result<Value, String> {
        if name == daily_business::SERVICE_NAME {
            return daily_business::run(self, params).await;
        }
        if name == daily_business::FROM_JZT_SERVICE_NAME {
            return daily_business::run_from_jzt(self, params).await;
        }
        self.run_service_http(name, params).await
    }

    /// 通用 HTTP 调用（组合服务内部使用，避免 async 递归）。
    pub(crate) async fn run_service_http(
        &self,
        name: &str,
        params: &Value,
    ) -> Result<Value, String> {
        let spec = ServiceSpec::get(name).ok_or_else(|| format!("未知服务: {name}"))?;
        let url = format!(
            "{}/{}",
            self.flask_url.trim_end_matches('/'),
            spec.path.trim_start_matches('/')
        );

        let response = if spec.method == "GET" {
            self.http.get(&url).query(params).send().await
        } else {
            self.http.post(&url).json(params).send().await
        }
        .map_err(|e| format!("调用 Flask ({url}) 失败: {e}"))?;

        let status = response.status();
        let text = response
            .text()
            .await
            .map_err(|e| format!("读取 Flask 响应失败: {e}"))?;
        let body: Value = serde_json::from_str(&text).unwrap_or(Value::String(text));

        if status.is_success() {
            Ok(json!({
                "flask_url": url,
                "flask_status": status.as_u16(),
                "body": body,
            }))
        } else {
            Err(format!("Flask HTTP {status}: {body}"))
        }
    }

    /// 记录定时任务一次执行的结果状态。
    pub fn record_task_result(&self, id: &str, status: String) {
        if let Ok(mut tasks) = self.tasks.lock() {
            if let Some(task) = tasks.iter_mut().find(|t| t.id == id) {
                task.last_status = Some(status.clone());
                info!("已记录任务 {id} 状态: {status}");
            }
        }
    }
}
