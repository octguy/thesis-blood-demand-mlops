"""Data contract cho nhật ký cấp phát máu của bệnh viện (đã ẩn danh tại nguồn) và hàm đọc file đó.

Mô tả đầy đủ và lý do từng quy tắc: docs/notes/11-hop-dong-du-lieu-benh-vien.md.
Mọi vi phạm được gom lại và báo MỘT lần (ContractError), không sửa âm thầm.

Đầu vào là NHẬT KÝ: mỗi dòng là một lần cấp phát (ISSUE) hoặc một lần trả về kho (RETURN), có thời điểm.
Số xuất và số trả theo ngày do code tính ra (daily_counts), không nhận bảng tổng từ bệnh viện.

Quy tắc chính:
- Mỗi dòng là một túi (row_unit: bag) hoặc có cột quantity là số nguyên ≥ 1 (row_unit: quantity): khai báo.
- Ô quantity trống = KHÔNG BIẾT: ngày đó của nhóm máu đó thành "không biết", khác 0.
- File phủ đủ các ngày từ coverage_start đến coverage_end (khai báo): ngày không có dòng nào thì là 0.
  Sự kiện nằm ngoài khoảng đó là lỗi.
- "Ngày" là ngày nghiệp vụ theo giờ chốt `day_cutoff_local` (giờ Việt Nam), bắt buộc khai báo.
- Cột lạ bị từ chối (kể cả mã bệnh nhân / mã yêu cầu đã ẩn danh: chưa quyết, xem tài liệu 11 mục 4).

Từ 0.3 (theo hình dạng sổ viết tay, tài liệu 17): nhóm máu và túi trả về là TÙY CHỌN, phải khai báo.
- has_abo: false → không có cột abo/rh; chỉ dự báo được theo chế phẩm (`<chế phẩm>_ALL`).
- has_returns: false → cột event_type không bắt buộc (mọi dòng là ISSUE), không cần returns_booked_on.
- Ô còn dấu ditto ("//", nghĩa là "như dòng trên") là lỗi: phải thay bằng giá trị dòng trên khi chép sổ.
File 0.2 vẫn đọc được (coi như has_abo và has_returns đều true).

Bảng tổng theo ngày (0.4, read_daily): dùng khi bệnh viện chỉ có bảng tổng in sẵn, không có nhật ký từng lần cấp phát.
Mỗi dòng một ngày có ghi ngày, mỗi cột một chế phẩm. Khác nhật ký ở chỗ ngày không có dòng là KHÔNG BIẾT, không phải 0.
Những gì bảng tổng không cho biết phải khai báo, không suy ra: giờ chốt ngày (được ghi `unknown`), số trong bảng là
số xuất hay số ròng. Cột có trong file mà không dùng phải được kể tên, cột lạ bị từ chối.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

CONTRACT_VERSION = "0.3"
SUPPORTED_VERSIONS = ("0.2", "0.3")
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
EVENT_TYPES = ("ISSUE", "RETURN")
GROUP = ["product", "abo", "rh"]
BASE_COLUMNS = [
    "event_time",
    "event_type",
] + GROUP  # + "quantity" khi row_unit = quantity
BOOK_COLUMNS = ["event_time", "product"]  # tối thiểu (has_abo, has_returns đều false)
UNKNOWN_GROUP = "UNK"  # abo/rh khi file không ghi nhóm máu
DITTO = re.compile(r"^\s*(//|〃|\"|'')\s*$")
METADATA = {
    "contract_version": CONTRACT_VERSION,
    "day_cutoff_local": "HH:MM, giờ Việt Nam: ngày D = từ HH:MM ngày D đến HH:MM ngày D+1",
    "returns_booked_on": "return_date (thời điểm trả về kho) hoặc issue_date (ghi theo lần cấp phát gốc)",
    "row_unit": "bag (mỗi dòng một túi) hoặc quantity (có cột quantity, số nguyên ≥ 1)",
    "coverage_start": "YYYY-MM-DD, ngày nghiệp vụ đầu tiên file phủ đủ",
    "coverage_end": "YYYY-MM-DD, ngày nghiệp vụ cuối cùng file phủ đủ",
    "has_abo": "true/false (từ 0.3): file có cột abo và rh không",
    "has_returns": "true/false (từ 0.3): file có ghi túi trả về (event_type RETURN) không",
}
DAILY_VERSION = "0.4"
UNCONFIRMED = "unknown"
DAILY_METADATA = {
    "contract_version": DAILY_VERSION,
    "layout": "daily_totals",
    "counts": "issued (số xuất) hoặc net (xuất trừ trả): số trong bảng là gì",
    "day_cutoff_local": f"HH:MM giờ Việt Nam, hoặc {UNCONFIRMED} nếu bệnh viện chưa xác nhận",
    "coverage_start": "YYYY-MM-DD, ngày đầu tiên của bảng",
    "coverage_end": "YYYY-MM-DD, ngày cuối cùng của bảng",
    "columns": "{tên cột: mã chế phẩm trong PRODUCTS}",
    "not_used": "danh sách cột có trong file nhưng không dùng",
}
MEASURES = ("issued", "returned", "net")  # net = issued − returned
_UNKNOWN = -1.0  # đánh dấu tạm "không biết" khi gộp, đổi lại thành NaN ở cuối


class ContractError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(
            "File không đúng data contract:\n" + "\n".join(f"- {p}" for p in problems)
        )


def product_name(settings: dict) -> str:
    """Short product name on the forecast and entry pages, from the same display settings."""
    label = (settings.get("display") or {}).get("series_label")
    target = settings.get("target_series") or ""
    if label:
        return label.removesuffix(" (tổng cấp cứu + thường)")
    return "tiểu cầu" if target == "platelet_total" else PRODUCTS.get(target.removesuffix("_ALL"), "máu").lower()


def _date(value) -> pd.Timestamp | None:
    s = str(value)
    return (
        pd.Timestamp(s)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s)
        and not pd.isna(pd.to_datetime(s, errors="coerce"))
        else None
    )


def flags(meta: dict) -> tuple[bool, bool]:
    """(has_abo, has_returns). Contract 0.2 luôn có cả hai."""
    if str(meta.get("contract_version")) == "0.2":
        return True, True
    return meta.get("has_abo") is True, meta.get("has_returns") is True


def _required_metadata(meta: dict) -> dict:
    keys = dict(METADATA)
    if str(meta.get("contract_version")) == "0.2":
        keys.pop("has_abo"), keys.pop("has_returns")
    elif meta.get("has_returns") is False:
        keys.pop("returns_booked_on")
    return keys


def _check_metadata(meta: dict | None) -> list[str]:
    meta = meta or {}
    problems = [
        f"thiếu metadata '{k}' ({v})"
        for k, v in _required_metadata(meta).items()
        if k not in meta
    ]
    if (
        "contract_version" in meta
        and str(meta["contract_version"]) not in SUPPORTED_VERSIONS
    ):
        problems.append(
            f"contract_version {meta['contract_version']!r}, code hỗ trợ {list(SUPPORTED_VERSIONS)}"
        )

    for k in ("has_abo", "has_returns"):
        if k in meta and not isinstance(meta[k], bool):
            problems.append(f"{k} {meta[k]!r} phải là true hoặc false")
    if "day_cutoff_local" in meta and not re.fullmatch(
        r"([01]\d|2[0-3]):[0-5]\d", str(meta["day_cutoff_local"])
    ):
        problems.append(
            f"day_cutoff_local {meta['day_cutoff_local']!r} không đúng dạng HH:MM"
        )

    if meta.get("returns_booked_on") is not None and meta["returns_booked_on"] not in (
        "return_date",
        "issue_date",
    ):
        problems.append(f"returns_booked_on {meta['returns_booked_on']!r} không hợp lệ")
    if "row_unit" in meta and meta["row_unit"] not in ("bag", "quantity"):
        problems.append(f"row_unit {meta['row_unit']!r} không hợp lệ")

    start, end = (
        _date(meta[k]) if k in meta else None
        for k in ("coverage_start", "coverage_end")
    )
    for k, v in (("coverage_start", start), ("coverage_end", end)):
        if k in meta and v is None:
            problems.append(f"{k} {meta[k]!r} không đúng dạng YYYY-MM-DD")
    if start is not None and end is not None and end < start:
        problems.append("coverage_end trước coverage_start")
    return problems


def _examples(mask: pd.Series, raw: pd.DataFrame, col: str) -> str:
    rows = raw.index[mask][:3]
    return ", ".join(
        f"dòng {i + 2}: {raw.at[i, col]!r}" for i in rows
    )  # +2: dòng tiêu đề, đánh số từ 1


def business_day(event_time: pd.Series, cutoff: str) -> pd.Series:
    """Ngày nghiệp vụ: lùi thời điểm lại một khoảng bằng giờ chốt rồi lấy ngày."""
    h, m = map(int, cutoff.split(":"))
    return (event_time - pd.Timedelta(hours=h, minutes=m)).dt.normalize()


def read_log(path: str | Path, metadata: dict | None) -> tuple[pd.DataFrame, list[str]]:
    """Đọc và kiểm tra nhật ký cấp phát. Trả về (bảng sự kiện đã đổi kiểu, ghi chú). Sai thì ContractError."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    raw.columns = [c.strip() for c in raw.columns]
    raw = raw.apply(lambda s: s.str.strip())
    problems = _check_metadata(metadata)
    meta = metadata or {}
    unit = meta.get("row_unit")
    has_abo, has_returns = flags(meta)

    required = (
        BOOK_COLUMNS
        + (["event_type"] if has_returns else [])
        + (["abo", "rh"] if has_abo else [])
        + (["quantity"] if unit == "quantity" else [])
    )
    allowed = (
        BOOK_COLUMNS
        + ["event_type"]
        + (["abo", "rh"] if has_abo else [])
        + (["quantity"] if unit != "bag" else [])
    )

    missing = [c for c in required if c not in raw.columns]
    unknown = [c for c in raw.columns if c not in allowed]
    if missing:
        problems.append(f"thiếu cột bắt buộc {missing}")
    if unknown:
        extra = (
            " (row_unit là bag thì không được có cột quantity)"
            if unit == "bag" and "quantity" in unknown
            else ""
        )
        problems.append(
            f"cột không có trong contract {unknown}{extra}; không nhận để tránh lọt thông tin ngoài hợp đồng"
        )
    if missing or unknown or problems:
        raise ContractError(problems)

    ditto = raw.apply(lambda col: col.str.match(DITTO))
    if ditto.any().any():
        cols = [c for c in raw.columns if ditto[c].any()]
        problems.append(
            f'{int(ditto.sum().sum())} ô còn dấu ditto ("//" = như dòng trên) ở cột {cols} '
            f"({_examples(ditto.any(axis=1), raw, cols[0])}); thay bằng giá trị dòng trên khi chép sổ"
        )
        raise ContractError(problems)
    if "event_type" not in raw.columns:
        raw["event_type"] = "ISSUE"
    if not has_abo:
        raw["abo"], raw["rh"] = UNKNOWN_GROUP, UNKNOWN_GROUP

    out = pd.DataFrame(index=raw.index)
    bad_time = ~raw["event_time"].str.fullmatch(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?"
    )
    out["event_time"] = pd.to_datetime(
        raw["event_time"].where(~bad_time), format="mixed", errors="coerce"
    )
    bad_time |= out["event_time"].isna()
    if bad_time.any():
        problems.append(
            f"{int(bad_time.sum())} event_time không đúng dạng YYYY-MM-DD HH:MM[:SS] "
            f"({_examples(bad_time, raw, 'event_time')})"
        )

    checked = [
        ("event_type", EVENT_TYPES if has_returns else ("ISSUE",)),
        ("product", PRODUCTS),
    ]
    checked += (
        [("abo", ABO), ("rh", RH)]
        if has_abo
        else [("abo", (UNKNOWN_GROUP,)), ("rh", (UNKNOWN_GROUP,))]
    )
    for col, values in checked:
        bad = ~raw[col].isin(list(values))
        if bad.any():
            problems.append(
                f"{int(bad.sum())} giá trị {col} không hợp lệ hoặc trống ({_examples(bad, raw, col)}); "
                f"chỉ nhận {list(values)}"
            )
        out[col] = raw[col]

    n_blank = 0
    if unit == "quantity":
        blank = raw["quantity"] == ""
        bad = ~blank & ~raw["quantity"].str.fullmatch(r"[1-9]\d*")
        if bad.any():
            problems.append(
                f"{int(bad.sum())} quantity không phải số nguyên ≥ 1 hay ô trống "
                f"({_examples(bad, raw, 'quantity')})"
            )
        out["quantity"] = pd.to_numeric(
            raw["quantity"].where(~blank & ~bad), errors="coerce"
        ).astype(float)
        n_blank = int(blank.sum())
    else:
        out["quantity"] = 1.0

    if problems:
        raise ContractError(problems)

    out["day"] = business_day(out["event_time"], meta["day_cutoff_local"])
    start, end = _date(meta["coverage_start"]), _date(meta["coverage_end"])
    outside = (out["day"] < start) | (out["day"] > end)
    if outside.any():
        raise ContractError(
            [
                f"{int(outside.sum())} sự kiện nằm ngoài khoảng khai báo {start.date()} → {end.date()} "
                f"(theo giờ chốt {meta['day_cutoff_local']}): {_examples(outside, raw, 'event_time')}"
            ]
        )

    out = out.sort_values("event_time", kind="stable").reset_index(drop=True)
    dup = int(raw.duplicated(keep="first").sum())
    returns = (
        f"trả về ghi theo {meta['returns_booked_on']}"
        if has_returns
        else "không ghi túi trả về"
    )
    notes = [
        f"Contract {meta['contract_version']}: {len(out)} dòng nhật ký ({unit}), {start.date()} → {end.date()}, "
        f"giờ chốt ngày {meta['day_cutoff_local']}, {returns}, "
        f"{'có' if has_abo else 'không có'} nhóm máu.",
        f"Ô quantity trống (= không biết): {n_blank}.",
        f"Dòng giống hệt nhau: {dup} (có thể đúng, ví dụ hai túi cùng phút; không kiểm được nếu không có mã nối).",
        _returns_note(out),
    ]
    return out, notes


