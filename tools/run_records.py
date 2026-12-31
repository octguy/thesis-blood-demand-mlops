"""The record of the runs behind chapter 7, and the answer to "is my rerun the same as yours?"

    PYTHONPATH=src:tools python tools/run_records.py check FOLDER [FOLDER...]
    PYTHONPATH=src:tools python tools/run_records.py write HOME [HOME...] --checks DIR

`check` holds a run of tools/run_levels.py, finished or not, against experiments/levels/: every forecast of tomorrow, 7 and 30 days, night by
night, and every decision. The numbers may differ in the ninth digit between two kinds of machine, so forecasts are equal up to 1e-6.
`write` made those files from our own runs: runs.csv (the history of the runs), forecasts.csv.gz, decisions.csv.gz and series/, the real demand."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import platform
import sys
from pathlib import Path

import pandas as pd
import yaml

from bloodcast.ops.store import Store

ROOT = Path(__file__).resolve().parents[1]
KEPT = ROOT / "experiments/levels"
KEY, CLOSE = ["run", "date", "days"], 1e-6
DECISIONS = ("train", "signal", "update_refused", "comparison", "proposal", "promote", "reject", "shadow_abort", "life_cycle_failed", "value_confirmed")


def read(folder: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(what was forecast each night, what was decided, what the run was)"""
    path = next(p for p in sorted(folder.glob("*.db")) if p.name != "m.db")
    store = Store(path, readonly=True)
    with contextlib.closing(store.conn):
        made = store.query("SELECT * FROM forecasts WHERE role = 'champion' ORDER BY target_date")
        plans = store.query("SELECT forecast_date, outlook FROM night_details WHERE outlook IS NOT NULL ORDER BY forecast_date")
        events, state = store.query("SELECT * FROM model_events ORDER BY rowid"), store.get_state()
        attempts = store.query("SELECT COUNT(*) AS n FROM night_runs")[0]["n"]
    name, rows = folder.name, []
    for r in made:
        rows.append({"run": name, "date": r["target_date"], "days": 1, "version": int(r["model_version"]), "low": r["lower"] if r["served_lower"] is None else r["served_lower"], "middle": r["forecast"],
                     "high": r["upper"] if r["served_upper"] is None else r["served_upper"], "raw_low": r["lower"], "raw_high": r["upper"]})
    for p in plans:
        for days, x in json.loads(p["outlook"])["periods"].items():
            rows.append({"run": name, "date": p["forecast_date"], "days": int(days), "version": int(x["version"]) if x.get("version") else None, "low": x.get("lower"), "middle": x["total"], "high": x.get("upper")})
    decided = []
    for e in events:
        d = json.loads(e["details"])
        if e["event"] in DECISIONS:
            decided.append({"run": name, "date": e["date"], "days": 1, "event": e["event"], "version": e["model_version"], "model": d.get("model") or "", "reason": d.get("reason") or d.get("opened_by") or ",".join(d.get("signals") or []) or ""})
    for lane in (state.get("horizons_in_use") or {}).values():
        decided += [{"run": name, "date": d["date"], "days": lane["days"], "event": d["event"], "version": d.get("version", ""), "model": d.get("model") or "", "reason": d.get("reason") or d.get("opened_by") or ""} for d in lane["decisions"]]
    ops = yaml.safe_load((folder / "ops.yaml").read_text(encoding="utf-8"))
    pipe = yaml.safe_load((folder / "pipe.yaml").read_text(encoding="utf-8"))
    source = Path(pipe["source"]["path"])
    about = {"run": name, "series": {"zenodo_platelet": "platelets"}.get(pipe["source"]["name"], source.stem), "level": ops["policy"]["level"], "first_night": made[0]["target_date"], "last_night": made[-1]["target_date"], "nights": len(made),
             "started_at": made[0]["issued_at"], "finished_at": made[-1]["issued_at"], "mode": "every night starts anew (flow)" if attempts else "one open session (--light)", "commit": (state.get("release") or {}).get("commit"),
             "machine": platform.machine(), "python": platform.python_version(), "data_file": source.name, "data_sha256": hashlib.sha256(source.read_bytes()).hexdigest() if source.exists() else "",
             **{f"first_model_{k}": v["model"] for k, v in state["starting_models"].items()}, "questions_answered": sum(e["event"] == "value_confirmed" for e in events),
             "steps_failed": sum(e["event"] == "life_cycle_failed" for e in events) + sum(d["event"] == "life_cycle_failed" for lane in state["horizons_in_use"].values() for d in lane["decisions"])}
    return pd.DataFrame(rows), pd.DataFrame(decided), about


