"""tools/organize_mlflow.py on small synthetic stores and made-up study folders. No real result is read or scored: the decision
runs repeat what reports/thesis_study/ says, and the numbers of the study folders are invented."""

import csv
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import mlflow
import pytest
import yaml
from mlflow.entities import ViewType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import organize_mlflow as tool  # noqa: E402

NOTE = tool.NOTE
URL = "http://mlflow.example"
CONFIG = tool.read(tool.PAGES)
CURRENT = [CONFIG["pages"][k]["name"] for k in ("predictors", "models", "cadence", "thresholds", "basis")]
OLD, OLD_WITH_NOTE, UNKNOWN = "zenodo-2018-versions", "zenodo-2018-policies", "somebody-elses-study"


def result(name):
    return tool.read(tool.RESULTS / name)


def finished(client, experiment, name, tags=None, params=None, metrics=None, start=None):
    run = client.create_run(experiment, run_name=name, tags=tags or {}, start_time=start).info.run_id
    for k, v in (params or {}).items():
        client.log_param(run, k, v)
    for k, v in (metrics or {}).items():
        client.log_metric(run, k, v)
    client.set_terminated(run, "FINISHED")
    return run


def fill(uri):
    """The five current experiments with their decisions, three old ones, one unknown, one deleted before."""
    client = mlflow.MlflowClient(uri, uri)
    ids = {n: client.create_experiment(n) for n in [*CURRENT, OLD, OLD_WITH_NOTE, "thesis-checks", UNKNOWN, "deleted-long-ago"]}
    predictors, models, cadence, thresholds, basis, *_ = (ids[n] for n in CURRENT)
    limits = {k: v["chosen"] if isinstance(v, dict) else v for k, v in result("4_selected_thresholds.yaml")["thresholds"].items()}
    start, pool = result("2_selected_models.yaml")["starting_model"], list(result("2_selected_models.yaml")["pool"])
    days, alert, shadow = result("3_selected_cadence.yaml")["chosen_cadence_days"], limits["alert_level"], limits["shadow_days"]

    def decide(experiment, name, chosen, note, start=None, **tags):
        return finished(client, experiment, name, {"kind": "decision", NOTE: note, **tags}, {"chosen": chosen}, start=start)

    decide(predictors, "selected predictors, all models", json.dumps({m: v["added"] for m, v in result("1_selected_predictors.yaml")["models"].items()}), "Predictors.")
    decide(models, "starting model and pool", start, f"{start} has the lowest pinball on 2018, 9.1. Not told apart from it: ridge, lasso. Every model stays in the pool.")
    decide(cadence, "cadence decision", days, f"Chose {days}-day retraining for {start} (9.2, 5 fits). It is not told apart from no retraining (9.3): pinball lower by 0.1 (1%, 95% CI -0.2 to 0.4; negative means higher).")
    decide(thresholds, "1-alert decision", alert, "It is clearly better than no alert (saves 0.5, 95% CI 0.1 to 0.9).")
    decide(thresholds, "2-shadow decision", shadow, "It is clearly better than no shadow (lowers the share by 0.5, 95% CI 0.4 to 0.6).")
    decide(thresholds, "3-margin decision", limits["minimum_margin_percent"], f"No margin above {limits['minimum_margin_percent']}% is clearly better.")
    decide(thresholds, "4-gate decision", limits["gate"], "The 5% tolerance is dropped.")
    values = result("basis/verdicts.yaml")["values"]
    decide(thresholds, "5-calibration decision", limits["calibration_window_days"], f"The adjustment brings coverage closer to {values['interval_percent']['chosen']}%: coverage 0.81 with it and 0.75 without.")
    decide(thresholds, "6-recheck decision", alert, "The choice of test 1 stands.")
    for i, m in enumerate(pool):
        finished(client, thresholds, f"{m} · level {alert}, shadow {shadow}, margin {limits['minimum_margin_percent']}%, recheck {limits['recheck_days']}", {"kind": "trial"}, {"starting_model": m}, {"switches": int(m != start), "pinball": 9 + i})
    finished(client, thresholds, f"{start} · no alert", {"kind": "trial"}, {"starting_model": start}, {"switches": 0, "pinball": 9 + pool.index(start)})
    for test in ("monitor_days", "recheck_days", "interval_percent", "extreme_value_ratio"):
        # made twice: only the newest counts
        decide(basis, f"{test} decision", "an older answer", "Old.", start=1_000, test=test, verdict="cannot tell apart")
        decide(basis, f"{test} decision", values[test]["chosen"], "New.", start=2_000, test=test, verdict=values[test]["verdict"])
    client.set_experiment_tag(predictors, NOTE, "Written by a person.")
    client.set_experiment_tag(ids[OLD_WITH_NOTE], NOTE, "An old description.")
    for name in (OLD, OLD_WITH_NOTE, UNKNOWN):
        finished(client, ids[name], "a run", metrics={"pinball": 4.25}, params={"a": "b"})
    client.delete_run(finished(client, ids[OLD], "deleted before", metrics={"pinball": 5.5}))
    client.delete_experiment(ids["deleted-long-ago"])
    client.create_registered_model("recovered_replay_dev2018", description="What it was.")
    client.create_registered_model("platelet_total_forecast_dev2018")


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    path = tmp_path_factory.mktemp("template") / "store.db"
    fill(f"sqlite:///{path}")
    return path


