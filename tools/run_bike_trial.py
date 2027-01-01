"""One-day-ahead transfer trial on UCI Bike Sharing. Print aggregate results only."""

import argparse
import hashlib
import io
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import interval_metrics, pinball_daily
from bloodcast.features import BASELINE_COLUMNS, build_features
from bloodcast.models import quantile_model_spec
from bloodcast.ops import calibration, monitor

URL = "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip"
SHA256 = "b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401"
START = "2012-01-01"
QUANTILES = [0.1, 0.5, 0.9]


def demand(archive: bytes) -> pd.Series:
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise ValueError("Unexpected UCI archive SHA-256")
    with ZipFile(io.BytesIO(archive)) as source, source.open("day.csv") as daily:
        y = pd.read_csv(
            daily, usecols=["dteday", "cnt"], index_col="dteday", parse_dates=["dteday"]
        )["cnt"]
    if not y.index.equals(pd.date_range("2011-01-01", "2012-12-31")):
        raise ValueError("Expected one row per day in 2011 and 2012")
    if not pd.api.types.is_integer_dtype(y) or (y < 0).any() or y.isna().any():
        raise ValueError("Expected nonnegative counts")
    return y


def forecasts(frame, every, *, anchor=None):
    spec = quantile_model_spec(
        {
            "kind": "gradient_boosting",
            "params": {"random_state": 0},
            "target_anchor": anchor,
        },
        QUANTILES,
    )
    out = rolling_origin_quantiles(frame, spec, START, every)
    raw = out[QUANTILES].to_numpy()
    bounds, _, _ = calibration.run(
        raw, out["y_true"].to_numpy(), target_alpha=0.2, gamma=0, window=56
    )
    served = raw.copy()
    served[:, [0, 2]] = bounds
    return raw, served


def metrics(actual, predictions):
    y = actual.to_numpy()
    lo, median, hi = predictions.T
    interval = interval_metrics(y, lo, hi, nominal=0.8)
    misses = pd.DataFrame(
        {"upper_misses": y > hi, "lower_misses": y < lo}, index=actual.index
    )
    rules = {"upper_misses": 6, "lower_misses": 6}
    windows = misses.rolling(28).sum().dropna()
    flagged = sum(
        bool(monitor.evaluate_rules(day, counts.to_dict(), rules))
        for day, counts in windows.iterrows()
    )
    return {
        "days": len(y),
        "pinball": pinball_daily(y, predictions, QUANTILES).mean(),
        "mae": np.abs(y - median).mean(),
        "coverage": interval["coverage"],
        "width": interval["width"],
        "above": misses.upper_misses.sum(),
        "below": misses.lower_misses.sum(),
        "windows": len(windows),
        "flagged_days": flagged,
    }


def trial(y):
    frame = build_features(y, None, {})
    actual = y.loc[START:]
    if not frame.loc[START:].index.equals(actual.index):
        raise ValueError("Missing forecast dates")
    rows = []
    for schedule, every in [("fixed", len(actual)), ("refit_28d", 28)]:
        raw, served = forecasts(frame, every)
        for bounds, predictions in [("raw", raw), ("cqr_56d", served)]:
            rows.append(
                {"schedule": schedule, "bounds": bounds, **metrics(actual, predictions)}
            )
    return pd.DataFrame(rows)


def point_comparison(y):
    """Separate the effect of a moving target anchor from the refit schedule."""
    frame = build_features(y, None, {})
    actual = y.loc[START:]
    predictors = {
        name: frame.loc[actual.index, col] for name, col in BASELINE_COLUMNS.items()
    }
    for target, anchor in [("direct", None), ("residual", "roll_mean_7")]:
        for schedule, every in [("fixed", len(actual)), ("refit_28d", 28)]:
            raw, _ = forecasts(frame, every, anchor=anchor)
            predictors[f"{target}_{schedule}"] = raw[:, 1]
    errors = pd.DataFrame(predictors, index=actual.index).sub(actual, axis=0).abs()
    scores = errors.groupby(errors.index.quarter).mean().T.add_prefix("q")
    scores.insert(0, "mae", errors.mean())
    return scores.rename_axis("method").reset_index()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--point", action="store_true", help="Compare point forecasts by quarter"
    )
    args = parser.parse_args()
    with urlopen(URL, timeout=30) as response:
        series = demand(response.read())
    results = point_comparison(series) if args.point else trial(series)
    print(results.to_csv(index=False, float_format="%.6f"), end="")
