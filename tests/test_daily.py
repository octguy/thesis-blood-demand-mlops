"""Test v4: vòng lặp mỗi đêm (`ops/daily.py`) trên dữ liệu GIẢ cùng định dạng Zenodo.

Điều quan trọng nhất cho scheduler: dừng tiến trình giữa chừng rồi chạy tiếp (context mới, registry không còn
cache trong bộ nhớ) phải cho kết quả GIỐNG HỆT chạy liền một mạch.
"""

import json
import sqlite3

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast.ops import daily
from bloodcast.ops.compare import _score
from bloodcast.ops.daily import (
    bootstrap,
    catch_up,
    load_context,
    propose_challenger,
    run_day,
)
from bloodcast.privacy import PrivacyError
from bloodcast.sources import MONTHS, WEEKDAYS
from bloodcast.validate import DataValidationError

TABLES = {
    "forecasts": "target_date, role",
    "monitoring": "date",
    "alerts": "date, rule",
    "model_events": "rowid",
    "actuals": "date, series",
}


def _fake_zenodo(path, start="2017-01-01", end="2019-06-30", seed=0):
    rng = np.random.default_rng(seed)
    d = pd.date_range(start, end, freq="D")
    base = 30 + 6 * np.sin(2 * np.pi * d.dayofyear / 365) - 8 * (d.day_of_week >= 5)
    raw = pd.DataFrame(
        {
            **{
                w: ((d.day_of_week + 1) % 7 == i).astype(int)
                for i, w in enumerate(WEEKDAYS)
            },  # tên cột lệch như file gốc
            **{m: (d.month == i + 1).astype(int) for i, m in enumerate(MONTHS)},
            **{
                f"Y{y}": (d.year == y).astype(int)
                for y in range(d.year.min(), d.year.max() + 1)
            },
            "MaxTemp": 25 + rng.normal(0, 3, len(d)),
            "MinTemp": 18 + rng.normal(0, 3, len(d)),
            "rainy": rng.integers(0, 2, len(d)),
            "D1": rng.poisson(0.3 * base),
            "D2": rng.poisson(0.7 * base),
        }
    )
    raw.to_csv(path, index=False)


@pytest.fixture
def ops_config(tmp_path):
    _fake_zenodo(tmp_path / "fake.csv")
    pipe = {
        "models": [],
        "source": {
            "name": "zenodo_platelet",
            "path": str(tmp_path / "fake.csv"),
            "start_date": "2017-01-01",
        },
        "features": {
            "lags": [1, 7],
            "rolling_windows": [7],
            "exogenous": [],
            "same_day_exogenous": False,
        },
    }
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")
    ops = {
        "pipeline_config": str(tmp_path / "pipe.yaml"),
        "target_series": "platelet_total",
        "quantiles": [0.1, 0.5, 0.9],
        "experiment": "ops-test",
        "store_name": "t",
        "model": {
            "kind": "gradient_boosting",
            "params": {"max_iter": 20, "random_state": 0},
        },
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-02-28"},
        "monitoring": {
            "window_days": 14,
            "psi_window_days": 28,
            "psi_bins": 5,
            "psi_reference_days": 180,
            "psi_every_days": 7,
            "rules": {
                "score_ratio_warning": 1.5,
                "coverage_drop": 0.15,
                "psi_warning": 0.1,
                "psi_critical": 0.25,
            },
        },
        # train lại thường xuyên để trong 59 ngày có cả gate, shadow và quyết định promote/reject
        "retraining": {
            "schedule_days": 20,
            "min_days_between": 7,
            "trigger_rules": ["error_too_high"],
            "gate": {"days": 14, "refit_days": 7, "tolerance": 0.5},
            "shadow_days": 7,
        },
        "calibration": {"window_days": 14, "gamma": 0.01},
        "registered_model": "t_forecast",
        "store_dir": str(tmp_path / "ops"),
        "mlflow_tracking_uri": f"sqlite:///{tmp_path / 'mlflow.db'}",
    }
    path = tmp_path / "ops.yaml"
    path.write_text(yaml.safe_dump(ops), encoding="utf-8")
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(
        ops["mlflow_tracking_uri"]
    )  # artifact vào tmp, không vào mlruns/ của repo
    mlflow.create_experiment("ops-test", artifact_location=str(tmp_path / "artifacts"))
    yield str(path), tmp_path
    mlflow.set_tracking_uri(old)


WHEN = {"issued_at", "recorded_at", "flow_run_id", "trace_id"}  # real clock times and run names differ between two equal runs


def _dump(store):
    return {
        t: [{k: v for k, v in r.items() if k not in WHEN} for r in store.query(f"SELECT * FROM {t} ORDER BY {o}")]
        for t, o in TABLES.items()
    }


def test_each_forecast_says_when_and_by_what_it_was_issued(ops_config, monkeypatch):
    from types import SimpleNamespace

    from bloodcast import flows
    from bloodcast.ops.store import _now

    ctx = load_context(ops_config[0])
    bootstrap(ctx, "2019-01-01")
    before = _now()
    monkeypatch.setattr("prefect.runtime.flow_run", SimpleNamespace(id="flow-1"))
    for day in ("2019-01-01", "2019-01-02"):
        flows.night.fn(ctx, day)
    rows = ctx.store.query("SELECT * FROM forecasts")
    assert len(rows) == 2
    for row in rows:
        assert before <= row["issued_at"] <= _now() and row["flow_run_id"] == "flow-1"
        assert row["git_head"] == ctx.identity["git_head"]
        assert row["config_sha256"] == ctx.identity["config_sha256"]
    for table in ("actuals", "monitoring", "incident_history", "model_events"):
        assert all(r["recorded_at"] for r in ctx.store.query(f"SELECT recorded_at FROM {table}")), table
    ctx.store.close()


STEPS = {"ingest", "score", "alerts", "gate_train", "forecast", "write"}


