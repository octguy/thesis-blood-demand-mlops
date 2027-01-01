"""Replay 2018 and 2019 night by night through the whole system, once with LightGBM fine-tuned and once with every model fitted again.

    PYTHONPATH=src:tools python tools/run_update_replays.py NEW_DIR [--workers 2]

Four replays of about ten minutes each, every one with its own SQLite stores under NEW_DIR. The settings are those of
configs/public/ops_zenodo_prod2019.yaml; the two of a year differ in `policy.finetune` alone. tools/compare_update_replays.py reads the
four stores afterwards. Nothing outside NEW_DIR is written.
"""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

CONFIG = Path("configs/public/ops_zenodo_prod2019.yaml")
TUNED = Path("configs/public/ops_zenodo_finetune2019.yaml")
YEARS = {  # rows of the source that the year may see, days of the warm-up, days of the replay, answers of the scripted operator
    2018: (1096, ("2017-09-11", "2017-12-31"), ("2018-01-01", "2018-12-31")),
    2019: None,  # as the file says
}


def settings(year: int, way: str, home: Path) -> dict:
    cfg = yaml.safe_load(CONFIG.read_text())
    if YEARS[year]:
        cfg["source_nrows"], warm, days = YEARS[year]
        cfg["initial_validation"].update(zip(("start", "end"), warm))
        cfg["simulation"] = dict(zip(("start", "end"), days))
    if way == "tuned":
        cfg["policy"]["finetune"] = yaml.safe_load(TUNED.read_text())["policy"]["finetune"]
    cfg["tracing"] = {"inference_sample_rate": 0.0}
    return {**cfg, "store_dir": str(home), "store_name": "replay", "output_dir": str(home / "out"), "mlflow_tracking_uri": f"sqlite:///{home / 'mlflow.db'}"}


def replay(task):
    year, way, out = task
    home = out / f"{year}-{way}"
    home.mkdir(parents=True)
    cfg = settings(year, way, home)
    (home / "ops.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
    outside = ("BLOODCAST_STORE_URL", "BLOODCAST_STORE_DIR", "BLOODCAST_DB", "MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI")
    env = {**{k: v for k, v in os.environ.items() if k not in outside}, "BLOODCAST_DIRECT": "1"}
    with (home / "log.txt").open("w") as log:
        for step in (["bootstrap"], ["night", "--mode", "replay", "--until", cfg["simulation"]["end"]]):
            subprocess.run([sys.executable, "-m", "bloodcast.flows", *step, "--config", str(home / "ops.yaml")], check=True, env=env, stdout=log, stderr=subprocess.STDOUT)
    print(home / "replay.db", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path, help="new folder")
    ap.add_argument("--workers", type=int, default=1, help="replays at the same time, about 1 GB each")
    a = ap.parse_args()
    a.out.mkdir(parents=True)
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(replay, [(y, w, a.out.resolve()) for y in YEARS for w in ("refit", "tuned")]))
