"""Execution checks for artifact manifests, retained fold models, and recovery retries."""

import hashlib
import json
from zipfile import ZipFile

import cloudpickle
import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast.artifacts import FoldArchive
from bloodcast.backtest import rolling_origin
from bloodcast.ops import evidence
from bloodcast.ops.store import Store
from bloodcast.pipeline import run
from bloodcast.privacy import PrivacyError
from bloodcast.tracking import experiment, record


def test_fold_archive_replays_saved_predictions(tmp_path):
    date = pd.date_range("2018-01-01", periods=24)
    frame = pd.DataFrame(
        {"y": np.arange(24.0), "lag_1": np.arange(24.0) - 1}, index=date
    )
    path = tmp_path / "models.zip"
    spec = {"name": "naive"}
    expected = rolling_origin(frame, spec, "2018-01-12", 4)
    with FoldArchive(path) as capture:
        actual = rolling_origin(frame, spec, "2018-01-12", 4, capture=capture)
    pd.testing.assert_frame_equal(expected, actual)
    with ZipFile(path) as archive:
        folds = json.loads(archive.read("folds.json"))
        assert len(folds) == 4
        for fold in folds:
            assert fold["train_end"] < fold["validation_start"]
            prefix = f"folds/{fold['fold']:03d}"
            restored = cloudpickle.loads(archive.read(f"{prefix}/model.pkl"))
            inputs = cloudpickle.loads(archive.read(f"{prefix}/evaluation.pkl"))
            np.testing.assert_array_equal(restored.predict(inputs), inputs.lag_1)


def test_backfill_adds_artifacts_to_original_run(tmp_path):
    client = mlflow.MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/mlflow.db")
    exp = experiment(client, "gates")
    run_id = record(
        client, exp, "gate", {"days": 1}, {"pinball": 1}, {"origin": "test"}
    )
    data = b"date,actual,forecast\n2018-01-01,2,3\n"
    added = record(
        client,
        exp,
        "gate",
        {"days": 1},
        {"pinball": 1},
        {"origin": "test"},
        artifacts={"predictions.csv": data},
    )
    assert added == run_id
    assert len(client.search_runs([exp])) == 1
    path = client.download_artifacts(run_id, "manifest.json", str(tmp_path))
    manifest = json.loads(open(path).read())
    assert (
        manifest["files"]["predictions.csv"]["sha256"]
        == hashlib.sha256(data).hexdigest()
    )
    assert {
        "predictions.csv",
        "parameters.json",
        "metrics.json",
        "evaluation.png",
    } <= manifest["files"].keys()


def test_private_pipeline_rejects_remote_tracking_before_ingestion(
    tmp_path, monkeypatch
):
    from bloodcast import privacy

    monkeypatch.setattr(privacy, "PRIVATE_REPORTS", tmp_path)
    config = tmp_path / "hospital.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "source": {"name": "hospital_log"},
                "features": {},
                "output_dir": str(tmp_path),
            }
        )
    )
    with pytest.raises(PrivacyError, match="local MLflow"):
        run(str(config), tracking_uri="https://tracking.invalid")


def test_gate_evidence_participates_in_store_transaction(tmp_path):
    from types import SimpleNamespace
    from bloodcast.ops.scoring import QuantileScore

    dates = pd.DatetimeIndex(["2018-01-01"])
    y = pd.Series([7.0], index=dates)
    q = [0.1, 0.5, 0.9]
    pred = pd.DataFrame([[5, 7, 9]], index=dates, columns=q)
    store = Store(tmp_path / "ops.db")
    try:
        store.set_state({"runs": {"1": {"run_id": "seed"}}})
        store.commit()
        ctx = SimpleNamespace(
            quantiles=q, total=y, scorer=QuantileScore(y, q), store=store
        )
        store.event("2018-01-02", "gate_pass", "candidate")
        evidence.stage_gate(ctx, {"configuration.json": b"{}"}, "1", pred, pred, True)
        (row,) = store.query("SELECT files FROM gate_evidence")
        files = evidence.gate_files(row)
        assert files["predictions.csv"].startswith(b"date,lower,forecast,upper")
        assert json.loads(files["decision.json"])["champion_run"] == "seed"
        store.conn.rollback()
        assert store.query("SELECT * FROM gate_evidence") == []
        assert store.query("SELECT * FROM model_events") == []
    finally:
        store.close()


