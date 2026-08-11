#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a filtered JD report worksheet and optionally send the image by DingTalk."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parents[1]
REPORT_DIR = BASE_DIR / "data" / "reports" / "JD"
SCREENSHOT_DIR = REPORT_DIR / "screenshots"
DEFAULT_GROUP = "某企业数据群"
POWERSHELL = os.environ.get(
    "POWERSHELL_EXE", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
)
SCREENSHOT_TIMEOUT_SECONDS = 45


def report_date_for_today(today: date | datetime | None = None) -> date:
    """Return the report business date: the calendar day before *today*."""
    current = today.date() if isinstance(today, datetime) else today
    return (current or date.today()) - timedelta(days=1)


def find_yesterday_report(
    today: date | datetime | None = None, report_dir: Path = REPORT_DIR
) -> Path:
    """Locate the official daily workbook, rejecting similarly named test files."""
    report_day = report_date_for_today(today)
    path = Path(report_dir) / f"日报-{report_day:%Y%m%d}.xlsx"
    if not path.is_file():
        raise FileNotFoundError(
            f"未找到昨日正式日报：{path}。不会使用含“测试”字样的文件替代。"
        )
    return path.resolve()


def screenshot_report_sheet(
    workbook_path: str | Path,
    output_path: str | Path | None = None,
    sheet_name: str | None = None,
) -> Path:
    """Recalculate a report, then export its filtered first worksheet as PNG.

    Excel COM recalculates and saves the official workbook first. A disposable
    copy is then filtered for rendering: rows through the first non-empty L cell
    remain as the header, while later rows remain visible only when L is ``上柜``.
    The export range is strictly A:L, so no desktop chrome or right-side blank
    area can enter the image.
    """
    workbook = Path(workbook_path).resolve()
    if not workbook.is_file():
        raise FileNotFoundError(f"日报文件不存在：{workbook}")
    output = Path(output_path) if output_path else SCREENSHOT_DIR / f"{workbook.stem}-报表.png"
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).with_name("workbook_filtered_sheet_screenshot.ps1")
    command = [
        POWERSHELL,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-WorkbookPath",
        str(workbook),
        "-OutputPath",
        str(output),
        "-SheetName",
        sheet_name or "报表",
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=SCREENSHOT_TIMEOUT_SECONDS + 15,
    )
    payload: dict[str, Any] | None = None
    if result.stdout.strip():
        try:
            payload = json.loads(result.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            payload = {"stdout": result.stdout.strip()}
    if result.returncode != 0:
        detail = (payload or {}).get("error") or result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"工作簿桌面截图失败：{detail}")
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError("工作簿桌面截图未生成有效 PNG")
    return output


def send_image_to_dingtalk(
    image_path: str | Path,
    group: str = DEFAULT_GROUP,
    dry_run: bool = False,
    timeout: int = 45,
) -> dict[str, Any]:
    """Send a PNG to a DingTalk group by controlling its existing desktop client."""
    image = Path(image_path).resolve()
    if not image.is_file():
        raise FileNotFoundError(f"截图文件不存在：{image}")
    script = Path(__file__).with_name("dingtalk_desktop_send.ps1")
    command = [
        POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
        "-ImagePath", str(image), "-Group", group,
    ]
    if dry_run:
        command.append("-DryRun")
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    payload = None
    if result.stdout.strip():
        try:
            payload = json.loads(result.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            payload = {"stdout": result.stdout.strip()}
    if result.returncode != 0:
        detail = (payload or {}).get("error") or result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"钉钉桌面端发送失败：{detail}")
    return payload or {"ok": True, "group": group, "image": str(image)}


def deliver_yesterday_report(
    today: date | datetime | None = None,
    group: str = DEFAULT_GROUP,
    send: bool = True,
) -> dict[str, Any]:
    """Open yesterday's report, capture the first visible worksheet, and optionally send it."""
    report = find_yesterday_report(today=today)
    screenshot = screenshot_report_sheet(report)
    outcome: dict[str, Any] = {"ok": True, "report": str(report), "screenshot": str(screenshot)}
    if send:
        outcome["delivery"] = send_image_to_dingtalk(screenshot, group=group)
    return outcome


def main() -> int:
    parser = argparse.ArgumentParser(description="打开京东日报、重算并截图，然后可选发送到钉钉桌面端")
    parser.add_argument("--group", default=DEFAULT_GROUP)
    parser.add_argument("--no-send", action="store_true", help="只生成截图，不发送")
    parser.add_argument("--dry-run", action="store_true", help="只检查钉钉桌面端，不发送")
    args = parser.parse_args()
    try:
        report = find_yesterday_report()
        screenshot = screenshot_report_sheet(report)
        result: dict[str, Any] = {"ok": True, "report": str(report), "screenshot": str(screenshot)}
        if not args.no_send:
            result["delivery"] = send_image_to_dingtalk(screenshot, args.group, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
