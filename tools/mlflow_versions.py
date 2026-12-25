#!/usr/bin/env python3
"""What the versions of the policy with alerts (C) show an engineer, read from a finished folder of tools/run_policy_study.py:
was each retraining worth it, how did the data change, which nights had a problem, and how to use a saved model again
(docs/mlflow-plan.md, D22; the rule of the first part: docs/giao-thuc-do-tin-cay.md, part II). tools/organize_mlflow.py imports it.

Saved models are loaded and never fitted. They must first give back every raw forecast that the study stored, to the last digit.

    .venv/bin/python tools/mlflow_versions.py --tracking-uri URI --model NAME --version N
loads one imported version from MLflow, forecasts its days again and compares them with the forecasts stored beside it."""

import argparse
import contextlib
import json
import math
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DAYS, FORECASTS = "days.csv", "old_and_new_forecasts.csv"
RETRAININGS, DATA, NIGHTS, PICTURE = "retrainings.csv", "data_versions.csv", "problem_nights.csv", "retrainings.png"
RAW = ("lower", "forecast", "upper")
TOO_SHORT = "too few days"
IN_USE = "champion"
NIGHT_EVENTS = ("value_confirmed", "weather_filled", "refit_invalid", "refit_blocked")


def vn(number: float, digits: int = 2) -> str:
    return f"{number:.{digits}f}".replace(".", ",").replace("-", "−")


@dataclass
class Version:
    number: str
    day: pd.Timestamp  # it learned from the days before
    model: str
    reason: str  # initial, calendar or comparison
    in_use: bool  # and not beside the model in use, nor stopped by the gate for refits
    replaced: str | None
    folder: Path  # the saved model
    issued: pd.DataFrame = field(repr=False)  # its raw forecasts in the store
    predict: object = field(default=None, repr=False)
    blocked: bool = False
    shadow: bool = False


@dataclass
class Findings:
    policy: str
    versions: list[Version]
    retrainings: list[dict]
    pairs: dict[str, pd.DataFrame]  # version -> days, demand, its raw forecasts and those of the version before
    inputs: dict[str, pd.DataFrame]  # version -> what the model is given on those days
    data: pd.DataFrame  # one row per night
    learned: list[dict]  # one row per data version that a model learned from
    nights: list[dict]
    night_count: int
    shortest: int


def saved_models(folder: Path) -> dict[str, Path]:
    with contextlib.closing(sqlite3.connect(f"file:{folder / 'mlflow.db'}?mode=ro", uri=True)) as db:
        found = db.execute("SELECT version, source FROM model_versions").fetchall()
    return {str(v): folder / "artifacts/models" / source.removeprefix("models:/") / "artifacts" for v, source in found}


def versions_of(folder: Path, query) -> list[Version]:
    places, forecasts = saved_models(folder), pd.DataFrame(query("SELECT * FROM forecasts ORDER BY target_date"))
    forecasts.index = pd.DatetimeIndex(forecasts["target_date"], name="date")
    found, stopped = [], {str(r["model_version"]) for r in query("SELECT model_version FROM model_events WHERE event = 'refit_blocked'")}
    for r in query("SELECT * FROM model_events WHERE event = 'train' ORDER BY rowid"):
        d, number = json.loads(r["details"]), str(r["model_version"])
        found.append(Version(number, pd.Timestamp(r["date"]), d["model"], d["reason"], d.get("role", IN_USE) == IN_USE and number not in stopped, d.get("replaced"), places[number],
                             forecasts[forecasts["model_version"].astype(str) == number], blocked=number in stopped, shadow=d.get("role", IN_USE) != IN_USE))
    return found


def forecast(v: Version, days: pd.DataFrame) -> pd.DataFrame:
    if v.predict is None:
        import mlflow
        v.predict = mlflow.pyfunc.load_model(str(v.folder)).unwrap_python_model()
    return pd.DataFrame(np.asarray(v.predict.predict(None, days), dtype=float), index=days.index, columns=RAW)


