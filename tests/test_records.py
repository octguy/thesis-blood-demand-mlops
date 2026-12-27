"""What a night says about itself in MLflow (ops/records.py): named data, tags that stay true, plain words, comparisons."""

import json
import re

import mlflow
import pandas as pd
import pytest
import yaml
from test_daily import book_ops_config, ops_config  # noqa: F401
from test_policies import LEVEL, POOL, RULES, WARM_UP, WINDOW, day, demand, empty_mlflow, happened, make, nights  # noqa: F401
from test_unusual_day import evenings  # noqa: F401

from bloodcast import tracking
from bloodcast.ops import evidence, received, records
from bloodcast.ops.daily import bootstrap, flush_run_outcomes, load_context, run_day

HEX = re.compile(r"\b[0-9a-f]{8,}\b")


def runs(client, name):
    experiment = client.get_experiment_by_name(name)
    return client.search_runs([experiment.experiment_id], max_results=1000) if experiment else []


def state_of(experiment, key):
    return json.loads(json.loads(experiment.tags[f"mlflow.sharedViewState.{key}"])["state"])


def live(ctx, until, since=0):
    """Nights that write to MLflow as the real ones do. Yields after each."""
    ctx.defer_outcomes = False
    for n in range(since, until):
        run_day(ctx, day(n))
        assert ctx.store.get_state()["outcomes_pending"] == []
        yield n


def statuses(ctx):
    """version -> (status of the version, of its run), which must be the same."""
    client = ctx.registry.client
    return {str(v.version): (v.tags.get("outcome"), client.get_run(v.run_id).data.tags.get("outcome")) for v in client.search_model_versions(f"name='{ctx.registry.name}'")}


def until_a_shadow(ctx):
    """The nights before the first proposal, written to MLflow in one go. Returns the next night."""
    n = 0
    while not ctx.store.get_state()["challenger"]:
        run_day(ctx, day(n))
        n += 1
    flush_run_outcomes(ctx, strict=True)
    return n


def follow(ctx, until, since=0):
    """Every night: one version in use, the one in shadow marked so, and no version that says something else than its run."""
    for _ in live(ctx, until, since):
        state, found = ctx.store.get_state(), statuses(ctx)
        assert all(a == b in ("in service", "on trial", "replaced", "rejected") for a, b in found.values()), found
        assert [v for v, s in found.items() if s[0] == "in service"] == [state["champion"]]
        assert [v for v, s in found.items() if s[0] == "on trial"] == [v for v in [state["challenger"]] if v]
    return found


# --- tags and words over time ----------------------------------------------------------------------------------------
def test_status_follows_a_promotion_and_a_refit_the_same_night(make):  # noqa: F811
    ctx = make("pool", 45, cadence_days=9)
    found, client = follow(ctx, 45), ctx.registry.client
    (_, night, won), *_ = happened(ctx, "promote")[1:]
    version = client.get_model_version("t", won["version"])
    assert set(version.tags) == {*records.ON_VERSIONS, *records.OF_SERVICE}
    assert version.tags["learned_through"] < version.tags["in_service"][:10] and version.tags["in_service"].split(" – ")[0] == str(day(night).date())
    assert version.tags["outcome"] == found[won["version"]][0] and client.get_run(version.run_id).data.tags["replaces"] == "v" + won["replaced"]
    assert f"Thay bản {won['replaced']} từ ngày" in version.description and found[won["replaced"]][0] == "replaced"
    for v in client.search_model_versions("name='t'"):
        run = client.get_run(v.run_id).data
        assert run.tags["mlflow.note.content"].startswith(v.description + "\n\n**Cấu hình") and "*" not in v.description and not HEX.search(v.description) and v.run_id not in v.description
        assert f"{run.params['train_start']} đến {run.params['train_end']} ({run.params['n_train']} ngày)" in v.description
        assert {"run_type", "trigger", "data_through", "data_id"} <= set(run.tags) and run.metrics["version"] == int(v.version) and run.params["model_kind"]
        assert not {"operational_status", "outcome_as_of", "shadow_decision"} & set(run.tags)
        assert not [m for m in run.metrics if m.startswith(("replay_", "shadow_"))]
        served = [r for r in ctx.store.query("SELECT * FROM monitoring WHERE actual IS NOT NULL") if r["model_version"] == str(v.version)]
        if served:
            assert run.metrics["nights_with_real_number"] == len(served) and run.metrics["live_pinball"] == pytest.approx(sum(r["score"] for r in served) / len(served))
            assert f"{int(run.metrics['nights_served'])} đêm, {len(served)} đêm đã có số thật; pinball {records.number(run.metrics['live_pinball'])}, MAE {records.number(run.metrics['live_mae'])} túi" in v.description
    said = {client.get_run(v.run_id).data.tags["trigger"] for v in client.search_model_versions("name='t'")}
    assert said == {"initial", "schedule", "alert"}


