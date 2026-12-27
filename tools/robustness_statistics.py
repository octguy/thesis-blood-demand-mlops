"""T6, T7 and T9 of docs/giao-thuc-kiem-tra-do-ben.md, using stored public forecasts only."""

import argparse
import hashlib
import re
import shlex
import sys
from pathlib import Path

import engineer_table as engineer  # sets thread limits before importing NumPy
import numpy as np
import pandas as pd
import run_method_review as review
import yaml
from scipy.stats import norm
from statsmodels.stats.multitest import multipletests

study, basis, policy = review.study, review.basis, review.policy
REPORT = study.OUT
OUT = REPORT / "robustness"
RUNS = Path.home() / "thesis-runs"
ARTIFACTS = Path.home() / ".local/share/ux-trial/round3/mlflow-dev/artifacts"
TAG = "robustness-protocol-locked"
Q = [0.1, 0.5, 0.9]
BLOCKS = (14, 7, 28)
DRAWS, SEED = 10000, 42


def locked_commit():
    if not study.git("tag", "-l", TAG):
        raise SystemExit(f"Missing {TAG}, no study data read")
    return study.git("rev-parse", f"refs/tags/{TAG}^{{commit}}")


def draws(s, block):
    return study.resampled_means(s, block, DRAWS, SEED)


def two_sided(sample):
    tail = min(np.sum(sample <= 0), np.sum(sample >= 0))
    return min(1., 2 * tail / len(sample))


def adjust(p):
    """Holm step-down and Benjamini–Hochberg step-up, returned in input order."""
    p = np.asarray(p, dtype=float)
    if not np.all((p >= 0) & (p <= 1)):
        raise ValueError("Invalid p-value")
    return np.array([multipletests(p, method=method)[1] for method in ("holm", "fdr_bh")])


def dm(gain, lag):
    """Diebold–Mariano with Bartlett HAC weights. Never pair observations across a gap."""
    x = gain - gain.mean()
    variance = x @ x
    for k in range(1, lag + 1):
        valid = gain.index[k:] - gain.index[:-k] == pd.Timedelta(days=k)
        variance += 2 * (1 - k / (lag + 1)) * (x.values[k:][valid] @ x.values[:-k][valid])
    if variance <= 0:
        return np.nan, np.nan
    z = gain.sum() / np.sqrt(variance)
    return z, 2 * norm.sf(abs(z))


def pairs(f, shown):
    losses = {name: study.daily_loss(t, Q) for name, t in shown.items()}
    base = losses["A"].mean()
    stored = f.table("comparisons").set_index(["policy", "against"])
    if not stored.index.is_unique or set(stored.index) != set(map(tuple, f.s["comparisons"])) or len(stored) != 6:
        raise ValueError("Expected the six planned pairs")
    for (name, against), saved in stored.iterrows():
        gain = losses[against] - losses[name]
        same = review.same(shown[name][Q].values, shown[against][Q].values)
        for block in BLOCKS:
            sample = draws(gain, block)
            lo, hi = np.quantile(sample, [.025, .975])
            suffix = "" if block == 14 else f"_block{block}"
            if not np.allclose([gain.mean(), lo, hi], [saved.gain, saved["gain_low" + suffix],
                               saved["gain_high" + suffix]], atol=1e-8, rtol=0):
                raise ValueError(f"Stored comparison disagrees for {name} vs {against}")
            sd = sample.std(ddof=1)
            z, p = dm(gain, block - 1)
            ci = review.thresholds.settled({"gain": gain.mean(), "gain_low": lo, "gain_high": hi}, base)
            yield dict(policy=name, against=against, block=block, days=len(gain), **ci,
                       conclusion=review.conclusion(ci, same), pinball_A=base, bootstrap_sd=sd,
                       mde80=2.8 * sd, mde80_pct_A=280 * sd / base, lower_pct_A=100 * lo / base,
                       harm_not_excluded_pct_A=100 * max(0, -lo) / base, bootstrap_p=two_sided(sample),
                       dm_lag=block - 1, dm_z=z, dm_p=p)


