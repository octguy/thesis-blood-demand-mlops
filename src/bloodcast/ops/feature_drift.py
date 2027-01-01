"""Opt-in Zenodo monitoring. Evidence and pending trials live in the immutable nightly recipe."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from ..models import make_model
from ..policy import wins_shadow
from . import policies
from .daily import _train, model_spec

DAY = pd.Timedelta(days=1)
WEEK = 7 * DAY
WINDOW = 28
YEAR = 52 * WEEK
KS_LIMIT, IMPACT, LOSS_RATIO = 0.4, 0.5, 1.1


def rank(reference, current, predict):
    """Empirical CDF gap, including ties and point masses. Perturb one input at a time, matching weekdays."""
    good = np.isfinite(reference.to_numpy()).all(axis=1) & np.isfinite(current.to_numpy()).all(axis=1)
    now = current.iloc[good]
    # Batch the perturbations so a tree ensemble also needs just one inference call.
    if len(now) and len(current.columns):
        variants = [now.assign(**{c: reference[c].to_numpy()[good]}) for c in current]
        predictions = predict(pd.concat([now, *variants]))
        if not np.isfinite(predictions).all():
            raise ValueError("Non-finite sensitivity prediction")
        base, *changed = np.split(predictions, 1 + len(variants))
    rows = []
    for i, name in enumerate(current):
        old, new = reference[name].to_numpy(), current[name].to_numpy()
        a, b = old[np.isfinite(old)], new[np.isfinite(new)]
        row = {"feature": name, "reference_n": len(a), "current_n": len(b), "ks": None, "impact": None}
        if len(a) and len(b):
            points = np.unique(np.r_[a, b])
            gap = np.searchsorted(np.sort(a), points, side="right") / len(a) - np.searchsorted(
                np.sort(b), points, side="right"
            ) / len(b)
            peak = np.argmax(np.abs(gap))
            row.update(
                ks=float(abs(gap[peak])),
                at=float(points[peak]),
                cdf_gap=float(gap[peak]),
                reference_mean=float(a.mean()),
                current_mean=float(b.mean()),
            )
        if len(now):
            row["impact"] = float(np.abs(changed[i] - base).mean())
        rows.append(row)
    return sorted(rows, key=lambda r: (-(r["ks"] if r["ks"] is not None else -1), r["feature"]))


def check(day, reference, current, predict, scores, warm_score, previous, version, fitted, *, gaps=0, hold=None):
    """Weekly screen. Only complete, dated pre-issue windows may open a trial."""
    dates = pd.date_range(end=day - DAY, periods=WINDOW)
    recent = current.reindex(dates)
    old = reference.reindex(dates - YEAR, columns=recent.columns)
    rows = rank(old, recent, predict)
    losses = scores.reindex(dates)
    complete = np.isfinite(losses).all()
    loss = float(losses.mean()) if complete else None
    limit = warm_score * LOSS_RATIO
    changed = [r["feature"] for r in rows if (r["ks"] or 0) >= KS_LIMIT]
    material = [r["feature"] for r in rows if r["feature"] in changed and (r["impact"] or 0) >= IMPACT]
    prev = previous if previous.get("version") == version and previous.get("date") == str((day - WEEK).date()) else {}
    persistent = [name for name in material if name in prev.get("eligible", [])]
    missing = gaps or not complete or any(min(r["reference_n"], r["current_n"]) < WINDOW for r in rows)
    if hold:
        reason = hold
    elif missing:
        reason = "missing"
    elif day - fitted < WINDOW * DAY:
        reason = "recent_fit"
    elif not changed:
        reason = "stable"
    elif not material:
        reason = "low_impact"
    elif not persistent:
        reason = "unconfirmed"
    elif loss <= limit:
        reason = "no_degradation"
    else:
        reason = "trigger"
    return {
        "date": str(day.date()),
        "version": version,
        "fitted": str(fitted.date()),
        "reference": [str((d - YEAR).date()) for d in (dates[0], dates[-1])],
        "current": [str(d.date()) for d in (dates[0], dates[-1])],
        "gaps": gaps,
        "scored": int(np.isfinite(losses).sum()),
        "features": rows,
        "changed": changed,
        "eligible": [] if missing or hold else material,
        "persistent": persistent,
        "ks_limit": KS_LIMIT,
        "impact_limit": IMPACT,
        "pinball": loss,
        "loss_limit": limit,
        "reason": reason,
    }


def advance(ctx, day, spec, version, predict, pending, yesterday_loss, hold):
    """Issue one shadow forecast or close the trial. Never touch a registered version."""
    new = not pending
    trial = (
        dict(pending)
        if pending
        else {"start": str(day.date()), "version": version, "n": 0, "champion_sum": 0.0, "candidate_sum": 0.0}
    )
    start = pd.Timestamp(trial["start"])
    issued = trial.pop("prediction", None)
    if hold or version != trial["version"]:
        return dict(trial, status=hold or "version_changed"), None
    if not new and yesterday_loss is not None:
        trial["champion_sum"] += yesterday_loss
        trial["candidate_sum"] += ctx.scorer.day(issued, day - DAY)
        trial["n"] += 1
    train = _train(ctx, start, spec.get("learns_from"))
    # A new scheduler process reconstructs the frozen fit. Never silently learn a correction mid-trial.
    digest = hashlib.sha256(
        pd.util.hash_pandas_object(train).values.tobytes() + json.dumps(model_spec(ctx, spec), sort_keys=True).encode()
    ).hexdigest()
    if not new and digest != trial["training_hash"]:
        return dict(trial, status="training_changed"), None
    trial["training_hash"] = digest
    trial["trained_through"] = str(train.index[-1].date())
    key, candidate = getattr(ctx, "_drift_fit", (None, None))
    if key != digest:
        candidate = make_model(model_spec(ctx, spec)).fit(train)
        ctx._drift_fit = digest, candidate
    prediction = candidate.predict(ctx.frame.loc[[day], candidate.required_columns])[0]
    if not policies.valid(prediction):
        return dict(trial, status="invalid"), None
    if new and (gate := ctx.ops["policy"].get("refit_gate")):
        distance = policies._distance(ctx, day, candidate.predict, predict)
        trial.update(distance=distance, tolerance=gate["tolerance"])
        if policies._blocked(ctx, distance):
            return dict(trial, status="blocked"), None
    if trial["n"] == WINDOW:
        baseline, refit = trial["champion_sum"] / WINDOW, trial["candidate_sum"] / WINDOW
        won = wins_shadow(refit, baseline, 0)
        return dict(
            trial, status="review" if won else "reject", champion_pinball=baseline, candidate_pinball=refit
        ), candidate if won else None
    if day - start >= 2 * WINDOW * DAY:
        return dict(trial, status="expired"), None
    return dict(trial, prediction=prediction.tolist(), status="shadow"), None


def night(ctx, day, state, version, spec, fitted, challenger, columns, predict):
    """Use issued inputs and scores, never today's label or later corrections to past forecasts."""
    start = pd.Timestamp(state["ops_start"])
    if day - start < WINDOW * DAY:
        return {}, None

    def read(date):
        rows = ctx.store.query("SELECT recipe FROM data_versions WHERE forecast_date=?", (str(date.date()),))
        return json.loads(rows[0]["recipe"]).get("feature_drift", {}) if rows else {}

    trial_mode = ctx.ops["feature_drift"] == "trial"
    last = read(day - DAY) if trial_mode else {}
    pending = last.get("trial", {})
    running = pending.get("status") == "shadow"
    hold = "paused" if state.get("automation_paused") else "busy" if challenger else None
    result, winner = {}, None
    if (day - start).days % 7 == 0:
        rows = ctx.store.query(
            """SELECT n.forecast_date, n.features, n.imputed, m.score, m.model_version FROM night_details n
               LEFT JOIN monitoring m ON m.date=n.forecast_date
               WHERE n.forecast_date >= ? AND n.forecast_date < ? ORDER BY n.forecast_date""",
            (str((day - WINDOW * DAY).date()), str(day.date())),
        )
        dates = pd.DatetimeIndex([r["forecast_date"] for r in rows])
        current = pd.DataFrame([json.loads(r["features"]) for r in rows], index=dates, columns=columns, dtype=float)
        scores = pd.Series([r["score"] for r in rows], index=dates, dtype=float)
        weather = [c.removeprefix("exog_") for c in columns if c.startswith("exog_")]
        inputs = dates.union(dates - YEAR).union([day]) - DAY
        gaps = sum(bool(r["imputed"]) for r in rows) + int((dates - YEAR - DAY).isin(ctx.imputed).sum())
        if weather:
            gaps += int(ctx.data.exog.reindex(index=inputs, columns=weather).isna().any(axis=1).sum())
        previous = read(day - WEEK).get("check", {})
        mixed = any(r["score"] is not None and r["model_version"] != version for r in rows)
        result["check"] = check(
            day,
            ctx.frame[columns],
            current,
            predict,
            scores,
            state["reference_score"],
            previous,
            version,
            fitted,
            gaps=gaps,
            hold=hold or ("in_trial" if running else None),
        )
        if result["check"]["reason"] == "trigger":
            earliest = day + WINDOW * DAY
            if mixed:
                result["check"]["reason"] = "mixed_versions"
            elif state.get("ops_end") and earliest >= pd.Timestamp(state["ops_end"]):
                result["check"]["reason"] = "end_of_run"
            elif ctx.ops["policy"]["kind"] not in policies.FIXED and policies.refit_day(ctx.ops, earliest) > day:
                result["check"]["reason"] = "scheduled_soon"
    if trial_mode:
        if last.get("cooldown_until", "") > str(day.date()):
            result["cooldown_until"] = last["cooldown_until"]
            if result.get("check", {}).get("reason") == "trigger":
                result["check"]["reason"] = "cooldown"
        if running or result.get("check", {}).get("reason") == "trigger":
            rows = ctx.store.query("SELECT score FROM monitoring WHERE date=?", (str((day - DAY).date()),))
            trial, winner = advance(
                ctx, day, spec, version, predict, pending if running else None, rows[0]["score"] if rows else None, hold
            )
            result["trial"] = trial
            result["cooldown_until"] = str((pd.Timestamp(trial["start"]) + WINDOW * DAY).date())
    return result, winner
