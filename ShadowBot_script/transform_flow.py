# -*- coding: utf-8 -*-
"""把当前流程改成「等10秒→刷新→检查列表是否含'生成中'」的轮询结构。"""

import copy
import json
import uuid
from pathlib import Path


SRC = Path(__file__).resolve().parent / "working_flow.json"


def new_id():
    return str(uuid.uuid4())


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    blocks = data["blocks"]
    head = blocks[:8]  # 保留：打开报表页/点下载/点横版/打开我的报表/等列表/循环

    def sleep_block(seconds):
        return {
            "id": new_id(),
            "name": "programing.sleep",
            "isEnabled": True,
            "inputs": {
                "random_number": {"value": "13:False"},
                "seconds": {"value": f"10:{seconds}"},
                "start_number": {"value": "10:1"},
                "stop_number": {"value": "10:5"},
            },
            "outputs": {},
        }

    navigate = {
        "id": new_id(),
        "name": "web.browser.navigate",
        "isEnabled": True,
        "comment": "在网页%browser%中%mode%",
        "inputs": {
            "browser": {"value": "11:报表页面", "display": "报表页面"},
            "mode": {"value": "10:reload", "display": "重新加载页面"},
        },
        "outputs": {},
    }

    wait_list = {
        "id": new_id(),
        "name": "web.element.wait",
        "isEnabled": True,
        "inputs": {
            "browser": {"value": "11:报表页面", "display": "报表页面"},
            "element": {"value": "12:报表列表_人类捕获_块元素", "display": "报表列表_人类捕获_块元素"},
            "state": {"value": "10:appear", "display": "等待元素出现"},
            "iswait": {"value": "13:True"},
            "timeout": {"value": "10:15"},
        },
        "outputs": {
            "wait_result": {
                "name": "等刷新后列表",
                "variableLabel": "等待刷新后列表出现",
                "isEnable": True,
            }
        },
    }

    get_text = {
        "id": new_id(),
        "name": "web.element.get_details",
        "isEnabled": True,
        "inputs": {
            "browser": {"value": "11:报表页面", "display": "报表页面"},
            "element": {"value": "12:报表列表_人类捕获_块元素", "display": "报表列表_人类捕获_块元素"},
            "operation": {"value": "10:text", "display": "获取元素文本内容"},
            "absolute_url": {"value": "13:False"},
            "attribute_name": {"value": None},
            "relative_to": {"value": "10:screen", "display": "屏幕左上角"},
            "to96dpi": {"value": "13:True"},
            "timeout": {"value": "10:10"},
        },
        "outputs": {
            "element_attribute": {
                "name": "list_text",
                "variableLabel": "报表列表文本",
                "type": "str",
                "isEnable": True,
            }
        },
    }

    if_contains = {
        "id": new_id(),
        "name": "workflow.if",
        "isEnabled": True,
        "foldState": "UnFold",
        "inputs": {
            "operand1": {"value": "11:list_text", "display": "报表列表文本"},
            "operator": {"value": "10:contains", "display": "包含"},
            "operand2": {"value": "10:生成中"},
            "operator_options": {"value": "10:{}"},
        },
        "outputs": {},
    }

    continue_block = {
        "id": new_id(),
        "name": "workflow.continue",
        "isEnabled": True,
        "inputs": {},
        "outputs": {},
    }

    endif = {
        "id": new_id(),
        "name": "workflow.endif",
        "isEnabled": True,
        "inputs": {},
        "outputs": {},
    }

    # 复用原来的下载块（从旧列表里取出来）
    download = next(b for b in blocks if b["name"] == "web.element.download")

    snippet_return = {
        "id": new_id(),
        "name": "programing.snippet",
        "isEnabled": True,
        "inputs": {"snippet": {"value": "10:return"}},
        "outputs": {},
    }

    endloop = {
        "id": new_id(),
        "name": "workflow.endloop",
        "isEnabled": True,
        "inputs": {},
        "outputs": {},
    }

    log = next(b for b in blocks if b["name"] == "programing.log")

    data["blocks"] = (
        head
        + [sleep_block(10), navigate, wait_list, get_text, if_contains, continue_block, endif, download, snippet_return, endloop, log]
    )
    SRC.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("transform done, blocks:", len(data["blocks"]))
    for i, b in enumerate(data["blocks"]):
        print(f"[{i:02d}] {b['name']}")


if __name__ == "__main__":
    main()
