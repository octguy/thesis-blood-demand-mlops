"""The policy study: where its values come from, what it refuses, and one small whole study on synthetic days."""

import copy
import getpass
import hashlib
import io
import itertools
import json
import os
import subprocess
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
            "basis/verdicts": {"values": {"extreme_value_ratio": {"chosen": 2.5, "data_dvc_md5": IDENTITY["data_dvc_md5"]}}},
            "method_review/I/result": {"cadence_days": 7, "study": {"data_dvc_md5": IDENTITY["data_dvc_md5"]}},
            "method_review/II/result": {"gate": {"chosen": "G2", "tolerance": {"G2": 1.25}}, "study": {"data_dvc_md5": IDENTITY["data_dvc_md5"], "review_settings_sha256": study.file_hash(tool.REVIEW)}}}

    def save(**changed):
        for name, doc in {**docs, **changed}.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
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
    assert s["refit_gate"] == {"tolerance": tool.read(study.OUT / PLAN["refit_gate"]["file"])["gate"]["tolerance"]["G2"], "window_days": 28}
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
    (a, b, c), gate = configs.values(), {"tolerance": 1.25, "window_days": tool.read(tool.REVIEW)["part_II"]["window_days"]}
    assert a["policy"] == {"kind": "once"} and a["calibration"] is None and b["policy"] == {"kind": "scheduled", "cadence_days": 7, "extreme_value_ratio": 2.5, "refit_gate": gate}
    assert {k: v for k, v in c["policy"].items() if k != "models"} == {"kind": "pool", "cadence_days": 7, "extreme_value_ratio": 2.5, "comparison_days": 19, "recheck_days": 17, "shadow_days": 11, "margin_percent": 2, "refit_gate": gate}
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


def test_two_policies_with_equal_losses_and_other_forecasts_are_not_called_the_same():
    days, q = pd.date_range("2018-01-01", periods=40), [0.1, 0.5, 0.9]
    served = {name: pd.DataFrame({0.1: 80.0, 0.5: mid, 0.9: 120.0, "y_true": 100.0}, index=days) for name, mid in (("A", 95.0), ("B", 105.0), ("C", 105.0))}
    s = {"quantiles": q, "bootstrap": {"block_days": 3, "sensitivity_block_days": [2], "draws": 20, "seed": 1, "confidence_percent": 95}}
    assert tool.comparison(served, "B", "A", s)["verdict"] == "not told apart"
    assert tool.comparison(served, "C", "B", s)["verdict"] == "không có khác biệt nào xảy ra"


def test_the_order_of_the_pool_is_kept_and_compared(tmp_path, monkeypatch):
    """The first of two equal models wins (protocol, change 40), so a study with the pool in another order is another study."""
    pool, seen = {"ridge": {"a": 1}, "lasso": {"a": 2}}, []
    for name, answer in {"check_commit": "c", "resolve": {"specs": pool}}.items():
        monkeypatch.setattr(tool, name, lambda *a, answer=answer: answer)
    monkeypatch.setattr(study, "data_version", dict)
    monkeypatch.setattr(tool, "start", lambda out, what, *a: seen.append(what))
    monkeypatch.setattr(tool, "run_study", lambda *a: None)
    monkeypatch.setattr(tool.pd, "read_csv", lambda *a: pd.DataFrame())
    monkeypatch.setattr(sys, "argv", ["x", "--year", "2018", "--output", str(tmp_path / "o")])
    tool.main()
    assert list(seen[0]["values"]["specs"]) == ["ridge", "lasso"]
    tool.claim(tmp_path / "o", seen[0])
    assert list(tool.read(tmp_path / "o" / "study.yaml")["values"]["specs"]) == ["ridge", "lasso"]
    tool.same_study(tmp_path / "o", seen[0])
    with pytest.raises(SystemExit, match="another commit, data version or setting"):
        tool.same_study(tmp_path / "o", {"commit": "c", "values": {"specs": dict(reversed(pool.items()))}})


def test_a_folder_belongs_to_one_study(tmp_path):
    tool.claim(tmp_path / "o", {"commit": "a"})
    before = tool.digests(tmp_path / "o")
    tool.claim(tmp_path / "o", {"commit": "a"})
    assert len((tmp_path / "o" / tool.SESSIONS).read_text().splitlines()) == 2
    assert tool.digests(tmp_path / "o") == before and set(before) == {"study.yaml", "libraries.json"}  # what a fault study has hashed
    with pytest.raises(SystemExit, match="new folder"):
        tool.claim(tmp_path / "o", {"commit": "b"})
    (tmp_path / "o" / "forecasts").mkdir()
    (tmp_path / "o" / "study.yaml").unlink()
    with pytest.raises(SystemExit, match="does not say which study"):
        tool.claim(tmp_path / "o", {"commit": "b"})


