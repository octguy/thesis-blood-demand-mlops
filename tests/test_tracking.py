"""Public study tracking on synthetic inputs and an isolated MLflow store."""

import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import mlflow
import numpy as np
import pandas as pd
import pytest

from bloodcast.study_review import publish_daily, publish_review, score_rows, set_note
from bloodcast.tracking import (
    PILOT_EXPERIMENT,
    PILOT_VIEW_KEY,
    pilot_view_tags,
    pilot_view_url,
    publish_gates,
    publish_selection,
    record,
    trace_work,
    tracked_attempt,
)


def test_engineering_daily_evidence_keeps_notes_and_rewind_curves_separate(tmp_path):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    exp = client.create_experiment("review", artifact_location=(tmp_path / "artifacts").as_uri())
    run = client.create_run(exp, tags={"mlflow.note.content": "User note"})
    run_id = run.info.run_id
    client.log_metric(run_id, "pinball", 4.2, step=0)
    source = pd.DataFrame({
        "date": ["2018-01-02", "2018-01-04"],
        "actual": [10, 4], "lower": [3, 4], "forecast": [5, 6], "upper": [9, 8],
        "served_lower": [2, 3], "served_upper": [10, 9],
    })
    first = score_rows(source, served=True)
    assert list(first.coverage) == [1, 1]
    for _ in range(2):
        publish_daily(client, client.get_run(run_id), first, "2018-01-01", allow_snapshot=True)
        set_note(client, client.get_run(run_id), "Review note")
    assert [m.step for m in client.get_metric_history(run_id, "daily_pinball")] == [1, 3]
    assert client.get_run(run_id).data.metrics["pinball"] == 4.2
    assert client.get_run(run_id).data.tags["mlflow.note.content"].count("User note") == 1
    assert client.get_run(run_id).data.tags["mlflow.note.content"].count("Review note") == 1
    publish_daily(client, client.get_run(run_id), first.iloc[:1], "2018-01-01", allow_snapshot=True)
    rewind = next(k for k in client.get_run(run_id).data.metrics if k.startswith("daily_pinball_"))
    assert [m.step for m in client.get_metric_history(run_id, rewind)] == [1]
    assert len(client.get_metric_history(run_id, "daily_pinball")) == 2


def test_gate_retry_and_missing_metrics(tmp_path):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    state = {
        "initial_version": "1",
        "runs": {"1": {"run_id": "seed"}},
        "policy": {"gate": {"refit_days": 7, "tolerance": 0.05}},
    }
    details = {
        "candidate_pinball": 4.5,
        "champion_pinball": 4,
        "gate_start": "2018-01-01",
        "gate_end": "2018-01-28",
        "gate_days": 28,
        "reason": "schedule",
        "model_kind": "ridge",
    }
    events = [
        {"date": "2018-01-29", "event": "gate_fail", "details": json.dumps(details)}
    ]
    for _ in range(2):
        publish_gates(client, "dev", state, events)
    exp = client.get_experiment_by_name("zenodo-2018-gates")
    (run,) = client.search_runs([exp.experiment_id])
    note = run.data.tags["mlflow.note.content"]
    assert "tối đa 5 %" in note and "chỉ học từ dữ liệu trước" in note and "chỉ được chạy thử" in note
    assert run.data.metrics["delta_pct"] == 12.5
    assert run.data.params["tolerance"] == "0.05"
    assert run.data.tags["verdict"] == "fail"
    assert client.search_registered_models() == []
    for params, metrics in [
        ({}, {"x": 1}),
        ({"x": 1}, {}),
        ({"x": 1}, {"x": float("nan")}),
    ]:
        with pytest.raises(ValueError):
            record(client, exp.experiment_id, "bad", params, metrics, {})


