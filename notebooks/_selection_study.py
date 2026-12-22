"""Reusable individual-first predictor screening, comparison, and selection engine.

Provides dataset-agnostic Stage 1 (solo screening), Stage 2 (individual-first core,
targeted combinations, holiday screening, backward verification), and Stage 3 (holiday
sensitivity, extensive conditional audit, enrichment, benchmark comparisons) routines
with optional gitignored local prediction caching under ``data/private_reports/``.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from _selection_core import (
    build_candidate_table,
    group_columns_map,
    make_forecaster,
    paired_metric_gain,
    pinball_daily,
    score_predictions,
)
from joblib import Parallel, delayed, parallel_config
from threadpoolctl import threadpool_limits

from bloodcast.artifacts import FoldArchive
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.models import LINEAR_CV_DEFAULTS, LINEAR_RESQ_KINDS

CACHE_VERSION = "v2"
REFIT_DAYS = 30
MIN_GAIN_PCT = 0.5
WEAK_MIN_PCT = 0.05
MODELS: dict[str, str] = {
    "lasso_resq": "Lasso + ResQ",
    "ridge_resq": "Ridge + ResQ",
    "elasticnet_resq": "ElasticNet + ResQ",
    "quantile_regression": "Quantile regression",
    "gbdt_reg": "GBDT reg V2",
    "lightgbm": "LightGBM",
    "xgboost": "XGBoost",
}
HOLIDAY_GAIN_PCT = 15
MAX_LOSS_PCT = 5
BLOCK_DAYS = 7
N_BOOT = 2000
SEED = 42
SHORT_LAGS = ("yesterday_Usage", "lastWeek_Usage", "lag_2", "lag_3", "lag_7")
ROLE_ORDER = ["Relevant", "Unstable", "Weak positive", "Not promising", "Harm"]


def passes(result: tuple[float, float, float], minimum: float = MIN_GAIN_PCT) -> bool:
    estimate, lower, _ = result
    return bool(estimate >= minimum and lower > 0)


def describe_gain(result: tuple[float, float, float]) -> str:
    point, low, high = result
    return f"{point:+.2f}% [{low:+.2f}, {high:+.2f}]"


def reduction(losses: pd.DataFrame) -> float:
    base = losses["Without"].mean()
    return (
        float(100 * (base - losses["With"].mean()) / base)
        if base > 0
        else float(np.nan)
    )


def holiday_passes(
    stats: dict[str, float],
    minimum: float = HOLIDAY_GAIN_PCT,
    limit: float = MAX_LOSS_PCT,
) -> bool:
    # A zero tolerance permits a tie; positive tolerances are strict.
    worst = min(stats["ordinary"], stats["overall"])
    return bool(
        np.isfinite(list(stats.values())).all()
        and stats["weekday"] > minimum
        and (worst >= 0 if limit == 0 else worst > -limit)
        and stats["leave_one_out"] > 0
    )


def classify_general(
    result: tuple[float, float, float], minimum: float = MIN_GAIN_PCT
) -> str:
    if passes(result, minimum=minimum):
        return "Pass"
    if result[0] >= minimum:
        return "Uncertain"
    return "Harm" if result[2] < 0 else "Below target"


def event_calendar(
    dates: pd.DatetimeIndex,
    holiday_spans: list[dict[str, Any]],
    flags: pd.DataFrame,
) -> pd.DataFrame:
    calendar = pd.DataFrame(
        {"Window": "Ordinary days", "Event": "", "Distance": 8}, index=dates
    )
    for span in sorted(holiday_spans, key=lambda s: s["start"]):
        start, end = pd.Timestamp(span["start"]), pd.Timestamp(span["end"])
        offset = np.where(
            dates < start, (dates - start).days, np.maximum((dates - end).days, 0)
        )
        closer = np.abs(offset) < calendar["Distance"]
        calendar.loc[closer, "Distance"] = np.abs(offset[closer])
        calendar.loc[closer, "Event"] = f"{start.date()} · {span['name']}"
        calendar.loc[closer, "Window"] = np.select(
            [offset < 0, offset > 0, dates.day_of_week < 5],
            ["Week before", "Week after", "Holiday weekday"],
            default="Holiday weekend",
        )[closer]
    ordinary = (
        flags[["holiday", "week_before_holiday", "week_after_holiday"]]
        .eq(0)
        .all(axis=1)
    )
    assert calendar["Window"].eq("Ordinary days").equals(ordinary)
    assert (
        calendar["Window"]
        .eq("Holiday weekday")
        .equals(flags["holiday_x_weekday"].eq(1))
    )
    return calendar


def event_evidence(
    target_label: str,
    losses: pd.DataFrame,
    *,
    holiday_gain_pct: float = HOLIDAY_GAIN_PCT,
    max_loss_pct: float = MAX_LOSS_PCT,
) -> tuple[str, dict[str, float], dict[str, Any]]:
    window = {
        "week_before_holiday": "Week before",
        "week_after_holiday": "Week after",
    }.get(target_label, "Holiday weekday")
    days = losses.loc[losses["Window"] == window]
    omitted = [
        reduction(days.loc[days["Event"] != event]) for event in days["Event"].unique()
    ]
    stats = {
        "weekday": reduction(days),
        "ordinary": reduction(losses.loc[losses["Window"] == "Ordinary days"]),
        "overall": reduction(losses),
        "leave_one_out": float(np.min(omitted)) if len(omitted) >= 2 else float(np.nan),
    }
    decision = "Below target"
    if holiday_passes(stats, minimum=holiday_gain_pct, limit=max_loss_pct):
        decision = "Pass"
    elif (
        holiday_passes(stats, minimum=10, limit=max_loss_pct)
        or stats["weekday"] > holiday_gain_pct
    ):
        decision = "Uncertain"
    return (
        decision,
        stats,
        {
            "Window": window,
            "Days": len(days),
            "Events": len(omitted),
            "Window %": stats["weekday"],
            "Ordinary %": stats["ordinary"],
            "Overall %": stats["overall"],
            "Worst omission %": stats["leave_one_out"],
        },
    )


def solo_role(row: pd.Series | dict[str, Any]) -> str:
    if row["Decision"] == "Pass":
        return "Relevant"
    if row["Decision"] == "Uncertain":
        return "Unstable"
    if row["Decision"] == "Harm":
        return "Harm"
    if row["Family"] == "Holidays":
        if (
            row["Window %"] >= WEAK_MIN_PCT
            and min(row["Ordinary %"], row["Overall %"]) > -MAX_LOSS_PCT
        ):
            return "Weak positive"
        return "Not promising"
    return "Weak positive" if row["Gain %"] >= WEAK_MIN_PCT else "Not promising"


def _validate_cache_dir(cache_dir: Path | None, repo: Path | None) -> Path | None:
    if cache_dir is None:
        return None
    resolved = cache_dir.resolve()
    if repo is not None:
        repo_res = repo.resolve()
        private_root = (repo_res / "data/private_reports").resolve()
        try:
            resolved.relative_to(repo_res)
        except ValueError:
            # Outside the repository (e.g., pytest tmp_path) is allowed for synthetic tests.
            return resolved
        try:
            resolved.relative_to(private_root)
        except ValueError as exc:
            raise ValueError(
                f"Refusing to write prediction cache inside repository outside data/private_reports/: {resolved}"
            ) from exc
    return resolved


def study_forecaster(kind: str):
    """Use the same settings for screening and for the frozen candidate."""
    params = dict(LINEAR_CV_DEFAULTS) if kind in LINEAR_RESQ_KINDS else {}
    if kind in ("lasso_resq", "elasticnet_resq"):
        params["max_iter"] = 100_000
    if kind == "elasticnet_resq":
        params["l1_ratio"] = 0.5
    return make_forecaster(kind, params)


def _predict_single(
    X: pd.DataFrame,
    y: pd.Series,
    cols: list[str],
    start: str,
    dates: pd.DatetimeIndex,
    kind: str,
    refit_days: int,
    archive: Path | None = None,
) -> np.ndarray:
    forecaster = study_forecaster(kind)
    X = X[cols]
    frame = forecaster.features(X).assign(y=y)
    with (
        threadpool_limits(limits=1),
        FoldArchive(archive) if archive else nullcontext() as capture,
    ):
        predictions = rolling_origin_quantiles(
            frame,
            forecaster.spec_for(X),
            start,
            refit_days,
            evaluation_dates=dates,
            capture=capture,
        )[list(forecaster.quantiles)]
    assert predictions.index.equals(dates) and np.isfinite(predictions.values).all()
    return predictions.to_numpy()


@dataclass
class StudyRunner:
    """Holds candidate tables, calendars, and an optional gitignored prediction cache."""

    sources: dict[str, tuple[pd.Series, pd.DataFrame, list[dict[str, Any]], str, str]]
    tables: dict[tuple[str, str], tuple[pd.DataFrame, pd.Series]]
    targets: dict[str, pd.Series]
    families: dict[str, dict[str, list[str]]]
    calendars: dict[str, pd.DataFrame]
    columns: dict[str, tuple[str, ...]]
    family_of: dict[tuple[str, str], str]
    coverage_df: pd.DataFrame
    features_df: pd.DataFrame
    models: dict[str, str] = field(default_factory=lambda: dict(MODELS))
    refit_days: int = REFIT_DAYS
    block_days: int = BLOCK_DAYS
    n_boot: int = N_BOOT
    seed: int = SEED
    workers: int = 4
    cache_dir: Path | None = None
    archive_dir: Path | None = None
    track_fit: Callable | None = None
    record_fit: Callable | None = None
    predictions_by_columns: dict[tuple[str, str, tuple[str, ...]], np.ndarray] = field(
        default_factory=dict
    )

    @property
    def keys(self) -> list[tuple[str, str]]:
        return [(p, k) for p in self.targets for k in self.models]

    @classmethod
    def from_sources(
        cls,
        sources: dict[
            str, tuple[pd.Series, pd.DataFrame, list[dict[str, Any]], str, str]
        ],
        *,
        models: dict[str, str] | None = None,
        refit_days: int = REFIT_DAYS,
        block_days: int = BLOCK_DAYS,
        n_boot: int = N_BOOT,
        seed: int = SEED,
        workers: int = 4,
        cache_dir: Path | None = None,
        repo: Path | None = None,
    ) -> StudyRunner:
        safe_cache = _validate_cache_dir(cache_dir, repo)
        tables: dict[tuple[str, str], tuple[pd.DataFrame, pd.Series]] = {}
        targets: dict[str, pd.Series] = {}
        families: dict[str, dict[str, list[str]]] = {}
        calendars: dict[str, pd.DataFrame] = {}
        columns: dict[str, tuple[str, ...]] = {}
        coverage: list[dict[str, Any]] = []
        features: list[dict[str, Any]] = []

        for product, (counts, weather, holidays, start, cutoff) in sources.items():
            history = (
                counts.loc[counts.index < cutoff].sort_index().asfreq("D").shift(1)
            )
            for horizon in ("7d", "28d"):
                X, y = build_candidate_table(
                    counts, cutoff, weather, holidays, horizon=horizon
                )
                assert X.index.is_unique and X.index.is_monotonic_increasing
                assert X.index.equals(y.index) and y.index.max() < pd.Timestamp(cutoff)
                np.testing.assert_allclose(X["yesterday_Usage"], history.loc[X.index])
                np.testing.assert_allclose(
                    X["lastWeek_Usage"], history.rolling(7).sum().loc[X.index]
                )
                if horizon == "7d":
                    for k in (2, 3, 7):
                        X[f"lag_{k}"] = history.shift(k - 1).loc[X.index]
                    assert not X.isna().any().any()
                tables[product, horizon] = (X, y)

            X7, y7 = tables[product, "7d"]
            X28, y28 = tables[product, "28d"]
            # A 14-day lag alone needs two complete weeks, not a 28-day warmup.
            X14 = X7.assign(
                lag_14=history.shift(13)
                .where(history.rolling(14).count().eq(14))
                .reindex(X7.index)
            ).dropna()
            tables[product, "14d"] = (X14, y7.loc[X14.index])
            assert X28.index.isin(X14.index).all()
            pd.testing.assert_frame_equal(X14.loc[X28.index], X28.loc[:, X14.columns])
            pd.testing.assert_frame_equal(X7.loc[X28.index], X28.loc[:, X7.columns])

            dates = y7.loc[start:].index.intersection(y28.loc[start:].index)
            assert len(dates) and y7.loc[dates].equals(y28.loc[dates])
            targets[product] = y7.loc[dates]
            coverage.append(
                {
                    "Product": product,
                    "7d rows": len(X7),
                    "14d rows": len(X14),
                    "28d rows": len(X28),
                    "Extra rows lost at 28d": len(X7) - len(X28),
                    "First forecast": dates.min().date(),
                    "Last forecast": dates.max().date(),
                    "Shared days": len(dates),
                }
            )

            groups = group_columns_map(X28.columns)
            families[product] = groups
            columns[product] = tuple(X28.columns)
            assert sorted(sum(groups.values(), [])) == sorted(columns[product])
            for family, cols in groups.items():
                features.append(
                    {"Product": product, "Family": family, "Columns": ", ".join(cols)}
                )
            calendars[product] = event_calendar(dates, holidays, X7.loc[dates])

        family_of = {
            (product, col): family
            for product, groups in families.items()
            for family, cols in groups.items()
            for col in cols
        }
        coverage_df = pd.DataFrame(coverage).set_index("Product")
        features_df = pd.DataFrame(features).pivot(
            index="Family", columns="Product", values="Columns"
        )
        return cls(
            sources=sources,
            tables=tables,
            targets=targets,
            families=families,
            calendars=calendars,
            columns=columns,
            family_of=family_of,
            coverage_df=coverage_df,
            features_df=features_df,
            models=dict(models or MODELS),
            refit_days=refit_days,
            block_days=block_days,
            n_boot=n_boot,
            seed=seed,
            workers=workers,
            cache_dir=safe_cache,
        )

    def design(
        self, product: str, names: tuple[str, ...] | list[str]
    ) -> tuple[pd.DataFrame, pd.Series, list[str]]:
        wanted = set(names)
        assert len(wanted) == len(names), f"Duplicate column names in {names}"
        if {"lag_28", "roll_mean_28"}.intersection(wanted):
            horizon = "28d"
        else:
            horizon = "14d" if "lag_14" in wanted else "7d"
        X, y = self.tables[product, horizon]
        cols = [c for c in self.columns[product] if c in wanted]
        assert set(cols) == wanted and wanted <= set(X)
        return X, y, cols

    def fingerprint(self, product: str, kind: str, cols: tuple[str, ...]) -> str:
        """Identify the exact inputs, dates and model settings of one rolling fit."""
        X, y, col_list = self.design(product, cols)
        start, cutoff = self.sources[product][3], self.sources[product][4]
        dates = self.targets[product].index
        h = hashlib.sha256()
        model_key = json.dumps(study_forecaster(kind).base, sort_keys=True)
        h.update(
            f"{CACHE_VERSION}|{product}|{kind}|{model_key}|{self.refit_days}|{start}|{cutoff}|".encode()
        )
        h.update(",".join(col_list).encode())
        h.update(np.ascontiguousarray(X.index.asi8).tobytes())
        h.update(np.ascontiguousarray(y.to_numpy(dtype=np.float64)).tobytes())
        h.update(np.ascontiguousarray(dates.asi8).tobytes())
        if col_list:
            h.update(
                np.ascontiguousarray(X[col_list].to_numpy(dtype=np.float64)).tobytes()
            )
        return h.hexdigest()

    def _cache_file(
        self, product: str, kind: str, cols: tuple[str, ...]
    ) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"{self.fingerprint(product, kind, cols)}.npy"

    def _keep_fit(self, key: tuple[str, str, tuple[str, ...]], arr: np.ndarray) -> None:
        self.predictions_by_columns[key] = arr
        if self.record_fit:
            self.record_fit(*key, arr)
        self._save_cached(key, arr)

    def _load_cached(self, key: tuple[str, str, tuple[str, ...]]) -> np.ndarray | None:
        path = self._cache_file(*key)
        if path is not None and path.is_file():
            arr = np.load(path)
            if arr.shape == (len(self.targets[key[0]]), 3) and np.isfinite(arr).all():
                return arr
        return None

    def _save_cached(
        self, key: tuple[str, str, tuple[str, ...]], arr: np.ndarray
    ) -> None:
        path = self._cache_file(*key)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp.npy")
        np.save(tmp, arr)
        tmp.replace(path)

    def fold_archive(self, product, kind, cols):
        if self.archive_dir is None:
            return None
        key = json.dumps([product, kind, cols])
        return self.archive_dir / (hashlib.sha256(key.encode()).hexdigest() + ".zip")

    def predict_columns(
        self, product: str, kind: str, columns: tuple[str, ...]
    ) -> np.ndarray:
        X, y, cols = self.design(product, columns)
        def fit():
            return _predict_single(
                X,
                y,
                cols,
                self.sources[product][3],
                self.targets[product].index,
                kind,
                self.refit_days,
                self.fold_archive(product, kind, cols),
            )

        return self.track_fit(product, kind, cols, fit) if self.track_fit else fit()

    def forecast(
        self, product: str, kind: str, names: tuple[str, ...] | list[str]
    ) -> np.ndarray:
        cols = tuple(self.design(product, names)[2])
        key = (product, kind, cols)
        if key not in self.predictions_by_columns:
            cached = self._load_cached(key)
            if cached is not None:
                self.predictions_by_columns[key] = cached
            else:
                self._keep_fit(key, self.predict_columns(*key))
        return self.predictions_by_columns[key]

    def fit_many(self, specs: Any) -> int:
        """Fit any uncached specifications in parallel; returns number of newly computed models."""
        needed = {(p, k, tuple(self.design(p, cols)[2])) for p, k, cols in specs}
        pending = []
        for key in sorted(needed.difference(self.predictions_by_columns)):
            cached = self._load_cached(key)
            if cached is not None:
                self.predictions_by_columns[key] = cached
            else:
                pending.append(key)
        if pending:
            if self.track_fit is None and self.workers > 1 and len(pending) > 1:
                jobs = []
                for p, k, cols in pending:
                    X, y, col_list = self.design(p, cols)
                    jobs.append(
                        (
                            X,
                            y,
                            col_list,
                            self.sources[p][3],
                            self.targets[p].index,
                            k,
                            self.refit_days,
                            self.fold_archive(p, k, col_list),
                        )
                    )
                with parallel_config(backend="loky", inner_max_num_threads=1):
                    fitted = Parallel(n_jobs=self.workers)(
                        delayed(_predict_single)(*job) for job in jobs
                    )
            else:
                fitted = [self.predict_columns(*key) for key in pending]
            for key, arr in zip(pending, fitted, strict=True):
                self._keep_fit(key, arr)
        assert needed <= self.predictions_by_columns.keys()
        return len(pending)

    def gain(
        self,
        product: str,
        before: np.ndarray,
        after: np.ndarray,
        *,
        block_days: int | None = None,
    ) -> tuple[float, float, float]:
        y = self.targets[product]
        return paired_metric_gain(
            y,
            before,
            after,
            y.index,
            block_days=self.block_days if block_days is None else block_days,
            n_boot=self.n_boot,
            seed=self.seed,
        )

    def compare(
        self,
        product: str,
        kind: str,
        without: tuple[str, ...] | list[str],
        with_input: tuple[str, ...] | list[str],
    ) -> tuple[float, float, float]:
        return self.gain(
            product,
            self.forecast(product, kind, without),
            self.forecast(product, kind, with_input),
        )

    def evaluate_pair(
        self,
        product: str,
        kind: str,
        family: str,
        label: str,
        without: tuple[str, ...],
        with_cols: tuple[str, ...],
        *,
        extra_blocks: bool = False,
    ) -> dict[str, Any]:
        y = self.targets[product]
        before = self.forecast(product, kind, without)
        after = self.forecast(product, kind, with_cols)
        losses = self.calendars[product].assign(
            Without=pinball_daily(y, before), With=pinball_daily(y, after)
        )
        result = self.gain(product, before, after)
        months = losses.groupby(losses.index.to_period("M"))[["Without", "With"]].mean()
        old, new = score_predictions(y, before), score_predictions(y, after)
        details: dict[str, Any] = {}
        if family == "Holidays":
            decision, _, details = event_evidence(label, losses)
            if decision == "Below target" and result[2] < 0:
                decision = "Harm"
        else:
            decision = classify_general(result)
        row: dict[str, Any] = {
            "Product": product,
            "Model": self.models[kind],
            "Family": family,
            "Column": label,
            "Gain %": result[0],
            "Lower 95%": result[1],
            "Upper 95%": result[2],
            "Gain [95% interval]": describe_gain(result),
            "Decision": decision,
            "Months won": f"{(months['With'] < months['Without']).sum()}/{len(months)}",
        }
        if extra_blocks:
            for block in (14, 28):
                row[f"Lower {block}d %"] = self.gain(
                    product, before, after, block_days=block
                )[1]
        row.update(
            {
                "Δ coverage (pp)": 100 * (new["coverage_80"] - old["coverage_80"]),
                "Δ width": new["mean_width"] - old["mean_width"],
                "Δ MAE": new["mae"] - old["mae"],
                **details,
            }
        )
        return row


# ---------------------------------------------------------------------------
# Stage 1: Standalone Individual Screening
# ---------------------------------------------------------------------------
def run_stage1_solo(runner: StudyRunner) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fit and score every single column alone against historical quantiles."""
    runner.fit_many(
        (p, k, cols)
        for p, k in runner.keys
        for cols in [()] + [(c,) for c in runner.columns[p]]
    )
    rows = [
        runner.evaluate_pair(
            product, kind, runner.family_of[product, col], col, (), (col,)
        )
        for product, kind in runner.keys
        for col in runner.columns[product]
    ]
    solo = pd.DataFrame(rows)
    solo["Role"] = solo.apply(solo_role, axis=1)
    assert len(solo) == sum(len(runner.columns[p]) for p, _ in runner.keys)

    summary = (
        solo.groupby(["Product", "Model", "Family"], sort=False)["Role"]
        .value_counts()
        .unstack(fill_value=0)
    )
    for col in ROLE_ORDER:
        if col not in summary.columns:
            summary[col] = 0
    return solo, summary[ROLE_ORDER]


