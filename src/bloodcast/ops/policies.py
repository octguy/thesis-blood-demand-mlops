"""The operating policies of docs/giao-thuc-2019-v2.md inside the nightly loop: what a night does to its models.

The `policy` block of the operations configuration switches this on, and replaces the `retraining` block:
- `once` (A):      the first model serves for ever.
- `checked` (S1):  as A, and every night looks at the data first, as below (docs/giao-thuc-phuong-phap.md, part IV).
- `adjusted` (S2): as S1, and the interval is adjusted every night. Still nothing is fitted again.
- `scheduled` (B): the model in use is fitted again every `cadence_days`, counted from the first day of operation.
- `pool` (C):      as B, and an open `upper_misses` alert makes the loop compare every model of `models`. The best one,
                   if better than the one in use, runs next to it for `shadow_days` and then replaces it if it won.
Instead of `kind`, `level` (A, S1, S2, B or C) takes the configuration of the full system and leaves out what that level does not do.
With `refit_gate` (optional; protocol, change 60) a scheduled refit replaces the copy before it only if both forecast the
`window_days` days before it alike: a mean distance over the quantiles above `tolerance` keeps the old copy until the next
refit. That holds for the model in use, the one in shadow and every model of a comparison, as if each had been in use all year.
`starting_model` (optional, instead of `model`) is a name in `models`, or `auto`: the system compares them first (ops/starting.py).
With `training_window` (optional) every fit learns from that many of the last days; `all`, or nothing, is the whole history.
With `update` (optional) the way of updating follows the kind of the model: `linear` and `trees` are each `refit` or `fine-tune`, and
`trees_added` says how many trees fine-tuning adds. `resolve` turns it into `finetune`.
With `retrain_on_change` (optional) a feature that changed starts an update by itself, between those of the calendar (ops/change.py).
With `update_gate` (optional, instead of `refit_gate`) a new version replaces the one in use only if it forecasts better. The same way of
updating is tried without the last `holdout_days` days, and both forecast those: neither has learned them. No better: the version in
use stays, and nothing is registered.
With `compare_on: shown` (optional) models are compared, before and during a trial, on the interval that people see, not on the raw one.
With `finetune` (optional; {model: trees}) an update of that model does not fit it again from nothing: it keeps the trees it has and
adds this many, learned from the days since the fit before. A held-back update is not built on. It is fitted again from nothing, like
every other model, at the first fit of the warm-up and of operation, when the new days do not give all the trees
(models.finetuned), and when a day that the version in use learned from was corrected since: old trees never forget a wrong number.
A comparison makes the copies of every model from the numbers as they are known that night.
The alerts that only tell people (INFORMATION: error, coverage, low demand, shift of demand) may stand beside it. They never
start, block or change a comparison, a refit, a trial or a switch.
`run_day` still scores, raises alerts, adjusts the interval, forecasts and writes. The numbers come from the
configuration only: the block above, `monitoring` (window and level of the alert), `calibration` and
`initial_validation`, which is the warm-up: its first day starts the refit calendar used before operation begins.
A missing number is an error, never a default.

Before anything else, a night of every policy but `once` looks at the data the way the person's checklist does (changes 1, 2,
6 and 11 to 13 at the end of the protocol). A day without a number stops the night, however old it is, until the number
arrives or a person marks the day as unknown (ops/entry.py); only then is it filled. A row for a day that cannot have
arrived yet stops it too (received.refuse_later). A total of zero or outside [level / ratio, level * ratio] on the newest or a corrected day
stops the night until a person corrects the number or confirms it (ops/entry.py). The usual level is the
`level_window` of the features. Weather that a day lacks is taken from the last day that has it, and recorded.

Every decision for day T uses days before T. Days without real demand (`ctx.imputed`) are in no training set and in no
count. bloodcast.policy computes the same policies from stored forecasts. Only its definition of "equal", and with it which
of several equal models comes first, is used here, so each checks the other.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
from mlflow.entities import Metric, Param

from .. import development
from ..models import TREE_KINDS, finetuned, make_model
from ..policy import ROUNDING, beyond_rounding, lowest, served_quantiles
from ..run_tags import HIDDEN
from ..tracking import FINISHED
from ..validate import DataValidationError
from . import baseline, evidence, received, records
from .monitor import PSI
from .registry import days_learned
from .daily import _challenger_calibration, _data_tag, _identity_tags, _remember_version, _train, model_spec

NUMBERS = {
    "once": set(),
    "checked": {"extreme_value_ratio"},
    "adjusted": {"extreme_value_ratio"},
    "scheduled": {"cadence_days", "extreme_value_ratio"},
    "pool": {"cadence_days", "extreme_value_ratio", "comparison_days", "recheck_days", "shadow_days", "margin_percent", "models"},
}
AUTOMATION = {"A": "once", "S1": "checked", "S2": "adjusted", "B": "scheduled", "C": "pool"}  # `policy.level`: how much is automatic
FIXED, RAW = ("once", "checked", "adjusted"), ("once", "checked")  # kinds that never fit again, and that serve the raw interval
# Settings of the usual retraining, gate and shadow that never start any of them.
NO_REVIEW = {"schedule_days": None, "trigger_rules": [], "shadow_days": math.inf}
ALERT = "upper_misses"  # the only alert that a policy acts on: it opens a comparison
# Alerts that only tell people (optional). Nothing in this module acts on them. The error and the coverage have one level or two.
LEVELS = {"error": ("score_ratio_warning", "score_ratio_critical"), "coverage": ("coverage_drop", "coverage_drop_critical")}
SHIFT = ("psi_warning", "psi_critical")  # both or neither
INFORMATION = {*LEVELS["error"], *LEVELS["coverage"], *SHIFT, "lower_misses"}
LEAST_HELD_OUT = 14  # days a version must have been in use before a new one can be held against it
RECORDED = ("comparison", "proposal", "promote", "reject", "refit_invalid", "refit_blocked")  # a training run already records each fit


def _at_level(ops: dict) -> None:
    """`policy.level` in place of `policy.kind`: one configuration describes the full system, and the level says how much of it is on.
    What a lower level does not do is taken out here, so that nothing further on can act on it. The pool, the calendar and the way of
    updating stay at every level: the first model is chosen with them, in the same way, whatever the level."""
    policy = ops["policy"]
    if (level := policy["level"]) not in AUTOMATION:
        raise ValueError(f"policy.level is one of {', '.join(AUTOMATION)}")
    kind = AUTOMATION[level]
    if policy.get("kind", kind) != kind:
        raise ValueError("policy: give `level` or `kind`, not both")
    policy["kind"] = kind
    if kind != "pool":
        for key in ("retrain_on_change", "compare_on", *(("update_gate",) if kind in FIXED else ()), *(("extreme_value_ratio",) if kind == "once" else ())):
            policy.pop(key, None)
        ops.pop("horizon_rules", None)
        ops["monitoring"]["rules"].pop(ALERT, None)
    if kind in RAW:
        ops["calibration"] = None


def resolve(ops: dict) -> None:
    """Fill `model` from `policy.starting_model`, and `policy.finetune` from `policy.update`, the rule by kind of model.
    A configuration without them stays as it is."""
    policy = ops.get("policy") or {}
    if policy.get("level") is not None:
        _at_level(ops)
    if (first := policy.get("starting_model")) is not None and "model" not in ops:
        if first != "auto" and first not in (policy.get("models") or {}):
            raise ValueError("policy.starting_model is `auto` or a name in policy.models")
        # With `auto` this is only a place holder until ops/starting.py has compared them, or has read what it chose.
        ops["model"] = policy["models"][next(iter(policy["models"])) if first == "auto" else first]
    if (way := policy.get("update")) is None:
        return
    if set(way) - {"trees_added"} != {"linear", "trees"} or way["linear"] != "refit" or way["trees"] not in ("refit", "fine-tune"):
        raise ValueError("policy.update needs `linear: refit` (a linear model is solved again each time) and `trees: refit` or `trees: fine-tune`")
    if (way["trees"] == "fine-tune") != (type(way.get("trees_added")) is int and way["trees_added"] > 0):
        raise ValueError("policy.update: `trees_added`, a whole number above 0, belongs to `trees: fine-tune`")
    models = policy.get("models") or {ops["model"].get("name"): ops["model"]}
    chosen = {name: way["trees_added"] for name, spec in models.items() if spec.get("kind") in TREE_KINDS} if way["trees"] == "fine-tune" else {}
    if policy.get("finetune") not in (None, chosen):
        raise ValueError("policy: give `update` or `finetune`, not both")
    if chosen:
        policy["finetune"] = chosen


def check(ops: dict, start=None) -> None:
    """Refuse a configuration that leaves a number of the policy to be guessed, or says two different things."""
    resolve(ops)
    policy, warm_up, begins = ops["policy"], ops["initial_validation"], pd.Timestamp(ops["simulation"]["start"])
    if policy.get("kind") not in NUMBERS:
        raise ValueError(f"policy.kind must be one of {sorted(NUMBERS)}")
    wanted, given = {"kind"} | NUMBERS[policy["kind"]], {k for k, v in policy.items() if v is not None}
    by_level = policy.get("level") is not None
    if by_level:  # these stay in the configuration at every level, see `_at_level`
        given -= {"level", *(NUMBERS["pool"] - NUMBERS[policy["kind"]])}
    if policy["kind"] not in FIXED and (gate := policy.get("refit_gate")) is not None:  # optional
        given.remove("refit_gate")
        if set(gate) != {"tolerance", "window_days"} or not (gate["tolerance"] >= 0 and math.isfinite(gate["tolerance"])) or not (isinstance(gate["window_days"], int) and gate["window_days"] > 0):
            raise ValueError("policy.refit_gate needs a tolerance of at least 0 and a whole number of window_days, and nothing else")
    if (policy["kind"] not in FIXED or by_level) and (trees := policy.get("finetune")) is not None:  # optional
        given.remove("finetune")
        models = policy.get("models") or {ops["model"].get("name"): ops["model"]}
        if not trees or any((models.get(name) or {}).get("kind") not in TREE_KINDS or type(n) is not int or n <= 0 for name, n in trees.items()):
            raise ValueError("policy.finetune names models of trees of this policy, each with a whole number of trees above 0")
    if policy["kind"] not in FIXED or by_level:  # optional
        given -= {"update"}
        if "starting_model" in given:
            given.remove("starting_model")
            given.discard("starting_days")
            if not (policy["kind"] == "pool" or by_level) or (policy["starting_model"] == "auto") != (type(policy.get("starting_days")) is int and policy["starting_days"] >= 28):
                raise ValueError("policy.starting_days, a whole number of at least 28 days, belongs to `starting_model: auto` of a pool")
        if "training_window" in given:
            given.remove("training_window")
            window = policy["training_window"]
            if window != "all" and not (type(window) is int and window >= policy["cadence_days"]):
                raise ValueError("policy.training_window is `all` or a whole number of days, no shorter than cadence_days")
        if "compare_on" in given:
            given.remove("compare_on")
            if policy["compare_on"] not in ("raw", "shown") or (policy["compare_on"] == "shown" and not ops.get("calibration")):
                raise ValueError("policy.compare_on is `raw`, or `shown` where there is a calibration")
        if "update_gate" in given:
            given.remove("update_gate")
            gate = policy["update_gate"]
            if "refit_gate" in policy or set(gate) != {"holdout_days", "margin_percent"} or type(gate["holdout_days"]) is not int or gate["holdout_days"] < LEAST_HELD_OUT or not 0 <= gate["margin_percent"] < 100:
                raise ValueError(f"policy.update_gate needs holdout_days of at least {LEAST_HELD_OUT} and a margin_percent, and stands instead of refit_gate")
        if "retrain_on_change" in given:
            from . import change

            given.remove("retrain_on_change")
            change.check(policy["retrain_on_change"])
    if wanted != given:
        raise ValueError(f"policy: missing {sorted(wanted - given)}, unknown {sorted(given - wanted)}")
    if not 0 < policy.get("extreme_value_ratio", 1) < math.inf:
        raise ValueError("policy.extreme_value_ratio must be a finite number above 0")
    if "calibration" not in ops:
        raise ValueError("calibration must be given; null serves the raw interval")
    missing = [f"initial_validation.{k}" for k in ("start", "end", "refit_every_days") if warm_up.get(k) is None]
    missing += [f"calibration.{k}" for k in ("window_days", "gamma") if ops["calibration"] and ops["calibration"].get(k) is None]
    if policy["kind"] == "pool" and ops["monitoring"]["rules"].get(ALERT) is None:
        missing.append(f"monitoring.rules.{ALERT}")
    if missing:
        raise ValueError(f"Missing in the configuration: {', '.join(missing)}")
    monitoring, rules = ops["monitoring"], {k for k, v in ops["monitoring"]["rules"].items() if v is not None}
    known = INFORMATION | ({ALERT} if policy["kind"] == "pool" else set())
    if len(rules & {*SHIFT}) == 1:
        raise ValueError(f"monitoring.rules: the alert about the shift of demand needs both {' and '.join(SHIFT)}")
    for name, pair in LEVELS.items():
        first, second = (monitoring["rules"].get(k) for k in pair)
        # A level that lies beyond the critical one can never be seen, and of one that is measured nobody knows where it will lie.
        if None not in (first, second) and (isinstance(first, str) or isinstance(second, str) or first >= second):
            raise ValueError(f"monitoring.rules: {pair[0]} of the {name} may never be reached before {pair[1]}. Give one of the two")
    if extra := [*(k for k in monitoring if k not in ("window_days", "rules", *PSI)), *(f"rules.{k}" for k in sorted(rules - known))]:
        raise ValueError(f"monitoring: policy {policy['kind']} has no use for {', '.join(extra)}")
    for said in ops["simulation"].get("answers") or []:
        if set(said) != {"day", "unknown", "by"} or said["unknown"] is not True or not str(said["by"]).strip():
            raise ValueError("simulation.answers: each answer needs a day, `unknown: true` and the name (`by`) it is given under")
    days = len(pd.date_range(warm_up["start"], warm_up["end"]))
    if pd.Timestamp(warm_up["end"]) + pd.Timedelta(days=1) != begins or (start is not None and pd.Timestamp(start) != begins):
        raise ValueError("Operation must begin on simulation.start, the day after the warm-up ends")
    if ops["calibration"] and days < ops["calibration"]["window_days"]:
        raise ValueError("The warm-up is shorter than the calibration window")
    if policy["kind"] in RAW and ops["calibration"]:
        raise ValueError(f"Policy '{policy['kind']}' serves the raw interval: calibration must be null")
    if policy["kind"] == "adjusted" and not ops["calibration"]:
        raise ValueError("Policy 'adjusted' adjusts the interval: calibration must be given")
    if policy["kind"] not in FIXED and warm_up["refit_every_days"] != policy["cadence_days"]:
        raise ValueError("The warm-up must use the cadence of the policy")
    if policy["kind"] == "pool" and (
        any(spec.get("name") != name for name, spec in policy["models"].items())
        or policy["models"].get(ops["model"].get("name")) != ops["model"]
    ):
        raise ValueError("policy.models must hold every model under its own name, the starting model included")


def check_features(ops: dict, pcfg: dict) -> None:
    if received.asks(ops) and not pcfg["features"].get("level_window"):
        raise ValueError("Missing in the pipeline configuration: features.level_window, the usual level the newest day is held against")


def unusual_reason(value: float, level: float, ratio: float) -> str:
    if value == 0:
        return "Tổng bằng 0 túi."
    factor = f"{ratio:g}".replace(".", ",")
    if value < level / ratio:
        return f"Tổng thấp hơn 1/{factor} mức thường ngày."
    return f"Tổng cao hơn {factor} lần mức thường ngày."


class UnusualValue(DataValidationError):
    """A newly received day has a value that a person has to look at. No forecast was made."""

    def __init__(self, day: pd.Timestamp, value: float, level: float, ratio: float):
        self.day, self.value, self.level, self.ratio = day, value, level, ratio
        why = unusual_reason(value, level, ratio)
        if math.isfinite(level):
            why += f" Mức nền {level:.1f} túi."
        super().__init__(f"{day.date()}: {value:g} túi là bất thường. {why} Sửa số nếu sai; "
                         f"nếu đúng thì xác nhận trên trang nhập số liệu, hoặc: python -m bloodcast.ops.entry confirm --config CONFIG --day {day.date()} --by NAME")


class InvalidForecast(DataValidationError):
    """A model in use answered with something that is no forecast. The night stops and nothing of it is kept."""


class UnknownDays(DataValidationError):
    """Days up to yesterday have no number, and nobody has said that it is unknown. No forecast was made."""

    def __init__(self, days: list[pd.Timestamp]):
        self.days = days
        super().__init__(f"Chưa có số liệu và chưa ai xác nhận: {', '.join(str(d.date()) for d in days)}. Nhập số nếu có; nếu chưa có thì ghi "
                         "\"chưa biết\" cho từng ngày: python -m bloodcast.ops.entry add --config CONFIG --day NGÀY --unknown --by NAME")


def study_unusual(value: float, level: float, ratio: float) -> bool:
    """The published protocol checked only zero and the upper bound."""
    return value == 0 or value > ratio * level


def unusual(value: float, level: float, ratio: float) -> bool:
    return study_unusual(value, level, ratio) or value < level / ratio


def beyond(ctx, day) -> tuple[float, float] | None:
    """The value of `day` and the usual level before it, if a person has to look at it. The entry page asks with it too."""
    features = ctx.pcfg["features"]
    window = features["level_window"]
    value, level = float(ctx.total[day]), float(ctx.frame[f"level_{window}"].get(day, math.nan))
    if math.isnan(level):  # Other predictors can discard a row that already has enough history for this check.
        before = ctx.total[ctx.total.index < day].iloc[-window:]
        if len(before) >= features.get("level_min_periods", min(window, 28)):
            level = before.mean()
    check_value = study_unusual if getattr(ctx, "study_protocol", False) else unusual
    return (value, level) if check_value(value, level, ctx.ops["policy"]["extreme_value_ratio"]) else None


def look_at_data(ctx, T, news=None) -> list[dict]:
    """Stop the night if a person has to look at the data first. Returns what they have confirmed for this night."""
    if not received.asks(ctx.ops):
        return []
    confirmed = look_for_gaps(ctx, T)
    yesterday = T - pd.Timedelta(days=1)
    days = [yesterday]
    if news and not getattr(ctx, "study_protocol", False):
        days.extend(d for d in map(pd.Timestamp, news["late"] + news["changed"]) if d < yesterday)
    for day in days:
        if said := look_at_newest(ctx, T, day):
            confirmed.append(said)
    return confirmed


def look_for_gaps(ctx, T) -> list[dict]:
    """Stop if a day before T has no number and is not marked as unknown. Returns the marks no earlier night has used."""
    demand = ctx.data.demand[ctx.data.demand["series"] == ctx.target]
    known = set(demand.loc[demand["y"].notna(), "date"])
    first = ctx.pcfg["source"].get("start_date") or demand["date"].min()  # the first day may be the one that is missing
    absent = [d for d in pd.date_range(first, T - pd.Timedelta(days=1)) if d not in known]
    if not absent:
        return []
    marks = received.marked_unknown(ctx.store.path, T)
    if unmarked := [d for d in absent if str(d.date()) not in marks]:
        if ctx.pcfg["source"]["name"] == "zenodo_platelet":
            received.check_weeks(demand["date"].max(), T - pd.Timedelta(days=1))
        raise UnknownDays(unmarked)
    used = {(e["day"], e["at"]) for e in (json.loads(r["details"]) for r in ctx.store.query("SELECT details FROM model_events WHERE event = 'value_confirmed'"))}
    said = [marks[str(d.date())] for d in absent]
    return [{"day": m["day"], "value": None, "level": None, "ratio": None, "by": m["entered_by"], "at": m["entered_at"]} for m in said if (m["day"], m["entered_at"]) not in used]


def look_at_newest(ctx, T, day=None) -> dict | None:
    """Check a newly received value against confirmations available by night T."""
    if day is None:
        day = T - pd.Timedelta(days=1)
    ratio = ctx.ops["policy"]["extreme_value_ratio"]
    if day in ctx.imputed:
        return None  # no value came, and look_for_gaps has asked about that
    if not (found := beyond(ctx, day)):
        return None
    value, level = found
    said = received.confirmation(ctx.store.path, day, T)
    if said is None or (said["emergency"], said["regular"]) != tuple(received.both_numbers(ctx.pcfg["source"], ctx.data.demand).loc[day]):
        raise UnusualValue(day, value, level, ratio)
    return {"day": str(day.date()), "value": value, "level": level, "ratio": ratio, "by": said["entered_by"], "at": said["entered_at"]}


def record_inputs(ctx, T, news: dict | None, confirmed: list[dict]) -> None:
    """What was unusual about the data of this night and did not stop it, inside its transaction."""
    version = ctx.store.get_state()["champion"]
    for said in confirmed:
        ctx.store.event(T.date(), "value_confirmed", version, **said)
    columns, came = ctx.pcfg["features"].get("exogenous") or [], [d for k in ("new", "late", "changed") for d in (news or {}).get(k, [])]
    for column in columns:
        known = ctx.data.exog[column].dropna().index
        for day in map(pd.Timestamp, came):
            if day not in known:
                used = known[known < day].max()
                ctx.store.event(T.date(), "weather_filled", version, day=str(day.date()), column=column, taken_from=str(used.date()))
                logging.getLogger("bloodcast.night").warning("%s has no %s: that of %s is used", day.date(), column, used.date())


def lower(a: float, b: float) -> bool:
    """Is loss `a` below `b`? Values equal up to rounding, as bloodcast.policy defines it, are a tie, so not lower."""
    return bool(a < b) and not math.isclose(a, b, rel_tol=ROUNDING)


def valid(quantiles) -> bool:
    """Three finite quantiles in increasing order. Equal ones pass: demand cannot be negative, so two can both be 0."""
    q = np.asarray(quantiles, dtype=float).ravel()
    return len(q) == 3 and bool(np.isfinite(q).all() and (np.diff(q) >= 0).all())


def trial_fault(ctx, T, version: str, row) -> str | None:
    """What is wrong with the forecast of a model on trial, or None."""
    try:
        said = np.asarray(ctx.registry.predict(version, row), dtype=float).ravel()
    except Exception as exc:  # whatever it is, only the trial may end by it
        return type(exc).__name__
    return None if valid(said) else f"{said.tolist()} are not three finite quantiles in increasing order"


def refit_day(ops: dict, day) -> pd.Timestamp:
    """The last day of the shared refit calendar up to `day`. The calendar starts again on the first day of operation."""
    begins, warm_up = pd.Timestamp(ops["simulation"]["start"]), pd.Timestamp(ops["initial_validation"]["start"])
    first = begins if day >= begins else warm_up
    if day < first:
        raise ValueError(f"{day.date()} is before the warm-up")
    return day - pd.Timedelta(days=(day - first).days % ops["policy"]["cadence_days"])


def first_fit(ctx, version: str, warm_up_seconds: float) -> dict:
    """Details of the first model's `train` event: the model and what fitting it and the warm-up took."""
    warm_up = ctx.ops["initial_validation"]
    fits = pd.date_range(warm_up["start"], warm_up["end"], freq=pd.Timedelta(days=warm_up["refit_every_days"]))
    return {"model": ctx.ops["model"]["name"], "fits": 1, "fit_seconds": ctx.registry.fit_seconds[version],
            "warm_up_fits": len(fits), "warm_up_seconds": warm_up_seconds, **_data_tag(ctx),
            **({"starting_model": made["day"]} if (made := ctx.store.get_state().get("starting_models")) else {})}


