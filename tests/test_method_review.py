"""The review of the method: its rules on made-up tables, and its parts on three made-up years with cheap models. No real
result is made here."""

import copy
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_method_review as tool  # noqa: E402

from bloodcast.models import quantile_model_spec  # noqa: E402

basis, study, nightly, faults = tool.basis, tool.study, tool.nightly, tool.faults
REVIEW, CFG = tool.read(tool.CONFIG), tool.read(study.CONFIG)
Q, R2 = CFG["quantiles"], REVIEW["part_II"]
BOOT = {**REVIEW["bootstrap"], "draws": 200}
DAYS = {y: pd.date_range(f"{y}-01-01", f"{y}-12-31") for y in (2017, 2018)}
YEARS = {"boot": BOOT, "judge_on": 2017, "must_not_lose_on": 2018}


@pytest.fixture(autouse=True)
def recorded_data_version(monkeypatch):
    """Without the public dataset, which is not in the repository, its version is the one that the committed results name."""
    if not study.DATA.is_file():
        named = tool.read(study.OUT / "2_selected_models.yaml")["data_dvc_md5"]
        monkeypatch.setattr(study, "data_version", lambda: {"data_dvc_md5": named, "data_dvc_folder_md5": named, "data_sha256": named})


def loss(y, mean, unsure=0.0):
    """`unsure` moves the two halves of the year apart, so a small gain is not clear."""
    n = len(DAYS[y])
    return pd.Series(mean + np.where(np.arange(n) < n / 2, unsure, -unsure), DAYS[y])


# --- the four conclusions ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mean, unsure, said", [(3.5, 0, tool.BENEFIT), (4.5, 0, tool.HARM), (4.0, 0, tool.NO_DIFFERENCE), (3.99, 0.5, tool.NOT_ENOUGH), (4.0, 0.5, tool.NOT_ENOUGH)])
def test_the_four_conclusions_of_two_series(mean, unsure, said):
    assert tool.compared(loss(2017, 4.0), loss(2017, mean, unsure), BOOT)["conclusion"] == said


def test_ratios_come_from_the_sums_of_each_draw_and_a_zero_denominator_is_no_evidence():
    n = 43
    series = lambda x: pd.Series(np.asarray(x, dtype=float), range(n))  # noqa: E731
    many, few, all_ = (series(np.full(n, x)) for x in (6, 1, 7))
    made = tool.ratio_compare((many, all_), (few, all_), 8, BOOT)
    assert made["gain"] == pytest.approx(5 / 7) and made["conclusion"] == tool.BENEFIT
    assert tool.ratio_compare((few, all_), (many, all_), 8, BOOT)["conclusion"] == tool.HARM
    assert tool.ratio_compare((few, all_), (few, all_), 8, BOOT)["conclusion"] == tool.NO_DIFFERENCE
    waves = series(np.where(np.arange(n) % 20 < 10, 2, 0))
    assert tool.ratio_compare((waves, all_), (few, all_), 8, BOOT)["conclusion"] == tool.NOT_ENOUGH
    # Unequal denominators: the ratio of the sums, not the mean of the ratios.
    size = series(np.arange(1, n + 1))
    draws = tool.origin_draws(n, 8, BOOT)
    made = tool.ratio_compare((few, size), 0.0, 8, BOOT)
    assert made["gain"] == pytest.approx(n / size.sum()) and made["gain_low"] == pytest.approx(np.quantile(few.to_numpy()[draws].sum(1) / size.to_numpy()[draws].sum(1), 0.025))
    for denominators in map(series, (np.zeros(n), np.eye(1, n)[0])):  # never, or not in every draw
        assert tool.ratio_compare((few * (denominators > 0), denominators), (few, all_), 8, BOOT)["conclusion"] == tool.NOT_ENOUGH


def test_blocks_hold_consecutive_origins_and_never_two_years():
    draws = tool.origin_draws(43, 8, BOOT)
    assert draws.shape == (200, 43) and (np.diff(draws[:, :8], axis=1) == 1).all() and (tool.origin_draws(43, 8, BOOT) == draws).all()
    both = tool.pooled({y: pd.Series(float(y), DAYS[y]) for y in DAYS})
    assert len(both) == 730 and both.index.is_unique
    picks = study.contiguous_block_indices(both.index, 14, 500, np.random.default_rng(1))[:, :14]
    years = both.to_numpy()[picks]
    assert (years == years[:, :1]).all() and set(years[:, 0]) == {2017.0, 2018.0}


def test_distinct_periods():
    origins = tool.origin_days(REVIEW, 2018)
    assert len(origins) == 43 and tool.distinct(origins, 28, 28) == 6 and tool.distinct(origins[:3], 28, 28) == 1


# --- part I -----------------------------------------------------------------------------------------------------------
def by_year(first: dict, second: dict) -> dict:
    return {2017: {k: loss(2017, *v) for k, v in first.items()}, 2018: {k: loss(2018, *v) for k, v in second.items()}}


@pytest.mark.parametrize("first, second, chosen, verdict", [
    ({"a": (4,), "b": (3.5,)}, {"a": (4,), "b": (4,)}, "b", tool.REPLACED),  # equal on 2018 is not higher
    ({"a": (4,), "b": (3.5,)}, {"a": (4,), "b": (4.01,)}, "a", tool.UNSTABLE),  # clear on 2017 and pooled, higher on 2018
    ({"a": (4,), "b": (3.5,)}, {"a": (4,), "b": (3.99, 3)}, "a", tool.UNSTABLE),  # not clear when pooled
    ({"a": (4,), "b": (3.99, 0.5)}, {"a": (4,), "b": (3,)}, "a", tool.STANDS),  # better on 2018 alone counts for nothing
    ({"a": (4,), "b": (4,)}, {"a": (4,), "b": (4,)}, "a", tool.STANDS),
    ({"a": (4,), "b": (3.4,), "c": (3.5,), "d": (3.5,)}, {"a": (4,), "b": (4.1,), "c": (3.9,), "d": (3.9,)}, "c", tool.REPLACED),  # b has the lowest pooled pinball and does not qualify; c and d tie
])
def test_an_option_replaces_the_current_one_only_with_all_three(first, second, chosen, verdict):
    table, made = tool.stands("a", by_year(first, second), **YEARS)
    assert (made["chosen"], made["verdict"]) == (chosen, verdict) and made["deciding_comparisons"] == 2 * (len(first) - 1) and len(table) == len(first)


def test_a_level_that_opened_no_comparison_may_not_replace():
    data = by_year({7: (4,), 4: (3.5,)}, {7: (4,), 4: (3.5,)})
    assert tool.stands(7, data, **YEARS, allowed=[7])[1]["verdict"] == tool.UNSTABLE
    assert tool.stands(7, data, **YEARS, allowed=[4])[1]["chosen"] == 4


# --- part II ----------------------------------------------------------------------------------------------------------
SHARE, FALSE = "share blocked against ordinary refits", "false blocks against the accepted share"


def found(**changed):
    """Every gate passes on both groups, unless `G1_model_pinball` and the like say otherwise."""
    short = {"model": tool.MODEL, "data": tool.DATA, "normal": tool.NORMAL}
    good = {(g, group, what): said for g in ("G1", "G2", "G3") for group, what, said in [
        *((x, "pinball", tool.BENEFIT) for x in (tool.MODEL, tool.DATA)), *((x, SHARE, tool.MORE_OFTEN) for x in (tool.MODEL, tool.DATA)), (tool.NORMAL, "pinball", tool.NOT_ENOUGH), (tool.NORMAL, FALSE, tool.NOT_ENOUGH)]}
    for key, said in changed.items():
        g, group, what = key.split("_")
        for gate in ("G1", "G2", "G3") if g == "all" else (g,):
            good[gate, short[group], {"pinball": "pinball", "share": SHARE, "false": FALSE}[what]] = said
    return good


@pytest.mark.parametrize("changed, chosen", [
    ({}, "G2"),
    ({"G2_data_pinball": tool.NOT_ENOUGH}, "G1"),  # passes in fewer groups
    ({"G2_data_pinball": tool.NOT_ENOUGH, "G1_model_share": tool.NOT_ENOUGH}, "G3"),
    ({"all_data_pinball": tool.NO_DIFFERENCE}, "G2"),  # one group is enough
    ({"G2_model_pinball": tool.HARM}, "G1"), ({"G2_normal_pinball": tool.HARM}, "G1"), ({"G2_normal_false": tool.MORE_OFTEN}, "G1"), ({"G2_normal_false": tool.LESS_OFTEN}, "G2"),
    ({"all_data_pinball": tool.HARM}, "G0"),  # passes on models, clearly worse on data
    ({"all_model_share": tool.NOT_ENOUGH, "all_data_share": tool.LESS_OFTEN}, "G0"),  # a gate that stops at random never passes
    ({"all_model_pinball": tool.NO_DIFFERENCE, "all_data_pinball": tool.NOT_ENOUGH}, "G0"),
    ({"G2_model_pinball": tool.NOT_ENOUGH, "G2_data_pinball": tool.NOT_ENOUGH, "G1_data_pinball": tool.NOT_ENOUGH, "G3_data_pinball": tool.NOT_ENOUGH}, "G1"),
])
def test_the_choice_of_a_gate(changed, chosen):
    assert tool.choose_gate(found(**changed), R2["least_work_first"])["chosen"] == chosen


