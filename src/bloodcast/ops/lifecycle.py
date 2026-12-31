"""One life cycle for every model: find what is wrong, update, check, and only if that is not enough, change the model.

`policy.life_cycle` switches this on. The rules are those of docs/dac-ta-vong-doi.md, part 1, and hold for the model of tomorrow and for
the models of the next 7 and 30 days (ops/longer.py). `n` is `periods`, 28.

    a signal (ops/signals.py)  ->  update the model in use  ->  the gate  ->  it serves, and is watched for n periods
                                        |                        |                      |
                                        | too young to judge     | not better           | still wrong
                                        v                        v                      v
                                   only for V: compare all models of the pool  ->  the best one runs beside the one in use for n periods
                                                                                   ->  it replaces it, or not

- The gate: the same way of updating is tried without the last n finished periods, and both versions forecast those. Neither has
  learned them. Lower loss passes, a tie does not. A version that is too new for that cannot be judged, which is not a refusal.
- A comparison holds the forecasts that were issued against what each other model would have shown: fitted before the periods that are
  compared, with an interval moved by its own errors. A model that is not in use has no trees to keep, so it is fitted from nothing.
- The calendar asks for an update every `cadence_days`, through the same gate. A refused one keeps the old copy and never opens a
  comparison. What cannot be done yet waits, and is dropped when another version has come into use meanwhile.
- During a trial, and while a new version is watched, nothing else starts, and no version learns.
Level B has the calendar and the gate only: its configuration has no `signals`.
A fault in all this ends the attempt and is recorded. The version in use still forecasts that night.
"""

from __future__ import annotations

import copy
import logging

import numpy as np
import pandas as pd

from ..evaluate import pinball_daily
from ..models import finetuned, make_model
from ..policy import lowest
from . import baseline, calibration, signals
from .registry import days_learned

DAY = pd.Timedelta(days=1)
LOG = logging.getLogger("bloodcast.night")
REFUSED, STILL_WRONG, NOT_JUDGED = "update_refused", "still_wrong", "cannot_judge"  # why a comparison was opened: one of these, never the calendar
CAUSES = {REFUSED: "the updated model did not forecast better", STILL_WRONG: "the updated model is still wrong", NOT_JUDGED: "the model in use is too new for the gate"}


def check(policy: dict, monitoring: dict, warm_up_days: int, longest: int = 1) -> None:
    """Every number has to be given: none is guessed."""
    def same(given, wanted, where):
        if not isinstance(given, dict) or set(given) != set(wanted):
            raise ValueError(f"{where} needs exactly {sorted(wanted)}")
        for key, kind in wanted.items():
            if isinstance(kind, dict):
                same(given[key], kind, f"{where}.{key}")
            elif type(given[key]) not in ((int,) if kind is int else (int, float)) or not 0 < given[key] < 1e6:
                raise ValueError(f"{where}.{key} must be a {'whole ' if kind is int else ''}number above 0")
    rule, where = policy["life_cycle"], "policy.life_cycle"
    if not isinstance(rule, dict):
        raise ValueError(f"{where} needs periods, new_days and signals")
    acts = policy["kind"] == "pool"
    same(rule, {"periods": int, "new_days": int, **({"signals": {"every_days": int, "rest_days": int, "depends": {"window_days": int, "p": float, "rest_days": int}}} if acts else {})}, where)
    if acts and (rule["signals"]["depends"]["window_days"] % 7 or not 28 <= rule["signals"]["depends"]["window_days"] <= 98):
        raise ValueError(f"{where}: signals.depends.window_days must be 4 to 14 whole weeks")
    if monitoring["window_days"] != rule["periods"]:
        raise ValueError(f"{where}.periods and monitoring.window_days are one number: people and the system look at the same days")
    if warm_up_days < rule["periods"] + longest - 1:
        raise ValueError(f"{where}: the warm-up has no {rule['periods']} finished periods of {longest} days, so nobody knows what a high error is")


def limit(losses: pd.Series, periods: int) -> float:
    """What a high error is higher than: every stretch of `periods` in a row of the warm-up."""
    highest = float(losses.rolling(periods).mean().max())
    if not np.isfinite(highest):  # otherwise no error would ever be high, and nobody would know
        raise ValueError(f"The warm-up has no {periods} finished periods in a row, so nobody knows what a high error is. Begin it earlier")
    return highest


def loss(y, quantiles, levels) -> np.ndarray:
    return np.asarray(pinball_daily(pd.Series(np.asarray(y, dtype=float)), pd.DataFrame(np.asarray(quantiles, dtype=float), columns=levels), levels), dtype=float)


