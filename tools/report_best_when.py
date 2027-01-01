"""Tables of the best-and-when experiment, by the rules of docs/giao-thuc-tot-nhat-khi-nao.md.

    PYTHONPATH=src:tools python tools/report_best_when.py RUNS --out reports/thesis_study/best_when

RUNS is the folder that tools/run_best_when.py filled."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import run_best_when as best
from scipy import stats
from statsmodels.stats.multitest import multipletests

MARGIN, MARGINS = 1.0, (0.5, 1.0, 2.0)
CHOICES = {  # choice -> (value in use, {value: (rows of `choice`, `option`)})
    "baseline": ("90", {str(b or "none"): ("setup", f"{b}/0/90") for b in (0, 28, 90, 180, 365)}),
    "memory": ("all", {str(m or "all"): ("setup", f"90/{m}/90") for m in (180, 365, 730, 0)}),
    "interval": ("90", {str(e or "never"): ("setup", f"90/0/{e}") for e in (0, 28, 90, 180)}),
    "alert": ("7", {o: ("alert", o) for o in best.ALERTS}),
    "range": ("56", {str(w or "none"): ("range", str(w or "none")) for w in best.RANGES}),
}
PAIRED = {"platelets_2018 2018": "growth", "platelets_2019 2019": "growth", "cta_bus 2018-2019": "stable", "cta_rail 2018-2019": "stable", "gb_power 2018-2019": "stable",
          "gb_power 2020-2022": "stable", "cta_bus 2020-2022": "drop", "cta_rail 2020-2022": "drop"}


def wide(d: pd.DataFrame, by: list, value="pinball") -> dict:
    """choice -> table with one column per value and one row per `by`, the mean of the seven models."""
    means = d[d["model"] != "as on AWS"].groupby([*by, "choice", "option"])[value].mean().unstack(["choice", "option"])
    return {c: pd.DataFrame({v: means[key] for v, key in values.items()}) for c, (_, values) in CHOICES.items()}


def simulated(d: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for choice, t in wide(d, ["situation", "seed"]).items():
        now = CHOICES[choice][0]
        for situation in best.SITUATIONS:
            x = t.loc[situation]
            low = x.mean().min()
            for v in x:
                gap = x[now] - x[v]  # above 0: the value in use is worse
                half = stats.t.ppf(0.975, len(gap) - 1) * gap.sem()
                rows.append({"choice": choice, "value": v, "situation": situation, "series": len(x), "pinball": x[v].mean(), "worse_pct": 100 * (x[v].mean() / low - 1), "now_minus_value_pct": 100 * gap.mean() / low,
                             "low_pct": 100 * (gap.mean() - half) / low, "high_pct": 100 * (gap.mean() + half) / low, "p": np.nan if v == now else stats.ttest_1samp(gap, 0).pvalue if gap.std() > 0 else 1.0})
    s = pd.DataFrame(rows)
    for _, g in s[s["p"].notna()].groupby("choice"):
        s.loc[g.index, "p_holm"] = multipletests(g["p"], method="holm")[1]
    clear = (s["p_holm"] < 0.05) & ((s["low_pct"] > 0) | (s["high_pct"] < 0))
    s["verdict"] = np.select([s["p"].isna(), clear & (s["now_minus_value_pct"] > MARGIN), clear & (s["now_minus_value_pct"] < -MARGIN)], ["in use", "better than the value in use", "worse than the value in use"], "alike")
    safe = s.groupby(["choice", "value"], sort=False).agg(worst_pct=("worse_pct", "max"), mean_pct=("worse_pct", "mean")).reset_index()
    safe["worst_situation"] = [s[(s["choice"] == c) & (s["value"] == v)].set_index("situation")["worse_pct"].idxmax() for c, v in zip(safe["choice"], safe["value"])]
    for m in MARGINS:
        safe[f"within_{m:g}_in"] = [int((s[(s["choice"] == c) & (s["value"] == v)]["worse_pct"] <= m).sum()) for c, v in zip(safe["choice"], safe["value"])]
    safe["in_use"] = [v == CHOICES[c][0] for c, v in zip(safe["choice"], safe["value"])]
    safe["safe_choice"] = safe["worst_pct"] <= safe.groupby("choice")["worst_pct"].transform("min") + 1
    return s, safe


def break_even(s: pd.DataFrame) -> pd.DataFrame:
    """The chance per year of a change above which another value is the better one, where one value wins in calm years and the other after a change."""
    rows, p = [], s.pivot_table(index=["choice", "value"], columns="situation", values="now_minus_value_pct")
    for (c, v), g in p.iterrows():
        for calm in ("stable", "growth"):
            for change in ("jump", "drop", "weekdays", "bump", "noise"):
                if v != CHOICES[c][0] and g[calm] * g[change] < 0:
                    rows.append({"choice": c, "value": v, "calm": calm, "change": change, "better_when": "above" if g[change] > 0 else "below", "chance_per_year": -g[calm] / (g[change] - g[calm])})
    return pd.DataFrame(rows)


def real(runs: Path, s: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, hits = [], []
    lowest = s.loc[s.groupby(["choice", "situation"])["pinball"].idxmin()].set_index(["choice", "situation"])["value"]
    for path in sorted(runs.glob("real-*.npz")):
        name, z = path.stem.removeprefix("real-"), np.load(path)
        days = pd.DatetimeIndex(z["days"].astype("datetime64[ns]"))
        raw = {x: {m: z[f"{'_'.join(map(str, x))}-{m}"] for m in best.models(90, True)} for x in best.SETUPS}
        daily: dict = {}
        begin = days[best.WARM]
        periods = {str(begin.year): days >= begin} if begin.year == days[-1].year else {"2018-2019": (days >= begin) & (days.year < 2020), "2020-2022": days.year >= 2020}
        best.judged(z["y"], raw, periods, keep=daily)
        for period, mask in periods.items():
            for choice, (now, values) in CHOICES.items():
                x = pd.DataFrame({v: np.mean(daily[key], axis=0)[mask] for v, key in values.items()})
                low = x.mean().min()
                for v in x:
                    row = {"series": name, "period": period, "choice": choice, "value": v, "pinball": x[v].mean(), "worse_pct": 100 * (x[v].mean() / low - 1)}
                    if v != now:
                        c = best.changed.compare(x[now] - x[v])
                        row |= {"now_minus_value_pct": 100 * c["gain"] / low, "low_pct": 100 * c["low_28"] / low, "high_pct": 100 * c["high_28"] / low}
                    rows.append(row)
                guess = lowest[choice, PAIRED[f"{name} {period}"]]
                hits.append({"series": name, "period": period, "choice": choice, "paired_with": PAIRED[f"{name} {period}"], "lowest_simulated": guess, "lowest_real": x.mean().idxmin(),
                             "worse_pct": 100 * (x[guess].mean() / low - 1), "right": 100 * (x[guess].mean() / low - 1) <= MARGIN, "in_use_worse_pct": 100 * (x[now].mean() / low - 1)})
    return pd.DataFrame(rows), pd.DataFrame(hits)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    d = pd.concat(pd.read_csv(p, keep_default_na=False) for p in sorted(a.runs.glob("sim-*.csv")))
    if d["seed"].nunique() != best.SEEDS:
        raise SystemExit(f"{d['seed'].nunique()} simulated series, the rules ask for {best.SEEDS}")
    s, safe = simulated(d)
    facts = d[d["choice"] != "setup"].groupby(["choice", "option", "situation"])[["pinball", "inside", "width", "abs_error"]].mean().reset_index()
    both = d[d["choice"] == "setup"].groupby(["option", "situation"])["pinball"].mean().unstack()[list(best.SITUATIONS)].reset_index()
    real_scores, hits = real(a.runs, s)
    a.out.mkdir(parents=True, exist_ok=True)
    for name, t in (("simulated", s), ("safest", safe), ("break_even", break_even(s)), ("details", facts), ("setups", both), ("real", real_scores), ("real_check", hits)):
        t.to_csv(a.out / f"{name}.csv", index=False, float_format="%.6g")
    print(safe.round(2).to_string(), hits.groupby("choice")["right"].agg(["sum", "count"]).to_string(), sep="\n")


if __name__ == "__main__":
    main()