@pytest.fixture
def begun(tmp_path, monkeypatch):
    """A study of a year with a tag, started in an empty folder. begin() -> what a further start says."""
    monkeypatch.setattr(tool, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(tool, "locked", lambda year: True)
    looked = []
    begin = lambda: tool.start(tmp_path / "o", {"commit": "a"}, tool.KIND, 2018, {"years": {2018: {"required_tag": "t"}}}, None, lambda: looked.append(1) or "")  # noqa: E731
    assert begin() is False
    begin.out, begin.looked = tmp_path / "o", looked
    (begin.out / "metrics.csv").write_text("a\n1\n")
    return begin


def test_a_finished_study_is_not_registered_again_with_another_seal(begun):
    finished = lambda: [r["seal_sha256"] for r in tool.ledger_lines() if r["event"] == "finished"]  # noqa: E731
    tool.write(begun.out / tool.SEAL, json.dumps(tool.digests(begun.out), indent=1))
    assert begun() is True and begun() is True  # stopped before the line: it is added, once
    first = finished()
    assert first == [tool.seal_digest(begun.out)]
    (begun.out / "metrics.csv").write_text("a\n2\n")
    tool.write(begun.out / tool.SEAL, json.dumps(tool.digests(begun.out), indent=1))
    with pytest.raises(SystemExit, match="finished before with another seal"):
        begun()
    assert finished() == first


def test_a_study_is_only_checked_with_the_libraries_it_was_made_with(begun, monkeypatch):
    tool.finish(begun.out, tool.KIND, 2018)
    assert begun() is True and begun.looked == [1]
    there = tool.installed()
    assert there["packages"]["numpy"] == np.__version__
    monkeypatch.setattr(tool, "installed", lambda: {**there, "packages": {**there["packages"], "numpy": "0.1"}})
    with pytest.raises(SystemExit, match=f"other library versions than it was started with .numpy {np.__version__} then, 0.1 now"):
        begun()
    (begun.out / tool.SEAL).unlink()
    with pytest.raises(SystemExit, match="other library versions"):  # nor gone on with
        tool.claim(begun.out, {"commit": "a"})
    assert begun.looked == [1]  # no table was made again


def test_another_machine_is_kept_beside_the_versions_and_is_no_reason_to_refuse(begun, monkeypatch):
    here = json.loads((begun.out / tool.LIBRARIES).read_text())["machine"]
    assert here == tool.machine() and set(here) == {"cpu", "cores", "architecture"} and all(here.values())
    assert not {tool.platform.node(), getpass.getuser()} & {str(v) for v in here.values()}
    monkeypatch.setattr(tool, "machine", lambda: {**here, "cpu": "another"})
    tool.refuse_other_libraries(begun.out)
    monkeypatch.setattr(tool, "machine", lambda: here)
    monkeypatch.setattr(tool.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert tool.machine()["cores"] == here["cores"] and tool.machine()["cpu"]  # a system without lscpu


def test_differences_are_found_on_their_day():
    days = pd.date_range("2018-01-01", periods=4)
    table = pd.DataFrame({"model": "a", "alert_open": False, "y_true": 7.0, **{c: 1.0 for c in tool.SHOWN}}, index=days)
    table.loc[days[0], "y_true"] = np.nan
    lost = json.dumps({"champion_pinball": 2.0, "challenger_pinball": 1.0})
    events = pd.DataFrame({"date": [days[1], days[2]], "event": ["comparison", "promote"], "model_version": ["1", "2"], "model": ["a", "b"], "decision": ["propose b", "switch"], "details": ['{"scores": {"a": 2.0, "b": 1.0}}', lost]})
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
        assert find(table, events.assign(details=[wrong if n == k else x for n, x in enumerate(events["details"])]))["what"].tolist() == ["numbers of a decision"]
    assert set(find(table.iloc[1:])["date"]) == {days[0]}


def test_a_confirmation_counts_only_for_its_day_its_number_and_once():
    """Two wrong confirmations on the right night were accepted when only the nights were compared."""
    night, right = pd.Timestamp("2018-01-02"), [("2018-01-01", 0.0), ("2017-12-30", None)]
    table = pd.DataFrame({"model": "a", "alert_open": False, "y_true": 7.0, **{c: 1.0 for c in tool.SHOWN}}, index=[night])

    def look(said, needed=right):
        events = pd.DataFrame({"date": night, "event": "value_confirmed", "model_version": "1", "model": None, "decision": None, "details": [json.dumps({"day": d, "value": v}) for d, v in said]}, index=range(len(said)))
        return tool.differences(table, events, table, [], 1e-8, {night: [(pd.Timestamp(d), v) for d, v in needed]} if needed else None)["what"].tolist()

    assert look(right) == look(right[::-1]) == look([], []) == []
    for said in ([("2018-01-01", 3.0), right[1]], [("2017-12-31", 0.0), right[1]], [right[0], ("2017-12-30", 5.0)], [*right, right[0]], right[:1], []):
        assert look(said) == ["confirmation"]
    assert look(right, []) == ["confirmation"]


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
    for name in PLAN["policies"]:
        (out / "runs" / name).mkdir(parents=True)
        (out / "runs" / name / "mlflow.db").write_bytes(empty_mlflow.read_bytes())
    return out, {
        "year": 2018, "chosen_on_year": 2019, "start": str(START.date()), "end": str(last.date()), "source_rows": raw_rows, "calendar": {"forecast_days": 16, "missing_dates": [str(day(3).date())], "scored_days": 15, "real_rows": raw_rows, "months": 1}, "warm_up_days": 20, "starting_model": "weekly", "cadence_days": 6,
        "alert_level": 2, "extreme_value_ratio": 2.1, "miss_window_days": 4, "comparison_days": 5, "recheck_days": 5, "shadow_days": 3, "margin_percent": 1, "calibration_days": 12, "calibration_gamma": 0.0,
        "policies": PLAN["policies"], "comparisons": PLAN["comparisons"], "agreement_tolerance": 1e-8, "fill_from_days_before": 7, "still_better_days": 5,
        "plain_average_days": 7, "independence": {"permutations": 50, "seed": 1}, "arima": {"season_days": 7, "skipped_days": 14}, "refit_comparison_days": 5,
        "bootstrap": {"block_days": 3, "sensitivity_block_days": [2, 4], "draws": 50, "seed": 1}, "quantiles": [0.1, 0.5, 0.9], "average_lookback_days": None,
        "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], **LEVELS}, "holidays_file": str(tmp_path / "holidays.yaml"),
        "source": {"name": "zenodo_platelet", "path": str(tmp_path / "data.csv"), "start_date": str(FIRST.date())}, "target_series": "platelet_total",
        "specs": {m: quantile_model_spec(copy.deepcopy(v), [0.1, 0.5, 0.9]) for m, v in POOL.items()},
    }


def damaged(text: str) -> dict[str, str | None]:
    """What can be left of a table: rows, columns, values or half a row are gone, or one row stands in for another."""
    lines, t = text.splitlines(True), pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    ways = {"no file": None, "header only": lines[0], "the last row lost": "".join(lines[:-1]), "the last row twice": "".join([*lines, lines[-1]]), "cut inside the last row": text[: -(len(lines[-1]) // 2) - 1]}
    if len(lines) == 1:  # a table that is rightly empty
        return {"no file": None, "no header": ""}
    if len(lines) > 2:
        ways |= {"a row for another": "".join([*lines[:-1], lines[1]]), "cut inside a row in the middle": "".join([lines[0], lines[1].split(",")[0] + "\n", *lines[2:]])}
    ways |= {f"no column {c}": t.drop(columns=c).to_csv(index=False) for c in t}
    ways |= {f"{c} emptied": t.assign(**{c: ""}).to_csv(index=False) for c in t if t[c].ne("").any()}
    return ways


def partial_results_are_not_finished(out, s, monkeypatch):
    """Before the seal, and where somebody sealed them nevertheless."""
    write, ledger = tool.write, tool.ledger().read_bytes()
    whole = {p: p.read_bytes() for p in out.glob("*.csv")}
    monkeypatch.setattr(tool, "write", lambda path, text: write(path, "".join(text.splitlines(True)[:1]) if path.name == "recommendation.csv" else text))
    with pytest.raises(SystemExit, match="recommendation.csv"):
        tool.run_study(out, s)
    assert not (out / tool.SEAL).exists()
    monkeypatch.setattr(tool, "write", write)
    assert "recommendation.csv: line 2" in tool.incomplete_tables(out, s)
    (out / "recommendation.csv").write_bytes(whole[out / "recommendation.csv"])
    assert tool.incomplete_tables(out, s) == ""
    made = tool.as_text(tool.derived(out, s))
    assert set(made) == {p.stem for p in whole}  # so every table is held against its evidence
    for name, text in made.items():
        path = out / f"{name}.csv"
        for way, left in damaged(text).items():
            path.unlink() if left is None else path.write_text(left)
            assert f"{name}.csv" in tool.unlike(out, made), (name, way)
        path.write_bytes(whole[path])
    # What an outside reviewer got through: rows of keys only, half a last row, no column with the check of the interval step.
    path = out / "interval_adjustment.csv"
    t, text = pd.read_csv(path), path.read_text()
    last = text.splitlines()[-1]
    for left in (t[["policy", "against"]].to_csv(index=False), text[: text.rindex(last)] + ",".join(f'"{x}"' for x in t.iloc[-1][["policy", "against"]]) + "\n", t.drop(columns="check_on_B").to_csv(index=False)):
        path.write_text(left)
        assert "interval_adjustment.csv" in tool.incomplete_tables(out, s)
    path.write_bytes(whole[path])
    # A forecast that a finished study lost is not computed again.
    lost = out / "forecasts" / "arima.csv"
    lost.rename(lost.with_suffix(".away"))
    write(out / tool.SEAL, "{}")
    assert "arima.csv is gone from a finished study" in tool.incomplete_tables(out, s) and not lost.exists()
    (out / tool.SEAL).unlink()
    lost.with_suffix(".away").rename(lost)
    # The command itself, on a sealed study with one of the two comparisons.
    pd.read_csv(path).iloc[:1].to_csv(path, index=False)
    write(out / tool.SEAL, json.dumps(tool.digests(out), indent=1))
    with monkeypatch.context() as patch:
        for name, answer in {"check_commit": "abc", "resolve": s}.items():
            patch.setattr(tool, name, lambda *a, answer=answer: answer)
        patch.setattr(study, "data_version", dict)
        patch.setattr(sys, "argv", ["x", "--year", "2018", "--output", str(out)])
        with pytest.raises(SystemExit, match="interval_adjustment.csv"):
            tool.main()
    path.write_bytes(whole[path])
    (out / tool.SEAL).unlink()
    assert tool.ledger().read_bytes() == ledger and {p: p.read_bytes() for p in out.glob("*.csv")} == whole


def test_whole_study_agrees_and_goes_on_where_it_stopped(small, monkeypatch):
    from bloodcast import flows

    out, s = small
    night, ran = flows.night.fn, []
    # As in a year with a tag: every finished night is in the ledger.
    monkeypatch.setattr(tool, "ledger", lambda: out.parent / "ledger.jsonl")
    monkeypatch.setattr(tool, "locked", lambda year: True)
    what, plan = tool.plain({"commit": "abc", "values": s}), {"years": {2018: {"required_tag": "locked"}}}
    begin = lambda: tool.start(out, what, tool.KIND, 2018, plan, None)  # noqa: E731
    (out / "study.yaml").write_text(yaml.safe_dump(what, sort_keys=False))  # the databases of the fixture are there already
    (out / "libraries.json").write_text(json.dumps(tool.installed()))
    assert begin() is False

    def stops_once(ctx, d):
        if len(ran) == 9:
            ran.append("stopped")
            raise RuntimeError("the machine went down")
        ran.append((ctx.ops["store_name"], d))
        return night(ctx, d)

    monkeypatch.setattr(flows.night, "fn", stops_once)
    with pytest.raises(RuntimeError, match="went down"):
        tool.run_study(out, s)
    # Half a backup: study.yaml is there and the stores are not, or are older. That is not going on.
    kept, home = tool.digests(out), out / "runs" / "A"
    for name in ("A.db", "mlflow.db", tool.EVENINGS):
        (home / name).rename(home / "away")
        with pytest.raises(SystemExit, match=f"lost a part.*policy A was finished up to {day(8).date()}, and {name} is gone.*--reason"):
            begin()
        (home / "away").rename(home / name)
    state = tool.store_state
    monkeypatch.setattr(tool, "store_state", lambda config: {**state(config), "last_run_day": str(day(7).date())})
    with pytest.raises(SystemExit, match=f"up to {day(8).date()}, and its store ends on {day(7).date()}"):
        begin()
    monkeypatch.setattr(tool, "store_state", state)
    assert tool.digests(out) == kept and begin() is False
    results = tool.run_study(out, s)
    lines = tool.ledger_lines()
    assert [(r["event"], r.get("going_on")) for r in lines if r["event"] != "progress"] == [("start", False), ("start", True), ("finished", None)]
    assert [(r["part"], r["last_night"]) for r in lines if r["event"] == "progress"] == [(p, str(day(n).date())) for p in PLAN["policies"] for n in range(16)]
    assert lines[-1]["tables"] == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob("*.csv")}
    # Finished: a further start runs nothing, writes nothing, and says so.
    whole, ledger = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}, tool.ledger().read_bytes()
    assert begin() is True
    assert whole == {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} and ledger == tool.ledger().read_bytes()
    tool.check_seal(out, 2018)
    sealed = json.loads((out / tool.SEAL).read_text())
    assert {"metrics.csv", "study.yaml", "runs/C/C.db", "runs/C/mlflow.db", "runs/C/evenings.csv", "forecasts/ma7.csv"} <= set(sealed)
    events = (out / "events.csv").read_text()
    (out / "events.csv").write_text("".join(x for x in events.splitlines(True) if "value_confirmed" not in x))
    for refused in (begin, lambda: tool.check_seal(out, 2018)):
        with pytest.raises(SystemExit, match="changed: 1 files, e.g. events.csv"):
            refused()
    (out / "events.csv").write_text(events)
    (out / tool.SEAL).rename(out.parent / "seal")
    partial_results_are_not_finished(out, s, monkeypatch)
    with pytest.raises(SystemExit, match="its seal is gone"):
        begin()
    (out.parent / "seal").rename(out / tool.SEAL)
    # Stopped while the seal was written: the half of it is no part of the next one.
    (out / f"{tool.SEAL}.part").write_text("{")
    assert tool.digests(out) == sealed
    (out / f"{tool.SEAL}.part").unlink()
    # Stopped between the seal and the ledger: the next start only adds the line.
    tool.ledger().write_text("".join(ledger.decode().splitlines(True)[:-1]))
    with pytest.raises(SystemExit, match="ledger does not know it"):
        tool.check_seal(out, 2018)
    assert begin() is True and [r["event"] for r in tool.ledger_lines()][-2:] == ["progress", "finished"]
    tool.check_seal(out, 2018)
    nights = [r for r in ran if r != "stopped"]
    twice = pd.Series(nights).value_counts()
    events = results["events"][results["events"]["event"] == "value_confirmed"]
    confirmed = [(p, str(d.date())) for p, d in zip(events["policy"], events["date"])]
    # The person confirms each real value that stops any policy but A, and the night runs again. Nothing stops A.
    assert len(twice) == len(PLAN["policies"]) * 16 and sorted(twice[twice == 2].index) == sorted(confirmed) and twice.max() == 2
    gap = events[events["details"].map(lambda d: json.loads(d)["value"] is None)]  # day 3 has no row: its night is that of day 4
    assert gap[["policy", "date"]].values.tolist() == [[p, day(4)] for p in ("S1", "S2", "B", "C")]
    assert {p for p, _ in confirmed} == {"S1", "S2", "B", "C"} and ("B", str(day(12).date())) in confirmed and ("C", str(day(3).date())) in confirmed
    # A stops nobody: its person meets the same days on the list of Monday the 11th, the last one, so up to the 10th.
    days = [json.loads(d)["day"] for d in events.loc[events["policy"] == "B", "details"]]
    by_monday = [d for d in days if d <= "2018-06-10"]
    assert len(by_monday) == 7 and results["metrics"].set_index("policy").loc[["A", "B", "C"], "confirmations"].tolist() == [7, 9, 9]

    metrics = results["metrics"].set_index("policy")
    assert metrics["days"].tolist() == [15] * (len(PLAN["policies"]) + 1)  # the day without demand is not scored, the last day is
    assert metrics.loc[["A", "B"], "fits_in_the_year"].tolist() == [0, 2] and metrics.loc["C", "switches"] >= 1 and metrics.loc["C", "pinball"] < metrics.loc["A", "pinball"]
    # The first model itself, and beside it the extra warm-up of 20 days: one fit for A, one every six days for B and C.
    assert metrics.loc[list("ABC"), "first_fits"].tolist() == [1] * 3 and metrics.loc[list("ABC"), "warm_up_fits"].tolist() == [1, 4, 4]
    assert (metrics.loc[list("ABC"), ["first_fit_seconds", "warm_up_seconds", "night_seconds"]] > 0).all(axis=None) and metrics.loc[list("ABC"), "nights_timed"].tolist() == [16] * 3
    # Evenings: the attempts that stopped are in them, and so is the loading that comes before the night's own clock.
    asked = events.groupby("policy")["date"].nunique()
    assert metrics.loc[list("ABC"), "evenings_timed"].tolist() == [16] * 3 and metrics.loc[list("ABC"), "reruns_of_real_days"].tolist() == [0, asked["B"], asked["C"]]
    stopped = pd.Series([p for p, _ in nights]).value_counts()  # one attempt of A was the machine that went down, before the night began
    assert metrics.loc[list("BC"), "attempts_timed"].tolist() == [stopped["B"], stopped["C"]] and metrics.loc["A", "attempts_timed"] == 17
    assert (metrics.loc[list("ABC"), "evening_seconds"] > metrics.loc[list("ABC"), "night_seconds"]).all()
    assert results["comparisons"][["policy", "against"]].values.tolist() == PLAN["comparisons"] == [["C", "A"], ["B", "A"], ["C", "B"], ["S1", "A"], ["S2", "S1"], ["B", "S2"]]
    # S1 is A with questions about its data, so with real data it says the same. S2 differs from it by the interval alone.
    assert results["comparisons"].set_index(["policy", "against"]).loc[("S1", "A"), "verdict"] == tool.usage.NO_DIFFERENCE and metrics.loc["S1", "confirmations"] > 0
    assert metrics.loc["S1", "raw_pinball"] == metrics.loc["S2", "raw_pinball"] == metrics.loc["A", "raw_pinball"] and metrics.loc["S2", "pinball"] != metrics.loc["A", "pinball"]
    assert {"gain_low", "gain_low_block2", "gain_low_block4"} <= set(results["comparisons"])
    assert {p.name for p in out.glob("*.csv")} == {f"{n}.csv" for n in ("daily_scores", "metrics", "monthly", "events", "comparisons", "after_switches", "differences", "replay_events", "recommendation", "interval_adjustment", "hospital", "engineer", "against_references", "refits")}
    daily = results["daily_scores"].set_index(["policy", "date"])
    assert daily.loc[("A", day(15)), "y_true"] == 150 + 6 * 14 and np.isnan(daily.loc[("C", day(3)), "pinball"])
    after, gain = results["after_switches"], results["comparisons"].set_index(["policy", "against"])["gain"]
    assert len(after) == metrics.loc["C", "switches"] and after["full_period"].all() and after["still_better"].notna().all()
    assert gain["C", "A"] == pytest.approx(metrics.loc["A", "pinball"] - metrics.loc["C", "pinball"]) and gain["C", "A"] > 0
    assert 1 <= metrics.loc["C", "alerts"] <= metrics.loc["C", "alert_days"] and set(metrics.loc[list("ABC"), "abandoned_versions"]) == {0}

    # The forecasts of A with the interval step of B (protocol, change 45): no policy of the study, and only the interval is another.
    adjusted, name = results["interval_adjustment"].set_index("against"), "A, with the interval step of B"
    assert adjusted.index.tolist() == ["A", "B"] and set(adjusted["policy"]) == {name} and name not in {*results["metrics"]["policy"], *results["comparisons"]["policy"]}
    assert (adjusted["check_on_B"] <= s["agreement_tolerance"]).all() and (adjusted["mae"] == metrics.loc["A", "mae"]).all() and (adjusted["days"] == 15).all()
    assert {"pinball", "coverage_80", "mean_width", "days_above", "gain_low_block2", "gain_low_block4", "verdict"} <= set(adjusted)
    assert metrics.loc["S2", "pinball"] == pytest.approx(adjusted.loc["A", "pinball"])  # the loop of S2 serves what change 45 computes
    for reference in "AB":
        assert adjusted.loc[reference, "gain"] == pytest.approx(metrics.loc[reference, "pinball"] - adjusted.loc[reference, "pinball"])
    assert (adjusted["mean_width"] != metrics.loc["A", "mean_width"]).all()
    loops, gaps = {p: tool.loop_results(out / "runs" / p / "ops.yaml") for p in "ABC"}, [day(3)]
    served = {p: tool.views(loops[p][0].assign(y_true=daily.loc[p, "y_true"]), s["quantiles"])["served"] for p in "AB"}
    other = {**loops, "B": (loops["B"][0].assign(served_upper=lambda t: t["served_upper"] + 1e-6), loops["B"][1])}
    with pytest.raises(SystemExit, match="does not give the interval that policy B served"):
        tool.interval_adjustment(out, s, other, served, gaps)
    assert len(results["recommendation"]) == 1

    switch = {"event": "switch", "date": day(14), "candidate": "last", "active": "weekly"}
    pool = {m: study.read_forecasts(out / "forecasts" / f"{m}.csv") for m in s["specs"]}
    late = tool.after_switches([switch], s, pool, [day(3)])
    assert late["still_better"].tolist() == late["raw_still_better"].tolist() == [None]  # two days left of five
    # The interval the new model shows after the switch is the one the loop served while it was in use.
    first = next(e for e in tool.independent(out, s)[0]["C"][1] if e["event"] == "switch")
    c = daily.loc["C"].loc[first["date"] :].iloc[: s["still_better_days"]]
    assert set(c["model"]) == {first["candidate"]} and after["new_pinball"].iloc[0] == pytest.approx(c["pinball"].mean()) and after["raw_new_pinball"].iloc[0] == pytest.approx(c["raw_pinball"].mean())
    assert after["new_pinball"].iloc[0] != after["raw_new_pinball"].iloc[0]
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
    path = out / "forecasts" / "weekly.csv"
    mark, f = path.with_suffix(".sha256"), study.read_forecasts(path)
    f.loc[day(1), 0.9] += 1e-6
    for changed, says in ((f, "not the file that was written"), (f.assign(y_true=f["y_true"] + 1), "other days, quantiles or demand"), (f.iloc[1:], "other days, quantiles or demand")):
        changed.to_csv(path, index_label="date")
        if says.startswith("other"):  # even with a digest of its own
            mark.write_text(hashlib.sha256(path.read_bytes()).hexdigest())
        with pytest.raises(SystemExit, match=says):
            tool.run_study(out, s)
    f.to_csv(path, index_label="date")
    mark.write_text(hashlib.sha256(path.read_bytes()).hexdigest())
    (out / "metrics.csv").unlink()
    with pytest.raises(SystemExit, match=f"First: policy B, {day(1).date()}, raw_upper"):
        tool.run_study(out, s)
    assert not (out / "metrics.csv").exists()


def test_the_recommendation_is_the_first_row_of_the_rule_that_is_true():
    """All 27 ways in which the three comparisons can end (protocol, change 46)."""
    better, worse, same = "clearly better", "clearly worse", "not told apart"
    s = {"policies": {"A": "once", "B": "scheduled", "C": "pool"}}
    rows, applied = {}, {1: 0, 2: 0, 3: 0, 4: 0}
    for ca, ba, cb in itertools.product((better, worse, same), repeat=3):
        t = pd.DataFrame({"policy": ["C", "B", "C"], "against": ["A", "A", "B"], "verdict": [ca, ba, cb]})
        r, = tool.recommendation(t, s).to_dict("records")
        expected = 1 if (ca, cb) == (better, better) else 2 if ba == better else 3 if ca == better else 4
        assert r["row"] == expected, (ca, ba, cb)
        assert r["worse_than_A"] == {(False, False): "không", (True, False): "B kém hơn A", (False, True): "C kém hơn A", (True, True): "B kém hơn A; C kém hơn A"}[ba == worse, ca == worse]
        assert (r["C_against_A"], r["B_against_A"], r["C_against_B"]) == (ca, ba, cb)
        rows[expected], applied[expected] = r["recommendation"], applied[expected] + 1
    assert applied == {1: 3, 2: 8, 3: 4, 4: 12} and sum(applied.values()) == 27
    assert rows == {1: "C", 2: "B, vì phần thêm của C chưa cho thấy giá trị", 3: "C tốt hơn A nhưng chưa rõ nhờ phần nào; không khuyên riêng B hay C, cần thêm dữ liệu",
                    4: "Giữ dự báo của A. Không có lý do về độ chính xác để dùng B hay C"}
    with pytest.raises(ValueError, match="Not a verdict"):
        tool.recommendation(t.assign(verdict="better"), s)


# --- the calendar, an invalid refit and the ledger --------------------------------------------------------------------
def test_the_calendar_of_the_year_is_held_against_the_data_and_the_results(small, tmp_path, monkeypatch):
    out, s = small
    tool.check_source(s)
    for wrong in ({"missing_dates": []}, {"missing_dates": [str(day(4).date())]}, {"real_rows": s["source_rows"] + 1}, {"scored_days": 16}, {"forecast_days": 15}, {"months": 2}):
        monkeypatch.setattr(tool, "run_policy", lambda *a: pytest.fail("a run began on other days than the calendar has"))
        with pytest.raises(SystemExit, match=f"{next(iter(wrong))}.*, expected"):
            tool.run_study(out, {**s, "calendar": {**s["calendar"], **wrong}})
    y = pd.Series(1.0, pd.date_range(s["start"], s["end"]))
    y[day(3)] = np.nan
    tool.check_scores(s, "x", y)
    moved = y.rename(index={day(15): day(16)})
    for bad in (y.iloc[1:], y.fillna(1), y.shift(1, fill_value=1.0), moved, pd.concat([y, y.iloc[:1]])):
        with pytest.raises(SystemExit, match="The results of x"):
            tool.check_scores(s, "x", bad)


def test_the_committed_calendar_and_who_may_read_it(stages, tmp_path):
    for year, missing, scored, rows in ((2018, [], 365, 1096), (2019, ["2019-03-01"], 364, 1460)):
        s = tool.resolve(year, PLAN, CFG, RULES, IDENTITY)
        assert s["calendar"] == {"forecast_days": 365, "missing_dates": missing, "scored_days": scored, "real_rows": rows, "months": 12}
        days, to_score = tool.expected_days(s)
        assert (len(days), len(to_score)) == (365, scored) and rows == s["source_rows"] - len(missing)
        for name in "ABC":  # the nightly loop must meet the missing day unprepared
            home = tmp_path / f"{year}{name}"
            tool.write_config(home, name, s)
            for file in ("ops.yaml", "pipeline.yaml"):
                text = (home / file).read_text()
                assert "2019-03-01" not in text and not any(k in text for k in tool.CALENDAR)


@pytest.mark.parametrize("event, details", [("refit_invalid", {"model": "m"}), ("comparison", {"model": "m", "invalid_fits": 1})])
def test_an_invalid_refit_stops_the_study(monkeypatch, tmp_path, event, details):
    config = tmp_path / "ops.yaml"
    config.write_text("store_name: B\n")
    rows = [{"date": "2018-01-02", "event": "train", "details": '{"model": "m"}'}]
    monkeypatch.setattr(tool, "query", lambda *a: rows)
    tool.refuse_invalid_refit(config)
    rows.append({"date": "2018-04-01", "event": event, "details": json.dumps(details)})
    for call in (tool.refuse_invalid_refit, tool.loop_results):
        with pytest.raises(SystemExit, match="Policy B, 2018-04-01.*change 40"):
            call(config)


def test_a_night_with_an_invalid_refit_ends_the_run_and_a_restart_does_not_pass_it(small, monkeypatch):
    out, s = small
    config = tool.write_config(out / "runs" / "B", "B", s)
    from bloodcast.ops.registry import Registry

    real = Registry.predict
    broken = lambda self, v, f: real(self, v, f) if int(v) == 1 else np.full((len(f), 3), np.nan)  # noqa: E731
    monkeypatch.setattr(Registry, "predict", broken)
    for _ in range(2):  # day 6 is the first refit day
        with pytest.raises(SystemExit, match=f"Policy B, {day(6).date()}"):
            tool.run_policy(config, s)
        assert tool.query(config, "SELECT MAX(target_date) AS d FROM forecasts") == [{"d": str(day(6).date())}]


def test_each_start_of_a_locked_year_is_in_the_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "ledger", lambda: tmp_path / "ledger.jsonl")
    what = {"commit": "abc", "data_dvc_md5": "d", "data_sha256": "s", "values": {}}
    go = lambda name, year=2019, kind="policy study", reason=None: tool.start(tmp_path / name, what, kind, year, PLAN, reason)  # noqa: E731
    go("free", 2018)
    assert not (tmp_path / "ledger.jsonl").exists()  # only a year with a tag
    go("one")
    go("one")  # goes on
    for reason in (None, " "):
        with pytest.raises(SystemExit, match="was started in .*one.*--reason"):
            go("two", reason=reason)
    assert not (tmp_path / "two").exists()
    (tmp_path / "one").rename(tmp_path / "gone")
    with pytest.raises(SystemExit, match="--reason"):  # the same name, but nothing to go on with
        go("one")
    go("two", reason="the machine lost its disk")
    go("faults", kind="fault study, day 15")  # a study of its own
    lines = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [(Path(x["folder"]).name, x["going_on"], x["reason"]) for x in lines] == [("one", False, None), ("one", True, None), ("two", False, "the machine lost its disk"), ("faults", False, None)]
    assert all((x["commit"], x["data_dvc_md5"], x["data_sha256"], x["packages"]["numpy"]) == ("abc", "d", "s", np.__version__) and x["time"] and x["python"] for x in lines)


def test_a_night_that_was_stopped_inside_its_transaction_is_undone_before_it_is_read(tmp_path):
    """The machine goes down with half a transaction in the file: SQLite must undo it, which a reader alone cannot."""
    from bloodcast.ops.store import Store

    config, db = tmp_path / "ops.yaml", tmp_path / "A.db"
    config.write_text("store_name: A")
    store = Store(db)
    store.conn.execute("INSERT INTO state (key, value) VALUES ('last_run_day', '\"2018-01-02\"')")
    store.conn.commit()
    store.conn.close()
    code = ("import os, sqlite3, sys; con = sqlite3.connect(sys.argv[1]); con.execute('PRAGMA cache_size = 1'); con.execute('CREATE TABLE more (x)'); "
            "con.executemany('INSERT INTO more VALUES (?)', [('y' * 4000,)] * 200); os._exit(1)")
    subprocess.run([sys.executable, "-c", code, str(db)])
    assert (tmp_path / "A.db-journal").exists()
    assert tool.store_state(config) == {"last_run_day": "2018-01-02"} and not (tmp_path / "A.db-journal").exists()


def test_a_ledger_line_that_was_not_finished_is_dropped_and_what_it_said_is_noted_again(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "ledger", lambda: tmp_path / "ledger.jsonl")
    monkeypatch.setattr(tool, "locked", lambda year: True)
    out, kind = tmp_path / "o", "fault study, day 15"
    go = lambda: tool.start(out, {"commit": "a"}, kind, 2019, PLAN, None)  # noqa: E731
    assert go() is False
    before = tool.ledger().read_bytes()
    tool.note(out, kind, 2019, "progress", part="B", last_night="2019-01-01")
    line = tool.ledger().read_bytes()[len(before):]
    for cut in (1, len(line) // 2, len(line) - 1):
        tool.ledger().write_bytes(before + line[:cut])
        assert len(tool.ledger_lines()) == 1
        for _ in range(2):
            tool.note_once(out, kind, 2019, part="B", last_night="2019-01-01")
        assert [r.get("last_night") for r in tool.ledger_lines()] == [None, "2019-01-01"]
    tool.ledger().write_bytes(before + b'{"half')
    assert go() is False and [r["going_on"] for r in tool.ledger_lines()] == [False, True]


def test_a_finished_part_that_was_changed_or_a_new_beginning(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "ledger", lambda: tmp_path / "ledger.jsonl")
    out, kind = tmp_path / "o", "fault study, day 15"
    go = lambda place=out, reason=None: tool.start(place, {"commit": "a"}, kind, 2019, PLAN, reason)  # noqa: E731
    assert go() is False
    (out / "case.json").write_text("1")
    tool.note(out, kind, 2019, "progress", part="case.json", sha256=hashlib.sha256(b"1").hexdigest())
    assert go() is False
    for damage in (lambda p: p.write_text("2"), lambda p: p.unlink()):
        damage(out / "case.json")
        with pytest.raises(SystemExit, match="case.json is gone or was changed"):
            go()
    # The disk was lost and the folder is begun anew, with a reason: what the first try had finished is not asked for.
    out.rename(tmp_path / "old")
    with pytest.raises(SystemExit, match="Go on there"):
        go()
    assert go(reason="the disk failed") is False and go() is False


def test_every_worktree_sees_the_same_ledger(monkeypatch, tmp_path):
    import subprocess

    run = lambda cwd, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    main = tmp_path / "main"
    main.mkdir()
    run(main, "init", "-q")
    run(main, "commit", "--allow-empty", "-qm", "x")
    run(main, "worktree", "add", "-q", str(tmp_path / "other"))
    found = set()
    for place in (main, tmp_path / "other"):
        monkeypatch.setattr(study, "ROOT", place)
        found.add(tool.ledger())
    assert found == {main / ".git" / "bloodcast-study-starts.jsonl"}


@pytest.mark.parametrize("torn", ["", "2018-", "TEXT,1,12.3"])
def test_the_time_of_a_night_that_was_lost_is_said_to_be_lost(small, monkeypatch, torn):
    """Stopped after the night was in the store, before its time was in the log or in the middle of that line."""
    out, s = small
    config = tool.write_config(out / "runs" / "B", "B", s)
    log, real, last = config.parent / tool.EVENINGS, tool.confirmed_night, []

    def stops(config, d):
        real(config, d)
        if d == day(2):
            lines = log.read_text().splitlines(True)
            log.write_text("".join(lines[:-1]) + torn.replace("TEXT", str(d.date())))
            raise KeyboardInterrupt
        last.append(d)

    monkeypatch.setattr(tool, "confirmed_night", stops)
    with pytest.raises(KeyboardInterrupt):
        tool.run_policy(config, s)
    tool.run_policy(config, s)
    monkeypatch.setattr(tool, "confirmed_night", real)
    lines = tool.evenings(config)
    assert [x for x in lines if not x[2]] == [[str(day(2).date()), "1", ""]] and len(last) == 15
    paid = tool.cost(tool.loop_results(config)[1])
    assert (paid["evenings_timed"], paid["attempts_without_a_time"]) == (15, 1) and paid["attempts_timed"] == len(lines) - 1
    assert paid["evening_seconds"] == pytest.approx(sum(float(x[2]) for x in lines if x[2]))
    before = log.read_bytes()
    tool.note_lost_time(config)
    assert log.read_bytes() == before  # said once


def test_a_torn_line_of_an_attempt_that_stopped_is_of_the_next_day(tmp_path, monkeypatch):
    config = tmp_path / "ops.yaml"
    config.write_text(yaml.safe_dump({"simulation": {"start": "2018-01-01"}}))
    for done, whole, then in ((None, "", "2018-01-01,0,\n"), ("2018-01-01", "2018-01-01,1,2.5\n", "2018-01-02,0,\n")):
        monkeypatch.setattr(tool, "store_state", lambda c, done=done: {"last_run_day": done})
        (tmp_path / tool.EVENINGS).write_text(whole + "2018-0")
        assert [",".join(x) + "\n" for x in tool.evenings(config)] == ([whole] if whole else [])
        tool.note_lost_time(config)
        assert (tmp_path / tool.EVENINGS).read_text() == whole + then


def test_a_stop_while_the_configuration_is_written_leaves_the_old_one(small, monkeypatch):
    out, s = small
    config, real = tool.write_config(out / "runs" / "B", "B", s), Path.write_text
    before = config.read_bytes()

    def half(self, text, **how):
        real(self, text[: len(text) // 2], **how)
        if self.name.startswith("ops.yaml"):
            raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Path, "write_text", half)
        tool.write_config(config.parent, "B", s)
    assert config.read_bytes() == before


def test_a_seal_without_its_line_is_not_registered_when_a_part_is_lost(begun):
    (begun.out / "case.json").write_text("1")
    tool.note(begun.out, tool.KIND, 2018, "progress", part="case.json", sha256=hashlib.sha256(b"1").hexdigest())
    (begun.out / "case.json").write_text("2")
    tool.write(begun.out / tool.SEAL, json.dumps(tool.digests(begun.out), indent=1))
    with pytest.raises(SystemExit, match="case.json is gone or was changed.*Nothing was registered"):
        begun()
    assert [r["event"] for r in tool.ledger_lines()] == ["start", "progress"]


def test_a_study_is_finished_once(begun):
    tool.finish(begun.out, tool.KIND, 2018)
    first, ledger = (begun.out / tool.SEAL).read_bytes(), tool.ledger().read_bytes()
    (begun.out / "metrics.csv").write_text("a\n2\n")
    with pytest.raises(SystemExit, match="finished before.*Nothing was sealed"):
        tool.finish(begun.out, tool.KIND, 2018)
    assert (begun.out / tool.SEAL).read_bytes() == first and tool.ledger().read_bytes() == ledger
    with tool.the_ledger() as (_, add):  # begun again in the same folder, with a reason: that one can be finished too
        add(event="start", study=tool.KIND, year=2018, folder=str(begun.out), going_on=False)
    tool.finish(begun.out, tool.KIND, 2018)
    assert [r["event"] for r in tool.ledger_lines()] == ["start", "finished", "start", "finished"]


def test_one_session_at_a_time_in_a_folder(tmp_path):
    code = "import sys; sys.path.insert(0, 'tools'); import run_policy_study as tool; from pathlib import Path\nwith tool.held(Path(sys.argv[1])): print('in')"
    other = lambda out: subprocess.run([sys.executable, "-c", code, str(out)], cwd=ROOT, capture_output=True, text=True)  # noqa: E731
    out = tmp_path / "o"
    with tool.held(out):
        assert "Another session works in" in other(out).stderr
        (out / "a").write_text("x")
    assert other(out).stdout == "in\n" and [p.name for p in out.iterdir()] == ["a"]
    with pytest.raises(SystemExit, match="refused"), tool.held(tmp_path / "new"):
        raise SystemExit("refused")
    assert not (tmp_path / "new").exists()


def test_every_machine_that_a_study_ran_on_is_kept(begun, monkeypatch):
    one = (begun.out / tool.LIBRARIES).read_bytes()
    assert begun() is False and (begun.out / tool.LIBRARIES).read_bytes() == one  # the same machine changes nothing
    here = tool.machine()
    for other in ({**here, "cpu": "another"}, {**here, "cpu": "another"}, here):
        monkeypatch.setattr(tool, "machine", lambda other=other: other)
        assert begun() is False
    kept = json.loads((begun.out / tool.LIBRARIES).read_text())
    assert kept["machine"] == here and tool.machines(kept) == [here, {**here, "cpu": "another"}] and tool.machines(json.loads(one)) == [here]


def test_the_packages_do_not_depend_on_the_order_they_are_found_in(monkeypatch):
    class Found:
        def __init__(self, name, version):
            self.metadata, self.version = {"Name": name}, version

    found = [Found("Typing_Extensions", "2"), Found("numpy", "1.10"), Found("typing-extensions", "2"), Found("numpy", "1.9"), Found(None, "7")]
    for order in (found, found[::-1]):
        monkeypatch.setattr(tool, "distributions", lambda order=order: order)
        assert tool.installed()["packages"] == {"numpy": "1.10, 1.9", "typing-extensions": "2"}
        assert list(tool.installed()["packages"]) == ["numpy", "typing-extensions"]


def test_study_keeps_the_original_confirmation_count_for_a_low_day(small):
    out, s = small
    y = demand(16)
    y.loc[day(0)] = 6
    write(s["source"]["path"], y, missing=[day(3)])
    cfg = tool.write_config(out / "runs" / "S1", "S1", s)
    tool.evening(cfg.parent, s, day(0))
    tool.begin(cfg)
    for d in (day(0), day(1)):
        tool.evening(cfg.parent, s, d)
        tool.one_night(cfg, d)
    assert not tool.query(cfg, "SELECT * FROM model_events WHERE event = 'value_confirmed'")
