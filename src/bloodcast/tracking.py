"""Named MLflow views and replay-safe publication of measured evaluation results."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import subprocess
import time
from contextlib import contextmanager, suppress
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, distributions, version
from pathlib import Path

from . import development
from .run_tags import COMMON, INFERENCE, experiment_name

# Keep comparable units together. A gate is an evaluation, even when training stops.
VIEWS = {
    "backtest": (
        "Backtest",
        "params.git_commit metrics.model_evaluations metrics.interval_evaluations metrics.mae metrics.rmse metrics.pinball metrics.interval_score metrics.coverage",
    ),
    "screening": (
        "Sàng lọc biến",
        "params.model params.n_features metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width params.features",
    ),
    "selection": (
        "Chọn mô hình",
        "params.model params.features metrics.pinball metrics.mae metrics.rmse metrics.coverage_80 metrics.mean_width metrics.below_q10_pct metrics.above_q90_pct",
    ),
    "enrichment": (
        "Bổ sung biến",
        "params.model metrics.baseline_pinball metrics.pinball metrics.gain_pct params.additions",
    ),
    "policies": (
        "Chính sách",
        "params.policy metrics.days metrics.served_pinball metrics.raw_pinball metrics.coverage metrics.mean_width metrics.upper_misses metrics.worst_upper_miss metrics.scheduled_searches metrics.alert_searches metrics.challengers metrics.promotions metrics.rejections metrics.pending",
    ),
    "versions": (
        "Phiên bản nghiên cứu",
        "params.policy params.version tags.outcome params.model_kind params.selected_columns params.as_of params.reason metrics.backtest_pinball metrics.served_days metrics.raw_pinball metrics.shadow_days metrics.shadow_pinball metrics.champion_pinball",
    ),
    "gates": (
        "Quality gate",
        "params.environment tags.verdict params.model_kind metrics.gate_days metrics.candidate_pinball metrics.champion_pinball metrics.delta_pct metrics.tolerance_pct params.reason params.gate_start params.gate_end",
    ),
}

ARTIFACT_TAG = "bloodcast.artifact_manifest"
PILOT_EXPERIMENT = "zenodo-2018-platelet-total-model-comparison"
PILOT_VIEW_KEY = "bloodcast-pilot"


OPERATING_EXPERIMENTS = {
    "training": "Huấn luyện",
}
WORKFLOWS = {
    "zenodo-2018-selection": "Model selection",
    "zenodo-2018-policies": "Policy comparison",
    "training": "Operations",
}
FINISHED = "attributes.status = 'FINISHED'"


# One readable name and one colour per model, in every table and chart (tag mlflow.runColor).
AVERAGE = "ma7"
MODELS = {
    "quantile_regression": ("Quantile regression", "#1f6feb"),
    "lasso": ("Lasso", "#2e8b57"),
    "ridge": ("Ridge", "#d97706"),
    "elasticnet": ("ElasticNet", "#7c3aed"),
    "hist_gbdt": ("HistGBDT", "#0891b2"),
    "lightgbm": ("LightGBM", "#be185d"),
    "xgboost": ("XGBoost", "#854d0e"),
    AVERAGE: ("7-day average + past errors", "#6b7280"),  # not the plain average: it adds the quantiles of its past errors
}


def algorithm(kind, name=None):
    """The model's name in the configuration, else the one that its kind stands for."""
    return name or {"gradient_boosting": "hist_gbdt"}.get(kind, str(kind).removesuffix("_resq"))


def in_words(n):
    """A small count as a Vietnamese word, so that it is not taken for one of the numbers beside it."""
    words = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười")
    return words[n] if 0 <= n < len(words) else str(n)


def model_name(model):
    return MODELS.get(model, (model,))[0]


def model_tags(model):
    """Tags that name a model and give its runs their colour."""
    return {"algorithm": model, **({"mlflow.runColor": MODELS[model][1]} if model in MODELS else {})}


def saved_view(key, label, fields, *, widths=None, order=None, ascending=True, sections=(), search_filter=FINISHED):
    """The experiment tags of one saved view. `sections`: (title, charts) pairs, shown in this order; none is empty."""
    widths = widths or {}
    columns = {f"{space}.`{name}`": widths.get(name, 110) for space, name in (f.split(".") for f in fields.split())}
    state = {
        "selectedColumns": list(columns), "columnOrder": list(columns), "columnWidths": columns,
        "searchFilter": search_filter, "runsHiddenMode": "SHOW_ALL",
    }
    if order:
        state.update(orderByKey=order if "`" in order else f"metrics.`{order}`", orderByAsc=ascending)
    if sections:
        state.update(
            isAccordionReordered=True,
            compareRunSections=[{
                "uuid": f"{key}-section-{i}", "name": title, "display": True, "isReordered": True,
                "deleted": False, "isGenerated": False, "columns": min(len(charts), 3),
            } for i, (title, charts) in enumerate(sections)],
            compareRunCharts=[{
                **chart, "uuid": f"{key}-chart-{i}-{j}", "metricSectionId": f"{key}-section-{i}",
                "runsCountToCompare": 20, "deleted": False, "isGenerated": False,
            } for i, (_, charts) in enumerate(sections) for j, chart in enumerate(charts)],
        )
    return {
        "mlflow.experimentKind": "custom_model_development",
        f"mlflow.sharedViewState.{key}": json.dumps(
            {"name": label, "createdAt": 0, "state": json.dumps(state)}, ensure_ascii=False),
    }


