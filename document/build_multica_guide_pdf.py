from pathlib import Path

import markdown


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "multica-non-it-registration-and-workspace-joining-guide.md"
OUTPUT = ROOT / "multica-non-it-registration-and-workspace-joining-guide.html"

styles = """
<style>
@page { size: A4; margin: 15mm 14mm 16mm; }
* { box-sizing: border-box; }
body { color: #1f2933; font-family: "Microsoft YaHei", "Noto Sans CJK SC", Arial, sans-serif; font-size: 10.5pt; line-height: 1.65; }
h1 { color: #0b5361; font-size: 25pt; line-height: 1.25; border-bottom: 3px solid #18a6a6; margin: 0 0 12pt; padding: 0 0 8pt; }
h2 { color: #0b5361; font-size: 17pt; line-height: 1.35; margin: 26pt 0 10pt; padding-left: 9pt; border-left: 5px solid #18a6a6; page-break-before: always; }
h1 + h2 { page-break-before: avoid; }
h3 { color: #174c5a; font-size: 13pt; margin: 19pt 0 6pt; }
p { margin: 0 0 9pt; }
ul, ol { margin: 0 0 10pt; padding-left: 24pt; }
li { margin: 3pt 0; }
strong { color: #0a4655; }
code { color: #7a2f13; background: #f3f5f6; border-radius: 2px; padding: 1px 4px; font-family: Consolas, monospace; font-size: 9pt; }
pre { background: #f3f6f6; border-left: 4px solid #18a6a6; padding: 10pt; overflow-wrap: anywhere; white-space: pre-wrap; }
pre code { padding: 0; background: transparent; color: #1f2933; }
img { display: block; width: 100%; max-width: 172mm; height: auto; border: 1px solid #cbd5d8; margin: 9pt auto 17pt; page-break-inside: avoid; break-inside: avoid; }
table { border-collapse: collapse; width: 100%; margin: 10pt 0; page-break-inside: avoid; }
th { background: #e2f2f1; color: #0a4655; }
th, td { border: 1px solid #c7d8d8; padding: 6pt 7pt; text-align: left; vertical-align: top; }
a { color: #006b76; }
</style>
"""

source = SOURCE.read_text(encoding="utf-8")
body = markdown.markdown(source, extensions=["extra", "sane_lists"])
html = "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>Multica 注册、加入工作区与日常使用指南</title>" + styles + "</head><body>" + body + "</body></html>"
OUTPUT.write_text(html, encoding="utf-8")
print(OUTPUT)
