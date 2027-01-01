"""LightGBM is fine-tuned at each update while the other models are fitted again: `policy.finetune`. Synthetic data only."""

import copy
import json

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import START, day, empty_mlflow, happened, make, nights, served  # noqa: F401  (fixtures)
from test_verify_pool import MODELS, ROOT, changed, check, history, verify  # noqa: F401  (fixtures)

from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.models import finetuned, make_model, quantile_model_spec
from bloodcast.ops import design, notes, policies, records
from bloodcast.ops.daily import bootstrap, load_context, model_spec
from bloodcast.ops.store import Store

Q, TREES = [0.1, 0.5, 0.9], 4
SPEC = {"name": "lightgbm", "kind": "lightgbm", "params": {"n_estimators": 12, "num_leaves": 3, "random_state": 0}, "columns": ["a", "b"], "target_anchor": "level"}


@pytest.fixture
def table():
    rng, days = np.random.default_rng(3), pd.date_range("2018-01-01", periods=200)
    x = pd.DataFrame({"a": rng.normal(size=200), "b": rng.normal(size=200), "level": 50.0}, days)
    return x.assign(y=50 + 5 * x["a"] + rng.normal(size=200) + np.where(days >= days[120], 6.0, 0) * x["b"])


def test_the_old_trees_stay_and_only_the_new_days_are_learned(table):
    old, new = make_model(quantile_model_spec(SPEC, Q)).fit(table[:120]), table[120:]
    before = old.predict(table)
    tuned = finetuned(old, new, TREES)
    np.testing.assert_array_equal(old.predict(table), before)  # the version in use is not touched
    for a, b in zip(old.inner.members, tuned.inner.members, strict=True):
        trees_a, trees_b = (m.model.booster_.dump_model()["tree_info"] for m in (a, b))
        assert len(trees_a) == 12 and len(trees_b) == 12 + TREES
        kept = a.model.booster_.predict(table[["a", "b"]], num_iteration=12), b.model.booster_.predict(table[["a", "b"]], num_iteration=12)
        np.testing.assert_allclose(*kept, rtol=0, atol=1e-12)
    wrong = table.copy()
    wrong.iloc[:120, wrong.columns.get_loc("y")] = 0.0
    np.testing.assert_array_equal(finetuned(old, wrong[120:], TREES).predict(table), tuned.predict(table))
    loss = lambda m: np.abs(m.predict(new)[:, 1] - new["y"]).mean()  # noqa: E731
    assert loss(tuned) < loss(old)
    assert finetuned(old, new[:39], TREES) is None and finetuned(old, new[:0], TREES) is None  # 20 days in each leaf: nothing to split
    with pytest.raises(ValueError, match="Only a model of trees"):
        finetuned(make_model(quantile_model_spec({**SPEC, "kind": "quantile_regression", "params": {"alpha": 0.1}}, Q)).fit(table), new, TREES)


def config(make, kind="pool", **more):  # noqa: F811
    ops = yaml.safe_load(open(make.config(kind, 1, name="refused", models=copy.deepcopy(MODELS))))
    ops["model"] = copy.deepcopy(MODELS["lightgbm"])
    return {**ops, "policy": {**ops["policy"], **more}}


def test_only_a_model_of_trees_can_be_fine_tuned_and_the_trees_are_never_guessed(make):  # noqa: F811
    ops = config(make, finetune={"lightgbm": 10})
    policies.check(ops)
    for wrong in ({}, {"quantile_regression": 10}, {"another": 10}, {"lightgbm": 0}, {"lightgbm": 1.5}, {"lightgbm": True}, {"lightgbm": None}):
        with pytest.raises(ValueError, match="finetune"):
            policies.check({**ops, "policy": {**ops["policy"], "finetune": wrong}})
    with pytest.raises(ValueError, match="unknown"):
        policies.check({**ops, "calibration": None, "policy": {"kind": "once", "finetune": {"lightgbm": 10}}})


def test_a_history_goes_on_only_with_the_way_of_updating_it_has(make):  # noqa: F811
    ops = config(make, finetune={"lightgbm": 10})
    state = {"policy": ops["policy"], "registered_model": ops["registered_model"]}
    assert design.differences(state, ops) == []
    assert "fine-tunes" in design.differences({**state, "policy": {k: v for k, v in ops["policy"].items() if k != "finetune"}}, ops)[0]
    assert "number of trees" in design.differences({**state, "policy": {**ops["policy"], "finetune": {"lightgbm": 5}}}, ops)[0]


