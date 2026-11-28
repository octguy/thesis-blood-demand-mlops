#!/usr/bin/env python3
"""Liệt kê các từ viết tắt / thuật ngữ tiếng Anh trong tài liệu mà CHƯA có trong bảng thuật ngữ.

Cách dùng (chạy từ thư mục gốc của repo):
    python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py               # quét mọi file .md trong docs/
    python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/notes/05-abc.md   # quét file cụ thể

Kết quả chỉ là DANH SÁCH ỨNG VIÊN (heuristic): cần người/Claude đọc lại và quyết định từ nào
thật sự là thuật ngữ cần giải thích. Từ nào cố ý không đưa vào bảng thì thêm vào IGNORE bên dưới.
"""
import re
import sys
from pathlib import Path

GLOSSARY = Path("docs/notes/00-thuat-ngu.md")
DOCS_DIR = Path("docs")

# Từ tiếng Anh thông dụng / tên riêng không cần giải thích. Bổ sung khi gặp báo động giả.
IGNORE = {
    "the", "and", "for", "with", "from", "that", "this", "into", "only", "not", "are", "you", "your",
    "what", "when", "how", "why", "who", "but", "all", "per", "via", "vs", "etc", "also", "more",
    "less", "than", "then", "very", "much", "most", "least", "both", "each", "any", "some", "same",
    "new", "old", "good", "bad", "best", "simple", "first", "last", "next", "now", "later",
    "true", "false", "yes", "none", "null", "pass", "fail", "done", "todo", "note",
    "chip", "huyen", "oreilly", "o'reilly", "google", "amazon", "facebook", "meta", "stanford",
    "canada", "canadian", "ghana", "taiwan", "england", "nhs", "uit", "ucl", "hamilton", "ontario",
    "hyndman", "athanasopoulos", "tibshirani", "guan", "motamedi", "twumasi", "shih", "rajendran",
    "fanoodi", "baumann", "goswami", "nagaraju", "vijaya", "he", "huệ",
    "designing", "machine", "learning", "systems", "principles", "practice", "forecasting",
    "journal", "proceedings", "review", "reviews", "international", "medicine", "biology",
    "healthcare", "engineering", "computers", "transfusion", "blood", "services", "foundation",
    "study", "hospital", "general", "tema", "data", "made", "zoomcamp", "datatalksclub",
    "pdf", "html", "md", "png", "http", "https", "www", "com", "org", "gov", "edu", "pmc",
    "readme", "docs", "notes", "meetings", "references", "src", "configs", "tests", "report",
    "slides", "notebooks", "models", "raw", "interim", "processed", "external",
    "python", "linux", "macos", "windows", "chatgpt", "excel", "word",
    "covid", "pasteur", "otexts", "fpppy", "madewithml", "reilly", "it",
    # Từ tiếng Việt không dấu (viết toàn chữ ASCII) và viết tắt tiếng Việt thông dụng
    "giai", "dung", "doanh", "thao", "ngang", "ban", "con", "tin", "hai", "ba", "bao", "cho", "cao",
    "tai", "sau", "theo", "trong", "ngoai", "nhanh", "chung", "hang", "mang", "tham", "khao",
    "start", "text", "cited", "meeting", "video", "forecasts", "model_version", "t+h",
    "ts", "ths", "tb", "tp", "hcm", "tphcm", "cntt", "vn",
}

# Lấy trọn từ kể cả chữ có dấu, để "thuyết" không bị cắt thành "thuy"
WORD = re.compile(r"[^\W\d_][\w+\-]*[\w+]|[^\W\d_]")


def strip_noise(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)          # code block
    text = re.sub(r"`[^`]*`", " ", text)                        # inline code
    text = re.sub(r"\]\([^)]*\)", "]", text)                    # link target
    text = re.sub(r"https?://\S+", " ", text)                   # URL
    text = re.sub(r"<[^>]+>", " ", text)                        # HTML tag
    text = re.sub(r"\[\d{2}[-\w]*\]", " ", text)                # tên file trong link: [04-quy-trinh-...]
    text = re.sub(r"\b\d{2}-[\w-]+", " ", text)                  # tên file: 01-tom-tat-sach...
    return text


def is_ascii_word(w: str) -> bool:
    return all(ord(c) < 128 for c in w)


def candidates(text: str) -> dict:
    found = {}
    for m in WORD.finditer(strip_noise(text)):
        w = m.group(0).strip("-+")
        if not w or not is_ascii_word(w) or w.isdigit():
            continue
        low = w.lower()
        if low in IGNORE:
            continue
        is_abbrev = sum(c.isupper() for c in w) >= 2          # MAE, PSI, CI/CD, LightGBM
        is_term = len(w) >= 4                                  # drift, pipeline, rollback...
        if is_abbrev or is_term:
            found[low] = found.get(low, 0) + 1
    return found


def in_glossary(w: str, glossary: str) -> bool:
    forms = {w}
    if w.endswith("s") and len(w) >= 4:
        forms.add(w[:-1])                                      # labels -> label
    return any(re.search(rf"(?<![a-z0-9]){re.escape(f)}(?![a-z0-9])", glossary) for f in forms)


def main() -> int:
    if not GLOSSARY.exists():
        print(f"Không tìm thấy {GLOSSARY}. Hãy chạy từ thư mục gốc của repo.")
        return 2
    glossary = GLOSSARY.read_text(encoding="utf-8").lower()
    targets = [Path(p) for p in sys.argv[1:]] or sorted(DOCS_DIR.rglob("*.md"))
    targets = [p for p in targets if p.resolve() != GLOSSARY.resolve()]

    total = 0
    for path in targets:
        found = candidates(path.read_text(encoding="utf-8"))
        missing = sorted((w for w in found if not in_glossary(w, glossary)),
                         key=lambda w: (-found[w], w))
        if missing:
            total += len(missing)
            print(f"\n## {path}  ({len(missing)} ứng viên)")
            print(", ".join(f"{w}×{found[w]}" if found[w] > 1 else w for w in missing))
    print(f"\nTổng: {total} ứng viên chưa có trong {GLOSSARY}." if total else "\nKhông có ứng viên nào bị thiếu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
