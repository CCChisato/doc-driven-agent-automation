#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成《Multica 上云与双向调用测试报告》PDF。"""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def register_fonts():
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
    dark = colors.HexColor("#262626")
    light = colors.HexColor("#F2F7FC")
    grid = colors.HexColor("#9CB8D4")

    title_style = ParagraphStyle("Title", fontName=font_bold, fontSize=20, leading=26, alignment=TA_CENTER, textColor=blue, spaceAfter=4)
    subtitle_style = ParagraphStyle("Subtitle", fontName=font, fontSize=10, leading=15, alignment=TA_CENTER, textColor=gray, spaceAfter=8)
    section_style = ParagraphStyle("Section", fontName=font_bold, fontSize=13, leading=18, textColor=blue, spaceBefore=12, spaceAfter=5)
    body_style = ParagraphStyle("Body", fontName=font, fontSize=10.5, leading=16, textColor=dark)
    bullet_style = ParagraphStyle("Bullet", parent=body_style, leftIndent=14, bulletIndent=4, spaceAfter=3, bulletFontName=font, bulletFontSize=10)
    cell_style = ParagraphStyle("Cell", fontName=font, fontSize=9, leading=13)
    cell_bold = ParagraphStyle("CellBold", fontName=font_bold, fontSize=9, leading=13)

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2.0 * cm, rightMargin=2.0 * cm,
        topMargin=1.8 * cm, bottomMargin=1.8 * cm,
        title="Multica 上云与双向调用测试报告",
        author="某某",
    )
    story = []

    def section(t):
        story.append(Paragraph(t, section_style))

    def body(t):
        story.append(Paragraph(t, body_style))

    def bullet(t):
        story.append(Paragraph(t, bullet_style, bulletText="\u2022"))

    def table(headers, rows, widths=None):
        data = [[Paragraph(h, cell_bold) for h in headers]]
        data += [[Paragraph(str(c), cell_style) for c in row] for row in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), blue),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, grid),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
        story.append(Spacer(1, 6))

    story.append(Paragraph("Multica 上云与双向调用测试报告", title_style))
    story.append(Paragraph("2026-08-04 ｜ 测试人：某某（user@example.com） ｜ 服务器：<平台域名> ｜ 工作区：某工作区", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.2, color=blue, spaceAfter=8))

    section("一、结论（先看这里）")
    bullet("<b>这台电脑（某主机名）已上云。</b> Multica 守护进程在线，与服务器保持心跳；本机 Codex 运行时已在云端注册并显示“在线”。")
    bullet("<b>双向调用测试通过。</b>")
    body("&nbsp;&nbsp;&nbsp;&nbsp;- 本机 → 任意一方：把任务派给 NAS 上的“某智能体”，对方完成并回复“收到”（主机名 某主机名）。")
    body("&nbsp;&nbsp;&nbsp;&nbsp;- 任意一方 → 本机：从云端把任务派给本机 Codex 代理，本机真实执行（读取主机名 某主机名）并回复“Codex已收到任务”。")
    bullet("<b>清理与注册：</b> 移除了本机残留且失效的 Claude Code 运行时；把 Codex（经 CCswitch 走 DeepSeek）注册上云。")

    section("二、Multica 是什么（大白话版）")
    body("Multica 可以理解成一个“AI 同事的办公室”。你在这个办公室里派活给 AI 同事，AI 同事在各自的电脑上干活，把结果写回工单里。")
    table(
        ["概念", "是什么", "大白话"],
        [
            ["工作区 Workspace", "团队协作的空间", "公司/办公室"],
            ["问题 Issue", "一件要干的活", "工单/任务"],
            ["代理 Agent", "有名字、指令、模型的 AI 同事", "员工"],
            ["运行时 Runtime", "执行任务的一台电脑", "员工的工位/电脑"],
            ["任务 Task", "一次具体的执行记录", "一次打卡干活"],
            ["守护进程 Daemon", "本机常驻的“值班员”", "接收云端派单、叫本机 AI 干活"],
            ["技能 Skill", "可复用的能力包", "岗位手册"],
        ],
        widths=[4.2 * cm, 6.2 * cm, 5.6 * cm],
    )

    section("三、这台电脑是怎么上云的")
    bullet("安装 Multica CLI（v0.4.17）。")
    bullet("执行 multica setup self-host --server-url https://<平台域名> --app-url https://<平台域名>：浏览器登录（user@example.com）、保存令牌、启动守护进程。")
    bullet("注册 Codex 运行时：把可独立运行的 Codex CLI 放到 C:\\Users\\<用户名>\\.local\\bin，重启守护进程后，云端自动出现 “Codex (某主机名)” 且状态在线。")
    bullet("模型走 CCswitch 配置的 DeepSeek（deepseek-v4-flash），本机 Codex 直接可用。")

    section("四、双向调用是怎么实现的")
    body("任何一端（网页端、另一台电脑、命令行）只要在同一工作区里，把工单指派给某个代理（或 @提及、聊天、定时任务），服务器就会把任务推给该代理所在电脑上的守护进程，由本机 AI 工具执行，结果写回工单。官方有 4 种触发方式：")
    table(
        ["方式", "适用场景"],
        [
            ["指派工单 Assign", "把一件活完整交给代理"],
            ["评论里 @提及", "让代理处理一个具体请求，不改变工单归属"],
            ["直接聊天 Chat", "问问题、快速试一下"],
            ["自动任务 Autopilot", "定时/事件触发的重复工作"],
        ],
        widths=[5.0 * cm, 11.0 * cm],
    )
    body("权限由代理的“访问设置（Access）”决定：仅自己 / 指定的人 / 整个工作区。能不能调用某个代理，看它的 Access，而不是你的工作区角色。")

    section("五、测试过程与结果")
    body("<b>5.1 本机 → 云端（查询与管理）</b>：multica agent list、multica runtime list、multica issue list 全部成功，证明本机 CLI 可以调用云端 API。")
    body("<b>5.2 本机 → 任意一方（派活给 NAS）</b>：创建工单 MYC-4 指派给 NAS 上的“某智能体”。任务在 NAS 完成，回复“收到”，并注明主机名 某主机名。任务 ID：<任务ID>，状态 completed。")
    body("<b>5.3 任意一方 → 本机（云端派活给本机 Codex）</b>：创建工单 MYC-5 指派给本机 Codex 测试代理。本机守护进程领取任务，在本机启动 codex，实际执行 hostname（返回 某主机名），并把“Codex已收到任务”作为评论发回工单。任务 ID：<任务ID>，状态 completed；本机日志显示 codex 执行耗时约 41.5 秒。")
    table(
        ["方向", "工单", "执行位置", "结果"],
        [
            ["本机 → NAS", "MYC-4", "NAS（某智能体）", "回复“收到”，主机名 某主机名"],
            ["云端 → 本机", "MYC-5", "本机（Codex）", "回复“Codex已收到任务”，主机名 某主机名"],
        ],
        widths=[3.2 * cm, 2.6 * cm, 4.6 * cm, 5.6 * cm],
    )

    section("六、过程中发现并解决的问题")
    bullet("本机残留 Claude Code（上个同事遗留，API Key 已失效，报 401）→ 从云端删除 Claude 运行时，并卸载/清理本机 CLI。")
    bullet("Codex CLI 位于 WindowsApps 目录，守护进程直接调用被系统拒绝（Access denied）→ 复制出独立可执行文件到用户目录，守护进程即能调用。")
    bullet("GitHub API 直连被限流、raw 直连超时 → 视目标选择直连或 7897 代理；DeepSeek 在本机直连可用。")
    bullet("Codex 首次运行时遇到“目录信任检查” → 守护进程已自动处理，不影响任务。")
    bullet("Windows 沙箱助手偶发“拒绝访问” → 代理会自动重试，不影响结论。")

    section("七、日常使用指南")
    table(
        ["命令", "作用"],
        [
            ["multica daemon status", "查看守护进程与代理状态"],
            ["multica daemon logs", "查看本机执行日志"],
            ["multica daemon restart / stop", "重启 / 停止守护进程"],
            ["multica agent list", "查看工作区代理"],
            ["multica runtime list", "查看在线电脑（运行时）"],
            ["multica issue create --title ... --assignee-id ...", "创建并指派工单"],
            ["multica issue status <id> done", "把工单状态改为完成"],
        ],
        widths=[9.0 * cm, 7.0 * cm],
    )
    bullet("想让别人/云端调用本机：创建代理并绑定本机运行时，设置好 Access，别人就能在工单里指派或 @提及它。")
    bullet("想调用别人的机器：在同一工作区，把工单指派给对方的代理即可（需要你有对应权限）。")
    bullet("电脑重启后：运行 multica daemon start 即可重新上线。")

    section("八、注意事项")
    bullet("运行时离线时，任务会在队列里等待，不会自动换到别的机器执行。")
    bullet("能否调用某个代理，取决于该代理的 Access 设置。")
    bullet("本次测试用的两个代理已归档；正式使用请在“代理”页新建正式代理。")
    bullet("测试工单状态：MYC-4、MYC-5 已标记完成（done），MYC-3 已标记取消（cancelled）。")

    section("附录：参考资料")
    bullet("Multica 官方文档：https://multica.ai/docs")
    bullet("源码仓库：https://github.com/multica-ai/multica")
    bullet("本机 CLI 帮助：multica --help（命令以真实帮助为准，不要臆造参数）")

    doc.build(story)
    print("PDF written:", output_path)


if __name__ == "__main__":
    build_pdf(r"D:\TeableDB\Multica上云与双向调用测试报告.pdf")

