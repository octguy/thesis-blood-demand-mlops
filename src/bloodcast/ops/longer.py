"""The models for the next 7 and the next 30 days, in the same nightly pipeline as the model for tomorrow.

`horizons` in the operations configuration names them, `{week: {days: 7, model: lightgbm}, month: {days: 30, model: ...}}`, each a
model of `policy.models`. What is standard for the model of tomorrow is standard for them: the same inputs, `make_model`, the training
window, the way of updating by kind, a version in the MLflow registry for each fit, an interval moved by its own latest errors, the
same life cycle (ops/lifecycle.py) and a way back (ops/controls.py). They hear the signals of the model of tomorrow, because its errors
are known first, and then each goes its own way: its own gate, comparison and trial, counted in periods that are over. A signal or a
day of the calendar that comes while a version is too new, watched or on trial waits. An own error that is high is told to people.

A row learns the mean demand per day over the `days` days that begin with it, so the settings of the daily models keep their meaning.
The total of a period is known only when it is over: a fit for T uses periods that end before T, and so does the interval.
The three answers agree with each other: a longer period is never below the shorter one inside it, and the days add up to the totals.
"""

from __future__ import annotations

import copy
import json
import logging
import time
from contextlib import suppress

import mlflow
import numpy as np
import pandas as pd

from ..models import finetuned, make_model
from . import calibration, evidence, lifecycle, policies, records, signals
from .daily import _identity_tags, memory_choice, model_spec, training_window
from .registry import Registry, days_learned
from .store import _now, issued_late

DAY = pd.Timedelta(days=1)
PAST = 365  # finished periods that move an interval: they overlap, so 56 of 30 days are hardly two independent ones (run_horizon_choice.py)
LOG = logging.getLogger("bloodcast.night")
TOLD = 1000  # decisions and versions kept: several years, so that nothing has to be counted twice
DONE = 60  # finished periods kept with who forecast them: enough for a comparison and for a version that is watched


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


def _known(ctx, rows: pd.DataFrame, days: int, before, memory=None) -> pd.DataFrame:
    """The periods that were over before `before`, all of them or those of the training window, or of this `memory`."""
    keep = rows.index <= before - days * DAY
    if window := training_window(ctx.ops, memory):
        keep &= rows.index >= before - window * DAY
    return rows[keep].dropna(subset=["y"])


def _update(ctx, kind: str, days: int, rows, before, model=None, since=None, memory=None):
    """(model, what it learned, how it came about): the model it has with more trees, or a new one, by the rule for its kind."""
    known, spec, trees = _known(ctx, rows, days, before, memory), model_spec(ctx, ctx.ops["policy"]["models"][kind]), _trees(ctx, kind)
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
    return float(lifecycle.loss([real], [[low, middle, high]], ctx.quantiles)[0])


def _level(ctx) -> pd.Series:
    return ctx.frame[f"level_{ctx.pcfg['features']['level_window']}"]


def bootstrap(ctx, start) -> None:
    """The first version of each model, and the errors of its warm-up: forecasts of the past, each by a model fitted before it."""
    start, warm, lanes, n = pd.Timestamp(start), ctx.ops["initial_validation"], {}, ctx.ops["monitoring"]["window_days"]
    for name, h in ctx.ops["horizons"].items():
        rows, model, origin, scores, losses = table(ctx, h["days"]), None, None, [], {}
        for begin in pd.date_range(warm["start"], start - DAY, freq=warm["refit_every_days"] * DAY):
            model, _, _ = _update(ctx, h["model"], h["days"], rows, begin, model, origin, h.get("learns_from"))
            origin = begin
            over = rows.loc[begin:min(begin + (warm["refit_every_days"] - 1) * DAY, start - h["days"] * DAY)].dropna(subset=["y"])
            for first, (lo, mid, hi), y in zip(over.index, model.predict(over), over["y"]) if len(over) else ():
                scores.append(_score(lo, hi, y))
                losses[first] = _loss(ctx, lo, mid, hi, y)
        share = pd.Series(losses) / _level(ctx).reindex(list(losses))
        lanes[name] = {"days": h["days"], "scores": scores[-PAST:], "issued": [], "done": [], "log": [], "decisions": [], "limit": lifecycle.limit(share, n), "trial": None, "previous": None,
                       "in_use_since": str(start.date()), "calendar_done": str(start.date()), "watch": None, "request": None, "compared": None}
        lanes[name] |= _register(ctx, name, h["model"], start, "initial", rows, memory=h.get("learns_from"))
        lanes[name]["log"] = [_entry(start, lanes[name], "initial")]
    ctx.store.set_state({"horizons_in_use": lanes})


