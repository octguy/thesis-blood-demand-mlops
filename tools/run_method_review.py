#!/usr/bin/env python3
"""Run the review of the method before 2019 (docs/giao-thuc-phuong-phap.md), one part after another.

    .venv/bin/python tools/run_method_review.py --part I --output DIR      # then II, IIIa and IV, in the same DIR
    .venv/bin/python tools/run_method_review.py --part known --output OTHER_DIR --reference POLICY_STUDY_2018

The rules are locked in that document and every number is in configs/public/method_review.yaml. This script carries them out.
- I: do the starting model, the refit cadence and the alert level of 2018 stand on 2017? II: should a bad refit be stopped,
  and by which gate? IIIa: what happened around the real rises of demand. IV: what does each part of the system add?
  Step III.b (demand multiplied by a ratio) was declined by the author on 25/12/2026 and does not exist here.
- Each part has a folder of its own, sealed when it is finished. A later part reads the sealed results of those before it,
  and refuses one that was made by another commit, from other data or settings, or from other earlier results.
- Done once: every start is written to the ledger of the policy study, outside the output. A start in another folder after the
  first needs --reason, which is kept there and in every result. `known` is noted too, but is no start of the study.
- `known` decides nothing. With the original settings it must give the stored results of 2018 again.
- Resumable: forecasts and the trials of an origin are files with their hash, and a started part goes on after them. The same
  code, data and settings give the same files, wherever a session was stopped.
- Every trial and decision is in MLflow, in DIR/mlflow.db unless --tracking-uri names another store.
- Public Zenodo data only, from committed code only. The source file goes on after 2018-12-31: it is hashed and split as a
  whole, but no later number reaches a feature, a model, a score or a tolerance.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import hashlib
import io
import json
import multiprocessing
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_basis_study as basis  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd
import run_fault_study as faults
import run_policy_study as nightly
import yaml

from bloodcast import policy, sources
from bloodcast.evaluate import contiguous_block_indices
from bloodcast.features import build_features
from bloodcast.models import make_model
from bloodcast.ops import policies

thresholds, study = basis.thresholds, basis.study
read, write = nightly.read, nightly.write
CONFIG = ROOT / "configs/public/method_review.yaml"
PROTOCOL = ROOT / "docs/giao-thuc-phuong-phap.md"
PARTS = ("I", "II", "IIIa", "IV")
KNOWN = "known"
KIND = "method review"  # its name in the ledger
SERVERS = (15000, 15001, 5000)  # MLflow servers of other work: never written to from here
ONE_DAY = pd.Timedelta(days=1)
NO_GAPS = pd.DatetimeIndex([])  # 2016 to 2018 have every day (load_frame refuses otherwise)

# The four conclusions of the protocol, in its words.
BENEFIT, HARM, NO_DIFFERENCE, NOT_ENOUGH = "có lợi rõ", "kém rõ", "không có khác biệt nào xảy ra", "chưa đủ bằng chứng"
MORE_OFTEN, LESS_OFTEN = "cao hơn rõ", "thấp hơn rõ"  # of a share, where higher is not a benefit by itself
STANDS, UNSTABLE, REPLACED = "đứng vững", "không ổn định giữa hai năm", "được thay"
G0, G1, G2, G3 = GATES = ("G0", "G1", "G2", "G3")
NORMAL, MODEL, DATA, LIVE = "normal refit", "model defects", "data defects", "only when serving"
RUNGS = {"S0": "once", "S1": "checked", "S2": "adjusted", "S3": "scheduled", "S4": "pool"}
ADDS = {"S1": "kiểm tra dữ liệu mỗi đêm", "S2": "chỉnh khoảng mỗi đêm", "S3": "huấn luyện lại theo lịch", "S4": "cảnh báo, so sánh, shadow, đổi mô hình"}


# --- comparisons ----------------------------------------------------------------------------------------------------
def same(a, b) -> bool:
    """Are two series equal on every row, up to rounding? Series of other days or origins are refused, never compared by position."""
    if isinstance(a, pd.Series) and isinstance(b, pd.Series) and not a.index.equals(b.index):
        raise ValueError("The two series are not about the same days or origins")
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if not (np.isfinite(a).all() and np.isfinite(b).all()):
        raise ValueError("Only finite numbers can be called equal")
    return not policy.beyond_rounding(np.abs(a - b).max(), np.abs(a).max(), np.abs(b).max())


def conclusion(c: dict | None, identical: bool = False, words=(BENEFIT, HARM)) -> str:
    """One of the four conclusions about a gain with its interval. None: a denominator was 0, so there is no interval."""
    if identical:
        return NO_DIFFERENCE
    return NOT_ENOUGH if c is None else {1: words[0], -1: words[1], 0: NOT_ENOUGH}[basis.clearly(c)]


def pooled(years: dict[int, pd.Series]) -> pd.Series:
    """Both years as one series, with a day between them that has no row, so that no block of days holds both. The dates
    of the later year are moved for that: they only say which days are neighbours."""
    parts = [s.set_axis(s.index + i * ONE_DAY) for i, s in enumerate(years.values())]
    return pd.concat(parts)


def compared(reference: pd.Series, candidate: pd.Series, boot: dict) -> dict:
    """What the candidate saves a day, and the conclusion."""
    c = thresholds.compare(reference, candidate, boot)
    return {**c, "conclusion": conclusion(c, same(reference, candidate))}


FIRST_STEP = "2018-01-01"  # origins get one step each; which day they start on changes nothing


def origin_draws(n: int, block: int, boot: dict) -> np.ndarray:
    """Positions of the resampled origins of one year, one row per draw: blocks of consecutive origins. Everything that
    belongs to an origin is taken with it, because every series of the part is resampled with these same positions."""
    return contiguous_block_indices(pd.date_range(FIRST_STEP, periods=n), block, boot["draws"], np.random.default_rng(boot["seed"]))


def shares(numerators: pd.Series, denominators: pd.Series) -> pd.Series:
    """The ratio of every origin; 0 where nothing was counted."""
    return (numerators / denominators.where(denominators != 0)).fillna(0.0)


def ratio_compare(a: tuple, b: tuple | float, block: int, boot: dict, words=(BENEFIT, HARM)) -> dict:
    """a - b, each a ratio given as (numerators, denominators), series by origin, or a fixed number. In every draw both are
    computed again from the sums. A denominator of 0, in the data or in a draw, leaves no evidence. Ratios that are equal at
    every origin do not differ, whatever they were counted over."""
    fixed = not isinstance(b, tuple)
    b = (pd.Series(float(b), a[0].index), pd.Series(1.0, a[0].index)) if fixed else b
    if not all(x.index.equals(a[0].index) for x in (*a, *b)):
        raise ValueError("The two ratios are not about the same origins")
    equal = not fixed and bool(((a[1] == 0) == (b[1] == 0)).all()) and same(shares(*a), shares(*b))
    a, b = ([x.to_numpy(dtype=float) for x in pair] for pair in (a, b))
    if a[1].sum() == 0 or b[1].sum() == 0:
        return {"value": np.nan, "reference": np.nan, "gain": np.nan, "gain_low": np.nan, "gain_high": np.nan, "conclusion": NOT_ENOUGH}
    value, reference = a[0].sum() / a[1].sum(), b[0].sum() / b[1].sum()
    found, draws = {"value": value, "reference": reference, "gain": value - reference}, origin_draws(len(a[0]), block, boot)
    sums = [x[draws].sum(axis=1) for x in (*a, *b)]
    if (sums[1] == 0).any() or (sums[3] == 0).any():
        return {**found, "gain_low": np.nan, "gain_high": np.nan, "conclusion": NOT_ENOUGH}
    low, high = np.quantile(sums[0] / sums[1] - sums[2] / sums[3], study.interval_ends(boot))
    c = thresholds.settled({"gain": value - reference, "gain_low": float(low), "gain_high": float(high)}, value, reference)
    return {**found, **c, "conclusion": conclusion(c, equal, words)}


def distinct(origins, before: int, after: int) -> int:
    """How many of the origins can be taken so that the days they use (`before` days before, `after` from it on) never overlap."""
    taken = []
    for t in sorted(origins):
        if not taken or (t - taken[-1]).days >= before + after:
            taken.append(t)
    return len(taken)


# --- the inputs -----------------------------------------------------------------------------------------------------
class Inputs:
    """Demand and weather up to the end of 2018, the features made from them, and the settings of every model."""

    def __init__(self, cfg: dict, review: dict, specs: dict[str, dict], frame: pd.DataFrame, demand: pd.Series, weather: pd.DataFrame, ratio: float):
        self.cfg, self.review, self.specs, self.frame, self.demand, self.weather, self.ratio = cfg, review, specs, frame, demand, weather, ratio
        self.q, self.level = cfg["quantiles"], f"level_{cfg['features']['level_window']}"

    def features(self, demand: pd.Series) -> pd.DataFrame:
        """The features of another history of demand."""
        return build_features(demand, self.weather, {**self.cfg["features"], "holidays": self.cfg["holidays"]})


def load_inputs(review: dict, identity: dict) -> tuple[Inputs, dict]:
    """Demand and weather up to 2018-12-31. The source file goes on after it and is hashed and split as a whole, but no later
    number reaches a feature, a model, a score or a tolerance: the rows are cut here, before anything is made from them."""
    cfg, rules = read(study.CONFIG), read(nightly.THRESHOLDS)
    s = nightly.resolve(review["known"]["year"], read(nightly.CONFIG), cfg, rules, identity)
    check_current(review, s)
    raw = sources.load({"name": "zenodo_platelet", "path": study.DATA, "start_date": "2016-01-01", "nrows": study.LAST_ROW})
    demand = raw.demand.query("series == 'platelet_total'").set_index("date")["y"].asfreq("D").astype(float)
    frame = study.load_frame(cfg)
    inputs = Inputs({**cfg, "holidays": read(study.HOLIDAYS)["holidays"]}, review, s["specs"], frame, demand, raw.exog, s["extreme_value_ratio"])
    if max(frame.index.max(), demand.index.max(), raw.exog.index.max()) > study.LAST_DAY or not inputs.features(demand).equals(frame):
        raise SystemExit("The features are not those of the study, or a day after 2018 was read")
    return inputs, s


def check_current(review: dict, s: dict) -> None:
    """The values this configuration calls current must be those the earlier studies chose."""
    p, now = review["policy"], review["current"]
    mine = {**now, **{k: p[k] for k in ("shadow_days", "margin_percent", "recheck_days", "calibration_days", "calibration_gamma")}, "miss_window_days": p["monitor_days"], "comparison_days": p["monitor_days"]}
    if wrong := {k: (v, s[k]) for k, v in mine.items() if s[k] != v}:
        raise SystemExit(f"method_review.yaml does not hold the values in use (here, there): {wrong}")


def year_rules(review: dict, year: int) -> dict:
    return review["years"][year]


def origin_days(review: dict, year: int) -> pd.DatetimeIndex:
    o = review["origins"]
    days = pd.date_range(*(year_rules(review, year)["origins"][k] for k in ("start", "end")), freq=pd.Timedelta(days=o["every_days"]))
    if len(days) != o["per_year"]:
        raise SystemExit(f"{year} has {len(days)} origins, expected {o['per_year']}")
    return days


# --- forecasts kept on disk -----------------------------------------------------------------------------------------
class Work:
    """The folder of the study, its MLflow book, and how many processes may fit at once. Set by main: `study`, all that
    decides a result (commit, data, settings, code), `start`, why and after which other folders this one was begun, `loop` and
    `identity`, the settings and the name of the data for the nightly loop."""

    def __init__(self, out: Path, inputs: Inputs, book, workers: int):
        self.out, self.inputs, self.book, self.workers = out, inputs, book, workers
        self.absent = {}  # (year, model, cadence) -> why it has no warm-up

    def run(self, function, jobs: list[tuple]) -> list:
        if self.workers == 1 or len(jobs) == 1:
            return [function(*j) for j in jobs]
        with ProcessPoolExecutor(self.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            return [f.result() for f in [pool.submit(function, *j) for j in jobs]]


def marker(what: dict, role: str, content: bytes) -> str:
    """One checksum over all that decides a file, in its order, which table of it this is, and its content."""
    return hashlib.sha256(nightly.in_order([plain(what), role]).encode() + b"\n" + content).hexdigest()


def check_marker(path: Path, mark: Path, what: dict, role: str) -> None:
    if not mark.exists() or mark.read_text(encoding="utf-8") != marker(what, role, path.read_bytes()):
        raise SystemExit(f"{path} is not the file that was written here: it was changed, or made for something else (commit, data, setting, cadence, gate, tolerance or role)")


def kept(path: Path, what: dict, role: str, make) -> pd.DataFrame:
    """The table of `path`, made if it is not there. Always read back from the file, so a session that goes on sees the same
    digits. One that is not as it was written, for this `what` and this `role`, is refused."""
    mark = path.with_suffix(".sha256")
    if not path.exists():
        text = make().to_csv(index=False)
        write(mark, marker(what, role, text.encode()))
        write(path, text)
    check_marker(path, mark, what, role)
    return pd.read_csv(io.BytesIO(path.read_bytes()), float_precision="round_trip")


NOT_THERE = "không có"


class CannotRun(SystemExit):
    """A model that cannot be fitted on the days it has."""


def rolled(out: Path, name: str, what: dict, model: str, *args) -> pd.DataFrame:
    """nightly.forecast(out, name, *args), whose file also gets the marker of this review. A file without one was left by a
    session that stopped in between: it is made again."""
    path = out / "forecasts" / f"{name}.csv"
    mark = path.with_suffix(".marker")
    if path.exists() and not mark.exists():
        path.unlink()
    if not path.exists():
        try:
            nightly.forecast(out, name, *args)
        except ValueError as problem:
            raise CannotRun(f"The model {model} cannot be run for {name}: {problem}") from problem
        except Exception as problem:  # the machine or a library: the traceback says for which model
            problem.add_note(f"while the model {model} was run for {name}")
            raise
        write(mark, marker(what, "forecasts", path.read_bytes()))
    check_marker(path, mark, what, "forecasts")
    return nightly.forecast(out, name, *args)


def tried(*job) -> str | None:
    """Why the model of a job cannot run, or nothing."""
    try:
        rolled(*job)
    except CannotRun as problem:
        return str(problem)
    return None


def forecasts(w: Work, wanted: list[tuple[int, str, int, str]], end: dict | None = None, may_lack: bool = False) -> dict[tuple, pd.DataFrame]:
    """(year, model, cadence, "period" or "warm_up") -> its forecasts, each model fitted only on the days before a refit.
    Cadence 0 fits once. `end`: year -> a later last day of its run. A model that cannot run is a failed trial, and the study
    stops; with `may_lack` it is left out and noted instead."""
    jobs, i = {}, w.inputs
    for year, model, cadence, part in wanted:
        period = dict(year_rules(i.review, year)[part])
        if part == "period" and end:
            period["end"] = end.get(year, period["end"])
        name = f"{year}-{model}-every{cadence}-{part}" + ("" if period["end"] == year_rules(i.review, year)[part]["end"] else f"-to-{period['end']}")
        what = {"study": w.study, "year": year, "model": model, "cadence_days": cadence, "part_of_year": part, "period": period}
        refits = [(period["start"], period["end"], study.effective_refit_days(cadence, period["start"], period["end"]))]
        jobs[year, model, cadence, part] = (w.out, name, what, model, i.specs[model], refits, i.frame, NO_GAPS)
    new = {k: j for k, j in jobs.items() if not (w.out / "forecasts" / f"{j[1]}.marker").exists()}
    for key, why in zip(new, w.run(tried, list(new.values()))):
        if why:
            year, model, cadence, part = key
            w.book.failed(f"{model} · every {cadence} days · {part} {year}", "forecasts", {"model": model, "cadence_days": cadence, "part_of_year": part, "year": year, "spec": json.dumps(i.specs[model])}, why)
            if not may_lack:
                raise SystemExit(f"{why}. The study stops here")
            w.absent[year, model, cadence] = why
            del jobs[key]
    made = {k: rolled(*j) for k, j in jobs.items()}
    for (year, model, cadence, part), f in made.items():
        w.book.replayed(f"{model} · every {cadence} days · {part} {year}", "forecasts", {"model": model, "cadence_days": cadence, "part_of_year": part, "year": year, "from": str(f.index[0].date()), "to": str(f.index[-1].date()), "spec": json.dumps(i.specs[model])},
                        study.score(f, i.q), {"forecasts.csv": f.to_csv(index_label="date")})
    return made


# --- the gate -------------------------------------------------------------------------------------------------------
def fitted(spec: dict, frame: pd.DataFrame, before: pd.Timestamp):
    """The model as fitted on every day before `before`."""
    return make_model(spec).fit(frame[frame.index < before])


def predicted(model, frame: pd.DataFrame, days: pd.DatetimeIndex, q: list) -> pd.DataFrame:
    return pd.DataFrame(np.asarray(model.predict(frame.loc[days]), dtype=float), index=days, columns=q)


def losses_of(f: pd.DataFrame, y: pd.Series, q: list) -> pd.Series:
    return study.daily_loss(f.assign(y_true=y.reindex(f.index)), q)


def measures(new: pd.DataFrame, old: pd.DataFrame, issued: pd.DataFrame, test: pd.DataFrame | None, y: pd.Series, q: list) -> dict:
    """What the gates look at, over the window before a refit: G2 how far the new copy is from the old one, G1 how much more
    the test copy, which has not learned the window, loses than the forecasts that were issued. The two pinballs of G1 are kept beside it:
    they say how large its rounding can be."""
    distance = float((new[q] - old[q]).abs().to_numpy().mean())
    tested, was = np.nan if test is None else float(losses_of(test, y, q).mean(skipna=False)), float(losses_of(issued, y, q).mean(skipna=False))
    return {G2: distance, G1: tested - was, "test_pinball": tested, "issued_pinball": was}


def over(gate: str, m: dict, tolerance: dict) -> bool:
    """Is the measure of a gate above its tolerance by more than rounding? That of G1 is a difference of two pinballs, so its
    rounding goes by them and not by what is left."""
    value, limit, sizes = m[gate], tolerance[gate], [m["test_pinball"], m["issued_pinball"]] if gate == G1 else []
    if np.isnan([value, limit, *sizes]).any():
        raise ValueError(f"{gate} has no value here: {m}, tolerance {limit}")
    return policy.beyond_rounding(value - limit, value, limit, *sizes)


def blocks(gate: str, invalid: bool, m: dict, tolerance: dict) -> bool:
    """Is the old copy kept? Every gate also has the condition of G0."""
    looked = {G0: (), G1: (G1,), G2: (G2,), G3: (G1, G2)}[gate]
    return bool(invalid) or any(over(k, m, tolerance) for k in looked)


def old_as_issued(spec: dict, frame: pd.DataFrame, T: pd.Timestamp, days: pd.DatetimeIndex, cadence: int, q: list) -> tuple:
    """The copy in use before T, and what the system had issued for past `days`: each by the copy fitted on the last refit
    day up to it, counted back from T. With a cadence as long as the window both are the one old copy."""
    old, parts = fitted(spec, frame, T - pd.Timedelta(days=cadence)), []
    back = np.ceil((T - days).days / cadence).astype(int)
    for k in np.unique(back):
        model = old if k == 1 else fitted(spec, frame, T - pd.Timedelta(days=int(k) * cadence))
        parts.append(predicted(model, frame, days[back == k], q))
    return old, pd.concat(parts).sort_index()


def spoiled(i: Inputs, T: pd.Timestamp, factor: float) -> tuple[pd.Series, list[pd.Timestamp]]:
    """Demand with the days before T recorded as `factor` times what it was. Each evening the nightly check sees the newest
    number, against the usual level of the numbers in the file. Where it stops, a person puts the right number back."""
    y, stopped = i.demand.copy(), []
    window, least = i.cfg["features"]["level_window"], i.cfg["features"]["level_min_periods"]
    for d in pd.date_range(T - pd.Timedelta(days=i.review["part_II"]["data_defects"]["days"]), T - ONE_DAY):
        before = y.loc[d - pd.Timedelta(days=window) : d - ONE_DAY]
        if len(before) < least:
            raise ValueError(f"No usual level for {d.date()}")
        if policies.study_unusual(y[d] * factor, before.mean(), i.ratio):
            stopped.append(d)
        else:
            y[d] *= factor
    return y, stopped


def origin_trials(i: Inputs, year: int, T: pd.Timestamp, cadence: int, damaged: bool) -> pd.DataFrame:
    """One refit at T for every model, right and (`damaged`) broken on purpose: what the gates look at, and what the new and
    the old copy lose afterwards. Before the decision only days before T are used. `long_loss` is always over the 90 days
    from T with one fixed copy, also where the next refit comes sooner."""
    r, q, rows = i.review["part_II"], i.q, []
    window = pd.date_range(T - pd.Timedelta(days=r["window_days"]), T - ONE_DAY)
    last = pd.Timestamp(year_rules(i.review, year)["period"]["end"])
    after = pd.date_range(T, min(T + pd.Timedelta(days=r["long_score_days"] - 1), last))
    horizon = {"loss": min(r["score_days"], cadence), "long_loss": r["long_score_days"]}
    enough = T + pd.Timedelta(days=r["long_score_days"] - 1) <= last
    bad = {f: spoiled(i, T, f) for f in r["data_defects"]["factors"]} if damaged else {}
    bad = {f: (i.features(y), stopped) for f, (y, stopped) in bad.items()}

    for name, spec in i.specs.items():
        frame, y = i.frame, i.frame["y"]
        old, issued = old_as_issued(spec, frame, T, window, cadence, q)
        old_window, old_after = predicted(old, frame, window, q), predicted(old, frame, after, q)
        new, test = fitted(spec, frame, T), fitted(spec, frame, window[0])
        new_window, new_after, test_window = predicted(new, frame, window, q), predicted(new, frame, after, q), predicted(test, frame, window, q)

        def add(group, defect, served, m, invalid, kept_after=old_after, stopped=()):
            row = {"year": year, "origin": T.date(), "model": name, "group": group, "defect": defect, "invalid": invalid, "stopped_on": "; ".join(str(d.date()) for d in stopped), **m}
            for column, days in horizon.items():
                for copy_, f in (("new", served), ("old", kept_after)):
                    row[f"{copy_}_{column}"] = np.nan if column == "long_loss" and not enough else float(losses_of(f.iloc[:days], y, q).mean(skipna=False))
            rows.append(row)

        bad_forecast = lambda f: not policies.valid(f.iloc[0])  # noqa: E731  the loop looks at the forecast for T (G0)
        right = measures(new_window, old_window, issued, test_window, y, q)
        add(NORMAL, "none", new_after, right, bad_forecast(new_after))
        if not damaged:
            continue
        # The model is broken in the same way in the test copy and in the new one.
        d, level = r["model_defects"], frame[i.level]
        always = {"always_shift_percent": d["shift_percent"], "always_half_interval": d["half_interval"], "live_shift_percent": [], "live_one_day_late": False, "live_missing_level": False}
        broken = {part: thresholds.broken(f, level.loc[f.index], always) for part, f in (("window", new_window), ("after", new_after), ("test", test_window))}
        for key in broken["window"]:
            m = measures(broken["window"][key], old_window, issued, broken["test"][key], y, q)
            add(MODEL, key[1], broken["after"][key], m, bad_forecast(broken["after"][key]))
        # The new copy learned wrong numbers. The gates see them too; after the decision the file is put right.
        # With a cadence shorter than the window the old copy learned some of them as well, and that copy is the one that is kept.
        for factor, (wrong, stopped) in bad.items():
            old_, issued_ = (old, predicted(old, wrong, window, q)) if cadence >= len(window) else old_as_issued(spec, wrong, T, window, cadence, q)
            learned = fitted(spec, wrong, T)
            m = measures(predicted(learned, wrong, window, q), predicted(old_, wrong, window, q), issued_, predicted(test, wrong, window, q), wrong["y"], q)
            add(DATA, f"x{factor:g}", predicted(learned, frame, after, q), m, bad_forecast(predicted(learned, wrong, after[:1], q)), predicted(old_, frame, after, q), stopped)
        # Broken only from the first forecast that is served, so the gates see the right copy.
        live = {"always_shift_percent": [], "always_half_interval": False, "live_shift_percent": [], "live_one_day_late": r["live_defects"]["one_day_late"], "live_missing_level": r["live_defects"]["missing_level"]}
        shown = pd.concat([new_window.iloc[[-1]], new_after])
        for (_, defect), f in thresholds.broken(shown, level.loc[shown.index], live).items():
            add(LIVE, defect, f.iloc[1:], right, bad_forecast(new_after))
    return pd.DataFrame(rows)


def origin_file(out: Path, i: Inputs, study_: dict, year: int, T: pd.Timestamp, cadence: int, damaged: bool) -> pd.DataFrame:
    what = {"study": study_, "year": year, "origin": str(T.date()), "cadence_days": cadence, "damaged": damaged}
    return kept(out / "origins" / f"{T.date()}.csv", what, "origin", lambda: origin_trials(i, year, T, cadence, damaged))


def gated_calendar(spec: dict, frame: pd.DataFrame, warm: pd.DataFrame, period: dict, cadence: int, gate: str, tolerance: dict, window_days: int, q: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The forecasts of a year whose scheduled refits pass the gate, and what was decided at each. A copy that was stopped never
    comes back; the last accepted one serves until the next refit of the calendar. The first model of the year is no refit."""
    issued, start, decided = warm[q], pd.Timestamp(period["start"]), []
    active = fitted(spec, frame, start)
    for T in pd.date_range(start, period["end"], freq=pd.Timedelta(days=cadence)):
        days = pd.date_range(T, min(T + pd.Timedelta(days=cadence - 1), pd.Timestamp(period["end"])))
        if T > start:
            window = pd.date_range(T - pd.Timedelta(days=window_days), T - ONE_DAY)
            new, test = fitted(spec, frame, T), fitted(spec, frame, window[0]) if gate in (G1, G3) else None
            m = measures(predicted(new, frame, window, q), predicted(active, frame, window, q), issued.loc[window], None if test is None else predicted(test, frame, window, q), frame["y"], q)
            if not policies.valid(predicted(new, frame, days[:1], q)):
                raise SystemExit(f"The refit of {T.date()} gives no valid forecast: the study stops here and this is its result (protocol 2019, change 40)")
            stopped = blocks(gate, False, m, tolerance)
            active = active if stopped else new
            decided.append({"date": T.date(), **m, "blocked": stopped})
        issued = pd.concat([issued, predicted(active, frame, days, q)])
    return issued.assign(y_true=frame["y"].reindex(issued.index)).loc[start:], pd.DataFrame(decided, columns=["date", G2, G1, "test_pinball", "issued_pinball", "blocked"])


