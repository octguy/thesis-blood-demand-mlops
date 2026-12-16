"""Bước 4 — Rolling-origin backtest (expanding window).

Từ test_start, cắt thời gian thành các đoạn refit_every_days ngày. Với mỗi đoạn:
  1. train model trên TẤT CẢ dữ liệu trước ngày đầu đoạn (cửa sổ mở rộng dần);
  2. dự báo từng ngày trong đoạn, mỗi ngày dùng feature chỉ chứa thông tin đến hôm trước.
Cách này giả lập đúng việc vận hành thật: model được train lại định kỳ, mỗi tối dự báo ngày mai.
Dữ liệu test KHÔNG bao giờ được dùng để train hay chỉnh tham số.

Ngày được điền (không có trong dữ liệu gốc, `exclude_train`) bị bỏ khỏi tập train: giá trị điền là dự báo
seasonal naive, không phải quan sát. Nếu train trên nó, model học lại chính quy tắc điền. Ngày đó vẫn nằm trong
bảng feature để lag và trung bình trượt của các ngày sau không bị đứt. Ngoại lệ: ETS / ARIMA (StatsModel) cần
chuỗi liên tục, ngày bị thiếu làm lệch chu kỳ tuần, nên vẫn giữ giá trị điền trong lịch sử của chúng.
"""
from __future__ import annotations

import pandas as pd

from .models import StatsModel, make_model


def rolling_origin(frame: pd.DataFrame, model_spec: dict, test_start: str, refit_every_days: int,
                   test_end: str | None = None, exclude_train=frozenset()) -> pd.DataFrame:
    """test_end (tùy chọn): ngày cuối được dự báo. Dùng để backtest trên một năm validation.
    exclude_train: các ngày không được dùng làm nhãn khi train (ngày được điền)."""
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
        model = make_model(model_spec)
        keep = frame.index < cursor
        if not isinstance(model, StatsModel):
            keep &= ~frame.index.isin(list(exclude_train))
        train = frame[keep]
        test = frame[(frame.index >= cursor) & (frame.index < fold_end)]
        if not test.empty:
            model.fit(train)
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


def rolling_origin_quantiles(
    frame: pd.DataFrame,
    model_spec: dict,
    test_start: str,
    refit_every_days: int,
    test_end: str | None = None,
    exclude_train=frozenset(),
) -> pd.DataFrame:
    """Rolling-origin backtest cho mọi model trả về ma trận phân vị (`QuantileSetModel`, `LassoResidualQuantileModel`).

    Trả về DataFrame có index ngày, mỗi cột là một phân vị trong `model_spec['quantiles']` (đã sắp xếp),
    kèm cột `y_true`.
    """
    start = pd.Timestamp(test_start)
    if test_end is not None:
        frame = frame[frame.index <= pd.Timestamp(test_end)]
    test_dates = frame.index[frame.index >= start]
    if test_dates.empty:
        raise ValueError(f"Không có dữ liệu sau test_start={test_start}")

    quantiles = list(model_spec["quantiles"])
    outputs = []
    cursor = test_dates[0]
    while cursor <= test_dates[-1]:
        fold_end = cursor + pd.Timedelta(days=refit_every_days)
        model = make_model(model_spec)
        keep = (frame.index < cursor) & ~frame.index.isin(list(exclude_train))
        train = frame[keep]
        test = frame[(frame.index >= cursor) & (frame.index < fold_end)]
        if not test.empty:
            model.fit(train)
            preds = model.predict(test)
            part = pd.DataFrame(preds, index=test.index, columns=quantiles)
            part["y_true"] = test["y"].to_numpy()
            outputs.append(part)
        cursor = fold_end
    return pd.concat(outputs)