def check(versions: list[Version], frame: pd.DataFrame) -> None:
    """Every stored raw forecast has to come back exactly, or nothing can be said about these versions."""
    for v in versions:
        if len(v.issued):
            again = forecast(v, frame.loc[v.issued.index])
            wrong = v.issued.index[(again.to_numpy() != v.issued[[*RAW]].to_numpy(dtype=float)).any(axis=1)]
            if len(wrong):
                raise SystemExit(f"Refused: the saved version {v.number} gives other forecasts than the study stored on {len(wrong)} of {len(v.issued)} days, first {wrong[0].date()}. "
                                 "Its retrainings cannot be judged. --without-versions imports the rest")


def judge(new: pd.DataFrame, old: pd.DataFrame, y: pd.Series, s: dict, shortest: int, tools) -> dict:
    """Both versions on the same days. Positive: the new one has the lower error. A short span gets no interval."""
    q, found = s["quantiles"], {"days": len(y)}
    same = tools.same_forecast(old, new)
    losses = {"mae": [(f["forecast"] - y).abs() for f in (new, old)], "pinball": [tools.study.daily_loss(f.set_axis(q, axis=1).assign(y_true=y), q) for f in (new, old)]}
    for name, (a, b) in losses.items():
        found |= {f"{name}_new": a.mean(), f"{name}_old": b.mean(), f"{name}_gain": (b - a).mean()}
        c = tools.told(b, a, s["bootstrap"], same) if len(y) >= shortest else {"verdict": TOO_SHORT}
        found |= {f"{name}_{k}": c[k] for k in ("gain_low", "gain_high", "verdict") if k in c}
    return found


def spread(y: pd.Series) -> dict:
    return {"mean": y.mean(), "spread": y.std()} if len(y) else {"mean": math.nan, "spread": math.nan}


def data_row(y: pd.Series, last, before: dict | None) -> dict:
    """The data up to one day, beside the version before it. `y`: every day of the calendar, without a number if it has none."""
    part = y.loc[:last]
    new = part if before is None else part.loc[pd.Timestamp(before["last_day"]) + pd.Timedelta(days=1):]
    row = {"first_day": part.index[0].date(), "last_day": part.index[-1].date(), "days": len(part), "missing_days": int(part.isna().sum()), **spread(part),
           "days_added": len(new), "missing_days_added": int(new.isna().sum()), **{f"added_{k}": v for k, v in spread(new).items()}}
    names = ("last_day", "days", "missing_days", "mean", "spread", "days_added", "added_mean", "added_spread")
    return row | {f"before_{k}": before[k] if before else None for k in names}


def data_history(query, y: pd.Series) -> pd.DataFrame:
    rows, before = [], None
    for r in query("SELECT * FROM data_versions ORDER BY forecast_date"):
        before = {"night": r["forecast_date"], "data_md5": r["dvc_md5"], **data_row(y, pd.Timestamp(r["last_data_date"]), before)}
        rows.append(before | {k: " ".join(map(str, json.loads(r[k] or "[]"))) for k in ("late_days", "changed_days", "removed_days")})
    return pd.DataFrame(rows)