def _entry(T, made: dict, reason: str) -> dict:
    return {"date": str(pd.Timestamp(T).date()), "version": made["version"], "reason": reason, "model": made["model"], **made["how"]}


def _register(ctx, name: str, kind: str, T, reason: str, rows, before: dict | None = None, memory=None, tune: bool = True) -> dict:
    """Train one version and register it: what the state has to remember of it. `before`: the version it goes on from, unless `tune` is False.
    `memory`: what it learns from, if there is a choice."""
    days, registry = ctx.ops["horizons"][name]["days"], _registry(ctx, name)
    model = since = None
    if before and tune and before["model"] == kind:
        since = pd.Timestamp(before["trained"])
        if before["learned_days"] == days_learned(_known(ctx, rows, days, since, memory)):  # old trees never forget a wrong number
            model = registry.model(before["version"])
    began = time.perf_counter()
    fitted, known, how = _update(ctx, kind, days, rows, T, model, since, memory)
    kept = lifecycle.remembering(ctx.ops, memory)
    how |= kept
    version = registry.train_and_register(
        known, model_spec(ctx, ctx.ops["policy"]["models"][kind]), T.date(),
        {"day": str(T.date()), "reason": reason, "horizon_days": days, **_identity_tags(ctx), **how, **({"continues": before["version"]} if how["update"] == "fine-tuned" else {})},
        labels={**records.labels(ctx, "training", T.date(), trigger=records.trigger(reason), outcome="registered"), "horizon": f"{days} days"},
        fitted=(fitted, time.perf_counter() - began), experiment_id=evidence.auxiliary_experiment(ctx, "horizons"),
        about=f"Dự báo tổng nhu cầu của {days} ngày tới (mô hình học mức trung bình mỗi ngày). `@champion` là bản đang dùng, `@challenger` là bản đang chạy thử.")
    return {"version": version, "model": kind, "trained": str(T.date()), "learned_days": days_learned(known), "how": how, **kept}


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
    return {"first": str(T.date()), "version": made["version"], "raw": [low, middle, high], "shown": [shown[0], shown[1]]}


def _decided(lane: dict, T, what: str, **told) -> None:
    lane["decisions"] = [*lane["decisions"], {"date": str(T.date()), "event": what, **told}][-TOLD:]


def _use(lane: dict, made: dict, T) -> dict:
    """Another version in use. The one before it is kept, so that a person can go back to it."""
    parts = ("version", "model", "trained", "learned_days", "how", "scores", "learns_from")
    return {**lane, "previous": {k: lane[k] for k in parts if k in lane}, **{k: made[k] for k in parts if k in made}, "in_use_since": str(T.date()), "watch": None}


