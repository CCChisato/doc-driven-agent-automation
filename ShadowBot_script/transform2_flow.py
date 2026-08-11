# -*- coding: utf-8 -*-
"""下载步骤修复：去掉提前结束、加缓冲、下载方式改自动重命名。"""

import json
import uuid
from pathlib import Path


SRC = Path(__file__).resolve().parent / "working_flow.json"


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    blocks = data["blocks"]

    # 1) 下载块：save_behavior 改为 auto_rename
    for b in blocks:
        if b["name"] == "web.element.download":
            b["inputs"]["save_behavior"] = {"value": "10:auto_rename", "display": "自动重命名"}
            break

    # 2) 去掉 programing.snippet(return)
    blocks = [b for b in blocks if not (b["name"] == "programing.snippet")]

    # 3) 在下载块之后插入 5 秒缓冲
    out = []
    inserted = False
    for b in blocks:
        out.append(b)
        if not inserted and b["name"] == "web.element.download":
            out.append({
                "id": str(uuid.uuid4()),
                "name": "programing.sleep",
                "isEnabled": True,
                "inputs": {
                    "random_number": {"value": "13:False"},
                    "seconds": {"value": "10:5"},
                    "start_number": {"value": "10:1"},
                    "stop_number": {"value": "10:5"},
                },
                "outputs": {},
            })
            inserted = True

    data["blocks"] = out
    SRC.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("transform2 done, blocks:", len(out))
    for i, b in enumerate(out):
        print(f"[{i:02d}] {b['name']}")


if __name__ == "__main__":
    main()
