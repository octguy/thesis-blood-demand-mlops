"""The five levels of automation on one series, night by night, with the system itself and not a copy of its rules.

    PYTHONPATH=src:tools python tools/run_levels.py prepare HOME --source platelets --file CSV
    PYTHONPATH=src:tools python tools/run_levels.py prepare HOME --source changed --file RAW
    PYTHONPATH=src:tools python tools/run_levels.py prepare HOME --source private --file configs/hospital_NAME.yaml
    PYTHONPATH=src:tools python tools/run_levels.py run HOME/2019-C

Everything comes from configs/public/ops_zenodo_auto2019.yaml: a level changes `policy.level` and nothing else. A is not
run: with data that is right it makes the forecasts of S1. tools/compare_levels.py reads what these runs leave.
`platelets` (Zenodo 14651033) runs 2018 and 2019, each from an empty store. `changed` runs 2018 to 2022 in one go on the bus and rail
trips of Chicago and the electricity demand of Great Britain, prepared as in tools/run_changed_pattern_study.py, without weather.
`private` reads the configuration of tools/run_private_policy.py for a table of the hospital, with the models that its Dev chose before the first
day of operation; HOME must lie under data/private_reports/. `run` goes on where it was stopped. What a person would be asked in such a replay is answered as in every replay of this project: an
unusual total is what the published file says, so it is confirmed. A day without a number is unknown.
"""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"
os.environ.setdefault("BLOODCAST_DIRECT", "1")  # no Prefect server
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import argparse
import copy
import logging
import time
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG, REHEARSAL = ROOT / "configs/public/ops_zenodo_auto2019.yaml", ROOT / "configs/public/ops_zenodo_rehearsal2018.yaml"
PUBLISHED = {"cta_bus": "https://data.cityofchicago.org/d/6iiy-9s97", "cta_rail": "https://data.cityofchicago.org/d/6iiy-9s97",
             "gb_power": "https://www.neso.energy/data-portal/historic-demand-data"}
NAMES = {"cta_bus": "lượt đi xe buýt, Chicago", "cta_rail": "lượt đi tàu, Chicago", "gb_power": "nhu cầu điện, nước Anh"}
BY = "scripted-operator"


def read(path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def write(path: Path, content) -> None:
    path.write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True), encoding="utf-8")


def place(home: Path, name: str, ops: dict, pipeline: dict) -> None:
    """One folder per run, with all it needs. An existing one is left alone."""
    folder = home / (f"{name}-w{WINDOW}" if WINDOW else name)
    if folder.exists():
        print(f"{name}: already there")
        return
    folder.mkdir(parents=True)
    ops |= {"store_dir": str(folder), "output_dir": str(folder), "mlflow_tracking_uri": f"sqlite:///{folder}/m.db", "pipeline_config": str(folder / "pipe.yaml")}
    write(folder / "pipe.yaml", pipeline)
    write(folder / "ops.yaml", ops)
    print(name)


WINDOW = None  # --window, --memory: another `policy.training_window`, for the checks that were added after the scores were seen (docs/dac-ta-vong-doi.md, 3.5 and 3.6)
MEMORY = {"both": {"any_of": ["all", 365], "changes_after": 84}, "once": {"any_of": ["all", 365], "changes_after": "never"}}


def at(ops: dict, level: str) -> dict:
    ops = copy.deepcopy(ops)
    ops["policy"]["level"] = level
    if WINDOW:
        ops["policy"]["training_window"] = copy.deepcopy(MEMORY.get(WINDOW, WINDOW))
    return ops


def platelets(home: Path, file: Path, levels: list[str]) -> None:
    ops, earlier = read(CONFIG), read(REHEARSAL)
    pipeline = read(ROOT / ops["pipeline_config"])
    pipeline["source"]["path"] = str(file.resolve())
    pipeline["features"]["holidays_file"] = str(ROOT / pipeline["features"]["holidays_file"])
    for year in (2018, 2019):
        mine = copy.deepcopy(ops)
        if year == 2018:
            mine |= {k: earlier[k] for k in ("initial_validation", "simulation", "source_nrows", "store_name")}
        for level in levels:
            place(home, f"{year}-{level}", at(mine, level), copy.deepcopy(pipeline))