def _returns_note(events: pd.DataFrame) -> str:
    """CẢNH BÁO nếu có lúc số trả về cộng dồn lớn hơn số xuất cộng dồn của cùng nhóm máu.

    Có thể đúng (trả về túi xuất trước coverage_start), nhưng nhiều thì nên hỏi lại cách ghi.
    """
    signed = np.where(events["event_type"] == "ISSUE", 1.0, -1.0) * events[
        "quantity"
    ].fillna(0)
    cum = (
        pd.Series(signed, index=events.index)
        .groupby([events[c] for c in GROUP])
        .cumsum()
    )
    n = int((cum < 0).sum())
    return f"Trả về vượt số đã xuất (cộng dồn): {n} dòng" + (
        " (CẢNH BÁO: có thể trả cho túi xuất trước khoảng khai báo, hoặc ghi sai)"
        if n
        else "."
    )


def daily_counts(events: pd.DataFrame, metadata: dict) -> pd.DataFrame:
    """Gộp nhật ký thành bảng theo ngày: date, product, abo, rh, issued, returned.

    Đủ mọi ngày trong khoảng khai báo cho mỗi nhóm có trong nhật ký; ngày không có sự kiện là 0.
    Nếu một sự kiện trong ngày có quantity trống thì ô của ngày đó là rỗng (không biết).
    """
    days = pd.date_range(
        _date(metadata["coverage_start"]), _date(metadata["coverage_end"]), freq="D"
    )
    g = events.groupby(["day"] + GROUP + ["event_type"])["quantity"].agg(
        lambda s: s.sum() if s.notna().all() else _UNKNOWN
    )
    wide = g.unstack("event_type", fill_value=0.0).reindex(
        columns=list(EVENT_TYPES), fill_value=0.0
    )

    combos = events[GROUP].drop_duplicates().sort_values(GROUP)
    index = pd.MultiIndex.from_frame(
        pd.DataFrame({"day": days}).merge(combos, how="cross")
    )
    wide = wide.reindex(index, fill_value=0.0).replace(_UNKNOWN, np.nan)
    out = (
        wide.rename(columns={"ISSUE": "issued", "RETURN": "returned"})
        .reset_index()
        .rename(columns={"day": "date"})
    )
    out.columns.name = None
    return out[["date"] + GROUP + ["issued", "returned"]]