class Period:
    """The life cycle of one of these models, in one night. `lane` is what the state keeps of it."""

    def __init__(self, ctx, name: str, T, lane: dict, rows: pd.DataFrame):
        self.ctx, self.name, self.T, self.lane, self.rows = ctx, name, T, lane, rows
        self.days, self.rule = ctx.ops["horizons"][name]["days"], ctx.ops["policy"]["life_cycle"]
        self.n = self.rule["periods"]

    def learn(self, before, memory=None) -> pd.DataFrame:
        return _known(self.ctx, self.rows, self.days, before, memory)

    def issued(self) -> pd.DataFrame:
        return lifecycle.issued_table(self.lane["done"], self.rows["y"], _level(self.ctx), self.ctx.quantiles)

    def end_trial(self) -> None:
        lane, T, trial = self.lane, self.T, self.lane["trial"]
        ours, theirs = (float(np.mean(x)) for x in zip(*trial["pairs"]))
        won = policies.lower(theirs, ours)
        _decided(lane, T, "promote" if won else "reject", version=trial["version"], model=trial["model"], against=lane["version"], periods=len(trial["pairs"]), loss_in_use=ours, new_loss=theirs)
        if won:
            lane = _use(lane, trial, T)
            lane["log"] = [*lane["log"], _entry(T, trial, "trial won")][-TOLD:]
        self.lane = {**lane, "trial": None}

    def may_compare(self) -> bool:
        """Two comparisons are `periods` newly finished periods apart."""
        issued, compared = self.issued(), self.lane["compared"]
        return len(issued) >= self.n and (compared is None or int((issued.index > pd.Timestamp(compared) - self.days * DAY).sum()) >= self.n)

    def update(self, reason: str) -> bool | None:
        ctx, T, lane = self.ctx, self.T, self.lane
        since, registry, kind = pd.Timestamp(lane["trained"]), _registry(ctx, self.name), lane["model"]
        trees = _trees(ctx, kind) if lane["learned_days"] == days_learned(self.learn(since, lane.get("learns_from"))) else None  # old trees never forget a wrong number
        passed, told = lifecycle.judge(self.rule, self.learn, T, self.days, registry.model(lane["version"]), model_spec(ctx, ctx.ops["policy"]["models"][kind]), since, trees, ctx.quantiles, memory_choice(ctx.ops, lane.get("learns_from")))
        if passed is None:
            return None
        if not passed:
            _decided(lane, T, "update_refused", version=lane["version"], reason=reason, **told)
            return False
        way = told.get("chosen", {})
        made = _register(ctx, self.name, kind, T, reason, self.rows, lane, way.get("learns_from", lane.get("learns_from")), way.get("update") != "fitted again")
        _decided(lane, T, "updated", version=made["version"], against=lane["version"], reason=reason, **told)
        self.lane = _use(lane, made, T)
        self.lane["log"] = [*self.lane["log"], _entry(T, made, reason)][-TOLD:]
        return True

    def compare(self, why: str, called: list[str]) -> None:
        ctx, T, lane = self.ctx, self.T, self.lane
        window = self.issued().tail(self.n)
        others = lifecycle.rivals(ctx, self.rows, self.learn, window.index, self.days, PAST, lane["model"], lane.get("learns_from"))
        seen, best, better = lifecycle.choose(lane["model"], window["shown_loss"].to_numpy(), others, ctx.ops["policy"]["models"])
        lane["compared"] = str(T.date())
        _decided(lane, T, "comparison", opened_by=why, signals=called, **seen, first_day=str(window.index[0].date()),
                 last_day=str((window.index[-1] + (self.days - 1) * DAY).date()), decision=f"try {best[0]}" if better else "no better model")
        if better:
            lane["trial"] = {**_register(ctx, self.name, best[0], T, lifecycle.reason_of(called), self.rows, memory=best[1]), "issued": [], "pairs": [], "scores": others[best]["errors"], "since": str(T.date())}

    def act(self) -> None:
        """Everything but the end of a trial."""
        T, used = self.T, pd.Timestamp(self.lane["in_use_since"])
        if self.lane["trial"]:
            return
        if watch := self.lane["watch"]:
            issued = self.issued()
            mine = issued[issued["version"] == watch["version"]].head(self.n)
            if len(mine) < self.n:
                return
            self.lane["watch"] = None
            if signals.high(mine["loss"], self.n, self.lane["limit"])[0]:
                self.compare(lifecycle.STILL_WRONG, watch["signals"])
                if self.lane["trial"]:
                    return
        due = policies.refit_day(self.ctx.ops, T)
        if asked := self.lane["request"]:
            if not self.may_compare():
                return  # a refusal has to be answered the same night, so the update waits too
            called = asked["signals"]
            if (passed := self.update(lifecycle.reason_of(called))) is None:
                return
            self.lane["request"], self.lane["calendar_done"] = None, str(due.date())
            if passed:
                self.lane["watch"] = {"version": self.lane["version"], "since": str(T.date()), "signals": called}
            else:
                self.compare(lifecycle.REFUSED, called)
        elif due > pd.Timestamp(self.lane["calendar_done"]) and (used >= due or self.update("calendar") is not None):
            self.lane["calendar_done"] = str(due.date())


