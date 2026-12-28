"""Post hoc numerical sensitivity check for the single retained G15 ARIMAX order."""

import argparse
from pathlib import Path

import run_gaps_e as e  # isort: split

import numpy as np
import pandas as pd
from gaps_e_models import GRID, OUTSIDE, Q
from statsforecast.arima import Arima
from statsmodels.tsa.statespace.sarimax import SARIMAX

CHECK = "97d9e983da943f3b60d3d6ba52c386d180d8fea9"
COMMAND = 'nice -n 15 python tools/gaps_e_convergence.py --source "$SOURCE" --work "$WORK"'
ORDER, SEASON = GRID["ARIMAX"][4]


def diagnose(y, x, z):
    """2017 only. Change numerical settings without altering the equation."""
    weather = x.copy()
    weather[:, :3] = z[:, :3]
    raw = np.column_stack((np.ones(len(x)), x))
    detail = {"rank": np.linalg.matrix_rank(raw), "condition": np.linalg.cond(raw),
              "scaled_condition": np.linalg.cond(np.column_stack((np.ones(len(x)), z)))}
    for name, data, limit, tol in [
        ("original", x, 100, 1e-8), ("longer", x, 1000, 1e-8),
        ("weather", weather, 100, 1e-8), ("scaled", z, 100, 1e-8),
        ("longer_relaxed", x, 1000, 1e-6), ("scaled_longer_relaxed", z, 1000, 1e-6),
    ]:
        model = Arima(y, order=ORDER, seasonal={"order": SEASON, "period": 7}, xreg=data,
                      method="CSS-ML", optim_control={"maxiter": limit}, tol=tol)
        detail[name] = model["code"]
        if name == "original":
            c = model["coef"]
            detail["min_ar_root"] = min(1 / abs(c["ar1"]), abs(c["sar1"]) ** (-1/7))
            detail["ma_root"] = 1 / abs(c["ma1"])
    return detail


def predict(frame, gaps, origin, development=False):
    n = frame.index.get_loc(origin)
    x, y = frame[OUTSIDE].to_numpy(float), frame.y.to_numpy(float)
    z = (x - x[:n].mean(0)) / x[:n].std(0)
    design = np.column_stack((np.ones(len(z)), z))
    detail = diagnose(y[:n], x[:n], z[:n]) if development else {}

    def model(end):
        return SARIMAX(y[:end], exog=design[:end], order=ORDER, seasonal_order=(*SEASON, 7))

    fit = model(n).fit(method="lbfgs", maxiter=1000, disp=False)
    detail.update(origin=origin.date(), converged=fit.mle_retvals["converged"],
                  iterations=fit.mle_retvals["iterations"])
    if development:
        return None, detail
    keep = ~frame.index[28:n].isin(gaps)
    offsets = np.quantile(fit.resid[28:][keep], Q)
    # Filtered one-step forecasts use observations through t-1, never the smoothed state.
    point = model(len(y)).filter(fit.params).fittedvalues[n:]
    values = np.maximum(point, 0)[:, None] + offsets
    return pd.DataFrame(values, index=frame.index[n:], columns=Q), detail


def compare(run, raw, saved):
    year = run.s["year"]
    name = "ARIMAX-SARIMAX"
    score, days = e.b.collect(run, "G15", name, e.b.baseline(run, name, raw, run.frame.y))
    locked = pd.read_csv(e.OUT / "scores.csv").query("year == @year").set_index("policy")
    new = days.set_index("date").pinball.dropna()
    prior = saved.loc[str(year), ["ARIMAX", "C"]].dropna()
    pd.testing.assert_index_equal(prior.index, new.index)
    np.testing.assert_allclose(prior.mean(), locked.loc[prior.columns, "pinball"], atol=1e-10, rtol=0)
    out = {"year": year, "days": score["days"], "old": prior.ARIMAX.mean(), "new": score["pinball"],
           "C": prior.C.mean()}
    for name, delta in [("new_minus_old", new-prior.ARIMAX), ("C_minus_new", prior.C-new)]:
        result = e.rob.compare(delta, run.s["bootstrap"])
        out.update({k.replace("gain", name): v for k, v in result.items() if k.startswith("gain")})
    return out, days


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    settings = e.b.inputs(args.source)
    saved = pd.read_csv(args.work / "daily.csv.gz", parse_dates=["date"]).pivot(
        index="date", columns="policy", values="pinball")
    locked = pd.read_csv(e.OUT / "grid.csv").query("family == 'ARIMAX' and selected == True")
    if locked.trial.tolist() != [4] or locked.params.item() != str((ORDER, SEASON)):
        raise ValueError("Expected retained G15 ARIMAX order")
    fits, scores, daily = [], [], []
    for year in (2017, 2018, 2019):
        s = settings[year] if year != 2017 else dict(settings[2018], year=2017, start="2017-01-01",
                                                    end="2017-12-31", source_rows=731)
        run = e.rob.Run(s, *e.nightly.make_frame(s), args.work)
        parts = []
        for start, end, step in e.periods(run):
            for origin in pd.date_range(start, end, freq=step * e.DAY):
                frame = run.frame.loc[:min(end, origin+(step-1)*e.DAY)]
                pred, detail = predict(frame, run.gaps, origin, year == 2017)
                fits.append(dict(year=year, **detail))
                if pred is not None:
                    parts.append(pred)
        if year != 2017:
            score, days = compare(run, pd.concat(parts), saved)
            score["converged"] = sum(r["converged"] for r in fits if r["year"] == year)
            scores.append(score)
            daily.append(days)
    pd.concat(daily).to_csv(args.work / "arimax_check.csv", index=False)
    for name, rows in [("arimax_fits", fits), ("arimax_check", scores)]:
        e.rob.save(e.OUT, name, pd.DataFrame(rows).assign(protocol_commit=e.LOCK, post_hoc_commit=CHECK,
                                                        command=COMMAND))


if __name__ == "__main__":
    main()