@dataclass
class InUse:
    """What the loop carries from night to night about its models."""

    champion: str
    champion_spec: dict
    trained_until: pd.Timestamp
    challenger: str | None
    challenger_spec: dict | None
    shadow_start: pd.Timestamp | None
    shadow_scores: list
    cal_state: dict
    update_reason: str | None = None  # why the models are updated tonight, if they are


def _as_of(ctx, version: str) -> pd.Timestamp:
    return pd.Timestamp(ctx.store.get_state()["runs"][version]["as_of"])


FEW = "the new days gave too few trees"


def trees(ops: dict, name: str) -> int | None:
    """How many trees an update adds to this model. None: an update fits it again from nothing."""
    return (ops["policy"].get("finetune") or {}).get(name)


def _continued(ctx, spec: dict, before: tuple, as_of):
    """`before`: a fitted model and its day. The same model after an update that learns only the days since then, or None if those
    are too few for it."""
    train = _train(ctx, as_of)
    return finetuned(before[0], train[train.index >= before[1]], trees(ctx.ops, spec["name"]))


def _fit(ctx, spec: dict, as_of, cost: dict, extra: str = "", before: tuple | None = None):
    """The model fitted on the days before `as_of`, or None if it gives no valid forecast. `cost` also keeps what each fit
    learned from: the model, the first day it may forecast and the last day it was trained on. `extra`: another name there.
    `before`: the copy in use and its day, which a model that is fine-tuned goes on from."""
    train = _train(ctx, as_of)
    began = time.perf_counter()
    due = bool(before) and trees(ctx.ops, spec["name"]) is not None
    tuned = _continued(ctx, spec, before, as_of) if due else None
    model = tuned or make_model(model_spec(ctx, spec)).fit(train)
    if trees(ctx.ops, spec["name"]):  # the copy says how it came about, for the version that may be made of it
        model.last_update = {"update": "fine-tuned", "trees_added": trees(ctx.ops, spec["name"])} if tuned else {"update": "fitted again", **({"because": FEW} if due else {})}
    cost[f"{extra}fits"] = cost.get(f"{extra}fits", 0) + 1
    cost[f"{extra}fit_seconds"] = cost.get(f"{extra}fit_seconds", 0.0) + time.perf_counter() - began
    cost.setdefault(f"{extra}learned", []).append([spec["name"], str(as_of.date()), str(train.index.max().date())])
    if valid(model.predict(ctx.frame.loc[[as_of]])):
        return model
    cost["invalid_fits"] = cost.get("invalid_fits", 0) + 1
    return None