def mcs(losses, block):
    """Hansen–Lunde–Nason range statistic and worst standardized pair elimination."""
    if losses.empty or not np.isfinite(losses.values).all() or not losses.columns.is_unique:
        raise ValueError("Incomplete model losses")
    # Pairwise differences share exactly the same resampled calendar.
    boot = np.array([draws(losses[m], block) for m in losses])
    means = losses.mean().to_numpy()
    delta = means[:, None] - means
    centered = boot[:, None, :] - boot - delta[:, :, None]
    se = centered.std(axis=2, ddof=1)
    constant = se <= policy.ROUNDING * max(1, abs(means).max())
    t = np.divide(delta, se, out=np.zeros_like(delta), where=~constant)
    t[constant & (delta > policy.ROUNDING * max(1, abs(means).max()))] = np.inf
    null = np.divide(centered, se[:, :, None], out=np.zeros_like(centered), where=~constant[:, :, None])
    active, p = list(range(len(means))), 0.
    for step in range(1, len(means) + 1):
        ix = np.ix_(active, active)
        scores = t[ix].max(axis=1)
        worst = int(np.argmax(scores))
        exceed = np.sum(null[ix].max(axis=(0, 1)) >= scores[worst])
        p = max(p, (1 + exceed) / (DRAWS + 1))
        i = active.pop(worst)
        yield {"model": losses.columns[i], "block": block, "pinball": means[i], "step": step, "mcs_p": p, "kept_90": p >= .1}


def longest(hit):
    runs = (~hit | hit.index.to_series().diff().ne(pd.Timedelta(days=1))).cumsum()
    return int(hit.groupby(runs).sum().max())


def calibration(table):
    y, median = table.y_true, table[.5]
    below, above = y < table[.1], y > table[.9]
    # Break ties in calendar order so that each third has the same size to within one day.
    groups = {"year": np.ones(len(y), dtype=int), "quarter": y.index.quarter,
              "weekday": y.index.day_of_week + 1, "tertile": pd.qcut(median.rank(method="first"), 3, labels=False) + 1}
    for split, labels in groups.items():
        for group, part in table.groupby(labels):
            yield dict(split=split, group=group, days=len(part), coverage=part.y_true.between(part[.1], part[.9]).mean(),
                       **{f"below_q{int(q * 100)}": (part.y_true < part[q]).mean() for q in Q},
                       **({"longest_above": longest(above), "longest_below": longest(below),
                               "longest_outside": longest(above | below)} if split == "year" else {}))


def break_even(a, c):
    """Solve a0 + x*a1 = c0 + x*c1 for non-negative fault rates."""
    gap, slope = a[0] - c[0], c[1] - a[1]
    if not slope:
        return ("every rate" if gap == 0 else "never"), None
    return ("equal", gap / slope) if gap / slope >= 0 else ("never", None)


def scenarios(f):
    regular = {n: engineer.work(f, n)["khi dữ liệu đúng"] for n in ("A", "S1", "B", "C")}
    for fault in review.faults.FAULTS:
        for schedule in ("weekly", "monthly", "daily"):
            rates = {}
            for name, base in regular.items():
                check = schedule if name == "A" else review.faults.SYSTEM
                r = f.one("summary", f.fault, policy=name, check=check, fault=fault)
                routine = review.faults.routine_checks(f.s, check)
                if (r.day_of_the_month != 15 or r.injected <= 0 or routine != r.routine_checks_in_the_year
                        or r.manual_actions != sum(r[a] for a in engineer.ACTIONS)):
                    raise ValueError("Inconsistent fault summary")
                if name == "A":
                    base += routine - review.faults.routine_checks(f.s, "weekly")
                rates[name] = (base, r.manual_actions / r.injected, r.total_deviation / r.injected,
                               r.wrong_days / r.injected, r.injected)
            if len({x[-1] for x in rates.values()}) != 1 or not np.isfinite(list(rates.values())).all():
                raise ValueError("Unpaired or incomplete fault trials")
            status, equal = break_even(rates["A"], rates["C"])
            for n in (0, 1, 2, 6, 12, 24, 52, 100):
                for name, (base, cost, bags, wrong, count) in rates.items():
                    yield {"fault": fault, "A_check": schedule, "policy": name, "faults_per_year": n, "injections": count,
                               "bags_avoided": n * (rates["A"][2] - bags), "wrong_forecasts_avoided": n * (rates["A"][3] - wrong),
                               "baseline_actions": base, "actions_per_fault": cost, "actions": base + n * cost,
                               "C_equals_A": status, "faults_at_equality": equal}