def _review_snapshot(path, initial, candidate, details):
    date = "2018-03-01"
    path.write_text(json.dumps({
        "env": "dev",
        "state": {
            "ops_start": date,
            "registered_model": "synthetic_demo",
            "runs": {
                "1": {"run_id": initial.info.run_id},
                "2": {"run_id": candidate.info.run_id},
            },
        },
        "monitoring": [{
            "date": date, "model_version": "2", "actual": 8, "lower": 5,
            "forecast": 7, "upper": 9, "served_lower": 5, "served_upper": 9,
        }],
        "events": [{"date": date, "model_version": "2", "event": "promote", "details": details}],
    }))
    return path


@pytest.mark.parametrize("details", [None, "null", '{"replaced": "1"}'])
def test_engineer_review_handles_null_decision_details(tmp_path, details):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    exp = client.create_experiment("training", artifact_location=(tmp_path / "training").as_uri())
    initial, candidate = client.create_run(exp), client.create_run(exp)
    snapshot = _review_snapshot(tmp_path / "snapshot.json", initial, candidate, details)

    publish_review(client, "", snapshots=[snapshot])

    note = client.get_run(candidate.info.run_id).data.tags["mlflow.note.content"]
    assert "Registry version 2" in note
    assert ("Previous champion" in note) == (details == '{"replaced": "1"}')


@pytest.mark.parametrize("tags, verdict", [
    ({"shadow_decision": "promote", "operational_status": "rolled_back"}, "Rolled back"),
    ({"shadow_decision": "shadow_abort", "operational_status": "shadow_aborted"}, "Shadow stopped"),
])
def test_engineer_review_reports_manual_decisions(tmp_path, tags, verdict):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    exp = client.create_experiment("training", artifact_location=(tmp_path / "training").as_uri())
    initial, candidate = client.create_run(exp), client.create_run(exp)
    for key, value in tags.items():
        client.set_tag(candidate.info.run_id, key, value)
    publish_review(client, "", snapshots=[_review_snapshot(tmp_path / "s.json", initial, candidate, None)])
    note = client.get_run(candidate.info.run_id).data.tags["mlflow.note.content"]
    assert f"**Verdict.** {verdict}." in note
    assert "Review the promoted version" not in note


@pytest.mark.parametrize("linkage", ["legacy", "ambiguous", "identified", "explicit", "contradictory"])
def test_engineer_review_links_same_day_gate_by_training_evidence(tmp_path, monkeypatch, linkage):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    training = client.create_experiment("training", artifact_location=(tmp_path / "training").as_uri())
    gates = client.create_experiment("zenodo-2018-gates", artifact_location=(tmp_path / "gates").as_uri())
    initial, candidate, other_seed = [client.create_run(training) for _ in range(3)]
    date = "2018-03-01"
    client.log_param(initial.info.run_id, "evaluation", "initial_validation")
    client.log_param(initial.info.run_id, "as_of", date)
    details = {
        "candidate_pinball": 2, "champion_pinball": 3, "gate_start": "2018-02-01",
        "gate_end": "2018-02-28", "gate_days": 28, "reason": "schedule",
        "model_kind": "ridge", "candidate_spec": {"kind": "ridge"},
    }
    has_id = linkage in {"identified", "contradictory"}
    if linkage != "explicit":
        client.log_param(candidate.info.run_id, "evaluation", "quality_gate")
    for key, value in {
        "as_of": date, "evaluation_start": details["gate_start"],
        "evaluation_end": details["gate_end"], "model_kind": "ridge", "reason": "schedule",
        **({"gate_id": "correct-attempt"} if has_id else {}),
    }.items():
        client.log_param(candidate.info.run_id, key, value)
    client.log_metric(candidate.info.run_id, "backtest_pinball", 2.0002)
    client.log_metric(candidate.info.run_id, "gate_champion_pinball", 3.0004)
    state = {
        "initial_version": "1",
        "runs": {"1": {"run_id": initial.info.run_id}},
        "policy": {"gate": {"refit_days": 7, "tolerance": 0.05}},
    }

    def gate(verdict, parameters, *, gate_state=state, attempt=None):
        publish_gates(client, "dev", gate_state, [
            {"date": date, "event": f"gate_{verdict}", "details": json.dumps(parameters)},
        ], files=lambda _: {"gate-id.json": json.dumps(attempt).encode()} if attempt else None)

    gate("pass", details, attempt="correct-attempt" if has_id else None)
    (correct,) = client.search_runs([gates])
    gate("pass", {**details, "candidate_pinball": 2.1})
    other = next(run for run in client.search_runs([gates]) if run.info.run_id != correct.info.run_id)
    gate("pass", details, gate_state={**state, "runs": {"1": {"run_id": other_seed.info.run_id}}})
    if linkage == "ambiguous" or has_id:
        gate("pass", {**details, "candidate_spec": {"kind": "ridge", "columns": ["lag_1"]}},
             attempt="other-attempt" if has_id else None)
    gate("fail", {**details, "candidate_pinball": 7})
    if linkage in {"explicit", "contradictory"}:
        source = correct if linkage == "explicit" else other
        client.set_tag(candidate.info.run_id, "source_gate_run_id", source.info.run_id)
    client.set_tag(initial.info.run_id, "source_gate_run_id", correct.info.run_id)
    assert len(client.search_runs([gates])) == (5 if linkage == "ambiguous" or has_id else 4)

    search_runs = client.search_runs

    def small_pages(experiment_ids, *args, **kwargs):
        return search_runs(experiment_ids, *args, **{**kwargs, "max_results": 1})

    snapshot = _review_snapshot(tmp_path / "snapshot.json", initial, candidate, None)
    monkeypatch.setattr(client, "search_runs", small_pages)
    publish_review(client, "", snapshots=[snapshot])

    note = client.get_run(candidate.info.run_id).data.tags["mlflow.note.content"]
    if linkage in {"ambiguous", "contradictory"}:
        assert "Gate evidence" not in note
    else:
        assert f"/runs/{correct.info.run_id})" in note
        assert "Pass. 2.000 versus 3.000" in note
    initial_note = client.get_run(initial.info.run_id).data.tags["mlflow.note.content"]
    assert "Gate evidence" not in initial_note