def problem_nights(query, evenings: list[list[str]], history: pd.DataFrame) -> list[dict]:
    """(night, what happened, what was served) of every night that was not an ordinary one. An alert is no problem of the data."""
    found = {}
    note = lambda night, what, detail="": found.setdefault(str(night), []).append({"what": what, "detail": str(detail)})
    for r in query("SELECT date, event, details FROM model_events ORDER BY rowid"):
        if r["event"] in NIGHT_EVENTS:
            d = json.loads(r["details"])
            note(r["date"], "missing_confirmed" if r["event"] == "value_confirmed" and d.get("value") is None else r["event"], d.get("day", ""))
    for r in query("SELECT forecast_date, observed_date FROM night_details WHERE imputed = 1"):
        note(r["forecast_date"], "imputed", r["observed_date"])
    for r in history.to_dict("records"):
        for k in ("late_days", "changed_days", "removed_days"):
            if r[k]:
                note(r["night"], k, r[k])
    failed = {r["forecast_date"]: r["n"] for r in query("SELECT forecast_date, COUNT(*) AS n FROM night_runs WHERE status <> 'ok' GROUP BY forecast_date")}
    again = Counter(night for night, finished, *_ in evenings if finished != "1")  # a night that was stopped, answered and run again
    for night in sorted({*failed, *again}):
        note(night, "retry", max(failed.get(night, 0), again.get(night, 0)))
    served = {r["target_date"]: r for r in query("SELECT * FROM forecasts WHERE role = 'champion'")}
    for night in history["night"]:
        if night not in served:
            note(night, "old_forecast_kept")
    rows = []
    for night in sorted(found):
        f = served.get(night)
        low, high = ((f[f"served_{k}"] if f[f"served_{k}"] is not None else f[k]) for k in ("lower", "upper")) if f else (None, None)
        rows.append({"night": night, "problems": found[night], "model_version": f and f["model_version"], "lower": low, "forecast": f and f["forecast"], "upper": high})
    return rows