def to_demand(table: pd.DataFrame, measure: str) -> pd.DataFrame:
    """Đổi bảng theo ngày sang dạng chuẩn (date, series, y) của pipeline.

    measure: issued | returned | net (= issued − returned, có thể ÂM trong một ngày).
    Chuỗi: `<chế phẩm>_<ABO>_<Rh>` và tổng `<chế phẩm>_ALL`. Tổng của một ngày là rỗng nếu có ô thành
    phần rỗng (không biết một phần thì không biết tổng).
    """
    if measure not in MEASURES:
        raise ValueError(
            f"measure phải là một trong {MEASURES}, nhận {measure!r} (target chưa được chốt: "
            f"xem docs/notes/12-de-xuat-target-chu-ky-dat-mau.md)"
        )
    y = table["issued"] - table["returned"] if measure == "net" else table[measure]
    t = table.assign(y=y)
    known = t[
        t["abo"] != UNKNOWN_GROUP
    ]  # không ghi nhóm máu thì chỉ có tổng theo chế phẩm
    detail = known.assign(
        series=known["product"] + "_" + known["abo"] + "_" + known["rh"]
    )[["date", "series", "y"]]
    total = (
        t.groupby(["date", "product"])["y"]
        .agg(lambda s: s.sum() if s.notna().all() else np.nan)
        .reset_index()
    )
    total["series"] = total["product"] + "_ALL"
    return pd.concat([detail, total[["date", "series", "y"]]], ignore_index=True)