# ---------------------------------------------------------------------------
# Stage 2: Individual-First Core, Targeted Combinations, Holidays & Verification
# ---------------------------------------------------------------------------
def run_individual_core(
    runner: StudyRunner,
    solo: pd.DataFrame,
) -> tuple[dict[tuple[str, str], tuple[str, ...]], pd.DataFrame]:
    """Step 2.1: Rank solo Relevant non-holiday columns by standalone gain and add greedily."""
    core: dict[tuple[str, str], tuple[str, ...]] = {}
    rows: list[dict[str, Any]] = []
    for product, kind in runner.keys:
        label = runner.models[kind]
        rel = solo.loc[
            (solo["Product"] == product)
            & (solo["Model"] == label)
            & (solo["Family"] != "Holidays")
            & (solo["Role"] == "Relevant")
        ].sort_values("Gain %", ascending=False)
        kept: tuple[str, ...] = ()
        for step, (_, row) in enumerate(rel.iterrows(), 1):
            col = str(row["Column"])
            proposed = kept + (col,)
            res = runner.compare(product, kind, kept, proposed)
            passed = passes(res)
            rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Rank": step,
                    "Candidate": col,
                    "Family": row["Family"],
                    "Solo gain %": float(row["Gain %"]),
                    "Compared against": ", ".join(kept) or "Historical quantiles",
                    "Gain %": res[0],
                    "Lower 95%": res[1],
                    "Upper 95%": res[2],
                    "Decision": "Keep" if passed else "Drop",
                }
            )
            if passed:
                kept = proposed
        core[product, kind] = kept
    return core, pd.DataFrame(rows)


