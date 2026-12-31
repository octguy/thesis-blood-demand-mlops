"""The models for the next 7 and the next 30 days, in the same nightly pipeline as the model for tomorrow.

`horizons` in the operations configuration names them, `{week: {days: 7, model: lightgbm}, month: {days: 30, model: ...}}`, each a
model of `policy.models`. What is standard for the model of tomorrow is standard for them: the same inputs, `make_model`, the training
window, the way of updating by kind, updates by the calendar and when a feature changes, a version in the MLflow registry for each
fit, and an interval moved by its own latest errors.

A row learns the mean demand per day over the `days` days that begin with it, so the settings of the daily models keep their meaning.
The total of a period is known only when it is over: a fit for T uses periods that end before T, and so does the interval.
The three answers agree with each other: a longer period is never below the shorter one inside it, and the days add up to the totals.
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import suppress

import mlflow
import numpy as np
import pandas as pd

from ..models import finetuned, make_model
from . import calibration, evidence, records
from .daily import _identity_tags, model_spec, training_window
from .registry import Registry, days_learned

DAY = pd.Timedelta(days=1)
PAST = 365  # finished periods that move an interval: they overlap, so 56 of 30 days are hardly two independent ones (run_horizon_choice.py)
LOG = logging.getLogger("bloodcast.night")


def check(ops: dict) -> None:
    models = (ops.get("policy") or {}).get("models") or {}
    for name, h in ops["horizons"].items():
        if set(h) != {"days", "model"} or type(h["days"]) is not int or not 1 < h["days"] <= 60 or h["model"] not in ("auto", *models):
            raise ValueError(f"horizons.{name} needs `days`, a whole number from 2 to 60, and `model`, a name in policy.models or `auto`")
        if h["model"] == "auto" and (ops["policy"].get("starting_days") is None):
            raise ValueError(f"horizons.{name}: `model: auto` needs policy.starting_model: auto and policy.starting_days")
    days = [h["days"] for h in ops["horizons"].values()]
    if not days or days != sorted(set(days)):
        raise ValueError("horizons go from the shortest to the longest, each length once")
    if (window := training_window(ops)) and window < days[-1] + 60:
        raise ValueError(f"policy.training_window: {window} days leave fewer than 60 finished periods of {days[-1]} days to learn from")
    if not ops.get("calibration"):
        raise ValueError("horizons need `calibration`: their intervals are moved by their own latest errors")


def _registry(ctx, name: str) -> Registry:
    made = ctx.__dict__.setdefault("_longer", {})
    if name not in made:
        made[name] = Registry(f"{ctx.registry.name}-{ctx.ops['horizons'][name]['days']}d")
    return made[name]


def table(ctx, days: int) -> pd.DataFrame:
    """The inputs of every day with the mean demand of the period that begins on it. Empty if one of its days has no number."""
    real = ctx.total.mask(ctx.total.index.isin(list(ctx.imputed)))
    return ctx.frame.assign(y=(real.rolling(days).sum().shift(1 - days) / days).reindex(ctx.frame.index))


def _known(ctx, rows: pd.DataFrame, days: int, before) -> pd.DataFrame:
    """The periods that were over before `before`, all of them or those of the training window."""
    keep = rows.index <= before - days * DAY
    if window := training_window(ctx.ops):
        keep &= rows.index >= before - window * DAY
    return rows[keep].dropna(subset=["y"])


def _update(ctx, name: str, rows, before, model=None, since=None):
    """(model, how it came about): the model it has with more trees, or a new one, by the rule for its kind."""
    h = ctx.ops["horizons"][name]
    known, spec = _known(ctx, rows, h["days"], before), model_spec(ctx, ctx.ops["policy"]["models"][h["model"]])
    trees = (ctx.ops["policy"].get("finetune") or {}).get(h["model"])
    if trees and model is not None:
        new = known[known.index > since - h["days"] * DAY]
        if len(new) and (more := finetuned(model, new, trees)):
            return more, known, {"update": "fine-tuned", "trees_added": trees, "new_days": len(new)}
    return make_model(spec).fit(known), known, {"update": "fitted again"}


def _score(low: float, high: float, real: float) -> float:
    return max(low - real, real - high)


def bootstrap(ctx, start) -> None:
    """The first version of each model, and the errors of its warm-up: forecasts of the past, each by a model fitted before it."""
    start, warm, lanes = pd.Timestamp(start), ctx.ops["initial_validation"], {}
    for name, h in ctx.ops["horizons"].items():
        rows, model, origin, scores = table(ctx, h["days"]), None, None, []
        for begin in pd.date_range(warm["start"], start - DAY, freq=warm["refit_every_days"] * DAY):
            model, _, _ = _update(ctx, name, rows, begin, model, origin)
            origin = begin
            over = rows.loc[begin:min(begin + (warm["refit_every_days"] - 1) * DAY, start - h["days"] * DAY)].dropna(subset=["y"])
            if len(over):
                q = model.predict(over)
                scores += [_score(lo, hi, y) for (lo, _, hi), y in zip(q, over["y"])]
        lanes[name] = {"scores": scores[-PAST:], "issued": [], "log": []}
        lanes[name] |= _put_in_use(ctx, name, start, "initial", rows)
    ctx.store.set_state({"horizons_in_use": lanes})


def _put_in_use(ctx, name: str, T, reason: str, rows, lane: dict | None = None) -> dict:
    """A new version for this model: what the state has to remember of it."""
    h, registry = ctx.ops["horizons"][name], _registry(ctx, name)
    model = since = None
    if lane and lane["version"]:
        since = pd.Timestamp(lane["trained"])
        if lane["learned_days"] == days_learned(_known(ctx, rows, h["days"], since)):  # old trees never forget a wrong number
            model = registry.model(lane["version"])
    began = time.perf_counter()
    fitted, known, how = _update(ctx, name, rows, T, model, since)
    spec = model_spec(ctx, ctx.ops["policy"]["models"][h["model"]])
    experiment = evidence.auxiliary_experiment(ctx, "horizons")
    version = registry.train_and_register(
        known, spec, T.date(), {"day": str(T.date()), "reason": reason, "horizon_days": h["days"], **_identity_tags(ctx), **how,
                                **({"continues": lane["version"]} if how["update"] == "fine-tuned" else {})},
        labels={**records.labels(ctx, "training", T.date(), trigger=records.trigger(reason), outcome="registered"), "horizon": f"{h['days']} days"},
        fitted=(fitted, time.perf_counter() - began), experiment_id=experiment,
        about=f"Dự báo tổng nhu cầu của {h['days']} ngày tới (mô hình học mức trung bình mỗi ngày). `@champion` là bản đang dùng.")
    entry = {"date": str(T.date()), "version": version, "reason": reason, **how}
    return {"version": version, "model": h["model"], "trained": str(T.date()), "learned_days": days_learned(known),
            "log": [*(lane or {}).get("log", []), entry][-60:]}


def _whole(total: float) -> int:
    return int(np.floor(max(total, 0.0) + 0.5))


def _forecast(ctx, name: str, T, lane: dict, reason: str | None) -> tuple[dict, tuple, int]:
    """One model tonight: score the periods that are over, update it if it is time, forecast. Everything per day of the period."""
    days, waiting = ctx.ops["horizons"][name]["days"], []
    rows = table(ctx, days)
    for first, low, high in lane["issued"]:
        if pd.Timestamp(first) > T - days * DAY:
            waiting.append([first, low, high])
        elif np.isfinite(real := rows["y"].get(pd.Timestamp(first), np.nan)):
            lane["scores"] = [*lane["scores"], _score(low, high, float(real))][-PAST:]
    if reason and pd.Timestamp(lane["trained"]) < T:
        lane |= _put_in_use(ctx, name, T, reason, rows, lane)
    low, middle, high = (float(v) for v in _registry(ctx, name).predict(lane["version"], ctx.frame.loc[[T]])[0])
    if not np.isfinite([low, middle, high]).all():
        raise ValueError(f"The model for {days} days has no forecast for {T.date()}")
    lane["issued"] = [*waiting, [str(T.date()), low, high]]
    shown = calibration.serve(low, middle, high, calibration.conformal_q(lane["scores"], ctx.quantiles[0] + 1 - ctx.quantiles[-1]))
    return lane, (shown[0], middle, shown[1]), len(lane["scores"])


def night(ctx, T, plan: dict | None, tomorrow: int, reason: str | None, champion: str) -> dict:
    """The forecasts of the longer periods that begin on T, as a plan for the page. `reason`: why models are updated tonight, if they are.
    `plan`: the days by the weekdays of the last weeks (ops/outlook.py); only its shape is used, to spread the totals over the days.
    `champion`: the version that forecasts tomorrow, so that the page can name all models in one list."""
    lanes = ctx.store.get_state()["horizons_in_use"]
    longest = max(h["days"] for h in ctx.ops["horizons"].values())
    shape = np.asarray((plan or {}).get("daily") or [1] * longest, dtype=float)[:longest]
    daily, periods = [tomorrow], {}
    for name, h in ctx.ops["horizons"].items():
        days, had = h["days"], sum(daily)
        try:
            lane, (low, middle, high), completed = _forecast(ctx, name, T, dict(lanes[name]), reason)
            lanes[name], period = lane, {"completed": completed, "model": h["model"], "version": lane["version"], "trained": lane["trained"]}
        except Exception as exc:  # the forecast for tomorrow never waits for a longer one
            LOG.exception("%s: the model for %s days failed. Its total comes from the same weekdays of the last weeks", T.date(), days)
            low = high = None
            middle, period = (had + shape[len(daily):days].sum()) / days, {"completed": 0, "model": None, "version": None, "failed": type(exc).__name__}
        total = max(_whole(days * middle), had)
        weights = shape[len(daily):days]
        weights = weights if weights.sum() else np.ones(len(weights))
        edges = np.rint((total - had) * weights.cumsum() / weights.sum()).astype(int)
        daily += np.diff(edges, prepend=0).tolist()
        bounds = {} if low is None else {"lower": min(_whole(days * low), total), "upper": max(_whole(days * high), total)}
        periods[str(days)] = {"through": str((T + (days - 1) * DAY).date()), "total": total, **bounds, **period}
    ctx.store.set_state({"horizons_in_use": lanes})
    trained = ctx.store.query("SELECT date, details FROM model_events WHERE event = 'train' AND model_version = ? ORDER BY rowid LIMIT 1", (champion,))[0]
    how = json.loads(trained["details"])
    models = [{"days": 1, "model": how["model"], "version": champion, "date": trained["date"], "reason": how["reason"], "update": how.get("update", "fitted again")},
              *({"days": h["days"], "model": h["model"], **{k: lanes[name]["log"][-1][k] for k in ("version", "date", "reason", "update")}} for name, h in ctx.ops["horizons"].items())]
    seen = (ctx.store.get_state().get("change_checks") or [None])[-1]
    return {"first": str(T.date()), "daily": daily, "periods": periods, "models": models,
            "change": {k: seen[k] for k in ("date", "moved", "unexplained", "update") if k in seen} if seen else None}


def publish_aliases(ctx) -> None:
    """`@champion` of each model follows the committed state. Safe to repeat."""
    for name, lane in (ctx.store.get_state().get("horizons_in_use") or {}).items():
        with suppress(mlflow.exceptions.MlflowException, OSError):
            registry = _registry(ctx, name)
            if registry.version_of("champion") != lane["version"]:
                registry.set_alias("champion", lane["version"])