def _check_daily_metadata(meta: dict | None) -> list[str]:
    meta = meta or {}
    problems = [f"thiếu metadata '{k}' ({v})" for k, v in DAILY_METADATA.items() if k not in meta]
    problems += [f"metadata lạ '{k}'" for k in meta if k not in DAILY_METADATA]
    if problems:
        return problems
    if str(meta["contract_version"]) != DAILY_VERSION or meta["layout"] != "daily_totals":
        problems.append(f"bảng tổng theo ngày cần contract_version {DAILY_VERSION!r} và layout 'daily_totals'")
    if meta["counts"] not in ("issued", "net"):
        problems.append(f"counts {meta['counts']!r} phải là issued hoặc net")
    if meta["day_cutoff_local"] != UNCONFIRMED and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(meta["day_cutoff_local"])):
        problems.append(f"day_cutoff_local {meta['day_cutoff_local']!r} không đúng dạng HH:MM và không phải {UNCONFIRMED}")
    start, end = _date(meta["coverage_start"]), _date(meta["coverage_end"])
    if start is None or end is None or end < start:
        problems.append("coverage_start, coverage_end phải là YYYY-MM-DD và theo đúng thứ tự")
    columns, unused = meta["columns"], meta["not_used"]
    if not isinstance(columns, dict) or not columns or not isinstance(unused, list):
        problems.append("columns phải là bảng {cột: chế phẩm} không rỗng, not_used phải là danh sách")
    else:
        if bad := sorted(set(columns.values()) - set(PRODUCTS)):
            problems.append(f"chế phẩm không có trong contract {bad}; chỉ nhận {list(PRODUCTS)}")
        if len(set(columns.values())) < len(columns):
            problems.append("một chế phẩm được khai báo ở hai cột")
        if twice := sorted(set(columns) & set(unused)):
            problems.append(f"cột vừa dùng vừa khai báo không dùng: {twice}")
    return problems