def made_up_trials():
    """43 origins, two models. A broken copy loses 9 against 4, and is far from the old copy; its test copy is bad too."""
    rng, rows = np.random.default_rng(0), []
    for n, T in enumerate(tool.origin_days(REVIEW, 2018)):
        for m in "ab":
            for group, defect, far, new in ((tool.NORMAL, "none", 1, 4.2), (tool.MODEL, "shift", 5, 9.0), (tool.DATA, "x2", 1, 4.2), (tool.LIVE, "late", 1, 7.0)):
                noise, luck = rng.uniform(0, 0.1), rng.normal(0, 0.05)
                rows.append({"year": 2018, "origin": str(T.date()), "model": m, "group": group, "defect": defect, "invalid": False, "stopped_on": "", "G2": far + noise, "G1": far - 1 + noise, "test_pinball": 9.0, "issued_pinball": 9.0,
                             "new_loss": new + luck, "old_loss": 4.2, "new_long_loss": new if n < 36 else np.nan, "old_long_loss": 4.2 if n < 36 else np.nan})
    return pd.DataFrame(rows)


def test_from_trials_to_a_gate():
    trials = made_up_trials()
    tolerance = tool.gate_tolerance(trials, 95)
    ordinary = trials.loc[trials["group"] == tool.NORMAL, "G2"].sort_values().to_numpy()
    place = 0.95 * (len(ordinary) - 1)
    assert tolerance["G2"] == pytest.approx(ordinary[int(place)] + (place % 1) * (ordinary[int(place) + 1] - ordinary[int(place)]))
    made = tool.decided(trials, tolerance)
    used = made[(made["gate"] == "G2") & (made["group"] == tool.MODEL)]
    assert used["blocked"].all() and (used["loss"] == 4.2).all() and not made.loc[made["gate"] == "G0", "blocked"].any()
    table = tool.gate_evidence(made, R2, BOOT)
    said = table.set_index(["gate", "group", "what"])["conclusion"]
    assert said["G2", tool.MODEL, "pinball"] == tool.BENEFIT and said["G2", tool.MODEL, SHARE] == tool.MORE_OFTEN
    assert said["G1", tool.LIVE, "pinball"] in (tool.NO_DIFFERENCE, tool.NOT_ENOUGH, tool.BENEFIT)  # reported, not asked
    made = tool.choose_gate(said.to_dict(), R2["least_work_first"])
    assert made["chosen"] == "G2" and made["gates"]["G2"]["passes_in"] == [tool.MODEL]


def test_a_gate_stops_only_strictly_above_and_keeps_the_condition_of_g0():
    limit = {"G1": 1.0, "G2": 2.0}
    real, sizes = tool.blocks, {"test_pinball": 4.0, "issued_pinball": 3.0}
    blocks = lambda gate, invalid, m, limit: real(gate, invalid, {**m, **sizes}, limit)  # noqa: E731
    assert not blocks("G3", False, {"G1": 1.0, "G2": 2.0}, limit) and blocks("G2", False, {"G1": 0, "G2": 2.001}, limit) and not blocks("G1", False, {"G1": 0, "G2": 9}, limit)
    assert blocks("G3", False, {"G1": 1.1, "G2": 0}, limit) and blocks("G3", False, {"G1": 0, "G2": 9}, limit) and not blocks("G0", False, {"G1": 9, "G2": 9}, limit)
    assert all(blocks(g, True, {"G1": 0, "G2": 0}, limit) for g in tool.GATES)
    with pytest.raises(SystemExit, match="change 40"):
        tool.gate_tolerance(made_up_trials().assign(invalid=True), 95)


# --- part IIIa --------------------------------------------------------------------------------------------------------
def test_rises_are_taken_largest_first_and_apart():
    y = pd.Series(100.0, pd.date_range("2017-01-01", periods=400))
    y.iloc[100:128], y.iloc[230:258] = 160, 130
    made = tool.rises(y, 28, 56, 10)
    assert made.index.tolist() == [y.index[100], y.index[230]] and made.tolist() == pytest.approx([1.6, 1.3])
    assert len(tool.rises(y, 28, 56, 40)) == 1 and tool.changes(y, 28).size == 400 - 55
    y.iloc[110] = np.nan  # no boundary uses a day without a number
    assert not any(abs((d - y.index[110]).days) < 28 for d in tool.changes(y, 28).index)
    y = pd.Series(0.0, pd.date_range("2017-01-01", periods=80))
    y.iloc[40:] = 5
    assert np.isfinite(tool.changes(y, 28)).all()  # a mean of 0 before gives no ratio


def test_the_locked_table_of_rises_is_what_the_demand_gives():
    """Demand only, and printed in the locked document before."""
    if not study.DATA.is_file():
        pytest.skip("the public data is not here")
    r = REVIEW["part_IIIa"]
    demand = study.load_frame(CFG)["y"].loc[r["first_day"] : r["last_day"]]
    made = tool.rises(demand, r["window_days"], r["apart_days"], r["least_rise_percent"])
    assert {str(d.date()): round(100 * (v - 1), 1) for d, v in made.items()} == {"2017-02-24": 38.9, "2017-07-05": 13.1, "2017-11-08": 18.5, "2018-01-05": 25.5, "2018-03-15": 53.8, "2018-05-16": 12.3, "2018-11-30": 28.5}


def test_the_rises_never_give_a_clear_conclusion():
    assert {tool.rise_conclusion(x) for x in (True, False)} == {tool.NO_DIFFERENCE, tool.NOT_ENOUGH}


# --- part IV ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("changed, passes", [({}, True), ({faults.ZERO: faults.MIXED}, True), ({faults.ZERO: faults.MORE}, False), ({faults.ZERO: faults.NOT_ENOUGH}, False), ({faults.ZERO: None}, False)])
def test_the_checks_pass_by_change_33(changed, passes):
    said = {**dict.fromkeys(faults.FAULTS, faults.SAME), faults.MISSING: faults.LESS, **changed}
    assert tool.judge_checks({k: v for k, v in said.items() if v})["passes"] == passes
    assert not tool.judge_checks(dict.fromkeys(faults.FAULTS, faults.SAME))["passes"] and not tool.judge_checks({})["passes"]


UP, DOWN = {2017: {"gain": 0.1}, 2018: {"gain": 0.2}}, {2017: {"gain": 0.1}, 2018: {"gain": -0.2}}


@pytest.mark.parametrize("said, years, passes", [(tool.BENEFIT, UP, True), (tool.BENEFIT, DOWN, False), (tool.NOT_ENOUGH, UP, False), (tool.HARM, UP, False), (tool.NO_DIFFERENCE, UP, False)])
def test_adjustment_and_refits_need_a_clear_gain_in_the_same_direction(said, years, passes):
    assert tool.judge_refits({"conclusion": said}, years)["passes"] == passes
    for pinball in (tool.BENEFIT, tool.NOT_ENOUGH, tool.NO_DIFFERENCE):
        assert tool.judge_adjustment({"conclusion": said}, years, pinball)["passes"] == passes
    assert not tool.judge_adjustment({"conclusion": said}, years, tool.HARM)["passes"]


@pytest.mark.parametrize("passing, chosen, unseen", [((), "S0", 0), (("S1",), "S1", 0), (("S2",), "S2", 1), (("S1", "S3"), "S3", 1), (("S3",), "S3", 2)])
def test_the_highest_rung_that_passes_is_recommended(passing, chosen, unseen):
    judged = {k: {"passes": k in passing} for k in ("S1", "S2", "S3")} | {"S4": tool.judge_switching()}
    made = tool.recommend(judged)
    assert made["chosen"] == chosen and len(made["kept_without_seen_benefit"]) == unseen


def test_switching_models_can_never_pass_without_iii_b():
    assert not tool.judge_switching()["passes"] and tool.judge_switching()["conclusion"] == tool.NOT_ENOUGH
    assert "approved" not in Path(tool.__file__).read_text(encoding="utf-8")


# --- the parts on made-up years ---------------------------------------------------------------------------------------
STUDY = {"commit": "c", "data_dvc_md5": "d", "policy_sha256": "p", "model_order": ["ridge", "lasso"]}


def work(*args, study=STUDY):
    w = tool.Work(*args)
    w.study, w.start = dict(study), {"folder": "a", "reason": None, "earlier_folders": []}
    return w


class Book:
    """Notes what would be logged."""

    def of(self, year):
        return self

    def __init__(self):
        self.names, self.files, self.lost = [], {}, []

    def replayed(self, name, test, settings, metrics, files):
        self.names.append(name)
        self.files[test] = files
        return "run"

    def decided(self, name, result, table):
        self.names.append(name)

    def failed(self, name, test, settings, why):
        if name not in self.lost:
            self.lost.append(name)


