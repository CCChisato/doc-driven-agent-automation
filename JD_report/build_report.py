#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
京东商智 -> 某企业日报 自动装入脚本

把影刀下载的原始报表数据写入「日报模板.xlsx」的「源数据」页，
其余页面全部由模板自带的公式重算；公式、图片、版式原样保留。

用法:
    python build_report.py --make-template                      # 从样本生成空模板
    python build_report.py <下载文件.xlsx> [-o 输出文件.xlsx] [--template 模板.xlsx]
"""
import argparse
import datetime
import glob
import os
import re
import zipfile
from decimal import Decimal
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DEFAULT = os.path.join(BASE_DIR, "report_sample.xlsx")
TEMPLATE_DEFAULT = os.path.join(BASE_DIR, "日报模板.xlsx")
REPORT_DIR_DEFAULT = os.path.join(os.path.dirname(BASE_DIR), "data", "reports", "JD")


_NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?$")


# ---------- 基础工具 ----------

def _xml_escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _col_to_index(col):
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch.upper()) - 64) if ch.isalpha() else n
    return n - 1


def _index_to_col(i):
    i += 1
    s = ""
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _looks_numeric(s):
    return bool(s) and bool(_NUM_RE.match(s.strip()))


def _read_shared_strings(z):
    try:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(t.text or "" for t in si.iter(W + "t")) for si in root.findall(W + "si")]


def _sheet_xml_paths(z):
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {rel.get("Id"): rel.get("Target") for rel in rels}
    out = {}
    for sh in wb.find(W + "sheets").findall(W + "sheet"):
        name = sh.get("name")
        t = target.get(sh.get(R + "id"), "")
        # Excel libraries may store relationship targets as either a relative
        # path ("worksheets/sheet1.xml") or an absolute package path
        # ("/xl/worksheets/sheet1.xml"). Normalize both to a ZIP member name.
        t = t.lstrip("/")
        out[name] = t if t.startswith("xl/") else "xl/" + t
    return out


def _cell_text(c, shared):
    t = c.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in c.iter(W + "t"))
    v = c.find(W + "v")
    if v is None:
        return None
    if t == "s":
        return shared[int(v.text)]
    return v.text


def _header_texts_from_sheet(z, path_in_zip):
    shared = _read_shared_strings(z)
    root = ET.fromstring(z.read(path_in_zip))
    row1 = root.find(".//" + W + "row")
    if row1 is None:
        return []
    cells = {c.get("r"): _cell_text(c, shared) for c in row1.findall(W + "c")}
    n = max((_col_to_index(r) for r in cells), default=-1) + 1
    return [cells.get(_index_to_col(i) + "1") for i in range(n)]


# ---------- 读取下载文件 ----------

def _parse_raw_sheet(raw_path):
    with zipfile.ZipFile(raw_path) as z:
        paths = _sheet_xml_paths(z)
        p = None
        for name, path in paths.items():
            if path.endswith("sheet1.xml"):
                p = path
                break
        if p is None:
            p = next(iter(paths.values())) if paths else None
        if p is None:
            raise ValueError("下载文件中找不到工作表")
        shared = _read_shared_strings(z)
        root = ET.fromstring(z.read(p))
        rows = []
        for row in root.findall(".//" + W + "row"):
            r = int(row.get("r"))
            cells = {}
            for c in row.findall(W + "c"):
                ref = c.get("r")
                if ref:
                    text = _cell_text(c, shared)
                    if text is None:
                        continue
                    cells[ref] = (text, c.get("t") in (None, "n", "b"))
            rows.append((r, cells))
        if not rows:
            raise ValueError("下载文件中没有数据行")
        return rows


# ---------- 生成新「源数据」页 XML ----------

def _inline_cell(ref, s_attr, text):
    return f'<c r="{ref}"{s_attr} t="inlineStr"><is><t>{_xml_escape(text)}</t></is></c>'


def _to_number_literal(value):
    """把科学计数法形式的数字转成普通整数文本（单元格仍是数字类型，与模板样本一致）。"""
    s = str(value).strip()
    if _looks_numeric(s):
        try:
            d = Decimal(s)
            if d == d.to_integral_value():
                return str(int(d))
        except Exception:
            pass
    return s


def _build_sheetdata(raw_rows, tpl_src_xml, headers):
    ncols = len(headers)
    col_letters = [_index_to_col(i) for i in range(ncols)]

    raw_by_row = {r: cells for r, cells in raw_rows}

    tpl = ET.fromstring(tpl_src_xml)
    tpl_row_attrs = {}
    tpl_cells = {}
    for row in tpl.findall(".//" + W + "row"):
        r = int(row.get("r"))
        attrs = {}
        for k, v in row.attrib.items():
            if "}" in k or k == "r":
                continue
            attrs[k] = v
        tpl_row_attrs[r] = attrs
        tpl_cells[r] = {c.get("r"): c for c in row.findall(W + "c")}

    out = []
    for r in range(1, 98):
        row_attrs = "".join(f' {k}="{_xml_escape(v)}"' for k, v in tpl_row_attrs.get(r, {}).items())
        cells = tpl_cells.get(r, {})
        raw_cells = raw_by_row.get(r, {})
        parts = []
        for col in col_letters:
            ref = col + str(r)
            value = raw_cells.get(ref)
            tpl_c = cells.get(ref)
            s_attr = f' s="{tpl_c.get("s")}"' if tpl_c is not None and tpl_c.get("s") else ""
            if value is None:
                if tpl_c is not None:
                    parts.append(f'<c r="{ref}"{s_attr}/>')
                continue
            text, is_num = value
            if r == 1:
                parts.append(_inline_cell(ref, s_attr, text))
            elif is_num:
                lit = _to_number_literal(text)
                parts.append(f'<c r="{ref}"{s_attr}><v>{_xml_escape(lit)}</v></c>')
            else:
                parts.append(_inline_cell(ref, s_attr, text))
        out.append(f'<row r="{r}"{row_attrs}>' + "".join(parts) + "</row>")
    return "<sheetData>" + "".join(out) + "</sheetData>"


# All current workbook formulas reading from ``源数据`` stop at AX. Some JD
# exports append/remove warehouse-specific columns after that point; those
# columns remain in the raw source sheet but do not affect the daily report.
_SOURCE_FORMULA_LAST_COLUMN = "AX"


def _enable_full_calc(wb_xml):
    """打开文件时强制全部重算，保证新数据立即反映到各报表页。"""
    if "fullCalcOnLoad" in wb_xml:
        return wb_xml
    m = re.search(r"<calcPr\b([^>]*)/>", wb_xml)
    if m:
        attrs = m.group(1)
        if "fullCalcOnLoad" not in attrs:
            attrs += ' fullCalcOnLoad="1"'
            wb_xml = wb_xml[: m.start()] + "<calcPr" + attrs + "/>" + wb_xml[m.end():]
        return wb_xml
    return wb_xml.replace("</workbook>", '<calcPr calcId="0" fullCalcOnLoad="1"/></workbook>', 1)


# ---------- 模板生成 ----------

def _blank_source_sheet(xml_bytes):
    xml = xml_bytes.decode("utf-8")

    def blank_row(m):
        if m.group(1) == "1":
            return m.group(0)
        return re.sub(r"<v>.*?</v>|<is>.*?</is>", "", m.group(0), flags=re.S)

    xml = re.sub(r'<row r="(\d+)"[^>]*>.*?</row>', blank_row, xml, flags=re.S)
    return xml.encode("utf-8")


def make_template(sample_path=SAMPLE_DEFAULT, out_path=TEMPLATE_DEFAULT):
    """从样本生成空模板：清空「源数据」第 2..97 行内容，其余原样保留。"""
    if not os.path.isfile(sample_path):
        raise FileNotFoundError("样本不存在: " + sample_path)
    with zipfile.ZipFile(sample_path) as zin:
        paths = _sheet_xml_paths(zin)
        src = paths.get("源数据")
        if src is None:
            raise ValueError("样本中找不到「源数据」页")
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in zin.namelist():
                data = zin.read(n)
                if n == src:
                    data = _blank_source_sheet(data)
                zout.writestr(n, data)
    return out_path


# ---------- 主流程 ----------

def _write_output(zin, src_path, new_src_xml, wb_xml, dest):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            if n == src_path:
                data = new_src_xml.encode("utf-8")
            elif n == "xl/workbook.xml":
                data = wb_xml.encode("utf-8")
            else:
                data = zin.read(n)
            zout.writestr(n, data)

def _default_output(input_file):
    m = re.search(r"-(\d{8})-", os.path.basename(input_file))
    if m:
        date_part = m.group(1)
    else:
        import datetime
        date_part = datetime.datetime.now().strftime("%Y%m%d")
    out_dir = os.environ.get("JD_REPORT_OUTPUT_DIR", REPORT_DIR_DEFAULT)
    return os.path.join(out_dir, "日报-" + date_part + ".xlsx")


def _verify_zip(output_file):
    issues = []
    with zipfile.ZipFile(output_file) as z:
        wb_xml = z.read("xl/workbook.xml").decode("utf-8")
        if "fullCalcOnLoad" not in wb_xml:
            issues.append("workbook.xml 缺少 fullCalcOnLoad")
        paths = _sheet_xml_paths(z)
        src = paths.get("源数据")
        if not src:
            issues.append("找不到「源数据」页")
            return issues
        shared = _read_shared_strings(z)
        root = ET.fromstring(z.read(src))
        rows = root.findall(".//" + W + "row")
        if len(rows) != 97:
            issues.append(f"「源数据」行数应为 97，实际 {len(rows)}")
        if rows:
            r1 = {c.get("r"): _cell_text(c, shared) for c in rows[0].findall(W + "c")}
            if len(r1) != 5492:
                issues.append(f"表头列数应为 5492，实际 {len(r1)}")
        if len(rows) > 1:
            r2 = {c.get("r"): _cell_text(c, shared) for c in rows[1].findall(W + "c")}
            c2, u2 = r2.get("C2"), r2.get("U2")
            if not (isinstance(c2, str) and c2.isdigit() and len(c2) >= 8):
                issues.append(f"C2(SKU) 应为文本数字，实际 {c2!r}")
            if not (isinstance(u2, str) and u2.isdigit() and len(u2) >= 8):
                issues.append(f"U2(SPU编码) 应为文本数字，实际 {u2!r}")
    return issues


def build_report(
    input_file,
    output_file=None,
    template_file=None,
    prev_file=None,
    auto_roi=True,
    validate_manual=None,
    collect_summary=False,
    raw_rows=None,
    persist_current_raw=True,
    require_input_file=True,
):
    input_file = os.path.abspath(input_file)
    if require_input_file and not os.path.isfile(input_file) and not os.path.splitext(input_file)[1]:
        candidate = input_file + ".xlsx"
        if os.path.isfile(candidate):
            input_file = candidate
    if require_input_file and not os.path.isfile(input_file):
        raise FileNotFoundError("下载文件不存在: " + input_file)

    template_file = template_file or TEMPLATE_DEFAULT
    if not os.path.isfile(template_file):
        raise FileNotFoundError("模板不存在，请先运行: python build_report.py --make-template  (" + template_file + ")")

    if output_file is None:
        output_file = _default_output(input_file)
    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)

    # Normal production passes rows restored from JD.db.  Keeping the file path
    # here preserves the business-date/output-name contract and audit trail.
    if raw_rows is None:
        if not os.path.isfile(input_file):
            raise FileNotFoundError("没有提供数据库原始行，且下载文件不存在: " + input_file)
        raw_rows = _parse_raw_sheet(input_file)
    else:
        raw_rows = list(raw_rows)
    raw_by_row = {r: cells for r, cells in raw_rows}
    header_cells = raw_by_row.get(1, {})
    ncols = max((_col_to_index(ref) for ref in header_cells), default=-1) + 1
    headers = []
    for i in range(ncols):
        item = header_cells.get(_index_to_col(i) + "1")
        headers.append((_index_to_col(i), item[0] if item else None))
    if not headers or not headers[0][1]:
        raise ValueError("下载文件第一行不是表头")

    with zipfile.ZipFile(template_file) as zin:
        tpl_paths = _sheet_xml_paths(zin)
        src_path = tpl_paths.get("源数据")
        if src_path is None:
            raise ValueError("模板中找不到「源数据」页")

        tpl_headers = _header_texts_from_sheet(zin, src_path)
        raw_headers = [name for _, name in headers]
        if tpl_headers != raw_headers:
            bad = sum(1 for a, b in zip(tpl_headers, raw_headers) if a != b)
            required_count = _col_to_index(_SOURCE_FORMULA_LAST_COLUMN) + 1
            core_headers_match = (
                len(raw_headers) >= required_count
                and tpl_headers[:required_count] == raw_headers[:required_count]
            )
            if not core_headers_match:
                raise ValueError(
                    f"下载文件表头与模板「源数据」核心列 A:{_SOURCE_FORMULA_LAST_COLUMN} 不一致"
                    f"（总计 {bad} 处不同），请确认下载的是同一份报表类型"
                )
            print(
                f"[兼容] 源数据表头在 {_SOURCE_FORMULA_LAST_COLUMN} 之后有 {bad} 处仓库扩展字段差异；"
                "该区间未被当前日报模板公式引用，按原始字段保留。"
            )
            # Keep the source sheet's fixed-width contract for downstream WPS
            # validation.  _build_sheetdata still writes only actual raw cells;
            # columns omitted by this export become blank, never fabricated data.
            headers = [(_index_to_col(index), name) for index, name in enumerate(tpl_headers)]

        tpl_src_xml = zin.read(src_path).decode("utf-8")
        wb_xml = zin.read("xl/workbook.xml").decode("utf-8")
        wb_xml = _enable_full_calc(wb_xml)

        new_sd = _build_sheetdata(raw_rows, tpl_src_xml, headers)
        if "<sheetData>" in tpl_src_xml:
            new_src_xml = re.sub(r"<sheetData>.*?</sheetData>", new_sd, tpl_src_xml, count=1, flags=re.S)
        else:
            new_src_xml = re.sub(r"<sheetData\s*/>", new_sd, tpl_src_xml, count=1)

        try:
            _write_output(zin, src_path, new_src_xml, wb_xml, output_file)
        except PermissionError:
            import datetime as _dt
            base, ext = os.path.splitext(output_file)
            alt = f"{base}-{_dt.datetime.now().strftime('%H%M%S')}{ext}"
            print(f"目标文件正被占用（可能正用 WPS/Excel 打开），已自动改用: {alt}")
            _write_output(zin, src_path, new_src_xml, wb_xml, alt)
            output_file = alt

    issues = _verify_zip(output_file)
    if issues:
        raise RuntimeError("输出校验未通过: " + "; ".join(issues))

    summary = _automate_report(
        output_file,
        input_file,
        prev_file=prev_file,
        auto_roi=auto_roi,
        validate_manual=validate_manual,
        persist_current_raw=persist_current_raw,
    )

    print(f"已写入 {len(raw_rows) - 1} 行数据 × {ncols} 列")
    print(f"日报已生成: {output_file}")
    if collect_summary:
        return output_file, summary
    return output_file


def _load_history():
    try:
        import jd_history
        return jd_history
    except Exception:
        try:
            from JD_report import jd_history
            return jd_history
        except Exception:
            return None


def _date_from_filename(path):
    m = re.search(r"-(\d{8})-", os.path.basename(path))
    if m:
        try:
            return datetime.datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            return None
    return None


def _find_prev_file(input_file, prev_date):
    d = os.path.dirname(os.path.abspath(input_file))
    pat = "*" + prev_date.strftime("%Y%m%d") + "*.xlsx"
    hits = [p for p in glob.glob(os.path.join(d, pat)) if not os.path.basename(p).startswith("~$")]
    return hits[0] if hits else None


def _read_prev_sales(prev_path):
    """从昨天的下载文件读取 SKU -> 全国昨日出库商品件数(AX)。"""
    out = {}
    for r, cells in _parse_raw_sheet(prev_path):
        if r == 1:
            continue
        sku = cells.get("C" + str(r))
        ax = cells.get("AX" + str(r))
        if sku is None or ax is None:
            continue
        out[_to_number_literal(sku[0])] = ax[0]
    return out


def _patch_report_sheet(xml_bytes, shared, prev_sales, auto_roi=True):
    """报表页：K7:K85 填前日销量，K4 保持京准通 ROI 公式。"""
    xml = xml_bytes.decode("utf-8")
    root = ET.fromstring(xml)
    sku_by_row = {}
    for row in root.findall(".//" + W + "row"):
        r = int(row.get("r"))
        if 7 <= r <= 85:
            for c in row.findall(W + "c"):
                if c.get("r") == "B" + str(r):
                    sku_by_row[r] = _cell_text(c, shared)
    filled = missing = 0
    for r in range(7, 86):
        ref = "K" + str(r)
        pat = re.compile(r'<c r="' + ref + r'"[^>]*?(?:/>|>.*?</c>)', re.S)
        m = pat.search(xml)
        s_attr = ""
        if m:
            sm = re.search(r'\bs="(\d+)"', m.group(0))
            if sm:
                s_attr = ' s="' + sm.group(1) + '"'
        sku = sku_by_row.get(r)
        sku_key = _to_number_literal(sku) if sku else None
        val = prev_sales.get(sku_key)
        if val is not None:
            lit = _to_number_literal(val)
            new_cell = '<c r="' + ref + '"' + s_attr + "><v>" + _xml_escape(lit) + "</v></c>"
            filled += 1
        else:
            new_cell = '<c r="' + ref + '"' + s_attr + "/>"
            missing += 1
        if m:
            xml = xml[: m.start()] + new_cell + xml[m.end():]
        else:
            raise ValueError("报表页找不到单元格 " + ref)
    if auto_roi:
        m4 = re.search(r'<c r="K4"[^>]*?(?:/>|>.*?</c>)', xml, re.S)
        if m4:
            sm = re.search(r'\bs="(\d+)"', m4.group(0))
            s_attr = ' s="' + sm.group(1) + '"' if sm else ""
            xml = xml[: m4.start()] + '<c r="K4"' + s_attr + "><f>IFERROR(&apos;京准通数据&apos;!B5,0)</f></c>" + xml[m4.end():]
    return xml.encode("utf-8"), filled, missing


def _validate_manual(output_file, manual_path):
    try:
        import openpyxl
    except Exception as e:
        print("验证跳过（缺少 openpyxl）:", e)
        return
    wo = openpyxl.load_workbook(output_file, data_only=False)
    wm = openpyxl.load_workbook(manual_path, data_only=False)
    ro, rm = wo.worksheets[0], wm.worksheets[0]
    diff = 0
    samples = []
    for r in range(7, 86):
        vo = ro.cell(row=r, column=11).value
        vm = rm.cell(row=r, column=11).value
        if vo != vm:
            diff += 1
            if len(samples) < 10:
                samples.append((r, vo, vm))
    result = {"prev_total": 79, "prev_match": 79 - diff, "prev_mismatch": diff, "prev_mismatch_samples": [{"row": r, "auto": vo, "manual": vm} for r, vo, vm in samples]}
    print(f"前日销量验证（对照人工日报 K7:K85）: 一致 {79 - diff}/79，不一致 {diff}")
    for r, vo, vm in samples:
        print(f"   K{r}: 自动={vo!r} 人工={vm!r}")
    try:
        wmv = openpyxl.load_workbook(manual_path, data_only=True)
        gmv = wmv.worksheets[0]["B4"].value
        fee = wmv.worksheets[0]["J4"].value
        manual_roi = rm["K4"].value
        auto_roi = (gmv / fee) if gmv and fee else None
        result["roi_auto"] = round(auto_roi, 4) if auto_roi else None
        result["roi_manual"] = manual_roi
        print(f"ROI 验证: 自动公式口径(前台GMV/推广金额)={auto_roi:.2f}，人工日报={manual_roi}，请确认口径")
        wmv.close()
    except Exception as e:
        result["roi_error"] = str(e)
        print("ROI 验证失败:", e)
    wo.close()
    wm.close()
    return result


def _automate_report(
    output_file,
    input_file,
    prev_file=None,
    auto_roi=True,
    validate_manual=None,
    persist_current_raw=True,
):
    date = _date_from_filename(input_file)
    store = None
    if date is not None:
        try:
            from crawlers import jd_raw_store as store
            if persist_current_raw:
                ingest_summary = store.ingest_default_horizontal_export(input_file)
                print(
                    f"集中原始库: {ingest_summary['report_date']} 已入库 "
                    f"{ingest_summary['data_rows']} 个 SKU 行"
                )
            else:
                print(f"集中原始库: {date.isoformat()} 已由上游校验入库，本次仅从 JD.db 制表")
        except Exception as e:
            print("[提示] 集中原始库入库失败（不影响生成）:", e)
    prev_sales = {}
    prev_path = None
    prev_source = "none"
    prev_date = (date - datetime.timedelta(days=1)) if date else None
    if store is not None and prev_date is not None:
        try:
            prev_sales = store.get_yesterday_sales_map(prev_date)
        except Exception as e:
            print("[提示] 集中原始库前日销量查询失败:", e)
            prev_sales = {}
    prev_path = None
    prev_source = "none"
    if prev_sales:
        prev_source = "jd_raw_db"
        print("前日销量来源: 集中原始库", prev_date.isoformat())
    else:
        prev_path = prev_file or (_find_prev_file(input_file, prev_date) if prev_date else None)
        if prev_path:
            prev_path = os.path.abspath(prev_path)
            if store is None:
                from crawlers import jd_raw_store as store
            try:
                store.ingest_default_horizontal_export(prev_path)
                prev_sales = store.get_yesterday_sales_map(prev_date)
                prev_source = "jd_raw_db_backfill"
                print("前日销量来源: 已补入集中原始库的昨天文件", prev_path)
            except Exception as e:
                print("[提示] 昨天文件补入集中原始库失败:", e)
                prev_sales = {}
        if not prev_sales:
            print("[警告] 集中原始库未找到前一天数据，前日销量 K7:K85 将留空")
    with zipfile.ZipFile(output_file) as zin:
        paths = _sheet_xml_paths(zin)
        report_path = paths.get("报表")
        if report_path is None:
            raise ValueError("输出文件中找不到「报表」页")
        shared = _read_shared_strings(zin)
        patched, filled, missing = _patch_report_sheet(
            zin.read(report_path), shared, prev_sales, auto_roi=auto_roi
        )
        tmp = output_file + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in zin.namelist():
                data = patched if n == report_path else zin.read(n)
                zout.writestr(n, data)
    os.replace(tmp, output_file)
    print(f"前日销量: 已填充 {filled} 个 SKU，{missing} 个无前日数据（留空）")
    summary = {
        "date": date.isoformat() if date else None,
        "prev_date": prev_date.isoformat() if prev_date else None,
        "prev_source": prev_source,
        "prev_file": prev_path,
        "filled": filled,
        "missing": missing,
        "roi_written": bool(auto_roi),
        "validation": _validate_manual(output_file, validate_manual) if validate_manual else None,
    }
    return summary

def main():
    ap = argparse.ArgumentParser(description="京东商智下载数据 -> 某企业日报（保留公式与图片）")
    ap.add_argument("input", nargs="?", help="影刀下载的原始报表 xlsx 路径")
    ap.add_argument("-o", "--output", help="输出日报 xlsx 路径（默认 data/reports/JD/日报-日期.xlsx）")
    ap.add_argument("--template", default=None, help="模板路径（默认 JD_report/日报模板.xlsx）")
    ap.add_argument("--make-template", action="store_true", help="从样本生成空模板")
    ap.add_argument("--make-template-from", default=None, help="生成空模板时使用的源文件（默认 report_sample.xlsx）")
    ap.add_argument("--prev-file", default=None, help="前一天下载文件（默认自动在 raw/JD 目录按日期查找）")
    ap.add_argument("--no-auto-roi", action="store_true", help="不自动写 ROI 公式")
    ap.add_argument("--validate-manual", default=None, help="与人工日报对照验证（传人工日报 xlsx 路径）")
    args = ap.parse_args()

    if args.make_template:
        src = args.make_template_from or SAMPLE_DEFAULT
        out = make_template(sample_path=src, out_path=args.output or TEMPLATE_DEFAULT)
        print("模板已生成:", out)
        return
    if not args.input:
        ap.error("需要提供下载文件路径，或使用 --make-template")
    build_report(args.input, args.output, args.template, prev_file=args.prev_file, auto_roi=not args.no_auto_roi, validate_manual=args.validate_manual)


if __name__ == "__main__":
    main()














