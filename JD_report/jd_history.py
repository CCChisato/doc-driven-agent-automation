#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compatibility access for JD sales history.

The old ``data/history/jd_sales.db`` is retired.  All new reads use the
central raw-export database ``data/raw/JD.db``. Full source workbooks, rather
than isolated SKU/AX pairs, are required for new writes so provenance remains
intact.
"""


def ingest(date_iso, sku_ax_pairs):
    raise RuntimeError(
        "销量历史已集中到 JD.db；请调用 ingest_default_horizontal_export(完整默认横版文件)"
    )


def get(date_iso):
    from crawlers.jd_raw_store import get_yesterday_sales_map
    return get_yesterday_sales_map(date_iso)


def dates():
    import sqlite3
    from crawlers.jd_raw_store import DEFAULT_DB_PATH, ensure_database

    ensure_database()
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        rows = conn.execute(
            "SELECT DISTINCT report_date FROM jd_default_horizontal_rows "
            "WHERE source_row_number > 1 ORDER BY report_date"
        ).fetchall()
    return [row[0] for row in rows]
