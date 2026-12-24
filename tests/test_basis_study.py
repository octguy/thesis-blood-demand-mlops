"""The basis runner: what each option may see, the keep or change rules, and every stage on synthetic data."""

import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_basis_study as basis  # noqa: E402

thresholds, study = basis.thresholds, basis.study
CFG, RULES, BASIS = (yaml.safe_load(p.read_text(encoding="utf-8")) for p in (study.CONFIG, thresholds.CONFIG, basis.CONFIG))
Q = CFG["quantiles"]
BOOT = {"block_days": 14, "sensitivity_block_days": [7, 28], "draws": 200, "seed": 42}
DAYS = pd.date_range("2017-01-01", periods=364)


def demand_file(path, days=1096 + 40, change=None):
    """A file laid out like the real one, whose names of weekdays are one day off. Rows of 2019 cannot be read as numbers."""
    rng, dates = np.random.default_rng(0), pd.date_range("2016-01-01", periods=days)
    y = 50 + np.arange(days) / 60 + 8 * (dates.day_of_week < 5) + rng.normal(0, 5, days)
    raw = pd.DataFrame({"D1": np.round(y / 4), "D2": np.round(3 * y / 4), "MaxTemp": rng.normal(25, 5, days), "MinTemp": rng.normal(15, 5, days), "rainy": rng.integers(0, 2, days)}).astype(object)
    for i, name in enumerate(basis.sources.WEEKDAYS):
        raw[name] = (dates.day_of_week == (i - 1) % 7).astype(int)
    for i, name in enumerate(basis.sources.MONTHS):
        raw[name] = (dates.month == i + 1).astype(int)
    for year in (2016, 2017, 2018, 2019):
        raw[f"Y{year}"] = (dates.year == year).astype(int)
    if change:
        raw.loc[dates >= change, "D2"] = 900
    raw.loc[dates >= "2019-01-01", "D2"] = "2019 was read"
    raw.to_csv(path, index=False)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "DATA", tmp_path / "d.csv")
    demand_file(study.DATA)


def context(raw=None, **changed):
    return basis.Context(None, None, CFG, {**BASIS, **changed}, RULES, {}, raw or {})


ALL = [(n, o) for n, v in BASIS["foundation"].items() for o in v["options"]]


# --- inputs ---------------------------------------------------------------------------------------------------------
def test_only_the_rows_asked_for_are_read(data):
    demand, exog = basis.load_raw(CFG, "2017-12-31")
    assert len(demand) == len(exog) == 731 and demand.index[-1] == pd.Timestamp("2017-12-31")
    with pytest.raises(ValueError, match="after 2018-12-31"):
        basis.load_raw(CFG, "2019-01-01")


def test_current_options_are_the_inputs_of_the_study(data):
    raw, locked = basis.load_raw(CFG, "2018-12-31"), study.load_frame(CFG)
    columns = [*CFG["predictors"]["initial"], *(c for v in CFG["predictors"]["candidates"].values() for c in v)]
    for name, rule in BASIS["foundation"].items():
        frame, anchor, own = basis.option_inputs(context(), name, rule["current"], raw)
        assert own(columns) == columns and anchor == "level_90"
        pd.testing.assert_frame_equal(frame[["y", anchor, *columns]], locked[["y", anchor, *columns]])


@pytest.mark.parametrize("name, option", ALL)
def test_inputs_of_a_day_do_not_depend_on_that_day_or_later(name, option, data):
    ctx, day = context(), pd.Timestamp("2017-06-15")
    raw = basis.load_raw(CFG, "2017-12-31")
    demand_file(study.DATA, change=day)
    after = basis.load_raw(CFG, "2017-12-31")
    columns = [*CFG["predictors"]["initial"], *(c for v in CFG["predictors"]["candidates"].values() for c in v)]
    made = []
    for source in (raw, after):
        frame, anchor, own = basis.option_inputs(ctx, name, option, source)
        made.append(frame[[*([anchor] if anchor else []), *own(columns)]])
    pd.testing.assert_frame_equal(made[0].loc[:day], made[1].loc[:day])
    assert not made[0].loc[day + pd.Timedelta(days=1) :].equals(made[1].loc[day + pd.Timedelta(days=1) :])