def _view_tags(label, fields, note, *, key="bloodcast", order=None, charts=(),
               search_filter=FINISHED):
    names = [f.split(".")[1] for f in fields.split()]
    wide = {"model": 160, "features": 280, "selected_columns": 280}
    sections = {}
    for chart in charts:
        group = "Daily evidence" if chart["type"] == "LINE" else label
        if chart.get("metricKey", "").startswith("daily_shadow_"):
            group = "Shadow evidence"
        sections.setdefault(group, []).append(chart)
    return {
        **saved_view(key, label, fields, widths={n: wide.get(n) or max(110, len(n) * 8 + 24) for n in names},
                     order=order, sections=tuple(sections.items()), search_filter=search_filter),
        "mlflow.note.content": f"{note}\n\nOpen **Views → {label}**."
        + (" Switch to **Chart view** for the charts." if charts else ""),
    }


def _bar(metric, title=None):
    return {"type": "BAR", "metricKey": metric, **({"displayName": title} if title else {})}


def _scatter(x, y, title=None):
    return {
        "type": "SCATTER",
        "xaxis": {"key": x, "type": "METRIC"},
        "yaxis": {"key": y, "type": "METRIC"},
        **({"displayName": title} if title else {}),
    }


def write_compared_models(client, experiment_id, models, *, tags=None, params=None, datasets=(), name=None):
    """One finished run per compared model, best pinball first: {model: (metrics, tags)}. A model that already has a
    finished run with the same `tags` is left alone, so a retry after an outage adds nothing twice. `name(model, its tags)`: the
    name of its run; without it, the name of the model."""
    from mlflow.entities import Metric, Param

    tags = {k: str(v) for k, v in (tags or {}).items()}
    same = " AND ".join([FINISHED, *(f"tags.`{k}` = '{v}'" for k, v in tags.items())])
    there = {r.data.tags.get("algorithm") for r in client.search_runs([experiment_id], same, max_results=1000)}
    for model, (metrics, own) in sorted(models.items(), key=lambda m: m[1][0]["pinball"]):
        if model in there:
            continue
        run = client.create_run(experiment_id, run_name=name(model, own) if name else model_name(model),
                                tags={**development.tags(), **tags, **model_tags(model), **own}).info.run_id
        now = time.time_ns() // 1_000_000
        client.log_batch(run, metrics=[Metric(k, float(v), now, 0) for k, v in metrics.items()],
                         params=[Param(k, str(v)) for k, v in (params or {}).items()])
        if datasets:
            client.log_inputs(run, list(datasets))
        client.set_terminated(run)


COMPARED = "So sánh mô hình"


def starting_model_page(year, days, target, models):
    """Experiment tags of the page on which the starting model was chosen (`publish_starting_models`)."""
    return {
        "mlflow.note.content": (
            f"Chọn mô hình khởi đầu.\n\n{in_words(models).capitalize()} mô hình và mốc so sánh (trung bình 7 ngày + sai số quá khứ), "
            f"cùng {days} ngày của năm {year}, cùng dữ liệu và cùng cách chấm.\n\n"
            "`better_than_7day_avg` = số pinball thấp hơn mốc so sánh, càng dài càng tốt; hai cột `_low` và `_high` là hai "
            "đầu của khoảng tin cậy. Các mô hình sát nhau, và sát nhau thì không chứng minh được mô hình nào thắng: xem "
            "`clearly_better` trước khi nói mô hình nào hơn."),
        "stage": "model selection", "target": target,
        **saved_view(
            "overview", "Overview",
            "tags.selected tags.clearly_better metrics.better_than_7day_avg metrics.pinball metrics.mae metrics.coverage_80 metrics.mean_width",
            widths={"better_than_7day_avg": 160}, order="pinball"),
        **saved_view(
            "compare", COMPARED, "tags.selected tags.clearly_better metrics.better_than_7day_avg metrics.mae metrics.coverage_80",
            order="pinball", sections=(
                ("Mô hình nào sai ít hơn?", (
                    _bar("better_than_7day_avg", "Tốt hơn trung bình 7 ngày + sai số quá khứ (pinball)"), _bar("mae", "Sai số trung bình, MAE (túi)"))),
                ("Khoảng dự báo có đáng tin không?", (
                    _bar("coverage_80", "Tỷ lệ ngày nằm trong khoảng"),
                    _scatter("mean_width", "coverage_80", "Độ rộng (túi) và độ phủ"))),
            )),
    }


def publish_starting_models(client, name, scores, *, starting, year, days, target="platelet_total", datasets=()):
    """The page that compares the models from which the starting one was chosen. Returns the experiment id.

    `scores`: {model: metrics} with the names of MODELS, the yardstick AVERAGE included. Every model has pinball, mae,
    coverage_80 and mean_width; every model but the yardstick also has better_than_7day_avg and the two ends of its
    interval, better_than_7day_avg_low and better_than_7day_avg_high (vs_ma7_gain, _low and _high of the trials of
    tools/run_thesis_study.py). Nothing is computed here but the word in `clearly_better`.
    The nightly system never calls this. tools/organize_mlflow.py can: from bloodcast.tracking import publish_starting_models.
    An experiment that exists keeps its other tags, and a model that is already there is not written again.
    """
    gain = "better_than_7day_avg"
    needed = {"pinball", "mae", "coverage_80", "mean_width"}
    if AVERAGE not in scores or starting not in scores:
        raise ValueError(f"scores must hold the yardstick {AVERAGE!r} and the starting model {starting!r}")
    for model, found in scores.items():
        wanted = needed if model == AVERAGE else needed | {gain, f"{gain}_low", f"{gain}_high"}
        if model not in MODELS or set(found) != wanted or not all(math.isfinite(v) for v in found.values()):
            raise ValueError(f"{model}: expected a known model with exactly {sorted(wanted)}, all finite")
    page = starting_model_page(year, days, target, len(scores) - 1)
    existing = client.get_experiment_by_name(name)
    experiment_id = existing.experiment_id if existing else client.create_experiment(name)
    for key, value in page.items():
        client.set_experiment_tag(experiment_id, key, value)
    write_compared_models(client, experiment_id, {
        model: (found, {
            "clearly_better": "baseline" if model == AVERAGE else "yes" if found[f"{gain}_low"] > 0 else "not proven",
            "selected": "baseline" if model == AVERAGE else "starting model" if model == starting else "in the pool",
        }) for model, found in scores.items()
    }, tags={"stage": "model selection", "year": year}, params={"evaluated_days": days}, datasets=datasets)
    return experiment_id


