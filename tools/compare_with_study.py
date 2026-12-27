#!/usr/bin/env python3
"""Hold a history that the nightly path made against the same policy in a finished study (tools/run_policy_study.py), day by day.

    python tools/compare_with_study.py --store prod_zenodo_2019.db --study DIR [--policy C] [--report-json FILE]

Compared, all within the agreement_tolerance that the study itself was held to: on every day the model and version in use, the raw and
the shown quantiles, whether the alert that opens a comparison was open, and the demand it was scored with; every model event in its order
(comparisons, proposals, trials, switches, refits, blocked refits, confirmations), with every number the study stored about it; and
the scores of the year. Not compared: how long a fit took, and who confirmed a missing day and when. The alerts that only tell people
are extra in the running system. They are counted and named, and the study has none.

Both are only read. Exit status: 0 the same, 1 different (every difference is listed), 2 the two cannot be compared.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bloodcast.evaluate import pinball_daily  # noqa: E402
from bloodcast.ops import policies  # noqa: E402
from bloodcast.ops.store import Store  # noqa: E402

NUMBERS = ["raw_lower", "raw_median", "raw_upper", "served_lower", "served_median", "served_upper"]
QUANTILES = [0.1, 0.5, 0.9]
OWN = {"fit_seconds", "warm_up_seconds", "gate_fit_seconds", "by", "at"}  # of one run, not of the policy


def running(path: Path) -> tuple[pd.DataFrame, list[dict], dict]:
    """(one row per night, the model events, the open alerts by rule) of the store."""
    store = Store(path, readonly=True)
    try:
        f = pd.DataFrame(store.query("SELECT * FROM forecasts WHERE role = 'champion' ORDER BY target_date"))
        events = [{**r, "details": json.loads(r["details"])} for r in store.query("SELECT date, event, model_version, details FROM model_events ORDER BY rowid")]
        opened = {r["forecast_date"]: {a["rule"] for a in json.loads(r["incidents"])} for r in store.query("SELECT forecast_date, incidents FROM incident_history")}
        actual = {r["date"]: r["y"] for r in store.query("SELECT date, y FROM actuals")}
        alerts = store.query("SELECT rule, level, COUNT(*) AS n FROM alerts GROUP BY rule, level ORDER BY rule, level")
    finally:
        store.conn.close()
    models = {e["model_version"]: e["details"]["model"] for e in events if e["event"] == "train"}
    table = pd.DataFrame({
        "model": f["model_version"].map(models), "model_version": f["model_version"].astype(str), "raw_lower": f["lower"], "raw_median": f["forecast"], "raw_upper": f["upper"],
        "served_lower": f["served_lower"].fillna(f["lower"]), "served_median": f["forecast"], "served_upper": f["served_upper"].fillna(f["upper"]),
        "alert_open": [policies.ALERT in opened[d] for d in f["target_date"]], "y_true": f["target_date"].map(actual).astype(float)}).set_index(pd.Index(f["target_date"], name="date"))
    return table, events, {f"{a['rule']} {a['level']}": a["n"] for a in alerts}


def studied(folder: Path, policy: str) -> tuple[pd.DataFrame, list[dict], pd.Series, float]:
    daily = pd.read_csv(folder / "daily_scores.csv", dtype={"model_version": str}, float_precision="round_trip")
    events = pd.read_csv(folder / "events.csv", dtype={"model_version": str}, keep_default_na=False)
    metrics = pd.read_csv(folder / "metrics.csv", float_precision="round_trip").set_index("policy")
    if policy not in set(daily["policy"]):
        raise ValueError(f"{folder} has no policy {policy}")
    mine = events[events["policy"] == policy]
    return (daily[daily["policy"] == policy].set_index("date"), [{"date": r.date, "event": r.event, "model_version": r.model_version, "details": json.loads(r.details)} for r in mine.itertuples()],
            metrics.loc[policy], float(yaml.safe_load((folder / "study.yaml").read_text(encoding="utf-8"))["values"]["agreement_tolerance"]))


def apart(ours, theirs, tolerance: float, at: str = "") -> list[str]:
    """Where a stored detail differs from the one of the study. A detail that only the newer code stores is no difference."""
    if isinstance(theirs, dict) and isinstance(ours, dict):
        return [x for k, v in theirs.items() if k not in OWN for x in (apart(ours[k], v, tolerance, f"{at}.{k}".lstrip(".")) if k in ours else [f"{at}.{k} is missing".lstrip(".")])]
    if isinstance(theirs, list) and isinstance(ours, list) and len(ours) == len(theirs):
        return [x for i, (a, b) in enumerate(zip(ours, theirs)) for x in apart(a, b, tolerance, f"{at}[{i}]")]
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (ours, theirs)):
        return [] if abs(ours - theirs) <= tolerance else [f"{at}: {ours!r}, the study {theirs!r}"]
    return [] if ours == theirs else [f"{at}: {ours!r}, the study {theirs!r}"]


def compare(store: Path, folder: Path, policy: str) -> dict:
    (ours, happened, alerts), (theirs, expected, metrics, tolerance) = running(store), studied(folder, policy)
    found = [f"{day}: only {'here' if day in ours.index else 'in the study'}" for day in ours.index.symmetric_difference(theirs.index)]
    days = ours.index.intersection(theirs.index)
    a, b = ours.loc[days], theirs.loc[days]
    for column in ("model", "model_version", "alert_open"):
        found += [f"{day}: {column} {x}, the study {y}" for day, x, y in zip(days, a[column], b[column]) if x != y]
    gap = (a[NUMBERS] - b[NUMBERS]).abs()
    found += [f"{day}: {column} {a.at[day, column]!r}, the study {b.at[day, column]!r}" for column in NUMBERS for day in days[~(gap[column] <= tolerance)]]
    # The demand of the last day arrives with the night after it, which is outside the period.
    found += [f"{day}: demand {x}, the study {y}" for day, x, y in zip(days[:-1], a["y_true"], b["y_true"]) if not (x == y or (pd.isna(x) and pd.isna(y)))]
    names = lambda events: [(e["date"], e["event"], str(e["model_version"])) for e in events]  # noqa: E731
    if names(happened) != names(expected):
        found += [f"event only {where}: {' '.join(e)}" for where, one, other in (("here", happened, expected), ("in the study", expected, happened)) for e in names(one) if e not in names(other)] or ["the events are in another order"]
    else:
        found += [f"{x['date']} {x['event']} v{x['model_version']}: {what}" for x, y in zip(happened, expected) for what in apart(x["details"], y["details"], tolerance)]

    q, y = QUANTILES, b["y_true"]  # its own demand, so that the last day counts too
    scored = y.notna()
    loss = pinball_daily(y[scored].to_numpy(float), a.loc[scored, NUMBERS[3:]].to_numpy(float), np.asarray(q))
    inside = y[scored].between(a.loc[scored, "served_lower"], a.loc[scored, "served_upper"])
    year = {"pinball": float(np.mean(loss)), "mae": float((y[scored] - a.loc[scored, "served_median"]).abs().mean()), "coverage_80": float(inside.mean()), "days": int(scored.sum())}
    found += [f"{k} of the year: {v!r}, the study {metrics[k]!r}" for k, v in year.items() if not math.isclose(v, metrics[k], rel_tol=0, abs_tol=tolerance)]
    count = lambda name, **where: sum(e["event"] == name and all(e["details"].get(k) == v for k, v in where.items()) for e in happened)  # noqa: E731
    return {"same": not found, "tolerance": tolerance, "days": len(days), "largest_difference": float(gap.to_numpy().max()), "alert_nights": int(a["alert_open"].sum()), "events": len(happened),
            "comparisons": count("comparison"), "switches": count("promote", decision="switch"), "refits": count("train", reason="calendar"), "blocked_refits": count("refit_blocked"), "year": year,
            "alerts_recorded": alerts, "differences": found}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, required=True)
    ap.add_argument("--study", type=Path, required=True, help="the finished folder of tools/run_policy_study.py")
    ap.add_argument("--policy", default="C")
    ap.add_argument("--report-json", type=Path)
    args = ap.parse_args()
    try:
        report = compare(args.store, args.study, args.policy)
    except (OSError, KeyError, ValueError) as exc:
        print(f"cannot be compared: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=1, ensure_ascii=False))
    if args.report_json:
        args.report_json.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("THE SAME AS THE STUDY" if report["same"] else f"DIFFERENT: {len(report['differences'])}")
    return 0 if report["same"] else 1


if __name__ == "__main__":
    sys.exit(main())
