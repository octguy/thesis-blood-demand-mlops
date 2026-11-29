"""Bước 4 — Rolling-origin backtest (expanding window).

Từ test_start, cắt thời gian thành các đoạn refit_every_days ngày. Với mỗi đoạn:
  1. train model trên TẤT CẢ dữ liệu trước ngày đầu đoạn (cửa sổ mở rộng dần);
  2. dự báo từng ngày trong đoạn, mỗi ngày dùng feature chỉ chứa thông tin đến hôm trước.
Cách này giả lập đúng việc vận hành thật: model được train lại định kỳ, mỗi tối dự báo ngày mai.
Dữ liệu test KHÔNG bao giờ được dùng để train hay chỉnh tham số.
"""
from __future__ import annotations

import pandas as pd

from .models import make_model


def rolling_origin(frame: pd.DataFrame, model_spec: dict, test_start: str, refit_every_days: int,
                   test_end: str | None = None) -> pd.DataFrame:
    """test_end (tùy chọn): ngày cuối được dự báo. Dùng để backtest trên một năm validation."""
    start = pd.Timestamp(test_start)
    if test_end is not None:
        frame = frame[frame.index <= pd.Timestamp(test_end)]
    test_dates = frame.index[frame.index >= start]
    if test_dates.empty:
        raise ValueError(f"Không có dữ liệu sau test_start={test_start}")

    outputs = []
    fold = 0
    cursor = test_dates[0]
    while cursor <= test_dates[-1]:
        fold_end = cursor + pd.Timedelta(days=refit_every_days)
        train = frame[frame.index < cursor]
        test = frame[(frame.index >= cursor) & (frame.index < fold_end)]
        if not test.empty:
            model = make_model(model_spec).fit(train)
            outputs.append(pd.DataFrame({
                "date": test.index,
                "y_true": test["y"].to_numpy(),
                "y_pred": model.predict(test),
                "fold": fold,
                "train_end": cursor - pd.Timedelta(days=1),
            }))
        fold += 1
        cursor = fold_end
    return pd.concat(outputs, ignore_index=True)
