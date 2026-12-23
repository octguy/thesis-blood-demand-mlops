"""Study-specific dataset loader and prior benchmark definitions for the thesis notebooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from _fit_tracking import track_local_fits
from _selection_study import StudyRunner

from bloodcast.sources import load

HOSPITAL_WEATHER = ["temp_max", "temp_min", "humidity_mean", "precip_mm", "is_rainy"]
ZENODO_FILE = "All16-19_feature+demand.csv"

GROUP_FIRST_BENCHMARKS: list[tuple[str, dict[tuple[str, str], tuple[str, ...]]]] = [
    (
        "Original group-first",
        {
            ("Zenodo platelets", "lasso_resq"): (
                "yesterday_Usage",
                "lastWeek_Usage",
                "Holidays",
            ),
            ("Zenodo platelets", "gbdt_reg"): ("yesterday_Usage", "lastWeek_Usage"),
            ("Hospital red cells", "lasso_resq"): (
                "Weekday",
                "yesterday_Usage",
                "lastWeek_Usage",
                "Holidays",
            ),
            ("Hospital red cells", "gbdt_reg"): ("Weekday", "Holidays"),
        },
    ),
    (
        "Previous semi-grouped",
        {
            ("Zenodo platelets", "lasso_resq"): ("lastWeek_Usage", "Holidays"),
            ("Zenodo platelets", "gbdt_reg"): ("yesterday_Usage", "lag_3", "lag_7"),
            ("Hospital red cells", "lasso_resq"): (
                "Weekday",
                "yesterday_Usage",
                "Holidays",
            ),
            ("Hospital red cells", "gbdt_reg"): ("Weekday", "Holidays"),
        },
    ),
]


def find_repo_root(start: Path | None = None) -> Path:
    cwd = (start or Path.cwd()).resolve()
    repo = next(
        (
            p
            for p in (cwd, *cwd.parents)
            if (p / "notebooks/_selection_study.py").is_file()
        ),
        None,
    )
    if repo is None:
        raise FileNotFoundError(
            "Start the kernel from the repository or a folder inside it."
        )
    return repo


def _read_holidays(repo: Path, name: str) -> list[dict[str, Any]]:
    return yaml.safe_load((repo / "configs" / name).read_text(encoding="utf-8"))[
        "holidays"
    ]


def zenodo_config(root: Path):
    profile = yaml.safe_load(
        (root / "configs/public/zenodo_daily.yaml").read_text(encoding="utf-8")
    )
    path = next(
        (
            p
            for p in (
                root / "data/external" / ZENODO_FILE,
                root / profile["source"]["path"],
            )
            if p.is_file()
        ),
        root / profile["source"]["path"],
    )
    return {**profile["source"], "path":path}


def public_zenodo_path(root: Path, config: dict) -> Path:
    path = Path(config["path"])
    external = root.resolve() / "data/external"
    allowed = {
        external / ZENODO_FILE,
        external / "zenodo_procurement/extracted/data+code" / ZENODO_FILE,
    }
    if config["name"] != "zenodo_platelet" or path not in allowed or path.resolve() != path:
        raise ValueError("Expected a public Zenodo snapshot at an approved path without symlinks")
    return path


def zenodo_source(root: Path):
    """Public development split shared by the notebooks and standalone screening."""
    source = zenodo_config(root)
    cutoff = "2019-01-01"
    days = (pd.Timestamp(cutoff) - pd.Timestamp(source["start_date"])).days
    zenodo = load({**source, "nrows": days})
    if zenodo.demand["date"].max() >= pd.Timestamp(cutoff):
        raise ValueError("Unexpected gap in Zenodo development history")
    zenodo_counts = zenodo.demand.query("series == 'platelet_total'").set_index("date")[
        "y"
    ]

    # Same inputs as the pipeline: no exogenous column there means none in the study.
    profile = yaml.safe_load((root / "configs/public/zenodo_daily.yaml").read_text(encoding="utf-8"))
    exogenous = profile["features"].get("exogenous") or []

    return (
        zenodo_counts,
        zenodo.exog[exogenous] if exogenous else None,
        _read_holidays(root, "holidays_cn.yaml"),
        "2018-01-01",
        cutoff,
    )


def hospital_source(root: Path):
    """Local-only red-cell development split."""
    hospital_path = root / "data/hospital_demand/demand_daily_products.csv"
    weather_path = root / "data/weather/hcmc_daily.csv"
    cutoff = "2026-09-01"

    def development_rows(path, usecols=None):
        dates = pd.read_csv(path, usecols=["date"], parse_dates=["date"])["date"]
        skip = dates.index[~dates.lt(pd.Timestamp(cutoff))] + 1
        return pd.read_csv(path, usecols=usecols, parse_dates=["date"], skiprows=skip)

    hospital = development_rows(hospital_path, ["date", "khc_total"]).set_index("date")
    weather_raw = development_rows(weather_path)
    hospital_weather = (
        weather_raw.loc[
            weather_raw["record_type"].eq("archive")
            & weather_raw["location_id"].eq("hcmc")
        ]
        .set_index("date")[HOSPITAL_WEATHER]
        .sort_index()
    )
    vn_holidays = _read_holidays(root, "holidays_vn.yaml")

    return (
        hospital["khc_total"],
        hospital_weather,
        vn_holidays,
        "2026-01-01",
        cutoff,
    )


def load_thesis_runner(
    repo: Path | None = None,
    *,
    use_cache: bool = True,
    workers: int = 4,
) -> StudyRunner:
    root = find_repo_root(repo)
    sources = {
        "Zenodo platelets": zenodo_source(root),
        "Hospital red cells": hospital_source(root),
    }
    cache_dir = (root / "data/private_reports/.selection_cache") if use_cache else None
    return track_local_fits(
        StudyRunner.from_sources(sources, workers=workers, cache_dir=cache_dir, repo=root),
        root,
        "notebook",
    )