def test_a_rejected_candidate_says_so(make):  # noqa: F811
    ctx = make("pool", 62, margin_percent=95)  # a margin nobody reaches
    begun = until_a_shadow(ctx)
    found = follow(ctx, begun + RULES["shadow_days"] + 1, begun)
    (_, _, lost), = happened(ctx, "reject")
    assert found[lost["version"]][0] == "rejected" and "Không được đưa vào dùng." in ctx.registry.client.get_model_version("t", lost["version"]).description
    run = ctx.registry.client.get_run(ctx.store.get_state()["runs"][lost["version"]]["run_id"]).data
    assert (run.metrics["trial_nights_with_real_number"], run.metrics["trial_pinball"]) == (lost["shadow_days"], lost["challenger_pinball"]) and run.tags["outcome"] == "rejected"
    kept = next(r for r in runs(ctx.registry.client, "t-decisions") if r.data.tags.get("decision_type") == "reject").data
    assert kept.tags["outcome"] == "model kept" and kept.metrics["pinball_candidate"] == lost["challenger_pinball"] and "95%" in kept.tags["mlflow.note.content"]


def test_a_refused_refit_and_a_lost_night_are_never_said_to_be_in_use(make, monkeypatch):  # noqa: F811
    ctx = make("scheduled", 9, cadence_days=3)
    predict, publish = ctx.registry.predict, ctx.store.insert
    monkeypatch.setattr(ctx.registry, "predict", lambda v, f: predict(v, f)[:, ::-1] + [2, 1, 0] if v == "2" else predict(v, f))
    list(live(ctx, 4))
    assert statuses(ctx) == {"1": ("in service",) * 2, "2": ("rejected",) * 2}
    assert "không hợp lệ" in ctx.registry.client.get_model_version("t", "2").description

    def stops(table, *args, **kwargs):
        if table == "night_details":
            raise KeyboardInterrupt
        return publish(table, *args, **kwargs)

    list(live(ctx, 6, since=4))
    monkeypatch.setattr(ctx.store, "insert", stops)
    with pytest.raises(KeyboardInterrupt):
        run_day(ctx, day(6))
    monkeypatch.setattr(ctx.store, "insert", publish)
    list(live(ctx, 7, since=6))
    assert statuses(ctx) == {"1": ("replaced",) * 2, "2": ("rejected",) * 2, "3": ("rejected",) * 2, "4": ("in service",) * 2}
    assert "dừng giữa chừng" in ctx.registry.client.get_model_version("t", "3").description


