"""Verify the public thesis demonstration against the checked-in study tables."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import time
from pathlib import Path
from statistics import mean

import httpx

from bloodcast.tracking import ARTIFACT_TAG, view_url

REPORTS = Path(__file__).resolve().parents[1] / "reports"
STUDIES = ("zenodo-2018-policies", "zenodo-2018-selection")


def fields(run, key):
    return {item["key"]: item["value"] for item in run["data"].get(key, [])}


def verify_table(expected, runs, *, name, columns, source_sha256=None):
    for row in expected:
        label = row[name]
        possible = [run for run in runs if run["info"]["run_name"] == label]
        for run in possible:
            metrics = fields(run, "metrics")
            params = fields(run, "params")
            tags = fields(run, "tags")
            if (
                params.get("evaluation_start") == "2018-01-01"
                and params.get("evaluation_end") == "2018-12-31"
                and tags.get(ARTIFACT_TAG) == "1"
                and (
                    source_sha256 is None or tags.get("source_sha256") == source_sha256
                )
                and all(
                    metric in metrics
                    and math.isclose(
                        metrics[metric],
                        float(row[csv_key]) * scale,
                        rel_tol=1e-7,
                        abs_tol=5.1e-7,
                    )
                    for csv_key, (metric, scale) in columns.items()
                )
            ):
                break
        else:
            raise ValueError(f"No complete MLflow run matches the report row {label!r}")


def verify_snapshot(environment, snapshot):
    scored = snapshot["monitoring"]
    last_scored = snapshot["last_scored_date"]
    last_forecast = snapshot["latest"]["target_date"]
    if (
        snapshot["env"] != environment
        or not scored
        or len(scored) != snapshot["n_scored"]
        or len(scored) + 1 != snapshot["n_forecasts"]
        or not (
            "2018-01-01"
            <= scored[0]["date"]
            <= last_scored
            < last_forecast
            <= "2018-12-31"
        )
        or scored[-1]["date"] != last_scored
        or snapshot["state"]["aliases_pending"]
    ):
        raise ValueError(f"{environment} snapshot dates, counts or aliases disagree")
    if environment == "prod" and snapshot["state"]["policy"]["upper_misses"] != 6:
        raise ValueError("Expected Prod to run the Adaptive 6 policy")
    print(
        f"{environment.title()} · {last_forecast} · {len(scored)} scored days · raw pinball {mean(row['score'] for row in scored):.3f}"
    )


def nightly_is_scheduled(deployments):
    return any(
        item["name"].startswith("nightly-")
        and not item.get("paused")
        and item.get("status") == "READY"
        and any(schedule["active"] for schedule in item.get("schedules") or [])
        for item in deployments
    )


def wait_for_schedule(client, prefect, attempts=45):
    for attempt in range(attempts):
        response = client.post(f"{prefect.rstrip('/')}/api/deployments/filter", json={})
        if nightly_is_scheduled(response.raise_for_status().json()):
            print("Prefect · nightly schedule active")
            return
        if attempt + 1 < attempts:
            time.sleep(2)
    raise ValueError("Prefect has no active nightly schedule. Check the scheduler service")


def check(api, mlflow, dashboard=None, source=None, *, studies=True, prefect=None):
    source_sha256 = hashlib.sha256(source.read_bytes()).hexdigest() if source else None
    if source_sha256:
        print(f"Zenodo source SHA-256 · {source_sha256}")
    with httpx.Client(timeout=15.0) as client:
        if dashboard:
            client.get(f"{dashboard.rstrip('/')}/_stcore/health").raise_for_status()
        if prefect:
            wait_for_schedule(client, prefect)
        root = f"{mlflow.rstrip('/')}/api/2.0/mlflow"
        tables = (
            (
                "zenodo_policy_comparison.csv",
                "policy",
                {
                    "days": ("days", 1),
                    "raw_pinball": ("raw_pinball", 1),
                    "served_pinball": ("served_pinball", 1),
                    "coverage": ("coverage", 1),
                    "upper_misses": ("upper_misses", 1),
                    "promotions": ("promotions", 1),
                    "rejections": ("rejections", 1),
                    "mean_width": ("mean_width", 1),
                },
            ),
            (
                "zenodo_selection.csv",
                "Model",
                {
                    "Pinball": ("pinball", 1),
                    "MAE": ("mae", 1),
                    "RMSE": ("rmse", 1),
                    "Coverage %": ("coverage_80", 0.01),
                    "Width": ("mean_width", 1),
                },
            ),
        )
        for group, (file, name, columns) in zip(STUDIES, tables, strict=True) if studies else ():
            experiment = client.get(
                f"{root}/experiments/get-by-name", params={"experiment_name": group}
            ).raise_for_status().json()["experiment"]
            tags = {tag["key"]: tag["value"] for tag in experiment.get("tags", [])}
            view = json.loads(tags["mlflow.sharedViewState.bloodcast"])
            state = json.loads(view["state"])
            if not view["name"] or not state["compareRunCharts"] or not tags.get("bloodcast.study_inventory"):
                raise ValueError(f"Missing native study view or inventory for {group}")
            runs = []
            query = {
                "experiment_ids": [experiment["experiment_id"]],
                "max_results": 100,
                "filter": state["searchFilter"],
            }
            while True:
                page = (
                    client.post(f"{root}/runs/search", json=query)
                    .raise_for_status()
                    .json()
                )
                runs.extend(page.get("runs", []))
                if not page.get("next_page_token"):
                    break
                query["page_token"] = page["next_page_token"]
            with (REPORTS / file).open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            verify_table(
                rows, runs, name=name, columns=columns, source_sha256=source_sha256
            )
            chart_url = view_url(mlflow, experiment["experiment_id"], charts=True)
            print(f"{group} · {len(rows)} matching report rows with artifacts · {chart_url}")
        for env in ("prod", "dev"):
            response = client.get(
                f"{api.rstrip('/')}/snapshot", params={"env": env, "days": 366}
            )
            verify_snapshot(env, response.raise_for_status().json())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--mlflow", default="http://127.0.0.1:5000")
    parser.add_argument("--dashboard")
    parser.add_argument("--prefect", help="Also require an active nightly schedule at this Prefect server")
    parser.add_argument(
        "--source",
        type=Path,
        help="Compare the local Zenodo CSV checksum with MLflow lineage",
    )
    parser.add_argument(
        "--operations-only",
        action="store_true",
        help="Skip the study tables, for a new store that holds only the operational replay",
    )
    args = parser.parse_args()
    check(args.api, args.mlflow, args.dashboard, args.source, studies=not args.operations_only, prefect=args.prefect)


if __name__ == "__main__":
    main()
