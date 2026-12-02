"""Data contract cho file xuất của bệnh viện (bảng 1: tổng theo ngày) và hàm đọc file đó.

Mô tả đầy đủ và lý do từng quy tắc: docs/notes/11-hop-dong-du-lieu-benh-vien.md.
Mọi vi phạm được gom lại và báo MỘT lần (ContractError), không sửa âm thầm.

Quy tắc chính:
- Mỗi dòng = một ngày × một chế phẩm × một nhóm ABO × một nhóm Rh. Ngày không có hoạt động vẫn phải
  có dòng, ghi 0. Thiếu dòng là lỗi, không được hiểu là 0.
- Ô trống = KHÔNG BIẾT, khác 0. Ô trống được giữ là giá trị rỗng (NaN) để bước kiểm tra sau dừng lại.
- Số đếm là số túi (số nguyên ≥ 0). Không nhận số thập phân, số âm hay chữ ("NA", "-").
- Cột lạ bị từ chối, để không lọt thông tin ngoài hợp đồng (ví dụ mã bệnh nhân) vào pipeline.
- "Ngày" là ngày nghiệp vụ theo giờ chốt `day_cutoff_local` (giờ Việt Nam, UTC+7), bắt buộc khai báo.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

CONTRACT_VERSION = "0.1"
KEY = ["date", "product", "abo", "rh"]
PRODUCTS = {
    "RBC": "Khối hồng cầu",
    "WB": "Máu toàn phần",
    "FFP": "Huyết tương tươi đông lạnh",
    "CRYO": "Tủa lạnh",
    "PLT_APH": "Tiểu cầu gạn tách",
    "PLT_POOL": "Tiểu cầu pool",
}
ABO = ("O", "A", "B", "AB")
RH = ("POS", "NEG")
REQUIRED_COUNTS = ["issued", "returned"]
OPTIONAL_COUNTS = ["received_scheduled", "received_emergency", "discarded", "closing_stock"]
COLUMNS = KEY + REQUIRED_COUNTS + OPTIONAL_COUNTS
METADATA = {
    "contract_version": CONTRACT_VERSION,
    "day_cutoff_local": "HH:MM, giờ Việt Nam (UTC+7): ngày D = từ HH:MM ngày D đến HH:MM ngày D+1",
    "returns_booked_on": "return_date (ngày trả về kho) hoặc issue_date (ghi ngược về ngày xuất)",
    "count_unit": "bag (số túi)",
}
MEASURES = ("issued", "returned", "net")      # net = issued − returned


class ContractError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("File không đúng data contract:\n" + "\n".join(f"- {p}" for p in problems))


def _check_metadata(meta: dict | None) -> list[str]:
    meta = meta or {}
    problems = [f"thiếu metadata '{k}' ({v})" for k, v in METADATA.items() if k not in meta]
    if "contract_version" in meta and str(meta["contract_version"]) != CONTRACT_VERSION:
        problems.append(f"contract_version {meta['contract_version']!r}, code hỗ trợ {CONTRACT_VERSION!r}")
    if "day_cutoff_local" in meta and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(meta["day_cutoff_local"])):
        problems.append(f"day_cutoff_local {meta['day_cutoff_local']!r} không đúng dạng HH:MM")
    if "returns_booked_on" in meta and meta["returns_booked_on"] not in ("return_date", "issue_date"):
        problems.append(f"returns_booked_on {meta['returns_booked_on']!r} không hợp lệ")
    if "count_unit" in meta and meta["count_unit"] != "bag":
        problems.append(f"count_unit {meta['count_unit']!r}: code mới hỗ trợ 'bag'")
    return problems


def _examples(mask: pd.Series, raw: pd.DataFrame, col: str) -> str:
    rows = raw.index[mask][:3]
    return ", ".join(f"dòng {i + 2}: {raw.at[i, col]!r}" for i in rows)    # +2: dòng tiêu đề, đánh số từ 1


def read_export(path: str | Path, metadata: dict | None) -> tuple[pd.DataFrame, list[str]]:
    """Đọc và kiểm tra file CSV theo contract. Trả về (bảng đã đổi kiểu, ghi chú). Sai thì ContractError."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    raw.columns = [c.strip() for c in raw.columns]
    raw = raw.apply(lambda s: s.str.strip())
    problems = _check_metadata(metadata)

    missing = [c for c in KEY + REQUIRED_COUNTS if c not in raw.columns]
    unknown = [c for c in raw.columns if c not in COLUMNS]
    if missing:
        problems.append(f"thiếu cột bắt buộc {missing}")
    if unknown:
        problems.append(f"cột không có trong contract {unknown} (không nhận để tránh lọt thông tin ngoài hợp đồng)")
    if missing or unknown:
        raise ContractError(problems)

    out = pd.DataFrame(index=raw.index)
    bad_date = ~raw["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}")
    out["date"] = pd.to_datetime(raw["date"].where(~bad_date), format="%Y-%m-%d", errors="coerce")
    bad_date |= out["date"].isna()
    if bad_date.any():
        problems.append(f"{int(bad_date.sum())} ngày không đúng dạng YYYY-MM-DD ({_examples(bad_date, raw, 'date')})")
    for col, allowed in (("product", PRODUCTS), ("abo", ABO), ("rh", RH)):
        bad = ~raw[col].isin(list(allowed))
        if bad.any():
            problems.append(f"{int(bad.sum())} giá trị {col} không hợp lệ ({_examples(bad, raw, col)}); "
                            f"chỉ nhận {list(allowed)}")
        out[col] = raw[col]

    blanks = {}
    for col in [c for c in REQUIRED_COUNTS + OPTIONAL_COUNTS if c in raw.columns]:
        blank = raw[col] == ""
        bad = ~blank & ~raw[col].str.fullmatch(r"\d+")
        if bad.any():
            problems.append(f"{int(bad.sum())} giá trị {col} không phải số nguyên ≥ 0 hay ô trống "
                            f"({_examples(bad, raw, col)})")
        out[col] = pd.to_numeric(raw[col].where(~blank & ~bad), errors="coerce").astype(float)
        if blank.any():
            blanks[col] = int(blank.sum())

    dup = raw.duplicated(KEY, keep=False)
    if dup.any():
        problems.append(f"{int(dup.sum())} dòng trùng khóa {KEY} ({_examples(dup, raw, 'date')})")
    if problems:
        raise ContractError(problems)

    # Lưới đầy đủ: mỗi tổ hợp (chế phẩm, ABO, Rh) có trong file phải có đủ mọi ngày trong khoảng của file
    days = pd.date_range(out["date"].min(), out["date"].max(), freq="D")
    combos = out[["product", "abo", "rh"]].drop_duplicates()
    full = combos.merge(pd.DataFrame({"date": days}), how="cross")
    absent = full.merge(out[KEY], how="left", on=KEY, indicator=True).query("_merge == 'left_only'")
    if len(absent):
        ex = ", ".join(f"{r.date.date()} {r.product} {r.abo} {r.rh}" for r in absent.head(3).itertuples())
        raise ContractError([f"thiếu {len(absent)} dòng (ngày không có hoạt động phải ghi 0, không bỏ dòng): {ex}"])

    out = out.sort_values(KEY).reset_index(drop=True)
    notes = [f"Contract {CONTRACT_VERSION}: {len(out)} dòng, {days[0].date()} → {days[-1].date()}, "
             f"{len(combos)} tổ hợp chế phẩm × nhóm máu, giờ chốt ngày {metadata['day_cutoff_local']}, "
             f"trả về ghi theo {metadata['returns_booked_on']}.",
             "Ô trống (= không biết): " + (", ".join(f"{k} {v}" for k, v in blanks.items()) if blanks else "không có")]
    notes.append(_stock_identity_note(out))
    return out, notes