def specs():
    columns = ["dev_lag_1", "dev_roll_mean_7", *(f"weekday_{d}" for d in ("Monday", "Tuesday", "Saturday"))]
    ridge = lambda n, alpha: study.model_spec(n, {"kind": "ridge_resq", "lookback_days": None, "target_anchor": "level_90", "params": {"alpha": alpha}}, columns, Q)  # noqa: E731
    other = quantile_model_spec({"name": "weekly", "kind": "residual_quantile", "base": "seasonal_naive", "lookback_days": None}, Q)
    return {"quantile_regression": ridge("quantile_regression", 1.0), "strong": ridge("strong", 1e5), "weekly": other}


def made_up(change=None):
    days, rng = pd.date_range("2016-01-01", "2018-12-31"), np.random.default_rng(3)
    y = pd.Series(60 + 12 * np.sin(np.arange(len(days)) / 50) + 9 * (days.day_of_week < 5) + rng.normal(0, 8, len(days)), days).round().clip(lower=5)
    y.loc["2018-05-01":"2018-06-30"] += 40
    if change:
        y.loc[change:] = 7 + 3 * rng.integers(1, 30, len(y.loc[change:]))
    weather = pd.DataFrame({c: 10.0 for c in CFG["features"]["exogenous"]}, days)
    i = tool.Inputs({**CFG, "holidays": tool.read(study.HOLIDAYS)["holidays"]}, REVIEW_SMALL, specs(), None, y, weather, 5)
    i.frame = i.features(y)
    return i


REVIEW_SMALL = copy.deepcopy(REVIEW)
REVIEW_SMALL["bootstrap"]["draws"] = 200
REVIEW_SMALL["part_I"]["cadences"] = [30, 90]
REVIEW_SMALL["part_IIIa"]["shuffles"] = 20
REVIEW_SMALL["origins"].update(every_days=21, per_year=15)
REVIEW_SMALL["part_II"]["long_origins"] = 12


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture(scope="module")
def inputs():
    return made_up()


def test_parts_i_to_iiia_run_go_on_after_a_stop_and_refuse_changed_results(inputs, tmp_path, monkeypatch):
    whole, stopped = (work(tmp_path / n, inputs, Book(), 1) for n in ("whole", "stopped"))
    with pytest.raises(SystemExit, match="run --part I first"):
        tool.run_part(whole, "II")
    for part in ("I", "II", "IIIa"):
        tool.run_part(whole, part)
    first, second = (tool.read(tmp_path / "whole" / p / "result.yaml") for p in ("I", "II"))
    assert first["study"] == STUDY and first["cadence_days"] in (30, 90) and second["gate"]["chosen"] in tool.GATES and second["gate"]["distinct_periods"] == 5
    assert {"1_starting_model.csv", "2_cadence.csv", "3_alert_level.csv", "result.yaml", "seal.json"} <= {p.name for p in (tmp_path / "whole" / "I").iterdir()}
    assert "II gate_evidence" in whole.book.names and "refits of 2017" in whole.book.names

    # The same study, stopped in the middle of each part.
    calls = {"forecast": 0, "origin_trials": 0, "around": 0}
    for (home, name), limit in {(nightly, "forecast"): 9, (tool, "origin_trials"): 20, (tool, "around"): 2}.items():
        real = getattr(home, name)

        def once(*a, real=real, name=name, limit=limit, **k):
            calls[name] += 1
            if calls[name] == limit:
                raise RuntimeError("the machine went down")
            return real(*a, **k)

        monkeypatch.setattr(home, name, once)
    for part in ("I", "II", "IIIa"):
        with pytest.raises(RuntimeError, match="went down"):
            tool.run_part(stopped, part)
        assert not (tmp_path / "stopped" / part / nightly.SEAL).exists()
        tool.run_part(stopped, part)
    assert calls["origin_trials"] == 31  # 30 origins, and the one that was stopped again
    assert files(tmp_path / "stopped") == files(tmp_path / "whole")

    monkeypatch.setattr(tool, "part_i", lambda *a: pytest.fail("a finished part was run again"))
    tool.run_part(whole, "I")
    (tmp_path / "whole" / "II" / "decisions.csv").write_text("x")
    with pytest.raises(SystemExit, match="Part II .*changed: 1"):
        tool.run_part(whole, "IV")
    (tmp_path / "stopped" / "I" / "result.yaml").write_text(yaml.safe_dump({**first, "cadence_days": 1}, sort_keys=False))
    tool.seal(tmp_path / "stopped" / "I")
    with pytest.raises(SystemExit, match="another result of part I"):
        tool.run_part(stopped, "IV")


@pytest.mark.parametrize("cadence", [90, 7])
def test_nothing_decided_for_an_origin_uses_its_day_or_a_later_one(inputs, cadence):
    T = pd.Timestamp("2018-06-04")
    other = made_up(change=T)
    a, b = (tool.origin_trials(i, 2018, T, cadence, True) for i in (inputs, other))
    before = ["model", "group", "defect", "invalid", "stopped_on", "G1", "G2"]
    pd.testing.assert_frame_equal(a[before], b[before])
    assert not np.allclose(a["new_loss"], b["new_loss"])  # which days after it do change
    # The day before is known, and is used.
    c = tool.origin_trials(made_up(change=T - tool.ONE_DAY), 2018, T, cadence, True)
    assert not np.allclose(a["G1"], c["G1"])


def test_the_copies_learn_up_to_the_days_of_the_protocol(inputs, monkeypatch):
    T, learned, real = pd.Timestamp("2018-06-04"), [], tool.make_model

    def spy(spec):
        model = real(spec)
        fit = model.fit
        model.fit = lambda train: (learned.append((T - train.index.max()).days), fit(train))[1]
        return model

    monkeypatch.setattr(tool, "make_model", spy)
    tool.origin_trials(inputs, 2018, T, 90, False)
    assert learned == [91, 1, 29] * 3  # 90 days earlier, up to T-1, up to T-29
    learned.clear()
    window = pd.date_range(T - pd.Timedelta(days=28), T - tool.ONE_DAY)
    _, issued = tool.old_as_issued(inputs.specs["weekly"], inputs.frame, T, window, 7, Q)
    assert sorted(learned) == [8, 15, 22, 29] and issued.index.equals(window)


def test_forecasts_and_replays_before_a_day_do_not_change_with_it(inputs, tmp_path):
    T, year = pd.Timestamp("2018-06-04"), 2018
    shown = []
    for n, i in enumerate((inputs, made_up(change=T))):
        w = work(tmp_path / str(n), i, Book(), 1)
        gate = {"chosen": "G3", "tolerance": {"G1": 0.0, "G2": 0.0}}
        for g in (None, gate):
            pool = tool.pool_of(w, year, 30, g)
            table, events = tool.policy.replay({m: f[Q] for m, f in pool.items()}, pool["weekly"]["y_true"], "weekly", tool.settings(REVIEW_SMALL, 5), "2018-01-01")
            shown.append((table.loc[:T].drop(columns="y_true"), [e for e in events if e["date"] <= T]))
    for (a, x), (b, z) in ((shown[0], shown[2]), (shown[1], shown[3])):
        pd.testing.assert_frame_equal(a, b)
        assert x == z
    assert any(e["event"] == "comparison" for e in shown[0][1])


def test_wrong_numbers_pass_the_nightly_check_first(inputs):
    T = pd.Timestamp("2018-06-04")
    y, stopped = tool.spoiled(inputs, T, 2)
    days = pd.date_range(T - pd.Timedelta(days=28), T - tool.ONE_DAY)
    assert not stopped and (y[days] == 2 * inputs.demand[days]).all() and y.drop(days).equals(inputs.demand.drop(days))
    high = copy.copy(inputs)
    high.demand = inputs.demand.copy()
    high.demand[days[3]] = 3 * high.demand[days[0] - pd.Timedelta(days=90) : days[0]].mean()
    y, stopped = tool.spoiled(high, T, 2)  # twice that is above five times the usual level
    assert stopped == [days[3]] and y[days[3]] == high.demand[days[3]]


def test_the_gate_keeps_the_last_accepted_copy_until_the_next_refit(inputs):
    spec, frame, year = inputs.specs["quantile_regression"], inputs.frame, REVIEW["years"][2018]["period"]
    warm = nightly.rolling_origin_quantiles(frame, spec, "2017-09-11", 60, "2017-12-31")
    run = lambda gate, limit, cadence=60: tool.gated_calendar(spec, frame, warm, year, cadence, gate, {"G1": limit, "G2": limit}, 28, Q)  # noqa: E731
    free, log = run("G3", np.inf)
    pd.testing.assert_frame_equal(free, nightly.rolling_origin_quantiles(frame, spec, year["start"], 60, year["end"]), check_freq=False, check_names=False)
    assert len(log) == 6 and not log["blocked"].any()
    shut, log = run("G2", -1)
    pd.testing.assert_frame_equal(shut, nightly.rolling_origin_quantiles(frame, spec, year["start"], 10_000, year["end"]), check_freq=False, check_names=False)
    assert log["blocked"].all() and log["G2"].iloc[-1] > 0