def test_a_night_keeps_its_inputs(ops_config, caplog):
    import hashlib

    cfg, tmp = ops_config
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    with caplog.at_level("INFO", logger="bloodcast.night"):
        run_day(ctx, "2019-01-01")
        run_day(ctx, "2019-01-02")
    rows = ctx.store.query("SELECT * FROM night_details ORDER BY forecast_date")
    assert [r["forecast_date"] for r in rows] == ["2019-01-01", "2019-01-02"]
    d, T = rows[1], pd.Timestamp("2019-01-02")
    raw = pd.read_csv(tmp / "fake.csv")
    seen = pd.Series((raw.D1 + raw.D2).to_numpy(float), pd.date_range("2017-01-01", periods=len(raw)))[: T - pd.Timedelta(days=1)]
    assert (d["rows_seen"], d["rows_new"]) == (len(seen), 1) == (731, 1)
    assert (d["observed_date"], d["observed_value"]) == ("2019-01-01", seen.iloc[-1])
    lines = "".join(f"{day.date()},{y:.17g}\n" for day, y in seen.items())
    assert d["data_seen_sha256"] == hashlib.sha256(lines.encode()).hexdigest()
    assert (d["imputed"], d["imputed_value"], d["impute_rule"], d["impute_reason"]) == (0, None, None, None)
    assert json.loads(d["features"]) == pytest.approx(ctx.frame.loc[T].drop("y").to_dict())
    champion = json.loads(d["calibration"])["champion"]
    assert set(champion) == {"alpha", "q", "scores"} and champion["scores"] > 0
    served = ctx.store.query("SELECT upper, served_upper FROM forecasts WHERE target_date='2019-01-02' AND role='champion'")[0]
    assert served["served_upper"] == pytest.approx(served["upper"] + champion["q"])
    assert set(json.loads(d["step_seconds"])) == STEPS and d["recorded_at"]
    logged = [json.loads(r.message) for r in caplog.records if r.name == "bloodcast.night"]
    assert {x["step"] for x in logged if x["night"] == "2019-01-02"} == STEPS
    ctx.store.close()


def _traced(cfg, monkeypatch, **tracing):
    monkeypatch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
    ops = yaml.safe_load(open(cfg, encoding="utf-8"))
    if tracing:
        ops["tracing"] = tracing
    ops["retraining"]["gate"]["tolerance"] = 50.0  # these tests need a shadow, not a good candidate
    with open(cfg, "w", encoding="utf-8") as stream:
        yaml.safe_dump(ops, stream)
    return load_context(cfg)


def _shadow(ctx, day):
    """Register a challenger, so the next night issues two forecasts."""
    propose_challenger(ctx, {**ctx.ops["model"], "columns": ["lag_1", "lag_7", "dow"]}, as_of=day)
    assert ctx.store.get_state()["challenger"] is not None