def issued_table(rows: list[dict], y: pd.Series, level: pd.Series, levels) -> pd.DataFrame:
    """The finished forecasts with a real number, oldest first, whoever made them. `rows`: first, version, raw, shown.
    `loss` is that of the model's own interval as a share of the usual level, `shown_loss` that of what people saw."""
    made = pd.DataFrame([[r["version"], *r["raw"], *r["shown"]] for r in rows], columns=["version", "raw_low", "middle", "raw_high", "low", "high"],
                        index=pd.DatetimeIndex([r["first"] for r in rows]))
    made = made.assign(y=y.reindex(made.index), level=level.reindex(made.index)).dropna(subset=["y", "level"])
    made["shown_loss"] = loss(made["y"], made[["low", "middle", "high"]], levels) if len(made) else []
    made["loss"] = loss(made["y"], made[["raw_low", "middle", "raw_high"]], levels) / made["level"] if len(made) else []
    return made


def judge(rule: dict, learn, T, lag: int, old, spec: dict, since, trees: int | None, levels) -> tuple[bool | None, dict]:
    """The gate. `learn`: a day -> the labelled rows that a fit on that day may use. None: nobody can say yet."""
    if not judge_possible(rule, learn, T, lag, since):
        return None, {}
    on = learn(T).tail(rule["periods"])
    before = learn(on.index[0])
    fresh = before[before.index > since - lag * DAY]
    tried = (finetuned(old, fresh, trees) if trees else None) or make_model(spec).fit(before)
    new, used = (np.asarray(m.predict(on), dtype=float) for m in (tried, old))
    told = {"holdout_from": str(on.index[0].date()), "holdout_until": str((on.index[-1] + (lag - 1) * DAY).date()), "holdout_days": len(on)}
    if not (np.isfinite(new).all() and (np.diff(new, axis=1) >= 0).all()):
        return False, {**told, "why": "the update gives no valid forecast"}
    a, b = (float(loss(on["y"], f, levels).mean()) for f in (new, used))
    from .policies import lower

    return lower(a, b), {"new_loss": a, "loss_in_use": b, **told}


def rivals(ctx, rows: pd.DataFrame, learn, window: pd.DatetimeIndex, lag: int, back: int, active: str) -> dict[str, dict]:
    """What every other model of the pool would have shown on `window`. name -> its loss per period, its errors for the interval.
    It is fitted on the first of these periods and, for the errors before them, every `cadence_days` earlier. `back`: how many errors move an interval."""
    from . import starting
    from .daily import model_spec

    p, step, levels = ctx.ops["policy"], ctx.ops["policy"]["cadence_days"] * DAY, ctx.quantiles
    real = rows["y"].dropna()
    least, target = min(real.index[0] + (starting.LEAST + lag) * DAY, window[0]), levels[0] + 1 - levels[-1]
    origins, over = [window[0]], real.index[real.index <= window[0] - lag * DAY]
    while origins[0] > least and (over >= origins[0]).sum() < back:  # until there are enough errors from before the first compared period
        origins.insert(0, max(origins[0] - step, least))
    days = real.index[(real.index >= origins[0]) & (real.index <= window[-1])]
    out = {}
    for name, spec in p["models"].items():
        if name == active:
            continue
        parts, spec = [], model_spec(ctx, copy.deepcopy(spec))
        for k, origin in enumerate(origins):
            block = days[(days >= origin) & (days < origins[k + 1] if k + 1 < len(origins) else days >= origin)]
            if len(block):
                parts.append(pd.DataFrame(make_model(spec).fit(learn(origin)).predict(rows.loc[block]), index=block, columns=levels))
        raw = pd.concat(parts)
        if not np.isfinite(raw.to_numpy(dtype=float)).all():
            raise ValueError(f"{name} has no forecast for some of the compared periods")
        errors = pd.Series(np.maximum(raw[levels[0]] - real[raw.index], real[raw.index] - raw[levels[-1]]), raw.index)
        shown = []
        for day in window:
            known = errors[errors.index <= day - lag * DAY].tail(back).tolist()
            low, middle, high = raw.loc[day]
            q = calibration.conformal_q(known, target) if ctx.ops.get("calibration") else 0.0
            bounds = calibration.serve(low, middle, high, q)
            shown.append([bounds[0], middle, bounds[1]])
        out[name] = {"losses": loss(real[window], shown, levels), "errors": errors.tail(back).tolist()}
    return out