def read_daily(path: str | Path, metadata: dict | None) -> tuple[pd.DataFrame, list[str]]:
    """Đọc và kiểm tra bảng tổng theo ngày. Trả về (date, series, y) với series `<chế phẩm>_ALL`, và ghi chú. Sai thì
    ContractError. Ô trống là NaN. Ngày không có dòng thì không có trong kết quả: không biết, không phải 0."""
    if problems := _check_daily_metadata(metadata):
        raise ContractError(problems)
    raw = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    raw.columns = [c.strip() for c in raw.columns]
    raw = raw.apply(lambda s: s.str.strip())
    columns, known = metadata["columns"], {"date", *metadata["columns"], *metadata["not_used"]}
    if missing := [c for c in ("date", *columns) if c not in raw.columns]:
        problems.append(f"thiếu cột bắt buộc {missing}")
    if unknown := [c for c in raw.columns if c not in known]:
        problems.append(f"cột không có trong contract {unknown}; không nhận để tránh lọt thông tin ngoài hợp đồng")
    if problems:
        raise ContractError(problems)

    dates = pd.to_datetime(raw["date"].where(raw["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}")), format="%Y-%m-%d", errors="coerce")
    start, end = _date(metadata["coverage_start"]), _date(metadata["coverage_end"])
    checks = [
        (dates.isna(), "date", "ngày không đúng dạng YYYY-MM-DD"),
        (dates.duplicated() & dates.notna(), "date", "ngày có hai dòng"),
        (dates.diff() < pd.Timedelta(0), "date", "ngày không theo thứ tự"),
        ((dates < start) | (dates > end), "date", f"ngày nằm ngoài khoảng khai báo {start.date()} → {end.date()}"),
        *((~raw[c].str.fullmatch(r"\d*"), c, f"số ở cột {c} không phải số nguyên từ 0 trở lên hay ô trống") for c in columns),
    ]
    problems = [f"{int(bad.sum())} {what} ({_examples(bad, raw, column)})" for bad, column, what in checks if bad.any()]
    if raw.empty:
        problems.append("bảng không có dòng nào")
    if problems:
        raise ContractError(problems)

    out = pd.concat([pd.DataFrame({"date": dates, "series": f"{product}_ALL", "y": pd.to_numeric(raw[c].where(raw[c] != "")).astype(float)})
                     for c, product in columns.items()], ignore_index=True)
    absent = len(pd.date_range(start, dates.iloc[-1])) - len(raw)
    cutoff = metadata["day_cutoff_local"]
    return out, [
        f"Contract {DAILY_VERSION}, bảng tổng theo ngày: {len(raw)} dòng, {dates.iloc[0].date()} → {dates.iloc[-1].date()}, số {metadata['counts']}.",
        f"Ngày không có dòng (= không biết): {absent}. Ô trống (= không biết): {int(out['y'].isna().sum())}.",
        "Giờ chốt ngày: " + ("CHƯA XÁC NHẬN với bệnh viện." if cutoff == UNCONFIRMED else f"{cutoff}."),
    ]


def daily_column(source: dict) -> str:
    """The column of the table that holds the product which this source is read for."""
    found = [c for c, product in ((source.get("metadata") or {}).get("columns") or {}).items() if product == source.get("product")]
    if len(found) != 1:
        raise ContractError([f"product {source.get('product')!r} không có trong metadata.columns"])
    return found[0]
