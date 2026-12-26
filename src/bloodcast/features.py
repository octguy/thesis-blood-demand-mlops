"""Bước 3 — Feature engineering cho dự báo 1 ngày tới.

Nguyên tắc chống data leakage: feature của ngày t CHỈ dùng thông tin có trước ngày t.
- lag_k(t)        = y(t-k)                       (k >= 1)
- roll_mean_w(t)  = trung bình y(t-w) ... y(t-1)  (dịch 1 ngày rồi mới lấy cửa sổ)
- biến ngoại sinh: mặc định lấy giá trị của ngày t-1 (same_day_exogenous=false)
- lịch (thứ, tháng, lễ...) của ngày t: biết trước nên được dùng.

Cùng một hàm này được dùng cho cả lúc train lẫn lúc dự báo, để tránh train-serving skew.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

# Baseline nào lấy giá trị từ cột feature nào (để baseline và model dùng chung một bảng feature)
BASELINE_COLUMNS = {
    "naive": "lag_1",
    "seasonal_naive": "lag_7",
    "moving_average_7": "roll_mean_7",
}


def build_features(y: pd.Series, exog: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """y: chuỗi theo ngày (index DatetimeIndex liên tục). Trả về bảng có cột 'y' + các feature.

    Các dòng đầu chưa đủ lịch sử cho lag/rolling lớn nhất sẽ bị bỏ.
    Tùy chọn mở rộng (tắt mặc định để giữ nguyên hành vi các cấu hình cũ):
    - `rolling_sums`: danh sách cửa sổ tính tổng trượt quá khứ (`roll_sum_<w>`, không dùng ngày t)
    - `weekday_indicators`: thêm 7 cột nhị phân `weekday_Monday` .. `weekday_Sunday`
    - `holiday_indicators`: khi có `holidays`, thêm `holiday`, `holiday_x_weekday`,
      `week_before_holiday`, `week_after_holiday`
    """
    y = y.sort_index().astype(float)
    lags = sorted(set(cfg.get("lags", [])) | {1, 7})
    windows = sorted(set(cfg.get("rolling_windows", [])) | {7})
    sum_windows = sorted(set(cfg.get("rolling_sums", [])))

    f = pd.DataFrame(index=y.index)
    f["y"] = y

    for k in lags:
        f[f"lag_{k}"] = y.shift(k)

    past = y.shift(1)
    for w in windows:
        f[f"roll_mean_{w}"] = past.rolling(w).mean()
        f[f"roll_std_{w}"] = past.rolling(w).std()
    for w in sum_windows:
        f[f"roll_sum_{w}"] = past.rolling(w).sum()

    level_window = cfg.get("level_window")
    if level_window:
        lw = int(level_window)
        min_periods = int(cfg.get("level_min_periods", min(lw, 28)))
        level = past.rolling(lw, min_periods=min_periods).mean()
        f[f"level_{lw}"] = level
        for k in lags:
            f[f"dev_lag_{k}"] = f[f"lag_{k}"] - level
        for w in windows:
            f[f"dev_roll_mean_{w}"] = f[f"roll_mean_{w}"] - level

    idx = y.index
    f["dow"] = idx.day_of_week
    f["is_weekend"] = (idx.day_of_week >= 5).astype(int)
    if cfg.get("weekday_indicators", False):
        for day_i, day_name in enumerate(WEEKDAY_NAMES):
            f[f"weekday_{day_name}"] = (idx.day_of_week == day_i).astype(int)
    f["month"] = idx.month
    doy = idx.day_of_year
    f["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    f["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    f["trend"] = (idx - idx[0]).days

    holidays = cfg.get("holidays") or []
    if holidays:
        h_df = holiday_features(
            idx,
            holidays,
            cfg.get("holiday_window_days", 14),
            include_indicators=bool(cfg.get("holiday_indicators", False)),
            allow_overlap=cfg.get("allow_holiday_window_overlap", False),
        )
        f = f.join(h_df)

    if exog is not None and not exog.empty:
        cols = cfg.get("exogenous", list(exog.columns))
        # Ngày thiếu trong dữ liệu gốc: lấy thời tiết của ngày trước đó
        ex = exog[cols].reindex(idx).ffill()
        if not cfg.get("same_day_exogenous", False):
            ex = ex.shift(1)
        for c in cols:
            f[f"exog_{c}"] = ex[c]

    all_windows = windows + sum_windows
    first_complete = max(max(lags), max(all_windows) + 1)
    # Chỉ bỏ dòng thiếu FEATURE. Dòng có y rỗng được giữ lại: đó là ngày cần dự báo (chưa biết y).
    return f.iloc[first_complete:].dropna(subset=[c for c in f.columns if c != "y"])


def holiday_features(
    idx: pd.DatetimeIndex,
    holidays: list[dict],
    window: int,
    *,
    include_indicators: bool = False,
    allow_overlap: bool = False,
) -> pd.DataFrame:
    """Feature ngày lễ. Lịch nghỉ lễ biết trước nên được dùng cho ngày t mà không bị leakage.

    holidays: danh sách {name, start, end} (đợt nghỉ, tính cả 2 đầu).
    - in_holiday:              ngày t nằm trong một đợt nghỉ lễ (0/1)
    - days_to_holiday:         còn bao nhiêu ngày nữa đến đợt nghỉ kế tiếp (tối đa `window`)
    - days_after_holiday:      đã qua bao nhiêu ngày từ khi đợt nghỉ gần nhất kết thúc (tối đa `window`)
    - in_holiday_<name> / days_to_<name>: như trên nhưng riêng cho từng loại lễ (ví dụ spring_festival)
    Khi `include_indicators=True`, bổ sung các cờ nhị phân gọn đã kiểm chứng trong phần chọn biến:
    - holiday, holiday_x_weekday, week_before_holiday, week_after_holiday
    Với allow_overlap, ngày lễ vẫn có thể nằm trong tuần trước hoặc sau một đợt nghỉ khác.
    """
    periods = [
        (h["name"], pd.Timestamp(h["start"]), pd.Timestamp(h["end"])) for h in holidays
    ]
    out = pd.DataFrame(index=idx)
    names = sorted({p[0] for p in periods})

    def block(subset, suffix):
        inside = np.zeros(len(idx), dtype=int)
        to_next = np.full(len(idx), window, dtype=float)
        after = np.full(len(idx), window, dtype=float)
        for _, start, end in subset:
            inside |= ((idx >= start) & (idx <= end)).astype(int)
            before = (start - idx).days
            to_next = np.where((before > 0) & (before < to_next), before, to_next)
            since = (idx - end).days
            after = np.where((since > 0) & (since < after), since, after)
        out[f"in_holiday{suffix}"] = inside
        out[f"days_to_holiday{suffix}"] = to_next
        out[f"days_after_holiday{suffix}"] = after

    block(periods, "")
    for n in names:
        block([p for p in periods if p[0] == n], f"_{n}")
    if include_indicators:
        is_hol = out["in_holiday"].astype(int)
        out["holiday"] = is_hol
        out["holiday_x_weekday"] = (is_hol & (idx.day_of_week < 5)).astype(int)
        eligible = (is_hol == 0) | allow_overlap
        out["week_before_holiday"] = (
            eligible & out["days_to_holiday"].between(1, 7)
        ).astype(int)
        out["week_after_holiday"] = (
            eligible & out["days_after_holiday"].between(1, 7)
        ).astype(int)
    return out


def feature_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c != "y"]