def test_version_scores_pair_the_same_days():
    version_scores = runpy.run_path("tools/track_zenodo.py")["version_scores"]
    frame = pd.DataFrame(
        {
            "target_date": ["a", "b", "b"],
            "role": ["champion", "champion", "challenger"],
            "model_version": [1, 1, 2],
            "lower": [1, 1, 1],
            "forecast": [1, 1, 2],
            "upper": [1, 1, 3],
        }
    )
    actual = pd.Series([10, 2], index=["a", "b"])
    (_, served, _), (_, shadow, dates) = version_scores(frame, actual)
    assert served["served_days"] == 2 and shadow["served_days"] == 0
    assert shadow["champion_pinball"] == pytest.approx(0.5)
    assert shadow["shadow_pinball"] == pytest.approx(0.2 / 3)
    assert dates == {"shadow_start": "b", "shadow_end": "b"}
    with pytest.raises(ValueError, match="Ambiguous"):
        list(version_scores(pd.concat([frame, frame]), actual))


def test_fit_published_once_per_input_set(monkeypatch):
    logs = []
    monkeypatch.setattr("bloodcast.tracking.experiment", lambda client, group: group)
    monkeypatch.setattr(
        "bloodcast.tracking.record",
        lambda client, group, name, params, metrics, tags, **kw: logs.append(
            (group, params, metrics)
        ),
    )
    reports = {
        "shortlists": pd.DataFrame({"Primary predictors": ["x"]}, index=["m"]),
        "conditional": pd.DataFrame(),
        "selection": pd.DataFrame(
            {"Pinball": [2.0], "Below Q10 %": [10.0], "Above Q90 %": [10.0]},
            index=["m"],
        ),
        "enrichment": pd.DataFrame(
            {
                "Gain [95% interval]": ["Same inputs", "gain"],
                "Variant": ["a", "b"],
                "Additions": ["None", "y"],
                "Shortlist pinball": [2.0, 2.0],
                "Variant pinball": [2.0, 1.0],
                "Δ MAE": [0.0, -1.0],
                "Δ coverage (pp)": [0.0, 1.0],
            },
            index=["m", "m"],
        ),
    }
    fits = [
        ("m", ["x"], {"pinball": 2.0}),
        ("m", ["y", "x"], {"pinball": 1.0}),
        ("m", [], {"pinball": 4.0}),
    ]
    publish_selection(
        None,
        reports,
        {},
        {"m": {"kind": "test", "params": {"seed": 42}}},
        fits,
        {"refit_every_days": 30},
    )
    assert [g for g, _, _ in logs] == ["selection", "enrichment", "screening"]
    assert all(p["hp_seed"] == 42 and p["refit_every_days"] == 30 for _, p, _ in logs)
    assert logs[1][2]["gain_pct"] == 50