class Lab:
    """A copy of the store, and the tool on it."""

    def __init__(self, folder, template):
        self.folder, self.db = folder, folder / "store.db"
        shutil.copyfile(template, self.db)
        self.uri, self.n = f"sqlite:///{self.db}", 0
        self.client = mlflow.MlflowClient(self.uri, self.uri)

    def backup(self):
        self.n += 1
        copy, record = self.folder / f"backup{self.n}.db", self.folder / f"backup{self.n}.sha256"
        with closing(sqlite3.connect(self.db)) as a, closing(sqlite3.connect(copy)) as b:
            a.backup(b)
        record.write_text(f"{hashlib.sha256(copy.read_bytes()).hexdigest()}  {copy}\n")
        return record

    def run(self, *args):
        tool.main(["--tracking-uri", self.uri, "--mlflow-url", URL, *map(str, args)])

    def apply(self, *args):
        record = self.backup()
        self.run("--apply", "--backup-record", record, *args)
        return record.with_name(f"{record.name}.undo.json")

    def dump(self):
        """Everything a person can see, except the two times that MLflow sets itself when something is archived or changed."""
        with closing(sqlite3.connect(self.db)) as db:
            return {name: sorted(map(repr, db.execute(q))) for name, q in {
                "experiments": "SELECT experiment_id, name, lifecycle_stage, artifact_location FROM experiments", "experiment tags": "SELECT * FROM experiment_tags",
                "runs": "SELECT run_uuid, name, lifecycle_stage, status, start_time, end_time FROM runs", "run tags": "SELECT * FROM tags",
                "metrics": "SELECT * FROM metrics", "params": "SELECT * FROM params", "models": "SELECT name, description FROM registered_models", "model tags": "SELECT * FROM registered_model_tags"}.items()}

    def experiment(self, name):
        return self.client.get_experiment_by_name(name)

    def note(self, name):
        return self.experiment(name).tags[NOTE]

    def runs(self, name):
        return {r.info.run_name: r for r in self.client.search_runs([self.experiment(name).experiment_id])}


@pytest.fixture
def lab(tmp_path, template, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the artifacts of an sqlite store go to ./mlruns
    return Lab(tmp_path, template)


# --- invented study folders -------------------------------------------------------------------------------------------
FAULTS = list(CONFIG["faults"])


def table(folder, name, rows):
    with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]) if rows else ["empty"])
        writer.writeheader()
        writer.writerows(rows)


def seal(folder):
    (folder / "seal.json").write_text(json.dumps(tool.digests(folder)))


