"""Exploratory: the whole system with LightGBM fine-tuned, against the same system with every model fitted again.

Each history is one replay of a year with `python -m bloodcast.flows bootstrap` and `night --mode replay --until YYYY-12-31`. The two
of a year differ in `policy.finetune` alone. The scores are those of the shown interval, on every day with a real number.

    PYTHONPATH=src:tools python tools/compare_update_replays.py CSV --pair 2018 TUNED.db REFIT.db --pair 2019 TUNED.db REFIT.db --out DIR
"""

import argparse
import contextlib
import json
from pathlib import Path

import pandas as pd
import run_robustness_study as t

from bloodcast.evaluate import pinball_daily
from bloodcast.ops.store import Store

Q = [0.1, 0.5, 0.9]


def history(path, y: pd.Series) -> tuple[pd.DataFrame, dict, str]:
    """(day by day scores with the model in use, what was fine-tuned, the policy)"""
    store = Store(path, readonly=True)
    with contextlib.closing(store.conn):
        rows = store.query
        f = pd.DataFrame(rows("SELECT * FROM forecasts WHERE role = 'champion' ORDER BY target_date")).set_index("target_date")
        events = [{**json.loads(r["details"]), "event": r["event"], "version": r["model_version"]} for r in rows("SELECT * FROM model_events ORDER BY rowid")]
        policy = store.get_state()["policy"]
    f.index = pd.DatetimeIndex(f.index)
    if len(f) != 365:
        raise SystemExit(f"{path} has {len(f)} nights, not a whole year")
    models = {e["version"]: e["model"] for e in events if e["event"] == "train"}
    days = f.index.intersection(y.index)
    shown = f.loc[days, ["served_lower", "forecast", "served_upper"]].astype(float).set_axis(Q, axis=1)
    daily = pd.DataFrame({"pinball": pinball_daily(y[days], shown, Q), "abs_error": (shown[0.5] - y[days]).abs(),
                          "inside": ((shown[0.1] <= y[days]) & (y[days] <= shown[0.9])).astype(float)}, index=days)
    return daily, {"nights_with_lightgbm": int((f["model_version"].map(models) == "lightgbm").sum()),
                   "versions_fine_tuned": sum(e["event"] == "train" and e.get("update") == "fine-tuned" for e in events),
                   "switches": sum(e["event"] == "promote" and "replaced" in e for e in events)}, policy


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--pair", nargs=3, action="append", required=True, metavar=("YEAR", "TUNED", "REFIT"))
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if t.study.file_hash(a.csv) != t.read(t.OUT / "T5/result.yaml")["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    boot, rows, gains = rules["bootstrap"], [], []
    for year, *paths in a.pair:
        s = t.nightly.resolve(int(year), plan, cfg, rules, t.read(t.OUT / "T5/result.yaml"))
        s["source"]["path"] = str(a.csv)
        frame, gaps = t.nightly.make_frame(s)
        y = frame["y"][~frame.index.isin(gaps)].dropna()
        found = [history(p, y) for p in paths]
        (tuned, _, one), (refit, _, other) = found
        if not one.get("finetune") or other.get("finetune") or {k: v for k, v in one.items() if k != "finetune"} != other:
            raise SystemExit(f"{year}: the two histories must differ in policy.finetune alone")
        rows += [{"year": year, "way": way, "days": len(d), **d.mean().to_dict(), **more} for way, (d, more, _) in zip(("fine-tuned", "fitted again"), found)]
        gains.append(refit["pinball"] - tuned["pinball"])
    pairs = [{"year": str(g.index[0].year) if len(set(g.index.year)) == 1 else "pooled", "days": len(g), "days_that_differ": int((g.abs() > 1e-9).sum()),
              **t.compare(g, boot, boot["draws"])} for g in [*gains, *([pd.concat(gains)] if len(gains) > 1 else [])]]
    a.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(a.out / "system_replay.csv", index=False, float_format="%.6f")
    pd.DataFrame(pairs).to_csv(a.out / "system_replay_tests.csv", index=False, float_format="%.6f")
    print(pd.DataFrame(rows).to_string(), pd.DataFrame(pairs).T.to_string(), sep="\n")


if __name__ == "__main__":
    main()
