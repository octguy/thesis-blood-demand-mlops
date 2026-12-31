"""Which feature has changed, and does the model have to learn again because of it?

`policy.retrain_on_change` switches this on. Once every `every_days` days, before the forecast, the night asks two questions
about the model in use:
- input: has a feature moved away from the same weeks of last year, does that move the forecast, and has the error risen?
  The feature with the largest move is named.
- error: do the errors of the last weeks still depend on a group of features (weekday, recent demand, weather)? Then the relation
  between that group and the demand is no longer the one the model learned. A weekday never moves, so only this question sees
  that Mondays became busier.
A yes in two checks running starts an update at once: `policies.step` updates the model in use, and the models for 7 and 30 days
follow (ops/longer.py). The way of updating is that of the calendar (`policy.update`), and so is the gate: a new copy whose forecasts
are too far from the old one is not used. The calendar stays as the longest time between two updates.

Everything here uses days before T. A check is kept in the state (`change_checks`), an update in `model_events` (`feature_change`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import feature_drift

DAY = pd.Timedelta(days=1)
YEAR = 52 * 7 * DAY
SHUFFLES, KEPT = 499, 60
SETTINGS = {"every_days": int, "input": {"window_days": int, "ks": float, "impact": float, "error_ratio": float, "rest_days": int},
            "error": {"window_days": int, "p": float, "rest_days": int}}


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
    if settings["error"]["window_days"] % 7 or settings["input"]["window_days"] % 7:
        raise ValueError("policy.retrain_on_change: the windows must be whole weeks")


def groups(columns) -> dict[str, list[str]]:
    """The inputs of a model by what they say. The weekday is known for every day, whether the model uses it or not."""
    columns = list(columns)
    found = {"weekday": [], "recent_demand": [c for c in columns if c.startswith(("dev_", "lag_", "roll_"))], "weather": [c for c in columns if c.startswith("exog_")]}
    return {k: v for k, v in found.items() if v or k == "weekday"}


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


def _inputs(ctx, T, version: str, rule: dict, state: dict) -> tuple[list[dict], float | None]:
    """Every feature of the model against the same weeks of last year, largest move first, and the error against the usual one."""
    columns, predict = ctx.registry.columns(version) or list(ctx.registry._loaded(version).columns), lambda f: ctx.registry.predict(version, f)
    dates = pd.date_range(end=T - DAY, periods=rule["window_days"])
    now, old = (ctx.frame.reindex(d)[columns] for d in (dates, dates - YEAR))
    if now.isna().any(axis=None) or old.isna().any(axis=None):
        return [], None
    rows = ctx.store.query("SELECT score FROM monitoring WHERE date >= ? AND date < ? AND score IS NOT NULL", (str(dates[0].date()), str(T.date())))
    enough = len(rows) >= rule["window_days"] - 1
    return feature_drift.rank(old, now, predict), float(np.mean([r["score"] for r in rows])) / state["reference_score"] if enough else None


def look(ctx, T, s, *, due: bool) -> str | None:
    """`change:<feature>` if a changed feature asks for an update tonight. `due`: the calendar updates tonight anyway."""
    rule, state = ctx.ops["policy"]["retrain_on_change"], ctx.store.get_state()
    begins = pd.Timestamp(state["ops_start"])
    if (T - begins).days % rule["every_days"]:
        return None
    checks = state.get("change_checks", [])
    before = checks[-1] if checks and checks[-1]["date"] == str((T - rule["every_days"] * DAY).date()) else {}
    since = pd.Timestamp(state.get("last_change_update") or begins - 10_000 * DAY)
    seen, found = {"date": str(T.date()), "version": s.champion}, []

    first = rule["input"]
    if (T - begins).days >= first["window_days"]:
        ranked, ratio = _inputs(ctx, T, s.champion, first, state)
        moved = [r["feature"] for r in ranked if (r["ks"] or 0) >= first["ks"] and (r["impact"] or 0) >= first["impact"]]
        seen |= {"error_ratio": ratio, "moved": moved, "features": [{k: r[k] for k in ("feature", "ks", "impact", "reference_mean", "current_mean") if k in r} for r in ranked[:8]]}
        lasting = [f for f in moved if f in before.get("moved", [])]
        if lasting and ratio is not None and ratio > first["error_ratio"] and (T - s.trained_until).days >= first["rest_days"]:
            found.append(("input", lasting))

    second = rule["error"]
    if (T - begins).days >= second["window_days"] and (errors := _errors(ctx, T, second["window_days"])) is not None:
        days = ctx.frame.reindex(errors.index)
        p = p_values(errors.to_numpy(), {g: np.eye(7)[errors.index.day_of_week] if g == "weekday" else days[c].ffill().bfill().to_numpy(float)
                                        for g, c in groups(ctx.registry.columns(s.champion)).items()}, np.random.default_rng(T.toordinal()))
        seen |= {"p": p, "unexplained": [g for g in p if p[g] <= second["p"]]}
        lasting = [g for g in seen["unexplained"] if g in before.get("unexplained", [])]
        if lasting and (T - since).days >= second["rest_days"]:
            found.append(("error", sorted(lasting, key=p.get)))

    names = [n for _, them in reversed(found) for n in them]  # what the errors depend on says more than what moved
    seen["update"] = names[0] if names and not due else None
    ctx.store.set_state({"change_checks": [*checks, seen][-KEPT:]})
    if seen["update"] is None:
        return None
    ctx.store.set_state({"last_change_update": str(T.date())})
    ctx.store.event(T.date(), "feature_change", s.champion, decision="update the models", feature=names[0], features=names,
                    signals=[kind for kind, _ in found], **{k: seen[k] for k in ("error_ratio", "p") if seen.get(k) is not None})
    return f"change:{names[0]}"
