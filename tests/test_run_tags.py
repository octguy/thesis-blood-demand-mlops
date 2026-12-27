"""One schema on every run, one naming rule, one record per decision (run_tags.py, ops/lineage.py, ops/decisions.py)."""

import json
import re
from pathlib import Path

import pytest
import yaml
from test_daily import ops_config  # noqa: F401
from test_policies import LONG, day, empty_mlflow, make, nights  # noqa: F401

from bloodcast import run_tags
from bloodcast.ops import decisions, evidence, lineage
from bloodcast.ops.daily import flush_run_outcomes, run_day

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"^\d{4}-\d\d-\d\d( → \d{4}-\d\d-\d\d)? · [^·]+ · ")


def everything(client):
    return {e.name: (e, client.search_runs([e.experiment_id], max_results=5000)) for e in client.search_experiments() if e.name != "Default"}


def assert_labelled(client):
    kinds = set()
    for name, (experiment, runs) in everything(client).items():
        assert {"series", "registered_model", "mlflow.note.content"} <= experiment.tags.keys(), name
        assert "\n" not in experiment.tags["mlflow.note.content"]
        if runs:
            view = json.loads(json.loads(experiment.tags["mlflow.sharedViewState.overview"])["state"])
            assert {"params.`day`", "metrics.`version`"} <= set(view["selectedColumns"])
        for run in runs:
            assert not set(run_tags.TAGS) - set(run.data.tags), (name, run.info.run_name)
            params, metrics, tags = run.data.params, run.data.metrics, run.data.tags
            assert set(run_tags.FIXED) <= params.keys() and metrics["version"] >= 1
            assert run.info.user_id == tags["mlflow.user"] == "nightly job"
            assert not (params.keys() & metrics.keys() or params.keys() & tags.keys() or metrics.keys() & tags.keys())
            assert not {"policy", "environment", "origin", "stage", "algorithm", "operational_status", "role", "status", "model_version", "decision_date"} & set(tags)
            assert NAME.match(run.info.run_name), run.info.run_name
            assert run.data.tags["config_id"].startswith("ops.yaml · ") and run.data.params["config_sha256"].startswith(run.data.tags["config_id"][-8:])
            assert run.data.params["day"] in run.info.run_name
            kinds.add(run.data.tags["run_type"])
    return kinds


def assert_one_story(ctx, records):
    """Every event about a model is in one record, every version too, and the service periods have no hole and no overlap."""
    rows = [r for record in records for r in record["rows"]]
    known = {e["rowid"] for e in ctx.store.query("SELECT rowid, event FROM model_events") if e["event"] not in lineage.DATA_EVENTS}
    assert sorted(rows) == sorted(known)
    versions = [v for record in records for v in record["versions"]]
    assert sorted(versions) == sorted({e["model_version"] for e in ctx.store.query("SELECT model_version FROM model_events WHERE event = 'train'")})
    served = [r["target_date"] for r in ctx.store.query("SELECT target_date FROM forecasts WHERE role = 'champion' ORDER BY target_date")]
    periods = sorted((r["service"] for r in records if r["service"]), key=lambda s: s["from"])
    assert [periods[0]["from"], periods[-1]["to"]] == [served[0], served[-1]] and sum(p["nights"] for p in periods) == len(served)
    for before, after in zip(periods, periods[1:]):
        assert served.index(after["from"]) == served.index(before["to"]) + 1