def choose(in_use: str, used: np.ndarray, others: dict[str, dict]) -> tuple[dict[str, float], str, bool]:
    """(mean loss of every model, the best other one, is it better than the one in use?)"""
    from .policies import lower

    scores = {in_use: float(np.mean(used)), **{name: float(np.mean(o["losses"])) for name, o in others.items()}}
    best = lowest({name: scores[name] for name in others})[0]
    return scores, best, lower(scores[best], scores[in_use])


def resting(rule: dict, last: dict, T) -> dict[str, str]:
    """Signal -> the first night on which it may act again, for those that may not tonight. `last`: when a comparison was last opened
    by V (`misses`), when a signal last started anything (`action`), when K last did (`depends`)."""
    n = {k: pd.Timestamp(v) for k, v in last.items()}
    until = {}
    if "misses" in n:
        until[signals.MISSES] = n["misses"] + rule["rest_days"] * DAY
    if "action" in n:
        until[signals.RISE] = until["depends"] = n["action"] + rule["rest_days"] * DAY
    if "depends" in n:
        until["depends"] = max(until["depends"], n["depends"] + rule["depends"]["rest_days"] * DAY)
    return {k: str(v.date()) for k, v in until.items() if v > T}


def kind_of(signal: str) -> str:
    return signal if signal in (signals.MISSES, signals.RISE) else "depends"


def reason_of(called: list[str]) -> str:
    """Why a version was trained: the most urgent of the signals that called."""
    return f"alert:{signals.MISSES}" if signals.MISSES in called else f"change:{called[0]}"


# --- the model of tomorrow ------------------------------------------------------------------------------------------
def issued_days(ctx, T, back: int = 130) -> pd.DataFrame:
    from .store import issued_late

    rows = ctx.store.query("SELECT target_date, model_version, lower, forecast, upper, served_lower, served_upper, issued_at FROM forecasts "
                           "WHERE role = 'champion' AND target_date >= ? AND target_date < ? ORDER BY target_date", (str((T - back * DAY).date()), str(T.date())))
    if ctx.store.get_state().get("run_mode") == "live":  # what came after its day had begun helped nobody and is no evidence
        rows = [r for r in rows if not issued_late(r["issued_at"], r["target_date"])]
    said = [{"first": r["target_date"], "version": r["model_version"], "raw": [r["lower"], r["forecast"], r["upper"]],
             "shown": [r["lower"] if r["served_lower"] is None else r["served_lower"], r["upper"] if r["served_upper"] is None else r["served_upper"]]} for r in rows]
    real = ctx.total.mask(ctx.total.index.isin(list(ctx.imputed)))
    return issued_table(said, real, ctx.frame[f"level_{ctx.pcfg['features']['level_window']}"], ctx.quantiles)


def scaled_error(ctx, T, periods: int, state: dict) -> tuple[float | None, float]:
    """The error alert that people see says the same as the signal T: (mean error, its reference), both in units at the present level."""
    issued = issued_days(ctx, T).tail(periods)
    level = float(issued["level"].mean()) if len(issued) else 1.0
    return (float(issued["loss"].mean()) * level if len(issued) == periods else None), state["reference_error"] * level


