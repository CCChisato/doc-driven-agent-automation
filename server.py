#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
D:\TeableDB 本地 Flask 服务

把散落在 D:\TeableDB 下的零散脚本，以及影刀（ShadowBot）工作流，
统一包装成本地可调用的 HTTP 服务。

启动:
    python server.py          # 默认 http://127.0.0.1:8799

影刀相关接口（调用 shadowbot.shell-cli.exe，需要影刀客户端已登录）:
    GET  /api/shadowbot/status                   登录状态
    GET  /api/shadowbot/apps                     应用列表
    POST /api/shadowbot/task/run                 运行任务 {"app_id": "...", "wait": false}
    GET  /api/shadowbot/task/status?task_id=..   查询任务状态
    POST /api/shadowbot/task/stop                停止任务 {"task_id": "..."}
    POST /api/jd/download                        运行影刀「京东商智供应链报表下载」并返回昨日默认横版
    POST /api/jzt/shadowbot-cost-roi             运行影刀京准通、校验 JSON 并写入 SQLite
    POST /api/jd/auto-report                     基于已校验输入生成正式日报
    POST /api/jd/report-screenshot               对正式日报截图

业务接口:
    POST /api/jd-report/build                    生成京东日报 {"input_file": "下载文件.xlsx"}
    POST /api/run/<服务名>                       运行已注册的零散脚本
