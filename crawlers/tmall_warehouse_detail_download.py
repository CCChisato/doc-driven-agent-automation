#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download the Tmall Supermarket product warehouse-detail export.

The page is a slow single-page application.  Every transition therefore waits
for its next visible control rather than relying on fixed, optimistic sleeps.
The export itself is asynchronous and is polled through the notification
center until its download button becomes available.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

try:  # Flask imports this as a package; direct CLI execution starts in crawlers/.
    from crawlers.jd_supply_chain_download import resolve_chrome_executable
except ModuleNotFoundError:
    from jd_supply_chain_download import resolve_chrome_executable


BASE_DIR = Path(__file__).resolve().parents[1]
AUTOMATION_CHROME_USER_DATA_DIR = BASE_DIR / "data" / "chrome_profiles" / "jd_automation"
CHROME_USER_DATA_DIR = Path(
    os.environ.get("TMALL_CHROME_USER_DATA_DIR") or AUTOMATION_CHROME_USER_DATA_DIR
)
CHROME_PROFILE = os.environ.get("TMALL_CHROME_PROFILE", "Default")
DOWNLOAD_DIR = BASE_DIR / "data" / "raw" / "TM"
DEBUG_DIR = BASE_DIR / "data" / "logs"

HOME_URL = "https://web.txcs.tmall.com/"
# The txcs shell reads the target application from frameUrl and its menu state
# from the hash. Navigating to /pages/... alone returns a shell without content.
PRODUCT_ANALYSIS_URL = (
    "https://web.txcs.tmall.com/?frameUrl="
    "https%3A%2F%2Fweb.txcs.tmall.com%2Fpages%2Fchaoshi%2Fai_tj_item_v2"
    "#745317.745437.745532#745317.745437.745532"
)
SLOW_ELEMENT_TIMEOUT_MS = 90_000
EXPORT_WAIT_SECONDS = 600
LOGIN_WAIT_SECONDS = 300


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def _wait_visible(locator, label: str, timeout_ms: int = SLOW_ELEMENT_TIMEOUT_MS):
    """Wait for a slow SPA control and attach its name to timeout errors."""
    try:
        locator.wait_for(state="visible", timeout=timeout_ms)
    except PlaywrightTimeoutError as exc:
        raise TimeoutError(f"等待“{label}”超时（{timeout_ms // 1000}s）") from exc
    return locator


def _fresh_download_from_notification(page, known_task_ids: set[str], timeout_seconds: int) -> Path:
    """Poll the first export notification until its Download button succeeds."""
    deadline = time.monotonic() + timeout_seconds
    notification_items = page.locator(
        "ul.river-notification-center_list_uicontainer li.file-item-container"
    )
    last_error = ""
    while time.monotonic() < deadline:
        count = notification_items.count()
        if count:
            candidate = None
            for index in range(count):
                item = notification_items.nth(index)
                task_id = item.get_attribute("id") or ""
                if task_id and task_id not in known_task_ids:
                    candidate = item
                    break
            # The site normally puts the latest export first. If it reuses an
            # ID, the first item still follows the business operation recorded
            # in document/tianmao.md.
            candidate = candidate or notification_items.first
            button = candidate.locator("a.next-btn", has_text="下载").first
            try:
                if button.is_visible() and button.isEnabled():
                    log("导出任务已生成，开始下载...")
                    with page.expect_download(timeout=30_000) as event:
                        button.click(timeout=20_000)
                    download = event.value
                    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
                    filename = download.suggested_filename or f"天猫品仓明细-{time.strftime('%Y%m%d-%H%M%S')}.xlsx"
                    target = DOWNLOAD_DIR / filename
                    download.save_as(str(target))
                    return target.resolve()
            except Exception as exc:  # The button can appear before the file is ready.
                last_error = str(exc)
        time.sleep(5)
    suffix = f"，最近一次错误：{last_error}" if last_error else ""
    raise TimeoutError(f"等待天猫品仓明细导出超时（{timeout_seconds}s）{suffix}")