@pytest.mark.parametrize("changed", [{}, {"margin_percent": 95}])
def test_the_pool_policy_tells_one_story(make, changed):  # noqa: F811
    ctx = make("pool", LONG, **changed)
    nights(ctx, LONG)
    flush_run_outcomes(ctx, strict=True)
    records = lineage.build(ctx.store)
    assert_one_story(ctx, records)
    said = {r["outcome"].split(" on 2")[0] for r in records}
    assert {"promoted the same day", "kept v1"[:4]} <= {s if s.startswith("promoted the") else s[:4] if s.startswith("kept") else s for s in said}
    assert ("discarded" if changed else "promoted") in said
    refit = next(r for r in records if r["why"] == "schedule")
    assert refit["versions"] and refit["compared_with"] and refit["trial"]["text"] == "not used for a refit"
    compared = next(r for r in records if r["steps"][0].endswith("comparison v1") or "comparison" in r["steps"][0])
    assert compared["why"].startswith("alert: demand often above the range since ")
    tried = next(r for r in records if "nights" in r["trial"] and r["status"] != "trial")
    assert "proposal" in "".join(tried["steps"]) and tried["check"]["difference"] < 0

    client = ctx.registry.client
    kinds = assert_labelled(client)
    assert {"training", "evaluation", "decision", "decision step", "comparison"} <= kinds
    told = {r.data.tags["decision_id"]: r for r in everything(client)["t-decisions"][1] if r.data.tags["run_type"] == "decision"}
    assert set(told) == {r["id"] for r in records}
    for r in records:
        run = told[r["id"]]
        outcome = {"trial": "on trial", "discarded": "rejected", "promoted": "promoted"}.get(r["status"], r["outcome"])
        assert run.data.tags["outcome"] == outcome and run.info.run_name.endswith(outcome)
        assert run.data.tags.get("decided_on") == r["on"]
        assert run.data.metrics["trial_nights_with_real_number"] == r["trial"].get("nights", 0)
        assert run.data.metrics["nights_served"] == r["service"].get("nights", 0)
        if r["versions"]:
            assert run.outputs.model_outputs and run.inputs.dataset_inputs
    columns = [set(r.data.params) for r in told.values() if not r.data.tags["outcome"].startswith("on trial")]
    assert all(c == columns[0] for c in columns)
    steps = [r for r in everything(client)["t-decisions"][1] if r.data.tags["run_type"] == "decision step"]
    assert steps and all(r.data.tags["mlflow.parentRunId"] == told[r.data.tags["decision_id"]].info.run_id for r in steps)
    trained = {str(int(r.data.metrics["version"])): r.data.tags["decision_id"] for r in everything(client)["t"][1] if r.data.tags["run_type"] == "training"}
    assert trained == {v: r["id"] for r in records for v in r["versions"]}

    before = len(told)  # what is written already is not written twice, also after a lost note
    ctx.store.set_state({"decision_runs": {}})
    decisions.publish(ctx)
    assert sum(r.data.tags["run_type"] == "decision" for r in everything(client)["t-decisions"][1]) == before


def test_the_table_of_the_grafana_board_holds_the_same_records(make):  # noqa: F811
    ctx = make("scheduled", 30)
    nights(ctx, 30)
    kept = ctx.store.get_state()["decision_records"]
    assert [{k: v for k, v in r.items() if k in lineage.shown(b)} for r, b in zip(kept, lineage.build(ctx.store), strict=True)] == [lineage.shown(b) for b in lineage.build(ctx.store)]
    assert kept[0]["in service"].count("now") == 1 and all("now" not in r["in service"] for r in kept[1:])


