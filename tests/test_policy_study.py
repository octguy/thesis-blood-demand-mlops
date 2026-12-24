"""The policy study: where its values come from, what it refuses, and one small whole study on synthetic days."""

import copy
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, POOL, START, day, demand, empty_mlflow, write  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_policy_study as tool  # noqa: E402

from bloodcast.models import quantile_model_spec  # noqa: E402
from bloodcast.ops import policies  # noqa: E402

study = tool.study
PLAN, CFG, RULES = tool.read(tool.CONFIG), tool.read(study.CONFIG), tool.read(tool.THRESHOLDS)
CHOSEN, LIMITS, VERDICTS = (tool.read(ROOT / "reports/thesis_study" / f) for f in ("2_selected_models.yaml", "4_selected_thresholds.yaml", "basis/verdicts.yaml"))
IDENTITY = {"commit": "c", "data_dvc_md5": CHOSEN["data_dvc_md5"]}


@pytest.fixture
def stages(tmp_path, monkeypatch):
    """The real model stage, with a cadence and thresholds that are nobody's current choice."""
    monkeypatch.setattr(study, "OUT", tmp_path)
    common = {"study_version": "v2", "data_dvc_md5": IDENTITY["data_dvc_md5"], "starting_model": CHOSEN["starting_model"]}
    numbers = {"alert_level": 3, "shadow_days": 11, "minimum_margin_percent": 2, "gate": "better", "calibration_window_days": 33, "recheck_days": 17, "monitor_days": 19}
    # Only fields that the committed documents have too: an invented one hid that the real files could not be read.
    docs = {"2_selected_models": CHOSEN, "3_selected_cadence": {**common, "evaluated_on": [CFG["score"]["start"], CFG["score"]["end"]], "windows": CFG["windows"], "chosen_cadence_days": 7, "starting_model_summary": {"coarsest_indistinguishable_days": 7}},
            "4_selected_thresholds": {**common, "cadence_days": 7, "evaluated_on": [RULES["period"]["start"], RULES["period"]["end"]], "thresholds": {k: {"chosen": v} for k, v in numbers.items()}},
            "basis/verdicts": {"values": {"extreme_value_ratio": {"chosen": 2.5, "data_dvc_md5": IDENTITY["data_dvc_md5"]}}}}

    def save(**changed):
        (tmp_path / "basis").mkdir(exist_ok=True)
        for name, doc in {**docs, **changed}.items():
            (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(doc, sort_keys=False))
        return docs

    save()
    return save


@pytest.mark.parametrize("year", [2018, 2019])
def test_the_committed_results_can_be_read(tmp_path, year):
    """The files of reports/thesis_study/ themselves, as a real run reads them. 2019 only lacks its tag (check_commit)."""
    s = tool.resolve(year, PLAN, CFG, RULES, IDENTITY)
    chosen = {k: LIMITS["thresholds"][entry]["chosen"] for k, entry in PLAN["thresholds"].items()}
    assert {k: s[k] for k in chosen} == chosen and all(isinstance(v, (int, float)) for v in chosen.values())
    assert s["cadence_days"] == LIMITS["cadence_days"] and s["starting_model"] == LIMITS["starting_model"] and set(s["specs"]) == set(CHOSEN["pool"])
    assert s["extreme_value_ratio"] == VERDICTS["values"]["extreme_value_ratio"]["chosen"]
    for name in "ABC":
        policies.check(tool.read(tool.write_config(tmp_path / name, name, s)))
    trials = pd.read_csv(study.OUT / "3_cadence_trials.csv").set_index(["model", "window"])["pinball"]
    assert all(isinstance(trials[m, s["cadence_days"]], float) for m in s["specs"]) and isinstance(trials[s["starting_model"], 0], float)
    yaml.safe_dump(s["specs"])  # study.yaml holds every value


def test_the_invented_fields_of_the_test_exist_in_the_committed_files(stages):
    real = {name: tool.read(ROOT / "reports/thesis_study" / f"{name}.yaml") for name in stages()}

    def within(made, true, where):
        for k, v in made.items():
            assert k in true and (type(v) is type(true[k]) or {type(v), type(true[k])} == {int, float}), f"{where}.{k}"
            if isinstance(v, dict):
                within(v, true[k], f"{where}.{k}")

    for name, doc in stages().items():
        within(doc, real[name], name)


