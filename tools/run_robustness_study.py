"""T1–T5, T11 and T12 of docs/giao-thuc-kiem-tra-do-ben.md.

    .venv/bin/python tools/run_robustness_study.py --stage all

Every invocation checks the stored policies first. 'forecast' fills the cache,
then individual checks can run independently. 'stars' reads their daily losses.
"""

from __future__ import annotations

import os

os.environ["OMP_NUM_THREADS"] = os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = os.environ["NUMEXPR_NUM_THREADS"] = "1"

import argparse
import hashlib
import shlex
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from itertools import combinations, product
from pathlib import Path

import numpy as np
import pandas as pd
import robustness_statistics as statistics
import run_method_review as review
import yaml

from bloodcast import policy
from bloodcast.ops import policies

study, nightly, read, write = review.study, review.nightly, review.read, review.write
CONFIG = study.CONFIG.with_name("robustness_study.yaml")
OUT = study.OUT / "robustness"
DAY = pd.Timedelta(days=1)
METRICS = ["pinball", "mae", "coverage_80", "mean_width"]
FACTORS = ["cadence", "alert", "shadow"]
ALL = "mean"
QR = "quantile_regression"


def direct(spec):
    model = spec["model"]
    columns = [c.removeprefix("dev_") for c in model["columns"]]
    return {**{k: v for k, v in spec.items() if k != "target_anchor"}, "model": {**model, "columns": columns}}


def absent(*args, **kwargs):
    raise SystemExit("Missing forecast. Run --stage forecast first.")


@dataclass
class Run:
    s: dict
    frame: pd.DataFrame
    gaps: pd.DatetimeIndex
    cache: Path

    def forecast(self, model, cadence, variant="level", make=False):
        s = self.s
        spec = s["specs"][model]
        if variant == "direct":
            spec = direct(spec)
        n = study.effective_refit_days(cadence, s["start"], s["end"])
        periods = [(nightly.warm_up_start(s), pd.Timestamp(s["start"]) - DAY, n), (s["start"], s["end"], n)]
        name = f"{s['start']}-{s['end']}-{model}-{variant}-{cadence}"
        return nightly.forecast(self.cache, name, spec, periods, self.frame, self.gaps,
                                nightly.rolling_origin_quantiles if make else absent)

    def pool(self, cadence, models=None, variant="level"):
        return {m: self.forecast(m, cadence, variant) for m in models or self.s["specs"]}

    def replay(self, pool, model, settings):
        q = self.s["quantiles"]
        raw = {m: f[q] for m, f in pool.items() if settings.alert_level or m == model}
        return policy.replay(raw, pool[model]["y_true"], model, settings, self.s["start"], self.gaps)


def generate(job):
    run, m, cadence, variant = job
    run.forecast(m, cadence, variant, make=True)


def jobs(runs, continuous, cfg, options):
    for run in runs:
        for n, m in product(cfg["windows"], run.s["specs"]):
            yield run, m, n, "level"
        for n, m in product((0, run.s["cadence_days"]), options["direct_models"]):
            yield run, m, n, "direct"
    for n, m in product((0, continuous.s["cadence_days"]), continuous.s["specs"]):
        yield continuous, m, n, "level"


def agreement(run, path):
    s = run.s
    stored = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    model = s["starting_model"]
    pools = {True: run.pool(0, [model]), False: run.pool(s["cadence_days"])}
    rows = []
    for name, kind in s["policies"].items():
        table, _ = run.replay(pools[kind in policies.FIXED], model, nightly.settings(s, kind))
        old = stored[stored.policy == name]
        nightly.check_scores(s, name, old.y_true)
        columns = [*nightly.SHOWN, "y_true"]
        if (not table.model.equals(old.model) or
                not np.allclose(table[columns], old[columns], atol=s["agreement_tolerance"], rtol=0, equal_nan=True)):
            raise SystemExit(f"Replay differs from {path} for {name}. Stopping before any study results.")
        rows.append({"year": s["year"], "policy": name, "days": len(old), "max_abs_error": (table[nightly.SHOWN] - old[nightly.SHOWN]).abs().max().max()})
    return rows


def metrics(f, q):
    scores = study.score(f, q)
    return {k: scores[k] for k in METRICS}


def average(table, by):
    return table.groupby(by, as_index=False)[METRICS].mean().assign(model=ALL)


def save(home, name, table):
    write(home / f"{name}.csv", table.to_csv(index=False))


