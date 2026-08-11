# -*- coding: utf-8 -*-
"""显式指定影刀使用新版 chrome.exe（151），不再让它自动检测到旧的 Google Chrome.exe（109）。"""

import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
FLOW = BASE / "working_flow.json"

CHROME_EXE = r"C:\Users\Administrator\AppData\Local\Google\Chrome\Bin\chrome.exe"


def main():
    data = json.loads(FLOW.read_text(encoding="utf-8"))
    blocks = data["blocks"]

    changed = 0
    for b in blocks:
        if b["name"] == "web.create":
            inp = b["inputs"]
            inp["chrome_file_name"] = {
                "value": "10:" + CHROME_EXE,
                "display": CHROME_EXE,
            }
            changed += 1

    FLOW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("web.create blocks updated:", changed)


if __name__ == "__main__":
    main()
