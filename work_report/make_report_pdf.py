# -*- coding: utf-8 -*-
"""生成《工作汇报》PDF（2026-08-03 京东商智报表自动化）"""

import os
from datetime import date

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def register_fonts():
    """注册中文字体，优先微软雅黑（含粗体），失败则回退黑体。"""
    candidates = [
        ("MSYH", r"C:\Windows\Fonts\msyh.ttc", 0),
        ("MSYH-Bold", r"C:\Windows\Fonts\msyhbd.ttc", 0),
        ("SimHei", r"C:\Windows\Fonts\simhei.ttf", None),
    ]
    registered = {}
    for name, path, idx in candidates:
        try:
            if idx is None:
                pdfmetrics.registerFont(TTFont(name, path))
            else:
                pdfmetrics.registerFont(TTFont(name, path, subfontIndex=idx))
            registered[name] = True
        except Exception:
            registered[name] = False

    if registered.get("MSYH") and registered.get("MSYH-Bold"):
        return "MSYH", "MSYH-Bold"
    return "SimHei", "SimHei"


def build_pdf(output_path):
    font, font_bold = register_fonts()

    blue = colors.HexColor("#1F4E79")
    gray = colors.HexColor("#595959")
    light = colors.HexColor("#DEEAF6")
    ok_green = colors.HexColor("#2E7D32")
    todo_gray = colors.HexColor("#9E9E9E")

    title_style = ParagraphStyle(
        "Title", fontName=font_bold, fontSize=22, leading=28,
        alignment=TA_CENTER, textColor=blue, spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "Subtitle", fontName=font, fontSize=10.5, leading=15,
        alignment=TA_CENTER, textColor=gray, spaceAfter=4,
    )
    section_style = ParagraphStyle(
        "Section", fontName=font_bold, fontSize=13, leading=18,
        textColor=blue, spaceBefore=14, spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "Body", fontName=font, fontSize=10.5, leading=17,
        textColor=colors.HexColor("#262626"),
    )
    bullet_style = ParagraphStyle(
        "Bullet", parent=body_style, leftIndent=14, bulletIndent=4, spaceAfter=3,
        bulletFontName=font, bulletColor=blue,
    )

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.2 * cm, rightMargin=2.2 * cm,
        topMargin=2.0 * cm, bottomMargin=2.0 * cm,
        title="工作汇报", author="Codex",
    )

    story = []
    story.append(Paragraph("工作汇报", title_style))
    story.append(Paragraph("京东商智报表自动化 · %s" % date.today().strftime("%Y年%m月%d日"), subtitle_style))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=1.2, color=blue))

    # 一、任务总览
    story.append(Paragraph("一、任务总览", section_style))
    table_data = [
        [Paragraph("<b>阶段</b>", body_style),
         Paragraph("<b>状态</b>", body_style),
         Paragraph("<b>说明</b>", body_style)],
        [Paragraph("数据获取", body_style),
         Paragraph('<font color="#2E7D32"><b>基本打通</b></font>', body_style),
         Paragraph("影刀脚本在具备登录状态的电脑上可正常下载京智报表", body_style)],
        [Paragraph("数据建库", body_style),
         Paragraph('<font color="#9E9E9E">待开展</font>', body_style),
         Paragraph("将下载数据整理入库，形成可复用的数据基础", body_style)],
        [Paragraph("自动化报表", body_style),
         Paragraph('<font color="#9E9E9E">待开展</font>', body_style),
         Paragraph("生成自动化日报，并保留 WPS 文档中的公式", body_style)],
    ]
    table = Table(table_data, colWidths=[3.2 * cm, 2.6 * cm, 10.8 * cm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), light),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#BFBFBF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(table)

    # 二、今日完成
    story.append(Paragraph("二、今日完成", section_style))
    done_items = [
        "建立京东京智（京东商智）影刀下载脚本，在拥有登录状态的电脑上可正常工作；",
        "为走通脚本，安装并配置了一整套工具链：ClashVerge、CCswitch、Codex 全部配置完成；",
        "排查并修复 Chrome 版本问题（新版 chrome.exe 可正常使用，影刀已显式指定）。",
    ]
    for item in done_items:
        story.append(Paragraph(item, bullet_style, bulletText="•"))

    # 三、明日计划
    story.append(Paragraph("三、明日计划", section_style))
    plan_items = [
        "制作一个脚本，针对今天跑通的京智数据生成自动化日报；",
        "保留 WPS 文档中的公式，确保报表可直接复用。",
    ]
    for item in plan_items:
        story.append(Paragraph(item, bullet_style, bulletText="•"))

    # 四、整体预期与风险
    story.append(Paragraph("四、整体预期与风险", section_style))
    story.append(Paragraph(
        "完整的工作目标（数据获取 → 数据建库 → 自动化报表），乐观估计需要一周左右才能跑通整个流程。"
        "当前软件生态不稳定，即使建立完整的工作台，后期仍会面临一些修补工作。",
        body_style,
    ))

    doc.build(story)
    return output_path


if __name__ == "__main__":
    out_dir = os.path.dirname(os.path.abspath(__file__))
    out_file = os.path.join(out_dir, "工作汇报_%s.pdf" % date.today().strftime("%Y%m%d"))
    print(build_pdf(out_file))
