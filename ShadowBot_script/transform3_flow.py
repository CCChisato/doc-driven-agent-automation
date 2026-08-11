# -*- coding: utf-8 -*-
"""最终版流程：双条件下载门 + 下载重试（最多约2分钟）。"""

import copy
import json
import re
import uuid
from pathlib import Path


BASE = Path(__file__).resolve().parent
FLOW = BASE / "working_flow.json"
SEL = BASE / "working_selectors.xml"


def new_id():
    return str(uuid.uuid4())


def log_block(text):
    return {
        "id": new_id(),
        "name": "programing.log",
        "isEnabled": True,
        "inputs": {
            "type": {"value": "10:info", "display": "信息"},
            "text": {"value": f"10:{text}"},
        },
        "outputs": {},
    }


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


def empty_block(name, fold=False):
    b = {"id": new_id(), "name": name, "isEnabled": True, "inputs": {}, "outputs": {}}
    if fold:
        b["foldState"] = "UnFold"
    return b


def main():
    data = json.loads(FLOW.read_text(encoding="utf-8"))
    blocks = data["blocks"]

    head = blocks[:14]  # 0..13：打开页面/下载数据/默认横版/我的报表/轮询(等10秒/刷新/等列表/读文本/含生成中→继续/endif)
    download_old = next(b for b in blocks if b["name"] == "web.element.download")
    forin_old = next(b for b in blocks if b["name"] == "workflow.forin_expr")
    continue_old = next(b for b in blocks if b["name"] == "workflow.continue")
    endif_old = next(b for b in blocks if b["name"] == "workflow.endif")

    # 条件A：等待「生成中标签」消失
    wait_tag = {
        "id": new_id(),
        "name": "web.element.wait",
        "isEnabled": True,
        "inputs": {
            "browser": {"value": "11:报表页面", "display": "报表页面"},
            "element": {"value": "12:生成中标签", "display": "生成中标签"},
            "state": {"value": "10:disappear", "display": "等待元素消失"},
            "iswait": {"value": "13:True"},
            "timeout": {"value": "10:5"},
        },
        "outputs": {
            "wait_result": {
                "name": "生成中标签消失结果",
                "variableLabel": "生成中标签是否消失",
                "isEnable": True,
            }
        },
    }

    if_tag_false = {
        "id": new_id(),
        "name": "workflow.if",
        "isEnabled": True,
        "foldState": "UnFold",
        "inputs": {
            "operand1": {"value": "11:生成中标签消失结果", "display": "生成中标签消失结果"},
            "operator": {"value": "10:is false", "display": "等于False"},
            "operand2": {"value": "10:"},
            "operator_options": {"value": "10:{}"},
        },
        "outputs": {},
    }

    # 下载重试循环
    retry_loop = copy.deepcopy(forin_old)
    retry_loop["id"] = new_id()
    retry_loop["inputs"]["list"] = {"value": "13:range(1, 4)"}
    retry_loop["outputs"]["loop_item1"] = {
        "name": "attempt",
        "variableLabel": "下载尝试次数",
        "isEnable": True,
    }

    try_block = empty_block("programing.try", fold=True)
    download = copy.deepcopy(download_old)
    download["id"] = new_id()
    download["inputs"]["wait_complete_timeout"] = {"value": "10:35"}
    download["inputs"]["save_behavior"] = {"value": "10:auto_rename", "display": "自动重命名"}

    snippet_return = {
        "id": new_id(),
        "name": "programing.snippet",
        "isEnabled": True,
        "inputs": {"snippet": {"value": "10:return"}},
        "outputs": {},
    }

    catch_block = {
        "id": new_id(),
        "name": "programing.catch",
        "isEnabled": True,
        "foldState": "UnFold",
        "inputs": {},
        "outputs": {
            "exception": {"name": "e", "variableLabel": "", "isEnable": True}
        },
    }

    endtry = empty_block("programing.endtry")
    endloop_retry = empty_block("workflow.endloop")
    endloop_poll = empty_block("workflow.endloop")

    data["blocks"] = (
        head
        + [
            copy.deepcopy(endif_old),  # 关闭第一个 IF（列表含生成中→继续）
            wait_tag,
            if_tag_false,
            copy.deepcopy(continue_old),
            copy.deepcopy(endif_old),
            retry_loop,
            try_block,
            download,
            sleep_block(5),
            log_block("下载成功"),
            snippet_return,
            catch_block,
            log_block("下载失败，稍后重试"),
            sleep_block(10),
            endtry,
            endloop_retry,
            endloop_poll,
            log_block("下载未完成，请手动检查"),
        ]
    )
    FLOW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("flow blocks:", len(data["blocks"]))
    for i, b in enumerate(data["blocks"]):
        print(f"[{i:02d}] {b['name']}")

    # ---------- 选择器：新增「生成中标签」 ----------
    xml = SEL.read_text(encoding="utf-8")
    if 'name="生成中标签"' not in xml:
        m = re.search(
            r'(<selector[^>]*name="报表状态"[^>]*>.*?</selector>)',
            xml,
            re.S,
        )
        if not m:
            raise SystemExit("未找到 报表状态 选择器")
        tag_sel = m.group(1)
        tag_sel = re.sub(r'id="[0-9a-f-]{36}"', f'id="{new_id()}"', tag_sel, count=1)
        tag_sel = tag_sel.replace('name="报表状态"', 'name="生成中标签"')
        tag_sel = tag_sel.replace('innerText="已生成"', 'innerText="生成中"')
        xml = xml.replace("</repository>", tag_sel + "\n</repository>")
        SEL.write_text(xml, encoding="utf-8")
        print("selector 生成中标签 added")
    else:
        print("selector 生成中标签 already exists, skip")


if __name__ == "__main__":
    main()
