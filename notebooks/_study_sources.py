"""Study-specific dataset loader and prior benchmark definitions for the thesis notebooks."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from _selection_study import StudyRunner
from bloodcast.sources import load

HOSPITAL_WEATHER = ["temp_max", "temp_min", "humidity_mean", "precip_mm", "is_rainy"]

GROUP_FIRST_BENCHMARKS: list[tuple[str, dict[tuple[str, str], tuple[str, ...]]]] = [
    (
        "Original group-first",
        {
            ("Zenodo platelets", "lasso_resq"): ("yesterday_Usage", "lastWeek_Usage", "Holidays"),
            ("Zenodo platelets", "gbdt_reg"): ("yesterday_Usage", "lastWeek_Usage"),
            ("Hospital red cells", "lasso_resq"): ("Weekday", "yesterday_Usage", "lastWeek_Usage", "Holidays"),
            ("Hospital red cells", "gbdt_reg"): ("Weekday", "Holidays"),
        },
    ),
    (
        "Previous semi-grouped",
        {
            ("Zenodo platelets", "lasso_resq"): ("lastWeek_Usage", "Holidays"),
            ("Zenodo platelets", "gbdt_reg"): ("yesterday_Usage", "lag_3", "lag_7"),
            ("Hospital red cells", "lasso_resq"): ("Weekday", "yesterday_Usage", "Holidays"),
            ("Hospital red cells", "gbdt_reg"): ("Weekday", "Holidays"),
        },
    ),
]


def find_repo_root(start: Path | None = None) -> Path:
    cwd = (start or Path.cwd()).resolve()
    repo = next((p for p in (cwd, *cwd.parents) if (p / "notebooks/_selection_study.py").is_file()), None)
    if repo is None:
        raise FileNotFoundError("Start the kernel from the repository or a folder inside it.")
    return repo


def _read_holidays(repo: Path, name: str) -> list[dict[str, Any]]:
    return yaml.safe_load((repo / "configs" / name).read_text(encoding="utf-8"))["holidays"]


def load_thesis_runner(
    repo: Path | None = None,
    *,
    use_cache: bool = True,
    workers: int = 4,
) -> StudyRunner:
    root = find_repo_root(repo)
    profile = yaml.safe_load((root / "configs/public/zenodo_daily.yaml").read_text(encoding="utf-8"))
    zenodo_path = next(
        (p for p in (root / "data/external/All16-19_feature+demand.csv", root / profile["source"]["path"]) if p.is_file()),
        root / profile["source"]["path"],
    )
    zenodo = load({**profile["source"], "path": zenodo_path})
    zenodo_counts = zenodo.demand.query("series == 'platelet_total'").set_index("date")["y"]

    hospital_path = root / "data/hospital_demand/demand_daily_products.csv"
    weather_path = root / "data/weather/hcmc_daily.csv"
    hospital = pd.read_csv(hospital_path, usecols=["date", "khc_total"], parse_dates=["date"]).set_index("date")
    weather_raw = pd.read_csv(weather_path, parse_dates=["date"])
    hospital_weather = (
        weather_raw.loc[weather_raw["record_type"].eq("archive") & weather_raw["location_id"].eq("hcmc")]
        .set_index("date")[HOSPITAL_WEATHER]
        .sort_index()
    )
    cn_holidays = _read_holidays(root, "holidays_cn.yaml")
    vn_holidays = _read_holidays(root, "holidays_vn.yaml")

    sources = {
        "Zenodo platelets": (zenodo_counts, zenodo.exog, cn_holidays, "2018-01-01", "2019-01-01"),
        "Hospital red cells": (hospital["khc_total"], hospital_weather, vn_holidays, "2026-01-01", "2026-09-01"),
    }
    cache_dir = (root / "data/private_reports/.selection_cache") if use_cache else None
    return StudyRunner.from_sources(sources, workers=workers, cache_dir=cache_dir, repo=root)
