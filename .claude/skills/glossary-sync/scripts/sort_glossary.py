#!/usr/bin/env python3
"""Sắp xếp A–Z các bảng trong phần "📖 Thuật ngữ trong tài liệu này" ở đầu tài liệu.

- Chỉ đổi thứ tự dòng bên trong từng bảng của phần thuật ngữ; phần còn lại của tài liệu giữ nguyên.
- Khóa sắp xếp bỏ dấu tiếng Việt (Ẩn → An, đ → d) và bỏ ký tự định dạng (**, `, @).
- Thuật ngữ trùng trong cùng một tài liệu thì in cảnh báo để gộp tay.

Cách dùng (từ thư mục gốc repo):
    python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py                       # mọi tài liệu trong docs/
    python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py docs/notes/05-abc.md  # một tài liệu
    thêm --check để chỉ báo, không sửa
"""
import sys
import unicodedata
from pathlib import Path

SECTION_TITLE = "## 📖 Thuật ngữ trong tài liệu này"


def sort_key(row: str) -> str:
    term = row.split("|")[1].strip().replace("đ", "d").replace("Đ", "D")
    term = "".join(c for c in unicodedata.normalize("NFD", term) if unicodedata.category(c) != "Mn")
    return term.strip("*`@ ").lower()


def sort_section(lines: list) -> tuple:
    out, i, changed, dupes = [], 0, 0, []
    while i < len(lines):
        out.append(lines[i])
        if lines[i].startswith("|") and i + 1 < len(lines) and lines[i + 1].startswith("|---"):
            out.append(lines[i + 1])
            j = i + 2
            body = []
            while j < len(lines) and lines[j].startswith("|"):
                body.append(lines[j])
                j += 1
            ordered = sorted(body, key=sort_key)
            changed += sum(a != b for a, b in zip(body, ordered))
            keys = [sort_key(r) for r in ordered]
            dupes += [k for n, k in enumerate(keys) if n and keys[n - 1] == k]
            out.extend(ordered)
            i = j
            continue
        i += 1
    return out, changed, dupes


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--check"]
    check_only = "--check" in sys.argv
    targets = [Path(a) for a in args] or sorted(Path("docs").rglob("*.md"))
    bad = 0
    for path in targets:
        text = path.read_text(encoding="utf-8")
        s = text.find(SECTION_TITLE)
        if s < 0:
            continue
        e = text.find("\n---\n", s)
        e = e if e > 0 else len(text)
        lines, changed, dupes = sort_section(text[s:e].split("\n"))
        for k in dupes:
            print(f"⚠️  {path}: trùng thuật ngữ '{k}', cần gộp tay")
        if changed:
            bad += 1
            print(f"{path}: {changed} dòng {'đang sai thứ tự' if check_only else 'đã được sắp xếp lại'}")
            if not check_only:
                path.write_text(text[:s] + "\n".join(lines) + text[e:], encoding="utf-8")
    if not bad:
        print("Tất cả bảng thuật ngữ đã đúng thứ tự A–Z.")
    return 1 if (check_only and bad) else 0


if __name__ == "__main__":
    sys.exit(main())