def _line(metric, *additional, title=None):
    return {
        "type": "LINE", "metricKey": metric, "selectedMetricKeys": [metric, *additional],
        "xAxisKey": "step", "displayName": title or metric,
    }


def pilot_view_tags():
    return _view_tags(
        "Pilot comparison",
        "params.model params.features metrics.pinball metrics.mae metrics.rmse metrics.coverage_80 metrics.mean_width",
        "Platelet total, Zenodo 14651033, calendar year 2018. "
        "One-day-ahead Q10/Q50/Q90 and 30-day refits. Lower pinball is better. "
        "Target coverage is 0.80. See the protocol run for the reproduction bundle.",
        key=PILOT_VIEW_KEY, order="pinball",
        charts=(_bar("pinball"), _scatter("mean_width", "coverage_80"), _line("daily_pinball")),
        search_filter=f"tags.study_role = 'candidate' AND {FINISHED}",
    )


def view_url(public_url, experiment_id, *, key="bloodcast", charts=False):
    mode = "&compareRunsMode=CHART" if charts else ""
    return (
        f"{public_url.rstrip('/')}/#/experiments/{experiment_id}/runs"
        f"?viewStateShareKey={key}&workflowType=machine_learning{mode}"
    )


def pilot_view_url(public_url, experiment_id, *, charts=False):
    return view_url(public_url, experiment_id, key=PILOT_VIEW_KEY, charts=charts)


def study_view_tags(group):
    label, fields = VIEWS[group]
    notes = {
        "backtest": "Open pipeline rows for the series and component run links. Compare only rows with the same target and evaluation kind.",
        "screening": "Predictor fits during screening. Compare one model family and study ID at a time.",
        "selection": (
            "Seven model families and two baselines. One-day-ahead forecasts, refits every 30 days "
            "and scores before calibration. HistGBDT is reported as GBDT reg V2. Lower pinball is "
            "better. Target coverage is 0.80. Filter to one study ID before comparing multiple publications."
        ),
        "enrichment": "Conditional predictor additions scored against the shortlist on the same dates.",
        "policies": (
            "365 scored days per policy. fixed = Fixed, scheduled = Schedule-only, adaptive_4 = "
            "Adaptive 4 and adaptive_6 = Adaptive 6. Lower pinball is better. Coverage uses the served "
            "interval. The published study recorded 16 versions, 13 distinct models and 11 models "
            "available on 1 December. See the versions experiment for lifecycle and training evidence."
        ),
        "versions": "Training, serving and shadow evidence by policy and version. Compare shadow scores only on matching dates.",
        "gates": "Compare mean pinball on matching dates. A candidate within tolerance_pct can enter shadow evaluation even if slightly worse.",
    }
    score = {"selection": "pinball", "policies": "served_pinball"}.get(group)
    charts = {
        "selection": (_bar("pinball"), _scatter("mean_width", "coverage_80"), _line("daily_pinball")),
        "policies": (
            _bar("served_pinball"), _bar("raw_pinball"), _scatter("mean_width", "coverage"),
            _line("daily_pinball"), _line("daily_coverage"),
        ),
    }.get(group, ())
    scope = FINISHED
    if score:
        fields += " tags.study_id"
        scope += (
            " AND params.dataset = 'Zenodo 14651033' AND params.series = 'platelet_total'"
            " AND params.evaluation_start = '2018-01-01' AND params.evaluation_end = '2018-12-31'"
        )
    return _view_tags(
        label, fields, f"{label} · Zenodo 14651033 · Development 2018. {notes[group]}",
        order=score, charts=charts, search_filter=scope,
    )


def training_view_tags(label):
    return _view_tags(
        label,
        "params.as_of params.model_kind params.selected_columns params.reason tags.model_version "
        "tags.operational_status tags.shadow_decision tags.shadow_start tags.shadow_end tags.shadow_decision_date tags.outcome_as_of metrics.backtest_pinball metrics.gate_champion_pinball "
        "metrics.shadow_days metrics.shadow_pinball metrics.shadow_champion_pinball metrics.live_days "
        "metrics.live_pinball metrics.live_mae metrics.live_coverage_80",
        "Public 2018 replay. Open the training runs for feature sets, validation evidence and "
        "model artifacts. Use the Model Registry for version lineage and promotion outcomes.",
        charts=(
            _line("daily_pinball", title="Raw daily pinball"),
            _line("daily_coverage", title="Served daily interval coverage"),
            _line("daily_demand_psi", title="Demand drift (PSI, measured days)"),
            _line("daily_shadow_pinball_challenger", "daily_shadow_pinball_champion",
                  title="Matched daily shadow pinball"),
        ),
        search_filter=f"tags.origin = 'training' AND {FINISHED}",
    )


def apply_view_tags(client, existing, tags, *, inventory=None, workflows=""):
    """Update the managed section and preserve manually added notes and other Views."""
    note_key = "mlflow.note.content"
    marker = "<!-- bloodcast:study-view -->"
    old_note = existing.tags.get(note_key, "")
    before, _, tail = old_note.partition(marker)
    if marker in tail:
        old_note = (before + tail.partition(marker)[2]).strip()
    if old_note == tags[note_key]:
        old_note = ""
    inventory = existing.tags.get("bloodcast.study_inventory", "") if inventory is None else inventory
    managed = "\n\n".join(filter(None, (marker, workflows, tags[note_key], inventory, marker)))
    updates = {
        **tags,
        note_key: "\n\n".join(filter(None, (old_note, managed))),
        **({"bloodcast.study_inventory": inventory} if inventory else {}),
    }
    for key, value in updates.items():
        if existing.tags.get(key) != value:
            client.set_experiment_tag(existing.experiment_id, key, value)


