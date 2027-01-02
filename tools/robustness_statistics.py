"""T6, T7 and T9 of docs/giao-thuc-kiem-tra-do-ben.md, using stored public forecasts only."""

import argparse
import re
import shlex
import sys
from dataclasses import replace
from pathlib import Path

import engineer_table as engineer  # sets thread limits before importing NumPy
import numpy as np
import pandas as pd
import run_method_review as review
import yaml
from scipy.stats import t as student_t
from statsmodels.stats.multitest import multipletests

study, policy = review.study, review.policy
REPORT = study.OUT
OUT = REPORT / "robustness"
RUNS = Path.home() / "thesis-runs"
ARTIFACTS = Path.home() / ".local/share/ux-trial/round3/mlflow-dev/artifacts"
TAG = "robustness-protocol-locked"
Q = [0.1, 0.5, 0.9]
BLOCKS = (14, 7, 28)
DRAWS, DRAWS_P, SEED = 10000, 50000, 42
MCS_STATS = ("T_R", "T_max")
FAULT_COUNTS = (0, 1, 2, 6, 12, 24, 52, 100)


def locked_commit():
    if not study.git("tag", "-l", TAG):
        raise SystemExit(f"Missing {TAG}, no study data read")
    return study.git("rev-parse", f"refs/tags/{TAG}^{{commit}}")


def _year_means(values: pd.Series, block: int, n: int, rng: np.random.Generator) -> np.ndarray:
    arr, portion = values.to_numpy(dtype=float), 1000
    return np.concatenate([
        arr[review.contiguous_block_indices(values.index, block, min(portion, n - done), rng)].mean(axis=1)
        for done in range(0, n, portion)
    ])


def draws(s: pd.Series, block: int, n: int | None = None, seed: int = SEED) -> np.ndarray:
    """Paired block-bootstrap means. Multi-year series resample each year separately and average by scored days."""
    if n is None:
        n = DRAWS
    if s.empty or not np.isfinite(s).all():
        raise ValueError("Bootstrap requires complete, finite series")
    if not s.index.is_monotonic_increasing or not s.index.is_unique:
        raise ValueError("Bootstrap series must have unique sorted dates")
    parts = [part for _, part in s.groupby(s.index.year, sort=True)]
    rng = np.random.default_rng(seed)
    if len(parts) == 1:
        return _year_means(parts[0], block, n, rng)
    weights = np.array([len(p) for p in parts], dtype=float)
    return sum(w * _year_means(p, block, n, rng) for w, p in zip(weights, parts)) / weights.sum()


def centred_p(samples, observed):
    """Two-sided p-value from centred bootstrap means."""
    s = np.asarray(samples, dtype=float)
    if s.size == 0 or not np.isfinite(s).all() or not np.isfinite(observed):
        raise ValueError("Invalid bootstrap samples or observed value")
    if observed == 0 and np.all(s == 0):
        return 1.0
    return float((1 + np.sum(np.abs(s - s.mean()) >= abs(observed))) / (len(s) + 1))


def adjust(p):
    """Holm step-down and Benjamini–Hochberg step-up, returned in input order."""
    p = np.asarray(p, dtype=float)
    if not np.all((p >= 0) & (p <= 1)):
        raise ValueError("Invalid p-value")
    if p.size == 0:
        return np.empty((2, 0), dtype=float)
    return np.array([multipletests(p, method=method)[1] for method in ("holm", "fdr_bh")])


def dm(gain: pd.Series, lag: int):
    """Two-sided Diebold–Mariano with HLN horizon-1 correction (Student t) and Bartlett HAC weights by calendar lag."""
    if len(gain) < 2 or not np.isfinite(gain).all() or not gain.index.is_monotonic_increasing or not gain.index.is_unique:
        raise ValueError("Diebold–Mariano requires at least two finite, sorted, unique daily observations")
    if review.same(gain, np.zeros(len(gain))):
        return np.nan, np.nan
    x = gain - gain.mean()
    # Pad missing calendar days with 0 so lag-k pairs match exact calendar days and Bartlett variance stays >= 0.
    z = x.reindex(pd.date_range(x.index[0], x.index[-1], freq="D"), fill_value=0.0).to_numpy(dtype=float)
    variance = float(z @ z)
    for k in range(1, min(lag, len(z) - 1) + 1):
        variance += 2 * (1 - k / (lag + 1)) * float(z[k:] @ z[:-k])
    if variance <= 0:
        return np.nan, np.nan
    n = len(gain)
    stat = float(np.sqrt((n - 1) / n) * gain.sum() / np.sqrt(variance))
    return stat, float(2 * student_t.sf(abs(stat), df=n - 1))