def changed(home: Path, raw: Path, levels: list[str]) -> None:
    import run_changed_pattern_study as study

    ops, pipeline, data = read(CONFIG), read(ROOT / read(CONFIG)["pipeline_config"]), home / "data"
    data.mkdir(parents=True, exist_ok=True)
    for spec in ops["policy"]["models"].values():
        spec["columns"] = [c for c in spec["columns"] if not c.startswith("exog_")]
    del ops["source_nrows"], ops["simulation"]
    for name, (y, holidays) in study.series(raw).items():
        y.rename("total").rename_axis("date").to_csv(data / f"{name}.csv")
        write(data / f"{name}-holidays.yaml", {"holidays": [{"name": "holiday", "start": str(d.date()), "end": str(d.date())} for d in holidays]})
        mine = {**copy.deepcopy(ops), "target_series": "total", "registered_model": name.replace("_", "-"), "store_name": name,
                "simulation": {"start": str(study.START.date()), "end": str(study.END.date())},
                "initial_validation": {"start": str((study.START - study.WARM * study.DAY).date()), "end": str((study.START - study.DAY).date()), "refit_every_days": study.CADENCE},
                "display": {"series_label": NAMES[name], "unit": "đơn vị", "counts": "Nhân với một hằng số để trung bình 2013-2016 bằng 65,33.", "data_source": PUBLISHED[name]}}
        source = {"name": "public_totals", "path": str((data / f"{name}.csv").resolve()), "column": "total", "start_date": str(study.FIRST.date()), "published_at": PUBLISHED[name]}
        features = {**pipeline["features"], "exogenous": [], "holidays_file": str((data / f"{name}-holidays.yaml").resolve())}
        for level in levels:
            place(home, f"{name}-{level}", at(mine, level), {"source": source, "features": features})


def private(home: Path, file: Path, levels: list[str]) -> None:
    """The same system on a table of the hospital. Every number of the life cycle is the public one; models and predictors are those of its own Dev."""
    from bloodcast import privacy
    from bloodcast.hospital import PRODUCTS
    from run_private_policy import MODEL_NAMES

    given, ops = read(file), read(CONFIG)
    privacy.check_output_dir(home, given["source"], str(file))
    chosen, begins = read(Path(given["dev_from"]) / "selected.yaml"), pd.Timestamp(given["start"])
    if pd.Timestamp(chosen["dev"]["end"]) >= begins or chosen["series"] != given["target_series"] or chosen["cadence_days"] != ops["policy"]["cadence_days"]:
        raise SystemExit("Dev must be of this series, end before the first day of operation and have the cadence of the public configuration")
    for name, spec in ops["policy"]["models"].items():
        found = chosen["pool"][name]
        spec |= {"columns": found["columns"], "params": {**spec["params"], **({"alpha_min": found["params"]["alpha"], "alpha_max": found["params"]["alpha"]} if "alpha_min" in spec["params"] else {}),
                                                          **{k: v for k, v in found["params"].items() if k in spec["params"]}}}
        if lost := set(found["params"]) - set(spec["params"]) - {"alpha"}:
            raise SystemExit(f"{name}: no place for {sorted(lost)}")
    del ops["source_nrows"]
    pipeline = read(ROOT / ops["pipeline_config"])
    product = given["source"]["product"]
    ops |= {"target_series": given["target_series"], "registered_model": MODEL_NAMES[product], "store_name": product.lower(), "simulation": {"start": str(given["start"]), "end": str(given["end"])},
            "initial_validation": {"start": str((begins - pd.Timedelta(days=112)).date()), "end": str((begins - pd.Timedelta(days=1)).date()), "refit_every_days": ops["policy"]["cadence_days"]},
            "display": {"series_label": PRODUCTS[product], "unit": "túi", "counts": "Số túi đã cấp phát mỗi ngày.", "data_source": "Bảng tổng theo ngày của bệnh viện"}}
    features = {**pipeline["features"], "holidays_file": str(Path(given["holidays_file"]).resolve())}
    for level in levels:
        place(home, level, at(ops, level), {"source": given["source"], "features": features})