def test_options_change_the_columns_they_name(data):
    raw, ctx = basis.load_raw(CFG, "2017-12-31"), context()
    mine = ["dev_lag_1", "dev_roll_mean_7", "dev_lag_2", "dev_lag_3", "week_before_holiday"]
    own = lambda name, option: basis.option_inputs(ctx, name, option, raw)[2](mine)  # noqa: E731
    assert own("short_lags", [2, 3, 4, 5, 6])[2:7] == [f"dev_lag_{k}" for k in (2, 3, 4, 5, 6)]
    assert own("medium_lags", [7]) == mine  # a model without the group stays without it
    assert own("recent_mean_days", "none") == ["dev_lag_1", *mine[2:]] and own("recent_mean_days", 28)[1] == "dev_roll_mean_28"
    assert own("level_window", "none")[:2] == ["lag_1", "roll_mean_7"] and basis.option_inputs(ctx, "level_window", "none", raw)[1] is None
    frame, _, columns = basis.option_inputs(ctx, "holiday_side_days", 14, raw)
    before = frame["14_days_before_holiday"]
    assert columns(mine)[-1] == before.name and before.loc["2017-01-13":"2017-01-26"].all() and not before.loc["2017-01-12"] and not before.loc["2017-01-27"]
    level = basis.option_inputs(ctx, "level_window", 28, raw)[0]["level_28"]
    assert level.loc["2017-05-01"] == pytest.approx(raw[0].loc["2017-04-03":"2017-04-30"].mean())


def test_width_seven_must_give_the_locked_columns(data, monkeypatch):
    real = basis.holiday_sides
    monkeypatch.setattr(basis, "holiday_sides", lambda cfg, frame, days: real(cfg, frame, days - 1))
    with pytest.raises(AssertionError, match="does not reproduce"):
        basis.option_inputs(context(), "holiday_side_days", 7, basis.load_raw(CFG, "2017-12-31"))


# --- rules ----------------------------------------------------------------------------------------------------------
def loss(mean, unsure=0.0):
    return pd.Series(mean + np.repeat([unsure, -unsure], 182), DAYS)


@pytest.mark.parametrize("options, chosen, verdict", [
    ({90: loss(4), 28: loss(3.9, 0.9), "none": loss(4.5)}, 90, "kept"),
    ({90: loss(4), 28: loss(4.1), "none": loss(4.1, 0.9)}, 90, "practical choice"),
    ({90: loss(4), 28: loss(3.8), 56: loss(3.7), 180: loss(3.6, 0.9)}, 56, "changed"),  # 180 is lower still, but not clearly
    ({90: loss(4), "none": loss(3.8)}, "none", "changed"),
    ({90: loss(4), 28: loss(4) * (1 + 1e-15)}, 90, "no effect"),
])
def test_keep_change_and_practical_choice(options, chosen, verdict):
    entry = basis.Comparison("x", 90, options).entry(BOOT)
    assert (entry["chosen"], entry["verdict"], entry["comparisons"]) == (chosen, verdict, len(options) - 1)
    assert {"gain", "block_7", "block_14", "block_28"} == set(entry["intervals"][str(list(options)[1])])
    words = {"kept": "clearly better than none", "practical choice": "not clearly better than none", "changed": "of the options clearly better than 90", "no effect": "cannot tell them apart"}
    assert words[verdict] in entry["reason"]