def test_shared_backtest_view_shows_parent_counts_and_child_scores(tmp_path):
    from bloodcast.tracking import experiment

    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    exp = client.get_experiment(experiment(client, "backtest"))
    columns = json.loads(json.loads(exp.tags["mlflow.sharedViewState.bloodcast"])["state"])["selectedColumns"]
    assert {
        "params.`git_commit`",
        "metrics.`model_evaluations`",
        "metrics.`interval_evaluations`",
        "metrics.`pinball`",
    } <= set(columns)


def test_failed_attempt_trace_is_linked_and_omits_error_payload(tmp_path, monkeypatch):
    uri = mlflow.get_tracking_uri()
    monkeypatch.delenv("MLFLOW_EXPERIMENT_ID", raising=False)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    # An earlier test's set_experiment outlives its store; nested runs would look for that experiment here.
    monkeypatch.setattr("mlflow.tracking.fluent._active_experiment_id", None)
    try:
        mlflow.set_tracking_uri(f"sqlite:///{tmp_path}/tracking.db")
        client = mlflow.MlflowClient()
        experiment = client.create_experiment("trace-test")
        with (
            pytest.raises(ValueError, match="sensitive input"),
            mlflow.start_run(experiment_id=experiment) as run,
            trace_work("candidate evaluation", enabled=True, run_id=run.info.run_id),
        ):
            raise ValueError("sensitive input")
        mlflow.flush_trace_async_logging()
        assert client.get_run(run.info.run_id).info.status == "FAILED"
        (trace,) = client.search_traces(locations=[experiment])
        assert trace.info.state == "ERROR"
        assert run.info.run_id in trace.to_json()
        assert "sensitive input" not in trace.to_json()
        with tracked_attempt(experiment_id=experiment) as study:
            with (
                pytest.raises(KeyboardInterrupt),
                tracked_attempt(nested=True) as stopped,
            ):
                raise KeyboardInterrupt
            assert mlflow.active_run().info.run_id == study.info.run_id
            with tracked_attempt(nested=True) as retry:
                pass
        assert client.get_run(study.info.run_id).info.status == "FINISHED"
        assert client.get_run(stopped.info.run_id).info.status == "KILLED"
        assert client.get_run(retry.info.run_id).info.status == "FINISHED"
    finally:
        mlflow.set_tracking_uri(uri)


def test_trace_retention_requires_the_sampled_inference_marker():
    from bloodcast.tracking import prune_inference_traces as prune

    client = Mock()
    client.get_experiment_by_name.return_value = SimpleNamespace(
        experiment_id="9", tags={"bloodcast.trace_retention": "inference-30d"}
    )
    assert prune(client, "public-inference")[1] is None
    client.delete_traces.assert_not_called()
    cutoff, _ = prune(client, "public-inference", apply=True)
    client.delete_traces.assert_called_once_with("9", max_timestamp_millis=cutoff)
    with pytest.raises(ValueError, match="inference experiment"):
        prune(client, "pilot", apply=True)