def _stock_identity_note(t: pd.DataFrame) -> str:
    """Tồn cuối hôm nay = tồn cuối hôm qua + nhận theo lịch + nhận khẩn + trả về − xuất − hủy.

    Chỉ CẢNH BÁO khi lệch: cách ghi sổ của bệnh viện có thể khác giả định này.
    """
    if not set(OPTIONAL_COUNTS) <= set(t.columns):
        return "Không kiểm được cân bằng tồn kho: file thiếu cột nhập / hủy / tồn."
    g = t.groupby(["product", "abo", "rh"], sort=False)
    expected = (g["closing_stock"].shift(1) + t["received_scheduled"] + t["received_emergency"]
                + t["returned"] - t["issued"] - t["discarded"])
    checkable = expected.notna() & t["closing_stock"].notna()
    bad = checkable & (expected != t["closing_stock"])
    return (f"Cân bằng tồn kho: kiểm được {int(checkable.sum())} dòng, lệch {int(bad.sum())} dòng"
            + (" (CẢNH BÁO: hỏi lại cách ghi sổ)" if bad.any() else "."))


def to_demand(table: pd.DataFrame, measure: str) -> pd.DataFrame:
    """Đổi sang dạng chuẩn (date, series, y) của pipeline.

    measure: issued | returned | net (= issued − returned, có thể ÂM trong một ngày).
    Chuỗi: `<chế phẩm>_<ABO>_<Rh>` và tổng `<chế phẩm>_ALL`. Tổng của một ngày là rỗng nếu có ô thành
    phần rỗng (không biết một phần thì không biết tổng).
    """
    if measure not in MEASURES:
        raise ValueError(f"measure phải là một trong {MEASURES}, nhận {measure!r} (target chưa được chốt: "
                         f"xem docs/notes/12-de-xuat-target-chu-ky-dat-mau.md)")
    y = table["issued"] - table["returned"] if measure == "net" else table[measure]
    t = table.assign(y=y)
    detail = t.assign(series=t["product"] + "_" + t["abo"] + "_" + t["rh"])[["date", "series", "y"]]
    total = (t.groupby(["date", "product"])["y"]
             .agg(lambda s: s.sum() if s.notna().all() else np.nan).reset_index())
    total["series"] = total["product"] + "_ALL"
    return pd.concat([detail, total[["date", "series", "y"]]], ignore_index=True)