def study_inventory(client, *, apply=False, public_url=""):
    """Count actual runs and artifact manifests. Applying updates experiment tags only."""
    views = {
        **{name: training_view_tags(label) for name, label in OPERATING_EXPERIMENTS.items()},
        **{f"zenodo-2018-{group}": study_view_tags(group) for group in VIEWS},
        PILOT_EXPERIMENT: pilot_view_tags(),
        PILOT_EXPERIMENT + "-reproduction": pilot_view_tags(),
    }
    entries = []
    for name, tags in views.items():
        exp = client.get_experiment_by_name(name)
        if exp is None or exp.lifecycle_stage != "active":
            continue
        finished, manifests = 0, 0
        token = None
        while True:
            page = client.search_runs([exp.experiment_id], FINISHED, max_results=1000, page_token=token)
            finished += len(page)
            manifests += sum(run.data.tags.get(ARTIFACT_TAG) == "1" for run in page)
            token = page.token
            if not token:
                break
        key = PILOT_VIEW_KEY if name.startswith(PILOT_EXPERIMENT) else "bloodcast"
        entries.append({
            "experiment": exp, "view": tags, "finished": finished, "manifests": manifests,
            "url": view_url(public_url, exp.experiment_id, key=key),
        })
    if apply:
        urls = {row["experiment"].name: row["url"] for row in entries}
        workflows = [(label, urls[name]) for name, label in WORKFLOWS.items() if name in urls]
        entry_points = (
            "### Engineering workflows\n\n"
            + " · ".join(f"[{label}]({url})" for label, url in workflows)
        ) if workflows else ""
        rows = [
            "### Study inventory",
            "",
            ("Completed runs and artifact manifests at the last publication or view refresh. "
             "A manifest identifies packaged evidence. Reproduction results are recorded separately."),
            "",
        ]
        rows.extend(
            f"- [{row['experiment'].name}]({row['url']}) · {row['finished']} finished · "
            f"{row['manifests']} with artifact manifests"
            for row in entries
        )
        for row in entries:
            exp = row["experiment"]
            tags = row["view"]
            for tag, value in _cohort_view(client, exp, tags).items():
                tags[tag] = value
            apply_view_tags(client, exp, tags, inventory="\n".join(rows), workflows=entry_points)
            for tag in ("finished", "manifests"):
                key = f"bloodcast.study_{tag}"
                if exp.tags.get(key) != str(row[tag]):
                    client.set_experiment_tag(exp.experiment_id, key, str(row[tag]))
    return entries


def _cohort_view(client, exp, tags):
    """Keep the ranked default on one published cohort when lineage is available."""
    if exp.name not in ("zenodo-2018-selection", "zenodo-2018-policies"):
        return {}
    key = "mlflow.sharedViewState.bloodcast"
    view = json.loads(tags[key])
    state = json.loads(view["state"])
    runs = client.search_runs(
        [exp.experiment_id], state["searchFilter"], max_results=1,
        order_by=["attributes.start_time DESC"],
    )
    if not runs:
        return {}
    run_tags = runs[0].data.tags
    keys = ("study_id",) if run_tags.get("study_id") else ("source_revision", "source_sha256")
    # The cohort IDs are generated hashes/revisions, never arbitrary filter syntax.
    criteria = [
        f"tags.{key} = '{run_tags[key]}'" for key in keys
        if key in run_tags and run_tags[key].replace("-", "").isalnum()
    ]
    if len(criteria) != len(keys):
        return {}
    state["searchFilter"] = " AND ".join((state["searchFilter"], *criteria))
    view["state"] = json.dumps(state)
    return {key: json.dumps(view)}


@contextmanager
def trace_work(name, *, enabled, run_id=None, attributes=None, destination=None, tags=None, model=None):
    """Record explicit metadata. Keep exceptions out of MLflow's automatic capture.

    `tags`, `model`: functions that give the common tags (run_tags.py) and the id of the logged model. MLflow reads the commit
    from a .git folder, which the image does not have, so its own field is filled from the tags."""
    if not enabled:
        yield None
        return

    import mlflow

    try:
        span_context = mlflow.start_span(
            name, attributes=attributes, run_id=run_id, trace_destination=destination
        )
        span = span_context.__enter__()
    except Exception:  # noqa: BLE001 - optional tracing cannot fail the workload
        yield None
        return
    with suppress(Exception):
        said = {k: str(v) for k, v in (tags() if tags else {}).items()}
        commit, model_id = said.get("git_commit", ""), model() if model else None
        mlflow.update_current_trace(
            tags=said, metadata={"mlflow.source.git.commit": commit} if re.fullmatch(r"[0-9a-f]{40}(-dirty)?", commit) else None,
            **({"model_id": model_id} if model_id else {}))
    try:
        yield span
    except BaseException:
        with suppress(Exception):
            span.set_status("ERROR")
        raise
    finally:
        with suppress(Exception):
            span_context.__exit__(None, None, None)


def describe_trace(span, inputs, outputs, asked, answered):
    """The values of one public forecast on its trace, and the two short texts of the list of traces. Never for private data."""
    import mlflow

    with suppress(Exception):
        span.set_inputs(inputs)
        span.set_outputs(outputs)
        mlflow.update_current_trace(request_preview=asked, response_preview=answered)