def artifact(run_id, filename):
    if not isinstance(run_id, str) or not re.fullmatch("[0-9a-f]{32}", run_id):
        raise FileNotFoundError(f"Missing run ID for {filename}")
    paths = list(ARTIFACTS.glob(f"*/{run_id}/artifacts/{filename}"))
    if not paths:
        raise FileNotFoundError(f"{run_id}/{filename}")
    path, = paths
    return path


def trial(run_id, replay=False):
    if not replay:
        return study.read_forecasts(artifact(run_id, "forecasts.csv"))
    path = artifact(run_id, "daily.csv")
    t = pd.read_csv(path, parse_dates=["date"], index_col="date")
    return review.nightly.views(t, Q)["served"] if "served_lower" in t else study.read_forecasts(path)


def option_scores(rows, name):
    rows = rows[rows.role != "decision"]
    if name == "missing_day_fill":
        run_id, = rows.run_id.unique()
        t = pd.read_csv(artifact(run_id, "after_each_missing_day.csv"), parse_dates=["missing_day"], index_col="missing_day")
        return t[list(rows.model)].mean(axis=1, skipna=False)
    scores = []
    for run_id in rows.run_id:
        t = trial(run_id, name in ("calibration_days", "calibration_gamma") or "start" in rows)
        if name in ("interval_percent", "calibration_days", "calibration_gamma"):
            lo, _, hi = [q for q in t if q != "y_true"]
            scores.append(basis.held(t, lo, hi))
        else:
            scores.append(study.daily_loss(t, Q))
    if not scores:
        raise FileNotFoundError(f"No daily records for {name}")
    return pd.concat(scores, axis=1).mean(axis=1, skipna=False)


def comparison(name, candidate, reference, scores, expected=None):
    row = {"study": name, "candidate": candidate, "reference": reference, "status": "cannot be recomputed"}
    for key in (candidate, reference):
        if isinstance(scores[key], str):
            return row | {"reason": scores[key]}
    a, b = scores[reference], scores[candidate]
    if not a.index.equals(b.index) or not a.index.is_unique or not np.isfinite([a, b]).all():
        raise ValueError(f"{name} has incomplete or unpaired scores")
    if name in ("interval_percent", "calibration_days", "calibration_gamma"):
        # As in basis.nearer, retain every plausible sign for the deviation from target.
        sides, offsets = [], []
        for s, option in ((a, reference), (b, candidate)):
            target = float(option) / 100 if name == "interval_percent" else .8
            off = draws(s, 14) - target
            offsets.append(s.mean() - target)
            lo, hi = np.quantile(off, [.025, .975])
            sides.append([off, -off] if lo <= 0 <= hi else [off * np.sign(offsets[-1])])
        gain = abs(offsets[0]) - abs(offsets[1])
        p = max(two_sided(x - y) for x in sides[0] for y in sides[1])
    else:
        gain = (a - b).mean()
        p = two_sided(draws(a - b, 14))
    if expected is not None and not np.isclose(gain, expected, rtol=0, atol=1e-8):
        raise ValueError(f"Wrong daily records for {name}, {candidate} vs {reference}")
    return row | {"status": "recomputed", "gain": gain, "p": p}


def scores_by_option(name, rows):
    scores = {}
    for option, group in rows.groupby("option"):
        try:
            scores[option] = option_scores(group, name)
        except FileNotFoundError as e:
            scores[option] = str(e)
    return scores


def extra_alerts(entries):
    # These runs have no IDs in extra_alerts.csv. Each stored file is one model-year.
    import run_extra_basis_study as extra

    files = []
    for path in sorted(ARTIFACTS.glob("*/*/artifacts/origins.csv")):
        daily = path.with_name("daily.csv")
        if daily.is_file() and "pinball_after" in pd.read_csv(daily, nrows=0):
            files.append(pd.read_csv(daily, index_col="date", parse_dates=["date"]))
    for name, entry in entries.items():
        if "alerts" not in entry["contrasts"]:
            continue
        row = {"study": name, "candidate": "opening", "reference": "no alert", "status": "cannot be recomputed"}
        if len(files) != 14:
            yield row | {"reason": "Missing model-year daily records"}
            continue
        t = pd.concat([extra.tidy(f, f.pinball_after, name.removeprefix("alert_"), year=f.index[0].year, model=i)
                       for i, f in enumerate(files)], ignore_index=True)
        cells = extra.per_cell(t, "began")
        gain = extra.observed(cells)
        sample = extra.resampled_effect(cells, 14, {"draws": DRAWS, "seed": SEED})
        if np.isnan(sample).mean() > .025 or not np.isfinite(gain):
            yield row | {"reason": "Too few comparable openings"}
            continue
        expected = entry["intervals"]["after an opening, against days without an alert"]["gain"]
        if not np.isclose(gain, expected, atol=1e-8, rtol=0):
            raise ValueError(f"Wrong opening records for {name}")
        yield row | {"status": "recomputed", "gain": gain, "p": two_sided(sample[np.isfinite(sample)])}


