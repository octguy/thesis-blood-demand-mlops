"""Replay gate and experiments for docs/giao-thuc-bo-sung-C.md."""

import argparse
import os
from pathlib import Path

import pandas as pd
import run_robustness_study as rob

from bloodcast.ops import policies

study, nightly, DAY = rob.study, rob.nightly, rob.DAY
LOCK = "b08fb3955ec5fd00f78a2769d6a8fd465a67e76d"
COMMAND = "python tools/run_gaps_c.py --references REF --work WORK"


def save(out, name, rows, scenario="simulated"):
    table = pd.DataFrame(rows)
    if table.empty:
        raise ValueError(f"No observations for {name}")
    rob.save(out, name, table.assign(scenario=table.get("scenario", scenario), protocol=LOCK, command=COMMAND))


def verify(refs, work):
    identity = study.data_version()
    cfg, plan, rules = map(rob.read, (study.CONFIG, nightly.CONFIG, nightly.THRESHOLDS))
    runs, checks = {}, []
    for year in (2018, 2019):
        s = nightly.resolve(year, plan, cfg, rules, identity)
        nightly.check_source(s)
        run = rob.Run(s, *nightly.make_frame(s), work / LOCK)
        for model in s["specs"]:
            run.forecast(model, s["cadence_days"], make=True)
        run.forecast(s["starting_model"], 0, make=True)
        ref = refs / f"R{year}/P"
        checks.extend(rob.agreement(run, ref / "daily_scores.csv"))
        runs[year] = run, ref
    if not (work / "agreement.csv").exists():
        save(work, "agreement", checks, "real")
    print("Verified", max(c["max_abs_error"] for c in checks), flush=True)
    return runs


def dates(year):
    tests = ["03-31", "04-01", "04-02"]
    if year == 2019:
        tests += ["02-28", "03-01", "03-02", "08-23", "09-19", "09-20", "09-21", "11-21", "12-18", "12-19", "12-20"]
    return pd.to_datetime(sorted(f"{year}-{d}" for d in tests))


def alter(s, t, path):
    raw = pd.read_csv(s["source"]["path"], nrows=s["source_rows"])
    calendar = pd.date_range(s["source"]["start_date"], s["end"]).difference(
        pd.to_datetime(s["calendar"]["missing_dates"])
    )
    change = calendar >= t
    cols = ["D1", "D2", "MaxTemp", "MinTemp"]
    raw.loc[change, cols] += [11, 17, 3, 3]
    raw.loc[change, "rainy"] = 1 - raw.loc[change, "rainy"]
    path.write_bytes(raw.to_csv(index=False).encode("utf-8-sig"))
    return {**s, "source": {**s["source"], "path": str(path)}}


def nights(run, home, changed):
    from bloodcast import flows
    from bloodcast.ops import daily, received

    s = run.s
    tests = dates(s["year"])
    config = nightly.write_config(home, "C", s)
    source = home / "data.csv"
    original = Path(s["source"]["path"]).read_bytes()
    source.write_bytes(original)
    state = nightly.store_state(config)
    if not state:
        ctx = flows._load(str(config), reset=True, before=s["start"])
        try:
            daily.bootstrap(ctx, s["start"])
            state = ctx.store.get_state()
        finally:
            ctx.store.close()
    start = pd.Timestamp(state["last_run_day"]) + DAY if state["last_run_day"] else pd.Timestamp(s["start"])
    for t in pd.date_range(start, tests[-1]):
        if t in tests:
            if changed:
                alter(s, t, source)
            else:
                # Use the same serialization so the suffix is the only difference.
                alter(s, pd.Timestamp(s["end"]) + DAY, source)
        else:
            source.write_bytes(original)
        answered = False
        while True:
            ctx = flows._load(str(config), before=t)
            ctx.defer_outcomes = True
            try:
                if t in tests:
                    flows.night(ctx, str(t.date()))
                else:
                    daily.run_day(ctx, t)
                break
            except policies.UnknownDays as stop:
                received.give_up(ctx.store.path)
                if answered or stop.days != [pd.Timestamp("2019-03-01")]:
                    raise
                nightly.answer(config, stop)
                answered = True
            finally:
                ctx.store.close()
        if t in tests or t.day == 1:
            print(home.name, t.date(), flush=True)
    nightly.refuse_invalid_refit(config)
    return config


def main():
    overrides = ("BLOODCAST_STORE_URL", "BLOODCAST_STORE_DIR", "MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI")
    if any(os.getenv(k) for k in overrides):
        raise SystemExit("Use isolated local stores without database or MLflow overrides")
    os.environ["BLOODCAST_DIRECT"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--stage", default="all", choices=["all", "verify", "G8", "G9", "night"])
    parser.add_argument("--arm", choices=["2018-clean", "2018-altered", "2019-clean", "2019-altered"])
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    runs = verify(args.references, work)
    if args.arm:
        nights(runs[int(args.arm[:4])][0], work / args.arm, args.arm.endswith("altered"))
        return
    if args.stage in ("all", "G9"):
        from gaps_c_future import future

        for run, _ in runs.values():
            future(run, work, save, dates, alter)
    if args.stage in ("all", "night"):
        from gaps_c_future import compare_nights

        compare_nights(runs, work, save, dates, nights)
    if args.stage in ("all", "G8"):
        from gaps_c_files import files

        files(runs[2018][0], work, save, rob.read)


if __name__ == "__main__":
    main()