def candidate_bundles(
    runner: StudyRunner,
    solo: pd.DataFrame,
    product: str,
    kind: str,
) -> list[tuple[str, str, tuple[str, ...]]]:
    label = runner.models[kind]
    sub = solo.loc[(solo["Product"] == product) & (solo["Model"] == label)].set_index(
        "Column"
    )

    def promising(cols: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(
            c
            for c in cols
            if c in sub.index
            and sub.at[c, "Role"] in ("Relevant", "Unstable", "Weak positive")
        )

    bundles: list[tuple[str, str, tuple[str, ...]]] = []
    seen: set[frozenset[str]] = set()

    def register(name: str, domain: str, cols: tuple[str, ...]) -> None:
        key = frozenset(cols)
        if len(cols) >= 2 and key not in seen:
            seen.add(key)
            bundles.append((name, domain, tuple(cols)))

    for fam in ("Weekday", "Recent usage", "Extended lags", "Weather"):
        if fam not in runner.families[product]:
            continue
        members = tuple(runner.families[product][fam])
        prom = promising(members)
        if len(prom) >= 2 and set(prom) != set(members):
            register(f"{fam} (promising)", fam, prom)
        register(f"{fam} (full)", fam, members)

    register("Short demand lags (promising)", "Demand lags", promising(SHORT_LAGS))
    all_demand = tuple(runner.families[product].get("Recent usage", [])) + tuple(
        runner.families[product].get("Extended lags", [])
    )
    register("All demand lags (promising)", "Demand lags", promising(all_demand))
    return bundles


def run_combinations(
    runner: StudyRunner,
    solo: pd.DataFrame,
    core: dict[tuple[str, str], tuple[str, ...]],
) -> tuple[
    dict[tuple[str, str], list[tuple[str, str, tuple[str, ...]]]],
    pd.DataFrame,
    dict[tuple[str, str], tuple[str, ...]],
    pd.DataFrame,
]:
    """Step 2.2: Test relevant+weak/unstable bundles against strongest solo member and core."""
    solo_lookup = solo.set_index(["Product", "Model", "Column"])
    bundle_specs = {key: candidate_bundles(runner, solo, *key) for key in runner.keys}

    initial_jobs = []
    for (product, kind), bundles in bundle_specs.items():
        base = core[product, kind]
        for _, _, cols in bundles:
            initial_jobs.append((product, kind, cols))
            added = tuple(c for c in cols if c not in base)
            if added:
                initial_jobs.append((product, kind, base + added))
    runner.fit_many(initial_jobs)

    combo_rows: list[dict[str, Any]] = []
    general_stage: dict[tuple[str, str], tuple[str, ...]] = {}
    promoted_rows: list[dict[str, Any]] = []

    for product, kind in runner.keys:
        label = runner.models[kind]
        current = core[product, kind]
        for name, domain, cols in bundle_specs[product, kind]:
            best = max(
                cols,
                key=lambda c: float(solo_lookup.loc[(product, label, c), "Gain %"]),
            )
            synergy = runner.compare(product, kind, (best,), cols)
            added = tuple(c for c in cols if c not in current)
            if added:
                inc = runner.compare(product, kind, current, current + added)
                inc_str, inc_dec = describe_gain(inc), classify_general(inc)
            else:
                inc_str, inc_dec = "Already in core", "In core"
            combo_rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Combination": name,
                    "Domain": domain,
                    "Members": ", ".join(cols),
                    "Strongest solo": best,
                    "vs Strongest solo": describe_gain(synergy),
                    "Synergy": classify_general(synergy),
                    "vs Core": inc_str,
                    "Core test": inc_dec,
                }
            )

        remaining = list(bundle_specs[product, kind])
        while True:
            jobs = [
                (product, kind, current + tuple(c for c in cols if c not in current))
                for _, _, cols in remaining
                if any(c not in current for c in cols)
            ]
            runner.fit_many(jobs)
            passing = []
            for name, domain, cols in remaining:
                added = tuple(c for c in cols if c not in current)
                if not added:
                    continue
                res = runner.compare(product, kind, current, current + added)
                if passes(res):
                    warmup_cost = (
                        2
                        if {"lag_28", "roll_mean_28"}.intersection(cols)
                        else (1 if "lag_14" in cols else 0)
                    )
                    passing.append(
                        (
                            res[0],
                            -len(cols),
                            -warmup_cost,
                            name,
                            domain,
                            cols,
                            added,
                            res,
                        )
                    )
            if not passing:
                break
            passing.sort(reverse=True)
            _, _, _, name, _, _, added, res = passing[0]
            promoted_rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Promoted combination": name,
                    "Columns added": ", ".join(added),
                    "Gain [95% interval]": describe_gain(res),
                }
            )
            current = tuple(runner.design(product, current + added)[2])
            remaining = [b for b in remaining if b[0] != name]

        general_stage[product, kind] = current

    return (
        bundle_specs,
        pd.DataFrame(combo_rows),
        general_stage,
        pd.DataFrame(promoted_rows),
    )


