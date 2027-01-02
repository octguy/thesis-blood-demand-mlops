"""Two choices that had no comparison: the lower limit that stops a night, and one shift for both bounds of the range.
Rules: docs/giao-thuc-tot-nhat-khi-nao.md, fixed before any score.

    PYTHONPATH=src:tools python tools/run_small_choices.py CSV RUNS --out reports/thesis_study/best_when

CSV is the platelet file, RUNS the folder that `tools/run_best_when.py real` filled."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import run_best_when as best

from bloodcast import sources
from bloodcast.ops.calibration import conformal_q

LIMITS = (2, 3, 4, 5, 6, 8, 10)


def lower_limit(csv: Path) -> pd.DataFrame:
    y = sources.load({"name": "zenodo_platelet", "path": str(csv), "start_date": "2016-01-01", "nrows": 1096}).demand.query("series == 'platelet_total'").set_index("date")["y"]
    usual = y.shift(1).rolling(90, min_periods=28).mean()
    y, usual = y[usual.notna()], usual.dropna()
    short = y // 10  # the last digit is missing
    return pd.DataFrame([{"limit": f"1/{k}", "days": len(y), "stopped_although_right": int((y < usual / k).sum()), "caught": int((short < usual / k).sum()), "in_use": k == 5} for k in LIMITS])


def each_side(raw: np.ndarray, y: np.ndarray, window: int = 56) -> np.ndarray:
    """Each bound moved by its own latest errors: one day in ten may lie beyond each of them."""
    out = raw.copy()
    low, high = raw[:, 0] - y, y - raw[:, 2]
    for t in range(1, len(y)):
        since = slice(max(0, t - window), t)
        out[t, 0] = max(0.0, min(raw[t, 0] - conformal_q(list(low[since]), 0.1), raw[t, 1]))
        out[t, 2] = max(raw[t, 2] + conformal_q(list(high[since]), 0.1), raw[t, 1])
    return out


def sides(runs: Path) -> pd.DataFrame:
    rows = []
    for path in sorted(runs.glob("real-*.npz")):
        z, name = np.load(path), path.stem.removeprefix("real-")
        y, days = z["y"], pd.DatetimeIndex(z["days"])
        ways = {way: [f(z[f"90_0_90-{m}"], y) for m in best.models(90, True)] for way, f in {"same shift": lambda r, v: best.shown(r, v, 56), "each side": each_side}.items()}
        begin = days[best.WARM]
        periods = {str(begin.year): days >= begin} if begin.year == days[-1].year else {"2018-2019": (days >= begin) & (days.year < 2020), "2020-2022": days.year >= 2020}
        for period, mask in periods.items():
            loss = {w: np.mean([best.loss(y, f) for f in fs], axis=0)[mask] for w, fs in ways.items()}
            gain = best.changed.compare(pd.Series(loss["same shift"] - loss["each side"]))
            low = min(v.mean() for v in loss.values())
            for w, fs in ways.items():
                f = np.array(fs)[:, mask]
                rows.append({"series": name, "period": period, "way": w, "pinball": loss[w].mean(), "inside": np.mean((f[:, :, 0] <= y[mask]) & (y[mask] <= f[:, :, 2])), "above": np.mean(y[mask] > f[:, :, 2]), "width": np.mean(f[:, :, 2] - f[:, :, 0]),
                             **({"gain_of_each_side_pct": 100 * gain["gain"] / low, "low_pct": 100 * gain["low_28"] / low, "high_pct": 100 * gain["high_28"] / low} if w == "each side" else {})})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for name, t in (("lower_limit", lower_limit(a.csv)), ("sides", sides(a.runs))):
        t.to_csv(a.out / f"{name}.csv", index=False, float_format="%.6g")
        print(t.round(3).to_string())


if __name__ == "__main__":
    main()