def test_a_decision_that_other_blocks_would_change_says_so():
    rng = np.random.default_rng(5)
    slow = pd.Series(np.repeat(rng.normal(0.12, 0.5, 13), 28), DAYS)
    entries = [basis.Comparison("x", 1, {1: loss(4), 2: 4 - slow * k}).entry({**BOOT, "draws": 1000}) for k in (1, -1)]
    for entry in entries:
        by_block = {b: entry["intervals"]["2"][f"block_{b}"][0] > 0 for b in (7, 14, 28)}
        assert entry["same_decision_with_blocks"] == {b: by_block[b] == by_block[14] for b in (7, 28)}
        assert ("The decision is different with blocks of" in entry["reason"]) == (not all(entry["same_decision_with_blocks"].values()))


def covered(share, unsure=0.0):
    return pd.Series(np.clip(share + np.repeat([unsure, -unsure], 182), 0, 1), DAYS)


def test_coverage_is_judged_by_its_distance_from_its_own_level():
    aims = {80: 0.8, 50: 0.5, 95: 0.95}
    made = basis.Comparison("x", 80, {80: covered(0.7), 50: covered(0.52), 95: covered(0.94)}, "coverage", aims)
    assert made.score() == pytest.approx({80: 0.1, 50: 0.02, 95: 0.01}) and made.choose(BOOT) == (95, "changed")
    assert basis.Comparison("x", 80, {80: covered(0.7), 50: covered(0.55, 0.3)}, "coverage", aims).choose(BOOT) == (80, "kept")
    # too wide by as much as the other is too narrow is not nearer
    assert basis.nearer(covered(0.7), covered(0.9), (0.8, 0.8), BOOT)["gain_low"] == 0
    assert basis.interval_quantiles(80) == Q and basis.interval_quantiles(95) == [0.025, 0.5, 0.975]


def test_starting_model_and_cadence():
    losses = {("a", 30): loss(4), ("b", 30): loss(4.1), ("a", 90): loss(4.2), ("b", 90): loss(4.1)}
    table, entry = basis.leader_by_cadence(losses, [30, 90], 30, BOOT)
    assert entry["verdict"] == "practical choice" and "b at 90 days (lower than a by 0.1000, clearly)" in entry["reason"] and entry["comparisons"] == 1
    assert table[table["leads"]]["model"].tolist() == ["a", "b"]
    losses["b", 90] = loss(4.3)
    assert basis.leader_by_cadence(losses, [30, 90], 30, BOOT)[1]["verdict"] == "no effect"


def test_alert_levels_with_the_same_false_alarm_rate():
    rng = np.random.default_rng(0)
    miss = rng.random(400_000) < 0.1
    count = np.convolve(miss, np.ones(28), "valid")
    assert basis.false_alarms(6, 28, 0.1) == pytest.approx(((count[1:] >= 6) & (count[:-1] < 6)).mean(), rel=0.05)
    assert [basis.matching_level(6, 28, w, 0.1) for w in (14, 28, 56)] == [4, 6, 9]  # a year: 2.6 at 6 of 28; 2.8 at 9 and 1.6 at 10 of 56
    assert basis.matching_level(9, 28, 56, 0.1) == 14  # 1 of 56 has the nearest rate, but it is open on nearly every day


def test_ratio_of_an_extreme_value():
    days = pd.date_range("2018-01-01", periods=4)
    demand, level = pd.Series([10.0, 25, 0, 2], days), pd.Series(10.0, days)
    table = basis.extreme_ratios(demand, level, [1.5, 2, 3, 5])
    assert table["false_alarms"].tolist() == [1, 1, 0, 0] and table["typed_zeros"].tolist() == [3] * 4 and table["typed_zeros_caught"].tolist() == [3, 2, 2, 2]
    made = basis.choose_ratio(table, 3)
    assert (made["chosen"], made["verdict"]) == (3, "kept")
    assert basis.choose_ratio(table, 5)["verdict"] == "changed"
    noisy = basis.choose_ratio(table.assign(false_alarms=[4, 3, 2, 1]), 3)
    assert noisy["chosen"] == 1.5 and "every ratio flags" in noisy["reason"]  # the only one that catches every typed zero
    assert basis.choose_ratio(table.assign(false_alarms=1, typed_zeros_caught=0), 3)["verdict"] == "practical choice"


