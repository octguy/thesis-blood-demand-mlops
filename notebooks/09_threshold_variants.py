"""Chạy lại vòng lặp năm DEV với các cách đặt ngưỡng cảnh báo khác nhau, so độ chính xác và số cảnh báo.

Ngưỡng error_too_high / coverage_too_low vừa để báo cho người (cảnh báo), vừa để kích hoạt train lại. Bản đặt
tay (1,5× và 0,15) nằm TRONG dao động bình thường của năm validation (notebooks/08_alert_thresholds.py), nhưng trên
2018 chính các lần train lại do cảnh báo đó lại giúp model tốt hơn. Vì vậy chọn bằng cách chạy cả vòng lặp:

- hand:            1,5× và 0,15 (bản đang dùng; kết quả lấy từ replay dev gốc, không chạy lại)
- validation_p95:  phân vị 0,95 của dao động năm validation, đo lúc bootstrap
- validation_max:  giá trị lớn nhất của dao động năm validation
- schedule_only:   ngưỡng như bản hand nhưng cảnh báo không kích hoạt train lại (chỉ train lại theo lịch)

Chạy:  OMP_NUM_THREADS=1 .venv/bin/python notebooks/09_threshold_variants.py --config configs/public/ops_zenodo_dev2018.yaml
Kết quả: <output_dir>/threshold_variants.csv và <output_dir>/variants/<tên>/

RECOVERED PROTOCOL (restored 2026-12-22 from commit 8f983a4, removed by d329509). Protocol, grids and criteria are
unchanged. Adaptations required by the present code and by D20, nothing else:
- ProcessPoolExecutor uses one worker instead of three (the shared host runs one heavy job at a time); the variants are otherwise identical. The 'hand' row reads summary.json of the replay made with the CURRENT code. Variants 'validation_p95' and 'validation_max' set a threshold to the strings 'validation_p95'/'validation_max'; whether the present loop still accepts them is checked when this study runs and reported, not patched.
Read at most 1096 rows of the Zenodo file (to 2018-12-31) through the pipeline configuration. Every trial is logged to
the workbench MLflow (experiment zenodo-2018-threshold-variants). Results may differ from the ones that justified the frozen settings: the
comparison is made by tools/run_development_studies.py and reported, never used to change a setting.
"""
from __future__ import annotations

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

import _recovered

VARIANTS = {
    "validation_p95": {"monitoring.rules.score_ratio_warning": "validation_p95",
                       "monitoring.rules.coverage_drop": "validation_p95"},
    "validation_max": {"monitoring.rules.score_ratio_warning": "validation_max",
                       "monitoring.rules.coverage_drop": "validation_max"},
    "schedule_only": {"retraining.trigger_rules": []},
}


def _set(cfg: dict, dotted: str, value) -> None:
    *parents, last = dotted.split(".")
    for p in parents:
        cfg = cfg[p]
    cfg[last] = value


def _run(args) -> dict:
    name, base_path, overrides = args
    from bloodcast.ops import simulate          # import trong tiến trình con
    cfg = copy.deepcopy(yaml.safe_load(Path(base_path).read_text(encoding="utf-8")))
    for k, v in overrides.items():
        _set(cfg, k, v)
    out = Path(cfg["output_dir"]) / "variants" / name
    cfg.update(output_dir=str(out), store_name=f"{cfg['store_name']}_{name}",
               registered_model=f"{cfg['registered_model']}_{name}", experiment=f"{cfg['experiment']}-{name}")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "config.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return {"variant": name, **simulate.run(str(path))}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    base = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    rows = [{"variant": "hand", **json.loads((Path(base["output_dir"]) / "summary.json").read_text(encoding="utf-8"))}]
    with ProcessPoolExecutor(max_workers=1) as ex:  # one heavy job at a time on the shared host (was len(VARIANTS))
        rows += list(ex.map(_run, [(n, args.config, o) for n, o in VARIANTS.items()]))
    keep = ["variant", "pinball_per_day_live", "pinball_per_day_static", "mae_live", "coverage_live",
            "n_alerts_critical", "n_alerts_warning", "n_gate_pass", "n_gate_fail", "n_promote", "n_reject"]
    res = pd.DataFrame(rows)[keep]
    ops, _ = _recovered.start(args.config, "threshold-variants")
    for r in res.to_dict("records"):
        _recovered.trial(args.config, ops, r["variant"], {"variant": r["variant"]},
                         {k: v for k, v in r.items() if k != "variant"})
    res.to_csv(Path(base["output_dir"]) / "threshold_variants.csv", index=False)
    print(res.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