def policy_folder(path, year=2018, verdict="not told apart"):
    path.mkdir()
    plan = tool.read(tool.STUDIES)["years"][year]
    first, last = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
    names, days = ["A", "B", "C", "average"], [first + timedelta(i) for i in range((last - first).days + 1)]
    table(path, "metrics", [{"policy": n, "pinball": 1.234567890123 + i, "coverage_80": 0.5, "days": plan["scored_days"], "switches": "" if n == "average" else i, "fits_in_the_year": "" if n == "average" else 4} for i, n in enumerate(names)])
    table(path, "comparisons", [{"policy": a, "against": b, "gain": -0.0123456789, "gain_low": -0.5, "gain_high": 0.25, "verdict": verdict} for a, b in (("C", "A"), ("B", "A"), ("C", "B"))])
    table(path, "daily_scores", [{"policy": n, "date": d, "pinball": 1} for n in names for d in days])
    table(path, "monthly", [{"policy": n, "month": m, "pinball": 1} for n in names for m in range(12)])
    for name in ("differences", "events", "after_switches", "replay_events"):
        table(path, name, [])
    (path / "sessions.log").write_text("2026-12-01T01:02:03+00:00\n")
    values = {"year": year, "start": plan["start"], "end": plan["end"], "policies": {"A": "once", "B": "scheduled", "C": "pool"}, "quantiles": [0.1, 0.5, 0.9],
              "comparisons": [["C", "A"], ["B", "A"], ["C", "B"]], "calendar": {"scored_days": plan["scored_days"]}, "alert_level": 7}
    (path / "study.yaml").write_text(yaml.safe_dump({"commit": "f" * 40, "data_sha256": "invented", "data_dvc_md5": "invented", "values": values}))
    seal(path)
    return path


def fault_folder(path, policy, day=15):
    path.mkdir()
    known, main = tool.read(policy / "study.yaml"), {"A": "weekly", "B": "system", "C": "system"}
    table(path, "cases", [{"policy": p, "check": "" if (f, m) == ("missing day", 3) else c, "fault": f, "not_injected": "that day is missing already" if (f, m) == ("missing day", 3) else ""} for p, c in main.items() for f in FAULTS for m in range(12)])
    table(path, "summary", [{"policy": p, "check": c, "fault": f, "injected": 12, "recovered": 11, "wrong_days": 7 if p == "B" else 5, "missing_days": 1, "largest_error": 3.21, "last_bad_day": "2018-02-03"} for p, c in main.items() for f in FAULTS])
    table(path, "criteria", [{"goal": "Phát hiện: đủ, đúng/lúc", "policy": "B", "hits": 11, "of": 12, "result": "failed"}, {"goal": "Độ chính xác", "policy": "C", "hits": "", "of": "", "result": "report"}, {"goal": "Cả bảng", "policy": "all", "hits": 0, "of": 1, "result": "failed"}])
    table(path, "verdicts", [{"policy": p, "fault": f, "verdict": "" if f == "total" else "ít thiệt hại hơn"} for p in "BC" for f in [*FAULTS, "total"]])
    for name in ("faults", "outages", "nights", "restored", "false_stops", "wrong_days", "script_time"):
        table(path, name, [])
    (path / "sessions.log").write_text("2026-12-02T01:02:03+00:00\n")
    content = hashlib.sha256(json.dumps(tool.digests(policy)).encode()).hexdigest()
    (path / "study.yaml").write_text(yaml.safe_dump({**known, "faults": FAULTS, "fault_day_of_month": day, "day_of_the_month": f"main (day {day})", "policy_study": {"commit": known["commit"], "content_sha256": content}}))
    seal(path)
    return path


@pytest.fixture
def studies(tmp_path):
    policy = policy_folder(tmp_path / "INVENTED_policy_2018")
    return ["--policy-study", policy, "--fault-study", fault_folder(tmp_path / "INVENTED_faults_2018", policy)]


# --- the tests --------------------------------------------------------------------------------------------------------
def test_dry_run_changes_nothing(lab, studies, capsys):
    before = lab.db.read_bytes()
    lab.run(*studies)
    out = capsys.readouterr().out
    assert lab.db.read_bytes() == before
    assert "archive 'zenodo-2018-versions' (1 runs, and 1 that were deleted before)" in out and "Nothing was changed" in out
    assert repr(UNKNOWN) in out.split("left alone:")[1]


