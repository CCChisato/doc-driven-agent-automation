#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the editable ShadowBot workflow for Tmall warehouse details.

The generated files are intentionally plain ShadowBot source files. They are
copied into a dedicated application's ``xbot_robot/.dev`` directory only
after JSON/XML validation, so the workflow remains editable in Studio.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path


OUT_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = r"D:\TeableDB\data\raw\TM"
PRODUCT_ANALYSIS_URL = (
    "https://web.txcs.tmall.com/?frameUrl="
    "https%3A%2F%2Fweb.txcs.tmall.com%2Fpages%2Fchaoshi%2Fai_tj_item_v2"
    "#745317.745437.745532#745317.745437.745532"
)


def new_id() -> str:
    return str(uuid.uuid4())


def literal(value: str, display: str | None = None) -> dict:
    result = {"value": f"10:{value}"}
    if display is not None:
        result["display"] = display
    return result


def expression(value: str) -> dict:
    return {"value": f"13:{value}"}


def variable(name: str, display: str | None = None) -> dict:
    result = {"value": f"11:{name}"}
    if display is not None:
        result["display"] = display
    return result


def output(name: str, label: str = "", value_type: str | None = None) -> dict:
    result = {"name": name, "variableLabel": label, "isEnable": True}
    if value_type:
        result["type"] = value_type
    return result


def block(name: str, inputs: dict | None = None, outputs: dict | None = None, *, comment: str | None = None, fold: bool = False) -> dict:
    result = {
        "id": new_id(),
        "name": name,
        "isEnabled": True,
        "inputs": inputs or {},
        "outputs": outputs or {},
    }
    if comment:
        result["comment"] = comment
    if fold:
        result["foldState"] = "UnFold"
    return result


def wait_for(browser_name: str, selector_name: str, seconds: int, note: str) -> dict:
    return block(
        "web.element.wait",
        inputs={
            "browser": variable(browser_name, browser_name),
            "element": literal(selector_name, selector_name),
            "state": literal("appear", "等待元素出现"),
            "iswait": expression("True"),
            "timeout": literal(str(seconds)),
        },
        outputs={"wait_result": output(f"等待{selector_name}结果", note)},
        comment=note,
    )


def detect(browser_name: str, selector_name: str, seconds: int, result_name: str, note: str) -> dict:
    """Check for an optional element without failing the workflow when absent."""
    return block(
        "web.element.wait",
        inputs={
            "browser": variable(browser_name, browser_name),
            "element": literal(selector_name, selector_name),
            "state": literal("appear", "等待元素出现"),
            "iswait": expression("False"),
            "timeout": literal(str(seconds)),
        },
        outputs={"wait_result": output(result_name, note)},
        comment=note,
    )


def if_true(result_name: str, note: str) -> dict:
    return block(
        "workflow.if",
        inputs={
            "operand1": variable(result_name, result_name),
            "operator": literal("is true", "等于True"),
            "operand2": literal(""),
            "operator_options": literal("{}"),
        },
        comment=note,
        fold=True,
    )


def click(browser_name: str, selector_name: str, note: str) -> dict:
    return block(
        "web.element.click",
        inputs={
            "browser": variable(browser_name, browser_name),
            "element": literal(selector_name, selector_name),
            "simulate": expression("True"),
            "move_mouse": expression("False"),
            "clicks": literal("click", "单击"),
            "button": literal("left", "鼠标左键"),
            "keys": literal("null", "无"),
            "delay_after": literal("1"),
            "anchor_type": literal("center", "中心点"),
            "sudoku_part": literal("MiddleCenter"),
            "offset_x": literal("0"),
            "offset_y": literal("0"),
            "timeout": literal("30"),
        },
        comment=note,
    )


def input_text(browser_name: str, selector_name: str, value: str, note: str) -> dict:
    return block(
        "web.element.input",
        inputs={
            "browser": variable(browser_name, browser_name),
            "element": literal(selector_name, selector_name),
            "text": literal(value),
            "simulate": expression("True"),
            "move_mouse": expression("False"),
            "click_before_input": expression("True"),
            "clear_before_input": expression("True"),
            "input_type": literal("automatic", "自动化接口输入"),
            "clipboard_input": expression("False"),
            "force_ime_ENG": expression("False"),
            "send_key_delay": literal("50"),
            "timeout": literal("30"),
        },
        comment=note,
    )


def sleep(seconds: int, note: str) -> dict:
    return block(
        "programing.sleep",
        inputs={
            "random_number": expression("False"),
            "seconds": literal(str(seconds)),
            "start_number": literal("1"),
            "stop_number": literal("5"),
        },
        comment=note,
    )


