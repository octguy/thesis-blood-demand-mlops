"""Vòng lặp vận hành MỖI ĐÊM, tách thành từng ngày để scheduler (Prefect) gọi được.

- `load_context`: đọc cấu hình, dữ liệu, feature; mở kho vận hành và registry.
- `bootstrap`:    chạy một lần trước khi vận hành: đo mức tham chiếu trên năm validation, train champion đầu tiên.
- `run_day(T)`:   tối ngày T−1: nhận số thực tế T−1, giám sát, quyết định shadow, train lại, dự báo ngày T.
- `catch_up`:     chạy lần lượt mọi ngày còn thiếu đến một ngày cho trước (khi scheduler bị lỡ vài đêm).

Mỗi đêm hệ thống dự báo nhu cầu ngày mai của MỘT chuỗi (`target_series`): trung vị (dự báo chính) và khoảng
dự báo 80% (phân vị 0,1 và 0,9). Đây là dự báo nhu cầu, không phải lượng đặt hàng: hệ thống không giả định
cách bệnh viện dùng con số này để đặt máu.

Trạng thái giữa các đêm (champion, challenger, shadow, lần train cuối, cảnh báo đang mở...) nằm trong bảng
`state` của kho vận hành, không nằm trong bộ nhớ. Vì vậy mỗi đêm là một lần chạy độc lập: tiến trình có thể
dừng, khởi động lại hay chạy trong container khác mà kết quả không đổi.

Không có thông tin tương lai nào được dùng: feature của ngày T chỉ chứa dữ liệu đến T−1, model chỉ train trên
dữ liệu trước ngày quyết định. Ngày được điền (không có trong dữ liệu gốc) không được dùng làm nhãn khi train
và không được chấm điểm.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from random import random

import mlflow
import numpy as np
import pandas as pd
import yaml
from mlflow import MlflowClient
from mlflow.entities import Metric, MlflowExperimentLocation, Param, RunTag

from .. import development, sources
from ..artifacts import configuration
from ..backtest import rolling_origin_quantiles
from ..features import build_features
from ..models import quantile_model_spec
from ..pipeline import _resolve_config, _series_frame, source_identity
from ..privacy import check_output_dir, check_store_url, check_tracking_uri, is_private
from ..reliability import said, whole_bags
from ..run_tags import HIDDEN, VERSION
from ..tracking import (
    FINISHED,
    algorithm,
    model_name,
    production_experiment_name,
    publish_gates,
    publish_version_days,
    trace_gaps,
    describe_trace,
    trace_work,
)
from ..validate import DataValidationError, validate
from . import baseline, calibration, database, design, evidence, outlook, received, records
from .candidates import validate_candidate
from .lineage import Decisions, service_periods
from .monitor import PSI, evaluate_rules, psi
from .registry import Registry
from .scoring import QuantileScore
from .store import Store, _now, issued_late, night_committed, reported_days


@dataclass
class Context:
    ops: dict
    pcfg: dict
    scorer: QuantileScore
    quantiles: list[float]
    target: str  # tên chuỗi được dự báo
    total: pd.Series  # số thực tế của chuỗi đó theo ngày (ngày thiếu đã được điền)
    imputed: set  # ngày được điền: không train, không chấm điểm
    frame: pd.DataFrame
    store: Store
    registry: Registry
    defer_outcomes: bool = False
    study_protocol: bool = False  # run_policy_study reproduces the checks before G8
    # HEAD đầy đủ, cờ dirty, SHA-256 của code, của cấu hình và của dữ liệu; ghi vào mọi lần train và gate.
    identity: dict | None = None
    save_bundles: bool = True  # False: chỉ ghi tham số và điểm, không ghi tệp có số liệu theo ngày
    inference_trace_destination: MlflowExperimentLocation | None = None
    # Dòng nguồn như đã nhận (ngày, nhu cầu, cột ngoại sinh đang dùng), chưa điền ngày thiếu.
    source_rows: pd.DataFrame | None = None
    flow_run_id: str | None = None  # lượt chạy Prefect của đêm này, do task `night` gán
    data: sources.SourceData | None = None  # dữ liệu như đã đọc, để kéo dài lịch khi ngày mới nhất chưa đến
    data_version: dict | None = None  # phiên bản DVC của tệp dữ liệu đêm này (received.add_version)
    config_file: str | None = None  # tên tệp cấu hình vận hành, cho thẻ config_id
    attempt: tuple | None = None  # lần chạy đang ghi trong night_runs (store.night_started), do task `night` gán


IMPUTE_RULE = "same weekday last week, else previous day"  # pipeline._series_frame
NIGHT_STEPS = ("ingest", "score", "alerts", "gate_train", "forecast", "write")
night_log = logging.getLogger("bloodcast.night")


class StepTimer:
    """Real seconds spent in each step of a night. Calling it with a name ends the current step and starts that one;
    each finished step is one JSON log line. Loading the data and committing are outside these steps."""

    def __init__(self, night):
        self.night, self.seconds = str(night), dict.fromkeys(NIGHT_STEPS, 0.0)
        self.step, self.since = None, 0.0

    def __call__(self, step: str | None) -> None:
        now = time.perf_counter()
        if self.step is not None:
            spent = now - self.since
            self.seconds[self.step] = round(self.seconds[self.step] + spent, 6)
            night_log.info(json.dumps({"night": self.night, "step": self.step, "seconds": round(spent, 6)}))
        self.step, self.since = step, now


def _source_rows(data, target: str, exogenous: list[str]) -> pd.DataFrame:
    """The rows of the source for this series, one per listed day, before any missing day is filled."""
    rows = data.demand[data.demand["series"] == target].set_index("date")[["y"]].dropna().sort_index()
    return rows.join(data.exog[exogenous]) if exogenous else rows


def _night_inputs(ctx: Context, T, y_day) -> dict:
    """What this night knew: every source row before T, and what became of the day just received."""
    if ctx.source_rows is None:
        return {}
    seen = ctx.source_rows.loc[ctx.source_rows.index < T]
    listed = y_day in seen.index
    text = "".join(
        ",".join([str(day.date()), *(f"{float(v):.17g}" for v in values)]) + "\n"
        for day, *values in seen.itertuples()
    )
    return {
        "rows_seen": len(seen),
        "rows_new": int((seen.index >= y_day).sum()),
        "observed_date": str(y_day.date()),
        "observed_value": float(seen.at[y_day, "y"]) if listed else None,
        "data_seen_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "imputed": int(not listed),
        "imputed_value": None if listed else float(ctx.total[y_day]),
        "impute_rule": None if listed else IMPUTE_RULE,
        "impute_reason": None if listed else "missing in source",
    }


def _demand_frame(data, target: str, features: dict, through=None):
    """Demand by day with missing days filled, the days not to train on or score, and the features of every day up to
    the day after the last one. `through`: extend to this day although the source does not have it yet."""
    total, imputed = _series_frame(data, target, through)
    # Tomorrow has predictors but no label. Keep it out of observed and imputed demand.
    history = total.copy()
    history.loc[total.index[-1] + pd.Timedelta(days=1)] = np.nan
    return total, set(imputed) | set(data.unscored), build_features(history, data.exog, features)


def _wait_no_longer(ctx: Context, T) -> None:
    """The latest days have not arrived: treat them like any other missing day, within the allowed number."""
    yesterday = T - pd.Timedelta(days=1)
    try:
        validate(ctx.data, [ctx.target], received.allowed_gaps(ctx.ops, ctx.pcfg), through=yesterday,
                 exog_used=bool(ctx.pcfg["features"].get("exogenous")), exog_filled=bool(ctx.ops.get("policy")))
    except DataValidationError as exc:
        raise DataValidationError(f"Đêm {T.date()}: {exc}") from exc
    ctx.total, ctx.imputed, ctx.frame = _demand_frame(ctx.data, ctx.target, ctx.pcfg["features"], yesterday)
    ctx.scorer.actual = ctx.total


def refresh_incidents(incidents, fired, checked, observed_date) -> list[dict]:
    """Retain the original start through severity changes and unchecked PSI days."""
    first = {a["rule"]: a["first_seen"] for a in incidents}
    return [a for a in incidents if a["rule"] not in checked] + [
        {
            **{k: a[k] for k in ("rule", "level", "value", "threshold")},
            "first_seen": first.get(a["rule"], str(observed_date)),
            "last_checked": str(observed_date),
        }
        for a in fired
    ]


def publish_aliases(ctx: Context) -> None:
    """Retry only committed changes. Alias writes are safe to repeat after a crash."""
    state = ctx.store.get_state()
    if not state.get("aliases_pending"):
        return
    try:
        ctx.registry.set_alias("champion", state["champion"])
        if state["challenger"]:
            ctx.registry.set_alias("challenger", state["challenger"])
        else:
            ctx.registry.delete_alias("challenger")
    except (mlflow.exceptions.MlflowException, OSError):
        logging.getLogger(__name__).exception(
            "MLflow alias sync pending, SQLite committed"
        )
        return
    ctx.store.set_state({"aliases_pending": False})
    ctx.store.commit()


def sync_run_outcomes(ctx: Context, versions, lineage: Decisions | None = None) -> None:
    """Publish dated evidence from committed observations, including partial shadows.

    `live_*` covers service only. `trial_*` keeps matched trial scores even after promotion. `nights_served` counts what was forecast, `nights_with_real_number` what could be scored. What the trial decided
    stands on the run of the decision (ops/decisions.py).
    """
    if ctx.store.conn.in_transaction:
        raise RuntimeError("Cannot publish uncommitted outcomes")
    state = ctx.store.get_state()
    client = ctx.registry.client
    runs = state.get("runs", {})
    public, periods = evidence.public(ctx), service_periods(ctx.store)
    for version in versions:
        run_id = runs.get(version, {}).get("run_id")
        lost = next((a["run_id"] for a in state.get("abandoned_versions", []) if a["version"] == version), None)
        if not run_id and lost:
            run_id = lost
        if not run_id:
            # Older stores predate the persisted run mapping.
            run_id = client.get_model_version(ctx.registry.name, version).run_id
        if not run_id:
            raise ValueError(f"No MLflow run for {ctx.registry.name} v{version}")

        tags, metrics = {}, {}
        # Counts and errors are of the same days: also those whose value came late, none that was withdrawn. A late day has no
        # pinball score and no coverage.
        served, mine = [r for r in reported_days(ctx.store) if r["model_version"] == version], [p for p in periods if p["version"] == version]
        if mine:
            tags.update(served_from=mine[0]["from"], served_to=mine[-1]["to"])
            metrics.update(nights_served=sum(p["nights"] for p in mine), nights_with_real_number=len(served))
        if served:
            metrics["live_mae"] = np.mean([r["abs_error"] for r in served])
            if on_time := [r for r in served if r["score"] is not None]:
                metrics.update({
                    "live_pinball": np.mean([r["score"] for r in on_time]),
                    records.coverage_key(ctx): np.mean([r["covered"] if r["served_covered"] is None else r["served_covered"] for r in on_time])})

        active = version == state.get("challenger")
        decisions = ctx.store.query(
            """SELECT date, event, details FROM model_events
               WHERE model_version=? AND event IN ('promote','reject','shadow_abort','refit_invalid','refit_blocked') ORDER BY rowid DESC LIMIT 1""",
            (version,),
        )
        decision = decisions[0] if decisions else {}
        detail = json.loads(decision.get("details", "{}"))
        days = None
        if active:
            days = [tuple(pair) for pair in state["shadow_scores"]]
        elif not mine and not decision and version != state["champion"]:  # refitted during its shadow
            days = [(r["champion_pinball"], r["challenger_pinball"]) for r in _matched_days(ctx, version)]
        if days is not None:
            metrics["trial_nights_with_real_number"] = len(days)
            if days:
                metrics["trial_champion_pinball"], metrics["trial_pinball"] = np.mean(days, axis=0)
        elif detail.get("shadow_days"):
            metrics.update(trial_nights_with_real_number=detail["shadow_days"], trial_pinball=detail["challenger_pinball"],
                           trial_champion_pinball=detail["champion_pinball"])

        if active:
            status = records.ON_TRIAL
        elif version == state["champion"]:
            status = records.IN_SERVICE
        else:  # after a rollback the version that was taken out is `replaced`; the run of that decision says by whom and why
            refused = decision.get("event") in ("reject", "shadow_abort", "refit_invalid", "refit_blocked")
            status = records.REJECTED if refused or (lost and not mine) else records.REPLACED
        if public:
            tags |= records.describe_version(ctx, version, run_id, status, metrics, {**detail, **decision})
        else:  # no text and no number about private data, but the list says which version served when
            records.tag_private(ctx, version, run_id, status)
        said, reason = (lineage := lineage or Decisions(ctx.store)).of_version.get(version, ""), lineage.reason.get(version, "")
        tags |= {"decision_id": said or "none", "outcome": status}
        if reason:
            tags["mlflow.runName"] = records.run_name(lineage.trained_on[version], version, records.why(reason))
        # With a policy the averages are a line over the year: step = operating day since the first one, time = its date.
        # An older store can go back to an earlier day with the same runs, where the highest step would show a value that no
        # longer holds: step zero keeps the latest one. Its line by day is in the daily evidence.
        now, step = time.time_ns() // 1_000_000, 0
        if ctx.ops.get("policy"):
            today = pd.Timestamp(state["last_run_day"] or state["ops_start"])
            now, step = int(today.timestamp() * 1000), (today - pd.Timestamp(state["ops_start"])).days
        client.log_batch(
            run_id,
            metrics=[Metric(k, float(v), now, step) for k, v in metrics.items()],
            tags=[RunTag(k, str(v)) for k, v in tags.items()],
        )


def _unmentioned(ctx: Context, state: dict) -> list[str]:
    """Versions that never were in use or in shadow, so that no state names them: a refit that was refused, whose
    decision MLflow does not have yet, and the fits of nights that were lost."""
    if not evidence.public(ctx):
        return []
    refused = ctx.store.query("SELECT model_version FROM model_events WHERE event IN ('refit_invalid', 'refit_blocked') AND rowid > ?", (state.get("last_policy_row", 0),))
    return [r["model_version"] for r in refused] + [a["version"] for a in state.get("abandoned_versions", [])]


def _matched_days(ctx: Context, version: str | None = None) -> list[dict]:
    """Days with a real value that both the champion and a shadow model had forecast, with both scores."""
    rows = ctx.store.query(
        f"""SELECT c.model_version, c.target_date AS date, m.actual,
                   m.lower AS champion_lower, m.forecast AS champion_forecast, m.upper AS champion_upper,
                   m.score AS champion_pinball,
                   c.lower AS challenger_lower, c.forecast AS challenger_forecast, c.upper AS challenger_upper
            FROM forecasts c JOIN monitoring m ON c.target_date = m.date
            WHERE c.role = 'challenger' AND m.actual IS NOT NULL {"AND c.model_version = ?" if version else ""}
            ORDER BY c.target_date""",
        (version,) if version else (),
    )
    for r in rows:
        r["challenger_pinball"] = ctx.scorer.day(
            [r["challenger_lower"], r["challenger_forecast"], r["challenger_upper"]], pd.Timestamp(r["date"])
        )
    return rows


def _publish_production(ctx: Context, state: dict, production: str, lineage: Decisions) -> None:
    """Production role: the daily scores of every version in service. Checks and trials are on the runs of evaluations and decisions."""
    from . import shadow

    client, period_of = ctx.registry.client, {}
    for p in service_periods(ctx.store):
        for d in pd.date_range(p["from"], p["to"]):
            period_of[str(d.date())] = (p["from"], p["to"], p["current"])
    offsets = {
        r["forecast_date"]: json.loads(r["calibration"] or "{}").get("champion", {}).get("q")
        for r in ctx.store.query("SELECT forecast_date, calibration FROM night_details")
    }
    # The night that scored a day also reviewed its alerts; PSI belongs to the day it was measured on.
    alerts, psi_days = {}, {}
    for r in ctx.store.query("SELECT * FROM incident_history"):
        scored = str((pd.Timestamp(r["forecast_date"]) - pd.Timedelta(days=1)).date())
        alerts[scored] = len(json.loads(r["incidents"] or "[]"))
        if r["psi_demand"] is not None and r["psi_checked_date"]:
            psi_days[r["psi_checked_date"]] = r["psi_demand"]
    simple = shadow.simple_scores(ctx.store, state["quantiles"])
    days = [
        {
            "version": r["model_version"], "period": period_of[r["date"]], "date": r["date"], "pinball": r["score"],
            "abs_error": r["abs_error"], "covered": r["covered"], "served_covered": r["served_covered"],
            "psi": psi_days.get(r["date"]), "open_alerts": alerts.get(r["date"]),
            "calibration_offset": offsets.get(r["date"]), "average_pinball": simple.get(r["date"]),
        }
        for r in ctx.store.query("SELECT * FROM monitoring WHERE actual IS NOT NULL AND score IS NOT NULL") if r["date"] in period_of
    ]

    def about(version, period):
        first, last, _ = period
        md5 = next((r["dvc_md5"] for r in ctx.store.query("SELECT dvc_md5 FROM data_versions WHERE forecast_date = ?", (first,))), None)
        trained = records._training(ctx, version)
        kind = algorithm(trained.get("model_kind") or ctx.ops["model"]["kind"], trained.get("model"))
        return (records.labels(ctx, "monitoring", first, trigger=records.trigger(lineage.reason.get(version, "")), decision=lineage.of_version.get(version, "")),
                records.fixed(ctx, first), records.inputs(ctx, md5, "monitoring"), model_name(kind))

    publish_version_days(client, state, days, production=production, about=about)


def _publish_nights(ctx: Context, lineage: Decisions) -> None:
    """One MLflow run per night: the data it used and, for public data, the forecast it made. Hospital values stay in
    the private store and its recipe. A night that MLflow missed is published by the next one."""
    client, home = ctx.registry.client, received.folder(ctx.store.path)
    for row in ctx.store.query("SELECT * FROM data_versions WHERE mlflow_run_id IS NULL ORDER BY forecast_date"):
        digest = received.write_recipe(home, row["recipe"])
        recipe = json.loads(row["recipe"])
        exp = evidence.auxiliary_experiment(ctx, "nights")
        # The time of the night tells this run from the same night of an earlier history (reset, same inputs).
        key = f"{digest}@{row['recorded_at']}"
        if ctx.store.get_state().get("nights_experiment") != exp:
            ctx.store.set_state({"nights_experiment": exp})  # the operations board links a night to its run
        found = client.search_runs([exp], f"tags.`{HIDDEN}night_key` = '{key}' AND {FINISHED}", max_results=1)
        if found:
            run_id = found[0].info.run_id
        else:
            tags, inputs = records.night(ctx, row, recipe) if evidence.public(ctx) else ({}, [])
            version, day = recipe["models"]["champion"]["version"], row["forecast_date"]
            run_id = client.create_run(exp, run_name=records.run_name(day, version, "forecast issued"), tags={
                **records.labels(ctx, "night", day, trigger="schedule", outcome="forecast issued", decision=lineage.of_version.get(version, "")),
                HIDDEN + "night_key": key, **({development.TAG: row["evidence"]} if row["evidence"] else {}),
                "mlflow.note.content": "Một đêm: phiên bản dữ liệu đã dùng và dự báo đã đưa ra. Làm lại đêm này: `tools/restore_night.py`.", **tags,
            }).info.run_id
            params = {
                **records.fixed(ctx, day), **recipe["identity"], "data_sha256": row["file_sha256"], "data_dvc_md5": row["dvc_md5"],
                "store_name": ctx.ops["store_name"], "data_row_count": row["row_count"], "night_recipe_sha256": digest,
                **{k: ",".join(json.loads(row[k])) or "(none)" for k in ("late_days", "changed_days", "removed_days")},
                "observed_day_missing": recipe["observed_day_missing"],
                **({"trial_version": records.shown_version(trial["version"])} if (trial := recipe["models"].get("challenger")) else {}),
            }
            values = recipe["forecasts"] if evidence.public(ctx) else {}
            now = time.time_ns() // 1_000_000
            client.log_batch(  # rounded for a reader; forecast.json and the recipe of the night hold every digit
                run_id, params=[Param(k, str(v)[:6000]) for k, v in params.items()],
                metrics=[*(Metric(f"{role}_{k}", v, now, 0) for role, f in values.items() for k, v in records.rounded(f).items()),
                         *([Metric(VERSION, int(version), now, 0)] if str(version).isdigit() else [])],
            )
            if values:
                client.log_dict(run_id, values, "forecast.json")
                for r in ctx.store.query("SELECT trace_id FROM forecasts WHERE target_date = ? AND trace_id IS NOT NULL", (day,)):
                    with suppress(mlflow.exceptions.MlflowException):  # a trace that was not kept
                        client.set_trace_tag(r["trace_id"], "night_run", run_id)
            if inputs:
                client.log_inputs(run_id, inputs)
            client.set_terminated(run_id)
        ctx.store.conn.execute(
            "UPDATE data_versions SET mlflow_run_id = ? WHERE forecast_date = ?", (run_id, row["forecast_date"]))


def flush_run_outcomes(ctx: Context, *, strict=False) -> None:
    """Batch replay writes and retry missed updates after a tracking outage."""
    try:
        state = ctx.store.get_state()
        pending = state.get("outcomes_pending", [])
        retired = state.get("retired_runs_pending", [])
        if pending or retired:
            for run_id in retired:
                ctx.registry.client.set_tag(run_id, "outcome", records.REPLACED)
            lineage = Decisions(ctx.store)
            sync_run_outcomes(ctx, sorted({*pending, *_unmentioned(ctx, state)}), lineage)
            # Only the two public demo stores share the gate experiment.
            production = production_experiment_name(ctx.ops) if ctx.ops.get("tracking_role") == "production" else None
            if ctx.save_bundles:
                gates = ctx.store.query(
                    """SELECT e.rowid, e.date, e.event, e.details, a.files FROM model_events e
                       LEFT JOIN gate_evidence a ON e.rowid = a.event_row
                       WHERE e.rowid > ? AND e.event IN ('gate_pass','gate_fail') ORDER BY e.rowid""",
                    (state.get("last_gate_row", 0),),
                )
                if gates:
                    if ctx.ops.get("tracking_role") == "development" and evidence.public(ctx):
                        publish_gates(ctx.registry.client, "dev", state, gates, files=evidence.gate_files, identity=ctx.identity)
                    evidence.publish_gate_attempts(ctx, gates, lineage)
                    ctx.store.conn.execute("DELETE FROM gate_evidence WHERE event_row <= ?", (gates[-1]["rowid"],))
                    ctx.store.set_state({"last_gate_row": gates[-1]["rowid"]})
            if production and evidence.public(ctx):
                _publish_production(ctx, state, production, lineage)
            _publish_nights(ctx, lineage)
            from . import decisions, explained

            runs = decisions.publish(ctx)
            if ctx.ops.get("policy"):
                from . import policies

                policies.publish(ctx, lineage, runs)
            records.label_experiments(ctx)
            explained.complete_runs(ctx)
            ctx.store.set_state({"outcomes_pending": [], "retired_runs_pending": []})
            ctx.store.commit()
    except Exception:
        if strict:
            raise
        logging.getLogger(__name__).exception("MLflow outcomes pending, SQLite committed")
        # What was noted down so far did reach MLflow. Left open, the transaction would keep the write lock, and the night
        # that comes next could not log its start.
        with suppress(sqlite3.Error):
            ctx.store.commit()


def _commit(ctx: Context, aliases_changed: bool, previous=()) -> None:
    state = ctx.store.get_state()
    pending = set(state.get("outcomes_pending", []))
    pending.update(v for v in (*previous, state["champion"], state["challenger"]) if v)
    ctx.store.set_state({"outcomes_pending": sorted(pending)})
    from . import decisions, explained

    explained.remember(ctx, state["last_run_day"] or state["ops_start"])
    if development.enabled():  # never removed: only a reset store can become evidence
        ctx.store.set_state({"evidence": development.MARK})
    if aliases_changed:
        ctx.store.set_state({"aliases_pending": True})
    ctx.store.commit()
    decisions.refresh(ctx)
    if aliases_changed:
        publish_aliases(ctx)
    if ctx.ops.get("horizons"):
        from . import longer

        longer.publish_aliases(ctx)
    if not ctx.defer_outcomes:
        flush_run_outcomes(ctx)


def _refuse_to_empty(place: str) -> None:
    """A study or a bootstrap started where BLOODCAST_STORE_URL is set must not remove the history of the deployment."""
    if not database.exists(place):
        return
    store = Store(place, readonly=True)
    try:
        if store.get_state():
            raise RuntimeError(
                "The PostgreSQL store already has a history and is not emptied. For a study unset BLOODCAST_STORE_URL; to "
                "replace the history use `python -m bloodcast.cloud load ADDRESS --replace`, which saves it first.")
    finally:
        store.conn.close()


def load_context(
    config_path: str,
    reset: bool = False,
    store_path: str | Path | None = None,
    *,
    sync_aliases: bool = True,
    source_path: str | Path | None = None,
) -> Context:
    """Đọc cấu hình và dữ liệu. `reset=True` xóa kho vận hành và registered model để bắt đầu từ đầu.
    `source_path`: đọc tệp này thay cho tệp trong cấu hình (tệp đã nhận đến đêm nay, xem ops/received.py)."""
    ops = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    records.check(ops)
    if ops.get("policy"):
        from . import policies

        policies.check(ops)
    if ops.get("horizons"):
        from . import longer

        longer.check(ops)
    pcfg = _resolve_config(
        yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
    )
    received.limit_rows(ops, pcfg["source"])
    if "multi_horizon" in ops and (
        not isinstance(ops["multi_horizon"], bool) or not ops.get("policy")
        or pcfg["source"]["name"] != "zenodo_platelet" or ops["target_series"] != "platelet_total"
    ):
        raise ValueError("multi_horizon requires a boolean and the public platelet_total policy")
    if "feature_drift" in ops and (
        ops["feature_drift"] not in ("observe", "trial") or not ops.get("daily_feed")
        or not ops.get("policy") or pcfg["source"]["name"] != "zenodo_platelet"
        or pcfg["features"].get("same_day_exogenous")
    ):
        raise ValueError("feature_drift needs observe or trial, a Zenodo daily_feed policy and lagged weather")
    if ops.get("policy"):
        policies.check_features(ops, pcfg)
    if source_path is not None:
        pcfg["source"]["path"] = str(source_path)

    quantiles = [float(q) for q in ops["quantiles"]]
    if len(quantiles) != 3 or quantiles != sorted(quantiles):
        raise ValueError(
            "quantiles phải là 3 phân vị tăng dần: [cận dưới, dự báo chính, cận trên]"
        )

    db = Path(store_path) if store_path else database.configured(ops)
    if database.is_postgres(db):
        check_store_url(db, pcfg["source"], config_path, ops["pipeline_config"])
        if reset:
            _refuse_to_empty(db)
    else:
        check_output_dir(
            db.resolve().parent, pcfg["source"], config_path, ops["pipeline_config"]
        )
    if not reset:
        design.check(db, ops)  # before anything is made in MLflow
    # Trong Docker Compose, biến môi trường trỏ tới MLflow server và volume của kho vận hành.
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", ops["mlflow_tracking_uri"])
    configs = (config_path, ops["pipeline_config"])
    check_tracking_uri(tracking_uri, pcfg["source"], *configs)
    data = sources.load(pcfg["source"])
    target = ops["target_series"]
    validate(data, [target], received.allowed_gaps(ops, pcfg),
             exog_used=bool(pcfg["features"].get("exogenous")), exog_filled=bool(ops.get("policy")))
    # Feature của ngày T chỉ dùng dữ liệu trước T, nên tính một lần cho cả chuỗi là tương đương
    # với tính lại mỗi đêm (đã kiểm chứng bằng tests/test_features.py).
    total, imputed, frame = _demand_frame(data, target, pcfg["features"])

    mlflow.set_tracking_uri(tracking_uri)
    save_bundles = evidence.training_experiment(
        ops["experiment"], is_private(pcfg["source"], *configs), records.experiment_name(ops, "evaluations")
    )
    model_name = ops["registered_model"]
    if reset:
        try:
            MlflowClient().delete_registered_model(
                model_name
            )  # bắt đầu từ registry trống
        except Exception:
            pass

    store = Store(db, reset=reset)
    scorer = QuantileScore(
        total, quantiles, ops.get("display", {}).get("unit", "đơn vị")
    )

    ctx = Context(
        ops,
        pcfg,
        scorer,
        quantiles,
        target,
        total,
        imputed,
        frame,
        store,
        Registry(model_name),
        source_rows=_source_rows(data, target, pcfg["features"].get("exogenous") or []),
        save_bundles=save_bundles,
        identity=source_identity(
            config_path, ops["pipeline_config"], data=pcfg["source"]["path"]
        ),
        data=data,
        config_file=Path(config_path).name,
    )
    if os.getenv("BLOODCAST_TRACE_PUBLIC") == "1" and evidence.public(ctx):
        ctx.registry.trace_enabled = True
        try:
            ctx.inference_trace_destination = MlflowExperimentLocation(
                experiment_id=evidence.auxiliary_experiment(ctx, "inference")
            )
        except (mlflow.exceptions.MlflowException, OSError):  # each night then reports its missing traces
            logging.getLogger(__name__).warning("Forecast traces have no destination on MLflow", exc_info=True)
    from . import starting

    starting.recall(ops, store.get_state())
    if sync_aliases:
        publish_aliases(ctx)
        flush_run_outcomes(ctx)
    return ctx


def model_spec(ctx: Context, model_cfg: dict | None = None) -> dict:
    """Spec thống nhất cho mọi model phân vị trong vòng lặp vận hành."""
    spec = model_cfg or ctx.ops["model"]
    if "status" in spec:
        validate_candidate(spec, ctx.frame.columns)
    return quantile_model_spec({k: v for k, v in spec.items() if k != "learns_from"}, ctx.quantiles)  # that one is about the days, not the model


def _backtest(
    ctx: Context,
    hist: pd.DataFrame,
    start,
    refit_days: int,
    end=None,
    model_cfg: dict | None = None,
    *, capture=None,
) -> pd.DataFrame:
    """Backtest rolling-origin cho cả bộ phân vị (độc lập loại model), bỏ ngày được điền; kèm cột y_true."""
    out = rolling_origin_quantiles(
        hist,
        model_spec(ctx, model_cfg),
        str(pd.Timestamp(start).date()),
        refit_days,
        None if end is None else str(pd.Timestamp(end).date()),
        exclude_train=ctx.imputed,
        capture=capture,
        finetune=((ctx.ops.get("policy") or {}).get("finetune") or {}).get((model_cfg or ctx.ops["model"]).get("name")),
        window=training_window(ctx.ops, (model_cfg or ctx.ops["model"]).get("learns_from")),
    )
    return out[~out.index.isin(list(ctx.imputed))]


def _coverage(ctx: Context, preds: pd.DataFrame) -> float:
    y = ctx.total.reindex(preds.index)
    return float(
        np.mean((preds[ctx.quantiles[0]] <= y) & (y <= preds[ctx.quantiles[-1]]))
    )


def memories(ops: dict) -> list:
    """What `policy.training_window` lets a model learn from: `all` or a number of days. `{any_of: [all, 365], changes_after: 84}` names
    several. Then each step that trains tries them, and a version keeps the one it was made with as `learns_from`."""
    window = (ops.get("policy") or {}).get("training_window", "all")
    return window["any_of"] if isinstance(window, dict) else [window]


def memory_choice(ops: dict, now) -> dict | None:
    """What an update has to know when there is a choice, or None. `now`: the memory in use. `after`: on how many periods another one has
    to be better before it is taken, None if the first choice is kept for good."""
    window = (ops.get("policy") or {}).get("training_window", "all")
    if not isinstance(window, dict):
        return None
    after = None if window["changes_after"] == "never" else window["changes_after"]
    return {"now": now, "any_of": [now] if after is None else window["any_of"], "after": after}


def training_window(ops: dict, learns_from=None) -> int | None:
    """How many of the last days a model learns from. None: all of them. Without `learns_from`, the longest that the configuration allows."""
    given = memories(ops) if learns_from is None else [learns_from]
    return None if "all" in given else max(given)


def _train(ctx: Context, before, learns_from=None) -> pd.DataFrame:
    """Dữ liệu train: các ngày trước `before` có y, không phải ngày được điền; toàn bộ, hoặc chỉ số ngày gần nhất của `training_window`."""
    f, before = ctx.frame, pd.Timestamp(before)
    keep = (f.index < before) & ~f.index.isin(list(ctx.imputed))
    if window := training_window(ctx.ops, learns_from):
        keep &= f.index >= before - pd.Timedelta(days=window)
    return f[keep].dropna(subset=["y"])


def _abandoned_before(ctx: Context, version: str) -> list[dict]:
    """Versions between the last one this history knows and `version`: an attempt registered them on MLflow, then
    failed, so its night was rolled back here. They stay on MLflow and are listed so the gap can be explained."""
    state = ctx.store.get_state()
    abandoned = state.get("abandoned_versions", [])
    known = {
        *(r["model_version"] for r in ctx.store.query("SELECT model_version FROM model_events WHERE event='train'")),
        *state.get("runs", {}),
        *(a["version"] for a in abandoned),
    }
    known = {int(v) for v in known if str(v).isdigit()}
    if not known or not version.isdigit():
        return abandoned
    client = ctx.registry.client
    for number in range(max(known) + 1, int(version)):
        try:
            left = client.get_model_version(ctx.registry.name, str(number))
            run = client.get_run(left.run_id).data
            as_of = run.params.get("day") or run.tags.get("decision_date") or run.params.get("as_of")
        except mlflow.exceptions.MlflowException as exc:
            if exc.error_code != "RESOURCE_DOES_NOT_EXIST":
                raise
            continue  # nothing on MLflow to point at: the gap stays unexplained and verification says so
        abandoned = [*abandoned, {"version": str(number), "run_id": left.run_id, "as_of": as_of}]
    return abandoned


def _data_tag(ctx: Context) -> dict:
    """The DVC version of the data this night uses, when it has one."""
    return {"data_dvc_md5": ctx.data_version["dvc_md5"]} if ctx.data_version else {}


def _identity_tags(ctx: Context) -> dict:
    """Code, configuration and data that a version comes from."""
    return {
        **(ctx.identity or {}),
        **_data_tag(ctx),
    }


def _remember_version(ctx: Context, version: str) -> None:
    if abandoned := _abandoned_before(ctx, version):
        ctx.store.set_state({"abandoned_versions": abandoned})
    metadata = ctx.registry.run_metadata.get(version)
    if metadata:
        runs = ctx.store.get_state().get("runs", {})
        ctx.store.set_state({"runs": {**runs, version: metadata}})


def _register_evaluated(
    ctx, day, spec, reason, preds, score, champion_score=None, served=None, files=None,
    champion_version=None,
):
    """Log the rolling backtest that justified fitting this version, never in-sample scores."""
    actual = ctx.total.reindex(preds.index)
    if (
        preds.empty
        or not np.isfinite(actual).all()
        or not np.isfinite(preds).all().all()
    ):
        raise ValueError("Missing or invalid backtest observations")
    key = ctx.scorer.key
    metrics = {
        "backtest_days": len(preds),
        f"backtest_{key}": score,
        "backtest_mae": float((preds[ctx.quantiles[1]] - actual).abs().mean()),
        "backtest_raw_coverage": _coverage(ctx, preds),
    }
    if champion_score is not None:
        metrics[f"gate_champion_{key}"] = champion_score
    if served is not None:
        metrics["backtest_served_coverage"] = served
    gate_id = (
        json.loads(files["gate-id.json"]) if files and "gate-id.json" in files else None
    )
    train = _train(ctx, day, ctx.ops["model"].get("learns_from") if reason == "initial" else None)
    version = ctx.registry.train_and_register(
        train,
        spec,
        day.date(),
        {
            "reason": reason,
            **({"gate_id": gate_id} if gate_id else {}),
            **({"champion_version": champion_version} if champion_version else {}),
            **_identity_tags(ctx),
            **evidence.fit_params(ctx, day, train),
            "evaluation": "initial_validation"
            if champion_score is None
            else "quality_gate",
            "evaluation_start": str(preds.index.min().date()),
            "evaluation_end": str(preds.index.max().date()),
        },
        metrics,
        files,
        datasets=[records.dataset(ctx, ctx.data, records.data_version(ctx), context, first, last) for context, first, last in (
            ("training", train.index[0], train.index[-1]), ("validation", preds.index.min(), preds.index.max()))] if evidence.public(ctx) else (),
        labels=records.labels(ctx, "training", day.date(), trigger=records.trigger(reason), outcome="registered"),
    )
    _remember_version(ctx, version)
    return version


THRESHOLD_STATS = {
    "validation_max": lambda s: float(s.max()),
    "validation_p95": lambda s: float(s.quantile(0.95)),
}


def _rule_thresholds(
    ctx: Context, preds: pd.DataFrame, y: np.ndarray, ref_score: float, ref_cov: float
) -> dict:
    """Ngưỡng score_ratio_warning / coverage_drop ghi là "validation_max" hoặc "validation_p95" trong cấu hình:
    đo từ dao động của trung bình cửa sổ giám sát trong năm validation (lúc model được coi là bình thường),
    giống giới hạn kiểm soát trong kiểm soát quá trình bằng thống kê. Giá trị số thì giữ nguyên."""
    rules, w = ctx.ops["monitoring"]["rules"], ctx.ops["monitoring"]["window_days"]
    day_score = pd.Series(
        ctx.scorer._loss(y, preds.to_numpy(dtype=float)), index=preds.index
    )
    day_cov = pd.Series(
        ((preds.iloc[:, 0] <= y) & (y <= preds.iloc[:, -1])).astype(float).to_numpy(),
        index=preds.index,
    )

    ratio = (day_score.rolling(w).mean() / ref_score).dropna()
    drop = (ref_cov - day_cov.rolling(w).mean()).dropna()
    series = {
        "score_ratio_warning": ratio,
        "score_ratio_critical": ratio,
        "coverage_drop": drop,
        "coverage_drop_critical": drop,
    }

    out = {}
    for key, s in series.items():
        v = rules.get(key)
        if v is not None:
            out[key] = THRESHOLD_STATS[v](s) if isinstance(v, str) else float(v)
    return out


def bootstrap(ctx: Context, start) -> pd.DataFrame:
    """Trước khi vận hành: đo mức tham chiếu trên năm validation, train champion đầu tiên.

    Mức tham chiếu (điểm, độ phủ của khoảng dự báo) là kết quả backtest của chính cấu hình model này trên năm
    validation, ngay trước khi vận hành. Quy tắc giám sát so với mức này, không so với một con số đặt tay:
    "model đang tệ hơn lúc được kiểm tra trước khi đưa vào dùng".
    """
    if ctx.store.get_state():
        raise RuntimeError(
            "Kho vận hành đã có trạng thái; dùng reset=True để bắt đầu lại."
        )

    start = pd.Timestamp(start)
    policy = ctx.ops.get("policy")
    if policy:
        from . import policies

        policies.check(ctx.ops, start)
    if start > ctx.frame.index[-1]:  # the days right before operation have no number: missing days like any other
        _wait_no_longer(ctx, start)
    if policy and (policy.get("starting_model") or ctx.ops.get("horizons")):
        from . import starting

        starting.choose(ctx, start)
    retraining = policy or ctx.ops["retraining"]
    iv = ctx.ops["initial_validation"]
    began = time.perf_counter()
    val, files = evidence.evaluate(
        ctx, _backtest,
        ctx.frame[ctx.frame.index < start],
        iv["start"],
        iv.get("refit_every_days", 30),
        iv["end"],
        phase="initial_validation", day=start.date(),
    )
    warm_up_seconds = time.perf_counter() - began
    preds = val[ctx.quantiles]

    summary = pd.DataFrame(
        [
            {
                "start": iv["start"],
                "end": iv["end"],
                "days": len(val),
                f"{ctx.scorer.key}_per_day": ctx.scorer.period(preds),
                "coverage": _coverage(ctx, preds),
                "nominal_coverage": round(ctx.quantiles[-1] - ctx.quantiles[0], 4),
                "mae_point": float(
                    np.mean(np.abs(preds[ctx.quantiles[1]] - val["y_true"]))
                ),
            }
        ]
    )

    share = {}  # with a life cycle an error counts as a share of the usual level of demand, and what is high is measured here
    if policy and policy.get("life_cycle") or policy and policy.get("level"):
        from . import lifecycle

        level = ctx.frame[f"level_{ctx.pcfg['features']['level_window']}"].reindex(preds.index)
        errors = pd.Series(ctx.scorer._loss(val["y_true"].to_numpy(dtype=float), preds.to_numpy(dtype=float)), preds.index) / level
        share = {"reference_error": float(errors.mean()), "error_limit": lifecycle.limit(errors, ctx.ops["monitoring"]["window_days"])}
    thresholds = _rule_thresholds(
        ctx,
        preds,
        val["y_true"].to_numpy(dtype=float),
        float(summary.loc[0, f"{ctx.scorer.key}_per_day"]),
        float(summary.loc[0, "coverage"]),
    )
    if share and isinstance(ctx.ops["monitoring"]["rules"].get("score_ratio_critical"), str):
        thresholds["score_ratio_critical"] = share["error_limit"] / share["reference_error"]
    for k, v in thresholds.items():
        summary[k] = v

    served = None
    cal_state = {"cal_alpha": None, "cal_scores": []}
    cal = ctx.ops.get("calibration")
    if cal:
        # Khởi động hiệu chỉnh bằng năm validation (đi tuần tự từng ngày, như khi vận hành), rồi mang trạng thái
        # (α, cửa sổ điểm lệch) sang đêm đầu tiên. Điểm lệch năm validation đến từ backtest train lại mỗi
        # refit_every_days ngày, không phải từ đúng champion đầu tiên: xấp xỉ, chỉ dùng để khởi động.
        target_alpha = 1 - float(summary.loc[0, "nominal_coverage"])
        served, alpha_t, scores = calibration.run(
            preds.to_numpy(dtype=float),
            val["y_true"].to_numpy(dtype=float),
            target_alpha,
            cal["gamma"],
            cal["window_days"],
        )
        y = val["y_true"].to_numpy(dtype=float)
        summary["served_coverage"] = float(
            np.mean((served[:, 0] <= y) & (y <= served[:, 1]))
        )
        cal_state = {"cal_alpha": alpha_t, "cal_scores": scores}
    row = summary.iloc[0]

    champion = _register_evaluated(
        ctx,
        start,
        model_spec(ctx),
        "initial",
        preds,
        row[f"{ctx.scorer.key}_per_day"],
        served=row.get("served_coverage"),
        files={**files, "predictions.csv": evidence.scores(ctx, preds, served=served)} if files else None,
    )
    champ_kind = ctx.ops["model"].get("kind")
    ctx.store.event(
        start.date(), "train", champion, reason="initial", model_kind=champ_kind,
        **(policies.first_fit(ctx, champion, warm_up_seconds) if policy else {}),
    )
    ctx.store.event(
        start.date(),
        "promote",
        champion,
        reason="initial champion",
        model_kind=champ_kind,
        reference_pinball=float(row[f"{ctx.scorer.key}_per_day"]), average_pinball=baseline.score(ctx, preds.index),
        first_day=str(preds.index.min().date()), last_day=str(preds.index.max().date()),
    )

    if files:  # the first evaluation keeps its fold evidence on the training run
        attempt = json.loads(files["evaluation-attempt.json"])["run_id"]
        if trained := ctx.registry.run_metadata.get(champion):
            ctx.registry.client.set_tag(attempt, "evidence_run_id", trained["run_id"])
        ctx.registry.client.log_metric(attempt, VERSION, int(champion))
        ctx.registry.client.set_tag(attempt, "outcome", "first model")
        ctx.registry.client.set_tag(attempt, "mlflow.runName", records.run_name(start.date(), champion, "first model"))
        ctx.registry.client.set_tag(attempt, "decision_id", Decisions(ctx.store).of_version[champion])
    available_features = [c for c in ctx.frame.columns if c != "y"]
    ops_end = (ctx.ops.get("simulation") or {}).get("end")
    ctx.store.set_state(
        {
            "ops_start": str(start.date()),
            "ops_end": str(ops_end) if ops_end else None,
            "last_run_day": None,
            "quantiles": ctx.quantiles,
            "reference_score": float(row[f"{ctx.scorer.key}_per_day"]),
            **share,
            "reference_mae": float(row["mae_point"]),
            "reference_coverage": float(row["coverage"]),
            "nominal_coverage": float(row["nominal_coverage"]),
            "scorer": ctx.scorer.name,
            # Điểm trong model_events là số dùng để quyết định, không làm tròn; kho cũ không có khóa này.
            "score_precision": "full",
            "score_label": ctx.scorer.label,
            "score_unit": ctx.scorer.unit,
            "target_series": ctx.target,
            "display": ctx.ops.get("display", {}),
            "registered_model": ctx.registry.name,
            "initial_version": champion,
            "champion": champion,
            "champion_trained_until": str(start.date()),
            "champion_spec": ctx.ops["model"],
            "challenger_spec": None,
            "available_features": available_features,
            "shadow_days": retraining.get("shadow_days") if policy else int(retraining["shadow_days"]),
            "last_train": str(start.date()),
            "challenger": None,
            "shadow_start": None,
            "shadow_scores": [],
            "active_alerts": [],
            "policy": {
                **retraining,
                **({
                    "trigger_rules": ["upper_misses"] if retraining.get("kind") == "pool" else [],
                    "retry_while_open": retraining.get("kind") == "pool",
                } if policy else {
                    "retry_while_open": bool(retraining.get("retry_while_open", False)),
                }),
                "upper_misses": ctx.ops["monitoring"]["rules"].get("upper_misses"),
                "lower_misses": ctx.ops["monitoring"]["rules"].get("lower_misses"),
                "psi_every_days": ctx.ops["monitoring"].get("psi_every_days", PSI["psi_every_days"]),
                # For display only (the page draws the limits). Decisions read the configuration, not these.
                "window_days": ctx.ops["monitoring"]["window_days"],
                "psi_window_days": ctx.ops["monitoring"].get("psi_window_days", PSI["psi_window_days"]),
                "psi_reference_days": ctx.ops["monitoring"].get("psi_reference_days", PSI["psi_reference_days"]),
                **{k: ctx.ops["monitoring"]["rules"][k] for k in ("psi_warning", "psi_critical") if not policy or ctx.ops["monitoring"]["rules"].get(k) is not None},
            },
            "incidents": [],
            "psi_demand": None,
            "psi_checked_date": None,
            "rule_thresholds": thresholds,
            **cal_state,
        }
    )
    if ctx.ops.get("horizons"):
        from . import longer

        longer.bootstrap(ctx, start)
    received.remember(ctx.store, received.day_digests(ctx.data), None)
    _commit(ctx, aliases_changed=True)
    return summary


def _simple(ctx: Context, T) -> list | None:
    """The forecast of the 7-day average for this night, kept for comparison."""
    made = baseline.forecasts(ctx.total[ctx.total.index < T], ctx.imputed, [T], ctx.quantiles).iloc[0]
    return [float(v) for v in made] if made.notna().all() else None


def _beside(ctx: Context, candidate: pd.DataFrame, active: pd.DataFrame) -> dict:
    """What a reader needs beside the two scores of a check: how certain their difference is, and the score of a simple method.
    The decision is taken without it."""
    y = ctx.total.reindex(candidate.index)
    losses = [ctx.scorer._loss(y, frame[ctx.quantiles].to_numpy(dtype=float)) for frame in (candidate, active)]
    return {**baseline.flat(baseline.certainty(candidate.index, *losses)), "average_pinball": baseline.score(ctx, candidate.index)}


def _challenger_calibration(
    ctx: Context, gate_predictions: pd.DataFrame, target_alpha: float
):
    """Seed only from this candidate's out-of-sample gate predictions."""
    cal = ctx.ops.get("calibration")
    if not cal:
        return None, []
    _, alpha, scores = calibration.run(
        gate_predictions.to_numpy(dtype=float),
        ctx.total.loc[gate_predictions.index].to_numpy(dtype=float),
        target_alpha,
        cal["gamma"],
        cal["window_days"],
    )
    return alpha, scores


