//! 每日 08:40 业务链（组合服务）：
//! 1. 用影刀下载京东报表并落盘；
//! 2. 用影刀采集京准通 cost/ROI，按日期唯一入库；
//! 3. 把最新（昨天）、前天文件和京准通快照交给 Flask 生成日报；
//! 4. 将“报表”工作表渲染为整页 PNG 截图；
//! 5. 通过影刀桌面端将该截图发送到钉钉数据群。
//!
//! 每一步均校验 Flask 的 `ok`、关键字段和实际文件路径。缺少任一数据即
//! 返回错误，绝不以空数据继续生成或交付日报。

use chrono::{Duration, Local, NaiveDate};
use serde_json::{json, Value};
use tracing::info;

use crate::services::AppState;

/// 组合服务名。
pub const SERVICE_NAME: &str = "daily-report";
/// 测试/恢复服务：跳过已完成的默认横版下载，从京准通开始。
pub const FROM_JZT_SERVICE_NAME: &str = "daily-report-from-jzt";

/// 从第二步京准通开始执行。仅用于上游默认横版已经成功落盘后的测试或恢复。
pub async fn run_from_jzt(state: &AppState, params: &Value) -> Result<Value, String> {
    let expected_date = Local::now().date_naive() - Duration::days(1);
    let file = match params.get("input_file").and_then(|value| value.as_str()) {
        Some(path) => path.to_string(),
        None => latest_file_for_date(state, expected_date).await?,
    };
    let report_date = parse_report_date(&file)
        .ok_or_else(|| format!("无法从默认横版文件名解析业务日期: {file}"))?;
    if report_date != expected_date {
        return Err(format!(
            "测试链路的默认横版业务日期错误: {report_date}，应为 {expected_date}"
        ));
    }

    let capture_path = params.get("capture_path").and_then(|value| value.as_str());
    let (cost_roi, cost_roi_service) = match capture_path {
        Some(path) => (
            state
                .run_service_http(
                    "jzt-import-capture",
                    &json!({
                        "capture_path": path,
                        "report_date": report_date.format("%Y-%m-%d").to_string(),
                    }),
                )
                .await?,
            "jzt-import-capture",
        ),
        None => (
            state
                .run_service_http(
                    "jzt-shadowbot-cost-roi",
                    &json!({"report_date": report_date.format("%Y-%m-%d").to_string()}),
                )
                .await?,
            "jzt-shadowbot-cost-roi",
        ),
    };
    let cost_roi_body = require_ok_body(cost_roi, cost_roi_service)?;
    let jzt_record = cost_roi_body
        .get("record")
        .cloned()
        .ok_or_else(|| format!("jzt-shadowbot-cost-roi 响应缺少 record: {cost_roi_body}"))?;

    let prev_file = find_prev_file(state, &file).await?;
    let report = state
        .run_service_http(
            "jd-auto-report",
            &json!({"input_file": file, "prev_file": prev_file, "jzt_record": jzt_record}),
        )
        .await?;
    let rbody = require_ok_body(report, "jd-auto-report")?;
    let output_file = rbody
        .get("output_file")
        .and_then(|value| value.as_str())
        .ok_or_else(|| format!("jd-auto-report 响应缺少 output_file: {rbody}"))?
        .to_string();
    let screenshot_response = state
        .run_service_http("jd-report-screenshot", &json!({"workbook": output_file}))
        .await?;
    let screenshot = require_ok_body(screenshot_response, "jd-report-screenshot")?;
    if screenshot.get("screenshot").and_then(|value| value.as_str()).is_none() {
        return Err(format!("jd-report-screenshot 响应缺少 screenshot: {screenshot}"));
    }

    Ok(json!({
        "mode": if capture_path.is_some() { "from_capture" } else { "from_jzt" },
        "input_file": file,
        "prev_file": prev_file,
        "cost_roi": cost_roi_body,
        "report": rbody,
        "output_file": output_file,
        "screenshot": screenshot,
    }))
}