def answer(config: str, stop: Exception, answered: list[str]) -> None:
    """What a person would say in such a replay: an unusual total is what the published file has, a day without a number is unknown."""
    from bloodcast.ops import entry, policies

    if str(stop) in answered:  # the answer changed nothing
        raise stop
    answered.append(str(stop))
    if isinstance(stop, policies.UnusualValue):
        entry.confirm(config, stop.day, by=BY)
    else:
        for day in stop.days:
            entry.save(config, day.date(), unknown=True, by=BY)


def run(folder: Path, until: str | None, light: bool = False) -> None:
    """Every night that is still missing."""
    from bloodcast import flows
    from bloodcast.ops import policies

    logging.getLogger().setLevel(logging.WARNING)
    config, began, answered = str(folder / "ops.yaml"), time.monotonic(), []
    until = until or read(config)["simulation"]["end"]
    if light:
        import mlflow

        mlflow.utils.environment._infer_requirements = lambda *a, **k: ["mlflow"]  # MLflow would list the packages of every version
    if not (folder / "started").exists():
        flows.bootstrap_flow(config=config)
        (folder / "started").touch()
    if light:
        in_one_session(config, until, answered)
    while not light:
        try:
            flows.nightly_flow(config=config, mode="replay", until=until)
            break
        except (policies.UnusualValue, policies.UnknownDays) as stop:
            answer(config, stop, answered)
    print(f"{folder.name}: done, {len(answered)} answers, {time.monotonic() - began:.0f} s", flush=True)


def in_one_session(config: str, until: str, answered: list[str]) -> None:
    """The same nights without reading everything again before each of them: the loop (ops/daily.run_day) with one open context. It uses only
    days before the night, as tests/test_config_driven.py and tests/test_lifecycle.py show. No copy of the data of each night is kept and MLflow
    hears of no daily score, so a night of such a run cannot be rebuilt from its folder alone. Forecasts and decisions are the same."""
    from bloodcast.ops import policies
    from bloodcast.ops.daily import load_context, run_day

    ctx = load_context(config)
    ctx.defer_outcomes = True
    try:
        last = ctx.store.get_state()["last_run_day"]
        for T in pd.date_range(ctx.store.get_state()["ops_start"] if last is None else pd.Timestamp(last) + pd.Timedelta(days=1), until):
            while True:
                try:
                    run_day(ctx, T)
                    break
                except (policies.UnusualValue, policies.UnknownDays) as stop:
                    answer(config, stop, answered)
    finally:
        ctx.store.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("home", type=Path)
    p.add_argument("--source", choices=("platelets", "changed", "private"), required=True)
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--levels", nargs="+", default=["S1", "S2", "B", "C"], choices=("A", "S1", "S2", "B", "C"))
    p.add_argument("--window", type=int, help="learn from this many of the latest days instead of the whole history")
    p.add_argument("--memory", choices=[*MEMORY], help="both: try the whole history and 365 days at every step that trains. once: try them once, before operation begins")
    r = sub.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--until")
    r.add_argument("--light", action="store_true", help="for long studies: one open session, no copy of the data of each night")
    a = ap.parse_args()
    if a.what == "run":
        run(a.folder.resolve(), a.until, a.light)
    else:
        if a.window and a.memory:
            ap.error("--window or --memory, not both")
        globals()["WINDOW"] = a.memory or a.window
        {"platelets": platelets, "changed": changed, "private": private}[a.source](a.home.resolve(), a.file, a.levels)


if __name__ == "__main__":
    main()
