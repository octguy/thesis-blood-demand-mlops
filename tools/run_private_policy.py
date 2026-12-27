"""Run one operating policy night by night on a private source, with every setting as it was locked for the public study.

    python tools/run_private_policy.py --config configs/hospital_rbc.yaml

With `dev`, the models, their predictors and settings, the starting model and the cadence are those that
tools/run_private_dev.py chose from scratch on this source, before the first day of operation. With `dev: null` they are the
ones of the public study. The alert, the gate and the shadow always are: they need more history than a short Dev has. The
alerts that only tell people are those of the public Production (configs/public/ops_zenodo_prod2019.yaml), with the levels that
are measured, not given, taken from this source's own warm-up. The
configuration (configs/templates/hospital_daily.example.yaml) names the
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
from bloodcast.ops import policies, received
from bloodcast.ops.monitor import PSI
from bloodcast.hospital import PRODUCTS
from bloodcast.pipeline import _file_sha256

WANTED = {"policy", "dev", "start", "end", "untouched_from", "source", "target_series", "holidays_file", "output"}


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


def from_dev(s: dict, private: dict) -> dict:
    """The locked values with what Dev chose in their place."""
    path = Path(private["output"]).resolve() / "dev" / "selected.yaml"
    if not path.exists():
        raise SystemExit(f"{path} is not there: run tools/run_private_dev.py first")
    found, cfg = study.read(path), study.read(study.study.CONFIG)
    same = {"table_sha256": _file_sha256(private["source"]["path"]), "series": private["target_series"], "dev": {k: str(v) for k, v in private["dev"].items()}}
    if wrong := [k for k, v in same.items() if found[k] != v]:
        raise SystemExit(f"Dev was run on another {', '.join(wrong)}")
    if pd.Timestamp(found["dev"]["end"]) >= pd.Timestamp(s["start"]):
        raise SystemExit("Dev must end before the first day of operation")
    specs = {m: study.study.model_spec(m, cfg["models"][m]["base"], v["columns"], cfg["quantiles"], v["params"]) for m, v in found["pool"].items()}
    return {**s, "specs": specs, "starting_model": found["starting_model"], "cadence_days": found["cadence_days"]}


MODEL_NAMES = {"RBC": "red-cell-demand", "WB": "whole-blood-demand", "FFP": "plasma-demand", "CRYO": "cryoprecipitate-demand",
               "PLT_APH": "apheresis-platelet-demand", "PLT_POOL": "pooled-platelet-demand"}  # a name for every code of hospital.PRODUCTS


PRODUCTION = study.ROOT / "configs/public/ops_zenodo_prod2019.yaml"


def for_people(monitoring: dict) -> dict:
    """The monitoring of a policy with the alerts that only tell people beside its own: both products behave alike."""
    public = study.read(PRODUCTION)["monitoring"]
    told = {k: v for k, v in public["rules"].items() if k != policies.ALERT}
    return {**{k: v for k, v in public.items() if k in PSI}, **monitoring, "rules": {**monitoring["rules"], **told}}


def prepare(home: Path, s: dict, name: str) -> Path:
    import mlflow

    config = study.write_config(home, name, s)
    ops = study.read(config)
    del ops["source_nrows"]  # a limit of the public file only
    product = s["source"]["product"]
    model_name, series_label = MODEL_NAMES[product], PRODUCTS[product][:1].lower() + PRODUCTS[product][1:]
    ops["experiment"] = "training"
    ops["registered_model"] = model_name
    ops["tracking_role"] = "production"
    ops["monitoring"] = for_people(ops["monitoring"])
    ops["tracing"] = {"inference_sample_rate": 1.0, "retention_days": None}
    ops["display"] = {"series_label": series_label, "unit": "túi", "data_source": "Bảng tổng theo ngày của bệnh viện"}
    study.write(config, yaml.safe_dump(ops, sort_keys=False, allow_unicode=True))
    client = mlflow.MlflowClient(tracking_uri=ops["mlflow_tracking_uri"])
    if client.get_experiment_by_name("training") is None:
        client.create_experiment("training", artifact_location=(home / "artifacts" / "training").as_uri())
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
    if private["dev"]:
        s = from_dev(s, private)
    home = Path(private["output"]).resolve() / name
    privacy.check_output_dir(home, s["source"], str(args.config))
    commit = study.subprocess.run(["git", "rev-parse", "HEAD"], cwd=study.ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if changed := study.subprocess.run(["git", "status", "--porcelain", "--", *study.CODE], cwd=study.ROOT, capture_output=True, text=True, check=True).stdout.strip():
        raise SystemExit(f"Commit the code first, so that the run can be repeated:\n{changed}")
    config = home / "ops.yaml"
    if not config.exists():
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