def test_kept_traces_are_never_deleted(tmp_path, monkeypatch, capsys):
    import yaml

    from bloodcast import flows

    client = Mock()
    client.get_experiment_by_name.return_value = SimpleNamespace(
        experiment_id="9", tags={"bloodcast.trace_retention": "keep"})
    monkeypatch.setattr(flows, "MlflowClient", lambda *_: client)
    log = Mock()
    monkeypatch.setattr(flows, "get_run_logger", lambda: log)
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump({"experiment": "prod", "mlflow_tracking_uri": "sqlite:///unused.db"}))
    assert flows.retention_flow.fn(str(config)) == 0
    assert "kept" in str(log.info.call_args)
    tool = runpy.run_path("tools/prune_inference_traces.py")
    tool["main"].__globals__["MlflowClient"] = lambda **_: client
    monkeypatch.setattr("sys.argv", ["prune", "--tracking-uri", "x", "--experiment", "prod-inference", "--apply"])
    tool["main"]()
    assert "kept" in capsys.readouterr().out
    client.delete_traces.assert_not_called()


def test_a_config_that_keeps_traces_beats_a_stale_tag(tmp_path, monkeypatch):
    import yaml

    from bloodcast import flows

    client, log = Mock(), Mock()
    client.get_experiment_by_name.return_value = SimpleNamespace(
        experiment_id="9", tags={"bloodcast.trace_retention": "inference-30d"})
    monkeypatch.setattr(flows, "MlflowClient", lambda *_: client)
    monkeypatch.setattr(flows, "get_run_logger", lambda: log)
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump({"experiment": "prod", "mlflow_tracking_uri": "sqlite:///unused.db",
                                      "tracing": {"retention_days": None}}))
    assert flows.retention_flow.fn(str(config)) == 0
    assert "kept" in str(log.info.call_args)
    client.delete_traces.assert_not_called()


@pytest.mark.parametrize("tag, tracing, lost_race, after", [
    ("keep", None, False, "keep"),  # an older configuration never unprotects kept traces
    ("keep", None, True, "keep"),
    ("inference-30d", {"retention_days": None}, False, "keep"),
    ("inference-30d", {"retention_days": None}, True, "keep"),
    ("inference-30d", None, False, "inference-30d"),
])
def test_the_retention_tag_only_moves_towards_keeping(tag, tracing, lost_race, after):
    from bloodcast.ops.evidence import auxiliary_experiment

    experiment = SimpleNamespace(experiment_id="9", tags={"bloodcast.trace_retention": tag})
    parent = SimpleNamespace(artifact_location="mlflow-artifacts:/1")
    seen = iter([None, parent, experiment] if lost_race else [experiment])
    client = Mock()
    client.get_experiment_by_name.side_effect = lambda _: next(seen)
    client.create_experiment.side_effect = mlflow.exceptions.MlflowException("exists")
    client.set_experiment_tag.side_effect = lambda _, key, value: experiment.tags.update({key: value})
    ctx = SimpleNamespace(ops={"experiment": "prod", **({"tracing": tracing} if tracing else {})},
                          registry=SimpleNamespace(client=client))
    assert auxiliary_experiment(ctx, "inference") == "9"
    assert experiment.tags["bloodcast.trace_retention"] == after