def daily(home, losses):
    table = pd.DataFrame(losses)
    if not np.isfinite(table.to_numpy()).all():
        raise ValueError("Incomplete or unpaired daily losses")
    save(home, "daily_losses", table.rename_axis("date").reset_index())


def compare(gain, boot, starred=False):
    """Positive is better for the named option. Preserve calendar gaps in every draw."""
    if gain.empty or not np.isfinite(gain).all():
        raise ValueError("Comparisons require complete, paired observations")
    result = {"gain": float(gain.mean())}
    for block in [boot["block_days"], *boot["sensitivity_block_days"]]:
        samples = study.resampled_means(gain, block, boot["draws"], boot["seed"])
        suffix = "" if block == boot["block_days"] else f"_block{block}"
        low, high = np.quantile(samples, study.interval_ends(boot))
        result.update({f"gain_low{suffix}": low, f"gain_high{suffix}": high})
        if not suffix and starred:
            result["p"] = statistics.two_sided(samples)
    identical = review.same(gain, np.zeros(len(gain)))
    return {**result, "conclusion": review.conclusion(result, identical)}


def anova(grid):
    """Balanced factorial decomposition, including every shadow copy of 'no alert'."""
    y = grid.pinball
    residuals = {(): y.mean()}
    rows = []
    for n in range(1, len(FACTORS) + 1):
        for keys in combinations(FACTORS, n):
            marginal = grid.groupby(list(keys)).pinball.transform("mean")
            component = marginal - sum(v for k, v in residuals.items() if set(k) < set(keys))
            residuals[keys] = component
            rows.append({"term": ":".join(keys), "sum_squares": component.dot(component)})
    out = pd.DataFrame(rows)
    out["share"] = out.sum_squares / out.sum_squares.sum()
    return out


def grid_job(job):
    run, cadence, alerts, shadows = job
    s, pool = run.s, run.pool(cadence)
    base, q = nightly.settings(s, "pool"), s["quantiles"]
    rows, losses = [], {}
    for a in alerts:
        for d in shadows if a else [0]:
            cell = cadence, a, d
            settings = replace(base, alert_level=a or None, shadow_days=d)
            loss = {}
            for m in pool:
                replay, _ = run.replay(pool, m, settings)
                served = nightly.views(replay, q)["served"]
                rows.append(dict(zip(FACTORS, cell)) | dict(model=m, **metrics(served, q)))
                loss[m] = study.daily_loss(served, q)
            losses[cell] = pd.DataFrame(loss)
    return pd.DataFrame(rows), losses


def t1(home, runs, cfg, rules, workers):
    alerts, shadows = [0, *rules["alert"]["levels"]], rules["shadow"]["days"]
    s = runs[0].s
    current = s["cadence_days"], s["alert_level"], s["shadow_days"]
    grids, parts, ranks = [], [], []
    for run in runs:
        tables, losses = [], {}
        for table, cells in workers.map(grid_job, [(run, n, alerts, shadows) for n in cfg["windows"]]):
            tables.append(table)
            losses.update(cells)
        per_model = pd.concat(tables)
        means = average(per_model, FACTORS).set_index(FACTORS)
        grid = pd.DataFrame(product(cfg["windows"], alerts, shadows), columns=FACTORS)
        grid["pinball"] = [means.at[(n, a, d if a else 0), "pinball"] for n, a, d in grid.itertuples(index=False, name=None)]
        parts.append(anova(grid).assign(year=run.s["year"]))
        means["rank"] = means.pinball.rank(method="min")
        ranks.append(means.pinball)
        if run is runs[0]:
            best = means.pinball.idxmin()
            reference = losses[best].mean(axis=1)
            vs = pd.DataFrame([compare(reference - losses[k].mean(axis=1), s["bootstrap"]) for k in means.index], index=means.index)
            means = means.join(vs)
            result = {"best": dict(zip(FACTORS, best)), "current_rank": int(means.at[current, "rank"]),
                          "not_clearly_worse": int((means.conclusion != review.HARM).sum()), "distinct_cells": len(means), "factorial_cells": len(grid)}
        else:
            daily(home, {f"{label}__{m}": loss for label, cell in (("best", best), ("current", current)) for m, loss in losses[cell].items()})
        grids.append(pd.concat([per_model, means.reset_index()]).assign(year=run.s["year"]))
    save(home, "grid", pd.concat(grids))
    save(home, "anova", pd.concat(parts))
    return {**result, "spearman": ranks[0].corr(ranks[1], method="spearman"), "note": "The current settings were selected on the first year."}


