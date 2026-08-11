#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""采集京准通昨天的 cost 与 ROI，并写入本地 SQLite。

人工验收（不访问京东）：
python jzt_cost_roi.py --no-browser --cost 2736.21 --fast-order-amount 5143.16 --all-site-transaction-amount 3788.56
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
import re
import sqlite3
import sys
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

# 爬虫源码位于 crawlers/，运行时资源仍统一落在工作区根目录。
BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "raw" / "JD.db"
AUTOMATION_CHROME_USER_DATA_DIR = BASE_DIR / "data" / "chrome_profiles" / "jd_automation"
DEFAULT_CHROME_USER_DATA_DIR = Path(
    os.environ.get("JZT_CHROME_USER_DATA_DIR")
    or AUTOMATION_CHROME_USER_DATA_DIR
)
DEFAULT_CHROME_PROFILE = os.environ.get("JZT_CHROME_PROFILE", "Default")
JZT_HOME_URL = "https://jzt.jd.com/home/#/index"
SOURCE_NAME = "京准通-首页"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jzt_cost_roi_records (
    id TEXT PRIMARY KEY NOT NULL,
    collected_at TEXT NOT NULL,
    report_date TEXT NOT NULL,
    source TEXT NOT NULL,
    total_cost TEXT NOT NULL,
    fast_car_order_amount TEXT NOT NULL,
    all_site_transaction_amount TEXT NOT NULL,
    total_profit TEXT NOT NULL,
    roi TEXT NOT NULL,
    data_json TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jzt_cost_roi_report_date
    ON jzt_cost_roi_records (report_date);
"""
UNIQUE_DAILY_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_jzt_cost_roi_report_date_source
    ON jzt_cost_roi_records (report_date, source);
"""


def log(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_amount(value: str | Decimal | float | int) -> Decimal:
    """将页面货币文本转换为精确的两位小数。"""
    cleaned = str(value).replace("¥", "").replace(",", "").strip()
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError(f"无法识别金额: {value!r}") from exc


def format_amount(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def ensure_database(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript(SCHEMA_SQL)
        unique_index_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
            ("uq_jzt_cost_roi_report_date_source",),
        ).fetchone()
        if not unique_index_exists:
            # One-time migration from the old append-only test implementation.
            # Retain the latest observation for each business date/source pair.
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """DELETE FROM jzt_cost_roi_records
                WHERE rowid NOT IN (
                    SELECT rowid FROM (
                        SELECT rowid,
                               ROW_NUMBER() OVER (
                                   PARTITION BY report_date, source
                                   ORDER BY collected_at DESC, rowid DESC
                               ) AS row_number
                        FROM jzt_cost_roi_records
                    ) WHERE row_number = 1
                )"""
            )
            conn.execute(UNIQUE_DAILY_INDEX_SQL)


def _row_from_sqlite(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def get_daily_record(db_path: Path, report_date: date, source: str = SOURCE_NAME) -> dict[str, Any] | None:
    """读取一个业务日期的唯一采集记录。"""
    ensure_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """SELECT id, collected_at, report_date, source, total_cost,
                      fast_car_order_amount, all_site_transaction_amount,
                      total_profit, roi, data_json, schema_version, updated_at
               FROM jzt_cost_roi_records
               WHERE report_date = ? AND source = ?""",
            (report_date.isoformat(), source),
        ).fetchone()
    return _row_from_sqlite(row) if row else None


def save_daily_record(
    db_path: Path,
    report_date: date,
    total_cost: Decimal,
    fast_car_order_amount: Decimal,
    all_site_transaction_amount: Decimal,
    source: str = SOURCE_NAME,
    extra_data: dict[str, Any] | None = None,
    replace_existing: bool = False,
) -> tuple[dict[str, Any], bool]:
    """原子写入每日记录，返回记录及是否在本次调用中插入。

    ``replace_existing`` 只允许调用方在拿到本次已校验的源快照后使用。
    原始时间戳 JSON 文件保留在磁盘，数据库中的同日唯一记录则更新为最新
    的有效页面读数，避免旧值静默覆盖新值或新值重复插入。
    """
    ensure_database(db_path)
    collected_at = now_utc()
    total_profit = fast_car_order_amount + all_site_transaction_amount
    if total_cost == 0:
        raise ValueError("总花费为 0，无法计算 ROI")
    roi = (total_profit / total_cost).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    record_id = str(uuid.uuid4())
    data = {
        "total_cost": format_amount(total_cost),
        "fast_car_order_amount": format_amount(fast_car_order_amount),
        "all_site_transaction_amount": format_amount(all_site_transaction_amount),
        "total_profit": format_amount(total_profit),
        "roi": str(roi),
    }
    if extra_data:
        data["extra"] = extra_data
    row = {
        "id": record_id, "collected_at": collected_at, "report_date": report_date.isoformat(),
        "source": source, "total_cost": format_amount(total_cost),
        "fast_car_order_amount": format_amount(fast_car_order_amount),
        "all_site_transaction_amount": format_amount(all_site_transaction_amount),
        "total_profit": format_amount(total_profit), "roi": str(roi),
        "data_json": json.dumps(data, ensure_ascii=False, sort_keys=True),
        "schema_version": 1, "updated_at": collected_at,
    }
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            """SELECT id, collected_at, report_date, source, total_cost,
                      fast_car_order_amount, all_site_transaction_amount,
                      total_profit, roi, data_json, schema_version, updated_at
               FROM jzt_cost_roi_records
               WHERE report_date = ? AND source = ?""",
            (report_date.isoformat(), source),
        ).fetchone()
        if existing:
            if replace_existing:
                row["id"] = existing["id"]
                conn.execute(
                    """UPDATE jzt_cost_roi_records SET
                        collected_at=:collected_at,
                        total_cost=:total_cost,
                        fast_car_order_amount=:fast_car_order_amount,
                        all_site_transaction_amount=:all_site_transaction_amount,
                        total_profit=:total_profit,
                        roi=:roi,
                        data_json=:data_json,
                        schema_version=:schema_version,
                        updated_at=:updated_at
                    WHERE id=:id""",
                    row,
                )
                return row, False
            return _row_from_sqlite(existing), False
        conn.execute(
            """INSERT INTO jzt_cost_roi_records (
                id, collected_at, report_date, source, total_cost, fast_car_order_amount,
                all_site_transaction_amount, total_profit, roi, data_json, schema_version, updated_at
            ) VALUES (
                :id, :collected_at, :report_date, :source, :total_cost, :fast_car_order_amount,
                :all_site_transaction_amount, :total_profit, :roi, :data_json, :schema_version, :updated_at
            )""", row)
    return row, True


def save_record(
    db_path: Path,
    report_date: date,
    total_cost: Decimal,
    fast_car_order_amount: Decimal,
    all_site_transaction_amount: Decimal,
    source: str = SOURCE_NAME,
    extra_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """兼容入口：按每日唯一规则保存并仅返回记录本身。"""
    row, _ = save_daily_record(
        db_path, report_date, total_cost, fast_car_order_amount,
        all_site_transaction_amount, source, extra_data,
    )
    return row


def apply_to_report_workbook(workbook_path: Path, row: dict[str, Any]) -> None:
    """以 ZIP/XML 精确修改日报，避免 Excel 库丢失模板的图片和扩展内容。"""
    if not workbook_path.is_file():
        raise FileNotFoundError(f"日报文件不存在: {workbook_path}")
    with zipfile.ZipFile(workbook_path) as zin:
        workbook_xml = zin.read("xl/workbook.xml").decode("utf-8")
        relationships_xml = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        content_types_xml = zin.read("[Content_Types].xml").decode("utf-8")
        paths = _xlsx_sheet_paths(workbook_xml, relationships_xml)
        if "总表 (2)" not in paths or "报表" not in paths:
            raise ValueError("日报模板缺少“总表 (2)”或“报表”工作表")

        data_path = paths.get("京准通数据")
        if data_path is None:
            sheet_ids = [int(item) for item in re.findall(r'<sheet\b[^>]*\bsheetId="(\d+)"', workbook_xml)]
            sheet_id = max(sheet_ids, default=0) + 1
            data_path = f"xl/worksheets/sheet{sheet_id}.xml"
            relationship_ids = [int(item) for item in re.findall(r'\bId="rId(\d+)"', relationships_xml)]
            relationship_id = max(relationship_ids, default=0) + 1
            new_sheet = f'<sheet name="京准通数据" sheetId="{sheet_id}" state="hidden" r:id="rId{relationship_id}"/>'
            workbook_xml = workbook_xml.replace("</sheets>", new_sheet + "</sheets>", 1)
            new_relationship = (
                '<Relationship Id="rId' + str(relationship_id)
                + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"'
                + f' Target="worksheets/sheet{sheet_id}.xml"/>'
            )
            relationships_xml = relationships_xml.replace("</Relationships>", new_relationship + "</Relationships>", 1)
            new_override = (
                '<Override PartName="/xl/worksheets/sheet' + str(sheet_id)
                + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            content_types_xml = content_types_xml.replace("</Types>", new_override + "</Types>", 1)

        workbook_xml = _enable_xlsx_recalculation(workbook_xml)
        updates = {
            "xl/workbook.xml": workbook_xml.encode("utf-8"),
            "xl/_rels/workbook.xml.rels": relationships_xml.encode("utf-8"),
            "[Content_Types].xml": content_types_xml.encode("utf-8"),
            data_path: _build_jzt_sheet(row),
        }
        updates[paths["总表 (2)"]] = _replace_xlsx_cell(
            zin.read(paths["总表 (2)"]).decode("utf-8"), "P47", "<f>&apos;京准通数据&apos;!B1</f>"
        ).encode("utf-8")
        try:
            business_date = datetime.strptime(str(row["report_date"]), "%Y-%m-%d").date()
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"京准通记录业务日期无效，不能写入日报日期: {row.get('report_date')!r}") from exc
        # Excel's 1900 date system (including its historical leap-year offset).
        # Persisting the business date prevents a historical report's A4 from
        # drifting when WPS recalculates the template's old TODAY()-1 formula.
        excel_date_serial = (business_date - date(1899, 12, 30)).days
        report_xml = zin.read(paths["报表"]).decode("utf-8")
        report_xml = _replace_xlsx_cell(report_xml, "A4", f"<v>{excel_date_serial}</v>")
        report_xml = _replace_xlsx_cell(report_xml, "J4", "<f>&apos;总表 (2)&apos;!P47</f>")
        updates[paths["报表"]] = _replace_xlsx_cell(
            report_xml, "K4", "<f>IFERROR(&apos;京准通数据&apos;!B5,0)</f>"
        ).encode("utf-8")
        _rewrite_xlsx(workbook_path, zin, updates)


def _xlsx_sheet_paths(workbook_xml: str, relationships_xml: str) -> dict[str, str]:
    relationship_targets = dict(re.findall(r'<Relationship\b[^>]*\bId="([^"]+)"[^>]*\bTarget="([^"]+)"', relationships_xml))
    paths = {}
    for attrs in re.findall(r'<sheet\b([^>]*)/?>', workbook_xml):
        name = re.search(r'\bname="([^"]+)"', attrs)
        relationship = re.search(r'\br:id="([^"]+)"', attrs)
        if name and relationship and relationship.group(1) in relationship_targets:
            target = relationship_targets[relationship.group(1)].lstrip("/")
            paths[name.group(1)] = target if target.startswith("xl/") else "xl/" + target
    return paths


def _replace_xlsx_cell(xml: str, reference: str, content: str) -> str:
    match = re.search(r'<c r="' + re.escape(reference) + r'"[^>]*?(?:/>|>.*?</c>)', xml, re.S)
    if not match:
        raise ValueError(f"工作表中找不到单元格 {reference}")
    style = re.search(r'\bs="(\d+)"', match.group(0))
    style_attr = f' s="{style.group(1)}"' if style else ""
    cell = f'<c r="{reference}"{style_attr}>{content}</c>'
    return xml[:match.start()] + cell + xml[match.end():]


def _build_jzt_sheet(row: dict[str, Any]) -> bytes:
    numeric = {
        "B1": row["total_cost"], "B2": row["fast_car_order_amount"], "B3": row["all_site_transaction_amount"],
    }
    text = {
        "A1": "总花费", "A2": "快车总订单金额", "A3": "全站营销全站交易额",
        "A4": "总推广归因成交金额", "A5": "ROI", "A6": "业务日期", "B6": row["report_date"],
        "A7": "采集时间(UTC)", "B7": row["collected_at"], "A8": "记录ID", "B8": row["id"],
    }
    rows = []
    for index in range(1, 9):
        cells = []
        for column in ("A", "B"):
            ref = f"{column}{index}"
            if ref in numeric:
                cells.append(f'<c r="{ref}"><v>{numeric[ref]}</v></c>')
            elif ref == "B4":
                cells.append('<c r="B4"><f>SUM(B2:B3)</f></c>')
            elif ref == "B5":
                cells.append('<c r="B5"><f>IFERROR(B4/B1,0)</f></c>')
            elif ref in text:
                value = text[ref].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
        rows.append(f'<row r="{index}">' + "".join(cells) + "</row>")
    xml = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData>' + "".join(rows) + "</sheetData></worksheet>"
    )
    return xml.encode("utf-8")


def _enable_xlsx_recalculation(workbook_xml: str) -> str:
    calc = '<calcPr calcId="0" fullCalcOnLoad="1" forceFullCalc="1"/>'
    if re.search(r'<calcPr\b[^>]*/>', workbook_xml):
        return re.sub(r'<calcPr\b[^>]*/>', calc, workbook_xml, count=1)
    return workbook_xml.replace("</workbook>", calc + "</workbook>", 1)


def _rewrite_xlsx(workbook_path: Path, zin: zipfile.ZipFile, updates: dict[str, bytes]) -> None:
    temp_path = workbook_path.with_suffix(workbook_path.suffix + ".tmp")
    with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for member in zin.infolist():
            zout.writestr(member, updates.pop(member.filename, zin.read(member.filename)))
        for filename, content in updates.items():
            zout.writestr(filename, content)
    zin.close()
    os.replace(temp_path, workbook_path)


def initialize_report_template(workbook_path: Path) -> None:
    """初始化模板的京准通数据页和公式，不写入任何业务快照。"""
    placeholder = {
        "id": "", "collected_at": "", "report_date": "",
        "total_cost": "0", "fast_car_order_amount": "0", "all_site_transaction_amount": "0",
    }
    apply_to_report_workbook(workbook_path, placeholder)


def _wait_for_login(page, login_timeout: int) -> None:
    try:
        page.locator(".quick-date-item", has_text="昨天").first.wait_for(timeout=20_000)
    except Exception:
        log("未检测到京准通登录态。请在 Chrome 中完成登录。")
        page.locator(".quick-date-item", has_text="昨天").first.wait_for(timeout=login_timeout * 1_000)


def _amount_from_card(page, label: str) -> Decimal:
    card = page.locator(".cost-top-item", has=page.locator(".cost-top-item-label", has_text=label)).first
    card.wait_for(state="visible", timeout=20_000)
    return parse_amount(card.locator(".cost").inner_text(timeout=10_000))


def _metric_amount(page, dom_title: str) -> Decimal:
    """读取当前产品面板中可见且已展示的指标，避开切换前残留的同名节点。"""
    metric = page.locator(f'[data-domtitle="{dom_title}"].show-self:visible').first
    metric.wait_for(state="visible", timeout=20_000)
    return parse_amount(metric.locator(".fee-self .flex-none").inner_text(timeout=10_000))


def _stable_metric_amount(page, dom_title: str) -> Decimal:
    """等待产品切换后的异步指标刷新完毕，并要求连续三次读数一致。"""
    page.wait_for_timeout(5_000)
    samples: list[Decimal] = []
    for _ in range(8):
        samples.append(_metric_amount(page, dom_title))
        if len(samples) >= 3 and samples[-3:] == [samples[-1]] * 3:
            return samples[-1]
        page.wait_for_timeout(1_000)
    raise RuntimeError(f"指标 {dom_title} 在 12 秒内未稳定: {[format_amount(x) for x in samples]}")


def resolve_chrome_executable(configured_path: Path | None = None) -> Path:
    candidates = [configured_path] if configured_path else []
    configured_env = os.environ.get("JZT_CHROME_EXECUTABLE")
    if configured_env:
        candidates.append(Path(configured_env))
    local_app_data = Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Administrator\AppData\Local"))
    candidates.extend((
        local_app_data / "Google" / "Chrome" / "Bin" / "chrome.exe",
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ))
    for candidate in candidates:
        if candidate and candidate.is_file():
            return candidate
    raise FileNotFoundError("未找到 Chrome 可执行文件；请传入 --chrome-executable")


def launch_chrome_context(playwright, chrome_user_data_dir, chrome_profile, chrome_executable, headless=False):
    try:
        return playwright.chromium.launch_persistent_context(
            user_data_dir=str(chrome_user_data_dir), executable_path=str(resolve_chrome_executable(chrome_executable)),
            headless=headless, locale="zh-CN", viewport={"width": 1440, "height": 960}, timeout=15_000,
            args=[f"--profile-directory={chrome_profile}", "--disable-blink-features=AutomationControlled"],
        )
    except Exception as exc:
        message = str(exc)
        if "DevTools remote debugging requires a non-default data directory" in message:
            raise RuntimeError(
                "当前 Chrome 禁止 Playwright 通过 Default 用户目录建立 DevTools 连接。"
                "无人值守必须改用专用持久化用户目录，或采用浏览器扩展控制方案。"
            ) from exc
        raise


def collect_from_jzt(
    chrome_user_data_dir: Path,
    chrome_profile: str,
    chrome_executable: Path | None,
    login_timeout: int,
    headless: bool = False,
) -> tuple[Decimal, Decimal, Decimal]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("缺少 playwright。请执行：python -m pip install playwright") from exc
    if not chrome_user_data_dir.is_dir():
        raise FileNotFoundError(f"Chrome 用户数据目录不存在: {chrome_user_data_dir}")
    with sync_playwright() as playwright:
        log("启动 Chrome 并打开京准通首页...")
        context = launch_chrome_context(
            playwright, chrome_user_data_dir, chrome_profile, chrome_executable, headless=headless
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(JZT_HOME_URL, wait_until="domcontentloaded", timeout=60_000)
            _wait_for_login(page, login_timeout)
            page.locator(".quick-date-item", has_text="昨天").first.click(timeout=20_000)
            page.wait_for_timeout(1_000)
            total_cost = _amount_from_card(page, "总花费")
            page.locator(".cost-top-item", has=page.locator(".cost-top-item-label", has_text="快车")).first.click(timeout=20_000)
            fast_car_order_amount = _stable_metric_amount(page, "总订单金额")
            page.locator(".cost-top-item", has=page.locator(".cost-top-item-label", has_text="全站营销")).first.click(timeout=20_000)
            all_site_transaction_amount = _stable_metric_amount(page, "全站交易额")
            return total_cost, fast_car_order_amount, all_site_transaction_amount
        finally:
            context.close()


def collect_daily_cost_roi(
    db_path: Path = DEFAULT_DB_PATH,
    chrome_user_data_dir: Path = DEFAULT_CHROME_USER_DATA_DIR,
    chrome_profile: str = DEFAULT_CHROME_PROFILE,
    chrome_executable: Path | None = None,
    login_timeout: int = 300,
    headless: bool = False,
    report_date: date | None = None,
    test_amounts: tuple[Decimal, Decimal, Decimal] | None = None,
    workbook_path: Path | None = None,
) -> dict[str, Any]:
    """采集并按业务日期入库；同一天已有记录时不重复打开浏览器。

    ``test_amounts`` 仅用于自动化集成测试，生产调用保持为 ``None``，从京准通页面读取。
    """
    # The first central-store use imports existing standalone records. It is
    # idempotent and keeps historical JZT observations available.
    if Path(db_path).resolve() == DEFAULT_DB_PATH.resolve():
        try:
            from crawlers.jd_raw_store import migrate_legacy_jzt_records
            migrate_legacy_jzt_records(db_path)
        except Exception as exc:
            log(f"[提示] 旧京准通库迁移失败（不影响本次采集）: {exc}")
    target_date = report_date or (date.today() - timedelta(days=1))
    existing = get_daily_record(db_path, target_date)
    if existing:
        result = {
            "ok": True,
            "inserted": False,
            "reason": "already_collected_today",
            "record": existing,
        }
    else:
        if test_amounts is None:
            total_cost, fast_car_order_amount, all_site_transaction_amount = collect_from_jzt(
                chrome_user_data_dir, chrome_profile, chrome_executable, login_timeout, headless
            )
        else:
            total_cost, fast_car_order_amount, all_site_transaction_amount = test_amounts
        row, inserted = save_daily_record(
            db_path, target_date, total_cost, fast_car_order_amount, all_site_transaction_amount
        )
        result = {
            "ok": True,
            "inserted": inserted,
            "reason": "collected" if inserted else "already_collected_today",
            "record": row,
        }

    if workbook_path:
        apply_to_report_workbook(workbook_path, result["record"])
        result["workbook"] = str(workbook_path)
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集京准通 cost 与 ROI")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite 文件路径")
    parser.add_argument(
        "--chrome-user-data-dir", type=Path, default=DEFAULT_CHROME_USER_DATA_DIR,
        help="Chrome User Data 根目录，默认使用当前 Windows 用户的本机 Chrome 配置",
    )
    parser.add_argument("--chrome-profile", default=DEFAULT_CHROME_PROFILE, help="Chrome 档案目录名，默认 Default")
    parser.add_argument("--chrome-executable", type=Path, help="Chrome 可执行文件路径，默认自动检测本机安装")
    parser.add_argument("--login-timeout", type=int, default=300, help="未登录时等待人工登录的秒数，默认 300")
    parser.add_argument("--profile-dir", dest="chrome_user_data_dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--headless", action="store_true", help="无界面运行；首次登录不可使用")
    parser.add_argument("--workbook", type=Path, help="可选：将采集结果写入指定日报 xlsx 的京准通数据页")
    parser.add_argument("--initialize-template", type=Path, help="只初始化指定日报模板的京准通数据页和公式")
    parser.add_argument("--no-browser", action="store_true", help="不访问京东，使用下列三个金额测试数据库写入")
    parser.add_argument("--cost", help="总花费，仅 --no-browser 时必填")
    parser.add_argument("--fast-order-amount", help="快车总订单金额，仅 --no-browser 时必填")
    parser.add_argument("--all-site-transaction-amount", help="全站营销全站交易额，仅 --no-browser 时必填")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.initialize_template:
            initialize_report_template(args.initialize_template)
            log(f"日报模板公式已初始化：{args.initialize_template}")
            return 0
        test_amounts = None
        if args.no_browser:
            values = (args.cost, args.fast_order_amount, args.all_site_transaction_amount)
            if not all(values):
                raise ValueError("--no-browser 必须同时提供 --cost、--fast-order-amount、--all-site-transaction-amount")
            test_amounts = tuple(parse_amount(value) for value in values)
        result = collect_daily_cost_roi(
            db_path=args.db,
            chrome_user_data_dir=args.chrome_user_data_dir,
            chrome_profile=args.chrome_profile,
            chrome_executable=args.chrome_executable,
            login_timeout=args.login_timeout,
            headless=args.headless,
            test_amounts=test_amounts,
            workbook_path=args.workbook,
        )
        row = result["record"]
        log(
            f"采集{'入库完成' if result['inserted'] else '已存在，未重复采集'}："
            f"cost={row['total_cost']}，ROI={row['roi']}，数据库={args.db}"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"采集失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