def test_scheduled_retention_targets_only_the_configured_inference_experiment(tmp_path, monkeypatch):
    import yaml
    from mlflow import MlflowClient

    from bloodcast import flows

    config = tmp_path / "ops.yaml"
    config.write_text(
        yaml.safe_dump({"experiment": "ops-public", "mlflow_tracking_uri": "sqlite:///unused.db"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'mlflow.db'}")
    client = MlflowClient(f"sqlite:///{tmp_path / 'mlflow.db'}")
    monkeypatch.setattr(flows, "get_run_logger", lambda: Mock())
    assert flows.retention_flow.fn(str(config)) is None  # tracing never ran
    client.create_experiment(
        "ops-public-inference", tags={"bloodcast.trace_retention": "inference-30d"}
    )
    assert flows.retention_flow.fn(str(config)) == 0


def test_pilot_source_rejects_a_symlink_outside_public_data(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "notebooks"))
    pilot = runpy.run_path("notebooks/track_model_pilot.py")
    public_path = tmp_path / pilot["DATA_RELATIVE"]
    public_path.parent.mkdir(parents=True)
    profile = Path("configs/public/zenodo_daily.yaml")
    (tmp_path / profile).parent.mkdir(parents=True)
    (tmp_path / profile).write_bytes(profile.read_bytes())
    elsewhere = tmp_path / "outside-public-data.csv"
    elsewhere.write_text("sentinel", encoding="utf-8")
    public_path.symlink_to(elsewhere)
    with pytest.raises(ValueError, match="approved path without symlinks"):
        pilot["source_snapshot"](tmp_path, tmp_path / "staging")
    assert not (tmp_path / "staging").exists()


def test_weekday_pilot_logs_replayable_model_and_native_view(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / "notebooks"))
    pilot = runpy.run_path(str(root / "notebooks/track_model_pilot.py"))
    product = pilot["PRODUCT"]
    dates = pd.date_range("2017-11-01", "2018-02-04")
    counts = pd.Series(10.0 + dates.day_of_week, index=dates, name="demand")
    holidays = [
        {"name": "Synthetic holiday", "start": "2018-01-10", "end": "2018-01-11"}
    ]
    runner = pilot["StudyRunner"].from_sources(
        {product: (counts, None, holidays, "2018-01-01", "2018-02-05")}
    )
    dataset = mlflow.data.from_pandas(counts.reset_index(), name="synthetic counts")
    prior_uri = mlflow.get_tracking_uri()
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    try:
        mlflow.set_tracking_uri(f"sqlite:///{tmp_path}/pilot.db")
        client = mlflow.MlflowClient()
        experiment = client.create_experiment(
            PILOT_EXPERIMENT,
            artifact_location=(tmp_path / "artifacts").as_uri(),
            tags=pilot_view_tags(),
        )
        with mlflow.start_run(experiment_id=experiment) as study:
            pilot["candidate"](
                client,
                runner,
                "weekday_avg",
                runner.families[product]["Weekday"],
                tmp_path,
                dataset,
                root / "requirements.lock.txt",
            )
        (run,) = client.search_runs(
            [experiment], f"tags.mlflow.parentRunId = '{study.info.run_id}'"
        )
        assert run.info.status == "FINISHED"
        (logged,) = client.search_logged_models(experiment_ids=[experiment])
        assert logged.source_run_id == run.info.run_id
        pinball = next(metric for metric in logged.metrics if metric.key == "pinball")
        assert pinball.value == pytest.approx(run.data.metrics["pinball"])
        assert pinball.dataset_digest == dataset.digest
        assert any(
            item.dataset.digest == dataset.digest for item in run.inputs.dataset_inputs
        )

        with ZipFile(
            client.download_artifacts(run.info.run_id, "fold-models.zip")
        ) as archive:
            folds = json.loads(archive.read("folds.json"))
        assert len(folds) == 2
        forecast_date = folds[-1]["validation_start"]
        model = mlflow.pyfunc.load_model(f"models:/{logged.model_id}")
        predicted = model.predict(pd.DataFrame({"forecast_date": [forecast_date]}))
        table = pd.read_csv(
            client.download_artifacts(run.info.run_id, "predictions.csv")
        )
        expected = table.loc[
            table.date == forecast_date, ["lower", "forecast", "upper"]
        ]
        np.testing.assert_allclose(predicted, expected.to_numpy(), rtol=1e-8, atol=1e-8)

        tags = client.get_experiment(experiment).tags
        view = json.loads(tags[f"mlflow.sharedViewState.{PILOT_VIEW_KEY}"])
        state = json.loads(view["state"])
        assert view["name"] == "Pilot comparison"
        assert state["orderByKey"] == "metrics.`pinball`" and state["orderByAsc"]
        assert [chart["type"] for chart in state["compareRunCharts"]] == [
            "BAR",
            "SCATTER",
            "LINE",
        ]
        link = urlsplit(
            pilot_view_url("http://mlflow.example/", experiment, charts=True)
        )
        path, query = link.fragment.split("?", 1)
        assert path == f"/experiments/{experiment}/runs"
        assert parse_qs(query)["viewStateShareKey"] == [PILOT_VIEW_KEY]
        assert parse_qs(query)["compareRunsMode"] == ["CHART"]
    finally:
        mlflow.set_tracking_uri(prior_uri)