def _fitted(ctx, spec: dict, as_of, cost: dict, extra: str = "") -> tuple:
    """The model as the calendar has it from `as_of` on, and its day: an invalid refit leaves the one before it in use."""
    while (model := _fit(ctx, spec, as_of, cost, extra)) is None:
        as_of = refit_day(ctx.ops, as_of - pd.Timedelta(days=1))
    return model, as_of


def _distance(ctx, T, new, old) -> float:
    """How far apart two copies of a model forecast the days before T, in the unit of the demand: the mean over days and
    quantiles, before the interval is adjusted. `new`, `old`: from days with their inputs to quantiles."""
    window = ctx.frame.loc[pd.date_range(T - pd.Timedelta(days=ctx.ops["policy"]["refit_gate"]["window_days"]), T - pd.Timedelta(days=1))]
    apart = float(np.abs(np.asarray(new(window), dtype=float) - np.asarray(old(window), dtype=float)).mean())
    if not math.isfinite(apart):
        raise ValueError(f"The refit of {pd.Timestamp(T).date()} cannot be held against the copy before it: one of them has no forecast for a past day")
    return apart


def _blocked(ctx, apart: float) -> bool:
    limit = ctx.ops["policy"]["refit_gate"]["tolerance"]
    return beyond_rounding(apart - limit, apart, limit)


