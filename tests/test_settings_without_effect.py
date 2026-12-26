"""The proof behind the entries of decisions.yaml with the basis "no effect" and a test as their source."""

import os
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_basis_study import demand_file

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_basis_study as basis  # noqa: E402

study = basis.study
CFG = yaml.safe_load(study.CONFIG.read_text(encoding="utf-8"))
POOL = yaml.safe_load((ROOT / "reports/thesis_study/2_selected_models.yaml").read_text(encoding="utf-8"))["pool"]
READ = ["y", CFG["target_anchor"], *dict.fromkeys(c for g in (CFG["predictors"]["initial"], *CFG["predictors"]["candidates"].values(), *(m["columns"] for m in POOL.values())) for c in g)]


@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    """Synthetic demand and weather of 2016 to 2018, as many days as in the real file."""
    path, patch = tmp_path_factory.mktemp("d") / "d.csv", pytest.MonkeyPatch()
    demand_file(path)
    patch.setattr(study, "DATA", path)
    yield basis.load_raw(CFG, "2018-12-31")
    patch.undo()


@pytest.mark.parametrize("sums", [[], [28]])
def test_the_rolling_sum_reaches_no_model(raw, sums):
    """No model of the study, and no group that step 1 could choose, reads a rolling sum, and the days stay the same."""
    assert not [c for c in READ if c.startswith("roll_sum")]
    pd.testing.assert_frame_equal(basis.features(CFG, raw, rolling_sums=sums)[READ], basis.features(CFG, raw)[READ])


def test_a_longer_limit_on_the_distance_to_a_holiday_reaches_no_model(raw):
    """The models read only whether a holiday is 1 to 7 days away, so every limit above 7 gives the same columns."""
    now = basis.features(CFG, raw)[READ]
    for days in (8, 28, 60):
        pd.testing.assert_frame_equal(basis.features(CFG, raw, holiday_window_days=days)[READ], now)
    assert not basis.features(CFG, raw, holiday_window_days=7)[READ].equals(now)


FIT = """
import os, pickle, sys
import numpy as np
from bloodcast.models import make_model
specs, train, days = pickle.load(open(sys.argv[1], "rb"))
threads = lambda: len(os.listdir("/proc/self/task"))
make_model(specs[0][1]).fit(train)
alone, made = threads(), {}
for n, spec in specs:
    made[n] = np.asarray(make_model(spec).fit(train).predict(days))
pickle.dump((made, threads() - alone), open(sys.argv[2], "wb"))
"""


@pytest.mark.parametrize("model", ["lightgbm", "xgboost"])
def test_the_number_of_threads_leaves_the_forecasts_alone(raw, tmp_path, model):
    """In a process of its own: the study tools set OMP_NUM_THREADS=1, and XGBoost then runs one thread whatever n_jobs says."""
    frame, info, base = basis.features(CFG, raw), POOL[model], CFG["models"][model]["base"]
    assert base["params"]["n_jobs"] == 1
    specs = [(n, study.model_spec(model, base, info["columns"], CFG["quantiles"], {**info["params"], "n_jobs": n})) for n in (1, 2, 4)]
    (tmp_path / "in").write_bytes(pickle.dumps((specs, frame.loc[:"2017-12-31"], frame.loc["2018-01-01":])))
    subprocess.run([sys.executable, "-W", "ignore", "-c", FIT, tmp_path / "in", tmp_path / "out"], check=True, env={**os.environ, "OMP_NUM_THREADS": "4", "OMP_WAIT_POLICY": "passive", "OPENBLAS_NUM_THREADS": "1", "PYTHONPATH": str(ROOT / "src")})
    made, more_threads = pickle.loads((tmp_path / "out").read_bytes())
    assert made[1].shape == (365, 3) and np.ptp(made[1][:, 1]) > 1 and (more_threads > 0 or os.cpu_count() == 1)
    assert [np.abs(made[n] - made[1]).max() for n in (2, 4)] == [0, 0]
