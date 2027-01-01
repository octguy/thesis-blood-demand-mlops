"""Which value of each choice is best, and under which kind of change? Rules: docs/giao-thuc-tot-nhat-khi-nao.md, fixed before any score.

    PYTHONPATH=src:tools python tools/run_best_when.py simulate CSV --out RUNS
    PYTHONPATH=src:tools python tools/run_best_when.py real CSV TRANSPORT --out RUNS

CSV is the platelet file of Zenodo 14651033, TRANSPORT the folder that tools/run_changed_pattern_study.py reads.
Every simulated series and every real one is one file in RUNS, so a run that was stopped goes on where it was."""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import run_changed_pattern_study as changed
import run_false_alarms as calm

from bloodcast import policy, sources
from bloodcast.evaluate import pinball_daily
from bloodcast.features import build_features
from bloodcast.models import make_model, quantile_model_spec
from bloodcast.pipeline import fill_missing

Q, DAY, WARM, LEVEL, SEEDS = [0.1, 0.5, 0.9], pd.Timedelta(days=1), 112, 65.0, 40
START, FIRST = pd.Timestamp("2018-01-01"), pd.Timestamp("2015-01-05")  # two Mondays, 156 weeks apart
DAYS = pd.date_range(FIRST, START + 364 * DAY)
SITUATIONS = ("stable", "growth", "jump", "drop", "weekdays", "bump", "noise")
# baseline days (0: none), days of history learned from (0: all), days between two refits (0: never)
NOW = (90, 0, 90)
SETUPS = [NOW, *[(b, 0, 90) for b in (0, 28, 180, 365)], *[(b, 365, 90) for b in (0, 28, 90, 180, 365)], (90, 180, 90), (90, 730, 90), (90, 0, 0), (90, 0, 28), (90, 0, 180)]
RANGES = (None, 28, 56, 112)
ALERTS = {"never": None, "5": (5, False), "7": (7, False), "9": (9, False), "7 either side": (7, True), "every 28 days": (0, False)}
OPERATIONS = changed.t.study.CONFIG.parent / "zenodo_operations.yaml"