def summaries(home, views, s, pairs, separate=False):
    """Scores by year and model, plus paired gains from the daily means."""
    q, boot = s["quantiles"], s["bootstrap"]
    losses = {k: study.daily_loss(f, q) for k, f in views.items()}
    scores, comparisons = [], []
    years = next(iter(losses.values())).index.year.unique()
    models = list(dict.fromkeys(m for _, m in views))
    for year in [*years, *([] if len(years) == 1 else ["pooled"])]:
        def subset(f, year=year):
            return f[f.index.year.isin(years[-2:])] if year == "pooled" else f[f.index.year == year]

        for (label, m), f in views.items():
            scores.append(dict(year=year, policy=label, model=m, **metrics(subset(f), q)))
        for name, weights in pairs.items():
            delta = pd.DataFrame({m: subset(sum(w * losses[k, m] for k, w in weights.items())) for m in models})
            if separate and year == "pooled":
                delta = review.pooled({y: part for y, part in delta.groupby(delta.index.year)})
            delta[ALL] = delta.mean(axis=1)
            if separate and QR in models and len(models) > 2:
                delta["except_qr"] = delta[[m for m in models if m != QR]].mean(axis=1)
            for model, gain in delta.items():
                comparisons.append(dict(year=year, comparison=name, model=model, **compare(gain, boot)))
    table = pd.DataFrame(scores)
    save(home, "scores", pd.concat([table, average(table, ["year", "policy"])]))
    save(home, "comparisons", pd.DataFrame(comparisons))
    daily(home, {f"{k}__{m}": v for (k, m), v in losses.items()})


