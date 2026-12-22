"""Prefect orchestration for the nightly blood-demand MLOps loop (`ops/daily.py`).

Flows:
- `bootstrap_flow`:  runs once before operations (computes validation reference, trains initial champion).
- `nightly_flow`:    runs nightly; catches up any missed days, each day as a retried transactional task.
    * mode="live":   evening of day D has actuals for D -> prepares forecast for D+1.
    * mode="demo":   advances one day per run across the replay window (e.g., Zenodo 2018).
- `challenger_flow`: evaluates a candidate model/feature contract through the quality gate -> shadow.
- `retention_flow`:  deletes sampled inference traces older than 30 days.
- `rollback_flow`, `pause_flow`, `resume_flow`: manual operator controls (`ops/controls.py`).

Local run (ephemeral Prefect server):
    python -m bloodcast.flows bootstrap --config configs/public/ops_zenodo_dev2018.yaml
    python -m bloodcast.flows night --config configs/public/ops_zenodo_dev2018.yaml --mode demo
    python -m bloodcast.flows challenger --config configs/public/ops_zenodo_dev2018.yaml --candidate-config candidate.yaml
    python -m bloodcast.flows rollback --config configs/public/ops_zenodo_dev2018.yaml --reason "..." --by "..."
Serve deployments to Prefect UI:
    python -m bloodcast.flows serve --config configs/public/ops_zenodo_dev2018.yaml --mode demo --every-seconds 20
"""

from __future__ import annotations

import argparse
import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
import yaml
from mlflow import MlflowClient
from prefect import flow, get_run_logger, task
from prefect.artifacts import create_markdown_artifact
from prefect.cache_policies import NO_CACHE

from .ops import controls
from .ops.candidates import candidate_from_config
from .ops.daily import bootstrap, load_context, propose_challenger, run_day
from .tracking import prune_inference_traces


@task(cache_policy=NO_CACHE)
def _load(config: str, reset: bool = False):
    return load_context(config, reset=reset)


@task(cache_policy=NO_CACHE, retries=2, retry_delay_seconds=10)
def night(ctx, day: str) -> dict:
    """Execute one transactional operational night (safe to retry on transient failure)."""
    return run_day(ctx, day)


def _report(results: list[dict]) -> str:
    lines = [
        "| Forecast Date | Champion Forecast [80% Interval] | Shadow Challenger | New Alerts | Model Events |",
        "|---|---|---|---|---|",
    ]

    def fmt(f):
        return (
            "–"
            if f is None
            else f"{f['forecast']:.1f} [{f['lower']:.1f}; {f['upper']:.1f}]"
        )

    for r in results:
        alerts = ", ".join(f"{a['level']} {a['rule']}" for a in r["alerts"]) or "–"
        events = (
            ", ".join(f"{e['event']} v{e['model_version']}" for e in r["events"]) or "–"
        )
        lines.append(
            f"| {r['date']} | {fmt(r['forecasts'].get('champion'))} | {fmt(r['forecasts'].get('challenger'))} | "
            f"{alerts} | {events} |"
        )
    return "\n".join(lines)


@flow(name="bootstrap")
def bootstrap_flow(
    config: str = "configs/public/ops_zenodo_dev2018.yaml",
    start: str | None = None,
    if_empty: bool = False,
) -> dict:
    """Initialize operational state: resets the SQLite store and MLflow model registry for this config.

    With if_empty=True, keeps existing state untouched (safe on container restarts).
    """
    log = get_run_logger()
    ops = yaml.safe_load(open(config, encoding="utf-8"))
    start = start or ops["simulation"]["start"]

    if if_empty:
        ctx = _load(config)
        st = ctx.store.get_state()
        ctx.store.close()
        if st:
            log.info(
                "Operational store already initialized (last_run_day=%s): skipping bootstrap.",
                st["last_run_day"],
            )
            return st

    ctx = _load(config, reset=True)
    val = bootstrap(ctx, start)
    st = ctx.store.get_state()
    ctx.store.close()
    log.info(
        "Champion v%s (%s) · reference pinball=%.4g/day · reference coverage=%.2f",
        st["champion"],
        (st.get("champion_spec") or {}).get("kind", "unknown"),
        st["reference_score"],
        st["reference_coverage"],
    )

    create_markdown_artifact(
        key="initial-validation",
        markdown=val.to_markdown(index=False),
        description="Initial validation reference metrics",
    )
    return st