def test_apply_twice_is_stable_and_undo_gives_back_the_same_store(lab, studies, capsys):
    before = lab.dump()
    journal = lab.apply(*studies)
    after = lab.dump()
    # nothing that was there was rewritten
    for name in ("metrics", "params", "run tags"):
        assert set(before[name]) <= set(after[name])
    stages = {e.name: e.lifecycle_stage for e in lab.client.search_experiments(ViewType.ALL)}
    assert {n for n, s in stages.items() if s == "active"} == {*CURRENT, UNKNOWN, "0. Bắt đầu ở đây", "6. Chính sách và lỗi 2018"}
    assert stages["Default"] == stages[OLD] == "deleted" and "7. Thử cuối 2019" not in stages
    assert not {NOTE, tool.PAGE, tool.PURPOSE} & set(lab.experiment(UNKNOWN).tags)
    old = lab.experiment(OLD_WITH_NOTE)
    assert old.tags[tool.REPLACED] and old.tags[NOTE].endswith("Ghi chú cũ:\n\nAn old description.")

    capsys.readouterr()
    copies = lab.n
    lab.run("--apply", *studies)  # nothing to do, so it does not even ask for a backup
    assert "already in order" in capsys.readouterr().out and lab.dump() == after and lab.n == copies

    lab.run("--undo", journal)
    assert lab.dump() == after
    lab.run("--undo", journal, "--apply")
    undone = lab.dump()
    new = {i for i, e in ((e.experiment_id, e) for e in lab.client.search_experiments(ViewType.ALL)) if tool.PAGE in e.tags and e.name not in CURRENT}
    assert len(new) == 2 and all(lab.client.get_experiment(i).lifecycle_stage == "deleted" for i in new)
    assert set(before["experiments"]) == {x for x in undone["experiments"] if x.split("'")[1] not in new and x.strip("(").split(",")[0].strip("'") not in new}
    assert before["experiment tags"] == [x for x in undone["experiment tags"] if not any(repr(i) in x or x.endswith(f" {i})") for i in new)]
    mine = {r.info.run_id for i in new for r in lab.client.search_runs([i], run_view_type=ViewType.ALL)}
    for name in ("runs", "run tags", "metrics", "params"):
        assert before[name] == [x for x in undone[name] if not any(i in x for i in mine)], name
    assert before["models"] == undone["models"] and before["model tags"] == undone["model tags"]

    lab.apply(*studies)  # and it can be done again, without a second import
    capsys.readouterr()
    lab.run(*studies)
    assert "already in order" in capsys.readouterr().out
    assert len(lab.runs("6. Chính sách và lỗi 2018")) == 1 + 4 + 1 + len(FAULTS)


def test_undo_keeps_what_somebody_wrote_since_and_can_bring_back_one_experiment(lab, capsys):
    journal = lab.apply()
    lab.run("--undo", journal, "--only", OLD, "--apply")
    assert lab.experiment(OLD).lifecycle_stage == "active" and tool.PURPOSE not in lab.experiment(OLD).tags
    assert [r.info.run_name for r in lab.client.search_runs([lab.experiment(OLD).experiment_id])] == ["a run"]
    assert lab.experiment(OLD_WITH_NOTE).lifecycle_stage == "deleted"
    lab.client.set_experiment_tag(lab.experiment(CURRENT[1]).experiment_id, NOTE, "Newer words of a person.")
    with pytest.raises(SystemExit):
        lab.run("--undo", journal, "--apply")
    assert "somebody changed mlflow.note.content" in capsys.readouterr().out
    assert lab.note(CURRENT[1]) == "Newer words of a person." and lab.note(CURRENT[0]) == "Written by a person."


def test_pages_say_what_the_decisions_say(lab, studies):
    lab.apply(*studies)
    start, limits = lab.note("0. Bắt đầu ở đây"), result("4_selected_thresholds.yaml")["thresholds"]
    assert f"{limits['alert_level']['chosen']} trong {limits['monitor_days']['chosen']} ngày" in start and "9,1; 2 mô hình khác chưa phân biệt được" in start
    assert "Grafana, không dùng MLflow" in start and f"{URL}/#/experiments/{lab.experiment(CURRENT[3]).experiment_id}/runs?viewStateShareKey=decisions" in start
    assert "NEW" not in start and "{" not in start
    guide = lab.runs("0. Bắt đầu ở đây")
    assert guide["1 · Đọc trang này"].data.tags[NOTE] == start.split(tool.END)[0].strip()
    assert f"/experiments/{lab.experiment(OLD).experiment_id}/runs?workflowType=machine_learning&lifecycleFilter=Deleted" in guide["2 · Kho lưu trữ: các thí nghiệm cũ"].data.tags[NOTE]
    for name in CURRENT:
        tags = lab.experiment(name).tags
        view = json.loads(json.loads(tags["mlflow.sharedViewState.decisions"])["state"])
        assert "tags.kind = 'decision'" in json.dumps(view) and "mlflow.sharedViewState.trials" in tags and "**Giới hạn" in tags[NOTE]
    assert "không được chứng minh là tối ưu" in lab.note(CURRENT[3]) and "Chưa phân biệt được".lower() in lab.note(CURRENT[2])