def _copies(ctx, spec: dict, wanted: list, cost: dict, counted: bool = True) -> dict:
    """Refit day -> the copy that serves from it on, and the day that copy was fitted. With a gate, that needs every refit
    since operation began, and for a model that is fine-tuned every update since its first fit. The fits that only this asks for
    are kept apart in `cost`, as is each blocked refit."""
    begins, ops, found = pd.Timestamp(ctx.ops["simulation"]["start"]), ctx.ops, {}
    kind = lambda day: "" if counted and day in wanted else "gate_"  # noqa: E731
    gate, tuned = ops["policy"].get("refit_gate") is not None, trees(ops, spec["name"]) is not None

    def along(first, days):
        """Every update from `first` on, each held against the copy before it if there is a gate and operation has begun."""
        active = _fitted(ctx, spec, first, cost, kind(first))
        for day in pd.date_range(first, max(days), freq=pd.Timedelta(days=ops["policy"]["cadence_days"])):
            if day > first and (new := _fit(ctx, spec, day, cost, kind(day), active)) is not None:
                if gate and first == begins and _blocked(ctx, apart := _distance(ctx, day, new.predict, active[0].predict)):
                    cost.setdefault("blocked", {})[f"{spec['name']} {day.date()}"] = apart
                else:
                    active = new, day
            if day in days:
                found[day] = active

    for first, days, whole in ((pd.Timestamp(ops["initial_validation"]["start"]), [d for d in wanted if d < begins], tuned),  # the warm-up has no gate
                               (begins, [d for d in wanted if d >= begins], tuned or gate)):
        if days and whole:
            along(first, days)
        else:
            found |= {day: _fitted(ctx, spec, day, cost) for day in days}
    return found