class Tomorrow:
    """What the life cycle does to the model of tomorrow, in one night. `s`: policies.InUse, which this changes."""

    def __init__(self, ctx, T, s, target_alpha: float):
        self.ctx, self.T, self.s, self.alpha = ctx, T, s, target_alpha
        self.state, self.rule = ctx.store.get_state(), ctx.ops["policy"]["life_cycle"]
        self.n, self.begins = self.rule["periods"], pd.Timestamp(self.state["ops_start"])
        self.life = copy.deepcopy(self.state.get("life") or {"version": s.champion, "in_use_since": str(self.begins.date()), "calendar_done": str(self.begins.date()), "last": {}, "looks": []})
        self.issued, self.rang = issued_days(ctx, T), []

    def learn(self, before) -> pd.DataFrame:
        from .daily import _train

        return _train(self.ctx, before)

    def settle(self) -> None:
        """A version that came into use since the last step ends what was going on about the one before it."""
        if self.life["version"] != self.s.champion:
            self.life |= {"version": self.s.champion, "in_use_since": str(self.T.date()), "watch": None}

    def called(self, names: list[str], heard: bool = True) -> None:
        """These signals start something tonight. The longer periods hear it too, unless it is only the end of what they heard before."""
        if heard:
            self.rang = list(dict.fromkeys([*self.rang, *names]))
        self.life["last"]["action"] = str(self.T.date())
        if any(kind_of(x) == "depends" for x in names):
            self.life["last"]["depends"] = str(self.T.date())

    def update(self, reason: str) -> bool | None:
        """Through the gate, and into use tonight if it passes."""
        from . import policies
        from .daily import model_spec

        ctx, T, s = self.ctx, self.T, self.s
        trees = policies.trees(ctx.ops, s.champion_spec["name"])
        if trees and self.state["runs"].get(s.champion, {}).get("learned_days") != days_learned(self.learn(policies._as_of(ctx, s.champion))):
            trees = None  # a day it learned was corrected: old trees never forget a wrong number
        passed, told = judge(self.rule, self.learn, T, 1, ctx.registry.model(s.champion), model_spec(ctx, s.champion_spec), policies._as_of(ctx, s.champion), trees, ctx.quantiles)
        if passed is None:
            return None
        if passed and (version := policies._register(ctx, T, s.champion_spec, T, reason, "champion", s.champion, held=told)):
            s.champion, s.trained_until = version, T
            self.settle()
            return True
        if not passed:
            ctx.store.event(T.date(), "update_refused", s.champion, decision="keep the version in use", model=s.champion_spec["name"], reason=reason, **told)
        return False

    def compare(self, why: str, called: list[str]) -> None:
        from . import policies
        from .daily import _data_tag

        ctx, T, s, p = self.ctx, self.T, self.s, self.ctx.ops["policy"]
        window, active, cal = self.issued.tail(self.n), s.champion_spec["name"], ctx.ops["calibration"]
        others = rivals(ctx, ctx.frame.assign(y=ctx.frame["y"].mask(ctx.frame.index.isin(list(ctx.imputed)))), self.learn, window.index, 1, cal["window_days"], active)
        scores, best, better = choose(active, window["shown_loss"].to_numpy(), others)
        self.life["watch"] = None
        if signals.MISSES in called:
            self.life["last"]["misses"] = str(T.date())
        found = {"opened_by": why, "signals": called, "active_model": active, "scores": {m: scores[m] for m in p["models"]}, "first_day": str(window.index[0].date()),
                 "last_day": str(window.index[-1].date()), "compared_on": "shown interval", "average_pinball": baseline.score(ctx, window.index), **_data_tag(ctx),
                 **baseline.flat(baseline.certainty(window.index, others[best]["losses"], window["shown_loss"].to_numpy()))}
        ctx.store.set_state({"last_comparison": str(T.date())})
        ctx.store.event(T.date(), "comparison", s.champion, model=active, decision=f"propose {best}" if better else "no better model", **found)
        if not better:
            return
        version = policies._register(ctx, T, p["models"][best], T, reason_of(called), "challenger (shadow)")
        if version is None:
            return
        ctx.store.event(T.date(), "proposal", version, model=best, replaces=s.champion, decision="start shadow", **found)
        s.challenger, s.challenger_spec, s.shadow_start, s.shadow_scores = version, p["models"][best], T, []
        s.cal_state["challenger"] = (self.alpha, others[best]["errors"])

    def look(self) -> list[str]:
        """The signals that may act tonight. What is open and what rests is kept, so that people see it also when nothing may happen."""
        from .policies import ALERT

        rule, T, looks = self.rule["signals"], self.T, self.life["looks"]
        open_, last = [], self.state.get("error_limit")
        if signals.misses(self.issued, self.s.champion, self.n) >= self.ctx.ops["monitoring"]["rules"][ALERT]:
            open_.append(signals.MISSES)
        weekly = (T - self.begins).days % rule["every_days"] == 0 and T > self.begins
        if weekly:
            before = looks[-1] if looks and looks[-1]["date"] == str((T - rule["every_days"] * DAY).date()) else {}
            looks.append(signals.look(self.ctx, T, self.s.champion, self.issued, last, before))
            del looks[: -signals.KEPT]
            open_ += looks[-1]["open"]
        still = [*open_, *([] if weekly or not looks or looks[-1]["version"] != self.s.champion else looks[-1]["open"])]
        shown = self.issued.tail(self.n)
        self.life["now"] = {"date": str(T.date()), "open": open_, "still_open": still, "alert": bool((shown["y"] > shown["high"]).sum() >= self.ctx.ops["monitoring"]["rules"][ALERT])}
        rest = resting(rule, self.life["last"], T)
        return [x for x in open_ if kind_of(x) not in rest]

    def tell(self) -> None:
        """What people read about it: what runs beside the model in use, or the first night on which a signal that is open may act."""
        if "now" not in self.life:
            return
        s, now, rule = self.s, self.life["now"], self.rule["signals"]
        now["trial"] = {"model": s.challenger_spec["name"], "since": str(s.shadow_start.date()), "nights": len(s.shadow_scores)} if s.challenger else None
        now["again"] = None
        if now["still_open"] and not s.challenger and not self.life.get("watch"):
            rest, looks = resting(rule, self.life["last"], self.T), pd.date_range(self.begins, self.T + 400 * DAY, freq=rule["every_days"] * DAY)
            old = s.trained_until + (self.n + self.rule["new_days"]) * DAY  # only V may act while the gate cannot judge
            first = lambda x: max(self.T + DAY, pd.Timestamp(rest.get(kind_of(x), self.T)), self.begins + self.n * DAY, self.T if x == signals.MISSES else old)  # noqa: E731
            now["again"] = str(min(first(x) if x == signals.MISSES else looks[looks >= first(x)][0] for x in now["still_open"]).date())

    def act(self) -> None:
        """Everything but the end of a trial."""
        from . import policies

        fired = self.look() if "signals" in self.rule else []
        if self.s.challenger:
            return
        if watch := self.life.get("watch"):
            mine = self.issued[self.issued["version"] == watch["version"]].head(self.n)
            still = signals.MISSES in self.life["now"]["open"]
            if still or (len(mine) == self.n and signals.high(mine["loss"], self.n, self.state["error_limit"])[0]):
                called = [signals.MISSES] if still else watch["signals"]
                self.called(called, heard=still)
                self.compare(STILL_WRONG, called)
                return
            if len(mine) < self.n:
                return
            self.life["watch"] = None
        due = policies.refit_day(self.ctx.ops, self.T)
        if fired and len(self.issued) >= self.n:  # before that there is too little of its own to hold anything against
            passed = self.start(fired)
            if passed is not None:
                self.life["calendar_done"] = str(due.date())
                if passed:
                    self.life["watch"] = {"version": self.s.champion, "since": str(self.T.date()), "signals": fired}
                else:
                    self.compare(REFUSED, fired)
                return
            if signals.MISSES in fired:
                self.called([signals.MISSES])  # the others may only ask for an update
                self.compare(NOT_JUDGED, [signals.MISSES])
                return
        if due > pd.Timestamp(self.life["calendar_done"]):
            if pd.Timestamp(self.life["in_use_since"]) >= due or self.update("calendar") is not None:
                self.life["calendar_done"] = str(due.date())

    def start(self, fired: list[str]) -> bool | None:
        """Update first. The signal is recorded before what follows from it, and not at all if nothing can be judged yet."""
        from . import policies

        ctx, T, s = self.ctx, self.T, self.s
        if not judge_possible(self.rule, self.learn, T, 1, policies._as_of(ctx, s.champion)):
            return None
        seen = self.life["looks"][-1] if self.life["looks"] else {}
        group = next((x for x in fired if kind_of(x) == "depends"), None)
        ctx.store.event(T.date(), "signal", s.champion, decision="update first", signals=fired, **({"feature": seen["strongest"][group]} if group else {}),
                        misses=signals.misses(self.issued, s.champion, self.n), **{k: seen[k] for k in ("error_ratio", "p") if seen.get("date") == str(T.date()) and k in seen})
        self.called(fired)
        return self.update(reason_of(fired))