def pairs(f, shown):
    losses = {name: study.daily_loss(t, Q) for name, t in shown.items()}
    stored_table = f.table("comparisons").set_index(["policy", "against"])
    if (not stored_table.index.is_unique
            or set(stored_table.index) != set(map(tuple, f.s["comparisons"]))
            or len(stored_table) != 6):
        raise ValueError("Expected the six planned pairs")
    for (name, against), saved in stored_table.iterrows():
        gain = losses[against] - losses[name]
        ref = float(losses[against].mean())
        same = review.same(shown[name][Q].values, shown[against][Q].values)
        for block in BLOCKS:
            sample = draws(gain, block)
            lo, hi = np.quantile(sample, [.025, .975])
            suffix = "" if block == 14 else f"_block{block}"
            if not np.allclose([gain.mean(), lo, hi], [saved.gain, saved["gain_low" + suffix],
                               saved["gain_high" + suffix]], atol=1e-8, rtol=0):
                raise ValueError(f"Stored comparison disagrees for {name} vs {against}")
            ci = review.thresholds.settled({"gain": float(gain.mean()), "gain_low": float(lo), "gain_high": float(hi)},
                                           ref, float(losses[name].mean()))
            if same:
                mde = dict(mde_status="no difference to estimate", bootstrap_sd=np.nan,
                           mde80_pos=np.nan, mde80_neg=np.nan, mde80_normal=np.nan,
                           mde80_pos_pct_ref=np.nan, mde80_neg_pct_ref=np.nan, mde80_normal_pct_ref=np.nan)
                t_stat, dm_p, boot_p = np.nan, np.nan, 1.0
            else:
                sd = float(sample.std(ddof=1))
                q025, q20, q80, q975 = np.quantile(sample - sample.mean(), [.025, .20, .80, .975])
                mde_pos, mde_neg, mde_normal = float(q975 - q20), float(q80 - q025), 2.8 * sd
                mde = dict(mde_status="estimated", bootstrap_sd=sd,
                           mde80_pos=mde_pos, mde80_neg=mde_neg, mde80_normal=mde_normal,
                           mde80_pos_pct_ref=100 * mde_pos / ref, mde80_neg_pct_ref=100 * mde_neg / ref,
                           mde80_normal_pct_ref=100 * mde_normal / ref)
                t_stat, dm_p = dm(gain, block - 1)
                boot_p = centred_p(sample, float(gain.mean()))
            yield dict(policy=name, against=against, block=block, days=len(gain), **ci,
                       conclusion=review.conclusion(ci, same), pinball_reference=ref, **mde,
                       lower_pct_ref=100 * float(lo) / ref, harm_not_excluded=max(0.0, -float(lo)),
                       harm_not_excluded_pct_ref=100 * max(0.0, -float(lo)) / ref,
                       bootstrap_p=boot_p, dm_lag=block - 1, dm_t=t_stat, dm_p=dm_p)


def mcs(losses: pd.DataFrame, block: int = 14, stat: str = "T_R"):
    """Hansen–Lunde–Nason (2011) Model Confidence Set with range (T_R) or max-t (T_max) statistic."""
    if stat not in MCS_STATS:
        raise ValueError(f"Unknown MCS statistic: {stat!r}")
    if losses.empty or not np.isfinite(losses.values).all() or not losses.columns.is_unique:
        raise ValueError("Incomplete model losses")
    # Every model uses the exact same resampled calendar.
    boot = np.array([draws(losses[m], block) for m in losses])
    means = losses.mean().to_numpy(dtype=float)
    tol = policy.ROUNDING * max(1.0, float(np.abs(means).max()))
    if stat == "T_R":
        delta = means[:, None] - means
        boot_diff = boot[:, None, :] - boot
        centered = boot_diff - boot_diff.mean(axis=2, keepdims=True)
        se = centered.std(axis=2, ddof=1)
        constant = se <= tol
        t = np.divide(delta, se, out=np.zeros_like(delta), where=~constant)
        t[constant & (delta > tol)] = np.inf
        t[constant & (delta < -tol)] = -np.inf
        null = np.divide(centered, se[:, :, None], out=np.zeros_like(centered), where=~constant[:, :, None])
    active, p = list(range(len(means))), 0.0
    for step in range(1, len(means) + 1):
        if len(active) == 1:
            i = active.pop(0)
            p = max(p, 1.0)
            yield {"model": losses.columns[i], "stat": stat, "block": block,
                   "pinball": float(means[i]), "step": step, "mcs_p": float(p), "kept_90": p >= .1}
            break
        if stat == "T_R":
            ix = np.ix_(active, active)
            scores = t[ix].max(axis=1)
            worst = int(np.argmax(scores))
            observed = scores[worst]
            null_dist = null[ix].max(axis=(0, 1))
        else:
            d = means[active] - means[active].mean()
            b_d = boot[active] - boot[active].mean(axis=0, keepdims=True)
            c_d = b_d - b_d.mean(axis=1, keepdims=True)
            se_d = c_d.std(axis=1, ddof=1)
            const_d = se_d <= tol
            scores = np.divide(d, se_d, out=np.zeros_like(d), where=~const_d)
            scores[const_d & (d > tol)] = np.inf
            scores[const_d & (d < -tol)] = -np.inf
            null_d = np.divide(c_d, se_d[:, None], out=np.zeros_like(c_d), where=~const_d[:, None])
            worst = int(np.argmax(scores))
            observed = scores[worst]
            null_dist = null_d.max(axis=0)
        exceed = int(np.sum(null_dist >= observed))
        p = max(p, (1 + exceed) / (len(null_dist) + 1))
        i = active.pop(worst)
        yield {"model": losses.columns[i], "stat": stat, "block": block,
               "pinball": float(means[i]), "step": step, "mcs_p": float(p), "kept_90": p >= .1}