def _calendar_forecasts(ctx, spec: dict, days: pd.DatetimeIndex, cost: dict, copies: dict | None = None) -> pd.DataFrame:
    """Forecasts of past days, each by the copy that the calendar has on that day. `copies` receives them."""
    blocks, parts = days.groupby([refit_day(ctx.ops, d) for d in days]), []
    serving = _copies(ctx, spec, sorted(blocks), cost)
    if copies is not None:
        copies.update(serving)
    for as_of, block in blocks.items():
        model, _ = serving[as_of]
        parts.append(pd.DataFrame(model.predict(ctx.frame.loc[block]), index=block, columns=ctx.quantiles))
    out = pd.concat(parts).sort_index()
    if not np.isfinite(out.to_numpy(dtype=float)).all():
        raise ValueError(f"{spec['name']} has no forecast for some of the compared days")
    return out


def _register(ctx, T, spec: dict, as_of, reason: str, role: str, replaces: str | None = None, made=None, held: dict | None = None) -> str | None:
    """Fit and register one version, then check its forecast for T, and hold it against the version it `replaces` if there
    is a gate. None if it is not to be used. The version keeps the files that the first one has, except those of the
    evaluation that came before that one (protocol, change 47). `made`: the copy of a fine-tuned model that the comparison made.
    A refit of such a model goes on from the version it replaces. `held`: what `update_gate` found, for the event."""
    train, n = _train(ctx, as_of), trees(ctx.ops, spec["name"])
    # Both ways of updating carry their name, so that the records of a model show which one it had.
    fitted, how = None, {"update": "fitted again"} if ctx.ops["policy"].get("finetune") else {}
    if n and made is not None:
        fitted = made, 0.0  # its time is in the comparison
        how = dict(made.last_update)
    elif n and replaces:
        since, began = _as_of(ctx, replaces), time.perf_counter()
        if ctx.store.get_state()["runs"][replaces].get("learned_days") != days_learned(_train(ctx, since)):
            how["because"] = "a day it had learned was corrected"
        elif (model := _continued(ctx, spec, (ctx.registry.model(replaces), since), as_of)) is None:
            how["because"] = FEW
        else:
            new, fitted = train.index[train.index >= since], (model, time.perf_counter() - began)
            how = {"update": "fine-tuned", "continues": replaces, "trees_added": n, "new_days": len(new), "new_from": str(new[0].date()), "new_until": str(new[-1].date())}
    version = ctx.registry.train_and_register(
        train, model_spec(ctx, spec), as_of.date(),
        {"day": str(T.date()), "reason": reason, **_identity_tags(ctx), **evidence.fit_params(ctx, as_of, train, tuned=how.get("update") == "fine-tuned"), **how},
        fitted=fitted,
        evidence=evidence.origin(ctx, spec, as_of - pd.Timedelta(days=1), as_of=str(as_of.date()), reason=reason) if ctx.save_bundles else None,
        datasets=[records.dataset(ctx, ctx.data, records.data_version(ctx), "training", train.index[0], train.index[-1])] if evidence.public(ctx) else (),
        labels=records.labels(ctx, "training", pd.Timestamp(T).date(), trigger=records.trigger(reason), outcome="registered")
        | {"data_through": str(train.index[-1].date())},  # a candidate can be fitted as of an earlier refit day
    )
    _remember_version(ctx, version)
    forecast = np.asarray(ctx.registry.predict(version, ctx.frame.loc[[T]]), dtype=float).ravel()
    good, gate, apart, blocked = valid(forecast), ctx.ops["policy"].get("refit_gate"), None, False
    if good and gate and replaces:
        apart = _distance(ctx, T, *(lambda days, v=v: ctx.registry.predict(v, days) for v in (version, replaces)))
        blocked = _blocked(ctx, apart)
    details = {"role": role, "model": spec["name"], "model_kind": spec.get("kind"), "as_of": str(as_of.date()),
               **({"kept" if blocked else "replaced": replaces} if replaces else {}), **how, **(held or {}), **_data_tag(ctx)}
    ctx.store.event(T.date(), "train", version, reason=reason, fits=1, fit_seconds=ctx.registry.fit_seconds[version], **details,
                    **({} if apart is None else {"distance": apart}))
    if not good:
        ctx.store.event(T.date(), "refit_invalid", version, forecast=str(forecast.tolist()), decision="not used", **details)
    elif blocked:
        ctx.store.event(T.date(), "refit_blocked", version, decision="keep the copy before it", distance=apart, **gate, **details)
        logging.getLogger("bloodcast.night").warning("%s: the refit of %s is not used, its forecasts are %.4g away from version %s (at most %.4g). That version stays until the next refit",
                                                     T.date(), spec["name"], apart, replaces, gate["tolerance"])
    return version if good and not blocked else None