def holiday_candidates(
    runner: StudyRunner,
    solo: pd.DataFrame,
    product: str,
    kind: str,
) -> list[tuple[str, tuple[str, ...], str]]:
    label = runner.models[kind]
    hol_cols = tuple(runner.families[product]["Holidays"])
    sub = solo.loc[(solo["Product"] == product) & (solo["Model"] == label)].set_index(
        "Column"
    )
    prom = tuple(
        c
        for c in hol_cols
        if sub.at[c, "Role"] in ("Relevant", "Unstable", "Weak positive")
    )
    cands: list[tuple[str, tuple[str, ...], str]] = [
        (col, (col,), col) for col in hol_cols
    ]
    if len(prom) >= 2 and set(prom) != set(hol_cols):
        cands.append(("Holidays (promising)", prom, "Holidays (promising)"))
    cands.append(("Holidays (full)", hol_cols, "Holidays (full)"))
    return cands


def eval_holiday_option(
    runner: StudyRunner,
    product: str,
    kind: str,
    base: tuple[str, ...],
    target_label: str,
    hol_cols: tuple[str, ...],
) -> tuple[
    str, dict[str, float], dict[str, Any], tuple[float, float, float], pd.DataFrame
]:
    y = runner.targets[product]
    before = runner.forecast(product, kind, base)
    after = runner.forecast(product, kind, base + hol_cols)
    losses = runner.calendars[product].assign(
        Without=pinball_daily(y, before), With=pinball_daily(y, after)
    )
    decision, stats, details = event_evidence(target_label, losses)
    overall_ci = runner.gain(product, before, after)
    return decision, stats, details, overall_ci, losses


