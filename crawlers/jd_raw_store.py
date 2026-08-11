#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Central SQLite storage for JD source exports and JZT cost/ROI records.

The default-horizontal export is stored row-for-row as sparse cell JSON.  This
preserves every non-empty source cell and its original XML numeric/text flag,
without creating thousands of fragile SQLite columns.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
import zipfile
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from openpyxl import load_workbook


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = BASE_DIR / "data" / "raw" / "JD.db"
LEGACY_JZT_DB_PATH = BASE_DIR / "data" / "jzt_cost_roi.db"
W = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DATE_IN_FILENAME = re.compile(r"-(\d{8})(?:-|\.xlsx$)")
COLUMN_IN_REF = re.compile(r"([A-Z]+)\d+$")


JD_DEFAULT_EXPORT_SCHEMA = """
CREATE TABLE IF NOT EXISTS jd_default_horizontal_rows (
    id TEXT PRIMARY KEY NOT NULL,
    source_file TEXT NOT NULL,
    source_file_sha256 TEXT NOT NULL,
    source_file_mtime_utc TEXT NOT NULL,
    report_date TEXT NOT NULL,
    source_row_number INTEGER NOT NULL,
    imported_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sku TEXT,
    yesterday_sales TEXT,
    previous_sales TEXT,
    raw_cells_json TEXT NOT NULL,
    UNIQUE (source_file_sha256, source_row_number)
);
CREATE INDEX IF NOT EXISTS idx_jd_default_rows_date_sku
    ON jd_default_horizontal_rows (report_date, sku);
CREATE INDEX IF NOT EXISTS idx_jd_default_rows_file
    ON jd_default_horizontal_rows (source_file_sha256);
"""

JZT_COST_ROI_SCHEMA = """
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
CREATE UNIQUE INDEX IF NOT EXISTS uq_jzt_cost_roi_report_date_source
    ON jzt_cost_roi_records (report_date, source);
CREATE INDEX IF NOT EXISTS idx_jzt_cost_roi_report_date
    ON jzt_cost_roi_records (report_date);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_database(db_path: Path = DEFAULT_DB_PATH) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript(JD_DEFAULT_EXPORT_SCHEMA)
        conn.executescript(JZT_COST_ROI_SCHEMA)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _date_from_filename(path: Path) -> date:
    match = DATE_IN_FILENAME.search(path.name)
    if not match:
        raise ValueError(f"默认横版文件名缺少业务日期（YYYYMMDD）：{path.name}")
    return datetime.strptime(match.group(1), "%Y%m%d").date()


def _normalise_key(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        decimal = Decimal(text)
        if decimal == decimal.to_integral_value():
            return str(int(decimal))
    except InvalidOperation:
        pass
    return text


def _value_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value)


def _col_from_ref(reference: str) -> str:
    match = COLUMN_IN_REF.match(reference)
    if not match:
        raise ValueError(f"无效 Excel 单元格坐标：{reference}")
    return match.group(1)


def _read_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(node.text or "" for node in item.iter(W + "t")) for item in root.findall(W + "si")]


def _sheet_xml_path(archive: zipfile.ZipFile) -> str:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {item.get("Id"): item.get("Target") for item in relationships}
    sheets = workbook.find(W + "sheets")
    if sheets is None:
        raise ValueError("默认横版中找不到工作表")
    selected = None
    for sheet in sheets.findall(W + "sheet"):
        target = targets.get(sheet.get(R + "id"), "").lstrip("/")
        path = target if target.startswith("xl/") else "xl/" + target
        if path.endswith("sheet1.xml"):
            return path
        selected = selected or path
    if not selected:
        raise ValueError("默认横版中找不到工作表 XML")
    return selected


def _cell_text(cell: ET.Element, shared_strings: list[str]) -> str | None:
    kind = cell.get("t")
    if kind == "inlineStr":
        return "".join(node.text or "" for node in cell.iter(W + "t"))
    value = cell.find(W + "v")
    if value is None:
        return None
    if kind == "s":
        return shared_strings[int(value.text)]
    return value.text


def parse_default_horizontal_export(path: str | Path) -> list[tuple[int, dict[str, tuple[str, bool]]]]:
    """Read the exact logical cell values from the source XLSX without formulas."""
    source = Path(path)
    with zipfile.ZipFile(source) as archive:
        shared = _read_shared_strings(archive)
        root = ET.fromstring(archive.read(_sheet_xml_path(archive)))
        rows: list[tuple[int, dict[str, tuple[str, bool]]]] = []
        for row in root.findall(".//" + W + "row"):
            row_number = int(row.get("r"))
            cells: dict[str, tuple[str, bool]] = {}
            for cell in row.findall(W + "c"):
                reference = cell.get("r")
                value = _cell_text(cell, shared)
                if reference and value is not None:
                    cells[reference] = (value, cell.get("t") in (None, "n", "b"))
            rows.append((row_number, cells))
    if not rows:
        raise ValueError(f"默认横版没有数据行：{source}")
    return rows


def _cells_json(cells: dict[str, tuple[str, bool]]) -> str:
    # Keys are Excel column letters. Values preserve source cell text and type.
    payload = {
        _col_from_ref(reference): {"value": value, "is_numeric": numeric}
        for reference, (value, numeric) in cells.items()
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def get_yesterday_sales_map(report_day: date | str, db_path: Path = DEFAULT_DB_PATH) -> dict[str, str]:
    """Return SKU -> current source AX (the next report's previous-sales input)."""
    ensure_database(db_path)
    iso = report_day.isoformat() if isinstance(report_day, date) else str(report_day)
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            """SELECT sku, yesterday_sales FROM jd_default_horizontal_rows
               WHERE report_date = ? AND source_row_number > 1
                 AND sku IS NOT NULL AND yesterday_sales IS NOT NULL
               ORDER BY updated_at DESC""",
            (iso,),
        ).fetchall()
    result: dict[str, str] = {}
    for sku, sales in rows:
        result.setdefault(str(sku), str(sales))
    return result