def _adopt(ctx, s: InUse) -> None:
    s.champion, s.champion_spec, s.cal_state["champion"] = s.challenger, s.challenger_spec, s.cal_state["challenger"]
    s.trained_until = _as_of(ctx, s.champion)


def better(new, old, train, of, days, *, spec: dict, since, trees_added, lag: int = 1) -> tuple[bool | None, dict]:
    """Would an update have forecast `days` better than the version in use? `train`: every labelled row by its first day, `of`: rows to
    their mean loss. The update is made as it would have been on the first of these days. None: the version in use has learned some of
    them, or an update then would have had nothing new, so nobody can say. `lag`: days until the label of a row is known."""
    if not len(days) or since > days[0]:
        return None, {"why": "the version in use is too new to be held against another"}
    known = train[train.index <= days[0] - lag * pd.Timedelta(days=1)]
    fresh = known[known.index > since - lag * pd.Timedelta(days=1)]
    if len(fresh) < LEAST_HELD_OUT:
        return None, {"why": "too few new days since the version in use"}
    tried = (finetuned(old, fresh, trees_added) if trees_added else None) or make_model(spec).fit(known)
    a, b = of(tried, days), of(old, days)
    return lower(a, b * (1 - new["margin_percent"] / 100)), {"new_loss": a, "loss_in_use": b, "holdout_from": str(days[0].date()), "holdout_until": str(days[-1].date()), "holdout_days": len(days)}