def choose_holidays(
    runner: StudyRunner,
    solo: pd.DataFrame,
    product: str,
    kind: str,
    base: tuple[str, ...],
) -> tuple[tuple[str, ...], str | None, list[dict[str, Any]]]:
    cands = holiday_candidates(runner, solo, product, kind)
    runner.fit_many((product, kind, base + cols) for _, cols, _ in cands)
    evaluated = []
    for name, cols, target_label in cands:
        decision, stats, details, overall_ci, _ = eval_holiday_option(
            runner, product, kind, base, target_label, cols
        )
        evaluated.append(
            {
                "name": name,
                "cols": cols,
                "target_label": target_label,
                "decision": decision,
                "stats": stats,
                "details": details,
                "overall_ci": overall_ci,
            }
        )
    passing = [
        e
        for e in evaluated
        if e["decision"] == "Pass" and e["details"]["Window"] == "Holiday weekday"
    ]
    if not passing:
        return (), None, evaluated
    # Among equal-size passing holiday candidates, prefer higher overall pinball gain.
    passing.sort(
        key=lambda e: (len(e["cols"]), -e["stats"]["overall"], -e["stats"]["weekday"])
    )
    chosen = passing[0]
    for richer in passing[1:]:
        if len(richer["cols"]) <= len(chosen["cols"]):
            continue
        if (
            richer["stats"]["weekday"] > chosen["stats"]["weekday"]
            and richer["stats"]["overall"] > chosen["stats"]["overall"]
            and richer["stats"]["ordinary"] >= chosen["stats"]["ordinary"] - 0.5
        ):
            chosen = richer
    return chosen["cols"], chosen["name"], evaluated


def holiday_screening_table(
    runner: StudyRunner,
    solo: pd.DataFrame,
    base_map: dict[tuple[str, str], tuple[str, ...]],
) -> tuple[pd.DataFrame, dict[tuple[str, str], tuple[tuple[str, ...], str]]]:
    rows: list[dict[str, Any]] = []
    chosen_map: dict[tuple[str, str], tuple[tuple[str, ...], str]] = {}
    for product, kind in runner.keys:
        gen = base_map[product, kind]
        hol_cols, hol_name, evaluated = choose_holidays(
            runner, solo, product, kind, gen
        )
        chosen_map[product, kind] = (hol_cols, hol_name or "None")
        best_single = max(
            [
                e
                for e in evaluated
                if len(e["cols"]) == 1 and e["details"]["Window"] == "Holiday weekday"
            ],
            key=lambda e: (e["stats"]["overall"], e["stats"]["weekday"]),
        )
        for e in evaluated:
            if len(e["cols"]) > 1:
                syn_losses = runner.calendars[product].assign(
                    Without=pinball_daily(
                        runner.targets[product],
                        runner.forecast(product, kind, gen + best_single["cols"]),
                    ),
                    With=pinball_daily(
                        runner.targets[product],
                        runner.forecast(product, kind, gen + e["cols"]),
                    ),
                )
                syn_wk = reduction(
                    syn_losses.loc[syn_losses["Window"] == "Holiday weekday"]
                )
                syn_str = f"{syn_wk:+.2f}% wk / {reduction(syn_losses):+.2f}% all"
            else:
                syn_str = "Single flag"
            rows.append(
                {
                    "Product": product,
                    "Model": runner.models[kind],
                    "Holiday candidate": e["name"],
                    "Window": e["details"]["Window"],
                    "Window %": e["stats"]["weekday"],
                    "Ordinary %": e["stats"]["ordinary"],
                    "Overall [95% CI]": describe_gain(e["overall_ci"]),
                    "Worst omission %": e["stats"]["leave_one_out"],
                    "vs Best single flag": syn_str,
                    "Decision": e["decision"],
                    "Selected": "Yes" if e["name"] == hol_name else "No",
                }
            )
    return pd.DataFrame(rows), chosen_map


def general_units(
    runner: StudyRunner, product: str, cols: tuple[str, ...]
) -> list[tuple[str, tuple[str, ...]]]:
    wk = tuple(runner.families[product].get("Weekday", []))
    col_set = set(cols)
    units: list[tuple[str, tuple[str, ...]]] = []
    if wk and set(wk) <= col_set:
        units.append(("Weekday (full)", wk))
        rest = tuple(c for c in cols if c not in wk)
    else:
        rest = tuple(cols)
    for c in rest:
        units.append((c, (c,)))
    return units


def verify_bottom_up(
    runner: StudyRunner,
    solo: pd.DataFrame,
    product: str,
    kind: str,
    base: tuple[str, ...],
) -> tuple[
    tuple[str, ...], tuple[str, ...], str | None, tuple[str, ...], list[dict[str, Any]]
]:
    audit: list[dict[str, Any]] = []
    for step in range(1, len(base) + 2):
        hol_cols, hol_name, _ = choose_holidays(runner, solo, product, kind, base)
        current = tuple(runner.design(product, base + hol_cols)[2])
        units = general_units(runner, product, base)
        runner.fit_many(
            (product, kind, tuple(c for c in current if c not in u_cols))
            for _, u_cols in units
        )
        failed: dict[str, tuple[float, tuple[str, ...]]] = {}
        for u_name, u_cols in units:
            without = tuple(c for c in current if c not in u_cols)
            res = runner.compare(product, kind, without, current)
            passed = passes(res)
            audit.append(
                {
                    "Product": product,
                    "Model": runner.models[kind],
                    "Round": step,
                    "Unit": u_name,
                    "Compared against": ", ".join(without) or "Historical quantiles",
                    "Gain %": res[0],
                    "Lower 95%": res[1],
                    "Upper 95%": res[2],
                    "Decision": "Keep" if passed else "Drop",
                }
            )
            if not passed:
                failed[u_name] = (res[0], u_cols)
        if not failed:
            return base, hol_cols, hol_name, current, audit
        remove_name = min(failed, key=lambda k: failed[k][0])
        remove_cols = set(failed[remove_name][1])
        for row in audit:
            if row["Round"] == step and row["Decision"] == "Drop":
                row["Decision"] = "Drop" if row["Unit"] == remove_name else "Recheck"
        base = tuple(c for c in base if c not in remove_cols)
    raise AssertionError("Each unsuccessful round must remove a unit.")