def test_pages_come_first_in_the_list_in_their_order(lab, studies):
    lab.apply(*studies)
    wanted = ["0. Bắt đầu ở đây", *CURRENT, "6. Chính sách và lỗi 2018"]
    assert [e.name for e in lab.client.search_experiments(order_by=["last_update_time DESC"])][:len(wanted)] == wanted


def test_imported_numbers_are_those_of_the_tables(lab, studies):
    lab.apply(*studies)
    runs, policy, faults = lab.runs("6. Chính sách và lỗi 2018"), studies[1], studies[3]
    for row in tool.rows(policy / "metrics.csv"):
        run = next(r for r in runs.values() if r.data.tags.get("policy") == row["policy"])
        assert run.data.metrics == {k: float(v) for k, v in row.items() if k != "policy" and v != ""}
    for fault in FAULTS:
        run = next(r for r in runs.values() if r.data.tags.get("fault") == fault)
        wanted = {f"{r['policy']} {r['check']}/{k}": float(r[k]) for r in tool.rows(faults / "summary.csv") if r["fault"] == fault for k in ("injected", "recovered", "wrong_days", "missing_days", "largest_error")}
        assert run.data.metrics == wanted
    main = runs["1 · So sánh A, B, C năm 2018"]
    assert main.data.metrics["C vs A/gain"] == -0.0123456789 and main.data.tags["verdict C vs A"] == "not told apart"
    assert main.data.tags["study_started"] == "2026-12-01T01:02:03+00:00" and main.data.tags["study_commit"] == "f" * 40 and main.data.tags["imported"] == "true"
    assert main.data.tags["study_folder_sha256"] == hashlib.sha256(json.dumps(tool.digests(policy)).encode()).hexdigest()
    assert abs(main.info.start_time / 1000 - main.info.end_time / 1000) < 60 and main.data.tags["import_date"][:10] >= "2026"
    copied = Path(lab.client.download_artifacts(main.info.run_id, "study", str(lab.folder)))
    assert {p.name for p in copied.iterdir()} >= {"metrics.csv", "comparisons.csv", "study.yaml", "seal.json"}
    assert all(p.read_bytes() == (policy / p.name).read_bytes() for p in copied.iterdir())
    note = lab.note("6. Chính sách và lỗi 2018")
    assert "chưa thấy B hoặc C dự báo chính xác hơn A" in note and "0/1 dòng đạt" in note and "**Có nhiều ngày sai hơn A:** B ở lỗi" in note and "một lần chạy chính sách khác" not in note


@pytest.mark.parametrize("spoil, why", [
    (lambda p: (p / "metrics.csv").write_text((p / "metrics.csv").read_text().replace("1.23", "1.22", 1)), "differ from seal.json"),
    (lambda p: (p / "comparisons.csv").unlink(), "missing"),
    (lambda p: (p / "more.csv").write_text("a\n"), "differ from seal.json"),
    (lambda p: (p / "work").mkdir(), "work/"),
    (lambda p: (p / "seal.json").unlink(), "no seal.json"),
    (lambda p: ((p / "daily_scores.csv").write_text("\n".join((p / "daily_scores.csv").read_text().splitlines()[:-1])), seal(p)), "days are missing"),
])
def test_an_unfinished_or_changed_folder_is_refused(lab, studies, spoil, why):
    before = lab.dump()
    spoil(studies[1])
    with pytest.raises(SystemExit, match=why):
        lab.apply(*studies)
    assert lab.dump() == before


