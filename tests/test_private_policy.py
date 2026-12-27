"""tools/run_private_dev.py and tools/run_private_policy.py: Dev from scratch on a private source, and what operation takes
from it. Made-up numbers only."""

import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_hospital_daily import source

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))

import run_private_dev as dev  # noqa: E402
import run_private_policy as tool  # noqa: E402

CFG = yaml.safe_load(dev.study.CONFIG.read_text(encoding="utf-8"))


def table(path, after):
    """A weekly pattern up to 30 September, a missing October, and `after` from 1 November on."""
    days = pd.date_range("2025-01-01", "2025-12-31")
    y = pd.Series(20 + 12 * (days.day_of_week < 5) + np.random.default_rng(1).integers(0, 3, len(days)), days)
    y[y.index >= "2025-11-01"] = after
    y = y[y.index.month != 10]
    pd.DataFrame({"date": y.index.strftime("%Y-%m-%d"), "red": y.to_numpy(), "plasma": 1}).to_csv(path, index=False)


@pytest.fixture
def private(tmp_path):
    table(tmp_path / "t.csv", 25)
    return {"policy": "C", "dev": {"choose_from": "2025-04-01", "score_from": "2025-07-01", "end": "2025-09-30"}, "start": "2025-11-01", "end": "2025-12-31", "untouched_from": None,
            "source": source(tmp_path / "t.csv"), "target_series": "RBC_ALL", "holidays_file": str(dev.study.ROOT / "configs/holidays_vn.yaml"), "output": str(tmp_path / "out")}


@pytest.fixture
def small():
    """The public study with two models, three settings each and no weather."""
    cfg = copy.deepcopy(CFG)
    cfg["features"]["exogenous"], cfg["windows"], cfg["bootstrap"]["draws"] = [], [30, 90, 0], 200
    cfg["predictors"]["candidates"] = {k: cfg["predictors"]["candidates"][k] for k in ("weekday", "short_lags")}
    cfg["models"] = {"ridge": {**cfg["models"]["ridge"], "grid": {"alpha": [1, 100, 1000]}}, "lasso": {**cfg["models"]["lasso"], "grid": {"alpha": [0.1, 1, 5]}}}
    return cfg


def test_dev_chooses_from_scratch_and_reads_nothing_of_the_operation(private, small, tmp_path):
    def once():
        with ThreadPoolExecutor(2) as pool:
            run = dev.Trials(pool, dev.load_frame(private, small), small["quantiles"])
            return dev.choose(run, small, private), pd.DataFrame(run.rows)

    found, rows = once()
    assert all("weekday_Monday" in v["columns"] for v in found["pool"].values())  # the pattern is weekly
    assert found["starting_model"] in small["models"] and found["cadence_days"] in (30, 90)
    assert rows[rows["stage"] == "2 tuning"].groupby("model").size().tolist() == [3, 3]
    assert set(rows[rows["stage"].isin(["1 predictors", "2 tuning"])]["to"]) == {"2025-06-30"} and rows["to"].max() == "2025-09-30"
    table(tmp_path / "t.csv", 900)
    again, _ = once()
    assert again == found


def test_dev_must_lie_before_the_operation(private, small):
    with pytest.raises(SystemExit, match="before the first day"):
        dev.load_frame({**private, "start": "2025-09-30"}, small)


def test_operation_takes_what_dev_chose_and_refuses_another_table(private, tmp_path):
    pool = {m: {"columns": ["dev_lag_1"], "params": dev.study.settings_grid(v["grid"])[0]} for m, v in CFG["models"].items()}
    (tmp_path / "out/dev").mkdir(parents=True)
    chosen = {"table_sha256": tool._file_sha256(private["source"]["path"]), "series": "RBC_ALL", "dev": private["dev"], "starting_model": "lasso", "cadence_days": 30, "pool": pool}
    (tmp_path / "out/dev/selected.yaml").write_text(yaml.safe_dump(chosen))
    s = tool.from_dev({"start": private["start"], "alert_level": 7}, private)
    assert (s["starting_model"], s["cadence_days"], s["alert_level"], set(s["specs"])) == ("lasso", 30, 7, set(CFG["models"]))
    table(tmp_path / "t.csv", 26)
    with pytest.raises(SystemExit, match="another table_sha256"):
        tool.from_dev(s, private)


def test_the_period_may_not_reach_the_days_kept_untouched(private):
    with pytest.raises(SystemExit, match="kept untouched"):
        tool.settings({**private, "untouched_from": "2025-12-31"})
    with pytest.raises(SystemExit, match="missing"):
        tool.settings({k: v for k, v in private.items() if k != "policy"})


def test_every_product_has_a_readable_model_name():
    assert set(tool.MODEL_NAMES) == set(tool.PRODUCTS) and all(n.endswith("-demand") and n == n.lower() and "_" not in n for n in tool.MODEL_NAMES.values())


def test_prepare_uses_production_mlflow_and_display_names(private, tmp_path, monkeypatch):
    # The locked values name the version of the public file, which is not in git. A private run puts its own source in its place.
    locked = yaml.safe_load((tool.study.study.ROOT / "reports/thesis_study/2_selected_models.yaml").read_text(encoding="utf-8"))
    monkeypatch.setattr(tool.study.study, "data_version", lambda: {"data_dvc_md5": locked["data_dvc_md5"], "data_dvc_folder_md5": "0" * 32, "data_sha256": "0" * 64})
    s = tool.settings(private)
    home = tmp_path / "run_c"
    config = tool.prepare(home, s, "C")
    ops = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert ops["experiment"] == "training"
    assert ops["registered_model"] == "red-cell-demand"
    assert ops["tracking_role"] == "production"
    assert ops["tracing"] == {"inference_sample_rate": 1.0, "retention_days": None}
    assert ops["display"]["series_label"] == "khối hồng cầu" and ops["display"]["unit"] == "túi"
    assert "source_nrows" not in ops
    # the same alerts for people as the public Production, beside the one alert that the policy acts on
    public = yaml.safe_load(tool.PRODUCTION.read_text(encoding="utf-8"))["monitoring"]
    assert ops["monitoring"] == {**public, "window_days": s["miss_window_days"], "rules": {**public["rules"], "upper_misses": s["alert_level"]}}
    tool.policies.check(ops)
    for name in "ABS":
        quiet = tool.study.read(tool.prepare(tmp_path / f"run_{name}", s, {"S": "S1"}.get(name, name)))
        tool.policies.check(quiet)
        assert set(quiet["monitoring"]["rules"]) == set(public["rules"]) - {"upper_misses"}
