"""Reusable predictor-selection, scoring, and MLOps cycle replay helpers.

Design rules:
- Strictly past-only features and chronological inner cross-validation (no leakage).
- Separate 7-day and 28-day candidate tables so short-warmup baselines do not lose
  historical rows (e.g., early 2025 / post-gap dates) to unused 28-day lags.
- Gap-aware contiguous block resampling (never wraps end-to-start or across gaps).
- Uniform probabilistic interface producing sorted, nonnegative [q10, q50, q90]
  forecasts scored on mean pinball loss (production metric) and RMSE (paper metric).
- Stateless `select_features` contract and in-memory day-by-day MLOps cycle replay
  mirroring `bloodcast.ops.daily` without mutating the production nightly loop.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Lasso
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from bloodcast.features import build_features
from bloodcast.sources import WEEKDAYS

QUANTILES: tuple[float, float, float] = (0.1, 0.5, 0.9)

PAPER_GROUPS: tuple[str, ...] = ("Weekday", "Recent usage")
SEVEN_DAY_GROUPS: tuple[str, ...] = ("Weekday", "Recent usage", "Holidays", "Weather")
ALL_GROUPS: tuple[str, ...] = ("Weekday", "Recent usage", "Holidays", "Extended lags", "Weather")

# Exact hyperparameters from configs/public/ops_zenodo_daily.yaml (untuned V1 baseline).
GBDT_UNTUNED_PARAMS: dict[str, Any] = {
    "max_iter": 300,
    "learning_rate": 0.05,
    "max_leaf_nodes": 15,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
    "random_state": 42,
}

# Regularized V2 GBDT: prevents overfitting on short daily windows and allows
# splitting on rare weekday holidays (where min_samples_leaf=20 blocks splits).
GBDT_REG_PARAMS: dict[str, Any] = {
    "max_iter": 100,
    "learning_rate": 0.05,
    "max_leaf_nodes": 7,
    "min_samples_leaf": 5,
    "l2_regularization": 5.0,
    "random_state": 42,
}

_GROUP_PREFIXES: tuple[tuple[str, str], ...] = (
    ("weekday_", "Weekday"),
    ("yesterday_", "Recent usage"),
    ("lastWeek_", "Recent usage"),
    ("lag_", "Extended lags"),
    ("roll_", "Extended lags"),
    ("holiday", "Holidays"),
    ("week_", "Holidays"),
    ("weather_", "Weather"),
    ("noise_", "Noise"),
    ("planted_", "Planted"),
)


def group_of(column: str) -> str:
    """Map a candidate column name to its operational predictor group."""
    for prefix, group in _GROUP_PREFIXES:
        if column.startswith(prefix):
            return group
    return "Other"


def group_columns_map(columns: list[str] | pd.Index) -> dict[str, list[str]]:
    """Group candidate columns in canonical group order."""
    grouped: dict[str, list[str]] = {}
    for col in columns:
        grouped.setdefault(group_of(str(col)), []).append(str(col))
    ordered: dict[str, list[str]] = {}
    for g in ALL_GROUPS:
        if g in grouped:
            ordered[g] = grouped.pop(g)
    for g, cols in grouped.items():
        ordered[g] = cols
    return ordered


def columns_in(X: pd.DataFrame, groups: list[str] | tuple[str, ...]) -> list[str]:
    """Return columns of `X` belonging to any group in `groups`."""
    wanted = set(groups)
    return [c for c in X.columns if group_of(c) in wanted]


def build_candidate_table(
    counts: pd.Series,
    test_start: str | pd.Timestamp,
    weather: pd.DataFrame | None,
    holidays: list[dict] | None,
    *,
    horizon: str = "7d",
    include_holiday_interaction: bool = True,
    extended_lags: tuple[int, ...] = (1, 2, 3, 7, 14, 28),
    extended_windows: tuple[int, ...] = (7, 28),
) -> tuple[pd.DataFrame, pd.Series]:
    """Build strictly pre-holdout candidate predictors and target series.

    Parameters
    ----------
    horizon:
        - `"7d"`: uses only 7-day lookback (`lags=[1, 7], rolling_windows=[7]`) and omits
          the `Extended lags` group, avoiding unnecessary warmup row loss at the start of
          a series and after missing-month gaps.
        - `"28d"`: builds the full extended history (`lag_2/3/7/14/28`, `roll_mean_28`).
    include_holiday_interaction:
        Adds `holiday_x_weekday = in_holiday * (dow < 5)` inside the `Holidays` group so
        additive models (Lasso) can capture the weekday-only holiday drop.
    """
    if horizon not in ("7d", "28d"):
        raise ValueError(f"horizon must be '7d' or '28d', got {horizon!r}")
    cutoff = pd.Timestamp(test_start)
    y_raw = counts.loc[counts.index < cutoff].astype(float).sort_index()
    if not y_raw.index.is_unique or y_raw.lt(0).any():
        raise ValueError("Expected one nonnegative count per date before test_start.")

    exog = None
    if weather is not None and not weather.empty:
        exog = weather.loc[weather.index < cutoff].sort_index()

    lags = [1, 7] if horizon == "7d" else list(extended_lags)
    windows = [7] if horizon == "7d" else list(extended_windows)
    cfg = {
        "lags": lags,
        "rolling_windows": windows,
        "holidays": holidays or [],
        "holiday_window_days": 8,
        "same_day_exogenous": False,
    }
    frame = build_features(y_raw.asfreq("D"), exog, cfg).dropna(subset=["y"])
    if not frame.empty and frame.index.max() >= cutoff:
        raise AssertionError("Holdout leakage detected in build_candidate_table.")

    cols: dict[str, pd.Series] = {
        f"weekday_{name}": frame["dow"].eq(day) for day, name in enumerate(WEEKDAYS)
    }
    cols["yesterday_Usage"] = frame["lag_1"]
    cols["lastWeek_Usage"] = 7.0 * frame["roll_mean_7"]

    if horizon == "28d":
        for c in frame.columns:
            if c.startswith("lag_") and c != "lag_1":
                cols[c] = frame[c]
        if "roll_mean_28" in frame.columns:
            cols["roll_mean_28"] = frame["roll_mean_28"]

    if "in_holiday" in frame.columns:
        cols["holiday"] = frame["in_holiday"]
        if include_holiday_interaction:
            cols["holiday_x_weekday"] = frame["in_holiday"] * (frame["dow"] < 5).astype(float)
        cols["week_before_holiday"] = frame["days_to_holiday"].between(1, 7)
        cols["week_after_holiday"] = frame["days_after_holiday"].between(1, 7)

    for c in frame.columns:
        if c.startswith("exog_"):
            cols[c.replace("exog_", "weather_")] = frame[c]

    X = pd.DataFrame(cols, index=frame.index).astype(float)
    y = frame["y"].astype(float)
    return X, y


# ---------------------------------------------------------------------------
# Gap-aware contiguous block resampling & paired uncertainty intervals
# ---------------------------------------------------------------------------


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


def calendar_cv_blocks(
    index: pd.DatetimeIndex,
    *,
    block_days: int = 28,
    n_blocks: int = 4,
    min_block_obs: int = 14,
    min_train_obs: int = 120,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build chronological validation splits using calendar-date boundaries.

    Walks backward from the final date in non-overlapping `block_days`-calendar-day
    windows. Calendar windows with fewer than `min_block_obs` observed rows (e.g., due
    to a missing month) are skipped rather than stretched across calendar gaps.
    Returns chronological `(train_pos, val_pos)` pairs.
    """
    idx = pd.DatetimeIndex(index)
    if len(idx) == 0:
        return []
    pos = np.arange(len(idx))
    splits: list[tuple[np.ndarray, np.ndarray]] = []
    block_end = idx[-1]
    earliest = idx[0]

    while len(splits) < n_blocks and block_end >= earliest:
        block_start = block_end - pd.Timedelta(days=block_days - 1)
        val_mask = (idx >= block_start) & (idx <= block_end)
        train_mask = idx < block_start
        if int(train_mask.sum()) < min_train_obs:
            break
        if int(val_mask.sum()) >= min_block_obs:
            splits.append((pos[train_mask], pos[val_mask]))
        block_end = block_start - pd.Timedelta(days=1)

    splits.reverse()
    return splits


