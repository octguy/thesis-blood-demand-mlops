"""Exploratory Zenodo replay. No live store, registry, protocol or study output."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import yaml

from bloodcast import policy, sources
from bloodcast.ops import daily, feature_drift, policies, received
from bloodcast.ops.scoring import QuantileScore
from bloodcast.ops.store import Store
from bloodcast.pipeline import _resolve_config

PUBLIC = Path("configs/public")
SHA256 = "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4"


def replay(ctx, dates, copies, warm_score, scheduled):
    """Follow the baseline calendar. A shadow win can serve in this simulation only, until the next calendar fit."""
    spec = ctx.ops["model"]
    ctx.ops = {**ctx.ops, "policy": {**ctx.ops["policy"], "kind": "scheduled" if scheduled else "once"}}
    state = {"ops_start": str(dates[0].date()), "ops_end": str(dates[-1].date()), "reference_score": warm_score}
    decisions, forecasts, overrides = {}, [], []
    ctx.store = Store(":memory:")
    for day in dates:
        if day == dates[0] or (scheduled and day in copies):
            model, fitted = copies[day]
            override = False
        version = str(fitted.date())
        record, winner = feature_drift.night(
            ctx, day, state, version, spec, fitted, None, model.required_columns, model.predict
        )
        if winner is not None:
            model, fitted, override = winner, pd.Timestamp(record["trial"]["start"]), True
        if record:
            decisions[str(day.date())] = record
        row = ctx.frame.loc[[day]].drop(columns="y")
        forecast = model.predict(row)[0]
        forecasts.append(forecast)
        if override:
            overrides.append(day)
        # The next call is on day + 1, the first time this score can be known.
        date = str(day.date())
        ctx.store.insert(
            "night_details",
            {
                "forecast_date": date,
                "features": json.dumps(row.iloc[0].to_dict()),
                "imputed": int(day - feature_drift.DAY in ctx.imputed),
            },
        )
        ctx.store.insert(
            "data_versions", {"forecast_date": date, "recipe": json.dumps({"feature_drift": record}, allow_nan=False)}
        )
        if day not in ctx.imputed:
            ctx.store.insert(
                "monitoring",
                {"date": date, "model_version": str(fitted.date()), "score": ctx.scorer.day(forecast, day)},
            )
    ctx.store.close()
    return pd.DataFrame(forecasts, index=dates, columns=ctx.quantiles), decisions, overrides


def run(csv, year):
    name = "ops_zenodo_rehearsal2018" if year == 2018 else "ops_zenodo_prod2019"
    ops = yaml.safe_load((PUBLIC / f"{name}.yaml").read_text())
    ops["feature_drift"] = "trial"
    cfg = _resolve_config(yaml.safe_load(Path(ops["pipeline_config"]).read_text()))
    received.limit_rows(ops, cfg["source"])
    data = sources.load({**cfg["source"], "path": str(csv)})
    total, imputed, frame = daily._demand_frame(data, ops["target_series"], cfg["features"])
    q, p, mon, cal = ops["quantiles"], ops["policy"], ops["monitoring"], ops["calibration"]
    ctx = SimpleNamespace(ops=ops, frame=frame, quantiles=q, data=data, imputed=imputed, scorer=QuantileScore(total, q))
    start = pd.Timestamp(ops["simulation"]["start"])
    days = pd.date_range(ops["initial_validation"]["start"], ops["simulation"]["end"])
    dates, warm = days[days >= start], days[days < start]
    # As in the live loop, the last forecast has no next night to score it.
    scored = dates[:-1][~dates[:-1].isin(imputed)]
    copies, cost = {}, {}
    first = ops["model"]["name"]
    calendar = {
        name: policies._calendar_forecasts(ctx, spec, days, cost, copies if name == first else None)
        for name, spec in p["models"].items()
    }
    warm_score = ctx.scorer.period(calendar[first].loc[warm])
    settings = policy.Settings(
        mon["rules"]["upper_misses"],
        p["shadow_days"],
        p["margin_percent"],
        "better",
        p["recheck_days"],
        mon["window_days"],
        cal["window_days"],
        p["comparison_days"],
        cal["gamma"],
    )
    pool, events = policy.replay(calendar, total.loc[days], first, settings, start, imputed)
    fixed = pd.DataFrame(copies[start][0].predict(frame.loc[dates]), index=dates, columns=q)
    comparisons = {
        "untouched": fixed,
        "scheduled": calendar[first].loc[dates],
        "pool": pool[policy.RAW].set_axis(q, axis=1),
    }
    metrics, evidence = {}, {}
    for name in ("untouched", "scheduled"):
        baseline = comparisons[name]
        variant, records, changed = replay(ctx, dates, copies, warm_score, scheduled=name == "scheduled")
        label = name + "_trial"
        comparisons[label] = variant
        evidence[label] = records
        used = scored.intersection(changed)
        trials = {date: r["trial"] for date, r in records.items() if "trial" in r}
        result = {date: t for date, t in trials.items() if t["status"] != "shadow" or date == str(dates[-1].date())}
        checks = [r["check"] for r in records.values() if "check" in r]
        metrics[label] = {
            "checks": Counter(c["reason"] for c in checks),
            "weeks_with_drift": sum(bool(c["changed"]) for c in checks),
            "changed": Counter(f for c in checks for f in c["changed"]),
            "extra_fits": len({t["start"] for t in trials.values()}),
            "outcomes": result,
            "used": len(used),
            "delta_used": ctx.scorer.period(variant.loc[used]) - ctx.scorer.period(baseline.loc[used])
            if len(used)
            else None,
        }
    observed = total.loc[days].mask(days.isin(imputed))
    for name, predictions in comparisons.items():
        pred = predictions.loc[scored]
        if name == "pool":
            served = pool[policy.SERVED].set_axis(q, axis=1)
        else:
            history = pd.concat([calendar[first].loc[warm], predictions])
            served = policy.served_quantiles(history, observed, cal["window_days"], cal["gamma"])
        shown = served.loc[scored]
        metrics.setdefault(name, {}).update(
            pinball=ctx.scorer.period(pred),
            mae=float((pred[0.5] - total.loc[scored]).abs().mean()),
            served_pinball=ctx.scorer.period(shown),
            coverage=float(total.loc[scored].between(shown[q[0]], shown[q[-1]]).mean()),
        )
    return {
        "year": year,
        "days": len(scored),
        "warm_score": warm_score,
        "calendar_fits": len([d for d in copies if d >= start]),
        "pool_events": Counter(e["event"] for e in events),
        "metrics": metrics,
    }, evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new directory for summaries and nightly evidence")
    args = parser.parse_args()
    if hashlib.sha256(args.csv.read_bytes()).hexdigest() != SHA256:
        parser.error("expected the original Zenodo All16-19_feature+demand.csv")
    args.out.mkdir(parents=True, exist_ok=False)
    for year in (2018, 2019):
        summary, evidence = run(args.csv, year)
        for name, obj in (("summary", summary), ("nights", evidence)):
            (args.out / f"{name}-{year}.json").write_text(json.dumps(obj, allow_nan=False, indent=2) + "\n")
        for name, row in summary["metrics"].items():
            outcomes = Counter(t["status"] for t in row.get("outcomes", {}).values())
            print(
                year,
                name,
                f"raw={row['pinball']:.6f}",
                f"served={row['served_pinball']:.6f}",
                f"mae={row['mae']:.6f}",
                dict(outcomes),
                flush=True,
            )


if __name__ == "__main__":
    main()
