"""Bước 2 — Data validation: kiểm tra dữ liệu dạng chuẩn TRƯỚC khi dùng.

Nếu một kiểm tra bắt buộc (ERROR) không đạt thì pipeline dừng ngay, thay vì âm thầm
train trên dữ liệu hỏng ("sai im lặng"). Kiểm tra mức WARNING chỉ ghi lại để người đọc xem.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .sources import SourceData


@dataclass
class Check:
    name: str
    level: str  # "ERROR" hoặc "WARNING"
    passed: bool
    detail: str


class DataValidationError(Exception):
    """`failed`: each check that failed -> the days it is about, where the check knows them."""

    failed: dict[str, list] = {}


def validate(
    data: SourceData, series: list[str], max_missing_days: int | None = 0, through=None, exog_used: bool = True,
    exog_filled: bool = False,
) -> list[Check]:
    """max_missing_days: số ngày thiếu tối đa cho phép mỗi chuỗi (sẽ được điền ở bước sau, không chấm điểm).
    Ngày "không biết" (y rỗng, ví dụ ô số lượng trống khi chép sổ) được tính như ngày thiếu.
    Thiếu nhiều hơn mức này thì dừng. None: chỉ ghi nhận, vì chính sách tự quyết định với từng ngày (ops/policies.py).
    through: ngày cuối đáng lẽ đã có số; ngày chưa nhận được ở cuối tệp cũng được tính là thiếu.
    exog_used: False khi cấu hình không dùng biến ngoại sinh nào; ô thời tiết trống (ngày nhập tay) khi đó chỉ ghi nhận.
    exog_filled: True khi ô trống được lấy từ ngày gần nhất trước đó có số (giao-thuc-2019-v2.md, thay đổi 6): cũng chỉ
    ghi nhận, trừ khi trước ô trống chưa có ngày nào có số để lấy."""
    d = data.demand
    checks: list[Check] = []

    def add(name, level, passed, detail):
        checks.append(Check(name, level, bool(passed), detail))

    missing_cols = {"date", "series", "y"} - set(d.columns)
    add(
        "schema",
        "ERROR",
        not missing_cols,
        f"thiếu cột {sorted(missing_cols)}"
        if missing_cols
        else "đủ cột date, series, y",
    )
    if missing_cols:
        raise DataValidationError(f"Sai schema: thiếu {missing_cols}")

    absent = sorted(set(series) - set(d["series"].unique()))
    add(
        "series_present",
        "ERROR",
        not absent,
        f"thiếu chuỗi {absent}" if absent else f"có đủ {len(series)} chuỗi cần dự báo",
    )

    nulls = int(d.loc[d["series"].isin(series), "y"].isna().sum())
    add(
        "unknown_values",
        "WARNING",
        nulls == 0,
        f"{nulls} giá trị không biết (rỗng), tính như ngày thiếu ở kiểm tra continuous_dates",
    )

    negatives = int((d["y"] < 0).sum())
    days_of = {"non_negative": sorted(set(d.loc[d["y"] < 0, "date"]))}
    add("non_negative", "ERROR", negatives == 0, f"{negatives} giá trị âm")

    dupes = int(d.duplicated(["series", "date"]).sum())
    add("unique_series_date", "ERROR", dupes == 0, f"{dupes} dòng trùng (series, date)")

    for s in series:
        rows = d.loc[d["series"] == s]
        dates = rows["date"].sort_values()
        if dates.empty:
            continue
        last = dates.iloc[-1] if through is None else max(dates.iloc[-1], pd.Timestamp(through))
        full = pd.date_range(dates.iloc[0], last, freq="D")
        unknown = int(rows["y"].isna().sum())
        gaps = len(full) - dates.nunique() + unknown
        add(
            f"continuous_dates[{s}]",
            "WARNING" if max_missing_days is None else "ERROR",
            gaps <= (max_missing_days or 0),
            f"{dates.iloc[0].date()} → {last.date()}, thiếu {gaps} ngày"
            + (f" (trong đó {unknown} ngày không biết số)" if unknown else "")
            + ("" if max_missing_days is None else f" (cho phép tối đa {max_missing_days})"),
        )

    for s in series:
        y = d.loc[d["series"] == s, "y"]
        if y.empty:
            continue
        zero_share = float((y == 0).mean())
        add(
            f"zero_share[{s}]",
            "WARNING",
            zero_share < 0.5,
            f"{zero_share:.1%} số ngày bằng 0"
            + (" (chuỗi thưa, MAPE không dùng được)" if zero_share >= 0.5 else ""),
        )
        if max_missing_days is not None:  # a policy run asks a person about the newest day instead (policies.look_at_newest)
            q99 = y.quantile(0.99)
            extreme = int((y > 3 * q99).sum()) if q99 > 0 else 0
            add(f"extreme_values[{s}]", "WARNING", extreme == 0, f"{extreme} ngày lớn hơn 3 lần phân vị 99%")

    if not data.exog.empty:
        exog_nulls = int(data.exog.isna().sum().sum())
        nothing_before = int(data.exog.sort_index().ffill().isna().sum().sum())
        add(
            "exog_no_missing",
            "ERROR" if exog_used and (nothing_before or not exog_filled) else "WARNING",
            exog_nulls == 0,
            f"{exog_nulls} giá trị rỗng trong biến ngoại sinh"
            + (f", {exog_nulls - nothing_before} được lấy từ ngày trước đó có số" if exog_used and exog_filled else ""),
        )

    failed = [c for c in checks if c.level == "ERROR" and not c.passed]
    if failed:
        lines = "\n".join(f"- {c.name}: {c.detail}" for c in failed)
        error = DataValidationError(f"Dữ liệu không đạt kiểm tra:\n{lines}")
        error.failed = {c.name: days_of.get(c.name, []) for c in failed}
        raise error
    return checks


def checks_to_frame(checks: list[Check]) -> pd.DataFrame:
    return pd.DataFrame([c.__dict__ for c in checks])