def load_default_horizontal_export(
    report_day: date | str,
    db_path: Path = DEFAULT_DB_PATH,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """Restore one complete default-horizontal export from SQLite.

    The raw workbook remains the audit artifact, but report generation consumes
    this persisted representation.  A hash may be supplied after an import to
    bind a run to the exact file it just validated.
    """
    ensure_database(db_path)
    iso = report_day.isoformat() if isinstance(report_day, date) else str(report_day)
    with closing(sqlite3.connect(db_path)) as conn:
        if source_sha256:
            selected = conn.execute(
                """SELECT source_file, source_file_sha256, source_file_mtime_utc
                   FROM jd_default_horizontal_rows
                   WHERE report_date = ? AND source_file_sha256 = ?
                   ORDER BY source_row_number LIMIT 1""",
                (iso, source_sha256),
            ).fetchone()
        else:
            selected = conn.execute(
                """SELECT source_file, source_file_sha256, source_file_mtime_utc
                   FROM jd_default_horizontal_rows
                   WHERE report_date = ?
                   ORDER BY source_file_mtime_utc DESC, updated_at DESC, source_row_number
                   LIMIT 1""",
                (iso,),
            ).fetchone()
        if not selected:
            raise LookupError(f"JD.db 中没有业务日期 {iso} 的默认横版原始数据")
        source_file, selected_hash, source_mtime = selected
        rows = conn.execute(
            """SELECT source_row_number, raw_cells_json
               FROM jd_default_horizontal_rows
               WHERE report_date = ? AND source_file_sha256 = ?
               ORDER BY source_row_number""",
            (iso, selected_hash),
        ).fetchall()

    restored: list[tuple[int, dict[str, tuple[str, bool]]]] = []
    for row_number, raw_json in rows:
        try:
            raw_cells = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"JD.db 中 {iso} 第 {row_number} 行原始 JSON 损坏，不能生成日报"
            ) from exc
        cells: dict[str, tuple[str, bool]] = {}
        for column, item in raw_cells.items():
            if not isinstance(item, dict) or "value" not in item:
                raise ValueError(f"JD.db 中 {iso} 第 {row_number} 行单元格结构无效: {column}")
            cells[f"{column}{row_number}"] = (str(item["value"]), bool(item.get("is_numeric")))
        restored.append((int(row_number), cells))

    if not restored or restored[0][0] != 1:
        raise ValueError(f"JD.db 中 {iso} 的默认横版缺少表头行，不能生成日报")
    expected_rows = list(range(1, restored[-1][0] + 1))
    actual_rows = [row_number for row_number, _ in restored]
    if actual_rows != expected_rows:
        raise ValueError(f"JD.db 中 {iso} 的默认横版行号不连续，不能生成日报")
    return {
        "report_date": iso,
        "source_file": source_file,
        "source_sha256": selected_hash,
        "source_file_mtime_utc": source_mtime,
        "rows": restored,
        "data_rows": len(restored) - 1,
    }


