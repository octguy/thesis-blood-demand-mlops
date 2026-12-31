"""What are the forecasts getting wrong now, and does the model have to learn again because of it?

`policy.retrain_on_change` switches this on. Once every `every_days` days, before the forecast, the night looks at the errors of the
forecasts that were in use:
- error: do the errors of the last weeks still depend on something the model should know: the overall level of demand, the weekday,
  recent demand or the weather? Then the relation between that and demand is no longer the one the model learned. The group is named,
  and inside it the one feature that explains the errors best.
- rise: is the mean loss above `ratio` times the one of the warm-up? If no group explains it, nothing is named: "the error has risen".
The same answer in two checks running, or both answers in one, starts an update at once: `policies.step` trains the model in use again, and the models for 7
and 30 days follow (ops/longer.py). The way of updating is that of the calendar (`policy.update`). An alarm can be false, about every
second year on errors without any change, so it only trains: the new version serves only if it forecasts better (`policy.update_gate`).

Why the inputs themselves are not compared with their past: they always move. The 90-day average differed from its own past at almost
every check of 2017 and 2018, whatever it was compared with, so naming it said nothing about the model. (First design, 31/12/2026.)

Everything here uses days before T. A check is kept in the state (`change_checks`), an update in `model_events` (`feature_change`).
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

DAY = pd.Timedelta(days=1)
SHUFFLES, KEPT = 499, 60
SETTINGS = {"every_days": int, "error": {"window_days": int, "p": float, "rest_days": int}, "rise": {"window_days": int, "ratio": float, "rest_days": int}}
RISE = "error_rise"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def check(settings: dict) -> None:
    """Every number has to be given: none is guessed."""
    def same(given, wanted, where):
        if not isinstance(given, dict) or set(given) != set(wanted):
            raise ValueError(f"{where} needs exactly {sorted(wanted)}")
        for key, kind in wanted.items():
            if isinstance(kind, dict):
                same(given[key], kind, f"{where}.{key}")
            elif type(given[key]) not in ((int,) if kind is int else (int, float)) or not 0 < given[key] < 1e6:
                raise ValueError(f"{where}.{key} must be a {'whole ' if kind is int else ''}number above 0")
    same(settings, SETTINGS, "policy.retrain_on_change")
    if settings["error"]["window_days"] % 7 or not 28 <= settings["error"]["window_days"] <= 98:
        raise ValueError("policy.retrain_on_change: error.window_days must be 4 to 14 whole weeks")


def groups(columns) -> dict[str, list[str]]:
    """The inputs of a model by what they say. Level and weekday are known for every day, whether the model uses them or not."""
    columns = list(columns)
    found = {"level": [], "weekday": [], "recent_demand": [c for c in columns if c.startswith(("dev_", "lag_", "roll_"))], "weather": [c for c in columns if c.startswith("exog_")]}
    return {k: v for k, v in found.items() if v or k in ("level", "weekday")}


def one_sided(errors: np.ndarray) -> float:
    """How often whole weeks with a random sign give a mean error as large as this one: is demand above, or below, the forecasts?"""
    weeks = errors.reshape(-1, 7).mean(1)
    signs = np.array(list(itertools.product((1, -1), repeat=len(weeks))))
    return float((np.abs((signs * weeks).mean(1)) >= abs(weeks.mean()) - 1e-12).mean())


def _basis(x: np.ndarray) -> np.ndarray:
    u, s, _ = np.linalg.svd(x - x.mean(0), full_matrices=False)
    return u[:, s > 1e-9 * max(s.max(), 1e-12)]


def _explained(errors: np.ndarray, basis: np.ndarray) -> np.ndarray:
    """R2 of every row of errors on an orthonormal basis."""
    e = errors - errors.mean(1, keepdims=True)
    total = (e**2).sum(1)
    return np.divide(((e @ basis) ** 2).sum(1), total, out=np.zeros(len(e)), where=total > 0)


def p_values(errors: np.ndarray, inputs: dict[str, np.ndarray], rng) -> dict[str, float]:
    """How often chance alone explains the errors as well as each group does. Weekday: days are shuffled inside each week.
    The others: the errors are shifted in time by at least a week, which keeps how alike neighbouring days are."""
    n = len(errors)
    order = np.argsort(rng.random((SHUFFLES, n // 7, 7)), axis=2) + 7 * np.arange(n // 7)[None, :, None]
    shuffled, shifted = errors[order.reshape(SHUFFLES, n)], np.array([np.roll(errors, k) for k in range(7, n - 6)])
    out = {}
    for group, x in inputs.items():
        null, basis = (shuffled if group == "weekday" else shifted), _basis(x)
        seen = _explained(errors[None], basis)[0]
        out[group] = float((1 + (_explained(null, basis) >= seen - 1e-12).sum()) / (len(null) + 1))
    return out


def _errors(ctx, T, days: int) -> pd.Series | None:
    """The errors of the forecasts that were in use, as a share of the usual level. None if the window is not complete enough."""
    dates = pd.date_range(end=T - DAY, periods=days)
    rows = ctx.store.query("SELECT target_date, forecast FROM forecasts WHERE role = 'champion' AND target_date >= ? AND target_date < ?",
                           (str(dates[0].date()), str(T.date())))
    said = pd.Series({pd.Timestamp(r["target_date"]): float(r["forecast"]) for r in rows}, dtype=float).reindex(dates)
    level = ctx.frame[f"level_{ctx.pcfg['features']['level_window']}"].reindex(dates)
    real = ctx.total.reindex(dates).mask(dates.isin(list(ctx.imputed)))
    errors = (real - said) / level
    return None if errors.isna().sum() > days // 28 else errors.fillna(0.0)  # a day without a number says nothing: 0, the middle


def _strongest(group: str, errors: pd.Series, days: pd.DataFrame, columns: list[str]) -> str:
    """The one feature of the group that the errors depend on most: a column, a weekday, or which way the level went."""
    if group == "level":
        return "level_up" if errors.mean() > 0 else "level_down"
    if group == "weekday":
        by_day = (errors - errors.mean()).groupby(errors.index.day_of_week).mean()
        return WEEKDAYS[int(by_day.abs().idxmax())]
    return max(columns, key=lambda c: _explained(errors.to_numpy()[None], _basis(days[[c]].to_numpy(float)))[0])


def look(ctx, T, s, *, due: bool) -> str | None:
    """`change:<group>` if the errors ask for an update tonight. `due`: the calendar updates tonight anyway."""
    rule, state = ctx.ops["policy"]["retrain_on_change"], ctx.store.get_state()
    begins = pd.Timestamp(state["ops_start"])
    if (T - begins).days % rule["every_days"]:
        return None
    checks = state.get("change_checks", [])
    before = checks[-1] if checks and checks[-1]["date"] == str((T - rule["every_days"] * DAY).date()) else {}
    seen, names, feature = {"date": str(T.date()), "version": s.champion}, [], None
    last = {k: pd.Timestamp(v) for k, v in (state.get("last_change_update") or {}).items()}
    long_ago = begins - 10_000 * DAY

    first = rule["error"]
    if (T - begins).days >= first["window_days"] and (errors := _errors(ctx, T, first["window_days"])) is not None:
        days, found = ctx.frame.reindex(errors.index).ffill().bfill(), groups(ctx.registry.columns(s.champion) or ctx.registry._loaded(s.champion).columns)
        p = {"level": one_sided(errors.to_numpy())} | p_values(
            errors.to_numpy(), {g: np.eye(7)[errors.index.day_of_week] if g == "weekday" else days[c].to_numpy(float) for g, c in found.items() if g != "level"},
            np.random.default_rng(T.toordinal()))
        unexplained = sorted((g for g in p if p[g] <= first["p"]), key=p.get)
        seen |= {"p": p, "unexplained": unexplained, "strongest": {g: _strongest(g, errors, days, found[g]) for g in unexplained}}
        lasting = [g for g in unexplained if g in before.get("unexplained", [])]
        if lasting and (T - last.get("error", long_ago)).days >= first["rest_days"]:
            names, feature = lasting, seen["strongest"][lasting[0]]

    second = rule["rise"]
    if (T - begins).days >= second["window_days"]:
        rows = ctx.store.query("SELECT score FROM monitoring WHERE date >= ? AND date < ? AND score IS NOT NULL", (str((T - second["window_days"] * DAY).date()), str(T.date())))
        if len(rows) >= second["window_days"] - 1:
            seen["error_ratio"] = float(np.mean([r["score"] for r in rows])) / state["reference_score"]
            seen["risen"] = seen["error_ratio"] > second["ratio"]
            if seen["risen"] and before.get("risen") and not names and (T - max(s.trained_until, *last.values(), long_ago)).days >= second["rest_days"]:
                # A group that explains the errors only since this check is named too: the risen error is the second sign.
                names = seen.get("unexplained", [])[:1] or [RISE]
                feature = seen["strongest"][names[0]] if names != [RISE] else None

    seen["update"] = names[0] if names and not due else None
    ctx.store.set_state({"change_checks": [*checks, seen][-KEPT:]})
    if seen["update"] is None:
        return None
    ctx.store.set_state({"last_change_update": {**(state.get("last_change_update") or {}), "rise" if names[0] == RISE else "error": str(T.date())}})
    ctx.store.event(T.date(), "feature_change", s.champion, decision="train again", group=names[0], features=names, **({"feature": feature} if feature else {}),
                    **{k: seen[k] for k in ("error_ratio", "p") if seen.get(k) is not None})
    return f"change:{names[0]}"
