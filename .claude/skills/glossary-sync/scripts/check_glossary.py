#!/usr/bin/env python3
"""Kiểm tra phần "📖 Thuật ngữ trong tài liệu này" ở đầu mỗi tài liệu trong docs/.

Mỗi tài liệu chỉ giải thích từ MỚI. Một từ coi là "đã giải thích" nếu nằm trong phần thuật ngữ
của chính tài liệu đó hoặc của một tài liệu đứng TRƯỚC nó theo thứ tự đọc
(docs/notes/ theo tên file, rồi docs/meetings/, rồi các file .md nằm thẳng trong docs/).

Script báo 2 loại:
  - Ứng viên còn thiếu: từ viết tắt / tiếng Anh dùng trong tài liệu nhưng chưa được giải thích ở đâu.
  - Lặp lại: từ trong phần thuật ngữ của tài liệu này đã được giải thích ở tài liệu trước → nên xóa.

Cách dùng (chạy từ thư mục gốc của repo):
    python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py                      # mọi tài liệu
    python3 -I .claude/skills/glossary-sync/scripts/check_glossary.py docs/notes/05-abc.md  # một tài liệu

Kết quả chỉ là gợi ý theo heuristic, cần đọc lại để quyết định. Từ cố ý bỏ qua thì thêm vào IGNORE.
"""
import re
import sys
from pathlib import Path

SECTION_TITLE = "## 📖 Thuật ngữ trong tài liệu này"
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
    "hyndman", "gibbs", "romano", "siddiqi", "athanasopoulos", "tibshirani", "guan", "motamedi", "twumasi", "shih", "rajendran",
    "fanoodi", "baumann", "goswami", "nagaraju", "vijaya", "he", "huệ",
    "designing", "machine", "learning", "systems", "principles", "practice", "forecasting",
    "journal", "proceedings", "review", "reviews", "international", "medicine", "biology",
    "healthcare", "engineering", "computers", "transfusion", "blood", "services", "foundation",
    "study", "hospital", "general", "tema", "data", "made", "zoomcamp", "datatalksclub",
    "pdf", "html", "md", "png", "http", "https", "www", "com", "org", "gov", "edu", "pmc",
    "readme", "docs", "notes", "meetings", "references", "src", "configs", "tests", "report", "reports",
    "slides", "notebooks", "models", "raw", "interim", "processed", "external",
    "python", "linux", "macos", "windows", "chatgpt", "excel", "word",
    "covid", "pasteur", "otexts", "fpppy", "madewithml", "reilly", "it",
    "malaysia", "moh-malaysia", "data-darah-public", "bloodbank-ai", "aachen", "mcmaster", "powerpoint",
    "bang", "covid-19", "hari", "raya",
    # Tên riêng, nhãn giao diện và đoạn văn mẫu tiếng Anh trong hướng dẫn MIMIC-IV
    "beth", "israel", "deaconess", "boston", "claude", "citiprogram", "vnu-hcm", "university",
    "conflicts", "interest", "specimens", "independent", "learner", "courses", "settings", "register",
    "view", "print", "view-print-share", "here", "submit", "citation", "form", "packed", "student",
    "undergraduate", "thesis", "supervision", "working", "daily", "aggregate", "de-identified",
    "events", "develop", "evaluate", "plan", "will", "used", "shared",
    "collaborators", "jmir", "mdpi", "thuy",
    "madhya", "pradesh", "southampton", "analytics", "prescriptive", "procurement",
    "blood-transfusion-analysis", "pmc7079144", "quen", "ujjain", "chen", "georgia", "liang", "wang", "yusen", "monday", "mong",
    # Từ tiếng Việt không dấu (viết toàn chữ ASCII) và viết tắt tiếng Việt thông dụng
    "giai", "dung", "doanh", "thao", "ngang", "ban", "con", "tin", "hai", "ba", "bao", "cho", "cao",
    "tai", "sau", "theo", "trong", "ngoai", "nhanh", "chung", "hang", "mang", "tham", "khao",
    "start", "text", "cited", "meeting", "video", "forecasts", "model_version", "t+h",
    "sung", "ts", "ths", "tb", "tp", "hcm", "tphcm", "cntt", "vn",
    "loan", "thai", "thua", "tq", "cn", "nghe",
    # Tên tác giả, nơi chốn, chữ trong tên bài báo và mã định danh ở tài liệu 13
    "shiraz", "iran", "nandi", "roberts", "birmingham", "sarvestani", "schilling", "usd",
    "bertsimas", "kallus", "oroojlooyjadid", "snyder", "chiang", "down", "heddle", "bayati",
    "edalat", "hatam", "seif", "kasraian", "sharifi", "lari", "gombar", "krishnan", "narasimhan",
    "pham", "scott", "tian", "zemek", "rickmann", "hutschenreuter", "spreckelsen", "zhang", "uestc",
    "algorithms", "applied", "applying", "approaches", "comparison", "different", "informatics",
    "involving", "methods", "method", "modeling", "paradigm", "platelet", "predictive", "reduction",
    "scientific", "society", "statistical", "supply", "tertiary", "total", "usage", "using",
    "weekly", "regional", "center", "deep-learning", "minimize", "healthc", "inform", "ijforecast",
    "e29978", "s41598-022-26461-y", "pmc5664553", "pmc6766103", "pmc8848235", "pmc9767396",
    "pmc11037532", "maxtemp", "mintemp", "randomforest", "assumptions", "transplant",
    # Tên riêng (cơ sở, ngày lễ, nơi chốn) ở tài liệu 14
    "pusat", "darah", "negara", "aidilfitri", "al-fitr", "ramadan", "bengal", "chay", "puasa", "qurban", "kkmnow", "open",
    # Tên tác giả, nơi chốn, chữ trong tên bài báo và mã định danh ở tài liệu 15
    "elmachtoub", "grigas", "abolghasemi", "farrington", "abouee-mehrizi", "maynard", "turkulainen",
    "mirjalili", "sarhangian", "oliveira", "reis", "abbasi", "hosseinifard", "alimam", "utley",
    "wong", "arvas", "janssen", "wemelsfelder", "evans", "stanworth", "blake", "kopach", "quinn",
    "fischer", "ayer", "belien", "jagannathan", "jahantigh", "malmir", "kort", "mandi", "nahmias",
    "perakis", "pierskalla", "prastacos", "roach", "rudin", "vahn", "sadana", "thiele", "zhou",
    "goodfellow", "wooldridge", "larry", "lawrence", "london", "suzhou", "zahedan", "uclh", "sanquin",
    "finnish", "college", "indian", "hematol", "transfus", "mnsc", "pmc12215892", "pmc9325496",
    "pentaho", "imdb", "rotten", "tomatoes", "dvd", "blu-ray", "link", "science", "smart",
    "approximate", "autonomous", "chain", "clinical", "dynamic", "factors", "happy", "influence",
    "inventory-management", "many", "returns", "banks", "classes", "collection", "emergency",
    "heterogeneous", "issuing", "linear", "making", "optimal", "optimization", "policies",
    "quantitative", "reducing", "replenishment", "satisficing", "service", "support", "through",
    "uncertainty", "unreliable", "waste",
    "paulo", "toronto", "utoronto", "scholaris", "data-driven", "donations", "modelling",
    "perspectives", "studies", "worldwide", "pmc9673854",
    "approach", "china", "determine", "quantities", "west", "barty", "chengdu", "ninh", "pmc7900290",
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