"""
import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, request

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from JD_report.build_report import build_report  # noqa: E402
from crawlers.jzt_cost_roi import (  # noqa: E402
    DEFAULT_DB_PATH,
    apply_to_report_workbook,
    get_daily_record,
    parse_amount,
    save_daily_record,
)
from crawlers.jd_raw_store import (  # noqa: E402
    ingest_default_horizontal_export,
    list_default_horizontal_report_dates,
    load_default_horizontal_export,
)
from crawlers.jd_dingtalk_report_delivery import (  # noqa: E402
    deliver_yesterday_report,
    screenshot_report_sheet,
)
from crawlers.tmall_warehouse_detail_download import download_tmall_warehouse_detail  # noqa: E402
import dingtalk  # noqa: E402

app = Flask(__name__)

# ---------------- 影刀 CLI 配置 ----------------
SHADOWBOT_CLI = os.environ.get("SHADOWBOT_CLI", r"C:\Program Files\ShadowBot\shadowbot.shell-cli.exe")
JD_APP_ID = os.environ.get("JD_SHADOWBOT_APP_ID", "15189893-94bd-4b1a-b643-d6f95376ef66")
JZT_APP_ID = os.environ.get("JZT_SHADOWBOT_APP_ID", "5a209ba3-c687-4c7a-9e82-270b5f9d7eae")
DINGTALK_SEND_APP_ID = os.environ.get("DINGTALK_SEND_SHADOWBOT_APP_ID", "78c6688c-26e1-4b9a-af2c-7c4ab7118b71")
JZT_CAPTURE_DIR = Path(os.environ.get("JZT_SHADOWBOT_CAPTURE_DIR", BASE_DIR / "data" / "raw" / "JD"))
DEFAULT_DOWNLOAD_DIRS = [r"D:\TeableDB\data\raw\JD", r"D:\双店电商数据\影刀下载"]
TERMINAL_STATUS = {"completed", "faulted", "canceled"}

SERVICES = {
    "jd-report-build": {
        "description": "京东商智下载数据 -> 某企业日报（保留公式与图片）",
        "script": None,
        "usage": '{"input_file": "下载文件.xlsx", "output_file": "输出文件.xlsx"(可选)}',
    },
    "jd-download": {
        "description": "调用影刀工作流「京东商智供应链报表下载」，严格返回昨天默认横版新文件",
        "script": None,
        "usage": '{"max_wait": 1800(可选)}',
    },
    "jd-auto-report": {
        "description": "严格制表：原始横版先入 JD.db，再由 JD.db 和京准通记录生成正式日报",
        "script": None,
        "usage": '{"input_file": "当天默认横版.xlsx", "prev_file": "前一天默认横版.xlsx", "jzt_record": {...}}',
    },
    "jd-report-from-db": {
        "description": "恢复制表：只从 JD.db 的原始横版和京准通记录生成指定日期正式日报",
        "script": None,
        "usage": '{"report_date": "YYYY-MM-DD", "output_file": "输出文件.xlsx"(可选)}',
    },
    "jd-backfill-reports": {
        "description": "扫描 JD.db，补齐所有具备连续两天原始数据和京准通记录但尚未落盘的日报及截图",
        "script": None,
        "usage": '{"start_date":"YYYY-MM-DD"(可选),"end_date":"YYYY-MM-DD"(可选),"overwrite":false(可选),"screenshot":true(可选)}',
    },
    "jd-files": {
        "description": "列出京东下载目录中的原始报表文件（含日期与修改时间）",
        "script": None,
        "usage": "GET /api/jd/files",
    },
    "jzt-shadowbot-cost-roi": {
        "description": "运行影刀「京准通cost与ROI获取」，校验本次时间戳 JSON 并按日期唯一写入 SQLite",
        "script": None,
        "usage": '{"report_date": "YYYY-MM-DD"(可选), "max_wait": 900(可选)}',
    },
    "jzt-import-capture": {
        "description": "校验指定的影刀京准通 JSON 快照并按日期唯一写入 SQLite，不运行影刀",
        "script": None,
        "usage": '{"capture_path": "data/raw/JD/jzt_cost_roi_capture_*.json", "report_date": "YYYY-MM-DD"(可选)}',
    },
    "jzt-manual-cost-roi": {
        "description": "人工复核回退：输入 cost、快车订单金额、全站营销交易额并可审计地写入 JD.db",
        "script": None,
        "usage": '{"report_date":"YYYY-MM-DD","total_cost":"0.00","fast_car_order_amount":"0.00","all_site_transaction_amount":"0.00","reason":"人工复核原因"}',
    },
    "dingtalk-upload": {
        "description": "上传文件到钉钉群（默认「某企业数据群」，支持本地路径或URL）",
        "script": None,
        "usage": '{"file": "本地路径或http(s)链接", "group": "某企业数据群"(可选)}',
    },
    "jd-dingtalk-shadowbot-send": {
        "description": "运行影刀“钉钉群文件发送”，把最新京东日报截图发送至已固定的某企业数据群",
        "script": None,
        "usage": '{"screenshot": "日报截图绝对路径", "max_wait": 180(可选)}',
    },
    "jd-report-dingtalk-desktop": {
        "description": "定位昨日京东日报，将“报表”工作表截图并通过本机钉钉桌面端发送",
        "script": None,
        "usage": '{"group": "某企业数据群"(可选), "send": true(可选)}',
    },
    "jd-report-screenshot": {
        "description": "将日报指定工作表（默认“报表”）渲染为整页 PNG 截图",
        "script": None,
        "usage": '{"workbook": "日报.xlsx", "sheet": "报表"(可选)}',
    },
    "tmall-warehouse-download": {
        "description": "下载天猫超市商品分析中的品仓明细，等待异步导出完成",
        "script": None,
        "usage": '{"export_wait": 600(可选)}',
    },
}


# ---------------- 影刀 CLI 封装 ----------------

def _run_cli(args, timeout=90):
    """执行 shadowbot.shell-cli.exe，返回 (returncode, json对象或None, stderr)。"""
    cmd = [SHADOWBOT_CLI] + [str(a) for a in args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    data = None
    if proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
        except Exception:
            data = None
    return proc.returncode, data, proc.stderr.strip()


def _require_ok(data, err, label):
    if data and data.get("ok"):
        return data
    msg = (data.get("message") if data and data.get("message") else None) or err or f"{label} 调用失败"
    raise RuntimeError(msg)


def shadowbot_status():
    code, data, err = _run_cli(["auth", "current"])
    data = _require_ok(data, err, "查询影刀登录状态")
    return data.get("data", {})


def shadowbot_apps(search=None):
    args = ["console", "app"]
    if search:
        args += ["--search", search]
    code, data, err = _run_cli(args)
    data = _require_ok(data, err, "查询影刀应用列表")
    return data.get("data", {}).get("items", [])


def shadowbot_task_run(app_id, wait=False, wait_timeout=900):
    args = ["console", "task", "run", "--app-id", app_id]
    if wait:
        args += ["--wait-timeout", f"{wait_timeout}s"]
    else:
        args.append("--async")
    code, data, err = _run_cli(args, timeout=(wait_timeout + 30 if wait else 60))
    data = _require_ok(data, err, "运行影刀任务")
    return data.get("data", {})


def shadowbot_task_status(task_id):
    code, data, err = _run_cli(["console", "task", "status", "--task-id", task_id])
    data = _require_ok(data, err, "查询影刀任务状态")
    return data.get("data", {})


def shadowbot_task_stop(task_id):
    code, data, err = _run_cli(["console", "task", "stop", "--task-id", task_id])
    data = _require_ok(data, err, "停止影刀任务")
    return data.get("data", {})


def _download_dirs():
    raw = os.environ.get("SHADOWBOT_DOWNLOAD_DIR", "")
    if raw:
        return [Path(x.strip()) for x in raw.split(";") if x.strip()]
    return [Path(x) for x in DEFAULT_DOWNLOAD_DIRS]


def _list_download_files():
    files = []
    for d in _download_dirs():
        if d.is_dir():
            files += [p for p in d.glob("*.xlsx") if p.is_file()]
    return sorted(files, key=lambda p: p.stat().st_mtime)


def _report_date_from_filename(path: str | Path) -> date:
    match = re.search(r"-(\d{8})-", Path(path).name)
    if not match:
        raise ValueError(f"无法从默认横版文件名识别业务日期: {path}")
    try:
        return datetime.strptime(match.group(1), "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"默认横版文件名中的业务日期无效: {path}") from exc


def _require_business_date(path: str | Path, expected: date, label: str) -> Path:
    file_path = Path(path).resolve()
    if not file_path.is_file() or file_path.stat().st_size == 0:
        raise FileNotFoundError(f"{label}不存在或为空: {file_path}")
    actual = _report_date_from_filename(file_path)
    if actual != expected:
        raise ValueError(f"{label}业务日期错误: {actual.isoformat()}，应为 {expected.isoformat()} ({file_path.name})")
    return file_path


def _wait_shadowbot_task(task_id: str, label: str, max_wait: int, poll_interval: int) -> dict:
    if not task_id:
        raise RuntimeError(f"{label}未返回 task_id")
    deadline = time.time() + max_wait
    info = {}
    while time.time() < deadline:
        time.sleep(poll_interval)
        info = shadowbot_task_status(task_id)
        if info.get("statusName") in TERMINAL_STATUS:
            break
    else:
        raise TimeoutError(f"{label} {task_id} 等待超时（{max_wait}s）")
    if info.get("statusName") != "completed":
        raise RuntimeError(f"{label}未成功: {info.get('statusName')} {info.get('error') or ''}")
    return info


def jd_download(app_id=JD_APP_ID, poll_interval=5, max_wait=1800):
    """调用影刀工作流下载报表：异步启动 -> 轮询状态 -> 返回新下载的文件。"""
    expected_date = date.today() - timedelta(days=1)
    before = {p.name for p in _list_download_files()}
    result = shadowbot_task_run(app_id, wait=False)
    task_id = result.get("taskId")
    if not result.get("accepted"):
        raise RuntimeError(result.get("reasonMessage") or "影刀未接受任务")

    info = _wait_shadowbot_task(task_id, "影刀默认横版下载任务", max_wait, poll_interval)

    files = _list_download_files()
    new_files = [p for p in files if p.name not in before]
    if not new_files:
        raise RuntimeError("影刀任务显示成功，但下载目录没有出现新文件，请检查影刀日志")
    newest = new_files[-1]
    newest = _require_business_date(newest, expected_date, "影刀默认横版")

    return {
        "task_id": task_id,
        "status": info.get("statusName"),
        "file": str(newest),
        "new_files": [str(p) for p in new_files],
        "report_date": expected_date.isoformat(),
    }


def _latest_fresh_jzt_capture(started_at: float) -> Path:
    candidates = [
        path for path in JZT_CAPTURE_DIR.glob("jzt_cost_roi_capture_*.json")
        if path.is_file() and path.stat().st_mtime >= started_at - 2
    ]
    if not candidates:
        raise RuntimeError(
            "影刀京准通任务显示成功，但 data/raw/JD 中没有本次新生成的 "
            "jzt_cost_roi_capture_YYYYMMDD_HHMMSS.json"
        )
    return max(candidates, key=lambda path: path.stat().st_mtime)


def ingest_jzt_capture(capture_path: str | Path, report_date: date | None = None):
    """校验一个已落盘的影刀快照，并将其唯一写入业务日期的 SQLite 记录。"""
    capture_path = Path(capture_path).resolve()
    capture_dir = JZT_CAPTURE_DIR.resolve()
    try:
        capture_path.relative_to(capture_dir)
    except ValueError as exc:
        raise ValueError(f"影刀京准通快照必须位于 {capture_dir}: {capture_path}") from exc
    if capture_path.parent != capture_dir or not re.fullmatch(r"jzt_cost_roi_capture_\d{8}_\d{6}\.json", capture_path.name):
        raise ValueError(f"影刀京准通快照文件名或目录不符合约定: {capture_path}")
    if not capture_path.is_file() or capture_path.stat().st_size == 0:
        raise FileNotFoundError(f"影刀京准通快照不存在或为空: {capture_path}")
    try:
        capture = json.loads(capture_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"影刀京准通快照不是有效 JSON: {capture_path}") from exc

    required = {
        "source", "captured_at", "total_cost_raw", "fast_car_total_order_amount_raw",
        "all_site_marketing_transaction_amount_raw",
    }
    missing = sorted(required - set(capture))
    if missing:
        raise ValueError(f"影刀京准通快照缺少字段: {', '.join(missing)}")
    if capture["source"] != "shadowbot_jzt_cost_roi":
        raise ValueError(f"影刀京准通快照来源错误: {capture['source']!r}")
    try:
        captured_at = datetime.fromisoformat(str(capture["captured_at"]))
    except ValueError as exc:
        raise ValueError(f"影刀京准通快照 captured_at 无效: {capture['captured_at']!r}") from exc
    if captured_at.tzinfo is None:
        raise ValueError("影刀京准通快照 captured_at 必须包含时区")
    expected_assume_date = captured_at.date() - timedelta(days=1)
    raw_assume_date = capture.get("assume_date")
    if raw_assume_date is None:
        # captured_at is an execution timestamp, not the page's business date.
        # Persist the derived date beside the raw capture to make later recovery unambiguous.
        capture["assume_date"] = expected_assume_date.isoformat()
        capture_path.write_text(
            json.dumps(capture, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        try:
            assume_date = datetime.strptime(str(raw_assume_date), "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(f"影刀京准通快照 assume_date 无效: {raw_assume_date!r}") from exc
        if assume_date != expected_assume_date:
            raise ValueError(
                "影刀京准通快照 assume_date 与 captured_at 不一致: "
                f"assume_date={assume_date.isoformat()}，"
                f"captured_at 推导值={expected_assume_date.isoformat()}"
            )
    if report_date is not None and report_date != expected_assume_date:
        raise ValueError(
            "请求的 report_date 必须等于影刀快照的 assume_date: "
            f"requested={report_date.isoformat()}，assume_date={expected_assume_date.isoformat()}"
        )
    report_date = expected_assume_date

    amounts = (
        parse_amount(capture["total_cost_raw"]),
        parse_amount(capture["fast_car_total_order_amount_raw"]),
        parse_amount(capture["all_site_marketing_transaction_amount_raw"]),
    )
    existing = get_daily_record(DEFAULT_DB_PATH, report_date)
    capture_metadata = {
        "capture_path": str(capture_path),
        "captured_at": capture["captured_at"],
        "assume_date": report_date.isoformat(),
        "raw": capture,
    }
    if existing:
        existing_amounts = (
            parse_amount(existing["total_cost"]),
            parse_amount(existing["fast_car_order_amount"]),
            parse_amount(existing["all_site_transaction_amount"]),
        )
        if existing_amounts != amounts:
            row, inserted = save_daily_record(
                DEFAULT_DB_PATH, report_date, *amounts,
                extra_data={
                    **capture_metadata,
                    "replaces_record_id": existing["id"],
                    "replaces_collected_at": existing["collected_at"],
                },
                replace_existing=True,
            )
            if inserted:
                raise RuntimeError("京准通同日记录更新意外变为新增，请检查唯一索引")
            result = {
                "ok": True,
                "inserted": False,
                "reason": "fresh_capture_replaced_existing",
                "record": row,
            }
        else:
            result = {
                "ok": True,
                "inserted": False,
                "reason": "fresh_capture_matches_existing",
                "record": existing,
            }
    else:
        row, inserted = save_daily_record(
            DEFAULT_DB_PATH, report_date, *amounts,
            extra_data=capture_metadata,
        )
        if not inserted:
            raise RuntimeError("京准通记录并发写入，未能确认本次快照是否入库")
        result = {"ok": True, "inserted": True, "reason": "captured_and_inserted", "record": row}
    result["capture"] = str(capture_path)
    return result


def jzt_shadowbot_cost_roi(report_date: date | None = None, max_wait=900, poll_interval=3):
    """运行影刀京准通采集器，再将其 JSON 快照写入集中 SQLite。"""
    started_at = time.time()
    task = shadowbot_task_run(JZT_APP_ID, wait=False)
    task_id = task.get("taskId")
    if not task.get("accepted"):
        raise RuntimeError(task.get("reasonMessage") or "影刀未接受京准通采集任务")

    info = _wait_shadowbot_task(task_id, "影刀京准通采集任务", max_wait, poll_interval)
    # Let the capture's captured_at -> assume_date contract choose the business
    # date. An explicitly supplied report_date is validation only, never a
    # timestamp-based override.
    result = ingest_jzt_capture(_latest_fresh_jzt_capture(started_at), report_date)
    result["task"] = {"task_id": task_id, "status": info.get("statusName")}
    return result


def _jzt_record_from_database(report_date: date, supplied: dict | None = None) -> dict:
    """Use the persisted JZT snapshot and reject a stale/mismatched caller copy."""
    stored = get_daily_record(DEFAULT_DB_PATH, report_date)
    if not stored:
        raise LookupError(f"JD.db 中没有 {report_date.isoformat()} 的京准通快照，不能制作日报")
    if supplied:
        for key in ("id", "report_date", "total_cost", "fast_car_order_amount", "all_site_transaction_amount"):
            if key in supplied and str(supplied[key]) != str(stored.get(key)):
                raise ValueError(
                    f"请求携带的京准通记录与 JD.db 不一致: {key}={supplied[key]!r}，"
                    f"数据库={stored.get(key)!r}"
                )
    return stored


def _build_jd_report_from_database(
    report_date: date,
    current_source_sha256: str | None = None,
    output_file: str | None = None,
    validate_manual: str | None = None,
    supplied_jzt_record: dict | None = None,
) -> tuple[str, dict]:
    """Compose one report exclusively from persisted raw rows and JZT data."""
    current = load_default_horizontal_export(report_date, source_sha256=current_source_sha256)
    previous = load_default_horizontal_export(report_date - timedelta(days=1))
    jzt_record = _jzt_record_from_database(report_date, supplied_jzt_record)
    target = Path(output_file).resolve() if output_file else (
        BASE_DIR / "data" / "reports" / "JD" / f"日报-{report_date:%Y%m%d}.xlsx"
    ).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f"{target.stem}.building-{uuid.uuid4().hex}{target.suffix}")
    try:
        out, summary = build_report(
            current["source_file"],
            str(staging),
            prev_file=previous["source_file"],
            auto_roi=True,
            validate_manual=validate_manual,
            collect_summary=True,
            raw_rows=current["rows"],
            persist_current_raw=False,
            require_input_file=False,
        )
        if summary.get("missing", 0) > 0:
            raise RuntimeError(
                f"日报前日销量存在 {summary['missing']} 个缺失 SKU，不能以空值生成正式日报。"
            )
        apply_to_report_workbook(Path(out), jzt_record)
        os.replace(out, target)
    except Exception:
        staging.unlink(missing_ok=True)
        raise
    summary.update({
        "raw_current": {key: current[key] for key in ("report_date", "source_file", "source_sha256", "data_rows")},
        "raw_previous": {key: previous[key] for key in ("report_date", "source_file", "source_sha256", "data_rows")},
        "jzt_snapshot_applied": True,
        "data_source": "JD.db",
    })
    return str(target), summary


def _parse_report_date(value: str, field: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} 必须是 YYYY-MM-DD: {value!r}") from exc


def _manual_jzt_cost_roi(body: dict) -> dict:
    required = ("report_date", "total_cost", "fast_car_order_amount", "all_site_transaction_amount", "reason")
    missing = [name for name in required if not body.get(name)]
    if missing:
        raise ValueError(f"人工回退缺少字段: {', '.join(missing)}")
    report_date = _parse_report_date(body["report_date"], "report_date")
    amounts = tuple(parse_amount(body[name]) for name in (
        "total_cost", "fast_car_order_amount", "all_site_transaction_amount",
    ))
    existing = get_daily_record(DEFAULT_DB_PATH, report_date)
    extra = {
        "entry_mode": "manual_fallback",
        "reason": str(body["reason"]),
        "entered_values": {
            "total_cost": str(body["total_cost"]),
            "fast_car_order_amount": str(body["fast_car_order_amount"]),
            "all_site_transaction_amount": str(body["all_site_transaction_amount"]),
        },
    }
    if body.get("operator"):
        extra["operator"] = str(body["operator"])
    if existing:
        extra.update({"replaces_record_id": existing["id"], "replaces_collected_at": existing["collected_at"]})
    record, inserted = save_daily_record(
        DEFAULT_DB_PATH,
        report_date,
        *amounts,
        extra_data=extra,
        replace_existing=bool(existing),
    )
    return {"ok": True, "inserted": inserted, "reason": "manual_fallback", "record": record}


def _backfill_reports_from_database(
    start_date: date | None = None,
    end_date: date | None = None,
    overwrite: bool = False,
    screenshot: bool = True,
) -> dict:
    results = []
    for report_date in list_default_horizontal_report_dates():
        if (start_date and report_date < start_date) or (end_date and report_date > end_date):
            continue
        target = BASE_DIR / "data" / "reports" / "JD" / f"日报-{report_date:%Y%m%d}.xlsx"
        if target.is_file() and target.stat().st_size > 0 and not overwrite:
            results.append({"report_date": report_date.isoformat(), "status": "skipped_existing", "report": str(target)})
            continue
        try:
            output, summary = _build_jd_report_from_database(report_date)
            item = {"report_date": report_date.isoformat(), "status": "generated", "report": output, "summary": summary}
            if screenshot:
                item["screenshot"] = str(screenshot_report_sheet(Path(output), sheet_name="报表"))
            results.append(item)
        except Exception as exc:
            results.append({"report_date": report_date.isoformat(), "status": "skipped_unready", "reason": str(exc)})
    return {
        "ok": True,
        "generated": sum(item["status"] == "generated" for item in results),
        "results": results,
    }


# ---------------- 基础接口 ----------------

@app.get("/")
def index():
    return jsonify({
        "app": "TeableDB 本地服务",
        "services": {
            name: {
                "description": info["description"],
                "script": None if info["script"] is None else str(info["script"]),
                "usage": info["usage"],
            }
            for name, info in SERVICES.items()
        },
    })


@app.get("/api/health")
def health():
    return jsonify({"ok": True})


@app.post("/api/jd-report/build")
def jd_build():
    body = request.get_json(silent=True) or {}
    input_file = body.get("input_file")
    if not input_file:
        return jsonify({"ok": False, "error": "缺少 input_file"}), 400
    try:
        out = build_report(input_file, body.get("output_file"))
        return jsonify({"ok": True, "output_file": out})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500



@app.post("/api/jd/auto-report")
def jd_auto_report_ep():
    body = request.get_json(silent=True) or {}
    input_file = body.get("input_file")
    prev_file = body.get("prev_file")
    jzt_record = body.get("jzt_record")
    if not input_file or not prev_file or not jzt_record:
        return jsonify({"ok": False, "error": "缺少 input_file、prev_file 或已校验的 jzt_record"}), 400
    try:
        report_date = _report_date_from_filename(input_file)
        current_file = _require_business_date(input_file, report_date, "当天默认横版")
        previous_file = _require_business_date(prev_file, report_date - timedelta(days=1), "前一天默认横版")
        # Persistence is an explicit, strict stage.  The subsequent report build
        # restores both source days from JD.db instead of parsing these files.
        previous_import = ingest_default_horizontal_export(previous_file)
        current_import = ingest_default_horizontal_export(current_file)
        out, summary = _build_jd_report_from_database(
            report_date,
            current_source_sha256=current_import["source_sha256"],
            output_file=body.get("output_file"),
            validate_manual=body.get("validate_manual"),
            supplied_jzt_record=jzt_record,
        )
        expected_output = BASE_DIR / "data" / "reports" / "JD" / f"日报-{report_date:%Y%m%d}.xlsx"
        output_path = Path(out).resolve()
        if output_path != expected_output.resolve():
            raise RuntimeError(
                f"日报未写入正式目标 {expected_output}，实际为 {output_path}。"
                "请关闭占用该正式日报的 Excel/WPS 后重试。"
            )
        if summary.get("missing", 0) > 0:
            raise RuntimeError(
                f"日报前日销量存在 {summary['missing']} 个缺失 SKU，已中止，"
                "不得以空值继续生成正式日报。请检查前一天默认横版与 JD.db。"
            )
        summary["raw_imports"] = {"current": current_import, "previous": previous_import}
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError(f"日报输出不存在或为空: {output_path}")
        return jsonify({"ok": True, "output_file": out, "summary": summary})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/report-from-db")
def jd_report_from_db_ep():
    """Recovery endpoint: JD.db + template -> official report, with no crawler."""
    body = request.get_json(silent=True) or {}
    requested_date = body.get("report_date")
    if not requested_date:
        return jsonify({"ok": False, "error": "缺少 report_date（YYYY-MM-DD）"}), 400
    try:
        report_date = datetime.strptime(requested_date, "%Y-%m-%d").date()
        out, summary = _build_jd_report_from_database(
            report_date,
            output_file=body.get("output_file"),
            validate_manual=body.get("validate_manual"),
        )
        output_path = Path(out).resolve()
        expected = (BASE_DIR / "data" / "reports" / "JD" / f"日报-{report_date:%Y%m%d}.xlsx").resolve()
        if output_path != expected:
            raise RuntimeError(f"日报未写入正式目标 {expected}，实际为 {output_path}")
        if summary.get("missing", 0) > 0:
            raise RuntimeError(
                f"日报前日销量存在 {summary['missing']} 个缺失 SKU，已中止，"
                "不得以空值继续生成正式日报。"
            )
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise RuntimeError(f"日报输出不存在或为空: {output_path}")
        return jsonify({"ok": True, "output_file": out, "summary": summary})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/backfill-reports")
def jd_backfill_reports_ep():
    """Generate all currently possible missing reports from JD.db, without crawlers."""
    body = request.get_json(silent=True) or {}
    try:
        start_date = _parse_report_date(body["start_date"], "start_date") if body.get("start_date") else None
        end_date = _parse_report_date(body["end_date"], "end_date") if body.get("end_date") else None
        if start_date and end_date and start_date > end_date:
            raise ValueError("start_date 不能晚于 end_date")
        return jsonify(_backfill_reports_from_database(
            start_date=start_date,
            end_date=end_date,
            overwrite=bool(body.get("overwrite", False)),
            screenshot=bool(body.get("screenshot", True)),
        ))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.get("/api/jd/files")
def jd_files_ep():
    try:
        files = []
        for p in _list_download_files():
            m = re.search(r"-(\d{8})-", p.name)
            files.append({
                "path": str(p),
                "name": p.name,
                "date": m.group(1) if m else None,
                "mtime": round(p.stat().st_mtime, 3),
            })
        return jsonify({"ok": True, "files": files})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jzt/shadowbot-cost-roi")
def jzt_shadowbot_cost_roi_ep():
    body = request.get_json(silent=True) or {}
    try:
        requested_date = body.get("report_date")
        report_date = datetime.strptime(requested_date, "%Y-%m-%d").date() if requested_date else None
        result = jzt_shadowbot_cost_roi(
            report_date=report_date,
            max_wait=int(body.get("max_wait", 900)),
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jzt/import-capture")
def jzt_import_capture_ep():
    """恢复/测试入口：复用指定影刀 JSON，不触发浏览器或影刀任务。"""
    body = request.get_json(silent=True) or {}
    capture_path = body.get("capture_path")
    if not capture_path:
        return jsonify({"ok": False, "error": "缺少 capture_path"}), 400
    try:
        requested_date = body.get("report_date")
        report_date = datetime.strptime(requested_date, "%Y-%m-%d").date() if requested_date else None
        return jsonify(ingest_jzt_capture(capture_path, report_date))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jzt/manual-cost-roi")
def jzt_manual_cost_roi_ep():
    """Auditable manual fallback when the JZT desktop workflow has wrong data."""
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(_manual_jzt_cost_roi(body))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/dingtalk/upload")
def dingtalk_upload_ep():
    body = request.get_json(silent=True) or {}
    file_ref = body.get("file")
    if not file_ref:
        return jsonify({"ok": False, "error": "缺少 file（本地路径或 URL）"}), 400
    try:
        result = dingtalk.upload_file_to_group(file_ref, group=body.get("group"))
        return jsonify({"ok": True, "result": result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/dingtalk-shadowbot-send")
def jd_dingtalk_shadowbot_send_ep():
    """Run the validated ShadowBot desktop sender after the report screenshot exists."""
    body = request.get_json(silent=True) or {}
    screenshot = body.get("screenshot")
    if not screenshot:
        return jsonify({"ok": False, "error": "缺少 screenshot（日报截图绝对路径）"}), 400

    try:
        screenshot_path = Path(screenshot).resolve()
        screenshot_dir = (BASE_DIR / "data" / "reports" / "JD" / "screenshots").resolve()
        try:
            screenshot_path.relative_to(screenshot_dir)
        except ValueError as exc:
            raise ValueError(f"日报截图必须位于 {screenshot_dir}: {screenshot_path}") from exc
        if screenshot_path.suffix.lower() != ".png" or not screenshot_path.is_file() or screenshot_path.stat().st_size == 0:
            raise FileNotFoundError(f"日报截图不存在、为空或不是 PNG: {screenshot_path}")

        latest = max(screenshot_dir.glob("*.png"), key=lambda path: path.stat().st_mtime, default=None)
        if latest is None or latest.resolve() != screenshot_path:
            raise RuntimeError(
                f"待发送截图不是当前最新 PNG: expected={screenshot_path}, latest={latest}"
            )

        result = shadowbot_task_run(DINGTALK_SEND_APP_ID, wait=False)
        task_id = result.get("taskId")
        if not result.get("accepted"):
            raise RuntimeError(result.get("reasonMessage") or "影刀未接受钉钉发送任务")
        max_wait = int(body.get("max_wait", 180))
        task = _wait_shadowbot_task(task_id, "影刀钉钉日报发送任务", max_wait, 2)
        return jsonify({
            "ok": True,
            "app_id": DINGTALK_SEND_APP_ID,
            "task_id": task_id,
            "screenshot": str(screenshot_path),
            "status": task.get("statusName"),
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/report-dingtalk-desktop")
def jd_report_dingtalk_desktop_ep():
    """Deliver yesterday's report screenshot without an API bot or credentials."""
    body = request.get_json(silent=True) or {}
    try:
        result = deliver_yesterday_report(
            group=body.get("group") or "某企业数据群",
            send=bool(body.get("send", True)),
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/report-screenshot")
def jd_report_screenshot_ep():
    """Render the named worksheet of a daily report to a full-page PNG."""
    body = request.get_json(silent=True) or {}
    workbook = body.get("workbook")
    if not workbook:
        return jsonify({"ok": False, "error": "缺少 workbook（日报文件路径）"}), 400
    try:
        screenshot = screenshot_report_sheet(
            Path(workbook),
            sheet_name=body.get("sheet") or "报表",
        )
        return jsonify({
            "ok": True,
            "report": str(Path(workbook).resolve()),
            "screenshot": str(screenshot),
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/run/<name>")
def run_script(name):
    info = SERVICES.get(name)
    if info is None or info["script"] is None:
        return jsonify({"ok": False, "error": "未知服务或该服务不支持通用运行"}), 404
    body = request.get_json(silent=True) or {}
    args = body.get("args") or []
    timeout = int(body.get("timeout", 600))
    cmd = [sys.executable, str(info["script"])] + [str(a) for a in args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return jsonify({
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-4000:],
        })
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "执行超时"}), 408
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


# ---------------- 影刀接口 ----------------

@app.get("/api/shadowbot/status")
def shadowbot_status_ep():
    try:
        return jsonify({"ok": True, "status": shadowbot_status()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.get("/api/shadowbot/apps")
def shadowbot_apps_ep():
    search = request.args.get("search")
    try:
        items = shadowbot_apps(search)
        return jsonify({"ok": True, "apps": items})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/shadowbot/task/run")
def shadowbot_run_ep():
    body = request.get_json(silent=True) or {}
    app_id = body.get("app_id") or JD_APP_ID
    wait = bool(body.get("wait", False))
    wait_timeout = int(body.get("wait_timeout", 900))
    try:
        result = shadowbot_task_run(app_id, wait=wait, wait_timeout=wait_timeout)
        return jsonify({"ok": True, **result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.get("/api/shadowbot/task/status")
def shadowbot_task_status_ep():
    task_id = request.args.get("task_id")
    if not task_id:
        return jsonify({"ok": False, "error": "缺少 task_id"}), 400
    try:
        return jsonify({"ok": True, "task": shadowbot_task_status(task_id)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/shadowbot/task/stop")
def shadowbot_stop_ep():
    body = request.get_json(silent=True) or {}
    task_id = body.get("task_id")
    if not task_id:
        return jsonify({"ok": False, "error": "缺少 task_id"}), 400
    try:
        return jsonify({"ok": True, "task": shadowbot_task_stop(task_id)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/jd/download")
def jd_download_ep():
    body = request.get_json(silent=True) or {}
    try:
        result = jd_download(app_id=body.get("app_id") or JD_APP_ID, max_wait=int(body.get("max_wait", 1800)))
        return jsonify({"ok": True, **result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.post("/api/tmall/warehouse-download")
def tmall_warehouse_download_ep():
    body = request.get_json(silent=True) or {}
    try:
        downloaded_file = download_tmall_warehouse_detail(
            export_wait_seconds=int(body.get("export_wait", 600)),
            login_timeout_seconds=int(body.get("login_timeout", 300)),
        )
        return jsonify({"ok": True, "file": str(downloaded_file)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8799"))
    print(f"TeableDB 本地服务已启动: http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
