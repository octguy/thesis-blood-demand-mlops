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

# Baseline nào lấy giá trị từ cột feature nào (để baseline và model dùng chung một bảng feature)
BASELINE_COLUMNS = {"naive": "lag_1", "seasonal_naive": "lag_7", "moving_average_7": "roll_mean_7"}


def build_features(y: pd.Series, exog: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """y: chuỗi theo ngày (index DatetimeIndex liên tục). Trả về bảng có cột 'y' + các feature.

    Các dòng đầu chưa đủ lịch sử cho lag/rolling lớn nhất sẽ bị bỏ.
    """
    y = y.sort_index().astype(float)
    lags = sorted(set(cfg.get("lags", [])) | {1, 7})
    windows = sorted(set(cfg.get("rolling_windows", [])) | {7})

    f = pd.DataFrame(index=y.index)
    f["y"] = y

    for k in lags:
        f[f"lag_{k}"] = y.shift(k)

    past = y.shift(1)
    for w in windows:
        f[f"roll_mean_{w}"] = past.rolling(w).mean()
        f[f"roll_std_{w}"] = past.rolling(w).std()

    idx = y.index
    f["dow"] = idx.day_of_week
    f["is_weekend"] = (idx.day_of_week >= 5).astype(int)
    f["month"] = idx.month
    doy = idx.day_of_year
    f["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    f["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    f["trend"] = (idx - idx[0]).days

    if exog is not None and not exog.empty:
        cols = cfg.get("exogenous", list(exog.columns))
        # Ngày thiếu trong dữ liệu gốc: lấy thời tiết của ngày trước đó
        ex = exog[cols].reindex(idx).ffill()
        if not cfg.get("same_day_exogenous", False):
            ex = ex.shift(1)
        for c in cols:
            f[f"exog_{c}"] = ex[c]

    first_complete = max(max(lags), max(windows) + 1)
    return f.iloc[first_complete:].dropna()


def feature_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c != "y"]