/// 完整的每日业务函数。
pub async fn run(state: &AppState, params: &Value) -> Result<Value, String> {
    // 1. 影刀下载京东报表并落盘
    let download = state
        .run_service_http("jd-download", params)
        .await?;
    let dbody = require_ok_body(download, "jd-download")?;
    let file = dbody
        .get("file")
        .and_then(|f| f.as_str())
        .ok_or_else(|| format!("jd-download 响应缺少 file: {dbody}"))?
        .to_string();
    let report_date = parse_report_date(&file)
        .ok_or_else(|| format!("无法从 jd-download 文件名解析业务日期: {file}"))?;
    let reported_date = dbody
        .get("report_date")
        .and_then(|value| value.as_str())
        .ok_or_else(|| format!("jd-download 响应缺少 report_date: {dbody}"))?;
    if reported_date != report_date.format("%Y-%m-%d").to_string() {
        return Err(format!(
            "jd-download 业务日期不一致: 文件={report_date}, 响应={reported_date}"
        ));
    }
    info!("每日业务: 影刀下载完成 file={file}");

    // 2. 必须先采集京准通数据，制表阶段才可写入本次快照。
    let cost_roi = state
        .run_service_http(
            "jzt-shadowbot-cost-roi",
            &json!({"report_date": report_date.format("%Y-%m-%d").to_string()}),
        )
        .await?;
    let cost_roi_body = require_ok_body(cost_roi, "jzt-shadowbot-cost-roi")?;
    let jzt_record = cost_roi_body
        .get("record")
        .cloned()
        .ok_or_else(|| format!("jzt-shadowbot-cost-roi 响应缺少 record: {cost_roi_body}"))?;
    info!("每日业务: 影刀京准通 cost/ROI 已处理 result={cost_roi_body}");

    // 3. 找「前天」文件，把昨天+前天和京准通快照交给 Flask 生成日报。
    let prev_file = find_prev_file(state, &file).await?;
    let report_params = json!({"input_file": file, "prev_file": prev_file, "jzt_record": jzt_record});
    let report = state.run_service_http("jd-auto-report", &report_params).await?;
    let rbody = require_ok_body(report, "jd-auto-report")?;
    let output_file = rbody
        .get("output_file")
        .and_then(|o| o.as_str())
        .ok_or_else(|| format!("jd-auto-report 响应缺少 output_file: {rbody}"))?
        .to_string();
    info!("每日业务: 日报已生成 output={output_file} prev_file={prev_file}");

    // 4. 截图：把“报表”工作表渲染为整页 PNG。截图是本链路的必需产物。
    let screenshot_response = state
        .run_service_http("jd-report-screenshot", &json!({"workbook": output_file}))
        .await?;
    let screenshot = require_ok_body(screenshot_response, "jd-report-screenshot")?;
    let screenshot_file = screenshot
        .get("screenshot")
        .and_then(|value| value.as_str())
        .ok_or_else(|| format!("jd-report-screenshot 响应缺少 screenshot: {screenshot}"))?;
    info!("每日业务: 报表截图完成 file={screenshot_file}");

    // 5. 发送只消费已经落盘且为最新的截图；失败不会删除日报或截图产物。
    let delivery_response = state
        .run_service_http(
            "jd-dingtalk-shadowbot-send",
            &json!({"screenshot": screenshot_file}),
        )
        .await?;
    let delivery = require_ok_body(delivery_response, "jd-dingtalk-shadowbot-send")?;
    let delivery_task_id = delivery
        .get("task_id")
        .and_then(|value| value.as_str())
        .ok_or_else(|| format!("jd-dingtalk-shadowbot-send 响应缺少 task_id: {delivery}"))?;
    info!("每日业务: 钉钉日报截图发送完成 task_id={delivery_task_id}");

    Ok(json!({
        "download": dbody,
        "prev_file": prev_file,
        "report": rbody,
        "cost_roi": cost_roi_body,
        "output_file": output_file,
        "screenshot": screenshot,
        "dingtalk_delivery": delivery,
    }))
}

/// 从下载目录里找 input_file 日期前一天的报表文件。
async fn find_prev_file(state: &AppState, input_file: &str) -> Result<String, String> {
    let date = parse_report_date(input_file)
        .ok_or_else(|| format!("无法从当天默认横版文件名解析业务日期: {input_file}"))?;
    let target = date - Duration::days(1);
    let target_s = target.format("%Y%m%d").to_string();
    let files = state.run_service_http("jd-files", &json!({})).await?;
    let body = require_ok_body(files, "jd-files")?;
    let list = body
        .get("files")
        .and_then(|value| value.as_array())
        .ok_or_else(|| format!("jd-files 响应缺少 files: {body}"))?;
    for item in list {
        let Some(d) = item.get("date").and_then(|value| value.as_str()) else {
            continue;
        };
        if d == target_s {
            let path = item
                .get("path")
                .and_then(|value| value.as_str())
                .ok_or_else(|| format!("jd-files 的 {target_s} 项缺少 path: {item}"))?
                .to_string();
            info!("每日业务: 前天文件 {path}（日期 {target_s}）");
            return Ok(path);
        }
    }
    Err(format!(
        "未在下载目录找到前一天默认横版 {target_s}；为避免以前日销量空值继续生成，已中止"
    ))
}

async fn latest_file_for_date(state: &AppState, target: NaiveDate) -> Result<String, String> {
    let files = state.run_service_http("jd-files", &json!({})).await?;
    let body = require_ok_body(files, "jd-files")?;
    let list = body
        .get("files")
        .and_then(|value| value.as_array())
        .ok_or_else(|| format!("jd-files 响应缺少 files: {body}"))?;
    let target_s = target.format("%Y%m%d").to_string();
    list.iter()
        .rev()
        .find_map(|item| {
            (item.get("date").and_then(|value| value.as_str()) == Some(target_s.as_str()))
                .then(|| item.get("path").and_then(|value| value.as_str()).map(str::to_string))
                .flatten()
        })
        .ok_or_else(|| format!("未找到 {target_s} 的默认横版，无法从京准通步骤开始测试"))
}

fn require_ok_body(response: Value, service: &str) -> Result<Value, String> {
    let body = response.get("body").cloned().unwrap_or(Value::Null);
    if body.get("ok") == Some(&Value::Bool(true)) {
        Ok(body)
    } else {
        let detail = body
            .get("error")
            .and_then(|value| value.as_str())
            .unwrap_or("响应没有 ok: true");
        Err(format!("{service} 执行失败: {detail}; response={body}"))
    }
}

/// 从 `-YYYYMMDD-` 文件名片段解析报表日期。
fn parse_report_date(file: &str) -> Option<NaiveDate> {
    let name = std::path::Path::new(file).file_name()?.to_str()?;
    let bytes = name.as_bytes();
    for i in 0..bytes.len().saturating_sub(9) {
        if bytes[i] == b'-' && bytes[i + 9] == b'-' {
            let part = &name[i + 1..i + 9];
            if let Ok(d) = NaiveDate::parse_from_str(part, "%Y%m%d") {
                return Some(d);
            }
        }
    }
    None
}