def test_pipeline_populates_parent_children_and_interval(tmp_path, monkeypatch):
    from bloodcast import sources

    dates = pd.date_range("2018-01-01", periods=75)
    data = sources.SourceData(
        pd.DataFrame({"date": dates, "y": np.arange(75.0) + 10, "series": "demo"})
    )
    monkeypatch.setattr(sources, "load", lambda cfg: data)
    source = tmp_path / "source.csv"
    data.demand.to_csv(source, index=False)
    config = tmp_path / "public.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "source": {"name": "zenodo_platelet", "path": str(source)},
                "experiment": "test-artifacts",
                "output_dir": str(tmp_path / "results"),
                "validation": {"max_missing_days": 0},
                "series": ["demo"],
                "features": {},
                "models": [
                    {
                        "name": "lo",
                        "kind": "residual_quantile",
                        "base": "moving_average_7",
                        "quantile": 0.1,
                    },
                    {
                        "name": "hi",
                        "kind": "residual_quantile",
                        "base": "moving_average_7",
                        "quantile": 0.9,
                    },
                ],
                "ranges": [{"name": "80", "lower": "lo", "upper": "hi"}],
                "backtest": {"test_start": "2018-03-01", "refit_every_days": 7},
            }
        )
    )
    uri = f"sqlite:///{tmp_path}/mlflow.db"
    prior_uri = mlflow.get_tracking_uri()
    try:
        run(str(config), tracking_uri=uri)
        client = mlflow.MlflowClient(tracking_uri=uri)
        exp = client.get_experiment_by_name("test-artifacts")
        found = {
            row.info.run_name: row.info.run_id
            for row in client.search_runs([exp.experiment_id])
        }
        assert len(found) == 4
        expected = {
            "pipeline": {"child-runs.json", "metrics.csv", "validation.csv"},
            "demo/lo": {"inputs.csv", "fold-models.zip", "evaluation.png"},
            "demo/hi": {"inputs.csv", "fold-models.zip", "evaluation.png"},
            "range/demo/80": {"component-runs.json", "evaluation.png"},
        }
        for name, needed in expected.items():
            actual = {f.path for f in client.list_artifacts(found[name])}
            assert needed | {"predictions.csv", "manifest.json"} <= actual
    finally:
        mlflow.set_tracking_uri(prior_uri)


def test_study_inventory_counts_finished_runs_and_manifests_after_pagination():
    from types import SimpleNamespace

    from bloodcast.tracking import ARTIFACT_TAG, FINISHED, study_inventory

    names = {
        "ops-public-zenodo-dev2018": "2",
        "zenodo-2018-screening": "9",
        "separate-study": "11",
    }

    class Page(list):
        def __init__(self, tag_sets, token=None):
            super().__init__(
                SimpleNamespace(data=SimpleNamespace(tags=tags)) for tags in tag_sets
            )
            self.token = token

    class Client:
        def __init__(self):
            self.calls = []

        def get_experiment_by_name(self, name):
            if name in names:
                return SimpleNamespace(name=name, experiment_id=names[name], lifecycle_stage="active")
            return None

        def search_runs(self, experiment_ids, filter_string, max_results, page_token):
            assert filter_string == FINISHED
            assert max_results == 1000
            self.calls.append((experiment_ids, page_token))
            if experiment_ids == ["9"] and page_token is None:
                return Page([{ARTIFACT_TAG: "1"}], token="rest")
            return Page([{}])

    client = Client()
    overview = study_inventory(client, public_url="https://mlflow.example")
    assert client.calls == [(["2"], None), (["9"], None), (["9"], "rest")]
    assert [(r["finished"], r["manifests"]) for r in overview] == [(1, 0), (2, 1)]
    assert "/experiments/9/runs" in overview[1]["url"]
