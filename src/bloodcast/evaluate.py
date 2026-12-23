"""Bước 5 — Đánh giá: metric độ chính xác của dự báo điểm, dự báo phân vị và khoảng dự báo."""

from __future__ import annotations

import numpy as np
import pandas as pd


def accuracy_metrics(y_true: np.ndarray, y_pred: np.ndarray, mase_scale: float) -> dict:
    """MAE, RMSE, bias, MASE, WAPE.

    mase_scale: MAE của seasonal naive (lag 7) tính trên tập TRAIN. MASE < 1 nghĩa là tốt hơn
    "dự báo bằng cùng thứ tuần trước".
    """
    err = y_pred - y_true
    mae = float(np.mean(np.abs(err)))
    return {
        "mae": mae,
        "rmse": float(np.sqrt(np.mean(err**2))),
        "bias": float(np.mean(err)),  # > 0: dự báo dư, < 0: dự báo thiếu
        "mase": mae / mase_scale if mase_scale > 0 else float("nan"),
        # WAPE = tổng |sai số| / tổng nhu cầu: "sai bao nhiêu % số túi", dùng được cả khi có ngày bằng 0
        "wape": float(np.sum(np.abs(err)) / np.sum(np.abs(y_true)))
        if np.sum(np.abs(y_true)) > 0
        else float("nan"),
    }


def pinball_daily(y, preds, quantiles) -> np.ndarray:
    """Mean pinball across the supplied quantiles for each observation."""
    actual = np.asarray(y, dtype=float)
    predictions = np.asarray(preds, dtype=float)
    q = np.asarray(quantiles, dtype=float)
    if actual.ndim != 1 or q.ndim != 1 or predictions.shape != (len(actual), len(q)):
        raise ValueError("Expected one prediction per observation and quantile")
    diff = actual[:, None] - predictions
    return np.maximum(q * diff, (q - 1) * diff).mean(axis=1)


def quantile_metrics(y_true: np.ndarray, y_pred: np.ndarray, q: float) -> dict:
    """Pinball loss (sai số dành cho dự báo phân vị) và coverage (tỷ lệ ngày thực tế ≤ dự báo).

    Dự báo phân vị q tốt khi coverage ≈ q và pinball loss nhỏ.
    """
    pinball = pinball_daily(y_true, np.asarray(y_pred)[:, None], [q])
    return {
        "pinball": float(pinball.mean()),
        "coverage": float(np.mean(y_true <= y_pred)),
    }


def interval_metrics(
    y_true: np.ndarray, lower: np.ndarray, upper: np.ndarray, nominal: float
) -> dict:
    """Khoảng dự báo [lower, upper] với độ phủ danh nghĩa `nominal` (ví dụ 0,8 cho phân vị 0,1–0,9).

    - coverage: tỷ lệ ngày thực tế nằm trong khoảng (tốt khi ≈ nominal)
    - width: độ rộng trung bình (hẹp hơn là tốt hơn, nếu coverage vẫn đạt)
    - interval_score: điểm Winkler = độ rộng + phạt 2/α × phần nằm ngoài (α = 1 − nominal); nhỏ hơn là tốt hơn
    - crossed: số ngày lower > upper (hai model phân vị dự báo ngược nhau)
    """
    lo, hi = np.minimum(lower, upper), np.maximum(lower, upper)
    alpha = 1 - nominal
    score = (hi - lo) + (2 / alpha) * (
        np.clip(lo - y_true, 0, None) + np.clip(y_true - hi, 0, None)
    )
    return {
        "nominal": nominal,
        "coverage": float(np.mean((y_true >= lo) & (y_true <= hi))),
        "width": float(np.mean(hi - lo)),
        "interval_score": float(np.mean(score)),
        "crossed": int(np.sum(lower > upper)),
    }


def contiguous_runs(index: pd.DatetimeIndex) -> list[np.ndarray]:
    """Return lists of integer row positions belonging to unbroken daily date runs."""
    if len(index) == 0:
        return []
    idx = pd.DatetimeIndex(index)
    if not idx.is_monotonic_increasing:
        raise ValueError("DatetimeIndex must be sorted in ascending order.")
    breaks = np.where(np.diff(idx.to_numpy()) != np.timedelta64(1, "D"))[0] + 1
    return list(np.split(np.arange(len(idx)), breaks))


def contiguous_block_indices(
    index: pd.DatetimeIndex,
    block_days: int,
    n_boot: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Draw `n_boot` block-bootstrap index arrays strictly within unbroken daily runs.

    Never wraps end-to-start and never bridges missing-date gaps.
    """
    n = len(index)
    if n == 0:
        return np.empty((n_boot, 0), dtype=int)
    runs = contiguous_runs(index)
    max_run = max(len(r) for r in runs)
    eff_block = max(1, min(block_days, max_run))

    # Enumerate every valid starting position of a full contiguous block.
    blocks = np.concatenate(
        [
            np.lib.stride_tricks.sliding_window_view(run, eff_block)
            for run in runs
            if len(run) >= eff_block
        ],
        axis=0,
    )
    n_needed = int(np.ceil(n / eff_block))
    picks = rng.integers(0, len(blocks), size=(n_boot, n_needed))
    return blocks[picks].reshape(n_boot, -1)[:, :n]