def judge_possible(rule: dict, learn, T, lag: int, since) -> bool:
    """Is the version in use old enough for the gate: has it learned none of the last periods, and are there new days before them?"""
    on = learn(T).tail(rule["periods"])
    if len(on) < rule["periods"] or since > on.index[0]:
        return False
    before = learn(on.index[0])
    return int((before.index > since - lag * DAY).sum()) >= rule["new_days"]


def night(ctx, T, s, target_alpha: float):
    """The model of tomorrow, decided after yesterday was scored. Returns policies.InUse; `rang` has the signals that started something."""
    from . import policies

    for what in ("trial", "act"):
        kept = copy.deepcopy(s)
        try:
            with ctx.store.attempt():
                mine = Tomorrow(ctx, T, s, target_alpha)
                if what == "trial":
                    if not s.challenger or len(s.shadow_scores) < mine.n:
                        continue
                    policies._end_shadow(ctx, T, s)
                    mine.settle()
                else:
                    mine.settle()
                    mine.act()
                    mine.tell()
                    s.rang = mine.rang
                ctx.store.set_state({"life": mine.life})
        except Exception as fault:  # the forecast for tomorrow never waits for this
            LOG.exception("%s: the life cycle stopped at %s. The version in use goes on", T.date(), what)
            s = kept
            ctx.store.event(T.date(), "life_cycle_failed", s.champion, step=what, fault=type(fault).__name__)
    return s
