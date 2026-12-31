"""The configuration-driven design against the one before it, each replayed night by night over the same year.

Each history is one replay with `python -m bloodcast.flows bootstrap` and `night --mode replay --until YYYY-12-31`: `new` of
ops_zenodo_auto2019.yaml, `old` of ops_zenodo_prod2019.yaml, or their 2018 rehearsals. Scores are those of the shown numbers on days
with a real number. A total counts if every day of its period has one. Positive gain: the new design has the lower loss.

    PYTHONPATH=src:tools python tools/compare_design_replays.py CSV --year 2018 NEW.db OLD.db --year 2019 NEW.db OLD.db --out DIR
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
BLOCKS = {1: 14, 7: 28, 30: 60}  # days in a block of the bootstrap: totals that overlap are alike


def read(path) -> dict:
    store = Store(path, readonly=True)
    with contextlib.closing(store.conn):
        f = pd.DataFrame(store.query("SELECT target_date, forecast, served_lower, served_upper FROM forecasts WHERE role = 'champion' ORDER BY target_date")).set_index("target_date")
        plans = {pd.Timestamp(r["forecast_date"]): json.loads(r["outlook"]) for r in store.query("SELECT forecast_date, outlook FROM night_details WHERE outlook IS NOT NULL")}
        events = [{"date": r["date"], "event": r["event"], "version": r["model_version"], **json.loads(r["details"])} for r in store.query("SELECT * FROM model_events ORDER BY rowid")]
        state = store.get_state()
    f.index = pd.DatetimeIndex(f.index)
    return {"daily": f.astype(float), "plans": plans, "events": events, "state": state}


def losses(y, low, middle, high):
    shown = pd.DataFrame({0.1: low, 0.5: middle, 0.9: high}, index=y.index)
    return pd.DataFrame({"pinball": pinball_daily(y, shown, Q), "abs_error": (shown[0.5] - y).abs(), "inside": ((shown[0.1] <= y) & (y <= shown[0.9])).astype(float)}, index=y.index)


def scored(h: dict, y: pd.Series, days: int) -> pd.DataFrame:
    if days == 1:
        f = h["daily"].loc[h["daily"].index.isin(y.dropna().index)]
        return losses(y[f.index], f["served_lower"], f["forecast"], f["served_upper"])
    total = y.rolling(days).sum().shift(1 - days)
    rows = {d: p["periods"][str(days)] for d, p in h["plans"].items() if str(days) in p["periods"] and "lower" in p["periods"][str(days)]}
    index = pd.DatetimeIndex(sorted(d for d in rows if pd.notna(total.get(d))))
    return losses(total[index], *([rows[d][k] for d in index] for k in ("lower", "total", "upper")))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--year", nargs=3, action="append", required=True, metavar=("YEAR", "NEW", "OLD"))
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if t.study.file_hash(a.csv) != t.read(t.OUT / "T5/result.yaml")["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    plan, cfg, rules = map(t.read, (t.nightly.CONFIG, t.study.CONFIG, t.nightly.THRESHOLDS))
    s = t.nightly.resolve(2019, plan, cfg, rules, t.read(t.OUT / "T5/result.yaml"))
    s["source"]["path"] = str(a.csv)
    frame, gaps = t.nightly.make_frame(s)
    y, rows, gains, updates, starts, pairs = frame["y"].mask(frame.index.isin(gaps)), [], [], [], [], {d: [] for d in BLOCKS}
    for year, *paths in a.year:
        real = y.loc[:f"{year}-12-31"]  # a replay never sees more, and a total that ends later is not counted
        new, old = map(read, paths)
        for days in BLOCKS:
            one, two = scored(new, real, days), scored(old, real, days)
            both = one.index.intersection(two.index)
            for name, x in (("new", one), ("old", two)):
                rows.append({"days": days, "year": year, "design": name, "periods": len(both), **x.loc[both].mean().to_dict()})
            pairs[days].append((two.loc[both] - one.loc[both])[["pinball", "abs_error"]])
        for name, made in new["state"]["starting_models"].items():
            starts += [{"year": year, "forecast": name, "model": m, "pinball": v, "chosen": m == made["model"], "first_day": made["first_day"], "last_day": made["last_day"]} for m, v in (made.get("scores") or {}).items()]
        for design, h in (("new", new), ("old", old)):
            updates += [{"year": year, "design": design, "days": 1, "date": e["date"], "version": e["version"], "model": e.get("model"), "reason": e["reason"], "update": e.get("update", "fitted again"), "role": e.get("role", "champion")} for e in h["events"] if e["event"] == "train"]
            updates += [{"year": year, "design": design, "days": lane_days, "date": e["date"], "version": e["version"], "model": lane["model"], "reason": e["reason"], "update": e["update"], "role": "champion"}
                        for lane_days, lane in zip((7, 30), (h["state"].get("horizons_in_use") or {}).values()) for e in lane["log"]]
    boot = rules["bootstrap"]
    for days, parts in pairs.items():
        whole = pd.concat(parts)
        for what in ("pinball", "abs_error"):
            for label, g in (*((y_[0], p[what]) for y_, p in zip(a.year, parts)), ("both", whole[what])):
                gains.append({"days": days, "year": label, "score": what, "periods": len(g), "block": BLOCKS[days], **{k: v for k, v in t.compare(g, {**boot, "block_days": BLOCKS[days], "sensitivity_block_days": []}, boot["draws"]).items() if k in ("gain", "gain_low", "gain_high", "p")}})
    a.out.mkdir(parents=True, exist_ok=True)
    for name, table in (("design_scores", rows), ("design_gains", gains), ("design_updates", updates), ("starting_models", starts)):
        pd.DataFrame(table).to_csv(a.out / f"{name}.csv", index=False, float_format="%.6f")
        print(name, "\n", pd.DataFrame(table).round(4).to_string(max_rows=60))


if __name__ == "__main__":
    main()