@flow(name="nightly")
def nightly_flow(
    config: str = "configs/public/ops_zenodo_dev2018.yaml",
    mode: str = "demo",
    until: str | None = None,
) -> list[dict]:
    """Run one operational night (demo mode) or catch up to tomorrow (live mode)."""
    log = get_run_logger()
    ctx = _load(config)
    st = ctx.store.get_state()
    if not st:
        ctx.store.close()
        raise RuntimeError(
            "Operational store is not bootstrapped: run bootstrap_flow first."
        )

    nxt = (
        pd.Timestamp(st["ops_start"])
        if st["last_run_day"] is None
        else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
    )
    sim_end = (ctx.ops.get("simulation") or {}).get("end")

    # Backfill schema metadata on pre-contract stores without overwriting promoted champion_spec.
    backfill: dict[str, Any] = {}
    if "champion_spec" not in st:
        backfill["champion_spec"] = ctx.ops["model"]
    if "available_features" not in st:
        backfill["available_features"] = [c for c in ctx.frame.columns if c != "y"]
    if "shadow_days" not in st:
        backfill["shadow_days"] = int(ctx.ops["retraining"]["shadow_days"])
    if "ops_end" not in st:
        backfill["ops_end"] = str(sim_end) if sim_end else None

    if until is None:
        if mode == "demo":
            end = pd.Timestamp(sim_end)
            until = str(min(nxt, end).date()) if nxt <= end else None
        else:
            until = str(date.today() + timedelta(days=1))

    if until is None or pd.Timestamp(until) < nxt:
        replay_done = mode == "demo"
        if (
            backfill
            or st.get("run_mode") != mode
            or st.get("replay_completed") != replay_done
        ):
            ctx.store.set_state(
                {**backfill, "run_mode": mode, "replay_completed": replay_done}
            )
            ctx.store.commit()
        log.info(
            "No remaining nights to run (last_run_day=%s, mode=%s).",
            st["last_run_day"],
            mode,
        )
        ctx.store.close()
        return []

    results = [
        night(ctx, str(d.date()))
        for d in pd.date_range(nxt, pd.Timestamp(until), freq="D")
    ]

    replay_done = bool(
        mode == "demo"
        and sim_end
        and results[-1]["date"] >= str(pd.Timestamp(sim_end).date())
    )
    ctx.store.set_state(
        {
            **backfill,
            "run_mode": mode,
            "replay_completed": replay_done,
            "last_run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    )
    ctx.store.commit()
    ctx.store.close()

    for r in results:
        log.info(
            "%s · forecasts=%s · alerts=%d · events=%s",
            r["date"],
            r["forecasts"],
            len(r["alerts"]),
            [e["event"] for e in r["events"]],
        )

    create_markdown_artifact(
        key="nightly",
        markdown=_report(results),
        description=f"Nightly results {results[0]['date']} -> {results[-1]['date']}",
    )
    return results


@flow(name="challenger")
def challenger_flow(
    config: str = "configs/public/ops_zenodo_dev2018.yaml",
    candidate_config: str = "",
    candidate_model: dict[str, Any] | None = None,
    reason: str = "proposal",
    candidate_name: str = "",
) -> dict:
    """Submit a candidate model/feature contract into the quality gate -> shadow lifecycle.

    Pass either `candidate_config` (path to a YAML file) or inline `candidate_model` dict
    (e.g. from Prefect UI Custom Run). For a catalog, select an approved candidate_name.
    """
    if candidate_model is not None:
        raw = candidate_model
    elif candidate_config:
        with open(candidate_config, encoding="utf-8") as stream:
            raw = yaml.safe_load(stream)
    else:
        raise ValueError(
            "Provide either candidate_config (YAML path) or inline candidate_model dict."
        )

    spec = candidate_from_config(raw, candidate_name)
    log = get_run_logger()
    ctx = _load(config)
    try:
        with ctx.store.write():
            res = propose_challenger(ctx, spec, reason=reason)
    finally:
        ctx.store.close()

    log.info(
        "Challenger (%s) · %s · candidate=%.4g vs champion=%.4g (%d gate days) · version=%s",
        spec.get("kind"),
        "PASS" if res["passed"] else "FAIL",
        res["candidate_score"],
        res["champion_score"],
        res["gate_days"],
        res["challenger"],
    )

    status = "PASS -> shadow" if res["passed"] else "FAIL"
    cols = spec.get("columns")
    feat_desc = (
        f"{len(cols)} selected" if isinstance(cols, list) else "all pipeline features"
    )
    md = (
        "| Date | Candidate Model | Features | Gate Result | Candidate | Champion | Gate Days | Version |\n"
        "|---|---|---|---|---|---|---|---|\n"
        f"| {res['date']} | `{spec.get('kind')}` | {feat_desc} | {status} | "
        f"{res['candidate_score']:.4g} | {res['champion_score']:.4g} | {res['gate_days']} | "
        f"{res['challenger'] or '–'} |"
    )

    create_markdown_artifact(
        key="challenger-proposal",
        markdown=md,
        description="Challenger quality gate evaluation",
    )
    return res


def _control(config: str, action, **details) -> dict:
    ctx = _load(config)
    try:
        result = action(ctx, **details)
    finally:
        ctx.store.close()
    get_run_logger().info("%s: %s", action.__name__, result)
    return result


@flow(name="rollback")
def rollback_flow(config: str, reason: str, operator: str) -> dict:
    """Restore the previous champion from the next forecast and pause automatic model changes."""
    return _control(config, controls.rollback, reason=reason, operator=operator)


@flow(name="pause")
def pause_flow(config: str, reason: str, operator: str) -> dict:
    """Stop automatic retraining and promotion. Nightly forecasts continue."""
    return _control(config, controls.pause, reason=reason, operator=operator)


@flow(name="resume")
def resume_flow(config: str, operator: str) -> dict:
    """Allow automatic retraining and promotion again."""
    return _control(config, controls.resume, operator=operator)


@flow(name="trace-retention")
def retention_flow(config: str = "configs/public/ops_zenodo_dev2018.yaml") -> int | None:
    """Delete sampled inference traces older than 30 days. Returns None when tracing never ran."""
    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    client = MlflowClient(os.environ.get("MLFLOW_TRACKING_URI", ops["mlflow_tracking_uri"]))
    name = f"{ops['experiment']}-inference"
    if client.get_experiment_by_name(name) is None:
        get_run_logger().info("No inference traces to prune: %s does not exist.", name)
        return None
    _, count = prune_inference_traces(client, name, apply=True)
    get_run_logger().info("Deleted %d inference traces older than 30 days from %s.", count, name)
    return count


def main() -> None:
    p = argparse.ArgumentParser(
        description="Run or schedule the bloodcast operational loop with Prefect"
    )
    p.add_argument("command", choices=[
        "bootstrap", "night", "challenger", "rollback", "pause", "resume", "serve",
    ])
    p.add_argument("--config", default="configs/public/ops_zenodo_dev2018.yaml")
    p.add_argument(
        "--candidate-config",
        default="",
        help="challenger: YAML file describing the candidate model spec",
    )
    p.add_argument(
        "--reason",
        default="",
        help="challenger, rollback, pause: reason recorded in model events",
    )
    p.add_argument("--by", default="", help="rollback, pause, resume: who made the decision")
    p.add_argument(
        "--candidate-name", default="", help="Approved entry in a candidate catalog"
    )
    p.add_argument("--mode", choices=["demo", "live"], default="demo")
    p.add_argument(
        "--every-seconds",
        type=int,
        default=30,
        help="demo: interval in seconds between simulated nights",
    )
    p.add_argument(
        "--cron",
        default="0 20 * * *",
        help="live: nightly cron schedule (default 20:00)",
    )
    p.add_argument(
        "--if-empty",
        action="store_true",
        help="bootstrap: skip if the operational store already has state",
    )

    a = p.parse_args()
    params = {"config": a.config}
    if a.command == "bootstrap":
        bootstrap_flow(**params, if_empty=a.if_empty)
    elif a.command == "night":
        nightly_flow(**params, mode=a.mode)
    elif a.command == "challenger":
        challenger_flow(
            **params,
            candidate_config=a.candidate_config,
            candidate_name=a.candidate_name,
            reason=a.reason or "proposal",
        )
    elif a.command == "rollback":
        rollback_flow(**params, reason=a.reason, operator=a.by)
    elif a.command == "pause":
        pause_flow(**params, reason=a.reason, operator=a.by)
    elif a.command == "resume":
        resume_flow(**params, operator=a.by)
    else:
        from prefect import serve

        sched = {"interval": a.every_seconds} if a.mode == "demo" else {"cron": a.cron}
        serve(
            nightly_flow.to_deployment(
                name=f"nightly-{a.mode}", parameters={**params, "mode": a.mode}, **sched
            ),
            # Running bootstrap from Prefect UI keeps existing state by default; set if_empty=false to reset.
            bootstrap_flow.to_deployment(
                name="bootstrap", parameters={**params, "if_empty": True}
            ),
            challenger_flow.to_deployment(
                name="challenger",
                parameters={
                    **params,
                    "candidate_config": "",
                    "candidate_name": "",
                    "candidate_model": None,
                    "reason": "proposal",
                },
            ),
            # Reason and operator have no default, so the Prefect form asks for them.
            rollback_flow.to_deployment(name="rollback", parameters=params),
            pause_flow.to_deployment(name="pause", parameters=params),
            resume_flow.to_deployment(name="resume", parameters=params),
            retention_flow.to_deployment(
                name="trace-retention", parameters=params, cron="30 3 * * *"
            ),
            limit=1,  # never run two operational mutations concurrently on the same SQLite store
        )


if __name__ == "__main__":
    main()
