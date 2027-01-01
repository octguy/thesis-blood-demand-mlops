#!/usr/bin/env python3
"""Independent check that an exported production history is true.

    python tools/verify_production.py --export export.zip --source All16-19_feature+demand.csv \\
        --config configs/public/ops_zenodo_daily.yaml [--refit]

Nothing here imports bloodcast. Only the standard library, numpy, pandas, yaml and (for --refit) scikit-learn, LightGBM and XGBoost.
The checker follows parts 1, 2, 3.5 and 3.6 of docs/dac-ta-vong-doi.md for all three horizons. It also checks
the older pool with refit_gate and histories with a retraining block. The calculations here are independent
so that a mistake in production can show up as a mismatch.

The export is a zip with one CSV per SQLite table (forecasts, actuals, monitoring, alerts, incident_history,
model_events, night_runs, night_details), state.json and manifest.json. The raw CSV holds Zenodo data or dated public totals. The operations YAML
points to the pipeline YAML (source, features, holidays). Rows of the raw file are read only up to the
`source_nrows` / `source.nrows` of the configs, so a development config never loads 2019.

Checks, in order. Each prints PASS, FAIL (with the first offending row) or SKIP (with the reason). The last line is
the verdict. Exit status 0: COMPLETE, every check ran and passed on every planned night. 1: FAILED. 3: INCOMPLETE,
nothing failed but a check was skipped or the history stops before the end of the configured period. 2: cannot run.

Where the code differs from what its documentation says, the verifier follows the documented rule and the
difference shows up as a FAIL. Known cases are listed in docs/nghien-cuu.md.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # as in the Docker image; more threads are far slower on small data

import argparse
import hashlib
import itertools
import re
import sqlite3
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import io
import json
import math
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DAY = pd.Timedelta(days=1)
TOL = 1e-9  # relative and absolute tolerance for recomputed numbers (CSV round-trip, float order)
PSI = {"psi_every_days": 7, "psi_window_days": 56, "psi_reference_days": 365, "psi_bins": 5}  # where a policy leaves them out (docs/van-hanh.md)
REFIT_TOL = 1e-8  # tolerance for retrained forecasts, as agreed
AUTO_REASONS = ("schedule", "alert:")  # reasons written by the nightly loop; anything else is a manual proposal
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


# ----------------------------------------------------------------------------------------------- reporting
class Report:
    def __init__(self):
        self.rows: list[list] = []  # name, status, detail
        self._index: dict[str, int] = {}

    def declare(self, name):
        self._index[name] = len(self.rows)
        self.rows.append([name, "PASS", ""])

    def fail(self, name, detail):
        row = self.rows[self._index[name]]
        if row[1] != "FAIL":  # keep the FIRST offending row
            row[1], row[2] = "FAIL", detail

    def skip(self, name, reason):
        row = self.rows[self._index[name]]
        if row[1] == "PASS":
            row[1], row[2] = "SKIP", reason

    def note(self, name, text):
        row = self.rows[self._index[name]]
        if row[1] == "PASS":
            row[2] = text

    def show(self, nights, planned, last_day, summary=None, inputs=None):
        """Print every check and the verdict. Returns the exit status: 0 complete, 1 failed, 3 incomplete."""
        for name, status, detail in self.rows:
            print(f"{status:4}  {name}" + (f"\n        {detail}" if detail else ""))
        count = {s: sum(r[1] == s for r in self.rows) for s in ("PASS", "FAIL", "SKIP")}
        partial = nights < planned
        verdict = "FAILED" if count["FAIL"] else "INCOMPLETE" if count["SKIP"] or partial else "COMPLETE"
        print(f"\nRESULT: {verdict}: {count['PASS']} passed, {count['FAIL']} failed, {count['SKIP']} skipped "
              f"of {len(self.rows)} checks; history covers {nights} of {planned} nights (to {last_day})")
        if summary:
            summary.write_text(json.dumps({"verdict": verdict, "skipped": count["SKIP"], "nights": nights,
                                           "planned": planned, **(inputs or {})}, indent=1),
                               encoding="utf-8")
        return {"FAILED": 1, "INCOMPLETE": 3, "COMPLETE": 0}[verdict]


CHECKS = [
    "manifest: file hashes and row counts",
    "actuals equal the raw source",
    "forecasts: one champion per day, none missing or duplicated",
    "forecasts: each issued before its target day by a version trained before it",
    "monitoring: error, pinball, coverage and rolling values recomputed",
    "served interval recomputed from past scores only",
    "alerts recomputed from thresholds, none missing, none extra",
    "incident history recomputed",
    "retraining: spacing, schedule, triggers, no gate during a shadow, gate window",
    "gate verdicts follow their numbers and the tolerance",
    "shadow decisions: promotion and rejection follow the shadow scores",
    "manual interventions recognised (rollback, pause, resume, proposals)",
    "versions: roles and numbering consistent",
    "final state equals the state replayed from the history",
    "refit: every stored forecast reproduced by retraining from raw data",
    "refit: gate scores, reference, thresholds and calibration seeds reproduced",
    "release: every decision has its MLflow run, from a clean known commit with the expected configuration and data",
    "night runs: every forecast day has exactly one successful attempt (times are never compared)",
    "night details: inputs, imputation and features equal the raw source",
    "starting models: pre-operation comparisons and first training",
    "life cycle: signals, rest periods, watches and requests",
    "updates: training windows and holdout decisions",
    "outlook: daily bags, nested totals and model history",
    "refit: longer forecasts, intervals, losses and decisions",
]


# Why an update that should have added trees was a new fit (policy.finetune)
FEW, CORRECTED = "the new days gave too few trees", "a day it had learned was corrected"
UPDATE = ("update", "because", "continues", "trees_added", "new_days", "new_from", "new_until")  # what a train event says about an update


def close(a, b, tol=TOL):
    if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
        return (a is None or (isinstance(a, float) and math.isnan(a))) and (
            b is None or (isinstance(b, float) and math.isnan(b)))
    a, b = float(a), float(b)  # an infinite number equals nothing: `inf <= inf` would accept it against any other
    return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def matches(stored, want: float, tol: float) -> bool:
    """A stored decision number is evidence only when it is there, finite and within `tol`. NaN compares as neither
    near nor far, so `abs(stored - want) > tol` would let it through."""
    return finite(stored) and abs(stored - want) <= tol


def score_matches(stored, want: float, state) -> bool:
    """A gate or shadow score. Stores that say so keep it unrounded; older ones kept 3 decimals."""
    if state.get("score_precision") == "full":
        return finite(stored) and matches(stored, want, 1e-8 * max(1.0, abs(stored), abs(want)))
    return matches(stored, want, 0.0005 + 1e-9)


def nn(v):
    """None for NaN / missing."""
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def said(v) -> bool:
    return isinstance(v, str) and v != ""


def json_object(text):
    """The JSON object in this cell, or None when it holds anything else."""
    try:
        value = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def utc(value) -> pd.Timestamp:
    """A stored real time. Raises ValueError when it is not one, or does not say its time zone."""
    at = pd.Timestamp(value) if said(value) else pd.NaT
    if at is pd.NaT or at.tzinfo is None:
        raise ValueError(f"{value!r} is not a time with a zone")
    return at


def usable_spec(spec) -> bool:
    """Whether a stored model specification has the shape retraining needs."""
    return (isinstance(spec, dict)
            and (isinstance(spec.get("kind", spec.get("name")), str) or isinstance(spec.get("model"), dict))
            and isinstance(spec.get("params"), (dict, type(None)))
            and isinstance(spec.get("columns"), (list, type(None))))


def is_initial_promotion(event, state) -> bool:
    """The first champion never had a rival, so only this promotion may lack shadow scores."""
    return (event["event"] == "promote" and event["det"].get("reason") == "initial champion"
            and str(event["model_version"]) == str(state["initial_version"]) and event["date"] == state["ops_start"])


def abandoned_versions(state) -> tuple[dict, str]:
    """({version: entry}, what is wrong with the list or "") of the versions a failed attempt left on MLflow."""
    out = {}
    entries = state.get("abandoned_versions") or []
    if not isinstance(entries, list):
        return {}, "abandoned_versions is not a list"
    for entry in entries:
        ok = isinstance(entry, dict) and all(said(entry.get(k)) for k in ("version", "run_id", "as_of"))
        if not ok or not entry["version"].isdigit() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["as_of"]):
            return out, f"abandoned_versions holds an unusable entry {entry!r}"
        if entry["version"] in out:
            return out, f"v{entry['version']} is listed as abandoned twice"
        out[entry["version"]] = entry
    return out, ""


SUCCESS = ("ok", "success", "succeeded", "completed", "complete", "finished", "done")


def night_columns(nights) -> tuple:
    """(day column, status column) of the attempt log, found by name; None for one that is absent."""
    return (next((c for c in ("target_date", "forecast_date", "night", "day", "date") if c in nights.columns), None),
            next((c for c in ("status", "outcome", "result") if c in nights.columns), None))


def successful(nights, status_col):
    return nights[nights[status_col].astype(str).str.lower().isin(SUCCESS)]


# ----------------------------------------------------------------------------------------------- raw source
def find_file(path: str, anchor: Path) -> Path:
    p = Path(path)
    for base in (Path.cwd(), anchor.parent, anchor.parent.parent, anchor.parent.parent.parent):
        if (base / p).exists():
            return base / p
    raise FileNotFoundError(path)


def load_raw(path: Path, start_date: str, nrows: int | None) -> pd.DataFrame:
    """Rebuild the calendar of the Zenodo file and return one row per listed day.

    The file has no date column. Its seven weekday columns are shifted by one: the column named Monday is Sunday.
    Walk from start_date one day per row and skip days (missing) until the weekday matches; then check month and
    year against the one-hot columns of the file.
    """
    raw = pd.read_csv(path, encoding="utf-8-sig", nrows=nrows)
    weekday = (raw[WEEKDAYS].to_numpy().argmax(axis=1) - 1) % 7
    cur = pd.Timestamp(start_date)
    dates, missing = [], []
    for i, wd in enumerate(weekday):
        if i:
            cur += pd.Timedelta(days=1)
        steps = 0
        while cur.day_of_week != wd:
            if steps >= 6:
                raise ValueError(f"cannot rebuild the date of row {i}")
            missing.append(cur)
            cur += pd.Timedelta(days=1)
            steps += 1
        dates.append(cur)
    idx = pd.DatetimeIndex(dates, name="date")
    month = raw[MONTHS].to_numpy().argmax(axis=1) + 1
    year_cols = [c for c in raw.columns if c.startswith("Y20")]
    year = np.array([int(year_cols[i][1:]) for i in raw[year_cols].to_numpy().argmax(axis=1)])
    bad = (month != idx.month) | (year != idx.year)
    if bad.any():
        raise ValueError(f"rebuilt date disagrees with the month/year columns at row {int(bad.argmax())}")
    out = pd.DataFrame(
        {
            "y": raw["D1"].astype(float).to_numpy() + raw["D2"].astype(float).to_numpy(),
            "max_temp": raw["MaxTemp"].astype(float).to_numpy(),
            "min_temp": raw["MinTemp"].astype(float).to_numpy(),
            "rainy": raw["rainy"].astype(float).to_numpy(),
        },
        index=idx,
    )
    out.attrs["missing"] = missing
    return out


def public_totals(path, source, nrows):
    raw = pd.read_csv(path, nrows=nrows, parse_dates=["date"]).set_index("date")
    if raw.empty or not raw.index.equals(pd.date_range(source["start_date"], periods=len(raw))):
        raise ValueError("public_totals requires consecutive dates from start_date, once each in order")
    y = raw[source["column"]].astype(float)
    if not np.isfinite(y).all() or (y < 0).any():
        raise ValueError("public_totals requires finite, nonnegative daily totals")
    return y.to_frame("y")


def make_series(raw: pd.DataFrame, upto=None):
    """Daily series with missing days filled by the value 7 days earlier (else carried forward).

    Returns (y, exog, imputed dates). Only rows dated <= upto are used.
    """
    end = raw.index[-1]
    if upto is not None:
        end = min(end, pd.Timestamp(upto))
        raw = raw.loc[:end]
    # Up to `end`, not to the last listed row: a missing day can be the last one known, and dropping it shifts all lags.
    y = raw["y"].reindex(pd.date_range(raw.index[0], end, freq="D", name="date"))
    imputed = y.index[y.isna()]
    y = y.fillna(y.shift(7)).ffill()
    return y, raw.drop(columns="y"), set(imputed)


def holiday_block(idx, periods, window):
    inside = np.zeros(len(idx), dtype=int)
    to_next = np.full(len(idx), window, dtype=float)
    after = np.full(len(idx), window, dtype=float)
    for start, end in periods:
        inside |= ((idx >= start) & (idx <= end)).astype(int)
        before = (start - idx).days
        to_next = np.where((before > 0) & (before < to_next), before, to_next)
        since = (idx - end).days
        after = np.where((since > 0) & (since < after), since, after)
    return inside, to_next, after


def build_features(y: pd.Series, exog: pd.DataFrame, cfg: dict, holidays: list) -> pd.DataFrame:
    """Features of day t use only days before t (calendar columns excepted, they are known in advance)."""
    lags = sorted(set(cfg.get("lags", [])) | {1, 7})
    windows = sorted(set(cfg.get("rolling_windows", [])) | {7})
    sums = sorted(set(cfg.get("rolling_sums", [])))
    f = pd.DataFrame(index=y.index)
    f["y"] = y
    for k in lags:
        f[f"lag_{k}"] = y.shift(k)
    past = y.shift(1)
    for w in windows:
        f[f"roll_mean_{w}"] = past.rolling(w).mean()
        f[f"roll_std_{w}"] = past.rolling(w).std()
    for w in sums:
        f[f"roll_sum_{w}"] = past.rolling(w).sum()
    idx = y.index
    if level := cfg.get("level_window"):  # the usual level before the day, and how far lags and means are from it
        usual = past.rolling(int(level), min_periods=int(cfg.get("level_min_periods", min(int(level), 28)))).mean()
        f[f"level_{int(level)}"] = usual
        for k in lags:
            f[f"dev_lag_{k}"] = f[f"lag_{k}"] - usual
        for w in windows:
            f[f"dev_roll_mean_{w}"] = f[f"roll_mean_{w}"] - usual
    f["dow"] = idx.day_of_week
    f["is_weekend"] = (idx.day_of_week >= 5).astype(int)
    if cfg.get("weekday_indicators", False):
        for i, day in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]):
            f[f"weekday_{day}"] = (idx.day_of_week == i).astype(int)
    f["month"] = idx.month
    doy = idx.day_of_year
    f["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    f["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    f["trend"] = (idx - idx[0]).days
    if holidays:
        window = cfg.get("holiday_window_days", 14)
        periods = [(h["name"], pd.Timestamp(h["start"]), pd.Timestamp(h["end"])) for h in holidays]
        for suffix, subset in [("", periods)] + [(f"_{n}", [p for p in periods if p[0] == n])
                                                  for n in sorted({p[0] for p in periods})]:
            a, b, c = holiday_block(idx, [(s, e) for _, s, e in subset], window)
            f[f"in_holiday{suffix}"], f[f"days_to_holiday{suffix}"], f[f"days_after_holiday{suffix}"] = a, b, c
        if cfg.get("holiday_indicators", False):
            inside, to_next, after = holiday_block(idx, [(s, e) for _, s, e in periods], max(window, 8))
            free = np.ones(len(idx), dtype=bool) if cfg.get("allow_holiday_window_overlap", False) else inside == 0
            f["holiday"] = inside
            f["holiday_x_weekday"] = inside * (idx.day_of_week < 5).astype(int)
            f["week_before_holiday"] = ((to_next >= 1) & (to_next <= 7) & free).astype(int)
            f["week_after_holiday"] = ((after >= 1) & (after <= 7) & free).astype(int)
    cols = cfg.get("exogenous", [])
    if cols:
        ex = exog[cols].reindex(idx).ffill()
        if not cfg.get("same_day_exogenous", False):
            ex = ex.shift(1)
        for c in cols:
            f[f"exog_{c}"] = ex[c]
    first = max(max(lags), max(windows + sums) + 1)
    return f.iloc[first:].dropna(subset=[c for c in f.columns if c != "y"])


# ----------------------------------------------------------------------------------------------- formulas
def pinball_day(y, lo, mid, hi, q):
    q = np.asarray(q, dtype=float)
    pred = np.array([lo, mid, hi], dtype=float)
    diff = y - pred
    return float(np.maximum(q * diff, (q - 1) * diff).mean())


def psi(reference, current, bins):
    reference, current = np.asarray(reference, float), np.asarray(current, float)
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    ref = np.clip(np.histogram(reference, edges)[0] / len(reference), 1e-4, None)
    cur = np.clip(np.histogram(current, edges)[0] / len(current), 1e-4, None)
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def conformal_q(scores, alpha):
    n = len(scores)
    if n == 0:
        return 0.0
    k = int(math.ceil((n + 1) * (1 - alpha)))
    return float(np.sort(scores)[min(max(k, 1), n) - 1])


def serve(lo, mid, hi, q):
    return max(0.0, min(lo - q, mid)), max(hi + q, mid)


def cal_update(alpha, scores, y, raw_lo, raw_hi, s_lo, s_hi, target, gamma, window):
    err = float(not (s_lo <= y <= s_hi))
    return alpha + gamma * (target - err), (list(scores) + [max(raw_lo - y, y - raw_hi)])[-window:]


def cal_run(raw, y, target, gamma, window, *, bounds=False):
    alpha, scores, out = target, [], np.empty((len(raw), 2))
    for i, (lo, mid, hi) in enumerate(raw):
        out[i] = serve(lo, mid, hi, conformal_q(scores, alpha))
        if not np.isnan(y[i]):
            alpha, scores = cal_update(alpha, scores, y[i], lo, hi, out[i, 0], out[i, 1], target, gamma, window)
    return out if bounds else (alpha, scores)


def evaluate_rules(date, stats, rules):
    """Alert rules as documented in monitor.py. Returns dicts with rule, level, value, threshold."""
    out = []
    ref = rules["reference_score"]
    crit = rules.get("score_ratio_critical")
    for ratio, level in ((crit, "CRITICAL"), (rules.get("score_ratio_warning"), "WARNING" if crit is not None else "CRITICAL")):
        s = stats.get("rolling_score")
        if ratio is not None and s is not None and s > ratio * ref:
            out.append(dict(date=str(date), rule="error_too_high", level=level, value=s, threshold=ratio * ref))
            break
    crit = rules.get("coverage_drop_critical")
    for drop, level in ((crit, "CRITICAL"), (rules.get("coverage_drop"), "WARNING" if crit is not None else "CRITICAL")):
        low = None if drop is None else rules["reference_coverage"] - drop
        c = stats.get("rolling_coverage")
        if low is not None and c is not None and c < low:
            out.append(dict(date=str(date), rule="coverage_too_low", level=level, value=c, threshold=low))
            break
    m = stats.get("upper_misses")
    if m is not None and m >= rules["upper_misses"]:
        out.append(dict(date=str(date), rule="upper_misses", level="WARNING", value=m, threshold=rules["upper_misses"]))
    m = stats.get("lower_misses")
    if m is not None and rules.get("lower_misses") is not None and m >= rules["lower_misses"]:
        out.append(dict(date=str(date), rule="lower_misses", level="WARNING", value=m, threshold=rules["lower_misses"]))
    p = stats.get("psi_demand")
    if p is not None:
        if rules.get("psi_critical") is not None and p > rules["psi_critical"]:
            out.append(dict(date=str(date), rule="demand_drift", level="CRITICAL", value=p, threshold=rules["psi_critical"]))
        elif rules.get("psi_warning") is not None and p > rules["psi_warning"]:
            out.append(dict(date=str(date), rule="demand_drift", level="WARNING", value=p, threshold=rules["psi_warning"]))
    return out


# ----------------------------------------------------------------------------------------------- export
def production_runs(uri: str, experiment_names: list[str]) -> list[dict]:
    """Runs of the named experiments with their params and tags. Reads the Production MLflow only.

    `uri` is an http(s) tracking server (REST) or a sqlite:///path.db backend store.
    """
    out = []
    if uri.startswith("sqlite:///"):
        con = sqlite3.connect(f"file:{uri.removeprefix('sqlite:///')}?mode=ro", uri=True)
        for name in experiment_names:
            for (rid,) in con.execute(
                "SELECT r.run_uuid FROM runs r JOIN experiments e ON e.experiment_id = r.experiment_id "
                "WHERE e.name = ? AND r.lifecycle_stage = 'active'", (name,)):
                params = dict(con.execute("SELECT key, value FROM params WHERE run_uuid = ?", (rid,)))
                tags = dict(con.execute("SELECT key, value FROM tags WHERE run_uuid = ?", (rid,)))
                metrics = dict(con.execute("SELECT key, value FROM latest_metrics WHERE run_uuid = ?", (rid,)))
                out.append(dict(run_id=rid, experiment=name, params=params, tags=tags, metrics=metrics))
        return out

    def call(path, payload=None, query=None):
        url = uri.rstrip("/") + "/api/2.0/mlflow/" + path + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, data=None if payload is None else json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    for name in experiment_names:
        try:
            exp = call("experiments/get-by-name", query={"experiment_name": name})["experiment"]
        except urllib.error.HTTPError as exc:
            if exc.code == 404:  # no such experiment: its runs are missing, which check_release reports
                continue
            raise
        token = None
        while True:
            body = {"experiment_ids": [exp["experiment_id"]], "max_results": 1000}
            if token:
                body["page_token"] = token
            page = call("runs/search", body)
            for run in page.get("runs", []):
                d = run["data"]
                out.append(dict(run_id=run["info"]["run_id"], experiment=name,
                                params={p["key"]: p["value"] for p in d.get("params", [])},
                                tags={t["key"]: t["value"] for t in d.get("tags", [])},
                                metrics={m["key"]: m["value"] for m in d.get("metrics", [])}))
            token = page.get("next_page_token")
            if not token:
                break
    return out


def registered_runs(uri: str, model: str) -> dict[str, str]:
    """{version: run ID} of the registered model, from the registry itself. Same two kinds of `uri`."""
    if uri.startswith("sqlite:///"):
        con = sqlite3.connect(f"file:{uri.removeprefix('sqlite:///')}?mode=ro", uri=True)
        return {str(v): rid for v, rid in con.execute(
            "SELECT version, run_id FROM model_versions WHERE name = ? AND current_stage != 'Deleted_Internal'", (model,))}
    out, token = {}, None
    while True:
        query = {"filter": f"name='{model}'", "max_results": 1000, **({"page_token": token} if token else {})}
        url = uri.rstrip("/") + "/api/2.0/mlflow/model-versions/search?" + urllib.parse.urlencode(query)
        with urllib.request.urlopen(url, timeout=60) as r:
            page = json.load(r)
        out.update({str(v["version"]): v.get("run_id") for v in page.get("model_versions", [])})
        token = page.get("next_page_token")
        if not token:
            return out


TRACED = ("target_date", "role", "model_version", "flow_run_id", "attempt_id")


def forecast_traces(uri: str, ids: list[str]) -> dict[str, dict]:
    """{trace ID: which forecast its inference span names} for the IDs that MLflow holds. Same two kinds of `uri`.
    Nothing is named by a trace without exactly one such span that ended well."""
    ids = list(dict.fromkeys(ids))  # two forecasts may wrongly share one: that is reported by the caller
    spans: dict[str, list] = {}
    if uri.startswith("sqlite:///"):
        con = sqlite3.connect(f"file:{uri.removeprefix('sqlite:///')}?mode=ro", uri=True)
        for i in ids:
            for (content,) in con.execute("SELECT content FROM spans WHERE trace_id = ? AND name = 'forecast inference'", (i,)):
                span, found = json.loads(content), spans.setdefault(i, [])
                if (span.get("status") or {}).get("code") == "STATUS_CODE_OK":
                    found.append({k: json.loads(v) for k, v in span["attributes"].items() if k in TRACED})
    else:
        for start in range(0, len(ids), 50):
            query = urllib.parse.urlencode({"trace_ids": ids[start:start + 50]}, doseq=True)
            with urllib.request.urlopen(uri.rstrip("/") + "/api/3.0/mlflow/traces/batchGet?" + query, timeout=60) as r:
                for trace in json.load(r).get("traces", []):
                    spans[trace["trace_info"]["trace_id"]] = [
                        {a["key"]: a["value"].get("string_value") for a in s["attributes"] if a["key"] in TRACED}
                        for s in trace.get("spans", []) if s["name"] == "forecast inference" and (s.get("status") or {}).get("code") == "STATUS_CODE_OK"]
    return {i: found[0] if len(found) == 1 else {} for i, found in spans.items()}


def check_traces(R, data, ops, uri):
    """Every forecast names its own trace, and that trace names the forecast. A configuration that samples, or lets
    traces expire, may lack some; one that keeps them all may not."""
    name, fc, nights = CHECKS[16], data["forecasts"], data.get("night_runs")
    cfg = ops.get("tracing") or {}
    kept = float(cfg.get("inference_sample_rate", 0)) >= 1 and cfg.get("retention_days", 30) is None
    if "trace_id" not in fc:
        return R.fail(name, "forecasts have no trace_id column, but the configuration keeps every trace") if kept else None
    attempts = {}
    if nights is not None and None not in night_columns(nights) and "attempt_id" in nights:
        day_col, status_col = night_columns(nights)
        attempts = {getattr(n, day_col): n.attempt_id for n in successful(nights, status_col).itertuples(index=False)}
    rows = fc.to_dict("records")
    ids = [r["trace_id"] for r in rows if said(r["trace_id"])]
    traces = forecast_traces(uri, ids) if uri else {}
    seen = {}
    for r in rows:  # before what the traces say: a shared one is wrong for at least one of its forecasts
        if said(r["trace_id"]) and seen.setdefault(r["trace_id"], r) is not r:
            other = seen[r["trace_id"]]
            R.fail(name, f"{r['target_date']}: the {r['role']} forecast names the trace of another forecast "
                         f"({other['target_date']} {other['role']})")
    for r in rows:
        where, trace = f"{r['target_date']}: the {r['role']} forecast", r["trace_id"]
        if not said(trace):
            if kept:
                R.fail(name, f"{where} has no trace")
            continue
        if uri and trace not in traces:
            if kept:
                R.fail(name, f"{where}: its trace {trace} is not in MLflow")
            continue
        for key in TRACED if uri else ():
            want = attempts.get(r["target_date"]) if key == "attempt_id" else r.get(key)
            if said(want) and str(traces[trace].get(key)) != want:
                R.fail(name, f"{where}: its trace says {key} {traces[trace].get(key)}, not {want}")
                break
    if uri:
        R.note(name, f"{R.rows[R._index[name]][2]}; {len(set(ids) & set(traces))} of {len(rows)} forecasts name their own trace")


class Commits:
    """Questions to the git history that made the release. `ready` is False where there is no repository to ask."""

    def __init__(self, git_dir=""):
        self.root = Path(__file__).resolve().parents[1]
        where = ["--git-dir", git_dir] if git_dir else ["-C", str(self.root)]
        self.cmd = ["git", "-c", "safe.directory=*", *where]
        self.ready = self._ask("rev-parse", "--git-dir") is not None

    def _ask(self, *args):
        try:
            r = subprocess.run([*self.cmd, *args], capture_output=True)
        except OSError:
            return None
        return r.stdout if r.returncode == 0 else None

    def exists(self, commit):
        return self._ask("cat-file", "-e", commit + "^{commit}") is not None

    def differs(self, commit, path):
        """Why the file on disk is not the committed one, or "" when it is. Files outside the repository are not checked."""
        try:
            name = Path(path).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return ""
        committed = self._ask("show", f"{commit}:{name}")
        if committed is None:
            return f"{name} is not in commit {commit[:12]}"
        return "" if committed == Path(path).read_bytes() else f"{name} differs from the one in commit {commit[:12]}"


def dated_nights(data) -> set:
    """Nights written by a release that records issue times. `incident_history.recorded_at` came with
    `forecasts.issued_at`, and every night writes both in one transaction; `night_details` came later."""
    out, history, details = set(), data.get("incident_history"), data.get("night_details")
    if history is not None and "recorded_at" in history:
        out |= set(history.loc[history["recorded_at"].map(said), "forecast_date"])
    if details is not None and "forecast_date" in details:
        out |= set(details["forecast_date"])
    return {d for d in out if said(d)}


def check_issue(R, fc, nights, dated, state, config_sha256, actuals):
    """When and by what each forecast was issued. Real times are compared with each other, with the attempt that
    wrote the row and with the arrival of that day's actual, never with the simulated calendar. `dated`: the nights
    that must have an issue time."""
    name = CHECKS[3]
    issued = set(fc.loc[fc["issued_at"].map(said), "target_date"]) if "issued_at" in fc else set()
    if not dated and not issued:
        if "issued_at" in fc:
            return R.skip(name, "no forecast has an issue time and nothing shows whether one was due")
        R.note(name, "the store has no issue time; order is shown by training date, by the replay and by --refit")
        return
    first = min(dated | issued)  # an upgraded store has older rows without one
    lacking = [c for c in ("issued_at", "git_head", "config_sha256", "flow_run_id") if c not in fc]
    if lacking:
        return R.fail(name, f"{first}: forecasts have no {', '.join(lacking)} column, which this night recorded")
    fc = fc.sort_values("target_date", kind="stable")
    releases = {rel["commit"] for rel in state.get("releases") or []}
    attempts = {}
    if nights is not None:
        day_col, status_col = night_columns(nights)
        lacking = [c for c in ("started_at", "finished_at", "flow_run_id") if c not in nights]
        lacking += ["day"] * (day_col is None) + ["status"] * (status_col is None)
        if lacking:
            return R.fail(name, f"{first}: night_runs has no {', '.join(lacking)} column to compare issue times with")
        ok = successful(nights, status_col)
        attempts = dict(zip(ok[day_col], ok.itertuples(index=False)))
    arrived = dict(zip(actuals["date"], actuals["recorded_at"])) if "recorded_at" in actuals else {}
    latest, latest_day, day_last, day = None, None, None, None
    for r in fc[fc.target_date >= first].itertuples(index=False):
        where = f"{r.target_date}: {r.role} forecast"
        if not said(r.issued_at):
            return R.fail(name, f"{where} has no issue time")
        if releases and r.git_head not in releases:
            return R.fail(name, f"{where} was issued by {r.git_head}, not a recorded release")
        if r.config_sha256 != config_sha256:
            return R.fail(name, f"{where} was issued under configuration {str(r.config_sha256)[:12]}, the file given here is {config_sha256[:12]}")
        try:
            at = utc(r.issued_at)
        except ValueError as exc:
            return R.fail(name, f"{where}: issued_at {exc}")
        n = attempts.get(r.target_date)
        if n is not None:
            if (said(n.flow_run_id) or said(r.flow_run_id)) and n.flow_run_id != r.flow_run_id:
                return R.fail(name, f"{where} names flow run {r.flow_run_id}, the successful attempt was {n.flow_run_id}")
            times = {}
            for key in ("started_at", "finished_at"):
                value = nn(getattr(n, key))
                if key == "finished_at" and value in (None, ""):  # recovered after an abrupt stop: the end is unknown
                    continue
                try:
                    times[key] = utc(value)
                except ValueError as exc:
                    return R.fail(name, f"{r.target_date}: the {key} of its attempt, {exc}")
            if at < times["started_at"] or at > times.get("finished_at", at):
                return R.fail(name, f"{where} was issued at {r.issued_at}, outside its attempt {n.started_at}..{n.finished_at}")
        if said(arrived.get(r.target_date)):
            try:
                known = utc(arrived[r.target_date])
            except ValueError as exc:
                return R.fail(name, f"{r.target_date}: the recorded_at of its actual, {exc}")
            if known < at:
                return R.fail(name, f"{where} was issued at {r.issued_at}, when its actual was already recorded ({arrived[r.target_date]})")
        if r.target_date != day:
            latest, latest_day, day, day_last = day_last, day, r.target_date, None
        if latest is not None and at < latest:
            return R.fail(name, f"{where} was issued at {r.issued_at}, before the forecast of an earlier day ({latest_day})")
        day_last = at if day_last is None else max(day_last, at)
    old = int((fc.target_date < first).sum())
    if not dated:
        return R.skip(name, f"issue times from {first} agree, but nothing else in the export shows when they became due")
    R.note(name, "issue times rise with the simulated days" + (
        " and fall inside the attempt that wrote each row" if attempts else "; no attempt log to compare with")
           + (f"; {old} older rows have no issue time" if old else ""))


DETAIL_COLUMNS = ("forecast_date", "rows_seen", "rows_new", "observed_date", "observed_value", "data_seen_sha256",
                  "imputed", "imputed_value", "impute_rule", "impute_reason", "features")


def check_details(R, details, refit, start, last, features=None):
    """Rebuild what every night knew from the raw source: the rows before it, the day it received, its features."""
    name = CHECKS[18]
    if details is None:
        return R.skip(name, "the export holds no night details")
    if refit is None:
        return R.skip(name, "give --refit to rebuild the features")
    lacking = [c for c in DETAIL_COLUMNS if c not in details]
    if lacking:
        return R.fail(name, f"night_details has no {', '.join(lacking)} column")
    if not details["forecast_date"].map(said).all():
        return R.fail(name, "a row of night_details has no forecast_date")
    dup = details[details.duplicated("forecast_date")]
    if len(dup):
        return R.fail(name, f"{dup.iloc[0].forecast_date}: more than one row")
    days = [str(d.date()) for d in pd.date_range(start, last)]
    extra = sorted(set(details.forecast_date) - set(days))
    if extra:
        return R.fail(name, f"{extra[0]}: details of a night outside the history")
    if details.empty:
        return R.skip(name, "no night has details")
    first = details.forecast_date.min()  # an upgraded store has older nights without a row
    stored = {r["forecast_date"]: r for r in details.to_dict("records")}
    exogenous = refit.f_cfg.get("exogenous") or []
    raw = refit.raw[["y", *exogenous]]
    digest, taken = hashlib.sha256(), 0
    for day in days:
        T, before = pd.Timestamp(day), pd.Timestamp(day) - pd.Timedelta(days=1)
        rows = raw.loc[raw.index < T]
        for when, *values in rows.iloc[taken:].itertuples():
            digest.update((",".join([str(when.date()), *(f"{float(v):.17g}" for v in values)]) + "\n").encode())
        taken = len(rows)
        if day < first:
            continue
        if day not in stored:
            return R.fail(name, f"{day}: no details for this night")
        listed = before in rows.index
        filled = None if listed else float(make_series(refit.raw, before)[0].loc[before])
        want = {"rows_seen": len(rows), "rows_new": int(listed), "observed_date": str(before.date()),
                "observed_value": float(rows.at[before, "y"]) if listed else None, "data_seen_sha256": digest.hexdigest(),
                "imputed": int(not listed), "imputed_value": filled,
                "impute_rule": None if listed else "same weekday last week, else previous day",
                "impute_reason": None if listed else "missing in source"}
        for key, value in want.items():
            got = nn(stored[day].get(key))
            if (got != value) if value is None or isinstance(value, str) else not matches(got, value, 0):
                return R.fail(name, f"{day}: {key} stored {got!r}, raw source {value!r}")
        mine = (features if features is not None else refit.frame(before)).loc[T].drop("y")
        got = json_object(stored[day]["features"])
        if got is None:
            return R.fail(name, f"{day}: features is not a JSON object (stored {stored[day]['features']!r:.60})")
        if set(got) != set(mine.index):
            return R.fail(name, f"{day}: features differ: {sorted(set(got) ^ set(mine.index))[:5]}")
        for key, value in mine.items():
            if not matches(got[key], float(value), 1e-9 * max(1.0, abs(float(value)))):
                return R.fail(name, f"{day}: feature {key} stored {got[key]!r}, raw source {float(value)!r}")
    if first > days[0]:
        return R.skip(name, f"nights before {first} have no details")
    R.note(name, f"{len(stored)} nights, {len(mine)} features each")


def files_by_night(source: Path, days) -> dict:
    """{SHA-256: (rows, last day)} of the file as it stood after each listed day: its header and the rows so far."""
    lines = source.read_bytes().splitlines(keepends=True)
    digest, out = hashlib.sha256(lines[0]), {}
    for i, day in enumerate(days, 1):
        digest.update(lines[i])
        out[digest.copy().hexdigest()] = (i, day)
    return out


def check_versions(R, name, versions, received, start, last):
    """With a growing file, the version of every night is the source up to the day before it, and nothing else."""
    if versions is None:
        return R.fail(name, "the data file grows, but the export has no data_versions table")
    stored = {r["forecast_date"]: r for r in versions.to_dict("records")}
    if len(stored) != len(versions):
        return R.fail(name, "data_versions has more than one row for a night")
    odd = [r["forecast_date"] for r in stored.values()
           if any(json.loads(r[k]) for k in ("late_days", "changed_days", "removed_days") if said(r[k]))]
    if odd:
        return R.fail(name, f"past days arrived late or changed (first on the night of {min(odd)}); the source given here "
                            "is one file, so it cannot show what the nights before that knew")
    nights = [str(d.date()) for d in pd.date_range(start, last)]
    extra = sorted(set(stored) - set(nights))
    if extra:
        return R.fail(name, f"{extra[0]}: a data version of a night outside the history")
    by_rows = {rows: (sha, day) for sha, (rows, day) in received.items()}
    listed = [day for _, day in received.values()]
    for night in nights:
        if night not in stored:
            return R.fail(name, f"{night}: no data version for this night")
        rows = sum(day < pd.Timestamp(night) for day in listed)
        sha, day = by_rows[rows]
        got = stored[night]
        for key, value in (("file_sha256", sha), ("row_count", rows), ("last_data_date", str(day.date()))):
            if got[key] != value:
                return R.fail(name, f"{night}: {key} stored {got[key]!r}, the source before that night gives {value!r}")
    R.note(name, f"{len(nights)} data versions equal the source before each night")


def check_release(R, runs, registry, names, data, state, cfg_files, source, commits, received=None, horizon_runs=()):
    """Every decision of the history must have its own Production run, and every such run a real, clean release.
    `registry` ({version: run ID}) says which training run made each version; a tag or a list in the store does not.

    The history (events) is the list of what must exist; a run that matches no event proves nothing.
    `received` (files_by_night) is given when the data file grows by a day per night: a run may then name any earlier
    state of the source, but never one that holds its own day or a later one.
    Returns the commits found.
    """
    name = CHECKS[16]
    fail = lambda text: R.fail(name, text)  # noqa: E731
    want = {"config_sha256": hashlib.sha256(cfg_files[0].read_bytes()).hexdigest(),
            "data_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    model = state["registered_model"]

    # 1. what the history says happened -> the run that recorded it
    used = {}
    by_id = {r["run_id"]: r for r in runs}

    def made_by(what, version, day, stored, fit_day=None):
        """The registry's own run for this version, after checking that it is a training run of that date."""
        rid = registry.get(version)
        if not rid:
            return fail(f"{what}: MLflow has no v{version} of {model}")
        r = by_id.get(rid)
        if r is None or r["experiment"] != names[0] or said(r).get("run_type") != "training":
            return fail(f"{what}: MLflow registered v{version} from run {rid[:8]}, which is not an active training run")
        recorded = said(r)
        if recorded["day"] != day:
            return fail(f"{what}: MLflow registered v{version} as of {recorded['day']}, the history says {day}")
        fit = recorded.get("fit_as_of", recorded.get("as_of", recorded["day"]))
        if fit_day is not None and fit != fit_day:
            return fail(f"{what}: MLflow trained v{version} as of {fit}, the history says {fit_day}")
        if stored and stored != rid:
            return fail(f"{what}: the store names run {str(stored)[:8]}, MLflow registered v{version} from run {rid[:8]}")
        return rid

    def said(r):
        """Read older histories too. Version is numeric on new runs, day is an ISO parameter."""
        values = {**r["tags"], **r["params"]}
        values.setdefault("run_type", values.get("origin"))
        values.setdefault("day", values.get("decision_date") or values.get("as_of") or values.get("simulated_date"))
        if "version" in r["metrics"]:
            values["model_version"] = str(r["metrics"]["version"]).removesuffix(".0")
        return values

    def find(what, experiment, need_hashes, metrics=(), run_id=None, **keys):
        found = [r for r in runs if r["experiment"] == experiment and run_id in (None, r["run_id"])
                 and all(said(r).get(k) == v for k, v in keys.items())]
        if not found:
            return fail(f"{what}: no matching run in {experiment}")
        off = [[k for k, v in metrics if not score_matches(r["metrics"].get(k), v, state)] for r in found]
        if all(off):  # one run must hold every score of the decision
            key = off[0][0]
            return fail(f"{what}: {key} is {dict(metrics)[key]} in the history, {found[0]['metrics'].get(key)} in MLflow")
        for r in found:
            used[r["run_id"]] = (what, r, need_hashes)

    def decision_scores(what, det, keys, required):
        """The scores to look up in MLflow. A decision that was taken on scores must have them."""
        for k in keys:
            if (required or det.get(k) is not None) and not finite(det.get(k)):
                fail(f"{what}: the history has no usable {k} (stored {det.get(k)!r})")
        return [(k, det[k]) for k in keys if finite(det.get(k))]

    for days, version, day, rid in horizon_runs:
        what = f"{day} training run of {model}-{days}d v{version}"
        if not rid:
            fail(f"{what}: version missing from the MLflow registry")
        else:
            find(what, names[4], True, run_id=rid, run_type="training", horizon_days=str(days), day=day)

    events = [dict(e, det=json_object(e["details"]) or {})
              for e in data["model_events"].to_dict("records")]
    find("initial validation", names[1], True, phase="initial_validation", registered_model=model)
    # A pool challenger can have been fitted at the previous calendar refit.
    trained = {str(state["initial_version"]): (state["ops_start"], state["ops_start"]),
               **{str(e["model_version"]): (e["date"], e["det"].get("as_of", e["date"]))
                  for e in events if e["event"] == "train"}}
    for version, (day, fit_day) in trained.items():
        what = f"{day} training run of v{version}"
        rid = made_by(what, version, day, state.get("runs", {}).get(version, {}).get("run_id"), fit_day)
        if rid:
            find(what, names[0], True, run_id=rid, run_type="training", model_version=version, day=day)
    for e in events:
        kind, day, version = e["event"], e["date"], str(e["model_version"])
        if kind in ("gate_pass", "gate_fail"):
            scores = decision_scores(f"{day} gate record", e["det"], ("candidate_pinball", "champion_pinball"), True)
            if any(r["experiment"] == names[1] and "day" in r["params"] and said(r)["day"] == day for r in runs):
                scores = [("pinball" if k == "candidate_pinball" else k, v) for k, v in scores]
                find(f"{day} gate evaluation", names[1], True, scores, phase="quality_gate", day=day,
                     outcome="passed" if kind == "gate_pass" else "failed", registered_model=model)
            else:
                find(f"{day} gate evaluation", names[1], True, phase="quality_gate", gate_outcome=kind, day=day)
                find(f"{day} gate record", names[2], False, scores, origin="committed_gate",
                     verdict=kind.removeprefix("gate_"), day=day)
        elif kind in ("promote", "reject", "shadow_abort", "rollback"):
            # An operator may stop a shadow before it has any score; the first champion never had a rival.
            required = kind in ("promote", "reject") and not is_initial_promotion(e, state)
            scores = decision_scores(f"{day} {kind} decision on v{version}", e["det"],
                                     ("challenger_pinball", "champion_pinball"), required)
            what = f"{day} {kind} decision on v{version}"
            if any(r["experiment"] == names[3] and "day" in r["params"] and r["tags"].get("decided_on") == day for r in runs):
                outcome = {"promote": "promoted", "reject": "rejected", "shadow_abort": f"stopped on {day}",
                           "rollback": f"v{version} back in service"}[kind]
                find(what, names[3], True, scores, run_type="decision", outcome=outcome,
                     decided_on=day, model_version=version, registered_model=model)
            else:
                find(what, names[2], False, scores, origin="shadow_decision", verdict=kind, day=day, model_version=version)

    for version, left in abandoned_versions(state)[0].items():  # what is wrong with the list itself: the replay says
        made_by(f"abandoned v{version}", version, left["as_of"], left["run_id"])

    # 2. what those runs say about the release that made them
    heads = {}
    for what, r, need_hashes in used.values():
        p, where = r["params"], f"{what} (run {r['run_id'][:8]})"
        head = p.get("git_head", "")
        if not re.fullmatch(r"[0-9a-f]{40}", head):
            fail(f"{where}: git_head {head!r} is not a full commit")
            continue
        heads.setdefault(head, said(r).get("day") or state["ops_start"])
        if p.get("git_dirty") != "false":
            fail(f"{where}: release {head[:12]} was not clean (git_dirty={p.get('git_dirty')!r})")
        for key, value in want.items():
            if key == "data_sha256" and received is not None and key in p:
                day = said(r).get("day") or p.get("simulated_date") or state["ops_start"]
                if p[key] not in received:
                    fail(f"{where}: data_sha256 {p[key][:12]} is not the source given here up to any day")
                elif received[p[key]][1] >= pd.Timestamp(day):
                    fail(f"{where}: used data up to {received[p[key]][1].date()}, which was not known before {day}")
            elif key in p and p[key] != value:
                fail(f"{where}: {key} {p[key][:12]} differs from the file given here, {value[:12]}")
            elif key not in p and need_hashes:
                fail(f"{where}: {key} was not recorded")

    # 3. the commits are real, hold these very files, and are the releases the store recorded
    releases = state.get("releases") or []
    if releases:
        both = hashlib.sha256(b"".join(f.read_bytes() for f in cfg_files[:2])).hexdigest()
        for rel in releases:
            if rel.get("dirty"):
                fail(f"recorded release {rel['commit'][:12]} was built from uncommitted changes")
            known = {want["data_sha256"]} if received is None else received
            if rel.get("config_bundle_sha256", rel.get("config_sha256")) != both or rel.get("data_sha256") not in known:
                fail(f"recorded release {rel['commit'][:12]}: configuration or data hash differs from the files given here")
        for head in sorted(set(heads) - {rel["commit"] for rel in releases}):
            fail(f"commit {head[:12]} made runs but is not a recorded release of this history")
    if commits.ready:
        for head in sorted(set(heads) | {rel["commit"] for rel in releases}):
            if not commits.exists(head):
                fail(f"commit {head[:12]} does not exist in the repository")
                continue
            for path in cfg_files:
                why = commits.differs(head, path)
                if why:
                    fail(why)
    else:
        R.skip(name, "no git repository here to look the commits up in; give --git-dir")
    if not releases:
        R.skip(name, "the store recorded no release to compare the runs with")
    text = f"{len(used)} runs cover {len(events)} events; {len(runs) - len(used)} other runs are not used as evidence"
    if len(heads) > 1:
        text += "; RELEASE CHANGED within the history: " + ", ".join(
            f"{h[:12]} from {d}" for h, d in sorted(heads.items(), key=lambda x: x[1]))
    elif heads:
        text += f"; one release {next(iter(heads))[:12]}, clean"
    R.note(name, text)
    return set(heads)