# --- replays --------------------------------------------------------------------------------------------------------
def settings(review: dict, level: int | None, **changed) -> policy.Settings:
    return policy.Settings(alert_level=level, **{**review["policy"], **changed})


def replays_of(w: Work, year: int, pool: dict[str, pd.DataFrame], starting: str) -> thresholds.Replays:
    return thresholds.Replays(w.book.of(year), pool, starting, {"period": year_rules(w.inputs.review, year)["period"]}, w.inputs.q)


def pool_of(w: Work, year: int, cadence: int, gate: dict | None = None, end: dict | None = None, starting: str | None = None) -> dict[str, pd.DataFrame]:
    """Warm-up and year of the models on the calendar of `cadence`. `gate`: the choice of part II, for its test year. A model
    that cannot run in the warm-up is not there for that year, and nothing takes its place; only `starting` has to be."""
    i = w.inputs
    warm = forecasts(w, [(year, m, cadence, "warm_up") for m in i.specs], may_lack=True)
    models = [m for m in i.specs if (year, m, cadence, "warm_up") in warm]
    if starting and starting not in models:
        raise SystemExit(f"The starting model {starting} has no warm-up for {year}, so the study stops here: {w.absent[year, starting, cadence]}")
    if gate and gate["chosen"] != G0 and year == i.review["part_II"]["test_year"]:
        jobs = [(w.out, i, w.study, m, year, cadence, gate["chosen"], gate["tolerance"], warm[year, m, cadence, "warm_up"]) for m in models]
        made = dict(zip(models, w.run(gated_file, jobs)))
        for m, (f, decided) in made.items():
            w.book.replayed(f"{m} · {gate['chosen']} · {year}", "gated forecasts", {"model": m, "cadence_days": cadence, "gate": gate["chosen"], "year": year, **{f"tolerance_{k}": v for k, v in gate["tolerance"].items()}},
                            {**study.score(f, i.q), "refits_blocked": int(decided["blocked"].sum())}, {"forecasts.csv": f.to_csv(index_label="date"), "decisions.csv": decided.to_csv(index=False)})
        year_ = {m: f for m, (f, _) in made.items()}
    else:
        year_ = {k[1]: f for k, f in forecasts(w, [(year, m, cadence, "period") for m in models], end).items()}
    return {m: pd.concat([warm[year, m, cadence, "warm_up"], year_[m]]) for m in models}


