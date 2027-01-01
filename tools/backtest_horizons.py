"""Replay the public 2019 planning experiment using the issued staff forecasts as controls."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from bloodcast import sources
from bloodcast.evaluate import contiguous_block_indices
from bloodcast.ops import horizons
from bloodcast.ops.store import Store
from bloodcast.reliability import whole_bags

SHA256 = "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4"


def comparisons(scores):
    """Paired differences on identical origins. Never bridge the gap around a missing actual."""
    for h, group in scores.groupby("h"):
        errors = group.pivot(index="first", columns="mode", values="error")
        assert not errors.isna().any().any()
        draws = contiguous_block_indices(
            pd.DatetimeIndex(errors.index), max(14, h), 10000, np.random.default_rng(42)
        )
        for other in ("current", "fixed", "scheduled", "single_control", "one_challenger"):
            diff = (errors[other] - errors["adaptive"]).to_numpy()
            low, high = np.quantile(diff[draws].mean(axis=1), [0.025, 0.975])
            yield {"h": h, "reference": other, "gain": diff.mean(), "low": low, "high": high}


def weekly_windows(y, scores):
    """Change only the training history, holding the 90-day Huber refit schedule fixed."""
    weekly = scores[(scores.h == 7) & (scores["mode"] == "scheduled")]
    for window in horizons.WINDOWS:
        errors = []
        for cutoff, group in weekly.groupby("cutoff"):
            start = pd.Timestamp(cutoff)
            model = horizons.fit(horizons.design(y, start), 7, start, "huber", "recent", window)
            origins = pd.DatetimeIndex(group["first"])
            frame, _ = horizons.design(y, origins.max())
            forecast = horizons.predict(model, frame.loc[origins], 7)
            if not window:
                np.testing.assert_array_equal(forecast, group.forecast)
            errors.extend(abs(forecast - group.actual.to_numpy()))
        yield {"window_days": window or "all", "n": len(errors), "mae": np.mean(errors)}


def trial_history(events):
    """One row per actual shadow entry, retaining both looks and unfinished trials."""
    trials = {}
    for event in events:
        h, date = event["h"], event["date"]
        proposal = event.get("proposal") or {}
        for rank in proposal.get("ranks", []):
            recipe = proposal["ranking"][rank - 1]
            trials[h, date, rank] = dict(
                h=h, cutoff=date, rank=rank, **recipe, first_check=None, final_check=None, action="pending"
            )
        verdict = event.get("verdict") or {}
        for outcome in verdict.get("outcomes", []):
            model = outcome["candidate"]
            trial = trials[h, model["cutoff"], model["rank"]]
            check = "first_check" if verdict["look"] == 1 else "final_check"
            trial[check] = date
            trial["action"] = outcome["action"]
            trial[f"{check}_mae"] = outcome["challenger_mae"]
        for model in verdict.get("cancelled", []):
            trials[h, model["cutoff"], model["rank"]].update(action="rollback", final_check=date)
    return pd.DataFrame(trials.values())


def august_shortlist(y, scores, events):
    """Post-hoc replay of every eligible weekly recipe, including those outside the shortlist."""
    cutoff = pd.Timestamp("2019-08-17")
    proposal = next(e["proposal"] for e in events if e["date"] == "2019-08-17" and e["h"] == "7")
    data = horizons.design(y, cutoff)
    weeks = scores[(scores.h == 7) & (scores["first"] > "2019-08-17")]
    weeks = weeks.pivot(index="first", columns="mode", values="error").iloc[:57]
    origins = pd.DatetimeIndex(weeks.index)
    frame, _ = horizons.design(y, origins[-1])
    actual = y.rolling(7).sum().shift(-6).loc[origins].to_numpy()
    assert len(actual) == 57 and np.isfinite(actual).all()
    for rank, recipe in enumerate(proposal["ranking"], 1):
        if recipe["mae"] >= (1 - horizons.MARGIN) * proposal["baseline"]:
            continue
        assert recipe["update"] != "fine_tune"  # This cohort contains only fresh fits.
        model = horizons.fit(data, 7, cutoff, recipe["kind"], recipe["features"], recipe["window"])
        errors = abs(horizons.predict(model, frame.loc[origins], 7) - actual)
        yield dict(rank=rank, selected=rank in proposal["ranks"], **recipe,
                   mae_36=errors[:36].mean(), mae_57=errors.mean(),
                   scheduled_36=weeks.scheduled.iloc[:36].mean(), scheduled_57=weeks.scheduled.mean())


def run(csv, database, output, workers):
    if hashlib.sha256(csv.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected the unmodified public Zenodo 14651033 CSV")
    demand = sources.load({"name": "zenodo_platelet", "path": str(csv), "start_date": "2016-01-01"}).demand
    y = demand[demand.series == "platelet_total"].set_index("date").y.asfreq("D")
    store = Store(database, readonly=True)
    try:
        controls = store.outlooks()
        day_one = {
            r["target_date"]: whole_bags(r["forecast"], r["lo"], r["hi"])
            for r in store.query(
                "SELECT target_date,forecast,coalesce(served_lower,lower) AS lo,coalesce(served_upper,upper) AS hi "
                "FROM forecasts WHERE role='champion'"
            )
        }
    finally:
        store.close()
    output.mkdir(parents=True, exist_ok=False)
    states = {mode: {} for mode in ("fixed", "scheduled", "adaptive")}
    rows, events, costs = [], [], []
    for first in pd.date_range("2019-01-01", "2019-12-31"):
        date = str(first.date())
        base = controls[date]
        staff = base["daily"]
        lo, mid, hi = day_one[date]
        assert mid == staff[0]
        plans = {"current": {"1": {"total": staff[0], "lower": lo, "upper": hi}, **base["periods"]}}
        start = perf_counter()
        data = horizons.design(y, first)
        design_time = perf_counter() - start
        for mode, state in states.items():
            start = perf_counter()
            state, plan = horizons.issue(data, state, staff, mode, workers=workers)
            issued = perf_counter()
            updates = horizons.review(data, state, plan, workers=workers)
            costs.append(
                {
                    "date": date,
                    "mode": mode,
                    "design": design_time,
                    "issue": issued - start,
                    "search": perf_counter() - issued,
                }
            )
            assert len(updates) == sum(bool(r.get("review")) for r in plan["periods"].values())
            for h, row in plan["periods"].items():
                assert not row.get("failed_trials"), row
                assert "error" not in row and row["total"] == sum(plan["daily"][: int(h)]), row
                if row["review"] or row.get("verdict"):
                    events.append(
                        {
                            "date": date,
                            "h": h,
                            "reason": row["review"],
                            "verdict": row.get("verdict"),
                            "proposal": updates.get(h, {}).get("selection"),
                        }
                    )
            if mode == "adaptive":
                for key, r in plan["periods"].items():
                    assert r["scheduled_total"] == plans["scheduled"][key]["raw"]
                if "adaptive" in base:
                    assert plan == base["adaptive"], f"Mismatch with nightly pipeline on {date}"
            states[mode] = {**state, **updates}
            plans[mode] = plan["periods"]
        for h in horizons.SPANS:
            value = y.reindex(pd.date_range(first, periods=h)).sum(min_count=h)
            if pd.isna(value):
                continue
            for mode, periods in plans.items():
                row = periods[str(h)]
                model = row.get("champion", {})
                rows.append(
                    {
                        "first": date,
                        "h": h,
                        "mode": mode,
                        "actual": value,
                        "forecast": row["total"],
                        "error": abs(value - row["total"]),
                        "kind": model.get("kind"),
                        "features": model.get("features"),
                        "cutoff": model.get("cutoff"),
                        "reconciled": row.get("raw", row["total"]) != row["total"],
                        "covered": int(row["lower"] <= value <= row["upper"]) if "lower" in row else None,
                        "width": row["upper"] - row["lower"] if "lower" in row else None,
                    }
                )
    scores = pd.DataFrame(rows)
    # Frozen predictions only enter scoring after the entire replay.
    root = Path(__file__).resolve().parents[1] / "reports/thesis_study/exploratory/horizons"
    actuals = scores[scores["mode"] == "adaptive"][["first", "h", "actual"]].reset_index(drop=True)
    for mode in ("single_control", "one_challenger"):
        control = pd.read_csv(root / f"{mode}.csv")
        pd.testing.assert_frame_equal(control[actuals.columns], actuals)
        assert (control["mode"] == mode).all()
        control["error"] = (control.forecast - control.actual).abs()
        scores = pd.concat([scores, control], ignore_index=True)
    summary = scores.groupby(["h", "mode"]).agg(
        n=("error", "size"),
        mae=("error", "mean"),
        intervals=("covered", "count"),
        coverage=("covered", "mean"),
        width=("width", "mean"),
        reconciled=("reconciled", "sum"),
    )
    weekly = scores[scores.h == 7].pivot(index="first", columns="mode", values="error")
    weekdays = weekly.groupby(pd.to_datetime(weekly.index).day_of_week)
    weekdays.mean().assign(n=weekdays.size()).rename_axis("weekday_mon0").to_csv(
        output / "weekly.csv", float_format="%.6f"
    )
    pd.DataFrame(weekly_windows(y, scores)).to_csv(output / "windows.csv", index=False, float_format="%.6f")
    pd.DataFrame(comparisons(scores)).to_csv(output / "paired.csv", index=False, float_format="%.6f")
    scores.to_csv(output / "scores.csv", index=False)
    summary.to_csv(output / "summary.csv", float_format="%.6f")
    pd.DataFrame(costs).to_csv(output / "timing.csv", index=False)
    (output / "events.json").write_text(json.dumps(events, allow_nan=False, indent=2) + "\n")
    trial_history(events).to_csv(output / "challengers.csv", index=False, float_format="%.6f")
    pd.DataFrame(august_shortlist(y, scores, events)).to_csv(
        output / "august_shortlist.csv", index=False, float_format="%.6f"
    )
    print(summary.to_string())
    for e in events:
        print(e["date"], e["h"], e["reason"], e["verdict"] or e["proposal"]["decision"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("csv", "database", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 3), default=3)
    args = parser.parse_args()
    run(**vars(args))
