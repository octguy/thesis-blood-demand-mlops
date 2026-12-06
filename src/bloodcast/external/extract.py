"""Trích số liệu từ văn bản bài báo bằng quy tắc (regex), KHÔNG dùng LLM.

Mỗi con số trích ra đều giữ: link bài, ngày đăng, câu chứa con số, loại số liệu. Nhờ vậy có thể
kiểm tra lại từng con số bằng tay (đo precision) trước khi dùng.

Sốt xuất huyết TP.HCM:
- weekly:      số ca trong một tuần ("tuần 30 ghi nhận 995 ca")
- cumulative:  số ca cộng dồn từ đầu năm ("lũy kế ... 23.481 ca")
Tai nạn giao thông TP.HCM:
- số vụ, số người chết, số người bị thương, theo tháng hoặc cộng dồn nhiều tháng.

Quy tắc bảo thủ: câu phải nhắc TP.HCM, hoặc bài có TP.HCM trong tiêu đề và câu không nhắc phạm vi
khác (cả nước, phía Nam...). Số đứng cạnh "tử vong / nặng / nhập viện" không tính là số ca.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import pandas as pd

from .topics import normalize

NUM = r"(\d{1,3}(?:\.\d{3})+|\d+)"
SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZĐÀ-Ỹ\"“(])")
HCMC = [normalize(x) for x in ["TP.HCM", "TPHCM", "TP HCM", "thành phố Hồ Chí Minh", "Hồ Chí Minh", "thành phố"]]
OTHER_SCOPE = [normalize(x) for x in ["cả nước", "toàn quốc", "phía Nam", "miền Nam", "các tỉnh", "khu vực",
                                      "Hà Nội", "Đồng Nai", "Bình Dương", "Long An", "Cần Thơ", "Đà Nẵng",
                                      # số của một quận / huyện / phường, không phải toàn thành phố
                                      "quận", "huyện", "phường", "xã", "H.", "Q.", "P.", "TP Thủ Đức"]]
CUMULATIVE = [normalize(x) for x in ["cộng dồn", "lũy kế", "luỹ kế", "tích lũy", "từ đầu năm", "đầu năm đến nay",
                                     "tổng cộng", "tính chung", "tính đến", "tính tới", "tuần đầu năm", "tháng đầu năm", "tháng qua"]]
NOT_CASES = [normalize(x) for x in ["tử vong", "nặng", "nhập viện", "nội trú", "điều trị", "cấp cứu", "chết",
                                    "vi phạm", "xử phạt", "chuyển đến", "tỉnh khác", "ổ dịch"]]
# Tên cơ quan có chữ TP.HCM nhưng không nói về phạm vi TP.HCM
INSTITUTIONS = [normalize(x) for x in ["Viện Pasteur TP.HCM", "Viện Pasteur TP HCM", "Viện Pasteur Thành phố Hồ Chí Minh"]]


def _int(s: str) -> int:
    return int(s.replace(".", ""))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(text.replace("\n", ". ")) if s.strip()]


def _published(rec: dict) -> datetime | None:
    for key in ("published", "index_published"):
        v = rec.get(key)
        if v:
            t = pd.to_datetime(str(v)[:19], errors="coerce")
            if not pd.isna(t):
                return t.to_pydatetime()
    return None


def _in_scope(sent_n: str, title_n: str) -> bool:
    """Câu nói về TP.HCM: có nhắc TP.HCM (không tính tên cơ quan như Viện Pasteur TP.HCM) và không nhắc
    phạm vi khác (cả nước, phía Nam, tỉnh khác); hoặc bài có TP.HCM trong tiêu đề và câu không nhắc phạm vi khác."""
    for inst in INSTITUTIONS:
        sent_n = sent_n.replace(inst, " ")
    if any(o in sent_n for o in OTHER_SCOPE):
        return False
    return any(h in sent_n for h in HCMC[:5]) or any(h in title_n for h in HCMC[:5])


def extract_dengue(records: list[dict]) -> pd.DataFrame:
    rows = []
    for rec in records:
        pub = _published(rec)
        title_n = normalize(rec.get("title", ""))
        for sent in _sentences(rec.get("text", "")):
            sn = normalize(sent)
            if " sot xuat huyet " not in sn and " sxh " not in sn:
                continue
            if not _in_scope(sn, title_n):
                continue
            weeks = [(w.start(), int(w.group(1))) for w in re.finditer(r"tuần (?:thứ )?(\d{1,2})", sent)]
            for m in re.finditer(NUM + r"\s*(ca|trường hợp|bệnh nhân)", sent):
                before = normalize(sent[max(0, m.start() - 40):m.start()])
                before_long = normalize(sent[max(0, m.start() - 90):m.start()])
                after = normalize(sent[m.end():m.end() + 25])
                after_long = normalize(sent[m.end():m.end() + 45])
                if any(w in after or w in before[-15:] for w in NOT_CASES):
                    continue
                if " tu vong " in before_long or " chet " in before_long:          # "tổng số ca tử vong ... là 18 ca"
                    continue
                if re.search(r"(tang|giam|hon|chenh lech)\s*$", before.rstrip()) and (" so voi " in after_long or "%" in sent[m.end():m.end() + 15]):
                    continue                                                         # mức tăng/giảm, không phải số ca
                if " cung ky " in before[-30:] or re.search(r"\(\s*$", sent[:m.start()]) and " cung ky " in before_long:
                    continue                                                         # số của năm trước để so sánh
                if any(x in before_long[-70:] for x in (" tay chan mieng ", " soi ", " covid ", " cum ")):
                    continue                                                         # số của bệnh khác trong cùng câu
                if " trung binh " in before[-30:]:
                    continue                                                         # "trung bình 4 tuần trước là 467 ca"
                if re.match(r"\s*%", sent[m.end(1):m.end(1) + 2]):
                    continue
                if re.search(r"%\s*\(\s*$", sent[:m.start()]):
                    continue                                                         # "tăng 159,4% (9.548 ca)"
                week = min(weeks, key=lambda w: abs(w[0] - m.start()))[1] if weeks else None
                value = _int(m.group(1))
                if value < 5:                              # "1 ca" thường là ca bệnh cụ thể, không phải thống kê
                    continue
                window = normalize(sent[max(0, m.start() - 120):m.end() + 20])
                kind = "cumulative" if any(c in window for c in CUMULATIVE) else ("weekly" if " tuan " in sn else "unclear")
                rows.append({"url": rec["url"], "site": rec.get("site"), "published": pub, "kind": kind,
                             "value": value, "week_in_text": week,
                             "sentence": sent[:300]})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Số cộng dồn thường nằm ở câu khác với câu nêu số tuần: dùng số tuần đầu tiên nhắc trong cùng bài.
    first_week = df.dropna(subset=["week_in_text"]).groupby("url")["week_in_text"].first()
    df["week_in_text"] = df["week_in_text"].fillna(df["url"].map(first_week))
    return _assign_week(df)


def _assign_week(df: pd.DataFrame) -> pd.DataFrame:
    """Gán năm và tuần báo cáo (ISO). Có số tuần trong câu thì dùng; không có thì lấy tuần ngay trước
    ngày đăng bài (giả định báo đưa số liệu tuần vừa qua) và đánh dấu week_source = 'assumed'."""
    years, weeks, src = [], [], []
    for pub, wk in zip(df["published"], df["week_in_text"]):
        if pub is None or pd.isna(pub):
            years.append(None); weeks.append(None); src.append(None)
            continue
        iso = pub.isocalendar()
        if wk and 1 <= wk <= 53:
            year = iso.year - 1 if wk > iso.week + 4 else iso.year      # đầu năm nhắc tuần 52 năm trước
            years.append(year); weeks.append(int(wk)); src.append("text")
        else:
            prev = (pub - timedelta(days=7)).isocalendar()
            years.append(prev.year); weeks.append(prev.week); src.append("assumed")
    return df.assign(report_year=years, report_week=weeks, week_source=src)


def extract_traffic(records: list[dict]) -> pd.DataFrame:
    rows = []
    for rec in records:
        pub = _published(rec)
        title_n = normalize(rec.get("title", ""))
        for sent in _sentences(rec.get("text", "")):
            sn = normalize(sent)
            if " tai nan giao thong " not in sn or not _in_scope(sn, title_n):
                continue
            cases = re.search(NUM + r"\s*vụ", sent)
            deaths = re.search(r"(?:làm\s+)?(?:chết|tử vong)\s+" + NUM + r"\s*người|" + NUM + r"\s*người\s*(?:chết|tử vong)", sent)
            injured = re.search(r"bị thương\s+" + NUM + r"\s*người|" + NUM + r"\s*người\s*bị thương", sent)
            if not cases and not deaths:
                continue
            months = re.search(r"(\d{1,2})\s*tháng\s*(?:đầu năm|qua|năm)", sent)
            month = re.search(r"tháng\s*(\d{1,2})(?:\s*/\s*(\d{4}))?", sent)
            def first(m):
                """Bỏ số là mức tăng/giảm ("giảm 11 vụ", "giảm 1 người chết")."""
                if not m or re.search(r"(tăng|giảm)\s*$", sent[max(0, m.start() - 8):m.start()]):
                    return None
                return _int(next(g for g in m.groups() if g))
            if first(cases) is None and first(deaths) is None:
                continue
            rows.append({"url": rec["url"], "site": rec.get("site"), "published": pub,
                         "period": "cumulative_months" if months else ("month" if month else "unclear"),
                         "n_months": int(months.group(1)) if months else None,
                         "month_in_text": int(month.group(1)) if month and not months else None,
                         "cases": first(cases), "deaths": first(deaths), "injured": first(injured),
                         "sentence": sent[:300]})
    return pd.DataFrame(rows)
