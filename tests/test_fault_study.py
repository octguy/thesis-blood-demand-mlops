"""The fault study on one small synthetic world: 24 nights, faults on 8 June 2018 (a Friday), so Monday is the 11th.

The starting model is the average of the last seven days, so a wrong number of the 8th is in the forecasts of 9 to 15
June by construction, and the expected results below are worked out by hand. The longest window is 14 days."""

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, POOL, START, day, empty_mlflow, write  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_fault_study as tool  # noqa: E402
import run_policy_study as nightly  # noqa: E402

from bloodcast.models import quantile_model_spec  # noqa: E402
from bloodcast.ops import received  # noqa: E402

FAULT_DAY, NIGHTS, Q = day(7), 24, [0.1, 0.5, 0.9]
STOPPED_AT_ONCE = {tool.NEGATIVE: "validation: non_negative", tool.TEN_TIMES: "check of the newest value", tool.ZERO: "check of the newest value"}


def world(tmp):
    rng, days = np.random.default_rng(4), pd.date_range(FIRST, day(NIGHTS - 1))
    weekly = np.array([0, 25, 5, 30, 10, 20, -10])
    y = pd.Series([60.0 + weekly[d.day_of_week] + max(d - START, pd.Timedelta(0)).days * 6 for d in days], days) + np.round(rng.normal(0, 2, len(days)))
    y.loc[day(10)] = 0  # real: every run has to confirm it
    write(tmp / "data.csv", y)
    raw = pd.read_csv(tmp / "data.csv")
    raw["D1"], raw["D2"] = 10 * (raw["D2"] > 0), raw["D2"] - 10 * (raw["D2"] > 0)  # both parts of the demand are used
    raw.to_csv(tmp / "data.csv", index=False)
    (tmp / "holidays.yaml").write_text("holidays: []\n")
    alerts = {"window_days": 99, "psi_window_days": 20, "psi_bins": 4, "psi_reference_days": 60, "psi_every_days": 9,
              "rules": {"score_ratio_warning": 9, "coverage_drop": 0.9, "psi_warning": 9, "psi_critical": 99, "upper_misses": 50}}
    return {
        "year": 2018, "chosen_on_year": 2019, "start": str(START.date()), "end": str(days[-1].date()), "source_rows": len(days), "warm_up_days": 20, "starting_model": "average", "cadence_days": 6,
        "alert_level": 2, "extreme_value_ratio": 3, "miss_window_days": 4, "comparison_days": 5, "recheck_days": 5, "shadow_days": 3, "margin_percent": 1,
        "calibration_days": 12, "calibration_gamma": 0.0, "policies": {"A": "once", "B": "scheduled", "C": "pool"}, "comparisons": [["C", "A"], ["B", "A"], ["C", "B"]],
        "agreement_tolerance": 1e-8, "max_missing_days": 1, "fill_from_days_before": 7, "still_better_days": 5,
        "bootstrap": {"block_days": 3, "sensitivity_block_days": [2], "draws": 20, "seed": 1}, "quantiles": Q, "average_lookback_days": None,
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], "level_window": 14, "level_min_periods": 10}, "holidays_file": str(tmp / "holidays.yaml"),
        "source": {"name": "zenodo_platelet", "path": str(tmp / "data.csv"), "start_date": str(FIRST.date())}, "target_series": "platelet_total",
        "other_alerts": alerts, "specs": {m: quantile_model_spec(v, Q) for m, v in POOL.items()},
    }


def digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture(scope="module")
def ran(tmp_path_factory, empty_mlflow):  # noqa: F811
    """The policy study, then the fault study, which is stopped in the middle once and started again."""
    tmp, patch, old = tmp_path_factory.mktemp("faults"), pytest.MonkeyPatch(), mlflow.get_tracking_uri()
    patch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    tmp_study, add = tmp / "study", received.add_version

    def version(home, path, sha256, cache=None):
        """A real DVC version takes two seconds, so only the night that is restored later has one."""
        content = Path(path).read_bytes()
        if home.is_relative_to(tmp_study) and content == kept_night:
            return add(home, path, sha256, cache)
        return {"dvc_md5": hashlib.md5(content).hexdigest(), "size": len(content), "sha256": sha256, "file": "received.csv"}

    patch.setattr(received, "add_version", version)
    for name in nightly.OVERRIDES:
        patch.delenv(name, raising=False)
    s, study, out = world(tmp), tmp_study, tmp / "out"
    kept_night = received.file_until({**s["source"], "nrows": s["source_rows"]}, {}, FAULT_DAY + tool.ONE_DAY)
    for name in "ABC":
        (study / "runs" / name).mkdir(parents=True)
        shutil.copyfile(empty_mlflow, study / "runs" / name / "mlflow.db")
    nightly.run_study(study, s)
    (study / "study.yaml").write_text(yaml.safe_dump({"values": s}, sort_keys=False))
    before, calls, real, night, nights = digest(study), [], tool.loop_case, nightly.one_night, []
    addresses = set()

    def stops_once(snapshot, home, case, kept, clean):
        if len(calls) == 3:
            calls.append("stopped")
            shutil.copytree(snapshot, tmp / "snapshot")  # for the tests that need one
            shutil.copyfile(out / "work" / "memory-B.json", tmp / "memory.json")
            shutil.copytree(out / "work" / "pass" / "B" / "artifacts", tmp / "artifacts")
            raise RuntimeError("the machine went down")
        calls.append((case.policy, case.check, case.fault))
        return real(snapshot, home, case, kept, clean)

    def counted(config, d):
        nights.append((config.parent.parent.name, config.parent.name, d))
        night(config, d)
        addresses.add((mlflow.get_tracking_uri(), os.environ["MLFLOW_TRACKING_URI"], f"sqlite:///{config.parent / 'mlflow.db'}"))

    patch.setattr(tool, "loop_case", stops_once)
    patch.setattr(nightly, "one_night", counted)
    with pytest.raises(RuntimeError, match="went down"):
        tool.run_study(out, study, s, FAULT_DAY.day, own_process=False)
    summary = tool.run_study(out, study, s, FAULT_DAY.day, own_process=False)
    patch.setattr(tool, "loop_case", real)
    cases = pd.read_csv(out / "cases.csv").set_index(["policy", "check", "fault"]).sort_index()
    yield {"tmp": tmp, "s": s, "study": study, "out": out, "before": before, "calls": calls, "addresses": addresses, "nights": nights, "summary": summary, "cases": cases}
    patch.undo()
    mlflow.set_tracking_uri(old)


# --- the run as a whole -----------------------------------------------------------------------------------------------
def test_the_finished_study_is_untouched_and_the_copies_are_gone(ran):
    assert digest(ran["study"]) == ran["before"]
    assert sorted(p.name for p in ran["out"].iterdir()) == sorted(["cases", *(f"{n}.csv" for n in ("cases", "criteria", "false_stops", "faults", "nights", "outages", "restored", "summary", "wrong_days"))])


def test_a_stopped_session_goes_on_where_it_stopped(ran):
    calls = [c for c in ran["calls"] if c != "stopped"]
    assert ran["calls"][3] == "stopped" and len(calls) == len(set(calls)) == 2 * (len(tool.FAULTS) + 2)  # one fault each needs the Monday run too
    passed = [n for n in ran["nights"] if n[0] == "pass"]
    # 24 nights for each of B and C, and one more for the real 0 that is confirmed: none was repeated by the second session
    assert len(passed) == 2 * (NIGHTS + 1)


def test_every_copy_has_an_mlflow_of_its_own(ran):
    assert all(len(set(three)) == 1 for three in ran["addresses"])
    assert len(ran["addresses"]) == 2 + 2 * (len(tool.FAULTS) + 2)  # the pass and each case; the missing day has two


def test_every_fault_meets_every_policy(ran):
    kinds = ran["cases"].reset_index().groupby("policy")["fault"].agg(set)
    assert all(kinds[p] == {*tool.FAULTS, tool.OUTAGE} for p in "ABC")
    first = ran["summary"].set_index(["policy", "check", "fault"])["days_to_first_right_mean"]
    assert first["A", "weekly", tool.ZERO] == 3 and np.isnan(first["B", tool.SYSTEM, tool.MISSING])  # not detected is not recovered
    assert ran["summary"]["times"].tolist() == [1] * len(ran["summary"])