@pytest.mark.parametrize("year, rows", [(2018, 1096), (2019, 1461)])
def test_every_value_comes_from_the_stage_that_chose_it(stages, tmp_path, year, rows):
    s = tool.resolve(year, PLAN, CFG, RULES, IDENTITY)
    configs = {name: tool.read(tool.write_config(tmp_path / name, name, s)) for name in "ABC"}
    for ops in configs.values():
        policies.check(ops)
        assert ops["source_nrows"] == rows and ops["model"]["name"] == CHOSEN["starting_model"]
        assert (ops["initial_validation"]["start"], ops["initial_validation"]["end"]) == (f"{year - 1}-09-11", f"{year - 1}-12-31")
    a, b, c = configs.values()
    assert a["policy"] == {"kind": "once"} and a["calibration"] is None and b["policy"] == {"kind": "scheduled", "cadence_days": 7, "extreme_value_ratio": 2.5}
    assert {k: v for k, v in c["policy"].items() if k != "models"} == {"kind": "pool", "cadence_days": 7, "extreme_value_ratio": 2.5, "comparison_days": 19, "recheck_days": 17, "shadow_days": 11, "margin_percent": 2}
    assert c["calibration"] == b["calibration"] == {"window_days": 33, "gamma": 0} and c["monitoring"]["window_days"] == 19
    # No alert that only tells people, and no PSI (protocol, change 14).
    assert c["monitoring"] == {"window_days": 19, "rules": {"upper_misses": 3}} and a["monitoring"] == b["monitoring"] == {"window_days": 19, "rules": {}}
    for name, spec in s["specs"].items():  # the loop fits exactly the models of the study
        assert quantile_model_spec(c["policy"]["models"][name], CFG["quantiles"]) == spec


def test_stages_that_do_not_belong_together_are_refused(stages, tmp_path):
    docs = stages()
    limits, cadence = docs["4_selected_thresholds"], docs["3_selected_cadence"]
    for changed in ({"4_selected_thresholds": {**limits, "cadence_days": 30}}, {"4_selected_thresholds": {**limits, "evaluated_on": ["2019-01-01", "2019-12-31"]}},
                    {"3_selected_cadence": {**cadence, "evaluated_on": ["2019-01-01", "2019-12-31"]}}, {"3_selected_cadence": {**cadence, "data_dvc_md5": "other"}},
                    {"4_selected_thresholds": {**limits, "thresholds": {**limits["thresholds"], "gate": {"chosen": "none"}}}}, {"basis/verdicts": {"values": {}}},
                    *({"basis/verdicts": {"values": {"extreme_value_ratio": {"data_dvc_md5": IDENTITY["data_dvc_md5"], **entry}}}}
                      for entry in ({}, {"chosen": None, "verdict": "failed"}, {"chosen": 3, "verdict": "failed"}, {"chosen": 3, "data_dvc_md5": "other"}))):
        stages(**changed)
        with pytest.raises(SystemExit):
            tool.resolve(2018, PLAN, CFG, RULES, IDENTITY)
    stages()
    (tmp_path / "4_selected_thresholds.yaml").unlink()
    with pytest.raises(SystemExit, match="missing"):
        tool.resolve(2018, PLAN, CFG, RULES, IDENTITY)


def test_refuses_uncommitted_code_and_2019_without_its_tag(monkeypatch):
    for name in [k for k in os.environ if k.startswith(tool.OVERRIDES)]:
        monkeypatch.delenv(name)
    answers = {"status": "", "ls-files": "", "tag": "", "rev-parse": "abc"}
    monkeypatch.setattr(study, "git", lambda *args: answers[args[0]])
    assert tool.check_commit(PLAN, 2018) == "abc"
    with pytest.raises(SystemExit, match="prod2019-protocol-v2"):
        tool.check_commit(PLAN, 2019)
    answers["tag"] = "other\nprod2019-protocol-v2"
    assert tool.check_commit(PLAN, 2019) == "abc"
    answers["status"] = " M src/bloodcast/policy.py"
    with pytest.raises(SystemExit, match="Commit these"):
        tool.check_commit(PLAN, 2018)
    answers |= {"status": "", "ls-files": "src/new.py"}
    with pytest.raises(SystemExit, match="Commit these"):
        tool.check_commit(PLAN, 2018)
    answers["ls-files"] = ""
    monkeypatch.setenv("MLFLOW_DISABLE_AGENT_HINT", "1")  # the tool sets this one itself
    assert tool.check_commit(PLAN, 2018) == "abc"
    for name in ("BLOODCAST_STORE_DIR", "BLOODCAST_SOMETHING_NEW", "MLFLOW_ARTIFACT_URI", "MLFLOW_EXPERIMENT_NAME"):
        for value in ("http://elsewhere", ""):
            monkeypatch.setenv(name, value)
            with pytest.raises(SystemExit, match=name):
                tool.check_commit(PLAN, 2018)
        monkeypatch.delenv(name)
    monkeypatch.setenv("MLFLOW_DISABLE_AGENT_HINT", "0")
    with pytest.raises(SystemExit, match="AGENT_HINT"):
        tool.check_commit(PLAN, 2018)