def hear(lane: dict, rang: list[str] | None, T) -> dict:
    """One request at a time: the signals of tomorrow that started something, since the earliest of them. It ends with an attempt to update,
    or when another version comes into use after that night. It is kept before anything else, so that no fault can lose it."""
    asked = lane["request"]
    if asked and pd.Timestamp(lane["in_use_since"]) > pd.Timestamp(asked["since"]):
        asked = None
    if rang:
        asked = asked or {"since": str(T.date()), "signals": []}
        asked = {**asked, "signals": list(dict.fromkeys([*asked["signals"], *rang]))}
    return {**lane, "request": asked}


def _forecast(ctx, name: str, T, lane: dict, rang: list[str] | None, paused: bool = False) -> tuple[dict, dict]:
    """One model tonight: score the periods that are over, decide about models, forecast. Everything per day of the period."""
    days, rows = ctx.ops["horizons"][name]["days"], table(ctx, ctx.ops["horizons"][name]["days"])
    lane["issued"], done = _over(ctx, rows, lane["issued"], T, days)
    for item, real in done:
        lane["scores"] = [*lane["scores"], _score(item["raw"][0], item["raw"][2], real)][-PAST:]
    lane["done"] = [*lane["done"], *(item for item, _ in done if not item.get("late"))][-DONE:]
    if trial := lane["trial"]:
        trial = dict(trial)
        trial["issued"], ended = _over(ctx, rows, trial["issued"], T, days)
        ours = {item["first"]: _loss(ctx, item["shown"][0], item["raw"][1], item["shown"][1], real) for item, real in done}
        for item, real in ended:
            trial["scores"] = [*trial["scores"], _score(item["raw"][0], item["raw"][2], real)][-PAST:]
            if item["first"] in ours and not item.get("late"):
                trial["pairs"] = [*trial["pairs"], [ours[item["first"]], _loss(ctx, item["shown"][0], item["raw"][1], item["shown"][1], real)]]
        lane["trial"] = trial
    if ctx.ops["policy"].get("life_cycle") and not paused:
        for what in ("trial", "act"):
            if what == "act":
                lane = hear(lane, rang, T)  # after a trial that ended tonight: its new version answers older requests, not this one
            kept = copy.deepcopy(lane)
            try:
                mine = Period(ctx, name, T, lane, rows)
                if what == "act":
                    mine.act()
                elif lane["trial"] and len(lane["trial"]["pairs"]) >= mine.n:
                    mine.end_trial()
                lane = mine.lane
            except Exception as fault:  # the version in use goes on
                LOG.exception("%s: the life cycle of the model for %s days stopped at %s. The version in use goes on", T.date(), days, what)
                lane = kept
                _decided(lane, T, "life_cycle_failed", version=lane["version"], step=what, fault=type(fault).__name__)
    # What a live system issues after its day has begun helped nobody: it is shown, and is no evidence about any model.
    late = {"late": True} if ctx.store.get_state().get("run_mode") == "live" and issued_late(_now(), str(T.date())) else {}
    said = _issue(ctx, name, T, lane) | late
    lane["issued"] = [*lane["issued"], said]
    if lane["trial"]:
        try:
            lane["trial"] = {**lane["trial"], "issued": [*lane["trial"]["issued"], _issue(ctx, name, T, lane["trial"]) | late]}
        except Exception as exc:  # only the trial ends by it
            LOG.exception("%s: the trial of the model for %s days ends", T.date(), days)
            _decided(lane, T, "trial_failed", version=lane["trial"]["version"], fault=type(exc).__name__)
            lane["trial"] = None
    return lane, said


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
    lane = {**lane, **old, "previous": None, "trial": None, "watch": None, "request": None, "in_use_since": str(pd.Timestamp(T).date())}
    lane["log"] = [*lane["log"], _entry(T, old, f"rollback: {reason}")][-TOLD:]
    _decided(lane, T, "rollback", version=old["version"], replaced=replaced, reason=reason, operator=operator)
    ctx.store.set_state({"horizons_in_use": {**lanes, name: lane}})
    return {"restored": old["version"], "replaced": replaced}


