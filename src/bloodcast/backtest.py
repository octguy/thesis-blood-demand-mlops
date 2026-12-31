"""Bước 4 — Rolling-origin backtest (expanding window).

Từ test_start, cắt thời gian thành các đoạn refit_every_days ngày. Với mỗi đoạn:
  1. train model trên TẤT CẢ dữ liệu trước ngày đầu đoạn (cửa sổ mở rộng dần);
  2. dự báo từng ngày trong đoạn, mỗi ngày dùng feature chỉ chứa thông tin đến hôm trước.
Cách này giả lập đúng việc vận hành thật: model được train lại định kỳ, mỗi tối dự báo ngày mai.
Mỗi lần refit chỉ dùng dữ liệu trước ngày đầu đoạn, kể cả quan sát từ các đoạn đã qua.

Ngày được điền (không có trong dữ liệu gốc, `exclude_train`) bị bỏ khỏi tập train: giá trị điền là dự báo
seasonal naive, không phải quan sát. Nếu train trên nó, model học lại chính quy tắc điền. Ngày đó vẫn nằm trong
bảng feature để lag và trung bình trượt của các ngày sau không bị đứt. Ngoại lệ: ETS / ARIMA (StatsModel) cần
chuỗi liên tục, ngày bị thiếu làm lệch chu kỳ tuần, nên vẫn giữ giá trị điền trong lịch sử của chúng.
"""

from __future__ import annotations

import pandas as pd

from .models import StatsModel, finetuned, make_model


def _rolling_predictions(
    frame,
    model_spec,
    test_start,
    refit_every_days,
    test_end,
    exclude_train,
    evaluation_dates=None,
    capture=None,
    finetune=None,
    window=None,
):
    """Fit on the history before each origin, all of it or its last `window` days, apart from the evaluation calendar.
    `finetune`: after the first fit, a model of trees keeps them and adds this many, learned from the days since the fit before
    (`finetuned`; ops/policies.py)."""
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("Backtest dates must be unique and chronological")
    if refit_every_days <= 0:
        raise ValueError("refit_every_days must be positive")
    start = pd.Timestamp(test_start)
    if test_end is not None:
        frame = frame[frame.index <= pd.Timestamp(test_end)]
    dates = frame.index[frame.index >= start]
    if dates.empty:
        raise ValueError(f"Không có dữ liệu sau test_start={test_start}")

    # Operations start at the first available row. Studies align all candidates to the same calendar.
    if evaluation_dates is None:
        start = dates[0]
    else:
        if (
            evaluation_dates.empty
            or not evaluation_dates.is_unique
            or not evaluation_dates.is_monotonic_increasing
            or not evaluation_dates.isin(dates).all()
        ):
            raise ValueError(
                "Evaluation dates must be unique, chronological and available in the test period"
            )
        dates = evaluation_dates

    step = pd.Timedelta(days=refit_every_days)
    observed, before = ~frame.index.isin(list(exclude_train)), None
    for fold, origin in enumerate(pd.date_range(start, dates[-1], freq=step)):
        block = dates[(dates >= origin) & (dates < origin + step)]
        if block.empty:
            continue
        model = make_model(model_spec)
        keep = frame.index < origin
        if window:
            keep &= frame.index >= origin - pd.Timedelta(days=window)
        if not isinstance(model, StatsModel):
            keep &= observed
        if not keep.any():
            raise ValueError(f"No training observations before {origin.date()}")
        tuned = finetuned(before[0], frame[keep & (frame.index >= before[1])], finetune) if finetune and before else None
        if tuned:
            model = tuned
        else:
            model.fit(frame[keep])
        before = model, origin
        test = frame.loc[block]
        preds = model.predict(test)
        if capture is not None:
            capture(model, fold, origin, frame[keep], test, preds)
        yield fold, origin, test, preds


def rolling_origin(
    frame: pd.DataFrame,
    model_spec: dict,
    test_start: str,
    refit_every_days: int,
    test_end: str | None = None,
    exclude_train=frozenset(),
    *,
    capture=None,
) -> pd.DataFrame:
    """test_end (tùy chọn): ngày cuối được dự báo. Dùng để backtest trên một năm validation.
    exclude_train: các ngày không được dùng làm nhãn khi train (ngày được điền)."""
    outputs = []
    for fold, origin, test, preds in _rolling_predictions(
        frame,
        model_spec,
        test_start,
        refit_every_days,
        test_end,
        exclude_train,
        capture=capture,
    ):
        outputs.append(
            pd.DataFrame(
                {
                    "date": test.index,
                    "y_true": test["y"].to_numpy(),
                    "y_pred": preds,
                    "fold": fold,
                    "train_end": origin - pd.Timedelta(days=1),
                }
            )
        )
    return pd.concat(outputs, ignore_index=True)


def rolling_origin_quantiles(
    frame: pd.DataFrame,
    model_spec: dict,
    test_start: str,
    refit_every_days: int,
    test_end: str | None = None,
    exclude_train=frozenset(),
    *,
    evaluation_dates: pd.DatetimeIndex | None = None,
    capture=None,
    finetune: int | None = None,
    window: int | None = None,
) -> pd.DataFrame:
    """Return quantiles and y_true by date. Explicit dates anchor refits to test_start,
    even across gaps, without removing other observations from subsequent training.
    """
    outputs = []
    for _, _, test, preds in _rolling_predictions(
        frame,
        model_spec,
        test_start,
        refit_every_days,
        test_end,
        exclude_train,
        evaluation_dates,
        capture,
        finetune,
        window,
    ):
        part = pd.DataFrame(preds, index=test.index, columns=model_spec["quantiles"])
        part["y_true"] = test["y"].to_numpy()
        outputs.append(part)
    return pd.concat(outputs)
