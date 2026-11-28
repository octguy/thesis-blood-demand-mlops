#!/usr/bin/env python3
"""Sắp xếp lại các dòng trong MỖI bảng của docs/notes/00-thuat-ngu.md theo thứ tự A–Z.

- Chỉ đổi thứ tự dòng bên trong từng bảng; tiêu đề, mục lục, đoạn văn giữ nguyên.
- Khóa sắp xếp bỏ dấu tiếng Việt (Ẩn → An, đ → d) và bỏ ký tự định dạng (**, `, @).
- Trùng khóa (cùng tên thuật ngữ) thì in cảnh báo để gộp tay.

Cách dùng (từ thư mục gốc repo):
    python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py          # sửa file
    python3 -I .claude/skills/glossary-sync/scripts/sort_glossary.py --check  # chỉ báo, không sửa
"""
import sys
import unicodedata
from pathlib import Path

GLOSSARY = Path("docs/notes/00-thuat-ngu.md")


def sort_key(row: str) -> str:
    term = row.split("|")[1].strip()
    term = term.replace("đ", "d").replace("Đ", "D")
    term = "".join(c for c in unicodedata.normalize("NFD", term) if unicodedata.category(c) != "Mn")
    return term.strip("*`@ ").lower()


def main() -> int:
    check_only = "--check" in sys.argv
    lines = GLOSSARY.read_text(encoding="utf-8").split("\n")
    out, i, changed, dupes = [], 0, 0, []
    while i < len(lines):
        out.append(lines[i])
        # Dòng header bảng + dòng |---| → các dòng sau là thân bảng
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
    for k in dupes:
        print(f"⚠️  Trùng thuật ngữ, cần gộp tay: {k}")
    if check_only:
        print(f"{changed} dòng đang sai thứ tự." if changed else "Tất cả bảng đã đúng thứ tự A–Z.")
        return 1 if changed or dupes else 0
    GLOSSARY.write_text("\n".join(out), encoding="utf-8")
    print(f"Đã sắp xếp lại {changed} dòng." if changed else "Tất cả bảng đã đúng thứ tự A–Z.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