def test_git_check_sees_every_tracked_file_and_new_code_only(monkeypatch, tmp_path):
    """In a repository of its own: a changed document and new code stop the study, a new note does not."""
    import subprocess

    for name in [k for k in os.environ if k.startswith(tool.OVERRIDES)]:
        monkeypatch.delenv(name)
    git = lambda *args: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    monkeypatch.setattr(study, "git", git)
    for name in ("docs/a.md", "src/a.py"):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_text("a")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "x")
    (tmp_path / "note.txt").write_text("x")
    assert tool.check_commit(PLAN, 2018) == git("rev-parse", "HEAD")
    for name in ("docs/a.md", "src/new.py", "tools/new.py", "configs/new.yaml"):
        path = tmp_path / name
        old = path.read_text() if path.exists() else None
        path.parent.mkdir(exist_ok=True)
        path.write_text("changed")
        with pytest.raises(SystemExit, match=name):
            tool.check_commit(PLAN, 2018)
        path.unlink() if old is None else path.write_text(old)
    assert tool.check_commit(PLAN, 2018)


def test_a_folder_belongs_to_one_study(tmp_path):
    tool.claim(tmp_path / "o", {"commit": "a"})
    tool.claim(tmp_path / "o", {"commit": "a"})
    assert len(tool.read(tmp_path / "o" / "study.yaml")["sessions"]) == 2
    with pytest.raises(SystemExit, match="new folder"):
        tool.claim(tmp_path / "o", {"commit": "b"})
    (tmp_path / "o" / "forecasts").mkdir()
    (tmp_path / "o" / "study.yaml").unlink()
    with pytest.raises(SystemExit, match="does not say which study"):
        tool.claim(tmp_path / "o", {"commit": "b"})


def test_differences_are_found_on_their_day():
    days = pd.date_range("2018-01-01", periods=4)
    table = pd.DataFrame({"model": "a", "alert_open": False, "y_true": 7.0, **{c: 1.0 for c in tool.SHOWN}}, index=days)
    table.loc[days[0], "y_true"] = np.nan
    lost = json.dumps({"champion_pinball": 2.0, "challenger_pinball": 1.0})
    events = pd.DataFrame({"date": [days[1], days[2]], "event": ["comparison", "promote"], "model": ["a", "b"], "decision": ["propose b", "switch"], "details": ['{"scores": {"a": 2.0, "b": 1.0}}', lost]})
    expected = [{"date": days[1], "event": "comparison", "scores": {"a": 2.0, "b": 1.0}}, {"date": days[1], "event": "shadow start", "candidate": "b"},
                {"date": days[2], "event": "switch", "candidate": "b", "active_pinball": 2.0, "candidate_pinball": 1.0}]
    find = lambda loop, e=events: tool.differences(loop, e, table, expected, 1e-8)  # noqa: E731
    assert find(table).empty and find(table.assign(raw_lower=1 + 9e-9)).empty
    for column, value in (("model", "b"), ("alert_open", True), ("served_upper", 1 + 2e-8), ("raw_median", np.nan), ("y_true", 8.0)):
        loop = table.astype(object)
        loop.loc[days[3], column] = value
        assert find(loop)[["date", "what"]].values.tolist() == [[days[3], column]]
    assert find(table, events.assign(date=[days[1], days[3]]))["date"].tolist() == [days[2], days[3]]
    assert find(table, events.assign(model=["a", "c"]))["loop"].tolist() == ["switch c"]  # another candidate
    for k, wrong in ((0, '{"scores": {"a": 2.0, "b": 1.1}}'), (1, lost.replace("1.0", "1.1"))):
        assert find(table, events.assign(details=[wrong if n == k else x for n, x in enumerate(events["details"])]))["what"].tolist() == ["losses of a decision"]
    assert set(find(table.iloc[1:])["date"]) == {days[0]}
    said = pd.concat([events, pd.DataFrame({"date": [days[1]], "event": ["value_confirmed"], "decision": [None]})])
    look = lambda e, nights: tool.differences(table, e, table, expected, 1e-8, nights)[["date", "what"]].values.tolist()  # noqa: E731
    assert look(said, [days[1]]) == [] and look(said, []) == look(events, [days[1]]) == [[days[1], "confirmation"]]