def gated_file(out: Path, i: Inputs, study_: dict, model: str, year: int, cadence: int, gate: str, tolerance: dict, warm: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    name, made = out / "forecasts" / f"{year}-{model}-every{cadence}-{gate}", {}
    what_for = {"study": study_, "year": year, "model": model, "cadence_days": cadence, "gate": gate, "tolerance": tolerance}

    def make(what):
        if not made:
            f, made["decisions"] = gated_calendar(i.specs[model], i.frame, warm, year_rules(i.review, year)["period"], cadence, gate, tolerance, i.review["part_II"]["window_days"], i.q)
            made["period"] = f.rename_axis("date").reset_index()
        return made[what]

    f, decided = (kept(name.with_name(f"{name.name}-{what}.csv"), what_for, what, lambda what=what: make(what)) for what in ("period", "decisions"))
    f = f.assign(date=pd.to_datetime(f["date"])).set_index("date")
    f.columns = [float(c) if c != "y_true" else c for c in f.columns]
    return f, decided


# --- part I ---------------------------------------------------------------------------------------------------------
def stands(current, by_year: dict[int, dict], boot: dict, judge_on: int, must_not_lose_on: int, allowed=None) -> tuple[pd.DataFrame, dict]:
    """The rule of part I. `by_year`: year -> option -> daily loss, options in the recorded order. `allowed`: the options
    that may replace the current one (all by default): of the alert levels, those that opened a comparison. A current level that
    is not one of them is kept when nothing qualifies, but that says nothing for it (protocol of the review, change 3)."""
    options, both = list(by_year[judge_on]), {}
    for o in options:
        both[o] = pooled({y: s[o] for y, s in by_year.items()})
    rows, better_first, qualified = [], [], []
    for o in options:
        row = {"option": o, "current": o == current, "pinball_pooled": both[o].mean(), **{f"pinball_{y}": s[o].mean() for y, s in by_year.items()}}
        if o != current:
            first, whole = compared(by_year[judge_on][current], by_year[judge_on][o], boot), compared(both[current], both[o], boot)
            other = compared(by_year[must_not_lose_on][current], by_year[must_not_lose_on][o], boot)
            a, b = by_year[must_not_lose_on][o].mean(), by_year[must_not_lose_on][current].mean()
            row |= {f"{judge_on}_{k}": v for k, v in first.items()} | {f"pooled_{k}": v for k, v in whole.items()} | {f"{must_not_lose_on}_{k}": v for k, v in other.items()}
            row |= {"not_higher_on_the_other_year": not policy.beyond_rounding(a - b, a, b), "may_replace": allowed is None or o in allowed}
            if first["conclusion"] == BENEFIT:
                better_first.append(o)
                if whole["conclusion"] == BENEFIT and row["not_higher_on_the_other_year"] and row["may_replace"]:
                    qualified.append(o)
        rows.append(row)
    if qualified:
        chosen, label = policy.lowest({o: both[o].mean() for o in qualified})[0], REPLACED
    else:
        chosen, label = current, NOT_ENOUGH if allowed is not None and current not in allowed else UNSTABLE if better_first else STANDS
    return pd.DataFrame(rows), {"chosen": chosen, "current": current, "verdict": label, "clearly_better_on_the_judged_year": better_first, "qualified": qualified,
                                "deciding_comparisons": 2 * (len(options) - 1)}


def rank_statement(table: pd.DataFrame, current) -> str:
    """Where every model stands in each year, by pinball."""
    years = [c.removeprefix("rank_") for c in table.columns if c.startswith("rank_")]
    ranks = "; ".join(f"{t['option']} {' và '.join(str(t[f'rank_{y}']) for y in years)}" + (" (đang dùng)" if t["option"] == current else "") for t in table.to_dict("records"))
    stable = all(table[f"rank_{y}"].equals(table[f"rank_{years[0]}"].rename(f"rank_{y}")) for y in years)
    return f"Thứ hạng của {len(table)} mô hình trên {' và '.join(years)}: {ranks}. " + ("Thứ hạng giống nhau ở các năm." if stable else "Thứ hạng không ổn định giữa hai năm.")


def silent_levels(never: list, better: list, kept=None) -> list[str]:
    """What has to be said about each alert level that opened no comparison in any year. `better`: clearly on the judged year.
    `kept`: the level that stays in use."""
    return [f"Mức {k} đang dùng chưa từng mở lần so nào, tức là giống như không có cảnh báo. Mức này vẫn được giữ vì không mức nào đủ điều kiện thay, và kết luận là {NOT_ENOUGH}." if k == kept else
            f"Mức {k} chưa từng mở lần so nào, tức là giống như không có cảnh báo, nên không được chọn" + (", dù tốt hơn rõ mức đang dùng trên 2017." if k in better else ".") for k in never]


def part_i(w: Work, home: Path, before: dict) -> dict:
    i, review = w.inputs, w.inputs.review
    r, now, years, boot = review["part_I"], review["current"], list(review["years"]), review["bootstrap"]
    rule = {"boot": boot, "judge_on": review["judge_on"], "must_not_lose_on": review["must_not_lose_on"]}

    made = forecasts(w, [(y, m, r["model_cadence_days"], "period") for y in years for m in i.specs])
    loss = {y: {m: study.daily_loss(made[y, m, r["model_cadence_days"], "period"], i.q) for m in i.specs} for y in years}
    table, model = stands(now["starting_model"], loss, **rule)
    for y in years:
        table[f"rank_{y}"] = table[f"pinball_{y}"].rank(method="min").astype(int)
    model["statement"] = rank_statement(table, now["starting_model"])
    decide(w, home, "1_starting_model", table, model)

    start, options = model["chosen"], [*r["cadences"], r["no_refit"]]
    made = forecasts(w, [(y, start, n, "period") for y in years for n in options])
    loss = {y: {n: study.daily_loss(made[y, start, n, "period"], i.q) for n in options} for y in years}
    table, cadence = stands(now["cadence_days"], {y: {n: x for n, x in s.items() if n != r["no_refit"]} for y, s in loss.items()}, **rule)
    decide(w, home, "2_cadence", with_reference(table, cadence["chosen"], r["no_refit"], loss, boot), cadence)

    n, losses, opened, tables = cadence["chosen"], {}, {}, []
    for y in years:
        each = {k: settings(review, k) for k in (None, *r["alert_levels"])}
        seen, losses[y], runs = replays_of(w, y, pool_of(w, y, n, starting=start), start).options(f"I alert {y}", each, boot)
        opened[y] = {k: runs[k][start]["comparisons"] for k in r["alert_levels"]}
        tables.append(seen.drop(columns="run_id").assign(year=y))
    write(home / "3_alert_replays.csv", pd.concat(tables).to_csv(index=False))
    allowed = [k for k in r["alert_levels"] if any(opened[y][k] for y in years)]
    table, alert = stands(now["alert_level"], {y: {k: x for k, x in s.items() if k is not None} for y, s in losses.items()}, **rule, allowed=allowed)
    alert["notes"] = silent_levels([k for k in r["alert_levels"] if k not in allowed], alert["clearly_better_on_the_judged_year"], alert["chosen"])
    for y in years:
        table[f"comparisons_opened_{y}"] = table["option"].map(opened[y])
    decide(w, home, "3_alert_level", with_reference(table, alert["chosen"], None, losses, boot), alert)
    return {"starting_model": start, "cadence_days": n, "alert_level": alert["chosen"], "choices": {"starting_model": model, "cadence_days": cadence, "alert_level": alert},
            "deciding_comparisons": sum(x["deciding_comparisons"] for x in (model, cadence, alert))}


def with_reference(table: pd.DataFrame, chosen, none, by_year: dict, boot: dict) -> pd.DataFrame:
    """The table with the row of doing without, against which the chosen option is held. It decides nothing here."""
    whole = compared(pooled({y: s[none] for y, s in by_year.items()}), pooled({y: s[chosen] for y, s in by_year.items()}), boot)
    row = {"option": "none", "current": False, "may_replace": False, "pinball_pooled": pooled({y: s[none] for y, s in by_year.items()}).mean(), **{f"pinball_{y}": s[none].mean() for y, s in by_year.items()},
           **{f"chosen_saves_{k}": v for k, v in whole.items()}}
    return pd.concat([table, pd.DataFrame([row])], ignore_index=True)


# --- part II --------------------------------------------------------------------------------------------------------
def gate_tolerance(trials: pd.DataFrame, percentile: float) -> dict[str, float]:
    """The percentile (linear interpolation) of each measure over the ordinary refits of every model and origin."""
    t = trials[trials["group"] == NORMAL]
    if t["invalid"].any():
        raise SystemExit("An ordinary refit gives no valid forecast: the study stops here (protocol 2019, change 40)")
    return {k: float(np.percentile(t[k], percentile, method="linear")) for k in (G1, G2)}


def refuse_half_pairs(trials: pd.DataFrame) -> None:
    """Both copies need their loss, or the gates are not held against each other on the same trials. The 90 days may be over
    for both."""
    new, old, *long = (np.isfinite(trials[c].to_numpy(dtype=float)) for c in ("new_loss", "old_loss", "new_long_loss", "old_long_loss"))
    if (bad := ~(new & old) | (long[0] != long[1])).any():
        first = trials.loc[bad, ["origin", "model", "group", "defect"]].iloc[0].astype(str)
        raise SystemExit(f"{bad.sum()} trials have no complete pair of losses, e.g. {', '.join(first)}. Nothing was concluded")


def whole_trials(trials: pd.DataFrame, i: Inputs, origins: pd.DatetimeIndex, year: int, damaged: bool) -> None:
    """Every origin, model and defect of the protocol once, with both losses, and with the 90 days wherever the year has them."""
    r, keys = i.review["part_II"], ["origin", "model", "group", "defect"]
    wanted = {NORMAL: 1}
    if damaged:
        wanted |= {MODEL: len(r["model_defects"]["shift_percent"]) + r["model_defects"]["half_interval"], DATA: len(r["data_defects"]["factors"]), LIVE: r["live_defects"]["one_day_late"] + r["live_defects"]["missing_level"]}
    t = trials.assign(origin=trials["origin"].astype(str))
    days = {str(T.date()): T for T in origins}
    if (t.groupby("group")["defect"].nunique().to_dict() != wanted or t.duplicated(keys).any() or len(t) != len(days) * len(i.specs) * sum(wanted.values())
            or set(t["origin"]) != set(days) or set(t["model"]) != set(i.specs)):
        raise SystemExit(f"{year}: not every trial of part II is there once. Nothing was concluded")
    refuse_half_pairs(t)
    last = pd.Timestamp(year_rules(i.review, year)["period"]["end"])
    long = t["origin"].map({k: T + pd.Timedelta(days=r["long_score_days"] - 1) <= last for k, T in days.items()})
    if (np.isfinite(t["new_long_loss"].to_numpy(dtype=float)) != long.to_numpy(dtype=bool)).any():
        raise SystemExit(f"{year}: not every trial with {r['long_score_days']} days left has its loss. Nothing was concluded")


def decided(trials: pd.DataFrame, tolerance: dict) -> pd.DataFrame:
    """Every trial under every gate: was the new copy stopped, and what the copy in use loses."""
    refuse_half_pairs(trials)
    parts = []
    for gate in GATES:
        stopped = np.array([blocks(gate, row["invalid"], row, tolerance) for row in trials.to_dict("records")], dtype=bool)
        parts.append(trials.assign(gate=gate, blocked=stopped, **{k: np.where(stopped, trials[f"old_{k}"], trials[f"new_{k}"]) for k in ("loss", "long_loss")}))
    return pd.concat(parts, ignore_index=True)


def per_origin(t: pd.DataFrame, column: str) -> tuple[pd.Series, pd.Series]:
    """Sum and count by origin, over all its models and defects."""
    g = t.groupby("origin", sort=True)[column]
    return g.sum().astype(float), g.count().astype(float)


def stopped_by_the_check(trials: pd.DataFrame) -> pd.DataFrame:
    """The days where the nightly check stopped a wrong number: once for each origin and factor, whatever the number of models."""
    t = trials[trials["group"] == DATA][["origin", "defect", "stopped_on"]].drop_duplicates()
    rows = [(origin, defect, day) for origin, defect, days in t.fillna("").itertuples(index=False) for day in days.split("; ") if day]
    return pd.DataFrame(rows, columns=["origin", "defect", "day"])


def gate_notes(gate: dict) -> list[str]:
    """What every result that uses a chosen gate has to say."""
    if gate["chosen"] == G0:
        return []
    return [f"Số gộp hai năm gồm hai cấu hình hơi khác nhau: 2017 dùng G0, 2018 dùng {gate['chosen']}, vì mức cho phép đã lấy từ 2017.",
            f"Kết quả là tạm: {gate['chosen']} mới có trong bản phát lại, chưa có trong vòng lặp hằng đêm. Phải đưa vào vòng lặp và chạy thử 2018 cho thấy vòng lặp trùng bản phát lại."]


def gate_evidence(d: pd.DataFrame, r: dict, boot: dict) -> pd.DataFrame:
    """Each gate against G0 and against its own false blocks, by group. Pinball: a gain is what the gate saves."""
    rows, normal = [], d[d["group"] == NORMAL]
    for gate in GATES[1:]:
        for group in (MODEL, DATA, LIVE, NORMAL):
            mine, none = (d[(d["group"] == group) & (d["gate"] == g)] for g in (gate, G0))
            if mine.empty:
                continue
            base = {"gate": gate, "group": group, "trials": len(mine), "blocked": int(mine["blocked"].sum())}

            def compare(what, a, b, words=(BENEFIT, HARM), base=base):
                rows.append({**base, "what": what, **ratio_compare(a, b, r["origin_block"], boot, words)})

            for what, column in (("pinball", "loss"), ("long pinball", "long_loss")):
                x, y = (t[t[column].notna()] for t in (none, mine))
                if len(x):
                    compare(what, per_origin(x, column), per_origin(y, column))
            false = normal[normal["gate"] == gate]
            if group == NORMAL:
                compare("false blocks against the accepted share", per_origin(false, "blocked"), r["accepted_false_block_percent"] / 100, (MORE_OFTEN, LESS_OFTEN))
            else:
                compare("share blocked against ordinary refits", per_origin(mine, "blocked"), per_origin(false, "blocked"), (MORE_OFTEN, LESS_OFTEN))
    return pd.DataFrame(rows)


def choose_gate(found: dict[tuple[str, str, str], str], order: list[str]) -> dict:
    """The rule of part II on conclusions. found: (gate, group, what) -> conclusion. The defects that exist only while serving
    and the 90-day pinball are not asked."""
    reasons, passed = {}, {}
    for gate in order:
        good = [g for g in (MODEL, DATA) if found[gate, g, "pinball"] == BENEFIT and found[gate, g, "share blocked against ordinary refits"] == MORE_OFTEN]
        no = [] if good else ["passes in no group"]
        no += [f"clearly worse than G0 on {g}" for g in (MODEL, DATA) if found[gate, g, "pinball"] == HARM]
        no += ["clearly worse than G0 on ordinary refits"] if found[gate, NORMAL, "pinball"] == HARM else []
        no += ["stops clearly more ordinary refits than accepted"] if found[gate, NORMAL, "false blocks against the accepted share"] == MORE_OFTEN else []
        reasons[gate] = {"passes_in": good, "may_be_used": not no, "why_not": no}
        if not no:
            passed[gate] = len(good)
    chosen = max(passed, key=passed.get) if passed else G0  # max takes the first of equals, and `order` begins with the least work
    return {"chosen": chosen, "gates": reasons}


def periods(origins: pd.DatetimeIndex, r: dict, cadence: int, last: str) -> dict[str, int]:
    """How many origins share no day: the window before each, and after it the days that are really scored, which end at the
    next refit. The 90 days are scored in full, at the origins that have them."""
    back, long = max(r["window_days"], r["data_defects"]["days"]), r["long_score_days"]
    return {"distinct_periods": distinct(origins, back, min(r["score_days"], cadence)),
            f"distinct_periods_of_{long}_days": distinct(origins[origins + pd.Timedelta(days=long - 1) <= pd.Timestamp(last)], back, long)}


def part_ii(w: Work, home: Path, before: dict) -> dict:
    i, review, cadence = w.inputs, w.inputs.review, before["I"]["cadence_days"]
    r, boot, trials = review["part_II"], review["bootstrap"], {}
    for year in (r["tolerance_year"], r["test_year"]):
        damaged = year == r["test_year"]
        made = w.run(origin_file, [(home, i, w.study, year, T, cadence, damaged) for T in origin_days(review, year)])
        trials[year] = pd.concat(made, ignore_index=True)
        whole_trials(trials[year], i, origin_days(review, year), year, damaged)
        w.book.replayed(f"refits of {year}", "II gate", {"year": year, "cadence_days": cadence, "damaged": damaged, **{k: json.dumps(v) for k, v in r.items()}}, {"trials": len(trials[year])}, {"trials.csv": trials[year].to_csv(index=False)})
        print(f"part II: the refits of {year} are done", flush=True)
    tolerance = gate_tolerance(trials[r["tolerance_year"]], r["tolerance_percentile"])
    if (now := trials[r["test_year"]]).loc[lambda t: t["group"] == NORMAL, "invalid"].any():
        raise SystemExit("An ordinary refit gives no valid forecast: the study stops here (protocol 2019, change 40)")
    if (n := now.loc[now["new_long_loss"].notna(), "origin"].nunique()) != r["long_origins"]:
        raise SystemExit(f"{n} origins have {r['long_score_days']} days left, expected {r['long_origins']}")
    d = decided(now, tolerance)
    write(home / "decisions.csv", d.to_csv(index=False))
    by_defect = d.groupby(["gate", "group", "defect"], sort=False).agg(trials=("blocked", "size"), blocked=("blocked", "sum"), pinball=("loss", "mean"), long_pinball=("long_loss", "mean")).reset_index()
    write(home / "by_defect.csv", by_defect.to_csv(index=False))
    stops = stopped_by_the_check(now)
    write(home / "stopped_by_the_check.csv", stops.to_csv(index=False))
    table = gate_evidence(d, r, boot)
    result = choose_gate(table.set_index(["gate", "group", "what"])["conclusion"].to_dict(), r["least_work_first"])
    origins = origin_days(review, r["test_year"])
    result |= {"tolerance": tolerance, "deciding_comparisons": len(r["least_work_first"]) * 6, "origins": len(origins), **periods(origins, r, cadence, year_rules(review, r["test_year"])["period"]["end"]), "applies_to": f"scheduled refits of {r['test_year']} (and 2019); runs of {r['tolerance_year']} use G0"}
    result |= {"days_stopped_by_the_check": {f"x{f:g}": int((stops["defect"] == f"x{f:g}").sum()) for f in r["data_defects"]["factors"]}, "notes": gate_notes(result)}
    decide(w, home, "gate_evidence", table, result)
    return {"gate": result, "deciding_comparisons": result["deciding_comparisons"]}


# --- part IIIa ------------------------------------------------------------------------------------------------------
def sums(demand: pd.Series, window: int) -> pd.DataFrame:
    """Boundary -> total demand of the `window` days before it and of those from it on. Each is added up by itself, so whole
    numbers give exact totals; a day without a number leaves none."""
    total = np.lib.stride_tricks.sliding_window_view(demand.to_numpy(dtype=float), window).sum(axis=1)
    t = pd.DataFrame({"before": total[:-window], "after": total[window:]}, demand.index[window : len(demand) - window + 1])
    return t[(t["before"] > 0) & t["after"].notna()]


def changes(demand: pd.Series, window: int) -> pd.Series:
    """Boundary -> mean demand of the `window` days from it on, over that of the `window` days before it."""
    t = sums(demand, window)
    return t["after"] / t["before"]


def rises(demand: pd.Series, window: int, apart: int, least_percent: float) -> pd.Series:
    """The largest rise, then the largest at least `apart` days from those taken, down to `least_percent`, which counts."""
    t, taken = sums(demand, window), {}
    left = (t["after"] / t["before"])[100 * t["after"] >= (100 + least_percent) * t["before"]]
    while len(left):
        day = left.idxmax()
        taken[day] = left[day]
        left = left[abs((left.index - day).days) >= apart]
    return pd.Series(taken, dtype=float, index=None if taken else pd.DatetimeIndex([])).sort_index()


def shuffled_rises(demand: pd.Series, window: int, week: int, times: int, seed: int) -> np.ndarray:
    """The largest rise after each random order of the whole weeks. Days left over at the end stay there."""
    rng, y, n = np.random.default_rng(seed), demand.to_numpy(dtype=float), len(demand) // week * week
    weeks, out = y[:n].reshape(-1, week), []
    for _ in range(times):
        x = np.concatenate([weeks[rng.permutation(len(weeks))].ravel(), y[n:]])
        out.append(changes(pd.Series(x), window).max())
    return np.array(out)


def around(day: pd.Timestamp, days: int, b: pd.DataFrame, c: pd.DataFrame, events: list[dict], q: list) -> dict:
    """What C and B did in the `days` days from a boundary on. Tables of one replay each; c has the alert."""
    watched = c.index[(c.index >= day) & (c.index < day + pd.Timedelta(days=days))]
    opened = c["alert_open"] & ~c["alert_open"].shift(fill_value=False).astype(bool)
    first = next((d for d in watched if opened[d]), None)
    loss = {k: study.daily_loss(t[[*policy.SERVED, "y_true"]].set_axis([*q, "y_true"], axis=1), q).loc[watched] for k, t in (("b", b), ("c", c))}
    switches = [e for e in events if e["event"] == "switch" and e["date"] in watched]
    return {"days": len(watched), "alert_open_the_night_before": bool(c["alert_open"].get(day - ONE_DAY, False)), "alert_opened": first is not None, "days_until_alert": None if first is None else (first - day).days,
            "switches": len(switches), "switched_to": "; ".join(f"{e['date'].date()} {e['candidate']}" for e in switches), "pinball_b": loss["b"].mean(), "pinball_c": loss["c"].mean(), "same_forecasts": same(*(t.loc[watched, list(policy.SERVED)].to_numpy() for t in (b, c)))}


def rise_conclusion(same_forecasts: bool) -> str:
    """Seven rises never support a clear conclusion alone (part III.a): only whether anything differed can be said."""
    return NO_DIFFERENCE if same_forecasts else NOT_ENOUGH


RISE = ["rise", "percent", "start", "in_use", "whole_period", "days", "alert_open_the_night_before", "alert_opened", "days_until_alert", "switches", "switched_to", "pinball_b", "pinball_c", "same_forecasts"]


def part_iiia(w: Work, home: Path, before: dict) -> dict:
    i, review, chosen, gate = w.inputs, w.inputs.review, before["I"], before["II"]["gate"]
    r, years, last = review["part_IIIa"], list(review["years"]), pd.Timestamp(review["part_IIIa"]["last_day"])
    demand = i.demand.loc[r["first_day"] : r["last_day"]]
    found = rises(demand, r["window_days"], r["apart_days"], r["least_rise_percent"])
    # A run goes on past its year where a rise late in it needs that, so that every rise but one near the last day has all its days.
    ends = {y: str(min(last, max([pd.Timestamp(year_rules(review, y)["period"]["end"]), *(d + pd.Timedelta(days=r["watch_days"] - 1) for d in found.index if d.year == y)])).date()) for y in years}
    rows = []
    for y in years:
        pool, start_day = pool_of(w, y, chosen["cadence_days"], gate, ends, chosen["starting_model"]), year_rules(review, y)["period"]["start"]
        raw, seen = {m: f[i.q] for m, f in pool.items()}, next(iter(pool.values()))["y_true"]
        for m in pool:
            c, events = policy.replay(raw, seen, m, settings(review, chosen["alert_level"]), start_day)
            b, _ = policy.replay({m: raw[m]}, seen, m, settings(review, None), start_day)
            for d in (d for d in found.index if d.year == y):
                rows.append({"rise": d.date(), "percent": 100 * (found[d] - 1), "start": m, "in_use": m == chosen["starting_model"], "whole_period": d + pd.Timedelta(days=r["watch_days"] - 1) <= last, **around(d, r["watch_days"], b, c, events, i.q)})
    single = pd.DataFrame(rows, columns=RISE).sort_values(["rise", "in_use"], ascending=[True, False], kind="stable")
    single["conclusion"] = [rise_conclusion(x) if whole else "chưa đủ ngày" for x, whole in zip(single["same_forecasts"], single["whole_period"])]
    whole = single[single["whole_period"].astype(bool)]
    luck = 100 * (shuffled_rises(demand, r["window_days"], r["week_days"], r["shuffles"], review["bootstrap"]["seed"]) - 1)
    means = {name: {k: float(t[k].mean()) if len(t) else None for k in ("pinball_b", "pinball_c")} for name, t in (("mean_of_all_starting_models", whole), ("starting_model_in_use", whole[whole["in_use"].astype(bool)]))}
    result = {"rises": len(found), "rises_with_every_day": int(whole["rise"].nunique()), "pinball_over_rises_with_every_day": means, "largest_rise_by_chance_percent": {"median": float(np.median(luck)), "95th percentile": float(np.percentile(luck, 95))},
              "chosen": NOT_ENOUGH, "note": "Reported only: seven real rises never support a clear conclusion alone.", "deciding_comparisons": 0, "runs_end": ends, "notes": gate_notes(gate)}
    decide(w, home, "rises", single, result)
    return result


# --- part IV --------------------------------------------------------------------------------------------------------
def same_way(by_year: dict) -> bool:
    """Is the gain above 0 in each year on its own?"""
    return all(c["gain"] > 0 for c in by_year.values())


def judge_checks(said: dict[str, str]) -> dict:
    """S1 (change 33): fault -> verdict against S0. Without one of the four known verdicts for every fault it does not pass."""
    known = (faults.LESS, faults.MORE, faults.SAME, faults.MIXED)
    less, more = ([f for f, v in said.items() if v == x] for x in (faults.LESS, faults.MORE))
    lacking = [f for f in faults.FAULTS if said.get(f) not in known]
    return {"passes": bool(less) and not more and not lacking, "less_harm": less, "more_harm": more, "without_a_verdict": lacking}


def judge_adjustment(coverage: dict, coverage_by_year: dict, pinball: str) -> dict:
    """S2: coverage clearly nearer its level, the same way in both years, and pinball not clearly worse."""
    return {"passes": coverage["conclusion"] == BENEFIT and same_way(coverage_by_year) and pinball != HARM, "coverage": coverage["conclusion"], "same_direction": same_way(coverage_by_year), "pinball": pinball}


def judge_refits(whole: dict, by_year: dict) -> dict:
    """S3 without III.b: pinball clearly lower over both years, and lower in each."""
    return {"passes": whole["conclusion"] == BENEFIT and same_way(by_year), "pinball": whole["conclusion"], "same_direction": same_way(by_year)}


def judge_switching() -> dict:
    """S4 without III.b (the last rule of part III): there is no evidence that could make it pass."""
    return {"passes": False, "conclusion": NOT_ENOUGH, "why": "Không được khuyên dùng vì thiếu dữ liệu để thử (III.b không chạy, và các đợt tăng thật của III.a không đủ để kết luận), không phải vì đã chứng minh là không có ích."}


def recommend(judged: dict[str, dict]) -> dict:
    """The highest rung whose own part passes. The parts below stay, seen to help or not."""
    best = max((rung for rung in judged if judged[rung]["passes"]), default="S0")
    below = [rung for rung in ADDS if rung <= best]
    return {"chosen": best, "kept_without_seen_benefit": [f"{rung}: {ADDS[rung]}" for rung in below if not judged[rung]["passes"]], "parts_that_pass": [f"{rung}: {ADDS[rung]}" for rung in below if judged[rung]["passes"]]}


def ladder(w: Work, chosen: dict, gate: dict) -> dict[int, dict[str, pd.DataFrame]]:
    """Year -> rung -> what it showed each day, from the starting model in use."""
    i, review, start, out = w.inputs, w.inputs.review, chosen["starting_model"], {}
    never = review["part_I"]["no_refit"]
    for y in review["years"]:
        begins = year_rules(review, y)["period"]["start"]
        fixed = pd.concat([forecasts(w, [(y, start, never, part)])[y, start, never, part] for part in ("warm_up", "period")])
        pool = pool_of(w, y, chosen["cadence_days"], gate, starting=start)
        raw = {m: f[i.q] for m, f in pool.items()}
        plain, adjusted, watching = settings(review, None, calibration_days=None), settings(review, None), settings(review, chosen["alert_level"])
        runs = {"S0": (fixed, None, plain), "S1": (fixed, None, plain), "S2": (fixed, None, adjusted), "S3": (pool[start], None, adjusted), "S4": (pool[start], raw, watching)}
        out[y] = {rung: policy.replay(models or {start: f[i.q]}, f["y_true"], start, s, begins)[0] for rung, (f, models, s) in runs.items()}
    return out


def rung_evidence(shown: dict, review: dict, q: list) -> tuple[pd.DataFrame, dict]:
    """Each rung against the one below, per year and over both: pinball, and how near coverage is to its level."""
    boot, aim, rows, found, names = review["bootstrap"], review["part_IV"]["coverage"], [], {}, list(RUNGS)
    view = {y: {k: t[[*policy.SERVED, "y_true"]].set_axis([*q, "y_true"], axis=1) for k, t in rungs.items()} for y, rungs in shown.items()}
    series = {"pinball": lambda f: study.daily_loss(f, q), "coverage": lambda f: f["y_true"].between(f[q[0]], f[q[-1]]).astype(float)}
    for below, rung in zip(names, names[1:]):
        for what, daily in series.items():
            years = {y: (daily(rungs[below]), daily(rungs[rung])) for y, rungs in view.items()}
            both = tuple(pooled({y: pair[k] for y, pair in years.items()}) for k in (0, 1))
            equal = {y: same(rungs[below][q].to_numpy(), rungs[rung][q].to_numpy()) for y, rungs in view.items()}  # what was served, as in III.a
            equal["both"] = all(equal.values())
            for when, (a, b) in {**years, "both": both}.items():
                c = thresholds.compare(a, b, boot) if what == "pinball" else basis.nearer(a, b, (aim, aim), boot)
                c = {**c, "conclusion": conclusion(c, equal[when])}
                found[rung, what, when] = c
                rows.append({"rung": rung, "against": below, "what": what, "years": when, "value": b.mean(), "value_below": a.mean(), **c})
    return pd.DataFrame(rows), found


def fault_values(s: dict, chosen: dict, names) -> dict:
    """The settings of the nightly loop for the rungs without refits, with what part I chose."""
    return {**s, **{k: chosen[k] for k in ("starting_model", "cadence_days", "alert_level")}, "policies": {k: RUNGS[k] for k in names}, "comparisons": []}


def fault_part(home: Path, *args, **options) -> None:
    """In a process of its own, which can live on for a while when its session is stopped: so it holds the folder itself."""
    with only_session(home):
        run_faults(home, *args, **options)


def case_worker(parent: int, out: str, *job) -> None:
    """faults.cases_of in a process that can outlive its session, so it holds the folder of the cases itself. `parent`: the
    process that started it. If that is gone, a new session may be at work already, and this one leaves."""
    with only_session(Path(out)):
        if os.getppid() != parent:
            raise SystemExit("The session that started this worker has stopped. Nothing was run")
        faults.cases_of(out, *job)


def run_faults(home: Path, s: dict, identity: dict, day_of_month: int, own_process: bool = True) -> None:
    """S0, S1 and S2 through the real nightly loop, held against the replay; then the five data faults and the outage for S0
    and S1, with the machinery and the tables of tools/run_fault_study.py. Runs in a process of its own: MLflow goes by the
    address that was set last."""
    clean, out = home / "clean", home / "faults"
    with only_session(out):  # refused while a worker of an earlier session is still at work there
        pass
    nightly.check_source(s)
    for name in s["policies"]:
        nightly.run_policy(nightly.write_config(clean / "runs" / name, name, s), s)
    loops = {name: nightly.loop_results(clean / "runs" / name / "ops.yaml") for name in s["policies"]}
    frame, missing = nightly.make_frame(s)
    start, first, last = s["starting_model"], nightly.warm_up_start(s), pd.Timestamp(s["end"])
    never = study.effective_refit_days(0, s["start"], s["end"])
    fixed = rolled(home, f"{start}-once", {"study": identity, "values": s, "model": start}, start, s["specs"][start], [(first, pd.Timestamp(s["start"]) - ONE_DAY, never), (s["start"], last, never)], frame, missing)
    apart = []
    for name, kind in s["policies"].items():
        loop, events = loops[name]
        if last not in missing:
            loop.loc[last, "y_true"] = frame.at[last, "y"]
        table, happened = policy.replay({start: fixed[s["quantiles"]]}, frame["y"].loc[first:last], start, nightly.settings(s, kind), s["start"], unscored=missing[missing >= first])
        apart.append(nightly.differences(loop, events, table, happened, s["agreement_tolerance"], None if kind == "once" else nightly.unusual_nights(s, frame, missing)).assign(policy=name))
    write(home / "differences.csv", pd.concat(apart).to_csv(index=False))
    if len(pd.concat(apart)):
        raise SystemExit(f"The loop and the replay differ: see {home / 'differences.csv'}. Nothing was concluded")

    s = {**s, "policies": {k: v for k, v in s["policies"].items() if k in ("S0", "S1")}}
    feed, days, work = faults.Feed(s), faults.fault_days(s, day_of_month), out / "work"

    def is_open(name, day):
        return any(faults.finished(faults.case_file(out, day, name, f), faults.identity_of(identity, name, f, day), s, feed) is None for f in (*faults.FAULTS, faults.OUTAGE))

    for name, kind in s["policies"].items():
        if not any(is_open(name, day) for day in days):
            continue
        if kind == "once":
            faults.traditional_setup(work / "script", s, feed)
            faults.check_script(work / "script", s, feed, loops[name][0][nightly.SHOWN])
        else:
            faults.extra_pass(work, name, clean / "runs" / name, s, feed, {day: is_open(name, day) for day in days})
            faults.check_pass(work, name, clean / "runs" / name, s)
        for day in (d for d in days if is_open(name, d)):
            job = (str(out), str(clean), s, identity, name, str(day.date()))
            if own_process:
                with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
                    pool.submit(case_worker, os.getpid(), *job).result()
            else:
                faults.cases_of(*job)
    made = faults.tables(out, s, feed, identity, days)
    cases = pd.read_csv(io.StringIO(made["cases"].to_csv(index=False)))  # with the types that a reader of the file sees, as in the fault study
    made |= {"verdicts": faults.verdicts(cases, s, feed, day_of_month), "controls": faults.controls(cases, s, feed, day_of_month)}
    for name, text in nightly.as_text({name: table.assign(day_of_the_month=faults.role_of(day_of_month)) for name, table in made.items()}).items():
        write(out / f"{name}.csv", text)
    shutil.rmtree(work, ignore_errors=True)


FAULT_TABLES = ("cases", "wrong_days", "summary", "verdicts", "controls")


def fault_verdicts(out: Path) -> tuple[dict, dict, str]:
    """Fault -> verdict on S1; the same in each scenario of change 44; and the outage, which is reported on its own."""
    main, more = pd.read_csv(out / "verdicts.csv"), pd.read_csv(out / "controls.csv")
    if main.duplicated(["policy", "fault"]).any():
        raise SystemExit("verdicts.csv has two verdicts on one fault. Nothing was concluded")
    wanted = sorted((*situation, fault) for situation in faults.SITUATIONS for fault in (*faults.FAULTS, faults.OUTAGE))
    if sorted(more.loc[more["policy"] == "S1", ["scenario", "check", "check_of_S0", "fault"]].itertuples(index=False, name=None)) != wanted:
        raise SystemExit("controls.csv does not have every scenario and fault once. Nothing was concluded")
    said = main[main["policy"] == "S1"].set_index("fault")["verdict"].to_dict()
    late = {f"{check}, against S0 checked {check_of}": t.set_index("fault")["verdict"].loc[lambda v: v.index.isin(faults.FAULTS)].to_dict()
            for (check, check_of), t in more[more["scenario"] == faults.SECONDARY].groupby(["check", "check_of_S0"], sort=False)}
    return {f: said[f] for f in faults.FAULTS if f in said}, late, said.get(faults.OUTAGE, faults.NOT_ENOUGH)


def log_tables(w: Work, name: str, test: str, folder: Path, names, chosen: dict) -> None:
    """Tables that decide nothing by themselves, as one trial. Its key has their hash, so other tables are another run."""
    files = {f"{n}.csv": (folder / f"{n}.csv").read_text(encoding="utf-8") for n in names}
    settings_ = {**{k: chosen[k] for k in ("starting_model", "cadence_days", "alert_level")}, "tables_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()}
    w.book.replayed(name, test, settings_, {"tables": len(files)}, files)


def part_iv(w: Work, home: Path, before: dict) -> dict:
    review, chosen = w.inputs.review, before["I"]
    table, found = rung_evidence(ladder(w, chosen, before["II"]["gate"]), review, w.inputs.q)
    write(home / "rungs.csv", table.to_csv(index=False))
    log_tables(w, "S0 to S4 on 2017 and 2018", "IV rungs", home, ["rungs"], chosen)
    years = list(review["years"])
    s = fault_values(w.loop, chosen, ("S0", "S1", "S2"))
    alone(fault_part, home, s, w.identity, review["part_IV"]["fault_day_of_month"])
    log_tables(w, "loop against replay", "IV loop", home, ["differences"], chosen)
    log_tables(w, "faults on S0 and S1", "IV faults", home / "faults", FAULT_TABLES, chosen)
    said, late, outage = fault_verdicts(home / "faults")
    by_year = lambda rung, what: {y: found[rung, what, y] for y in years}  # noqa: E731
    judged = {"S1": {**judge_checks(said), "by_fault": said, "outage_reported_only": outage, "answered_late": {k: {"still_holds": judge_checks(v)["passes"], "by_fault": v} for k, v in late.items()}},
              "S2": judge_adjustment(found["S2", "coverage", "both"], by_year("S2", "coverage"), found["S2", "pinball", "both"]["conclusion"]),
              "S3": judge_refits(found["S3", "pinball", "both"], by_year("S3", "pinball")),
              "S4": {**judge_switching(), "pinball_against_S3_reported_only": found["S4", "pinball", "both"]["conclusion"], "rises_reported_only": before["IIIa"]["pinball_over_rises_with_every_day"]}}
    result = {**recommend(judged), "rungs": judged, "deciding_comparisons": 1 + 2 + len(faults.FAULTS), "notes": gate_notes(before["II"]["gate"])}
    decide(w, home, "rungs_judged", pd.DataFrame([{"rung": k, "adds": ADDS[k], "passes": v["passes"], "details": json.dumps(v, ensure_ascii=False)} for k, v in judged.items()]), result)
    return result


def forget_tracking() -> None:
    os.environ.pop("MLFLOW_TRACKING_URI", None)


def alone(function, *args):
    """In a process of its own, whose memory and MLflow address end with it."""
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"), initializer=forget_tracking) as pool:
        return pool.submit(function, *args).result()


# --- known results --------------------------------------------------------------------------------------------------
def largest_difference(mine: pd.DataFrame, theirs: pd.DataFrame) -> float:
    """Over all columns of mine, which must be there, row by row. A number on one side only is infinitely far away."""
    if lost := [c for c in mine.columns if c not in theirs.columns]:
        raise SystemExit(f"The known results do not have the columns {lost}")
    def numbers(t):
        try:
            return t[list(mine.columns)].apply(pd.to_numeric).astype(float).to_numpy()
        except (ValueError, TypeError) as problem:
            bad = [c for c in mine.columns if pd.to_numeric(t[c], errors="coerce").isna().sum() > t[c].isna().sum()]
            raise SystemExit(f"Not a number in the known results, columns {bad}: {problem}") from problem

    a, b = numbers(mine), numbers(theirs)
    if a.shape != b.shape:
        return float(np.inf)
    gap = np.where(np.isnan(a) & np.isnan(b), 0.0, np.abs(a - b))
    return float(np.inf if np.isnan(gap).any() else gap.max())


def whole_reference(cadence: pd.DataFrame, alert: pd.DataFrame, models: list, r: dict) -> None:
    """Every model at every cadence, and every starting model and their mean at every alert level, each once."""
    wanted = {"3_cadence_trials.csv": (cadence, ["model", "window"], [(m, str(n)) for m in models for n in (*r["cadences"], r["no_refit"])]),
              "4_alert.csv": (alert, ["option", "start"], [(o, m) for o in ("none", *map(str, r["alert_levels"])) for m in ("mean of all starting models", *models)])}
    for name, (table, keys, rows) in wanted.items():
        if sorted(table[keys].astype(str).itertuples(index=False, name=None)) != sorted(rows):
            raise SystemExit(f"{name} has not the {len(rows)} expected rows, each once")


def reference_of(folder: Path) -> dict:
    """Which finished policy study the known results are held against, as it was sealed."""
    if problem := nightly.broken_seal(folder):
        raise SystemExit(f"The reference {folder} is not as it was when it finished ({problem})")
    return {"folder": str(folder), "commit": read(folder / "study.yaml")["commit"], "seal_sha256": nightly.seal_digest(folder)}


def part_known(w: Work, home: Path, reference: Path) -> dict:
    """The results of 2018 that are known already, made by the functions of the review with the settings of then."""
    i, review = w.inputs, w.inputs.review
    k, now, boot, rows = review["known"], review["current"], review["bootstrap"], []
    year, start, rounded = k["year"], now["starting_model"], 10.0 ** -k["stored_decimals"] / 2 + k["tolerance"]

    def held(what, difference, allowed, compared_numbers):
        rows.append({"what": what, "largest_difference": difference, "allowed": allowed, "numbers": compared_numbers, "agrees": difference <= allowed})

    trials, alert = (pd.read_csv(study.OUT / f"{name}.csv") for name in ("3_cadence_trials", "4_alert"))
    whole_reference(trials, alert, list(i.specs), review["part_I"])
    made = forecasts(w, [(year, t.model, t.window, "period") for t in trials.itertuples()])
    loss = {key[1:3]: study.daily_loss(f, i.q) for key, f in made.items()}
    # As stage_cadence: the refit cadence with the lowest pinball of each model, and of equals the longest.
    best = {m: min((n for x, n in loss if x == m and n != 0), key=lambda n: (loss[m, n].mean(), -n)) for m in trials["model"].unique()}
    mine = []
    for t in trials.itertuples():
        row = study.score(made[year, t.model, t.window, "period"], i.q)
        if t.window != 0:
            row |= {f"vs_no_retrain_{x}": v for x, v in study.compare(loss[t.model, 0], loss[t.model, t.window], boot).items()}
        if t.window != best[t.model]:
            row |= {f"best_{x}": v for x, v in study.compare(loss[t.model, t.window], loss[t.model, best[t.model]], boot).items()}
        mine.append(row)
    mine = pd.DataFrame(mine)
    if left_out := [c for c in trials.columns if c.startswith(("best_", "vs_no_retrain_", "pinball")) and c not in mine.columns]:
        raise SystemExit(f"Columns of 3_cadence_trials.csv that were not made again: {left_out}")
    held("3_cadence_trials.csv: scores, gains of the best cadence and over no refit, every model and cadence", largest_difference(mine, trials), rounded, mine.size)

    pool = pool_of(w, year, now["cadence_days"], starting=start)
    replays = replays_of(w, year, pool, start)
    old = {x: settings(review, x, shadow_days=k["alert_shadow_days"]) for x in (None, *review["part_I"]["alert_levels"])}
    mine = replays.options("known alert", old, boot)[0]
    same_rows = mine[["option", "start"]].astype(str).equals(alert[["option", "start"]].astype(str))
    numbers = [c for c in mine.columns if c not in ("option", "start", "role", "run_id")]
    held("4_alert.csv: every level, starting model and column", largest_difference(mine[numbers], alert) if same_rows else np.inf, rounded, mine[numbers].size)

    scores, never = pd.read_csv(reference / "daily_scores.csv", float_precision="round_trip"), review["part_I"]["no_refit"]
    fixed = pd.concat([forecasts(w, [(year, start, never, part)])[year, start, never, part] for part in ("warm_up", "period")])
    runs = {"A": ({start: fixed}, settings(review, None, calibration_days=None)), "B": ({start: pool[start]}, settings(review, None)), "C": (pool, settings(review, now["alert_level"]))}
    for name, (models, s) in runs.items():
        table, _ = policy.replay({m: f[i.q] for m, f in models.items()}, models[start]["y_true"], start, s, year_rules(review, year)["period"]["start"])
        t = scores[scores["policy"] == name].set_index("date")
        said = t["model"].tolist() == table["model"].tolist() and t["alert_open"].astype(bool).tolist() == table["alert_open"].tolist() and t.index.tolist() == [str(d.date()) for d in table.index]
        served = table[[*policy.SERVED, "y_true"]].set_axis([*i.q, "y_true"], axis=1)
        mine = table[[*nightly.SHOWN, "y_true"]].assign(pinball=study.daily_loss(served, i.q))
        held(f"policy study, {name}: model, alert, six quantiles and pinball of every day", largest_difference(mine, t) if said else np.inf, k["tolerance"], mine.size)
    table = pd.DataFrame(rows)
    write(home / "known.csv", table.to_csv(index=False))
    print(table.to_string(index=False), flush=True)
    if not table["agrees"].all():
        raise SystemExit("The known results were not reproduced")
    return {"agrees": True}


# --- the study ------------------------------------------------------------------------------------------------------
class ReviewBook(thresholds.ThresholdBook):
    stage = "method-review"
    year = None

    def of(self, year: int):
        """The same book for the trials of one year."""
        book = copy.copy(self)
        book.year = year
        return book

    def _key(self, *what) -> str:
        return super()._key(self.identity["commit"], self.identity["data_dvc_md5"], self.identity["model_order"], *what)

    def replayed(self, name: str, test: str, settings: dict, metrics: dict, files: dict) -> str:
        """The settings alone do not tell two years or two tests apart, and one key has one run."""
        return super().replayed(name, test, {**settings, "test": test, **({} if self.year is None else {"year": self.year})}, metrics, files)

    def failed(self, name: str, test: str, settings: dict, why: str) -> None:
        """A trial that could not be made, as one failed run."""
        key = self._key(settings, test, NOT_THERE)
        if self.client.search_runs([self.experiment_id], f"tags.trial_key = '{key}' and attributes.status = 'FAILED'", max_results=1):
            return
        self.mlflow.start_run(run_name=name, tags={**self.marks, "stage": self.stage, "test": test, "trial_key": key, "kind": "trial", "outcome": NOT_THERE, "why": why})
        try:
            self.mlflow.log_params({**{k: v for k, v in self.identity.items() if k != "features"}, **settings})
        finally:
            self.mlflow.end_run("FAILED")

    def _common(self):
        return {**super()._common(), "method_review.yaml": CONFIG.read_text(encoding="utf-8"), "method_review_protocol.md": PROTOCOL.read_text(encoding="utf-8")}


def plain(value):
    """Without the types of numpy, for YAML. Read back as JSON: YAML would take 1e-05 for a text."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=lambda v: v.item() if hasattr(v, "item") else str(v)))


def decide(w: Work, home: Path, name: str, table: pd.DataFrame, result: dict) -> None:
    """Write a table and what follows from it, and log both."""
    write(home / f"{name}.csv", table.to_csv(index=False))
    w.book.decided(f"{home.name} {name}", {"chosen": result["chosen"], "verdict": result.get("verdict", result["chosen"]), "reason": json.dumps(plain(result), ensure_ascii=False, indent=1)}, table)
    print(f"part {home.name}, {name}: {result['chosen']}", flush=True)


def seal(home: Path) -> None:
    write(home / nightly.SEAL, json.dumps(nightly.digests(home), indent=1))


def before(part: str) -> tuple:
    return () if part == KNOWN else PARTS[: PARTS.index(part)]


def sealed_result(w: Work, part: str) -> dict:
    """The result of a finished part. Refused if a file of it changed, if another commit, data, settings or code made it, if it
    is another part or was sealed for another folder, or if it was not made from every earlier result that is here."""
    home = w.out / part
    if problem := nightly.broken_seal(home):
        raise SystemExit(f"Part {part} in {w.out} is not finished, or not as it was when it finished ({problem}): run --part {part} first")
    result = read(home / "result.yaml")
    if result["part"] != part:
        raise SystemExit(f"{home} is part {result['part']}, not part {part}: it is not used")
    if nightly.in_order(result["study"]) != nightly.in_order(w.study):
        raise SystemExit(f"Part {part} in {w.out} was made by another commit, data, code or setting: it is not used")
    if result["start"] != w.start:
        raise SystemExit(f"Part {part} in {w.out} was sealed for another folder or another start ({result['start']}): begin in a new, empty folder")
    for earlier in before(part):
        if earlier not in result["made_from"]:
            raise SystemExit(f"Part {part} in {w.out} does not say which part {earlier} it was made from")
        if nightly.seal_digest(w.out / earlier) != result["made_from"][earlier]:
            raise SystemExit(f"Part {part} was made from another result of part {earlier} than the one in {w.out}")
    return result


def run_part(w: Work, part: str, reference: Path | None = None) -> dict:
    """One part after the parts before it. A finished one is only read."""
    home = w.out / part
    held_against = {"reference": reference_of(reference.resolve())} if part == KNOWN else {}
    earlier = {p: sealed_result(w, p) for p in before(part)}
    if (home / nightly.SEAL).exists():
        print(f"Part {part} is finished. Nothing was run.")
        result = sealed_result(w, part)
        if {k: result.get(k) for k in held_against} != held_against:
            raise SystemExit(f"{home} was checked against another reference ({result.get('reference')}): use a new folder")
        return result
    w.absent = {}
    home.mkdir(parents=True, exist_ok=True)
    source = plain({"study": w.study, "made_from": {p: nightly.seal_digest(w.out / p) for p in earlier}, **held_against})
    if any(p.name != "source.yaml.part" for p in home.iterdir()) and (not (home / "source.yaml").exists() or nightly.in_order(read(home / "source.yaml")) != nightly.in_order(source)):
        raise SystemExit(f"{home} holds a part that was begun from another commit, data, code or setting, or from other earlier results: use a new folder")
    write(home / "source.yaml", yaml.safe_dump(source, sort_keys=False, allow_unicode=True))
    made = part_known(w, home, reference) if part == KNOWN else {"I": part_i, "II": part_ii, "IIIa": part_iiia, "IV": part_iv}[part](w, home, earlier)
    if held_against and reference_of(reference.resolve()) != held_against["reference"]:
        raise SystemExit("The reference changed while it was used")
    absent = [{"model": m, "year": y, "cadence_days": n, "value": NOT_THERE, "why": why} for (y, m, n), why in w.absent.items()]
    result = plain({**made, "not_available": absent, "part": part, **source, "start": w.start})
    write(home / "result.yaml", yaml.safe_dump(result, sort_keys=False, allow_unicode=True))
    seal(home)
    return result


@contextlib.contextmanager
def only_session(folder: Path):
    """Nobody else works in the folder meanwhile. The lock ends with the process, however it ends."""
    folder.mkdir(parents=True, exist_ok=True)
    handle = os.open(folder, os.O_RDONLY)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"Another session is at work in {folder}: wait until it ends. Nothing was run") from None
        try:
            yield
        finally:
            with contextlib.suppress(OSError):  # it is only removed when nothing was begun in it
                folder.rmdir()
    finally:
        os.close(handle)


def begin(out: Path, what: dict, part: str, reason: str | None) -> dict:
    """Claim the folder and write this start to the ledger. Going on in a folder needs no reason, if all that was finished in it
    is still there; another folder after the first does. `known` repeats what is known, so it is noted and nothing more.
    Returns the folder, the reason it was begun with, and the folders that were begun before it."""
    with nightly.the_ledger() as (lines, add):
        mine = [r for r in lines if r["study"] == KIND and r["part"] != KNOWN]
        begun = max((n for n, r in enumerate(mine) if r["event"] == "start" and r["folder"] == str(out) and not r["going_on"]), default=None)
        here = [] if begun is None else [r for r in mine[begun:] if r["folder"] == str(out)]
        going_on = part != KNOWN and bool(here) and (out / "study.yaml").exists()
        if going_on and (problem := nightly.lost_parts(out, here)):
            raise SystemExit(f"{out} lost a part of what was made in it ({problem}). Put that back and go on, or start in a new folder with --reason")
        earlier = [] if part == KNOWN else list(dict.fromkeys(r["folder"] for r in (mine[:begun] if going_on else mine) if r["event"] == "start"))
        if earlier and not going_on and not (reason or "").strip():
            raise SystemExit(f"The {KIND} was started in {earlier[-1]}, and it is done once. Go on there. Another start needs --reason; the old results are kept")
        nightly.claim(out, what)
        add(event="start", study=KIND, year=None, part=part, folder=str(out), going_on=going_on, reason=reason, **{k: v for k, v in what.items() if k == "commit" or k.startswith("data_")},
            **nightly.installed())
    return {"folder": str(out), "reason": here[0]["reason"] if going_on else None if part == KNOWN else reason, "earlier_folders": earlier}


def finished(out: Path, part: str) -> None:
    """The seal of a finished part, written to the ledger once: also when an earlier session stopped just before that."""
    line = {"folder": str(out), "part": f"{part}/{nightly.SEAL}", "sha256": nightly.seal_digest(out / part)}
    with nightly.the_ledger() as (lines, add):
        if not any(line.items() <= r.items() for r in lines):
            add(event="progress", study=KIND, year=None, **line)


def register(w: Work, part: str) -> None:
    """The seals of this part and of those before it that the ledger does not have yet, each checked first."""
    for p in (*before(part), part):
        if part != KNOWN and (w.out / p / nightly.SEAL).exists():
            sealed_result(w, p)
            finished(w.out, p)


def tracking(uri: str | None, out: Path, experiment: str) -> str:
    """A local store by default, with its files beside it. The servers of other work are refused."""
    import mlflow

    uri = uri or f"sqlite:///{out / 'mlflow.db'}"
    if urlsplit(uri).port in SERVERS:
        raise SystemExit(f"{uri} belongs to other work: this review keeps a store of its own")
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=None if uri.startswith("http") else (out / "mlflow-artifacts").as_uri())
    return uri


def carry_out(args, review: dict, out: Path) -> None:
    commit = nightly.check_commit(read(nightly.CONFIG), review["known"]["year"])
    data = {"commit": commit, **study.data_version()}
    inputs, loop = load_inputs(review, data)
    started = begin(out, plain({**data, "review": review, "values": loop}), args.part, args.reason)
    holidays, code = study.file_hash(study.HOLIDAYS), [*basis.STUDY_CODE, Path(nightly.__file__).resolve(), Path(__file__).resolve()]
    identity = {**data, "code_sha256": study.code_version(), "settings_sha256": study.file_hash(study.CONFIG), "holidays_sha256": holidays, "features": {**inputs.cfg["features"], "holidays": holidays},
                "review_settings_sha256": study.file_hash(CONFIG), "policy_sha256": thresholds.policy_version(code),
                "model_order": list(inputs.specs)}  # a list, so its order counts wherever this is compared: of two equal models the first one wins
    uri = tracking(args.tracking_uri, out, review["experiment"])
    book = ReviewBook(uri, review["experiment"], identity, inputs.cfg, inputs.frame)
    book.rules = {"review": review}
    w = Work(out, inputs, book, args.workers)
    w.loop, w.identity, w.study, w.start = loop, data, plain(identity), started
    register(w, args.part)
    result = run_part(w, args.part, args.reference)
    register(w, args.part)
    print(yaml.safe_dump(result, sort_keys=False, allow_unicode=True))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--part", choices=[*PARTS, KNOWN], required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--tracking-uri")
    ap.add_argument("--workers", type=int, default=1, help="processes that fit at the same time (about 0.4 GB each)")
    ap.add_argument("--reference", type=Path, help="with --part known: the finished policy study of 2018, only read")
    ap.add_argument("--reason", help="why the review is started again in another folder")
    args = ap.parse_args()
    if (args.part == KNOWN) != (args.reference is not None):
        raise SystemExit("--reference belongs to --part known, which needs it")
    review, out = read(CONFIG), args.output.resolve()
    if args.reference and out.is_relative_to(args.reference.resolve()):
        raise SystemExit("The reference is only read: give another output")
    with only_session(out):
        carry_out(args, review, out)


if __name__ == "__main__":
    main()