# --- policy A ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fault", [tool.MISSING, tool.NEGATIVE, tool.TEN_TIMES, tool.ZERO])
def test_policy_a_is_wrong_until_the_next_check(ran, fault):
    a = ran["cases"].loc["A"].xs(fault, level="fault")
    assert a["next_day_forecast"].tolist() == ["wrong"] * 3 and not a["blocked"].any()
    assert a["wrong_days"].to_dict() == {"daily": 1, "weekly": 3, "monthly": 7}  # 9 June; 9 to 11 June; the whole week the average remembers
    assert a.loc["daily", "recovery_days"] == 1 and a.loc["weekly", "recovery_days"] == 3
    assert a.loc["weekly", "detected_on"] == "2018-06-11" and fault in a.loc["weekly", "detected_by"]
    assert a.loc[["daily", "weekly"], ["checks", "corrections", "reruns", "confirmations", "manual_actions"]].values.tolist() == [[1, 1, 1, 0, 3]] * 2
    assert a.loc[["daily", "weekly"], "equal_after_correction"].tolist() == [True, True]
    # 1 July is after the end: nobody finds it. The forecasts agree again, and that is still not a recovery.
    assert not a.loc["monthly", "detected"] and np.isnan(a.loc["monthly", "recovery_days"])


def test_the_errors_of_policy_a_are_the_wrong_number_over_seven(ran):
    a, y = ran["cases"].loc["A", "weekly"], tool.Feed(ran["s"]).rows[FAULT_DAY].decode().strip().split(",")
    real = int(y[-1]) + int(y[-2])
    assert a.loc[tool.TEN_TIMES, "largest_error_median"] == pytest.approx(9 * real / 7)
    assert a.loc[tool.NEGATIVE, "largest_error_median"] == pytest.approx(2 * real / 7)
    assert a.loc[tool.ZERO, "largest_error_median"] == pytest.approx(real / 7)


def test_a_day_entered_twice_moves_every_later_row_of_policy_a(ran):
    a = ran["cases"].loc["A"].xs(tool.TWICE, level="fault")
    # The second row is read as the 15th, so the 8th is right; from the 9th on every row stands a week too late.
    assert a["next_day_forecast"].tolist() == ["right"] * 3 and not a["blocked"].any()  # right by luck: nothing stopped it
    assert a.loc["daily", ["wrong_days", "recovery_days"]].tolist() == [0, 0]
    assert a.loc["weekly", ["wrong_days", "first_bad_day", "recovery_days"]].tolist() == [2, "2018-06-10", 2]


def test_a_script_that_fails_is_a_missing_forecast_and_not_an_error_of_the_study(ran, tmp_path, monkeypatch):
    s, feed = ran["s"], tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", s, feed)
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    real = tool.sources.load

    def fails(cfg):  # what the loader does when the moved rows reach the end of the month
        lines = Path(cfg["path"]).read_bytes().splitlines()
        if len(lines) != len(set(enumerate(lines))) or any(a == b for a, b in zip(lines, lines[1:])):
            raise ValueError("the dates do not match")
        return real(cfg)

    monkeypatch.setattr(tool.sources, "load", fails)
    row = tool.traditional_case(tmp_path / "script", tool.Case(s, feed, clean, "A", "weekly", tool.TWICE, FAULT_DAY))
    assert (row["missing_days"], row["wrong_days"], row["recovery_days"]) == (3, 0, 3) and row["next_day_forecast"].startswith("script failed: ValueError")
    assert "no forecast" in row["detected_by"]


def test_moved_rows_end_in_an_error_at_the_end_of_the_month(ran, tmp_path):
    feed = tool.Feed(ran["s"])
    tool.traditional_setup(tmp_path / "script", ran["s"], feed)
    (tmp_path / "script" / "data.csv").write_bytes(feed.evening(day(NIGHTS - 1), FAULT_DAY, tool.TWICE))
    with pytest.raises(ValueError, match="tháng/năm"):
        tool.traditional_night(tmp_path / "script", day(NIGHTS))
    assert not (tmp_path / "script" / "forecasts.csv").exists()