def build_flow() -> dict:
    browser_name = "天猫页面"
    blocks = [
        block(
            "web.create",
            inputs={
                "web_type": literal("chrome", "Google Chrome"),
                "value": literal(PRODUCT_ANALYSIS_URL),
                "silent_running": expression("False"),
                "wait_load_completed": expression("True"),
                "load_timeout": literal("120"),
                "stop_load_if_load_timeout": literal("handleExcept", "执行\"错误处理\""),
                "chrome_file_name": {"value": None},
                "edge_file_name": {"value": None},
                "ie_file_name": {"value": None},
                "bro360_file_name": {"value": None},
                "firefox_file_name": {"value": None},
                "arguments": {"value": None},
            },
            outputs={"browser": output(browser_name, "已接管的天猫页面")},
            comment="通过影刀 Chrome 扩展打开/接管天猫页面，不复制浏览器档案。",
        ),
        sleep(10, "页面打开后先等待十秒，避免把首屏加载误判为未登录。"),
        block(
            "workflow.forin_expr",
            inputs={"list": expression("range(1, 31)")},
            outputs={"loop_item1": output("页面加载轮次", "页面加载轮次")},
            comment="每十秒检查一次：登录页或明细查询出现即停止轮询。",
            fold=True,
        ),
        detect(browser_name, "登录账号", 1, "是否需要登录", "检测登录账号输入框。"),
        if_true("是否需要登录", "仅在登录账号输入框出现时填写示例账号和密码。"),
        input_text(browser_name, "登录账号", "account_example", "填写天猫登录账号。"),
        input_text(browser_name, "登录密码", "password_example", "填写天猫登录密码。"),
        click(browser_name, "登录", "提交账号密码登录。"),
        wait_for(browser_name, "进入商家", 180, "等待登录成功后的“进入商家”按钮。"),
        click(browser_name, "进入商家", "进入商家后台。"),
        detect(browser_name, "关闭登录弹窗", 10, "存在关闭弹窗", "登录后有关闭图标时关闭弹窗；不存在则继续。"),
        if_true("存在关闭弹窗", "仅在关闭图标出现时执行关闭。"),
        click(browser_name, "关闭登录弹窗", "关闭登录后的提示弹窗。"),
        block("workflow.endif"),
        block("workflow.break", comment="登录流程已完成，退出页面加载轮询。"),
        block("workflow.endif"),
        detect(browser_name, "明细查询", 1, "已进入明细查询", "未出现登录框时检查是否已直接进入业务页面。"),
        if_true("已进入明细查询", "已登录且业务页面加载完成时直接退出轮询。"),
        block("workflow.break", comment="已找到明细查询，退出页面加载轮询。"),
        block("workflow.endif"),
        sleep(10, "登录页和明细查询都未出现，等待十秒后重新判断。"),
        block("workflow.endloop"),
        wait_for(browser_name, "明细查询", 90, "等待天猫页面加载“明细查询”。"),
        click(browser_name, "明细查询", "进入商品分析的明细查询页。"),
        wait_for(browser_name, "品仓明细", 90, "等待“品仓明细”标签。"),
        click(browser_name, "品仓明细", "切换到品仓明细。"),
        wait_for(browser_name, "下载工具栏", 90, "等待可用的下载工具栏。"),
        click(browser_name, "下载工具栏", "只提交一次导出任务，避免生成重复报表。"),
        wait_for(browser_name, "最新品仓明细下载", 600, "等待通知中心最新导出任务的下载按钮，最长十分钟。"),
        block(
            "web.element.download",
            inputs={
                "browser": variable(browser_name, browser_name),
                "scene": literal("Button", "点击下载按钮"),
                "download_button": literal("最新品仓明细下载", "最新品仓明细下载"),
                "download_url": {"value": None},
                "file_folder": literal(DOWNLOAD_DIR),
                "use_custom_filename": expression("False"),
                "file_name": {"value": None},
                "save_behavior": literal("auto_rename", "自动重命名"),
                "wait_complete": expression("True"),
                "wait_complete_timeout": literal("240"),
                "simulate": expression("False"),
                "clipboard_input": expression("False"),
                "input_type": literal("automatic", "自动化接口输入"),
                "wait_dialog_appear_timeout": literal("30"),
                "force_ime_ENG": expression("False"),
                "send_key_delay": literal("50"),
                "focus_timeout": literal("1000"),
            },
            outputs={"download_file_name": output("下载文件路径", "下载文件路径", "str")},
            comment="将通知中心最新任务的文件保存至 D:\\TeableDB\\data\\raw\\TM。",
        ),
        block(
            "programing.log",
            inputs={
                "type": literal("info", "信息"),
                "text": literal("天猫品仓明细下载完成：%下载文件路径%"),
            },
        ),
    ]
    return {
        "name": "main",
        "memo": "天猫超市品仓明细下载：人工在场的影刀 Chrome 扩展流程。",
        "kind": "visual",
        "blocks": blocks,
        "parameters": [],
    }