def test_faults_are_caught_or_not():
    demand = pd.Series(50.0, pd.date_range("2018-01-01", periods=60))
    day = pd.Timestamp("2018-02-15")
    found = {f: basis.caught(basis.with_fault(demand, f, day), day, 50.0, 3) for f in basis.FAULTS}
    assert found == {"missing day": (True, True), "duplicated day": (True, True), "negative number": (True, True), "one zero too many": (False, True), "zero instead of empty": (False, True)}


def test_tolerance_must_lie_between_rounding_and_the_nearest_model():
    a = pd.DataFrame(np.full((5, 3), 50.0), columns=Q)
    first = {"a": a, "b": a + 0.01}
    second = {"a": a + 1e-11, "b": a + 0.01}
    table, entry = basis.agreement(first, second, [1e-6, 1e-8, 1e-12], 1e-8)
    assert (entry["chosen"], entry["verdict"]) == (1e-8, "kept") and table["above_rounding"].dropna().tolist() == [True, True, False]
    assert basis.agreement(first, second, [1e-6, 1e-12], 1e-12)[1]["verdict"] == "changed"
    assert basis.agreement({"a": a, "b": a}, {"a": a, "b": a}, [1e-8], 1e-8)[1]["verdict"] == "practical choice"


def test_one_day_at_a_time_gives_the_forecasts_of_the_study(data):
    raw = basis.load_raw(CFG, "2017-02-20")
    period = {"start": "2017-01-01", "end": "2017-02-20"}
    columns = ["dev_lag_1", "dev_roll_mean_7", "week_before_holiday", "exog_rainy"]
    for model in ("ridge", "xgboost"):
        job = basis.trial_job(context(), model, basis.features(CFG, raw), columns, {}, period, "t", "level_90")
        made, nightly = study.fit_trial(job)["forecasts"][Q], basis.one_day_at_a_time(CFG, raw, [job])[model]
        assert made.index.equals(nightly.index) and (made - nightly).abs().max(axis=None) < 1e-10


def test_equal_inputs_are_one_trial_and_a_changed_number_is_another(data):
    raw = basis.load_raw(CFG, "2017-12-31")
    frame, period = basis.features(CFG, raw), BASIS["choose_on"]
    job = lambda f, anchor="level_90": basis.trial_job(context(), "ridge", f, ["dev_lag_1"], {}, period, "t", anchor)  # noqa: E731
    kept = basis.inputs_version(job(frame))
    assert basis.inputs_version(job(basis.features(CFG, raw, rolling_windows=[7, 14, 28]))) == kept
    changed = frame.copy()
    changed.iloc[5, changed.columns.get_loc("dev_lag_1")] += 1e-9
    assert kept not in {basis.inputs_version(job(changed)), basis.inputs_version(job(frame.iloc[1:])), basis.inputs_version(job(frame, None))}


