"""Replay 2018 with the Production policy and compare every forecast and decision with a reference file.

    python tools/rebuild_reference.py --write reports/zenodo_reference_2018.csv
    python tools/rebuild_reference.py --compare reports/zenodo_reference_2018.csv

The reference was written on the ARM server. Comparing on another CPU measures how far the same commit, libraries and
data drift there; nothing is adjusted to make them agree. The replay runs in a temporary store and MLflow.

Exit status: 0 no difference beyond 1e-8 and the same decisions, 1 different, 2 refused.
"""

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
import time
from collections import Counter
from contextlib import chdir
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from evaluate_production import OVERRIDES, PRODUCTION, context

from bloodcast.ops.daily import bootstrap, run_day
from bloodcast.privacy import is_private

SOURCE = "data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv"
SOURCE_SHA256 = "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4"  # the same file as ./demo
CONFIG = "configs/public/ops_zenodo_rehearsal2018.yaml"
NUMBERS = ["lower", "forecast", "upper", "served_lower", "served_upper"]
COLUMNS = ["date", "kind", "role", "version", *NUMBERS]
TOLERANCE = 1e-8


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rebuild(config, source):
    """Every forecast and model event of the configured year, in a store that is deleted afterwards."""
    ops = yaml.safe_load(Path(config).read_text(encoding="utf-8"))
    pipe = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
    if pipe["source"]["name"] != "zenodo_platelet" or is_private(pipe["source"], str(config), ops["pipeline_config"]):
        raise SystemExit("REFUSED: this replay is for the public Zenodo data only")
    days = pd.date_range(ops["simulation"]["start"], ops["simulation"]["end"])
    # Nothing after the replayed year is read, whatever the file holds.
    pipe["source"].update(path=str(Path(source).resolve()),
                          nrows=(days[-1] - pd.Timestamp(pipe["source"]["start_date"])).days + 1)
    ops.pop("source_nrows", None)
    if holidays := pipe["features"].get("holidays_file"):
        pipe["features"]["holidays_file"] = str(Path(holidays).resolve())
    with tempfile.TemporaryDirectory(prefix="rebuild-") as tmp, chdir(tmp):
        ctx = context(Path(tmp), PRODUCTION, ops, pipe)
        try:
            bootstrap(ctx, days[0])
            for day in days:
                run_day(ctx, day)
            forecasts = pd.DataFrame(ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role"))
            events = pd.DataFrame(ctx.store.query("SELECT * FROM model_events ORDER BY rowid"))
        finally:
            ctx.store.close()
    forecasts = forecasts.assign(date=forecasts.target_date, kind="forecast", version=forecasts.model_version)
    events = events.assign(kind=events.event, role="", version=events.model_version)
    return pd.concat([forecasts.reindex(columns=COLUMNS), events.reindex(columns=COLUMNS)], ignore_index=True)


def read(path):
    keys = dict.fromkeys(COLUMNS[:4], str)
    rows = pd.read_csv(path, dtype=keys, float_precision="round_trip")
    return rows.fillna(dict.fromkeys(COLUMNS[:4], ""))


def compare(reference, rebuilt):
    """How far the forecasts differ, and whether any decision, its day or its version changed."""
    def forecasts(rows):
        return rows[rows.kind == "forecast"].set_index(["date", "role", "version"])[NUMBERS].astype(float)

    def decisions(rows):
        rows = rows[rows.kind != "forecast"]
        return Counter(zip(rows.date.astype(str), rows.kind, rows.version.astype(str)))

    a, b = forecasts(reference).align(forecasts(rebuilt), join="outer")
    gap = (a - b).abs()
    beyond = (~((gap <= TOLERANCE) | (a.isna() & b.isna()))).any(axis=1)
    beyond |= a.isna().all(axis=1) | b.isna().all(axis=1)  # a forecast that only one side has
    was, now = decisions(reference), decisions(rebuilt)
    changed = (was - now) + (now - was)
    days = sorted({d for d, *_ in gap.index[beyond]} | {d for d, *_ in changed})
    values = gap.to_numpy()[np.isfinite(gap.to_numpy())]
    return {
        "forecasts": int((reference.kind == "forecast").sum()), "decisions": sum(was.values()),
        "max_difference": float(values.max(initial=0.0)), "mean_difference": float(values.mean()) if len(values) else 0.0,
        "forecasts_beyond_tolerance": int(beyond.sum()), "decisions_different": sum(changed.values()),
        "first_different_day": days[0] if days else None,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--source", default=SOURCE)
    ap.add_argument("--sha256", default=SOURCE_SHA256, help="expected SHA-256 of the source (default: the Zenodo file)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", type=Path, metavar="CSV")
    mode.add_argument("--compare", type=Path, metavar="CSV")
    ap.add_argument("--report-json", type=Path)
    args = ap.parse_args()
    if found := [k for k in OVERRIDES if os.getenv(k)]:
        print(f"REFUSED: unset {', '.join(found)}: the replay must not reach another MLflow or store")
        return 2
    if not Path(args.source).is_file() or sha256(args.source) != args.sha256:
        print(f"REFUSED: {args.source} is missing or is not the expected file")
        return 2

    began = time.monotonic()
    rebuilt = rebuild(args.config, args.source)
    print(f"{platform.machine()}, {platform.platform()}: replayed in {(time.monotonic() - began) / 60:.1f} min")
    if args.write:
        rebuilt.to_csv(args.write, index=False)
        print(f"{args.write}: {len(rebuilt)} rows")
        return 0
    # Through CSV on both sides, so only the replay can differ.
    with tempfile.NamedTemporaryFile("w", suffix=".csv") as f:
        rebuilt.to_csv(f.name, index=False)
        report = compare(read(args.compare), read(f.name))
    report = {"machine": platform.machine(), **report}
    print(json.dumps(report, indent=1))
    if args.report_json:
        args.report_json.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return int(bool(report["forecasts_beyond_tolerance"] or report["decisions_different"]))


if __name__ == "__main__":
    sys.exit(main())