SELECTOR_NS = (
    'xmlns:x="rpa://selector/core" '
    'xmlns:regex="rpa://selector/operator/regex" '
    'xmlns:wildcard="rpa://selector/operator/wildcard" '
    'xmlns:contains="rpa://selector/operator/contains" '
    'xmlns:notContains="rpa://selector/operator/notContains" '
    'xmlns:startsWith="rpa://selector/operator/startsWith" '
    'xmlns:notStartsWith="rpa://selector/operator/notStartsWith" '
    'xmlns:endsWith="rpa://selector/operator/endsWith" '
    'xmlns:notEndsWith="rpa://selector/operator/notEndsWith" '
    'xmlns:notEquals="rpa://selector/operator/notEquals" '
    'xmlns:greaterThan="rpa://selector/operator/greaterThan" '
    'xmlns:greaterThanOrEqual="rpa://selector/operator/greaterThanOrEqual" '
    'xmlns:lessThan="rpa://selector/operator/lessThan" '
    'xmlns:lessThanOrEqual="rpa://selector/operator/lessThanOrEqual"'
)


def web_node(tag: str, attrs: str, optional: str) -> str:
    return f'      <web x:name="{tag}" {attrs}>\n        <optional {optional} />\n      </web>\n'


def selector(name: str, nodes: list[str]) -> str:
    return (
        f'    <selector id="{new_id()}" name="{name}" type="simple" framework="chrome" '
        'selectorOringin="Inspect" processName="chrome" productName="Google Chrome" '
        'winTitle="天猫超市" version="2">\n'
        + "".join(nodes)
        + '      <semantic status="disabled" rectangle="[0,0,0,0]" desc="" />\n'
        + "    </selector>\n"
    )


def build_selectors() -> str:
    selectors = [
        selector("登录账号", [
            web_node("input", 'id="fm-login-id" name="fm-login-id"', 'id="fm-login-id" name="fm-login-id" index-of-type="0" index="0"'),
        ]),
        selector("登录密码", [
            web_node("input", 'id="fm-login-password" name="fm-login-password"', 'id="fm-login-password" name="fm-login-password" index-of-type="0" index="0"'),
        ]),
        selector("登录", [
            web_node("button", 'contains:class="fm-submit" innerText="登录"', 'contains:class="fm-submit" innerText="登录" index-of-type="0" index="0"'),
        ]),
        selector("进入商家", [
            web_node("button", 'contains:class="login-button" innerText="进入商家"', 'contains:class="login-button" innerText="进入商家" index-of-type="0" index="0"'),
        ]),
        selector("关闭登录弹窗", [
            web_node("i", 'contains:class="next-dialog-close-icon"', 'contains:class="next-dialog-close-icon" index-of-type="0" index="0"'),
        ]),
        selector("明细查询", [
            web_node("div", 'contains:class="next-tabs-tab-inner" innerText="明细查询"', 'contains:class="next-tabs-tab-inner" innerText="明细查询" index-of-type="0" index="0"'),
        ]),
        selector("品仓明细", [
            web_node("span", 'contains:class="tab-item-title" data-id="TabItem_ikJq1Q4VJq" innerText="品仓明细"', 'contains:class="tab-item-title" data-id="TabItem_ikJq1Q4VJq" innerText="品仓明细" index-of-type="0" index="0"'),
        ]),
        selector("下载工具栏", [
            web_node("div", 'contains:class="toolbar-func-download" data-tip="下载"', 'contains:class="toolbar-func-download" data-tip="下载" index-of-type="0" index="0"'),
        ]),
        selector("最新品仓明细下载", [
            web_node("ul", 'contains:class="river-notification-center_list_uicontainer"', 'contains:class="river-notification-center_list_uicontainer" index-of-type="0" index="0"'),
            web_node("li", 'contains:class="file-item-container"', 'contains:class="file-item-container" index-of-type="0" index="0"'),
            web_node("a", 'contains:class="next-btn" innerText="下载"', 'contains:class="next-btn" innerText="下载" index-of-type="0" index="0"'),
        ]),
    ]
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<repository {SELECTOR_NS}>\n'
        f'  <group id="{new_id()}" name="天猫超市品仓明细" type="Web" processName="chrome" icon="" '
        'criteria="https://web.txcs.tmall.com" selectorOringin="Inspect">\n'
        + "".join(selectors)
        + "  </group>\n</repository>\n"
    )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "main.flow.json").write_text(
        json.dumps(build_flow(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "selectorsV2.xml").write_text(build_selectors(), encoding="utf-8")
    print(f"generated: {OUT_DIR / 'main.flow.json'}")
    print(f"generated: {OUT_DIR / 'selectorsV2.xml'}")


if __name__ == "__main__":
    main()