# --- every stage ----------------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """Synthetic data taken through steps 2 to 4 of the study for two models, and then through every stage of the basis study."""
    tmp, patch = tmp_path_factory.mktemp("basis"), pytest.MonkeyPatch()
    patch.setattr(study, "DATA", tmp / "d.csv")
    demand_file(study.DATA)
    for module, out in ((study, tmp / "out"), (thresholds, tmp / "out"), (basis, tmp / "out/basis")):
        patch.setattr(module, "OUT", out)
    (tmp / "out").mkdir()
    cfg = {**CFG, "bootstrap": BOOT, "windows": [90, 0], "development_refit_days": 90, "models": {m: CFG["models"][m] for m in ("ridge", "elasticnet")}}
    cfg["predictors"] = {**cfg["predictors"], "candidates": {k: cfg["predictors"]["candidates"][k] for k in ("weekday", "short_lags")}}
    rules = {**RULES, "bootstrap": BOOT, "shadow": {"days": [0, 14]}, "alert": {"start_from": 14, "levels": [4, 6]}, "margin": {"percent": [0, 5]}, "recheck_sensitivity": []}
    rules["injected"] = {**RULES["injected"], "always_shift_percent": [10], "live_shift_percent": [10]}
    small = copy.deepcopy(BASIS)
    for name, options in {"level_window": ["none", 90], "level_min_periods": [28, 56], "recent_mean_days": ["none", 7], "short_lags": [[2], [2, 3]], "medium_lags": [[7], [7, 14, 28]], "holiday_side_days": [3, 7], "interval_percent": [50, 80]}.items():
        small["foundation"][name]["options"] = options
    small |= {"grid_edges": {"elasticnet": {"alpha": [3], "l1_ratio": [0.1]}}, "development_refit_days": {"current": 90, "options": [90]}}
    for name, options in {"calibration_days": ["none", 56], "calibration_gamma": [0, 0.05], "monitor_days": [14, 28], "compare_days": [28, 84], "recheck_days": [14, 28]}.items():
        small["policy"][name]["options"] = options
    small["statistics"] |= {"block_days": {"current": 14, "options": [1, 14, "automatic"]}, "draws": {"current": 200, "options": [100, 200]}, "seeds": [42, 1], "origin_every_days": {"current": 7, "options": [7, 28]}, "natural_truth_days": {"current": 90, "options": [30, 90]}}
    small["checks"]["fault_day_of_month"]["options"] = [1, 15]
    columns = [*cfg["predictors"]["initial"], *cfg["predictors"]["candidates"]["short_lags"], "week_before_holiday"]
    (tmp / "out/2_selected_models.yaml").write_text(yaml.safe_dump({"study_version": "v2", "data_dvc_md5": "d", "scored_on": list(cfg["score"].values()), "starting_model": "ridge",
                                                                  "pool": {"ridge": {"columns": columns, "params": {"alpha": 300}}, "elasticnet": {"columns": columns, "params": {"alpha": 1, "l1_ratio": 0.2}}}}))
    identity = {"commit": "c", "data_dvc_md5": "d", "data_sha256": "s", "code_sha256": "x", "policy_sha256": "p", "features": {}}
    uri, frame, asked = f"sqlite:///{tmp / 'm.db'}", study.load_frame(cfg), []
    real = basis.sources.load
    with ThreadPoolExecutor(1) as pool:
        study.stage_cadence(pool, study.Book(uri, "thesis-v2-3-cadence", identity, cfg, frame), cfg, frame)
        thresholds.run_study(pool, thresholds.ThresholdBook(uri, "thesis-v2-4-thresholds", identity, cfg, frame), cfg, rules, frame)
        ctx = basis.make_context(pool, basis.BasisBook(uri, "thesis-v2-basis", identity, cfg, None), cfg, small, rules)
        patch.setattr(basis.sources, "load", lambda c: asked.append((c["nrows"], (basis.OUT / "verdicts.yaml").is_file())) or real(c))
        for stage in basis.STAGES:
            basis.run_stage(ctx, stage)
        yield ctx, asked, tmp / "out/basis"
    patch.undo()


def test_every_value_has_a_table_and_an_entry(finished):
    ctx, _, out = finished
    doc = yaml.safe_load((out / "verdicts.yaml").read_text())
    assert list(doc["values"]) == basis.names(ctx.basis) and doc["comparisons_made"] == sum(v["comparisons"] for v in doc["values"].values())
    for name, entry in doc["values"].items():
        assert (out / f"{name}.csv").is_file()
        assert {"current", "options", "chosen", "verdict", "intervals", "reason", "comparisons", "commit"} <= set(entry) and entry["verdict"] in {"kept", "changed", "practical choice", "no effect"}
    assert doc["values"]["medium_lags"]["verdict"] == "no effect" and "no model uses this group" in doc["values"]["medium_lags"]["reason"]
    assert "28 days: 2016-01-30, 56 days: 2016-02-26" in doc["values"]["level_min_periods"]["reason"]
    assert pd.read_csv(out / "origin_every_days.csv").set_index("option")["origins_per_block"].to_dict() == {7: 6, 28: 2}  # 42 days
    assert all("Model comparisons opened over all starting models:" in doc["values"][n]["reason"] for n in ("monitor_days", "compare_days", "recheck_days"))
    assert "28: 0, 84: 56" in doc["values"]["compare_days"]["reason"] and set(pd.read_csv(out / "compare_days.csv")["days_scored"]) == {365}


