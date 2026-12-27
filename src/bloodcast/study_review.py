"""Native engineer evidence derived from recorded public development runs."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import pandas as pd
from mlflow.entities import Metric
from mlflow.exceptions import MlflowException

from .artifacts import csv_bytes
from .evaluate import pinball_daily
from .tracking import FINISHED, OPERATING_EXPERIMENTS, PILOT_EXPERIMENT, WORKFLOWS

NOTE = "mlflow.note.content"
MARKER = "<!-- bloodcast:engineering-review -->"


def run_link(root, run, label, *, artifacts=False):
    tab = "/artifacts" if artifacts else ""
    return f"[{label}]({root.rstrip('/')}/#/experiments/{run.info.experiment_id}/runs/{run.info.run_id}{tab})"


def set_note(client, run, note):
    previous = run.data.tags.get(NOTE, "")
    before, marker, after = previous.partition(MARKER)
    if marker and MARKER in after:
        previous = (before + after.partition(MARKER)[2]).strip()
    updated = "\n\n".join(filter(None, (previous, MARKER, note, MARKER)))
    if run.data.tags.get(NOTE) != updated:
        client.set_tag(run.info.run_id, NOTE, updated)


def score_rows(frame, *, served=False):
    dates = pd.to_datetime(frame["date" if "date" in frame else "target_date"])
    bounds = frame[["lower", "forecast", "upper"]].copy()
    if served and {"served_lower", "served_upper"} <= set(frame.columns):
        bounds["lower"] = frame["served_lower"].fillna(bounds["lower"])
        bounds["upper"] = frame["served_upper"].fillna(bounds["upper"])
    actual = frame["actual"]
    mask = actual.notna() & bounds.notna().all(axis=1)
    score = frame["score"] if "score" in frame and not served else pinball_daily(
        actual, bounds, [0.1, 0.5, 0.9]
    )
    return pd.DataFrame({
        "date": dates, "pinball": score,
        "coverage": actual.between(bounds["lower"], bounds["upper"]).astype(float),
        "absolute_error": (bounds["forecast"] - actual).abs(),
    }).loc[mask]


def _log_daily_metrics(client, run_id, rows, columns, suffix):
    for column in columns:
        metrics = [
            Metric(f"daily_{column}{suffix}", float(value), date.value // 1_000_000, int(step))
            for date, step, value in zip(rows.date, rows.day_index, rows[column], strict=True)
            if pd.notna(value) and math.isfinite(value)
        ]
        # Identical date timestamps and steps let the SQL store deduplicate retries.
        for offset in range(0, len(metrics), 500):
            client.log_batch(run_id, metrics=metrics[offset:offset + 500])


def publish_daily(client, run, rows, start, *, allow_snapshot=False):
    """Keep step zero summaries and isolate a changed Dev snapshot from prior curves."""
    rows = rows.sort_values("date").reset_index(drop=True)
    rows.insert(1, "day_index", (rows.date - pd.Timestamp(start)).dt.days)
    if (
        rows.empty or (rows.day_index < 0).any() or rows.date.duplicated().any()
        or rows.date.max() > pd.Timestamp("2018-12-31")
    ):
        raise ValueError("Daily evidence needs unique dates within the 2018 cohort")
    payload = csv_bytes(rows)
    digest = hashlib.sha256(payload).hexdigest()[:16]
    first = run.data.tags.get("bloodcast.daily_first_snapshot")
    suffix = ""
    if first and first != digest:
        if not allow_snapshot:
            raise ValueError(f"Published evidence changed for {run.info.run_id}")
        suffix = f"_{digest}"
    receipt = f"bloodcast.daily_published{suffix}"
    run_id = run.info.run_id
    if run.data.tags.get(receipt) != digest:
        columns = [name for name in ("pinball", "coverage", "demand_psi") if name in rows]
        _log_daily_metrics(client, run_id, rows, columns, suffix)
        client.log_text(run_id, payload.decode(), f"daily-evidence{suffix}.csv")
        if not first:
            client.set_tag(run_id, "bloodcast.daily_first_snapshot", digest)
        client.set_tag(run_id, receipt, digest)
    valid = rows.dropna(subset=["pinball"]).copy()
    valid["weekday"] = valid.date.dt.day_name()
    if run.data.tags.get(f"bloodcast.diagnostics{suffix}") != digest:
        buckets = valid.groupby("weekday", sort=False).agg(
            days=("pinball", "size"), mean_pinball=("pinball", "mean"),
            coverage=("coverage", "mean"), mae=("absolute_error", "mean"),
        )
        client.log_text(run_id, csv_bytes(buckets, index=True).decode(), f"diagnostics{suffix}.csv")
        client.set_tag(run_id, f"bloodcast.diagnostics{suffix}", digest)
    weeks = valid.set_index("date").pinball.asfreq("D").rolling(7).mean()
    worst = "No complete seven-day window was observed."
    if weeks.notna().any():
        worst = f"Worst recorded 7-day mean pinball **{weeks.max():.3f}**, ending **{weeks.idxmax().date()}**."
    return (
        f"{worst} Open **Artifacts → diagnostics{suffix}.csv** for weekday error and coverage "
        f"and **daily-evidence{suffix}.csv** for calendar dates, day index and measured values."
    )


def artifact_rows(client, run, directory):
    path = Path(client.download_artifacts(run.info.run_id, "predictions.csv", directory))
    manifest = Path(client.download_artifacts(run.info.run_id, "manifest.json", directory))
    expected = json.loads(manifest.read_text())["files"]["predictions.csv"]["sha256"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Prediction artifact checksum differs for {run.info.run_id}")
    return pd.read_csv(path)


def _delta(candidate, incumbent):
    if candidate is None or incumbent is None:
        return ""
    return f"{candidate:.3f} versus {incumbent:.3f} ({candidate - incumbent:+.3f} pinball, lower is better)."


def _lineage(run):
    p, t = run.data.params, run.data.tags
    source = p.get("data_sha256") or t.get("source_sha256") or p.get("development_sha256")
    revision = p.get("git_commit") or t.get("git_commit") or t.get("source_revision") or p.get("verification_revision") or p.get("git_head")
    parts = [f"Source SHA-256: {source}" if source else "Source and settings are recorded with the run"]
    if revision:
        parts.append(f"code {revision}")
    return " · ".join(parts) + "."


def _existing_run(client, run_id):
    if run_id:
        try:
            return client.get_run(run_id)
        except MlflowException as exc:
            if exc.error_code != "RESOURCE_DOES_NOT_EXIST":
                raise
    return None


def _research(client, exp, root, directory):
    key = "bloodcast-pilot" if exp.name.startswith(PILOT_EXPERIMENT) else "bloodcast"
    state = json.loads(json.loads(exp.tags[f"mlflow.sharedViewState.{key}"])["state"])
    runs = client.search_runs([exp.experiment_id], state["searchFilter"], max_results=100)
    policy = exp.name == "zenodo-2018-policies"
    score = "served_pinball" if policy else "pinball"
    baseline = (
        next((r for r in runs if r.data.params.get("policy") == "fixed"), None)
        if policy else min(runs, key=lambda r: r.data.metrics[score], default=None)
    )
    versions = client.get_experiment_by_name("zenodo-2018-versions") if policy else None
    history = client.search_runs([versions.experiment_id], FINISHED, max_results=1000) if versions else []
    for run in runs:
        p, m, t = run.data.params, run.data.metrics, run.data.tags
        rows = score_rows(artifact_rows(client, run, directory), served=policy)
        verdict = (
            f"{_delta(m[score], baseline.data.metrics[score])} Reference "
            f"{run_link(root, baseline, baseline.info.run_name)}."
            if baseline else f"Mean pinball {m[score]:.3f}."
        )
        origin = _existing_run(client, t.get("source_run_id") or t.get("mlflow.parentRunId"))
        bundle = _existing_run(client, t.get("reproduction_bundle_run_id"))
        links = [run_link(root, item, label) for item, label in ((origin, "Source run"), (bundle, "Reproduction bundle")) if item]
        related = [
            run_link(root, item, f"v{item.data.params['version']}")
            for item in history
            if item.data.params.get("policy") == p.get("policy")
            and all(item.data.tags.get(key) == t.get(key) for key in ("source_revision", "source_sha256"))
        ]
        set_note(client, run, "\n\n".join(filter(None, [
            f"**Recorded result.** {verdict}",
            f"**Features.** {p['features']}." if p.get("features") else "",
            "**Policy training and decisions.** " + " · ".join(related) if related else "",
            publish_daily(client, run, rows, p.get("evaluation_start", "2018-01-01")),
            _lineage(origin or run),
            " · ".join(links),
            run_link(root, run, "Configuration, predictions and available fold evidence", artifacts=True)
            + (" Use the linked protocol for reproduction." if links else ""),
        ])))


def _publish_shadow(client, run, raw, challenger, version, start):
    challenger = challenger.loc[challenger.model_version.astype(str) == version]
    champ = score_rows(raw)
    cand = score_rows(challenger.merge(raw[["date", "actual"]], on="date", validate="1:1"))
    rows = champ[["date", "pinball"]].merge(
        cand[["date", "pinball"]], on="date", suffixes=("_champion", "_challenger"), validate="1:1"
    ).rename(columns={
        "pinball_champion": "shadow_pinball_champion",
        "pinball_challenger": "shadow_pinball_challenger",
    })
    if rows.empty:
        return ""
    rows.insert(1, "day_index", (rows.date - pd.Timestamp(start)).dt.days)
    payload = csv_bytes(rows)
    digest = hashlib.sha256(payload).hexdigest()[:16]
    first = run.data.tags.get("bloodcast.shadow_first_snapshot")
    suffix = f"_{digest}" if first and first != digest else ""
    stamp = f"bloodcast.shadow_published{suffix}"
    name = f"shadow-daily{suffix}.csv"
    if run.data.tags.get(stamp) != digest:
        _log_daily_metrics(client, run.info.run_id, rows, rows.columns[2:], suffix)
        client.log_text(run.info.run_id, payload.decode(), name)
        if not first:
            client.set_tag(run.info.run_id, "bloodcast.shadow_first_snapshot", digest)
        client.set_tag(run.info.run_id, stamp, digest)
    return name


def _matching_gate(run, gates, initial_run):
    params, metrics = run.data.params, run.data.metrics
    evaluation = params.get("evaluation")
    if evaluation == "initial_validation" or run.info.run_id == initial_run:
        return None
    passed = [gate for gate in gates if gate.data.tags.get("verdict") == "pass"]
    source_gate = run.data.tags.get("source_gate_run_id")
    gate_id = params.get("evaluation_run") or params.get("gate_id")
    if source_gate or gate_id:
        matches = [
            gate for gate in passed
            if (not source_gate or gate.info.run_id == source_gate)
            and (not gate_id or gate.data.params.get("gate_id") == gate_id)
            and (not initial_run or gate.data.tags.get("initial_run") == initial_run)
        ]
    else:
        # Older runs share only seed lineage and the fields recorded by both writers.
        if evaluation != "quality_gate":
            return None
        fields = {
            "gate_start": params.get("evaluation_start"),
            "gate_end": params.get("evaluation_end"),
            "model_kind": params.get("model_kind"),
            "reason": params.get("reason"),
        }
        scores = {
            "candidate_pinball": metrics.get("backtest_pinball"),
            "champion_pinball": metrics.get("gate_champion_pinball"),
        }
        if not initial_run or not all(fields.values()) or None in scores.values():
            return None
        matches = [
            gate for gate in passed
            if not gate.data.params.get("gate_id")
            and gate.data.tags.get("initial_run") == initial_run
            and all(gate.data.params.get(key) == value for key, value in fields.items())
            and all(gate.data.metrics.get(key) in (value, round(value, 3)) for key, value in scores.items())
        ]
    return matches[0] if len(matches) == 1 else None


def _operations(client, snap, root, gates):
    env, state = snap["env"], snap["state"]
    raw = pd.DataFrame(snap["monitoring"])
    if env not in {"dev", "prod"} or not len(raw) or not raw.date.between(state["ops_start"], "2018-12-31").all():
        raise ValueError("Operations evidence must come from the 2018 development replay")
    registered = state["registered_model"]
    runs = {
        str(version): client.get_run(data["run_id"])
        for version, data in state["runs"].items() if data.get("run_id")
    }
    seed = runs.get(str(state.get("initial_version")))
    if seed is None:
        seeds = [run for run in runs.values() if run.data.params.get("evaluation") == "initial_validation"]
        seed = seeds[0] if len(seeds) == 1 else None
    initial_run = seed.info.run_id if seed else None
    drift = pd.DataFrame(snap.get("drift", []), columns=["date", "demand_psi"])
    drift["date"] = pd.to_datetime(drift.date)
    challenger = pd.DataFrame(snap.get("challenger", []))
    for version, run in runs.items():
        p, m, t = run.data.params, run.data.metrics, run.data.tags
        # A later rollback overrides the shadow decision that promoted this version.
        rolled_back = t.get("operational_status") if t.get("operational_status") == "rolled_back" else None
        outcome = t.get("outcome") or rolled_back or t.get("shadow_decision") or t.get("operational_status") or "recorded training"
        version_url = f"{root.rstrip('/')}/#/models/{quote(registered, safe='')}/versions/{quote(version, safe='')}"
        verdict = {"promote": "Promoted", "reject": "Rejected", "pending": "Shadow in progress",
                   "shadow_abort": "Shadow stopped"}.get(
            outcome, outcome.replace("_", " ").capitalize()
        )
        notes = [f"**Verdict.** {verdict}. [Registry version {version}]({version_url})."]
        gate = _matching_gate(run, gates.get((env, p.get("day") or p.get("as_of")), ()), initial_run)
        if gate:
            scores = gate.data.metrics
            result = gate.data.tags.get("verdict", "recorded")
            tolerance = f" Allowed increase {scores['tolerance_pct']:.1f}%." if "tolerance_pct" in scores else ""
            notes.append(
                f"**Quality gate.** {result.capitalize()}. "
                f"{_delta(scores.get('candidate_pinball'), scores.get('champion_pinball'))}{tolerance} "
                + run_link(root, gate, "Gate evidence")
            )
        if "shadow_pinball" in m:
            date = t.get("shadow_decision_date")
            evidence = {item.path for item in client.list_artifacts(run.info.run_id)}
            related = ["decision-history.csv"] if "decision-history.csv" in evidence else []
            if len(challenger):
                shadow = _publish_shadow(client, run, raw, challenger, version, state["ops_start"])
                if shadow:
                    related.append(shadow)
            notes.append(
                f"**Shadow.** {m['shadow_days']:.0f} paired days. "
                f"{_delta(m.get('shadow_pinball'), m.get('shadow_champion_pinball'))} "
                f"{'Decision on ' + date + '.' if date else 'Decision pending.'} "
                + (
                    run_link(root, run, "Shadow and decision artifacts", artifacts=True)
                    + " include " + " and ".join(related) + "."
                    if related else ""
                )
            )
        event = next((
            item for item in snap["events"]
            if str(item["model_version"]) == version and item["event"] in {"promote", "reject"}
        ), None)
        detail = event.get("details") if event else None
        if isinstance(detail, str):
            detail = json.loads(detail)
        previous = (
            runs.get(str(detail.get("replaced") or detail.get("champion")))
            if isinstance(detail, dict)
            else None
        )
        if previous:
            notes.append(f"**Previous champion.** {run_link(root, previous, 'Training run')}.")
        if p.get("selected_columns"):
            usage = p.get("n_split_features")
            notes.append(
                f"**Features.** {p['selected_columns']}."
                + (f" Fitted tree splits used {usage} distinct inputs." if usage else "")
            )
        training = raw[raw["model_version"].astype(str) == version]
        if len(training):
            daily = score_rows(training)
            daily["coverage"] = score_rows(training, served=True)["coverage"]
            daily = daily.merge(drift, on="date", how="left", validate="1:1")
            notes.append(publish_daily(client, run, daily, state["ops_start"], allow_snapshot=env == "dev"))
            notes.append("Daily pinball uses the raw forecast. Daily coverage uses the served interval.")
        notes.extend([
            f"**Operations evidence through {raw.date.max()}.** {_lineage(run)}",
            {
                "pending": "Review the next matched shadow observations before a decision.",
                "reject": "The incumbent was retained. Review the paired shadow scores before proposing another candidate.",
                "rolled_back": "An operator restored the previous champion. Read the recorded reason before proposing this configuration again.",
                "shadow_abort": "An operator stopped this shadow, so no promotion decision was made.",
                "promote": "Review the promoted version’s scored days and warning intervals.",
            }.get(outcome, "Review matched daily observations and alerts for this version."),
            run_link(root, run, "Configuration and fitted-fold evidence", artifacts=True)
            + " document the evaluation.",
        ])
        set_note(client, run, "\n\n".join(notes))


def publish_review(client, root, snapshots=()):
    """Enrich existing runs while preserving their user notes and underlying evidence."""
    with TemporaryDirectory() as directory:
        for name in (*WORKFLOWS, PILOT_EXPERIMENT):
            exp = client.get_experiment_by_name(name)
            if exp and name not in OPERATING_EXPERIMENTS:
                _research(client, exp, root, directory)
    gates = defaultdict(list)
    gate_exp = client.get_experiment_by_name("zenodo-2018-gates")
    if gate_exp:
        token = None
        while True:
            page = client.search_runs(
                [gate_exp.experiment_id], FINISHED, max_results=1000, page_token=token
            )
            for run in page:
                p, m = run.data.params, run.data.metrics
                gates[p.get("environment"), p.get("decision_date")].append(run)
                initial = _existing_run(client, run.data.tags.get("initial_run"))
                verdict = run.data.tags.get("verdict", "recorded gate")
                set_note(client, run, "\n\n".join(filter(None, [
                    f"**Verdict.** {verdict.capitalize()}. {_delta(m.get('candidate_pinball'), m.get('champion_pinball'))}",
                    f"**Matched evaluation dates.** {p.get('gate_start')} through {p.get('gate_end')}.",
                    run_link(root, initial, "Initial training run") if initial else "",
                    "**Next.** Review matched shadow observations before promotion." if verdict == "pass" else "**Next.** Review the gate predictions before proposing another candidate.",
                    _lineage(run),
                ])))
            token = page.token
            if not token:
                break
    for snapshot in snapshots:
        _operations(client, json.loads(Path(snapshot).read_text()), root, gates)
