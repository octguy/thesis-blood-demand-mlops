"""How much does the rule that fills a missing day change the forecasts? Measured on 2018 only.

    python tools/imputation_sensitivity.py [--config configs/public/ops_zenodo_dev2018.yaml]
                                           [--out reports/zenodo_imputation_sensitivity.csv]

On the first day of each month of 2018 the observation is removed and filled by each rule. One model, trained on the days
before it, then forecasts the next 28 days, once from the complete series and once from each filled series. The source is
cut at 31/12/2018 before anything else, so no 2019 value is read.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from bloodcast import sources
from bloodcast.evaluate import pinball_daily
from bloodcast.features import build_features
from bloodcast.models import make_model, quantile_model_spec
from bloodcast.pipeline import _resolve_config, _series_frame

ROWS_TO_2018 = 1096  # 01/01/2016 to 31/12/2018, one row a day
HORIZON = 28
CURRENT = "same_weekday_last_week"


def _back(y, day, days):
    return float(y[day - pd.Timedelta(days=days)])


RULES = {
    CURRENT: lambda y, day: _back(y, day, 7),
    "previous_day": lambda y, day: _back(y, day, 1),
    "median_same_weekday_4_weeks": lambda y, day: float(np.median([_back(y, day, k) for k in (7, 14, 21, 28)])),
}


def study(config) -> pd.DataFrame:
    ops = yaml.safe_load(Path(config).read_text(encoding="utf-8"))
    pipe = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8")))
    pipe["source"]["nrows"] = ROWS_TO_2018
    data = sources.load(pipe["source"])
    y, imputed = _series_frame(data, ops["target_series"])
    if len(imputed) or y.index[-1] != pd.Timestamp("2018-12-31"):
        raise ValueError(f"expected a complete series to 2018-12-31, got {len(imputed)} gaps to {y.index[-1].date()}")
    quantiles = ops["quantiles"]
    complete = build_features(y, data.exog, pipe["features"])
    rows = []
    for day in pd.date_range("2018-01-01", "2018-12-01", freq="MS"):
        model = make_model(quantile_model_spec(ops["model"], quantiles)).fit(complete[complete.index < day].dropna(subset=["y"]))
        ahead = pd.date_range(day + pd.Timedelta(days=1), periods=HORIZON)
        base = model.predict(complete.loc[ahead])
        for name, rule in RULES.items():
            filled = y.copy()
            filled[day] = rule(y, day)
            forecast = model.predict(build_features(filled, data.exog, pipe["features"]).loc[ahead])
            rows.append({
                "missing_day": str(day.date()), "rule": name, "actual": y[day], "filled": filled[day], "days": len(ahead),
                "complete_pinball": pinball_daily(y[ahead], base, quantiles).mean(),
                "pinball": pinball_daily(y[ahead], forecast, quantiles).mean(),
                "largest_forecast_change": np.abs(forecast - base).max(),
            })
    out = pd.DataFrame(rows)
    out.insert(7, "pinball_change", out.pinball - out.complete_pinball)
    return out


def verdict(rows) -> pd.DataFrame:
    """The rule fixed beforehand: clearly worse means more than 1% on average AND worse in at least 8 of 12 months."""
    wide = rows.pivot(index="missing_day", columns="rule", values="pinball")
    current = wide[CURRENT]
    out = []
    for name in wide.columns.drop(CURRENT):
        ratio, worse = current.mean() / wide[name].mean() - 1, int((current > wide[name]).sum())
        out.append({"alternative": name, "current_worse_by": ratio, "months_current_worse": worse,
                    "current_clearly_worse": ratio > 0.01 and worse >= 8})
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/public/ops_zenodo_dev2018.yaml")
    ap.add_argument("--out", type=Path, default=Path("reports/zenodo_imputation_sensitivity.csv"))
    args = ap.parse_args()
    rows = study(args.config)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(args.out, index=False)
    print(rows.groupby("rule", sort=False).agg(pinball=("pinball", "mean"), complete=("complete_pinball", "mean"),
                                               change=("pinball_change", "mean"), largest=("largest_forecast_change", "max")))
    print(verdict(rows).to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