def simulated(seed: int, weekday, whole) -> tuple[dict, int]:
    """The seven situations of one seed: the same errors and the same day of change in each."""
    rng = np.random.default_rng(seed)
    noise = whole[rng.integers(0, len(whole), len(DAYS) // 7 + 1)].ravel()[: len(DAYS)]
    begin = len(DAYS) - 365
    change = begin + int(rng.integers(14, 180))  # day 15 to day 180 of the scored year
    after, dow, t = np.arange(len(DAYS)) >= change, DAYS.day_of_week.to_numpy(), np.arange(len(DAYS))
    base = LEVEL + weekday[dow]
    moved = LEVEL * (np.isin(dow, (1, 2)) * 0.2 - (dow >= 5) * 0.2)
    made = {
        "stable": base + noise,
        "growth": (base + noise) * 1.14 ** ((t - begin) / 365),
        "jump": (base + noise) * np.where(after, 1.3, 1),
        "drop": (base + noise) * np.where(after, 0.6, 1),
        "weekdays": base + noise + after * moved,
        "bump": (base + noise) * np.where(after & (t < change + 30), 1.3, 1),
        "noise": base + noise * np.where(after, 1.6, 1),
    }
    return {k: pd.Series(np.maximum(np.round(v), 0), DAYS) for k, v in made.items()}, change


def tables(y, exog, holidays) -> dict:
    cfg = {**changed.t.read(OPERATIONS)["features"], "holidays": holidays, **({} if exog is not None else {"exogenous": []})}
    return {b: build_features(y, exog, {**cfg, "level_window": b or 90}) for b in (0, 28, 90, 180, 365)}


def models(baseline: int, weather: bool) -> dict:
    """The seven models of the system with another baseline. Without one they get the demand itself and forecast it directly."""
    out = {}
    for name, spec in changed.t.read(changed.t.study.CONFIG.parent / "ops_zenodo_prod2019.yaml")["policy"]["models"].items():
        columns = [c for c in spec["columns"] if weather or not c.startswith("exog_")]
        spec = {**spec, "columns": columns if baseline else [c.removeprefix("dev_") for c in columns], "target_anchor": f"level_{baseline}"}
        if not baseline:
            del spec["target_anchor"]
        out[name] = quantile_model_spec(spec, Q)
    return out


def origins(first, start, last, every: int) -> list:
    """Days of a fit: the warm-up and the scored period each have their own calendar, as in the study of changed patterns."""
    return [d for a, b in ((first, start - DAY), (start, last)) for d in pd.date_range(a, b, freq=f"{every or 10_000}D")]


def forecasts(frame, spec, memory, every, start, last, filled=(), fitted=None, name=None) -> np.ndarray:
    first, parts = start - WARM * DAY, []
    days = origins(first, start, last, every)
    for since, until in zip(days, [*days[1:], last + DAY]):
        key = name and name(since)
        model = None if fitted is None else fitted.get(key)
        if model is None:
            keep = (frame.index < since) & ~frame.index.isin(filled) & (frame.index >= since - (memory or 10_000) * DAY)
            model = make_model(spec).fit(frame[keep])
            if fitted is not None:
                fitted[key] = model
        parts.append(np.asarray(model.predict(frame.loc[since:until - DAY]), dtype=float))
    return np.concatenate(parts)


def shown(raw, y, window) -> np.ndarray:
    return policy.served_quantiles(pd.DataFrame(raw, columns=Q), pd.Series(y), window).to_numpy()


def loss(y, f) -> np.ndarray:
    return np.asarray(pinball_daily(y, f, Q))


def in_use(raw_loss, served, y, begin, starting, level, either=False) -> np.ndarray:
    """Which model serves each day: bloodcast.policy.replay with the numbers of the system, and two more ways to open a comparison:
    `level` 0 opens one whenever 28 days have passed, `either` also counts the days below the range."""
    n, active, trial, compared = len(y), starting, None, None
    above, below, out = np.zeros(n, bool), np.zeros(n, bool), np.full(n, -1)
    for t in range(begin, n):
        if trial and t - trial[1] == 28:
            old, new = raw_loss[active, t - 28:t].mean(), raw_loss[trial[0], t - 28:t].mean()
            active, trial = (trial[0] if policy.wins_shadow(new, old, 0) else active), None
        opened = level is not None and t - begin >= 28 and (above[t - 28:t].sum() >= level or (either and below[t - 28:t].sum() >= level))
        if opened and trial is None and (compared is None or t - compared >= 28):
            compared, scores = t, raw_loss[:, t - 28:t].mean(1)
            best = policy.lowest({m: v for m, v in enumerate(scores) if m != active})[0]
            if policy.passes_gate(scores[best], scores[active], "better"):
                trial = (best, t)
        out[t], above[t], below[t] = active, y[t] > served[active, t, 2], y[t] < served[active, t, 0]
    return out


def judged(y, raw_of: dict, periods: dict, keep: dict | None = None) -> pd.DataFrame:
    """Every option of every choice, for each of the seven models. `periods`: name -> mask of the days that are scored.
    `y` and the forecasts begin WARM days before the first served day. `keep` collects the daily loss of each model."""
    rows, names = [], list(raw_of[NOW])

    def add(choice, option, model, f, extra=None):
        daily = {"pinball": loss(y, f), "inside": (f[:, 0] <= y) & (y <= f[:, 2]), "width": f[:, 2] - f[:, 0], "abs_error": abs(y - f[:, 1]), **(extra or {})}
        if keep is not None:
            keep.setdefault((choice, option), []).append(daily["pinball"])
        for period, mask in periods.items():
            rows.append({"period": period, "choice": choice, "option": option, "model": model, **{k: float(np.mean(v[mask])) for k, v in daily.items()}})

    def switched(raw, served, alert, starting):
        used = in_use(np.array([loss(y, r) for r in raw]), served, y, WARM, starting, *alert)
        return np.where(used[:, None] < 0, np.nan, served[np.maximum(used, 0), np.arange(len(y))]), used

    for setup, raw in raw_of.items():
        raw = np.array([raw[m] for m in names])
        served = np.array([shown(r, y, 56) for r in raw])
        for i, m in enumerate(names):
            add("setup", "/".join(map(str, setup)), m, served[i])
        add("system", "/".join(map(str, setup)), "as on AWS", switched(raw, served, ALERTS["7"], names.index("quantile_regression"))[0])
        if setup != NOW:
            continue
        for window in RANGES:
            for i, m in enumerate(names):
                add("range", str(window or "none"), m, shown(raw[i], y, window))
        for option, alert in ALERTS.items():
            for i, m in enumerate(names):
                f, used = switched(raw, served, alert or (None,), i)
                add("alert", option, m, f, {"switches": np.r_[0, (np.diff(used) != 0) & (used[:-1] >= 0)] * 365.0})
    return pd.DataFrame(rows)


def one_seed(seed: int, csv: Path, out: Path) -> str:
    warnings.filterwarnings("ignore")
    made, change = simulated(seed, *calm.weeks(csv))
    holidays, fitted, parts = changed.t.read(calm.ROOT / "configs/holidays_cn.yaml")["holidays"], {}, []
    days = DAYS[len(DAYS) - 365 - WARM:]
    for situation, y in made.items():
        frames, raw = tables(y, None, holidays), {}
        for setup in SETUPS:
            b, memory, every = setup

            def name(since, model, seen=situation, which=(b, memory)):  # a fit that saw no day after the change is the same in every situation but growth
                return which, model, since, "before" if seen != "growth" and since <= DAYS[change] else seen

            raw[setup] = {m: forecasts(frames[b], spec, memory, every, START, DAYS[-1], fitted=fitted, name=partial(name, model=m)) for m, spec in models(b, False).items()}
        parts.append(judged(y.loc[days].to_numpy(), raw, {"year": np.arange(len(days)) >= WARM}).assign(situation=situation))
        fitted = {k: v for k, v in fitted.items() if k[-1] == "before"}
    table = pd.concat(parts).assign(seed=seed, change=str(DAYS[change].date()))
    table.to_csv(out / f"sim-{seed:02d}.tmp", index=False, float_format="%.9g")
    (out / f"sim-{seed:02d}.tmp").rename(out / f"sim-{seed:02d}.csv")
    return f"sim-{seed:02d}"


def real_series(csv: Path, transport: Path) -> dict:
    """name -> (demand, weather, holidays, first served day, last day, filled days)"""
    cfg = changed.t.read(OPERATIONS)
    data = sources.load({**cfg["source"], "path": str(csv)})
    y = data.demand.query("series == 'platelet_total'").set_index("date")["y"]
    y = y.reindex(pd.date_range(y.index[0], y.index[-1]))
    gaps, cn = y.index[y.isna()], changed.t.read(calm.ROOT / "configs/holidays_cn.yaml")["holidays"]
    weather = data.exog if "date" not in data.exog else data.exog.set_index("date")
    out = {f"platelets_{year}": (fill_missing(y)[:f"{year}"], weather, cn, pd.Timestamp(f"{year}-01-01"), pd.Timestamp(f"{year}-12-31"), gaps) for year in (2018, 2019)}
    for k, (v, h) in changed.series(transport).items():
        out[k] = (v, None, [{"name": "holiday", "start": str(d.date()), "end": str(d.date())} for d in h], changed.START, changed.END, gaps[:0])
    return out


def real_raw(key, demand, weather, holidays, start, last, gaps, setup, model):
    warnings.filterwarnings("ignore")
    b, memory, every = setup
    return key, setup, model, forecasts(tables(demand, weather, holidays)[b], models(b, weather is not None)[model], memory, every, start, last, filled=gaps)


def real(csv, transport, out, workers) -> None:
    data = {k: v for k, v in real_series(csv, transport).items() if not (out / f"real-{k}.csv").exists()}
    got = {k: {s: {} for s in SETUPS} for k in data}
    with ProcessPoolExecutor(workers) as ex:
        jobs = [ex.submit(real_raw, k, *v, s, m) for k, v in data.items() for s in SETUPS for m in models(90, True)]
        for job in as_completed(jobs):
            k, s, m, f = job.result()
            got[k][s][m] = f
            if all(len(x) == 7 for x in got[k].values()):
                demand, _, _, start, last, gaps = data[k]
                days = pd.date_range(start - WARM * DAY, last)
                keep = ~days.isin(gaps)  # a day without a real number is neither scored nor counted
                days, y = days[keep], demand.loc[days].to_numpy()[keep]
                raw = {x: {n: got[k][x][n][keep] for n in models(90, True)} for x in SETUPS}
                periods = {str(start.year): days >= start} if start.year == last.year else {"2018-2019": (days >= start) & (days.year < 2020), "2020-2022": days.year >= 2020}
                judged(y, raw, periods).assign(series=k).to_csv(out / f"real-{k}.csv", index=False, float_format="%.9g")
                np.savez_compressed(out / f"real-{k}.npz", y=y, days=days.strftime("%Y-%m-%d").to_numpy(dtype="U10"), **{f"{'_'.join(map(str, x))}-{n}": f for x, each in raw.items() for n, f in each.items()})
                print("done", k, flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=("simulate", "real"))
    ap.add_argument("inputs", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--seeds", type=int, default=SEEDS)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.stage == "real":
        return real(*a.inputs, a.out, a.workers)
    with ProcessPoolExecutor(a.workers) as ex:
        for job in as_completed([ex.submit(one_seed, s, a.inputs[0], a.out) for s in range(a.seeds) if not (a.out / f"sim-{s:02d}.csv").exists()]):
            print("done", job.result(), flush=True)


if __name__ == "__main__":
    main()
