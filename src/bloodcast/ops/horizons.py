"""Independent experimental Champions for rolling totals, alongside the operational forecast.

At T the last observation is T-1. A label starting at i becomes available at i+h.
Workers only see the same immutable history, never a DB connection. Persist numeric
parameters, not pickles. Search runs after publication, for the next night's trial.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product

import numpy as np
import pandas as pd
from sklearn.linear_model import SGDRegressor
from sklearn.tree import DecisionTreeRegressor

from ..reliability import DAY
from .calibration import conformal_q
from .outlook import HORIZONS, MIN_ERRORS, PAST

SPANS = (1, *HORIZONS)
CADENCE = 90
MARGIN = 0.01
WINDOWS = (0, 90, 180, 337, 365)
MAX_TRIALS = 5
FOLDS = 6
BLOCK = 14
# Every model includes weekly seasonality. Other groups are evaluated jointly.
SETS = {
    "week": ("sin", "cos", "lag7"),
    "recent": ("sin", "cos", "lag7", "lag1", "mean7", "mean28"),
    "trend": ("sin", "cos", "lag7", "mean28", "mean56", "month_sin", "month_cos"),
}
KINDS = ("huber", "ridge", "tree")
LOG = logging.getLogger(__name__)


def design(past, first):
    """One row per forecast origin. No future actuals or interpolated labels."""
    history = past.loc[: first - DAY]
    days = pd.date_range(history.index[0], first)
    y = history.reindex(days)
    previous = y.shift()
    level = previous.rolling(90, min_periods=75).mean().clip(lower=1)
    week = 2 * np.pi * days.day_of_week / 7
    year = 2 * np.pi * (days.month - 1) / 12
    frame = pd.DataFrame(
        {
            "level": level,
            "sin": np.sin(week),
            "cos": np.cos(week),
            "month_sin": np.sin(year),
            "month_cos": np.cos(year),
            "lag1": previous / level - 1,
            "lag7": y.shift(7) / level - 1,
        }
    )
    for n in (7, 28, 56):
        frame[f"mean{n}"] = previous.rolling(n, min_periods=n - 1).mean() / level - 1
    # A missing lag contributes no deviation from the historical level.
    return frame.fillna({k: 0.0 for k in frame if k != "level"}), y


def _fit(x, y, kind, initial=None):
    if kind == "ridge":
        a = np.column_stack([np.ones(len(x)), x])
        penalty = np.diag([0.0] + [1.0] * x.shape[1])
        return {"weights": np.linalg.solve(a.T @ a + penalty, a.T @ y).tolist()}
    if kind == "huber":
        # Fixed scaling by the causal level allows updates without re-estimating a scaler.
        model = SGDRegressor(
            loss="huber",
            epsilon=0.2,
            learning_rate="constant",
            eta0=0.01,
            random_state=42,
            tol=None,
            max_iter=5 if initial else 30,
        )
        if initial:
            w = np.asarray(initial["weights"])
            model.fit(x, y, coef_init=w[1:].copy(), intercept_init=w[:1].copy())
        else:
            model.fit(x, y)
        return {"weights": [float(model.intercept_[0]), *model.coef_.tolist()]}
    if kind != "tree":
        raise ValueError(f"Unknown model family: {kind}")
    tree = DecisionTreeRegressor(max_depth=4, min_samples_leaf=20, random_state=42).fit(x, y).tree_
    return {
        "nodes": [
            list(row)
            for row in zip(
                tree.feature.tolist(),
                tree.threshold.tolist(),
                tree.children_left.tolist(),
                tree.children_right.tolist(),
                tree.value.ravel().tolist(),
            )
        ]
    }


def predict(model, frame, h):
    x = frame[list(SETS[model["features"]])].to_numpy()
    if model["kind"] == "tree":

        def leaf(row):
            node = 0
            while True:
                col, threshold, left, right, value = model["nodes"][node]
                if left < 0:
                    return value
                node = left if row[col] <= threshold else right

        residual = np.array([leaf(row) for row in x.astype(np.float32)])
    else:
        bias, *weights = model["weights"]
        residual = x @ weights + bias
    pred = h * frame.level.to_numpy() * (1 + residual)
    if not np.isfinite(pred).all():
        raise ValueError("Invalid total")
    return np.maximum(0, np.rint(pred)).astype(int)


class InsufficientLabels(ValueError):
    pass


def fit(data, h, cutoff, kind, features, window, initial=None):
    frame, y = data
    # Exclude every target straddling the cutoff, including inside validation folds.
    labels = y.loc[: cutoff - DAY].rolling(h).sum().shift(1 - h)
    if initial:
        labels = labels.loc[pd.Timestamp(initial["cutoff"]) - (h - 1) * DAY :]
    elif window:
        labels = labels.loc[cutoff - window * DAY :]
    labels = labels.dropna()
    rows = frame.loc[labels.index].dropna()
    # A 90-day calendar window contains only 61 possible 30-day labels.
    minimum = 60 if window == 90 else 90
    if len(rows) < (1 if initial else minimum):
        raise InsufficientLabels("Too few complete labels")
    target = labels.loc[rows.index].to_numpy() / (h * rows.level.to_numpy()) - 1
    params = _fit(rows[list(SETS[features])].to_numpy(), target, kind, initial)
    return dict(
        kind=kind,
        features=features,
        window=window,
        cutoff=str(cutoff.date()),
        first=str(rows.index[0].date()),
        last=str((rows.index[-1] + (h - 1) * DAY).date()),
        samples=len(rows),
        **params,
    )


def spec(model):
    return {k: v for k, v in model.items() if k not in ("weights", "nodes")}


def _shortlist(data, h, champion, ranking, baseline):
    """Choose the top eligible recipe, then prefer new families, feature sets and windows."""
    remaining = [(i, r) for i, r in enumerate(ranking, 1) if r["mae"] < baseline * (1 - MARGIN)]
    seen = {k: set() for k in ("kind", "features", "window")}
    trials = []
    while remaining and len(trials) < MAX_TRIALS:
        # max keeps validation order among equal diversity scores.
        rank, recipe = max(remaining, key=lambda item: sum(item[1][k] not in seen[k] for k in seen))
        remaining.remove((rank, recipe))
        try:
            model = fit(
                data,
                h,
                data[0].index[-1],
                recipe["kind"],
                recipe["features"],
                recipe["window"],
                champion if recipe["update"] == "fine_tune" else None,
            )
        except InsufficientLabels:
            recipe["ineligible"] = "insufficient_labels"
            continue
        trials.append(dict(model, update=recipe["update"], rank=rank))
        for key, values in seen.items():
            values.add(recipe[key])
    return trials


def propose(data, h, champion):
    """Rank training recipes on identical untouched folds; retain the frozen incumbent on ties."""
    frame, y = data
    cutoff = frame.index[-1]
    actual = y.rolling(h).sum().shift(1 - h).dropna()
    start = max(pd.Timestamp(champion["cutoff"]) + DAY, cutoff - 365 * DAY)
    actual = actual.loc[start:]
    if len(actual) < FOLDS * BLOCK:
        return {"decision": "insufficient_history"}, []
    starts = np.linspace(0, len(actual) - BLOCK, FOLDS, dtype=int)
    blocks = [actual.iloc[i : i + BLOCK] for i in starts]
    actual = pd.concat(blocks)
    active = (champion["kind"], champion["features"], champion["window"])
    recipes = [(kind, group, window, False) for kind, group, window in product(KINDS, SETS, WINDOWS)]
    if champion["kind"] == "huber":
        recipes.append((*active, True))
    scores = []
    for kind, group, window, tune in recipes:
        errors = []
        for block in blocks:
            try:
                candidate = fit(
                    data,
                    h,
                    block.index[0],
                    kind,
                    group,
                    window,
                    champion if tune else None,
                )
            except InsufficientLabels:
                break
            errors.extend(abs(predict(candidate, frame.loc[block.index], h) - block.to_numpy()))
        if len(errors) != len(actual):
            continue
        update = "fine_tune" if tune else "refit" if (kind, group, window) == active else "alternative"
        scores.append(
            {
                "kind": kind,
                "features": group,
                "window": window,
                "update": update,
                "mae": float(np.mean(errors)),
            }
        )
    baseline = float(np.mean(abs(predict(champion, frame.loc[actual.index], h) - actual.to_numpy())))
    if not scores:
        return {"decision": "insufficient_history"}, []
    ranking = sorted(scores, key=lambda r: r["mae"])
    trials = _shortlist(data, h, champion, ranking, baseline)
    return {
        "decision": "shadow" if trials else "keep",
        "ranks": [m["rank"] for m in trials],
        "baseline": baseline,
        "ranking": ranking,
        "validation_n": len(actual),
        "fold_starts": [str(b.index[0].date()) for b in blocks],
        "validation_first": str(actual.index[0].date()),
        "validation_last": str(actual.index[-1].date()),
    }, trials


def shadow_verdict(rows, h, *, count=1, final=False):
    """Each row holds an origin and signed errors for Champion, scheduled Huber and Challenger."""
    if len(rows) < max(28, 2 * h):
        return None
    disjoint = []
    for i, row in enumerate(rows):
        if not disjoint or pd.Timestamp(row[0]) >= pd.Timestamp(rows[disjoint[-1]][0]) + h * DAY:
            disjoint.append(i)
    if len(disjoint) < (9 if final else 6):
        return None
    errors = np.array([r[1:] for r in rows])
    mae = np.abs(errors).mean(axis=0)
    bias = errors.mean(axis=0)
    # Resample paired, non-overlapping totals. This is a screening rule, not a significance test.
    subset = np.abs(errors[disjoint])
    gap = subset[:, 2:] - subset[:, :2]
    draws = np.random.default_rng(42).integers(len(gap), size=(10000, len(gap)))
    # Budget both controls and both looks for the full original cohort, even after attrition.
    quantile = 1 - 0.05 / (count * 2 * 2)
    upper = np.quantile(gap[draws].mean(axis=1), quantile, axis=0)
    checks = {
        "margin": bool(mae[2] < min(mae[:2]) * (1 - MARGIN)),
        "bias": bool(abs(bias[2]) <= min(abs(bias[:2]))),
        "uncertainty": bool(max(upper) < 0),
    }
    action = "reject"
    if all(checks.values()):
        action = "promote"
    elif not final and mae[2] < min(mae[:2]):
        action = "extend"
    return {
        "action": action,
        "quantile": quantile,
        "n": len(rows),
        "disjoint": len(disjoint),
        "checks": checks,
        "champion_mae": float(mae[0]),
        "scheduled_mae": float(mae[1]),
        "challenger_mae": float(mae[2]),
        "bias": bias.tolist(),
        "upper_gap": upper.tolist(),
    }


def _judge(state, h):
    trials, rows = state["challengers"], state["shadow"]
    extension = state.get("extension")
    if extension and len(rows) < extension["after"]:
        return None
    count = extension["count"] if extension else state.get("cohort_size", len(trials))
    outcomes = []
    for model in trials:
        rank = str(model["rank"])
        matched = [[day, old, ref, errors[rank]] for day, old, ref, errors in rows]
        result = shadow_verdict(matched, h, count=count, final=bool(extension))
        if result is None:
            return None
        outcomes.append(dict(result, candidate=spec(model)))
    passed = [i for i, r in enumerate(outcomes) if r["action"] == "promote"]
    if passed:
        winner = min(passed, key=lambda i: (outcomes[i]["challenger_mae"], trials[i]["rank"]))
        state.update(previous=state["champion"], champion=trials[winner])
        for i, result in enumerate(outcomes):
            if i != winner and result["action"] != "reject":
                result["action"] = "superseded"
        action = "promote"
    else:
        active = [model for model, r in zip(trials, outcomes) if r["action"] == "extend"]
        action = "extend" if active else "reject"
        if active:
            state["extension"] = {"count": count, "after": len(rows) + max(14, 3 * h)}
            state["challengers"] = active
    return {"action": action, "look": 2 if extension else 1, "n": len(rows), "outcomes": outcomes}


def _clear_trials(state):
    state.update(challengers=[], shadow=[])
    state.pop("extension", None)
    state.pop("cohort_size", None)
    state.pop("challenger", None)


def _upgrade(state):
    """Preserve an in-flight single trial and the forecasts it issued before the upgrade."""
    old = state.pop("challenger", None)
    if old:
        state["challengers"] = [dict(old, rank=1)]
        state["shadow"] = [[day, err, ref, {"1": other}] for day, err, ref, other in state["shadow"]]
        for row in state["pending"]:
            if row.get("candidate") == old["cutoff"]:
                row["others"] = {"1": row["other"]}
    state.setdefault("challengers", [])


def _degradation(pairs, h):
    size = max(14, h)
    if len(pairs) < 2 * size:
        return None
    blocks = np.mean(np.array(pairs[-2 * size :]).reshape(2, size, 2), axis=1)
    if np.all(blocks[:, 0] > 1.10 * blocks[:, 1]):
        return {"action": "rollback", "n": 2 * size, "blocks": blocks.tolist()}
    return None


def _reset_monitor(lane):
    lane.update(recent=[], monitor=[])
    # Different models can share a cutoff. Keep issued errors for calibration only.
    for pending in lane["pending"]:
        pending["version"] = None


def _advance(data, h, prior, mode, paused):
    frame, y = data
    first = frame.index[-1]
    state = deepcopy(prior)
    if not state:
        state = {
            "champion": fit(data, h, first, "huber", "recent", 0),
            "pending": [],
            "errors": [],
            "shadow": [],
            "review": str(first.date()),
            "recent": [],
            "challengers": [],
        }
    audit = {}
    champ = state["champion"]
    guarded = mode == "adaptive"
    if guarded and "scheduled" not in state:
        # Pre-upgrade shadow pairs lack the contemporaneous control and signed errors.
        state["shadow"] = []
        state["monitor"] = []
        state["scheduled"] = champ if not prior else fit(data, h, first, "huber", "recent", 0)
    _upgrade(state)
    trials = state["challengers"]
    if guarded and not paused and (first - pd.Timestamp(state["scheduled"]["cutoff"])).days >= CADENCE:
        state["scheduled"] = fit(data, h, first, "huber", "recent", 0)
    due = first - h * DAY
    while state["pending"] and pd.Timestamp(state["pending"][0]["first"]) <= due:
        row = state["pending"].pop(0)
        start = pd.Timestamp(row["first"])
        value = y.loc[start : start + (h - 1) * DAY].sum(min_count=h)
        if pd.isna(value):
            continue
        state["errors"].append([row["first"], abs(row["served"] - float(value))])
        if row["version"] == champ["cutoff"]:
            error = row["raw"] - float(value)
            state["recent"] = (state["recent"] + [abs(error)])[-56:]
            if guarded and "scheduled" in row:
                control = row["scheduled"] - float(value)
                state["monitor"] = (state["monitor"] + [[abs(error), abs(control)]])[-2 * max(14, h) :]
                if trials and row.get("candidate") == trials[0]["cutoff"]:
                    errors = {rank: total - float(value) for rank, total in row["others"].items()}
                    state["shadow"].append([row["first"], error, control, errors])
    state["errors"] = [r for r in state["errors"] if pd.Timestamp(r[0]) >= first - PAST * DAY]
    if guarded and not paused:
        verdict = _degradation(state["monitor"], h)
        if verdict:
            verdict["replaced"] = spec(champ)
            state.update(previous=champ, champion=state["scheduled"], review=str(first.date()))
            verdict["cancelled"] = [spec(m) for m in trials]
        elif trials:
            verdict = _judge(state, h)
        if verdict:
            audit["verdict"] = verdict
            if verdict["action"] in ("rollback", "promote"):
                _reset_monitor(state)
            if verdict["action"] != "extend":
                _clear_trials(state)
            champ, trials = state["champion"], state["challengers"]
    age = (first - pd.Timestamp(state["review"])).days
    if mode == "scheduled" and not paused and age >= CADENCE:
        state["champion"] = champ = fit(data, h, first, "huber", "recent", 0)
        state.update(review=str(first.date()), recent=[])
    raw = int(predict(champ, frame.tail(1), h)[0])
    pending = {"first": str(first.date()), "raw": raw, "version": champ["cutoff"]}
    if guarded:
        pending["scheduled"] = int(predict(state["scheduled"], frame.tail(1), h)[0])
        audit.update(
            scheduled_total=pending["scheduled"],
            scheduled_cutoff=state["scheduled"]["cutoff"],
        )
    totals = {}
    for model in trials:
        try:
            totals[str(model["rank"])] = int(predict(model, frame.tail(1), h)[0])
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            # A broken shadow must not displace the serving model or relax the other tests.
            state.setdefault("cohort_size", len(trials))
            audit.setdefault("failed_trials", []).append({"rank": model["rank"], "error": type(exc).__name__})
            LOG.exception("Horizon %d dropped Challenger rank %d", h, model["rank"])
    if len(totals) != len(trials):
        trials = state["challengers"] = [m for m in trials if str(m["rank"]) in totals]
        if not trials:
            _clear_trials(state)
    if trials:
        pending.update(others=totals, candidate=trials[0]["cutoff"])
        audit["challengers"] = [dict(spec(m), total=totals[str(m["rank"])]) for m in trials]
        audit["extended"] = "extension" in state
        audit["shadow_total"] = audit["challengers"][0]["total"]
    state["pending"].append(pending)
    recent = state["recent"]
    reason = None
    if (
        guarded
        and not paused
        and not trials
        and "verdict" not in audit
        and (first - pd.Timestamp(champ["cutoff"])).days >= FOLDS * BLOCK + h
    ):
        if set(KINDS) - set(state.get("catalog", KINDS)):
            reason = "catalog"
        elif age >= CADENCE:
            reason = "schedule"
        elif age >= 56 and len(recent) == 56 and np.mean(recent[-28:]) > 1.25 * np.mean(recent[:28]):
            reason = "error"
    state.setdefault("catalog", list(KINDS))
    audit.update(
        champion=spec(champ),
        challenger=spec(trials[0]) if trials else None,
        matched=len(state["shadow"]),
        raw=raw,
        review=reason,
        completed=len(state["errors"]),
    )
    if state.pop("selection", None) is not None:
        audit["selection"] = prior["selection"]
    return state, audit


def _parallel(job, horizons, workers):
    def safe(h):
        try:
            return job(h)
        except Exception as exc:
            LOG.exception("Horizon %d failed", h)
            return None, {"error": type(exc).__name__}

    if workers == 1:
        return {h: safe(h) for h in horizons}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip(horizons, pool.map(safe, horizons)))


def issue(data, previous, fallback, mode="adaptive", paused=False, workers=3):
    """Project totals onto nested nonnegative segments, preserving the shortest horizon."""
    results = _parallel(lambda h: _advance(data, h, previous.get(str(h)), mode, paused), SPANS, workers)
    state, periods, daily = dict(previous), {}, []
    for h, (lane, audit) in results.items():
        key = str(h)
        goal = max(sum(daily), audit.get("raw", sum(fallback[:h])))
        weights = np.asarray(fallback[len(daily) : h], dtype=float)
        if not weights.sum():
            weights.fill(1)
        edges = np.rint((goal - sum(daily)) * weights.cumsum() / weights.sum()).astype(int)
        daily.extend(np.diff(edges, prepend=0).tolist())
        audit["total"] = sum(daily)
        periods[key] = audit
        if lane:
            state[key] = lane
            lane["pending"][-1]["served"] = audit["total"]
            if len(lane["errors"]) >= MIN_ERRORS:
                radius = int(conformal_q([r[1] for r in lane["errors"]], 0.2))
                audit.update(lower=max(0, goal - radius), upper=goal + radius)
    return state, {"daily": daily, "periods": periods}


def review(data, state, plan, workers=3):
    """Launch a matched cohort at the next issue, after committing the current forecast."""
    due = [h for h in SPANS if plan["periods"][str(h)].get("review")]
    if not due:
        return {}

    def search(h):
        model = state[str(h)]["champion"]
        report, candidate = propose(data, h, model)
        if plan["periods"][str(h)]["review"] == "error" and len(data[0]) >= 393:
            from .feature_drift import rank

            inputs = data[0].iloc[:-1][["level", *SETS[model["features"]]]]
            report["drift"] = rank(
                inputs.iloc[-392:-364],
                inputs.tail(28),
                lambda rows: predict(model, rows, h).reshape(-1, 1),
            )
        return report, candidate

    changes = {}
    for h, (report, candidate) in _parallel(search, due, workers).items():
        key = str(h)
        if report is None:
            continue
        changes[key] = dict(
            state[key],
            catalog=list(KINDS),
            review=str(data[0].index[-1].date()),
            selection=report,
            challengers=candidate or [],
        )
    return changes


def nightly(ctx, first, plan, st):
    """Run inference inside the night's transaction. The caller starts search after commit."""
    history = ctx.total.mask(ctx.total.index.isin(ctx.imputed))
    data = design(history, first)
    state, result = issue(
        data,
        st.get("horizons", {}),
        plan["daily"],
        paused=bool(st.get("automation_paused")),
    )
    ctx.store.set_state({"horizons": state})
    plan["adaptive"] = result
    return data, state, result


def after_commit(store, data, state, result):
    changes = review(data, state, result)
    if changes:
        with store.write():
            live = store.get_state()
            if (
                live["last_run_day"] == str(data[0].index[-1].date())
                and not live.get("automation_paused")
                and live["horizons"] == state
            ):
                store.set_state({"horizons": {**state, **changes}})


def rollback(store, h, *, operator, reason):
    """Restore only this horizon; preserve every forecast issued before the intervention."""
    if h not in SPANS or not operator.strip() or not reason.strip():
        raise ValueError("Specify a horizon, operator and reason")
    with store.write():
        st = store.get_state()
        lane = st["horizons"][str(h)]
        if not lane.get("previous"):
            raise ValueError("No previous Champion for this horizon")
        lane.update(
            champion=lane.pop("previous"),
            review=st["last_run_day"],
        )
        _clear_trials(lane)
        _reset_monitor(lane)
        lane["selection"] = {
            "decision": "rollback",
            "operator": operator,
            "reason": reason,
        }
        store.set_state({"horizons": st["horizons"]})