def run_backward_verification(
    runner: StudyRunner,
    solo: pd.DataFrame,
    general_stage: dict[tuple[str, str], tuple[str, ...]],
) -> dict[str, Any]:
    general: dict[tuple[str, str], tuple[str, ...]] = {}
    selected_holidays: dict[tuple[str, str], tuple[str, ...]] = {}
    holiday_label: dict[tuple[str, str], str] = {}
    selected: dict[tuple[str, str], tuple[str, ...]] = {}
    audit: list[dict[str, Any]] = []

    for product, kind in runner.keys:
        gen, hol_cols, hol_name, final_cols, records = verify_bottom_up(
            runner, solo, product, kind, general_stage[product, kind]
        )
        general[product, kind] = gen
        selected_holidays[product, kind] = hol_cols
        holiday_label[product, kind] = hol_name or "None"
        selected[product, kind] = final_cols
        audit.extend(records)

    hol_table, _ = holiday_screening_table(runner, solo, general)
    shortlist_df = pd.DataFrame(
        [
            {
                "Product": p,
                "Model": runner.models[k],
                "General columns": ", ".join(general[p, k]) or "None",
                "Holiday choice": holiday_label[p, k],
                "Final columns": ", ".join(selected[p, k]) or "Historical quantiles",
                "Count": len(selected[p, k]),
            }
            for p, k in runner.keys
        ]
    )
    return {
        "general": general,
        "selected_holidays": selected_holidays,
        "holiday_label": holiday_label,
        "selected": selected,
        "audit_df": pd.DataFrame(audit),
        "holiday_screening_df": hol_table,
        "shortlist_df": shortlist_df,
    }


# ---------------------------------------------------------------------------
# Stage 3: Holiday Sensitivity, Extensive Audit, Enrichment & Baselines
# ---------------------------------------------------------------------------
def run_holiday_sensitivity(
    runner: StudyRunner,
    general: dict[tuple[str, str], tuple[str, ...]],
    selected_holidays: dict[tuple[str, str], tuple[str, ...]],
    holiday_label: dict[tuple[str, str], str],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    windows, events, rule_rows, sensitivity = [], [], [], []
    selected_checks: dict[
        tuple[str, str], tuple[str, dict[str, float], tuple[float, float, float]]
    ] = {}
    full_checks: dict[
        tuple[str, str], tuple[str, dict[str, float], tuple[float, float, float]]
    ] = {}

    for product, y in runner.targets.items():
        hol_full = tuple(runner.families[product]["Holidays"])
        for kind, label in runner.models.items():
            base = general[product, kind]
            chosen_cols = selected_holidays[product, kind] or hol_full
            chosen_name = (
                holiday_label[product, kind]
                if selected_holidays[product, kind]
                else "Holidays (full · not selected)"
            )
            before = runner.forecast(product, kind, base)
            after = runner.forecast(product, kind, base + chosen_cols)
            _, stats_sel, _, overall_sel, paired = eval_holiday_option(
                runner, product, kind, base, chosen_name, chosen_cols
            )
            selected_checks[product, kind] = (chosen_name, stats_sel, overall_sel)
            _, stats_full, _, overall_full, _ = eval_holiday_option(
                runner, product, kind, base, "Holidays (full)", hol_full
            )
            full_checks[product, kind] = ("Holidays (full)", stats_full, overall_full)

            weekday = paired.loc[paired["Window"] == "Holiday weekday"]
            omitted = {
                e: reduction(weekday.loc[weekday["Event"] != e])
                for e in weekday["Event"].unique()
            }
            for window in (
                "Week before",
                "Holiday weekday",
                "Holiday weekend",
                "Week after",
                "Ordinary days",
                "All days",
            ):
                part = (
                    paired
                    if window == "All days"
                    else paired.loc[paired["Window"] == window]
                )
                indices = y.index.get_indexer(part.index)
                raw = (
                    [
                        score_predictions(y.loc[part.index], p[indices])
                        for p in (before, after)
                    ]
                    if len(part)
                    else []
                )
                windows.append(
                    {
                        "Product": product,
                        "Model": label,
                        "Holiday spec": chosen_name,
                        "Window": window,
                        "Days": len(part),
                        "Without": part["Without"].mean(),
                        "With": part["With"].mean(),
                        "Gain %": reduction(part),
                        "Coverage change (pp)": 100
                        * (raw[1]["coverage_80"] - raw[0]["coverage_80"])
                        if raw
                        else np.nan,
                        "Width change": raw[1]["mean_width"] - raw[0]["mean_width"]
                        if raw
                        else np.nan,
                    }
                )
            for event, block in paired.loc[paired["Event"] != ""].groupby("Event"):
                during = block.loc[block["Window"] == "Holiday weekday"]
                events.append(
                    {
                        "Product": product,
                        "Model": label,
                        "Event start and name": event,
                        "Before %": reduction(
                            block.loc[block["Window"] == "Week before"]
                        ),
                        "Weekdays": len(during),
                        "Weekday %": reduction(during),
                        "Weekend %": reduction(
                            block.loc[block["Window"] == "Holiday weekend"]
                        ),
                        "After %": reduction(
                            block.loc[block["Window"] == "Week after"]
                        ),
                        "Other weekday events %": omitted.get(event, np.nan),
                    }
                )

    for product, kind in runner.keys:
        label = runner.models[kind]
        for variant_tag, store in (
            ("Selected", selected_checks),
            ("Full 4-flag", full_checks),
        ):
            spec_name, stats, effect = store[product, kind]
            if (
                variant_tag == "Full 4-flag"
                and spec_name == selected_checks[product, kind][0]
            ):
                continue
            rule_rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Specification": f"{variant_tag}: {spec_name}",
                    "Weekday %": stats["weekday"],
                    "Ordinary %": stats["ordinary"],
                    "Overall gain [95% interval]": describe_gain(effect),
                    "Worst omission %": stats["leave_one_out"],
                    "Default rule": "Keep" if holiday_passes(stats) else "Drop",
                }
            )
            for minimum in (10, 15, 20):
                sensitivity.append(
                    {
                        "Product": product,
                        "Model": label,
                        "Specification": f"{variant_tag}: {spec_name}",
                        "Weekday gain": f"> {minimum}%",
                        **{
                            f"Limit {limit}%": "Keep"
                            if holiday_passes(stats, minimum, limit)
                            else "Drop"
                            for limit in (0, 1, 3, 5)
                        },
                    }
                )

    return (
        pd.DataFrame(windows),
        pd.DataFrame(events),
        pd.DataFrame(rule_rows),
        pd.DataFrame(sensitivity),
    )


