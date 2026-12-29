"""Matched one-day replays on two public series. No live systems or private inputs."""

import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from time import process_time

import numpy as np
import pandas as pd
from run_bike_trial import demand

from bloodcast import sources
from bloodcast.ops import horizons as hz
from bloodcast.ops.policies import unusual

MODES = ("fixed", "scheduled", "adaptive")
PUBLIC_SHA = "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4"


def shock(y, start, kind):
    changed = y.copy()
    tail = y.loc[start:]
    step = {"step_up": 0.30, "step_down": -0.30, "ramp_up": 0.30}[kind]
    scale = np.minimum(np.arange(1, len(tail) + 1) / 28, 1) if kind == "ramp_up" else 1
    changed.loc[start:] = np.rint(tail * (1 + step * scale))
    return changed


def replay(y, days, states, context):
    """Run the actual one-day lane. No reconciliation, persistence, interval or network costs."""
    for date in days:
        start = process_time()
        data = hz.design(y, date)
        shared = process_time() - start
        for mode in MODES:
            start = process_time()
            lane, audit = hz._advance(data, 1, states.get(mode), mode, False)
            lane["pending"][-1]["served"] = audit["raw"]
            assert not audit.get("failed_trials")
            if audit["review"]:
                periods = {"1": audit, "7": {}, "30": {}}
                lane = hz.review(data, {"1": lane}, {"periods": periods}, workers=1)[
                    "1"
                ]
            cpu = process_time() - start + shared
            states[mode] = lane
            yield {
                **context,
                "day": date,
                "mode": mode,
                "actual": y[date],
                "forecast": audit["raw"],
                "review": audit["review"],
                "decision": audit.get("verdict", {}).get("action"),
                "trials": len(audit.get("challengers", [])),
                "cpu_s": cpu,
                "bytes": len(
                    json.dumps(lane, separators=(",", ":"), allow_nan=False).encode()
                ),
            }


def recovery(actual, forecast, reference):
    """First 7-day run of trailing 14-day WAPE at or below the pre-shift reference."""
    wape = (actual - forecast).abs().rolling(14).sum() / actual.rolling(14).sum()
    above = np.flatnonzero(wape > reference)
    if not len(above):
        return None, None
    okay = (wape.iloc[above[0] + 1 :] <= reference).rolling(7).sum()
    back = np.flatnonzero(okay == 7)
    return int(above[0] + 1), int(above[0] + 2 + back[0]) if len(back) else None


def metrics(rows, reference):
    err = abs(rows.actual - rows.forecast)
    start, back = recovery(rows.actual, rows.forecast, reference)
    signals = np.flatnonzero(rows.review == "error")
    return {
        "mae": err.mean(),
        "wape": err.sum() / rows.actual.sum(),
        "reference": reference,
        "first_above": start,
        "recovered": back,
        "review_day": int(signals[0]) if len(signals) else None,
        "error_reviews": len(signals),
        "rollbacks": (rows.decision == "rollback").sum(),
        "promotions": (rows.decision == "promote").sum(),
    }


def study(y, name, year):
    days = pd.date_range(f"{year}-01-01", f"{year}-12-31")
    checkpoints = {pd.Timestamp(year, month, 1): None for month in (5, 7, 9)}
    states, rows, episodes = {}, [], []
    for day in days:
        if day in checkpoints:
            checkpoints[day] = deepcopy(states)
        rows.extend(
            replay(
                y, [day], states, {"series": name, "scenario": "clean", "onset": None}
            )
        )
    clean = pd.DataFrame(rows)
    for date, checkpoint in checkpoints.items():
        dates = pd.date_range(date, periods=90)
        before = clean[(clean.day < date) & (clean.day >= date - 56 * hz.DAY)]
        refs = {}
        for mode, part in before.groupby("mode"):
            assert len(part) == 56 and part.actual.notna().all()
            refs[mode] = abs(part.actual - part.forecast).sum() / part.actual.sum()
        for kind in ("clean", "step_up", "step_down", "ramp_up"):
            context = {"series": name, "scenario": kind, "onset": date}
            if kind == "clean":
                frame = clean[clean.day.isin(dates)]
            else:
                observed = shock(y, date, kind)
                branch = list(replay(observed, dates, deepcopy(checkpoint), context))
                rows.extend(branch)
                frame = pd.DataFrame(branch)
                assert (
                    frame.forecast.iloc[:3].tolist()
                    == clean[clean.day == date].forecast.tolist()
                )
            for mode, part in frame.groupby("mode"):
                assert len(part) == 90 and part.actual.notna().all()
                episodes.append(dict(**context, mode=mode, **metrics(part, refs[mode])))
            print(name, date.date(), kind, flush=True)
    return rows, episodes


