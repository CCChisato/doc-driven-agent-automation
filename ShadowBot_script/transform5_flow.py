# -*- coding: utf-8 -*-
"""收尾功能：修正/补全「关闭两个标签页」。

用户在 Studio 里已加了两个 web.browser.close（兜底分支），但有两点问题：
1. web_type 是 cef（影刀浏览器），而页面是用 chrome 打开的，需要改为 chrome；
2. 下载成功分支直接 return，没有关闭标签页，需要在 return 前补上同样的两个关闭。
"""

import copy
import json
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent
FLOW = BASE / "working_flow.json"


def new_id():
    return str(uuid.uuid4())


def make_close(browser_name, browser_display):
    return {
        "id": new_id(),
        "name": "web.browser.close",
        "isEnabled": True,
        "comment": "关闭网页（关闭标签页）",
        "inputs": {
            "operation": {"value": "10:close_specified", "display": "关闭指定网页"},
            "browser": {"value": "11:" + browser_name, "display": browser_display},
            "web_type": {"value": "10:chrome", "display": "Google Chrome"},
            "task_kill": {"value": "13:False"},
            "ignore_beforeunload": {"value": "13:True"},
        },
        "outputs": {},
    }


def main():
    data = json.loads(FLOW.read_text(encoding="utf-8"))
    blocks = data["blocks"]

    # 1) 修正现有关闭块的 web_type：cef -> chrome
    fixed = 0
    for b in blocks:
        if b["name"] == "web.browser.close":
            wt = b.get("inputs", {}).get("web_type", {})
            if wt.get("value") == "10:cef":
                wt["value"] = "10:chrome"
                wt["display"] = "Google Chrome"
                fixed += 1
            b.get("inputs", {}).get("ignore_beforeunload", {})["value"] = "13:True"
    print("fixed web_type:", fixed)

    # 2) 成功路径：在 return 之前插入两个关闭块
    snippet_idx = next(
        i
        for i, b in enumerate(blocks)
        if b["name"] == "programing.snippet"
        and b.get("inputs", {}).get("snippet", {}).get("value") == "10:return"
    )
    close_sc = make_close("商智页面", "商智页面")
    close_my = make_close("报表页面", "报表页面")
    blocks[snippet_idx:snippet_idx] = [close_sc, close_my]
    print("inserted success-path closes before index", snippet_idx)

    FLOW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("total blocks:", len(blocks))
    for i, b in enumerate(blocks):
        print(f"[{i:02d}] {b['name']}")


if __name__ == "__main__":
    main()