# ---------------------------------------------------------------------------
# Scoring, quantile helpers, and event-window breakdowns
# ---------------------------------------------------------------------------


def clean_quantiles(preds: np.ndarray) -> np.ndarray:
    """Enforce nonnegative, non-crossing quantile predictions (rearrangement)."""
    arr = np.asarray(preds, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError(f"Expected (n, 3) quantile array, got shape {arr.shape}")
    return np.sort(np.clip(arr, 0.0, None), axis=1)


def pinball_daily(
    y: np.ndarray | pd.Series,
    preds: np.ndarray,
    quantiles: tuple[float, float, float] = QUANTILES,
) -> np.ndarray:
    """Mean pinball loss across `quantiles` for each day (proper scoring rule)."""
    y_arr = np.asarray(y, dtype=float)
    p = clean_quantiles(preds)
    q = np.asarray(quantiles, dtype=float)[None, :]
    diff = y_arr[:, None] - p
    return np.maximum(q * diff, (q - 1.0) * diff).mean(axis=1)


def score_predictions(
    y: np.ndarray | pd.Series,
    preds: np.ndarray,
    quantiles: tuple[float, float, float] = QUANTILES,
) -> dict[str, float]:
    """Compute pinball loss, median RMSE/MAE, raw 80% coverage, and interval width."""
    y_arr = np.asarray(y, dtype=float)
    p = clean_quantiles(preds)
    pb = pinball_daily(y_arr, p, quantiles)
    err = y_arr - p[:, 1]
    cov = (p[:, 0] <= y_arr) & (y_arr <= p[:, 2])
    return {
        "n_days": float(len(y_arr)),
        "pinball": float(np.mean(pb)),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "mae": float(np.mean(np.abs(err))),
        "coverage_80": float(np.mean(cov)),
        "mean_width": float(np.mean(p[:, 2] - p[:, 0])),
    }


def paired_metric_gain(
    y: pd.Series | np.ndarray,
    before_preds: np.ndarray,
    after_preds: np.ndarray,
    index: pd.DatetimeIndex,
    *,
    metric: str = "pinball",
    block_days: int = 14,
    n_boot: int = 2000,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Paired contiguous-block bootstrap CI for % loss reduction (positive = `after` wins).

    Supports `metric='pinball'` (expects (n, 3) arrays) and `metric='rmse'` (accepts
    either 1D point arrays or (n, 3) quantile arrays using column 1 as median/point).
    """
    y_arr = np.asarray(y, dtype=float)
    if metric == "pinball":
        old = pinball_daily(y_arr, before_preds)
        new = pinball_daily(y_arr, after_preds)
        point = 100.0 * (1.0 - new.mean() / old.mean()) if old.mean() > 0 else 0.0
        rows = contiguous_block_indices(index, block_days, n_boot, np.random.default_rng(seed))
        old_b = old[rows].mean(axis=1)
        new_b = new[rows].mean(axis=1)
        samples = 100.0 * (1.0 - new_b / np.where(old_b > 0, old_b, np.nan))
    elif metric == "rmse":
        b_pt = before_preds[:, 1] if np.ndim(before_preds) == 2 else np.asarray(before_preds, dtype=float)
        a_pt = after_preds[:, 1] if np.ndim(after_preds) == 2 else np.asarray(after_preds, dtype=float)
        old = (y_arr - b_pt) ** 2
        new = (y_arr - a_pt) ** 2
        point = 100.0 * (1.0 - np.sqrt(new.mean() / old.mean())) if old.mean() > 0 else 0.0
        rows = contiguous_block_indices(index, block_days, n_boot, np.random.default_rng(seed))
        old_b = old[rows].mean(axis=1)
        new_b = new[rows].mean(axis=1)
        samples = 100.0 * (1.0 - np.sqrt(new_b / np.where(old_b > 0, old_b, np.nan)))
    else:
        raise ValueError(f"Unsupported metric {metric!r}; use 'pinball' or 'rmse'.")

    low, high = np.nanpercentile(samples, [2.5, 97.5])
    return float(point), float(low), float(high)


def format_gain(gain: tuple[float, float, float]) -> str:
    return f"{gain[0]:+.1f}% ({gain[1]:+.1f} to {gain[2]:+.1f})"


def holiday_window_summary(
    y: pd.Series,
    before_preds: np.ndarray,
    after_preds: np.ndarray,
    X: pd.DataFrame,
    *,
    metric: str = "pinball",
    min_event_days: int = 3,
) -> pd.DataFrame:
    """Compare two forecasts separately across holiday and ordinary calendar windows."""
    idx = y.index
    y_arr = y.to_numpy(dtype=float)
    hol = X.loc[idx, "holiday"].to_numpy() > 0.5 if "holiday" in X.columns else np.zeros(len(idx), dtype=bool)
    before_hol = (
        X.loc[idx, "week_before_holiday"].to_numpy() > 0.5
        if "week_before_holiday" in X.columns
        else np.zeros(len(idx), dtype=bool)
    )
    after_hol = (
        X.loc[idx, "week_after_holiday"].to_numpy() > 0.5
        if "week_after_holiday" in X.columns
        else np.zeros(len(idx), dtype=bool)
    )
    is_wk = idx.day_of_week.to_numpy() < 5

    masks = {
        "Holiday (weekday)": hol & is_wk,
        "Holiday (weekend)": hol & ~is_wk,
        "Week before holiday": (~hol) & before_hol,
        "Week after holiday": (~hol) & (~before_hol) & after_hol,
        "Ordinary days": (~hol) & (~before_hol) & (~after_hol),
        "All days": np.ones(len(idx), dtype=bool),
    }

    rows = []
    for label, mask in masks.items():
        n = int(mask.sum())
        if n == 0:
            rows.append(
                {
                    "Window": label,
                    "Days": 0,
                    "Before": np.nan,
                    "After": np.nan,
                    "Gain (%)": np.nan,
                    "Evidence": "insufficient event evidence",
                }
            )
            continue
        if metric == "pinball":
            b_val = float(pinball_daily(y_arr[mask], before_preds[mask]).mean())
            a_val = float(pinball_daily(y_arr[mask], after_preds[mask]).mean())
        else:
            b_pt = before_preds[mask, 1] if np.ndim(before_preds) == 2 else before_preds[mask]
            a_pt = after_preds[mask, 1] if np.ndim(after_preds) == 2 else after_preds[mask]
            b_val = float(np.sqrt(np.mean((y_arr[mask] - b_pt) ** 2)))
            a_val = float(np.sqrt(np.mean((y_arr[mask] - a_pt) ** 2)))
        gain = 100.0 * (1.0 - a_val / b_val) if b_val > 0 else 0.0
        rows.append(
            {
                "Window": label,
                "Days": n,
                "Before": round(b_val, 3),
                "After": round(a_val, 3),
                "Gain (%)": round(gain, 2),
                "Evidence": "ok" if n >= min_event_days else "insufficient event evidence",
            }
        )
    return pd.DataFrame(rows).set_index("Window")


# ---------------------------------------------------------------------------
# Uniform probabilistic forecasters (all strictly past-only & leak-free)
# ---------------------------------------------------------------------------


def _residual_offsets(y: np.ndarray, yhat: np.ndarray, quantiles: tuple[float, float, float], window: int) -> np.ndarray:
    res = (y - yhat)[-window:]
    return np.quantile(res, quantiles)


class LassoResQModel:
    """Chronological-CV Lasso with scaling inside the pipeline + residual quantiles."""

    def __init__(
        self,
        *,
        cv_splits: int = 5,
        max_iter: int = 5000,
        res_window: int = 365,
        quantiles: tuple[float, float, float] = QUANTILES,
    ):
        self.cv_splits = cv_splits
        self.max_iter = max_iter
        self.res_window = res_window
        self.quantiles = quantiles
        self.columns_: list[str] = []
        self.pipe_: Pipeline | None = None
        self.mean_: float = 0.0
        self.offsets_: np.ndarray = np.zeros(len(quantiles))
        self.alpha_: float = np.nan
        self.coef_: pd.Series = pd.Series(dtype=float)

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "LassoResQModel":
        self.columns_ = list(X.columns)
        y_arr = y.to_numpy(dtype=float)
        self.mean_ = float(np.mean(y_arr))
        if len(self.columns_) == 0:
            self.pipe_ = None
            self.coef_ = pd.Series(dtype=float)
            self.alpha_ = np.nan
            yhat = np.full(len(y_arr), self.mean_)
            self.offsets_ = _residual_offsets(y_arr, yhat, self.quantiles, self.res_window)
            return self

        n_splits = min(self.cv_splits, max(2, len(y_arr) // 20))
        X_arr = X[self.columns_].to_numpy(dtype=float)
        # Cross-validate the entire pipeline so each scaler sees only its training prefix.
        search = GridSearchCV(
            Pipeline([("scaler", StandardScaler()), ("lasso", Lasso(max_iter=self.max_iter))]),
            {"lasso__alpha": np.geomspace(100, 0.001, 31)},
            cv=TimeSeriesSplit(n_splits=n_splits),
            scoring="neg_mean_squared_error",
            error_score="raise",
        ).fit(X_arr, y_arr)
        self.pipe_ = search.best_estimator_
        lasso = self.pipe_.named_steps["lasso"]
        self.alpha_ = float(lasso.alpha)
        self.coef_ = pd.Series(lasso.coef_, index=self.columns_, dtype=float)
        yhat = self.pipe_.predict(X_arr)
        self.offsets_ = _residual_offsets(y_arr, yhat, self.quantiles, self.res_window)
        return self

    def predict_point(self, X: pd.DataFrame) -> np.ndarray:
        if self.pipe_ is None or len(self.columns_) == 0:
            return np.full(len(X), max(0.0, self.mean_))
        return np.clip(self.pipe_.predict(X[self.columns_].to_numpy(dtype=float)), 0.0, None)

    def predict_quantiles(self, X: pd.DataFrame) -> np.ndarray:
        if self.pipe_ is None or len(self.columns_) == 0:
            base = np.full(len(X), self.mean_)
        else:
            base = self.pipe_.predict(X[self.columns_].to_numpy(dtype=float))
        return clean_quantiles(base[:, None] + self.offsets_[None, :])


class GBDTQuantileModel:
    """Three-quantile HistGradientBoostingRegressor set (non-crossing, nonnegative)."""

    def __init__(
        self,
        params: dict[str, Any] | None = None,
        *,
        quantiles: tuple[float, float, float] = QUANTILES,
    ):
        self.params = dict(GBDT_REG_PARAMS if params is None else params)
        self.quantiles = quantiles
        self.columns_: list[str] = []
        self.models_: list[HistGradientBoostingRegressor] = []
        self.fallback_q_: np.ndarray = np.zeros(len(quantiles))

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "GBDTQuantileModel":
        self.columns_ = list(X.columns)
        y_arr = y.to_numpy(dtype=float)
        self.fallback_q_ = np.quantile(y_arr, self.quantiles)
        if len(self.columns_) == 0:
            self.models_ = []
            return self
        X_arr = X[self.columns_].to_numpy(dtype=float)
        self.models_ = [
            HistGradientBoostingRegressor(**self.params, loss="quantile", quantile=float(q)).fit(X_arr, y_arr)
            for q in self.quantiles
        ]
        return self

    def predict_quantiles(self, X: pd.DataFrame) -> np.ndarray:
        if not self.models_:
            return clean_quantiles(np.tile(self.fallback_q_, (len(X), 1)))
        X_arr = X[self.columns_].to_numpy(dtype=float)
        raw = np.column_stack([m.predict(X_arr) for m in self.models_])
        return clean_quantiles(raw)

    def predict_point(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_quantiles(X)[:, 1]


class WeekdayAvgResQModel:
    """Per-weekday training mean + trailing residual quantiles."""

    def __init__(self, *, res_window: int = 365, quantiles: tuple[float, float, float] = QUANTILES):
        self.res_window = res_window
        self.quantiles = quantiles
        self.means_: pd.Series = pd.Series(dtype=float)
        self.global_mean_: float = 0.0
        self.offsets_: np.ndarray = np.zeros(len(quantiles))

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "WeekdayAvgResQModel":
        self.global_mean_ = float(y.mean())
        self.means_ = y.groupby(y.index.day_of_week).mean()
        yhat = self.means_.reindex(y.index.day_of_week).fillna(self.global_mean_).to_numpy(dtype=float)
        self.offsets_ = _residual_offsets(y.to_numpy(dtype=float), yhat, self.quantiles, self.res_window)
        return self

    def predict_quantiles(self, X: pd.DataFrame) -> np.ndarray:
        base = self.means_.reindex(X.index.day_of_week).fillna(self.global_mean_).to_numpy(dtype=float)
        return clean_quantiles(base[:, None] + self.offsets_[None, :])

    def predict_point(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_quantiles(X)[:, 1]


class MA7ResQModel:
    """7-day trailing moving average (`lastWeek_Usage / 7`) + trailing residual quantiles."""

    def __init__(self, *, res_window: int = 365, quantiles: tuple[float, float, float] = QUANTILES):
        self.res_window = res_window
        self.quantiles = quantiles
        self.offsets_: np.ndarray = np.zeros(len(quantiles))

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "MA7ResQModel":
        yhat = (X["lastWeek_Usage"] / 7.0).to_numpy(dtype=float)
        self.offsets_ = _residual_offsets(y.to_numpy(dtype=float), yhat, self.quantiles, self.res_window)
        return self

    def predict_quantiles(self, X: pd.DataFrame) -> np.ndarray:
        base = (X["lastWeek_Usage"] / 7.0).to_numpy(dtype=float)
        return clean_quantiles(base[:, None] + self.offsets_[None, :])

    def predict_point(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_quantiles(X)[:, 1]


def make_forecaster(kind: str, params: dict[str, Any] | None = None):
    """Instantiate one of the standard probabilistic forecasters."""
    if kind == "lasso_resq":
        return LassoResQModel(**(params or {}))
    if kind == "gbdt_reg":
        merged = {**GBDT_REG_PARAMS, **(params or {})}
        return GBDTQuantileModel(merged)
    if kind == "gbdt_untuned":
        merged = {**GBDT_UNTUNED_PARAMS, **(params or {})}
        return GBDTQuantileModel(merged)
    if kind == "weekday_avg":
        return WeekdayAvgResQModel(**(params or {}))
    if kind == "ma7":
        return MA7ResQModel(**(params or {}))
    raise ValueError(f"Unknown forecaster kind: {kind!r}")


# ---------------------------------------------------------------------------
# Stateless automated feature selectors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SelectionResult:
    method: str
    selected_groups: tuple[str, ...]
    selected_columns: tuple[str, ...]
    candidate_groups: tuple[str, ...]
    n_train: int
    n_runs: int
    diagnostics: dict[str, Any] = field(default_factory=dict)


def select_lasso_bootstrap(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    cv_splits: int = 5,
    block_days: int = 14,
    n_boot: int = 400,
    max_iter: int = 5000,
    seed: int = 42,
) -> SelectionResult:
    """Select columns with nonzero chronological-CV Lasso coef & 95% block-CI off zero.

    Uses contiguous (non-gap-crossing) block bootstrap and fits `StandardScaler` inside
    both the CV pipeline and every bootstrap resample.
    """
    runs = contiguous_runs(X.index)
    groups_map = group_columns_map(X.columns)
    model = LassoResQModel(cv_splits=cv_splits, max_iter=max_iter).fit(X, y)

    X_arr = X.to_numpy(dtype=float)
    y_arr = y.to_numpy(dtype=float)
    boot_idx = contiguous_block_indices(X.index, block_days, n_boot, np.random.default_rng(seed))
    draws = np.empty((n_boot, X.shape[1]), dtype=float)
    lasso = Lasso(alpha=model.alpha_, max_iter=max_iter)
    for b in range(n_boot):
        idx_b = boot_idx[b]
        Xb = X_arr[idx_b]
        yb = y_arr[idx_b]
        mean = Xb.mean(axis=0)
        std = Xb.std(axis=0)
        std = np.where(std > 0, std, 1.0)
        draws[b] = lasso.fit((Xb - mean) / std, yb).coef_

    low, high = np.percentile(draws, [2.5, 97.5], axis=0)
    coef = model.coef_.to_numpy()
    supported = (coef != 0.0) & ((low > 0.0) | (high < 0.0))
    selected_cols = tuple(c for c, ok in zip(X.columns, supported) if ok)
    selected_groups = tuple(g for g in groups_map if any(c in selected_cols for c in groups_map[g]))

    table = pd.DataFrame(
        {
            "Group": [group_of(c) for c in X.columns],
            "Coefficient": coef,
            "Low": low,
            "High": high,
            "Nonzero_rate": (draws != 0.0).mean(axis=0),
            "Selected": coef != 0.0,
            "Supported": supported,
        },
        index=X.columns,
    )
    return SelectionResult(
        method="lasso_block_bootstrap",
        selected_groups=selected_groups,
        selected_columns=selected_cols,
        candidate_groups=tuple(groups_map.keys()),
        n_train=len(X),
        n_runs=len(runs),
        diagnostics={"alpha": model.alpha_, "table": table},
    )


def select_group_tscv(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    model_kind: str = "gbdt_reg",
    metric: str = "pinball",
    core_groups: tuple[str, ...] = PAPER_GROUPS,
    cv_block_days: int = 28,
    n_cv_blocks: int = 4,
    min_block_obs: int = 14,
    min_train_obs: int = 120,
    min_gain_pct: float = 1.0,
) -> SelectionResult:
    """Model-matched group selector with one locked calendar-CV parsimony criterion.

    Evaluates `core_groups` plus every combination of up to 3 optional groups (or
    greedy forward selection if more than 3 optional groups exist) across contiguous
    calendar-date validation blocks. Admits the best optional combination iff its mean
    CV loss improves over `core_groups` by at least `min_gain_pct` (ties broken by
    fewest groups).
    """
    runs = contiguous_runs(X.index)
    groups_map = group_columns_map(X.columns)
    present_core = tuple(g for g in core_groups if g in groups_map)
    optional = [g for g in groups_map if g not in present_core]

    splits = calendar_cv_blocks(
        X.index,
        block_days=cv_block_days,
        n_blocks=n_cv_blocks,
        min_block_obs=min_block_obs,
        min_train_obs=min_train_obs,
    )
    if not splits:
        cols = tuple(columns_in(X, present_core))
        return SelectionResult(
            method=f"group_tscv_{model_kind}",
            selected_groups=present_core,
            selected_columns=cols,
            candidate_groups=tuple(groups_map.keys()),
            n_train=len(X),
            n_runs=len(runs),
            diagnostics={"cv_blocks": 0, "reason": "insufficient_history_for_cv"},
        )

    def eval_combo(combo: tuple[str, ...]) -> float:
        cols = columns_in(X, combo)
        block_scores = []
        for tr_pos, va_pos in splits:
            mod = make_forecaster(model_kind).fit(X.iloc[tr_pos][cols], y.iloc[tr_pos])
            preds = mod.predict_quantiles(X.iloc[va_pos][cols])
            y_va = y.iloc[va_pos].to_numpy(dtype=float)
            if metric == "pinball":
                block_scores.append(float(pinball_daily(y_va, preds).mean()))
            elif metric == "rmse":
                block_scores.append(float(np.sqrt(np.mean((y_va - preds[:, 1]) ** 2))))
            else:
                raise ValueError(f"Unsupported metric {metric!r}")
        return float(np.mean(block_scores))

    # Predefined lattice when <= 3 optional groups; greedy forward otherwise.
    cv_scores: dict[tuple[str, ...], float] = {}
    if len(optional) <= 3:
        combos: list[tuple[str, ...]] = [present_core]
        for r in range(1, len(optional) + 1):
            for extra in combinations(optional, r):
                combos.append(present_core + extra)
        for combo in combos:
            cv_scores[combo] = eval_combo(combo)
        base_score = cv_scores[present_core]
        best_combo = present_core
        best_gain = 0.0
        for combo, sc in cv_scores.items():
            if combo == present_core:
                continue
            gain = 100.0 * (1.0 - sc / base_score) if base_score > 0 else 0.0
            if gain >= min_gain_pct and (
                gain > best_gain + 1e-9 or (abs(gain - best_gain) <= 1e-9 and len(combo) < len(best_combo))
            ):
                best_combo, best_gain = combo, gain
    else:
        current = present_core
        base_score = eval_combo(current)
        cv_scores[current] = base_score
        remaining = list(optional)
        while remaining:
            step_best, step_gain = None, 0.0
            for g in remaining:
                cand = current + (g,)
                sc = eval_combo(cand)
                cv_scores[cand] = sc
                gain = 100.0 * (1.0 - sc / base_score) if base_score > 0 else 0.0
                if gain >= min_gain_pct and gain > step_gain:
                    step_best, step_gain = g, gain
            if step_best is None:
                break
            current = current + (step_best,)
            base_score = cv_scores[current]
            remaining.remove(step_best)
        best_combo = current
        best_gain = 100.0 * (1.0 - cv_scores[best_combo] / cv_scores[present_core])

    selected_cols = tuple(columns_in(X, best_combo))
    return SelectionResult(
        method=f"group_tscv_{model_kind}",
        selected_groups=best_combo,
        selected_columns=selected_cols,
        candidate_groups=tuple(groups_map.keys()),
        n_train=len(X),
        n_runs=len(runs),
        diagnostics={
            "cv_blocks": len(splits),
            "cv_scores": {" + ".join(k): round(v, 4) for k, v in cv_scores.items()},
            "best_gain_pct": round(best_gain, 2),
        },
    )


def select_features(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    method: str = "lasso_bootstrap",
    **kwargs: Any,
) -> SelectionResult:
    """Stateless dispatcher for automated predictor selection."""
    if method == "lasso_bootstrap":
        return select_lasso_bootstrap(X, y, **kwargs)
    if method == "group_tscv":
        return select_group_tscv(X, y, **kwargs)
    if method == "all":
        groups_map = group_columns_map(X.columns)
        return SelectionResult(
            method="all",
            selected_groups=tuple(groups_map.keys()),
            selected_columns=tuple(X.columns),
            candidate_groups=tuple(groups_map.keys()),
            n_train=len(X),
            n_runs=len(contiguous_runs(X.index)),
        )
    raise ValueError(f"Unknown selection method: {method!r}")


# ---------------------------------------------------------------------------
# Day-by-day fair MLOps cycle replay (Monitor -> Retrain -> Gate -> Shadow)
# ---------------------------------------------------------------------------


@dataclass
class CycleConfig:
    model_kind: str = "lasso_resq"
    selection_mode: str = "reselect"  # "all" | "freeze_first" | "reselect" | "fixed"
    selection_method: str = "lasso_bootstrap"
    selection_kwargs: dict[str, Any] = field(default_factory=dict)
    fixed_columns: tuple[str, ...] | None = None
    metric: str = "pinball"  # "pinball" | "rmse"
    retrain_schedule_days: int = 30
    min_days_between: int = 14
    monitor_window_days: int = 28
    alert_ratio: float = 1.5
    gate_days: int = 28
    min_gate_obs: int = 14
    gate_tolerance: float = 0.05
    shadow_days: int = 14
    expanding_window: bool = True
    sliding_window_days: int = 365
    hindsight_days: int = 30


@dataclass
class ReplayResult:
    daily: pd.DataFrame
    decisions: pd.DataFrame
    summary: dict[str, float]
    reference_score: float


def _metric_value(y_arr: np.ndarray, preds: np.ndarray, metric: str) -> float:
    if metric == "pinball":
        return float(pinball_daily(y_arr, preds).mean())
    if metric == "rmse":
        return float(np.sqrt(np.mean((y_arr - preds[:, 1]) ** 2)))
    raise ValueError(f"Unsupported metric {metric!r}")


def _window_slice(X: pd.DataFrame, y: pd.Series, before: pd.Timestamp, cfg: CycleConfig) -> tuple[pd.DataFrame, pd.Series]:
    mask = X.index < before
    if not cfg.expanding_window:
        mask &= X.index >= (before - pd.Timedelta(days=cfg.sliding_window_days))
    return X.loc[mask], y.loc[mask]


def _compute_reference_score(
    X: pd.DataFrame,
    y: pd.Series,
    replay_start: pd.Timestamp,
    cols: list[str],
    cfg: CycleConfig,
) -> float:
    """Measure pre-replay validation reference score strictly before `replay_start`."""
    pre_X = X.loc[X.index < replay_start]
    pre_y = y.loc[y.index < replay_start]
    splits = calendar_cv_blocks(
        pre_X.index,
        block_days=28,
        n_blocks=min(12, max(2, len(pre_X) // 45)),
        min_block_obs=14,
        min_train_obs=max(90, len(pre_X) // 3),
    )
    if not splits:
        mod = make_forecaster(cfg.model_kind).fit(pre_X[cols], pre_y)
        return _metric_value(pre_y.to_numpy(dtype=float), mod.predict_quantiles(pre_X[cols]), cfg.metric)

    ys, ps = [], []
    for tr_pos, va_pos in splits:
        mod = make_forecaster(cfg.model_kind).fit(pre_X.iloc[tr_pos][cols], pre_y.iloc[tr_pos])
        ys.append(pre_y.iloc[va_pos].to_numpy(dtype=float))
        ps.append(mod.predict_quantiles(pre_X.iloc[va_pos][cols]))
    return _metric_value(np.concatenate(ys), np.vstack(ps), cfg.metric)


def replay_selection_cycle(
    X: pd.DataFrame,
    y: pd.Series,
    replay_start: str | pd.Timestamp,
    cfg: CycleConfig,
) -> ReplayResult:
    """Replay day-by-day Monitor -> Retrain -> Select -> Gate -> Shadow -> Promote/Reject.

    Anti-leakage guarantees:
    - Feature selection and candidate gate training use strictly data `< gate_start`.
    - `gate_start = max(T - gate_days, champion_trained_until)` so the current champion
      is never evaluated in-sample on the gate window.
    - Shadow comparison pairs champion and challenger on identical post-gate days.
    """
    start_ts = pd.Timestamp(replay_start)
    replay_dates = X.index[X.index >= start_ts]
    if len(replay_dates) == 0:
        raise ValueError(f"No observations on or after replay_start={start_ts.date()}")

    def run_select(X_tr: pd.DataFrame, y_tr: pd.Series) -> SelectionResult:
        if cfg.selection_mode == "fixed":
            cols = tuple(cfg.fixed_columns or ())
            return SelectionResult(
                method="fixed",
                selected_groups=tuple(sorted({group_of(c) for c in cols})),
                selected_columns=cols,
                candidate_groups=tuple(group_columns_map(X_tr.columns).keys()),
                n_train=len(X_tr),
                n_runs=len(contiguous_runs(X_tr.index)),
            )
        if cfg.selection_mode == "all":
            return select_features(X_tr, y_tr, method="all")
        return select_features(X_tr, y_tr, method=cfg.selection_method, **cfg.selection_kwargs)

    # 0. Bootstrap strictly before replay_start
    X0, y0 = _window_slice(X, y, start_ts, cfg)
    init_sel = run_select(X0, y0)
    frozen_cols = list(init_sel.selected_columns)
    champion_cols = list(init_sel.selected_columns)
    champion_groups = init_sel.selected_groups
    champion_model = make_forecaster(cfg.model_kind).fit(X0[champion_cols], y0)
    champion_id = 1
    champion_trained_until = start_ts
    last_train = start_ts
    ref_score = _compute_reference_score(X, y, start_ts, champion_cols, cfg)

    challenger_model = None
    challenger_cols: list[str] = []
    challenger_groups: tuple[str, ...] = ()
    challenger_id: int | None = None
    challenger_reason: str = ""
    challenger_gate_info: dict[str, Any] = {}
    shadow_start: pd.Timestamp | None = None
    shadow_dates: list[pd.Timestamp] = []
    shadow_champ_preds: list[np.ndarray] = []
    shadow_chall_preds: list[np.ndarray] = []
    next_version = 2

    recent_dates: list[pd.Timestamp] = []
    recent_preds: list[np.ndarray] = []
    recent_actuals: list[float] = []
    alert_active = False

    daily_rows: list[dict[str, Any]] = []
    decision_rows: list[dict[str, Any]] = []
    # Keep model snapshots for post-hoc hindsight evaluation (dev replay only).
    shadow_snapshots: list[tuple[int, Any, list[str], Any, list[str], pd.Timestamp]] = []

    prev_champ_pred: tuple[pd.Timestamp, np.ndarray] | None = None
    prev_chall_pred: tuple[pd.Timestamp, np.ndarray] | None = None
    short_gate_logged_for: pd.Timestamp | None = None

    for T in replay_dates:
        # 1. Score previous forecast day (if available) & update monitoring window
        new_alert = False
        if prev_champ_pred is not None:
            d_prev, p_champ = prev_champ_pred
            y_prev = float(y.loc[d_prev])
            recent_dates.append(d_prev)
            recent_preds.append(p_champ)
            recent_actuals.append(y_prev)

            # Keep observations inside the trailing monitor_window_days calendar window
            cutoff_mon = d_prev - pd.Timedelta(days=cfg.monitor_window_days - 1)
            while recent_dates and recent_dates[0] < cutoff_mon:
                recent_dates.pop(0)
                recent_preds.pop(0)
                recent_actuals.pop(0)

            if challenger_model is not None and prev_chall_pred is not None and prev_chall_pred[0] == d_prev:
                shadow_dates.append(d_prev)
                shadow_champ_preds.append(p_champ)
                shadow_chall_preds.append(prev_chall_pred[1])

            if len(recent_actuals) >= cfg.min_gate_obs:
                roll_score = _metric_value(np.array(recent_actuals), np.vstack(recent_preds), cfg.metric)
                over = roll_score > cfg.alert_ratio * ref_score
                if over and not alert_active:
                    new_alert = True
                alert_active = over

        # 2. Resolve shadow if >= shadow_days elapsed
        if challenger_model is not None and shadow_start is not None and (T - shadow_start).days >= cfg.shadow_days and shadow_dates:
            y_sh = y.loc[shadow_dates].to_numpy(dtype=float)
            p_ch = np.vstack(shadow_champ_preds)
            p_cl = np.vstack(shadow_chall_preds)
            sh_champ_s = _metric_value(y_sh, p_ch, cfg.metric)
            sh_chall_s = _metric_value(y_sh, p_cl, cfg.metric)
            promoted = sh_chall_s <= sh_champ_s

            row_idx = len(decision_rows)
            decision_rows.append(
                {
                    "decision_date": T,
                    "retrain_date": shadow_start,
                    "trigger": challenger_reason,
                    "challenger_id": challenger_id,
                    "champion_id": champion_id,
                    **challenger_gate_info,
                    "shadow_days": len(shadow_dates),
                    "shadow_champion": round(sh_champ_s, 4),
                    "shadow_challenger": round(sh_chall_s, 4),
                    "decision": "promote" if promoted else "reject",
                    "selected_groups": ", ".join(challenger_groups),
                    "selected_columns": ", ".join(challenger_cols),
                    "n_selected": len(challenger_cols),
                }
            )
            shadow_snapshots.append(
                (row_idx, champion_model, list(champion_cols), challenger_model, list(challenger_cols), T)
            )
            if promoted:
                champion_model = challenger_model
                champion_cols = list(challenger_cols)
                champion_groups = challenger_groups
                champion_id = int(challenger_id)
                champion_trained_until = shadow_start

            challenger_model = None
            challenger_cols = []
            challenger_groups = ()
            challenger_id = None
            shadow_start = None
            shadow_dates, shadow_champ_preds, shadow_chall_preds = [], [], []
            prev_chall_pred = None

        # 3. Retrain trigger -> Select -> Fair Gate
        since = (T - last_train).days
        reason: str | None = None
        if since >= cfg.retrain_schedule_days:
            reason = "schedule"
        elif new_alert and since >= cfg.min_days_between:
            reason = "alert:error_too_high"

        if reason is not None and challenger_model is None:
            gate_start = max(T - pd.Timedelta(days=cfg.gate_days), champion_trained_until)
            gate_idx = X.index[(X.index >= gate_start) & (X.index < T)]
            n_gate_hol = int((X.loc[gate_idx, "holiday"] > 0.5).sum()) if ("holiday" in X.columns and len(gate_idx)) else 0

            if len(gate_idx) < cfg.min_gate_obs:
                if short_gate_logged_for != last_train:
                    short_gate_logged_for = last_train
                    decision_rows.append(
                        {
                            "decision_date": T,
                            "retrain_date": T,
                            "trigger": reason,
                            "challenger_id": None,
                            "champion_id": champion_id,
                            "n_train_select": len(_window_slice(X, y, gate_start, cfg)[0]),
                            "gate_days": len(gate_idx),
                            "gate_holiday_days": n_gate_hol,
                            "gate_event_evidence": "insufficient event evidence" if n_gate_hol == 0 else "ok",
                            "gate_champion": np.nan,
                            "gate_candidate": np.nan,
                            "shadow_days": 0,
                            "shadow_champion": np.nan,
                            "shadow_challenger": np.nan,
                            "decision": "gate_too_short",
                            "selected_groups": ", ".join(champion_groups),
                            "selected_columns": ", ".join(champion_cols),
                            "n_selected": len(champion_cols),
                        }
                    )
            else:
                short_gate_logged_for = None
                X_sel, y_sel = _window_slice(X, y, gate_start, cfg)
                if cfg.selection_mode == "freeze_first":
                    cand_cols = list(frozen_cols)
                    cand_groups = init_sel.selected_groups
                else:
                    sel = run_select(X_sel, y_sel)
                    cand_cols = list(sel.selected_columns)
                    cand_groups = sel.selected_groups

                cand_gate_model = make_forecaster(cfg.model_kind).fit(X_sel[cand_cols], y_sel)
                y_gate = y.loc[gate_idx].to_numpy(dtype=float)
                p_gate_cand = cand_gate_model.predict_quantiles(X.loc[gate_idx, cand_cols])
                p_gate_champ = champion_model.predict_quantiles(X.loc[gate_idx, champion_cols])
                g_cand = _metric_value(y_gate, p_gate_cand, cfg.metric)
                g_champ = _metric_value(y_gate, p_gate_champ, cfg.metric)
                gate_pass = g_cand <= g_champ * (1.0 + cfg.gate_tolerance)

                gate_info = {
                    "n_train_select": len(X_sel),
                    "gate_days": len(gate_idx),
                    "gate_holiday_days": n_gate_hol,
                    "gate_event_evidence": "insufficient event evidence" if n_gate_hol == 0 else "ok",
                    "gate_champion": round(g_champ, 4),
                    "gate_candidate": round(g_cand, 4),
                }
                if gate_pass:
                    X_full, y_full = _window_slice(X, y, T, cfg)
                    challenger_model = make_forecaster(cfg.model_kind).fit(X_full[cand_cols], y_full)
                    challenger_cols = list(cand_cols)
                    challenger_groups = cand_groups
                    challenger_id = next_version
                    next_version += 1
                    challenger_reason = reason
                    challenger_gate_info = gate_info
                    shadow_start = T
                    shadow_dates, shadow_champ_preds, shadow_chall_preds = [], [], []
                else:
                    decision_rows.append(
                        {
                            "decision_date": T,
                            "retrain_date": T,
                            "trigger": reason,
                            "challenger_id": None,
                            "champion_id": champion_id,
                            **gate_info,
                            "shadow_days": 0,
                            "shadow_champion": np.nan,
                            "shadow_challenger": np.nan,
                            "decision": "gate_fail",
                            "selected_groups": ", ".join(cand_groups),
                            "selected_columns": ", ".join(cand_cols),
                            "n_selected": len(cand_cols),
                        }
                    )
                last_train = T

        # 4. Forecast day T
        row_X = X.loc[[T]]
        p_champ_T = champion_model.predict_quantiles(row_X[champion_cols])[0]
        prev_champ_pred = (T, p_champ_T)
        if challenger_model is not None:
            p_chall_T = challenger_model.predict_quantiles(row_X[challenger_cols])[0]
            prev_chall_pred = (T, p_chall_T)
        else:
            prev_chall_pred = None

        y_T = float(y.loc[T])
        pb_T = float(pinball_daily(np.array([y_T]), p_champ_T[None, :])[0])
        daily_rows.append(
            {
                "date": T,
                "actual": y_T,
                "q10": float(p_champ_T[0]),
                "q50": float(p_champ_T[1]),
                "q90": float(p_champ_T[2]),
                "pinball": pb_T,
                "sq_err": float((y_T - p_champ_T[1]) ** 2),
                "covered": int(p_champ_T[0] <= y_T <= p_champ_T[2]),
                "champion_id": champion_id,
                "n_active_cols": len(champion_cols),
                "active_groups": ", ".join(champion_groups),
                "active_columns": ", ".join(champion_cols),
            }
        )

    daily = pd.DataFrame(daily_rows).set_index("date")
    decisions = pd.DataFrame(decision_rows)

    # Post-hoc hindsight check over the next `hindsight_days` (strictly inside dev replay dates).
    if len(decisions) > 0:
        decisions["hindsight_days"] = 0
        decisions["hindsight_champion"] = np.nan
        decisions["hindsight_challenger"] = np.nan
        decisions["hindsight_correct"] = pd.NA
        for row_idx, m_champ, c_champ, m_chall, c_chall, dec_date in shadow_snapshots:
            hs_end = dec_date + pd.Timedelta(days=cfg.hindsight_days)
            hs_idx = X.index[(X.index >= dec_date) & (X.index < hs_end)]
            if len(hs_idx) < 7:
                continue
            y_hs = y.loc[hs_idx].to_numpy(dtype=float)
            s_champ = _metric_value(y_hs, m_champ.predict_quantiles(X.loc[hs_idx, c_champ]), cfg.metric)
            s_chall = _metric_value(y_hs, m_chall.predict_quantiles(X.loc[hs_idx, c_chall]), cfg.metric)
            decisions.loc[row_idx, "hindsight_days"] = len(hs_idx)
            decisions.loc[row_idx, "hindsight_champion"] = round(s_champ, 4)
            decisions.loc[row_idx, "hindsight_challenger"] = round(s_chall, 4)
            was_promoted = decisions.loc[row_idx, "decision"] == "promote"
            chall_actually_better = s_chall <= s_champ
            decisions.loc[row_idx, "hindsight_correct"] = bool(was_promoted == chall_actually_better)

    summary = score_predictions(daily["actual"], daily[["q10", "q50", "q90"]].to_numpy())
    if len(decisions) > 0:
        summary["n_promote"] = float((decisions["decision"] == "promote").sum())
        summary["n_reject"] = float((decisions["decision"] == "reject").sum())
        summary["n_gate_fail"] = float((decisions["decision"] == "gate_fail").sum())
        summary["n_gate_short"] = float((decisions["decision"] == "gate_too_short").sum())
        hs = decisions["hindsight_correct"].dropna()
        summary["hindsight_accuracy"] = float(hs.mean()) if len(hs) else np.nan
    else:
        summary["n_promote"] = summary["n_reject"] = summary["n_gate_fail"] = summary["n_gate_short"] = 0.0
        summary["hindsight_accuracy"] = np.nan

    return ReplayResult(daily=daily, decisions=decisions, summary=summary, reference_score=ref_score)


# ---------------------------------------------------------------------------
# Rule calibration checks: pure noise & planted effects (linear + collinear)
# ---------------------------------------------------------------------------


def make_shifted_noise_columns(X: pd.DataFrame, rng: np.random.Generator, min_shift: int = 60) -> pd.DataFrame:
    """Create realistic autocorrelated pure-noise columns by circularly shifting non-weekdays."""
    cols = [c for c in X.columns if group_of(c) != "Weekday"]
    hi = max(min_shift + 1, len(X) - min_shift)
    return pd.DataFrame(
        {f"noise_{c}": np.roll(X[c].to_numpy(), int(rng.integers(min_shift, hi))) for c in cols},
        index=X.index,
    )


def run_noise_calibration(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    selector_fn: Callable[[pd.DataFrame, pd.Series], SelectionResult],
    n_runs: int = 20,
    seed: int = 42,
) -> dict[str, float]:
    """Measure how often `selector_fn` picks pure shifted-noise columns/groups."""
    rng = np.random.default_rng(seed)
    any_noise, frac_noise = [], []
    for _ in range(n_runs):
        noise_df = make_shifted_noise_columns(X, rng)
        res = selector_fn(X.join(noise_df), y)
        picked = [c for c in res.selected_columns if c.startswith("noise_")]
        any_noise.append(float(len(picked) > 0))
        frac_noise.append(len(picked) / max(1, noise_df.shape[1]))
    return {
        "any_noise_rate": float(np.mean(any_noise)),
        "mean_noise_col_rate": float(np.mean(frac_noise)),
    }


def _score_group_combo_cv(
    X: pd.DataFrame,
    y: pd.Series,
    combo: tuple[str, ...],
    splits: list[tuple[np.ndarray, np.ndarray]],
    model_kind: str,
    metric: str,
) -> float:
    cols = columns_in(X, combo)
    block_scores = []
    for tr_pos, va_pos in splits:
        mod = make_forecaster(model_kind).fit(X.iloc[tr_pos][cols], y.iloc[tr_pos])
        preds = mod.predict_quantiles(X.iloc[va_pos][cols])
        y_va = y.iloc[va_pos].to_numpy(dtype=float)
        if metric == "pinball":
            block_scores.append(float(pinball_daily(y_va, preds).mean()))
        elif metric == "rmse":
            block_scores.append(float(np.sqrt(np.mean((y_va - preds[:, 1]) ** 2))))
        else:
            raise ValueError(f"Unsupported metric {metric!r}")
    return float(np.mean(block_scores))


def run_group_addition_calibration(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    model_kind: str = "gbdt_reg",
    metric: str = "pinball",
    core_groups: tuple[str, ...] = PAPER_GROUPS,
    cv_block_days: int = 28,
    n_cv_blocks: int = 3,
    min_block_obs: int = 14,
    min_train_obs: int = 120,
    min_gain_pct: float = 1.0,
    effect_sds: tuple[float, ...] = (0.15, 0.25, 0.40),
    n_noise_runs: int = 12,
    n_signal_runs: int = 8,
    seed: int = 42,
) -> tuple[dict[str, float], pd.DataFrame]:
    """Calibrate whether `select_group_tscv` admits a newly proposed noise or signal group.

    Caches the baseline CV score of the incumbent selected groups on `(X, y)` once, then
    evaluates adding the synthetic `Noise` or `Planted` group across identical calendar CV
    blocks with the exact `min_gain_pct` decision rule.
    """
    splits = calendar_cv_blocks(
        X.index,
        block_days=cv_block_days,
        n_blocks=n_cv_blocks,
        min_block_obs=min_block_obs,
        min_train_obs=min_train_obs,
    )
    incumbent = select_group_tscv(
        X,
        y,
        model_kind=model_kind,
        metric=metric,
        core_groups=core_groups,
        cv_block_days=cv_block_days,
        n_cv_blocks=n_cv_blocks,
        min_block_obs=min_block_obs,
        min_train_obs=min_train_obs,
        min_gain_pct=min_gain_pct,
    )
    base_groups = incumbent.selected_groups
    base_score = _score_group_combo_cv(X, y, base_groups, splits, model_kind, metric)

    rng = np.random.default_rng(seed)
    noise_picked = []
    for _ in range(n_noise_runs):
        noise_df = make_shifted_noise_columns(X, rng)
        X_aug = X.join(noise_df)
        sc = _score_group_combo_cv(X_aug, y, base_groups + ("Noise",), splits, model_kind, metric)
        gain = 100.0 * (1.0 - sc / base_score) if base_score > 0 else 0.0
        noise_picked.append(float(gain >= min_gain_pct))
    noise_rate = float(np.mean(noise_picked))
    noise_summary = {"any_noise_rate": noise_rate, "mean_noise_col_rate": noise_rate}

    y_sd = float(y.std(ddof=0))
    ref = X["yesterday_Usage"].to_numpy(dtype=float) if "yesterday_Usage" in X.columns else np.zeros(len(X))
    ref_std = (ref - ref.mean()) / (ref.std(ddof=0) if ref.std(ddof=0) > 0 else 1.0)

    power_rows = []
    for mode in ("independent", "collinear"):
        for eff in effect_sds:
            hits = []
            for _ in range(n_signal_runs):
                eps = rng.standard_normal(len(X))
                sig = eps if mode == "independent" else (0.8 * ref_std + 0.6 * eps)
                sig = (sig - sig.mean()) / sig.std(ddof=0)
                X_aug = X.assign(planted_signal=sig)
                y_aug = pd.Series(y.to_numpy(dtype=float) + eff * y_sd * sig, index=y.index)
                # Base score on y_aug (without planted_signal) vs with planted_signal
                sc_base = _score_group_combo_cv(X_aug, y_aug, base_groups, splits, model_kind, metric)
                sc_with = _score_group_combo_cv(X_aug, y_aug, base_groups + ("Planted",), splits, model_kind, metric)
                gain = 100.0 * (1.0 - sc_with / sc_base) if sc_base > 0 else 0.0
                hits.append(float(gain >= min_gain_pct))
            power_rows.append({"Effect (y SD)": eff, "Mode": mode, "Detection rate": float(np.mean(hits))})

    return noise_summary, pd.DataFrame(power_rows)


def run_planted_signal_calibration(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    selector_fn: Callable[[pd.DataFrame, pd.Series], SelectionResult],
    effect_sds: tuple[float, ...] = (0.15, 0.25, 0.40),
    mode: str = "independent",  # "independent" | "collinear"
    n_runs: int = 16,
    seed: int = 42,
) -> pd.DataFrame:
    """Measure detection power for a synthetic planted predictor of known SD effect size.

    - `mode='independent'`: standard normal signal independent of existing predictors.
    - `mode='collinear'`: signal correlated (r ≈ 0.8) with `yesterday_Usage`, exposing
      collinearity attenuation transparently.
    """
    rng = np.random.default_rng(seed)
    y_sd = float(y.std(ddof=0))
    ref = X["yesterday_Usage"].to_numpy(dtype=float) if "yesterday_Usage" in X.columns else np.zeros(len(X))
    ref_std = (ref - ref.mean()) / (ref.std(ddof=0) if ref.std(ddof=0) > 0 else 1.0)

    rows = []
    for eff in effect_sds:
        detected = []
        for _ in range(n_runs):
            eps = rng.standard_normal(len(X))
            sig = eps if mode == "independent" else (0.8 * ref_std + 0.6 * eps)
            sig = (sig - sig.mean()) / sig.std(ddof=0)
            X_aug = X.assign(planted_signal=sig)
            y_aug = pd.Series(y.to_numpy(dtype=float) + eff * y_sd * sig, index=y.index)
            res = selector_fn(X_aug, y_aug)
            detected.append(float("planted_signal" in res.selected_columns))
        rows.append({"Effect (y SD)": eff, "Mode": mode, "Detection rate": float(np.mean(detected))})
    return pd.DataFrame(rows)