def longest(hit: pd.Series) -> int:
    if hit.empty:
        return 0
    runs = (~hit | hit.index.to_series().diff().ne(pd.Timedelta(days=1))).cumsum()
    return int(hit.groupby(runs).sum().max())


def calibration(table: pd.DataFrame, reference_median: pd.Series | None = None):
    y = table.y_true
    median = table[.5] if reference_median is None else reference_median.reindex(table.index)
    if not median.index.equals(table.index) or median.isna().any():
        raise ValueError("Reference median must cover every scored day")
    below, above = y < table[.1], y > table[.9]
    # Break ties in calendar order so that each third has the same size to within one day.
    tertiles = pd.qcut(median.rank(method="first"), 3, labels=False) + 1
    groups = {"year": np.ones(len(y), dtype=int), "quarter": y.index.quarter,
              "weekday": y.index.day_of_week + 1, "tertile": tertiles}
    for split, labels in groups.items():
        for group, part in table.groupby(labels):
            yield dict(split=split, group=group, days=len(part),
                       coverage=float(part.y_true.between(part[.1], part[.9]).mean()),
                       **{f"le_q{int(q * 100)}": float((part.y_true <= part[q]).mean()) for q in Q},
                       **({"longest_above": longest(above), "longest_below": longest(below),
                           "longest_outside": longest(above | below)} if split == "year" else {}))


def break_even(a, c):
    """Solve a0 + k*a1 = c0 + k*c1 for non-negative fault rates k."""
    gap, slope = a[0] - c[0], c[1] - a[1]
    if not slope:
        return ("every rate" if gap == 0 else "no crossing"), None
    crossing = gap / slope
    return ("crossing", float(crossing)) if crossing >= 0 else ("no crossing", None)


