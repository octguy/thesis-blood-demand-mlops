"""The secondary tables of docs/giao-thuc-2019-v2.md, changes 49 to 51: for the hospital user, for the engineer, against the
two reference methods, and the old against the new version after each scheduled refit.

Pure functions on daily forecasts that exist already; tools/run_policy_study.py calls them after the scores and writes the
tables. None of them enters `comparisons`, the recommendation or the fault study, and nothing here reaches the nightly loop.
Losses and distances are in "túi", as the group reads the word "unit" of the source (change 53); nothing is converted.
"""

from __future__ import annotations

import run_thesis_study as study  # first: it sets the thread limits and the path to src

import numpy as np
import pandas as pd

from bloodcast.backtest import rolling_origin
from bloodcast.models import make_model
from bloodcast.policy import beyond_rounding

UNIT = "túi"
# Two averages of 7 days. The first is the reference of section 1: every quantile adds past errors, the middle one too.
AVERAGE = "average of 7 days plus past errors"
PLAIN = "plain average of 7 days"
ARIMA = "ARIMA"
RANGES = {"served": "after adjustment", "raw": "before adjustment"}
NOT_ADJUSTED = "the median, not adjusted"

BETTER, WORSE, NOT_TOLD_APART = "clearly better", "clearly worse", "not told apart"  # protocol, section 3: by the whole interval
NO_DIFFERENCE = "không có khác biệt nào xảy ra"  # change 54: the same forecast on every day, so there was nothing to compare
VERDICTS = (BETTER, WORSE, NOT_TOLD_APART, NO_DIFFERENCE)
ADVICE = {BETTER: "có thể tham khảo", WORSE: "kém hơn trung bình 7 ngày"}  # change 49, by the daily error alone
NO_ADVICE = "chưa đủ bằng chứng"