def test_a_fault_study_that_lacks_a_month_or_says_so_itself_is_refused(lab, studies):
    folder = studies[3]
    cases = (folder / "cases.csv").read_text()
    (folder / "cases.csv").write_text("\n".join(cases.splitlines()[:-1]))
    seal(folder)
    with pytest.raises(SystemExit, match="does not have 12 cases"):
        lab.run(*studies)
    (folder / "cases.csv").write_text(cases)
    (folder / "criteria.csv").write_text((folder / "criteria.csv").read_text().replace("all,0,1,failed", "all,0,1,chưa đủ"))
    seal(folder)
    with pytest.raises(SystemExit, match="evidence is missing"):
        lab.run(*studies)


def test_a_study_from_before_the_seal_needs_a_flag_and_another_study_is_not_put_beside_it(lab, studies, tmp_path):
    (studies[1] / "seal.json").unlink()
    lab.apply(*studies[:2], "--allow-unsealed")
    assert lab.runs("6. Chính sách và lỗi 2018")["1 · So sánh A, B, C năm 2018"].data.tags["study_seal"].startswith("none")
    with pytest.raises(SystemExit, match="already holds another policy study"):
        lab.run("--policy-study", policy_folder(tmp_path / "INVENTED_other", verdict="clearly better"))


def test_the_2019_page_with_an_invented_study(lab, tmp_path, monkeypatch):
    """The numbers of this folder are made up. Without the tag and the ledger of the locked year it is refused."""
    folder = policy_folder(tmp_path / "INVENTED_policy_2019", 2019)
    with pytest.raises(SystemExit, match="counts only from the commit tagged prod2019-protocol-v2"):
        lab.run("--policy-study", folder)
    monkeypatch.setattr(tool, "tags_of", lambda commit: ["prod2019-protocol-v2"])
    with pytest.raises(SystemExit, match="counts only from"):
        lab.run("--policy-study", folder)
    monkeypatch.setattr(tool, "in_ledger", lambda digest: digest == hashlib.sha256((folder / "seal.json").read_bytes()).hexdigest())
    lab.apply("--policy-study", folder)
    note = lab.note("7. Thử cuối 2019")
    assert "chưa thấy B hoặc C dự báo chính xác hơn A" in note and "đã xem năm 2019 trước đó" in note and "một năm thử" in note
    assert lab.experiment("6. Chính sách và lỗi 2018") is None
    assert "Chưa thấy B hoặc C dự báo chính xác hơn A" in lab.note("0. Bắt đầu ở đây")
    assert lab.runs("7. Thử cuối 2019")["1 · So sánh A, B, C năm 2019"].data.tags["study_git_tag"] == "prod2019-protocol-v2"


def spoiled_records(lab):
    good = lab.backup()
    digest, path = good.read_text().split()
    other = lab.folder / "other"
    yield lab.folder / "no-such-file", "does not exist"
    for name, text, why in (("a", f"{'0' * 64}  {path}\n", "does not match"), ("b", f"{digest}  {path}x\n", "does not exist"), ("c", "yes, I made a backup\n", "not one line"),
                            ("d", f"{hashlib.sha256(lab.db.read_bytes()).hexdigest()}  {lab.db}\n", "is the store itself")):
        record = other.with_suffix(f".{name}")
        record.write_text(text)
        yield record, why
    text = other.with_suffix(".txt")
    text.write_text("not a database" * 100)
    record = other.with_suffix(".e")
    record.write_text(f"{hashlib.sha256(text.read_bytes()).hexdigest()}  {text}\n")
    yield record, "not a sound SQLite database"


def test_apply_needs_a_sound_backup_of_this_state(lab):
    before = lab.dump()
    with pytest.raises(SystemExit, match="needs --backup-record"):
        lab.run("--apply")
    for record, why in spoiled_records(lab):
        with pytest.raises(SystemExit, match=why):
            lab.run("--apply", "--backup-record", record)
    assert lab.dump() == before
    stale = lab.backup()
    lab.client.create_run(lab.experiment(UNKNOWN).experiment_id)
    with pytest.raises(SystemExit, match="same runs"):
        lab.run("--apply", "--backup-record", stale)
    lab.client.create_experiment("made after the backup")
    with pytest.raises(SystemExit, match="same experiments"):
        lab.run("--apply", "--backup-record", stale)


