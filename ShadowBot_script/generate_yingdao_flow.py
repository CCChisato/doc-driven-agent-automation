#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成影刀工作流：京东商智供应链报表自动下载（供参考）。
输出 main.flow.json 与 selectorsV2.xml，可放入影刀应用目录：
  <ShadowBot users>/<userId>/apps/<appId>/xbot_robot/.dev/main.flow.json
  <ShadowBot users>/<userId>/apps/<appId>/xbot_robot/selectorsV2.xml
"""

import json
import uuid
from pathlib import Path


OUT_DIR = Path(__file__).resolve().parent


def new_id():
    return str(uuid.uuid4())


def block(name, inputs=None, outputs=None, comment=None, fold=False):
    b = {"id": new_id(), "name": name, "isEnabled": True}
    if comment:
        b["comment"] = comment
    if fold:
        b["foldState"] = "UnFold"
    b["inputs"] = inputs or {}
    b["outputs"] = outputs or {}
    return b


def s(value, display=None):
    """字符串参数。"""
    d = {"value": f"10:{value}"}
    if display is not None:
        d["display"] = display
    return d


def var(name, display=None):
    """变量引用参数。"""
    d = {"value": f"11:{name}"}
    if display is not None:
        d["display"] = display
    return d


def expr(code):
    """表达式参数。"""
    return {"value": f"13:{code}"}


def output(name, label="", enable=True, otype=None):
    o = {"name": name, "variableLabel": label, "isEnable": enable}
    if otype:
        o["type"] = otype
    return o


def build_blocks():
    blocks = []

    # 1. 打开供应链报表页
    blocks.append(block(
        "web.create",
        inputs={
            "web_type": s("chrome", "Google Chrome"),
            "value": s("https://ppzh.jd.com/scbrandweb/brand/view/supplyReport/supplyChainPro.html"),
            "silent_running": expr("False"),
            "wait_load_completed": expr("True"),
            "load_timeout": s("30"),
            "stop_load_if_load_timeout": s("handleExcept", "执行\"错误处理\""),
            "chrome_file_name": {"value": None},
            "edge_file_name": {"value": None},
            "ie_file_name": {"value": None},
            "bro360_file_name": {"value": None},
            "firefox_file_name": {"value": None},
            "arguments": {"value": None},
        },
        outputs={"browser": output("商智页面", "供应链报表页")},
        comment="在%web_type%中新建标签页%value%，将网页对象保存到%browser%，网页加载超时后终止流程",
    ))

    # 2. 点击「下载数据」
    blocks.append(block(
        "web.element.click",
        inputs={
            "browser": var("商智页面", "商智页面"),
            "element": s("下载数据", "下载数据"),
            "simulate": expr("True"),
            "move_mouse": expr("False"),
            "clicks": s("click", "单击"),
            "button": s("left", "鼠标左键"),
            "keys": s("null", "无"),
            "delay_after": s("1"),
            "anchor_type": s("center", "中心点"),
            "sudoku_part": s("MiddleCenter"),
            "offset_x": s("0"),
            "offset_y": s("0"),
            "timeout": s("20"),
        },
    ))

    # 3. 等待「默认横版」选项出现
    blocks.append(block(
        "web.element.wait",
        inputs={
            "browser": var("商智页面", "商智页面"),
            "element": s("默认横版", "默认横版"),
            "state": s("appear", "等待元素出现"),
            "iswait": expr("True"),
            "timeout": s("10"),
        },
        outputs={"wait_result": output("等默认横版结果", "等待默认横版结果")},
    ))

    # 4. 点击「默认横版」
    blocks.append(block(
        "web.element.click",
        inputs={
            "browser": var("商智页面", "商智页面"),
            "element": s("默认横版", "默认横版"),
            "simulate": expr("True"),
            "move_mouse": expr("False"),
            "clicks": s("click", "单击"),
            "button": s("left", "鼠标左键"),
            "keys": s("null", "无"),
            "delay_after": s("1"),
            "anchor_type": s("center", "中心点"),
            "sudoku_part": s("MiddleCenter"),
            "offset_x": s("0"),
            "offset_y": s("0"),
            "timeout": s("20"),
        },
    ))

    # 5. 等待任务提交
    blocks.append(block(
        "programing.sleep",
        inputs={
            "random_number": expr("False"),
            "seconds": s("3"),
            "start_number": s("1"),
            "stop_number": s("5"),
        },
    ))

    # 6. 打开「我的报表」页
    blocks.append(block(
        "web.create",
        inputs={
            "web_type": s("chrome", "Google Chrome"),
            "value": s("https://ppzh.jd.com/brand/reportCenter/myReport.html"),
            "silent_running": expr("False"),
            "wait_load_completed": expr("True"),
            "load_timeout": s("30"),
            "stop_load_if_load_timeout": s("handleExcept", "执行\"错误处理\""),
            "chrome_file_name": {"value": None},
            "edge_file_name": {"value": None},
            "ie_file_name": {"value": None},
            "bro360_file_name": {"value": None},
            "firefox_file_name": {"value": None},
            "arguments": {"value": None},
        },
        outputs={"browser": output("报表页面", "我的报表页")},
        comment="在%web_type%中新建标签页%value%，将网页对象保存到%browser%，网页加载超时后终止流程",
    ))

    # 7. 等待报表列表出现
    blocks.append(block(
        "web.element.wait",
        inputs={
            "browser": var("报表页面", "报表页面"),
            "element": s("报表列表", "报表列表"),
            "state": s("appear", "等待元素出现"),
            "iswait": expr("True"),
            "timeout": s("15"),
        },
        outputs={"wait_result": output("等列表结果", "等待列表结果")},
    ))

    # 8. 轮询循环（最多 120 次 × 5 秒 = 10 分钟）
    blocks.append(block(
        "workflow.forin_expr",
        inputs={"list": expr("range(1, 121)")},
        outputs={"loop_item1": output("i", "循环计数", enable=True)},
        fold=True,
    ))

    # 9. 读取第一行状态文本
    blocks.append(block(
        "web.element.get_details",
        inputs={
            "browser": var("报表页面", "报表页面"),
            "element": s("第一行状态", "第一行状态"),
            "operation": s("text", "获取元素文本内容"),
            "absolute_url": expr("False"),
            "attribute_name": {"value": None},
            "relative_to": s("screen", "屏幕左上角"),
            "to96dpi": expr("True"),
            "timeout": s("10"),
        },
        outputs={"element_attribute": output("status_text", "第一行状态文本", otype="str")},
    ))

    # 10. 如果第一行状态 != 已生成，则等待 5 秒后继续下一轮
    blocks.append(block(
        "workflow.if",
        inputs={
            "operand1": var("status_text", "第一行状态文本"),
            "operator": s("not equals", "不等于"),
            "operand2": s("已生成"),
            "operator_options": s("{}"),
        },
        comment="如果%operand1%%operator%，则执行以下操作",
        fold=True,
    ))
    blocks.append(block(
        "programing.sleep",
        inputs={
            "random_number": expr("False"),
            "seconds": s("5"),
            "start_number": s("1"),
            "stop_number": s("5"),
        },
    ))
    blocks.append(block("workflow.endif", inputs={}))
    blocks.append(block("workflow.endloop", inputs={}))

    # 11. 点击第一行「下载」并等待文件落盘
    blocks.append(block(
        "web.element.download",
        inputs={
            "browser": var("报表页面", "报表页面"),
            "scene": s("Button", "点击下载按钮"),
            "download_button": s("第一行下载", "第一行下载"),
            "download_url": {"value": None},
            "file_folder": s("D:\\双店电商数据\\影刀下载"),
            "use_custom_filename": expr("False"),
            "file_name": {"value": None},
            "save_behavior": s("auto_rename", "自动重命名"),
            "wait_complete": expr("True"),
            "wait_complete_timeout": s("180"),
            "simulate": expr("False"),
            "clipboard_input": expr("False"),
            "input_type": s("automatic", "自动化接口输入"),
            "wait_dialog_appear_timeout": s("20"),
            "force_ime_ENG": expr("False"),
            "send_key_delay": s("50"),
            "focus_timeout": s("1000"),
        },
        outputs={"download_file_name": output("下载文件路径", "下载文件路径")},
        comment="在网页%browser%中点击%download_button%下载，保存到路径%file_folder%下的%file_name%，最多等待%wait_complete_timeout%秒直到下载完成，将文件路径保存到%download_file_name%",
    ))

    # 12. 完成提示
    blocks.append(block(
        "programing.log",
        inputs={
            "type": s("info", "信息"),
            "text": s("京东商智供应链报表下载完成"),
        },
    ))

    return blocks


def build_flow():
    return {
        "name": "main",
        "memo": "京东商智供应链报表自动下载（参考流程）",
        "kind": "visual",
        "blocks": build_blocks(),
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


def web_node(tag, attrs="", optional=""):
    opt = optional or (' index-of-type="0" index="0"')
    a = f" {attrs}" if attrs else ""
    return f'      <web x:name="{tag}"{a}>\n        <optional{opt} />\n      </web>\n'


def selector_xml(name, nodes, criteria_url="https://ppzh.jd.com", win_title=""):
    sid = str(uuid.uuid4())
    body = "".join(nodes)
    return (
        f'    <selector id="{sid}" name="{name}" type="simple" framework="chrome" '
        f'selectorOringin="Inspect" processName="chrome" productName="Google Chrome" '
        f'winTitle="{win_title}" version="2">\n'
        f"{body}"
        '      <semantic status="disabled" rectangle="[0,0,0,0]" desc="" />\n'
        "    </selector>\n"
    )


def build_selectors():
    gid = str(uuid.uuid4())
    selectors = []

    # 下载数据按钮
    selectors.append(selector_xml(
        "下载数据",
        [
            web_node("button", 'contains:class="download-dropdown" innerText="下载数据"',
                     ' contains:class="download-dropdown" innerText="下载数据" index-of-type="0" index="0"'),
        ],
        win_title="供应链库存-商品明细报表",
    ))

    # 默认横版选项
    selectors.append(selector_xml(
        "默认横版",
        [
            web_node("div", 'contains:class="default-download-btn" innerText="默认横版"',
                     ' contains:class="default-download-btn" innerText="默认横版" index-of-type="0" index="0"'),
        ],
        win_title="供应链库存-商品明细报表",
    ))

    # 报表列表
    selectors.append(selector_xml(
        "报表列表",
        [
            web_node("tbody", 'contains:class="grace-grid-tbody"',
                     ' contains:class="grace-grid-tbody" index-of-type="0" index="0"'),
        ],
        win_title="我的报表",
    ))

    # 第一行状态
    selectors.append(selector_xml(
        "第一行状态",
        [
            web_node("tbody", 'contains:class="grace-grid-tbody"',
                     ' contains:class="grace-grid-tbody" index-of-type="0" index="0"'),
            web_node("tr", 'contains:class="grace-grid-row"', ' contains:class="grace-grid-row" index-of-type="0" index="0"'),
            web_node("span", 'contains:class="tag-status"',
                     ' contains:class="tag-status" innerText="已生成" index-of-type="0" index="0"'),
        ],
        win_title="我的报表",
    ))

    # 第一行「下载」
    selectors.append(selector_xml(
        "第一行下载",
        [
            web_node("tbody", 'contains:class="grace-grid-tbody"',
                     ' contains:class="grace-grid-tbody" index-of-type="0" index="0"'),
            web_node("tr", 'contains:class="grace-grid-row"', ' contains:class="grace-grid-row" index-of-type="0" index="0"'),
            web_node("div", 'contains:class="grid-operator-btn"',
                     ' contains:class="grid-operator-btn" index-of-type="0" index="0"'),
            web_node("span", 'innerText="下载"', ' innerText="下载" index-of-type="0" index="0"'),
        ],
        win_title="我的报表",
    ))

    header = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<repository {SELECTOR_NS}>\n'
        f'  <group id="{gid}" name="京东商智" type="Web" processName="chrome" icon="" '
        f'criteria="https://ppzh.jd.com" selectorOringin="Inspect">\n'
    )
    footer = "  </group>\n</repository>\n"
    return header + "".join(selectors) + footer


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    flow = build_flow()
    with open(OUT_DIR / "main.flow.json", "w", encoding="utf-8") as f:
        json.dump(flow, f, ensure_ascii=False, indent=2)
    with open(OUT_DIR / "selectorsV2.xml", "w", encoding="utf-8") as f:
        f.write(build_selectors())
    print("生成完成:")
    print(f"  {OUT_DIR / 'main.flow.json'}")
    print(f"  {OUT_DIR / 'selectorsV2.xml'}")


if __name__ == "__main__":
    main()