def run_day(ctx: Context, T) -> dict:
    """Một đêm vận hành, chuẩn bị cho ngày T. Trả về tóm tắt: dự báo, cảnh báo mới, sự kiện model."""
    # Prefect can retry on the same connection after an inference or training error.
    with ctx.store.write():
        out = _run_day(ctx, T)
    if work := out.pop("_horizon_review", None):
        from . import horizons
        try:
            horizons.after_commit(ctx.store, *work)
        except Exception:  # noqa: BLE001 - a committed forecast must not be retried
            night_log.exception("Horizon search failed after publication; keeping existing Champions")
    _warn_missing_traces(ctx, T)
    return out


def _warn_missing_traces(ctx: Context, T) -> None:
    """After the night is committed: say which of its forecasts have no trace. Never fails the night."""
    if not ctx.registry.trace_enabled:  # private data, or tracing not asked for
        return
    try:
        rows = ctx.store.query(
            "SELECT target_date, role, model_version, flow_run_id, trace_id FROM forecasts WHERE target_date = ?",
            (str(pd.Timestamp(T).date()),),
        )
        rows = [{**r, "attempt_id": ctx.attempt[0] if ctx.attempt else None} for r in rows]
        if evidence.trace_policy(ctx.ops)[0] < 1:  # not sampled is not missing
            rows = [r for r in rows if r["trace_id"]]
        gaps = trace_gaps(ctx.registry.client, rows)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("Could not check the forecast traces of %s", T, exc_info=True)
        return
    if gaps:
        logging.getLogger(__name__).warning(
            "MLflow has no trace of these forecasts: %s", ", ".join(f"{day} {role}" for day, role in gaps)
        )