def night(ctx, T, plan: dict | None, tomorrow: int, rang: list[str] | None, champion: str) -> dict:
    """The forecasts of the longer periods that begin on T, as a plan for the page. `rang`: the signals of tomorrow that started something.
    `plan`: the days by the weekdays of the last weeks (ops/outlook.py); only its shape is used, to spread the totals over the days.
    `champion`: the version that forecasts tomorrow, so that the page can name all models in one list."""
    lanes = ctx.store.get_state()["horizons_in_use"]
    longest = max(h["days"] for h in ctx.ops["horizons"].values())
    shape = np.asarray((plan or {}).get("daily") or [1] * longest, dtype=float)[:longest]
    daily, periods = [tomorrow], {}
    for name, h in ctx.ops["horizons"].items():
        days, had = h["days"], sum(daily)
        try:
            lane, said = _forecast(ctx, name, T, copy.deepcopy(lanes[name]), rang, bool(ctx.store.get_state().get("automation_paused")))
            (low, high), middle = said["shown"], said["raw"][1]
            n = ctx.ops["monitoring"]["window_days"]
            recent = lifecycle.issued_table(lane["done"], table(ctx, days)["y"], _level(ctx), ctx.quantiles)["loss"].tail(n)
            lanes[name], period = lane, {"completed": len(lane["scores"]), "model": lane["model"], "version": lane["version"], "trained": lane["trained"],
                                         **({"error_ratio": float(recent.mean()) / lane["limit"]} if len(recent) == n else {}),
                                         **({"waiting": True} if lane["request"] else {}),
                                         **({"trial": {k: lane["trial"][k] for k in ("model", "version", "since")} | {"periods": len(lane["trial"]["pairs"])}} if lane["trial"] else {})}
        except Exception as exc:  # the forecast for tomorrow never waits for a longer one
            LOG.exception("%s: the model for %s days failed. Its total comes from the same weekdays of the last weeks", T.date(), days)
            lanes[name] = hear(lanes[name], rang, T)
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
    models = [{"days": 1, "model": how["model"], "version": champion, "date": trained["date"], "reason": how["reason"], "update": how.get("update", "fitted again"), **({"learns_from": how["learns_from"]} if "learns_from" in how else {})},
              *({"days": h["days"], **{k: lanes[name]["log"][-1][k] for k in ("model", "version", "date", "reason", "update", "learns_from") if k in lanes[name]["log"][-1]}} for name, h in ctx.ops["horizons"].items())]
    life = ctx.store.get_state().get("life") or {}
    seen = (life.get("looks") or [None])[-1]
    return {"first": str(T.date()), "daily": daily, "periods": periods, "models": models,
            "life": {**({"watch": life["watch"]} if life.get("watch") else {}), **{k: v for k, v in life["now"].items() if k in ("still_open", "alert", "trial", "again") and v and not (k == "again" and ctx.store.get_state().get("automation_paused"))},
                     **({"look": {k: seen[k] for k in ("date", "unexplained", "strongest", "risen") if k in seen}} if seen else {})} if life.get("now") else None}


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
