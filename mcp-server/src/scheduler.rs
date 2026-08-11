//! 轻量 cron 调度器：在全局 Tokio 运行时上后台轮询，到点调用 Flask 服务。

use std::str::FromStr;
use std::sync::Arc;

use chrono::{DateTime, Local, Utc};
use cron::Schedule;
use serde_json::{json, Value};
use tokio::time::{interval, Duration};
use tracing::{error, info};

use crate::services::AppState;

#[derive(Clone, Debug)]
pub struct ScheduledTask {
    pub id: String,
    pub name: String,
    pub cron_expr: String,
    pub schedule: Schedule,
    pub service: String,
    pub params: Value,
    pub enabled: bool,
    pub next_run: Option<DateTime<Utc>>,
    pub last_run: Option<DateTime<Utc>>,
    pub last_status: Option<String>,
}

impl ScheduledTask {
    pub fn new(
        id: &str,
        name: &str,
        cron_expr: &str,
        service: &str,
        params: Value,
        enabled: bool,
    ) -> Result<Self, String> {
        let schedule =
            Schedule::from_str(cron_expr).map_err(|e| format!("cron 表达式无效: {e}"))?;
        Ok(Self {
            id: id.to_string(),
            name: name.to_string(),
            cron_expr: cron_expr.to_string(),
            schedule,
            service: service.to_string(),
            params,
            enabled,
            next_run: None,
            last_run: None,
            last_status: None,
        })
    }

    pub fn to_json(&self) -> Value {
        json!({
            "id": self.id,
            "name": self.name,
            "cron": self.cron_expr,
            "service": self.service,
            "params": self.params,
            "enabled": self.enabled,
            "next_run": self.next_run.map(|t| t.to_rfc3339()),
            "last_run": self.last_run.map(|t| t.to_rfc3339()),
            "last_status": self.last_status,
        })
    }
}

/// 代码内硬编码的默认定时任务。
pub fn default_tasks() -> Vec<ScheduledTask> {
    vec![
        ScheduledTask::new(
            "health_check",
            "健康检查",
            "0 */10 * * * *",
            "health-check",
            json!({}),
            true,
        )
        .expect("默认定时任务 health_check 配置错误"),
        ScheduledTask::new(
            "daily_report",
            "每日 08:40 生成京东日报并落盘",
            "0 40 8 * * *",
            "daily-report",
            json!({}),
            true,
        )
        .expect("默认定时任务 daily_report 配置错误"),
    ]
}

/// 按本地时区（Asia/Shanghai）计算 cron 的下一次触发时间，存为 UTC。
fn next_after_local(schedule: &Schedule, from: DateTime<Local>) -> Option<DateTime<Utc>> {
    schedule.after(&from).next().map(|t| t.with_timezone(&Utc))
}

/// 启动后台调度循环（每 20 秒检查一次）。
pub fn spawn_scheduler(state: Arc<AppState>) {
    tokio::spawn(async move {
        let mut ticker = interval(Duration::from_secs(20));
        loop {
            ticker.tick().await;
            let now_local = Local::now();
            let now = now_local.with_timezone(&Utc);

            // 收集到期任务（在锁外执行，避免长时间占用任务表）
            let due: Vec<(String, String, Value)> = {
                let mut tasks = state
                    .tasks
                    .lock()
                    .unwrap_or_else(|e| e.into_inner());
                let mut due = Vec::new();
                for task in tasks.iter_mut() {
                    if !task.enabled {
                        continue;
                    }
                    let next = *task
                        .next_run
                        .get_or_insert_with(|| next_after_local(&task.schedule, now_local).unwrap_or(now));
                    if next <= now {
                        task.last_run = Some(now);
                        task.last_status = Some("running".to_string());
                        task.next_run = next_after_local(&task.schedule, now_local);
                        due.push((task.id.clone(), task.service.clone(), task.params.clone()));
                    }
                }
                due
            };

            for (task_id, service, params) in due {
                info!("定时任务触发: {task_id} -> {service}");
                let st = state.clone();
                tokio::spawn(async move {
                    let result = st.run_service(&service, &params).await;
                    let status = match &result {
                        Ok(v) => format!("ok: {v}"),
                        Err(e) => format!("error: {e}"),
                    };
                    info!("定时任务 {task_id} 执行结束: {status}");
                    st.record_task_result(&task_id, status);
                    if result.is_err() {
                        error!("定时任务 {task_id} 失败: {}", result.err().unwrap());
                    }
                });
            }
        }
    });
}