def test_production_is_refused(lab):
    production = yaml.safe_load(tool.track_zenodo.PRODUCTION_CONFIG.read_text(encoding="utf-8"))
    lab.client.create_registered_model(production["registered_model"])
    with pytest.raises(SystemExit, match="holds Production"):
        lab.run()
    lab.client.delete_registered_model(production["registered_model"])
    lab.client.create_experiment(production["experiment"])
    with pytest.raises(SystemExit, match="holds Production"):
        lab.run()


def test_a_missing_or_doubtful_decision_stops_the_tool(lab):
    experiment = lab.experiment(CURRENT[2]).experiment_id
    run = lab.client.search_runs([experiment])[0]
    lab.client.set_tag(run.info.run_id, NOTE, "Something else was found.")
    with pytest.raises(SystemExit, match="not worded as expected"):
        lab.run()
    finished(lab.client, experiment, "cadence decision", {"kind": "decision"}, {"chosen": 7})
    with pytest.raises(SystemExit, match="has 2 finished decision runs"):
        lab.run()
    for r in lab.client.search_runs([experiment]):
        lab.client.delete_run(r.info.run_id)
    with pytest.raises(SystemExit, match="has 0 finished decision runs"):
        lab.run()


def test_an_interrupted_apply_can_be_undone_or_finished(lab, studies, monkeypatch, capsys):
    before, original, count = lab.dump(), mlflow.MlflowClient.log_artifact, iter(range(100))

    def breaks(*args, **kwargs):
        if next(count) == 3:
            raise ConnectionError("cut")
        return original(*args, **kwargs)

    monkeypatch.setattr(mlflow.MlflowClient, "log_artifact", breaks)
    with pytest.raises(ConnectionError):
        lab.apply(*studies)
    journal = sorted(lab.folder.glob("*.undo.json"))[-1]
    assert json.loads(journal.read_text())["finished"] is None
    lab.apply(*studies)
    runs = lab.client.search_runs([lab.experiment("6. Chính sách và lỗi 2018").experiment_id], run_view_type=ViewType.ALL)
    assert sorted(r.info.lifecycle_stage for r in runs if r.info.run_name.startswith("1 ·")) == ["active", "deleted"]
    for journal in sorted(lab.folder.glob("*.undo.json"), reverse=True):
        lab.run("--undo", journal, "--apply")
    after = lab.dump()
    assert before["models"] == after["models"] and set(before["experiments"]) <= set(after["experiments"]) and set(before["experiment tags"]) <= set(after["experiment tags"])
    assert all(e.lifecycle_stage == "deleted" for e in lab.client.search_experiments(ViewType.ALL) if tool.PAGE in e.tags)


def test_registered_models_load_after_their_experiment_is_archived(lab):
    sklearn = pytest.importorskip("mlflow.sklearn")
    from sklearn.dummy import DummyRegressor
    was = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(lab.uri)
    try:
        with mlflow.start_run(experiment_id=lab.experiment(OLD).experiment_id):
            for name in ("platelet_total_forecast_dev2018", "recovered_replay_dev2018"):
                sklearn.log_model(DummyRegressor().fit([[0.0], [1.0]], [2.0, 4.0]), name="model", registered_model_name=name, pip_requirements=["scikit-learn"], serialization_format="cloudpickle")
                lab.client.set_registered_model_alias(name, "champion", 1)
        lab.apply()
        assert lab.experiment(OLD).lifecycle_stage == "deleted"
        for name in ("platelet_total_forecast_dev2018", "recovered_replay_dev2018"):
            assert sklearn.load_model(f"models:/{name}@champion").predict([[0.0]])[0] == 3.0
        marked = lab.client.get_registered_model("recovered_replay_dev2018")
        assert marked.description.startswith("Lịch sử") and marked.description.endswith("What it was.") and tool.GENERATION in marked.tags and {k: str(v) for k, v in marked.aliases.items()} == {"champion": "1"}
        assert not lab.client.get_registered_model("platelet_total_forecast_dev2018").tags
    finally:
        mlflow.set_tracking_uri(was)