def _traces_forecast(trace, row):
    """Whether this stored trace is the inference that issued this forecast row."""
    spans = [s for s in trace.data.spans if s.name == "forecast inference"]
    if len(spans) != 1 or spans[0].status.status_code == "ERROR" or {*COMMON, *INFERENCE} - set(trace.info.tags):
        return False
    seen = spans[0].attributes
    keys = ["target_date", "role", "model_version"]
    keys += [k for k in ("flow_run_id", "attempt_id") if row.get(k)]  # unknown for a night run outside Prefect
    return all(str(seen.get(k)) == str(row[k]) for k in keys)


def trace_gaps(client, forecasts):
    """(day, role) of every committed forecast without its own trace on MLflow. Opening a span proves nothing:
    `trace_work` drops errors, so only the stored trace counts, and only if it names this day, role, version, flow
    run and attempt. A row carries `attempt_id` when the caller knows which attempt issued it."""
    import mlflow

    with suppress(Exception):
        mlflow.flush_trace_async_logging()
    gaps = []
    for row in forecasts:
        try:
            trace = client.get_trace(row["trace_id"], display=False) if row["trace_id"] else None
            found = trace is not None and _traces_forecast(trace, row)
        except Exception:  # noqa: BLE001 - missing or unreadable is the same gap
            found = False
        if not found:
            gaps.append((row["target_date"], row["role"]))
    return gaps


@contextmanager
def tracked_attempt(**kwargs):
    """Identify an interrupted study separately from a failed fit."""
    import mlflow

    kwargs["tags"] = {**(kwargs.get("tags") or {}), **development.tags()}
    with mlflow.start_run(**kwargs) as run:
        try:
            yield run
        except (KeyboardInterrupt, SystemExit):
            with suppress(Exception):
                mlflow.end_run("KILLED")
            raise


TRACE_RETENTION_MILLIS = 30 * 24 * 60 * 60 * 1000


def prune_inference_traces(client, name, *, apply=False):
    """Delete sampled forecast traces older than 30 days. Study traces are never eligible.

    Returns (None, 0) for an experiment tagged `keep`: nothing is deleted."""
    experiment = client.get_experiment_by_name(name)
    if experiment is not None and experiment.tags.get("bloodcast.trace_retention") == "keep":
        return None, 0
    if (
        not name.endswith("inference")
        or experiment is None
        or experiment.tags.get("bloodcast.trace_retention") != "inference-30d"
    ):
        raise ValueError("Expected a Bloodcast inference experiment tagged for 30-day retention")
    cutoff = time.time_ns() // 1_000_000 - TRACE_RETENTION_MILLIS
    if not apply:
        return cutoff, None
    return cutoff, client.delete_traces(experiment.experiment_id, max_timestamp_millis=cutoff)


@lru_cache
def runtime():
    """Only numerical dependencies and the platform, never arbitrary environment values."""
    versions = {"python": platform.python_version(), "machine": platform.machine()}
    for package in (
        "mlflow",
        "numpy",
        "scipy",
        "pandas",
        "scikit-learn",
        "lightgbm",
        "xgboost",
        "xgboost-cpu",
        "statsforecast",
        "cloudpickle",
        "joblib",
        "threadpoolctl",
    ):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    return json.dumps(versions, sort_keys=True)


def _cpu_model():
    """Name from the kernel; ARM kernels give only numbers, which lscpu turns into a name."""
    try:
        info = Path("/proc/cpuinfo").read_text()
        for line in info.splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
        listed = subprocess.run(
            ["lscpu"], capture_output=True, text=True, check=False, env={"LC_ALL": "C", "PATH": os.environ.get("PATH", "")}
        ).stdout
        for line in listed.splitlines():
            if line.startswith("Model name:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _os_package(name):
    try:
        out = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", name], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return out.stdout.strip() or None


@lru_cache
def environment_snapshot() -> dict:
    """Everything numerical results may depend on. Named settings only, never the whole environment."""
    import scipy.linalg  # noqa: F401  (loads the BLAS of SciPy, so the record is the same at any moment)
    from threadpoolctl import threadpool_info

    blas = [
        {k: x.get(k) for k in ("internal_api", "version", "architecture", "threading_layer", "num_threads", "prefix")}
        for x in threadpool_info() if x["user_api"] == "blas"
    ]
    return {
        "packages": {d.metadata["Name"].lower(): d.version for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower())},
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(),
        "libc": " ".join(platform.libc_ver()),
        "threads": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
        "blas": sorted(blas, key=lambda x: json.dumps(x, sort_keys=True)),
        "os_packages": {name: _os_package(name) for name in ("libgomp1", "git")},
        # A container cannot see these two: ./demo passes them in.
        "image_id": os.environ.get("BLOODCAST_IMAGE_ID") or None,
        "docker_server": os.environ.get("BLOODCAST_DOCKER_SERVER") or None,
    }


def experiment(client, group):
    from mlflow.exceptions import MlflowException

    name = f"zenodo-2018-{group}"
    tags = study_view_tags(group)
    existing = client.get_experiment_by_name(name)
    if not existing:
        try:
            experiment_id = client.create_experiment(name)
            existing = client.get_experiment(experiment_id)
        except MlflowException:
            existing = client.get_experiment_by_name(name)
            if not existing:
                raise
    if not existing.tags.get("bloodcast.study_inventory"):
        apply_view_tags(client, existing, tags)
    return existing.experiment_id


ZENODO_SOURCE = "https://doi.org/10.5281/zenodo.14651033"


def log_dataset(frame, *, name, context, source=ZENODO_SOURCE):
    """Native MLflow dataset input (name, digest, source, context) on the active run. PUBLIC data only.

    The digest is the SHA-256 of the table as CSV, so two runs on the same table show the same digest.
    Callers must not call this for hospital data. The nightly system names its data in ops/records.py instead.
    """
    import mlflow

    table = frame.reset_index() if frame.index.name else frame
    digest = hashlib.sha256(table.to_csv(index=False).encode()).hexdigest()[:32]
    dataset = mlflow.data.from_pandas(table, source=source, name=name, digest=digest)
    mlflow.log_input(dataset, context=context)