def test_the_ladder_adds_one_part_at_a_time(inputs, tmp_path):
    w = work(tmp_path, inputs, Book(), 1)
    chosen = {"starting_model": "quantile_regression", "cadence_days": 30, "alert_level": 4}
    shown = tool.ladder(w, chosen, {"chosen": "G0", "tolerance": {}})
    for rungs in shown.values():
        s0, s1, s2, s3, s4 = (rungs[k] for k in tool.RUNGS)
        pd.testing.assert_frame_equal(s0, s1)
        assert s2[tool.policy.RAW].equals(s1[tool.policy.RAW]) and not s2[tool.policy.SERVED].equals(s1[tool.policy.SERVED])
        assert not s3[tool.policy.RAW].equals(s2[tool.policy.RAW]) and not s3["alert_open"].any() and s4["alert_open"].any()
    table, said = tool.rung_evidence(shown, REVIEW_SMALL, Q)
    assert len(table) == 4 * 2 * 3 and all(said["S1", what, when]["conclusion"] == tool.NO_DIFFERENCE for what in ("pinball", "coverage") for when in (2017, 2018, "both"))
    pooled = table[(table["rung"] == "S2") & (table["what"] == "coverage")].set_index("years")["value"]
    assert pooled["both"] == pytest.approx((pooled[2017] + pooled[2018]) / 2)


# --- refusals ---------------------------------------------------------------------------------------------------------
def test_no_day_after_2018_is_read(tmp_path, monkeypatch):
    """The file goes on to 2019. With its later rows spoiled every input is the same."""
    if not study.DATA.is_file():
        pytest.skip("the public data is not here")
    lines = study.DATA.read_bytes().splitlines(keepends=True)
    assert len(lines) > study.LAST_ROW + 1
    copy_ = tmp_path / study.DATA.name
    copy_.write_bytes(b"".join(lines[: study.LAST_ROW + 1]) + b"this is not a row\n" * 300)
    review = tool.read(tool.CONFIG)
    identity = study.data_version()
    clean, s = tool.load_inputs(review, identity)
    monkeypatch.setattr(study, "DATA", copy_)
    spoiled, _ = tool.load_inputs(review, identity)
    assert clean.frame.equals(spoiled.frame) and clean.demand.equals(spoiled.demand) and clean.weather.equals(spoiled.weather)
    assert max(clean.frame.index.max(), clean.demand.index.max(), clean.weather.index.max()) == pd.Timestamp("2018-12-31") == pd.Timestamp(s["end"])


def test_the_values_in_use_must_be_the_chosen_ones():
    s = nightly.resolve(2018, tool.read(nightly.CONFIG), CFG, tool.read(nightly.THRESHOLDS), study.data_version())
    tool.check_current(REVIEW, s)
    with pytest.raises(SystemExit, match="alert_level"):
        tool.check_current({**REVIEW, "current": {**REVIEW["current"], "alert_level": 6}}, s)


@pytest.mark.parametrize("port", [15000, 15001, 5000])
def test_the_servers_of_other_work_are_refused(port, tmp_path):
    with pytest.raises(SystemExit, match="other work"):
        tool.tracking(f"http://127.0.0.1:{port}", tmp_path, "x")


def test_a_kept_file_that_was_changed_is_refused(tmp_path):
    path, table = tmp_path / "a.csv", pd.DataFrame({"x": [0.1 + 0.2, 1 / 3]})
    assert tool.kept(path, STUDY, "x", lambda: table).equals(table) and tool.kept(path, STUDY, "x", lambda: pytest.fail("made again")).equals(table)
    path.write_text("x\n1\n")
    with pytest.raises(SystemExit, match="not the file"):
        tool.kept(path, STUDY, "x", lambda: table)


def test_there_is_no_part_iii_b(monkeypatch):
    assert tool.PARTS == ("I", "II", "IIIa", "IV")
    monkeypatch.setattr(sys, "argv", ["x", "--part", "IIIb", "--output", "nowhere"])
    with pytest.raises(SystemExit):
        tool.main()


# --- findings of the outside review of 1ec0a82 ------------------------------------------------------------------------
def test_1_the_kept_copy_that_learned_wrong_numbers_is_the_one_that_is_scored(inputs):
    T, days = pd.Timestamp("2018-06-04"), 7
    made = tool.origin_trials(inputs, 2018, T, days, True)
    y, _ = tool.spoiled(inputs, T, 2)
    after = pd.date_range(T, periods=days)
    for name, spec in inputs.specs.items():
        kept = tool.fitted(spec, inputs.features(y), T - pd.Timedelta(days=days))  # it saw 21 of the 28 wrong days
        clean = tool.fitted(spec, inputs.frame, T - pd.Timedelta(days=days))
        real, right = (tool.losses_of(tool.predicted(m, inputs.frame, after, Q), inputs.demand, Q).mean() for m in (kept, clean))
        row = made[(made["model"] == name) & (made["defect"] == "x2")].iloc[0]
        assert row["old_loss"] == pytest.approx(real, abs=1e-12) and real != pytest.approx(right, abs=1e-6)
    with_long = tool.origin_trials(inputs, 2018, T, 90, True)  # the old copy of 90 days ago saw none of them
    assert with_long.groupby("model")["old_loss"].nunique().eq(1).all()


def test_2_a_result_of_another_commit_or_without_an_earlier_part_is_refused(tmp_path, inputs, monkeypatch):
    for part, function in (("I", "part_i"), ("II", "part_ii"), ("IIIa", "part_iiia")):
        monkeypatch.setattr(tool, function, lambda *a: {"chosen": "x"})
        tool.run_part(work(tmp_path, inputs, Book(), 1), part)
    for changed in ({"commit": "other"}, {"data_dvc_md5": "other"}, {"policy_sha256": "other"}):
        with pytest.raises(SystemExit, match="another commit, data, code or setting"):
            tool.run_part(work(tmp_path, inputs, Book(), 1, study={**STUDY, **changed}), "II")
    path = tmp_path / "IIIa" / "result.yaml"
    result = tool.read(path)
    del result["made_from"]["I"]  # it does not say which part I it used
    path.write_text(yaml.safe_dump(result, sort_keys=False))
    tool.seal(tmp_path / "IIIa")
    with pytest.raises(SystemExit, match="does not say"):
        tool.run_part(work(tmp_path, inputs, Book(), 1), "IV")


def test_2_a_half_done_part_of_another_commit_is_not_gone_on_with(tmp_path, inputs, monkeypatch):
    def stopped(w, home, before):
        (home / "origins.csv").write_text("x")
        raise RuntimeError("the machine went down")

    monkeypatch.setattr(tool, "part_i", stopped)
    with pytest.raises(RuntimeError):
        tool.run_part(work(tmp_path, inputs, Book(), 1), "I")
    monkeypatch.setattr(tool, "part_i", lambda *a: {"chosen": "x"})
    with pytest.raises(SystemExit, match="begun from another commit"):
        tool.run_part(work(tmp_path, inputs, Book(), 1, study={**STUDY, "commit": "other"}), "I")
    w = work(tmp_path, inputs, Book(), 1)
    w.start = {"reason": "the machine failed", "earlier_folders": ["a"]}
    assert tool.run_part(w, "I")["start"] == tool.read(tmp_path / "I" / "result.yaml")["start"] == w.start


def test_2_cached_files_belong_to_one_cadence_gate_and_tolerance(tmp_path, inputs):
    w = work(tmp_path, inputs, Book(), 1)
    gate = lambda limit: {"chosen": "G2", "tolerance": {"G1": limit, "G2": limit}}  # noqa: E731
    tool.pool_of(w, 2018, 90, gate(-1.0))
    tool.pool_of(w, 2018, 90, gate(-1.0))
    with pytest.raises(SystemExit, match="made for something else"):
        tool.pool_of(w, 2018, 90, gate(1e9))
    with pytest.raises(SystemExit, match="made for something else"):
        tool.pool_of(work(tmp_path, inputs, Book(), 1, study={**STUDY, "commit": "other"}), 2018, 90)
    T = tool.origin_days(REVIEW_SMALL, 2017)[3]
    tool.origin_file(tmp_path, inputs, STUDY, 2017, T, 90, False)
    with pytest.raises(SystemExit, match="made for something else"):
        tool.origin_file(tmp_path, inputs, STUDY, 2017, T, 30, False)


def test_2_every_start_is_in_the_ledger_and_another_folder_needs_a_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    what, a, b = {"commit": "c"}, tmp_path / "a", tmp_path / "b"
    first = tool.begin(a, what, "I", None)
    again = tool.begin(a, what, "II", None)
    assert first == again == {"folder": str(a), "reason": None, "earlier_folders": []}
    for empty in (None, "  "):
        with pytest.raises(SystemExit, match="--reason"):
            tool.begin(b, what, "I", empty)
    assert not b.exists()
    assert tool.begin(b, what, "I", "the machine failed") == {"folder": str(b), "reason": "the machine failed", "earlier_folders": [str(a)]}
    assert tool.begin(b, what, "II", None)["reason"] == "the machine failed"  # kept for the results of later parts
    tool.begin(tmp_path / "k", what, tool.KNOWN, None)  # repeats known results, so it is noted and needs no reason
    starts = [r for r in nightly.ledger_lines() if r["event"] == "start"]
    assert [(r["folder"], r["part"]) for r in starts] == [(str(a), "I"), (str(a), "II"), (str(b), "I"), (str(b), "II"), (str(tmp_path / "k"), "known")]


