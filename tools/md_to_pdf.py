"""Xuất một tài liệu Markdown trong docs/ ra PDF (A4), giữ hình, bảng; link tới file trong repo trỏ lên GitHub.

Cần: Google Chrome và thư viện markdown (không có trong requirements):
    .venv/bin/pip install markdown
    .venv/bin/python tools/md_to_pdf.py docs/notes/11-yeu-to-ben-ngoai-tphcm.md docs/pdf/11-yeu-to-ben-ngoai-tphcm.pdf .
"""
import re, sys, subprocess, posixpath
from pathlib import Path
import markdown
src = Path(sys.argv[1]).resolve(); out = Path(sys.argv[2]).resolve(); repo = Path(sys.argv[3]).resolve()
GH = "https://github.com/octguy/thesis-blood-demand-mlops/blob/feat/external-factors-hcmc/"
text = src.read_text(encoding="utf-8")
# Python-Markdown cần một dòng trống trước danh sách (GitHub thì không) → thêm vào
lines, prev = [], ""
in_code = False
for ln in text.split("\n"):
    if ln.startswith("```"):
        in_code = not in_code
    if not in_code:
        # danh sách lồng thụt 2–3 dấu cách (GitHub chấp nhận) → 4 dấu cách cho Python-Markdown
        m = re.match(r"^( +)([-*]|\d+\.)\s", ln)
        if m and len(m.group(1)) % 4:
            ln = " " * (4 if len(m.group(1)) < 4 else 8) + ln.lstrip()
    is_item = re.match(r"^\s*([-*]|\d+\.)\s", ln)
    prev_item = re.match(r"^\s*([-*]|\d+\.)\s", prev) or prev.startswith("  ")
    if not in_code and is_item and not ln.startswith(" ") and prev.strip() and not prev_item and not prev.startswith("|"):
        lines.append("")
    lines.append(ln); prev = ln
text = "\n".join(lines)
html = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"])
rel_dir = src.parent.relative_to(repo).as_posix()
def fix(m):
    attr, url = m.group(1), m.group(2)
    if re.match(r"^(https?:|#|mailto:)", url):
        return m.group(0)
    p = posixpath.normpath(posixpath.join(rel_dir, url))
    if attr == "src":
        return f'src="{(repo / p).as_uri()}"'
    return f'href="{GH}{p}"'
html = re.sub(r'(href|src)="([^"]+)"', fix, html)
css = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; color: #1B1F2A; }
h1 { font-size: 20pt; border-bottom: 2px solid #2F5BB7; padding-bottom: 4px; }
h2 { font-size: 14pt; color: #2F5BB7; margin-top: 18px; page-break-after: avoid; }
h3 { font-size: 12pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #D5D2CC; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #EEF2FA; }
code { font-family: Menlo, monospace; font-size: 8.5pt; background: #F3F1EC; padding: 0 3px; border-radius: 3px; word-break: break-all; }
pre { background: #F3F1EC; padding: 8px; font-size: 8.5pt; white-space: pre-wrap; }
pre code { background: none; }
img { max-width: 100%; }
blockquote { color: #5B6170; border-left: 3px solid #D5D2CC; margin-left: 0; padding-left: 10px; }
a { color: #2F5BB7; text-decoration: none; }
"""
page = f'<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><style>{css}</style></head><body>{html}</body></html>'
tmp = out.with_suffix(".html"); tmp.write_text(page, encoding="utf-8")
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                f"--print-to-pdf={out}", tmp.as_uri()], check=True, capture_output=True, timeout=120)
tmp.unlink()
print(out, out.stat().st_size)
