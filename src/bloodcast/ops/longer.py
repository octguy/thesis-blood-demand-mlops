"""The models for the next 7 and the next 30 days, in the same nightly pipeline as the model for tomorrow.

`horizons` in the operations configuration names them, `{week: {days: 7, model: lightgbm}, month: {days: 30, model: ...}}`, each a
model of `policy.models`. What is standard for the model of tomorrow is standard for them: the same inputs, `make_model`, the training
window, the way of updating by kind, updates by the calendar and when a feature changes, a version in the MLflow registry for each
fit, an interval moved by its own latest errors, a new version only if it forecasts better (`policy.update_gate`), and a way back
(ops/controls.py). `horizon_rules` watches the error: when it has risen, the pool is compared for that period, and the best model runs
beside the one in use for `trial_periods` finished periods before it may replace it.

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
from ..evaluate import pinball_daily
from ..policy import lowest
from . import calibration, evidence, policies, records
from .daily import _identity_tags, model_spec, training_window
from .registry import Registry, days_learned

DAY = pd.Timedelta(days=1)
PAST = 365  # finished periods that move an interval: they overlap, so 56 of 30 days are hardly two independent ones (run_horizon_choice.py)
LOG = logging.getLogger("bloodcast.night")
RULES = ("error_ratio", "window_periods", "compare_periods", "trial_periods", "rest_days")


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
    if (rule := ops.get("horizon_rules")) is not None and (set(rule) != set(RULES) or any(type(rule[k]) not in (int, float) or rule[k] <= 0 for k in rule) or any(type(rule[k]) is not int for k in RULES[1:])):
        raise ValueError(f"horizon_rules needs exactly {', '.join(RULES)}, each a number above 0")
    if not ops.get("calibration") and (ops.get("policy") or {}).get("level") not in ("A", "S1"):  # these two show the raw interval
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


def _update(ctx, kind: str, days: int, rows, before, model=None, since=None):
    """(model, what it learned, how it came about): the model it has with more trees, or a new one, by the rule for its kind."""
    known, spec, trees = _known(ctx, rows, days, before), model_spec(ctx, ctx.ops["policy"]["models"][kind]), _trees(ctx, kind)
    if trees and model is not None:
        new = known[known.index > since - days * DAY]
        if len(new) and (more := finetuned(model, new, trees)):
            return more, known, {"update": "fine-tuned", "trees_added": trees, "new_days": len(new)}
    return make_model(spec).fit(known), known, {"update": "fitted again"}


def _trees(ctx, kind: str) -> int | None:
    return (ctx.ops["policy"].get("finetune") or {}).get(kind)


def _score(low: float, high: float, real: float) -> float:
    return max(low - real, real - high)


def _loss(ctx, low: float, middle: float, high: float, real: float) -> float:
    return float(np.mean(pinball_daily(pd.Series([real]), pd.DataFrame([[low, middle, high]], columns=ctx.quantiles), ctx.quantiles)))


def bootstrap(ctx, start) -> None:
    """The first version of each model, and the errors of its warm-up: forecasts of the past, each by a model fitted before it."""
    start, warm, lanes = pd.Timestamp(start), ctx.ops["initial_validation"], {}
    for name, h in ctx.ops["horizons"].items():
        rows, model, origin, scores, losses = table(ctx, h["days"]), None, None, [], []
        for begin in pd.date_range(warm["start"], start - DAY, freq=warm["refit_every_days"] * DAY):
            model, _, _ = _update(ctx, h["model"], h["days"], rows, begin, model, origin)
            origin = begin
            over = rows.loc[begin:min(begin + (warm["refit_every_days"] - 1) * DAY, start - h["days"] * DAY)].dropna(subset=["y"])
            for (lo, mid, hi), y in zip(model.predict(over), over["y"]) if len(over) else ():
                scores.append(_score(lo, hi, y))
                losses.append(_loss(ctx, lo, mid, hi, y))
        lanes[name] = {"days": h["days"], "scores": scores[-PAST:], "issued": [], "log": [], "losses": [], "decisions": [], "reference": float(np.mean(losses)), "trial": None, "previous": None, "compared": None}
        lanes[name] |= _register(ctx, name, h["model"], start, "initial", rows)
        lanes[name]["log"] = [_entry(start, lanes[name], "initial")]
    ctx.store.set_state({"horizons_in_use": lanes})


def _entry(T, made: dict, reason: str) -> dict:
    return {"date": str(pd.Timestamp(T).date()), "version": made["version"], "reason": reason, "model": made["model"], **made["how"]}


def _register(ctx, name: str, kind: str, T, reason: str, rows, before: dict | None = None) -> dict:
    """Train one version and register it: what the state has to remember of it. `before`: the version it goes on from."""
    days, registry = ctx.ops["horizons"][name]["days"], _registry(ctx, name)
    model = since = None
    if before and before["model"] == kind:
        since = pd.Timestamp(before["trained"])
        if before["learned_days"] == days_learned(_known(ctx, rows, days, since)):  # old trees never forget a wrong number
            model = registry.model(before["version"])
    began = time.perf_counter()
    fitted, known, how = _update(ctx, kind, days, rows, T, model, since)
    version = registry.train_and_register(
        known, model_spec(ctx, ctx.ops["policy"]["models"][kind]), T.date(),
        {"day": str(T.date()), "reason": reason, "horizon_days": days, **_identity_tags(ctx), **how, **({"continues": before["version"]} if how["update"] == "fine-tuned" else {})},
        labels={**records.labels(ctx, "training", T.date(), trigger=records.trigger(reason), outcome="registered"), "horizon": f"{days} days"},
        fitted=(fitted, time.perf_counter() - began), experiment_id=evidence.auxiliary_experiment(ctx, "horizons"),
        about=f"Dự báo tổng nhu cầu của {days} ngày tới (mô hình học mức trung bình mỗi ngày). `@champion` là bản đang dùng, `@challenger` là bản đang chạy thử.")
    return {"version": version, "model": kind, "trained": str(T.date()), "learned_days": days_learned(known), "how": how}


def _whole(total: float) -> int:
    return int(np.floor(max(total, 0.0) + 0.5))


def _over(ctx, rows, issued: list, T, days: int) -> tuple[list, list]:
    """The forecasts still open, and those whose period is over with its real mean per day. One without a real number is dropped."""
    done, waiting = [], []
    for item in issued:
        first = pd.Timestamp(item["first"])
        if first > T - days * DAY:
            waiting.append(item)
        elif np.isfinite(real := rows["y"].get(first, np.nan)):
            done.append((item, float(real)))
    return waiting, done


def _issue(ctx, name: str, T, made: dict) -> dict:
    low, middle, high = (float(v) for v in _registry(ctx, name).predict(made["version"], ctx.frame.loc[[T]])[0])
    if not (np.isfinite([low, middle, high]).all() and low <= middle <= high):
        raise ValueError(f"Version {made['version']} for {name} has no forecast for {T.date()}")
    shown = (low, high) if not ctx.ops.get("calibration") else calibration.serve(low, middle, high, calibration.conformal_q(made["scores"], ctx.quantiles[0] + 1 - ctx.quantiles[-1]))
    return {"first": str(T.date()), "raw": [low, middle, high], "shown": [shown[0], middle, shown[1]]}


def _decided(lane: dict, T, what: str, **told) -> None:
    lane["decisions"] = [*lane["decisions"], {"date": str(T.date()), "event": what, **told}][-60:]


def _use(lane: dict, made: dict) -> dict:
    """Another version in use. The one before it is kept, so that a person can go back to it."""
    parts = ("version", "model", "trained", "learned_days", "how", "scores")
    return {**lane, "previous": {k: lane[k] for k in parts}, **{k: made[k] for k in parts if k in made}}


def _end_trial(ctx, lane: dict, T, rule: dict) -> dict:
    trial = lane["trial"]
    if len(trial["pairs"]) < rule["trial_periods"]:
        return lane
    ours, theirs = (float(np.mean(x)) for x in zip(*trial["pairs"]))
    won = policies.lower(theirs, ours)
    _decided(lane, T, "promote" if won else "reject", version=trial["version"], model=trial["model"], against=lane["version"], periods=len(trial["pairs"]), loss_in_use=ours, new_loss=theirs)
    if won:
        lane = _use(lane, trial)
        lane["log"] = [*lane["log"], _entry(T, trial, "trial won")][-60:]
    return {**lane, "trial": None}


def _maybe_compare(ctx, name: str, lane: dict, T, rows, rule: dict) -> dict:
    """The error has risen: is another model of the pool better for this period? The best one runs beside the one in use first."""
    from . import starting

    recent = lane["losses"][-rule["window_periods"]:]
    if lane["trial"] or len(recent) < rule["window_periods"] or np.mean(recent) <= rule["error_ratio"] * lane["reference"]:
        return lane
    if lane["compared"] and (T - pd.Timestamp(lane["compared"])).days < rule["rest_days"]:
        return lane
    days = ctx.ops["horizons"][name]["days"]
    lane["compared"], scores = str(T.date()), starting.compared(ctx, days, T, rule["compare_periods"] + days)[0]
    best = lowest(scores)[0]
    found = best != lane["model"] and policies.lower(scores[best], scores[lane["model"]])
    _decided(lane, T, "comparison", scores=scores, error_ratio=float(np.mean(recent)) / lane["reference"], decision=f"try {best}" if found else "no better model")
    if found:
        lane["trial"] = {**_register(ctx, name, best, T, "alert:error_too_high", rows), "issued": [], "pairs": [], "scores": lane["scores"], "since": str(T.date())}
    return lane


def _maybe_update(ctx, name: str, lane: dict, T, rows, reason: str) -> dict:
    days, gate = ctx.ops["horizons"][name]["days"], ctx.ops["policy"].get("update_gate")
    if pd.Timestamp(lane["trained"]) >= T:
        return lane
    if gate:
        known = _known(ctx, rows, days, T)
        on = known.index[-gate["holdout_days"]:]
        won, told = policies.better(gate, _registry(ctx, name).model(lane["version"]), known,
                                    lambda model, d: float(np.mean(pinball_daily(known.loc[d, "y"], pd.DataFrame(model.predict(known.loc[d]), index=d, columns=ctx.quantiles), ctx.quantiles))),
                                    on, spec=model_spec(ctx, ctx.ops["policy"]["models"][lane["model"]]), since=pd.Timestamp(lane["trained"]), trees_added=_trees(ctx, lane["model"]), lag=days)
        if not won:
            _decided(lane, T, "update_refused", version=lane["version"], reason=reason, **told)
            return lane
    made = _register(ctx, name, lane["model"], T, reason, rows, lane)
    _decided(lane, T, "updated", version=made["version"], against=lane["version"], reason=reason, **(told if gate else {}))
    lane = _use(lane, made)
    lane["log"] = [*lane["log"], _entry(T, made, reason)][-60:]
    return lane


def _forecast(ctx, name: str, T, lane: dict, reason: str | None, paused: bool = False) -> tuple[dict, dict, int]:
    """One model tonight: score the periods that are over, decide about models, forecast. Everything per day of the period."""
    days, rows, rule = ctx.ops["horizons"][name]["days"], table(ctx, ctx.ops["horizons"][name]["days"]), ctx.ops.get("horizon_rules")
    lane["issued"], done = _over(ctx, rows, lane["issued"], T, days)
    for item, real in done:
        lane["scores"] = [*lane["scores"], _score(item["raw"][0], item["raw"][2], real)][-PAST:]
        lane["losses"] = [*lane["losses"], _loss(ctx, *item["raw"], real)][-PAST:]
    if trial := lane["trial"]:
        trial = dict(trial)
        trial["issued"], ended = _over(ctx, rows, trial["issued"], T, days)
        ours = {item["first"]: _loss(ctx, *item["shown"], real) for item, real in done}
        for item, real in ended:
            trial["scores"] = [*trial["scores"], _score(item["raw"][0], item["raw"][2], real)][-PAST:]
            if item["first"] in ours:
                trial["pairs"] = [*trial["pairs"], [ours[item["first"]], _loss(ctx, *item["shown"], real)]]
        lane["trial"] = trial
        if not paused:
            lane = _end_trial(ctx, lane, T, rule)
    if rule and not paused:
        lane = _maybe_compare(ctx, name, lane, T, rows, rule)
    if reason and not paused:
        lane = _maybe_update(ctx, name, lane, T, rows, reason)
    said = _issue(ctx, name, T, lane)
    lane["issued"] = [*lane["issued"], said]
    if lane["trial"]:
        try:
            lane["trial"] = {**lane["trial"], "issued": [*lane["trial"]["issued"], _issue(ctx, name, T, lane["trial"])]}
        except Exception as exc:  # only the trial ends by it
            LOG.exception("%s: the trial of the model for %s days ends", T.date(), days)
            _decided(lane, T, "trial_failed", version=lane["trial"]["version"], fault=type(exc).__name__)
            lane["trial"] = None
    return lane, said, len(lane["scores"])


def rollback(ctx, name: str, T, *, reason: str, operator: str) -> dict:
    """Back to the version that was in use before for this period. Its trial ends. The caller pauses the automatic changes."""
    lanes = ctx.store.get_state().get("horizons_in_use") or {}
    if name not in lanes:
        raise ValueError(f"Không có mô hình cho kỳ '{name}'. Các kỳ: {', '.join(lanes) or 'không có'}.")
    lane = dict(lanes[name])
    if not (old := lane["previous"]):
        raise ValueError(f"Kỳ '{name}' chưa có phiên bản trước để quay về.")
    _registry(ctx, name).predict(old["version"], ctx.frame.tail(1))  # one that cannot be read fails here and not at night
    replaced = lane["version"]
    lane = {**lane, **old, "previous": None, "trial": None}
    lane["log"] = [*lane["log"], _entry(T, old, f"rollback: {reason}")][-60:]
    _decided(lane, T, "rollback", version=old["version"], replaced=replaced, reason=reason, operator=operator)
    ctx.store.set_state({"horizons_in_use": {**lanes, name: lane}})
    return {"restored": old["version"], "replaced": replaced}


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
            lane, said, completed = _forecast(ctx, name, T, dict(lanes[name]), reason, bool(ctx.store.get_state().get("automation_paused")))
            low, middle, high = said["shown"]
            recent = lane["losses"][-28:]
            lanes[name], period = lane, {"completed": completed, "model": lane["model"], "version": lane["version"], "trained": lane["trained"],
                                         **({"error_ratio": float(np.mean(recent)) / lane["reference"]} if len(recent) == 28 else {}),
                                         **({"trial": {k: lane["trial"][k] for k in ("model", "version", "since")} | {"periods": len(lane["trial"]["pairs"])}} if lane["trial"] else {})}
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
              *({"days": h["days"], **{k: lanes[name]["log"][-1][k] for k in ("model", "version", "date", "reason", "update")}} for name, h in ctx.ops["horizons"].items())]
    seen = (ctx.store.get_state().get("change_checks") or [None])[-1]
    return {"first": str(T.date()), "daily": daily, "periods": periods, "models": models,
            "change": {k: seen[k] for k in ("date", "unexplained", "strongest", "risen", "update") if k in seen} if seen else None}


def publish_aliases(ctx) -> None:
    """`@champion` of each model follows the committed state. Safe to repeat."""
    for name, lane in (ctx.store.get_state().get("horizons_in_use") or {}).items():
        with suppress(mlflow.exceptions.MlflowException, OSError):
            registry = _registry(ctx, name)
            if registry.version_of("champion") != lane["version"]:
                registry.set_alias("champion", lane["version"])
            trial = (lane.get("trial") or {}).get("version")
            if (now := registry.version_of("challenger")) != trial:
                registry.set_alias("challenger", trial) if trial else now and registry.delete_alias("challenger")