def scenarios(f):
    regular = {n: engineer.work(f, n)["khi dữ liệu đúng"] for n in ("A", "S1", "B", "C")}
    cases = f.table("cases", f.fault)
    if "not_injected" in cases:
        cases = cases[cases["not_injected"].isna()]
    cases = cases.copy()
    cases["fault_day"] = pd.to_datetime(cases["fault_day"])
    if cases.empty or not (cases["fault_day"].dt.day == 15).all():
        raise ValueError("Expected day-15 injected fault cases")
    fault_types = [(fault, "data_fault") for fault in review.faults.FAULTS] + [(review.faults.OUTAGE, "outage")]
    for months_scope, part in (("all_12_months", cases), ("without_december", cases[cases["fault_day"].dt.month != 12])):
        for fault, fault_kind in fault_types:
            for schedule in ("monthly", "weekly", "daily"):
                rates = {}
                for name, base in regular.items():
                    check = schedule if name == "A" else review.faults.SYSTEM
                    c = part[(part.policy == name) & (part.check == check) & (part.fault == fault)]
                    if c.empty:
                        raise ValueError(f"Missing cases for {name}/{check}/{fault} ({months_scope})")
                    if not (c["manual_actions"] == c[list(engineer.ACTIONS)].sum(axis=1)).all():
                        raise ValueError("Inconsistent manual_actions in fault cases")
                    routine = review.faults.routine_checks(f.s, check)
                    if months_scope == "all_12_months":
                        r = f.one("summary", f.fault, policy=name, check=check, fault=fault)
                        if (r.injected != len(c) or routine != r.routine_checks_in_the_year
                                or r.manual_actions != int(c["manual_actions"].sum())
                                or not np.isclose(r.total_deviation, c["total_deviation"].sum(), atol=1e-8, rtol=0)
                                or r.wrong_days != int(c["wrong_days"].sum())
                                or r.missing_days != int(c["missing_days"].sum())):
                            raise ValueError("Fault cases disagree with summary.csv")
                    if name == "A":
                        base = base + routine - review.faults.routine_checks(f.s, "weekly")
                    count = len(c)
                    rates[name] = (float(base), float(c["manual_actions"].sum()) / count,
                                   float(c["total_deviation"].sum()) / count, float(c["wrong_days"].sum()) / count,
                                   float(c["missing_days"].sum()) / count, count)
                if len({x[-1] for x in rates.values()}) != 1 or not np.isfinite(list(rates.values())).all():
                    raise ValueError("Unpaired or incomplete fault trials")
                status, equal = break_even(rates["A"], rates["C"])
                for k in FAULT_COUNTS:
                    for name, (base, cost, bags, wrong, missing, count) in rates.items():
                        yield {"fault_kind": fault_kind, "fault": fault, "months": months_scope, "A_check": schedule,
                               "policy": name, "faults_per_year": k, "injections": count,
                               "bags_avoided": k * (rates["A"][2] - bags),
                               "wrong_forecasts_avoided": k * (rates["A"][3] - wrong),
                               "missing_forecasts_avoided": k * (rates["A"][4] - missing),
                               "baseline_actions": base, "actions_per_fault": cost, "actions": base + k * cost,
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


def _compare_family_pair(family, candidate, reference, ref_loss, cand_loss, expected=None, identical=None):
    row = {"family": family, "candidate": candidate, "reference": reference, "status": "cannot be recomputed"}
    for item in (ref_loss, cand_loss):
        if isinstance(item, str):
            return row | {"reason": item}
    if not ref_loss.index.equals(cand_loss.index) or not ref_loss.index.is_unique or not np.isfinite([ref_loss, cand_loss]).all():
        raise ValueError(f"{family} has incomplete or unpaired scores")
    diff = ref_loss - cand_loss
    gain = float(diff.mean())
    if expected is not None and not np.isclose(gain, float(expected), rtol=0, atol=2e-6):
        raise ValueError(f"Wrong daily records for {family}, {candidate} vs {reference}")
    same = review.same(ref_loss, cand_loss) if identical is None else bool(identical)
    p = 1.0 if same else centred_p(draws(diff, 14, DRAWS_P), gain)
    return row | {"status": "recomputed", "identical": same, "gain": gain, "p": p, "reason": ""}


def _alert_family(family, data):
    by_opt = {}
    for option, group in data[data.role != "decision"].groupby("option"):
        try:
            if len(group) != 7:
                raise FileNotFoundError(f"Expected 7 starting models for {family}/{option}")
            losses = [study.daily_loss(trial(rid, replay=True), Q) for rid in group.run_id]
            by_opt[option] = pd.concat(losses, axis=1).mean(axis=1, skipna=False)
        except FileNotFoundError as e:
            by_opt[option] = str(e)
    decisions = data[data.role == "decision"].set_index("option")
    for level in ("4", "5", "6", "7", "8"):
        expected = decisions.at[level, "vs_first_gain"] if level in decisions.index and "vs_first_gain" in decisions else None
        yield _compare_family_pair(family, level, "none", by_opt.get("none", "missing none"),
                                   by_opt.get(level, f"missing {level}"), expected=expected)


def previous(policy_losses):
    # 1. Predictors on 2018 (m = 7 models)
    feat_path = REPORT / "2_feature_check_2018.csv"
    if feat_path.is_file():
        for r in pd.read_csv(feat_path, dtype=str).itertuples():
            if r.initial_run_id == r.selected_run_id:
                yield {"family": "predictors_2018", "candidate": r.model, "reference": "initial",
                       "status": "recomputed", "identical": True, "gain": 0.0, "p": 1.0, "reason": ""}
                continue
            try:
                ref = study.daily_loss(trial(r.initial_run_id, replay=False), Q)
                cand = study.daily_loss(trial(r.selected_run_id, replay=False), Q)
            except FileNotFoundError as e:
                yield {"family": "predictors_2018", "candidate": r.model, "reference": "initial",
                       "status": "cannot be recomputed", "reason": str(e)}
                continue
            yield _compare_family_pair("predictors_2018", r.model, "initial", ref, cand, expected=r.gain)
    else:
        yield {"family": "predictors_2018", "candidate": "all", "reference": "initial",
               "status": "cannot be recomputed", "reason": f"Missing {feat_path.name}"}

    # 2. Refit interval on 2018, starting model (m = 5: four other intervals and "none" against the lowest-loss interval)
    cad_table = pd.read_csv(REPORT / "3_cadence_trials.csv", dtype=str)
    starting = cad_table[cad_table.role == "starting_model"].copy()
    best_mask = starting.best_gain.isna() | (starting.best_gain == "")
    if int(best_mask.sum()) != 1:
        raise ValueError("Expected one lowest-loss cadence row for the starting model")
    best_row = starting.loc[best_mask].iloc[0]
    try:
        best_loss = study.daily_loss(trial(best_row.run_id, replay=False), Q)
    except FileNotFoundError as e:
        best_loss = str(e)
    for r in starting.loc[~best_mask].itertuples():
        label = "none" if r.window == "0" else r.window
        try:
            opt_loss = study.daily_loss(trial(r.run_id, replay=False), Q)
        except FileNotFoundError as e:
            opt_loss = str(e)
        yield _compare_family_pair("cadence_2018", best_row.window, label, opt_loss, best_loss, expected=r.best_gain)

    # 3. Alert levels 4-8 against no alert, mean of 7 starting models: 14-day shadow (main, m=5) and 28-day shadow (m=5)
    yield from _alert_family("alert_level_2018_shadow14", pd.read_csv(REPORT / "4_alert.csv", dtype=str))
    recheck = pd.read_csv(REPORT / "4_recheck.csv", dtype=str)
    yield from _alert_family("alert_level_2018_shadow28", recheck[recheck.recheck_days == "28"])

    # 4 & 5. Six planned policy pairs for 2018 and six for 2019
    for year, items in policy_losses.items():
        for name, against, ref_loss, cand_loss, same in items:
            yield _compare_family_pair(f"policies_{year}", name, against, ref_loss, cand_loss, identical=same)

    # Decisions without stored daily losses: list explicitly as not computable
    for days in review.read(review.nightly.THRESHOLDS)["shadow"]["days"]:
        if days:
            yield {"family": "shadow_2018", "candidate": str(days), "reference": "0",
                   "status": "cannot be recomputed", "reason": "Weekly origin decisions, no daily losses"}
    home = REPORT / "method_review"
    for name in ("1_starting_model", "2_cadence", "3_alert_level"):
        table = pd.read_csv(home / "I" / f"{name}.csv", dtype=str)
        current, = table.loc[table.current == "True", "option"]
        for option in table.loc[table["2017_gain"].notna(), "option"]:
            for part in ("2017", "pooled"):
                yield {"family": f"method_review_I/{name}/{part}", "candidate": option, "reference": current,
                       "status": "cannot be recomputed", "reason": "No daily review losses in study artifacts"}
    for r in pd.read_csv(home / "II/gate_evidence.csv").itertuples():
        if r.group != review.LIVE and r.what != "long pinball":
            yield {"family": f"method_review_II/{r.group}/{r.what}", "candidate": r.gate,
                   "reference": "G0" if r.what == "pinball" else "ordinary refits or accepted share",
                   "status": "cannot be recomputed", "reason": "Gate trials by origin, no daily losses"}
    for what in (*review.faults.FAULTS, "coverage S2", "pinball S2", "pinball S3"):
        rung = what.split()[-1] if what not in review.faults.FAULTS else "S1"
        yield {"family": f"method_review_IV/{what}", "candidate": rung, "reference": f"S{int(rung[1]) - 1}",
               "status": "cannot be recomputed", "reason": "No daily review losses in study artifacts"}


def adjust_by_family(table: pd.DataFrame) -> pd.DataFrame:
    """Apply Holm and Benjamini–Hochberg separately within each family."""
    out = table.copy()
    out["family_m"] = pd.NA
    out["holm_p"] = np.nan
    out["bh_p"] = np.nan
    for _, part in out[out.status == "recomputed"].groupby("family", sort=False):
        holm, bh = adjust(part["p"].to_numpy(dtype=float))
        out.loc[part.index, "family_m"] = len(part)
        out.loc[part.index, "holm_p"] = holm
        out.loc[part.index, "bh_p"] = bh
    return out


def cluster_switches(switches: pd.DataFrame, days: int = 14) -> pd.DataFrame:
    """Group switches to the same destination within `days` calendar days of the first switch in the episode."""
    if switches.empty:
        return switches.assign(event_id=pd.Series(dtype=object))
    groups, ids = {}, []
    for row in switches.itertuples():
        if row.new_model not in groups or (row.date - groups[row.new_model]).days >= days:
            groups[row.new_model] = row.date
        ids.append(f"{groups[row.new_model].date()}-{row.new_model}")
    return switches.assign(event_id=ids)


def replay_from_daily(baselines: dict[str, pd.DataFrame], starting_model: str, settings,
                      suppress_alert_month: int | None = None):
    """Replay policy C from stored policy-B daily tables, optionally suppressing switches from alerts opened in a month."""
    s = settings
    ref = baselines[starting_model]
    index = ref.index
    if not index.equals(pd.date_range(index[0], index[-1])):
        raise ValueError("Daily tables must cover every calendar day")
    for m, t in baselines.items():
        if not t.index.equals(index) or not np.array_equal(t["y_true"].to_numpy(), ref["y_true"].to_numpy()):
            raise ValueError(f"Unpaired daily table for {m}")
    y = ref["y_true"].to_numpy(dtype=float)
    if not np.isfinite(y).all():
        raise ValueError("Expected complete daily targets")
    loss = {m: study.pinball_daily(y, t[policy.RAW].to_numpy(dtype=float), Q) for m, t in baselines.items()}
    raw = {m: t[policy.RAW].to_numpy(dtype=float) for m, t in baselines.items()}
    served = {m: t[policy.SERVED].to_numpy(dtype=float) for m, t in baselines.items()}
    compare_days = s.compare_days or s.monitor_days
    active, shadow, compared = starting_model, None, None
    missed = np.zeros(len(index), dtype=bool)
    prev_alert, alert_opened = False, None
    rows, events = [], []

    for t in range(len(index)):
        if shadow and t - shadow["began"] == s.shadow_days:
            window, candidate = slice(shadow["began"], t), shadow["model"]
            won = policy.wins_shadow(float(loss[candidate][window].mean()), float(loss[active][window].mean()), s.margin_percent)
            suppressed = won and suppress_alert_month is not None and shadow["alert_opened"].month == suppress_alert_month
            events.append({"date": index[t], "event": "suppressed_switch" if suppressed else ("switch" if won else "rejection"),
                           "start": starting_model, "active": active, "new_model": candidate,
                           "alert_opened": shadow["alert_opened"]})
            if won and not suppressed:
                active = candidate
            shadow = None

        misses = int(missed[t - s.monitor_days:t].sum()) if t >= s.monitor_days else None
        alert = s.alert_level is not None and misses is not None and misses >= s.alert_level
        if alert and not prev_alert:
            alert_opened = index[t]
        elif not alert:
            alert_opened = None
        prev_alert = alert

        if alert and shadow is None and t >= compare_days and (compared is None or t - compared >= s.recheck_days):
            compared = t
            scores = {m: float(values[t - compare_days:t].mean()) for m, values in loss.items()}
            candidate = next(iter(policy.lowest({m: v for m, v in scores.items() if m != active})), None)
            if candidate and policy.passes_gate(scores[candidate], scores[active], s.gate):
                if s.shadow_days:
                    shadow = {"model": candidate, "began": t, "alert_opened": alert_opened}
                else:
                    suppressed = suppress_alert_month is not None and alert_opened.month == suppress_alert_month
                    events.append({"date": index[t], "event": "suppressed_switch" if suppressed else "switch",
                                   "start": starting_model, "active": active, "new_model": candidate,
                                   "alert_opened": alert_opened})
                    if not suppressed:
                        active = candidate

        shown = served[active][t]
        rows.append([active, *raw[active][t], *shown, misses, alert, y[t]])
        missed[t] = y[t] > shown[2]

    table = pd.DataFrame(rows, columns=["model", *policy.RAW, *policy.SERVED, "misses", "alert_open", "y_true"], index=index).rename_axis("date")
    return table, events


def april_sensitivity(baselines: dict[str, pd.DataFrame], base_settings, shadows=(28, 14),
                      stored_replays: dict[int, dict[str, pd.DataFrame]] | None = None):
    """T6.5: C vs B with and without switches from alerts opened in April 2018, day-block intervals."""
    models = list(baselines)
    b_losses = {m: study.daily_loss(review.nightly.views(baselines[m], Q)["served"], Q) for m in models}
    b_mean = pd.DataFrame(b_losses).mean(axis=1)
    summary_rows, switch_rows = [], []
    for shadow_days in shadows:
        settings = replace(base_settings, shadow_days=shadow_days)
        for exclude_april in (False, True):
            replayed, c_losses, all_events = {}, {}, []
            for m in models:
                table, events = replay_from_daily(baselines, m, settings, suppress_alert_month=4 if exclude_april else None)
                if not exclude_april and stored_replays and shadow_days in stored_replays:
                    saved = stored_replays[shadow_days][m]
                    if (not table["model"].equals(saved["model"])
                            or not np.allclose(table[policy.SERVED], saved[policy.SERVED], atol=1e-8, rtol=0)):
                        raise ValueError(f"T6.5 replay disagrees with stored run for {m} (shadow {shadow_days})")
                replayed[m] = table
                c_losses[m] = study.daily_loss(review.nightly.views(table, Q)["served"], Q)
                all_events.extend(events)
            c_mean = pd.DataFrame(c_losses).mean(axis=1)
            gain = b_mean - c_mean
            same = all(review.same(replayed[m][policy.SERVED].to_numpy(), baselines[m][policy.SERVED].to_numpy()) for m in models)
            kept = [e for e in all_events if e["event"] == "switch"]
            suppressed = [e for e in all_events if e["event"] == "suppressed_switch"]
            sw_df = cluster_switches(pd.DataFrame(kept).sort_values("date")) if kept else pd.DataFrame(
                columns=["date", "start", "active", "new_model", "alert_opened", "event_id"])
            if not exclude_april and len(sw_df):
                for row in sw_df.itertuples():
                    switch_rows.append({"shadow_days": shadow_days, "date": row.date, "start": row.start,
                                        "active": row.active, "new_model": row.new_model,
                                        "alert_opened": row.alert_opened, "in_April": row.alert_opened.month == 4,
                                        "event_id": row.event_id})
            ci_all = {"gain": float(gain.mean())}
            boot_p = 1.0
            for block in BLOCKS:
                sample = draws(gain, block)
                lo, hi = np.quantile(sample, [.025, .975])
                suffix = "" if block == 14 else f"_block{block}"
                ci_all[f"gain_low{suffix}"], ci_all[f"gain_high{suffix}"] = float(lo), float(hi)
                if block == 14 and not same:
                    boot_p = centred_p(sample, float(gain.mean()))
            settled = review.thresholds.settled(ci_all, float(b_mean.mean()), float(c_mean.mean()))
            summary_rows.append({"shadow_days": shadow_days, "exclude_April": exclude_april,
                                 "switches": len(kept), "suppressed_switches": len(suppressed),
                                 "events": int(sw_df["event_id"].nunique()) if len(sw_df) else 0,
                                 "days": len(gain), **settled, "bootstrap_p": boot_p,
                                 "conclusion": review.conclusion(settled, same)})
    switch_cols = ["shadow_days", "date", "start", "active", "new_model", "alert_opened", "in_April", "event_id"]
    return pd.DataFrame(summary_rows), pd.DataFrame(switch_rows, columns=switch_cols)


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
                         for stat in MCS_STATS for r in mcs(losses, 14, stat)]).assign(year=f.s["year"])


