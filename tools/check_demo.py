"""Verify the public thesis demonstration against the checked-in study tables."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import time
from pathlib import Path
from statistics import mean

import httpx
import yaml

from bloodcast.run_tags import EXPERIMENTS
from bloodcast.tracking import ARTIFACT_TAG, view_url

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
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


def verify_snapshot(environment, snapshot, first="2018-01-01", last="2018-12-31", upper_misses=None, max_missing=0):
    """Dates and counts must agree. Production may have no scored day yet, right after its bootstrap.

    The newest forecast has no actual yet. Up to `max_missing` days the source lacks are forecast but never scored."""
    scored = snapshot["monitoring"]
    latest = (snapshot.get("latest") or {}).get("target_date")
    bad = (
        snapshot["env"] != environment
        or len(scored) != snapshot["n_scored"]
        or snapshot["state"]["aliases_pending"]
    )
    if scored:
        last_scored = snapshot["last_scored_date"]
        bad = bad or (
            not 0 <= snapshot["n_forecasts"] - 1 - len(scored) <= max_missing
            or not (first <= scored[0]["date"] <= last_scored < (latest or "") <= last)
            or scored[-1]["date"] != last_scored
        )
    elif environment == "prod":
        bad = bad or snapshot["n_forecasts"] > 1 or (latest is not None and not first <= latest <= last)
    else:
        bad = True
    if bad:
        raise ValueError(f"{environment} snapshot dates, counts or aliases disagree")
    if environment == "prod" and upper_misses is not None and snapshot["state"]["policy"]["upper_misses"] != upper_misses:
        raise ValueError(f"Expected Prod to run with upper_misses = {upper_misses}")
    if not scored:
        print(f"{environment.title()} · bootstrap done, no night scored yet · first forecast {latest or 'pending'}")
        return
    print(
        f"{environment.title()} · {latest} · {len(scored)} scored days · raw pinball {mean(row['score'] for row in scored):.3f}"
    )


def missing_days_allowed(ops):
    if ops.get("policy"):  # no number is allowed for: each missing day stops the night until it is answered
        return len((ops.get("simulation") or {}).get("answers") or [])
    pipeline = yaml.safe_load((ROOT / ops["pipeline_config"]).read_text(encoding="utf-8"))
    return (pipeline.get("validation") or {}).get("max_missing_days", 0)


def nightly_is_scheduled(deployments):
    return any(
        item["name"].startswith("nightly-")
        and not item.get("paused")
        and item.get("status") == "READY"
        and any(schedule["active"] for schedule in item.get("schedules") or [])
        for item in deployments
    )


def wait_for_schedule(client, prefect, api, attempts=45):
    """An active nightly schedule, or a replay that is finished: that one stops its own schedule."""
    for attempt in range(attempts):
        response = client.post(f"{prefect.rstrip('/')}/api/deployments/filter", json={})
        if nightly_is_scheduled(response.raise_for_status().json()):
            print("Prefect · nightly schedule active")
            return
        state = client.get(f"{api.rstrip('/')}/state", params={"env": "prod"}).raise_for_status().json()
        if state.get("replay_completed"):
            print("Prefect · replay finished, nightly schedule stopped")
            return
        if attempt + 1 < attempts:
            time.sleep(2)
    raise ValueError("Prefect has no active nightly schedule. Check the scheduler service")


def verify_mlflow_split(client, api, mlflow, mlflow_dev, prod):
    """Production's MLflow holds only Production's experiments and model, the workbench holds none of them, and
    every model version the Production store points at exists in Production's MLflow."""
    model = prod["registered_model"]

    def experiments(root):
        reply = client.post(f"{root.rstrip('/')}/api/2.0/mlflow/experiments/search", json={"max_results": 1000, "view_type": "ALL"})
        return [e["name"] for e in reply.raise_for_status().json().get("experiments", [])]

    def models(root):
        reply = client.get(f"{root.rstrip('/')}/api/2.0/mlflow/registered-models/search", params={"max_results": 1000})
        return [m["name"] for m in reply.raise_for_status().json().get("registered_models", [])]

    foreign = sorted(set(experiments(mlflow)) - {"Default", *EXPERIMENTS.values()})
    longer = [f"{model}-{h['days']}d" for h in (prod.get("horizons") or {}).values()]  # one registered model for each longer period
    if foreign or sorted(models(mlflow)) != sorted([model, *longer]):
        raise ValueError(f"Production MLflow holds more than Production: experiments {foreign}, models {models(mlflow)}")
    # Both use the same names. The decisions and the monitoring of a Production are never on the workbench.
    leaked = [n for n in experiments(mlflow_dev) if n == EXPERIMENTS["production"]]
    if leaked:
        raise ValueError(f"The workbench MLflow holds Production items: {leaked}")
    state = client.get(f"{api.rstrip('/')}/state", params={"env": "prod"}).raise_for_status().json()
    versions = sorted(str(v) for v in (state.get("runs") or {}))
    for version in versions:
        client.get(
            f"{mlflow.rstrip('/')}/api/2.0/mlflow/model-versions/get", params={"name": model, "version": version}
        ).raise_for_status()
    print(f"MLflow split · Production holds only its own experiments and {model}; workbench holds none; {len(versions)} versions resolve")