def find(folder: Path, s: dict, nightly, tools) -> Findings | None:
    """All of it for the policy with alerts of one study. `nightly`: tools/run_policy_study.py, `tools`: tools/usage_tables.py."""
    name = next((n for n, kind in s["policies"].items() if kind == "pool"), None)
    if name is None:
        return None
    home = folder / "runs" / name
    query = lambda sql: nightly.query(home / "ops.yaml", sql)
    versions, (frame, missing) = versions_of(home, query), nightly.make_frame(s)
    check(versions, frame)
    by_number, shortest = {v.number: v for v in versions}, s.get("refit_comparison_days") or yaml.safe_load(nightly.CONFIG.read_text(encoding="utf-8"))["refit_comparison_days"]
    calendar = [v for v in versions if v.reason == "calendar" and v.in_use]
    scheduled = [v for v in versions if v.reason == "calendar" and not v.shadow]  # a blocked refit also ends the comparison before it, as in refits.csv
    until_of = {v.number: until for v, (_, until, _) in zip(scheduled, tools.refit_spans([(x.day, x.model) for x in scheduled], s["end"]))}
    retrainings, pairs, inputs = [], {}, {}
    for v in versions:
        days = v.issued.index
        if v.blocked:  # it served no day: what it would have said until the next refit
            days = pd.date_range(v.day, min(v.day + pd.Timedelta(days=s["cadence_days"] - 1), pd.Timestamp(s["end"])))
        if v in calendar:
            until, old = until_of[v.number], by_number[v.replaced]
            days = pd.date_range(v.day, until)
        scored = frame.loc[days[~days.isin(missing)]]
        both = forecast(v, scored).add_suffix("_new").assign(y_true=scored["y"])
        if v in calendar:
            new, before = forecast(v, scored), forecast(old, scored)
            both = both.join(before.add_suffix("_old"))
            retrainings.append({"retrained_on": v.day.date(), "until": until.date(), "new_version": v.number, "old_version": old.number, "new_model": v.model, "old_model": old.model,
                                "what": "retraining" if v.model == old.model else "switch of model", **judge(new, before, scored["y"], s, shortest, tools)})
        pairs[v.number], inputs[v.number] = both, scored[[*dict.fromkeys(v.predict.columns)]]
    raw = nightly.sources.load({**s["source"], "nrows": s["source_rows"]}).demand
    y = raw[raw["series"] == s["target_series"]].set_index("date")["y"].asfreq("D")
    history, learned = data_history(query, y), []
    last_of = history.set_index("night")["last_day"]
    for day in sorted({v.day for v in versions}):
        row = data_row(y, pd.Timestamp(last_of[str(day.date())]), learned[-1] if learned else None)
        learned.append({"learned_on": day.date(), "versions": [v.number for v in versions if v.day == day], **row})
    log = home / nightly.EVENINGS
    evenings = [line.split(",") for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return Findings(name, versions, retrainings, pairs, inputs, history, learned, problem_nights(query, evenings, history), len(history), shortest)


# --- pictures and tables ---------------------------------------------------------------------------------------------
def draw(rows: list[dict], names: list[str], path: Path) -> None:
    """Every retraining with its interval. Positive is better for the new version."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "axes.edgecolor": "#c2c2c2", "xtick.color": "#555", "axes.labelcolor": "#555", "text.color": "#222"}):
        fig, axes = plt.subplots(1, 2, figsize=(14, 1.8 + .75 * len(rows)), sharey=True)
        for ax, (key, title) in zip(axes, (("mae", "MAE (túi mỗi ngày)"), ("pinball", "Pinball"))):
            for i, r in enumerate(rows):
                short = f"{key}_gain_low" not in r
                if not short:
                    ax.plot([r[f"{key}_gain_low"], r[f"{key}_gain_high"]], [i, i], color="#257de0", lw=3, alpha=.45, solid_capstyle="round")
                ax.plot(r[f"{key}_gain"], i, "o", ms=9, color="white" if short else "#257de0", markeredgecolor="#8a8a8a" if short else "#257de0", markeredgewidth=1.6)
                ax.annotate(vn(r[f"{key}_gain"]), (r[f"{key}_gain"], i), xytext=(0, 9), textcoords="offset points", ha="center")
            ax.axvline(0, color="#555", lw=1)
            ax.set_ylim(len(rows) - .4, -.7)
            ax.set_yticks(range(len(rows)), names)
            ax.tick_params(axis="y", length=0)
            ax.set_title(f"{title}: bản mới giảm được bao nhiêu sai số?", loc="left", weight="bold")
            ax.set_xlabel("dưới 0: bản mới kém hơn · trên 0: bản mới tốt hơn")
        fig.text(.01, .02, "Vạch: khoảng tin cậy 95%, theo khối 14 ngày. Chấm rỗng: quá ít ngày nên không có khoảng.", color="#555", fontsize=9)
        fig.tight_layout(pad=1.4, rect=(0, .06, 1, 1))
        fig.savefig(path, dpi=100, metadata={"Software": None})
        plt.close(fig)


# --- use a version again ----------------------------------------------------------------------------------------------
def load_code(uri: str, name: str, number: str) -> str:
    return "\n".join((
        "import mlflow, pandas as pd", f'mlflow.set_tracking_uri("{uri}")', f'model = mlflow.pyfunc.load_model("models:/{name}/{number}")',
        f'version = mlflow.MlflowClient().get_model_version("{name}", "{number}")',
        f'days = pd.read_csv(mlflow.artifacts.download_artifacts(run_id=version.run_id, artifact_path="study/{DAYS}"), index_col="date", parse_dates=["date"])',
        "print(model.predict(days))  # mỗi ngày: cận dưới, dự báo giữa, cận trên; chưa chỉnh khoảng"))


def forecast_again(uri: str, name: str, number: str) -> float:
    """The largest difference between the stored forecasts of an imported version and those it gives now. Nothing is written."""
    import mlflow

    mlflow.set_tracking_uri(uri)
    run = mlflow.MlflowClient().get_model_version(name, number).run_id
    read = lambda file: pd.read_csv(mlflow.artifacts.download_artifacts(run_id=run, artifact_path=f"study/{file}"), index_col="date", parse_dates=["date"], float_precision="round_trip")
    days, stored = read(DAYS), read(FORECASTS)
    again = np.asarray(mlflow.pyfunc.load_model(f"models:/{name}/{number}").predict(days), dtype=float)
    print(f"{name} version {number}: {len(days)} days, {days.index[0].date()} to {days.index[-1].date()}")
    return float(np.abs(again - stored[[f"{k}_new" for k in RAW]].to_numpy()).max())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--tracking-uri", "--model", "--version"):
        ap.add_argument(name, required=True)
    args = ap.parse_args()
    if difference := forecast_again(args.tracking_uri, args.model, args.version):
        raise SystemExit(f"DIFFERENT: up to {difference:.3g}")
    print("SAME: every forecast equals the stored one")


if __name__ == "__main__":
    main()