def reading_order() -> list:
    return (sorted(Path("docs/notes").glob("*.md")) + sorted(Path("docs/meetings").glob("*.md"))
            + sorted(Path("docs").glob("*.md")))


def glossary_section(text: str) -> str:
    """Phần thuật ngữ ở đầu tài liệu (từ tiêu đề 📖 đến dòng --- kế tiếp)."""
    s = text.find(SECTION_TITLE)
    if s < 0:
        return ""
    e = text.find("\n---\n", s)
    return text[s:e if e > 0 else len(text)]


def section_terms(section: str) -> list:
    rows = [l for l in section.splitlines() if l.startswith("|") and not l.startswith("|---")]
    terms = [l.split("|")[1].strip() for l in rows]
    return [t for t in terms if t not in ("Thuật ngữ", "Công cụ")]


def main() -> int:
    order = reading_order()
    if not order:
        print("Không tìm thấy tài liệu trong docs/. Hãy chạy từ thư mục gốc của repo.")
        return 2
    index = {p.resolve(): i for i, p in enumerate(order)}
    sections = [glossary_section(p.read_text(encoding="utf-8")) for p in order]
    targets = [Path(p) for p in sys.argv[1:]] or order

    total = 0
    for path in targets:
        text = path.read_text(encoding="utf-8")
        i = index.get(path.resolve(), len(order))
        own = glossary_section(text)
        earlier = "\n".join(sections[:i]).lower()
        known = earlier + "\n" + own.lower()

        found = candidates(text.replace(own, ""))
        missing = sorted((w for w in found if not in_glossary(w, known)), key=lambda w: (-found[w], w))
        repeated = [t for t in section_terms(own) if f"| {t.lower()} |" in earlier]

        if not own:
            print(f"\n## {path}\n⚠️  Chưa có phần '{SECTION_TITLE[3:]}' ở đầu tài liệu.")
        if missing or repeated:
            print(f"\n## {path}")
            if missing:
                total += len(missing)
                print(f"Còn thiếu ({len(missing)}): " + ", ".join(f"{w}×{found[w]}" if found[w] > 1 else w for w in missing))
            if repeated:
                total += len(repeated)
                print(f"Lặp lại từ tài liệu trước ({len(repeated)}): " + ", ".join(repeated))
    print(f"\nTổng: {total} vấn đề." if total else "\nKhông có vấn đề nào.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