def test_an_outage_is_made_up_for_without_writing_twice(make, monkeypatch):  # noqa: F811
    """MLflow fails in the middle of the records of a comparison; the next night writes what is missing."""
    begun = until_a_shadow(make("pool", 45, name="u"))
    ctx = make("pool", 45)
    list(live(ctx, begun - 1))
    ends, ended = mlflow.MlflowClient.set_terminated, []

    def fails(client, run_id, *args, **kwargs):
        ended.append(run_id)
        if len(ended) == 3:
            raise mlflow.exceptions.MlflowException("down")
        return ends(client, run_id, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(mlflow.MlflowClient, "set_terminated", fails)
        ctx.defer_outcomes = False
        run_day(ctx, day(begun - 1))
    assert ctx.store.get_state()["outcomes_pending"] and len(ended) == 3
    list(live(ctx, begun + 1, since=begun))
    flush_run_outcomes(ctx, strict=True)
    client, looks, asked = ctx.registry.client, happened(ctx, "comparison"), happened(ctx, "comparison", "proposal")
    compared = [r for r in runs(client, "t-comparisons") if r.info.status == "FINISHED"]
    assert sorted((r.data.params["day"], r.data.params["model_kind"]) for r in compared) == sorted((str(day(n).date()), m) for _, n, _ in looks for m in POOL)
    assert len([r for r in runs(client, "t-decisions") if r.info.status == "FINISHED" and r.data.tags["run_type"] == "decision step"]) == len(asked)


def test_the_averages_of_a_version_are_a_line_over_the_year(make):  # noqa: F811
    ctx = make("scheduled", 9, cadence_days=5, missing=[day(2)])
    list(live(ctx, 8))
    ctx.store.set_state({"outcomes_pending": ["1", "2"]})
    ctx.store.commit()
    flush_run_outcomes(ctx, strict=True)  # the same values again: no second point
    client, made = ctx.registry.client, ctx.store.get_state()["runs"]
    for version, begins, ends in (("1", 0, 5), ("2", 5, 7)):  # the night that replaces it closes the line of the first
        scores = [r for r in ctx.store.query("SELECT * FROM monitoring WHERE actual IS NOT NULL ORDER BY date") if r["model_version"] == version]
        line = {m.step: m for m in client.get_metric_history(made[version]["run_id"], "live_pinball")}
        assert set(line) == set(range(begins + 1, ends + 1)) | ({7} if version == "1" else set())
        for step, m in line.items():
            assert pd.Timestamp(m.timestamp, unit="ms") == day(step)  # a chart over time shows the day itself
            before = [r["score"] for r in scores if pd.Timestamp(r["date"]) < day(step)]
            assert m.value == pytest.approx(sum(before) / len(before))
        assert len(client.get_metric_history(made[version]["run_id"], "nights_with_real_number")) == len({m.step for m in client.get_metric_history(made[version]["run_id"], "nights_with_real_number")})
        assert client.get_run(made[version]["run_id"]).data.metrics["nights_with_real_number"] == len(scores)


# --- the data --------------------------------------------------------------------------------------------------------
def test_each_run_names_the_days_it_used(make):  # noqa: F811
    ctx = make("pool", 40, missing=[day(-30), day(8)])
    list(live(ctx, 3))
    client = ctx.registry.client
    first = client.get_run(ctx.store.get_state()["runs"]["1"]["run_id"])
    parts = {i.tags[0].value: i.dataset for i in first.inputs.dataset_inputs}
    assert set(parts) == {"training", "validation"} and len({d.digest for d in parts.values()}) == 2
    params, whole = first.data.params, "d" * 32
    for part, (a, b) in {"training": ("train_start", "train_end"), "validation": ("evaluation_start", "evaluation_end")}.items():
        d, profile = parts[part], json.loads(parts[part].profile)
        assert d.name == records.DATASET and d.digest == f"{whole[:8]}_{params[a]}_{params[b]}" and len(d.digest) <= 36
        days = pd.date_range(params[a], params[b])
        assert profile == {"num_rows": len(days) - 1, "first_day": params[a], "last_day": params[b], "days_without_demand": 1, "unit": "bags", "dvc_md5": whole}
        schema = json.loads(d.schema)
        assert [c["name"] for c in schema["mlflow_colspec"]] == ["date", "demand", "D1", "D2", "MaxTemp", "MinTemp", "rainy"] and "10.5281/zenodo.14651033" in d.source
    assert "chỉ học từ dữ liệu trước đợt đó" in first.data.tags["mlflow.note.content"]
    assert first.data.tags["data_id"].endswith(whole[:8])
    (check,) = runs(client, "t-evaluations")
    assert [i.tags[0].value for i in check.inputs.dataset_inputs] == ["evaluation"] and check.data.tags["phase"] == "initial_validation" and check.data.metrics["version"] == 1


def test_without_a_dvc_version_the_file_hash_names_the_data(ops_config):  # noqa: F811
    ctx = load_context(ops_config[0])
    bootstrap(ctx, "2019-01-01")
    run = ctx.registry.client.get_run(ctx.store.get_state()["runs"]["1"]["run_id"])
    digest = ctx.identity["data_sha256"]
    assert all(i.dataset.digest.startswith(digest[:8]) and json.loads(i.dataset.profile)["sha256"] == digest for i in run.inputs.dataset_inputs)
    assert run.data.tags["data_id"].endswith(digest[:8]) and run.data.tags["outcome"] == "in service" and not run.data.metrics.get("nights_served")
    ctx.store.close()


def assert_nothing_new(client, model):
    """No dataset, no result in a tag or in words, no page, no comparison. The common tags name versions and days only."""
    for experiment in client.search_experiments():
        assert set(experiment.tags) <= {evidence.RETENTION_TAG, records.NOTE, "series", "registered_model", "mlflow.experimentKind", "mlflow.sharedViewState.overview"}, experiment.name
        assert "Zenodo" not in str(experiment.tags) and "túi" not in str(experiment.tags)
        assert not experiment.name.endswith("-comparisons")
        for run in client.search_runs([experiment.experiment_id]):
            assert not run.inputs.dataset_inputs
            assert not {"stage", "status", "data_version", "algorithm", "mlflow.runColor", "data_problem"} & set(run.data.tags)
            assert not re.search("Học dữ liệu|Kết quả|Đêm trước|pinball \\d", run.data.tags.get("mlflow.note.content", ""))
    assert client.get_registered_model(model).tags == {} and "túi" not in client.get_registered_model(model).description and "Zenodo" not in client.get_registered_model(model).description
    for v in client.search_model_versions(f"name='{model}'"):
        assert set(v.tags) == {"outcome", *records.OF_SERVICE} and v.description.startswith("Bản này học từ")


def test_nothing_of_this_is_written_for_hospital_data(book_ops_config):  # noqa: F811
    ctx = load_context(book_ops_config[0])
    assert not evidence.public(ctx)
    bootstrap(ctx, "2019-01-01")
    ctx.data_version = {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
    run_day(ctx, "2019-01-01")
    run_day(ctx, "2019-01-02")
    assert not ctx.store.get_state()["outcomes_pending"]
    assert_nothing_new(ctx.registry.client, ctx.registry.name)
    ctx.store.close()


def test_nothing_of_this_is_written_for_a_policy_on_private_data(make, monkeypatch):  # noqa: F811
    monkeypatch.setattr(evidence, "public", lambda ctx: False)
    ctx = make("pool", 40)
    list(live(ctx, 33))
    assert happened(ctx, "comparison")
    assert_nothing_new(ctx.registry.client, "t")
    told = next(r for r in runs(ctx.registry.client, "t-decisions") if r.data.tags.get("decision_type") == "comparison")
    assert {f"pinball_{m}" for m in POOL} <= set(told.data.metrics)  # what it said before


# --- the nights ------------------------------------------------------------------------------------------------------
def test_a_night_names_its_model_and_its_data(evenings, monkeypatch):  # noqa: F811
    run, kept = evenings("scheduled", demand(9), "s"), []

    def keeps(home, path, sha256, cache=None):
        """The version goes to the DVC cache, except the first one, which somebody has lost: that must not hold up the records."""
        file = received._cached(home / ".dvc" / "cache", sha256[:32])
        if kept:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(open(path, "rb").read())
        kept.append(sha256[:32])
        return {"dvc_md5": sha256[:32], "size": 1, "sha256": sha256, "file": "f"}

    monkeypatch.setattr(received, "add_version", keeps)
    for n in range(3):
        run(n)
    ctx = load_context(run.path)  # each night is written by the one after it, from the version that it used itself
    flush_run_outcomes(ctx, strict=True)
    version = {r["forecast_date"]: r["dvc_md5"] for r in ctx.store.query("SELECT * FROM data_versions")}
    found = sorted(runs(ctx.registry.client, "s-nights"), key=lambda r: r.data.params["day"])
    assert [bool(r.inputs.dataset_inputs) for r in found] == [False, True, True] and len(set(version.values())) == 3
    for r in found:
        date, tags = r.data.params["day"], r.data.tags
        assert tags["run_type"] == "night" and r.data.metrics["version"] == 1
        assert tags["data_problem"] == "none" and tags["data_id"] == f"Zenodo 14651033 · {version[date][:8]}"
        assert tags["data_through"] == str((pd.Timestamp(date) - pd.Timedelta(days=1)).date())
        for given in r.inputs.dataset_inputs:
            profile = json.loads(given.dataset.profile)
            assert given.tags[0].value == "inference" and profile["dvc_md5"] == version[date] and given.dataset.digest == version[date][:8]
            assert pd.Timestamp(profile["last_day"]) == pd.Timestamp(date) - pd.Timedelta(days=1)
    ctx.store.close()


# --- the model card --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind, letter", list(records.POLICIES.items()))
def test_the_card_is_true_for_each_policy(make, kind, letter):  # noqa: F811
    ctx = make(kind, 12)
    flush_run_outcomes(ctx, strict=True)
    model = ctx.registry.client.get_registered_model("t")
    card, fits, pool = model.description, kind in ("scheduled", "pool"), kind == "pool"
    assert ("vượt mức cao" in card) == ("@challenger" in card) == pool
    assert (f"huấn luyện lại mỗi {RULES['cadence_days']} ngày" in card) == fits and ("không bao giờ" in card) != fits
    assert ("chỉnh mỗi đêm" in card) == (kind == "adjusted") and ("hỏi người" in card) == (kind in ("checked", "adjusted"))
    if pool:
        assert f"khi {LEVEL} trong {WINDOW} ngày vượt mức cao thì so ba mô hình, chạy song song {RULES['shadow_days']} ngày rồi mới thay nếu tốt hơn ít nhất {RULES['margin_percent']}%" in card
    assert "80% số ngày" in card and "D1 + D2" in card and "từ 2018" in card
    assert model.tags == {"target": "platelet demand (D1 + D2)", "unit": "bags", "horizon": "1 day", "quantiles": "0.1, 0.5, 0.9", "policy": letter, "data_licence": "CC BY 4.0"}


def test_the_card_of_the_older_loop_and_of_a_direct_switch(ops_config):  # noqa: F811
    ops = yaml.safe_load(open(ops_config[0]))
    old = ops["retraining"]
    text = records.changes_when(ops)
    assert f"tối đa {100 * old['gate']['tolerance']:g} %" in text
    assert (f"mỗi {old['schedule_days']} ngày" in text) == (old["schedule_days"] is not None) and f"song song {old['shadow_days']} ngày" in text
    pool = {**ops, "monitoring": {"window_days": 28, "rules": {"upper_misses": 7}}, "calibration": None,
            "policy": {"kind": "pool", "cadence_days": 90, "comparison_days": 28, "shadow_days": 0, "margin_percent": 0, "models": dict.fromkeys(range(7))}}
    assert records.changes_when(pool) == "huấn luyện lại mỗi 90 ngày; khi 7 trong 28 ngày vượt mức cao thì so bảy mô hình, và thay ngay nếu có mô hình tốt hơn"
    assert "chạy thử song song" not in records.page(pool, "comparisons")[records.NOTE]


# --- the experiments -------------------------------------------------------------------------------------------------
def test_experiments_keep_their_names_unless_the_configuration_gives_others(make):  # noqa: F811
    path = make.config("scheduled", 6, name="n")
    ops = yaml.safe_load(open(path))
    ops["mlflow_experiments"] = {"training": {"description": "Câu của tôi."}, "nights": {"name": "platelet-demand-nightly"}, "evaluations": {"name": "platelet-demand-validation", "description": "Kiểm tra."}}
    open(path, "w").write(yaml.safe_dump(ops, sort_keys=False))
    ctx = load_context(path)
    bootstrap(ctx, day(0))
    client = ctx.registry.client
    names = {e.name: e for e in client.search_experiments()}
    assert set(names) == {"n", "n-decisions", "platelet-demand-validation"}  # and "Default", which held nothing, is out of view
    assert client.get_experiment("0").lifecycle_stage == "deleted"
    assert names["n"].tags["mlflow.note.content"] == "Câu của tôi." and names["platelet-demand-validation"].tags["mlflow.note.content"] == "Kiểm tra."
    client.set_experiment_tag(names["n"].experiment_id, "mlflow.note.content", "Sửa tay.")
    for e in names.values():
        columns = state_of(e, "overview")["selectedColumns"]
        assert columns and ("params.`model_kind`" in columns and "tags.`outcome`" in columns)
    ctx.store.close()
    for wrong in ({"inference": {"name": "x"}}, {"training": {"name": "x"}}, {"nights": {"note": "x"}}):
        with pytest.raises(ValueError, match="mlflow_experiments"):
            records.check({**ops, "mlflow_experiments": wrong})


def test_a_default_experiment_with_a_run_stays(make):  # noqa: F811
    path = make.config("scheduled", 6, name="n")
    client = mlflow.MlflowClient()
    client.delete_run(client.create_run("0").info.run_id)
    ctx = load_context(path)
    bootstrap(ctx, day(0))
    ctx.store.close()


def test_the_list_of_experiments_shows_plain_first_lines(make):  # noqa: F811
    ops = yaml.safe_load(open(make.config("pool", 6)))
    pages = [records.page(ops, part) for part in ("training", *records.SUFFIXES)] + [tracking.starting_model_page(2018, 365, "platelet_total", 7)]
    for page in pages:
        assert not re.search(r"[*`#\[_]", page[records.NOTE].splitlines()[0]), page[records.NOTE]


# --- comparisons -----------------------------------------------------------------------------------------------------
def test_every_compared_model_is_a_run_that_a_chart_can_show(make):  # noqa: F811
    ctx = make("pool", 40)
    list(live(ctx, 33))
    client = ctx.registry.client
    night, d = next((n, d) for _, n, d in happened(ctx, "comparison") if d["decision"].startswith("propose"))
    date = str(day(night).date())
    experiment = client.get_experiment_by_name("t-comparisons")
    found = {r.data.params["model_kind"]: r for r in runs(client, "t-comparisons") if r.data.params["day"] == date}
    assert {m: r.data.metrics["pinball"] for m, r in found.items()} == d["scores"]
    assert {m: r.data.metrics["better_than_in_use"] for m, r in found.items()} == {m: d["scores"]["weekly"] - v for m, v in d["scores"].items()}
    best = d["decision"].removeprefix("propose ")
    assert {m: r.data.tags["outcome"] for m, r in found.items()} == {m: "in service" if m == "weekly" else "proposed" if m == best else "not chosen" for m in POOL}
    for r in found.values():
        (used,) = r.inputs.dataset_inputs
        assert used.tags[0].value == "evaluation" and (r.data.params["first_day"], r.data.params["last_day"]) == (d["first_day"], d["last_day"])
        assert used.dataset.digest.endswith(f"{d['first_day']}_{d['last_day']}") and int(r.data.params["evaluated_days"]) == RULES["comparison_days"]
    state = state_of(experiment, f"compare-{date}")
    shown = client.search_runs([experiment.experiment_id], state["searchFilter"])
    assert {r.info.run_id for r in shown} == {r.info.run_id for r in found.values()}
    assert (state["orderByKey"], state["orderByAsc"]) == ("metrics.`pinball`", True) and [s["name"][-1] for s in state["compareRunSections"]] == ["?"]
    assert [c["metricKey"] for c in state["compareRunCharts"]] == ["better_than_in_use", "pinball"]
    assert experiment.tags["mlflow.note.content"] == records.ABOUT["comparisons"]
    told = next(r for r in runs(client, "t-decisions") if (r.data.tags.get("decision_type"), r.data.tags["mlflow.runName"][:10]) == ("comparison", date)).data
    assert told.tags["outcome"] == f"{best} proposed" and told.tags["model_in_use"] == "weekly" and told.metrics["pinball_candidate"] == d["scores"][best]
    assert f"{d['misses']:g} trong {WINDOW} ngày" in told.tags["mlflow.note.content"] and not HEX.search(told.tags["mlflow.note.content"].partition("**Cấu hình")[0])


def test_a_policy_without_an_alert_has_no_comparison_page(make):  # noqa: F811
    ctx = make("scheduled", 6, cadence_days=3)
    list(live(ctx, 6))
    names = {e.name for e in ctx.registry.client.search_experiments()}
    assert names == {"t", "t-evaluations", "t-nights", "t-decisions"}


SCORES = {m: {"pinball": 3.9 + i / 100, "mae": 12.0, "coverage_80": 0.77, "mean_width": 30.0, "better_than_7day_avg": 0.3 - i / 50,
              "better_than_7day_avg_low": 0.1 - i / 50, "better_than_7day_avg_high": 0.5} for i, m in enumerate(tracking.MODELS) if m != tracking.AVERAGE}
SCORES[tracking.AVERAGE] = {"pinball": 4.2, "mae": 13.0, "coverage_80": 0.79, "mean_width": 33.0}


def test_the_page_of_the_starting_model(tmp_path):
    client = mlflow.MlflowClient(f"sqlite:///{tmp_path / 'm.db'}")
    for _ in range(2):  # the second time adds nothing
        i = tracking.publish_starting_models(client, "platelet-demand-model-comparison", SCORES, starting="quantile_regression", year=2018, days=365)
    found = {r.data.tags["algorithm"]: r for r in client.search_runs([i])}
    assert len(client.search_runs([i])) == len(tracking.MODELS) == 8 and all(r.info.status == "FINISHED" for r in found.values())
    assert {r.info.run_name: r.data.tags["mlflow.runColor"] for r in found.values()} == dict(tracking.MODELS.values()) and "7-day average + past errors" in dict(tracking.MODELS.values())
    said = {m: r.data.tags["clearly_better"] for m, r in found.items()}
    assert said[tracking.AVERAGE] == "baseline" and said["quantile_regression"] == "yes" and said["xgboost"] == "not proven"
    assert {m: r.data.metrics for m, r in found.items()} == SCORES
    experiment = client.get_experiment(i)
    assert "Bảy mô hình" in experiment.tags["mlflow.note.content"] and "365 ngày của năm 2018" in experiment.tags["mlflow.note.content"]
    state = state_of(experiment, "compare")
    kept = {c["metricSectionId"] for c in state["compareRunCharts"]}
    assert kept == {s["uuid"] for s in state["compareRunSections"]} and len(kept) == 2
    for wrong in ({**SCORES, "lasso": {**SCORES["lasso"], "mae": float("nan")}}, {k: v for k, v in SCORES.items() if k != tracking.AVERAGE}, {**SCORES, "other": SCORES["lasso"]}):
        with pytest.raises(ValueError):
            tracking.publish_starting_models(client, "other", wrong, starting="quantile_regression", year=2018, days=365)
    assert client.get_experiment_by_name("other") is None


def test_the_card_of_the_model_says_each_thing_once_and_the_same_as_the_workbench(ops_config, monkeypatch):  # noqa: F811
    import csv

    ops = yaml.safe_load(open("configs/public/ops_zenodo_prod2019.yaml"))
    monkeypatch.delenv("BLOODCAST_MLFLOW_DEV_URL", raising=False)
    card = records.model_card(ops, {"start_date": "2016-01-01"})
    assert card.count(records.changes_when(ops)) == 1 and "Hệ thống: Production" in card
    assert "Thử nghiệm" not in card and "MLflow Development" not in card and card.count("](") == 1 and "/blob/main/docs/so-can-cu.md)" in card
    monkeypatch.setenv("BLOODCAST_MLFLOW_DEV_URL", "https://bench.example/mlflow-dev/")
    assert "[Thử nghiệm, trang models](https://bench.example/mlflow-dev/#/experiments?workflowType=machine_learning)" in records.model_card(ops, {})
    # what it says of the comparison is what that comparison found, and it never calls this way of working the best one
    chosen = yaml.safe_load(open("reports/thesis_study/2_selected_models.yaml"))["starting_model"]
    scored = [r for r in csv.DictReader(open("reports/thesis_study/2_model_trials.csv")) if r["step"] == "score" and r["model"] in ops["policy"]["models"]]
    assert min(scored, key=lambda r: float(r["pinball"]))["model"] == chosen == ops["model"]["name"] and "Quantile regression là mô hình khởi đầu, vì có sai số thấp nhất" in card
    assert sum("not told apart from the starting" in r["outcome"] for r in scored) > len(scored) / 2 and "cả bảy loại" in card
    assert "chưa phân biệt được với các cách vận hành đơn giản hơn" in card and "một năm đã xem trước" in card
    assert not [w for w in ("tốt nhất", "đã chứng minh", "chưa đưa vào vận hành", "Adaptive", "policy-C", "pool-2019") if w in card]
    other = records.model_card({**ops, "policy": {**ops["policy"], "kind": "scheduled"}}, {})
    assert "Ridge" not in other and "Quantile regression là mô hình khởi đầu" in other


def test_the_descriptions_say_which_days_a_history_covers_and_what_created_means(monkeypatch):
    ops = yaml.safe_load(open("configs/public/ops_zenodo_prod2019.yaml"))
    monkeypatch.delenv("OPS_MODE", raising=False)
    said = records.system(ops)
    assert "từng đêm từ 2019-01-01 đến 2019-12-31" in said and "(cột Created) là lúc bản ghi được viết" in said
    card = records.model_card(ops, {"start_date": "2016-01-01"})
    assert not [w for w in ("mô phỏng", "phát lại", "replay", "simulat") if w in (said + card).lower()]
    monkeypatch.setenv("OPS_MODE", "live")
    assert "Created" not in records.system(ops)


def test_display_rounds_inwards_and_keeps_raw_forecasts():
    from bloodcast.reliability import said

    raw = {"forecast": 82.3, "lower": 54.9, "upper": 120.1, "served_lower": 55.1, "served_upper": 118.9}
    assert records.rounded(raw) == {"forecast": 82, "lower": 55, "upper": 120, "served_lower": 56, "served_upper": 118}
    assert said(82.3, 55.1, 118.9) == "82 túi, từ 56 đến 118"
    assert raw["served_lower"] == 55.1