def test_apply_study_views_preserves_runs_notes_and_other_views(tmp_path):
    from bloodcast.tracking import ARTIFACT_TAG, experiment, study_inventory

    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/tracking.db")
    exp = experiment(client, "selection")
    client.set_experiment_tag(exp, "mlflow.note.content", "Researcher's original note.")
    client.set_experiment_tag(exp, "mlflow.sharedViewState.personal", "existing view")
    older = client.create_run(exp, start_time=1000, tags={"study_id": "first"})
    newest = client.create_run(exp, start_time=2000, tags={"study_id": "second", ARTIFACT_TAG: "1"})
    failed = client.create_run(exp, start_time=3000, tags={"study_id": "failed"})
    for run in (older, newest):
        for key, value in {
            "dataset": "Zenodo 14651033", "series": "platelet_total",
            "evaluation_start": "2018-01-01", "evaluation_end": "2018-12-31",
        }.items():
            client.log_param(run.info.run_id, key, value)
        client.set_terminated(run.info.run_id)
    client.set_terminated(failed.info.run_id, "FAILED")
    before = client.get_experiment(exp).tags

    (preview,) = study_inventory(client)
    assert (preview["finished"], preview["manifests"]) == (2, 1)
    assert client.get_experiment(exp).tags == before

    study_inventory(client, apply=True)
    tags = client.get_experiment(exp).tags
    assert tags["mlflow.note.content"].startswith("Researcher's original note.")
    assert "2 finished · 1 with artifact manifests" in tags["mlflow.note.content"]
    assert tags["mlflow.sharedViewState.personal"] == "existing view"
    view = json.loads(tags["mlflow.sharedViewState.bloodcast"])
    state = json.loads(view["state"])
    assert view["name"] == "Chọn mô hình"
    assert [run.info.run_id for run in client.search_runs([exp], state["searchFilter"])] == [
        newest.info.run_id
    ]
    assert state["orderByKey"] == "metrics.`pinball`"
    assert [chart["type"] for chart in state["compareRunCharts"]] == ["BAR", "SCATTER", "LINE"]
    study_inventory(client, apply=True)
    assert client.get_experiment(exp).tags == tags
    for run in (older, newest, failed):
        assert client.get_run(run.info.run_id).data.tags == run.data.tags


def test_environment_snapshot_is_complete_stable_and_holds_no_secret(monkeypatch):
    from bloodcast.tracking import environment_snapshot

    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "xyz-secret")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    monkeypatch.setenv("BLOODCAST_IMAGE_ID", "sha256:abc")
    monkeypatch.setenv("BLOODCAST_DOCKER_SERVER", "29.0.0")
    environment_snapshot.cache_clear()
    try:
        snap = environment_snapshot()
        assert {"packages", "python", "platform", "machine", "cpu_model", "libc", "threads", "blas", "os_packages",
                "image_id", "docker_server"} == snap.keys()
        assert snap["packages"]["mlflow"] == mlflow.__version__ and len(snap["packages"]) > 50
        assert snap["threads"]["OMP_NUM_THREADS"] == "1" and set(snap["threads"]) == {"OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"}
        assert snap["image_id"] == "sha256:abc" and snap["docker_server"] == "29.0.0"
        assert snap["cpu_model"] and snap["blas"] and set(snap["os_packages"]) == {"libgomp1", "git"}
        assert "xyz-secret" not in json.dumps(snap)
        environment_snapshot.cache_clear()
        import lightgbm  # noqa: F401  (a library loaded later must not change the record)

        assert environment_snapshot() == snap
    finally:
        environment_snapshot.cache_clear()