SQLITE = "frser-sqlite-datasource"
DATA_FROM_MS, DATA_TO_MS = 1_514_764_800_000, 1_577_836_800_000  # 2018-01-01 .. 2020-01-01: panels plot by data date


def verify_grafana(client, grafana, password):
    """Every SQLite data source is healthy and every panel query of every dashboard runs without error."""
    root, auth = grafana.rstrip("/"), ("admin", password)
    sources = [d for d in client.get(f"{root}/api/datasources", auth=auth).raise_for_status().json() if d["type"] == SQLITE]
    if not sources:
        raise ValueError("Grafana has no SQLite data source")
    for source in sources:
        health = client.get(f"{root}/api/datasources/uid/{source['uid']}/health", auth=auth)
        if health.status_code != 200 or health.json().get("status") != "OK":
            raise ValueError(f"Grafana data source {source['name']} is not healthy: {health.text[:200]}")
    known = {d["uid"]: d for d in sources}
    queries = 0
    found = client.get(f"{root}/api/search", params={"type": "dash-db"}, auth=auth).raise_for_status().json()
    for item in found:
        board = client.get(f"{root}/api/dashboards/uid/{item['uid']}", auth=auth).raise_for_status().json()["dashboard"]
        panels = [p for panel in board.get("panels", []) for p in [panel, *panel.get("panels", [])]]
        for panel in panels:
            for target in panel.get("targets", []):
                ref = target.get("datasource") or panel.get("datasource") or {}
                uid = ref.get("uid") if isinstance(ref, dict) else None
                # A dashboard variable (${env}) can point at any store, so its queries must run on all of them.
                for store in known if str(uid).startswith("${") else [uid] if uid in known else []:
                    body = {
                        "queries": [{**target, "datasource": {"uid": store, "type": SQLITE}, "refId": target.get("refId", "A"),
                                     "intervalMs": 60000, "maxDataPoints": 500}],
                        "from": str(DATA_FROM_MS), "to": str(DATA_TO_MS),
                    }
                    reply = client.post(f"{root}/api/ds/query", json=body, auth=auth)
                    errors = [r["error"] for r in reply.json().get("results", {}).values() if r.get("error")]
                    if reply.status_code != 200 or errors:
                        raise ValueError(
                            f"Grafana panel {panel.get('title')!r} in {board['title']!r} on {store}: {errors or reply.text[:200]}")
                    queries += 1
    if not queries:
        raise ValueError("Grafana has no panel query on a SQLite data source, so nothing was checked")
    print(f"Grafana · {len(sources)} SQLite data sources healthy · {queries} panel queries run without error")


def check(api, mlflow, dashboard=None, source=None, *, studies=True, prefect=None, prod_config=None, mlflow_dev=None, grafana=None):
    bounds = {"prod": ("2018-01-01", "2018-12-31", None), "dev": ("2018-01-01", "2018-12-31", None)}
    if prod_config:
        ops = yaml.safe_load(Path(prod_config).read_text(encoding="utf-8"))
        simulation = ops["simulation"]
        bounds["prod"] = (
            str(simulation["start"]),
            str(simulation["end"]),
            ops["monitoring"]["rules"].get("upper_misses"),
            missing_days_allowed(ops),
        )
    source_sha256 = hashlib.sha256(source.read_bytes()).hexdigest() if source else None
    if source_sha256:
        print(f"Zenodo source SHA-256 · {source_sha256}")
    with httpx.Client(timeout=15.0) as client:
        if dashboard:
            client.get(f"{dashboard.rstrip('/')}/_stcore/health").raise_for_status()
        if prefect:
            wait_for_schedule(client, prefect, api)
        root = f"{(mlflow_dev or mlflow).rstrip('/')}/api/2.0/mlflow"  # the studies live on the workbench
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
            verify_snapshot(env, response.raise_for_status().json(), *bounds[env])
        if grafana:
            verify_grafana(client, grafana, os.environ["GRAFANA_ADMIN_PASSWORD"])
        if mlflow_dev and prod_config:
            verify_mlflow_split(client, api, mlflow, mlflow_dev, yaml.safe_load(Path(prod_config).read_text(encoding="utf-8")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--mlflow", default="http://127.0.0.1:5000")
    parser.add_argument("--dashboard")
    parser.add_argument("--prefect", help="Also require an active nightly schedule at this Prefect server")
    parser.add_argument("--grafana", help="Grafana URL; the admin password comes from GRAFANA_ADMIN_PASSWORD")
    parser.add_argument("--mlflow-dev", help="The workbench MLflow: it must hold none of Production's items")
    parser.add_argument("--prod-config", type=Path, help="Production YAML: its year and policy are the expected ones")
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
    check(args.api, args.mlflow, args.dashboard, args.source, studies=not args.operations_only, prefect=args.prefect,
          prod_config=args.prod_config, mlflow_dev=args.mlflow_dev, grafana=args.grafana)


if __name__ == "__main__":
    main()