def _run_day(ctx: Context, T) -> dict:
    st = ctx.store.get_state()
    if not st:
        raise RuntimeError("Chưa bootstrap: chạy bootstrap() trước đêm đầu tiên.")

    T = pd.Timestamp(T)
    start = pd.Timestamp(st["ops_start"])
    expected = (
        start
        if st["last_run_day"] is None
        else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
    )
    if T != expected:
        raise ValueError(
            f"Đêm tiếp theo phải là {expected.date()}, không phải {T.date()} "
            "(mỗi ngày chạy đúng một lần, không bỏ ngày; dùng catch_up để chạy bù)."
        )

    if T > ctx.frame.index[-1]:
        _wait_no_longer(ctx, T)
    if T not in ctx.frame.index:
        raise ValueError(f"Missing history or predictors for forecast on {T.date()}")
    y_day = T - pd.Timedelta(days=1)
    digests = received.day_digests(ctx.data)
    news = received.changes(ctx.store, digests, expected=y_day)
    if ctx.ops.get("policy"):  # before anything is scored, fitted or forecast
        from . import policies

        confirmed = policies.look_at_data(ctx, T, news)
    total, scorer, store, registry = ctx.total, ctx.scorer, ctx.store, ctx.registry
    mon, rt = ctx.ops["monitoring"], ctx.ops.get("retraining")
    if ctx.ops.get("policy"):  # steps 3 and 4 below stay idle, policies.step decides instead
        rt = policies.NO_REVIEW
    rules_cfg = {
        **mon["rules"],
        **st.get("rule_thresholds", {}),
        "reference_score": st["reference_score"],
        "reference_coverage": st["reference_coverage"],
        "score_label": scorer.label,
    }

    champion_spec = st.get("champion_spec") or ctx.ops["model"]
    challenger_spec = st.get("challenger_spec")
    champion, challenger = st["champion"], st["challenger"]
    # Operator pause (ops/controls.py): keep forecasting and measuring, change no model.
    paused = bool(st.get("automation_paused"))
    shadow_start = pd.Timestamp(st["shadow_start"]) if st["shadow_start"] else None
    shadow_scores = [tuple(x) for x in st["shadow_scores"]]
    champion_trained_until = pd.Timestamp(st["champion_trained_until"])
    last_train = pd.Timestamp(st["last_train"])
    active_alerts = {tuple(x) for x in st["active_alerts"]}
    incidents = st.get("incidents", [])
    last_psi, psi_date = st.get("psi_demand"), st.get("psi_checked_date")

    cal = ctx.ops.get("calibration")
    target_alpha = 1 - st["nominal_coverage"]
    cal_state = {
        "champion": (st.get("cal_alpha"), st.get("cal_scores", [])),
        "challenger": (
            st.get("challenger_cal_alpha"),
            st.get("challenger_cal_scores", []),
        ),
    }
    if cal and challenger and cal_state["challenger"][0] is None:
        # An existing shadow may predate per-version calibration.
        cal_state["challenger"] = (target_alpha, [])
    events_before = store.query("SELECT COALESCE(MAX(rowid), 0) AS n FROM model_events")[0]["n"]

    todays_alerts, new_incidents = [], []
    evaluated = False  # True only on a night with a fresh evaluation of yesterday's forecast
    shadow_decided = False

    # 1–2. Nhận số thực tế hôm qua và giám sát
    step = StepTimer(T.date())
    step("ingest")
    inputs = _night_inputs(ctx, T, y_day)
    received.remember(store, digests, news)
    if ctx.ops.get("policy"):
        policies.record_inputs(ctx, T, news, confirmed)
    # A value that came late or was corrected goes to `actuals`, from which the reported error is taken
    # (store.reported_days). `monitoring` keeps what the night saw, so past alerts and decisions stay as they were.
    rescored = []
    for day in map(pd.Timestamp, [*news["late"], *news["changed"]] if news else []):
        if start <= day < y_day and day in ctx.source_rows.index and day not in ctx.imputed:
            store.insert("actuals", {"date": str(day.date()), "series": ctx.target,
                                     "y": float(ctx.source_rows.y[day])}, replace=True)
            rescored += [r["model_version"] for r in store.query(
                "SELECT model_version FROM forecasts WHERE target_date = ? AND role = 'champion'", (str(day.date()),))]
    # A day that has no number any more is taken out of the reported error too.
    for day in map(pd.Timestamp, [*news["removed"], *(d for d in news["changed"] if pd.Timestamp(d) in ctx.imputed)] if news else []):
        if store.conn.execute("DELETE FROM actuals WHERE date = ? AND series = ?", (str(day.date()), ctx.target)).rowcount:
            rescored += [r["model_version"] for r in store.query(
                "SELECT model_version FROM forecasts WHERE target_date = ? AND role = 'champion'", (str(day.date()),))]
    if y_day >= start:
        if y_day not in ctx.imputed:
            store.insert(
                "actuals",
                {
                    "date": str(y_day.date()),
                    "series": ctx.target,
                    "y": float(total[y_day]),
                },
                replace=True,
            )

        step("score")
        fc = store.query(
            "SELECT role, model_version, lower, forecast, upper, served_lower, served_upper, issued_at "
            "FROM forecasts WHERE target_date=?",
            (str(y_day.date()),),
        )
        by_role = {r["role"]: r for r in fc}

        if "champion" in by_role and y_day not in ctx.imputed:
            f = by_role["champion"]
            c = scorer.day([f["lower"], f["forecast"], f["upper"]], y_day)
            cov = scorer.covered(f["lower"], f["upper"], y_day)

            recent = store.query(
                "SELECT score, covered, served_covered, actual > COALESCE(served_upper, upper) "
                "AS upper_miss, actual < COALESCE(served_lower, lower) AS lower_miss FROM monitoring ORDER BY date DESC LIMIT ?",
                (mon["window_days"] - 1,),
            )
            scores = [r["score"] for r in recent] + [c]
            covs = [r["covered"] for r in recent] + [cov]
            full = len(scores) >= mon["window_days"]

            served_cov = served_roll = None
            if f["served_lower"] is not None:
                served_cov = scorer.covered(f["served_lower"], f["served_upper"], y_day)
                sc = [
                    r["served_covered"]
                    for r in recent
                    if r["served_covered"] is not None
                ] + [served_cov]
                served_roll = (
                    float(np.mean(sc)) if len(sc) >= mon["window_days"] else None
                )

            if cal:
                for role, forecast in by_role.items():
                    # After a rollback, yesterday's forecast came from the version that was removed.
                    if forecast["served_lower"] is None or forecast["model_version"] != st[role]:
                        continue
                    cal_state[role] = calibration.update(
                        *cal_state[role],
                        float(total[y_day]),
                        forecast["lower"],
                        forecast["upper"],
                        forecast["served_lower"],
                        forecast["served_upper"],
                        target_alpha,
                        cal["gamma"],
                        cal["window_days"],
                    )

            store.insert(
                "monitoring",
                {
                    "date": str(y_day.date()),
                    "model_version": f["model_version"],
                    "lower": f["lower"],
                    "forecast": f["forecast"],
                    "upper": f["upper"],
                    "actual": float(total[y_day]),
                    "abs_error": float(abs(f["forecast"] - total[y_day])),
                    "score": c,
                    "covered": cov,
                    "rolling_score": float(np.mean(scores)) if full else None,
                    "rolling_coverage": float(np.mean(covs)) if full else None,
                    "served_lower": f["served_lower"],
                    "served_upper": f["served_upper"],
                    "served_covered": served_cov,
                    "served_rolling_coverage": served_roll,
                },
                replace=True,
            )

            ch = by_role.get("challenger")
            cycle = bool((ctx.ops.get("policy") or {}).get("life_cycle"))
            late = cycle and st.get("run_mode") == "live" and issued_late(f["issued_at"], str(y_day.date()))  # no evidence about either model
            if challenger and ch and ch["model_version"] == challenger and not late:
                if cycle and None not in (f["served_lower"], ch["served_lower"]):
                    shadow_scores.append(tuple(scorer.day([r["served_lower"], r["forecast"], r["served_upper"]], y_day) for r in (f, ch)))
                else:
                    shadow_scores.append(
                        (c, scorer.day([ch["lower"], ch["forecast"], ch["upper"]], y_day))
                    )

            stats = {}  # a policy may be without the alerts that only tell people (policies.INFORMATION)
            if not ctx.ops.get("policy") or any(rules_cfg.get(k) is not None for pair in policies.LEVELS.values() for k in pair):
                stats |= {"rolling_score": float(np.mean(scores)) if full else None, "rolling_coverage": float(np.mean(covs)) if full else None}
            if "rolling_score" in stats and "reference_error" in st:  # one meaning of a high error, for people and for the system
                from . import lifecycle

                stats["rolling_score"], rules_cfg["reference_score"] = lifecycle.scaled_error(ctx, T, mon["window_days"], st)
            if not ctx.ops.get("policy") or rules_cfg.get("psi_warning") is not None:
                stats["psi_demand"] = None
            if full and "upper_misses" in rules_cfg:
                upper = (
                    f["served_upper"] if f["served_upper"] is not None else f["upper"]
                )
                stats["upper_misses"] = sum(r["upper_miss"] for r in recent) + int(
                    total[y_day] > upper
                )
            if full and rules_cfg.get("lower_misses") is not None:
                lower = f["served_lower"] if f["served_lower"] is not None else f["lower"]
                stats["lower_misses"] = sum(r["lower_miss"] for r in recent) + int(total[y_day] < lower)
            # PSI is measured under every policy. It can open an alert only where the configuration has limits for it.
            by = {**PSI, **{k: mon[k] for k in PSI if k in mon}}
            if (T - start).days % by["psi_every_days"] == 0 and full:
                ref = total[(total.index < champion_trained_until)].iloc[-by["psi_reference_days"] :]
                cur = total[(total.index <= y_day)].iloc[-by["psi_window_days"] :]
                if len(ref):
                    last_psi, psi_date = psi(ref.to_numpy(), cur.to_numpy(), by["psi_bins"]), str(y_day.date())
                    if "psi_demand" in stats:
                        stats["psi_demand"] = last_psi

            step("alerts")
            fired = evaluate_rules(y_day.date(), stats, rules_cfg)

            # Mỗi sự cố chỉ báo MỘT lần, lúc bắt đầu vượt ngưỡng (tránh báo động lặp mỗi ngày).
            # Quy tắc PSI chỉ được đánh giá mỗi psi_every_days ngày nên giữ nguyên trạng thái giữa các lần đo.
            # Ghi cảnh báo khi một quy tắc bắt đầu vượt ngưỡng, hoặc nặng lên (WARNING → CRITICAL); giảm mức thì không.
            checked = {"error_too_high", "coverage_too_low", "upper_misses", "lower_misses"} | (
                {"demand_drift"} if stats.get("psi_demand") is not None else set()
            )
            now = {(a["rule"], a["level"]) for a in fired}
            rank = {"WARNING": 1, "CRITICAL": 2}
            prev = {
                r: max(rank[lv] for rr, lv in active_alerts if rr == r)
                for r, _ in active_alerts
            }

            for a in fired:
                if rank[a["level"]] > prev.get(a["rule"], 0):
                    store.insert("alerts", a)
                    todays_alerts.append(a)
                    if a["rule"] not in prev:
                        new_incidents.append(a["rule"])
            evaluated = True
            active_alerts = {k for k in active_alerts if k[0] not in checked} | now
            incidents = refresh_incidents(incidents, fired, checked, y_day.date())

    step("gate_train")
    # 3. Kết thúc shadow: promote hoặc reject. Hòa thì promote: challenger được train trên dữ liệu mới hơn.
    if not paused and challenger and shadow_scores and len(shadow_scores) >= rt["shadow_days"]:
        champ_s = float(np.mean([x[0] for x in shadow_scores]))
        chall_s = float(np.mean([x[1] for x in shadow_scores]))
        chall_kind = (challenger_spec or champion_spec).get("kind")
        detail = {
            f"champion_{scorer.key}": champ_s,
            f"challenger_{scorer.key}": chall_s,
            "model_kind": chall_kind,
            "shadow_start": str(shadow_start.date()),
            "shadow_end": str(y_day.date()),
        }

        if chall_s <= champ_s:
            store.event(
                T.date(),
                "promote",
                challenger,
                shadow_days=len(shadow_scores),
                **detail,
                replaced=champion,
            )
            champion, champion_trained_until = challenger, shadow_start
            cal_state["champion"] = cal_state["challenger"]
            if challenger_spec is not None:
                champion_spec = challenger_spec
        else:
            store.event(
                T.date(), "reject", challenger, shadow_days=len(shadow_scores), **detail
            )

        cal_state["challenger"] = (None, [])
        challenger, challenger_spec, shadow_start, shadow_scores = None, None, None, []
        shadow_decided = True

    # 4. Quyết định train lại
    since = (T - last_train).days
    # Train lại khi một quy tắc trong trigger_rules BẮT ĐẦU vượt ngưỡng (mọi mức); nặng lên thì không train lại lần nữa.
    triggered = sorted({r for r in new_incidents if r in rt["trigger_rules"]})
    reason = (
        "schedule"
        if rt["schedule_days"] is not None and since >= rt["schedule_days"]
        else (
            "alert:" + ",".join(triggered)
            if triggered and since >= rt["min_days_between"]
            else None
        )
    )

    # retry_while_open: a trigger rule still above its threshold starts a new review once min_days_between has passed
    # since the last one. Only on a night with a fresh evaluation, and not on the night a shadow was decided (the open
    # alert then describes the model that was just replaced).
    retry = False
    if (
        reason is None and rt.get("retry_while_open", False) and evaluated and not shadow_decided
        and challenger is None and not paused and since >= rt["min_days_between"]
    ):
        open_rules = sorted({r for r, _ in active_alerts if r in rt["trigger_rules"]})
        if open_rules:
            reason, retry = "alert:" + ",".join(open_rules), True

    if reason and challenger is None and not paused:
        g = rt["gate"]
        hist = ctx.frame[ctx.frame.index < T].dropna(subset=["y"])

        # Cửa sổ gate chỉ gồm các ngày champion CHƯA thấy lúc train. Ngay sau một lần promote, champion được train
        # đến shadow_start, nên 28 ngày gần nhất có thể chứa dữ liệu train của nó: chấm ở đó thì champion được lợi
        # (sai số trên dữ liệu đã học), còn ứng viên luôn bị chấm ngoài mẫu. Cửa sổ ngắn lại thay vì so không công bằng.
        gate_start = max(T - pd.Timedelta(days=g["days"]), champion_trained_until)
        candidate, files = evidence.evaluate(
            ctx, _backtest, hist, gate_start, g["refit_days"], model_cfg=champion_spec,
            champion=champion, day=T.date(),
        )
        cand = candidate[ctx.quantiles]
        champ_pred = pd.DataFrame(
            registry.predict(champion, hist.loc[cand.index]),
            index=cand.index,
            columns=ctx.quantiles,
        )

        cand_s, champ_s = scorer.period(cand), scorer.period(champ_pred)
        passed = cand_s <= champ_s * (1 + g["tolerance"])
        store.event(
            T.date(),
            "gate_pass" if passed else "gate_fail",
            "candidate",
            reason=reason,
            model_kind=champion_spec.get("kind"),
            champion_version=champion,
            **({"retry": retry} if rt.get("retry_while_open", False) else {}),
            **{
                f"candidate_{scorer.key}": cand_s,
                f"champion_{scorer.key}": champ_s,
            },
            candidate_spec=champion_spec,
            gate_days=len(cand),
            tolerance=g["tolerance"], **_beside(ctx, cand, champ_pred),
            gate_start=str(cand.index.min().date()),
            gate_end=str(cand.index.max().date()),
        )

        evidence.stage_gate(ctx, files, champion, cand, champ_pred, passed)
        if passed:
            spec = model_spec(ctx, champion_spec)
            challenger = _register_evaluated(
                ctx, T, spec, reason, cand, cand_s, champ_s,
                files={**files, "predictions.csv": evidence.scores(ctx, cand, champion=champ_pred)} if files else None,
                champion_version=champion,
            )
            store.event(
                T.date(),
                "train",
                challenger,
                reason=reason,
                role="challenger (shadow)",
                model_kind=champion_spec.get("kind"),
            )
            challenger_spec = champion_spec
            shadow_start, shadow_scores = T, []
            cal_state["challenger"] = _challenger_calibration(ctx, cand, target_alpha)
        last_train = T

    rang = None
    if ctx.ops.get("policy") and not paused:
        now = policies.step(ctx, T, policies.InUse(champion, champion_spec, champion_trained_until, challenger,
                                                   challenger_spec, shadow_start, shadow_scores, cal_state), incidents, target_alpha)
        champion, champion_spec, champion_trained_until = now.champion, now.champion_spec, now.trained_until
        challenger, challenger_spec, rang, cal_state = now.challenger, now.challenger_spec, now.rang, now.cal_state
        shadow_start, shadow_scores, last_train = now.shadow_start, now.shadow_scores, champion_trained_until

    # 5. Dự báo cho ngày T
    step("forecast")
    row = ctx.frame.loc[[T]]
    if ctx.ops.get("policy") and challenger and (broken := policies.trial_fault(ctx, T, challenger, row)):
        # A model on trial never takes the forecast of the one in use with it.
        store.event(T.date(), "shadow_abort", challenger, reason="no valid forecast", fault=broken, shadow_days=len(shadow_scores), decision="end the trial")
        night_log.error("%s: the trial of version %s ends, it gives no valid forecast (%s)", T.date(), challenger, broken)
        challenger = challenger_spec = shadow_start = None
        shadow_scores, cal_state["challenger"] = [], (None, [])
        if (life := store.get_state().get("life")) and life.get("now"):
            store.set_state({"life": {**life, "now": {**life["now"], "trial": None}}})
    out, used_calibration, lineage = {}, {}, Decisions(store)
    sample_rate = evidence.trace_policy(ctx.ops)[0]

    for role, version in (("champion", champion), ("challenger", challenger)):
        if version:
            with trace_work(
                "forecast inference",
                enabled=ctx.inference_trace_destination is not None and random() < sample_rate,
                destination=ctx.inference_trace_destination,
                attributes={
                    "model_version": version, "role": role, "target_date": str(T.date()),
                    "flow_run_id": ctx.flow_run_id or "", "attempt_id": ctx.attempt[0] if ctx.attempt else "",
                },
                tags=lambda version=version, role=role: records.on_trace(ctx, str(T.date()), version, role, lineage.of_version.get(version, "")),
                model=lambda version=version: registry.model_id(version),
            ) as span:
                lo, mid, hi = (float(v) for v in registry.predict(version, row)[0])
                if ctx.ops.get("policy") and not policies.valid([lo, mid, hi]):  # a refit was only checked on its own day
                    raise policies.InvalidForecast(f"{T.date()}: version {version} ({role}) gives {[lo, mid, hi]}, not three finite "
                                                   "quantiles in increasing order. No forecast was issued")
                out[role] = {"lower": lo, "forecast": mid, "upper": hi, "served_lower": None, "served_upper": None}
                if cal:
                    alpha, scores = cal_state[role]
                    q_cal = calibration.conformal_q(scores, alpha)
                    used_calibration[role] = {"alpha": alpha, "q": q_cal, "scores": len(scores)}
                    out[role]["served_lower"], out[role]["served_upper"] = calibration.serve(lo, mid, hi, q_cal)
                if span is not None and evidence.public(ctx):
                    with suppress(Exception):  # only the words for a reader of the trace may fail quietly
                        low, high = (out[role]["served_lower"], out[role]["served_upper"]) if cal else (lo, hi)
                        describe_trace(span, {k: float(v) for k, v in row[registry.columns(version)].iloc[0].items()},
                                       {**out[role], "served_lower": low, "served_upper": high},
                                       f"{T.date()} · v{version} · {'đang dùng' if role == 'champion' else 'chạy thử, không được dùng'} · dữ liệu đến {records.known_through(ctx, T)}",
                                       said(mid, low, high, ctx.scorer.unit))

            store.insert(
                "forecasts",
                {
                    "target_date": str(T.date()),
                    "series": ctx.target,
                    "role": role,
                    "model_version": version,
                    **out[role],
                    "created_for": str(T.date()),
                    "issued_at": _now(),
                    "git_head": (ctx.identity or {}).get("git_head"),
                    "config_sha256": (ctx.identity or {}).get("config_sha256"),
                    "flow_run_id": ctx.flow_run_id,
                    "trace_id": getattr(span, "trace_id", None),
                },
                replace=True,
            )

    plan = None if ctx.study_protocol else outlook.issue(ctx, T, out["champion"])
    horizon_review = None
    if ctx.ops.get("horizons") and not ctx.study_protocol:
        from . import longer
        champion_day = [out["champion"][k] if out["champion"].get(f"served_{k}") is None else out["champion"][f"served_{k}"] for k in ("lower", "upper")]
        plan = longer.night(ctx, T, plan, int(whole_bags(out["champion"]["forecast"], *champion_day)[1]), rang, champion)
    if plan and ctx.ops.get("multi_horizon") and evidence.public(ctx):
        from . import horizons
        horizon_review = horizons.nightly(ctx, T, plan, st)
    step("write")
    if ctx.inference_trace_destination is not None:
        # Export the traces before the commit: a night killed after it is not run again, so nobody could make them later.
        with suppress(Exception):
            mlflow.flush_trace_async_logging()
    store.insert(
        "incident_history",
        {
            "forecast_date": str(T.date()),
            "incidents": json.dumps(incidents),
            "psi_demand": last_psi,
            "psi_checked_date": psi_date,
        },
    )
    store.set_state(
        {
            "last_run_day": str(T.date()),
            "champion": champion,
            "challenger": challenger,
            "champion_spec": champion_spec,
            "challenger_spec": challenger_spec,
            "champion_trained_until": str(champion_trained_until.date()),
            "last_train": str(last_train.date()),
            "shadow_start": str(shadow_start.date())
            if shadow_start is not None
            else None,
            "shadow_scores": [list(x) for x in shadow_scores],
            "active_alerts": sorted(list(k) for k in active_alerts),
            "incidents": incidents,
            "psi_demand": last_psi,
            "psi_checked_date": psi_date,
            "cal_alpha": cal_state["champion"][0],
            "cal_scores": cal_state["champion"][1],
            "challenger_cal_alpha": cal_state["challenger"][0],
            "challenger_cal_scores": cal_state["challenger"][1],
        }
    )
    step(None)
    store.insert(
        "night_details",
        {
            "forecast_date": str(T.date()),
            "flow_run_id": ctx.flow_run_id,
            **inputs,
            "features": json.dumps({k: float(v) for k, v in row.iloc[0].drop("y").items()}),
            "calibration": json.dumps({k: {n: float(v) if n != "scores" else v for n, v in c.items()}
                                       for k, c in used_calibration.items()}),
            "step_seconds": json.dumps(step.seconds),
            "baseline": json.dumps(_simple(ctx, T)),
            "outlook": json.dumps(plan, allow_nan=False) if plan else None,
            "evidence": development.MARK if development.enabled() else None,
        },
    )
    if ctx.data_version:
        runs = store.get_state().get("runs", {})
        recipe = {
            "forecast_date": str(T.date()), "data": ctx.data_version, "target": ctx.target,
            "quantiles": ctx.quantiles, "pipeline": configuration(ctx.pcfg), "identity": ctx.identity,
            "observed_day_missing": y_day in ctx.imputed,
            "models": {role: {"version": v, "run_id": runs.get(v, {}).get("run_id")}
                       for role, v in (("champion", champion), ("challenger", challenger)) if v},
            "calibration_q": {role: c["q"] for role, c in used_calibration.items()}, "forecasts": out,
        }
        if ctx.ops.get("feature_drift") and not ctx.study_protocol and evidence.public(ctx):
            from . import feature_drift

            try:
                recipe["feature_drift"], _ = feature_drift.night(
                    ctx, T, st, champion, champion_spec, champion_trained_until, challenger,
                    registry.columns(champion), lambda frame: registry.predict(champion, frame),
                )
            except (ValueError, ArithmeticError, RuntimeError) as exc:
                night_log.exception("Feature drift check failed, keeping the issued forecast")
                recipe["feature_drift"] = {"error": type(exc).__name__}
        store.insert("data_versions", {
            "forecast_date": str(T.date()), "dvc_md5": ctx.data_version["dvc_md5"],
            "file_sha256": ctx.data_version["sha256"], "last_data_date": str(ctx.source_rows.index[-1].date()),
            "row_count": len(ctx.source_rows),
            **{f"{k}_days": json.dumps(news[k] if news else []) for k in ("late", "changed", "removed")},
            "recipe": received.recipe_text(recipe), "evidence": development.MARK if development.enabled() else None,
        })
    if ctx.attempt:
        night_committed(store, ctx.attempt)
    _commit(
        ctx,
        st.get("aliases_pending", False)
        or (champion, challenger) != (st["champion"], st["challenger"]),
        previous=(st["champion"], st["challenger"], *rescored),
    )

    new_events = store.query(
        "SELECT * FROM model_events WHERE rowid > ?", (events_before,)
    )
    return {
        "date": str(T.date()),
        "forecasts": out,
        **({"_horizon_review": horizon_review} if horizon_review else {}),
        "alerts": todays_alerts,
        "events": new_events,
    }


