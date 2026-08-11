#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
京东商智供应链报表自动下载（由影刀应用等价还原）

流程：
  1. 使用当前 Windows 用户的 Chrome 登录态
  2. 打开供应链报表页 -> 点击「下载数据」-> 点击「默认横版」提交任务
  3. 打开「我的报表」页，每 10 秒刷新一次，直到列表里没有「生成中」
  4. 点击第一行（最新任务）的「下载」，文件保存到 D:\\TeableDB\\data\\raw\\JD

用法：
  python D:\\TeableDB\\crawlers\\jd_supply_chain_download.py

依赖：
  pip install playwright
  （脚本使用系统已安装的 Chrome，无需额外下载浏览器）
"""

import argparse
import os
import random
import sys
import time
from pathlib import Path

# ---------------------------- 配置区 ----------------------------

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
AUTOMATION_CHROME_USER_DATA_DIR = WORKSPACE_DIR / "data" / "chrome_profiles" / "jd_automation"
CHROME_USER_DATA_DIR = Path(
    os.environ.get("JD_CHROME_USER_DATA_DIR")
    or AUTOMATION_CHROME_USER_DATA_DIR
)
CHROME_PROFILE = os.environ.get("JD_CHROME_PROFILE", "Default")
DOWNLOAD_DIR = WORKSPACE_DIR / "data" / "raw" / "JD"

SUPPLY_CHAIN_URL = "https://ppzh.jd.com/scbrandweb/brand/view/supplyReport/supplyChainPro.html"
MY_REPORT_URL = "https://ppzh.jd.com/brand/reportCenter/myReport.html"

MAX_POLL_ROUNDS = 120   # 每轮约 10 秒，最多约 20 分钟
POLL_INTERVAL = 10      # 秒


# ---------------------------- 工具函数 ----------------------------

def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def human_delay(a: float = 1.0, b: float = 3.0) -> None:
    """模拟人工操作的随机停顿，降低被风控的概率。"""
    time.sleep(random.uniform(a, b))


def resolve_chrome_executable(configured_path: Path | None = None) -> Path:
    candidates = [configured_path] if configured_path else []
    configured_env = os.environ.get("JD_CHROME_EXECUTABLE")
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


def launch_chrome_context(playwright, chrome_user_data_dir, chrome_profile, chrome_executable):
    try:
        return playwright.chromium.launch_persistent_context(
            user_data_dir=str(chrome_user_data_dir),
            executable_path=str(resolve_chrome_executable(chrome_executable)),
            headless=False,
            accept_downloads=True,
            locale="zh-CN",
            timeout=15_000,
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


def ensure_login(page, login_timeout: int) -> None:
    """检测登录态；未登录时在可见浏览器中等待扫码完成。"""
    try:
        page.wait_for_selector("button.download-dropdown", timeout=15_000)
        return
    except Exception:
        pass
    log("检测到未登录状态。")
    log(f"请在 Chrome 窗口中完成登录，最多等待 {login_timeout} 秒。")
    try:
        page.wait_for_selector("button.download-dropdown", timeout=login_timeout * 1_000)
    except Exception as exc:
        log("登录检测超时，请确认页面已登录后重新运行。")
        raise SystemExit(1) from exc


def submit_report_task(page, login_timeout: int) -> None:
    """在供应链报表页点击「下载数据」->「默认横版」。"""
    log("打开供应链报表页...")
    page.goto(SUPPLY_CHAIN_URL, wait_until="domcontentloaded", timeout=60_000)
    ensure_login(page, login_timeout)
    known_button = page.get_by_text("知道了", exact=True).first
    if known_button.is_visible():
        known_button.click(timeout=5_000)
    human_delay()

    log("点击「下载数据」...")
    page.locator("button.download-dropdown").first.click(timeout=20_000)
    page.wait_for_selector("div.default-download-btn", state="visible", timeout=10_000)
    human_delay(1, 2)

    log("点击「默认横版」...")
    page.locator("div.default-download-btn", has_text="默认横版").first.click(timeout=10_000)
    log("下载任务已提交。")


def wait_report_generated(page) -> bool:
    """打开我的报表页，轮询刷新直到列表里没有「生成中」。"""
    log("打开我的报表页...")
    page.goto(MY_REPORT_URL, wait_until="domcontentloaded", timeout=60_000)
    try:
        page.wait_for_selector("tbody.grace-grid-tbody", timeout=20_000)
    except Exception:
        log("报表列表未出现，继续尝试。")

    for round_no in range(1, MAX_POLL_ROUNDS + 1):
        log(f"第 {round_no} 轮：等待 {POLL_INTERVAL} 秒后刷新检查...")
        time.sleep(POLL_INTERVAL)
        page.reload(wait_until="domcontentloaded")
        try:
            page.wait_for_selector("tbody.grace-grid-tbody", timeout=15_000)
        except Exception:
            log("刷新后列表未出现，重试下一轮。")
            continue
        try:
            table_text = page.locator("tbody.grace-grid-tbody").inner_text(timeout=10_000)
        except Exception:
            log("读取列表文本失败，重试下一轮。")
            continue
        if "生成中" in table_text:
            continue
        if "已生成" in table_text:
            log("列表中存在「已生成」，报表已生成。")
            return True
    log("达到最大轮询次数，报表可能仍未生成。")
    return False


def download_first_report(page) -> Path:
    """点击第一行的「下载」，保存到下载目录。"""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    row = page.locator("tbody.grace-grid-tbody tr").first
    download_btn = row.locator("div.grid-operator-btn span").first

    log("点击第一行的「下载」...")
    try:
        with page.expect_download(timeout=30_000) as dl_info:
            download_btn.click(timeout=20_000)
        dl = dl_info.value
        filename = dl.suggested_filename or "report.xlsx"
        target = DOWNLOAD_DIR / filename
        dl.save_as(str(target))
        return target
    except Exception as exc:
        # 兜底：有些下载不走标准事件，直接轮询下载目录
        log(f"标准下载事件未捕获（{exc}），改为轮询下载目录...")
        before = {p.name for p in DOWNLOAD_DIR.glob("*.xlsx")}
        download_btn.click(timeout=20_000)
        for _ in range(60):
            time.sleep(1)
            now = {p.name for p in DOWNLOAD_DIR.glob("*.xlsx")}
            new_files = now - before
            if new_files:
                newest = max(
                    (DOWNLOAD_DIR / n for n in new_files),
                    key=lambda p: p.stat().st_mtime,
                )
                return newest
        raise RuntimeError("下载超时，未在下载目录发现新文件") from exc


# ---------------------------- 主流程 ----------------------------

def download_supply_chain_report(
    chrome_user_data_dir: Path = CHROME_USER_DATA_DIR,
    chrome_profile: str = CHROME_PROFILE,
    chrome_executable: Path | None = None,
    login_timeout: int = 300,
) -> Path:
    """下载最新供应链报表，供命令行与 Flask 执行层共用。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("缺少 playwright 库，请先执行：python -m pip install playwright") from exc

    if not chrome_user_data_dir.is_dir():
        raise FileNotFoundError(f"Chrome 用户数据目录不存在: {chrome_user_data_dir}")

    with sync_playwright() as playwright:
        log(f"启动 Chrome（自动化档案：{chrome_profile}）...")
        context = launch_chrome_context(
            playwright, chrome_user_data_dir, chrome_profile, chrome_executable
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            submit_report_task(page, login_timeout)
            time.sleep(3)  # 等待任务提交生效
            if not wait_report_generated(page):
                raise TimeoutError("供应链报表在限定时间内未生成")
            downloaded = download_first_report(page)
            try:
                from crawlers.jd_raw_store import ingest_default_horizontal_export
                summary = ingest_default_horizontal_export(downloaded)
                log(
                    f"默认横版已入集中库：{summary['report_date']}，"
                    f"{summary['data_rows']} 个数据行"
                )
            except Exception as exc:
                raise RuntimeError(f"默认横版下载完成，但集中库入库失败：{exc}") from exc
            return downloaded
        finally:
            context.close()

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="下载京东商智供应链默认横版报表")
    parser.add_argument("--chrome-user-data-dir", type=Path, default=CHROME_USER_DATA_DIR)
    parser.add_argument("--chrome-profile", default=CHROME_PROFILE)
    parser.add_argument("--chrome-executable", type=Path, help="Chrome 可执行文件路径，默认自动检测本机安装")
    parser.add_argument("--login-timeout", type=int, default=300, help="未登录时等待人工登录的秒数，默认 300")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    try:
        target = download_supply_chain_report(
            args.chrome_user_data_dir, args.chrome_profile,
            args.chrome_executable, args.login_timeout,
        )
        log(f"下载完成：{target}")
    except Exception as exc:
        log(f"下载失败：{exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