def checkout_head() -> tuple[str, bool]:
    """HEAD and dirty flag of the checkout this script sits in (same rule as the system: tracked files, listed paths)."""
    root = Path(__file__).resolve().parents[1]
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no", "--",
                                "src", "configs", "tools", "notebooks", "docker", "pyproject.toml",
                                "requirements.lock.txt"], capture_output=True, text=True).stdout.strip()
        return head, bool(dirty)
    except Exception:
        return "unknown", False


def read_export(path):
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    data = {}
    for t in ("forecasts", "actuals", "monitoring", "alerts", "incident_history", "model_events"):
        data[t] = pd.read_csv(io.BytesIO(z.read(f"{t}.csv")), dtype={"model_version": str}) if f"{t}.csv" in names else None
    if "night_runs.csv" in names:
        data["night_runs"] = pd.read_csv(io.BytesIO(z.read("night_runs.csv")), dtype=str)
    if "night_details.csv" in names:
        data["night_details"] = pd.read_csv(io.BytesIO(z.read("night_details.csv")), float_precision="round_trip")
    if "data_versions.csv" in names:
        data["data_versions"] = pd.read_csv(io.BytesIO(z.read("data_versions.csv")))
    state = json.loads(z.read("state.json"))
    manifest = json.loads(z.read("manifest.json"))
    raw = {n: z.read(n) for n in names}
    return data, state, manifest, raw


