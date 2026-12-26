"""Run one operating policy night by night on a private source, with every setting as it was locked for the public study.

    python tools/run_private_policy.py --config configs/hospital_rbc.yaml

Models, predictors, cadence, alert, gate and shadow come from reports/thesis_study/ through run_policy_study.resolve. Only
the starting model may be chosen on the private data, with `choose_starting_model: true`: the one of the locked models
with the lowest pinball loss on Dev, the rule of the public study. Dev is the warm-up, the days right before operation, so
the choice sees nothing of the operation. The configuration (configs/templates/hospital_daily.example.yaml) names the
source, the period, the policy and the holidays. Each night reads the table as it stood the evening before, and a
question of the night about real data is answered as in the public study: the value is right, or the day is unknown.
The output folder must lie under data/private_reports/. A run that was stopped goes on where it was.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import run_policy_study as study  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import yaml

from bloodcast import privacy, sources
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.ops import daily, received
from bloodcast.pipeline import _resolve_config
from bloodcast.policy import lowest

WANTED = {"policy", "choose_starting_model", "start", "end", "untouched_from", "source", "target_series", "holidays_file", "output"}


def settings(private: dict) -> dict:
    """The locked values with the private source and period in place of the public ones."""
    if set(private) != WANTED:
        raise SystemExit(f"Configuration: missing {sorted(WANTED - set(private))}, unknown {sorted(set(private) - WANTED)}")
    if private["untouched_from"] and pd.Timestamp(private["end"]) >= pd.Timestamp(private["untouched_from"]):
        raise SystemExit(f"The period runs into the days kept untouched (from {private['untouched_from']})")
    plan = study.read(study.CONFIG)
    locked = study.resolve(2018, plan, study.read(study.study.CONFIG), study.read(study.THRESHOLDS), {**study.study.data_version()})
    return {**locked, **{k: str(private[k]) for k in ("start", "end")}, "source": private["source"], "target_series": private["target_series"],
            "holidays_file": str(Path(private["holidays_file"]).resolve()), "source_rows": None}


def score_on_dev(s: dict) -> pd.DataFrame:
    """Every locked model on the known days of the warm-up, fitted on the days before and again at the cadence of the policy.
    Reads the table as it stood the evening before operation begins."""
    begins = pd.Timestamp(s["start"])
    data = received.read(s["source"], received.file_until(s["source"], {}, begins))
    features = _resolve_config({"features": {**s["features"], "holidays_file": s["holidays_file"]}})["features"]
    first, last = study.warm_up_start(s), begins - pd.Timedelta(days=1)
    _, unknown, frame = daily._demand_frame(data, s["target_series"], features, last)
    rows = []
    for name, spec in s["specs"].items():
        f = rolling_origin_quantiles(frame[frame.index < begins], spec, str(first.date()), s["cadence_days"], str(last.date()), exclude_train=unknown)
        f = f[~f.index.isin(list(unknown))]
        rows.append({"model": name, "pinball": float(study.study.daily_loss(f, s["quantiles"]).mean()), "mae": float((f[s["quantiles"][1]] - f["y_true"]).abs().mean()),
                     "days": len(f), "first": f.index.min().date(), "last": f.index.max().date()})
    return pd.DataFrame(rows).sort_values("pinball", kind="stable")


def prepare(home: Path, s: dict, name: str) -> Path:
    config = study.write_config(home, name, s)
    ops = study.read(config)
    del ops["source_nrows"]  # a limit of the public file only
    study.write(config, yaml.safe_dump(ops, sort_keys=False, allow_unicode=True))
    return config


def summary(config: Path, s: dict, commit: str) -> tuple[pd.DataFrame, dict]:
    """What was forecast each day, and how it did next to the mean of the 7 days before. Unknown days are not scored."""
    table, events = study.loop_results(config)
    y = sources.load(s["source"]).demand.set_index("date")["y"]
    table["y_true"], table["average_7"] = y.reindex(table.index), y.asfreq("D").shift().rolling(7).mean().reindex(table.index)
    scored = table.dropna(subset=["y_true", "average_7"])
    error = lambda column: float((scored[column] - scored["y_true"]).abs().mean())  # noqa: E731
    inside = lambda kind: float(scored["y_true"].between(scored[f"{kind}_lower"], scored[f"{kind}_upper"]).mean())  # noqa: E731
    return table, {
        "commit": commit, "policy": study.read(config)["policy"]["kind"], "starting_model": study.read(config)["model"]["name"], "start": s["start"], "end": s["end"], "nights": len(table), "scored_days": len(scored),
        "mean_demand": float(scored["y_true"].mean()), "mae": error("served_median"), "mae_average_7": error("average_7"),
        "coverage_raw": inside("raw"), "coverage_served": inside("served"), "nominal_coverage": float(np.ptp([s["quantiles"][0], s["quantiles"][-1]])),
        "models_used": {k: int(v) for k, v in table["model"].value_counts().items()}, "nights_with_an_open_alert": int(table["alert_open"].sum()),
        "events": {k: int(v) for k, v in events["event"].value_counts().items()},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, required=True)
    args = ap.parse_args()
    private = study.read(args.config)
    s, name = settings(private), private["policy"]
    home = Path(private["output"]).resolve() / name
    privacy.check_output_dir(home, s["source"], str(args.config))
    commit = study.subprocess.run(["git", "rev-parse", "HEAD"], cwd=study.ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if changed := study.subprocess.run(["git", "status", "--porcelain", "--", *study.CODE], cwd=study.ROOT, capture_output=True, text=True, check=True).stdout.strip():
        raise SystemExit(f"Commit the code first, so that the run can be repeated:\n{changed}")
    config = home / "ops.yaml"
    if not config.exists():
        if private["choose_starting_model"]:
            dev = score_on_dev(s)
            s["starting_model"] = lowest(dict(zip(dev["model"], dev["pinball"])))[0]
            home.mkdir(parents=True, exist_ok=True)
            dev.to_csv(home / "dev.csv", index=False)
            print(dev.to_string(index=False), f"\nstarting model: {s['starting_model']}", flush=True)
        prepare(home, s, name)
    evening = lambda day: (home / "data.csv").write_bytes(received.file_until(s["source"], {}, day))  # noqa: E731
    begins, ends = pd.Timestamp(s["start"]), pd.Timestamp(s["end"])
    if not study.store_state(config):
        evening(begins)
    done = study.begin(config)["last_run_day"]
    for day in pd.date_range(begins if done is None else pd.Timestamp(done) + pd.Timedelta(days=1), ends):
        evening(day)
        study.confirmed_night(config, day)
        if day.is_month_end:
            print(f"{name}: {day.date()}", flush=True)
    table, found = summary(config, s, commit)
    table.to_csv(home / "nights.csv")
    (home / "summary.json").write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(found, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
