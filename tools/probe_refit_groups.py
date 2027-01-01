"""Exploratory: which group of inputs does refitting the quantile regression correct?

    python tools/probe_refit_groups.py CSV > groups.csv

The copy of the first day is kept and only the coefficients of one group are taken from each refit. They are centred on the first
training panel, so a group cannot carry a general shift; "intercept" is that shift. Gains are paired daily pinball after the
56-day calibration, against the kept copy. One group at a time: gains need not add up, and do not say why demand changed.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import run_robustness_study as t
from probe_retraining import Q

from bloodcast import policy
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import pinball_daily

GROUPS = {"weekday": ("weekday_",), "holiday": ("holiday", "week_before", "week_after"), "recent demand": ("dev_",), "weather": ("exog_",)}


def group_of(column):
    return next(name for name, starts in GROUPS.items() if column.startswith(starts))


def lines(model):
    """Coefficients and intercepts in the units of the inputs: inputs x quantiles."""
    coefficients, intercepts = [], []
    for member in model.inner.members:
        scaler, fit = member.model[0], member.model[1]
        beta = fit.coef_ / scaler.scale_
        coefficients.append(beta)
        intercepts.append(fit.intercept_ - beta @ scaler.mean_)
    return member.columns, np.array(coefficients).T, np.array(intercepts)


def hybrids(frame, gaps, spec, start, end, step):
    out, first = {}, {}

    def capture(model, fold, origin, train, test, preds):
        columns, beta, base = lines(model)
        if fold == 0:
            first.update(columns=columns, beta=beta, base=base, centre=train[columns].mean().to_numpy())
        x, level = test[columns].to_numpy(float), test[model.anchor].to_numpy(float)[:, None]
        delta, centre = beta - first["beta"], first["centre"]
        old = level + first["base"] + x @ first["beta"]
        parts = {"intercept": np.broadcast_to(base - first["base"] + centre @ delta, old.shape)}
        for name in dict.fromkeys(map(group_of, columns)):
            chosen = np.array([group_of(c) == name for c in columns])
            parts[name] = (x - centre)[:, chosen] @ delta[chosen]
        np.testing.assert_allclose(np.sort(np.maximum(0, old + sum(parts.values())), axis=1), preds, atol=1e-7)
        for name, part in {"kept": 0, **parts, "all": sum(parts.values())}.items():
            out.setdefault(name, []).append(pd.DataFrame(np.sort(np.maximum(0, old + part), axis=1), index=test.index, columns=Q))

    rolling_origin_quantiles(frame, spec, start, step, end, gaps, capture=capture)
    return {name: pd.concat(parts) for name, parts in out.items()}


def gains(frame, gaps, spec, start, end, *, cadence=90, warmup=112, window=56):
    start, day = pd.Timestamp(start), pd.Timedelta(days=1)
    warm = hybrids(frame, gaps, spec, start - warmup * day, start - day, cadence)
    year = hybrids(frame, gaps, spec, start, end, cadence)
    losses = {}
    for name in year:
        raw = pd.concat([warm[name], year[name]])
        y = frame["y"].mask(frame.index.isin(gaps)).loc[raw.index]
        days = y.loc[start:].dropna().index
        losses[name] = pinball_daily(y.loc[days], policy.served_quantiles(raw, y, window).loc[days], Q)
    losses = pd.DataFrame(losses, index=days)
    return losses.rsub(losses["kept"], axis=0).drop(columns="kept"), losses["kept"]


def public(path):
    identity = t.read(t.OUT / "T5/result.yaml")
    if t.study.file_hash(path) != identity["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    parts = []
    for year in plan["years"]:
        s = t.nightly.resolve(year, plan, cfg, rules, identity)
        s["source"]["path"] = str(path)
        frame, gaps = t.nightly.make_frame(s)
        parts.append(gains(frame, gaps, s["specs"][t.QR], s["start"], s["end"]))
    return pd.concat([g for g, _ in parts]), pd.concat([k for _, k in parts]), rules["bootstrap"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    daily, _, boot = public(ap.parse_args().csv)
    pd.DataFrame([{"group": g, "days": len(daily), **t.compare(daily[g], boot, boot["draws"])} for g in daily]).to_csv(sys.stdout, index=False, float_format="%.6f")