def cached_models(commit):
    """T6.6: 90% MCS (T_R and T_max) for 2018 and 2019 from forecasts cached for T3 via Run.pool(90)."""
    import run_robustness_study as study_run

    verified = review.read(OUT / "verify/result.yaml")
    if (verified["protocol_commit"] != commit or not verified["max_abs_error"] <= 1e-8
            or not re.fullmatch("[0-9a-f]{64}", verified["cache"])):
        raise ValueError("Missing agreement with stored forecasts under the locked protocol")
    cache = study.ROOT / "data/robustness" / verified["cache"]
    cfg, plan, rules = map(review.read, (study.CONFIG, review.nightly.CONFIG, review.nightly.THRESHOLDS))
    identity = study.data_version()
    settings = [review.nightly.resolve(y, plan, cfg, rules, identity) for y in (2018, 2019)]
    frame, gaps = review.nightly.make_frame(settings[-1])
    tables = {}
    for s in settings:
        run = study_run.Run(s, frame.loc[:s["end"]], gaps[gaps <= pd.Timestamp(s["end"])], cache)
        pool = run.pool(90)
        days = review.nightly.expected_days(s)[1]
        views = {}
        for m, raw in pool.items():
            y = raw["y_true"].mask(raw.index.isin(run.gaps))
            views[m] = policy.served_quantiles(raw[Q], y, s["calibration_days"], s["calibration_gamma"]).assign(y_true=y).loc[days]
        tables[f"t6_mcs_{s['year']}"] = model_set(views, stored(s["year"]))
    return tables