def previous():
    home = REPORT / "basis"
    verdicts = review.read(home / "verdicts.yaml")["values"]
    extra = review.read(home / "extra_verdicts.yaml")["values"]
    # all_decisions recorded each named contrast in automatic_lengths, including shadow controls.
    decisions = pd.read_csv(home / "block_days.csv", dtype=str).drop_duplicates("decision")
    for r in decisions.itertuples():
        name = r.decision
        if name in verdicts:
            v = verdicts[name]
            scores = scores_by_option(name, pd.read_csv(home / f"{name}.csv", dtype=str))
            for option, interval in v["intervals"].items():
                yield comparison(name, str(option), basis.show(v["current"]), scores, interval["gain"])
            continue
        labels = re.sub(r": [0-9.]+", "", r.automatic_lengths).split(", ")
        if name.startswith("shadow_days"):
            for label in labels:
                a, b = label.split(" against ")
                yield {"study": name, "candidate": a, "reference": b, "status": "cannot be recomputed",
                           "reason": "Weekly origin decisions, no daily losses"}
        elif name == "cadence_days":
            table = pd.read_csv(REPORT / "3_cadence_trials.csv", dtype=str)
            data = table[(table.role == "starting_model") & (table.window != "0")].rename(columns={"window": "option"})
            scores = scores_by_option(name, data)
            best, = scores.keys() - set(labels)
            for option in labels:
                yield comparison(name, best, option, scores)
        else:
            file = {"minimum_margin_percent": "4_margin", "alert_level": "4_alert",
                    "alert_level_rechecked_every_14_days": "4_recheck"}[name]
            data = pd.read_csv(REPORT / f"{file}.csv", dtype=str)
            if file == "4_recheck":
                data = data[data.recheck_days == "14"]
            scores = scores_by_option(name, data)
            for label in labels:
                if " against " in label:
                    left, right = label.split(" against ")
                    a, b = (left, right) if right == "none" else (right, left)
                else:
                    a, b = label, "0"
                yield comparison(name, a, b, scores)
    for stage in ("trees", "lag_1", "missing_day"):
        table = pd.read_csv(home / f"extra_{stage}.csv", dtype=str)
        for name, v in extra.items():
            if stage.replace("_", " ") not in v["contrasts"]:
                continue
            scores = scores_by_option(name, table[table.value == name])
            for option, interval in v["intervals"].items():
                yield comparison(name, str(option), basis.show(v["current"]), scores, interval["gain"])
    yield from extra_alerts(extra)

    # Review tables store aggregates only, with no trial IDs. Never infer p from an interval.
    home = REPORT / "method_review"
    for name in ("1_starting_model", "2_cadence", "3_alert_level"):
        table = pd.read_csv(home / "I" / f"{name}.csv", dtype=str)
        current, = table.loc[table.current == "True", "option"]
        for option in table.loc[table["2017_gain"].notna(), "option"]:
            for part in ("2017", "pooled"):
                yield {"study": f"I/{name}/{part}", "candidate": option, "reference": current,
                           "status": "cannot be recomputed", "reason": "No daily review losses in study artifacts"}
    for r in pd.read_csv(home / "II/gate_evidence.csv").itertuples():
        if r.group != review.LIVE and r.what != "long pinball":
            yield {"study": f"II/{r.group}/{r.what}", "candidate": r.gate, "reference": "G0" if r.what == "pinball" else "ordinary refits or accepted share",
                       "status": "cannot be recomputed", "reason": "Gate trials by origin, no daily losses"}
    for what in (*review.faults.FAULTS, "coverage S2", "pinball S2", "pinball S3"):
        rung = what.split()[-1] if what not in review.faults.FAULTS else "S1"
        yield {"study": f"IV/{what}", "candidate": rung, "reference": f"S{int(rung[1]) - 1}",
                   "status": "cannot be recomputed", "reason": "No daily review losses in study artifacts"}