def declare_source(client, run_id, data_sha256, *, context):
    """Dataset input of a run that is written after the fact: the public source file, named by its own SHA-256."""
    from mlflow.entities import Dataset, DatasetInput, InputTag

    dataset = Dataset(
        name="Zenodo 14651033 source file", digest=data_sha256[:32], source_type="http",
        source=json.dumps({"url": ZENODO_SOURCE}),
    )
    client.log_inputs(run_id, [DatasetInput(dataset, [InputTag("mlflow.data.context", context)])])


def _hashes(identity):
    """The two file hashes of the release that a decision was taken with."""
    return {k: identity[k] for k in ("data_sha256", "config_sha256") if (identity or {}).get(k)}


def record(
    client, experiment_id, name, params, metrics, tags, *, evidence=None, artifacts=None, data_sha256=None, labels=None, shown=None
):
    """Retry a report import or committed gate without duplicating finished evidence.

    `labels`: more tags, and `shown`: the name of the run. Neither is part of the evidence, so an older run of the same
    evidence is found again whatever it was called."""
    from mlflow.entities import Metric, Param, RunTag

    from .artifacts import json_bytes, publish

    if not params or not metrics or not all(math.isfinite(v) for v in metrics.values()):
        raise ValueError(f"Missing or invalid metrics for {name}")
    params = {
        "dataset": "Zenodo 14651033",
        "series": "platelet_total",
        "quantiles": "0.1,0.5,0.9",
        **params,
    }
    payload = json.dumps(
        [name, params, metrics, tags, evidence], sort_keys=True, allow_nan=False
    )
    digest = hashlib.sha256(payload.encode()).hexdigest()
    found = client.search_runs(
        [experiment_id],
        f"tags.evidence_sha256 = '{digest}' AND attributes.status = 'FINISHED'",
        max_results=1,
    )
    if artifacts is not None and evidence is not None:
        artifacts = {**artifacts, "evidence.json": json_bytes(evidence)}
    if found:
        run_id = found[0].info.run_id
        if artifacts:
            publish(client, run_id, artifacts)
        if data_sha256:
            declare_source(client, run_id, data_sha256, context="evaluation")
        return run_id
    # Định danh code đang xuất kết quả. Thêm SAU khi băm, để xuất lại ở commit khác không tạo bản sao.
    from .pipeline import source_identity

    params = {**source_identity(), **params}
    run = client.create_run(
        experiment_id, run_name=shown or name, tags={"evidence_sha256": digest, **development.tags(), **(labels or {})}
    )
    run_id = run.info.run_id
    try:
        now = time.time_ns() // 1_000_000
        client.log_batch(
            run_id,
            params=[Param(k, str(v)) for k, v in params.items()],
            metrics=[Metric(k, float(v), now, 0) for k, v in metrics.items()],
            tags=[RunTag(k, str(v)) for k, v in tags.items()],
        )
        if data_sha256:
            declare_source(client, run_id, data_sha256, context="evaluation")
        if artifacts:
            publish(client, run_id, artifacts)
        elif evidence is not None:
            client.log_dict(run_id, evidence, "evidence.json")
    except Exception:
        client.set_terminated(run_id, "FAILED")
        raise
    client.set_terminated(run_id)
    return run_id


def production_view_tags(start: str, end: str):
    """`start`, `end`: first and last day of the configured operating period."""
    first, last = str(start)[:4], str(end)[:4]
    year = first if first == last else f"{first}–{last}"
    return _view_tags(
        f"Production {year}",
        "params.environment tags.origin tags.verdict params.model_version params.champion_version params.model_kind "
        "params.decision_date params.reason metrics.gate_days metrics.candidate_pinball metrics.champion_pinball "
        "metrics.delta_pct metrics.shadow_days",
        "Mỗi lượt là một lần kiểm tra, một kết quả chạy thử, hoặc điểm từng ngày của một phiên bản. Kết luận nằm ở decisions.\n\n"
        f"Nights of {year}. One run per check, per finished trial and per version with its daily measures. Metric step = operating day (0 is the first night); the metric timestamp is the "
        "real time it was written. Lower pinball is better. The gate allows a relative increase up to tolerance_pct.",
        key="production",
        charts=(
            _line("daily_pinball", "daily_average_pinball", title="Pinball loss of each night in service, beside the 7-day average"),
            _line("daily_shadow_pinball_challenger", "daily_shadow_pinball_champion",
                  title="Matched daily shadow pinball"),
            _line("daily_abs_error", title="Daily absolute error"),
            _line("daily_calibration_offset", title="Interval offset added by calibration"),
            _line("daily_psi", title="Demand PSI on the days it is measured"),
            _line("daily_open_alerts", title="Open alerts"),
        ),
        search_filter=FINISHED,
    )


def production_experiment(client, name, start, end):
    """Experiment for Production decisions (gates, shadow decisions, daily scores by version)."""
    from mlflow.exceptions import MlflowException

    existing = client.get_experiment_by_name(name)
    if not existing:
        try:
            existing = client.get_experiment(client.create_experiment(name))
        except MlflowException:
            existing = client.get_experiment_by_name(name)
            if not existing:
                raise
    for key, value in production_view_tags(start, end).items():
        if key not in existing.tags:  # what somebody wrote there stays
            client.set_experiment_tag(existing.experiment_id, key, value)
    return existing.experiment_id


def _operating_period(state):
    return state["ops_start"], state.get("ops_end") or state["ops_start"]


def _gate_champion(event, details, files):
    """Champion version at the time of the gate: from the event, else from the staged decision."""
    if details.get("champion_version"):
        return str(details["champion_version"])
    artifacts = files(event) if files else None
    if artifacts and "decision.json" in artifacts:
        return str(json.loads(artifacts["decision.json"]).get("champion") or "") or None
    return None