@pytest.fixture
def small(tmp_path, monkeypatch, empty_mlflow):  # noqa: F811
    """Three policies over 16 nights. The day after the third has no demand, and the weekly pattern ends early. Demand of
    day 11 is really 0, and the new level is at first above 2.1 times the usual level."""
    monkeypatch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])
    from bloodcast.ops import received

    monkeypatch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": sha256[:32], "size": 1, "sha256": sha256, "file": "received.csv"})
    for name in [k for k in os.environ if k.startswith(tool.OVERRIDES)]:
        monkeypatch.delenv(name)
    y = demand(16)
    y.loc[day(1):] = (150 + 6 * np.arange(len(y.loc[day(1):]))).astype(float)
    y.loc[day(11)] = 0
    write(tmp_path / "data.csv", y, missing=[day(3)])
    (tmp_path / "holidays.yaml").write_text("holidays: []\n")
    last = day(15)
    raw_rows = len(pd.date_range(FIRST, last)) - 1
    out = tmp_path / "out"
    for name in "ABC":
        (out / "runs" / name).mkdir(parents=True)
        (out / "runs" / name / "mlflow.db").write_bytes(empty_mlflow.read_bytes())
    return out, {
        "year": 2018, "chosen_on_year": 2019, "start": str(START.date()), "end": str(last.date()), "source_rows": raw_rows, "warm_up_days": 20, "starting_model": "weekly", "cadence_days": 6,
        "alert_level": 2, "extreme_value_ratio": 2.1, "miss_window_days": 4, "comparison_days": 5, "recheck_days": 5, "shadow_days": 3, "margin_percent": 1, "calibration_days": 12, "calibration_gamma": 0.0,
        "policies": PLAN["policies"], "comparisons": PLAN["comparisons"], "agreement_tolerance": 1e-8, "fill_from_days_before": 7, "still_better_days": 5,
        "bootstrap": {"block_days": 3, "sensitivity_block_days": [2, 4], "draws": 50, "seed": 1}, "quantiles": [0.1, 0.5, 0.9], "average_lookback_days": None,
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], **LEVELS}, "holidays_file": str(tmp_path / "holidays.yaml"),
        "source": {"name": "zenodo_platelet", "path": str(tmp_path / "data.csv"), "start_date": str(FIRST.date())}, "target_series": "platelet_total",
        "specs": {m: quantile_model_spec(copy.deepcopy(v), [0.1, 0.5, 0.9]) for m, v in POOL.items()},
    }


