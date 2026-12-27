#!/usr/bin/env python3
"""Bring back the exact data of one night and make its forecast again, from the night's MLflow run ID.

    MLFLOW_TRACKING_URI=... python tools/restore_night.py --run-id RUN [--out DIR]

1. Reads the DVC hash and the SHA-256 of the data file from the run, brings the file back with DVC and checks it.
2. Builds the features again from that file and that night's settings, loads the model version the night used, applies
   the interval offset of that night, and compares every number with the forecast that was issued.
The model is loaded, not trained again, and the offset is read from the night's recipe, not recalculated.
`--out` keeps the restored file. `--data-folder` is the directory containing the recipes and DVC cache (default: BLOODCAST_STORE_DIR/<store>-data).

Exit status: 0 same data and same forecast, 1 the forecast differs, 2 the night could not be restored.
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

import mlflow
import pandas as pd

from bloodcast import sources
from bloodcast.artifacts import code_sha256
from bloodcast.ops import calibration, received
from bloodcast.ops.daily import _demand_frame


def forecast_again(recipe: dict, data_file: Path) -> dict:
    """The forecasts of the night, from the restored file and nothing newer than it."""
    pipeline, night = recipe["pipeline"], pd.Timestamp(recipe["forecast_date"])
    data = sources.load({**pipeline["source"], "path": str(data_file)})
    _, _, frame = _demand_frame(data, recipe["target"], pipeline["features"], night - pd.Timedelta(days=1))
    out = {}
    for role, model in recipe["models"].items():
        loaded = mlflow.pyfunc.load_model(f"runs:/{model['run_id']}/model").unwrap_python_model()
        low, middle, high = (float(v) for v in loaded.predict(None, frame.loc[[night]])[0])
        q = recipe["calibration_q"].get(role)
        served = (None, None) if q is None else calibration.serve(low, middle, high, q)
        out[role] = dict(zip(("lower", "forecast", "upper", "served_lower", "served_upper"),
                             (low, middle, high, *served), strict=True))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-id", required=True)
    p.add_argument("--mlflow-uri", default=os.environ.get("MLFLOW_TRACKING_URI"))
    p.add_argument("--data-folder", type=Path)
    p.add_argument("--out", type=Path, help="folder to keep the restored data file in")
    a = p.parse_args()
    if not a.mlflow_uri:
        p.error("give --mlflow-uri or set MLFLOW_TRACKING_URI")
    mlflow.set_tracking_uri(a.mlflow_uri)
    try:
        run = mlflow.MlflowClient().get_run(a.run_id).data
        if run.tags.get("run_type", run.tags.get("origin")) != "night":
            raise RuntimeError(f"{a.run_id} is not the run of a night")
        home = a.data_folder
        if home is None:
            if "data_folder" in run.params:  # older runs
                home = Path(run.params["data_folder"])
            else:
                name = run.params["store_name"]
                if not name or name != Path(name).name:
                    raise ValueError("Invalid store name")
                home = Path(os.environ.get("BLOODCAST_STORE_DIR", "data/ops")) / f"{name}-data"
        recipe = received.read_recipe(home, run.params["night_recipe_sha256"])
        version = recipe["data"]
        if (version["dvc_md5"], version["sha256"]) != (run.params["data_dvc_md5"], run.params.get("data_sha256", run.params.get("data_file_sha256"))):
            raise RuntimeError("The run and the recipe name different data")
        with tempfile.TemporaryDirectory() as tmp:
            path = received.restore_version(home, version, (a.out or Path(tmp)) / version["file"])
            print(f"Night {recipe['forecast_date']}: data restored, SHA-256 {version['sha256']} (DVC {version['dvc_md5']}), "
                  f"{run.params['data_row_count']} days to {run.tags.get('data_through', run.params.get('data_last_date'))}"
                  + (f", in {path}" if a.out else ""))
            again = forecast_again(recipe, path)
    except Exception as exc:  # noqa: BLE001 - one line instead of a traceback, and a status of its own
        print(f"NOT RESTORED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if recipe["identity"]["code_sha256"] != code_sha256():
        print("Note: the code has changed since that night.")
    same = True
    for role, issued in recipe["forecasts"].items():
        off = {k: abs(v - again[role][k]) for k, v in issued.items() if v is not None}
        same &= max(off.values()) == 0
        print(f"{role} v{recipe['models'][role]['version']}: issued {issued['forecast']!r}, again "
              f"{again[role]['forecast']!r}, largest difference of {len(off)} numbers {max(off.values()):g}")
    print("SAME FORECAST" if same else "THE FORECAST DIFFERS")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