def review_action(
    row: pd.Series,
    membership: dict[tuple[str, str], tuple[str, ...]],
    family_of: dict[tuple[str, str], str],
) -> str:
    if row["In shortlist"]:
        same_fam_kept = sum(
            1
            for c in membership[row["Product"], row["Model"]]
            if family_of[row["Product"], c] == row["Family"]
        )
        if row["Family"] in ("Weekday", "Holidays") and same_fam_kept > 1:
            return "In encoding"
        return "Retain"
    if row["Conditional"] == "Pass":
        return "Challenger"
    if row["Conditional"] == "Uncertain":
        return "Watchlist"
    if row["Solo"] == "Pass":
        return "Superseded" if row["Conditional"] == "Harm" else "Substitution"
    if row["Solo"] == "Uncertain" and row["Conditional"] != "Harm":
        return "Watchlist"
    return "Set aside"


def run_extensive_audit(
    runner: StudyRunner,
    solo: pd.DataFrame,
    shortlists: dict[tuple[str, str], tuple[str, ...]],
    bundle_specs: dict[tuple[str, str], list[tuple[str, str, tuple[str, ...]]]],
) -> dict[str, Any]:
    cond_jobs = []
    for product, kind in runner.keys:
        current = shortlists[product, kind]
        for col in runner.columns[product]:
            rest = tuple(c for c in current if c != col)
            cond_jobs.append((product, kind, rest))
            cond_jobs.append((product, kind, rest + (col,)))
        for _, _, cols in bundle_specs[product, kind]:
            outside = tuple(c for c in current if c not in cols)
            cond_jobs.append((product, kind, outside))
            cond_jobs.append((product, kind, outside + cols))
        hol_full = tuple(runner.families[product]["Holidays"])
        outside_hol = tuple(c for c in current if c not in hol_full)
        cond_jobs.append((product, kind, outside_hol))
        cond_jobs.append((product, kind, outside_hol + hol_full))
    runner.fit_many(cond_jobs)

    cond = pd.DataFrame(
        [
            runner.evaluate_pair(
                product,
                kind,
                runner.family_of[product, col],
                col,
                tuple(c for c in shortlists[product, kind] if c != col),
                tuple(c for c in shortlists[product, kind] if c != col) + (col,),
                extra_blocks=True,
            )
            for product, kind in runner.keys
            for col in runner.columns[product]
        ]
    )

    index_cols = ["Product", "Model", "Family", "Column"]
    solo_idx = solo.set_index(index_cols)
    cond_idx = cond.set_index(index_cols)
    assert solo_idx.index.is_unique and solo_idx.index.equals(cond_idx.index)

    membership = {(p, runner.models[k]): shortlists[p, k] for p, k in runner.keys}
    ledger = pd.DataFrame(
        {
            "Solo gain": solo_idx["Gain [95% interval]"],
            "Solo": solo_idx["Decision"],
            "Solo role": solo_idx["Role"],
            "Conditional gain": cond_idx["Gain [95% interval]"],
            "Conditional": cond_idx["Decision"],
            "Months won": cond_idx["Months won"],
            "Lower 14d %": cond_idx["Lower 14d %"],
            "Lower 28d %": cond_idx["Lower 28d %"],
        }
    ).reset_index()
    ledger["In shortlist"] = [
        c in membership[p, m]
        for p, m, c in ledger[["Product", "Model", "Column"]].itertuples(index=False)
    ]
    ledger["Action"] = ledger.apply(
        lambda r: review_action(r, membership, runner.family_of), axis=1
    )

    bundle_audit_rows = []
    for product, kind in runner.keys:
        current = shortlists[product, kind]
        all_bundles = list(bundle_specs[product, kind]) + [
            ("Holidays (full)", "Holidays", tuple(runner.families[product]["Holidays"]))
        ]
        # Stage 2 skips singleton bundles, but the audit covers every family.
        for family, members in runner.families[product].items():
            if len(members) == 1 and family != "Holidays":
                all_bundles.append((f"{family} (full)", family, tuple(members)))
        for name, dom, cols in all_bundles:
            added = tuple(c for c in cols if c not in current)
            if added:
                without, with_cols, mode = current, current + added, "Add missing"
            else:
                without, with_cols, mode = (
                    tuple(c for c in current if c not in cols),
                    current,
                    "Retained bundle",
                )
            row = runner.evaluate_pair(
                product, kind, dom, name, without, with_cols, extra_blocks=True
            )
            bundle_audit_rows.append(
                {
                    "Product": product,
                    "Model": runner.models[kind],
                    "Combination": name,
                    "Check": mode,
                    "Gain [95% interval]": row["Gain [95% interval]"],
                    "Decision": row["Decision"],
                    "Months won": row["Months won"],
                    "Lower 14d %": row["Lower 14d %"],
                    "Lower 28d %": row["Lower 28d %"],
                    "Δ coverage (pp)": row["Δ coverage (pp)"],
                    "Δ width": row["Δ width"],
                    "Δ MAE": row["Δ MAE"],
                }
            )
    bundle_audit = pd.DataFrame(bundle_audit_rows)

    family_summary = []
    for product, kind in runner.keys:
        label = runner.models[kind]
        for family in runner.families[product]:
            part = ledger.loc[
                (ledger["Product"] == product)
                & (ledger["Model"] == label)
                & (ledger["Family"] == family)
            ]
            kept = part["In shortlist"]
            solo_pass = part["Solo"] == "Pass"
            cond_pass = part["Conditional"] == "Pass"
            b_row = bundle_audit.loc[
                (bundle_audit["Product"] == product)
                & (bundle_audit["Model"] == label)
                & (bundle_audit["Combination"] == f"{family} (full)")
            ].iloc[0]
            if kept.any():
                verdict = (
                    "Full encoding" if kept.all() else "Partial (selected members)"
                )
            elif b_row["Decision"] == "Pass" or cond_pass.any():
                verdict = "Challenger"
            elif (
                b_row["Decision"] == "Uncertain"
                or (part["Conditional"] == "Uncertain").any()
            ):
                verdict = "Watchlist"
            elif (part["Action"] == "Substitution").any():
                verdict = "Substitution"
            elif (part["Action"] == "Watchlist").any():
                verdict = "Watchlist"
            else:
                verdict = "Set aside"
            family_summary.append(
                {
                    "Product": product,
                    "Model": label,
                    "Family": family,
                    "In shortlist": f"{kept.sum()}/{len(part)}",
                    "Solo passes": f"{solo_pass.sum()}/{len(part)}",
                    "Conditional passes": f"{cond_pass.sum()}/{len(part)}",
                    "Full family conditional": b_row["Gain [95% interval]"],
                    "Full family test": b_row["Decision"],
                    "Disposition": verdict,
                }
            )

    return {
        "cond": cond,
        "cond_idx": cond_idx,
        "ledger": ledger,
        "bundle_audit": bundle_audit,
        "family_summary": pd.DataFrame(family_summary),
    }