def test_2_a_finished_part_that_is_gone_stops_the_folder(tmp_path, monkeypatch, inputs):
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(tool, "part_i", lambda *a: {"chosen": "x"})
    out = tmp_path / "a"
    tool.begin(out, {"commit": "c"}, "I", None)
    w = work(out, inputs, Book(), 1)
    tool.run_part(w, "I")
    tool.finished(out, "I"), tool.finished(out, "I")
    assert len([r for r in nightly.ledger_lines() if r["event"] == "progress"]) == 1
    (out / "I" / "seal.json").unlink()
    with pytest.raises(SystemExit, match="lost a part"):
        tool.begin(out, {"commit": "c"}, "II", None)


@pytest.mark.parametrize("bad", [None, float("nan"), "", "it hild", faults.NOT_ENOUGH, True])
@pytest.mark.parametrize("fault", faults.FAULTS)
def test_3_only_the_four_verdicts_count(bad, fault):
    good = {**dict.fromkeys(faults.FAULTS, faults.LESS)}
    assert tool.judge_checks(good)["passes"]
    made = tool.judge_checks({**good, fault: bad})
    assert not made["passes"] and made["without_a_verdict"] == [fault]


def fault_tables(folder, verdicts=None, controls=None):
    folder.mkdir(exist_ok=True)
    every = [*faults.FAULTS, faults.OUTAGE]
    main = pd.DataFrame({"policy": "S1", "fault": every, "verdict": faults.LESS})
    more = pd.DataFrame([{"policy": "S1", "fault": f, "scenario": s, "check": c, "check_of_S0": of, "verdict": faults.SAME} for s, c, of in faults.SITUATIONS for f in every])
    (verdicts(main) if verdicts else main).to_csv(folder / "verdicts.csv", index=False)
    (controls(more) if controls else more).to_csv(folder / "controls.csv", index=False)
    return folder


def test_3_fault_tables_without_their_rows_are_an_error(tmp_path):
    said, late, outage = tool.fault_verdicts(fault_tables(tmp_path / "a"))
    assert set(said) == set(faults.FAULTS) and len(late) == 3 and outage == faults.LESS
    said, _, _ = tool.fault_verdicts(fault_tables(tmp_path / "a", verdicts=lambda t: t.assign(verdict=t["verdict"].where(t["fault"] != faults.ZERO))))
    assert not tool.judge_checks(said)["passes"]
    for cut in (lambda t: t.iloc[:0], lambda t: t[t["check"] != faults.NEXT_MONDAY], lambda t: t.iloc[1:], lambda t: pd.concat([t, t.iloc[:1]])):
        with pytest.raises(SystemExit, match="controls.csv"):
            tool.fault_verdicts(fault_tables(tmp_path / "a", controls=cut))
    with pytest.raises(SystemExit, match="verdicts.csv"):
        tool.fault_verdicts(fault_tables(tmp_path / "a", verdicts=lambda t: pd.concat([t, t.iloc[:1]])))


def review_book(tmp_path, monkeypatch):
    import mlflow

    old = mlflow.get_tracking_uri()
    tool.tracking(None, tmp_path, "t")
    book = tool.ReviewBook(f"sqlite:///{tmp_path / 'mlflow.db'}", "t", STUDY, CFG, pd.DataFrame())
    return book, lambda: mlflow.set_tracking_uri(old)


def test_4_each_year_and_test_has_its_own_run(tmp_path, monkeypatch):
    book, back = review_book(tmp_path, monkeypatch)
    try:
        call = lambda b, name, test: b.replayed(name, test, {"starting_model": "m"}, {"x": 1}, {})  # noqa: E731
        runs = [call(book.of(2017), "m", "alert"), call(book.of(2018), "m", "alert"), call(book.of(2018), "m", "other")]
        assert len(set(runs)) == 3 and call(book.of(2017), "m", "alert") == runs[0]
        assert [book.client.get_run(r).data.params["year"] for r in runs] == ["2017", "2018", "2018"]
    finally:
        back()


@pytest.mark.parametrize("gate, notes", [("G0", 0), ("G2", 2)])
def test_4_and_8_part_iv_logs_its_tables_and_carries_the_notes_of_a_gate(tmp_path, inputs, monkeypatch, gate, notes):
    def faults_were_run(function, home, *_):
        assert function is tool.fault_part
        fault_tables(home / "faults")
        for name in ("cases", "wrong_days", "summary"):
            (home / "faults" / f"{name}.csv").write_text(name)
        (home / "differences.csv").write_text("none")

    monkeypatch.setattr(tool, "alone", faults_were_run)
    w = work(tmp_path, inputs, Book(), 1)
    w.loop, w.identity = {}, {}
    (tmp_path / "IV").mkdir()
    before = {"I": {"starting_model": "quantile_regression", "cadence_days": 90, "alert_level": 4}, "II": {"gate": {"chosen": gate, "tolerance": {"G1": 1.0, "G2": 1.0}}}, "IIIa": {"pinball_over_rises_with_every_day": {}}}
    made = tool.part_iv(w, tmp_path / "IV", before)
    assert set(w.book.files["IV rungs"]) == {"rungs.csv"} and set(w.book.files["IV loop"]) == {"differences.csv"}
    assert set(w.book.files["IV faults"]) == {f"{n}.csv" for n in ("cases", "wrong_days", "summary", "verdicts", "controls")}
    assert len(made["notes"]) == notes and made["rungs"]["S1"]["passes"] and made["chosen"] != "S4"


def test_5_the_90_day_measure_holds_one_copy_for_90_days(inputs):
    T, spec = pd.Timestamp("2018-06-04"), inputs.specs["weekly"]
    row = tool.origin_trials(inputs, 2018, T, 7, False).set_index("model").loc["weekly"]
    for column, before in (("new", T), ("old", T - pd.Timedelta(days=7))):
        f = tool.predicted(tool.fitted(spec, inputs.frame, before), inputs.frame, pd.date_range(T, periods=90), Q)
        losses = tool.losses_of(f, inputs.demand, Q)
        assert row[f"{column}_long_loss"] == pytest.approx(losses.mean()) and row[f"{column}_loss"] == pytest.approx(losses.iloc[:7].mean())


def test_6_equal_shares_are_no_difference_and_other_origins_are_refused():
    nothing, seven, many = (pd.Series(float(x), range(43)) for x in (0, 7, 77))
    assert tool.ratio_compare((nothing, many), (nothing, seven), 8, BOOT)["conclusion"] == tool.NO_DIFFERENCE
    assert tool.ratio_compare((nothing + 11, many), (nothing + 1, seven), 8, BOOT)["conclusion"] == tool.NO_DIFFERENCE
    late = seven.set_axis(range(1, 44))
    with pytest.raises(ValueError, match="same origins"):
        tool.ratio_compare((seven, seven), (late, late), 8, BOOT)


def test_6_other_forecasts_with_the_same_pinball_are_a_difference():
    days = pd.date_range("2018-03-01", periods=10)
    table = lambda low: pd.DataFrame({"served_lower": low, "served_median": 50.0, "served_upper": high, "y_true": 50.0, "alert_open": False}, days) if (high := 100 - low) else None  # noqa: E731
    one, other = table(40.0), table(40.0)
    other["served_lower"], other["served_upper"] = 35.0, 55.0  # 5 more below, 5 less above: the same loss
    made = tool.around(days[0], 10, one, other, [], Q)
    assert made["pinball_b"] == pytest.approx(made["pinball_c"]) and not made["same_forecasts"]
    assert tool.around(days[0], 10, one, one.copy(), [], Q)["same_forecasts"]


def test_7_a_g1_that_is_only_rounding_does_not_block():
    m = {"G1": 4 * (1 + 1e-14) - 4, "G2": 0.0, "test_pinball": 4.0, "issued_pinball": 4.0}
    assert m["G1"] > 0 and not tool.blocks("G1", False, m, {"G1": 0.0, "G2": 0.0})
    assert tool.blocks("G1", False, {**m, "G1": 1e-6}, {"G1": 0.0, "G2": 0.0})
    with pytest.raises(ValueError, match="G1"):
        tool.blocks("G1", False, {**m, "G1": np.nan}, {"G1": 0.0, "G2": 0.0})


def test_8_stopped_days_are_listed_once_an_origin():
    t = pd.DataFrame([{"origin": "2018-05-01", "model": m, "group": tool.DATA, "defect": "x2", "stopped_on": "2018-04-09; 2018-04-10"} for m in "abc"] + [{"origin": "2018-05-08", "model": m, "group": tool.DATA, "defect": "x2", "stopped_on": ""} for m in "abc"])
    made = tool.stopped_by_the_check(t)
    assert made[["origin", "defect", "day"]].values.tolist() == [["2018-05-01", "x2", "2018-04-09"], ["2018-05-01", "x2", "2018-04-10"]]