def test_private_records_hold_no_number(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr(evidence, "public", lambda ctx: False)
    ctx = make("pool", 40)
    nights(ctx, 40)
    flush_run_outcomes(ctx, strict=True)
    for name in ("training", "decisions", "nightly", "evaluations"):  # the columns of the list, which the bar opens
        ending = {"training": ctx.ops["experiment"]}.get(name) or run_tags.experiment_name(ctx.ops, {"nightly": "nights"}.get(name, name))
        view = ctx.registry.client.get_experiment_by_name(ending).tags["mlflow.sharedViewState.overview"]
        assert ("outcome" in view) if name == "decisions" else "selectedColumns" in view
    for name, (_, runs) in everything(ctx.registry.client).items():
        for run in runs:
            assert not set(run_tags.TAGS) - set(run.data.tags), (name, run.info.run_name)
            if run.data.tags["run_type"] == "decision":
                assert not re.search(r"\d [%]|pinball \d|misses", json.dumps([{k: v.partition("**Cấu hình")[0] for k, v in run.data.tags.items()}, run.data.params], ensure_ascii=False))  # settings are no data
                assert not run.inputs.dataset_inputs


def test_the_docs_list_every_tag():
    text = (ROOT / "docs/mlflow-huong-dan.md").read_text(encoding="utf-8")
    for name, meaning in {**run_tags.FIXED, **run_tags.TAGS, **run_tags.TRACE}.items():
        assert f"| `{name}` | {meaning} |" in text, name


def test_every_place_that_makes_a_run_is_known():
    """A new kind of run has to take part in the tag set: add it here once assert_labelled sees it."""
    made = {str(p.relative_to(ROOT / "src/bloodcast")): len(re.findall(r"\b(?:start_run|create_run)\(", p.read_text(encoding="utf-8"))) for p in (ROOT / "src/bloodcast").rglob("*.py")}
    assert {k: v for k, v in made.items() if v} == {
        "tracking.py": 4, "pipeline.py": 3, "ops/daily.py": 1, "ops/evidence.py": 1, "ops/policies.py": 1, "ops/decisions.py": 1, "ops/registry.py": 1, "ops/simulate.py": 1, "ops/compare.py": 1}


def test_a_forecast_says_in_its_trace_what_made_it(ops_config, monkeypatch):  # noqa: F811
    from bloodcast.ops.daily import bootstrap, load_context
    from bloodcast.tracking import trace_gaps

    monkeypatch.setenv("BLOODCAST_TRACE_PUBLIC", "1")
    config = ops_config[0]
    text = yaml.safe_load(open(config))
    text["tracing"] = {"inference_sample_rate": 1.0, "retention_days": None}
    open(config, "w").write(yaml.safe_dump(text))
    ctx = load_context(config)
    ctx.identity["git_head"] = "a" * 40
    ctx.data_version = {"dvc_md5": "d" * 32, "size": 1, "sha256": ctx.identity["data_sha256"], "file": "f"}
    bootstrap(ctx, "2019-01-01")
    for n in (1, 2):
        run_day(ctx, f"2019-01-0{n}")
    client, rows = ctx.registry.client, ctx.store.query("SELECT * FROM forecasts ORDER BY target_date")
    for row in rows:
        trace = client.get_trace(row["trace_id"], display=False)
        said, info = trace.info.tags, trace.info
        assert not {*run_tags.TRACE_BASE, *run_tags.TRACE} - set(said)
        assert (said["target_date"], said["model_version"], said["role"]) == (row["target_date"], row["model_version"], row["role"])
        assert "decision_date" not in said and "config_file" not in said
        night = client.get_run(said["night_run"]).data
        assert night.params["day"] == row["target_date"] and night.tags["config_file"] == "config.yaml"
        assert night.tags["decision_id"] == said["decision_id"] == "2019-01-01/1"
        note = night.tags["mlflow.note.content"]
        assert f"/traces/{row['trace_id']}" in note and "/models/t_forecast/versions/1" in note and info.response_preview in note
        assert trace.data.spans[0].inputs and trace.data.spans[0].outputs["forecast"] == row["forecast"]
        assert json.loads(Path(client.download_artifacts(said["night_run"], "forecast.json")).read_text())["champion"]["forecast"] == row["forecast"]
        assert said["config_sha256"] == row["config_sha256"] and said["data_through"] < row["target_date"]
        assert info.trace_metadata["mlflow.source.git.commit"].startswith("a" * 40) and info.trace_metadata["mlflow.modelId"].startswith("m-")
        assert f"{row['forecast']:.0f}" in info.response_preview and row["target_date"] in info.request_preview
    assert trace_gaps(client, rows) == []
    for experiment in client.search_experiments():
        traces = client.search_traces(locations=[experiment.experiment_id])
        assert len(traces) == (len(rows) if experiment.name.endswith("-inference") else 0)
    client.delete_trace_tag(rows[0]["trace_id"], "data_id")
    assert trace_gaps(client, rows) == [(rows[0]["target_date"], "champion")]
    ctx.store.close()


def test_every_run_answers_which_configuration_and_what_changed(make):  # noqa: F811
    ctx = make("scheduled", 30)
    nights(ctx, 3)
    ctx.identity["config_sha256"], ctx.config_file = "f" * 64, "later.yaml"
    ctx.ops["monitoring"]["window_days"] = 99
    for n in range(3, 23):
        run_day(ctx, day(n))
    flush_run_outcomes(ctx, strict=True)
    client, seen = ctx.registry.client, set()
    for name, (_, runs) in everything(client).items():
        for run in runs:
            note = run.data.tags["mlflow.note.content"]
            assert run.data.tags["config_file"] == "config.yaml" and note.count("**Cấu hình") == 1, name
            text = client.download_artifacts(run.info.run_id, "config.yaml")
            assert yaml.safe_load(open(text))["operations"]["policy"]["kind"] == "scheduled"
            seen.add("đây là cấu hình đầu tiên" in note)
            if run.data.params["config_sha256"] == "f" * 64:
                assert "monitoring.window_days:" in note and "→ 99" in note and "later.yaml" in note
    assert seen == {True, False}