@pytest.fixture
def lightgbm_in_use(make):  # noqa: F811
    """The nights of a system that starts with LightGBM and updates it by the calendar."""
    def run(name, gate=None, until=46, leaf=2):
        path = make.config("scheduled", 46, name=name, cadence_days=15)
        ops = yaml.safe_load(open(path))
        ops["model"] = copy.deepcopy(MODELS["lightgbm"])
        ops["model"]["params"]["min_child_samples"] = leaf  # an update brings only fifteen days
        ops["policy"] |= {"finetune": {"lightgbm": TREES}} | ({"refit_gate": gate} if gate else {})
        open(path, "w").write(yaml.safe_dump(ops, sort_keys=False))
        pipe = yaml.safe_load(open(ops["pipeline_config"]))
        pipe["features"]["weekday_indicators"] = True
        open(ops["pipeline_config"], "w").write(yaml.safe_dump(pipe))
        ctx = load_context(path)
        ctx.defer_outcomes, ctx.data_version = True, {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        bootstrap(ctx, START)
        nights(ctx, until)
        return ctx
    return run


def test_the_nights_give_the_forecasts_of_the_backtest_and_each_version_names_the_one_before(lightgbm_in_use):
    ctx = lightgbm_in_use("tuned")
    trained = happened(ctx, "train")
    assert [n for _, n, _ in trained] == [0, 15, 30, 45]
    for (_, _, old), (_, _, new) in zip(trained, trained[1:]):
        assert (new["update"], new["continues"], new["trees_added"], new["new_days"]) == ("fine-tuned", old["version"], TREES, 15)
        params = ctx.registry.client.get_run(ctx.registry.run_metadata[new["version"]]["run_id"]).data.params
        assert (params["update"], params["continues"], params["trees_added"]) == ("fine-tuned", old["version"], str(TREES))
        assert params.get("fit_method", "fine_tuned") == "fine_tuned"  # never also "from_scratch"; private data records no such thing
    sizes = [ctx.registry.model(d["version"]).inner.members[0].model.booster_.num_trees() for _, _, d in trained]
    assert sizes == [10 + TREES * i for i in range(4)]
    args = (ctx.frame, model_spec(ctx), str(START.date()), 15, str(day(45).date()))
    tuned, fitted = (rolling_origin_quantiles(*args, finetune=n)[Q].to_numpy() for n in (TREES, None))
    mine = served(ctx)[["raw_lower", "raw_median", "raw_upper"]].to_numpy(float)
    np.testing.assert_allclose(mine, tuned, rtol=0, atol=1e-9)
    assert np.abs(tuned[15:] - fitted[15:]).max() > 0.1  # it is another way of updating, not the same one under a new name


def test_an_update_that_is_held_back_is_not_built_on(lightgbm_in_use):
    ctx = lightgbm_in_use("held", gate={"tolerance": 0.0, "window_days": 5})
    trained = [d for _, _, d in happened(ctx, "train")]
    assert len(happened(ctx, "refit_blocked")) == 3
    assert [d["continues"] for d in trained[1:]] == [trained[0]["version"]] * 3 and [d["new_days"] for d in trained[1:]] == [15, 30, 45]


@pytest.mark.parametrize("history", ["fine-tuned"], indirect=True)
def test_the_checker_makes_the_same_trees_by_itself(history, monkeypatch, capsys, tmp_path):  # noqa: F811
    """LightGBM is compared, chosen after an update, put in use and updated again, and the checker works all of it out from the data."""
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {} and status == 3
    store = Store(history[1].parent / "t.db", readonly=True)
    trained = [json.loads(r["details"]) for r in store.query("SELECT details FROM model_events WHERE event = 'train' ORDER BY rowid")]
    store.conn.close()
    mine = [d for d in trained if d["model"] == "lightgbm"]
    assert any(d["reason"] == "alert:upper_misses" and d["update"] == "fine-tuned" for d in mine) and any(d.get("continues") for d in mine)
    assert {d["update"] for d in trained[1:] if d["model"] != "lightgbm"} == {"fitted again"}
    ops = yaml.safe_load(history[1].read_text())  # a checker that is told of another number of trees must notice
    ops["policy"]["finetune"] = {"lightgbm": TREES + 3}
    other = history[1].with_name("other.yaml")
    other.write_text(yaml.safe_dump(ops, sort_keys=False))
    status, told = check((history[0], other, history[2]), monkeypatch, capsys, "--refit")
    assert status == 1 and told[verify.CHECKS[15]][0] == "FAIL"


@pytest.mark.parametrize("history", ["fine-tuned"], indirect=True)
def test_a_version_is_made_through_the_ones_before_it_also_when_no_other_check_made_them(history, monkeypatch, capsys):  # noqa: F811
    forecasts = verify.refit_forecasts

    def with_nothing_made(R, rep, refit, *rest):
        refit.models.clear()
        return forecasts(R, rep, refit, *rest)
    monkeypatch.setattr(verify, "refit_forecasts", with_nothing_made)
    status, told = check(history, monkeypatch, capsys, "--refit")
    assert {k: v for k, v in told.items() if v[0] == "FAIL"} == {} and status == 3


@pytest.mark.parametrize("history", ["fine-tuned"], indirect=True)
def test_the_checker_refuses_a_false_word_about_an_update(history, monkeypatch, capsys, tmp_path):  # noqa: F811
    def edit(where, **new):
        def change(frame):
            frame = frame.copy()
            row = frame.index[(frame["event"] == "train") & frame["details"].str.contains('"initial"' if where == "initial" else "fine-tuned") & frame["details"].str.contains(where)][0]
            frame.loc[row, "details"] = json.dumps({**json.loads(frame.loc[row, "details"]), **new})
            return frame
        return change
    for where, new in (("calendar", {"update": "fitted again"}), ("calendar", {"new_days": 9999}), ("calendar", {"continues": "1"}), ("alert", {"trees_added": 9999}), ("alert", {"update": "fitted again", "because": "the new days gave too few trees", "trees_added": None}), ("alert", {"as_of": str(day(3).date())})):
        status, told = check(changed(history, tmp_path, "model_events", edit(where, **new)), monkeypatch, capsys, *(["--refit"] if "because" in new else []))
        assert status == 1 and told[verify.CHECKS[15 if "because" in new else 9]][0] == "FAIL", new
    few, corrected = "the new days gave too few trees", "a day it had learned was corrected"
    assert (few, corrected) == (verify.FEW, verify.CORRECTED) == (policies.FEW, corrected)
    for where, reason in (("alert", corrected), ("alert", few), ("calendar", corrected), ("calendar", few), ("calendar", "another reason"), ("initial", corrected)):  # trees were added all the same
        status, told = check(changed(history, tmp_path, "model_events", edit(where, because=reason)), monkeypatch, capsys)
        assert status == 1 and told[verify.CHECKS[9]][0] == "FAIL", (where, reason)


@pytest.mark.parametrize("history", ["fine-tuned"], indirect=True)
def test_the_checker_asks_the_fingerprint_whether_a_day_was_corrected(history, monkeypatch, capsys, tmp_path):  # noqa: F811
    def edit(frame):
        frame = frame.copy()
        row = frame.index[(frame["event"] == "train") & frame["details"].str.contains("continues")][0]
        old = json.loads(frame.loc[row, "details"])
        gone = ("continues", "trees_added", "new_days", "new_from", "new_until")
        frame.loc[row, "details"] = json.dumps({**{k: v for k, v in old.items() if k not in gone}, "update": "fitted again", "because": verify.CORRECTED})
        return frame
    export = changed(history, tmp_path, "model_events", edit)
    status, told = check(export, monkeypatch, capsys, "--refit")
    assert status == 1 and told[verify.CHECKS[9]][0] == "PASS" and "are the same" in told[verify.CHECKS[15]][1]
    monkeypatch.setattr(verify.RefitReplay, "unchanged", lambda *_: False)  # as if a day had been corrected: the reason stands,
    status, told = check(export, monkeypatch, capsys, "--refit")
    assert status == 1 and "away from v4, retrained models give" in told[verify.CHECKS[15]][1]  # and its forecasts still do not fit a new fit


def test_a_corrected_day_or_too_few_days_lead_to_a_fit_from_nothing(lightgbm_in_use):
    ctx = lightgbm_in_use("again", until=40)
    row = ctx.frame.index.get_loc(day(3))
    ctx.frame.iloc[row, ctx.frame.columns.get_loc("y")] += 20
    ctx.total.loc[day(3)] += 20
    nights(ctx, 46, since=40)
    last = happened(ctx, "train")[-1][2]
    assert (last["update"], last["because"]) == ("fitted again", "a day it had learned was corrected") and "continues" not in last
    assert ctx.registry.model(last["version"]).inner.members[0].model.booster_.num_trees() == 10
    few = lightgbm_in_use("few", until=31, leaf=20)
    assert {d["because"] for _, _, d in happened(few, "train")[1:]} == {"the new days gave too few trees"}


def test_the_trees_come_from_the_table_of_2017():
    scores = pd.read_csv(ROOT / "reports/thesis_study/exploratory/updates/scores.csv").query("year == 2017").set_index("option")["raw_pinball"]
    for name in ("ops_zenodo_finetune2019",):
        chosen = yaml.safe_load((ROOT / f"configs/public/{name}.yaml").read_text())
        assert scores.idxmin() == f"finetune_{chosen['policy']['finetune']['lightgbm']}" and len(scores) == 3
        assert "LightGBM được tinh chỉnh" in records.changes_when(chosen) and "học lại từ đầu" in records.changes_when(chosen)
        assert "lightgbm is fine-tuned" in notes._check(chosen["policy"], "bags")