def test_8_the_results_say_what_the_protocol_asks_for():
    table = pd.DataFrame({"option": ["a", "b"], "rank_2017": [2, 1], "rank_2018": [1, 2]})
    said = tool.rank_statement(table, "a")
    assert "a 2 và 1" in said and "không ổn định" in said and "2017" in said and "2018" in said
    assert "không ổn định" not in tool.rank_statement(table.assign(rank_2018=[2, 1]), "a")
    assert tool.gate_notes({"chosen": "G0"}) == []
    notes = " ".join(tool.gate_notes({"chosen": "G2"}))
    assert "hai cấu hình" in notes and "G2" in notes and "tạm" in notes and "vòng lặp" in notes
    silent = " ".join(tool.silent_levels([4, 8], [8]))
    assert "8" in silent and "chưa từng mở" in silent and "không có cảnh báo" in silent
    assert "thiếu dữ liệu" in tool.judge_switching()["why"]


def test_9_the_docstrings_do_not_claim_that_later_rows_are_never_touched():
    words = (tool.__doc__ + tool.load_inputs.__doc__).replace("\n", " ")
    assert "nothing later exists" not in words and "no row after 2018" not in words and "hash" in words


def test_a_model_that_cannot_run_in_the_warm_up_is_named(inputs, tmp_path, monkeypatch):
    real = nightly.forecast
    monkeypatch.setattr(nightly, "forecast", lambda out, name, *a: (_ for _ in ()).throw(ValueError("too few rows")) if "weekly" in name else real(out, name, *a))
    with pytest.raises(SystemExit, match="weekly.*2017.*warm_up.*too few rows"):
        tool.forecasts(work(tmp_path, inputs, Book(), 1), [(2017, m, 90, "warm_up") for m in inputs.specs])


# --- the recheck of 276e5a4 -------------------------------------------------------------------------------------------
def carry(source, target):
    """A table with its checksum, as somebody would copy it from another cache."""
    for suffix in (".csv", ".sha256"):
        shutil.copy(source.with_suffix(suffix), target.with_suffix(suffix))


def test_recheck_1_a_table_of_another_cache_is_refused_with_its_checksum(tmp_path, inputs):
    T = tool.origin_days(REVIEW_SMALL, 2017)[3]
    make = lambda n: tool.origin_file(tmp_path / str(n), inputs, STUDY, 2017, T, n, False)  # noqa: E731
    make(90), make(7)
    a, b = (tmp_path / str(n) / "origins" / f"{T.date()}.csv" for n in (90, 7))
    carry(a, b)
    with pytest.raises(SystemExit, match="not the file"):
        make(7)

    w, gate = work(tmp_path, inputs, Book(), 1), {"chosen": "G2", "tolerance": {"G1": 1.0, "G2": 1.0}}
    tool.pool_of(w, 2018, 90, gate)
    kept = tmp_path / "forecasts" / "2018-weekly-every90-G2-period.csv"
    carry(kept.with_name("2018-weekly-every90-G2-decisions.csv"), kept)  # the same identity, another role
    with pytest.raises(SystemExit, match="not the file"):
        tool.pool_of(w, 2018, 90, gate)


def test_recheck_1_forecasts_of_another_cadence_are_refused_and_an_unmarked_file_is_made_again(tmp_path, inputs):
    w = work(tmp_path, inputs, Book(), 1)
    one = lambda n: tool.forecasts(w, [(2018, "strong", n, "period")])[2018, "strong", n, "period"]  # noqa: E731
    right = {n: one(n) for n in (90, 30)}
    a, b = (tmp_path / "forecasts" / f"2018-strong-every{n}-period.csv" for n in (90, 30))
    before = b.read_bytes()
    carry(a, b)
    with pytest.raises(SystemExit, match="not the file"):
        one(30)
    b.with_suffix(".marker").unlink()  # as when the session stopped before it was written
    pd.testing.assert_frame_equal(one(30), right[30])
    assert b.read_bytes() == before


@pytest.fixture
def main(tmp_path, monkeypatch, inputs):
    """The real main on made-up data, with its own ledger and parts that only say their name."""
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(nightly, "check_commit", lambda *a: "c")
    monkeypatch.setattr(tool, "load_inputs", lambda *a: (inputs, {}))
    monkeypatch.setattr(tool, "ReviewBook", lambda *a: Book())
    monkeypatch.setattr(tool, "tracking", lambda *a: "uri")
    for name in ("part_i", "part_ii", "part_iiia", "part_iv", "part_known"):
        monkeypatch.setattr(tool, name, lambda w, home, *a: {"chosen": home.name})

    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "study.yaml").write_text("commit: 71f\n")
    (tmp_path / "reference" / "daily_scores.csv").write_text("x")
    tool.seal(tmp_path / "reference")

    def run(out, part, *more):
        more = [*more, "--reference", str(tmp_path / "reference")] if part == tool.KNOWN else more
        monkeypatch.setattr(sys, "argv", ["x", "--part", part, "--output", str(out), *more])
        tool.main()

    return run


def test_recheck_2_a_second_session_in_the_folder_is_refused_until_the_last_ledger_line(main, tmp_path, monkeypatch):
    out, tried = tmp_path / "a", []

    def second(where):
        ledger = nightly.ledger().read_bytes()
        with pytest.raises(SystemExit, match="Another session"):
            main(out, "I")
        assert nightly.ledger().read_bytes() == ledger
        tried.append(where)

    monkeypatch.setattr(tool, "part_i", lambda *a: second("in the part") or {"chosen": "x"})
    real = tool.finished
    monkeypatch.setattr(tool, "finished", lambda *a: (second("before the last line"), real(*a)))
    main(out, "I")
    assert set(tried) == {"in the part", "before the last line"}
    monkeypatch.setattr(tool, "finished", real)
    main(out, "I")  # free again
    with pytest.raises(SystemExit, match="--reason"):
        main(tmp_path / "b", "I")
    assert not (tmp_path / "b").exists()


@pytest.mark.parametrize("next_part", ["I", "II"])
def test_recheck_3_a_seal_that_the_ledger_missed_is_registered_by_the_next_session(main, tmp_path, monkeypatch, next_part):
    out, real = tmp_path / "a", tool.finished
    with monkeypatch.context() as m:
        m.setattr(tool, "finished", lambda *a: (_ for _ in ()).throw(RuntimeError("the machine went down")))
        with pytest.raises(RuntimeError):
            main(out, "I")
    assert (out / "I" / nightly.SEAL).exists() and tool.finished is real
    with monkeypatch.context() as m:  # and the next part does not finish either
        m.setattr(tool, "part_ii", lambda *a: (_ for _ in ()).throw(RuntimeError("the machine went down")))
        try:
            main(out, next_part)
        except RuntimeError:
            assert next_part == "II"
    shutil.rmtree(out / "I")
    with pytest.raises(SystemExit, match="lost a part"):
        main(out, "I")


def test_recheck_4_results_sealed_for_another_folder_or_part_are_refused(main, tmp_path):
    a, b, c = (tmp_path / n for n in "abc")
    main(a, "I")
    shutil.copytree(a, b)
    for part in ("I", "II"):
        with pytest.raises(SystemExit, match="another folder"):
            main(b, part, "--reason", "the machine failed")
    main(c, "I", "--reason", "the machine failed")
    main(c, "I")  # going on needs no reason, and the first one stays
    assert tool.read(c / "I" / "result.yaml")["start"] == {"folder": str(c), "reason": "the machine failed", "earlier_folders": [str(a), str(b)]}
    k = tmp_path / "k"
    main(k, tool.KNOWN), main(k, tool.KNOWN)
    shutil.rmtree(k / tool.KNOWN)
    shutil.copytree(a / "I", k / tool.KNOWN)
    with pytest.raises(SystemExit, match="is part I"):
        main(k, tool.KNOWN)


@pytest.mark.parametrize("changed", ["commit", "data_dvc_md5"])
def test_recheck_5_other_data_or_another_commit_is_another_run(tmp_path, monkeypatch, changed):
    book, back = review_book(tmp_path, monkeypatch)
    try:
        other = copy.copy(book)
        other.identity = {**book.identity, changed: "other"}
        a, b, again = (x.replayed("m", "alert", {"starting_model": "m"}, {"x": 1}, {}) for x in (book, other, book))
        assert a == again != b
    finally:
        back()


@pytest.mark.parametrize("value", [1e-5, 1e-12, 0.0734])
def test_recheck_6_a_tolerance_is_still_a_number_when_it_is_read_back(tmp_path, monkeypatch, inputs, value):
    monkeypatch.setattr(tool, "part_i", lambda *a: {"gate": {"tolerance": {"G1": np.float64(value), "G2": value}}})
    w = work(tmp_path, inputs, Book(), 1)
    made = tool.run_part(w, "I")
    limit = tool.run_part(w, "I")["gate"]["tolerance"]
    assert limit == made["gate"]["tolerance"] == {"G1": value, "G2": value}
    assert tool.blocks("G3", False, {"G1": 1.0, "G2": 1.0, "test_pinball": 4.0, "issued_pinball": 3.0}, limit)