def _allowed(ctx, T, spec: dict, version: str, reason: str) -> dict | None:
    """`update_gate` for the daily models: the numbers for the `train` event of the new version, or None if the version in use stays, which
    is an event of its own."""
    if (gate := ctx.ops["policy"].get("update_gate")) is None:
        return {}
    known = _train(ctx, T)
    days = known.index[known.index >= T - pd.Timedelta(days=gate["holdout_days"])]
    won, told = better(gate, ctx.registry.model(version), known, lambda model, on: ctx.scorer.period(pd.DataFrame(model.predict(ctx.frame.loc[on]), index=on, columns=ctx.quantiles)),
                       days, spec=model_spec(ctx, spec), since=_as_of(ctx, version), trees_added=trees(ctx.ops, spec["name"]))
    if not won:
        ctx.store.event(T.date(), "update_refused", version, decision="keep the version in use", model=spec["name"], reason=reason, **told)
    return told if won else None


def _end_shadow(ctx, T, s: InUse) -> None:
    margin = ctx.ops["policy"]["margin_percent"]
    active, candidate = (float(np.mean(x)) for x in zip(*s.shadow_scores))
    won = lower(candidate, active * (1 - margin / 100))
    ctx.store.event(
        T.date(), "promote" if won else "reject", s.challenger, shadow_days=len(s.shadow_scores),
        champion_pinball=active, challenger_pinball=candidate, margin_percent=margin,
        model=s.challenger_spec["name"], model_kind=s.challenger_spec.get("kind"), active_model=s.champion_spec["name"],
        active_version=s.champion, shadow_start=str(s.shadow_start.date()), decision="switch" if won else "rejection",
        **({"replaced": s.champion} if won else {}), **_data_tag(ctx),
    )
    if won:
        _adopt(ctx, s)
    s.challenger = s.challenger_spec = s.shadow_start = None
    s.shadow_scores, s.cal_state["challenger"] = [], (None, [])


def _compare(ctx, T, s: InUse, alert: dict, target_alpha: float) -> None:
    """Compare every model, and propose the best one if it is better than the one in use."""
    p, known, last = ctx.ops["policy"], ctx.frame.index, ctx.store.get_state().get("last_comparison")
    scored = known[(known < T) & ~known.isin(list(ctx.imputed))]
    if last is not None and (scored >= last).sum() < p["recheck_days"]:
        return
    if (scored >= pd.Timestamp(ctx.ops["simulation"]["start"])).sum() < p["comparison_days"]:
        return  # the warm-up adjusts intervals only: it is no evidence about models
    ctx.store.set_state({"last_comparison": str(T.date())})
    days, cost, active = scored[-p["comparison_days"]:], {"fits": 0, "fit_seconds": 0.0}, s.champion_spec["name"]
    copies = {name: {} for name in p["models"]}
    forecasts = {name: _calendar_forecasts(ctx, spec, days, cost, copies[name]) for name, spec in p["models"].items()}
    shown = p.get("compare_on") == "shown"
    if shown:  # what people would have seen: each interval moved by the errors of the same model before that day
        window, scores = ctx.ops["calibration"]["window_days"], {}
        whole = scored[-(p["comparison_days"] + window):]
        for name, spec in p["models"].items():
            earlier = whole.difference(forecasts[name].index)
            raw = pd.concat([_calendar_forecasts(ctx, spec, earlier, cost), forecasts[name]]) if len(earlier) else forecasts[name]
            scores[name] = ctx.scorer.period(served_quantiles(raw, ctx.total.reindex(raw.index), window, ctx.ops["calibration"]["gamma"]).loc[days])
    else:
        scores = {name: ctx.scorer.period(f) for name, f in forecasts.items()}
    best = next(iter(lowest({name: loss for name, loss in scores.items() if name != active})), None)
    better = best is not None and lower(scores[best], scores[active])
    found = {"active_model": active, "scores": scores, "misses": alert["value"], "alert_level": alert["threshold"],
             "alert_since": alert["first_seen"], "first_day": str(days[0].date()), "last_day": str(days[-1].date()), **({"compared_on": "shown interval"} if shown else {}), **_data_tag(ctx)}
    if best is not None:
        y = ctx.total.reindex(days)
        found |= baseline.flat(baseline.certainty(days, *(ctx.scorer._loss(y, forecasts[m].reindex(days).to_numpy(dtype=float)) for m in (best, active))))
    found["average_pinball"] = baseline.score(ctx, days)
    ctx.store.event(T.date(), "comparison", s.champion, model=active, decision=f"propose {best}" if better else "no better model",
                    **found, **cost)
    if not better:
        return
    spec, cost, cal = p["models"][best], {"fits": 0, "fit_seconds": 0.0}, ctx.ops["calibration"]
    now, made = refit_day(ctx.ops, T), None
    if p.get("refit_gate") or trees(ctx.ops, best):  # the copy that serves now can be an older one
        made, now = copies[best].get(now) or _copies(ctx, spec, [now], cost, counted=False)[now]
    version = _register(ctx, T, spec, now, "alert:" + ALERT, "challenger (shadow)", made=made)
    if version is None:
        return
    seed = forecasts[best]  # its own errors move its interval, so they may have to reach further back than the comparison
    if cal:
        earlier = scored[-cal["window_days"]:].difference(seed.index)
        if len(earlier):
            seed = pd.concat([_calendar_forecasts(ctx, spec, earlier, cost), seed])
    ctx.store.event(T.date(), "proposal", version, model=best, replaces=s.champion, decision="start shadow" if p["shadow_days"] else "switch",
                    **found, **cost)
    s.challenger, s.challenger_spec, s.shadow_start, s.shadow_scores = version, spec, T, []
    s.cal_state["challenger"] = _challenger_calibration(ctx, seed, target_alpha)
    if not p["shadow_days"]:
        ctx.store.event(T.date(), "promote", version, model=best, model_kind=spec.get("kind"), active_model=active,
                        replaced=s.champion, decision="switch", reason="no shadow", **_data_tag(ctx))
        _adopt(ctx, s)
        s.challenger = s.challenger_spec = s.shadow_start = None
        s.cal_state["challenger"] = (None, [])