def event_gains(baselines, switched):
    """Attribute each changed forecast to the switch in force, until the next switch."""
    rows = []
    for model, baseline in baselines.items():
        table = switched[model]
        gain = study.daily_loss(baseline, Q) - study.daily_loss(review.nightly.views(table, Q)["served"], Q)
        if not gain.index.equals(baseline.index) or gain.isna().any():
            raise ValueError("Unpaired alert replays")
        changed = table.model.ne(table.model.shift(fill_value=model))
        for _, part in table.groupby(changed.cumsum()):
            if changed.loc[part.index[0]]:
                rows.append({"date": part.index[0], "start": model, "new_model": part.model.iloc[0], "days": len(part),
                                 "gain": gain.loc[part.index].sum() / (len(gain) * len(baselines))})
            elif gain.loc[part.index].abs().max() > 1e-8:
                raise ValueError("Gain before first switch")
    if not rows:
        return pd.DataFrame(columns=["date", "start", "new_model", "days", "gain", "event_id"])
    from run_robustness_study import cluster_switches

    return cluster_switches(pd.DataFrame(rows).sort_values("date"), 14)


def event_summary(events):
    for drop in (False, True):
        selected = events
        if len(events) and drop:
            selected = events[~events.event_id.isin(events.loc[events.date.dt.month == 4, "event_id"])]
        gains = selected.groupby("event_id").gain.sum().values if len(selected) else []
        ci = {"gain": sum(gains), "gain_low": None, "gain_high": None}
        if len(gains) >= 2:
            sample = np.random.default_rng(SEED).choice(gains, (DRAWS, len(gains))).sum(axis=1)
            ci["gain_low"], ci["gain_high"] = np.quantile(sample, [.025, .975])
        yield dict(exclude_April=drop, switches=len(selected), events=len(gains), **ci,
                   conclusion=review.conclusion(ci if len(gains) >= 2 else None))


def stored(year):
    p, fault = ("R2018_paid", "R2018_paid_F15") if year == 2018 else ("R2019/P", "R2019/F15")
    source = review.read(RUNS / p / "study.yaml")
    f = engineer.Studies(RUNS / p, RUNS / fault, source["values"], source["commit"])
    if f.s["year"] != year or f.s["cadence_days"] != 90 or f.s["quantiles"] != Q:
        raise ValueError("Wrong study")
    return f


def model_set(views, f):
    if set(views) != set(f.s["specs"]) or len(views) != 7:
        raise ValueError("Expected all seven models")
    reference = f.served("B")
    for m, t in views.items():
        if (not t.index.equals(reference.index) or not np.array_equal(t.y_true, reference.y_true)
                or (m == f.s["starting_model"] and not np.allclose(t[Q], reference[Q], atol=1e-8, rtol=0))):
            raise ValueError(f"Incorrect dates, targets or replay for {m}")
    losses = pd.DataFrame({m: study.daily_loss(t, Q) for m, t in views.items()})
    scores = {m: study.score(t, Q) for m, t in views.items()}
    return pd.DataFrame([r | {k: scores[r["model"]][k] for k in ("mae", "coverage_80", "mean_width")}
                         for block in BLOCKS for r in mcs(losses, block)]).assign(year=f.s["year"])


def cached_models(commit):
    verified = review.read(OUT / "verify/result.yaml")
    if (verified["protocol_commit"] != commit or not verified["max_abs_error"] <= 1e-8
            or not re.fullmatch("[0-9a-f]{64}", verified["cache"])):
        raise ValueError("Missing agreement with stored forecasts under the locked protocol")
    cache = study.ROOT / "data/robustness" / verified["cache"]

    f = stored(2019)
    views = {}
    for m in f.s["specs"]:
        path = cache / "forecasts" / f"2019-01-01-2019-12-31-{m}-level-90.csv"
        if path.with_suffix(".sha256").read_text().strip() != hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError(f"Forecast digest mismatch for {m}")
        t = study.read_forecasts(path)
        gaps = pd.DatetimeIndex(f.s["calendar"]["missing_dates"])
        replay, _ = policy.replay({m: t[Q]}, t.y_true, m, review.nightly.settings(f.s, "scheduled"), f.s["start"], gaps)
        views[m] = review.nightly.views(replay, Q)["served"]
    return model_set(views, f)


