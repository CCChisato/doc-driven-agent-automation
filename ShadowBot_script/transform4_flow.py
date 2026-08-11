# -*- coding: utf-8 -*-
"""纯文本匹配版：去掉标签元素，双文本条件（不含生成中 且 含已生成）后才下载。"""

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


def clone(b, new=True):
    b = copy.deepcopy(b)
    if new:
        b["id"] = new_id()
    return b


def main():
    data = json.loads(FLOW.read_text(encoding="utf-8"))
    blocks = data["blocks"]

    def find(name):
        return next(b for b in blocks if b["name"] == name)

    def find_all(name):
        return [b for b in blocks if b["name"] == name]

    head = blocks[:7]  # 0..6：打开页面/下载数据/默认横版/打开我的报表/等列表

    forin_poll = clone(find("workflow.forin_expr"))
    sleep10 = clone(find("programing.sleep"))  # 第一个 sleep 是 10 秒
    sleep10["inputs"]["seconds"] = {"value": "10:10"}
    navigate = clone(find("web.browser.navigate"))
    wait_list = clone(
        next(
            b
            for b in blocks
            if b["name"] == "web.element.wait"
            and "报表列表" in str(b.get("inputs", {}).get("element", {}).get("value", ""))
        )
    )
    get_text = clone(find("web.element.get_details"))
    if_contains = clone(find("workflow.if"))
    continue_block = clone(find("workflow.continue"))
    endif = clone(find("workflow.endif"))

    # 第二个文本条件：包含「已生成」
    if_has_done = clone(find("workflow.if"))
    if_has_done["inputs"]["operand2"] = {"value": "10:已生成"}

    retry_loop = clone(find("workflow.forin_expr"))
    retry_loop["inputs"]["list"] = {"value": "13:range(1, 4)"}
    retry_loop["outputs"]["loop_item1"] = {
        "name": "attempt",
        "variableLabel": "下载尝试次数",
        "isEnable": True,
    }

    try_block = clone(find("programing.try"))
    download = clone(find("web.element.download"))
    download["inputs"]["wait_complete_timeout"] = {"value": "10:35"}
    download["inputs"]["save_behavior"] = {"value": "10:auto_rename", "display": "自动重命名"}
    sleep5 = clone(find("programing.sleep"))
    sleep5["inputs"]["seconds"] = {"value": "10:5"}
    log_ok = clone(find("programing.log"))
    log_ok["inputs"]["text"] = {"value": "10:下载成功"}
    snippet = clone(find("programing.snippet"))
    catch_block = clone(find("programing.catch"))
    log_fail = clone(find("programing.log"))
    log_fail["inputs"]["text"] = {"value": "10:下载失败，稍后重试"}
    sleep10b = clone(find("programing.sleep"))
    sleep10b["inputs"]["seconds"] = {"value": "10:10"}
    endtry = clone(find("programing.endtry"))
    endloop = clone(find("workflow.endloop"))

    # 渲染缓冲 2 秒
    sleep2 = clone(sleep10)
    sleep2["inputs"]["seconds"] = {"value": "10:2"}

    log_done = clone(find("programing.log"))
    log_done["inputs"]["text"] = {"value": "10:下载未完成，请手动检查"}

    data["blocks"] = (
        head
        + [
            forin_poll,
            sleep10,
            navigate,
            wait_list,
            sleep2,
            get_text,
            if_contains,      # 包含「生成中」→继续
            continue_block,
            endif,
            if_has_done,      # 包含「已生成」才下载
            retry_loop,
            try_block,
            download,
            sleep5,
            log_ok,
            snippet,
            catch_block,
            log_fail,
            sleep10b,
            endtry,
            endloop,
            endif,
            endloop,
            log_done,
        ]
    )
    FLOW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("flow blocks:", len(data["blocks"]))
    for i, b in enumerate(data["blocks"]):
        print(f"[{i:02d}] {b['name']}")

    # 移除不再使用的「生成中标签」选择器
    xml = SEL.read_text(encoding="utf-8")
    m = re.search(
        r'\n    <selector[^>]*name="生成中标签"[^>]*>.*?</selector>',
        xml,
        re.S,
    )
    if m:
        xml = xml.replace(m.group(0), "")
        SEL.write_text(xml, encoding="utf-8")
        print("selector 生成中标签 removed")
    else:
        print("selector 生成中标签 not found, skip")


if __name__ == "__main__":
    main()