def _refit(ctx, T, s: InUse, reason: str = "calendar") -> None:
    """Update the model in use, and one in shadow, with the days before T. Each goes on with the copy it has if the new one
    is not to be used. No shadow for these."""
    if s.trained_until < T and (held := _allowed(ctx, T, s.champion_spec, s.champion, reason)) is not None:
        if version := _register(ctx, T, s.champion_spec, T, reason, "champion", s.champion, held=held):
            s.champion, s.trained_until = version, T
    if s.challenger and _as_of(ctx, s.challenger) < T and (held := _allowed(ctx, T, s.challenger_spec, s.challenger, reason)) is not None:
        s.challenger = _register(ctx, T, s.challenger_spec, T, reason, "challenger (shadow)", s.challenger, held=held) or s.challenger


def step(ctx, T, s: InUse, incidents: list[dict], target_alpha: float) -> InUse:
    """The models that forecast T, decided after yesterday was scored. The order is the one of the protocol."""
    policy = ctx.ops["policy"]
    if policy["kind"] == "pool":
        if s.challenger and len(s.shadow_scores) >= policy["shadow_days"]:
            _end_shadow(ctx, T, s)
        alert = next((a for a in incidents if a["rule"] == ALERT), None)
        if alert and not s.challenger:
            _compare(ctx, T, s, alert, target_alpha)
    if policy["kind"] in FIXED:
        return s
    s.update_reason = "calendar" if refit_day(ctx.ops, T) == T else None
    if policy.get("retrain_on_change"):
        from . import change

        s.update_reason = change.look(ctx, T, s, due=s.update_reason is not None) or s.update_reason
    if s.update_reason:
        _refit(ctx, T, s, s.update_reason)
    return s


def publish(ctx, lineage, runs) -> None:
    """One MLflow run per step of a decision, below the run of that decision (ops/decisions.py). `runs`: decision id -> its run.
    What MLflow missed is published later."""
    client = ctx.registry.client
    rows = ctx.store.query(
        f"SELECT rowid, * FROM model_events WHERE rowid > ? AND event IN ({','.join('?' * len(RECORDED))}) ORDER BY rowid",
        (ctx.store.get_state().get("last_policy_row", 0), *RECORDED),
    )
    for row in rows:
        details = json.loads(row["details"])
        if "decision" not in details:  # the first model, which nobody had to choose
            continue
        exp, key = evidence.auxiliary_experiment(ctx, "decisions"), f"{row['rowid']}@{row['recorded_at']}"
        if client.search_runs([exp], f"tags.`{HIDDEN}policy_event` = '{key}' AND {FINISHED}", max_results=1):
            continue
        inputs, said = [], lineage.id[row["rowid"]]
        reason = lineage.reason.get(row["model_version"], "") if row["event"] != "comparison" else "alert"
        tags = {"decision_type": row["event"]}
        if evidence.public(ctx):
            whole = dict(details)
            name, tags, numbers, inputs = records.decision(ctx, row, details)
            if row["event"] == "comparison":  # before the decision run: that one says that all of this is written
                records.compared_models(ctx, evidence.auxiliary_experiment(ctx, "comparisons"), key, row, whole, said)
        else:
            name = records.run_name(row["date"], row["model_version"], row["event"])
            numbers = {f"pinball_{m}": v for m, v in details.pop("scores", {}).items()}
        run = client.create_run(exp, run_name=name, tags={
            HIDDEN + "policy_event": key, **development.tags(),
            **({"mlflow.parentRunId": runs[said]} if said in runs else {}),
            **records.labels(ctx, "decision step", row["date"], trigger=records.trigger(reason), outcome=row["event"], decision=said), **tags}).info.run_id
        numbers["version"] = int(row["model_version"])
        numbers |= {k: details.pop(k) for k in list(details) if isinstance(details[k], (int, float))}
        client.log_batch(
            run, metrics=[Metric(k, float(v), time.time_ns() // 1_000_000, 0) for k, v in numbers.items()],
            params=[Param(k, str(v)) for k, v in {**details, **records.fixed(ctx, row["date"])}.items()],
        )
        if inputs:
            client.log_inputs(run, inputs)
        client.set_terminated(run)
    if rows:
        ctx.store.set_state({"last_policy_row": rows[-1]["rowid"]})