def run_enrichment_tests(
    runner: StudyRunner,
    shortlists: dict[tuple[str, str], tuple[str, ...]],
    ledger: pd.DataFrame,
) -> tuple[
    pd.DataFrame,
    dict[tuple[str, str], tuple[str, ...]],
    dict[tuple[str, str], tuple[str, ...]],
]:
    enriched_rows = []
    challenger_sets: dict[tuple[str, str], tuple[str, ...]] = {}
    promising_sets: dict[tuple[str, str], tuple[str, ...]] = {}
    for product, kind in runner.keys:
        label = runner.models[kind]
        current = shortlists[product, kind]
        sub = ledger.loc[
            (ledger["Product"] == product)
            & (ledger["Model"] == label)
            & ~ledger["In shortlist"]
        ]
        challengers = tuple(sub.loc[sub["Conditional"] == "Pass", "Column"])
        promising = tuple(
            sub.loc[sub["Conditional"].isin(["Pass", "Uncertain"]), "Column"]
        )
        challenger_sets[product, kind] = challengers
        promising_sets[product, kind] = promising

        variants = [
            ("Shortlist + Challengers", challengers),
            ("Shortlist + All promising (Pass/Uncertain)", promising),
        ]
        runner.fit_many(
            (product, kind, current + extra) for _, extra in variants if extra
        )
        y = runner.targets[product]
        before = runner.forecast(product, kind, current)
        old = score_predictions(y, before)
        for tag, extra_cols in variants:
            if not extra_cols:
                enriched_rows.append(
                    {
                        "Product": product,
                        "Model": label,
                        "Variant": tag,
                        "Additions": "None",
                        "Shortlist pinball": old["pinball"],
                        "Variant pinball": old["pinball"],
                        "Gain [95% interval]": "Same inputs",
                        "Months won": "—",
                        "Lower 14d %": np.nan,
                        "Lower 28d %": np.nan,
                        "Δ coverage (pp)": 0.0,
                        "Δ width": 0.0,
                        "Δ MAE": 0.0,
                    }
                )
                continue
            after = runner.forecast(product, kind, current + extra_cols)
            new = score_predictions(y, after)
            monthly = (
                pd.Series(
                    pinball_daily(y, before) - pinball_daily(y, after), index=y.index
                )
                .groupby(y.index.to_period("M"))
                .mean()
            )
            enriched_rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Variant": tag,
                    "Additions": ", ".join(extra_cols),
                    "Shortlist pinball": old["pinball"],
                    "Variant pinball": new["pinball"],
                    "Gain [95% interval]": describe_gain(
                        runner.gain(product, before, after)
                    ),
                    "Months won": f"{(monthly > 0).sum()}/{len(monthly)}",
                    "Lower 14d %": runner.gain(product, before, after, block_days=14)[
                        1
                    ],
                    "Lower 28d %": runner.gain(product, before, after, block_days=28)[
                        1
                    ],
                    "Δ coverage (pp)": 100 * (new["coverage_80"] - old["coverage_80"]),
                    "Δ width": new["mean_width"] - old["mean_width"],
                    "Δ MAE": new["mae"] - old["mae"],
                }
            )
    return pd.DataFrame(enriched_rows), challenger_sets, promising_sets


def resolve_family_names(
    runner: StudyRunner, product: str, names: tuple[str, ...]
) -> tuple[str, ...]:
    out: list[str] = []
    for name in names:
        if name in runner.families[product]:
            out.extend(runner.families[product][name])
        else:
            out.append(name)
    return tuple(dict.fromkeys(out))


def run_group_first_benchmarks(
    runner: StudyRunner,
    shortlists: dict[tuple[str, str], tuple[str, ...]],
    benchmarks: list[tuple[str, dict[tuple[str, str], tuple[str, ...]]]],
) -> pd.DataFrame:
    runner.fit_many(
        (p, k, resolve_family_names(runner, p, spec))
        for _, mapping in benchmarks
        for (p, k), spec in mapping.items()
        if (p, k) in shortlists
    )
    rows = []
    for bench_name, mapping in benchmarks:
        for product, kind in runner.keys:
            if (product, kind) not in mapping:
                continue
            old_cols = resolve_family_names(runner, product, mapping[product, kind])
            new_cols = shortlists[product, kind]
            y = runner.targets[product]
            before = runner.forecast(product, kind, old_cols)
            after = runner.forecast(product, kind, new_cols)
            old, new = score_predictions(y, before), score_predictions(y, after)
            rows.append(
                {
                    "Product": product,
                    "Model": runner.models[kind],
                    "Prior specification": bench_name,
                    "Prior cols": len(old_cols),
                    "New cols": len(new_cols),
                    "Prior pinball": old["pinball"],
                    "Individual-first pinball": new["pinball"],
                    "Gain vs prior [95% CI]": describe_gain(
                        runner.gain(product, before, after)
                    ),
                    "Δ coverage (pp)": 100 * (new["coverage_80"] - old["coverage_80"]),
                    "Δ MAE": new["mae"] - old["mae"],
                }
            )
    return pd.DataFrame(rows)


def run_baseline_scores(
    runner: StudyRunner,
    shortlists: dict[tuple[str, str], tuple[str, ...]],
    challenger_sets: dict[tuple[str, str], tuple[str, ...]],
    promising_sets: dict[tuple[str, str], tuple[str, ...]],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    catalog, score_rows, baseline_comparisons = [], [], []
    for product, y in runner.targets.items():
        weekday = runner.forecast(
            product, "weekday_avg", tuple(runner.families[product]["Weekday"])
        )
        ma7 = runner.forecast(product, "ma7", ("lastWeek_Usage",))
        predictions = {"WeekdayAvg + ResQ": weekday, "MA7 + ResQ": ma7}
        for kind, label in runner.models.items():
            cols = shortlists[product, kind]
            chall = challenger_sets[product, kind]
            prom = tuple(c for c in promising_sets[product, kind] if c not in chall)
            notes = []
            if chall:
                notes.append("Challenger: " + ", ".join(chall))
            if prom:
                notes.append("Watchlist: " + ", ".join(prom))
            catalog.append(
                {
                    "Product": product,
                    "Model": label,
                    "Cols": len(cols),
                    "Primary predictors": ", ".join(cols) or "Training quantiles",
                    "Conditional additions to track": "; ".join(notes) or "None",
                }
            )
            pred = predictions[label] = runner.forecast(product, kind, cols)
            baseline_comparisons.append(
                {
                    "Product": product,
                    "Model": label,
                    "vs WeekdayAvg + ResQ": describe_gain(
                        runner.gain(product, weekday, pred)
                    ),
                    "vs MA7 + ResQ": describe_gain(runner.gain(product, ma7, pred)),
                }
            )
        for label, pred in predictions.items():
            metrics = score_predictions(y, pred)
            score_rows.append(
                {
                    "Product": product,
                    "Model": label,
                    "Pinball": metrics["pinball"],
                    "RMSE": metrics["rmse"],
                    "MAE": metrics["mae"],
                    "Coverage %": 100 * metrics["coverage_80"],
                    "Width": metrics["mean_width"],
                    "Below Q10 %": 100 * (y < pred[:, 0]).mean(),
                    "Above Q90 %": 100 * (y > pred[:, 2]).mean(),
                }
            )
    return (
        pd.DataFrame(catalog).set_index(["Product", "Model"]),
        pd.DataFrame(score_rows).set_index(["Product", "Model"]),
        pd.DataFrame(baseline_comparisons).set_index(["Product", "Model"]),
    )