def t2(home, runs):
    rows, effects = [], []
    labels = ["adjust", "refit", "alert"]
    for run in runs:
        s = run.s
        pools = {r: run.pool(s["cadence_days"] if r else 0) for r in (0, 1)}
        losses = {}
        for flags in product((0, 1), repeat=3):
            adjust, refit, alert = flags
            settings = nightly.settings(s, "pool" if alert else "scheduled")
            if not adjust:
                settings = replace(settings, calibration_days=None)
            loss = {}
            for m in pools[refit]:
                table, _ = run.replay(pools[refit], m, settings)
                f = nightly.views(table, s["quantiles"])["served"]
                loss[m] = study.daily_loss(f, s["quantiles"])
                rows.append(dict(year=s["year"], model=m, **dict(zip(labels, flags)), **metrics(f, s["quantiles"])))
            losses[flags] = {s["starting_model"]: loss[s["starting_model"]], ALL: pd.DataFrame(loss).mean(axis=1)}
        for i, part in enumerate(labels):
            for m in (s["starting_model"], ALL):
                gain = sum((1 - 2 * flags[i]) * values[m] for flags, values in losses.items()) / (len(losses) // 2)
                effects.append(dict(year=s["year"], model=m, component=part, **compare(gain, s["bootstrap"])))
    scores = pd.DataFrame(rows)
    save(home, "scores", pd.concat([scores, average(scores, ["year", *labels])]))
    save(home, "effects", pd.DataFrame(effects))
    return {"starting_model": s["starting_model"], "effect": "Mean gain from including the component across the four matched settings."}


def cluster_switches(switches, days):
    """Group switches by destination within a window anchored at its first switch."""
    groups, ids = {}, []
    for row in switches.itertuples():
        if row.new_model not in groups or (row.date - groups[row.new_model]).days >= days:
            groups[row.new_model] = row.date
        ids.append(f"{groups[row.new_model]}-{row.new_model}")
    return switches.assign(event_id=ids)


def t3(home, runs, options):
    parts, switches, counts = {}, [], []
    for run in runs:
        s, year = run.s, run.s["year"]
        fixed, pool = run.pool(0), run.pool(s["cadence_days"])
        for label, kind in s["policies"].items():
            if kind not in ("adjusted", "scheduled", "pool"):
                continue
            for m in pool:
                table, events = run.replay(fixed if kind == "adjusted" else pool, m, nightly.settings(s, kind))
                parts.setdefault((label, m), []).append(nightly.views(table, s["quantiles"])["served"])
                if kind == "pool":
                    after = nightly.after_switches(events, s, pool, run.gaps)
                    switches.append(after.assign(year=year, model=m))
                    full = after[after.full_period.astype(bool)]
                    counts.append({"year": year, "model": m, "switches": len(after), "complete": len(full), "correct": full.still_better.mean()})
    changes = pd.concat(switches).sort_values(["year", "date"], kind="stable")
    changes = cluster_switches(changes, options["switch_cluster_days"])
    save(home, "switches", changes)
    save(home, "counts", pd.DataFrame(counts))
    full = changes[changes.full_period.astype(bool)]
    events = full.groupby(["year", "event_id"], as_index=False).agg(correct=("still_better", "mean"), members=("model", "size"))
    save(home, "events", events)
    summaries(home, {k: pd.concat(v) for k, v in parts.items()}, s,
              {"C-B": {"B": 1, "C": -1}, "B-S2": {"S2": 1, "B": -1}, "C-S2": {"S2": 1, "C": -1}}, separate=True)
    return {"events": changes.event_id.nunique(), "complete": len(events), "correct": float(events.correct.mean()) if len(events) else None}


def t4(home, run):
    s, views = run.s, {}
    fixed, pool = run.pool(0), run.pool(s["cadence_days"])
    for label, kind in s["policies"].items():
        if kind == "checked":
            continue
        for m in pool:
            table, _ = run.replay(fixed if kind in policies.FIXED else pool, m, nightly.settings(s, kind))
            views[label, m] = nightly.views(table, s["quantiles"])["served"]
    summaries(home, views, s, {"B-S2": {"S2": 1, "B": -1}, "C-S2": {"S2": 1, "C": -1}})
    return {"note": "The initial fit has only eleven months of history. The first year informed feature and parameter selection and is descriptive only."}


def t5(home, runs, options):
    views = {}
    for run in runs:
        s = run.s
        for variant, n in product(("direct", "level"), (0, s["cadence_days"])):
            for m, f in run.pool(n, options["direct_models"], variant).items():
                label = variant + ("_refit" if n else "_fixed")
                scored = f.loc[s["start"]:].drop(index=run.gaps)
                views.setdefault((label, m), []).append(scored)
    pairs = {v: {v + "_fixed": 1, v + "_refit": -1} for v in ("direct", "level")}
    pairs["direct-level"] = {**pairs["direct"], **{k: -v for k, v in pairs["level"].items()}}
    summaries(home, {k: pd.concat(v) for k, v in views.items()}, s, pairs, separate=True)
    return {"note": "Raw intervals. Parameters were tuned with the anchor. Compare retraining gains only."}


def reactive(run, model, raw):
    """On each new alert, replace only the suffix and reset its scheduled refits."""
    s, last, refits = run.s, None, []
    settings = nightly.settings(s, "pool")
    while True:
        table, _ = run.replay({model: raw}, model, settings)
        opened = table.alert_open & ~table.alert_open.shift(fill_value=False)
        if last is not None:
            opened &= table.index >= last + settings.recheck_days * DAY
        if not opened.any():
            return table, refits
        last = opened.idxmax()
        refits.append(last)
        suffix = nightly.forecast(run.cache, f"alert-{model}-{last.date()}", s["specs"][model],
                                  [(last, s["end"], s["cadence_days"])], run.frame, run.gaps)
        raw = pd.concat([raw.loc[:last - DAY], suffix])


def delays(run, table, rises, rules):
    s, frame = run.s, run.frame
    level = frame[f"level_{s['features']['level_window']}"]
    adjustment = table.served_upper - table.raw_upper
    opened = table.alert_open & ~table.alert_open.shift(fill_value=False)
    for day in rises:
        watch = opened.loc[day:day + (rules["watch_days"] - 1) * DAY]
        row = {"rise": day, "watched": len(watch), "already_open": table.alert_open.get(day - DAY, False)}
        if watch.any():
            first = watch.idxmax()
            window = rules["window_days"]
            change = frame.y.loc[day:day + (window - 1) * DAY].mean() - frame.y.loc[day - window * DAY:day - DAY].mean()
            row.update(alert=first, delay_days=(first - day).days, demand_change=change,
                       level_change=level[first] - level[day], adjustment_change=adjustment[first] - adjustment[day])
            for k in ("level", "adjustment"):
                row[k + "_share"] = row[k + "_change"] / change
        yield row


def t11(home, runs, options):
    rules = read(review.CONFIG)["part_IIIa"]
    old = pd.read_csv(study.OUT / "method_review/IIIa/rises.csv", usecols=["rise"], parse_dates=["rise"])
    rows, ceiling, lags, refits, comparisons = [], [], [], [], []
    for run in runs:
        s, year = run.s, run.s["year"]
        q, pool = s["quantiles"], run.pool(s["cadence_days"])
        if run is runs[0]:
            rises = old.rise[old.rise.dt.year == year].unique()
        else:
            demand = run.frame.y.mask(run.frame.index.isin(run.gaps))
            rises = review.rises(demand.loc[s["start"]:], rules["window_days"], rules["apart_days"], rules["least_rise_percent"]).index
        base = nightly.settings(s, "pool")
        views = {}
        for m in pool:
            reactive_table, days = reactive(run, m, pool[m])
            refits.extend({"year": year, "model": m, "date": d} for d in days)
            tables = {"reactive": reactive_table}
            for label, settings in (("B", nightly.settings(s, "scheduled")), ("C", base), ("fast", replace(base, **options["fast"]))):
                tables[label], _ = run.replay(pool, m, settings)
            lags.extend(dict(year=year, model=m, **row) for row in delays(run, tables["C"], rises, rules))
            for label, table in tables.items():
                f = nightly.views(table, q)["served"]
                views[label, m] = f
                rows.append(dict(year=year, model=m, policy=label, **metrics(f, q)))
        losses = pd.DataFrame({m: study.daily_loss(views["B", m], q) for m in pool})
        best = []
        for _, block in losses.groupby(np.arange(len(losses)) // s["comparison_days"]):
            winner = block.mean().idxmin()
            best.append(views["B", winner].loc[block.index])
            ceiling.append({"year": year, "start": block.index[0], "end": block.index[-1], "days": len(block), "model": winner,
                                "gain": block.mean().mean() - block[winner].mean()})
        oracle = pd.concat(best)
        rows.append(dict(year=year, model=ALL, policy="hindsight", **metrics(oracle, q)))
        means = {label: pd.DataFrame({m: study.daily_loss(views[label, m], q) for m in pool}).mean(axis=1) for label in tables}
        means["hindsight"] = study.daily_loss(oracle, q)
        for first, second in (("hindsight", "B"), ("fast", "C"), ("fast", "B"), ("reactive", "B")):
            comparisons.append(dict(year=year, comparison=f"{first}-{second}", **compare(means[second] - means[first], s["bootstrap"])))
    table = pd.DataFrame(rows)
    save(home, "scores", pd.concat([table, average(table[table.model != ALL], ["year", "policy"])]))
    save(home, "comparisons", pd.DataFrame(comparisons))
    save(home, "hindsight", pd.DataFrame(ceiling))
    save(home, "delays", pd.DataFrame(lags))
    save(home, "refits", pd.DataFrame(refits, columns=["year", "model", "date"]))
    return {"note": "Hindsight uses future outcomes within each block. It is an upper bound, never a deployable policy."}


def predictor_job(job):
    run, cfg, m, groups, start, end = job
    rules, q = cfg["predictors"], cfg["quantiles"]
    columns = [*rules["initial"], *(c for group in groups for c in rules["candidates"][group])]
    spec = study.model_spec(m, cfg["models"][m]["base"], columns, q)
    name = f"predictors-{start}-{m}-{'-'.join(groups) or 'initial'}"
    f = nightly.forecast(run.cache, name, spec, [(start, end, cfg["development_refit_days"])], run.frame, run.gaps)
    return m, frozenset(groups), f


def select(scores, rules):
    selected = frozenset()
    while True:
        trials = [{"candidate": g, "gain": scores[selected] - scores[selected | {g}]} for g in rules["candidates"] if g not in selected]
        winner = study.best_candidate(trials, rules["selection_rule"])
        if not winner:
            return selected
        selected = selected | {winner}


def reselect(losses, day, rules, window):
    past = losses.loc[losses.index < day].tail(window)
    if len(past) != window:
        raise ValueError("Not enough earlier out-of-sample losses")
    return select(past.mean().to_dict(), rules)


def group_name(groups):
    return "+".join(sorted(groups)) or "initial"


def changes(history):
    changed, returned = 0, 0
    for m in history[0]:
        seen = set()
        for i, selection in enumerate(history):
            if i and selection[m] != history[i - 1][m]:
                changed += 1
                returned += selection[m] in seen
            seen.add(selection[m])
    return changed, returned


def alert_selection(run, start, initial, choose, forecasts):
    """Keep the incumbent's predictors. Each comparison evaluates the newly selected
    alternatives over the preceding scored window, then shadows the winner prospectively."""
    s, active, groups = run.s, start, initial.copy()
    settings = nightly.settings(s, "pool")
    q, days = s["quantiles"], nightly.expected_days(s)[1]
    history, shadow, compared = [groups], None, None
    served, loss = {}, {}

    def load(m, g):
        if (m, g) not in loss:
            f = forecasts[m][g].loc[nightly.warm_up_start(s):s["end"]]
            y = f.y_true.mask(f.index.isin(run.gaps))
            served[m, g] = policy.served_quantiles(f[q], y, settings.calibration_days, settings.calibration_gamma).assign(y_true=y).loc[days]
            loss[m, g] = study.daily_loss(f.loc[days], q).to_numpy()

    load(active, groups[active])
    chosen, misses = [], []
    for t, day in enumerate(days):
        if shadow and t == compared + settings.shadow_days:
            if policy.wins_shadow(loss[shadow, groups[shadow]][compared:t].mean(), loss[active, groups[active]][compared:t].mean(), settings.margin_percent):
                active = shadow
            shadow = None
        if (t >= settings.monitor_days and sum(misses[-settings.monitor_days:]) >= settings.alert_level and not shadow
                and (compared is None or t - compared >= settings.recheck_days)):
            compared = t
            groups = {**choose(day), active: groups[active]}
            history.append(groups)
            for m, g in groups.items():
                load(m, g)
            scores = {m: loss[m, g][t - settings.compare_days:t].mean() for m, g in groups.items()}
            candidate = policy.lowest({m: score for m, score in scores.items() if m != active})[0]
            if policy.passes_gate(scores[candidate], scores[active], settings.gate):
                shadow = candidate
        row = served[active, groups[active]].iloc[t]
        chosen.append(row)
        misses.append(row["y_true"] > row[q[-1]])
    return pd.DataFrame(chosen, index=days), history


def operational(home, runs, forecasts, losses, initial, rules, options):
    rows, results = [], []
    for run in runs:
        s, history, pools = run.s, [initial], {}
        q = s["quantiles"]
        memo = {}

        def choose(day, memo=memo):
            if day not in memo:
                memo[day] = {m: reselect(losses[m], day, rules, options["selection_window"]) for m in initial}
            return memo[day]

        pools["C"] = {m: forecasts[m][g].loc[nightly.warm_up_start(s):s["end"]] for m, g in initial.items()}
        pools["scheduled"] = {m: f.copy() for m, f in pools["C"].items()}
        for day in pd.date_range(s["start"], s["end"], freq=s["cadence_days"] * DAY)[1:]:
            selection = choose(day)
            history.append(selection)
            for m, g in selection.items():
                pools["scheduled"][m].loc[day:] = forecasts[m][g].loc[day:s["end"]]
        daily_loss = {}
        for model in initial:
            dynamic, alerts = alert_selection(run, model, initial, choose, forecasts)
            for label, selections in (("C", [initial]), ("scheduled", history), ("alert", alerts)):
                if label == "alert":
                    f = dynamic
                else:
                    table, _ = run.replay(pools[label], model, nightly.settings(s, "pool"))
                    f = nightly.views(table, q)["served"]
                changed, returned = changes(selections)
                rows.append(dict(year=s["year"], model=model, policy=label, **metrics(f, q), selection_rounds=len(selections) - 1,
                                 changed=changed, returned=returned, additional_fits_from_cache=0))
                daily_loss[label, model] = study.daily_loss(f, q)
        for label in ("scheduled", "alert"):
            gain = pd.DataFrame({m: daily_loss["C", m] - daily_loss[label, m] for m in initial}).mean(axis=1)
            results.append(dict(year=s["year"], policy=label, **compare(gain, s["bootstrap"])))
    table = pd.DataFrame(rows)
    save(home, "operational", pd.concat([table, average(table, ["year", "policy"])]))
    save(home, "operational_gains", pd.DataFrame(results))
    alert = pd.DataFrame(results).query("policy == 'alert'").gain
    return bool((alert >= 0).all() and (alert > 0).any())


def t12(home, runs, cfg, options, workers):
    rules, q, boot = cfg["predictors"], cfg["quantiles"], cfg["bootstrap"]
    groups = list(rules["candidates"])
    subsets = [g for n in range(len(groups) + 1) for g in combinations(groups, n)]
    periods = [rules, *(run.s for run in runs)]
    models = list(cfg["models"])
    forecasts = {m: {} for m in models}
    for period in periods:
        jobs = [(runs[-1], cfg, m, g, period["start"], period["end"]) for g, m in product(subsets, models)]
        for m, subset, f in workers.map(predictor_job, jobs):
            forecasts[m].setdefault(subset, []).append(f)
    years = [pd.Timestamp(p["start"]).year for p in periods]
    fits = [len(pd.date_range(p["start"], p["end"], freq=cfg["development_refit_days"] * DAY)) for p in periods]
    save(home, "fits", pd.DataFrame([{"year": y, "bank": n * len(models) * len(subsets), "extra_over_C": n * len(models) * (len(subsets) - 1)}
                                     for y, n in zip(years, fits)]))
    saved = read(study.OUT / "1_selected_predictors.yaml")["models"]
    initial = {m: frozenset(saved[m]["added"]) for m in models}
    stability, rows, choices, losses, starred = [], [], [], {}, {}
    draws = review.contiguous_block_indices(pd.date_range(rules["start"], rules["end"]), boot["block_days"],
                                            options["selection_draws"], np.random.default_rng(boot["seed"]))
    for m in models:
        pool = {k: pd.concat(v) for k, v in forecasts[m].items()}
        forecasts[m] = pool
        loss = pd.DataFrame({g: study.daily_loss(f.drop(index=runs[-1].gaps), q) for g, f in pool.items()})
        losses[m] = loss
        by_year = {y: loss[loss.index.year == y] for y in years}
        selected = {y: select(t.mean().to_dict(), rules) for y, t in by_year.items()}
        scores = {g: v.to_numpy()[draws].mean(axis=1) for g, v in by_year[years[0]].items()}
        samples = [select(dict(zip(scores, row)), rules) for row in zip(*scores.values())]
        stability.append(dict(model=m, **{g: np.mean([g in pick for pick in samples]) for g in groups},
                              same_as_current=np.mean([pick == initial[m] for pick in samples])))
        for year, subset in selected.items():
            choices.append({"year": year, "model": m, "groups": group_name(subset), "same_as_current": subset == initial[m]})
        options_by_year = {f"selected_{year}": g for year, g in selected.items()}
        options_by_year.update(initial=frozenset(), all=frozenset(groups), current=initial[m],
                               hindsight=by_year[years[-1]].mean().idxmin())
        for label, g in options_by_year.items():
            for year, t in by_year.items():
                if label == "hindsight" and year != years[-1]:
                    continue
                rows.append(dict(model=m, year=year, policy=label, groups=group_name(g), **metrics(pool[g].loc[t.index], q)))
            starred[f"{label}__{m}"] = by_year[years[-1]][g]
    table = pd.DataFrame(rows)
    save(home, "transfer", pd.concat([table, average(table, ["year", "policy"])]))
    save(home, "selection", pd.DataFrame(choices))
    save(home, "stability", pd.DataFrame(stability))
    daily(home, starred)
    comparisons = []
    for a, b in (("hindsight", "current"), (f"selected_{years[1]}", f"selected_{years[0]}"), (f"selected_{years[0]}", "initial")):
        delta = pd.DataFrame({m: starred[f"{b}__{m}"] - starred[f"{a}__{m}"] for m in models})
        for model, gain in delta.assign(mean=delta.mean(axis=1)).items():
            comparisons.append(dict(comparison=f"{a}-{b}", model=model, **compare(gain, boot)))
    save(home, "comparisons", pd.DataFrame(comparisons))
    return {"combinations": len(subsets), "alert_eligible": operational(home, runs, forecasts, losses, initial, rules, options),
                "note": "The hindsight minimum uses future data. The operational replays reuse the same 30-day forecast bank."}


def star_gains(home, years, first_year):
    def data(check):
        f = pd.read_csv(home / check / "daily_losses.csv", index_col="date", parse_dates=["date"])
        if not f.index.is_unique or not f.index.is_monotonic_increasing or not np.isfinite(f.to_numpy()).all():
            raise ValueError(f"{check}: invalid daily losses")
        return f

    def mean(table, name):
        return table.filter(like=name + "__").mean(axis=1)

    t1, t3, t4, t5, t12 = map(data, ["T1", "T3", "T4", "T5", "T12"])
    t3 = t3.drop(columns=[f"{k}__{QR}" for k in ("B", "C")])
    t3 = t3.loc[t3.index.year == years[-1]]
    t4 = t4.loc[t4.index.year.isin(years)]
    gain = (mean(t5, "direct_fixed") - mean(t5, "direct_refit")) - (mean(t5, "level_fixed") - mean(t5, "level_refit"))
    return {"T1": mean(t1, "current") - mean(t1, "best"),
            "T3": mean(t3, "B") - mean(t3, "C"),
            "T4-B": mean(t4, "S2") - mean(t4, "B"),
            "T4-C": mean(t4, "S2") - mean(t4, "C"),
            "T5": review.pooled({y: gain[gain.index.year == y] for y in years}),
            "T12": mean(t12, "initial") - mean(t12, f"selected_{first_year}")}


def stars(home, runs, cfg, options):
    gains = star_gains(home.parent, [run.s["year"] for run in runs], pd.Timestamp(cfg["predictors"]["start"]).year)
    table = pd.DataFrame([dict(check=k, days=len(g), **compare(g, cfg["bootstrap"], starred=True)) for k, g in gains.items()])
    table["p_holm"] = statistics.adjust(table.p)[0]
    table["reject"] = table.p_holm <= options["holm_alpha"]
    table["adjusted_conclusion"] = table.conclusion.where(table.reject | (table.conclusion == review.NO_DIFFERENCE), review.NOT_ENOUGH)
    save(home, "comparisons", table)
    return {"alpha": options["holm_alpha"], "comparisons": len(gains), "rejected": table.loc[table.reject, "check"].tolist()}


def prepare(protocol):
    cfg, plan, rules, options = map(read, (study.CONFIG, nightly.CONFIG, nightly.THRESHOLDS, CONFIG))
    identity = dict(commit=study.git("rev-parse", "HEAD"), protocol_commit=protocol, **study.data_version())
    settings = [nightly.resolve(y, plan, cfg, rules, identity) for y in plan["years"]]
    for s in settings:
        nightly.check_source(s)
    files = [study.HOLIDAYS, study.ROOT / "requirements.lock.txt", Path(__file__), Path(nightly.__file__)]
    inputs = [study.code_version(), identity["data_sha256"], cfg, settings, options, nightly.packages(), *map(study.file_hash, files)]
    key = hashlib.sha256(nightly.in_order(inputs).encode()).hexdigest()
    cache = study.ROOT / "data/robustness" / key
    frame, gaps = nightly.make_frame(settings[-1])
    runs = [Run(s, frame.loc[:s["end"]], gaps[gaps <= pd.Timestamp(s["end"])], cache) for s in settings]
    continuous = Run({**settings[-1], "start": options["continuous_start"]}, frame, gaps, cache)
    return cfg, rules, options, runs, continuous, {**identity, "cache": key, "command": shlex.join([sys.executable, *sys.argv])}


def main():
    stages = ("verify", "forecast", "T1", "T2", "T3", "T4", "T5", "T11", "T12", "stars")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["all", *stages], default="all")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--references", type=Path, default=Path.home() / "thesis-runs")
    args = parser.parse_args()
    cfg, rules, options, runs, continuous, identity = prepare(statistics.locked_commit())
    refs = [args.references / d / "daily_scores.csv" for d in ("R2018_paid", "R2019/P")]

    def finish(stage, result):
        doc = {**identity, "stage": stage, "inference": "Holm" if stage == "stars" else "descriptive, unadjusted", **result}
        write(OUT / stage / "result.yaml", yaml.safe_dump(review.plain(doc), allow_unicode=True, sort_keys=False))
        print(f"Finished {stage}", flush=True)

    with ProcessPoolExecutor(args.workers) as workers:
        verify = [(r, m, n, "level") for r in runs for n in (0, r.s["cadence_days"])
                  for m in (r.s["specs"] if n else [r.s["starting_model"]])]
        list(workers.map(generate, verify))
        checked = [row for run, path in zip(runs, refs, strict=True) for row in agreement(run, path)]
        save(OUT / "verify", "agreement", pd.DataFrame(checked))
        finish("verify", {"max_abs_error": max(r["max_abs_error"] for r in checked), "references": list(map(str, refs))})
        for stage in stages[1:]:
            if args.stage not in ("all", stage):
                continue
            home = OUT / stage
            print(f"Starting {stage}", flush=True)
            if stage == "forecast":
                made = list(workers.map(generate, jobs(runs, continuous, cfg, options)))
                result = {"series": len(made)}
            elif stage == "T1":
                result = t1(home, runs, cfg, rules, workers)
            elif stage == "T2":
                result = t2(home, runs)
            elif stage == "T3":
                result = t3(home, runs, options)
            elif stage == "T4":
                result = t4(home, continuous)
            elif stage == "T5":
                result = t5(home, runs, options)
            elif stage == "T11":
                result = t11(home, runs, options)
            elif stage == "T12":
                result = t12(home, runs, cfg, options, workers)
            else:
                for check in ("T1", "T3", "T4", "T5", "T12"):
                    previous = read(OUT / check / "result.yaml")
                    if previous["cache"] != identity["cache"] or previous["protocol_commit"] != identity["protocol_commit"]:
                        raise SystemExit(f"Recompute {check} with the same protocol and inputs first")
                result = stars(home, runs, cfg, options)
            finish(stage, result)


if __name__ == "__main__":
    main()