# --- policies B and C -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("policy", ["B", "C"])
def test_the_loop_stops_the_same_evening_and_its_store_is_clean_the_next(ran, policy):
    for fault, check in STOPPED_AT_ONCE.items():
        row = ran["cases"].loc[(policy, tool.SYSTEM, fault)]
        assert row["detected_on"] == str(FAULT_DAY.date()) and row["detected_by"] == check and row["blocked"]
        assert row[["wrong_days", "missing_days", "recovery_days", "checks", "corrections", "reruns", "confirmations"]].tolist() == [0, 0, 0, 1, 1, 1, 0]
        assert row["memory_clean_again_on"] == "2018-06-09" and row["nights_run"] == 1
        assert (policy, "weekly", fault) not in ran["cases"].index  # nothing left for a weekly check to find


@pytest.mark.parametrize("policy", ["B", "C"])
def test_a_missing_day_within_the_allowance_is_not_detected(ran, policy):
    alone, monday = (ran["cases"].loc[(policy, check, tool.MISSING)] for check in (tool.SYSTEM, "weekly"))
    assert not alone["detected"] and np.isnan(alone["recovery_days"]) and alone["manual_actions"] == 0 and alone["next_day_forecast"] == "wrong"
    assert alone["recorded_only"] == "day filled from the week before" and alone["wrong_days"] >= 7
    assert monday["detected_on"] == "2018-06-11" and monday["manual_actions"] == 3
    # The row is right again, but the errors made with the wrong number are kept. In B that changes no forecast here; in C
    # they led to another comparison, so another model is in use and the forecasts stay different.
    assert "errors that move the interval" in monday["memory_still_different"] and pd.isna(monday["memory_clean_again_on"])
    if policy == "B":
        assert monday["equal_after_correction"] and monday["recovery_days"] == 3
    else:
        assert monday["wrong_days_after_correction"] == 11 and not monday["equal_after_correction"] and np.isnan(monday["recovery_days"])
        assert "models" in monday["memory_still_different"]


@pytest.mark.parametrize("policy", ["B", "C"])
def test_a_day_entered_twice_stops_the_loop_two_evenings_later(ran, policy):
    row = ran["cases"].loc[(policy, tool.SYSTEM, tool.TWICE)]
    assert row["next_day_forecast"] == "right" and not row["blocked"] and row["detected_on"] == "2018-06-10" and row["detected_by"] == "validation: continuous_dates"
    assert row["first_bad_day"] == "2018-06-10"


def test_a_missing_day_stops_the_loop_when_the_allowance_is_used_up(ran, tmp_path):
    """As in 2019 after 1 March, which the source does not have."""
    snapshot = shutil.copytree(ran["tmp"] / "snapshot", tmp_path / "snapshot")
    pipeline = yaml.safe_load((snapshot / "pipeline.yaml").read_text())
    (snapshot / "pipeline.yaml").write_text(yaml.safe_dump({**pipeline, "validation": {"max_missing_days": 0}}))
    # The models of the pass were kept for this test in another place than the one MLflow knows.
    link = ran["out"] / "work" / "pass" / "B"
    link.mkdir(parents=True)
    (link / "artifacts").symlink_to(ran["tmp"] / "artifacts")
    try:
        clean = ran["study"] / "runs/B/ops.yaml"
        case = tool.Case(ran["s"], tool.Feed(ran["s"]), nightly.loop_results(clean)[0][nightly.SHOWN], "B", tool.SYSTEM, tool.MISSING, FAULT_DAY)
        row = tool.loop_case(snapshot, tmp_path / "case", case, json.loads((ran["tmp"] / "memory.json").read_text()), clean)
    finally:
        shutil.rmtree(ran["out"] / "work")
    assert (row["detected_by"], row["detected_on"], row["recovery_days"], row["manual_actions"]) == ("validation: continuous_dates", "2018-06-08", 0, 3)
    assert row["memory_clean_again_on"] == "2018-06-09" and not (tmp_path / "case").exists()