def propose_challenger(
    ctx: Context, candidate_model: dict, as_of=None, reason: str = "proposal"
) -> dict:
    """Đề xuất một Challenger khác họ model hoặc khác tập cột qua đúng quality gate → shadow → promote/reject.

    Không thay đổi logic giám sát hay hiệu chỉnh: nếu ứng viên vượt gate, nó được đăng ký alias `challenger`
    và chạy shadow song song với champion trong các đêm `run_day` tiếp theo; nếu thắng shadow, `champion_spec`
    tự động cập nhật sang cấu hình mới.
    """
    if ctx.ops.get("policy"):
        raise RuntimeError("Hệ thống này tự so các mô hình trong cấu hình của nó khi có cảnh báo, nên không nhận ứng viên từ ngoài. "
                           "Muốn thêm một mô hình thì chọn nó bằng một nghiên cứu, rồi đưa vào policy.models của cấu hình")
    validate_candidate(candidate_model, ctx.frame.columns)
    st = ctx.store.get_state()
    if not st:
        raise RuntimeError(
            "Chưa bootstrap: chạy bootstrap() trước khi đề xuất challenger."
        )
    if st.get("challenger"):
        raise RuntimeError(
            f"Đang có challenger v{st['challenger']} chạy shadow; chờ kết thúc trước khi đề xuất mới."
        )

    T = (
        pd.Timestamp(as_of)
        if as_of is not None
        else (
            pd.Timestamp(st["ops_start"])
            if st["last_run_day"] is None
            else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
        )
    )

    champion = st["champion"]
    champion_trained_until = pd.Timestamp(st["champion_trained_until"])
    g = ctx.ops["retraining"]["gate"]
    hist = ctx.frame[ctx.frame.index < T].dropna(subset=["y"])
    gate_start = max(T - pd.Timedelta(days=g["days"]), champion_trained_until)
    if hist.index[hist.index >= gate_start].empty:
        raise ValueError(
            f"Chưa có ngày ngoài mẫu nào trong khoảng [{gate_start.date()}, {T.date()}) để chấm quality gate."
        )

    candidate, files = evidence.evaluate(
        ctx, _backtest, hist, gate_start, g["refit_days"], model_cfg=candidate_model,
        champion=champion, day=T.date(),
    )
    cand = candidate[ctx.quantiles]
    champ_pred = pd.DataFrame(
        ctx.registry.predict(champion, hist.loc[cand.index]),
        index=cand.index,
        columns=ctx.quantiles,
    )

    cand_s, champ_s = ctx.scorer.period(cand), ctx.scorer.period(champ_pred)
    passed = cand_s <= champ_s * (1 + g["tolerance"])
    ctx.store.event(
        T.date(),
        "gate_pass" if passed else "gate_fail",
        "candidate",
        reason=reason,
        model_kind=candidate_model.get("kind"),
        champion_version=champion,
        **{
            f"candidate_{ctx.scorer.key}": cand_s,
            f"champion_{ctx.scorer.key}": champ_s,
        },
        candidate_spec=candidate_model,
        gate_days=len(cand),
        tolerance=g["tolerance"], **_beside(ctx, cand, champ_pred),
        gate_start=str(cand.index.min().date()),
        gate_end=str(cand.index.max().date()),
    )

    evidence.stage_gate(ctx, files, champion, cand, champ_pred, passed)
    version = None
    if passed:
        spec = model_spec(ctx, candidate_model)
        version = _register_evaluated(
            ctx, T, spec, reason, cand, cand_s, champ_s,
            files={**files, "predictions.csv": evidence.scores(ctx, cand, champion=champ_pred)} if files else None,
            champion_version=champion,
        )
        ctx.store.event(
            T.date(),
            "train",
            version,
            reason=reason,
            role="challenger (shadow)",
            model_kind=candidate_model.get("kind"),
        )
        alpha, scores = _challenger_calibration(ctx, cand, 1 - st["nominal_coverage"])
        ctx.store.set_state(
            {
                "challenger": version,
                "challenger_cal_alpha": alpha,
                "challenger_cal_scores": scores,
                "challenger_spec": candidate_model,
                "shadow_start": str(T.date()),
                "shadow_scores": [],
            }
        )

    _commit(ctx, aliases_changed=passed)
    return {
        "date": str(T.date()),
        "passed": bool(passed),
        "challenger": version,
        "candidate_score": float(cand_s),
        "champion_score": float(champ_s),
        "gate_days": len(cand),
    }


def catch_up(ctx: Context, until) -> list[dict]:
    """Chạy lần lượt các đêm còn thiếu đến hết ngày `until` (ví dụ sau khi máy chủ tắt vài ngày)."""
    st = ctx.store.get_state()
    nxt = (
        pd.Timestamp(st["ops_start"])
        if st["last_run_day"] is None
        else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
    )
    return [run_day(ctx, T) for T in pd.date_range(nxt, pd.Timestamp(until), freq="D")]