def test_any_other_error_of_a_model_names_it_too(inputs, tmp_path, monkeypatch):
    monkeypatch.setattr(nightly, "forecast", lambda *a, **k: (_ for _ in ()).throw(MemoryError("no room")))
    with pytest.raises(MemoryError) as problem:
        tool.forecasts(work(tmp_path, inputs, Book(), 1), [(2017, "weekly", 90, "warm_up")])
    assert "weekly" in problem.value.__notes__[0]


# --- the order of the pool, and folders claimed with their library versions ------------------------------------------
TURNED = {**STUDY, "specs": {"lasso": {"a": 1}, "ridge": {"a": 2}}}
STRAIGHT = {**STUDY, "specs": {"ridge": {"a": 2}, "lasso": {"a": 1}}}


def test_another_order_of_the_pool_is_another_study_everywhere(tmp_path, inputs, monkeypatch):
    """Of two equal models the first one wins, so a dict with its keys in another order is not the same."""
    assert TURNED == STRAIGHT and list(tool.plain(STRAIGHT)["specs"]) == ["ridge", "lasso"]
    table = pd.DataFrame({"x": [1.0]})
    tool.kept(tmp_path / "a.csv", STRAIGHT, "x", lambda: table)
    with pytest.raises(SystemExit, match="made for something else"):
        tool.kept(tmp_path / "a.csv", TURNED, "x", lambda: table)

    monkeypatch.setattr(tool, "part_i", lambda *a: {"chosen": "x"})
    out = tmp_path / "out"
    tool.run_part(work(out, inputs, Book(), 1, study=STRAIGHT), "I")
    assert list(tool.read(out / "I" / "result.yaml")["study"]["specs"]) == ["ridge", "lasso"]
    tool.run_part(work(out, inputs, Book(), 1, study=STRAIGHT), "I")
    with pytest.raises(SystemExit, match="another commit, data, code or setting"):
        tool.run_part(work(out, inputs, Book(), 1, study=TURNED), "I")
    (out / "I" / nightly.SEAL).unlink()  # half done
    with pytest.raises(SystemExit, match="begun from another"):
        tool.run_part(work(out, inputs, Book(), 1, study=TURNED), "I")


def test_the_order_of_the_models_is_in_the_identity_and_in_the_keys_of_mlflow(main, tmp_path, monkeypatch, inputs):
    main(tmp_path / "a", "I")
    assert tool.read(tmp_path / "a" / "I" / "result.yaml")["study"]["model_order"] == list(inputs.specs)
    turned = copy.copy(inputs)
    turned.specs = dict(reversed(inputs.specs.items()))
    monkeypatch.setattr(tool, "load_inputs", lambda *a: (turned, {}))
    with pytest.raises(SystemExit, match="another commit, data, code or setting"):
        main(tmp_path / "a", "I")


def test_another_order_of_the_models_is_another_run(tmp_path, monkeypatch):
    book, back = review_book(tmp_path, monkeypatch)
    try:
        other = copy.copy(book)
        other.identity = {**book.identity, "model_order": ["lasso", "ridge"]}
        a, b = (x.replayed("m", "alert", {"starting_model": "m"}, {"x": 1}, {}) for x in (book, other))
        assert a != b
    finally:
        back()


def test_a_folder_with_only_its_libraries_is_begun_and_a_claimed_one_is_gone_on_with(main, tmp_path, monkeypatch):
    out, claim = tmp_path / "a", nightly.write

    def stops(path, text):
        if path.name == "study.yaml":
            raise RuntimeError("the machine went down")
        claim(path, text)

    with monkeypatch.context() as m:
        m.setattr(nightly, "write", stops)
        with pytest.raises(RuntimeError):
            main(out, "I")
    assert [p.name for p in out.iterdir()] == [nightly.LIBRARIES] and not nightly.ledger_lines()
    main(out, "I"), main(out, "II")
    starts = [r for r in nightly.ledger_lines() if r["event"] == "start"]
    assert [(r["part"], r["going_on"]) for r in starts] == [("I", False), ("II", True)]
    assert {k: starts[0][k] for k in nightly.installed()} == nightly.installed()
    ledger = nightly.ledger().read_bytes()
    now = nightly.installed()
    monkeypatch.setattr(nightly, "installed", lambda: {**now, "packages": {**now["packages"], "numpy": "0"}})
    for part in ("I", "IIIa"):  # finished, and still to run
        with pytest.raises(SystemExit, match="other library versions.*numpy"):
            main(out, part)
    assert nightly.ledger().read_bytes() == ledger and not (out / "IIIa").exists()


# --- the recheck of 4fca452 -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("column, value", [("old_loss", np.nan), ("new_loss", np.nan), ("old_loss", np.inf), ("old_long_loss", np.nan)])
def test_astra_1_a_missing_loss_on_one_side_stops_part_ii(column, value):
    trials = made_up_trials()
    row = trials[(trials["group"] == tool.MODEL)].index[0]
    trials.loc[row, column] = value
    with pytest.raises(SystemExit, match="no complete pair of losses"):
        tool.decided(trials, {"G1": 1.0, "G2": 1.2})


def test_astra_1_every_expected_trial_must_be_there_once(inputs):
    review = copy.deepcopy(REVIEW_SMALL)
    T = tool.origin_days(review, 2018)
    trials = pd.concat([tool.origin_trials(inputs, 2018, t, 90, True) for t in (T[0], T[-1])], ignore_index=True)
    few = lambda t, days=(T[0], T[-1]): tool.whole_trials(t, inputs, pd.DatetimeIndex(days), 2018, True)  # noqa: E731
    few(trials)
    late = trials["origin"].astype(str) == str(T[-1].date())
    for broken in (trials.iloc[1:], pd.concat([trials, trials.iloc[:1]]), trials[trials["model"] != "weekly"], trials[trials["defect"] != "x2"], trials[~late], pd.concat([trials.iloc[1:], trials.iloc[5:6]])):
        with pytest.raises(SystemExit, match="not every trial"):
            few(broken)
    with pytest.raises(SystemExit, match="90 days"):  # both sides lost, where the days are there
        few(trials.assign(old_long_loss=np.nan, new_long_loss=np.nan))


def test_astra_1_a_day_without_a_loss_is_not_left_out_of_a_mean(inputs):
    days = pd.date_range("2018-06-01", periods=5)
    f = pd.DataFrame(50.0, days, Q)
    f.iloc[2, 1] = np.nan
    good = pd.DataFrame(50.0, days, Q)
    assert np.isnan(tool.measures(good, good, f, good, inputs.demand, Q)["issued_pinball"])


def test_astra_2_wrong_or_missing_reference_numbers_do_not_pass():
    mine = pd.DataFrame({"a": [1.0, np.nan], "b": [3, 4]})
    assert tool.largest_difference(mine, mine.copy()) == 0
    assert tool.largest_difference(mine, mine.assign(a=["1.0", None])) == 0  # text that is a number is one
    for theirs in (mine.assign(b=["3", "x"]), mine[["a"]]):
        with pytest.raises(SystemExit, match="b"):
            tool.largest_difference(mine, theirs)
    assert tool.largest_difference(mine, mine.assign(b=["3", "5"])) == 1 and tool.largest_difference(mine, mine.iloc[:1]) == np.inf


def test_astra_2_the_tables_of_the_reference_need_all_their_rows():
    cadence, alert = (pd.read_csv(study.OUT / f"{n}.csv") for n in ("3_cadence_trials", "4_alert"))
    models = list(cadence["model"].unique())
    tool.whole_reference(cadence, alert, models, REVIEW["part_I"])
    assert (len(cadence), len(alert)) == (42, 48)
    for a, b in ((cadence.iloc[1:], alert), (cadence, alert.iloc[:-1]), (pd.concat([cadence.iloc[1:], cadence.iloc[1:2]]), alert), (cadence, pd.concat([alert.iloc[1:], alert.iloc[1:2]]))):
        with pytest.raises(SystemExit, match="expected"):
            tool.whole_reference(a, b, models, REVIEW["part_I"])


def test_astra_2_the_sealed_check_belongs_to_one_reference(main, tmp_path):
    out, reference = tmp_path / "k", tmp_path / "reference"
    main(out, tool.KNOWN), main(out, tool.KNOWN)
    said = tool.read(out / tool.KNOWN / "result.yaml")["reference"]
    assert said == {"folder": str(reference), "commit": "71f", "seal_sha256": nightly.seal_digest(reference)}
    (reference / "daily_scores.csv").write_text("other")
    with pytest.raises(SystemExit, match="reference.*changed: 1"):
        main(out, tool.KNOWN)
    tool.seal(reference)
    with pytest.raises(SystemExit, match="another reference"):
        main(out, tool.KNOWN)


