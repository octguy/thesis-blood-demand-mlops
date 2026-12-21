"""Public study tracking on synthetic inputs and an isolated MLflow store."""

import json
import runpy

import mlflow
import pandas as pd
import pytest

from bloodcast.tracking import publish_gates, publish_selection, record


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
    columns = json.loads(exp.tags["mlflow.sharedViewState.bloodcast"])[
        "selectedColumns"
    ]
    assert {
        "params.`git_commit`",
        "metrics.`model_evaluations`",
        "metrics.`interval_evaluations`",
        "metrics.`pinball`",
    } <= set(columns)