# --- the outage -------------------------------------------------------------------------------------------------------
def test_the_killed_night_leaves_nothing_and_the_next_evening_goes_on(ran):
    for policy, check in (("A", "weekly"), ("A", "monthly"), ("B", tool.SYSTEM), ("C", tool.SYSTEM)):
        row = ran["cases"].loc[(policy, check, tool.OUTAGE)]
        assert row["next_day_forecast"] == "process killed"
        assert row[["missing_days", "wrong_days", "recovery_days", "manual_actions", "half_made", "twice"]].tolist() == [1, 0, 1, 0, 0, 0]
        assert row["memory_clean_again_on"] == "2018-06-10"
        assert row[["half_made_after_kill", "twice_after_kill"]].tolist() == [0, 0] and not row["forecast_same_evening"]
        # Only the loop makes up the lost night, too late to be used.
        assert (str(row["late_forecast_right"]) == "True") == (policy != "A") and row["detected"] == (policy != "A")
        assert policy == "A" or (row["unfinished_attempts"], row["mlflow_left_over"]) == (1, 0)
    daily = ran["cases"].loc[("A", "daily", tool.OUTAGE)]
    assert daily["detected_by"] == "checklist: no forecast" and daily[["checks", "reruns", "corrections", "recovery_days"]].tolist() == [1, 1, 0, 1]


# --- evidence for the criteria of the protocol ------------------------------------------------------------------------
def test_the_criteria_say_what_happened_and_judge_only_where_the_protocol_does(ran):
    c = pd.read_csv(ran["out"] / "criteria.csv").set_index(["goal", "policy"]).sort_index()
    got = {key: tuple(row) for key, row in c.loc[c.index.get_level_values(0) != "Độ chính xác", ["result", "hits", "of"]].iterrows()}
    for name in "ABC":
        for goal in ("Hai cách tính cho cùng kết quả", "Không dùng số liệu tương lai"):
            assert got[goal, name] == ("passed", NIGHTS, NIGHTS)
        assert got["Chịu được ngắt giữa chừng", name] == got["Tái lập được", name] == ("passed", 1, 1)
        assert "same evening: 0/1" in c.loc[("Chịu được ngắt giữa chừng", name), "detail"]
        assert got["Thời gian khôi phục, thao tác thủ công, chi phí", name][0] == "report"
    for name in "BC":  # the loop lets a missing day within the allowance and a day entered twice pass on the first evening
        assert got["Chặn thiếu ngày, trùng ngày, số âm (B, C)", name] == ("failed", 1, 3)
        assert got["Chặn số 0 thay cho ô trống (B, C)", name] == ("passed", 1, 1)
        assert got["Chặn gõ thừa một số 0 (B, C)", name] == ("report", 1, 1)
        assert got["Báo nhầm (B, C)", name] == ("report", 1, NIGHTS) and "real 0 1" in c.loc[("Báo nhầm (B, C)", name), "detail"]
    assert [got["Dự báo đúng trở lại sau khi sửa", name][0] for name in "ABC"] == ["passed", "passed", "failed"]
    assert set(c.loc["Độ chính xác", "result"]) == {"report"}


def test_the_evidence_has_one_row_per_injection_and_per_outage(ran):
    faults, outages, stops, nights, again = (pd.read_csv(ran["out"] / f"{n}.csv") for n in ("faults", "outages", "false_stops", "nights", "restored"))
    assert len(faults) == 3 * len(tool.FAULTS) and not faults.duplicated(["policy", "fault", "fault_day"]).any() and len(outages) == 3
    rows = faults.set_index(["policy", "fault"])
    assert rows.loc[("A", tool.ZERO), ["check", "correct_again_on"]].tolist() == ["weekly", "2018-06-12"]
    assert rows.loc[("B", tool.ZERO), "correct_again_on"] == "2018-06-09" and pd.isna(rows.loc[("B", tool.MISSING), "correct_again_on"])
    real = tool.Feed(ran["s"]).number(FAULT_DAY)
    assert rows.loc[("A", tool.TEN_TIMES), "real_demand_of_missed"] == real and rows["real_demand_of_missed"].notna().sum() == 1  # B and C caught it
    assert stops[["policy", "day", "value", "why"]].values.tolist() == [["B", str(day(10).date()), 0, "real 0"], ["C", str(day(10).date()), 0, "real 0"]]
    assert len(nights) == 3 * NIGHTS and (nights["last_data_day"] < nights["date"]).all() and nights.groupby("policy")["last_training_day"].nunique()["A"] == 1
    assert again["largest_difference"].tolist() == [0, 0, 0] and again[["data_dvc_md5", "mlflow_night_run", "mlflow_model_run"]].notna().all(axis=None)