def publish_gates(client, environment, state, events, *, files=None, production=None, identity=None, labels=None):
    """Record the observed comparison separately from any registered training run.

    `production`: name of the Production experiment when the store has the Production role (all its gates go there,
    whatever the year); otherwise the decisions go to the development gates experiment (2018 dates only).
    `labels(event, details)`: the common tags and the name of one run (ops/daily.py).
    """
    gates = [
        e
        for e in events
        if e["event"] in ("gate_pass", "gate_fail") and (production or e["date"].startswith("2018-"))
    ]
    exp = {}
    for event in gates:
        d = json.loads(event["details"])
        if not d.get("gate_start") or not d.get("gate_end"):
            continue  # Legacy events do not establish the evaluation window.
        if not exp:
            exp[0] = (
                production_experiment(client, production, *_operating_period(state))
                if production else experiment(client, "gates")
            )
        candidate, champion = d["candidate_pinball"], d["champion_pinball"]
        metrics = {
            "candidate_pinball": candidate,
            "champion_pinball": champion,
            "tolerance_pct": 100 * state["policy"]["gate"]["tolerance"],
            "gate_days": d["gate_days"],
        }
        if champion:
            metrics["delta_pct"] = 100 * (candidate - champion) / champion
        verdict = "pass" if event["event"] == "gate_pass" else "fail"
        artifacts = files(event) if files else None
        gate_id = (
            json.loads(artifacts["gate-id.json"])
            if artifacts and "gate-id.json" in artifacts
            else None
        )
        champion_version = _gate_champion(event, d, files)
        record(
            client,
            exp[0],
            f"{event['date']} · {environment} · {verdict}",
            {
                "environment": environment,
                "decision_date": event["date"],
                **_hashes(identity),
                **({"champion_version": champion_version} if champion_version else {}),
                **({"gate_id": gate_id} if gate_id else {}),
                **(
                    {"candidate_spec": json.dumps(d["candidate_spec"], sort_keys=True)}
                    if "candidate_spec" in d
                    else {}
                ),
                "refit_days": state["policy"]["gate"]["refit_days"],
                "tolerance": state["policy"]["gate"]["tolerance"],
                **({"score_precision": state["score_precision"]} if state.get("score_precision") else {}),
                **{k: d[k] for k in ("gate_start", "gate_end", "model_kind", "reason")},
            },
            metrics,
            {
                "origin": "committed_gate",
                "verdict": verdict,
                "mlflow.note.content": (
                    f"The gate allows candidate mean pinball up to {metrics['tolerance_pct']:g}% above the champion on the same days. "
                    "Passing starts shadow evaluation only. Separate candidate models were fitted on earlier data for each test block. "
                    "The later training period for a registered version can include those test dates."
                ),
                "initial_run": state["runs"][state["initial_version"]]["run_id"],
            },
            artifacts=artifacts,
            data_sha256=(identity or {}).get("data_sha256"),
            **(labels(event, d) if labels else {}),
        )


SHADOW_EVENTS = ("promote", "reject", "shadow_abort", "rollback")


def publish_shadow_decisions(client, environment, state, events, *, production, identity=None, days=None, labels=None):
    """Record each shadow decision (promote, reject, abort) and rollback of a Production store, one run each.

    `days(event, details)`: CSV bytes of the matched days the decision was taken on, or None without a shadow.
    """
    exp = None
    for event in events:
        if event["event"] not in SHADOW_EVENTS:
            continue
        d = json.loads(event["details"])
        exp = exp or production_experiment(client, production, *_operating_period(state))
        table = days(event, d) if days else None
        metrics = {"shadow_days": float(d.get("shadow_days", 0))}
        for key in ("challenger_pinball", "champion_pinball"):
            if isinstance(d.get(key), (int, float)):
                metrics[key] = float(d[key])
        record(
            client,
            exp,
            f"{event['date']} · {environment} · {event['event']} v{event['model_version']}",
            {
                "environment": environment,
                "decision_date": event["date"],
                "model_version": event["model_version"],
                **_hashes(identity),
                **{
                    k: d[k]
                    for k in ("reason", "model_kind", "shadow_start", "shadow_end", "replaced", "operator")
                    if k in d
                },
            },
            metrics,
            {
                "origin": "shadow_decision",
                "verdict": event["event"],
                "mlflow.note.content": "Committed shadow decision. Promote needs the challenger mean pinball not above the champion's on the same days.",
            },
            artifacts={"shadow_days.csv": table} if table else None,
            data_sha256=(identity or {}).get("data_sha256"),
            **(labels(event, d) if labels else {}),
        )


DAILY_MEASURES = {
    k: f"daily_{k}"
    for k in ("pinball", "abs_error", "covered", "served_covered", "psi", "calibration_offset", "open_alerts", "average_pinball")
}