def statistics():
    tables = {}
    for year in (2018, 2019):
        f = stored(year)
        shown = {name: f.served(name) for name in f.kinds}
        for name, t in shown.items():
            daily = f.table("daily_scores")
            saved = daily.loc[daily.policy == name, "pinball"].dropna()
            if not np.allclose(saved, study.daily_loss(t, Q), atol=1e-8, rtol=0):
                raise ValueError(f"Pinball mismatch for {name}")
        tables.setdefault("t6_pairs", []).extend(row | {"year": year} for row in pairs(f, shown))
        tables.setdefault("t7_scenarios", []).extend(row | {"year": year} for row in scenarios(f))
        tables.setdefault("t9_calibration", []).extend(row | {"year": year, "policy": name}
                                                      for name in ("A", "S2", "B", "C") for row in calibration(shown[name]))
    tables = {k: pd.DataFrame(v) for k, v in tables.items()}
    old = pd.DataFrame(previous())
    planned = tables["t6_pairs"].query("block == 14")
    policy_decisions = planned[["year", "policy", "against", "gain", "bootstrap_p"]].rename(
        columns={"policy": "candidate", "against": "reference", "bootstrap_p": "p"})
    old = pd.concat([old, policy_decisions.assign(study="policies", status="recomputed")], ignore_index=True)
    available = old.status == "recomputed"
    old.loc[available, ["holm_p", "bh_p"]] = adjust(old.loc[available, "p"]).T
    tables["t6_previous"] = old

    data = pd.read_csv(REPORT / "4_alert.csv", dtype=str)

    def runs(option):
        return data[(data.option == option) & data.run_id.notna()].set_index("start").run_id.to_dict()

    views = {m: trial(run_id, True) for m, run_id in runs("none").items()}
    tables["t6_mcs_2018"] = model_set(views, stored(2018))
    switched = {m: pd.read_csv(artifact(run_id, "daily.csv"), index_col="date", parse_dates=["date"])
                for m, run_id in runs("7").items()}
    tables["t6_switches"] = event_gains(views, switched)
    tables["t6_events"] = pd.DataFrame(event_summary(tables["t6_switches"]))
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("statistics", "mcs2019"), default="statistics")
    args = parser.parse_args()
    commit = locked_commit()
    cmd = [sys.executable, "tools/robustness_statistics.py", "--stage", args.stage]
    if args.stage == "mcs2019":
        tables = {"t6_mcs_2019": cached_models(commit)}
    else:
        tables = statistics()
    path = OUT / "result_statistics.yaml"
    summary = review.read(path) if path.exists() else {"protocol_commit": commit, "tables": {}}
    if summary["protocol_commit"] != commit:
        raise ValueError("Existing results refer to another protocol")
    summary.update(inference="Descriptive only. Only T6.4 adjusts the historical comparison family.",
                   bootstrap={"draws": DRAWS, "seed": SEED, "blocks": list(BLOCKS)},
                   T6="MDE = 2.8 bootstrap SD. Bartlett DM lag = block minus one. Range MCS at 90%.",
                   events="Original alert selection, 14-day shadow. Each switch contributes until the next. "
                          "Cluster by destination over 14 days. Omit any cluster touching April. No CI below two events.",
                   T7="Additive impacts against A. Clean confirmations held fixed across A schedules. "
                      "The thesis author reported rare faults on 2026-12-27. No measured frequency is available.",
                   T9="Strictly below each quantile. Inclusive coverage. Monday = 1. Median ties ordered by date.")
    if "t6_previous" in tables:
        old = tables["t6_previous"]
        summary["historical"] = {"recomputed": int(old.p.count()), "unavailable": int(old.p.isna().sum()),
                                 "holm_005": int((old.holm_p <= .05).sum()), "bh_005": int((old.bh_p <= .05).sum())}
    for name, table in tables.items():
        if name.startswith("t6_mcs"):
            summary[name] = table.loc[(table.block == 14) & table.kept_90, "model"].tolist()
        command = shlex.join(cmd)
        review.write(OUT / f"{name}.csv", table.assign(protocol_commit=commit, command=command).to_csv(index=False))
        summary["tables"][f"{name}.csv"] = command
    review.write(path, yaml.safe_dump(summary, sort_keys=False))


if __name__ == "__main__":
    main()