def manifest_hashes(manifest):
    """Accept {"files": {name: {"sha256":..,"rows":..}}} or parallel maps; return name -> (sha, rows)."""
    out = {}
    files = manifest.get("files", manifest.get("sha256", {}))
    rows = manifest.get("rows", manifest.get("row_counts", {}))
    for name, v in files.items():
        sha = v.get("sha256") if isinstance(v, dict) else v
        n = v.get("rows") if isinstance(v, dict) else None
        n = n if n is not None else rows.get(name, rows.get(name.removesuffix(".csv")))
        out[name] = (sha, n)
    return out


def ridge_fit(X, y, alpha):
    """Standardize on these rows (constant column: scale 1), then ridge with a free intercept."""
    mean, scale = X.mean(axis=0), X.std(axis=0)
    scale = np.where(scale > 10 * np.finfo(float).eps * np.maximum(np.abs(mean), 1e-300), scale, 1.0)
    Z = (X - mean) / scale
    w = np.linalg.solve(Z.T @ Z + alpha * np.eye(X.shape[1]), Z.T @ (y - y.mean()))
    return mean, scale, w, y.mean()


def ridge_point(model, X):
    mean, scale, w, intercept = model
    return (X - mean) / scale @ w + intercept


def ridge_quantiles(X, y, params, lookback, quantiles):
    """Ridge with alpha chosen on expanding time folds, plus quantiles of the last `lookback` training errors.

    Returns a function from feature rows to sorted, non-negative quantiles."""
    p = {"cv_splits": 5, "n_alphas": 31, "alpha_min": 0.001, "alpha_max": 100.0, **(params or {})}
    n = len(y)
    if X.shape[1] == 0:
        model = None
        fitted = np.full(n, y.mean())
    else:
        splits = min(int(p["cv_splits"]), max(2, n // 20))
        size = n // (splits + 1)
        alphas = np.geomspace(float(p["alpha_max"]), float(p["alpha_min"]), int(p["n_alphas"]))
        errors = np.zeros(len(alphas))
        for start in range(n - splits * size, n, size):
            for i, alpha in enumerate(alphas):
                part = ridge_fit(X[:start], y[:start], alpha)
                errors[i] += np.mean((y[start:start + size] - ridge_point(part, X[start:start + size])) ** 2) / splits
        model = ridge_fit(X, y, alphas[int(np.argmin(errors))])  # a tie goes to the strongest penalty
        fitted = ridge_point(model, X)
    offsets = np.quantile((y - fitted)[-int(lookback):], quantiles)

    def predict(rows):
        base = np.full(len(rows), y.mean()) if model is None else ridge_point(model, rows)
        return np.sort(np.clip(base[:, None] + offsets[None, :], 0.0, None), axis=1)

    return predict


def anchored(spec, X, y, base, quantiles):
    """A model that learns how far demand is from the usual level `base`, and adds that level again. Returns a function from
    rows, each with its level at the end, to sorted quantiles (`with_level`)."""
    from sklearn.linear_model import ElasticNet, Lasso, QuantileRegressor

    kind, p, off = spec["kind"], dict(spec.get("params") or {}), y - base
    if kind in ("ridge_resq", "lasso_resq", "elasticnet_resq"):
        if int(p["n_alphas"]) != 1 or p["alpha_min"] != p["alpha_max"]:
            raise ValueError("a penalty that still has to be searched")
        alpha = float(p["alpha_max"])
        if kind == "ridge_resq":
            model = ridge_fit(X, off, alpha)
            point = lambda rows: ridge_point(model, rows)  # noqa: E731
        else:
            mean, scale = X.mean(axis=0), X.std(axis=0)
            scale = np.where(scale > 10 * np.finfo(float).eps * np.maximum(np.abs(mean), 1e-300), scale, 1.0)
            line = (Lasso(alpha=alpha, max_iter=100_000) if kind == "lasso_resq" else ElasticNet(alpha=alpha, l1_ratio=float(p["l1_ratio"]), max_iter=100_000)).fit((X - mean) / scale, off)
            point = lambda rows: line.predict((rows - mean) / scale)  # noqa: E731
        lookback = spec.get("lookback_days")
        errors = off - point(X)
        offsets = np.quantile(errors if lookback is None else errors[-int(lookback):], quantiles)
        raw = lambda rows: point(rows)[:, None] + offsets[None, :]  # noqa: E731
    else:
        members = []
        for q in quantiles:
            if kind == "quantile_regression":
                mean, scale = X.mean(axis=0), X.std(axis=0)
                scale = np.where(scale > 10 * np.finfo(float).eps * np.maximum(np.abs(mean), 1e-300), scale, 1.0)
                one = QuantileRegressor(quantile=q, **{"alpha": 0.0, **p}).fit((X - mean) / scale, off)
                members.append(lambda rows, one=one, mean=mean, scale=scale: one.predict((rows - mean) / scale))
            elif kind == "gradient_boosting":
                from sklearn.ensemble import HistGradientBoostingRegressor

                members.append(HistGradientBoostingRegressor(**{**p, "loss": "quantile", "quantile": q}).fit(X, off).predict)
            elif kind == "lightgbm":
                from lightgbm import LGBMRegressor

                members.append(LGBMRegressor(**{"n_jobs": 1, "verbosity": -1, **p}, objective="quantile", alpha=q).fit(X, off).predict)
            else:
                from xgboost import XGBRegressor

                members.append(XGBRegressor(**{"n_jobs": 1, "tree_method": "hist", **p}, objective="reg:quantileerror", quantile_alpha=q).fit(X, off).predict)
        raw = lambda rows: np.column_stack([np.asarray(m(rows), dtype=float) for m in members])  # noqa: E731
    if kind == "xgboost":
        raw.boosters = [predict.__self__.get_booster() for predict in members]
    return with_level(raw)


def more_trees(spec, model, rows: pd.DataFrame, trees: int, quantiles):
    """Add trees on the newly labelled rows. If any quantile lacks a full new stage, the caller fits again."""
    kind, p = spec["kind"], spec.get("params") or {}
    leaf = {"lightgbm": p.get("min_child_samples", 20), "gradient_boosting": p.get("min_samples_leaf", 20),
            "xgboost": p.get("min_child_weight", 1)}[kind]
    if len(rows) < 2 * (leaf or 1):
        return None
    cols, old = model[0], model[1].raw
    X, off = rows[cols[:-1]].to_numpy(float), rows["y"].to_numpy(float) - rows[cols[-1]].to_numpy(float)
    if kind == "xgboost":
        from xgboost import XGBRegressor

        settings = {"n_jobs": 1, "tree_method": "hist", **p, "n_estimators": trees}
        models = [XGBRegressor(**settings, objective="reg:quantileerror", quantile_alpha=q).fit(X, off, xgb_model=b)
                  for q, b in zip(quantiles, old.boosters)]
        def raw(x):
            return np.column_stack([m.predict(x) for m in models]).astype(float)
        raw.boosters = [m.get_booster() for m in models]
        if any(b.num_boosted_rounds() - a.num_boosted_rounds() != trees for a, b in zip(old.boosters, raw.boosters)):
            return None
        return cols, with_level(raw)
    if kind == "gradient_boosting":
        from sklearn.ensemble import HistGradientBoostingRegressor

        residual = off[:, None] - old(X)
        stages = [HistGradientBoostingRegressor(**{**p, "loss": "quantile", "quantile": q, "max_iter": trees}).fit(X, residual[:, i])
                  for i, q in enumerate(quantiles)]
        if any(m.n_iter_ != trees for m in stages):
            return None
        return cols, with_level(lambda x: old(x) + np.column_stack([m.predict(x) for m in stages]))

    from lightgbm import LGBMRegressor

    settings, start = {"n_jobs": 1, "verbosity": -1, **(spec.get("params") or {}), "n_estimators": trees}, old(X)
    new = [LGBMRegressor(**settings, objective="quantile", alpha=q).fit(X, off, init_score=start[:, i]) for i, q in enumerate(quantiles)]
    if any(m.booster_.num_trees() != trees for m in new):
        return None
    return cols, with_level(lambda x: old(x) + np.column_stack([m.predict(x) for m in new]))


def with_level(raw):
    """From (rows that end with their usual level) to sorted quantiles, cut at 0 only at the end. `raw` stays at hand."""
    def predict(rows):
        return np.sort(np.clip(rows[:, -1][:, None] + raw(rows[:, :-1]), 0.0, None), axis=1)

    predict.raw = raw
    return predict


# ----------------------------------------------------------------------------------------------- refit models
class Refit:
    """Retrain models from raw data and recompute forecasts. Of the earlier design: gradient boosting quantile sets and ridge with
    residual quantiles. Of the pool: every kind that learns the distance from a usual level (`anchored`)."""

    def __init__(self, raw, pcfg, holidays, ops, imputed):
        from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: F401  (fail early if missing)

        self.raw, self.f_cfg, self.holidays, self.ops, self.imputed = raw, pcfg["features"], holidays, ops, imputed
        self.q = [float(x) for x in ops["quantiles"]]
        self.models: dict = {}
        self._frames: dict = {}

    def frame(self, upto):
        """Feature table from raw rows dated <= upto, with the next day as a row without label."""
        upto = pd.Timestamp(upto)
        if upto not in self._frames:
            y, exog, _ = make_series(self.raw, upto)
            y.loc[upto + pd.Timedelta(days=1)] = np.nan
            self._frames[upto] = build_features(y, exog, self.f_cfg, self.holidays)
            if len(self._frames) > 8:
                self._frames.pop(next(iter(self._frames)))
        return self._frames[upto]

    def supported(self, spec):
        if isinstance(spec, dict) and spec.get("target_anchor"):
            return spec.get("kind") in ("gradient_boosting", "ridge_resq", "lasso_resq", "elasticnet_resq", "quantile_regression", "lightgbm", "xgboost")
        return isinstance(spec, dict) and spec.get("kind") in ("gradient_boosting", "ridge_resq")

    def fit(self, spec, train: pd.DataFrame):
        from sklearn.ensemble import HistGradientBoostingRegressor

        cols = [c for c in train.columns if c != "y"] if spec.get("columns") is None else list(spec["columns"])
        if anchor := spec.get("target_anchor"):
            return [*cols, anchor], anchored(spec, train[cols].to_numpy(float), train["y"].to_numpy(float), train[anchor].to_numpy(float), self.q)
        if spec["kind"] == "ridge_resq":
            return cols, ridge_quantiles(train[cols].to_numpy(float), train["y"].to_numpy(float), spec.get("params"),
                                         spec.get("lookback_days", 365), self.q)
        members = []
        for q in self.q:
            params = {**(spec.get("params") or {}), "loss": "quantile", "quantile": q}
            members.append(HistGradientBoostingRegressor(**params).fit(train[cols], train["y"]))
        return cols, members

    @staticmethod
    def predict(model, frame: pd.DataFrame) -> np.ndarray:
        cols, members = model
        if callable(members):
            return members(frame[cols].to_numpy(float))
        out = np.column_stack([np.clip(m.predict(frame[cols]), 0, None) for m in members])
        return np.clip(np.sort(out, axis=1), 0, None)

    def train_rows(self, cutoff, memory=None):
        f = self.frame(pd.Timestamp(cutoff) - DAY)
        return known_rows(self.ops, f[~f.index.isin(self.imputed)], pd.Timestamp(cutoff), memory=memory)

    def model_for(self, version, spec, cutoff):
        if version not in self.models:
            self.models[version] = self.fit(spec, self.train_rows(cutoff, spec.get("learns_from")))
        return self.models[version]

    def predict_day(self, version, target):
        frame = self.frame(pd.Timestamp(target) - pd.Timedelta(days=1))
        return self.predict(self.models[version], frame.loc[[pd.Timestamp(target)]])[0]

    def backtest(self, spec, hist, start, refit_days, end=None, trees=None, days=1):
        """Rolling origin as documented in backtest.py: refit every refit_days on rows before the origin, or add `trees` to the model."""
        frame = hist if end is None else hist[hist.index <= pd.Timestamp(end)]
        dates = frame.index[frame.index >= pd.Timestamp(start)]
        step = pd.Timedelta(days=refit_days)
        observed = ~frame.index.isin(list(self.imputed))
        parts, before = [], None
        for origin in pd.date_range(dates[0], dates[-1], freq=step):
            block = dates[(dates >= origin) & (dates < origin + step)]
            if block.empty:
                continue
            known = known_rows(self.ops, frame[observed], origin, days, spec.get("learns_from"))
            model = (more_trees(spec, before[0], known[known.index > before[1]], trees, self.q) if trees and before else None) or self.fit(spec, known)
            before = model, origin - days * DAY
            parts.append(pd.DataFrame(self.predict(model, frame.loc[block]), index=block, columns=self.q))
        out = pd.concat(parts)
        out["y"] = frame.loc[out.index, "y"].to_numpy()
        return out[~out.index.isin(list(self.imputed))].dropna(subset=["y"])


# ----------------------------------------------------------------------------------------------- the replay
IDLE = {"shadow_days": math.inf, "trigger_rules": [], "schedule_days": None, "min_days_between": 0, "retry_while_open": False, "gate": {"tolerance": 0, "days": 0, "refit_days": 1}}
TIE = 400 * 40 * np.finfo(float).eps  # 400 days, 40 rounding steps a day: two losses closer than this share are a tie


def below(a, b) -> bool:
    return bool(a < b) and not math.isclose(a, b, rel_tol=TIE)


def known_rows(ops, rows, before, days=1, memory=None):
    """A label becomes available after the entire period, even for overlapping forecasts."""
    window = memory if memory is not None else (ops.get("policy") or {}).get("training_window", "all")
    first = None if window == "all" else before - window * DAY
    return rows.loc[first:before - days * DAY].dropna(subset=["y"])


def learned(rows):
    return hashlib.sha256("".join(f"{day:%Y%m%d}={float(y)!r};" for day, y in rows["y"].items()).encode()).hexdigest()


def compare_record(R, check, path, got, expected):
    """Check nested JSON records including their shape. Report the first different field."""
    if isinstance(expected, dict) and isinstance(got, dict) and got.keys() == expected.keys():
        for k, want in expected.items():
            compare_record(R, check, f"{path}.{k}", got[k], want)
    elif isinstance(expected, list) and isinstance(got, list) and len(got) == len(expected):
        for i, (a, b) in enumerate(zip(got, expected)):
            compare_record(R, check, f"{path}[{i}]", a, b)
    elif not (finite(got) and close(got, expected, REFIT_TOL) if isinstance(expected, float)
              else type(got) is type(expected) and got == expected):
        R.fail(CHECKS[check], f"{path}: stored {str(got)[:160]}, expected {str(expected)[:160]}")


def best_model(models, scores):
    lowest = min(scores.values())
    return next(m for m in models if not below(lowest, scores[m]))


def error_tests(errors, inputs, columns, T, threshold):
    """Test a persistent bias with all weekly sign flips, weekday effects with within-week permutations,
    and other effects by shifting the errors against the inputs by at least one week."""
    e = errors.to_numpy()
    weeks = e.reshape(-1, 7).mean(axis=1)
    flips = np.array(list(itertools.product([-1, 1], repeat=len(weeks))))
    p = {"level": float(np.mean(abs(flips @ weeks / len(weeks)) >= abs(weeks.mean()) - 1e-12))}
    rng = np.random.default_rng(T.toordinal())
    order = rng.random((499, len(weeks), 7)).argsort(axis=-1)
    shuffled = e.reshape(-1, 7)[np.arange(len(weeks))[:, None], order]
    shifted = np.stack([np.roll(e, k) for k in range(7, len(e) - 6)])

    def explained(features, samples):
        centered = samples - samples.mean(axis=1, keepdims=True)
        u, s, _ = np.linalg.svd(features - features.mean(axis=0), full_matrices=False)
        projection = centered @ u[:, s > max(1e-12, s[0]) * 1e-9]
        variance = np.sum(centered ** 2, axis=1)
        return np.divide(np.sum(projection ** 2, axis=1), variance, where=variance > 0, out=np.zeros(len(samples)))

    weekday = errors.index.day_of_week
    groups = {"weekday": [], "recent_demand": [c for c in columns if c.startswith(("dev_", "lag_", "roll_"))],
              "weather": [c for c in columns if c.startswith("exog_")]}
    for group, cols in groups.items():
        if group == "weekday":
            x, null = np.eye(7)[weekday], shuffled.reshape(499, -1)
        elif cols:
            x, null = inputs[cols].to_numpy(float), shifted
        else:
            continue
        r2 = explained(x, np.vstack([e, null]))
        p[group] = float(np.mean(r2 >= r2[0] - 1e-12))
    names = sorted((g for g in p if p[g] <= threshold), key=p.get)
    strongest = {}
    for group in names:
        if group == "level":
            strongest[group] = "level_up" if e.mean() > 0 else "level_down"
        elif group == "weekday":
            worst = (errors - errors.mean()).groupby(weekday).mean().abs().idxmax()
            strongest[group] = WEEKDAYS[worst].lower()
        else:
            strongest[group] = max(groups[group], key=lambda c: explained(inputs[[c]].to_numpy(float), e[None])[0])
    return dict(p=p, unexplained=names, strongest=strongest)


MISSES, RISE = "upper_misses", "error_rise"


def trigger(names):
    if not names:
        return "calendar"
    return "alert:" + MISSES if MISSES in names else "change:" + names[0]


def shown_loss(item, y, q):
    return pinball_day(y, item["shown"][0], item["raw"][1], item["shown"][1], q)


def on_time(row, state):
    if state.get("run_mode") != "live":
        return True
    if row is None:
        return False
    at = pd.to_datetime(getattr(row, "issued_at", None), utc=True, errors="coerce")
    return pd.notna(at) and at < pd.Timestamp(row.target_date, tz="Asia/Ho_Chi_Minh")


def with_memory(memory):
    return {} if memory is None else {"learns_from": memory}


def winner(trials):
    """The first tied candidate wins. Put the incumbent first when revisiting memory."""
    lowest = min(t["loss"] for t in trials)
    return next(t for t in trials if not below(lowest, t["loss"]))


class Replay:
    def __init__(self, R, data, state, ops, total, imputed, refit, public=False):
        self.public = public
        self.R, self.d, self.state, self.ops, self.total, self.imputed, self.rf = R, data, state, ops, total, imputed, refit
        self.q = [float(x) for x in ops["quantiles"]]
        self.policy = ops.get("policy")
        window = (self.policy or {}).get("training_window")
        self.options = window["any_of"] if isinstance(window, dict) else []
        # "never" freezes the initial choice and keeps the original per-model update policy (§3.6 control).
        self.reconsider = window["changes_after"] if self.options and window["changes_after"] != "never" else None
        # Steps 3 and 4 of the earlier design stay idle for a policy: `policy_night` checks its decisions.
        self.mon_cfg, self.rt = ops["monitoring"], IDLE if self.policy else ops["retraining"]
        self.start = pd.Timestamp(state["ops_start"])
        self.last = pd.Timestamp(state["last_run_day"])
        self.cal = ops.get("calibration")
        self.tol_gate = self.rt["gate"]["tolerance"]
        self.versions: dict = {}  # version -> dict(spec, cutoff)
        self.abandoned: list = []
        self.listed, self.list_problem = abandoned_versions(state)
        self.explained: set = set()  # listed versions that account for a gap in the numbering
        self.unusable: set = set()  # gates whose candidate_spec cannot be retrained
        self.compared = None  # the last comparison of a pool
        self.skipped_cal = 0
        self.checked_cal = 0
        self.frame = None
        self.rule = (self.policy or {}).get("life_cycle")
        self.scaled = bool(self.rule or (self.policy or {}).get("level"))
        self.life, self.summaries, self.rang, self.paused = None, {}, {}, set()
        self.done = []
        self.horizon_fits = {}

    def configure(self, frame, level):
        """Resolve the configuration independently, before replaying the first night."""
        p = self.policy
        # Roll from the first raw day. Trimming for lags first changes rounding and the exact training fingerprint.
        observed = self.total.mask(self.total.index.isin(self.imputed))
        self.frame = frame.assign(y=observed)
        self.level = level
        self.tables = {1: self.frame}
        for h in self.ops.get("horizons", {}).values():
            n = h["days"]
            self.tables[n] = self.frame.assign(y=observed.rolling(n).sum().shift(1 - n) / n)
        if (way := p.get("update")) and way["trees"] == "fine-tune":
            p["finetune"] = {m: way["trees_added"] for m, s in p["models"].items()
                             if s["kind"] in ("lightgbm", "gradient_boosting", "xgboost")}
        for key in ("starting_model", "starting_days", "training_window", "update", "level", "kind", "life_cycle", "cadence_days",
                    "shadow_days", "comparison_days", "recheck_days", "margin_percent"):
            if p.get(key) != self.state.get("policy", {}).get(key):
                self.R.fail(CHECKS[13], f"state.policy.{key} differs from configuration")

    def warm_errors(self, val):
        losses = [pinball_day(y, *v, self.q) for y, v in zip(val.y, val[self.q].to_numpy())]
        share = pd.Series(losses, index=val.index) / self.frame.loc[val.index, f"level_{self.level}"]
        n = self.mon_cfg["window_days"]
        limit = float(share.rolling(n).mean().max())
        if not math.isfinite(limit):
            self.R.fail(CHECKS[15], f"warm-up has no complete window of {n} scored periods")
        return float(share.mean()), limit

    def share(self, item, days=1):
        rows, t = self.tables[days], pd.Timestamp(item["first"])
        return pinball_day(rows.at[t, "y"], *item["raw"], self.q) / rows.at[t, f"level_{self.level}"]

    def compare_past(self, days, T, back, stored, check, memory):
        rows, models = self.tables[days], self.policy["models"]
        first = max(T - back * DAY, rows.y.first_valid_index() + (180 + days) * DAY)
        last = T - days * DAY
        on = rows.y.loc[first:last].dropna().index
        scores = {}
        if first > last - 27 * DAY or on.empty:
            self.R.fail(CHECKS[check], f"{T.date()}: insufficient history for a {days}-day comparison")
            return dict.fromkeys(models, 0.0), pd.DatetimeIndex([last])
        if self.rf:
            for m, spec in models.items():
                result = self.rf.backtest(dict(spec, **with_memory(memory)), rows, first, self.policy["cadence_days"], last, self.trees(m), days)
                scores[m] = float(np.mean([pinball_day(y * days, *(pred * days), self.q)
                                           for y, pred in zip(result.y, result[self.q].to_numpy())]))
        elif isinstance(stored, dict) and set(stored) == set(models) and all(map(finite, stored.values())):
            scores = stored
        else:
            self.R.fail(CHECKS[check], f"{T.date()}: invalid scores for {days} days")
            scores = dict.fromkeys(models, 0.0)
        return scores, on

    def starting_models(self):
        p, made = self.policy, self.state.get("starting_models") or {}
        if not isinstance(made, dict) or not all(isinstance(v, dict) for v in made.values()):
            self.R.fail(CHECKS[19], "invalid state.starting_models")
            made = {}
        asked = {"day": {"model": p.get("starting_model") or self.ops["model"]["name"], "days": 1},
                 **self.ops.get("horizons", {})}
        self.first = {}
        for name, h in asked.items():
            m, days = h["model"], h["days"]
            if m == "auto":
                if not self.rf:
                    self.R.skip(CHECKS[19], "run with --refit to reproduce pre-operation scores")
                record = made.get(name, {})
                by_memory = {}
                for memory in self.options or [None]:
                    stored = record.get("scores")
                    if self.options and not self.rf:
                        stored = {t.get("model"): t.get("loss") for t in record.get("tried") or []
                                  if isinstance(t, dict) and t.get("learns_from") == memory}
                    by_memory[memory], on = self.compare_past(days, self.start, p["starting_days"], stored, 19, memory)
                trials, best = [], {}
                for model in p["models"]:
                    candidates = [dict(model=model, learns_from=w, loss=losses[model]) for w, losses in by_memory.items()]
                    trials.extend(candidates)
                    best[model] = winner(candidates)
                scores = {k: t["loss"] for k, t in best.items()}
                m = best_model(p["models"], scores)
                self.first[name] = dict(model=m, chosen_by="system", scores=scores, compared=len(on),
                                        first_day=str(on[0].date()), last_day=str((on[-1] + (days - 1) * DAY).date()))
                if self.options:
                    self.first[name].update(learns_from=best[m]["learns_from"], tried=trials)
            else:
                self.first[name] = dict(model=m, chosen_by="configuration", **with_memory(self.options[0] if self.options else None))
        compare_record(self.R, 19, "state.starting_models", made, self.first)
        initial = [e["det"] for e in self.events if e["event"] == "train" and e["date"] == str(self.start.date())
                   and e["model_version"] == self.state["initial_version"]]
        chosen = self.first["day"]
        self.ops["model"] = dict(p["models"][chosen["model"]], **with_memory(chosen.get("learns_from")))
        if len(initial) != 1 or initial[0].get("reason") != "initial" or initial[0].get("model") != chosen["model"]:
            self.R.fail(CHECKS[19], "first train event missing or names another model")
        else:
            if self.options:
                compare_record(self.R, 19, "initial train.learns_from", initial[0].get("learns_from"), chosen["learns_from"])
                for cfg in self.state.get("configurations", []):
                    model = cfg.get("settings", {}).get("operations", {}).get("model")
                    if model:
                        compare_record(self.R, 19, "configuration.learns_from", model.get("learns_from"), chosen["learns_from"])
            compare_record(self.R, 19, "initial train.starting_model", initial[0].get("starting_model"), chosen)

    # -- helpers on the stored tables
    def index_tables(self):
        d = self.d
        self.fc = {(r.target_date, r.role): r for r in d["forecasts"].itertuples(index=False)}
        self.mon = {r["date"]: r for r in d["monitoring"].to_dict("records")}
        self.alerts: dict = {}
        for r in d["alerts"].to_dict("records"):
            self.alerts.setdefault(r["date"], []).append(r)
        self.inc = {r["forecast_date"]: r for r in d["incident_history"].to_dict("records")}
        ev = d["model_events"].copy()
        ev["rowid"] = range(1, len(ev) + 1)
        ev["det"] = [json_object(x) or {} for x in ev["details"]]
        self.events = ev.to_dict("records")
        for e in self.events:
            if json_object(e["details"]) is None and said(e["details"]):
                check = 9 if e["event"] in ("gate_pass", "gate_fail") else 10 if e["event"] in ("promote", "reject") else 11
                self.R.fail(CHECKS[check], f"{e['date']}: the details of {e['event']} are not a JSON object")
        self.by_date: dict = {}
        for e in self.events:
            self.by_date.setdefault(e["date"], []).append(e)

    def is_auto_gate(self, e):
        return e["event"] in ("gate_pass", "gate_fail") and str(e["det"].get("reason", "")).startswith(AUTO_REASONS)

    def run(self):
        R, st = self.R, self.state
        self.index_tables()
        if (self.policy or {}).get("starting_model") or self.ops.get("horizons"):
            self.starting_models()
        q, mon_cfg, rt = self.q, self.mon_cfg, self.rt
        window, psi_cfg = mon_cfg["window_days"], {**PSI, **{k: mon_cfg[k] for k in PSI if k in mon_cfg}}
        rules = {**mon_cfg["rules"], **st.get("rule_thresholds", {}),
                 "reference_score": st["reference_score"], "reference_coverage": st["reference_coverage"]}
        target_alpha = 1 - st["nominal_coverage"]

        init = st["initial_version"]
        self.versions[init] = dict(spec=self.ops["model"], cutoff=self.start, model=self.ops["model"].get("name"))
        for e in (x for x in self.by_date.get(str(self.start.date()), []) if x["event"] == "train" and str(x["model_version"]) == str(init)):
            if extra := [k for k in UPDATE if e["det"].get(k) is not None]:
                R.fail(CHECKS[9], f"{e['date']}: v{init} is the first fit, not an update, and says {', '.join(extra)}")
        champion, challenger = init, None
        trained_until, last_train, shadow_start = self.start, self.start, None
        pairs: list = []
        paused = False
        active: set = set()
        incidents: list = []
        last_psi, psi_date = None, None
        rows: list = []  # replayed monitoring rows (score, covered, served_covered, upper_miss)
        champion_epoch_cal = self.new_cal(init, "bootstrap")
        if self.scaled:
            self.reference, self.limit = st.get("reference_error"), st.get("error_limit")
            if self.rf:
                if not self.cal:
                    iv = self.ops["initial_validation"]
                    self.val = self.rf.backtest(self.ops["model"], self.frame, iv["start"], iv["refit_every_days"],
                                                iv["end"], self.trees(self.ops["model"]["name"]))
                self.reference, self.limit = self.warm_errors(self.val)
                compare_record(R, 15, "reference_error", st.get("reference_error"), self.reference)
                compare_record(R, 15, "error_limit", st.get("error_limit"), self.limit)
                if isinstance(mon_cfg["rules"].get("score_ratio_critical"), str):
                    rules["score_ratio_critical"] = self.limit / self.reference
            elif not all(finite(v) and v > 0 for v in (self.reference, self.limit)):
                R.fail(CHECKS[15], "missing or invalid reference_error or error_limit")
                self.reference = self.limit = 1.0
        cal = {"champion": champion_epoch_cal, "challenger": None}
        replayed_alerts, replayed_events_seen, scored = [], set(), set()

        for T in pd.date_range(self.start, self.last, freq="D"):
            ts = str(T.date())
            y_day = T - pd.Timedelta(days=1)
            yd = str(y_day.date())
            evs = self.by_date.get(ts, [])

            # ---- before the night: manual interventions written between nights
            faults = [e for e in evs if e["event"] == "shadow_abort" and e["det"].get("reason") == "no valid forecast"]
            pre = [e for e in evs if (e["event"] in ("rollback", "pause", "resume", "shadow_abort") and e not in faults)
                   or (e["event"] in ("gate_pass", "gate_fail") and not self.is_auto_gate(e))
                   or (e["event"] == "train" and not self.policy and "manual" == self.train_kind(e))]
            for e in pre:
                replayed_events_seen.add(e["rowid"])
                kind = e["event"]
                if kind == "pause":
                    if paused:
                        R.fail(CHECKS[11], f"{ts}: pause while automation was already paused")
                    paused = True
                elif kind == "resume":
                    if not paused:
                        R.fail(CHECKS[11], f"{ts}: resume while automation was not paused")
                    paused = False
                elif kind == "shadow_abort":
                    if challenger != e["model_version"]:
                        R.fail(CHECKS[11], f"{ts}: shadow_abort of v{e['model_version']} but the shadow was v{challenger}")
                    challenger, shadow_start, pairs, cal["challenger"] = None, None, [], None
                elif kind == "rollback":
                    prom = [x for x in self.events if x["event"] == "promote" and x["model_version"] == champion
                            and x["rowid"] < e["rowid"]]
                    expected = prom[-1]["det"].get("replaced") if prom else None
                    fitted = next((x["det"] for x in self.events if x["event"] == "train" and x["model_version"] == champion), {})
                    if self.policy and fitted.get("role") == "champion":  # a refit takes over without a promotion
                        expected = fitted.get("replaced")
                    if e["model_version"] != expected or e["det"].get("replaced") != champion:
                        R.fail(CHECKS[11], f"{ts}: rollback to v{e['model_version']} replacing v{e['det'].get('replaced')}; "
                               f"the history says v{champion} replaced v{expected}")
                    champion = e["model_version"]
                    if self.rule:
                        self.settle(T, champion)
                    trained_until = self.versions.get(champion, dict(cutoff=self.start))["cutoff"]
                    challenger, shadow_start, pairs, cal["challenger"] = None, None, [], None
                    paused = True
                    cal["champion"] = self.new_cal(champion, "rollback", T)
                    if "operator" not in e["det"] or not e["det"].get("reason"):
                        R.fail(CHECKS[11], f"{ts}: rollback without reason or operator")
                elif kind in ("gate_pass", "gate_fail"):
                    if challenger is not None:
                        R.fail(CHECKS[11], f"{ts}: manual proposal while v{challenger} was in shadow")
                    self.check_gate(e, T, champion, trained_until, manual=True)
                    if kind == "gate_pass":
                        tr = self.next_train(e)
                        if tr is None:
                            R.fail(CHECKS[9], f"{ts}: manual gate_pass without a train event")
                        else:
                            replayed_events_seen.add(tr["rowid"])
                            self.register_version(tr, e, T)
                            challenger, shadow_start, pairs = tr["model_version"], T, []
                            cal["challenger"] = self.new_cal(challenger, "gate", T, e)
            # ---- 1-2. yesterday's actual, monitoring, alerts
            new_incidents = []
            evaluated = False  # a fresh evaluation of yesterday's forecast happened tonight
            shadow_decided = False
            if y_day >= self.start and y_day not in self.imputed and (yd, "champion") in self.fc:
                f = self.fc[(yd, "champion")]
                y = float(self.total[y_day])
                score = pinball_day(y, f.lower, f.forecast, f.upper, q)
                cov = int(f.lower <= y <= f.upper)
                recent = rows[-(window - 1):] if window > 1 else []
                scores = [r["score"] for r in recent] + [score]
                covs = [r["covered"] for r in recent] + [cov]
                full = len(scores) >= window
                s_cov = s_roll = None
                if nn(f.served_lower) is not None:
                    s_cov = int(f.served_lower <= y <= f.served_upper)
                    sc = [r["served_covered"] for r in recent if r["served_covered"] is not None] + [s_cov]
                    s_roll = float(np.mean(sc)) if len(sc) >= window else None
                expected_row = dict(
                    model_version=f.model_version, lower=f.lower, forecast=f.forecast, upper=f.upper, actual=y,
                    abs_error=abs(f.forecast - y), score=score, covered=cov,
                    rolling_score=float(np.mean(scores)) if full else None,
                    rolling_coverage=float(np.mean(covs)) if full else None,
                    served_lower=nn(f.served_lower), served_upper=nn(f.served_upper), served_covered=s_cov,
                    served_rolling_coverage=s_roll)
                scored.add(yd)
                stored = self.mon.get(yd)
                if stored is None:
                    R.fail(CHECKS[4], f"{yd}: no monitoring row")
                else:
                    for k, v in expected_row.items():
                        got = nn(stored.get(k))
                        ok = (str(got) == str(v)) if k == "model_version" else close(got, v)
                        if not ok:
                            R.fail(CHECKS[4], f"{yd}: monitoring.{k} stored {got!r}, recomputed {v!r}")
                            break
                rows.append(dict(score=score, covered=cov, served_covered=s_cov,
                                 upper_miss=int(y > (f.served_upper if nn(f.served_upper) is not None else f.upper)),
                                 lower_miss=int(y < (f.served_lower if nn(f.served_lower) is not None else f.lower))))
                # shadow pair
                ch = self.fc.get((yd, "challenger"))
                if self.scaled and on_time(f, st):
                    bounds = [f.lower, f.upper] if not self.cal else [f.served_lower, f.served_upper]
                    self.done.append(dict(first=yd, version=f.model_version, raw=[f.lower, f.forecast, f.upper], shown=bounds))
                if challenger and ch is not None and ch.model_version == challenger and (
                        not self.rule or on_time(f, st)):
                    if self.rule and all(nn(r.served_lower) is not None for r in (f, ch)):
                        pairs.append(tuple(pinball_day(y, r.served_lower, r.forecast, r.served_upper, q) for r in (f, ch)))
                    else:
                        pairs.append((score, pinball_day(y, ch.lower, ch.forecast, ch.upper, q)))
                # calibration updates (only roles whose forecast came from the version now holding the role)
                if self.cal:
                    for role, version in (("champion", champion), ("challenger", challenger)):
                        row = self.fc.get((yd, role))
                        if row is None or nn(row.served_lower) is None or row.model_version != version or cal[role] is None:
                            continue
                        self.cal_add(cal[role], y, row, target_alpha)
                stats = dict(rolling_score=expected_row["rolling_score"], rolling_coverage=expected_row["rolling_coverage"],
                             psi_demand=None)
                if full and "upper_misses" in rules:
                    upper = f.served_upper if nn(f.served_upper) is not None else f.upper
                    stats["upper_misses"] = sum(r["upper_miss"] for r in recent) + int(y > upper)
                if full and rules.get("lower_misses") is not None:
                    lower = f.served_lower if nn(f.served_lower) is not None else f.lower
                    stats["lower_misses"] = sum(r["lower_miss"] for r in recent) + int(y < lower)
                if (T - self.start).days % psi_cfg["psi_every_days"] == 0 and full:
                    ref = self.total[self.total.index < trained_until].iloc[-psi_cfg["psi_reference_days"]:]
                    cur = self.total[self.total.index <= y_day].iloc[-psi_cfg["psi_window_days"]:]
                    stats["psi_demand"] = psi(ref.to_numpy(), cur.to_numpy(), psi_cfg["psi_bins"])
                    last_psi, psi_date = stats["psi_demand"], yd
                if self.scaled and full:
                    recent_days = self.done[-window:]
                    level = np.mean([self.frame.at[pd.Timestamp(d["first"]), f"level_{self.level}"] for d in recent_days]) if recent_days else 1
                    stats["rolling_score"] = float(np.mean([self.share(d) for d in recent_days]) * level) if len(recent_days) == window else None
                    rules["reference_score"] = self.reference * level
                fired = evaluate_rules(yd, stats, rules)
                checked = {"error_too_high", "coverage_too_low", "upper_misses", "lower_misses"} | (
                    {"demand_drift"} if stats["psi_demand"] is not None else set())
                now = {(a["rule"], a["level"]) for a in fired}
                rank = {"WARNING": 1, "CRITICAL": 2}
                prev = {r: max(rank[lv] for rr, lv in active if rr == r) for r, _ in active}
                emitted = [a for a in fired if rank[a["level"]] > prev.get(a["rule"], 0)]
                for a in emitted:
                    if a["rule"] not in prev:
                        new_incidents.append(a["rule"])
                evaluated = True
                active = {k for k in active if k[0] not in checked} | now
                first = {a["rule"]: a["first_seen"] for a in incidents}
                incidents = [a for a in incidents if a["rule"] not in checked] + [
                    {"rule": a["rule"], "level": a["level"], "value": a["value"], "threshold": a["threshold"],
                     "first_seen": first.get(a["rule"], yd), "last_checked": yd} for a in fired]
                self.compare_alerts(yd, emitted)
                replayed_alerts += [(a["date"], a["rule"], a["level"]) for a in emitted]

            if self.public and self.policy:
                # Confirmations use whole units at entry, but the event preserves the original total.
                confirmations = [e for e in evs if e["event"] == "value_confirmed"]
                replayed_events_seen.update(e["rowid"] for e in confirmations)
                expected = []
                if self.policy.get("level") in ("S1", "S2", "B", "C"):
                    ratio = self.policy["extreme_value_ratio"]
                    value, prior = float(self.total[y_day]), float(self.frame.at[y_day, f"level_{self.level}"])
                    if value == 0 or value < prior / ratio or value > prior * ratio:
                        expected.append(dict(day=yd, value=value, level=prior, ratio=ratio))
                got = [{k: e["det"].get(k) for k in ("day", "value", "level", "ratio")} for e in confirmations]
                compare_record(R, 11, f"{ts}: confirmations", got, expected)
            elif self.policy:
                for e in evs:
                    if e["event"] in ("value_confirmed", "weather_filled"):
                        replayed_events_seen.add(e["rowid"])
                        if e["event"] == "value_confirmed":
                            day, value = pd.Timestamp(e["det"]["day"]), e["det"]["value"]
                            if (value is None) != (day in self.imputed) or (value is not None and not close(value, self.total[day])):
                                R.fail(CHECKS[11], f"{ts}: confirmed {value} for {day.date()} differs from the source")
            if self.policy and not paused and self.policy.get("kind") not in ("once", "checked", "adjusted"):
                champion, challenger, trained_until, shadow_start, pairs = self.policy_night(
                    T, evs, champion, challenger, trained_until, shadow_start, pairs, cal, incidents, replayed_events_seen)
                last_train = trained_until
            # ---- 3. end of shadow
            if not paused and challenger and pairs and len(pairs) >= rt["shadow_days"]:
                cs, hs = float(np.mean([p[0] for p in pairs])), float(np.mean([p[1] for p in pairs]))
                promote = hs <= cs
                kind = "promote" if promote else "reject"
                dec = [e for e in evs if e["event"] in ("promote", "reject") and e["model_version"] == challenger]
                if not dec:
                    R.fail(CHECKS[10], f"{ts}: the shadow of v{challenger} reached {len(pairs)} days "
                           f"(challenger {hs:.3f} vs champion {cs:.3f}) and no decision was recorded")
                else:
                    e = dec[0]
                    replayed_events_seen.add(e["rowid"])
                    d = e["det"]
                    if e["event"] != kind:
                        R.fail(CHECKS[10], f"{ts}: v{challenger} recorded as {e['event']}; shadow scores "
                               f"challenger {hs:.4f} vs champion {cs:.4f} give {kind}")
                    for key, val in (("champion_pinball", cs), ("challenger_pinball", hs)):
                        if not score_matches(d.get(key), val, st):
                            R.fail(CHECKS[10], f"{ts}: {key} stored {d.get(key)}, recomputed {val:.10g}")
                    if d.get("shadow_days") != len(pairs):
                        R.fail(CHECKS[10], f"{ts}: shadow_days stored {d.get('shadow_days')}, counted {len(pairs)}")
                    if d.get("shadow_start") != str(shadow_start.date()) or d.get("shadow_end") != yd:
                        R.fail(CHECKS[10], f"{ts}: shadow window stored {d.get('shadow_start')}..{d.get('shadow_end')}, "
                               f"replayed {shadow_start.date()}..{yd}")
                    if promote and d.get("replaced") != champion:
                        R.fail(CHECKS[10], f"{ts}: promote replaced v{d.get('replaced')}, champion was v{champion}")
                if promote:
                    champion, trained_until = challenger, shadow_start
                    cal["champion"] = cal["challenger"]
                cal["challenger"] = None
                challenger, shadow_start, pairs = None, None, []
                shadow_decided = True
            else:
                stray = [e for e in evs if e["event"] in ("promote", "reject") and not is_initial_promotion(e, st)
                         and e["rowid"] not in replayed_events_seen]
                for e in stray:
                    why = "automation was paused" if paused else "no shadow had reached the required days"
                    R.fail(CHECKS[10], f"{ts}: {e['event']} of v{e['model_version']} recorded but {why} "
                           f"({len(pairs)}/{rt['shadow_days']} paired days)")
                    replayed_events_seen.add(e["rowid"])

            # ---- 4. retraining decision
            since = (T - last_train).days
            triggered = sorted({r for r in new_incidents if r in rt["trigger_rules"]})
            reason = ("schedule" if rt["schedule_days"] is not None and since >= rt["schedule_days"] else
                      ("alert:" + ",".join(triggered) if triggered and since >= rt["min_days_between"] else None))
            retry = False
            if (reason is None and rt.get("retry_while_open", False) and evaluated and not shadow_decided
                    and challenger is None and not paused and since >= rt["min_days_between"]):
                open_rules = sorted({r for r, _ in active if r in rt["trigger_rules"]})
                if open_rules:
                    reason, retry = "alert:" + ",".join(open_rules), True
            gates = [e for e in evs if self.is_auto_gate(e)]
            if reason and challenger is None and not paused:
                if not gates:
                    R.fail(CHECKS[8], f"{ts}: expected a gate ({reason}, {since} days since the last training) "
                           "and none was recorded")
                else:
                    g = gates[0]
                    replayed_events_seen.add(g["rowid"])
                    if g["det"].get("reason") != reason:
                        R.fail(CHECKS[8], f"{ts}: gate reason {g['det'].get('reason')!r}, expected {reason!r}")
                    if rt.get("retry_while_open", False) and g["det"].get("retry") is not retry:
                        R.fail(CHECKS[8], f"{ts}: gate retry flag {g['det'].get('retry')!r}, expected {retry}")
                    self.check_gate(g, T, champion, trained_until, manual=False)
                    last_train = T
                    if g["event"] == "gate_pass":
                        tr = self.next_train(g)
                        if tr is None:
                            R.fail(CHECKS[9], f"{ts}: gate_pass without a train event")
                        else:
                            replayed_events_seen.add(tr["rowid"])
                            self.register_version(tr, g, T)
                            challenger, shadow_start, pairs = tr["model_version"], T, []
                            cal["challenger"] = self.new_cal(challenger, "gate", T, g)
            else:
                for g in gates:
                    if g["rowid"] in replayed_events_seen:
                        continue
                    why = ("automation was paused" if paused else
                           f"v{challenger} was in shadow" if challenger else
                           f"no trigger ({since} days since the last training, new incidents {sorted(new_incidents)})")
                    R.fail(CHECKS[8], f"{ts}: gate ({g['det'].get('reason')}) recorded but {why}")
                    replayed_events_seen.add(g["rowid"])
                    last_train = T
                    if g["event"] == "gate_pass":
                        tr = self.next_train(g)
                        if tr:
                            replayed_events_seen.add(tr["rowid"])
                            self.register_version(tr, g, T)
                            if challenger is None:
                                challenger, shadow_start, pairs = tr["model_version"], T, []
                                cal["challenger"] = self.new_cal(challenger, "gate", T, g)

            if paused:
                self.paused.add(T)
            for e in faults:
                replayed_events_seen.add(e["rowid"])
                d = e["det"]
                if not challenger or e["model_version"] != challenger or d.get("shadow_days") != len(pairs) or not said(d.get("fault")) or d.get("decision") != "end the trial":
                    R.fail(CHECKS[10], f"{ts}: invalid trial failure for v{e['model_version']}")
                R.skip(CHECKS[10], f"{ts}: the failed prediction was not stored, only the abort and its timing can be checked")
                challenger, shadow_start, pairs, cal["challenger"] = None, None, [], None
            if self.life and self.life.get("now"):
                life = self.life
                if not challenger:
                    life["now"]["trial"] = None
                summary = {k: life["now"][k] for k in ("still_open", "alert", "trial", "again") if life["now"].get(k)}
                if life.get("watch"):
                    summary["watch"] = life["watch"]
                if life["looks"]:
                    last = life["looks"][-1]
                    summary["look"] = {k: last[k] for k in ("date", "unexplained", "strongest", "risen") if k in last}
                self.summaries[T] = summary
            # ---- 5. forecasts for T
            for role, version in (("champion", champion), ("challenger", challenger)):
                row = self.fc.get((ts, role))
                if version and row is None:
                    R.fail(CHECKS[2], f"{ts}: no {role} forecast (v{version} expected)")
                elif not version and row is not None:
                    R.fail(CHECKS[12], f"{ts}: a {role} forecast of v{row.model_version} outside any shadow")
                elif version and row.model_version != version:
                    R.fail(CHECKS[12], f"{ts}: {role} forecast from v{row.model_version}, replay expects v{version}")
                elif version and self.scaled and not self.cal and any(nn(x) is not None for x in (row.served_lower, row.served_upper)):
                    R.fail(CHECKS[5], f"{ts}: the configured level serves raw intervals only")
                elif version and self.cal and cal[role] is not None:
                    self.check_served(row, cal[role], ts, role)
            inc = self.inc.get(ts)
            if inc is None:
                R.fail(CHECKS[7], f"{ts}: no incident_history row")
            else:
                stored = json.loads(inc["incidents"]) if isinstance(inc["incidents"], str) else []
                if not self.same_incidents(stored, incidents) or not close(nn(inc["psi_demand"]), last_psi) \
                        or nn(inc["psi_checked_date"]) != psi_date:
                    R.fail(CHECKS[7], f"{ts}: incident_history stored {stored} psi {nn(inc['psi_demand'])} on "
                           f"{nn(inc['psi_checked_date'])}; replay {incidents} psi {last_psi} on {psi_date}")

        # ---- anything stored that the replay never reached
        for day, count in sorted(Counter(self.d["monitoring"]["date"]).items()):
            if day not in scored:
                R.fail(CHECKS[4], f"{day}: a monitoring row for a day that was not scored")
            elif count > 1:
                R.fail(CHECKS[4], f"{day}: {count} monitoring rows")
        for e in self.events:
            if self.scaled and e["event"] == "train" and e["rowid"] not in replayed_events_seen and (
                    e["model_version"] != init or e["date"] != str(self.start.date())):
                R.fail(CHECKS[8], f"{e['date']}: unexplained training of v{e['model_version']}")
            if self.frame is not None and e["event"] == "train" and e["model_version"] not in self.versions:
                R.fail(CHECKS[8], f"{e['date']}: unrequested training of v{e['model_version']}")
            if e["rowid"] not in replayed_events_seen and e["event"] != "train" and not is_initial_promotion(e, st):
                R.fail(CHECKS[11], f"{e['date']}: event {e['event']} v{e['model_version']} not explained by the replay")
        if self.list_problem:
            R.fail(CHECKS[12], self.list_problem)
        for v in sorted(set(self.listed) - self.explained, key=int):
            R.fail(CHECKS[12], f"v{v} is listed as abandoned on {self.listed[v]['as_of']}, but no gap in the numbering needs it")
        stored_alerts = [(a["date"], a["rule"], a["level"]) for a in self.d["alerts"].to_dict("records")]
        if sorted(stored_alerts) != sorted(replayed_alerts):
            extra = sorted((Counter(stored_alerts) - Counter(replayed_alerts)).elements())
            missing = sorted((Counter(replayed_alerts) - Counter(stored_alerts)).elements())
            if extra:
                R.fail(CHECKS[6], f"extra alert stored: {extra[0]}")
            if missing:
                R.fail(CHECKS[6], f"missing alert: {missing[0]}")
        self.final = dict(champion=champion, challenger=challenger, trained_until=str(trained_until.date()),
                          last_train=str(last_train.date()), shadow_start=str(shadow_start.date()) if shadow_start is not None else None,
                          paused=paused, active=sorted([list(x) for x in active]), psi=last_psi, psi_date=psi_date,
                          incidents=incidents, shadow_pairs=pairs, cal=cal)
        return self

    def update_choices(self, rows, days, spec, memory, test, tuned):
        """Compare fresh fits on disjoint blocks, then compare methods on the final block alone."""
        n = len(test)
        periods = rows.loc[:test.index[-1]].dropna(subset=["y"]).tail(self.reconsider)
        evidence, selected = {}, memory
        if len(periods) == self.reconsider and len(known_rows(self.ops, rows, periods.index[0], days, "all")) >= 180:
            memories, last = [], {}
            for option in self.options:
                losses = []
                for i in range(0, len(periods), n):
                    block = periods.iloc[i:i + n]
                    train = known_rows(self.ops, rows, block.index[0], days, option)
                    fit = self.rf.fit(spec, train)
                    pred = self.rf.predict(fit, block)
                    losses.extend(pinball_day(y, *r, self.q) for y, r in zip(block.y, pred))
                last[option] = pred
                memories.append(dict(learns_from=option, loss=float(np.mean(losses)) if np.isfinite(losses).all() else None))
            evidence["memories"] = memories
            valid = [t for t in memories if t["loss"] is not None]
            if any(t["learns_from"] == memory for t in valid):
                selected = winner(sorted(valid, key=lambda x: x["learns_from"] != memory))["learns_from"]
            fresh = last[selected]
        else:
            train = known_rows(self.ops, rows, test.index[0], days, memory)
            fresh = self.rf.predict(self.rf.fit(spec, train), test)
        candidates = []
        if tuned is not None:
            candidates.append((dict(update="fine-tuned"), self.rf.predict(tuned, test)))
        candidates.append((dict(update="fitted again", learns_from=selected), fresh))
        tried = [dict(method, loss=float(np.mean([pinball_day(y, *r, self.q) for y, r in zip(test.y, pred)])))
                 for method, pred in candidates if np.isfinite(pred).all() and (np.diff(pred, axis=1) >= 0).all()]
        if not tried:
            return None, evidence
        chosen = winner(tried).copy()
        loss = chosen.pop("loss")
        return loss, dict(evidence, tried=tried, chosen=chosen)

    def holdout(self, T, days, model, since, old, recorded, memory=None):
        """The gate needs n finished labels and new training rows strictly before their first forecast."""
        rows = self.tables[days]
        n = self.rule["periods"]
        # A gate predicts both sides afresh, so a finished label needs no historical issue.
        test = rows.loc[:T - days * DAY].dropna(subset=["y"]).tail(n)
        if len(test) < n or test.index[0] < since:
            return None, {}
        train = known_rows(self.ops, rows, test.index[0], days, memory)
        fresh = train[train.index > since - days * DAY]
        if len(fresh) < self.rule["new_days"]:
            return None, {}
        evidence = dict(holdout_from=str(test.index[0].date()), holdout_until=str((test.index[-1] + (days - 1) * DAY).date()),
                        holdout_days=n)
        if old is not None:
            spec, trees = self.policy["models"][model], self.trees(model)
            tuned = more_trees(spec, old, fresh, trees, self.q) if trees else None
            if self.reconsider:
                new, choices = self.update_choices(rows, days, spec, memory, test, tuned)
                evidence.update(choices)
                if new is None:
                    return False, dict(evidence, why="the update gives no valid forecast")
            else:
                pred = self.rf.predict(tuned or self.rf.fit(spec, train), test)
                if not np.isfinite(pred).all() or (np.diff(pred, axis=1) < 0).any():
                    return False, dict(evidence, why="the update gives no valid forecast")
                new = float(np.mean([pinball_day(y, *r, self.q) for y, r in zip(test.y, pred)]))
            used = float(np.mean([pinball_day(y, *r, self.q) for y, r in zip(test.y, self.rf.predict(old, test))]))
        elif recorded.get("why") == "the update gives no valid forecast":
            return False, dict(evidence, why=recorded["why"])
        else:
            if self.reconsider:
                evidence.update({k: recorded[k] for k in ("memories", "tried", "chosen") if k in recorded})
            new, used = recorded.get("new_loss"), recorded.get("loss_in_use")
            if not all(finite(v) and v >= 0 for v in (new, used)):
                self.R.fail(CHECKS[21], f"{T.date()}: no usable holdout losses for {days} days")
                return False, evidence
        return below(new, used), dict(evidence, new_loss=new, loss_in_use=used)

    def comparison(self, days, active, window, memory, recorded=None):
        """Use the actual issued bounds of the active version. Rebuild each rival with its own past errors."""
        rows, models = self.tables[days], self.policy["models"]
        dates = pd.DatetimeIndex([item["first"] for item in window])
        scores = {active: float(np.mean([shown_loss(item, rows.at[t, "y"], self.q) for t, item in zip(dates, window)]))}
        seeds = {}
        back = self.cal["window_days"] if days == 1 else 365
        earliest = rows.y.first_valid_index() + (180 + days) * DAY
        past = rows.y.loc[earliest:dates[0] - days * DAY].dropna().tail(back)
        start = past.index[0] if len(past) else min(earliest, dates[0])
        labels = rows.y.loc[start:dates[-1]].dropna()
        # Count cadence backwards from the first compared date. No rival inherits a fitted model.
        blocks = (dates[0] - labels.index).days
        step = self.policy["cadence_days"]
        origins = [max(earliest, dates[0] - math.ceil(d / step) * step * DAY) if d > 0 else dates[0] for d in blocks]

        def rival(spec, option):
            parts = []
            for origin, group in labels.groupby(origins):
                model = self.rf.fit(spec, known_rows(self.ops, rows, origin, days, option))
                parts.append(self.rf.predict(model, rows.loc[group.index]))
            raw = pd.DataFrame(np.vstack(parts), index=labels.index)
            errors = np.maximum(raw[0] - labels, labels - raw[2])
            losses = []
            for t in dates:
                lo, mid, hi = raw.loc[t]
                past = errors.loc[:t - days * DAY].tail(back)
                q = conformal_q(past, self.q[0] + 1 - self.q[-1])
                lo, hi = serve(lo, mid, hi, q)
                losses.append(pinball_day(labels[t], lo, mid, hi, self.q))
            return float(np.mean(losses)), errors.tail(back).tolist()

        trials, choices = [], {}
        for name, spec in models.items():
            if name == active:
                continue
            options = self.options if self.reconsider else [memory]
            for option in options:
                if self.rf:
                    score, seeds[name, option] = rival(spec, option)
                else:
                    stored = recorded.get("scores")
                    score = stored.get(name) if isinstance(stored, dict) else None
                    if self.reconsider:
                        score = next((t.get("loss") for t in recorded.get("tried", []) if isinstance(t, dict)
                                      and t.get("model") == name and t.get("learns_from") == option), None)
                    if not finite(score) or score < 0:
                        self.R.fail(CHECKS[9], f"{dates[0].date()}: missing or invalid comparison score for {name}")
                        score = 0.0
                trials.append(dict(model=name, learns_from=option, loss=score))
            choice = winner(trials[-len(options):])
            scores[name], choices[name] = choice["loss"], choice["learns_from"]
        if self.rf:
            self.rf_gates = getattr(self, "rf_gates", 0) + 1
        others = {m: scores[m] for m in models if m != active}
        best = best_model(others, others)
        result = dict(scores=scores, first_day=str(dates[0].date()), last_day=str((dates[-1] + (days - 1) * DAY).date()))
        if self.reconsider:
            result["tried"] = trials
        return result, best if below(scores[best], scores[active]) else None, seeds.get((best, choices[best])), choices[best]

    def settle(self, T, version):
        if self.life is None:
            start = str(self.start.date())
            self.life = dict(version=self.state["initial_version"], in_use_since=start, calendar_done=start, last={}, looks=[])
        if version != self.life["version"]:
            self.life.update(version=version, in_use_since=str(T.date()), watch=None)

    def signals(self, T, champion):
        rule, life, n = self.rule["signals"], self.life, self.rule["periods"]
        looks, recent = life["looks"], self.done[-n:]
        misses = sum(int(self.total[pd.Timestamp(d["first"])] > d["shown"][1]) for d in recent if d["version"] == champion)
        opened = [MISSES] if misses >= self.mon_cfg["rules"][MISSES] else []
        step = rule["every_days"]
        weekly = T > self.start and (T - self.start).days % step == 0
        detail = dict(misses=misses)
        if weekly:
            prior = looks[-1] if looks and looks[-1]["date"] == str((T - step * DAY).date()) else {}
            look = dict(date=str(T.date()), version=champion, unexplained=[])
            if len(recent) == n and all(d["version"] == champion for d in recent):
                mean = float(np.mean([self.share(d) for d in recent]))
                look.update(error_ratio=mean / self.limit, risen=mean > self.limit)
            length = rule["depends"]["window_days"]
            dates = pd.date_range(end=T - DAY, periods=length)
            frame = self.frame.reindex(dates)
            forecasts = {pd.Timestamp(d["first"]): d["raw"][1] for d in self.done[-length:]}
            errors = (frame.y - pd.Series(forecasts, index=dates, dtype=float)) / frame[f"level_{self.level}"]
            if errors.isna().sum() <= length // 28:
                cols = self.versions[champion]["spec"].get("columns") or list(frame.columns)
                look.update(error_tests(errors.fillna(0), frame.ffill().bfill(), cols, T, rule["depends"]["p"]))
            look["open"] = [g for g in look["unexplained"] if g in prior.get("unexplained", [])]
            if prior.get("risen") and look.get("risen"):
                look["open"].append(RISE)
            opened.extend(look["open"])
            looks.append(look)
            del looks[:-60]
            detail.update({k: look[k] for k in ("error_ratio", "p") if k in look})
        still = opened if weekly or not looks or looks[-1]["version"] != champion else opened + looks[-1]["open"]
        total = sum(self.total[pd.Timestamp(d["first"])] > d["shown"][1] for d in recent)
        life["now"] = dict(date=str(T.date()), open=opened, still_open=still, alert=bool(total >= self.mon_cfg["rules"][MISSES]))
        eligible = [g for g in opened if self.available(g) <= T]
        for g in eligible:
            if g not in (MISSES, RISE):
                detail["feature"] = looks[-1]["strongest"][g]
                break
        return eligible, detail

    def available(self, signal):
        rule, last = self.rule["signals"], self.life["last"]
        rests = ["misses"] if signal == MISSES else ["action"] if signal == RISE else ["action", "depends"]
        first = self.start
        for key in rests:
            if key in last:
                length = (rule["depends"] if key == "depends" else rule)["rest_days"]
                first = max(first, pd.Timestamp(last[key]) + length * DAY)
        return first

    def progress(self, T, champion, challenger, shadow_start, pairs):
        now = self.life["now"]
        now["trial"] = dict(model=self.versions[challenger]["model"], since=str(shadow_start.date()), nights=len(pairs)) if challenger else None
        now["again"] = None
        if challenger or self.life.get("watch") or not now["still_open"]:
            return
        step = self.rule["signals"]["every_days"]
        possible = []
        for signal in now["still_open"]:
            first = max(T + DAY, self.start + self.rule["periods"] * DAY, self.available(signal))
            if signal != MISSES:
                gate = self.versions[champion]["cutoff"] + (self.rule["periods"] + self.rule["new_days"]) * DAY
                first = max(first, gate)
                first += (-(first - self.start).days % step) * DAY
            possible.append(first)
        now["again"] = str(min(possible).date())

    def act(self, T, champion, challenger, evs, seen, cal):
        """Replay a signal, watch or calendar request. Only an action rings the longer horizons."""
        life, n, ts = self.life, self.rule["periods"], str(T.date())
        active = self.versions[champion]
        model = active["model"]
        memory = active["spec"].get("learns_from")
        names, detail = self.signals(T, champion) if "signals" in self.rule else ([], {})
        if challenger:
            return
        why, notify = None, True
        if watch := life.get("watch"):
            mine = [d for d in self.done if d["version"] == champion][:n]
            if MISSES in life["now"]["open"]:
                why, names = "still_wrong", [MISSES]
            elif len(mine) < n:
                return
            elif np.mean([self.share(d) for d in mine]) > self.limit:
                why, names, notify = "still_wrong", watch["signals"], False
            life["watch"] = None

        previous = max((e["rowid"] for e in evs if e["event"] in ("promote", "reject") and e["rowid"] in seen), default=0)

        def event(kind, check, version=None, role=None):
            nonlocal previous
            found = [e for e in evs if e["event"] == kind and (not role or e["det"].get("role") == role)]
            if len(found) != 1 or (version and found[0]["model_version"] != version):
                self.R.fail(CHECKS[check], f"{ts}: expected one {kind} for {version or role}")
            if found:
                if found[0]["rowid"] <= previous:
                    self.R.fail(CHECKS[check], f"{ts}: {kind} recorded out of order")
                previous = found[0]["rowid"]
                seen.add(previous)
                return found[0]

        def ring():
            if notify:  # a high mean closes the original request, only a fresh V rings again
                self.rang[T] = names
            life["last"]["action"] = ts
            if any(g not in (MISSES, RISE) for g in names):
                life["last"]["depends"] = ts

        if not why:
            if len(self.done) < n:
                names = []
            due = str(self.calendar_day(T).date())
            if not names:
                if due <= life["calendar_done"]:
                    return
                if due <= life["in_use_since"]:
                    life["calendar_done"] = due
                    return
            recorded = next((e["det"] for e in evs if e["event"] == "update_refused" or
                             (e["event"] == "train" and e["det"].get("role") == "champion")), {})
            passed, evidence = self.holdout(T, 1, model, active["cutoff"], self.model(champion), recorded, memory)
            if passed is None:
                if MISSES not in names:
                    return
                why, names = "cannot_judge", [MISSES]
                ring()
            else:
                life["calendar_done"] = due
                if names:
                    ring()
                    signal = event("signal", 20, champion)
                    if signal:
                        compare_record(self.R, 20, ts + " signal", signal["det"], dict(signals=names, decision="update first", **detail))
                evidence.update(reason=trigger(names), model=model)
                if passed:
                    train = event("train", 21, role="champion")
                    if not train:
                        return
                    v = train["model_version"]
                    evidence.update(as_of=ts, replaced=champion, why=None)
                    compare_record(self.R, 21, ts + " update", {k: train["det"].get(k) for k in evidence}, evidence)
                    chosen = evidence.get("chosen", {})
                    if self.check_refit(train, T, champion, evs, seen, chosen.get("learns_from", memory), chosen.get("update")):
                        self.settle(T, v)
                        if names:
                            life["watch"] = dict(version=v, since=ts, signals=names)
                        return "champion", v
                else:
                    refused = event("update_refused", 21, champion)
                    if refused:
                        compare_record(self.R, 21, ts + " refusal", refused["det"], dict(evidence, decision="keep the version in use"))
                if not names:
                    return
                why = "update_refused"
        else:
            ring()

        if len(self.done) < n:
            self.R.fail(CHECKS[8], f"{ts}: fewer than {n} scored forecasts for a comparison")
            return
        self.compared, life["watch"] = T, None
        if MISSES in names:
            life["last"]["misses"] = ts
        comp = event("comparison", 8, champion)
        if not comp:
            return
        evidence, best, seed, selected = self.comparison(1, model, self.done[-n:], memory, comp["det"])
        evidence.update(opened_by=why, signals=names, active_model=model, compared_on="shown interval")
        want = dict(evidence, model=model, decision=f"propose {best}" if best else "no better model")
        compare_record(self.R, 8, ts + " comparison", {k: comp["det"].get(k) for k in want}, want)
        if not best:
            return
        train = event("train", 9, role="challenger (shadow)")
        if not train:
            return
        v = train["model_version"]
        want = dict(model=best, reason=trigger(names), as_of=ts, replaced=None)
        compare_record(self.R, 9, ts + " trial training", {k: train["det"].get(k) for k in want}, want)
        self.new_version(train, best, T, memory=selected)
        if any(e["event"] == "refit_invalid" and e["model_version"] == v for e in evs):
            event("refit_invalid", 9, v)
            if self.rf and self.model(v) is not None:
                pred = self.rf.predict(self.model(v), self.frame.loc[[T]])
                if np.isfinite(pred).all() and (np.diff(pred, axis=1) >= 0).all():
                    self.R.fail(CHECKS[15], f"{ts}: the proposed v{v} gives a valid forecast")
            return
        proposal = event("proposal", 9, v)
        if proposal:
            want = dict(evidence, model=best, replaces=champion, decision="start shadow", **with_memory(selected))
            compare_record(self.R, 9, ts + " proposal", {k: proposal["det"].get(k) for k in want}, want)
        cal["challenger"] = dict(alpha=1 - self.state["nominal_coverage"], scores=seed or [], seed=seed is not None, added=0)
        return "challenger", v

    # -- a pool of models
    def policy_night(self, T, evs, champion, challenger, trained_until, shadow_start, pairs, cal, incidents, seen):
        """Settle the trial, then apply the configured life cycle or the earlier pool rules."""
        R, p, ts = self.R, self.policy, str(T.date())
        of = lambda *names: [e for e in evs if e["event"] in names]  # noqa: E731
        def failed(step):
            faults = [e for e in of("life_cycle_failed") if e["det"].get("step") == step]
            if not faults:
                return False
            fault = faults[0]
            seen.add(fault["rowid"])
            if fault["model_version"] != champion or not said(fault["det"].get("fault")):
                R.fail(CHECKS[20], f"{ts}: invalid {step} failure")
            R.skip(CHECKS[20], f"{ts}: {step} failed, only rollback and continued forecasts can be checked")
            return True

        if challenger and len(pairs) >= p["shadow_days"] and not (self.rule and failed("trial")):
            use, new = (float(np.mean([x[i] for x in pairs])) for i in (0, 1))
            won, dec = below(new, use * (1 - p["margin_percent"] / 100)), [e for e in of("promote", "reject") if e["model_version"] == challenger]
            if not dec:
                R.fail(CHECKS[10], f"{ts}: the trial of v{challenger} has {len(pairs)} days and no decision was recorded")
            else:
                e, d = dec[0], dec[0]["det"]
                seen.add(e["rowid"])
                want = {"shadow_days": len(pairs), "shadow_start": str(shadow_start.date()), "active_version": champion, **({"replaced": champion} if won else {})}
                if self.rule:
                    want.update(decision="switch" if won else "rejection", margin_percent=0,
                                model=self.versions[challenger]["model"], active_model=self.versions[champion]["model"])
                if e["event"] != ("promote" if won else "reject"):
                    R.fail(CHECKS[10], f"{ts}: v{challenger} recorded as {e['event']} with {new:.6f} against {use:.6f}")
                if wrong := [k for k, v in want.items() if d.get(k) != v] + [k for k, v in (("champion_pinball", use), ("challenger_pinball", new)) if not score_matches(d.get(k), v, self.state)]:
                    R.fail(CHECKS[10], f"{ts}: the decision about v{challenger} stores {wrong[0]} = {d.get(wrong[0])!r}, not what the trial gives")
            if won:
                champion, trained_until, cal["champion"] = challenger, self.versions[challenger]["cutoff"], cal["challenger"]
            challenger, shadow_start, pairs, cal["challenger"] = None, None, [], None

            if self.rule and won:
                self.settle(T, champion)

        if self.rule:
            if not failed("act"):
                self.settle(T, champion)
                if replacement := self.act(T, champion, challenger, evs, seen, cal):
                    if replacement[0] == "champion":
                        champion, trained_until = replacement[1], T
                    else:
                        challenger, shadow_start, pairs = replacement[1], T, []
                if "signals" in self.rule:
                    self.progress(T, champion, challenger, shadow_start, pairs)
            return champion, challenger, trained_until, shadow_start, pairs

        alert, known = next((a for a in incidents if a["rule"] == "upper_misses"), None), [d for d in pd.date_range(self.start, T - pd.Timedelta(days=1)) if d not in self.imputed]
        since = [d for d in known if self.compared is None or d >= self.compared]
        due = alert is not None and challenger is None and len(known) >= p["comparison_days"] and (self.compared is None or len(since) >= p["recheck_days"])
        made = of("comparison")
        if bool(made) != due:
            R.fail(CHECKS[8], f"{ts}: a comparison was {'recorded' if made else 'due'} and {'not due' if made else 'none was recorded'}")
        if made:
            seen.add(made[0]["rowid"])
            self.compared = T
            challenger = self.check_comparison(made[0], T, evs, known[-p["comparison_days"]:], champion, alert, seen)
            if challenger:
                shadow_start, pairs, cal["challenger"] = T, [], self.new_cal(challenger, "proposal", T)
        for e in of("comparison", "proposal"):
            if e["rowid"] not in seen:
                R.fail(CHECKS[8], f"{ts}: {e['event']} that nothing asked for")
                seen.add(e["rowid"])

        reason = "calendar" if self.calendar_day(T) == T else None
        trains = [e for e in of("train") if str(e["det"].get("reason")).startswith(("calendar", "change:"))]
        if reason and T > self.start:
            for role, version in (("champion", champion), ("challenger (shadow)", challenger)):
                if version is None or self.versions[version]["cutoff"] >= T:
                    continue
                e = next((x for x in trains if x["det"].get("role") == role), None)
                if e is None:
                    R.fail(CHECKS[8], f"{ts}: the calendar asks for a refit of v{version} and none was recorded")
                    continue
                trains.remove(e)
                if e["det"].get("reason") != reason:
                    R.fail(CHECKS[8], f"{ts}: refit reason {e['det'].get('reason')}, expected {reason}")
                if self.check_refit(e, T, version, evs, seen):
                    if role == "champion":
                        champion, trained_until = e["model_version"], T
                    else:
                        challenger = e["model_version"]
        for e in trains:
            R.fail(CHECKS[8], f"{ts}: v{e['model_version']} was trained by the calendar, which has no such day")
        for e in of("refit_blocked", "refit_invalid"):
            if e["rowid"] not in seen:
                R.fail(CHECKS[8], f"{ts}: {e['event']} of v{e['model_version']} without a refit")
                seen.add(e["rowid"])
        return champion, challenger, trained_until, shadow_start, pairs

    def calendar_day(self, day):
        first = self.start if day >= self.start else pd.Timestamp(self.ops["initial_validation"]["start"])
        return day - pd.Timedelta(days=(day - first).days % self.policy["cadence_days"])

    def trees(self, model):
        return ((self.policy or {}).get("finetune") or {}).get(model)

    def new_version(self, e, model, cutoff, after=None, memory=None, method=None):
        """`after`: the version that this one takes the place of, and that a fine-tuned model goes on from."""
        v = e["model_version"]
        last = max(int(k) for k in self.versions)
        if v in self.versions:
            return self.R.fail(CHECKS[12], f"{e['date']}: version {v} trained twice")
        elif int(v) != last + 1 and (why := self.unexplained_gap(last + 1, int(v))):
            self.R.fail(CHECKS[12], f"{e['date']}: version {v} follows v{last}; {why}")
        self.versions[v] = dict(spec=self.policy["models"].get(model), cutoff=cutoff, model=model, after=after)
        if self.options:
            compare_record(self.R, 21, f"v{v} learns_from", e["det"].get("learns_from"), memory)
            self.versions[v]["spec"] = dict(self.versions[v]["spec"], learns_from=memory)
        if (self.policy or {}).get("finetune"):
            self.check_update(e, v, model, cutoff, after, method)
        elif self.rule and any(e["det"].get(k) is not None for k in UPDATE):
            self.R.fail(CHECKS[9], f"{e['date']}: unexpected tree update for v{v}")

    def check_update(self, e, v, model, cutoff, after, method):
        """What a version says about the way it was made, against what the policy asks for."""
        d, n, want = e["det"], self.trees(model), {"update": "fitted again"}
        real = lambda first: [x for x in pd.date_range(first, cutoff - pd.Timedelta(days=1)) if x not in self.imputed]  # noqa: E731
        # An update that falls back to a new fit says why, and no other version gives a reason. `model` finds out whether the reason is true.
        because, due = d.get("because"), bool(n) and (bool(after) or (not self.rule and cutoff > self.start))
        again = due and because in ((FEW, CORRECTED) if after else (FEW,))
        if due and method == "fitted again":
            want["because"] = "it forecast better than more trees did"
            self.versions[v]["refit_chosen"] = True
        elif again:
            want["because"] = because
        elif due and after:
            start = self.versions[after]["cutoff"]
            window = self.versions[v]["spec"].get("learns_from", self.policy.get("training_window", "all"))
            new = real(start if window == "all" else max(start, cutoff - window * DAY))
            if not new:
                return self.R.fail(CHECKS[9], f"{e['date']}: v{v} claims an update but there were no new labels")
            want = {"update": "fine-tuned", "continues": after, "trees_added": n, "new_days": len(new), "new_from": str(new[0].date()), "new_until": str(new[-1].date())}
        elif due:
            want = {"update": "fine-tuned", "trees_added": n}
        told = {k: d.get(k) for k in UPDATE if d.get(k) is not None}
        if told != want:
            self.R.fail(CHECKS[9], f"{e['date']}: v{v} says it was made as {told}, expected {want}")
        self.versions[v].update(again=want["update"] == "fitted again", because=because)

    def check_comparison(self, e, T, evs, days, champion, alert, seen):
        """The verdict follows from the scores, and the scores (with --refit) from models trained here. Returns the version that goes on trial."""
        R, d, p, ts, active = self.R, e["det"], self.policy, str(T.date()), self.versions[champion]["model"]
        scores = d.get("scores") or {}
        want = {"active_model": active, "first_day": str(days[0].date()), "last_day": str(days[-1].date()), "alert_level": alert["threshold"], "misses": alert["value"], "alert_since": alert["first_seen"]}
        if wrong := [k for k, v in want.items() if d.get(k) != v]:
            R.fail(CHECKS[8], f"{ts}: the comparison stores {wrong[0]} = {d.get(wrong[0])!r}, expected {want[wrong[0]]!r}")
        if set(scores) != set(p["models"]) or not all(map(finite, scores.values())):
            R.fail(CHECKS[9], f"{ts}: the comparison has no usable score for every model")
            return None
        blocked = {}
        if self.rf is not None and all(self.rf.supported(s) for s in p["models"].values()):
            for m in p["models"]:
                mine, held = self.calendar_scores(m, days)
                blocked |= held
                if not close(mine, scores[m], REFIT_TOL):
                    R.fail(CHECKS[15], f"{ts}: the comparison stores {scores[m]} for {m}, retrained models give {mine}")
            if set(blocked) != set(d.get("blocked") or {}):
                R.fail(CHECKS[15], f"{ts}: blocked refits stored {sorted(d.get('blocked') or {})}, retrained models give {sorted(blocked)}")
            self.rf_gates = getattr(self, "rf_gates", 0) + 1
        else:
            self.rf_skipped = getattr(self, "rf_skipped", 0) + 1
        best = None
        for m in p["models"]:  # in the order of the configuration, so that the first of two equal ones wins
            if m != active and (best is None or below(scores[m], scores[best])):
                best = m
        better = best is not None and below(scores[best], scores[active])
        if d.get("decision") != (f"propose {best}" if better else "no better model"):
            R.fail(CHECKS[9], f"{ts}: the comparison decided {d.get('decision')!r}; its scores give {best if better else 'no better model'}")
        if not better:
            return None
        new = next((x for x in evs if x["event"] == "train" and x["det"].get("reason") == "alert:upper_misses"), None)
        if new is None:
            R.fail(CHECKS[9], f"{ts}: {best} was proposed and never trained")
            return None
        if new["det"].get("model") != best:
            R.fail(CHECKS[9], f"{ts}: v{new['model_version']} is {new['det'].get('model')}, but {best} was proposed")
        as_of, asked = pd.Timestamp(new["det"]["as_of"]), self.calendar_day(T)
        if self.rf is not None and self.rf.supported(p["models"][best]):  # the copy of that day can be an older one, see the gate
            self.calendar_copy(best, asked)
            asked = self.made_on[best, asked]
        if as_of != asked if self.rf is not None or not p.get("refit_gate") else as_of > asked or as_of != self.calendar_day(as_of):
            R.fail(CHECKS[9], f"{ts}: v{new['model_version']} was made as of {as_of.date()}, the calendar has the copy of {asked.date()}")
        self.new_version(new, best, as_of)
        started = next((x for x in evs if x["event"] == "proposal" and x["model_version"] == new["model_version"]), None)
        refused = next((x for x in evs if x["event"] == "refit_invalid" and x["model_version"] == new["model_version"]), None)
        for x in filter(None, (started, refused)):
            seen.add(x["rowid"])
        if started is None and refused is None:
            R.fail(CHECKS[9], f"{ts}: v{new['model_version']} was proposed and no trial was recorded")
        return new["model_version"] if started else None

    def check_refit(self, e, T, before, evs, seen, memory=None, method=None) -> bool:
        """Whether the new copy may serve: its forecasts of the last days are close enough to those of the copy before it."""
        R, d, gate, ts, v = self.R, e["det"], self.policy.get("refit_gate"), str(T.date()), e["model_version"]
        self.new_version(e, self.versions[before]["model"], T, before, memory, method)
        if d.get("model") != self.versions[before]["model"]:
            R.fail(CHECKS[8], f"{ts}: the refit v{v} is {d.get('model')}, the version before it {self.versions[before]['model']}")
        held = next((x for x in evs if x["event"] in ("refit_blocked", "refit_invalid") and x["model_version"] == v), None)
        if held:
            seen.add(held["rowid"])
        if held and held["event"] == "refit_invalid":
            if self.model(v) is not None and np.isfinite(self.rf.predict(self.model(v), self.rf.frame(T - pd.Timedelta(days=1)).loc[[T]])).all():
                R.fail(CHECKS[15], f"{ts}: v{v} was refused for an invalid forecast, the retrained model gives a valid one")
            return False
        if gate:
            apart = d.get("distance")
            if not finite(apart):
                R.fail(CHECKS[9], f"{ts}: the refit v{v} was not held against v{before}")
                return held is None
            if self.model(v) is not None and self.model(before) is not None:
                mine = self.distance(T, self.model(v), self.model(before))
                if not close(mine, apart, REFIT_TOL):
                    R.fail(CHECKS[15], f"{ts}: v{v} is stored as {apart} away from v{before}, retrained models give {mine}")
            if (held is not None) != self.too_far(apart):
                R.fail(CHECKS[9], f"{ts}: v{v} is {apart} away from v{before} with a limit of {gate['tolerance']}, and was {'held back' if held else 'used'}")
        kept = held["det"].get("kept") if held else d.get("replaced")
        if kept != before or (held and d.get("kept") != before):
            R.fail(CHECKS[12], f"{ts}: the refit v{v} names v{kept}, the version before it is v{before}")
        return held is None

    def too_far(self, apart) -> bool:
        limit = self.policy["refit_gate"]["tolerance"]
        return apart > limit and not math.isclose(apart, limit, rel_tol=TIE)

    def model(self, version):
        return None  # only with --refit

    # -- pieces
    def train_kind(self, e):
        """A train event belongs to a manual proposal when the gate before it is not an automatic one."""
        prev = [x for x in self.events if x["event"] in ("gate_pass", "gate_fail") and x["rowid"] < e["rowid"]]
        if e["det"].get("reason") == "initial":
            return "initial"
        return "auto" if prev and self.is_auto_gate(prev[-1]) else "manual"

    def next_train(self, gate):
        for x in self.events:
            if x["rowid"] > gate["rowid"] and x["event"] in ("train", "gate_pass", "gate_fail"):
                return x if x["event"] == "train" else None
        return None

    def register_version(self, train, gate, T):
        v = train["model_version"]
        if v in self.versions:
            self.R.fail(CHECKS[12], f"{train['date']}: version {v} trained twice")
        last = max(int(k) for k in self.versions)
        if v.isdigit() and int(v) != last + 1:
            why = self.unexplained_gap(last + 1, int(v))
            if why:
                self.R.fail(CHECKS[12], f"{train['date']}: version {v} follows v{last}; {why}")
        if train["date"] != gate["date"]:
            self.R.fail(CHECKS[9], f"{train['date']}: train of v{v} on a different day than its gate ({gate['date']})")
        spec = gate["det"].get("candidate_spec")
        self.versions[v] = dict(spec=spec if usable_spec(spec) and gate["rowid"] not in self.unusable else None, cutoff=T)

    def unexplained_gap(self, first, end):
        """Why the numbers first..end-1 are missing without a good reason, or "" when each one was left on MLflow by
        an attempt that failed: listed by the store, never used, and with a failed attempt logged for its day."""
        if end <= first:
            return "numbers must increase"
        listed = self.listed
        nights = self.d.get("night_runs")
        for v in map(str, range(first, end)):
            if v not in listed:
                return f"numbers must be consecutive and nothing accounts for v{v}"
            if any(str(e["model_version"]) == v for e in self.events) or (self.d["forecasts"]["model_version"] == v).any():
                return f"v{v} is listed as abandoned but the history uses it"
            day = listed[v].get("as_of")
            if nights is None or not {"forecast_date", "status"} <= set(nights.columns) or not (
                    (nights["forecast_date"] == day) & nights["status"].isin(["failed", "interrupted"])).any():
                return f"v{v} is listed as abandoned on {day}, but no failed attempt is recorded for that day"
            self.explained.add(v)
            self.abandoned.append(f"v{v} abandoned by a failed attempt at {day}")
        return ""

    def check_gate(self, g, T, champion, trained_until, manual):
        R, d = self.R, g["det"]
        ts = str(T.date())
        if str(d.get("champion_version", champion)) != champion:
            R.fail(CHECKS[9], f"{ts}: gate recorded champion v{d.get('champion_version')}, replay has v{champion}")
        gate_start = max(T - pd.Timedelta(days=self.rt["gate"]["days"]), trained_until)
        obs = [x for x in pd.date_range(gate_start, T - pd.Timedelta(days=1)) if x not in self.imputed]
        if not obs:
            R.fail(CHECKS[8], f"{ts}: the gate window {gate_start.date()}..{T.date()} has no observed day")
        else:
            got = (d.get("gate_start"), d.get("gate_end"), d.get("gate_days"))
            want = (str(obs[0].date()), str(obs[-1].date()), len(obs))
            if got != want:
                R.fail(CHECKS[8], f"{ts}: gate window stored {got}, expected {want} "
                       f"(champion trained until {trained_until.date()})")
        cand, champ = d.get("candidate_pinball"), d.get("champion_pinball")
        lacking = [k for k in ("candidate_pinball", "champion_pinball") if not finite(d.get(k))]
        if not usable_spec(d.get("candidate_spec")):
            self.unusable.add(g["rowid"])
            lacking.append("candidate_spec")
        for key in lacking:
            R.fail(CHECKS[9], f"{ts}: gate without a usable {key} (stored {d.get(key)!r})")
        if {"candidate_pinball", "champion_pinball"} & set(lacking):
            return
        limit = champ * (1 + self.tol_gate)
        want_pass = cand <= limit
        # Older stores rounded both numbers to 3 decimals, so near the limit they cannot show the verdict.
        slack = 0 if self.state.get("score_precision") == "full" else 0.0005 * (1 + self.tol_gate) + 0.0005
        if slack and abs(cand - limit) <= slack:
            self.R.note(CHECKS[9], f"{ts}: verdict within rounding of the limit; --refit decides")
            if not hasattr(self, "ambiguous"):
                self.ambiguous = []
            self.ambiguous.append(g)
        elif (g["event"] == "gate_pass") != want_pass:
            R.fail(CHECKS[9], f"{ts}: {g['event']} with candidate {cand} vs champion {champ} "
                   f"(limit {limit:.4f} at tolerance {self.tol_gate})")
        if self.rf is not None and g["rowid"] not in self.unusable:
            self.rf_gate(g, T, champion, trained_until, gate_start)

    def same_incidents(self, a, b):
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if x["rule"] != y["rule"] or x["level"] != y["level"] or x["first_seen"] != y["first_seen"] \
                    or x["last_checked"] != y["last_checked"] or not close(x["value"], y["value"]) \
                    or not close(x["threshold"], y["threshold"]):
                return False
        return True

    def compare_alerts(self, yd, emitted):
        stored = self.alerts.get(yd, [])
        a = sorted((x["rule"], x["level"]) for x in emitted)
        b = sorted((x["rule"], x["level"]) for x in stored)
        if a != b:
            if extra := sorted((Counter(b) - Counter(a)).elements()):  # counted: the same alert twice is one too many
                self.R.fail(CHECKS[6], f"{yd}: extra alert {extra[0]}")
            if missing := sorted((Counter(a) - Counter(b)).elements()):
                self.R.fail(CHECKS[6], f"{yd}: missing alert {missing[0]}")
            return
        for x in emitted:
            s = next(r for r in stored if r["rule"] == x["rule"])
            if not close(s["value"], x["value"]) or not close(s["threshold"], x["threshold"]):
                self.R.fail(CHECKS[6], f"{yd}: {x['rule']} stored value/threshold {s['value']}/{s['threshold']}, "
                            f"recomputed {x['value']}/{x['threshold']}")

    # -- calibration state: a dict with alpha, scores, known (is the window fully known?), added (known scores since start)
    def new_cal(self, version, how, T=None, gate=None):
        if not self.cal:
            return None
        target = 1 - self.state["nominal_coverage"]
        c = dict(alpha=target, scores=[], seed=False, added=0)
        if self.rf is not None:
            seed = self.rf_seed(version, how, T, gate)
            if seed is not None:
                c.update(alpha=seed[0], scores=seed[1], seed=True)
        return c

    def cal_add(self, c, y, row, target):
        c["alpha"], c["scores"] = cal_update(c["alpha"], c["scores"], y, row.lower, row.upper, row.served_lower,
                                            row.served_upper, target, self.cal["gamma"], self.cal["window_days"])
        c["added"] += 1

    def cal_known(self, c):
        """Whether the whole window is known: retrained seed, or filled by scores since the start."""
        return c["seed"] or (c["added"] >= self.cal["window_days"] and self.cal["gamma"] == 0)

    def check_buffers(self):
        """The scores the next night would use. An unknown seed leaves only the newest ones to compare."""
        st = self.state
        pairs, stored = self.final["shadow_pairs"], st["shadow_scores"]
        if len(pairs) != len(stored) or not all(close(a, b) for x, y in zip(pairs, stored) for a, b in zip(x, y, strict=True)):
            self.R.fail(CHECKS[13], f"state.shadow_scores: stored {stored!r}, replayed {pairs!r}")
        for role, prefix in (("champion", ""), ("challenger", "challenger_")) if self.cal else ():
            c = self.final["cal"][role] or dict(alpha=None, scores=[], seed=True, added=0)
            alpha, scores = st.get(prefix + "cal_alpha"), st.get(prefix + "cal_scores") or []
            known, mine = self.cal_known(c), c["scores"]
            newest = scores if known else scores[max(len(scores) - len(mine), 0):]
            if len(newest) != len(mine) or not all(map(close, newest, mine)):
                self.R.fail(CHECKS[13], f"state.{prefix}cal_scores differ from the replayed ones: newest stored {newest[-3:]}, "
                            f"replayed {mine[-3:]}, {len(newest)} against {len(mine)}")
            if (known or self.cal["gamma"] == 0) and not close(alpha, c["alpha"]):
                self.R.fail(CHECKS[13], f"state.{prefix}cal_alpha: stored {alpha}, replayed {c['alpha']}")

    def check_served(self, row, c, ts, role):
        if not self.cal_known(c):
            self.skipped_cal += 1
            return
        self.checked_cal += 1
        lo, hi = serve(row.lower, row.forecast, row.upper, conformal_q(c["scores"], c["alpha"]))
        if nn(row.served_lower) is None or not close(row.served_lower, lo) or not close(row.served_upper, hi):
            self.R.fail(CHECKS[5], f"{ts}: {role} served [{nn(row.served_lower)}, {nn(row.served_upper)}], "
                        f"recomputed [{lo:.6f}, {hi:.6f}] from the last {len(c['scores'])} past scores")

    # -- refit-only pieces (filled in by main when --refit)
    def rf_gate(self, g, T, champion, trained_until, gate_start):
        raise NotImplementedError

    def rf_seed(self, version, how, T, gate):
        raise NotImplementedError


class RefitReplay(Replay):
    """Replay that can recompute gate scores and calibration seeds by retraining."""

    def model(self, version):
        v = self.versions[version]
        spec = v["spec"]
        if not self.rf.supported(spec):
            return None
        try:
            if version not in self.rf.models and (n := self.trees(v.get("model"))) and v["cutoff"] > self.start:
                if v.get("refit_chosen"):
                    return self.rf.model_for(version, spec, v["cutoff"])
                if after := v.get("after"):
                    old, rows = self.model(after), self.rf.train_rows(v["cutoff"], spec.get("learns_from"))
                    if v.get("because") == CORRECTED:
                        if self.unchanged(after, self.rf.train_rows(self.versions[after]["cutoff"], self.versions[after]["spec"].get("learns_from"))):
                            self.R.fail(CHECKS[15], f"v{version}: fitted again because a day was corrected, but the days that v{after} learned are the same")
                        return self.rf.model_for(version, spec, v["cutoff"])
                    tuned = more_trees(spec, old, rows[rows.index >= self.versions[after]["cutoff"]], n, self.q)
                    if (tuned is None) != bool(v.get("again")):
                        self.R.fail(CHECKS[15], f"v{version}: stored as {'fitted again' if v.get('again') else 'fine-tuned'}, the new days {'do not ' if tuned is None else ''}give {n} trees")
                    self.rf.models[version] = tuned or self.rf.fit(spec, rows)
                elif not self.rule:  # the old pool retained the compared copy
                    self.rf.models[version] = self.calendar_copy(v["model"], v["cutoff"])[0]
                    if self.added[v["model"], v["cutoff"]] == bool(v.get("again")):
                        self.R.fail(CHECKS[15], f"v{version}: stored as {'fitted again' if v.get('again') else 'fine-tuned'}, the compared copy was {'fine-tuned' if v.get('again') else 'fitted again'}")
            return self.rf.model_for(version, spec, v["cutoff"])
        except (KeyError, TypeError, ValueError) as exc:
            self.R.fail(CHECKS[15], f"v{version}: its stored specification cannot be trained ({type(exc).__name__}: {exc})")
            return None

    def unchanged(self, version, rows):
        """Whether the days this version learned still have the numbers it learned, by the fingerprint the store kept of them.
        The export has only the last number of each day, so a correction can be told from the fingerprint but not undone."""
        return self.state.get("runs", {}).get(version, {}).get("learned_days") in (None, learned(rows))

    def hist(self, T):
        f = self.rf.frame(T - pd.Timedelta(days=1))
        return f[f.index < T].dropna(subset=["y"])

    def gate_predictions(self, g, T, champion, gate_start):
        hist = self.hist(T)
        spec = g["det"].get("candidate_spec")
        if not self.rf.supported(spec) or self.model(champion) is None:
            return None
        try:
            cand = self.rf.backtest(spec, hist, gate_start, self.rt["gate"]["refit_days"])
        except (KeyError, TypeError, ValueError) as exc:
            self.unusable.add(g["rowid"])
            self.R.fail(CHECKS[15], f"{T.date()}: candidate_spec cannot be trained ({type(exc).__name__}: {exc})")
            return None
        champ = pd.DataFrame(self.rf.predict(self.model(champion), hist.loc[cand.index]), index=cand.index, columns=self.q)
        return cand, champ

    def distance(self, T, new, old) -> float:
        n = self.policy["refit_gate"]["window_days"]
        rows = self.rf.frame(T - pd.Timedelta(days=1)).loc[pd.date_range(T - pd.Timedelta(days=n), T - pd.Timedelta(days=1))]
        return float(np.abs(self.rf.predict(new, rows) - self.rf.predict(old, rows)).mean())

    def calendar_copy(self, m, day):
        """The copy of model `m` that would serve on a day of the refit calendar, had it been in use since operation began, and the
        refits that were held back on the way. Copies of the warm-up have no gate."""
        self.copies = getattr(self, "copies", {})
        self.made_on = getattr(self, "made_on", {})  # the day on which the copy of a day last learned something
        self.added = getattr(self, "added", {})  # whether that step added trees to the copy before it
        if (m, day) in self.copies:
            return self.copies[m, day]
        spec, n, rows = self.policy["models"][m], self.trees(m), self.rf.train_rows(day)
        first, gate = day in (self.start, pd.Timestamp(self.ops["initial_validation"]["start"])), self.policy.get("refit_gate") and day > self.start
        if first or not (n or gate):
            self.copies[m, day], self.made_on[m, day], self.added[m, day] = (self.rf.fit(spec, rows), {}), day, False
            return self.copies[m, day]
        before = day - pd.Timedelta(days=self.policy["cadence_days"])
        old, held = self.calendar_copy(m, before)
        tuned = more_trees(spec, old, rows[rows.index >= self.made_on[m, before]], n, self.q) if n else None
        new = tuned or self.rf.fit(spec, rows)
        self.copies[m, day], self.made_on[m, day], self.added[m, day] = (new, held), day, tuned is not None
        if gate and self.too_far(apart := self.distance(day, new, old)):
            self.copies[m, day], self.made_on[m, day], self.added[m, day] = (old, {**held, f"{m} {day.date()}": apart}), self.made_on[m, before], self.added[m, before]
        return self.copies[m, day]

    def calendar_forecasts(self, m, days):
        """(forecasts of past days, each by the copy of its day; the refits held back up to the last of them)"""
        frame, parts, held = self.rf.frame(max(days)), [], {}
        for as_of in sorted({self.calendar_day(d) for d in days}):
            block = [d for d in days if self.calendar_day(d) == as_of]
            model, held = self.calendar_copy(m, as_of)
            parts.append(pd.DataFrame(self.rf.predict(model, frame.loc[block]), index=block, columns=self.q))
        return pd.concat(parts).sort_index(), held

    def calendar_scores(self, m, days):
        made, held = self.calendar_forecasts(m, days)
        return self.period(made, self.total.loc[made.index]), held

    def period(self, preds, y):
        return float(np.mean([pinball_day(yy, *row, self.q) for yy, row in zip(y, preds.to_numpy())]))

    def rf_gate(self, g, T, champion, trained_until, gate_start):
        out = self.gate_predictions(g, T, champion, gate_start)
        self.gate_cache = getattr(self, "gate_cache", {})
        self.gate_cache[g["rowid"]] = out
        ts = str(T.date())
        if out is None:
            self.rf_skipped = getattr(self, "rf_skipped", 0) + 1
            return
        cand, champ = out
        cs = self.period(cand[self.q], cand["y"])
        hs = self.period(champ, cand["y"])
        d = g["det"]
        for key, val in (("candidate_pinball", cs), ("champion_pinball", hs)):
            if not score_matches(d.get(key), val, self.state):
                self.R.fail(CHECKS[15], f"{ts}: gate {key} stored {d.get(key)}, retrained {val:.10g}")
        want = cs <= hs * (1 + self.tol_gate)
        if (g["event"] == "gate_pass") != want:
            self.R.fail(CHECKS[9], f"{ts}: gate verdict {g['event']} but retrained scores {cs:.6f} vs {hs:.6f} give "
                        f"{'pass' if want else 'fail'}")
        self.rf_gates = getattr(self, "rf_gates", 0) + 1

    def rf_seed(self, version, how, T, gate):
        w, gm = self.cal["window_days"], self.cal["gamma"]
        target = 1 - self.state["nominal_coverage"]
        if how == "bootstrap":
            iv = self.ops["initial_validation"]
            frame = self.rf.frame(self.start - pd.Timedelta(days=1))
            hist = frame[frame.index < self.start]
            val = self.rf.backtest(self.ops["model"], hist, iv["start"], iv.get("refit_every_days", 30), iv["end"], self.trees(self.ops["model"].get("name")))
            self.val = val
            return cal_run(val[self.q].to_numpy(), val["y"].to_numpy(), target, gm, w)
        if how == "proposal":  # the interval starts from the errors that this model's own past forecasts would have had
            if not all(self.rf.supported(s) for s in self.policy["models"].values()):
                return None
            known = [d for d in pd.date_range(self.ops["initial_validation"]["start"], T - pd.Timedelta(days=1)) if d not in self.imputed][-w:]
            made, _ = self.calendar_forecasts(self.versions[version]["model"], known)
            return cal_run(made.to_numpy(), self.total.loc[made.index].to_numpy(), target, gm, w)
        if how == "gate":
            out = getattr(self, "gate_cache", {}).get(gate["rowid"])
            return None if out is None else cal_run(out[0][self.q].to_numpy(), out[0]["y"].to_numpy(), target, gm, w)
        if how == "rollback":
            if self.model(version) is None:
                return None
            cutoff = self.versions[version]["cutoff"]
            frame = self.rf.frame(T - pd.Timedelta(days=1))
            obs = frame.loc[cutoff: T - pd.Timedelta(days=2)].index
            obs = obs[~obs.isin(list(self.imputed))]
            preds = self.rf.predict(self.model(version), frame.loc[obs])
            return cal_run(preds, self.total.loc[obs].to_numpy(), target, gm, w)
        return None


def whole_day(row):
    """The nearest whole bag inside the displayed range, or the nearest midpoint for an empty range."""
    lo, hi = (row.served_lower, row.served_upper) if nn(row.served_lower) is not None else (row.lower, row.upper)
    if not np.isfinite([lo, hi, row.forecast]).all():
        return None
    a, b = max(0, math.ceil(lo)), max(0, math.floor(hi))
    near = min(max(round(row.forecast), a), b) if a <= b else max(0, round((lo + hi) / 2))
    return near if abs(near - row.forecast) < 1 else round(row.forecast)


HORIZON_HISTORY = 1000  # decision and version records retained for each longer period


def check_verdicts(rep, name, n, decisions, plans):
    """Even without retraining, the stored verdicts must follow the stored numbers."""
    models = rep.policy["models"]
    for d in decisions:
        T = pd.to_datetime(d["date"], errors="coerce")
        kind = d.get("event")
        if T not in plans or kind not in ("rollback", "trial_failed", "life_cycle_failed", "comparison", "promote", "reject", "updated", "update_refused"):
            return rep.R.fail(CHECKS[22], f"{name}: unexpected decision {kind} on {d['date']}")
        if kind in ("trial_failed", "life_cycle_failed"):
            if not said(d.get("fault")):
                rep.R.fail(CHECKS[22], f"{T.date()} {name}: missing fault")
            continue
        if kind in ("updated", "update_refused"):
            if not rep.rule or not said(d.get("reason")):
                rep.R.fail(CHECKS[22], f"{T.date()} {name}: unexpected update")
            if kind == "update_refused" and d.get("why") == "the update gives no valid forecast":
                continue
        if kind in ("promote", "reject", "updated", "update_refused"):
            new, used = d.get("new_loss"), d.get("loss_in_use")
            if (not all(finite(x) and x >= 0 for x in (new, used))
                    or below(new, used) != (kind in ("promote", "updated"))):
                rep.R.fail(CHECKS[22], f"{T.date()} {name}: {kind} contradicts the losses")
        if kind == "comparison":
            scores = d.get("scores")
            active = plans[T]["periods"][str(n)].get("model")
            if not isinstance(scores, dict) or set(scores) != set(models) or not all(map(finite, scores.values())) or active not in models:
                return rep.R.fail(CHECKS[22], f"{T.date()} {name}: invalid comparison scores")
            if d.get("opened_by") not in ("update_refused", "still_wrong") or not d.get("signals"):
                rep.R.fail(CHECKS[22], f"{T.date()} {name}: comparison without a valid cause")
            best = best_model(models, scores)
            decision = f"try {best}" if below(scores[best], scores[active]) else "no better model"
            compare_record(rep.R, 22, f"{T.date()} {name} comparison", d.get("decision"), decision)


def check_outlook(rep):
    R, horizons, details = rep.R, rep.ops["horizons"], rep.d.get("night_details")
    if details is None or "outlook" not in details or "forecast_date" not in details:
        R.fail(CHECKS[22], "no night_details.outlook")
        return R.skip(CHECKS[23], "no forecasts to compare")
    if not rep.rf:
        R.skip(CHECKS[23], "run with --refit to reproduce the longer forecasts and decisions")
    R.note(CHECKS[23], "replayed raw and displayed intervals, completed periods, updates and trials")
    plans = {pd.to_datetime(r.forecast_date, errors="coerce"): json_object(r.outlook) for r in details.itertuples()}
    lanes = rep.state.get("horizons_in_use") or {}
    if not isinstance(lanes, dict):
        R.fail(CHECKS[22], "state.horizons_in_use is not an object")
        return R.skip(CHECKS[23], "no horizon state to compare")
    if set(lanes) != set(horizons):
        R.fail(CHECKS[22], "state.horizons_in_use differs from the configured periods")
    trains = {e["model_version"]: e for e in rep.events if e["event"] == "train"}
    lengths = [h["days"] for h in horizons.values()]
    dates = pd.date_range(rep.start, rep.last)
    if len(plans) != len(details) or set(plans) != set(dates):
        R.fail(CHECKS[22], "outlook dates differ from the nights in the history")
    logs = {name: [] for name in horizons}
    for T in dates:
        ts, plan = str(T.date()), plans.get(T) or {}
        daily, periods, models = (plan.get(k) for k in ("daily", "periods", "models"))
        if (plan.get("first") != ts or not isinstance(daily, list) or len(daily) != max(lengths)
                or not all(type(x) is int and x >= 0 for x in daily) or not isinstance(periods, dict)
                or set(periods) != set(map(str, lengths)) or not isinstance(models, list)
                or len(models) != len(lengths) + 1 or not all(isinstance(m, dict) for m in models)):
            R.fail(CHECKS[22], f"{ts}: missing or malformed outlook")
            return R.skip(CHECKS[23], f"{ts}: no usable outlook")
        f = rep.fc.get((ts, "champion"))
        if not f or daily[0] != whole_day(f):
            R.fail(CHECKS[22], f"{ts}: first day differs from the champion in whole bags")
        if f and (train := trains.get(f.model_version)):
            d = train["det"]
            compare_record(R, 22, f"{ts} daily model", models[0], dict(days=1, date=train["date"], version=f.model_version,
                           reason=d.get("reason"), model=d.get("model"), update=d.get("update", "fitted again"),
                           **with_memory(rep.versions[f.model_version]["spec"].get("learns_from") if rep.options else None)))
        compare_record(R, 22, f"{ts} outlook.life", plan.get("life"), rep.summaries.get(T))
        for (name, h), model in zip(horizons.items(), models[1:]):
            n = h["days"]
            period, total = periods[str(n)], sum(daily[:n])
            if (not isinstance(period, dict) or period.get("through") != str((T + (n - 1) * DAY).date())
                    or period.get("total") != total or model.get("days") != n):
                R.fail(CHECKS[22], f"{ts} {name}: dates, days or total disagree with the daily list")
                return R.skip(CHECKS[23], f"{ts}: inconsistent periods")
            if period.get("failed"):
                R.skip(CHECKS[23], f"{ts} {name}: fallback, no model forecast stored")
            else:
                if (not all(type(period.get(k)) is int for k in ("lower", "upper", "total"))
                        or not 0 <= period["lower"] <= total <= period["upper"]
                        or any(period.get(k) != model.get(k) for k in ("model", "version"))):
                    R.fail(CHECKS[22], f"{ts} {name}: invalid interval or model")
                for item, date in ((period, "trained"), (period.get("trial"), "since")):
                    if item:
                        if not isinstance(item, dict) or not said(item.get("version")) or not item["version"].isdigit():
                            R.fail(CHECKS[22], f"{ts} {name}: invalid model version")
                            continue
                        key = (n, item["version"])
                        fitted = item.get(date)
                        if not said(fitted) or fitted > ts or rep.horizon_fits.setdefault(key, fitted) != fitted:
                            R.fail(CHECKS[22], f"{ts} {name}: inconsistent training date")
            log = logs[name]
            if not log or log[-1] != model:
                reason = model.get("reason", "")
                if (model.get("date") != ts or model.get("model") not in rep.policy["models"]
                        or (not log and (reason != "initial" or model["model"] != rep.first[name]["model"]))
                        or (log and not (reason in ("calendar", "trial won") or str(reason).startswith(("alert:", "change:"))
                                         or (str(reason).startswith("rollback: ") and T in rep.paused)))):
                    R.fail(CHECKS[22], f"{ts} {name}: unexplained model change")
                log.append(model)
    for name, h in horizons.items():
        lane = lanes.get(name)
        if not isinstance(lane, dict) or not all(isinstance(lane.get(k), list) and all(isinstance(d, dict) and said(d.get("date")) for d in lane[k])
                                                 for k in ("log", "decisions")):
            R.fail(CHECKS[22], f"missing or invalid state for {name}")
            R.skip(CHECKS[23], f"no {name} state")
            continue
        n = h["days"]
        keys = ["date", "version", "reason", "model", "update"]
        if rep.options:
            keys.append("learns_from")
        records = [dict(days=n, **{k: row.get(k) for k in keys})
                   for row in lane.get("log", [])]
        # A promotion followed by an update can produce two entries before the same night's forecast.
        final = list({r["date"]: r for r in records}.values())
        if not final or final != logs[name][-len(final):] or (len(records) < HORIZON_HISTORY and final != logs[name]):
            R.fail(CHECKS[22], f"{name}: state.log differs from the nightly model history")
        if (lane.get("model"), lane.get("version")) != (logs[name][-1]["model"], logs[name][-1]["version"]):
            R.fail(CHECKS[22], f"{name}: final version differs from outlook")
        check_verdicts(rep, name, n, lane["decisions"], plans)
        if rep.rf:
            Horizon(rep, name, n, lane).check(dates, plans)


class Horizon:
    """Reconstruct one period independently. Only operator actions and unavailable forecasts come from the log."""

    def __init__(self, rep, name, days, stored):
        self.rep, self.name, self.days, self.stored = rep, name, days, stored
        self.rf, self.rows, self.rule = rep.rf, rep.tables[days], rep.rule
        self.fits, self.log, self.decisions = {}, [], []
        self.done, self.issued = [], []
        self.previous = self.trial = self.compared = self.watch = self.request = None
        self.done_at_comparison = 0
        self.calendar_done = str(rep.start.date())
        self.n = rep.mon_cfg["window_days"]

    def fit(self, T, model, memory, before=None):
        spec = self.rep.policy["models"][model]
        rows = known_rows(self.rep.ops, self.rows, T, self.days, memory)
        how, fit = {"update": "fitted again"}, None
        if before and (trees := self.rep.trees(model)):
            new = rows.loc[rows.index > pd.Timestamp(before["trained"]) - self.days * DAY]
            fit = more_trees(spec, self.fits[before["version"]], new, trees, self.rep.q)
            if fit:
                how = dict(update="fine-tuned", trees_added=trees, new_days=len(new))
        how.update(with_memory(memory))
        version = str(len(self.fits) + 1)
        self.fits[version] = fit or self.rf.fit(spec, rows)
        return dict(version=version, model=model, trained=str(T.date()), learned_days=learned(rows), how=how, **with_memory(memory))

    def use(self, T, version, reason):
        self.previous = self.active
        self.in_use_since = str(T.date())
        self.watch = None
        self.active = {k: version[k] for k in ("model", "trained", "version", "learned_days", "how")}
        self.active.update(with_memory(version.get("learns_from")))
        self.active["scores"] = version["scores"] if "scores" in version else self.previous["scores"]
        self.log.append(dict(date=str(T.date()), version=version["version"], model=version["model"], reason=reason, **version["how"]))

    def finish(self, T, who, pending):
        """Only periods ending before this forecast contribute to calibration or trial losses."""
        scores, shown = [], {}
        while pending and pd.Timestamp(pending[0]["first"]) <= T - self.days * DAY:
            item = pending.pop(0)
            y = self.rows.at[pd.Timestamp(item["first"]), "y"]
            if pd.isna(y):
                continue
            lo, _, hi = item["raw"]
            scores.append(float(max(lo - y, y - hi)))
            if item.get("late"):
                continue
            shown[item["first"]] = shown_loss(item, y, self.rep.q)
            if who is self.active:
                self.done.append(item)
        who["scores"] = (who["scores"] + scores)[-365:]
        return shown

    def issue(self, T, who):
        raw = self.rf.predict(self.fits[who["version"]], self.rows.loc[[T]])[0].tolist()
        lo, _, hi = raw
        if self.rep.cal:
            lo, hi = serve(*raw, conformal_q(who["scores"], self.rep.q[0] + 1 - self.rep.q[-1]))
        item = dict(first=str(T.date()), version=who["version"], raw=raw, shown=[lo, hi])
        if not on_time(self.rep.fc.get((item["first"], "champion")), self.rep.state):
            item["late"] = True
        return item

    def error(self, items):
        return float(np.mean([self.rep.share(d, self.days) for d in items]))

    def compare(self, T, why, names):
        ts = str(T.date())
        if len(self.done) - self.done_at_comparison < self.n:
            return
        self.compared, self.done_at_comparison = ts, len(self.done)
        evidence, best, seed, memory = self.rep.comparison(self.days, self.active["model"], self.done[-self.n:], self.active.get("learns_from"))
        self.decisions.append(dict(date=ts, event="comparison", opened_by=why, signals=names,
                                   decision=f"try {best}" if best else "no better model", **evidence))
        if best:
            self.trial = dict(self.fit(T, best, memory), issued=[], pairs=[], scores=seed, since=ts)

    def receive(self, T):
        if self.request and self.in_use_since > self.request["since"]:
            self.request = None
        if names := self.rep.rang.get(T):
            if not self.request:
                self.request = dict(since=str(T.date()), signals=[])
            self.request["signals"] = list(dict.fromkeys(self.request["signals"] + names))

    def end_trial(self, T):
        ts, trial = str(T.date()), self.trial
        if trial and len(trial["pairs"]) >= self.n:
            used, new = map(float, np.mean(trial["pairs"], axis=0))
            won = below(new, used)
            self.decisions.append(dict(date=ts, event="promote" if won else "reject", version=trial["version"], model=trial["model"],
                                       against=self.active["version"], periods=len(trial["pairs"]), loss_in_use=used, new_loss=new))
            if won:
                self.use(T, trial, "trial won")
            self.trial = None

    def decide(self, T):
        ts = str(T.date())
        if self.trial:
            return
        if self.watch:
            mine = [d for d in self.done if d["version"] == self.watch["version"]][:self.n]
            if len(mine) < self.n:
                return
            watched, self.watch = self.watch, None
            if self.error(mine) > self.limit:
                self.compare(T, "still_wrong", watched["signals"])
                if self.trial:
                    return
        due = str(self.rep.calendar_day(T).date())
        if self.request and len(self.done) - self.done_at_comparison < self.n:
            return
        if not self.request:
            if due <= self.calendar_done:
                return
            if self.in_use_since >= due:
                self.calendar_done = due
                return
        names = self.request["signals"] if self.request else []
        reason, v = trigger(names), self.active
        won, evidence = self.rep.holdout(T, self.days, v["model"], pd.Timestamp(v["trained"]), self.fits[v["version"]], {}, v.get("learns_from"))
        if won is None:
            return
        self.calendar_done, self.request = due, None
        if won:
            chosen = evidence.get("chosen", {})
            memory = chosen.get("learns_from", v.get("learns_from"))
            before = None if chosen.get("update") == "fitted again" else v
            self.use(T, self.fit(T, v["model"], memory, before), reason)
            self.decisions.append(dict(date=ts, event="updated", version=self.active["version"], against=v["version"], reason=reason, **evidence))
            if names:
                self.watch = dict(version=self.active["version"], since=ts, signals=names)
        else:
            self.decisions.append(dict(date=ts, event="update_refused", version=v["version"], reason=reason, **evidence))
            if names:
                self.compare(T, "update_refused", names)

    def check(self, dates, plans):
        r, n, name = self.rep, self.days, self.name
        model, warm = r.first[name]["model"], r.ops["initial_validation"]
        memory = r.first[name].get("learns_from")
        spec = dict(r.policy["models"][model], **with_memory(memory))
        val = self.rf.backtest(spec, self.rows, warm["start"], warm["refit_every_days"],
                               r.start - n * DAY, r.trees(model), n)
        _, self.limit = r.warm_errors(val)
        scores = np.maximum(val[r.q[0]] - val.y, val.y - val[r.q[-1]]).tail(365).tolist()
        self.active = None
        self.use(r.start, dict(self.fit(r.start, model, memory), scores=scores), "initial")
        for T in dates:
            ts, plan = str(T.date()), plans[T]
            period = plan["periods"][str(n)]
            manual = [d for d in self.stored["decisions"] if d["date"] == ts and d.get("event") == "rollback"]
            for d in manual:
                if not self.previous or T not in r.paused or not d.get("reason") or not d.get("operator"):
                    return r.R.fail(CHECKS[23], f"{ts} {name}: rollback without pause, operator, reason or previous model")
                self.decisions.append(dict(date=ts, event="rollback", version=self.previous["version"], replaced=self.active["version"],
                                           operator=d["operator"], reason=d["reason"]))
                self.use(T, self.previous, "rollback: " + d["reason"])
                self.previous = self.trial = self.request = None
            if period.get("failed"):
                self.receive(T)
                continue
            used = self.finish(T, self.active, self.issued)
            if self.trial:
                rival = self.finish(T, self.trial, self.trial["issued"])
                self.trial["pairs"].extend([used[d], loss] for d, loss in rival.items() if d in used)
            if self.rule and T not in r.paused:
                for step in ("trial", "act"):
                    if step == "act":
                        self.receive(T)
                    fault = next((d for d in self.stored["decisions"] if d["date"] == ts and d.get("event") == "life_cycle_failed"
                                  and d.get("step") == step), None)
                    if fault:
                        r.R.skip(CHECKS[23], f"{ts} {name}: {step} failed, only rollback and forecasts can be checked")
                        self.decisions.append(dict(date=ts, event="life_cycle_failed", step=step, version=self.active["version"], fault=fault.get("fault")))
                    elif step == "trial":
                        self.end_trial(T)
                    else:
                        self.decide(T)
            self.issued.append(self.issue(T, self.active))
            if self.trial:
                fault = next((d for d in self.stored["decisions"] if d["date"] == ts and d.get("event") == "trial_failed"), None)
                if fault:
                    r.R.skip(CHECKS[23], f"{ts} {name}: failed trial forecast unavailable")
                    self.decisions.append(dict(date=ts, event="trial_failed", version=self.trial["version"], fault=fault.get("fault")))
                    self.trial = None
                else:
                    self.trial["issued"].append(self.issue(T, self.trial))
            low, high = self.issued[-1]["shown"]
            middle = self.issued[-1]["raw"][1]
            shorter = max([1, *(h["days"] for h in r.ops["horizons"].values() if h["days"] < n)])
            total = max(math.floor(n * middle + 0.5), sum(plan["daily"][:shorter]))
            want = dict(total=total, through=str((T + (n - 1) * DAY).date()), lower=min(max(0, math.floor(n * low + 0.5)), total),
                        upper=max(math.floor(n * high + 0.5), total), completed=len(self.active["scores"]),
                        **{k: self.active[k] for k in ("model", "version", "trained")})
            if len(self.done) >= self.n:
                want["error_ratio"] = self.error(self.done[-self.n:]) / self.limit
            if self.request:
                want["waiting"] = True
            if self.trial:
                want["trial"] = dict(periods=len(self.trial["pairs"]), **{k: self.trial[k] for k in ("model", "version", "since")})
            compare_record(r.R, 23, f"{ts} {name}", period, want)
        expected = dict(self.active, days=n, previous=self.previous, trial=self.trial, issued=self.issued, log=self.log[-HORIZON_HISTORY:],
                        decisions=self.decisions[-HORIZON_HISTORY:], done=self.done[-60:], limit=self.limit, compared=self.compared,
                        request=self.request, watch=self.watch, calendar_done=self.calendar_done, in_use_since=self.in_use_since)
        compare_record(r.R, 23, f"state.horizons_in_use.{name}", self.stored, expected)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--export", required=True, help="export.zip of the production history")
    ap.add_argument("--source", required=True, help="raw Zenodo or public totals CSV")
    ap.add_argument("--config", required=True, help="operations YAML used by the run")
    ap.add_argument("--mlflow-uri", default="", help="the PRODUCTION MLflow (http URL or sqlite:///file.db); never the workbench")
    ap.add_argument("--git-dir", default="", help="git directory with the release commits (default: the repository of this script)")
    ap.add_argument("--refit", action="store_true", help="retrain every registered model from raw data and compare")
    ap.add_argument("--report-json", type=Path, help="write the verdict, the skip count, the coverage and the hashes of the checked files")
    args = ap.parse_args()

    R = Report()
    for c in CHECKS[:19]:
        R.declare(c)
    data, state, manifest, files = read_export(args.export)
    cfg_path = Path(args.config).resolve()
    ops = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    pcfg = yaml.safe_load(find_file(ops["pipeline_config"], cfg_path).read_text(encoding="utf-8"))
    nrows = [x for x in (pcfg["source"].get("nrows"), ops.get("source_nrows")) if x]
    nrows = min(nrows) if nrows else None
    source = pcfg["source"]
    public = source["name"] == "public_totals"
    raw = public_totals(Path(args.source), source, nrows) if public else load_raw(Path(args.source), source["start_date"], nrows)
    total, exog, imputed = make_series(raw)
    ops_start, last_run = pd.Timestamp(state["ops_start"]), pd.Timestamp(state["last_run_day"])
    print(f"source: {len(raw)} rows, {raw.index[0].date()} .. {raw.index[-1].date()}"
          + (f" (limited to {nrows} rows)" if nrows else "")
          + f"; history {ops_start.date()} .. {last_run.date()}; registered model {state['registered_model']}")
    if last_run > raw.index[-1]:
        print("the history is longer than the source", file=sys.stderr)
        return 2

    # 1. manifest
    hashes = manifest_hashes(manifest)
    for name, (sha, nrow) in hashes.items():
        if name not in files:
            R.fail(CHECKS[0], f"{name} is listed in the manifest but missing from the zip")
            continue
        if hashlib.sha256(files[name]).hexdigest() != sha:
            R.fail(CHECKS[0], f"{name}: SHA-256 differs from the manifest")
        table = data.get(name.removesuffix(".csv"))
        if nrow is not None and table is not None and len(table) != nrow:
            R.fail(CHECKS[0], f"{name}: {len(table)} rows, manifest says {nrow}")
    for name in files:
        if name != "manifest.json" and name not in hashes:
            R.fail(CHECKS[0], f"{name} is in the zip but not in the manifest")
    if manifest.get("last_run_day") != state["last_run_day"]:
        R.fail(CHECKS[0], f"manifest last_run_day {manifest.get('last_run_day')} vs state {state['last_run_day']}")
    if manifest.get("registered_model") not in (None, state["registered_model"]):
        R.fail(CHECKS[0], "manifest registered_model differs from state")

    # 2. actuals
    act = data["actuals"]
    wanted = [d for d in pd.date_range(ops_start, last_run - pd.Timedelta(days=1)) if d not in imputed]
    got = dict(zip(act["date"], act["y"]))
    if len(act) != len(got):
        R.fail(CHECKS[1], f"duplicate actual dates ({len(act) - len(got)})")
    for d in wanted:
        k = str(d.date())
        if k not in got:
            R.fail(CHECKS[1], f"{k}: actual missing")
            break
        if not close(got[k], float(total[d])):
            R.fail(CHECKS[1], f"{k}: stored {got[k]}, raw source {float(total[d])}")
            break
    extra = sorted(set(got) - {str(d.date()) for d in wanted})
    if extra:
        R.fail(CHECKS[1], f"{extra[0]}: an actual that should not exist yet (or for an imputed day)")
    if set(act["series"]) - {state["target_series"]}:
        R.fail(CHECKS[1], "actuals of another series")

    # 3-4. forecast completeness, issue order
    fc = data["forecasts"]
    if set(fc["series"]) - {state["target_series"]}:
        R.fail(CHECKS[2], "forecasts of another series")
    dup = fc[fc.duplicated(["target_date", "role"], keep=False)]
    if len(dup):
        r = dup.iloc[0]
        R.fail(CHECKS[2], f"{r.target_date}: duplicate {r.role} forecast")
    begin, end = (pd.Timestamp(str(ops["simulation"][k])) for k in ("start", "end"))
    if ops_start != begin:
        R.fail(CHECKS[2], f"the history starts {ops_start.date()}, configuration says {begin.date()}")
    if last_run > end:
        R.fail(CHECKS[2], f"the history ends {last_run.date()}, configuration says {end.date()}")
    champ = fc[fc.role == "champion"]
    want_days = [str(d.date()) for d in pd.date_range(ops_start, last_run)]
    have = set(champ["target_date"])
    for d in want_days:
        if d not in have:
            R.fail(CHECKS[2], f"{d}: no champion forecast")
            break
    for d in sorted(have - set(want_days)):
        R.fail(CHECKS[2], f"{d}: champion forecast outside {ops_start.date()}..{last_run.date()}")
        break
    # Every role: the replay below only visits these days, so it would never look at a row outside them.
    inside = fc["target_date"].isin([d for d in want_days if begin <= pd.Timestamp(d) <= end])
    if not inside.all():
        r = fc[~inside].iloc[0]
        R.fail(CHECKS[2], f"{r.target_date}: {r.role} forecast outside {max(ops_start, begin).date()}..{min(last_run, end).date()}")
        fc = fc[fc["target_date"].isin(want_days)]
    for r in fc.itertuples(index=False):
        if r.created_for != r.target_date:
            R.fail(CHECKS[3], f"{r.target_date}: created_for {r.created_for} differs from the target day")
            break
        endless = [k for k in ("lower", "forecast", "upper", "served_lower", "served_upper")
                   if nn(getattr(r, k, None)) is not None and not math.isfinite(getattr(r, k))]
        if endless:
            R.fail(CHECKS[3], f"{r.target_date}: {r.role} {endless[0]} is {getattr(r, endless[0])}")
            break
        if not (r.lower <= r.forecast <= r.upper):
            R.fail(CHECKS[3], f"{r.target_date}: bounds not ordered ({r.lower}, {r.forecast}, {r.upper})")
            break
        if str(r.role) not in ("champion", "challenger"):
            R.fail(CHECKS[3], f"{r.target_date}: unknown role {r.role}")
            break
    nr, versions = data.get("night_runs"), data.get("data_versions")
    light = (public and nr is not None and nr.empty and versions is not None and versions.empty
             and not any(fc[c].map(said).any() for c in ("trace_id", "flow_run_id") if c in fc))
    check_issue(R, fc, None if light else nr, dated_nights(data) & set(want_days), state,
                hashlib.sha256(cfg_path.read_bytes()).hexdigest(), act)

    # replay (checks 5-14)
    holidays = []
    hf = pcfg["features"].get("holidays_file")
    if hf:
        holidays = yaml.safe_load(find_file(hf, cfg_path).read_text(encoding="utf-8"))["holidays"]
    p = ops.get("policy") or {}
    level = p.get("level")
    if level:
        p["kind"] = {"A": "once", "S1": "checked", "S2": "adjusted", "B": "scheduled", "C": "pool"}[level]
        if level in ("A", "S1"):
            ops["calibration"] = None
        if level in ("A", "S1", "S2"):
            p.pop("life_cycle", None)
        elif level == "B":
            p["life_cycle"].pop("signals", None)
    if rule := p.get("life_cycle"):
        p.update(shadow_days=rule["periods"], comparison_days=rule["periods"], recheck_days=rule["periods"], margin_percent=0)
    refit = Refit(raw, pcfg, holidays, ops, imputed) if args.refit else None
    cls = RefitReplay if args.refit else Replay
    rep = cls(R, data, state, ops, total, imputed, refit, public)
    checks = [p.get("starting_model") or ops.get("horizons"), rep.scaled,
              rep.scaled or p.get("training_window") or p.get("update"), ops.get("horizons"), ops.get("horizons")]
    for index, enabled in enumerate(checks, 19):
        if enabled:
            R.declare(CHECKS[index])
    if any(checks):
        rep.configure(build_features(total, exog, pcfg["features"], holidays), pcfg["features"].get("level_window"))
    rep.run()

    if checks[1]:
        compare_record(R, 20, "state.life", state.get("life"), rep.life)
        compare_record(R, 20, "state.last_comparison", state.get("last_comparison"), str(rep.compared.date()) if rep.compared else None)
    if checks[2]:
        for v, version in rep.versions.items():
            rows = known_rows(ops, rep.frame, version["cutoff"], memory=(version.get("spec") or {}).get("learns_from"))
            run = state.get("runs", {}).get(v, {})
            for key, value in (("train_start", str(rows.index[0].date())), ("train_end", str(rows.index[-1].date())),
                               ("as_of", str(version["cutoff"].date())), ("learned_days", learned(rows))):
                if run.get(key) != value:
                    R.fail(CHECKS[21], f"v{v} {key} stored {run.get(key)}, expected {value}")
        if rep.rule and not refit:
            R.skip(CHECKS[21], "run with --refit to reproduce holdout losses")
    if rep.options:
        for role in ("champion", "challenger"):
            if v := rep.final[role]:
                compare_record(R, 21, role + "_spec.learns_from", (state.get(role + "_spec") or {}).get("learns_from"),
                               rep.versions[v]["spec"]["learns_from"])
    if ops.get("horizons"):
        check_outlook(rep)
    if rep.abandoned:
        R.note(CHECKS[12], "; ".join(rep.abandoned))

    # training date of each forecast version vs target day
    train_day = {state["initial_version"]: ops_start}
    for e in rep.events:
        if e["event"] == "train":
            train_day[e["model_version"]] = pd.Timestamp(e["date"])
    for r in fc.itertuples(index=False):
        t = train_day.get(r.model_version)
        if t is None:
            R.fail(CHECKS[3], f"{r.target_date}: forecast from v{r.model_version}, which has no train event")
            break
        if t > pd.Timestamp(r.target_date):
            R.fail(CHECKS[3], f"{r.target_date}: v{r.model_version} was trained on {t.date()}, after the target day")
            break
    if args.refit is False:
        R.skip(CHECKS[14], "run with --refit")
        R.skip(CHECKS[15], "run with --refit")

    # served-interval coverage note
    if rep.skipped_cal:
        R.skip(CHECKS[5], f"{rep.checked_cal} served intervals recomputed; {rep.skipped_cal} depend on the seed of the "
               "calibration window, which needs --refit")

    # 14. final state
    f, st = rep.final, state
    pairs_state = [
        ("champion", f["champion"], st["champion"]), ("challenger", f["challenger"], st["challenger"]),
        ("champion_trained_until", f["trained_until"], st["champion_trained_until"]),
        ("last_train", f["last_train"], st["last_train"]), ("shadow_start", f["shadow_start"], st["shadow_start"]),
        ("automation paused", f["paused"], bool(st.get("automation_paused"))),
        ("active_alerts", f["active"], sorted(map(list, st["active_alerts"]))),
        ("psi_checked_date", f["psi_date"], st.get("psi_checked_date")),
    ]
    for name, mine, theirs in pairs_state:
        if mine != theirs:
            R.fail(CHECKS[13], f"state.{name}: stored {theirs!r}, replayed {mine!r}")
    rep.check_buffers()
    if not close(nn(f["psi"]), nn(st.get("psi_demand"))):
        R.fail(CHECKS[13], f"state.psi_demand: stored {st.get('psi_demand')}, replayed {f['psi']}")
    shown = st.get("policy", {})  # display copies of the limits; absent in older histories
    mc = ops["monitoring"]
    for key, want in (("window_days", mc["window_days"]), ("psi_window_days", mc.get("psi_window_days", PSI["psi_window_days"])),
                      ("psi_reference_days", mc.get("psi_reference_days", PSI["psi_reference_days"])),
                      ("psi_warning", mc["rules"].get("psi_warning")), ("psi_critical", mc["rules"].get("psi_critical"))):
        if key in shown and shown[key] != want:
            R.fail(CHECKS[13], f"state.policy.{key}: stored {shown[key]!r}, configuration says {want!r}")
    if ops.get("policy") and (shown.get("finetune") or {}) != (ops["policy"].get("finetune") or {}):
        R.fail(CHECKS[13], f"state.policy.finetune: stored {shown.get('finetune')!r}, configuration says {ops['policy'].get('finetune')!r}")
    if light:
        R.skip(CHECKS[17], "--light uses one open session and records no nightly attempts")
    elif nr is None:
        R.skip(CHECKS[17], "the export has no night_runs table")
    else:
        # Real clock times are not reproducible and are never compared. Columns are found by name.
        day_col, status_col = night_columns(nr)
        if day_col is None or status_col is None:
            R.fail(CHECKS[17], f"night_runs has columns {list(nr.columns)}; need a day and a status column")
        else:
            if "attempt_id" in nr.columns and nr["attempt_id"].duplicated().any():
                R.fail(CHECKS[17], f"attempt {nr['attempt_id'][nr['attempt_id'].duplicated()].iloc[0]} is recorded twice")
            ok = successful(nr, status_col)
            for d in want_days:
                if d not in set(ok[day_col]):
                    R.fail(CHECKS[17], f"{d}: forecast exists but no successful night attempt is recorded")
                    break
            outside = ok[~ok[day_col].isin(want_days)]
            if len(outside):
                R.fail(CHECKS[17], f"{outside.iloc[0][day_col]}: a successful attempt for a night outside the history")
            twice = ok[ok.duplicated(day_col, keep=False)]
            if len(twice):
                day = twice.iloc[0][day_col]
                R.fail(CHECKS[17], f"{day}: {(ok[day_col] == day).sum()} successful attempts for one night")
            bad = nr[~nr.index.isin(ok.index)]
            R.note(CHECKS[17], f"{len(nr)} attempts, {len(bad)} failed or interrupted"
                   + (f" (first: {bad.iloc[0][day_col]} {bad.iloc[0][status_col]})" if len(bad) else ""))
    heads: set = set()
    if state.get("evidence"):  # made with the safeguards switched off
        R.fail(CHECKS[16], f"this history is marked {state['evidence']!r}")
    received = None
    if ops.get("daily_feed") and not light:
        received = files_by_night(Path(args.source), raw.index)
        check_versions(R, CHECKS[16], data.get("data_versions"), received, ops_start, last_run)
    if light:
        R.skip(CHECKS[16], "--light uses one open session with no daily data versions, MLflow scores, decision runs or traces")
    elif args.mlflow_uri:
        base = ops["experiment"]
        own = ("evaluations", "monitoring") if base == "training" else (base + "-evaluations", base + "-production")
        names = [base, ((ops.get("mlflow_experiments") or {}).get("evaluations") or {}).get("name") or own[0], ops.get("production_experiment") or own[1]]
        names.append(((ops.get("mlflow_experiments") or {}).get("decisions") or {}).get("name") or ("decisions" if base == "training" else base + "-decisions"))
        horizon_runs = []
        try:
            if ops.get("horizons"):
                names.append(((ops.get("mlflow_experiments") or {}).get("horizons") or {}).get("name")
                             or ("horizons" if base == "training" else base + "-horizons"))
                for h in ops["horizons"].values():
                    n = h["days"]
                    versions = registered_runs(args.mlflow_uri, f"{state['registered_model']}-{n}d")
                    horizon_runs.extend((days, v, day, versions.get(v)) for (days, v), day in rep.horizon_fits.items() if days == n)
            runs = production_runs(args.mlflow_uri, names)
            registry = registered_runs(args.mlflow_uri, state["registered_model"])
        except (OSError, sqlite3.Error) as exc:
            print(f"cannot read the Production MLflow at {args.mlflow_uri}: {exc}", file=sys.stderr)
            return 2
        cfg_files = [cfg_path, find_file(ops["pipeline_config"], cfg_path)]
        if hf:
            cfg_files.append(find_file(hf, cfg_path))
        heads = check_release(R, runs, registry, names, data, state, cfg_files, Path(args.source), Commits(args.git_dir),
                              received, horizon_runs)
        try:
            check_traces(R, data, ops, args.mlflow_uri)
        except (OSError, sqlite3.Error) as exc:
            print(f"cannot read the traces at {args.mlflow_uri}: {exc}", file=sys.stderr)
            return 2
    else:
        check_traces(R, data, ops, "")
        R.skip(CHECKS[16], "give --mlflow-uri (the Production MLflow) to check releases")
    check_details(R, data.get("night_details"), refit, ops_start, last_run, rep.frame if public else None)
    if args.refit:
        refit_forecasts(R, rep, refit, fc, state)
        refit_reference(R, rep, refit, state)
        here, dirty = checkout_head()
        if heads and (heads != {here} or dirty):
            for k in (14, 15):
                row = R.rows[R._index[CHECKS[k]]]
                if row[1] == "FAIL":
                    row[2] = (f"CHECKED-OUT CODE DIFFERS from the release that made this history ({', '.join(h[:12] for h in sorted(heads))} "
                              f"vs {here[:12]}{' dirty' if dirty else ''}); a mismatch may come from the code, not the model. " + row[2])
        elif heads:
            R.note(CHECKS[14], "checkout is the release that made the history; " + R.rows[R._index[CHECKS[14]]][2])

    planned = (end - begin).days + 1
    pipeline_path = find_file(ops["pipeline_config"], cfg_path)
    inputs = {  # what was checked, so that a later tool can refuse anything else
        "export_sha256": hashlib.sha256(Path(args.export).read_bytes()).hexdigest(),
        "config_sha256": hashlib.sha256(cfg_path.read_bytes() + Path(pipeline_path).read_bytes()).hexdigest(),
        "data_sha256": hashlib.sha256(Path(args.source).read_bytes()).hexdigest(),
    }
    return R.show((last_run - ops_start).days + 1, planned, last_run.date(), args.report_json, inputs)


def refit_forecasts(R, rep, refit, fc, state):
    """Retrain each version from raw data up to its cutoff and compare every stored forecast."""
    unsupported = set()
    checked = 0
    for version, info in rep.versions.items():
        spec = info["spec"]
        if not refit.supported(spec):
            unsupported.add(version)
            continue
        rows = fc[fc.model_version == version]
        if rows.empty:
            continue
        try:
            made = rep.model(version)  # also the way a fine-tuned one came about
        except (KeyError, TypeError, ValueError) as exc:
            R.fail(CHECKS[14], f"{rows.iloc[0].target_date}: v{version} cannot be retrained ({type(exc).__name__}: {exc})")
            continue
        if made is None:
            R.fail(CHECKS[14], f"{rows.iloc[0].target_date}: v{version} cannot be retrained")
            continue
        # With no weather or missing days, every predictor is a calendar value or strictly lagged.
        if rep.public and rep.frame is not None:
            predictions = refit.predict(made, rep.frame.loc[pd.to_datetime(rows.target_date)])
        else:
            predictions = (refit.predict_day(version, d) for d in rows.target_date)
        for r, mine in zip(rows.itertuples(index=False), predictions, strict=True):
            for name, got, want in zip(("lower", "forecast", "upper"), (r.lower, r.forecast, r.upper), mine):
                if not matches(got, want, REFIT_TOL * max(1.0, abs(want))):
                    R.fail(CHECKS[14], f"{r.target_date}: v{version} {r.role} {name} stored {got!r}, retrained {want!r} "
                           f"(trained on rows before {info['cutoff'].date()})")
                    break
            checked += 1
    note = f"{checked} forecasts retrained from raw rows up to each cutoff; tolerance {REFIT_TOL:g}"
    if unsupported:
        R.skip(CHECKS[14], note + f"; NOT retrained, model kind not supported here: {sorted(unsupported)}")
    else:
        R.note(CHECKS[14], note)
    missing = {v for v in fc.model_version.unique() if v not in rep.versions}
    if missing:
        R.fail(CHECKS[14], f"forecasts of versions without a train event: {sorted(missing)}")


def refit_reference(R, rep, refit, state):
    """Reference score, coverage and thresholds from the initial validation backtest, and gate counts."""
    val = getattr(rep, "val", None)
    if val is None:
        iv = rep.ops["initial_validation"]
        frame = refit.frame(rep.start - pd.Timedelta(days=1))
        hist = frame[frame.index < rep.start]
        val = refit.backtest(rep.ops["model"], hist, iv["start"], iv.get("refit_every_days", 30), iv["end"], rep.trees(rep.ops["model"].get("name")))
    q = rep.q
    day = pd.Series([pinball_day(y, *row, q) for y, row in zip(val["y"], val[q].to_numpy())], index=val.index)
    cov = pd.Series(((val[q[0]] <= val["y"]) & (val["y"] <= val[q[-1]])).astype(float).to_numpy(), index=val.index)
    ref_s, ref_c = float(day.mean()), float(cov.mean())
    for name, mine, theirs in (("reference_score", ref_s, state["reference_score"]),
                               ("reference_coverage", ref_c, state["reference_coverage"])):
        if not close(mine, theirs, REFIT_TOL):
            R.fail(CHECKS[15], f"state.{name} stored {theirs!r}, retrained validation gives {mine!r}")
    w = rep.mon_cfg["window_days"]
    ratio = (day.rolling(w).mean() / ref_s).dropna()
    drop = (ref_c - cov.rolling(w).mean()).dropna()
    stats = {"validation_max": lambda s: float(s.max()), "validation_p95": lambda s: float(s.quantile(0.95))}
    series = {"score_ratio_warning": ratio, "score_ratio_critical": ratio, "coverage_drop": drop,
              "coverage_drop_critical": drop}
    for key, s in series.items():
        v = rep.mon_cfg["rules"].get(key)
        if v is None:
            continue
        mine = stats[v](s) if isinstance(v, str) else float(v)
        if rep.scaled and key == "score_ratio_critical" and isinstance(v, str):
            mine = rep.limit / rep.reference
        theirs = state.get("rule_thresholds", {}).get(key)
        if theirs is None or not close(mine, theirs, REFIT_TOL):
            R.fail(CHECKS[15], f"state.rule_thresholds.{key} stored {theirs!r}, validation gives {mine!r}")
    note = f"{getattr(rep, 'rf_gates', 0)} {'comparisons of all models' if rep.policy else 'gates'} retrained"
    if getattr(rep, "rf_skipped", 0):
        R.skip(CHECKS[15], note + f"; {rep.rf_skipped} NOT retrained (model kind not supported, or without --refit)")
    R.note(CHECKS[15], note + f"; validation {len(val)} days; calibration seeds compared through the served intervals")


if __name__ == "__main__":
    sys.exit(main())
