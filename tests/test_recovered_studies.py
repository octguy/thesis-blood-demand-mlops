"""The recovered 2018 protocols log every trial to their own experiment."""
import importlib.util
from pathlib import Path

import mlflow
import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_a_trial_is_logged_to_its_study_even_when_another_experiment_became_active(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    spec = importlib.util.spec_from_file_location("_recovered", ROOT / "notebooks/_recovered.py")
    recovered = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recovered)
    uri = f"sqlite:///{tmp_path}/m.db"
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump({"mlflow_tracking_uri": uri, "pipeline_config": "configs/public/zenodo_daily.yaml"}))
    before = mlflow.get_tracking_uri()
    try:
        ops, name = recovered.start(str(config), "decision-hindsight")
        mlflow.set_experiment("replay")  # what load_context does
        recovered.trial(str(config), ops, "a decision", {"x": 1}, {"y": 2.0})
        client = mlflow.MlflowClient(uri)
        found = {e.name: [r.info.run_name for r in client.search_runs([e.experiment_id])] for e in client.search_experiments()}
    finally:
        mlflow.set_tracking_uri(before)
    assert found[name] == ["a decision"] and found["replay"] == []