def _wait_for_login(page, login_timeout_seconds: int) -> None:
    """Give the operator one visible-browser login window when the session expires."""
    if "/login" not in page.url:
        return
    log(f"检测到天猫登录页，请在打开的 Chrome 窗口完成登录（最多等待 {login_timeout_seconds}s）...")
    deadline = time.monotonic() + login_timeout_seconds
    while time.monotonic() < deadline:
        if "/login" not in page.url:
            log("检测到登录完成。")
            return
        time.sleep(3)
    raise TimeoutError(f"等待天猫人工登录超时（{login_timeout_seconds}s）")


def download_tmall_warehouse_detail(
    *,
    chrome_user_data_dir: Path | str = CHROME_USER_DATA_DIR,
    chrome_profile: str = CHROME_PROFILE,
    export_wait_seconds: int = EXPORT_WAIT_SECONDS,
    login_timeout_seconds: int = LOGIN_WAIT_SECONDS,
) -> Path:
    """Download the latest 品仓明细 report and return its local file path."""
    profile_dir = Path(chrome_user_data_dir)
    if not profile_dir.is_dir():
        raise FileNotFoundError(f"Chrome 登录态目录不存在：{profile_dir}")

    with sync_playwright() as playwright:
        log("启动带登录态的 Chrome...")
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            executable_path=str(resolve_chrome_executable()),
            headless=False,
            accept_downloads=True,
            locale="zh-CN",
            timeout=30_000,
            args=[f"--profile-directory={chrome_profile}", "--disable-blink-features=AutomationControlled"],
        )
        page = None
        try:
            page = context.pages[0] if context.pages else context.new_page()
            # The shell navigation is significantly slower than the analysis
            # application itself. The recorded 商品分析 href is a stable route,
            # so use it directly rather than waiting for the home navigation.
            log("打开商品分析直达页...")
            page.goto(PRODUCT_ANALYSIS_URL, wait_until="domcontentloaded", timeout=120_000)
            _wait_for_login(page, login_timeout_seconds)
            # 登录回跳通常回到首页，重新进入记录的业务路由。
            if "ai_tj_item_v2" not in page.url:
                page.goto(PRODUCT_ANALYSIS_URL, wait_until="domcontentloaded", timeout=120_000)
            _wait_visible(page.get_by_text("明细查询", exact=True).first, "明细查询").click(timeout=30_000)
            _wait_visible(
                page.locator('span.tab-item-title[data-id="TabItem_ikJq1Q4VJq"]').first,
                "品仓明细",
            ).click(timeout=30_000)

            download_control = _wait_visible(
                page.locator('div.toolbar-func-download[data-tip="下载"]').first,
                "下载工具栏",
            )
            notification_items = page.locator(
                "ul.river-notification-center_list_uicontainer li.file-item-container"
            )
            known_task_ids = {
                notification_items.nth(index).get_attribute("id") or ""
                for index in range(notification_items.count())
            }
            log("提交品仓明细导出任务...")
            download_control.click(timeout=30_000)
            return _fresh_download_from_notification(page, known_task_ids, export_wait_seconds)
        except Exception:
            if page is not None:
                DEBUG_DIR.mkdir(parents=True, exist_ok=True)
                diagnostic = DEBUG_DIR / f"tmall_download_failure-{time.strftime('%Y%m%d-%H%M%S')}.png"
                try:
                    page.screenshot(path=str(diagnostic), full_page=True)
                    log(f"失败页面截图：{diagnostic}")
                    log(f"失败页面 URL：{page.url}；标题：{page.title()}")
                except Exception as diagnostic_error:
                    log(f"保存失败页面诊断失败：{diagnostic_error}")
            raise
        finally:
            context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="下载天猫超市商品分析-品仓明细")
    parser.add_argument("--export-wait", type=int, default=EXPORT_WAIT_SECONDS)
    parser.add_argument("--login-timeout", type=int, default=LOGIN_WAIT_SECONDS)
    args = parser.parse_args()
    try:
        target = download_tmall_warehouse_detail(
            export_wait_seconds=args.export_wait,
            login_timeout_seconds=args.login_timeout,
        )
        log(f"下载完成：{target}")
        return 0
    except Exception as exc:
        log(f"下载失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