def test_foundation_chose_before_reading_2018(finished):
    _, asked, out = finished
    first = [rows for rows, any_verdict in asked if not any_verdict]
    assert first and max(first) == 731 and {rows for rows, _ in asked} == {731, 1096}  # never a row of 2019
    look = pd.read_csv(out / "look_2018/level_window.csv")
    assert set(look["role"]) == {"look at 2018, decides nothing"}


def test_options_share_their_first_day_and_the_days_scored(finished):
    ctx, _, out = finished
    for name in ctx.basis["foundation"]:
        table = pd.read_csv(out / f"{name}.csv")
        single = table[table["role"] == "reference"]
        assert single["trained_from"].nunique() == (2 if name == "level_min_periods" else 1) and set(single["days"]) == {365}
    runs = ctx.book.client.search_runs([ctx.book.experiment_id], "tags.kind = 'trial'", max_results=5000)
    keys = [r.data.tags["trial_key"] for r in runs]
    assert len(keys) == len(set(keys))
    assert {r.data.tags["verdict"] for r in ctx.book.client.search_runs([ctx.book.experiment_id], "tags.kind = 'decision' and tags.stage = 'basis'")} <= {"kept", "changed", "practical choice", "no effect"}


@pytest.mark.parametrize("stage", list(basis.STAGES))
def test_a_finished_stage_fits_nothing_again(finished, stage):
    ctx, _, out = finished
    files = {p: p.read_bytes() for p in out.rglob("*.*")}
    count = lambda: len(ctx.book.client.search_runs([ctx.book.experiment_id], max_results=5000))  # noqa: E731
    before, again = count(), copy.copy(ctx)

    class Nightly(basis.NoFits):  # the second way of computing in stage F is no trial and is done anew
        def submit(self, work, *args):
            return ctx.pool.submit(work, *args) if work is basis.one_day_at_a_time else super().submit(work, *args)

    again.pool, again.raw = Nightly(), {}
    basis.run_stage(again, stage)
    assert [p.name for p in out.rglob("*.*") if files.get(p) != p.read_bytes()] == [] and count() == before


def test_stages_that_fit_nothing_say_what_is_missing(finished, monkeypatch):
    ctx, _, _ = finished
    with pytest.raises(SystemExit, match="fits nothing"):
        basis.NoFits().submit(None, {"name": "x"})
    wrong = copy.copy(ctx)
    wrong.basis = {**ctx.basis, "grid_edges": {"ridge": {"alpha": [3000]}}}
    with pytest.raises(SystemExit, match="end of the range"):
        basis.edges(wrong)
    path = study.OUT / "4_selected_thresholds.yaml"
    text = path.read_text()
    path.write_text(text.replace("cadence_days: 90", "cadence_days: 30"))
    with pytest.raises(SystemExit, match="cadence_days"):
        basis.replay_inputs(ctx)
    path.write_text(text)


def test_uncommitted_code_is_refused(monkeypatch):
    monkeypatch.setattr(study, "git", lambda *_: " M tools/run_basis_study.py")
    monkeypatch.setattr(sys, "argv", ["x", "--stage", "edges", "--tracking-uri", "sqlite://"])
    with pytest.raises(SystemExit, match="Commit these"):
        basis.main()
