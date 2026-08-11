# -*- coding: utf-8 -*-
import xbot
import xbot_visual


def main(args):
    out = []
    wb = xbot_visual.web.browser
    el = xbot_visual.web.element
    wf = xbot_visual.workflow

    def try_call(label, fn, *args, **kw):
        try:
            r = fn(*args, **kw)
            out.append(label + " OK -> " + repr(r)[:200])
        except Exception as e:
            out.append(label + " ERR -> " + str(e)[:260])

    # 等待元素的状态枚举
    for st in ["disappear", "not_appear", "hidden", "invisible", "contain_text", "not_contain_text"]:
        try_call("wait-" + st, el.wait, browser="x", element="y", state=st, iswait=True, timeout="1")

    # 条件判断运算符
    for op in ["contains", "not contains", "notContains"]:
        try_call("op-" + op, wf.test, operand1="abc", operator=op, operand2="x", operator_options="{}")

    # 元素可见性 content_type
    for ct in ["display", "not_display", "hidden", "invisible", "not display"]:
        try_call("ed-" + ct, wb.element_display, browser="x", content_type=ct, selector="y")

    text = "PROBE_START\n" + "\n".join(out) + "\nPROBE_END"
    try:
        with open(r"D:\work\影刀流程生成\probe_result.txt", "w", encoding="utf-8") as f:
            f.write(text)
    except Exception as e:
        text += "\nWRITE_ERR " + str(e)
    print(text)