def test_criteria_count_what_was_not_injected_and_fail_on_one_wrong_night(ran):
    out, s, original = ran["out"], ran["s"], ran["study"]
    cases, stops, nights, again = (pd.read_csv(out / f"{n}.csv") for n in ("cases", "false_stops", "nights", "restored"))

    def judged(goal, name="B", cases=cases, nights=nights, again=again):
        return tool.criteria(s, cases, stops, nights, again, original).set_index(["goal", "policy"]).loc[(goal, name)]

    zero = "Chặn số 0 thay cho ô trống (B, C)"
    skipped = pd.DataFrame([{"policy": "B", "fault": tool.ZERO, "fault_day": "2018-07-08", "not_injected": "real 0"}])
    row = judged(zero, cases=pd.concat([cases, skipped]))
    assert (row["result"], row["hits"], row["of"]) == ("passed", 1, 1) and row["detail"].endswith("change nothing: 1")
    let_in = cases.assign(blocked=cases["blocked"].where(cases["policy"] != "B", False), real_demand_of_missed=66.0)
    assert judged(zero, cases=let_in)["result"] == "failed"
    missed = judged("Chặn gõ thừa một số 0 (B, C)", cases=let_in)
    assert missed["result"] == "report" and missed["hits"] == 0 and "[['2018-06-08', 66.0]]" in missed["detail"]
    one = nights.index[nights["policy"] == "B"][3]
    assert judged("Không dùng số liệu tương lai", nights=nights.assign(past_only=nights.index != one))["result"] == "failed"
    assert judged("Chịu được ngắt giữa chừng", cases=cases.assign(twice_after_kill=1))["result"] == "failed"
    assert judged("Tái lập được", again=again.assign(largest_difference=2 * s["agreement_tolerance"]))["result"] == "failed"


# --- the parts --------------------------------------------------------------------------------------------------------
def test_the_checklist_finds_each_fault_on_its_day_and_the_real_zero_on_its_own(ran):
    feed, s = tool.Feed(ran["s"]), ran["s"]
    clean = tool.checklist(feed.evening(day(NIGHTS - 1)), day(NIGHTS - 1), s)
    assert clean == {(tool.ZERO, day(10))}
    ten = feed.evening(FAULT_DAY, FAULT_DAY, tool.TEN_TIMES)  # the list has no limit of its own, only the one of the loop
    assert tool.checklist(ten, FAULT_DAY, {**s, "extreme_value_ratio": 99}) == set()
    for fault in tool.FAULTS:
        assert tool.checklist(feed.evening(day(9), FAULT_DAY, fault), day(9), s) == {(fault, FAULT_DAY)}
    assert tool.checklist(feed.evening(FAULT_DAY, FAULT_DAY, tool.MISSING), FAULT_DAY, s) == {(tool.MISSING, FAULT_DAY)}  # as the last row


def test_faults_that_change_nothing_are_not_faults(ran):
    feed = tool.Feed(ran["s"])
    assert [f for f in tool.FAULTS if feed.can_have(day(10), f)] == [tool.MISSING, tool.TWICE]  # the real number is 0
    assert all(feed.can_have(FAULT_DAY, f) for f in tool.FAULTS)
    del feed.rows[FAULT_DAY]
    assert not any(feed.can_have(FAULT_DAY, f) for f in tool.FAULTS) and feed.can_have(FAULT_DAY, tool.OUTAGE)