def same_forecast(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    """Equal numbers on every day, each up to its own rounding. An equal loss is not enough: 5 too low and 5 too high cost the
    same. A number that is not there is no answer: a comparison with it would never find a difference."""
    if not a.index.equals(b.index) or list(a) != list(b):
        raise ValueError(f"Not the same days and quantiles: {a.shape} {list(a)} and {b.shape} {list(b)}")
    a, b = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
    if not (np.isfinite(a).all() and np.isfinite(b).all()):
        raise ValueError("A forecast without a number cannot be compared")
    return not any(beyond_rounding(abs(x - y), x, y) for x, y in zip(a.flat, b.flat))


def told(reference: pd.Series, candidate: pd.Series, boot: dict, same: bool) -> dict:
    """`study.compare` of two losses with its verdict. Positive: the candidate has the lower loss. Clear is only what both the
    whole interval and the observed difference say. `same`: whether the forecasts themselves are the same (`same_forecast`,
    all three quantiles)."""
    c = study.compare(reference, candidate, boot)
    if same:
        return {**c, "verdict": NO_DIFFERENCE}
    return {**c, "verdict": BETTER if min(c["gain_low"], c["gain"]) > 0 else WORSE if max(c["gain_high"], c["gain"]) < 0 else NOT_TOLD_APART}


def named(prefix: str, values: dict) -> dict:
    return {f"{prefix}_{k}": v for k, v in values.items()}


def misses(f: pd.DataFrame, q: list) -> dict:
    """Days outside the range and by how much, over those days only. A demand equal to a bound is inside."""
    y, (low, _, high) = f["y_true"], q
    above, below = (y - f[high])[y > f[high]], (f[low] - y)[y < f[low]]
    return {"days_above": len(above), "mean_above": above.mean(), "largest_above": above.max(),
            "days_below": len(below), "mean_below": below.mean(), "largest_below": below.max(), "mean_width": float((f[high] - f[low]).mean())}


def plain_average(demand: pd.Series, days: int) -> pd.Series:
    """The mean of the `days` days before each day, and nothing else. `demand` holds the filled value of a missing day."""
    return demand.rolling(days, min_periods=days).mean().shift(1)


# --- change 49: the hospital user -----------------------------------------------------------------------------------
def hospital(shown: dict[str, pd.DataFrame], plain: pd.Series, average: pd.DataFrame, s: dict) -> pd.DataFrame:
    """Two results side by side, on the range the user sees: the usual error against the plain average, and the upper bound
    against that of the reference of section 1. The sentence follows from the first alone."""
    q, boot, rows = s["quantiles"], s["bootstrap"], []
    _, mid, high = q
    for name, f in shown.items():
        y = f["y_true"]
        error, plain_error = (f[mid] - y).abs(), (plain.reindex(y.index) - y).abs()
        if plain_error.isna().any() or not average.index.equals(f.index):
            raise ValueError(f"The references do not cover the days of {name}")
        usual = told(plain_error, error, boot, same_forecast(plain.reindex(y.index).to_frame(mid), f[[mid]]))  # the plain average is one number
        upper, reference = study.daily_loss(f, [high]), study.daily_loss(average, [high])
        rows.append({"policy": name, "days": len(f), "unit": UNIT, "conclusion": ADVICE.get(usual["verdict"], NO_ADVICE),
                     "error_against": PLAIN, "mae": error.mean(), "reference_mae": plain_error.mean(), **named("mae", usual),
                     "upper_against": AVERAGE, "upper_pinball": upper.mean(), "reference_upper_pinball": reference.mean(), **named("upper", told(reference, upper, boot, same_forecast(average[q], f[q]))),
                     **misses(f, q), **named("reference", misses(average, q))})
    return pd.DataFrame(rows)


# --- change 49: the engineer ----------------------------------------------------------------------------------------
def share(happened: pd.Series, boot: dict) -> dict:
    """A share of days, with the interval of the comparisons: the same blocks, draws and seed."""
    out = {"": float(happened.mean())}
    for block in (boot["block_days"], *boot["sensitivity_block_days"]):
        low, high = np.quantile(study.resampled_means(happened.astype(float), block, boot["draws"], boot["seed"]), study.interval_ends(boot))
        suffix = "" if block == boot["block_days"] else f"_block{block}"
        out |= {f"_low{suffix}": float(low), f"_high{suffix}": float(high)}
    return out


def likelihood_ratio(n00, n01, n10, n11):
    """Christoffersen 1998, pages 845 to 846 (section 3.2): LR of independence against a first-order Markov chain. n01: pairs of a day
    without a miss and then one with a miss. Takes arrays too."""
    n00, n01, n10, n11 = (np.asarray(n, dtype=float) for n in (n00, n01, n10, n11))

    def log_likelihood(without, with_):
        total = without + with_
        part = lambda n: n * np.log(np.where(n > 0, n, 1) / np.where(total > 0, total, 1))  # noqa: E731  0 log 0 = 0
        return part(without) + part(with_)

    return 2 * (log_likelihood(n00, n01) + log_likelihood(n10, n11) - log_likelihood(n00 + n10, n01 + n11))


def independence(missed: pd.Series, permutations: int, seed: int) -> dict:
    """Do the misses come in runs? `missed`: one value for each scored day. Only two scored days in a row are a pair. The
    p-value is that of the order: the same misses on days drawn at random, counting the real order as one of the draws."""
    hit = missed.to_numpy(dtype=bool)
    first = np.flatnonzero(np.diff(missed.index.to_numpy()) == np.timedelta64(1, "D"))

    def counts(x):
        a, b = x[..., first], x[..., first + 1]
        return tuple(np.count_nonzero(u & v, axis=-1) for u, v in ((~a, ~b), (~a, b), (a, ~b), (a, b)))

    n00, n01, n10, n11 = counts(hit)
    drawn = np.random.default_rng(seed).permuted(np.tile(hit, (permutations, 1)), axis=1)
    ratio, others = float(likelihood_ratio(n00, n01, n10, n11)), likelihood_ratio(*counts(drawn))
    as_large = int(sum(not beyond_rounding(ratio - x, ratio, 1) for x in others))  # equal counts may differ in the last digit
    return {"pairs": len(first), "after_a_miss": n11 / (n10 + n11) if n10 + n11 else None, "after_no_miss": n01 / (n00 + n01) if n00 + n01 else None,
            "lr": ratio, "p": (1 + as_large) / (1 + permutations)}


def engineer(tables: dict[str, dict[str, pd.DataFrame]], s: dict) -> pd.DataFrame:
    """The pinball of section 3 and a check of the range, before and after the adjustment. Only a diagnosis: there is no
    level to pass. The adjustment aims at the share inside, not at a share on each side."""
    q, rows = s["quantiles"], []
    low, _, high = q
    for name, views in tables.items():
        for view, label in RANGES.items():
            f = views[view]
            y, above, below = f["y_true"], f["y_true"] > f[high], f["y_true"] < f[low]
            row = {"policy": name, "range": label, "days": len(f), "unit": UNIT, "pinball": study.daily_loss(f, q).mean()}
            for what, happened in (("inside", y.between(f[low], f[high])), ("above", above), ("below", below)):
                row |= {f"share_{what}{k}": v for k, v in share(happened, s["bootstrap"]).items()}
            row |= misses(f, q)
            for what, happened in (("above", above), ("below", below)):
                row |= named(what, independence(happened, **s["independence"]))
            rows.append(row)
    return pd.DataFrame(rows)


# --- change 50: ARIMA -----------------------------------------------------------------------------------------------
def arima_quantiles(frame: pd.DataFrame, spec: dict, start: str, refit_days: int, end: str, exclude_train=()) -> pd.DataFrame:
    """One day ahead by the project's own ARIMA (bloodcast.models). The form and the coefficients are estimated every
    `refit_days` days; in between only the demand up to the day before is added. Each quantile adds that of the model's own
    one-step errors on its training days, without the first `skipped_days` and without filled days, which are in the
    history but are no observation."""
    q, added = spec["quantiles"], {}

    def errors(model, fold, origin, train, test, preds):
        error = train["y"].to_numpy() - np.asarray(model.model.predict_in_sample()["fitted"], dtype=float)
        error = error[spec["skipped_days"] :][~train.index[spec["skipped_days"] :].isin(list(exclude_train))]
        added[fold] = np.quantile(error, q)

    made = rolling_origin(frame, spec["model"], start, refit_days, end, exclude_train, capture=errors)
    out = pd.DataFrame(np.clip(made["y_pred"].to_numpy()[:, None] + np.stack(made["fold"].map(added)), 0, None), pd.DatetimeIndex(made["date"], name="date"), q)
    return out.assign(y_true=made["y_true"].to_numpy())


def arima_spec(s: dict) -> dict:
    spec = {"model": {"name": "arima", "kind": "arima", "params": {"season_length": s["arima"]["season_days"]}}, "quantiles": s["quantiles"], "skipped_days": s["arima"]["skipped_days"]}
    make_model(spec["model"])  # refuses unknown settings before anything is fitted
    return spec


def against_references(tables: dict[str, dict[str, pd.DataFrame]], references: dict[str, pd.DataFrame], s: dict) -> pd.DataFrame:
    """Each policy against ARIMA and against the average of section 1. Both are needed: a policy that beats the average and
    is not told apart from ARIMA is not better than a classical method. The median, so the MAE, has no adjustment."""
    q, rows = s["quantiles"], []
    pinball, error = lambda f: study.daily_loss(f, q), lambda f: (f[q[1]] - f["y_true"]).abs()
    for reference, r in references.items():
        for name, views in tables.items():
            for measure, view, loss in (*(("pinball", v, pinball) for v in RANGES), ("mae", "served", error)):
                mine, theirs = loss(views[view]), loss(r)
                rows.append({"policy": name, "against": reference, "measure": measure, "range": RANGES[view] if measure == "pinball" else NOT_ADJUSTED, "unit": UNIT,
                             "days": len(mine), "value": mine.mean(), "reference_value": theirs.mean(), **told(theirs, mine, s["bootstrap"], same_forecast(r[q], views[view][q]))})
    return pd.DataFrame(rows)


# --- change 51: the old and the new version after a refit --------------------------------------------------------------
def refit_spans(refits: list[tuple], end) -> list[tuple]:
    """(day, model) of the scheduled refits of one policy -> (day, last day before the next refit or of the year, model)."""
    one = pd.Timedelta(days=1)
    return [(d, following[0] - one if following else pd.Timestamp(end), m) for (d, m), following in zip(refits, [*refits[1:], None])]


def old_and_new(spans: dict[str, list[tuple]], new: dict[str, pd.DataFrame], old: dict[str, pd.DataFrame], s: dict, gaps) -> pd.DataFrame:
    """Both versions of a model on the days after a refit, by the raw quantiles. A span with too few days has no interval."""
    q, rows = s["quantiles"], []
    columns = ["policy", "refit_on", "until", "model", "days", "unit", "new_pinball", "old_pinball", "gain", "gain_pct", "gain_low", "gain_high", "verdict"]
    for policy, parts in spans.items():
        for day, until, model in parts:
            f, g = (x[model].loc[day:until] for x in (new, old))
            f, g = (x[~x.index.isin(gaps)] for x in (f, g))
            a, b = (study.daily_loss(x, q) for x in (f, g))
            c = told(b, a, s["bootstrap"], same_forecast(g[q], f[q])) if len(a) >= s["refit_comparison_days"] else {"gain": (b - a).mean(), "gain_pct": 100 * (b - a).mean() / b.mean()}
            rows.append({"policy": policy, "refit_on": day.date(), "until": until.date(), "model": model, "days": len(a), "unit": UNIT, "new_pinball": a.mean(), "old_pinball": b.mean(), **c})
    found = pd.DataFrame(rows)
    return found.reindex(columns=[*columns, *(c for c in found if c not in columns)])