def statistics():
    tables, policy_losses = {}, {}
    for year in (2018, 2019):
        f = stored(year)
        shown = {name: f.served(name) for name in f.kinds}
        for name, t in shown.items():
            daily = f.table("daily_scores")
            saved = daily.loc[daily.policy == name, "pinball"].dropna()
            if not np.allclose(saved, study.daily_loss(t, Q), atol=1e-8, rtol=0):
                raise ValueError(f"Pinball mismatch for {name}")
        losses = {name: study.daily_loss(t, Q) for name, t in shown.items()}
        policy_losses[year] = [(name, against, losses[against], losses[name],
                                review.same(shown[name][Q].values, shown[against][Q].values))
                               for name, against in f.s["comparisons"]]
        tables.setdefault("t6_pairs", []).extend(row | {"year": year} for row in pairs(f, shown))
        tables.setdefault("t7_scenarios", []).extend(row | {"year": year} for row in scenarios(f))
        ref_median = shown["A"][.5]
        tables.setdefault("t9_calibration", []).extend(
            row | {"year": year, "policy": name}
            for name in ("A", "S2", "B", "C") for row in calibration(shown[name], reference_median=ref_median)
        )
    tables = {k: pd.DataFrame(v) for k, v in tables.items()}
    tables["t6_previous"] = adjust_by_family(pd.DataFrame(previous(policy_losses)))

    alert14 = pd.read_csv(REPORT / "4_alert.csv", dtype=str)
    recheck = pd.read_csv(REPORT / "4_recheck.csv", dtype=str)
    alert28 = recheck[recheck.recheck_days == "28"]

    def load_daily(table, option):
        rows = table[(table.option == option) & table.run_id.notna()].set_index("start").run_id.to_dict()
        return {m: pd.read_csv(artifact(rid, "daily.csv"), index_col="date", parse_dates=["date"]) for m, rid in rows.items()}

    baselines = load_daily(alert28, "none")
    stored_replays = {28: load_daily(alert28, "7"), 14: load_daily(alert14, "7")}
    rules = review.read(review.nightly.THRESHOLDS)
    base_settings = policy.Settings(alert_level=7, shadow_days=28, margin_percent=0, gate="better",
                                    recheck_days=rules["recheck_days"], monitor_days=rules["monitor_days"],
                                    calibration_days=rules["calibration"]["window_days"])
    tables["t6_events"], tables["t6_switches"] = april_sensitivity(baselines, base_settings, (28, 14), stored_replays)
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("statistics", "mcs"), default="statistics")
    parser.add_argument("--runs", type=Path, default=RUNS,
                        help="folder with the policy studies R2018_paid and R2019/P and their fault studies R2018_paid_F15 and R2019/F15")
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS,
                        help="artifact folder of the MLflow store that the threshold study wrote to (mlruns)")
    args = parser.parse_args()
    globals().update(RUNS=args.runs, ARTIFACTS=args.artifacts)
    commit = locked_commit()
    cmd = [sys.executable, "tools/robustness_statistics.py", "--stage", args.stage]
    tables = cached_models(commit) if args.stage == "mcs" else statistics()
    path = OUT / "result_statistics.yaml"
    summary = review.read(path) if path.exists() else {"protocol_commit": commit, "tables": {}}
    if summary["protocol_commit"] != commit:
        raise ValueError("Existing results refer to another protocol")
    summary.update(
        inference="Descriptive only. T6.4 adjusts each prior decision family separately (Holm and BH at 5%, 50,000 draws).",
        bootstrap={"draws": DRAWS, "draws_p": DRAWS_P, "seed": SEED, "blocks": list(BLOCKS),
                   "pooling": "Resampled separately per year and averaged by scored days; blocks never cross a year or missing day."},
        T6=("Ex-post directional MDE from centred bootstrap quantiles (q0.975 - q0.20 and q0.80 - q0.025) beside 2.8 SD, "
            "in bags and % of pair reference pinball. HLN horizon-1 Student-t DM with Bartlett HAC lags 13 (main), 6, 27 by calendar day "
            "(assumes stationarity, which regime-switching pairs violate). 90% MCS (T_R main, T_max) at block 14 on 90-day adjusted models."),
        events="2018 alert level 7, C vs B, 28-day shadow (main) and 14-day shadow. No event resampling; "
               "recomputed without switches from alerts opened in April 2018, with 7-model day-block intervals.",
        T7="Additive impacts c0 + k*c1 against A (monthly, weekly, daily) with all 12 months and without December; "
           "outage kept apart from the five data faults (where S1, B and C act identically, so the benefit belongs to data checks). "
           "The thesis author reported rare faults on 2026-12-27 (verbal report, no measured count).",
        T9="y <= q at each quantile. Inclusive coverage. Monday = 1. Tertiles of A's median forecast in that year (ties by date). "
           "Longest streak above upper bound and outside range; missing days break a streak.",
    )
    if "t6_previous" in tables:
        old = tables["t6_previous"]
        by_family = {}
        for fam, part in old[old.status == "recomputed"].groupby("family", sort=False):
            by_family[fam] = {"m": int(len(part)), "holm_005": int((part.holm_p <= .05).sum()),
                              "bh_005": int((part.bh_p <= .05).sum())}
        summary["historical"] = {"recomputed": int(old.p.count()), "unavailable": int((old.status != "recomputed").sum()),
                                 "by_family": by_family}
    for name, table in tables.items():
        if name.startswith("t6_mcs"):
            summary[name] = {
                stat: table.loc[(table.stat == stat) & (table.block == 14) & table.kept_90, "model"].tolist()
                for stat in MCS_STATS
            }
        command = shlex.join(cmd)
        review.write(OUT / f"{name}.csv", table.assign(protocol_commit=commit, command=command).to_csv(index=False))
        summary["tables"][f"{name}.csv"] = command
    review.write(path, yaml.safe_dump(summary, sort_keys=False))


if __name__ == "__main__":
    main()
