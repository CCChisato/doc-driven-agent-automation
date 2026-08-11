# -*- coding: utf-8 -*-
"""影刀应用“京准通cost与ROI获取”的主流程。

在影刀中新建同名应用后，将本文件作为主流程代码导入。采集后的写库与
ROI 计算由工作区 crawlers/jzt_cost_roi.py 统一完成，便于人工测试和后续服务化。
"""
import subprocess
import sys
from pathlib import Path

import xbot_visual


WORKSPACE = Path(r"D:\TeableDB")


def main(args):
    xbot_visual.programing.log(type="info", text="开始采集京准通 cost 与 ROI")
    result = subprocess.run(
        [sys.executable, str(WORKSPACE / "crawlers" / "jzt_cost_roi.py")],
        cwd=str(WORKSPACE),
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode:
        raise RuntimeError("京准通 cost 与 ROI 获取失败，请检查影刀/Chrome 登录态与控制台日志")
    xbot_visual.programing.log(type="info", text="京准通 cost 与 ROI 已写入 SQLite")