def fault_cases(y, name, year):
    """One corrupted actual per replay. Compare issued totals for the next seven days."""
    start = pd.Timestamp(year, 1, 1)
    model = hz.fit(hz.design(y, start), 1, start, "huber", "recent", 0)
    clean, _ = hz.design(y, y.index[-1])
    for month in range(1, 13):
        date = pd.Timestamp(year, month, 15)
        horizon = pd.date_range(date + hz.DAY, periods=7)
        base = hz.predict(model, clean.loc[horizon], 1)
        # A Monday morning review sees all prior evening submissions, not that Monday's.
        wait = 7 - date.day_of_week
        for fault, factor in (
            ("zero", 0),
            ("times10", 10),
            ("divide10", 0.1),
            ("plus30", 1.3),
        ):
            corrupt = y.copy()
            corrupt[date] = round(y[date] * factor)
            assert corrupt[date] != y[date]
            changed, _ = hz.design(corrupt, horizon[-1])
            delta = abs(hz.predict(model, changed.loc[horizon], 1) - base)
            assert changed.level[date] == clean.level[date]
            flagged = unusual(corrupt[date], clean.level[date], 5)
            # Each policy sets two lags in nights. None means the fault goes unnoticed.
            auto = 0 if flagged else None
            hybrid = 0 if flagged else wait
            for policy, detected, delay in (
                ("weekly", wait, wait),
                ("immediate", auto, auto),
                ("delayed", auto, wait if flagged else None),
                ("hybrid", hybrid, hybrid),
            ):
                withheld = wait if flagged and policy == "delayed" else 0
                affected = delta[withheld:delay]
                yield {
                    "series": name,
                    "date": date,
                    "fault": fault,
                    "policy": policy,
                    "detected_days": detected,
                    "corrected_days": delay,
                    "wrong": int(np.count_nonzero(affected)),
                    "missing": withheld,
                    "total_change": int(affected.sum()),
                }


def workload():
    """Use the published per-action assumptions, not elapsed staff time."""
    source = (
        Path(__file__).resolve().parents[1]
        / "reports/thesis_study/robustness/t7_scenarios.csv"
    )
    raw = pd.read_csv(source)
    base = raw.query(
        "year == 2019 and months == 'all_12_months' and A_check == 'weekly' and "
        "faults_per_year == 0 and fault_kind == 'data_fault'"
    )
    for policy in ("A", "C"):
        block = base[base.policy == policy]
        assert (
            len(block) == 5
            and block.baseline_actions.nunique()
            == block.actions_per_fault.nunique()
            == 1
        )
        for n in (0, 12, 51, 60):
            yield {
                "policy": policy,
                "faults": n,
                "routine_and_gap": int(block.baseline_actions.iloc[0]),
                "extra": int(n * block.actions_per_fault.iloc[0]),
                "total": int(
                    block.baseline_actions.iloc[0] + n * block.actions_per_fault.iloc[0]
                ),
            }


def fault_outputs(series, output):
    trials = pd.DataFrame(
        [r for y, name, year in series for r in fault_cases(y, name, year)]
    )
    trials.to_csv(output / "faults.csv", index=False)
    for name, keys, precision in (
        ("fault_summary", ["series", "policy", "fault"], 4),
        ("fault_totals", ["series", "policy"], 6),
    ):
        summary = trials.groupby(keys).agg(
            cases=("date", "size"),
            detected=("detected_days", "count"),
            mean_delay=("detected_days", "mean"),
            wrong=("wrong", "sum"),
            missing=("missing", "sum"),
            total_change=("total_change", "sum"),
        )
        summary.to_csv(output / f"{name}.csv", float_format=f"%.{precision}f")
    pd.DataFrame(workload()).to_csv(output / "actions.csv", index=False)


def inputs(csv, archive):
    if hashlib.sha256(csv.read_bytes()).hexdigest() != PUBLIC_SHA:
        raise ValueError("Expected the pinned public Zenodo CSV")
    data = sources.load(
        {"name": "zenodo_platelet", "path": str(csv), "start_date": "2016-01-01"}
    ).demand
    platelets = data[data.series == "platelet_total"].set_index("date").y.asfreq("D")
    bikes = demand(archive.read_bytes()).astype(float)
    return [(platelets, "platelets", 2019), (bikes, "bikes", 2012)]


def run(csv, archive, output):
    series = inputs(csv, archive)
    output.mkdir(exist_ok=False, parents=True)
    fault_outputs(series, output)
    rows, episodes = [], []
    for y, name, year in series:
        series_rows, results = study(y, name, year)
        rows.extend(series_rows)
        episodes.extend(results)
    replayed = pd.DataFrame(rows)
    replayed.drop(columns="cpu_s").to_csv(output / "daily.csv", index=False)
    detail = pd.DataFrame(episodes)
    detail.to_csv(output / "episodes.csv", index=False, float_format="%.8f")
    detail["injected"] = detail.scenario != "clean"
    summary = detail.groupby(["series", "mode", "injected"]).agg(
        runs=("onset", "size"),
        reviews=("review_day", "count"),
        median_review=("review_day", "median"),
        above=("first_above", "count"),
        recovered=("recovered", "count"),
        median_return=("recovered", "median"),
        mean_mae=("mae", "mean"),
        mean_wape=("wape", "mean"),
        promotions=("promotions", "sum"),
        rollbacks=("rollbacks", "sum"),
    )
    summary.to_csv(output / "drift.csv", float_format="%.8f")
    clean = replayed[replayed.scenario == "clean"].copy()
    clean["error"] = abs(clean.actual - clean.forecast)
    stats = clean.groupby(["series", "mode"]).agg(
        days=("forecast", "size"),
        n=("error", "count"),
        mae=("error", "mean"),
        cpu_s=("cpu_s", "sum"),
        peak_bytes=("bytes", "max"),
        trial_predictions=("trials", "sum"),
        reviews=("review", "count"),
    )
    levels = []
    for y, name, year in series:
        frame, _ = hz.design(y, y.index[-1] + hz.DAY)
        days = y.loc[str(year)].dropna()
        flags = sum(unusual(v, frame.level[d], 5) for d, v in days.items())
        levels.append({"series": name, "observed": len(days), "confirmations": flags})
    pd.DataFrame(levels).to_csv(output / "flags.csv", index=False)
    stats.to_csv(output / "resources.csv", float_format="%.6f")
    print(stats.to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("csv", "archive", "output"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