def test_astra_3_a_silent_level_in_use_is_kept_without_standing():
    data = by_year({7: (4,), 4: (4,)}, {7: (4,), 4: (4,)})
    for allowed, said in (([4], tool.NOT_ENOUGH), ([], tool.NOT_ENOUGH), ([7], tool.STANDS), ([4, 7], tool.STANDS)):
        made = tool.stands(7, data, **YEARS, allowed=allowed)[1]
        assert (made["chosen"], made["verdict"]) == (7, said)
    better = by_year({7: (4,), 4: (3.5,)}, {7: (4,), 4: (4.5,)})
    assert tool.stands(7, better, **YEARS, allowed=[4])[1]["verdict"] == tool.NOT_ENOUGH
    assert tool.stands(7, by_year({7: (4,), 4: (3.5,)}, {7: (4,), 4: (3.5,)}), **YEARS, allowed=[4])[1]["verdict"] == tool.REPLACED
    note = tool.silent_levels([7, 8], [], kept=7)
    assert "vẫn được giữ" in note[0] and "không được chọn" not in note[0] and "không được chọn" in note[1]


def test_astra_4_a_model_without_a_warm_up_is_left_out_and_the_year_goes_on(inputs, tmp_path, monkeypatch):
    real = nightly.forecast
    monkeypatch.setattr(nightly, "forecast", lambda out, name, *a: (_ for _ in ()).throw(ValueError("too few rows")) if name.startswith("2017-weekly") and "warm_up" in name else real(out, name, *a))
    w = work(tmp_path, inputs, Book(), 1)
    gate = {"chosen": "G2", "tolerance": {"G1": 1.0, "G2": 1.0}}
    assert list(tool.pool_of(w, 2017, 90, starting="strong")) == ["quantile_regression", "strong"]
    assert list(tool.pool_of(w, 2018, 90, gate, starting="strong")) == list(inputs.specs)
    assert len(w.book.lost) == 1 and "weekly" in w.book.lost[0] and "2017" in w.book.lost[0]
    with pytest.raises(SystemExit, match="starting model weekly.*2017.*too few rows"):
        tool.pool_of(w, 2017, 90, starting="weekly")
    monkeypatch.setattr(tool, "part_i", lambda w, *a: {"chosen": list(tool.pool_of(w, 2017, 90, starting="strong"))})
    said = tool.run_part(w, "I")["not_available"]
    assert [(x["model"], x["year"], x["cadence_days"], x["value"]) for x in said] == [("weekly", 2017, 90, "không có")] and "too few rows" in said[0]["why"]


def test_astra_4_the_parts_run_with_one_model_less(inputs, tmp_path, monkeypatch):
    real = nightly.forecast
    monkeypatch.setattr(nightly, "forecast", lambda out, name, *a: (_ for _ in ()).throw(ValueError("too few rows")) if name.startswith("2017-weekly") and "warm_up" in name else real(out, name, *a))
    w = work(tmp_path, inputs, Book(), 1)
    monkeypatch.setattr(tool, "part_ii", lambda *a: {"gate": {"chosen": "G0", "tolerance": {}}})
    for part in ("I", "II", "IIIa"):
        said = tool.run_part(w, part)
        assert bool(said["not_available"]) == (part != "II")
    rises = pd.read_csv(tmp_path / "IIIa" / "rises.csv")
    assert "weekly" not in set(rises.loc[rises["rise"] < "2018", "start"]) and "weekly" in set(rises.loc[rises["rise"] >= "2018", "start"])


def test_astra_4_the_failure_is_one_failed_run_in_mlflow(tmp_path, monkeypatch):
    book, back = review_book(tmp_path, monkeypatch)
    try:
        for _ in range(2):
            book.failed("weekly", "forecasts", {"model": "weekly", "year": 2017}, "too few rows")
        runs = book.client.search_runs([book.experiment_id])
        assert [(r.info.status, r.data.params["model"], r.data.tags["outcome"], r.data.tags["why"]) for r in runs] == [("FAILED", "weekly", "không có", "too few rows")]
    finally:
        back()


def test_astra_5_part_iv_compares_the_served_quantiles():
    table = lambda y: pd.DataFrame({"served_lower": 40.0, "served_median": 50.0, "served_upper": 60.0, "y_true": 50.0}, DAYS[y])  # noqa: E731
    shown = {y: {rung: table(y) for rung in tool.RUNGS} for y in DAYS}
    for y in DAYS:
        shown[y]["S3"] = table(y).assign(served_lower=35.0, served_upper=55.0)  # the same loss and the same coverage
    _, said = tool.rung_evidence(shown, REVIEW_SMALL, Q)
    for what in ("pinball", "coverage"):
        for when in (2017, 2018, "both"):
            assert said["S2", what, when]["conclusion"] == tool.NO_DIFFERENCE and said["S3", what, when]["conclusion"] == tool.NOT_ENOUGH


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_astra_5_equality_needs_finite_numbers(bad):
    for a, b in (([1.0, bad], [1.0, 2.0]), ([1.0, bad], [1.0, bad])):
        with pytest.raises(ValueError, match="finite"):
            tool.same(a, b)


def test_astra_6_a_restart_waits_for_a_case_worker_that_is_still_at_work(tmp_path, monkeypatch):
    out, seen = tmp_path / "faults", []

    def cases_of(*job):
        with pytest.raises(SystemExit, match="Another session"):  # a restart, while the worker lives on
            tool.run_faults(tmp_path, {}, {}, 15)
        seen.append(job)

    monkeypatch.setattr(faults, "cases_of", cases_of)
    monkeypatch.setattr(nightly, "check_source", lambda s: pytest.fail("the restart went on"))
    tool.case_worker(tool.os.getppid(), str(out), "x")
    assert seen == [(str(out), "x")]
    with pytest.raises(SystemExit, match="session that started this worker"):  # it stopped before the worker began
        tool.case_worker(-1, str(out), "x")
    assert len(seen) == 1


def test_astra_6_a_worker_of_a_session_that_lives_goes_on_to_its_cases(tmp_path):
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool, pytest.raises(TypeError, match="cases_of"):  # it got as far as the call
        pool.submit(tool.case_worker, tool.os.getpid(), str(tmp_path / "faults")).result()


def test_astra_7_a_rise_of_exactly_ten_percent_counts():
    days = pd.date_range("2017-01-01", periods=56)
    for small, large in ((10, 11), (30, 33), (70, 77), (130, 143)):
        y = pd.Series([small] * 28 + [large] * 28, days, dtype=float)
        assert tool.rises(y, 28, 56, 10).index.tolist() == [days[28]]
    # 1070 and then 1177, after days that leave a rounding error in a running mean
    lead = [79, 64, 55, 38, 41, 22, 25, 21, 32, 76, 65, 83, 55, 62, 87, 71, 64, 58, 59, 85, 39, 77, 66, 20, 47, 80, 58, 22]
    low = [50, 49, 53, 27, 23, 54, 20, 41, 23, 31, 39, 36, 36, 21, 20, 24, 20, 46, 41, 45, 30, 44, 50, 35, 38, 59, 52, 63]
    y = pd.Series(lead + low + [42] * 24 + [43] + [42] * 3, pd.date_range("2017-01-01", periods=84), dtype=float)
    assert sum(low) * 11 == y.iloc[56:].sum() * 10 and y.index[56] in tool.rises(y, 28, 1, 10).index
    y = pd.Series([90, 110] * 14 + [100, 120] * 14, days, dtype=float)  # 2800 and 3080
    y.iloc[-1] -= 1
    assert tool.rises(y, 28, 56, 10).empty


def test_astra_7_the_periods_use_the_days_that_are_really_scored():
    origins = tool.origin_days(REVIEW, 2018)
    assert tool.periods(origins, R2, 90, "2018-12-31") == {"distinct_periods": 6, "distinct_periods_of_90_days": 3}  # 36 origins over 245 days, 118 days each: days 0, 119 and 238
    assert tool.periods(origins, R2, 7, "2018-12-31")["distinct_periods"] == tool.distinct(origins, 28, 7) == 9


def test_astra_8_no_rise_is_an_empty_table_and_no_conclusion(inputs, tmp_path, monkeypatch):
    before = {"I": {"starting_model": "strong", "cadence_days": 90, "alert_level": 4}, "II": {"gate": {"chosen": "G0", "tolerance": {}}}}
    w = work(tmp_path, inputs, Book(), 1)
    tool.part_iiia(w, tmp_path / "some", before)
    monkeypatch.setattr(tool, "rises", lambda *a: pd.Series(dtype=float, index=pd.DatetimeIndex([])))
    made = tool.part_iiia(w, tmp_path / "none", before)
    some, none = (pd.read_csv(tmp_path / n / "rises.csv") for n in ("some", "none"))
    assert len(some) and none.empty and list(none.columns) == list(some.columns)
    assert made["chosen"] == tool.NOT_ENOUGH and made["rises"] == 0 and made["pinball_over_rises_with_every_day"]["starting_model_in_use"] == {"pinball_b": None, "pinball_c": None}