def list_default_horizontal_report_dates(db_path: Path = DEFAULT_DB_PATH) -> list[date]:
    """List business dates that have at least one persisted default export."""
    ensure_database(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT DISTINCT report_date FROM jd_default_horizontal_rows ORDER BY report_date"
        ).fetchall()
    return [datetime.strptime(str(row[0]), "%Y-%m-%d").date() for row in rows]


def _previous_day_sales(report_day: date, db_path: Path) -> dict[str, str]:
    return get_yesterday_sales_map(report_day - timedelta(days=1), db_path)


def ingest_default_horizontal_export(path: str | Path, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Idempotently persist every source row and derive its previous-sales value."""
    source = Path(path).resolve()
    if not source.is_file() or source.name.startswith("~$"):
        raise FileNotFoundError(f"不是可入库的默认横版文件：{source}")
    report_day = _date_from_filename(source)
    ensure_database(db_path)
    source_hash = _sha256(source)
    imported_at = now_utc()
    mtime = datetime.fromtimestamp(source.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    previous_sales = _previous_day_sales(report_day, db_path)
    rows = parse_default_horizontal_export(source)
    values = []
    data_rows = 0
    for row_number, cells in rows:
        sku_value = cells.get(f"C{row_number}")
        sales_value = cells.get(f"AX{row_number}")
        sku = _normalise_key(sku_value[0]) if row_number > 1 and sku_value else None
        yesterday_sales = _value_text(sales_value[0]) if row_number > 1 and sales_value else None
        prior_sales = previous_sales.get(sku) if sku else None
        if row_number > 1:
            data_rows += 1
        values.append((
            uuid.uuid4().hex, str(source), source_hash, mtime, report_day.isoformat(), row_number,
            imported_at, imported_at, sku, yesterday_sales, prior_sales, _cells_json(cells),
        ))
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executemany(
            """INSERT INTO jd_default_horizontal_rows
               (id, source_file, source_file_sha256, source_file_mtime_utc, report_date,
                source_row_number, imported_at, updated_at, sku, yesterday_sales,
                previous_sales, raw_cells_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_file_sha256, source_row_number) DO UPDATE SET
                 updated_at=excluded.updated_at,
                 previous_sales=COALESCE(excluded.previous_sales, jd_default_horizontal_rows.previous_sales)""",
            values,
        )
    return {
        "report_date": report_day.isoformat(), "source_file": str(source),
        "source_sha256": source_hash, "rows": len(rows), "data_rows": data_rows,
        "previous_sales_resolved": sum(1 for value in values[1:] if value[10] is not None),
    }


def supplement_previous_sales_from_report(
    report_path: str | Path, db_path: Path = DEFAULT_DB_PATH
) -> dict[str, Any]:
    """Seed/verify previous sales from the report's persisted K column values."""
    report = Path(report_path).resolve()
    report_day = _date_from_filename(report)
    workbook = load_workbook(report, data_only=True, read_only=True)
    try:
        sheet = workbook.worksheets[0]
        report_rows: dict[str, tuple[str | None, str | None]] = {}
        for row in range(7, sheet.max_row + 1):
            sku = _normalise_key(sheet.cell(row, 2).value)
            if sku:
                report_rows[sku] = (_value_text(sheet.cell(row, 10).value), _value_text(sheet.cell(row, 11).value))
    finally:
        workbook.close()
    ensure_database(db_path)
    updated = 0
    j_compared = j_equal = k_compared = k_equal = 0
    previous_day_values = _previous_day_sales(report_day, db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        for sku, (report_yesterday, report_previous) in report_rows.items():
            stored = conn.execute(
                """SELECT yesterday_sales, previous_sales FROM jd_default_horizontal_rows
                   WHERE report_date = ? AND sku = ? AND source_row_number > 1""",
                (report_day.isoformat(), sku),
            ).fetchone()
            if not stored:
                continue
            current_sales, stored_previous = stored
            if report_yesterday is not None and current_sales is not None:
                j_compared += 1
                if _normalise_key(report_yesterday) == _normalise_key(current_sales):
                    j_equal += 1
            previous_day_value = previous_day_values.get(sku)
            if report_previous is not None and previous_day_value is not None:
                k_compared += 1
                if _normalise_key(report_previous) == _normalise_key(previous_day_value):
                    k_equal += 1
            if report_previous is not None and _normalise_key(stored_previous) != _normalise_key(report_previous):
                conn.execute(
                    """UPDATE jd_default_horizontal_rows
                       SET previous_sales = ?, updated_at = ?
                       WHERE report_date = ? AND sku = ? AND source_row_number > 1""",
                    (report_previous, now_utc(), report_day.isoformat(), sku),
                )
                updated += 1
    return {
        "report_date": report_day.isoformat(), "report_file": str(report),
        "report_sku_rows": len(report_rows), "previous_sales_supplemented": updated,
        "report_j_compared": j_compared, "report_j_equal": j_equal,
        "report_k_compared": k_compared, "report_k_equal": k_equal,
    }


def bootstrap_raw_history(
    raw_dir: Path = BASE_DIR / "data" / "raw" / "JD",
    report_dir: Path = BASE_DIR / "data" / "reports" / "JD",
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Import existing default exports chronologically, then enrich from reports."""
    raw_files = sorted(
        (path for path in Path(raw_dir).glob("*.xlsx") if not path.name.startswith("~$")),
        key=_date_from_filename,
    )
    imports = [ingest_default_horizontal_export(path, db_path) for path in raw_files]
    enrichments = []
    for item in imports:
        report = Path(report_dir) / f"日报-{item['report_date'].replace('-', '')}.xlsx"
        if report.is_file():
            enrichments.append(supplement_previous_sales_from_report(report, db_path))
    return {"db_path": str(Path(db_path).resolve()), "imports": imports, "reports": enrichments}


def migrate_legacy_jzt_records(
    db_path: Path = DEFAULT_DB_PATH, legacy_path: Path = LEGACY_JZT_DB_PATH
) -> int:
    """Copy the legacy standalone JZT records into the central database once."""
    legacy = Path(legacy_path)
    if not legacy.is_file() or legacy.resolve() == Path(db_path).resolve():
        return 0
    ensure_database(db_path)
    with closing(sqlite3.connect(legacy)) as source:
        exists = source.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='jzt_cost_roi_records'"
        ).fetchone()
        if not exists:
            return 0
        rows = source.execute(
            """SELECT id, collected_at, report_date, source, total_cost, fast_car_order_amount,
                      all_site_transaction_amount, total_profit, roi, data_json, schema_version, updated_at
               FROM jzt_cost_roi_records"""
        ).fetchall()
    with closing(sqlite3.connect(db_path)) as target, target:
        target.executemany(
            """INSERT INTO jzt_cost_roi_records
               (id, collected_at, report_date, source, total_cost, fast_car_order_amount,
                all_site_transaction_amount, total_profit, roi, data_json, schema_version, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(report_date, source) DO NOTHING""",
            rows,
        )
    return len(rows)