def test_whole_study_agrees_and_goes_on_where_it_stopped(small, monkeypatch):
    from bloodcast import flows

    out, s = small
    night, ran = flows.night.fn, []

    def stops_once(ctx, d):
        if len(ran) == 9:
            ran.append("stopped")
            raise RuntimeError("the machine went down")
        ran.append((ctx.ops["store_name"], d))
        return night(ctx, d)

    monkeypatch.setattr(flows.night, "fn", stops_once)
    with pytest.raises(RuntimeError, match="went down"):
        tool.run_study(out, s)
    results = tool.run_study(out, s)
    nights = [r for r in ran if r != "stopped"]
    twice = pd.Series(nights).value_counts()
    events = results["events"][results["events"]["event"] == "value_confirmed"]
    confirmed = [(p, str(d.date())) for p, d in zip(events["policy"], events["date"])]
    # The person confirms each real value that stops B or C, and the night runs again. Nothing stops A.
    assert len(twice) == 3 * 16 and sorted(twice[twice == 2].index) == sorted(confirmed) and twice.max() == 2
    gap = events[events["details"].map(lambda d: json.loads(d)["value"] is None)]  # day 3 has no row: its night is that of day 4
    assert gap[["policy", "date"]].values.tolist() == [["B", day(4)], ["C", day(4)]]
    assert {p for p, _ in confirmed} == {"B", "C"} and ("B", str(day(12).date())) in confirmed and ("C", str(day(3).date())) in confirmed
    # A stops nobody: its person meets the same days on the list of Monday the 11th, the last one, so up to the 10th.
    days = [json.loads(d)["day"] for d in events.loc[events["policy"] == "B", "details"]]
    by_monday = [d for d in days if d <= "2018-06-10"]
    assert len(by_monday) == 7 and results["metrics"].set_index("policy").loc[["A", "B", "C"], "confirmations"].tolist() == [7, 9, 9]

    metrics = results["metrics"].set_index("policy")
    assert metrics["days"].tolist() == [15] * 4  # the day without demand is not scored, the last day is
    assert metrics.loc[["A", "B"], "fits_in_the_year"].tolist() == [0, 2] and metrics.loc["C", "switches"] >= 1 and metrics.loc["C", "pinball"] < metrics.loc["A", "pinball"]
    # The warm-up of 20 days takes one fit for A and one every six days for B and C; then comes the first model itself.
    assert metrics.loc[list("ABC"), "fits_before_the_year"].tolist() == [2, 5, 5]
    assert (metrics.loc[list("ABC"), ["fit_seconds_before_the_year", "night_seconds"]] > 0).all(axis=None) and metrics.loc[list("ABC"), "nights_timed"].tolist() == [16] * 3
    assert results["comparisons"][["policy", "against"]].values.tolist() == [["C", "A"], ["B", "A"], ["C", "B"]]
    assert {"gain_low", "gain_low_block2", "gain_low_block4"} <= set(results["comparisons"])
    assert {p.name for p in out.glob("*.csv")} == {f"{n}.csv" for n in ("daily_scores", "metrics", "monthly", "events", "comparisons", "after_switches", "differences")}
    daily = results["daily_scores"].set_index(["policy", "date"])
    assert daily.loc[("A", day(15)), "y_true"] == 150 + 6 * 14 and np.isnan(daily.loc[("C", day(3)), "pinball"])
    after, gain = results["after_switches"], results["comparisons"].set_index(["policy", "against"])["gain"]
    assert len(after) == metrics.loc["C", "switches"] and after["full_period"].all() and after["still_better"].notna().all()
    assert gain["C", "A"] == pytest.approx(metrics.loc["A", "pinball"] - metrics.loc["C", "pinball"]) and gain["C", "A"] > 0
    assert 1 <= metrics.loc["C", "alerts"] <= metrics.loc["C", "alert_days"] and set(metrics.loc[list("ABC"), "abandoned_versions"]) == {0}

    switch = {"event": "switch", "date": day(14), "candidate": "last", "active": "weekly"}
    assert tool.after_switches([switch], s, out, [])["still_better"].tolist() == [None]  # two days left of five

    pool = {m: study.read_forecasts(out / "forecasts" / f"{m}.csv") for m in s["specs"]}
    fixed = study.read_forecasts(out / "forecasts" / "weekly-once.csv")
    score = lambda f: round(study.daily_loss(f.loc[s["start"] :], s["quantiles"]).mean(), tool.STORED_DECIMALS)  # noqa: E731
    trials = pd.DataFrame([*({"model": m, "window": 6, "pinball": score(f)} for m, f in pool.items()), {"model": "weekly", "window": 0, "pinball": score(fixed)}])
    monkeypatch.setattr(study, "OUT", out)
    trials.to_csv(out / "3_cadence_trials.csv", index=False)
    tool.reconcile(pool, fixed, s)
    trials.assign(pinball=trials["pinball"] + 1e-5).to_csv(out / "3_cadence_trials.csv", index=False)
    with pytest.raises(SystemExit, match="in step 3"):
        tool.reconcile(pool, fixed, s)
    (out / "3_cadence_trials.csv").unlink()

    monkeypatch.setattr(flows.night, "fn", lambda *a: pytest.fail("a finished policy ran again"))
    spoiled, kept = out / "forecasts" / "ma7.csv", (out / "forecasts" / "ma7.csv").read_text()
    study.read_forecasts(spoiled).assign(y_true=9876.0).to_csv(spoiled, index_label="date")
    assert tool.run_study(out, s)["metrics"]["pinball"].tolist() == results["metrics"]["pinball"].tolist()  # demand comes from the source
    spoiled.write_text(kept)
    path = out / "forecasts" / "weekly.csv"
    f = study.read_forecasts(path)
    f.loc[day(1), 0.9] += 1e-6
    f.to_csv(path, index_label="date")
    (out / "metrics.csv").unlink()
    with pytest.raises(SystemExit, match=f"First: policy B, {day(1).date()}, raw_upper"):
        tool.run_study(out, s)
    assert not (out / "metrics.csv").exists()