def publish_version_days(client, state, days, *, production, identity=None, labels=None):
    """Daily measures per model version as metric steps.

    `days`: dicts with version, role (champion|shadow), date, pinball and, for shadow rows, champion_pinball.
    A champion row may also hold the other DAILY_MEASURES; one that is absent or None is not logged.
    Step is the operating day (0 = first night). The timestamp is the real time of writing, never a data date.
    `labels(version, first day, last day, role)`: the common tags and the name, written again with every new day.
    Rows at or before the stored receipt are skipped, so a retry after an outage adds nothing twice.
    """
    from mlflow.entities import Metric, Param, RunTag

    if not days:
        return
    exp = production_experiment(client, production, *_operating_period(state))
    start = pd_timestamp(state["ops_start"])
    for number in sorted({d["version"] for d in days}, key=int):
        rows = [d for d in days if d["version"] == number]
        found = client.search_runs(
            [exp], f"tags.production_version = '{number}' AND tags.registered_model = '{state['registered_model']}'",
            max_results=1,
        )
        if found:
            run = found[0]
        else:
            run = client.create_run(
                exp,
                run_name=f"v{number} · daily pinball",
                tags={
                    "origin": "version_daily",
                    "production_version": str(number),
                    "registered_model": state["registered_model"],
                    "source_run_id": state.get("runs", {}).get(number, {}).get("run_id", ""),
                    "mlflow.note.content": "Daily measures of this version. Step = operating day since ops_start; "
                    "the timestamp is when the value was written.",
                    **development.tags(),
                },
            )
            client.log_batch(run.info.run_id, params=[
                Param("model_version", str(number)), Param("ops_start", state["ops_start"]),
                Param("registered_model", state["registered_model"]),
                *(Param(k, v) for k, v in _hashes(identity).items()),
            ])
            if (identity or {}).get("data_sha256"):
                declare_source(client, run.info.run_id, identity["data_sha256"], context="monitoring")
            client.set_terminated(run.info.run_id)
        run_id = run.info.run_id
        now = time.time_ns() // 1_000_000
        for role, keys in (
            ("champion", DAILY_MEASURES),
            ("shadow", {"pinball": "daily_shadow_pinball_challenger", "champion_pinball": "daily_shadow_pinball_champion"}),
        ):
            receipt = f"bloodcast.daily_through.{role}"
            through = client.get_run(run_id).data.tags.get(receipt, "")
            new = sorted(
                (d for d in rows if d["role"] == role and d["date"] > through), key=lambda d: d["date"]
            )
            # MLflow takes at most 1000 metrics per call. Each call carries its own receipt.
            for at in range(0, len(new), 100):
                part = new[at:at + 100]
                client.log_batch(
                    run_id,
                    metrics=[
                        Metric(name, float(d[field]), now, (pd_timestamp(d["date"]) - start).days)
                        for d in part for field, name in keys.items() if d.get(field) is not None
                    ],
                    tags=[RunTag(receipt, part[-1]["date"])],
                )
        if labels:
            dates = sorted(d["date"] for d in rows)
            said = labels(number, dates[0], dates[-1], "champion" if any(d["role"] == "champion" for d in rows) else "shadow")
            wanted = {**said["labels"], "mlflow.runName": said["shown"]}
            there = client.get_run(run_id).data.tags
            if changed := {k: v for k, v in wanted.items() if there.get(k) != v}:
                client.log_batch(run_id, tags=[RunTag(k, v) for k, v in changed.items()])


def production_experiment_name(ops):
    """Name of the Production decisions experiment, from the operations configuration, never from a year."""
    return experiment_name(ops, "production")


def pd_timestamp(value):
    import pandas as pd

    return pd.Timestamp(value)


def publish_selection(client, reports, tags, specs, fits, protocol, *, files=None, fit_runs=None):
    """Log each fitted model/input set once, with the relevant comparison evidence."""
    groups = {
        g: experiment(client, g) for g in ("selection", "enrichment", "screening")
    }
    shortlists = reports["shortlists"]["Primary predictors"].to_dict()
    ledger = reports["conditional"]
    variants = {}
    for model, row in reports["enrichment"].iterrows():
        if row["Gain [95% interval]"] != "Same inputs":
            features = shortlists[model] + ", " + row["Additions"]
            variants[model, frozenset(features.split(", "))] = row
    for model, cols, metrics in fits:
        features = ", ".join(cols) or "Training quantiles"
        spec = specs[model]
        params = {
            **protocol,
            "model": model,
            "features": features,
            "n_features": len(cols),
            "runtime": runtime(),
            "model_spec": json.dumps(spec, sort_keys=True),
            # The whole specification in one parameter: kind, params, predictor columns, quantiles.
            "candidate_spec": json.dumps(
                {**spec, "columns": list(cols), "quantiles": [0.1, 0.5, 0.9]}, sort_keys=True
            ),
            **{f"hp_{k}": v for k, v in spec.get("params", {}).items()},
        }
        group, name, evidence = "screening", f"{model} · {features}", None
        variant = variants.get((model, frozenset(cols)))
        if model not in shortlists or set(features.split(", ")) == set(
            shortlists[model].split(", ")
        ):
            group, name = "selection", model
            row = reports["selection"].loc[model]
            if not math.isclose(row["Pinball"], metrics["pinball"], abs_tol=1e-6):
                raise ValueError(f"Shortlist score mismatch for {name}")
            metrics = {
                **metrics,
                "below_q10_pct": row["Below Q10 %"],
                "above_q90_pct": row["Above Q90 %"],
            }
            evidence = {
                "conditional": json.loads(
                    ledger[ledger.index == model].to_json(orient="records")
                )
            }
        elif variant is not None:
            group, name = "enrichment", f"{model} · {variant['Variant']}"
            params["additions"] = variant["Additions"]
            base = variant["Shortlist pinball"]
            if not math.isclose(
                variant["Variant pinball"], metrics["pinball"], abs_tol=1e-6
            ):
                raise ValueError(f"Variant score mismatch for {name}")
            metrics = {
                **metrics,
                "baseline_pinball": base,
                "gain_pct": 100 * (base - metrics["pinball"]) / base,
                "delta_mae": variant["Δ MAE"],
                "delta_coverage_pp": variant["Δ coverage (pp)"],
            }
            evidence = json.loads(variant.to_json())
        record(
            client,
            groups[group],
            name,
            params,
            metrics,
            {
                **tags,
                **({"source_run_id": fit_runs[model, tuple(cols)]} if fit_runs else {}),
                "mlflow.note.content": "Rolling development study. Lower pinball is better. Coverage is a fraction for Q10–Q90. Inputs are study column names.",
            },
            evidence=evidence,
            artifacts=files(model, cols) if files else None,
        )