def verdict(path: Path) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    return next((line.split(":", 2)[2].split(";")[0].strip() for line in text.splitlines() if line.startswith("RESULT")), "no result")


def write(homes: list[Path], checks: Path) -> None:
    folders = [p.parent for home in homes for p in sorted(home.glob("*/ops.yaml"))]
    parts = [read(f) for f in folders]
    forecasts, decisions = (pd.concat([p[i] for p in parts], ignore_index=True) for i in (0, 1))
    runs = pd.DataFrame([p[2] for p in parts])
    runs["independent_check"] = [verdict(checks / f"{r}.txt") for r in runs["run"]]
    KEPT.mkdir(parents=True, exist_ok=True)
    runs.to_csv(KEPT / "runs.csv", index=False)
    packed = {"method": "gzip", "mtime": 0}
    forecasts.to_csv(KEPT / "forecasts.csv.gz", index=False, float_format="%.9g", compression=packed)
    decisions.to_csv(KEPT / "decisions.csv.gz", index=False, compression=packed)
    (KEPT / "series").mkdir(exist_ok=True)
    for name, folder in {p[2]["series"]: f for p, f in zip(parts, folders)}.items():  # the real demand, so that every score can be computed from this folder alone
        source = yaml.safe_load((folder / "pipe.yaml").read_text(encoding="utf-8"))["source"]
        if name == "platelets":
            from compare_levels import platelets

            y = platelets(Path(source["path"]))
        else:
            y = pd.read_csv(source["path"], index_col="date", parse_dates=True)["total"]
        y.rename("demand").rename_axis("date").to_csv(KEPT / "series" / f"{name}.csv", float_format="%.12g")
    print(len(runs), "runs,", len(forecasts), "forecasts,", len(decisions), "decisions")


def check(folder: Path) -> bool:
    mine, decided, about = read(folder)
    ours = pd.read_csv(KEPT / "forecasts.csv.gz").query("run == @folder.name")
    theirs = pd.read_csv(KEPT / "decisions.csv.gz", keep_default_na=False).query("run == @folder.name")
    if ours.empty:
        print(f"{folder.name}: không có lượt chạy tên này trong {KEPT.relative_to(ROOT)}/runs.csv")
        return False
    last = mine["date"].max()
    both = ours[ours["date"] <= last].merge(mine, on=KEY, how="outer", suffixes=("", "_mine"), indicator=True).sort_values(KEY)
    missing = both[both["_merge"] != "both"]
    numbers = ["low", "middle", "high"]
    gap = pd.concat([(both[c] - both[f"{c}_mine"]).abs() for c in numbers], axis=1).max(axis=1)
    off = both[gap > CLOSE]
    print(f"{folder.name}: {mine['date'].nunique()} đêm, đến {last} (bản gốc {ours['date'].nunique()} đêm)")
    print(f"  dự báo: {len(both)} số được so, lệch lớn nhất {gap.max():.2g}, {len(off)} số lệch quá {CLOSE:g}, {len(missing)} số không có ở cả hai bên")
    if len(off):
        first = off.iloc[0]
        print(f"  khác đầu tiên: ngày {first['date']}, tầm {first['days']} ngày: bản gốc {first['middle']:.6f}, của bạn {first['middle_mine']:.6f}")
    a = theirs[theirs["date"] <= last].astype(str).drop(columns="run").values.tolist()
    b = decided.fillna("").astype(str).drop(columns="run").values.tolist()
    same = sorted(a) == sorted(b)
    print(f"  quyết định: {len(b)} của bạn, {len(a)} của bản gốc, {'trùng hết' if same else 'KHÁC NHAU'}")
    if not same:
        print("  khác đầu tiên:", next((x for x in sorted(a) if x not in b), None), "|", next((x for x in sorted(b) if x not in a), None))
    good = same and off.empty and missing.empty and not about["steps_failed"]
    print("  KẾT LUẬN:", "TÁI LẬP ĐƯỢC" if good else "CHƯA KHỚP")
    return good


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    c = sub.add_parser("check")
    c.add_argument("folder", nargs="+", type=Path)
    w = sub.add_parser("write")
    w.add_argument("home", nargs="+", type=Path)
    w.add_argument("--checks", type=Path, required=True)
    a = ap.parse_args()
    if a.what == "write":
        write([h.resolve() for h in a.home], a.checks)
    elif not all([check(f.resolve()) for f in a.folder]):
        sys.exit(1)


if __name__ == "__main__":
    main()