@pytest.fixture
def trace_queue(monkeypatch):
    """As in Production: traces go through MLflow's queue. The other tests write them at once (conftest.py)."""
    with monkeypatch.context() as patch:
        patch.setenv("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "true")
        mlflow.tracing.reset()
        yield
    mlflow.tracing.reset()


def test_every_forecast_has_a_trace_that_can_be_read_back(ops_config, monkeypatch, trace_queue):
    from bloodcast.tracking import trace_gaps

    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    ctx.flow_run_id = "flow-1"
    run_day(ctx, "2019-01-01")
    _shadow(ctx, "2019-01-02")
    run_day(ctx, "2019-01-02")
    rows = ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role")
    assert [r["role"] for r in rows] == ["champion", "challenger", "champion"]
    assert len({r["trace_id"] for r in rows}) == 3 and trace_gaps(ctx.registry.client, rows) == []
    trace = ctx.registry.client.get_trace(rows[0]["trace_id"], display=False)
    assert trace.data.spans[0].attributes["flow_run_id"] == "flow-1"
    trial = ctx.registry.client.get_trace(rows[1]["trace_id"], display=False)
    assert "chạy thử, không được dùng" in trial.info.request_preview
    assert "đang dùng" in trace.info.request_preview
    experiment = ctx.registry.client.get_experiment_by_name("ops-test-inference")
    assert experiment.tags["bloodcast.trace_retention"] == "keep"
    lost = [{**rows[0], "trace_id": "tr-" + "0" * 32}, {**rows[1], "trace_id": None}, rows[2]]
    assert trace_gaps(ctx.registry.client, lost) == [("2019-01-01", "champion"), ("2019-01-02", "challenger")]
    ctx.store.close()


@pytest.mark.parametrize("broken", ["open", "close"])
def test_a_lost_trace_is_reported_and_the_night_still_ends(ops_config, monkeypatch, caplog, broken):
    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    start = mlflow.start_span

    class Lost:
        def __init__(self, *args, **kwargs):
            if broken == "open":
                raise OSError("tracing is down")

        def __enter__(self):
            from types import SimpleNamespace

            return SimpleNamespace(trace_id="tr-" + "1" * 32, set_status=lambda *_: None)

        def __exit__(self, *exc):
            raise OSError("the trace was not written")

    monkeypatch.setattr(mlflow, "start_span",
                        lambda name, **kw: Lost() if name == "forecast inference" else start(name, **kw))
    with caplog.at_level("WARNING"):
        run_day(ctx, "2019-01-01")
    assert ctx.store.get_state()["last_run_day"] == "2019-01-01"
    warned = [r for r in caplog.records if "no trace" in r.getMessage()]
    assert len(warned) == 1 and "2019-01-01 champion" in warned[0].getMessage()
    ctx.store.close()


def test_a_retried_night_names_the_trace_of_the_successful_attempt(ops_config, monkeypatch):
    from bloodcast.ops import calibration
    from bloodcast.tracking import trace_gaps

    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    serve, failed = calibration.serve, []

    def once(*args):  # the forecast was made and traced, then the night fails
        if not failed:
            failed.append(1)
            raise RuntimeError("after inference")
        return serve(*args)

    monkeypatch.setattr(calibration, "serve", once)
    with pytest.raises(RuntimeError, match="after inference"):
        run_day(ctx, "2019-01-01")
    run_day(ctx, "2019-01-01")
    rows = ctx.store.query("SELECT * FROM forecasts")
    client = ctx.registry.client
    mlflow.flush_trace_async_logging()
    traces = client.search_traces(locations=[client.get_experiment_by_name("ops-test-inference").experiment_id],
                                  order_by=["timestamp_ms ASC"])
    assert len(traces) == 2 and len(rows) == 1
    assert rows[0]["trace_id"] == traces[-1].info.trace_id and trace_gaps(client, rows) == []
    ctx.store.close()


@pytest.mark.parametrize("full", [True, False])
def test_an_unreachable_trace_destination_is_reported(ops_config, monkeypatch, caplog, full):
    from bloodcast.ops import evidence

    original = evidence.auxiliary_experiment

    def down(ctx, suffix):
        if suffix == "inference":
            raise mlflow.exceptions.MlflowException("MLflow is down")
        return original(ctx, suffix)

    monkeypatch.setattr(evidence, "auxiliary_experiment", down)
    tracing = {"inference_sample_rate": 1.0, "retention_days": None} if full else {}
    ctx = _traced(ops_config[0], monkeypatch, **tracing)
    bootstrap(ctx, "2019-01-01")
    with caplog.at_level("WARNING"):
        run_day(ctx, "2019-01-01")
    assert ctx.store.get_state()["last_run_day"] == "2019-01-01"
    lost = [r.getMessage() for r in caplog.records if "no trace" in r.getMessage()]
    assert len(lost) == full and all("2019-01-01 champion" in m for m in lost)
    ctx.store.close()


def test_a_trace_of_another_forecast_is_a_gap(ops_config, monkeypatch):
    from bloodcast.tracking import trace_gaps

    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    ctx.flow_run_id = "flow-1"
    run_day(ctx, "2019-01-01")
    _shadow(ctx, "2019-01-02")
    run_day(ctx, "2019-01-02")
    first, champion, challenger = ctx.store.query("SELECT * FROM forecasts ORDER BY target_date, role DESC")
    assert (champion["role"], challenger["role"]) == ("champion", "challenger")
    client = ctx.registry.client
    where = lambda row: (row["target_date"], row["role"])  # noqa: E731
    assert trace_gaps(client, [first, challenger, champion]) == []
    for one, two in ((first, champion), (champion, challenger)):  # swapped between days, then between roles
        swapped = [{**one, "trace_id": two["trace_id"]}, {**two, "trace_id": one["trace_id"]}]
        assert trace_gaps(client, swapped) == [where(one), where(two)]
    assert trace_gaps(client, [first, {**champion, "trace_id": first["trace_id"]}]) == [where(champion)]  # reused
    for key in ("model_version", "flow_run_id"):
        assert trace_gaps(client, [{**first, key: "another"}]) == [where(first)]
    ctx.store.close()


def test_two_attempts_of_one_flow_are_told_apart(ops_config, monkeypatch):
    from bloodcast import flows
    from bloodcast.ops import calibration
    from bloodcast.tracking import trace_gaps

    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    serve, failed = calibration.serve, []

    def once(*args):
        if not failed:
            failed.append(1)
            raise RuntimeError("after inference")
        return serve(*args)

    monkeypatch.setattr(calibration, "serve", once)
    with pytest.raises(RuntimeError, match="after inference"):
        flows.night.fn(ctx, "2019-01-01")
    flows.night.fn(ctx, "2019-01-01")
    lost, kept = ctx.store.query("SELECT attempt_id, status FROM night_runs ORDER BY rowid")
    assert (lost["status"], kept["status"]) == ("failed", "ok")
    (row,) = ctx.store.query("SELECT * FROM forecasts")
    client = ctx.registry.client
    mlflow.flush_trace_async_logging()
    traces = client.search_traces(locations=[client.get_experiment_by_name("ops-test-inference").experiment_id])
    (failed_trace,) = [t.info.trace_id for t in traces if t.info.trace_id != row["trace_id"]]
    row["attempt_id"] = kept["attempt_id"]
    assert trace_gaps(client, [row]) == []
    assert trace_gaps(client, [{**row, "trace_id": failed_trace}]) == [("2019-01-01", "champion")]
    ctx.store.close()


@pytest.mark.parametrize("committed", [True, False])
def test_a_cancelled_night_is_judged_by_its_commit(ops_config, monkeypatch, committed):
    from bloodcast import flows
    from bloodcast.ops import daily

    ctx = load_context(ops_config[0])
    bootstrap(ctx, "2019-01-01")

    def cancelled(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:  # after the commit, or while the night is still open
        patch.setattr(daily, "flush_run_outcomes" if committed else "_commit", cancelled)
        with pytest.raises(KeyboardInterrupt):
            flows.night.fn(ctx, "2019-01-01")
    issued = "SELECT * FROM forecasts WHERE target_date='2019-01-01'"
    log = "SELECT status, error_message FROM night_runs ORDER BY rowid"
    before = ctx.store.query(issued)
    assert len(before) == committed
    assert [r["status"] for r in ctx.store.query(log)] == ["ok" if committed else "failed"]
    if committed:
        assert "KeyboardInterrupt" in ctx.store.query(log)[0]["error_message"]
        with pytest.raises(ValueError):  # a retry of an issued night is not a second success
            flows.night.fn(ctx, "2019-01-01")
        assert ctx.store.query(issued) == before
        assert [r["status"] for r in ctx.store.query(log)] == ["ok", "failed"]
    else:
        flows.night.fn(ctx, "2019-01-01")
        assert [r["status"] for r in ctx.store.query(log)] == ["failed", "ok"]
    ctx.store.close()


def test_a_model_that_cannot_be_loaded_fails_the_night(ops_config, monkeypatch):
    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")

    def missing(*args, **kwargs):
        raise OSError("model artifact is gone")

    monkeypatch.setattr(ctx.registry, "predict", missing)
    with pytest.raises(OSError, match="model artifact is gone"):
        run_day(ctx, "2019-01-01")
    assert ctx.store.query("SELECT * FROM forecasts") == [] and ctx.store.get_state()["last_run_day"] is None
    ctx.store.close()


def test_without_the_key_five_percent_are_sampled_and_kept_thirty_days(ops_config, monkeypatch, caplog):
    from bloodcast.ops import daily

    ctx = _traced(ops_config[0], monkeypatch)
    bootstrap(ctx, "2019-01-01")
    draws = iter([0.0499, 0.0501])
    monkeypatch.setattr(daily, "random", lambda: next(draws))
    with caplog.at_level("WARNING"):
        run_day(ctx, "2019-01-01")
        run_day(ctx, "2019-01-02")
    rows = ctx.store.query("SELECT trace_id FROM forecasts ORDER BY target_date")
    assert rows[0]["trace_id"] and rows[1]["trace_id"] is None
    assert not [r for r in caplog.records if "no trace" in r.getMessage()]  # not sampled is not lost
    experiment = ctx.registry.client.get_experiment_by_name("ops-test-inference")
    assert experiment.tags["bloodcast.trace_retention"] == "inference-30d"
    ctx.store.close()


def test_an_imputed_day_is_marked(ops_config):
    cfg, tmp = ops_config
    raw = pd.read_csv(tmp / "fake.csv")
    gone = (pd.Timestamp("2019-01-02") - pd.Timestamp("2017-01-01")).days
    week_before = float(raw.D1[gone - 7] + raw.D2[gone - 7])
    raw.drop(index=gone).to_csv(tmp / "fake.csv", index=False)
    pipe = yaml.safe_load((tmp / "pipe.yaml").read_text())
    pipe["validation"] = {"max_missing_days": 1}
    (tmp / "pipe.yaml").write_text(yaml.safe_dump(pipe))
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    for day in ("2019-01-01", "2019-01-02", "2019-01-03"):
        run_day(ctx, day)
    d = ctx.store.query("SELECT * FROM night_details WHERE forecast_date='2019-01-03'")[0]
    assert (d["imputed"], d["imputed_value"]) == (1, week_before)
    assert (d["impute_rule"], d["impute_reason"]) == ("same weekday last week, else previous day", "missing in source")
    assert (d["observed_date"], d["observed_value"], d["rows_new"], d["rows_seen"]) == ("2019-01-02", None, 0, 731)
    ctx.store.close()


def test_a_failed_then_retried_night_keeps_one_detail_row(ops_config, monkeypatch):
    ctx = load_context(ops_config[0])
    bootstrap(ctx, "2019-01-01")
    run_day(ctx, "2019-01-01")
    predict, broken = ctx.registry.predict, []

    def once(*args, **kwargs):
        if not broken:
            broken.append(1)
            raise RuntimeError("inference failed")
        return predict(*args, **kwargs)

    monkeypatch.setattr(ctx.registry, "predict", once)
    with pytest.raises(RuntimeError, match="inference failed"):
        run_day(ctx, "2019-01-02")
    count = "SELECT COUNT(*) AS n FROM night_details WHERE forecast_date='2019-01-02'"
    assert ctx.store.query(count)[0]["n"] == 0
    run_day(ctx, "2019-01-02")
    assert ctx.store.query(count)[0]["n"] == 1
    ctx.store.close()


def test_an_older_store_gains_the_columns_and_keeps_its_rows(ops_config):
    cfg, tmp = ops_config
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    for day in ("2019-01-01", "2019-01-02"):
        run_day(ctx, day)
    ctx.store.close()
    db = tmp / "ops" / "t.db"
    added = {"forecasts": ("issued_at", "git_head", "config_sha256", "flow_run_id"),
             **{t: ("recorded_at",) for t in ("actuals", "monitoring", "alerts", "incident_history", "model_events")}}
    with sqlite3.connect(db) as con:  # the store as the previous release left it
        for table, columns in added.items():
            for column in columns:
                con.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        old = {t: con.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for t in added}
    ctx = load_context(cfg)
    for table, columns in added.items():
        rows = [tuple(r.values()) for r in ctx.store.query(f"SELECT * FROM {table} ORDER BY rowid")]
        assert [r[: len(r) - len(columns)] for r in rows] == old[table]
        assert all(set(r[len(r) - len(columns):]) == {None} for r in rows)  # what was not recorded is not guessed
    run_day(ctx, "2019-01-03")
    assert ctx.store.query("SELECT issued_at FROM forecasts WHERE target_date='2019-01-03'")[0]["issued_at"]
    assert ctx.store.query("SELECT recorded_at FROM actuals WHERE date='2019-01-02'")[0]["recorded_at"]
    ctx.store.close()


def test_two_policies_must_start_from_the_same_forecast():
    from bloodcast.ops.compare import _same_start

    def rows(forecast, issued):
        return pd.DataFrame({"actual": [5.0], "lower": 1.0, "forecast": forecast, "upper": 9.0, "served_lower": None,
                             "served_upper": None, "issued_at": issued}, index=pd.DatetimeIndex(["2018-01-01"]))

    assert _same_start(rows(4.0, "08:00"), rows(4.0, "09:00"))
    assert not _same_start(rows(4.0, "08:00"), rows(4.1, "08:00"))
    assert not _same_start(rows(4.0, "08:00"), rows(4.0, "08:00").assign(actual=6.0))


def test_traced_validation_and_gate_have_distinct_linked_runs(ops_config, monkeypatch):
    cfg, _ = ops_config
    monkeypatch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
    ctx = load_context(cfg)
    try:
        bootstrap(ctx, "2019-01-01")
        propose_challenger(ctx, {**ctx.ops["model"], "columns": ["lag_1"]}, as_of="2019-01-08")
        client = ctx.registry.client
        evaluations = client.get_experiment_by_name("ops-test-evaluations")
        runs = client.search_runs([evaluations.experiment_id])
        assert {run.data.tags["phase"] for run in runs} == {"initial_validation", "quality_gate"}
        assert all(run.info.status == "FINISHED" and run.data.metrics["days"] > 0 for run in runs)
        gate = next(run for run in runs if run.data.tags["phase"] == "quality_gate")
        assert gate.data.tags["registered_model"] == "t_forecast"
        assert gate.data.tags["outcome"] in {"passed", "failed"}
        assert gate.data.params["day"] == "2019-01-08"
        assert {
            "decision.json", "fold-models.zip", "predictions.csv", "manifest.json"
        } <= {artifact.path for artifact in client.list_artifacts(gate.info.run_id)}
        assert ctx.store.query("SELECT * FROM gate_evidence") == []
        mlflow.flush_trace_async_logging()
        traces = client.search_traces(locations=[evaluations.experiment_id])
        assert not traces and not client.search_traces(locations=[client.get_experiment_by_name(ctx.ops["experiment"]).experiment_id])
    finally:
        ctx.store.conn.close()


def test_traces_are_stored_before_the_night_is_committed(ops_config, monkeypatch):
    """A process killed right after the commit must not leave a forecast whose trace nobody can make again."""
    from bloodcast.ops import daily

    cfg, _ = ops_config
    monkeypatch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
    ctx = load_context(cfg)
    ctx.ops["tracing"] = {"inference_sample_rate": 1.0, "retention_days": None}
    order, flush, commit = [], mlflow.flush_trace_async_logging, daily._commit
    try:
        bootstrap(ctx, "2019-01-01")
        monkeypatch.setattr(mlflow, "flush_trace_async_logging", lambda *a, **k: (order.append("stored"), flush(*a, **k))[1])
        monkeypatch.setattr(daily, "_commit", lambda *a, **k: (order.append("committed"), commit(*a, **k))[1])
        run_day(ctx, pd.Timestamp("2019-01-01"))
    finally:
        ctx.store.conn.close()
    assert order[:2] == ["stored", "committed"]


def test_invalid_batch_stops_before_reset(ops_config):
    cfg, tmp = ops_config
    db = tmp / "existing.db"
    db.write_bytes(b"previous state")
    data = pd.read_csv(tmp / "fake.csv")
    data.loc[0, "D1"] = -1000
    data.to_csv(tmp / "fake.csv", index=False)
    with pytest.raises(DataValidationError, match="non_negative"):
        load_context(cfg, reset=True, store_path=db)
    assert db.read_bytes() == b"previous state"


def test_alias_failure_is_recovered_from_committed_state(ops_config, monkeypatch):
    cfg, tmp = ops_config
    db = tmp / "recovery.db"
    ctx = load_context(cfg, store_path=db)
    monkeypatch.setattr(ctx.registry, "train_and_register", lambda *args, **kwargs: "1")

    def fail(alias, version):
        # The external write may fail even after the operating state is durable.
        with sqlite3.connect(db) as reader:
            assert (
                reader.execute("SELECT count(*) FROM model_events").fetchone()[0] == 2
            )
        raise ConnectionError("registry offline")

    monkeypatch.setattr(ctx.registry, "set_alias", fail)
    bootstrap(ctx, "2019-01-01")
    assert ctx.store.get_state()["aliases_pending"]
    ctx.store.close()
    writes = []
    monkeypatch.setattr(
        type(ctx.registry),
        "set_alias",
        lambda self, key, version: writes.append((key, version)),
    )
    monkeypatch.setattr(type(ctx.registry), "delete_alias", lambda self, key: None)
    recovered = load_context(cfg, store_path=db)
    assert writes == [("champion", "1")]
    assert not recovered.store.get_state()["aliases_pending"]
    recovered.store.close()


def test_replay_uses_served_bounds_and_retries_without_partial_writes(
    ops_config, monkeypatch
):
    cfg, tmp = ops_config
    ctx = load_context(cfg, store_path=tmp / "replay.db")
    ctx.ops["monitoring"]["window_days"] = 2
    ctx.ops["monitoring"]["rules"]["upper_misses"] = 2
    ctx.ops["retraining"].update(schedule_days=None, trigger_rules=[])
    monkeypatch.setattr(ctx.registry, "train_and_register", lambda *args, **kwargs: "1")
    monkeypatch.setattr(ctx.registry, "set_alias", lambda *args: None)
    monkeypatch.setattr(ctx.registry, "delete_alias", lambda *args: None)
    days = pd.date_range("2019-01-01", periods=5)
    bootstrap(ctx, days[0])
    ctx.imputed.add(days[1])
    # Raw intervals cover every actual, served upper bounds miss every actual.
    monkeypatch.setattr(ctx.registry, "predict", lambda *args: np.array([[0, 0, 1000]]))
    monkeypatch.setattr("bloodcast.ops.calibration.serve", lambda *args: (0, 0))
    run_day(ctx, days[0])
    with monkeypatch.context() as failure:

        def fail(*args):
            raise RuntimeError("inference failed")

        failure.setattr(ctx.registry, "predict", fail)
        with pytest.raises(RuntimeError, match="inference failed"):
            run_day(ctx, days[1])
    assert not ctx.store.query("SELECT * FROM monitoring")
    assert not ctx.store.query("SELECT * FROM actuals")
    for day in days[1:]:
        run_day(ctx, day)
    assert ctx.store.query("SELECT date FROM alerts WHERE rule='upper_misses'") == [
        {"date": "2019-01-03"}
    ]
    rows = _score(ctx, days, tmp)
    assert rows.index.equals(days.delete(1))
    assert (rows.upper_miss > 0).all()
    assert len(ctx.store.query("SELECT * FROM monitoring")) == 3
    ctx.store.close()


def test_forecast_after_last_observation(ops_config):
    cfg, tmp = ops_config
    ctx = load_context(cfg, store_path=tmp / "next.db")
    tomorrow = ctx.total.index[-1] + pd.Timedelta(days=1)
    bootstrap(ctx, tomorrow)
    result = run_day(ctx, tomorrow)
    assert result["forecasts"]["champion"]["forecast"] >= 0
    assert pd.isna(ctx.frame.at[tomorrow, "y"])
    assert ctx.frame.at[tomorrow, "lag_1"] == ctx.total.iloc[-1]
    # The day after may run only when a missing day is allowed (tests/test_growing_data.py); here none is.
    with pytest.raises(DataValidationError, match=str((tomorrow + pd.Timedelta(days=1)).date())):
        run_day(ctx, tomorrow + pd.Timedelta(days=1))
    assert not ctx.store.query("SELECT * FROM actuals")
    ctx.store.close()


def test_restart_gives_identical_results(ops_config):
    cfg, tmp = ops_config
    days = pd.date_range("2019-01-01", "2019-02-28", freq="D")

    a = load_context(cfg, reset=True, store_path=tmp / "a.db")
    a.registry.name = "a_model"
    bootstrap(a, days[0])
    for T in days:
        run_day(a, T)
    one_go = _dump(a.store)

    b = load_context(cfg, reset=True, store_path=tmp / "b.db")
    bootstrap(b, days[0])
    for T in days[:30]:
        run_day(b, T)
    b.store.close()
    b2 = load_context(
        cfg, store_path=tmp / "b.db"
    )  # "tiến trình mới": không còn cache, đọc lại state
    catch_up(b2, days[-1])
    restarted = _dump(b2.store)

    events = [e["event"] for e in one_go["model_events"]]
    assert "gate_pass" in events and ({"promote", "reject"} & set(events[2:])), (
        events
    )  # đã đi qua shadow
    for t in TABLES:
        strip = lambda rows: [
            {k: v for k, v in r.items() if k != "model_version"} for r in rows
        ]
        assert strip(restarted[t]) == strip(one_go[t]), t


def test_calibration_changes_only_the_served_range(ops_config):
    """Hiệu chỉnh chỉ đổi khoảng phục vụ: mọi sự kiện model và phân vị gốc giống hệt khi tắt hiệu chỉnh."""
    cfg, tmp = ops_config
    plain = yaml.safe_load(open(cfg, encoding="utf-8"))
    plain.pop("calibration")
    (tmp / "plain.yaml").write_text(yaml.safe_dump(plain), encoding="utf-8")
    runs = {}
    for name, path in (("cal", cfg), ("plain", str(tmp / "plain.yaml"))):
        ctx = load_context(path, reset=True, store_path=tmp / f"{name}.db")
        ctx.registry.name = f"{name}_model"
        bootstrap(ctx, "2019-01-01")
        catch_up(ctx, "2019-02-28")
        runs[name] = _dump(ctx.store)
    ev = lambda r: [(e["date"], e["event"], e["details"]) for e in r["model_events"]]  # noqa: E731
    assert ev(runs["cal"]) == ev(runs["plain"])
    raw = lambda r: [
        (m["date"], m["lower"], m["forecast"], m["upper"]) for m in r["monitoring"]
    ]  # noqa: E731
    assert raw(runs["cal"]) == raw(runs["plain"])
    served = [m for m in runs["cal"]["monitoring"]]
    assert all(m["served_lower"] <= m["forecast"] <= m["served_upper"] for m in served)
    assert any(m["served_lower"] != m["lower"] for m in served)  # có hiệu chỉnh thật
    assert all(m["served_lower"] is None for m in runs["plain"]["monitoring"])


def test_gate_scores_only_days_the_champion_did_not_train_on(ops_config):
    """Champion train đến 15/01 (như ngay sau một lần promote): gate ngày 21/01 chỉ được chấm 15–20/01,
    không phải 14 ngày cấu hình, vì 07–14/01 nằm trong dữ liệu train của champion."""
    cfg, tmp = ops_config
    ctx = load_context(cfg, reset=True, store_path=tmp / "g.db")
    ctx.registry.name = "g_model"
    bootstrap(ctx, "2019-01-01")
    def run_data(version):
        client = ctx.registry.client
        model = client.get_model_version(ctx.registry.name, version)
        return client.get_run(model.run_id).data

    initial = run_data("1")
    assert initial.params["evaluation"] == "initial_validation"
    assert initial.metrics["backtest_days"] == 31
    assert initial.metrics["backtest_pinball"] == pytest.approx(ctx.store.get_state()["reference_score"])
    assert 0 <= initial.metrics["backtest_served_coverage"] <= 1
    inputs = set(initial.params["selected_columns"].split(","))
    unused = initial.params["unused_in_splits"]
    assert int(initial.params["n_split_features"]) == len(inputs) - (
        0 if unused == "(none)" else len(unused.split(","))
    )
    catch_up(ctx, "2019-01-20")
    ctx.store.set_state({"champion_trained_until": "2019-01-15"})
    ctx.store.commit()
    run_day(ctx, "2019-01-21")  # 20 ngày từ lần train đầu → train lại theo lịch
    gate = ctx.store.query("SELECT details FROM model_events WHERE event LIKE 'gate_%'")
    assert [json.loads(g["details"])["gate_days"] for g in gate] == [6]
    details = json.loads(gate[0]["details"])
    candidate = run_data("2")
    assert candidate.params["evaluation"] == "quality_gate"
    assert candidate.params["evaluation_start"] == "2019-01-15"
    assert candidate.params["evaluation_end"] == "2019-01-20"
    note = candidate.tags["mlflow.note.content"]
    assert "kiểm tra có thể trùng" in note and f"tối đa {100 * ctx.ops['retraining']['gate']['tolerance']:g} %" in note
    assert candidate.metrics["backtest_days"] == 6
    assert candidate.metrics["backtest_pinball"] == details["candidate_pinball"]
    assert candidate.metrics["gate_champion_pinball"] == details["champion_pinball"]
    assert "backtest_served_coverage" not in candidate.metrics


@pytest.mark.parametrize("missing_before", [False, True])
def test_live_mode_cannot_go_past_the_end_of_a_finished_source(ops_config, missing_before):
    """Why the demo on AWS is a replay: the last day that can be forecast is the day after the last row. A day that has not
    arrived counts as missing, and the public data has already used the one missing day it is allowed."""
    cfg, tmp = ops_config
    ctx = load_context(cfg, reset=True, store_path=tmp / "end.db")
    if missing_before:
        ctx.pcfg["validation"] = {"max_missing_days": 1}
        ctx.data.demand = ctx.data.demand[ctx.data.demand["date"] != "2019-03-01"]
    ctx.store.get_state = lambda: {"ops_start": "2019-01-01", "last_run_day": "2019-07-01"}  # the source ends on 30 June
    with pytest.raises(DataValidationError, match="2019-07-02"):
        daily._run_day(ctx, "2019-07-02")


def test_run_day_refuses_skipped_or_repeated_days(ops_config):
    cfg, tmp = ops_config
    ctx = load_context(cfg, reset=True, store_path=tmp / "c.db")
    with pytest.raises(RuntimeError):
        run_day(ctx, "2019-01-01")  # chưa bootstrap
    bootstrap(ctx, "2019-01-01")
    assert (
        ctx.store.get_state()["score_unit"] == "đơn vị"
    )  # không khai báo display: không mặc định là túi
    with pytest.raises(ValueError):
        run_day(ctx, "2019-01-02")  # bỏ qua ngày đầu
    run_day(ctx, "2019-01-01")
    with pytest.raises(ValueError):
        run_day(ctx, "2019-01-01")  # chạy lại cùng một đêm
    with pytest.raises(RuntimeError):
        bootstrap(ctx, "2019-01-01")  # bootstrap hai lần
    assert [r["date"] for r in catch_up(ctx, "2019-01-04")] == [
        "2019-01-02",
        "2019-01-03",
        "2019-01-04",
    ]


@pytest.fixture
def book_ops_config(tmp_path, monkeypatch):
    """Vòng lặp vận hành trên nhật ký dạng sổ (contract 0.3): đường đi của dữ liệu bệnh viện khi có sổ thật.

    Sổ trong test: mỗi ngày một dòng RBC, số túi ngẫu nhiên có seed; ô số lượng ngày 10/01/2019 để trống
    (= không biết), nên ngày đó phải được điền và không chấm điểm.
    """
    monkeypatch.setattr("bloodcast.privacy.PRIVATE_REPORTS", tmp_path)
    rng = np.random.default_rng(0)
    d = pd.date_range("2018-01-01", "2019-03-31", freq="D")
    qty = rng.poisson(40 + 10 * (d.day_of_week < 5)) + 1
    log = tmp_path / "book.csv"
    pd.DataFrame(
        {
            "event_time": [f"{x.date()} 10:00" for x in d],
            "product": "RBC",
            "quantity": [
                "" if x == pd.Timestamp("2019-01-10") else str(q)
                for x, q in zip(d, qty)
            ],
        }
    ).to_csv(log, index=False)
    meta = {
        "contract_version": "0.3",
        "day_cutoff_local": "07:00",
        "row_unit": "quantity",
        "coverage_start": "2018-01-01",
        "coverage_end": "2019-03-31",
        "has_abo": False,
        "has_returns": False,
    }
    pipe = {
        "models": [],
        "source": {
            "name": "hospital_log",
            "path": str(log),
            "metadata": meta,
            "measure": "issued",
        },
        "validation": {"max_missing_days": 1},
        "features": {"lags": [1, 7], "rolling_windows": [7]},
    }
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")
    ops = {
        "pipeline_config": str(tmp_path / "pipe.yaml"),
        "target_series": "RBC_ALL",
        "display": {"series_label": "hồng cầu", "unit": "túi", "data_source": "sổ thử"},
        "quantiles": [0.1, 0.5, 0.9],
        "experiment": "ops-book",
        "store_name": "book",
        "model": {
            "kind": "residual_quantile",
            "base": "moving_average_7",
            "lookback_days": 90,
        },
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-02-28"},
        "monitoring": {
            "window_days": 14,
            "psi_window_days": 28,
            "psi_bins": 5,
            "psi_reference_days": 180,
            "psi_every_days": 7,
            "rules": {
                "score_ratio_warning": 1.5,
                "coverage_drop": 0.15,
                "psi_warning": 0.1,
                "psi_critical": 0.25,
            },
        },
        "retraining": {
            "schedule_days": 20,
            "min_days_between": 7,
            "trigger_rules": ["error_too_high"],
            "gate": {"days": 14, "refit_days": 7, "tolerance": 0.5},
            "shadow_days": 7,
        },
        "registered_model": "book_forecast",
        "store_dir": str(tmp_path / "ops"),
        "mlflow_tracking_uri": f"sqlite:///{tmp_path / 'mlflow.db'}",
    }
    path = tmp_path / "ops.yaml"
    path.write_text(yaml.safe_dump(ops), encoding="utf-8")
    old = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    mlflow.create_experiment("ops-book", artifact_location=str(tmp_path / "artifacts"))
    yield str(path), tmp_path
    mlflow.set_tracking_uri(old)


def test_book_log_loop_restarts_identically(book_ops_config):
    cfg, tmp = book_ops_config
    days = pd.date_range("2019-01-01", "2019-02-28", freq="D")
    a = load_context(cfg, reset=True, store_path=tmp / "a.db")
    a.registry.name = "a_model"
    bootstrap(a, days[0])
    st = a.store.get_state()
    assert (st["scorer"], st["target_series"], st["quantiles"]) == (
        "mean_pinball",
        "RBC_ALL",
        [0.1, 0.5, 0.9],
    )
    assert (st["score_unit"], st["display"]["series_label"]) == (
        "túi",
        "hồng cầu",
    )  # dashboard đọc từ state
    for T in days:
        run_day(a, T)
    one_go = _dump(a.store)

    b = load_context(cfg, reset=True, store_path=tmp / "b.db")
    bootstrap(b, days[0])
    for T in days[:25]:
        run_day(b, T)
    b.store.close()
    b2 = load_context(
        cfg, store_path=tmp / "b.db"
    )  # tiến trình mới: model load lại từ registry (pyfunc)
    catch_up(b2, days[-1])
    restarted = _dump(b2.store)

    events = [e["event"] for e in one_go["model_events"]]
    assert "gate_pass" in events or "gate_fail" in events, events
    assert {r["series"] for r in one_go["forecasts"]} == {"RBC_ALL"}
    assert "2019-01-10" not in {
        r["date"] for r in one_go["monitoring"]
    }  # ngày không biết số: không chấm điểm
    assert "2019-01-10" not in {
        r["date"] for r in one_go["actuals"]
    }  # và không ghi số điền như số thật
    assert all(r["lower"] <= r["forecast"] <= r["upper"] for r in one_go["forecasts"])
    for t in TABLES:
        strip = lambda rows: [
            {k: v for k, v in r.items() if k != "model_version"} for r in rows
        ]
        assert strip(restarted[t]) == strip(one_go[t]), t


def test_private_evaluations_stay_in_the_local_store_without_traces(book_ops_config, monkeypatch):
    cfg, tmp = book_ops_config
    monkeypatch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
    ops = yaml.safe_load(open(cfg, encoding="utf-8"))
    ops["experiment"] = "ops-book-new"
    open(cfg, "w", encoding="utf-8").write(yaml.safe_dump(ops))
    ctx = load_context(cfg)
    try:
        bootstrap(ctx, "2019-01-01")
        propose_challenger(ctx, ctx.ops["model"], as_of="2019-01-08")
        client = ctx.registry.client
        training = client.get_experiment_by_name("ops-book-new")
        evaluations = client.get_experiment_by_name("ops-book-new-evaluations")
        for experiment in (training, evaluations):
            assert str(tmp) in experiment.artifact_location  # PRIVATE_REPORTS in this test
        runs = client.search_runs([evaluations.experiment_id])
        assert {r.data.tags["phase"] for r in runs} == {"initial_validation", "quality_gate"}
        gate = next(r for r in runs if r.data.tags["phase"] == "quality_gate")
        assert {"predictions.csv", "fold-models.zip", "manifest.json"} <= {
            a.path for a in client.list_artifacts(gate.info.run_id)
        }
        mlflow.flush_trace_async_logging()
        ids = [e.experiment_id for e in client.search_experiments()]
        assert not client.search_traces(locations=ids)
        assert client.get_experiment_by_name("zenodo-2018-gates") is None
    finally:
        ctx.store.close()


def test_private_bundles_are_skipped_outside_private_storage(book_ops_config, tmp_path_factory):
    cfg, _ = book_ops_config
    outside = tmp_path_factory.mktemp("elsewhere")
    ops = yaml.safe_load(open(cfg, encoding="utf-8"))
    ops["experiment"] = "ops-book-outside"
    open(cfg, "w", encoding="utf-8").write(yaml.safe_dump(ops))
    mlflow.create_experiment("ops-book-outside", artifact_location=str(outside))
    ctx = load_context(cfg)
    try:
        bootstrap(ctx, "2019-01-01")
        client = ctx.registry.client
        run = client.search_runs(
            [client.get_experiment_by_name("ops-book-outside-evaluations").experiment_id]
        )[0]
        assert run.data.metrics["days"] > 0
        assert not list(outside.rglob("inputs.csv")) and not list(outside.rglob("training.csv"))
    finally:
        ctx.store.close()


def test_private_bundles_are_skipped_when_only_evaluations_are_outside(book_ops_config, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere")
    mlflow.create_experiment("ops-book-evaluations", artifact_location=outside.as_uri())
    ctx = load_context(book_ops_config[0])
    try:
        assert not ctx.save_bundles
        bootstrap(ctx, "2019-01-01")
        assert not list(outside.rglob("inputs.csv"))
    finally:
        ctx.store.close()


@pytest.mark.parametrize("fixture, sources", [("book_ops_config", 0), ("ops_config", 2)])  # the days it learned from, and those it was tried on
def test_only_zenodo_training_names_the_zenodo_dataset(request, fixture, sources):
    ctx = load_context(request.getfixturevalue(fixture)[0])
    try:
        bootstrap(ctx, "2019-01-01")
        client = ctx.registry.client
        run = client.get_run(client.get_model_version(ctx.registry.name, "1").run_id)
        assert len(run.inputs.dataset_inputs) == sources
        assert "training.csv" in {a.path for a in client.list_artifacts(run.info.run_id)}
    finally:
        ctx.store.close()


def test_private_operations_refuse_a_remote_mlflow_server(book_ops_config, monkeypatch):
    cfg, _ = book_ops_config
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow.example:5000")
    with pytest.raises(PrivacyError, match="local MLflow"):
        load_context(cfg)


def test_every_registered_version_records_its_source_and_code(ops_config):
    ctx = load_context(ops_config[0])
    try:
        bootstrap(ctx, "2019-01-01")
        run_id = ctx.registry.client.get_model_version("t_forecast", "1").run_id
        params = ctx.registry.client.get_run(run_id).data.params
        assert len(params["data_sha256"]) == len(params["code_sha256"]) == 64
        assert params["git_head"] and not {"source_sha256", "git_commit"} & set(params)  # each said once
        # Evaluations are recorded whether or not tracing is switched on.
        assert ctx.registry.client.get_experiment_by_name("ops-test-evaluations") is not None
    finally:
        ctx.store.close()


def _gate_events(ctx):
    return [json.loads(r["details"]) | {"date": r["date"]} for r in ctx.store.query(
        "SELECT date, details FROM model_events WHERE event IN ('gate_pass','gate_fail') ORDER BY rowid")]


def _always_alerting(cfg, retry):
    ops = yaml.safe_load(open(cfg, encoding="utf-8"))
    ops["monitoring"]["rules"]["score_ratio_warning"] = 0.01  # the error rule is open from the first full window
    ops["retraining"].update(schedule_days=None, min_days_between=7, retry_while_open=retry)
    ops["retraining"]["gate"]["tolerance"] = 50.0
    ops["retraining"]["shadow_days"] = 3
    ops["simulation"]["end"] = "2019-02-20"
    yaml.safe_dump(ops, open(cfg, "w", encoding="utf-8"))


@pytest.mark.parametrize("retry", [False, True])
def test_retry_while_open_reviews_again_only_when_enabled(ops_config, retry):
    cfg, _ = ops_config
    _always_alerting(cfg, retry)
    ctx = load_context(cfg)
    bootstrap(ctx, "2019-01-01")
    for day in pd.date_range("2019-01-01", "2019-02-20"):
        run_day(ctx, day)
    gates = _gate_events(ctx)
    assert ctx.store.get_state()["policy"]["retry_while_open"] is retry
    if not retry:
        assert len(gates) == 1 and "retry" not in gates[0]  # old histories keep their exact event shape
        return
    assert len(gates) >= 3 and gates[0]["retry"] is False and all(g["retry"] for g in gates[1:])
    assert all(g["reason"] == "alert:error_too_high" for g in gates)
    days = [pd.Timestamp(g["date"]) for g in gates]
    assert all((b - a).days >= 7 for a, b in zip(days, days[1:]))
    decided = {r["date"] for r in ctx.store.query("SELECT date FROM model_events WHERE event IN ('promote','reject')")}
    assert not decided & {g["date"] for g in gates[1:]}  # no retry on the night a shadow was decided
    ctx.store.close()


def test_an_error_in_the_served_range_stops_the_night_and_one_in_the_words_does_not(ops_config, monkeypatch):
    """The range is made once, where a failure is seen; only the description of the trace may fail quietly."""
    from bloodcast.ops import calibration, daily

    ctx = _traced(ops_config[0], monkeypatch, inference_sample_rate=1.0, retention_days=None)
    bootstrap(ctx, "2019-01-01")
    calls, serve = [], calibration.serve
    monkeypatch.setattr(calibration, "serve", lambda *a: calls.append(a) or serve(*a))
    with monkeypatch.context() as patch:
        patch.setattr(daily, "describe_trace", lambda *a: 1 / 0)
        run_day(ctx, "2019-01-01")
    assert len(calls) == 1 and ctx.store.query("SELECT served_lower FROM forecasts")[0]["served_lower"] is not None
    monkeypatch.setattr(calibration, "serve", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run_day(ctx, "2019-01-02")
    assert len(ctx.store.query("SELECT 1 FROM forecasts")) == 1
    ctx.store.close()
