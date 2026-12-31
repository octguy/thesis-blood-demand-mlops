"""Nightly blood-demand MLOps loop (`ops/daily.py`), run by Prefect or directly in a one-off job.

Flows:
- `bootstrap_flow`:  runs once before operations (computes validation reference, trains initial champion).
- `nightly_flow`:    runs nightly; catches up any missed days, each day as a retried transactional task.
    * mode="live":   evening of day D has actuals for D -> prepares forecast for D+1.
    * mode="replay": advances one day per run across the replay window (e.g., Zenodo 2018).
- `challenger_flow`: evaluates a candidate model/feature contract through the quality gate -> shadow.
- `retention_flow`:  deletes sampled inference traces older than 30 days.
- `verify_flow`:     recalculates the whole history from the raw data with `tools/verify_production.py`.
- `rollback_flow`, `pause_flow`, `resume_flow`: manual operator controls (`ops/controls.py`).

Local run (ephemeral Prefect server):
    python -m bloodcast.flows bootstrap --config configs/public/ops_zenodo_dev2018.yaml
    python -m bloodcast.flows night --config configs/public/ops_zenodo_dev2018.yaml --mode demo
    python -m bloodcast.flows challenger --config configs/public/ops_zenodo_dev2018.yaml \\
        --candidate-config configs/public/zenodo_candidates.yaml --candidate-name ridge_resq
    python -m bloodcast.flows rollback --config configs/public/ops_zenodo_dev2018.yaml --reason "..." --by "..."
Serve deployments to Prefect UI:
    python -m bloodcast.flows serve --config configs/public/ops_zenodo_dev2018.yaml --mode demo --every-seconds 20

Operating a running deployment (`./demo` calls these inside the scheduler container; output is JSON):
    python -m bloodcast.flows submit rollback --param reason="..." --param operator="..."   # queue, wait, print result
    python -m bloodcast.flows status        # store state + Prefect schedule
    python -m bloodcast.flows quiesce       # pause the nightly schedule and wait until nothing runs
    python -m bloodcast.flows schedule --pause | --resume
    python -m bloodcast.flows ready         # exit 0 only when a finished replay can be sealed; names what is missing
`--mode` defaults to the OPS_MODE environment variable.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import UTC, date, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pandas as pd
import yaml
from mlflow import MlflowClient

from . import development, privacy
from .artifacts import json_bytes
from .ops import controls, database, design, notify, received
from .ops.candidates import candidate_from_config
from .ops.daily import bootstrap, flush_run_outcomes, load_context, propose_challenger, publish_aliases, run_day
from .ops.evidence import trace_policy
from .ops.store import close_stale_attempts, export_zip, night_finished, night_started, reported_days
from .run_tags import experiment_name
from .tracking import environment_snapshot, prune_inference_traces
from .validate import DataValidationError

DIRECT = os.environ.get("BLOODCAST_DIRECT") == "1"
if DIRECT:
    from .direct import NO_CACHE, Completed, create_markdown_artifact, flow, get_run_logger, runtime, task
else:
    from prefect import flow, get_run_logger, runtime, task
    from prefect.artifacts import create_markdown_artifact
    from prefect.cache_policies import NO_CACHE
    from prefect.states import Completed


@task(cache_policy=NO_CACHE)
def _load(config: str, reset: bool = False, before=None, arrived=None, recover: bool = False):
    """`before`: with `daily_feed: true`, first bring in every day before this one. Without it, use what is there.
    `recover`, only for the one who holds the store (received.owned): settle the nights that died first, then bring in
    every day before the next forecast, so that what was repaired since a night stopped counts at once.
    `arrived`: the newest day that can be in the file by now. For a bounded public replay this is the end of the file,
    even if the night may only use the rows before its forecast date."""
    ops, source, store = received.upstream(config)
    if not reset:
        design.check(store, ops)  # before anything is written, also in the log of the nights
    if recover and database.exists(store):
        close_stale_attempts(store)  # also after the last night, when no new attempt would settle them
    if not ops.get("daily_feed"):
        return load_context(config, reset=reset)
    path = received.folder(store) / "received.csv"
    if arrived is not None and received.asks(ops):
        received.refuse_later(source, arrived, store)
    if before is not None:
        received.receive(source, path, before, night=not reset, restart=reset, store_path=store)
    elif recover and (following := received.next_night(store)) is not None:
        received.give_up(store)
        try:
            received.receive(source, path, following, store_path=store)
        except ValueError:  # an unreadable source stops the night, not the start of the services
            if not path.exists():
                raise
            logging.getLogger("bloodcast.night").exception("The source cannot be read: starting with the data of the last night")
    elif not path.exists():
        received.receive(source, path, received.next_night(store) or ops["simulation"]["start"], store_path=store)
    return load_context(config, reset=reset, source_path=path)


def _may_pass(task, run, state) -> bool:
    """A second attempt helps against a lost connection, not against data that a person has to look at first."""
    try:
        state.result()
    except DataValidationError:
        return False
    except Exception:  # noqa: BLE001 - whatever it was, Prefect raises it again
        return True
    return True


@task(cache_policy=NO_CACHE, retries=2, retry_delay_seconds=10, retry_condition_fn=_may_pass)
def night(ctx, day: str) -> dict:
    """Execute one transactional operational night (safe to retry on transient failure).

    Every attempt leaves a row in `night_runs` (real times, outcome), written outside the night's own transaction.
    """
    path = getattr(ctx.store, "path", None)
    attempt = None
    try:
        run_id = runtime.flow_run.id
    except Exception:  # noqa: BLE001
        run_id = None
    ctx.flow_run_id = run_id
    if path is not None:
        attempt = night_started(path, day, run_id)
    ctx.attempt = attempt
    try:
        ctx.data_version = received.add_version(
            received.folder(path), ctx.pcfg["source"]["path"], ctx.identity["data_sha256"])
        result = run_day(ctx, day)
    except BaseException as exc:
        night_finished(path, attempt, exc)
        raise
    finally:
        ctx.attempt = None
    night_finished(path, attempt)
    return result


def _store_schedule(config: str, schedule: dict) -> None:
    """After a scheduler restart: record the schedule now serving, without waiting for the next night."""
    from .ops.store import Store

    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    path = database.configured(ops)
    if not database.exists(path):
        return
    store = Store(path)
    try:
        if store.get_state():
            with store.write():
                store.set_state({"schedule": schedule})
    finally:
        store.close()


def _night_summary(result: dict) -> dict:
    forecast = (result["forecasts"] or {}).get("champion")
    return {
        "date": result["date"],
        "forecast": None if forecast is None else {k: forecast[k] for k in ("lower", "forecast", "upper")},
        "alerts": [f"{a['level']} {a['rule']}" for a in result["alerts"]],
        "events": [f"{e['event']} v{e['model_version']}" for e in result["events"]],
    }


def _report(results: list[dict]) -> str:
    lines = [
        "| Forecast Date | Champion Forecast [Interval] | Shadow Challenger | New Alerts | Model Events |",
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


# The only place a Production candidate can come from: a committed file inside the image, reviewed and approved
# there (`status: approved`). The deployment takes a name from it, never a path or an inline specification.
CANDIDATE_CATALOG = "configs/public/zenodo_candidates.yaml"


def _sha256(*paths: str) -> str | None:
    digest = hashlib.sha256()
    for path in paths:
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
    return digest.hexdigest()


def current_release(config: str) -> dict:
    """What this image and configuration are: commit, configuration, source data, image and environment."""
    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    with open(ops["pipeline_config"], encoding="utf-8") as stream:
        source = (yaml.safe_load(stream).get("source") or {}).get("path")
    revision = os.environ.get("BLOODCAST_SOURCE_REVISION", "") or "unknown"
    return {
        "commit": revision.removesuffix("-dirty"),
        "dirty": revision.endswith("-dirty") or revision == "unknown",
        "config_bundle_sha256": _sha256(config, ops["pipeline_config"]),
        "data_sha256": _sha256(source) if source else None,
        "image_id": os.environ.get("BLOODCAST_IMAGE_ID") or None,
        # SHA-256 of environment.json as every training and gate run of this release stores it.
        "environment_sha256": hashlib.sha256(json_bytes(environment_snapshot())).hexdigest(),
    }


@contextlib.contextmanager
def _only_one(config: str, needed: bool = True):
    """Hold the store while nights run or the history starts. Yields whether it is held; `needed`: refuse if it is not."""
    with received.owned(received.upstream(config)[2]) as mine:
        if needed and not mine:
            raise RuntimeError("Another night or start is running on this store. Wait until it ends")
        yield mine


ACCEPTED_CHANGES = "configs/public/accepted_changes.yaml"


def _accepted_change(before: str | None, after: str | None) -> str:
    """The reason for exactly this change of configuration, if it was reviewed and committed; else empty, and a person decides."""
    if before == after or not os.path.isfile(ACCEPTED_CHANGES):
        return ""
    with open(ACCEPTED_CHANGES, encoding="utf-8") as stream:
        return next((c["reason"] for c in yaml.safe_load(stream) or [] if (c["from"], c["to"]) == (before, after)), "")


def _release_gate(ctx, state: dict, config: str, bootstrapping: bool = False, starting: bool = False) -> None:
    """Record the release on the first night, refuse to go on when it changed in a way nobody decided.

    A new commit with the same configuration and data is a normal release and is recorded. New days, also late ones,
    are the same data grown. A different configuration, or a past day that was changed or removed, needs a deliberate, recorded decision: BLOODCAST_RELEASE_NOTE (./demo up --release "...").
    An image built from uncommitted changes is refused unless BLOODCAST_ALLOW_DIRTY=1 (rehearsal from a working tree).
    BLOODCAST_DEVELOPMENT_MODE=1 refuses nothing; the change is still recorded (development.py).
    `starting`: the services start. Past days that changed are left to the next night, which stops on them.
    """
    now = current_release(config)
    now["data_sha256"] = ctx.identity["data_sha256"]
    free = development.enabled()
    if now["dirty"] and not free and os.environ.get("BLOODCAST_ALLOW_DIRTY") != "1":
        raise RuntimeError(
            "This image was built from uncommitted changes. Commit, build the release again, or set "
            "BLOODCAST_ALLOW_DIRTY=1 for a rehearsal (./demo up --dirty)."
        )
    stored = state.get("release")
    if stored is not None and "config_sha256" in stored:  # the name of this hash before 22/12/2026
        stored = {("config_bundle_sha256" if k == "config_sha256" else k): v for k, v in stored.items()}
    note = os.environ.get("BLOODCAST_RELEASE_NOTE", "").strip()
    past = ""
    if starting and stored is not None and not note:
        now["data_sha256"] = stored["data_sha256"]
    elif stored is not None:  # also when the file is the one of the release: a day may have come and gone since
        found = received.changes(ctx.store, received.day_digests(ctx.data))
        if found is None:
            if stored["data_sha256"] != now["data_sha256"]:
                past = "this history does not know which days it received"
        elif found["changed"] or found["removed"]:
            past = "; ".join(f"{k} past days: {', '.join(found[k][:5])}{' ...' if len(found[k]) > 5 else ''}"
                             for k in ("changed", "removed") if found[k])
        else:  # the release keeps the data it started with; each night records its own version in data_versions
            now["data_sha256"] = stored["data_sha256"]
    if stored is not None and not note and not past:
        note = _accepted_change(stored["config_bundle_sha256"], now["config_bundle_sha256"])
    # What was accepted when the services started holds for the night after it, and only for that one.
    accepted = {"past": past, "last_run_day": state.get("last_run_day")}
    if past and stored == now and state.get("releases", [{}])[-1].get("accepted") == accepted:
        return
    if past and note and not free and received.note_spent(state.get("releases", []), note, state.get("last_run_day")):
        raise RuntimeError(f"The release note has already approved an earlier correction of the past, and does not approve this one ({past}). "
                           "Look at it, then release again with a new note.")
    if stored is not None and not note and not free and (
        stored["config_bundle_sha256"] != now["config_bundle_sha256"] or past
    ):
        raise RuntimeError(
            "The configuration or the data differs from the ones this Production history started with "
            f"(stored config {str(stored['config_bundle_sha256'])[:12]}, now {str(now['config_bundle_sha256'])[:12]}"
            f"{'; ' + past if past else ''}). "
            "If this is a deliberate release, run ./demo up --release \"reason\"."
        )
    if stored is None or stored != now or past:
        history = [*state.get("releases", []), {"at": datetime.now(UTC).isoformat(timespec="seconds"), **now,
                   "note": "bootstrap" if bootstrapping else (note or "; ".join(filter(None, (
                       development.MARK if free else "new image, same configuration and data", past)))),
                   **({"accepted": accepted} if past else {}), **({"evidence": development.MARK} if free else {})}]
        ctx.store.set_state({"release": now, "releases": history})
        ctx.store.commit()


@flow(name="bootstrap")
def bootstrap_flow(
    config: str = "configs/public/ops_zenodo_dev2018.yaml",
    start: str | None = None,
    if_empty: bool = False,
) -> dict:
    """Initialize operational state: resets the SQLite store and MLflow model registry for this config.

    With if_empty=True, keeps existing state untouched (safe on container restarts).
    """
    with _only_one(config, needed=not if_empty) as mine:
        return _bootstrap(config, start, if_empty, mine)


def _bootstrap(config: str, start: str | None, if_empty: bool, mine: bool) -> dict:
    log = get_run_logger()
    ops = yaml.safe_load(open(config, encoding="utf-8"))
    start = start or ops["simulation"]["start"]

    if if_empty:
        try:
            design.check(received.upstream(config)[2], ops)
        except design.OtherDesign as other:  # the pages start and show it; every night refuses, with the same sentence
            log.error("%s", other)
            return {}
        ctx = _load(config, recover=mine)  # while a night runs the services start on the data it has read
        st = ctx.store.get_state()
        ctx.store.close()
        if st:
            ctx = _load(config)
            try:
                _release_gate(ctx, st, config, starting=bool(ops.get("daily_feed")))
            finally:
                ctx.store.close()
            log.info(
                "Operational store already initialized (last_run_day=%s): skipping bootstrap.",
                st["last_run_day"],
            )
            return st
        if not mine:
            raise RuntimeError("Another start is running on this store. Wait until it ends")

    ctx = _load(config, reset=True, before=start)
    ctx.data_version = received.add_version(  # as every night does, so the first model names its data too
        received.folder(ctx.store.path), ctx.pcfg["source"]["path"], ctx.identity["data_sha256"])
    val = bootstrap(ctx, start)
    st = ctx.store.get_state()
    _release_gate(ctx, st, config, bootstrapping=True)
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
    mode: str = "replay",
    until: str | None = None,
    schedule: dict | None = None,
) -> list[dict]:
    """Run one operational night (replay mode) or catch up to tomorrow (live mode).

    `schedule` ({"every_seconds": N} or {"cron": "..."}) is the schedule this deployment runs on. It is stored in
    the state as `schedule`, next to `last_run_at`, so readers can tell whether the pipeline is on time.
    """
    with _only_one(config):
        return _nights(config, _mode(mode), until, schedule)  # a deployment stored in Prefect can still carry the old name


# Exact SHA-256 of each public replay file through the low day, including both components and all earlier rows.
ZENODO_LOW_DAYS = {
    "2018-02-15": "18a4430bf10de20c9a390f773e2bd9d7f4c0e7829680d01637df4ba8fc8bfff6",
    "2018-02-16": "a83e5558a220136dec3f175171be2d60b4151ee0450a893bce1f60c0c6267744",
    "2019-02-04": "39ffd0b1c42d4971f4ba1adb4973c5743177a09c708d5955e8b5d0cb2a0ca089",
    "2019-02-05": "f9017fc1c040180ae0f9cde4c1325f29ca3ed082407eed6aa38d5effab26f26d",
    "2019-03-09": "02b6792f59cf66200a8c88d7dbdf04095b9650b0c76eca7d46384793657ef718",
}


def _answer(config: str, ops: dict, stop: Exception) -> bool:
    """After a replay stops, record a scripted answer for an exact public file or a configured unknown day."""
    from .ops import entry, policies

    if isinstance(stop, policies.UnusualValue):
        digest = ZENODO_LOW_DAYS.get(str(stop.day.date()))
        if not digest or stop.value <= 0 or stop.value >= stop.level / stop.ratio:
            return False
        try:
            entry.confirm(config, stop.day, by="scripted-operator", expected_sha256=digest)
        except entry.Refused:
            return False
        return True
    if not isinstance(stop, policies.UnknownDays):
        return False
    given = {str(a["day"]): a["by"] for a in (ops.get("simulation") or {}).get("answers") or []}
    asked = [str(day.date()) for day in stop.days]
    if not {*asked} <= {*given}:
        return False
    for day in asked:
        entry.save(config, day, unknown=True, by=given[day])
        get_run_logger().warning("The night stopped: %s has no number. Answered as written in the configuration: unknown, by %s", day, given[day])
    return True


def _look_at_source(ctx, config: str, day: pd.Timestamp) -> None:
    """Days that somebody entered by hand and for which the source has another number since then. The entry stands; a person chooses."""
    from .ops import entry, notify

    try:
        desk = entry.Desk(config)
        with received.log_for(desk.store) as log:
            found = [str(d.date()) for d, _, _ in desk.differing(log)]
    except (entry.Refused, OSError, ValueError):  # the night itself says what is wrong with the source
        return
    if found != (ctx.store.get_state().get("source_differs") or []):
        ctx.store.set_state({"source_differs": found})
        ctx.store.commit()
    if found:
        notify.send(ctx, "source_differs", day.date(), "ngày " + ", ".join(f"{pd.Timestamp(d):%d/%m/%Y}" for d in found[:5]))


def _fed_night(config: str, place, day: pd.Timestamp, arrived: pd.Timestamp | None) -> tuple:
    """One night on the data it receives first. Returns its context, still open, and its result."""
    ctx = None
    try:
        ctx = _load(config, before=day, arrived=arrived)
        _look_at_source(ctx, config, day)
        _release_gate(ctx, ctx.store.get_state(), config)
        return ctx, night(ctx, str(day.date()))
    except Exception:
        # Neither may hide the error that stopped the night. Without a context the data could not be read, and the next start
        # gives the night up again.
        with contextlib.suppress(sqlite3.Error):
            received.give_up(place)
        if ctx is not None:
            with contextlib.suppress(sqlite3.Error):
                ctx.store.close()
        raise


def _tell_stopped(config: str, day: pd.Timestamp, stop: Exception, mode: str) -> None:
    """Somebody has to act before there is a forecast. Whatever goes wrong here, the error of the night is the one that is raised."""
    from .ops.store import Store

    with contextlib.suppress(Exception):
        ops = yaml.safe_load(Path(config).read_text(encoding="utf-8"))
        store = Store(received.upstream(config)[2])
        try:
            notify.stopped(SimpleNamespace(store=store, ops=ops), day.date(), stop, mode=mode)
        finally:
            store.conn.close()


def _nights(config: str, mode: str, until: str | None, schedule: dict | None) -> list[dict]:
    log = get_run_logger()
    ctx = _load(config, recover=True)
    fed = ctx.ops.get("daily_feed", False)
    st = ctx.store.get_state()
    if not st:
        ctx.store.close()
        raise RuntimeError(
            "Operational store is not bootstrapped: run bootstrap_flow first."
        )

    if not fed:  # otherwise before each night, on the data that night received
        try:
            _release_gate(ctx, st, config)
        except RuntimeError:
            ctx.store.close()
            raise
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
        if mode == "replay":
            end = pd.Timestamp(sim_end)
            until = str(min(nxt, end).date()) if nxt <= end else None
        else:
            until = str(date.today() + timedelta(days=1))

    if until is None or pd.Timestamp(until) < nxt:
        finished = until is None and mode == "replay"
        if finished:  # an outage on the last night leaves MLflow behind, and no later night would catch it up
            publish_aliases(ctx)
            flush_run_outcomes(ctx)
            st = ctx.store.get_state()
        replay_done = mode == "replay"
        if (
            backfill
            or st.get("run_mode") != mode
            or st.get("replay_completed") != replay_done
        ):
            ctx.store.set_state(
                {**backfill, "run_mode": mode, "replay_completed": replay_done,
             **({"schedule": schedule} if schedule else {})}
            )
            ctx.store.commit()
        log.info(
            "No remaining nights to run (last_run_day=%s, mode=%s).",
            st["last_run_day"],
            mode,
        )
        log.info("RESULT %s", json.dumps({"nights": [], "last_run_day": st["last_run_day"]}))
        ctx.store.close()
        if finished and not any(st.get(k) for k in ("outcomes_pending", "retired_runs_pending", "aliases_pending")):
            _stop_own_schedule(log)
        return []

    results = []
    for d in pd.date_range(nxt, pd.Timestamp(until), freq="D"):
        if fed:
            ctx.store.close()
            arrived = pd.Timestamp(until) - pd.Timedelta(days=1) if mode == "live" else None
            if mode == "replay" and ctx.ops.get("source_nrows") and sim_end:
                arrived = pd.Timestamp(sim_end)  # The bounded public replay already holds the whole year.
            try:
                ctx, result = _fed_night(config, ctx.store.path, d, arrived)
            except Exception as stop:
                if isinstance(stop, DataValidationError) and mode == "replay" and _answer(config, ctx.ops, stop):
                    pass
                else:
                    _tell_stopped(config, d, stop, mode)
                    raise
                ctx, result = _fed_night(config, ctx.store.path, d, arrived)
            results.append(result)
        else:
            results.append(night(ctx, str(d.date())))

    for r in results:
        with contextlib.suppress(Exception):  # a night that is saved never fails for a message
            notify.after_night(ctx, r["date"], r["alerts"], mode=mode)
    replay_done = bool(
        mode == "replay"
        and sim_end
        and results[-1]["date"] >= str(pd.Timestamp(sim_end).date())
    )
    ctx.store.set_state(
        {
            **backfill,
            "run_mode": mode,
            "replay_completed": replay_done,
            "last_run_at": datetime.now(UTC).isoformat(timespec="seconds"),
            **({"schedule": schedule} if schedule else {}),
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

    log.info("RESULT %s", json.dumps({"nights": [_night_summary(r) for r in results]}, default=str))
    create_markdown_artifact(
        key="nightly",
        markdown=_report(results),
        description=f"Nightly results {results[0]['date']} -> {results[-1]['date']}",
    )
    return results


def _propose(config: str, raw: dict, candidate_name: str, reason: str, operator: str) -> dict:
    if operator.strip():
        reason = f"{reason} (operator: {operator.strip()})"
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
    log.info("RESULT %s", json.dumps(res, default=str))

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


@flow(name="challenger")
def challenger_flow(
    config: str,
    candidate_name: str,
    reason: str = "proposal",
    operator: str = "",
) -> dict:
    """Submit an approved candidate from the committed catalog into the quality gate -> shadow lifecycle.

    The code route: a candidate reaches Production only as an entry of the catalog inside the running image
    (reviewed, committed, `status: approved`). There is no parameter for a path or an inline specification.
    `operator` is recorded with the reason in the model events.
    """
    with open(CANDIDATE_CATALOG, encoding="utf-8") as stream:
        catalog = yaml.safe_load(stream)
    return _propose(config, catalog, candidate_name, reason, operator)


def _control(config: str, action, **details) -> dict:
    ctx = _load(config)
    try:
        result = action(ctx, **details)
    finally:
        ctx.store.close()
    log = get_run_logger()
    log.info("%s: %s", action.__name__, result)
    log.info("RESULT %s", json.dumps(result, default=str))
    return result


@flow(name="rollback")
def rollback_flow(config: str, reason: str, operator: str, horizon: str = "") -> dict:
    """Restore the previous champion from the next forecast and pause automatic model changes. `horizon`: week or month, for the
    model of a longer period."""
    return _control(config, controls.rollback, reason=reason, operator=operator, **({"horizon": horizon} if horizon else {}))


@flow(name="pause")
def pause_flow(config: str, reason: str, operator: str) -> dict:
    """Stop automatic retraining and promotion. Nightly forecasts continue."""
    return _control(config, controls.pause, reason=reason, operator=operator)


@flow(name="resume")
def resume_flow(config: str, operator: str) -> dict:
    """Allow automatic retraining and promotion again."""
    return _control(config, controls.resume, operator=operator)


VERIFIER = "tools/verify_production.py"
RELEASE_GIT_DIR = "/release.git"  # mounted read-only by docker-compose.demo.yml


def _verification_snapshot(store: str | Path) -> bytes:
    # A night commits SQLite before publishing its MLflow evidence and recording the finished attempt.
    deadline = time.monotonic() + 60
    while True:
        history = export_zip(store)
        with ZipFile(BytesIO(history)) as archive:
            state = json.loads(archive.read("state.json"))
            day = state.get("last_run_day")
            attempts = (
                csv.DictReader(StringIO(archive.read("night_runs.csv").decode()))
                if "night_runs.csv" in archive.namelist() else ()
            )
            statuses = {row["status"] for row in attempts if row["forecast_date"] == day}
        if not state.get("outcomes_pending") and ("started" not in statuses or "ok" in statuses):
            return history
        if time.monotonic() >= deadline:
            raise RuntimeError("The exported history still has unfinished night or MLflow evidence.")
        time.sleep(2)


@flow(name="verify")
def verify_flow():
    """Independently verify the configured public Production history and publish the read-only report."""
    status, partial = 2, False
    try:
        config = os.environ["OPS_CONFIG"]
        ops = yaml.safe_load(Path(config).read_text(encoding="utf-8"))
        pipeline = ops["pipeline_config"]
        source = yaml.safe_load(Path(pipeline).read_text(encoding="utf-8"))["source"]
        if (ops.get("tracking_role") != "production" or source["name"] != "zenodo_platelet"
                or privacy.is_private(source, pipeline, config)):
            raise RuntimeError("Verification requires a public Zenodo Production configuration.")
        store = database.configured(ops)
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "export.zip"
            history.write_bytes(_verification_snapshot(store))
            summary = Path(tmp) / "summary.json"
            done = subprocess.run(
                [sys.executable, VERIFIER, "--export", str(history), "--source", source["path"], "--config", config,
                 "--mlflow-uri", os.environ["MLFLOW_TRACKING_URI"], "--git-dir", RELEASE_GIT_DIR,
                 "--refit", "--report-json", str(summary)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False, timeout=1800,
            )
            status, report = done.returncode, done.stdout.strip()
            if status == 3:
                result = json.loads(summary.read_text(encoding="utf-8"))
                partial = not result["skipped"] and result["nights"] < result["planned"]
                if not partial:
                    status = 1
    except Exception as exc:  # noqa: BLE001 - publish an artifact even when preparation or the checker fails
        status = 2
        report = f"Verification could not finish ({type(exc).__name__})."
        if isinstance(exc, RuntimeError):
            report = str(exc)

    verdict = report.splitlines()[-1] if report else "The checker printed no results."
    summary = verdict if status == 0 or partial else f"FAILED · {verdict}"
    create_markdown_artifact(
        key="verification", markdown=f"**{summary}**\n\n```text\n{report}\n```", description=summary
    )
    log = get_run_logger()
    log.info("%s", report)
    log.info("RESULT %s", json.dumps({"verdict": summary, "exit_status": status}))
    if status == 0:
        return Completed(message=verdict)
    if partial:
        return Completed(name="Incomplete", message=verdict)
    raise RuntimeError(summary)


@flow(name="trace-retention")
def retention_flow(config: str = "configs/public/ops_zenodo_dev2018.yaml") -> int | None:
    """Delete sampled inference traces older than 30 days, unless the experiment keeps them (tracing.retention_days:
    null). Returns None when tracing never ran."""
    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    client = MlflowClient(os.environ.get("MLFLOW_TRACKING_URI", ops["mlflow_tracking_uri"]))
    name = experiment_name(ops, "inference")
    if client.get_experiment_by_name(name) is None:
        get_run_logger().info("No inference traces to prune: %s does not exist.", name)
        return None
    if trace_policy(ops)[1] == "keep":  # the experiment may still carry an older tag until the next night loads
        get_run_logger().info("Traces of %s are kept by the configuration: nothing deleted.", name)
        return 0
    cutoff, count = prune_inference_traces(client, name, apply=True)
    if cutoff is None:
        get_run_logger().info("Traces of %s are kept: nothing deleted.", name)
        return count
    get_run_logger().info("Deleted %d inference traces older than 30 days from %s.", count, name)
    return count


# --- Operating a running system: everything below talks to the Prefect API and prints JSON -------------------

DEPLOYMENTS = {
    "rollback": "rollback/rollback",
    "pause": "pause/pause",
    "resume": "resume/resume",
    "challenger": "challenger/challenger",
    "verify": "verify/verify",
    "trace-retention": "trace-retention/trace-retention",
}
BUSY = ("RUNNING", "PENDING", "CANCELLING")


def _mode(value: str | None = None) -> str:
    """The run mode: the argument, else OPS_MODE, else replay. `demo` is the old name of replay."""
    mode = (value or os.environ.get("OPS_MODE") or "replay").strip()
    if mode not in ("replay", "demo", "live"):
        raise SystemExit(f"OPS_MODE must be replay or live, not {mode!r}")
    return "replay" if mode == "demo" else mode


def _deployment_name(name: str, mode: str) -> str:
    if name == "nightly":
        return f"nightly/nightly-{mode}"
    if name not in DEPLOYMENTS:
        raise SystemExit(f"Unknown deployment {name!r}; expected one of {['nightly', *DEPLOYMENTS]}")
    return DEPLOYMENTS[name]


def _client():
    from prefect.client.orchestration import get_client

    return get_client(sync_client=True)


# Prefect variable that records a deliberate pause. serve() registers its deployments as active each time it starts, so
# without this record a restart (a backup, a new image) would quietly turn a paused schedule back on.
HOLD = "nightly_hold"


def _set_hold(client, held: bool) -> None:
    from prefect.client.schemas.actions import VariableCreate
    from prefect.exceptions import ObjectAlreadyExists, ObjectNotFound

    if held:
        with contextlib.suppress(ObjectAlreadyExists):
            client.create_variable(VariableCreate(name=HOLD, value=True))
    else:
        with contextlib.suppress(ObjectNotFound):
            client.delete_variable_by_name(HOLD)


def _before_serving() -> bool:
    """Remove the nightly deployment under its old name, so two schedules never run; return whether nights are on hold."""
    from prefect.exceptions import ObjectNotFound

    with _client() as client:
        with contextlib.suppress(ObjectNotFound):
            client.delete_deployment(client.read_deployment_by_name("nightly/nightly-demo").id)
        return client.read_variable_by_name(HOLD) is not None


def _own_deployment() -> str | None:
    return runtime.deployment.id


def _stop_own_schedule(log) -> None:
    """The year is over and MLflow has all of it: no more ticks. A failure here never fails the night."""
    try:
        if own := _own_deployment():
            with _client() as client:
                client.pause_deployment(own)
            log.info("Replay finished and published: nightly schedule stopped.")
    except Exception as exc:  # noqa: BLE001 - the next tick tries again
        log.warning("The replay is finished but its schedule could not be stopped: %s", exc)


def _say(message: str) -> None:
    print(f"# {message}", file=sys.stderr, flush=True)


def _flow_run_logs(client, run) -> list[str]:
    from prefect.client.schemas.filters import LogFilter, LogFilterFlowRunId
    from prefect.client.schemas.sorting import LogSort

    logs = client.read_logs(
        log_filter=LogFilter(flow_run_id=LogFilterFlowRunId(any_=[run.id])), sort=LogSort.TIMESTAMP_ASC
    )
    return [log.message for log in logs]


def submit(deployment: str, parameters: dict, mode: str, timeout: float) -> int:
    """Queue a run of a deployment, wait until it ends and print its outcome as JSON.

    Mutating operator runs wait for the active night and can pass overdue ticks. Verification has its own runner.
    """
    name = _deployment_name(deployment, mode)
    with _client() as client:
        target = client.read_deployment_by_name(name)
        run = client.create_flow_run_from_deployment(target.id, parameters=parameters)
        _say(f"Submitted {name} as run {run.name}")
        nightly = None if deployment in ("nightly", "verify") else _nightly(client, mode)
        deadline = time.monotonic() + timeout
        seen = None
        while True:
            run = client.read_flow_run(run.id)
            if run.state.name != seen:
                seen = run.state.name
                _say(seen)
            if run.state.is_final():
                break
            if time.monotonic() > deadline:
                print(json.dumps({"deployment": name, "run": run.name, "state": run.state.name, "timeout": True}))
                return 2
            if run.state.type.name == "SCHEDULED":
                _let_operator_pass(client, nightly, run)
            time.sleep(2)
        messages = _flow_run_logs(client, run)
    result = next(
        (json.loads(m.removeprefix("RESULT ")) for m in reversed(messages) if m.startswith("RESULT ")), None
    )
    status = 0 if run.state.is_completed() else 1
    if deployment == "verify":
        if run.state.name == "Incomplete":
            status = 3
        # The state and artifact can be visible before Prefect flushes the flow logs.
        if result is None:
            result = {"verdict": run.state.message, "exit_status": status}
    out = {
        "deployment": name,
        "run": run.name,
        "state": run.state.name,
        "started": run.start_time.isoformat() if run.start_time else None,
        "ended": run.end_time.isoformat() if run.end_time else None,
        "result": result,
        "error": None if run.state.is_completed() else run.state.message,
    }
    print(json.dumps(out, default=str))
    return status


def _nightly(client, mode: str):
    try:
        return client.read_deployment_by_name(_deployment_name("nightly", mode))
    except Exception:  # noqa: BLE001 - not registered yet
        return None


def _busy_runs(client) -> list:
    from prefect.client.schemas.filters import (
        FlowRunFilter,
        FlowRunFilterState,
        FlowRunFilterStateType,
    )
    from prefect.client.schemas.objects import StateType
    from prefect.client.schemas.sorting import FlowRunSort

    active = [StateType[name] for name in (*BUSY, "SCHEDULED")]
    runs: dict = {}  # every page: a running night can stand behind more overdue ticks than one page holds
    while page := [r for r in client.read_flow_runs(
        flow_run_filter=FlowRunFilter(state=FlowRunFilterState(type=FlowRunFilterStateType(any_=active))),
        sort=FlowRunSort.EXPECTED_START_TIME_ASC,
        offset=len(runs),
    ) if r.id not in runs]:
        runs.update((r.id, r) for r in page)
    horizon = datetime.now(UTC) + timedelta(seconds=5)
    live = []
    for r in runs.values():
        if r.state.type.name in BUSY:
            if _abandoned(r):
                _mark_crashed(client, r)
                continue
            live.append(r)
        elif r.expected_start_time and r.expected_start_time <= horizon:
            live.append(r)
    return live


def _container_started() -> datetime:
    """When process 1 of this container started. No process of an earlier container is still alive."""
    ticks = int(Path("/proc/1/stat").read_text().rsplit(")", 1)[1].split()[19])  # field 22, starttime
    boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines() if line.startswith("btime"))
    return datetime.fromtimestamp(boot + ticks / os.sysconf("SC_CLK_TCK"), UTC)


def _abandoned(run) -> bool:
    """A run left Running or Submitting by a process that was killed: its process no longer exists in this container
    (the scheduler runs the flows), or it last changed state before this container started. A run with no recorded
    process is otherwise still alive, however long it takes: calling it dead would let a backup copy live writes."""
    if run.state and run.state.timestamp and run.state.timestamp < _container_started():
        return True
    pid = str(getattr(run, "infrastructure_pid", None) or "").rsplit(":", 1)[-1]
    return pid.isdigit() and not os.path.exists(f"/proc/{pid}")


def _mark_crashed(client, run) -> None:
    from prefect.states import Crashed

    with contextlib.suppress(Exception):  # housekeeping only
        client.set_flow_run_state(run.id, Crashed(message="Process ended before the run finished"), force=True)


def _drop_overdue_ticks(client, deployment, busy: list) -> list:
    """Delete waiting scheduler ticks of the nightly deployment and return the runs that are real work.

    Prefect keeps overdue ticks when a schedule is paused, so after an outage a pause would first run every one of
    them. A tick carries no data: the store decides which night is next.
    """
    if deployment is None:
        return busy
    keep = []
    for r in busy:
        if r.state.type.name == "SCHEDULED" and r.auto_scheduled and r.deployment_id == deployment.id:
            client.delete_flow_run(r.id)
        else:
            keep.append(r)
    return keep


def _let_operator_pass(client, deployment, run) -> None:
    """Drop the overdue nightly ticks waiting ahead of an operator's run, except the newest.

    Runs start in the order they fall due, so after an outage a rollback would wait for every overdue night. The
    newest tick stays: on a live schedule it is the night of the day.
    """
    if deployment is None:
        return
    ahead = [r for r in _busy_runs(client)
             if r.state.type.name == "SCHEDULED" and r.auto_scheduled and r.deployment_id == deployment.id
             and r.expected_start_time <= run.expected_start_time]
    for r in sorted(ahead, key=lambda r: r.expected_start_time)[:-1]:
        client.delete_flow_run(r.id)


def quiesce(mode: str, timeout: float) -> int:
    """Pause the nightly schedule, drop its overdue ticks, then wait until no flow run is running or due."""
    with _client() as client:
        deployment = _nightly(client, mode)
        if deployment is not None:
            _set_hold(client, True)
            client.pause_deployment(deployment.id)
        deadline = time.monotonic() + timeout

        def look() -> list:
            return _drop_overdue_ticks(client, deployment, _busy_runs(client))

        # Look twice before saying nothing runs: a run that ends between two pages moves the next one past the reader.
        while (busy := look() or look()) and time.monotonic() < deadline:
            time.sleep(2)
    print(json.dumps({"paused": deployment is not None, "busy": [r.name for r in busy]}))
    return 0 if not busy else 2


def schedule(mode: str, pause: bool, resume: bool) -> int:
    """Pause or resume the nightly schedule. Takes effect at once."""
    with _client() as client:
        deployment = _nightly(client, mode)
        if deployment is None:
            print(json.dumps({"error": "nightly deployment is not registered"}))
            return 1
        if pause:
            _set_hold(client, True)
            client.pause_deployment(deployment.id)
        if resume:
            _set_hold(client, False)
            client.resume_deployment(deployment.id)
        deployment = client.read_deployment(deployment.id)
        print(json.dumps({"paused": deployment.paused, "every_seconds": _interval(deployment)}))
    return 0


def _interval(deployment) -> float | None:
    for item in deployment.schedules or []:
        interval = getattr(item.schedule, "interval", None)
        if interval is not None:
            return interval.total_seconds()
    return None


def status(config: str, mode: str) -> int:
    """One JSON document: operational state from the store and the schedule from Prefect."""
    from .ops.store import Store

    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    path = database.configured(ops)
    out: dict[str, Any] = {"config": config, "store": str(path), "mode": mode, "now": datetime.now(UTC).isoformat()}
    if database.exists(path):
        store = Store(path, readonly=True)
        try:
            state = store.get_state()
            events = store.query("SELECT date, event, model_version, details FROM model_events ORDER BY rowid DESC LIMIT 5")
            last = [{k: r[k] for k in ("date", "score", "covered")} for r in reported_days(store, 1)]
            alerts = store.query("SELECT COUNT(*) AS n FROM alerts")[0]["n"]
        finally:
            store.conn.close()
        keep = (
            "ops_start", "ops_end", "last_run_day", "last_run_at", "replay_completed", "champion", "challenger",
            "shadow_start", "shadow_days", "active_alerts", "schedule", "release", "automation_paused", "registered_model", "reference_score",
        )
        out["state"] = {k: state.get(k) for k in keep}
        out["state"]["shadow_scored_days"] = len(state.get("shadow_scores") or [])
        out["last_scored"] = last[0] if last else None
        out["alerts_recorded"] = alerts
        out["recent_events"] = events
    else:
        out["state"] = None
    try:
        with _client() as client:
            deployment = _nightly(client, mode)
            runs = _busy_runs(client)
            nxt = None
            if deployment is not None:
                from prefect.client.schemas.filters import (
                    FlowRunFilter,
                    FlowRunFilterState,
                    FlowRunFilterStateType,
                )
                from prefect.client.schemas.objects import StateType
                from prefect.client.schemas.sorting import FlowRunSort

                upcoming = client.read_flow_runs(
                    flow_run_filter=FlowRunFilter(
                        state=FlowRunFilterState(type=FlowRunFilterStateType(any_=[StateType.SCHEDULED]))
                    ),
                    sort=FlowRunSort.EXPECTED_START_TIME_ASC,
                    limit=5,
                )
                future = [r for r in upcoming if r.deployment_id == deployment.id and r.expected_start_time]
                nxt = future[0].expected_start_time.isoformat() if future else None
            out["prefect"] = {
                "reachable": True,
                "nightly_registered": deployment is not None,
                "schedule_paused": None if deployment is None else deployment.paused,
                "every_seconds": None if deployment is None else _interval(deployment),
                "next_run": nxt,
                "running": [r.name for r in runs if r.state.type.name in BUSY],
            }
    except Exception as exc:  # noqa: BLE001 - report instead of failing the whole status
        out["prefect"] = {"reachable": False, "error": str(exc)[:200]}
    print(json.dumps(out, default=str))
    return 0


def ready(config: str, mode: str) -> int:
    """Whether the finished replay can be sealed: one JSON line that names everything still missing.
    In development mode nothing is checked and nothing is held back, but the answer is never "ready"."""
    if development.enabled():
        print(json.dumps({"ready": False, "checked": False, "missing": [development.MARK]}))
        return 0
    from .ops.readiness import missing_evidence
    from .ops.store import Store

    with open(config, encoding="utf-8") as stream:
        ops = yaml.safe_load(stream)
    path = database.configured(ops)
    store = Store(path, readonly=True)
    try:
        missing = missing_evidence(store, MlflowClient(os.environ["MLFLOW_TRACKING_URI"]), ops)
    finally:
        store.conn.close()
    with _client() as client:
        deployment = _nightly(client, mode)
        if deployment is None or not deployment.paused:
            missing.append("the nightly schedule has not stopped")
        if running := [r.name for r in _busy_runs(client) if r.state.type.name in BUSY]:
            missing.append(f"still running: {', '.join(running)}")
    print(json.dumps({"ready": not missing, "missing": missing}))
    return 1 if missing else 0


def deployments(config: str, mode: str, stored: dict, paused: bool = False) -> list:
    """What the scheduler serves. MODULE_PATH makes each run import `bloodcast.flows`. The default, FILE_PATH, imports
    this file again as a package named `flows`, and every model trained there would be pickled under that name and
    could not be loaded outside a Prefect run.
    """
    from prefect.deployments.runner import EntrypointType

    params = {"config": config}
    module = {"entrypoint_type": EntrypointType.MODULE_PATH}
    sched = {"interval": stored["every_seconds"]} if mode == "replay" else {"cron": stored["cron"]}
    return [
        nightly_flow.to_deployment(
            name=f"nightly-{mode}", parameters={**params, "mode": mode, "schedule": stored},
            paused=paused, **sched, **module
        ),
        # No bootstrap here: it can reset the store. It runs only as the one-off `bootstrap` service.
        challenger_flow.to_deployment(
            name="challenger", parameters={**params, "reason": "proposal", "operator": ""}, **module
        ),
        # Reason and operator have no default, so the Prefect form asks for them.
        rollback_flow.to_deployment(name="rollback", parameters=params, **module),
        pause_flow.to_deployment(name="pause", parameters=params, **module),
        resume_flow.to_deployment(name="resume", parameters=params, **module),
        retention_flow.to_deployment(name="trace-retention", parameters=params, cron="30 3 * * *", **module),
    ]


def main() -> None:
    p = argparse.ArgumentParser(description="Run or schedule the bloodcast operational loop")
    commands = ["bootstrap", "night", "challenger", "rollback", "pause", "resume"]
    if DIRECT:
        logging.basicConfig(format="%(message)s")
        logging.getLogger("bloodcast").setLevel(logging.INFO)
    else:
        commands.extend(["serve", "serve-verify", "submit", "status", "quiesce", "schedule", "ready"])
    p.add_argument("command", choices=commands)
    p.add_argument("target", nargs="?", help="submit: deployment name (nightly, rollback, pause, resume, challenger...)")
    p.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="submit: flow parameter")
    p.add_argument("--timeout", type=float, default=1800, help="submit, quiesce: seconds to wait")
    p.add_argument("--pause", action="store_true", help="schedule: pause the nightly schedule")
    p.add_argument("--resume", action="store_true", help="schedule: resume the nightly schedule")
    p.add_argument("--config", default=os.environ.get("OPS_CONFIG") or "configs/public/ops_zenodo_dev2018.yaml")
    p.add_argument(
        "--candidate-config",
        default="",
        help="challenger (local development): YAML file with a candidates catalog",
    )
    p.add_argument(
        "--reason",
        default="",
        help="challenger, rollback, pause: reason recorded in model events",
    )
    p.add_argument("--horizon", default="", help="rollback: week or month, the model of a longer period instead of the one for tomorrow")
    p.add_argument("--by", default="", help="rollback, pause, resume: who made the decision")
    p.add_argument(
        "--candidate-name", default="", help="Approved entry in a candidate catalog"
    )
    p.add_argument("--mode", choices=["replay", "demo", "live"], default=None, help="default: OPS_MODE, else replay (demo: its old name)")
    p.add_argument(
        "--every-seconds",
        type=int,
        default=int(os.environ.get("DEMO_SECONDS_PER_DAY") or 30),
        help="replay: interval in seconds between simulated nights",
    )
    p.add_argument(
        "--cron",
        default="0 20 * * *",
        help="live: nightly cron schedule (default 20:00)",
    )
    p.add_argument("--store-schedule", action="store_true",
                   help="night: an outside scheduler starts this command at --cron; record that for the pages")
    p.add_argument("--until", default=None, metavar="YYYY-MM-DD", help="night: run every night up to this forecast date")
    p.add_argument(
        "--if-empty",
        action="store_true",
        help="bootstrap: skip if the operational store already has state",
    )

    a = p.parse_args()
    a.mode = _mode(a.mode)
    params = {"config": a.config}
    if a.command == "submit":
        if not a.target:
            p.error("submit needs a deployment name")
        parameters = dict(item.partition("=")[::2] for item in a.param)
        sys.exit(submit(a.target, parameters, a.mode, a.timeout))
    if a.command == "status":
        sys.exit(status(a.config, a.mode))
    if a.command == "ready":
        sys.exit(ready(a.config, a.mode))
    if a.command == "quiesce":
        sys.exit(quiesce(a.mode, a.timeout))
    if a.command == "schedule":
        sys.exit(schedule(a.mode, a.pause, a.resume))
    if a.command == "bootstrap":
        bootstrap_flow(**params, if_empty=a.if_empty)
    elif a.command == "night":
        nightly_flow(**params, mode=a.mode, until=a.until, schedule={"cron": a.cron} if a.store_schedule else None)
    elif a.command == "challenger":
        # Local development only; the Production deployment takes a catalog name and nothing else.
        with open(a.candidate_config, encoding="utf-8") as stream:
            _propose(a.config, yaml.safe_load(stream), a.candidate_name, a.reason or "proposal", a.by)
    elif a.command == "rollback":
        rollback_flow(**params, reason=a.reason, operator=a.by, **({"horizon": a.horizon} if a.horizon else {}))
    elif a.command == "pause":
        pause_flow(**params, reason=a.reason, operator=a.by)
    elif a.command == "resume":
        resume_flow(**params, operator=a.by)
    elif a.command == "serve-verify":
        from prefect.deployments.runner import EntrypointType

        from bloodcast.flows import verify_flow as installed_verify

        installed_verify.serve(name="verify", entrypoint_type=EntrypointType.MODULE_PATH, limit=1)
    else:
        from prefect import serve

        # The installed module, not this script run as __main__: see deployments().
        from bloodcast.flows import deployments as installed_deployments

        stored = {"every_seconds": a.every_seconds} if a.mode == "replay" else {"cron": a.cron}
        _store_schedule(a.config, stored)
        # limit=1: never run two operational mutations concurrently on the same SQLite store
        serve(*installed_deployments(a.config, a.mode, stored, paused=_before_serving()), limit=1)


if __name__ == "__main__":
    main()