def test_the_file_of_an_evening_holds_nothing_later_and_one_broken_row(ran):
    feed, original = tool.Feed(ran["s"]), (ran["tmp"] / "data.csv").read_bytes().splitlines(keepends=True)
    n = (FAULT_DAY - FIRST).days + 2  # the header and every row up to that day
    assert feed.evening(FAULT_DAY) == b"".join(original[:n])
    assert feed.evening(FAULT_DAY - tool.ONE_DAY, FAULT_DAY, tool.ZERO) == b"".join(original[: n - 1])
    cells = lambda fault: list(map(int, feed.evening(FAULT_DAY, FAULT_DAY, fault).splitlines()[-1].split(b",")[-2:]))  # noqa: E731
    a, b = map(int, original[n - 1].split(b",")[-2:])
    assert (cells(tool.NEGATIVE), cells(tool.TEN_TIMES), cells(tool.ZERO)) == ([-a, -b], [10 * a, 10 * b], [0, 0])


def test_the_horizon_is_the_longest_look_back_of_the_settings(ran):
    assert tool.horizon(ran["s"]) == 14
    assert tool.horizon({**ran["s"], "calibration_days": 56}) == 56 and tool.horizon({**ran["s"], "calibration_days": None}) == 14


def test_days_and_checks_follow_the_calendar():
    s = {"start": "2019-01-01", "end": "2019-12-31"}
    days = tool.fault_days(s, 15)
    assert len(days) == 12 and {d.day for d in days} == {15} and days[0] == pd.Timestamp("2019-01-15")
    week = pd.date_range("2019-01-28", periods=7)
    assert [d.day for d in week if tool.CHECKS["weekly"](d)] == [28] and [d.day for d in week if tool.CHECKS["monthly"](d)] == [1]


def test_a_pass_or_a_script_that_is_not_the_finished_run_is_refused(ran, tmp_path):
    s, feed = ran["s"], tool.Feed(ran["s"])
    clean = nightly.loop_results(ran["study"] / "runs/A/ops.yaml")[0][nightly.SHOWN]
    tool.traditional_setup(tmp_path / "script", s, feed)
    tool.check_script(tmp_path / "script", s, feed, clean)
    with pytest.raises(SystemExit, match="script of policy A"):
        tool.check_script(tmp_path / "script", s, feed, clean + np.eye(*clean.shape) * 1e-6)
    (tmp_path / "pass").mkdir()
    shutil.copytree(ran["study"] / "runs" / "B", tmp_path / "pass" / "X")
    tool.check_pass(tmp_path, "X", ran["study"] / "runs" / "B", s)
    with pytest.raises(SystemExit, match="extra pass of policy X"):
        tool.check_pass(tmp_path, "X", ran["study"] / "runs" / "C", s)


def test_refusals(ran, tmp_path, monkeypatch):
    def start(study, out, *more):
        monkeypatch.setattr(sys, "argv", ["x", "--policy-study", str(study), "--output", str(out), *more])
        tool.main()

    with pytest.raises(SystemExit, match="outside the policy study"):
        start(ran["study"], ran["study"] / "faults")
    with pytest.raises(SystemExit, match="not a finished policy study"):
        start(tmp_path, tmp_path.parent / "elsewhere")
    with pytest.raises(SystemExit):  # a day that the basis study does not compare
        start(ran["study"], tmp_path / "o", "--day", "3")
    for name in nightly.OVERRIDES:
        monkeypatch.delenv(name, raising=False)
    unfinished = shutil.copytree(ran["study"], tmp_path / "unfinished", ignore=shutil.ignore_patterns("runs"))
    (unfinished / "study.yaml").write_text(yaml.safe_dump({"values": {**ran["s"], "year": 2019}, "data_dvc_md5": "d"}))
    monkeypatch.setattr(nightly.study, "git", lambda *args: {"status": "", "tag": "", "rev-parse": "abc"}[args[0]])
    with pytest.raises(SystemExit, match="prod2019-protocol-v2"):
        start(unfinished, tmp_path / "o")
    monkeypatch.setattr(nightly.study, "git", lambda *args: {"status": " M src/x.py"}[args[0]])
    with pytest.raises(SystemExit, match="Commit these"):
        start(unfinished, tmp_path / "o")
    assert not (tmp_path / "o").exists()
