"""tools/organize_mlflow.py on small synthetic stores and made-up study folders. The decision runs repeat what the committed
results in reports/thesis_study/ say, and the numbers of the study folders are invented. Most tests replace the acceptance
checks of the study runners, which need a whole study; `ran` is a small whole one, and is accepted or refused for real."""

import csv
import hashlib
import json
import os
import re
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
from test_fault_study import FAULT_DAY, IDENTITY, ran  # noqa: F401  (fixture)
from test_policies import empty_mlflow  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import organize_mlflow as tool  # noqa: E402

nightly, FINAL_YEAR, PUBLIC = tool.nightly, tool.final_year, tool.public_data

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


def table_row(name, **where):
    return next(r for r in tool.rows(tool.RESULTS / f"{name}.csv") if all(r[k] == str(v) for k, v in where.items()))


def four(*numbers):
    return tuple(f"{float(n):.4f}" for n in numbers)


def fill(uri, files=None):
    """The five current experiments with their decisions, three old ones, one unknown, one deleted before."""
    client = mlflow.MlflowClient(uri, uri)
    ids = {n: client.create_experiment(n, artifact_location=files and f"{files}/{i}") for i, n in enumerate( [*CURRENT, OLD, OLD_WITH_NOTE, "thesis-checks", UNKNOWN, "deleted-long-ago"])}
    predictors, models, cadence, thresholds, basis, *_ = (ids[n] for n in CURRENT)
    limits = {k: v["chosen"] for k, v in result("4_selected_thresholds.yaml")["thresholds"].items()}
    start, pool = result("2_selected_models.yaml")["starting_model"], list(result("2_selected_models.yaml")["pool"])
    alert, shadow, margin = limits["alert_level"], limits["shadow_days"], limits["minimum_margin_percent"]

    def decide(experiment, name, chosen, note, start=None, **tags):
        return finished(client, experiment, name, {"kind": "decision", NOTE: note, **tags}, {"chosen": chosen}, start=start)

    decide(predictors, "selected predictors, all models", json.dumps({m: v["added"] for m, v in result("1_selected_predictors.yaml")["models"].items()}), "Predictors.", round="final")
    close = [r["model"] for r in tool.rows(tool.RESULTS / "2_model_trials.csv") if "not told apart from the starting" in r["outcome"]]
    decide(models, "starting model and pool", start, f"{start} has the lowest pinball on 2018, {four(table_row('2_model_trials', step='score', model=start)['pinball'])[0]}. Not told apart from it: {', '.join(close)}. Every model stays in the pool.", step="score on 2018")
    c = result("3_selected_cadence.yaml")
    one = c["starting_model_summary"]
    made, never, gain, low, high = four(*(one[k] for k in ("chosen_pinball", "no_retrain_pinball", "vs_no_retrain_gain", "vs_no_retrain_gain_low", "vs_no_retrain_gain_high")))
    decide(cadence, "cadence decision", c["chosen_cadence_days"], f"Chose {c['chosen_cadence_days']}-day retraining for {start} ({made}, {one['chosen_fits']} fits). It is not told apart from no retraining ({never}): pinball lower by {gain} (1%, 95% CI {low} to {high}; negative means higher).")
    row = table_row("4_alert", option=alert, role="decision")
    decide(thresholds, "1-alert decision", alert, "It is clearly better than no alert (saves {}, 95% CI {} to {}).".format(*four(row["vs_first_gain"], row["vs_first_gain_low"], row["vs_first_gain_high"])), test="1-alert")
    row = table_row("4_shadow_defects", shadow_days=shadow, group="all", defect="all")
    decide(thresholds, "2-shadow decision", shadow, "It is clearly better than no shadow (lowers the share by {}, 95% CI {} to {}).".format(*four(row["vs_none_gain"], row["vs_none_gain_low"], row["vs_none_gain_high"])), test="2-shadow")
    decide(thresholds, "3-margin decision", margin, f"No margin above {margin}% is clearly better.", test="3-margin")
    decide(thresholds, "4-gate decision", limits["gate"], "The 5% tolerance is dropped.", test="4-gate")
    values = {**result("basis/verdicts.yaml")["values"], **{f"extra {k}": v for k, v in result("basis/extra_verdicts.yaml")["values"].items()}}
    covered = four(*(table_row("4_calibration", window_days=w)["coverage_80"] for w in (limits["calibration_window_days"], "none")))
    decide(thresholds, "5-calibration decision", limits["calibration_window_days"], f"The adjustment brings coverage closer to {values['interval_percent']['chosen']}%: coverage {covered[0]} with it and {covered[1]} without.", test="5-calibration")
    decide(thresholds, "6-recheck decision", alert, "The choice of test 1 stands.", test="6-recheck")
    for m in pool:
        row = table_row("4_margin", option=margin, start=m)
        finished(client, thresholds, f"{m} · level {alert}, shadow {shadow}, margin {margin}%, recheck {limits['recheck_days']}", {"kind": "trial", "test": "3-margin"}, {"starting_model": m}, {k: float(row[k]) for k in ("switches", "pinball")})
    row = table_row("4_alert", option="none", start=start)
    finished(client, thresholds, f"{start} · no alert", {"kind": "trial", "test": "1-alert"}, {"starting_model": start}, {k: float(row[k]) for k in ("switches", "pinball")})
    decide(basis, "interval_percent decision", "an older answer", "Old.", start=1_000, test="interval_percent", verdict="cannot tell apart")
    for test, v in values.items():
        decide(basis, f"{test} decision", v["chosen"], "0 of 45 chosen values stand at the end." if test == "extra ends_of_lists" else "New.", start=2_000, test=test, verdict=v["verdict"])
    broken = client.create_run(cadence, run_name="broken decision", tags={"kind": "decision"}).info.run_id
    client.set_terminated(broken, "FAILED")
    decide(predictors, "a check that failed", "nothing", "It failed.", verdict="failed")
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
        self.address = self.uri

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
    """Without the wait for 2019 and with the runners' checks answered; the tests about those put them back."""
    data = tmp_path / "INVENTED_public.csv"
    data.write_text("invented\n")
    monkeypatch.setattr(tool, "final_year", lambda studies: "")
    monkeypatch.setattr(tool, "public_data", lambda: {"data_dvc_md5": hashlib.md5(b"invented\n").hexdigest(), "data_dvc_folder_md5": "folder"})
    monkeypatch.setattr(tool.study, "DATA", data)
    monkeypatch.setattr(nightly, "incomplete_tables", lambda *a: "")
    monkeypatch.setattr(tool.faults, "incomplete_tables", lambda *a: "")
    monkeypatch.setattr(tool.past, "find", lambda *a: None)  # the invented folders hold no loop; tests/test_mlflow_versions.py has one
    monkeypatch.setattr(nightly, "ledger", lambda: tmp_path / "INVENTED_ledger.jsonl")
    return Lab(tmp_path, template)


# --- invented study folders -------------------------------------------------------------------------------------------
FAULTS = list(CONFIG["faults"])
IDENTITY_OF = {"commit": "f" * 40, "data_dvc_md5": hashlib.md5(b"invented\n").hexdigest(), "data_dvc_folder_md5": "folder", "data_sha256": hashlib.sha256(b"invented\n").hexdigest()}


def table(folder, name, rows):
    with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]) if rows else ["empty"])
        writer.writeheader()
        writer.writerows(rows)


def seal(folder):
    (folder / "seal.json").write_text(json.dumps(nightly.digests(folder)))


def policy_folder(path, year=2018, verdict="not told apart"):
    path.mkdir()
    plan = tool.read(tool.STUDIES)["years"][year]
    first, last = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
    names, days = ["A", "B", "C", "average"], [first + timedelta(i) for i in range((last - first).days + 1)]
    table(path, "metrics", [{"policy": n, "pinball": 1.234567890123 + i, "coverage_80": 0.5, "days": plan["scored_days"], "switches": "" if n == "average" else i, "fits_in_the_year": "" if n == "average" else 4} for i, n in enumerate(names)])
    table(path, "comparisons", [{"policy": a, "against": b, "gain": -0.0123456789, "gain_low": -0.5, "gain_high": 0.25, "verdict": verdict} for a, b in (("C", "A"), ("B", "A"), ("C", "B"))])
    table(path, "daily_scores", [{"policy": n, "date": d, "pinball": 1} for n in names for d in days])
    table(path, "monthly", [{"policy": n, "month": m, "pinball": 1} for n in names for m in range(12)])
    for name in {*tool.POLICY_TABLES} - {"metrics", "comparisons", "daily_scores", "monthly"}:
        table(path, name, [])
    (path / "sessions.log").write_text("2026-12-01T01:02:03+00:00\n")
    values = {"year": year, "start": plan["start"], "end": plan["end"], "policies": {"A": "once", "B": "scheduled", "C": "pool"}, "quantiles": [0.1, 0.5, 0.9],
              "comparisons": [["C", "A"], ["B", "A"], ["C", "B"]], "calendar": {"scored_days": plan["scored_days"]}, "alert_level": 7, "source": {"name": "zenodo_platelet", "path": "/not/there.csv"}, "note": "SECRET"}
    (path / "study.yaml").write_text(yaml.safe_dump({**IDENTITY_OF, "values": values}))
    seal(path)
    return path


def fault_folder(path, policy, day=15):
    path.mkdir()
    known, main = tool.read(policy / "study.yaml"), {"A": "weekly", "B": "system", "C": "system"}
    table(path, "cases", [{"policy": p, "check": "" if (f, m) == ("missing day", 3) else c, "fault": f, "not_injected": "that day is missing already" if (f, m) == ("missing day", 3) else ""} for p, c in main.items() for f in FAULTS for m in range(12)])
    table(path, "summary", [{"policy": p, "check": c, "fault": f, "injected": 12, "recovered": 11, "wrong_days": 7 if p == "B" else 5, "missing_days": 1, "largest_error": 3.21, "difference_ends_on": "SECRET"} for p, c in main.items() for f in FAULTS])
    table(path, "criteria", [{"goal": "Phát hiện: đủ, đúng/lúc", "policy": "B", "hits": 11, "of": 12, "result": "failed"}, {"goal": "Độ chính xác", "policy": "C", "hits": "", "of": "", "result": "report"}, {"goal": "Cả bảng", "policy": "all", "hits": 0, "of": 1, "result": "failed"}])
    table(path, "verdicts", [{"policy": p, "fault": f, "verdict": "" if f == "total" else "nhiều thiệt hại hơn" if (p, f) == ("B", "one zero too many") else "ít thiệt hại hơn"} for p in "BC" for f in [*FAULTS, "total"]])
    for name in {*tool.FAULT_TABLES} - {"cases", "summary", "criteria", "verdicts"}:
        table(path, name, [])
    (path / "sessions.log").write_text("2026-12-02T01:02:03+00:00\n")
    content = tool.faults.content_hash(policy)
    (path / "study.yaml").write_text(yaml.safe_dump({**known, "faults": FAULTS, "fault_day_of_month": day, "day_of_the_month": "SECRET", "policy_study": {"commit": known["commit"], "content_sha256": content}}))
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
    for name in ("metrics", "params", "run tags"):  # one label is added to the decisions that hold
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


def test_a_store_with_the_old_names_gets_the_plain_ones_and_nothing_else_changes(lab, studies, capsys):
    lab.apply(*studies)
    wanted, back = lab.dump(), {new: old for old, new in tool.OLD_KEYS.items()}
    pages = [p for p in CONFIG["pages"].values() if "old_name" in p]
    assert [p["name"] for p in pages] == ["predictors", "models", "cadence", "thresholds", "basis"]
    for p in pages:  # as an older version of the tool left it
        lab.client.rename_experiment(lab.experiment(p["name"]).experiment_id, p["old_name"])
    with closing(sqlite3.connect(lab.db)) as db:
        for table_ in ("experiment_tags", "tags", "registered_model_tags", "model_version_tags"):
            for new, old in back.items():
                db.execute(f"UPDATE {table_} SET key = ? WHERE key = ?", (old, new))
        db.commit()
    older = lab.dump()
    assert "thesis.page" in str(older) and not any(r.startswith("('workbench.") for t in ("experiment tags", "run tags", "model tags") for r in older[t])
    capsys.readouterr()
    lab.run(*studies)
    planned = capsys.readouterr().out
    assert "rename the experiment 'thesis-v2-2-models' to 'models'" in planned and "Names: 6" in planned
    assert lab.dump() == older
    journal = lab.apply(*studies)
    plain = lambda dump: {k: sorted(re.sub(r"thesis\.(?=page|org|imp|acc|gen|pur|rep|evi)", "workbench.", r) for r in v) for k, v in dump.items()}  # noqa: E731
    assert plain(lab.dump()) == plain(wanted)
    for e in lab.client.search_experiments(ViewType.ALL):  # the archive cannot be changed, and is read as it is
        assert any(k.startswith("thesis.") for k in e.tags) == (e.lifecycle_stage == "deleted" and tool.PURPOSE.split(".")[1] in str(e.tags))
    lab.run(*studies)
    assert "already in order" in capsys.readouterr().out
    lab.run("--undo", journal, "--apply")
    assert lab.dump() == older


def test_undo_without_apply_already_says_what_somebody_changed(lab, capsys):
    accepted = lab.runs("cadence")["cadence decision"].info.run_id
    lab.client.set_tag(accepted, "thesis.accepted", "yes")
    journal = lab.apply()
    lab.client.set_tag(accepted, tool.ACCEPTED, "changed by a person")
    before = lab.dump()
    for args in ((), ("--apply",)):
        capsys.readouterr()
        with pytest.raises(SystemExit) as stopped:
            lab.run("--undo", journal, *args)
        assert stopped.value.code == 1 and f"somebody changed {tool.ACCEPTED} of run {accepted}" in capsys.readouterr().out
        assert args or lab.dump() == before


def test_two_experiments_for_one_page_stop_the_tool(lab):
    lab.client.create_experiment("thesis-v2-2-models")
    with pytest.raises(SystemExit, match="both 'thesis-v2-2-models' and 'models'"):
        lab.run()


def test_a_journal_with_the_old_tags_is_left_to_the_version_that_wrote_it(lab):
    journal = lab.apply()
    journal.write_text(json.dumps({k: v for k, v in json.loads(journal.read_text()).items() if k != "tag_keys"}))
    with pytest.raises(SystemExit, match="older version of this tool"):
        lab.run("--undo", journal)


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
    assert f"{limits['alert_level']['chosen']} trong {limits['monitor_days']['chosen']} ngày" in start and "sai số {}; ".format(four(table_row("2_model_trials", step="score", outcome="starting model")["pinball"])[0].replace(".", ",")) in start
    assert "Grafana, không dùng MLflow" in start and f"{URL}/#/experiments/{lab.experiment(CURRENT[3]).experiment_id}/runs?viewStateShareKey=decisions" in start
    assert tool.NEW_RUN not in start and "{" not in start
    guide = lab.runs("0. Bắt đầu ở đây")
    assert guide["1 · Đọc trang này"].data.tags[NOTE] == start.split(tool.END)[0].strip()
    assert f"/experiments/{lab.experiment(OLD).experiment_id}/runs?workflowType=machine_learning&lifecycleFilter=Deleted" in guide["2 · Kho lưu trữ: các thí nghiệm cũ"].data.tags[NOTE]
    for name in CURRENT:
        tags = lab.experiment(name).tags
        view = json.loads(json.loads(tags["mlflow.sharedViewState.decisions"])["state"])
        assert "tags.kind = 'decision'" in json.dumps(view) and "mlflow.sharedViewState.trials" in tags and "**Giới hạn" in tags[NOTE]
    assert "không được chứng minh là tối ưu" in lab.note(CURRENT[3]) and "Chưa phân biệt được".lower() in lab.note(CURRENT[2])


def test_the_pages_say_what_production_uses_and_read_it_from_its_configuration(lab, studies, tmp_path, monkeypatch):
    def table(note):
        return {c[1].strip(): [x.strip() for x in c[2:4]] for line in note.splitlines() if len(c := line.split("|")) == 6 and not set(c[1].strip()) <= set("-")}

    lab.apply()
    start = lab.note("0. Bắt đầu ở đây")
    ops, rows = tool.read(tool.track_zenodo.PRODUCTION_CONFIG), table(start)
    policy, same = ops["policy"], "Cấu hình Production **khác** các lựa chọn này"
    assert "LightGBM được tinh chỉnh, các mô hình khác học lại từ đầu" in rows["Cập nhật theo lịch"][1]
    assert rows["Phần"] == ["Nghiên cứu chọn", "Production đang dùng"] and len(rows) == 9
    assert [k for k, (study, now) in rows.items() if study != now] == ["Phần", "Cập nhật theo lịch"]  # the design that the study chose, but LightGBM is fine-tuned
    assert rows["Mô hình khởi đầu"] == ["hồi quy phân vị"] * 2 and rows["Chạy song song trước khi thay (shadow)"][1] == f"{policy['shadow_days']} ngày"
    assert same in start and "Chưa có kết quả" not in start and start.count("/blob/main/docs/meetings/2026-12-26") == 3
    assert "chưa phân biệt được với các cách đơn giản hơn" in start and "khuyên dùng một cách đơn giản hơn (S1)" in start
    for name in ("0. Bắt đầu ở đây", *CURRENT):
        assert same in lab.note(name) and "chưa đưa vào vận hành" not in lab.note(name)
    assert "**Production đang dùng:** hồi quy phân vị khi bắt đầu" in lab.note("models")
    # another configuration, another text; and one the texts do not fit stops the tool
    other = tmp_path / "production.yaml"
    tuned = policy.pop("finetune")
    other.write_text(yaml.safe_dump(ops))
    monkeypatch.setattr(tool.track_zenodo, "PRODUCTION_CONFIG", other)
    lab.apply()
    assert "Production đang dùng đúng các lựa chọn này" in lab.note("0. Bắt đầu ở đây")  # without it, all of it is the study's
    policy["finetune"], ops["monitoring"]["rules"]["upper_misses"], policy["shadow_days"] = tuned, 9, 21
    other.write_text(yaml.safe_dump(ops))
    lab.apply()
    start = lab.note("0. Bắt đầu ở đây")
    assert table(start)["Cảnh báo"][1].startswith("9 trong 28") and table(start)["Chạy song song trước khi thay (shadow)"][1] == "21 ngày"
    assert same in start
    for change, why in (({"policy": {"kind": "scheduled"}}, "another policy"), ({"model": {**ops["model"], "columns": ops["model"]["columns"][:-1]}}, "not whole groups")):
        other.write_text(yaml.safe_dump({**ops, **change}))
        with pytest.raises(SystemExit, match=why):
            lab.run()


def test_a_trial_does_not_say_that_its_model_is_in_use(lab):
    basis = lab.experiment("basis").experiment_id
    run = finished(lab.client, basis, "alerts · ridge in use · 2017", {"kind": "trial", "test": "extra alerts"})
    journal = lab.apply()
    said = lab.client.get_run(run)
    assert said.info.run_name == "alerts · with ridge · 2017" and said.data.tags[tool.OLD_NAME] == "alerts · ridge in use · 2017"
    lab.run("--undo", journal, "--apply")
    assert lab.client.get_run(run).info.run_name == "alerts · ridge in use · 2017"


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
    assert main.data.tags["study_folder_sha256"] == tool.faults.content_hash(policy)
    assert abs(main.info.start_time / 1000 - main.info.end_time / 1000) < 60 and main.data.tags["import_date"][:10] >= "2026"
    copied = Path(lab.client.download_artifacts(main.info.run_id, "study", str(lab.folder)))
    assert {p.name for p in copied.iterdir()} >= {"metrics.csv", "comparisons.csv", "study.yaml", "seal.json"}
    assert all(p.read_bytes() == (policy / p.name).read_bytes() for p in copied.iterdir())
    note = lab.note("6. Chính sách và lỗi 2018")
    assert "chưa thấy B hoặc C dự báo chính xác hơn A" in note and "B: ít thiệt hại hơn ở 5, nhiều thiệt hại hơn ở 1" in note
    assert "0 dòng đạt, 1 không đạt, 0 chưa đủ" in runs["6 · Kết luận phần lỗi năm 2018"].data.tags[NOTE]


def test_the_steps_between_a_and_b_do_not_change_the_answer(tmp_path):
    """S1 and S2 only explain (protocol, change 56): even a clear gain of theirs is not one of B or C."""
    folder = policy_folder(tmp_path / "INVENTED_policy")
    known = tool.read(folder / "study.yaml")
    known["values"]["policies"] |= {"S1": "checked", "S2": "adjusted"}
    metrics, compared = tool.rows(folder / "metrics.csv"), tool.rows(folder / "comparisons.csv")
    table(folder, "metrics", [*metrics[:-1], *({**metrics[0], "policy": s} for s in ("S1", "S2")), metrics[-1]])
    table(folder, "comparisons", [*compared, *({**compared[0], "policy": s, "against": a, "verdict": "clearly better"} for s, a in (("S1", "A"), ("S2", "S1"), ("B", "S2")))])
    main = tool.policy_runs(tool.Study(folder, "policy", known, 2018, "c" * 64), "results_2018", CONFIG)[0]
    assert main.tags["answer"] == "chưa thấy B hoặc C dự báo chính xác hơn A"
    assert "S1 với A" in main.note and main.tags["verdict S1 vs A"] == "clearly better"


@pytest.mark.parametrize("spoil, why", [
    (lambda p: (p / "metrics.csv").write_text((p / "metrics.csv").read_text().replace("1.23", "1.22", 1)), "changed: 1 files, e.g. metrics.csv"),
    (lambda p: (p / "comparisons.csv").unlink(), "gone: 1 files"),
    (lambda p: (p / "more.csv").write_text("a\n"), "new: 1 files"),
    (lambda p: (p / "seal.json").unlink(), "no seal.json"),
    (lambda p: (p / "study.yaml").unlink(), "no study.yaml"),
])
def test_a_folder_without_its_seal_is_refused(lab, studies, spoil, why):
    before = lab.dump()
    spoil(studies[1])
    with pytest.raises(SystemExit, match=why):
        lab.apply(*studies)
    assert lab.dump() == before


def test_a_fault_study_comes_with_its_policy_study(lab, studies, tmp_path):
    with pytest.raises(SystemExit, match="policy study it was made from is not given"):
        lab.run(*studies[2:])
    with pytest.raises(SystemExit, match="policy study it was made from is not given"):
        lab.run("--policy-study", policy_folder(tmp_path / "INVENTED_other", verdict="clearly better"), *studies[2:])
    lab.apply(*studies[:2])
    with pytest.raises(SystemExit, match="already holds another policy study"):
        lab.run("--policy-study", tmp_path / "INVENTED_other")


def whole(ran, folder, monkeypatch):  # noqa: F811
    """The small whole study of test_fault_study.py, with the study.yaml that the commands would have written."""
    monkeypatch.undo()
    monkeypatch.setattr(tool, "final_year", lambda studies: "")
    monkeypatch.setattr(tool, "public_data", lambda: {k: IDENTITY[k] for k in ("data_dvc_md5", "data_dvc_folder_md5")})
    monkeypatch.setattr(tool.study, "file_hash", lambda path, kind="sha256": IDENTITY["data_dvc_md5" if kind == "md5" else "data_sha256"])
    policy, faults = folder / "WHOLE_policy", folder / "WHOLE_faults"
    shutil.copytree(ran["study"], policy, ignore=shutil.ignore_patterns("runs"))
    (policy / "runs").symlink_to(ran["study"] / "runs")
    known = {**IDENTITY, "values": ran["s"]}
    (policy / "study.yaml").write_text(yaml.safe_dump(known))
    seal(policy)
    shutil.copytree(ran["out"], faults)
    (faults / "study.yaml").write_text(yaml.safe_dump({**known, "fault_day_of_month": FAULT_DAY.day, "policy_study": {"content_sha256": tool.faults.content_hash(policy)}}))
    seal(faults)
    return policy, faults


def test_the_runners_decide_what_is_a_finished_study(lab, ran, tmp_path, monkeypatch):  # noqa: F811
    """What the reviewer got published: a day twice in place of another, and empty fault tables. Both are sealed again here."""
    policy, faults = whole(ran, tmp_path, monkeypatch)
    args = ["--policy-study", policy, "--fault-study", faults]
    lab.apply(*args)
    runs = [r for r in lab.runs("6. Chính sách và lỗi 2018").values() if r.data.tags["kind"] not in ("question", "version")]
    assert len(runs) == 1 + 4 + 1 + 6 and "ít thiệt hại hơn" in lab.note("6. Chính sách và lỗi 2018")
    assert {f"{t}.csv" for t in (*tool.POLICY_TABLES, *tool.FAULT_TABLES)} == {p.name for f in (policy, faults) for p in f.glob("*.csv")}  # none forgotten
    for name in ("cases", "verdicts", "criteria"):
        path = faults / f"{name}.csv"
        text = path.read_text()
        path.write_text(text.splitlines(True)[0])
        seal(faults)
        with pytest.raises(SystemExit, match=f"{name}.csv: line 2 is not what the evidence gives"):
            lab.run(*args)
        path.write_text(text)
    lines = (policy / "daily_scores.csv").read_text().splitlines(True)
    (policy / "daily_scores.csv").write_text("".join([*lines[:5], lines[4], *lines[6:]]))
    seal(policy)
    with pytest.raises(SystemExit, match="daily_scores.csv: line 6 is not what the evidence gives"):
        lab.run("--policy-study", policy)


def test_the_versions_of_c_come_with_their_models_and_go_again(lab, ran, tmp_path, monkeypatch, capsys):  # noqa: F811
    """A small study that was really run: its saved models, imported, loaded from MLflow, and taken back."""
    policy, _ = whole(ran, tmp_path, monkeypatch)
    page, name, args = "6. Chính sách và lỗi 2018", "platelet-demand-policy-study-2018", ["--policy-study", policy]
    before = lab.dump()
    journal = lab.apply(*args)
    runs, versions = lab.runs(page), {v.version: v for v in lab.client.search_model_versions(f"name = '{name}'")}
    asked = {n: r for n, r in runs.items() if r.data.tags["kind"] == "question"}
    assert len(asked) == 3 and all(r.data.tags["answer"] and r.data.tags["question"] in n for n, r in asked.items())
    mine = [r for r in runs.values() if r.data.tags["kind"] == "version"]
    assert len(mine) == len(versions) > 1
    judged = [r for r in mine if r.data.tags["fit"] == "retraining"]
    assert judged and all(r.data.metrics["mae_gain"] == pytest.approx(r.data.metrics["mae_old"] - r.data.metrics["mae_new"]) for r in judged)
    assert all(f"so {r.data.metrics['compared_days']:.0f} ngày" in r.info.run_name for r in judged)  # a short comparison shows at once
    assert not any("data_added_mean" in r.data.metrics for r in mine if r.data.tags["fit"] == "first model")  # nothing was there before
    parent = next(r for n, r in asked.items() if "huấn luyện lại" in n).info.run_id
    assert {r.data.tags[tool.questions.PARENT] for r in judged} == {parent}
    monkeypatch.setattr(mlflow, "set_tracking_uri", lambda uri, real=mlflow.set_tracking_uri: real(lab.uri))
    for number, v in versions.items():  # the command and the code of the description, as they stand there
        assert v.description == lab.client.get_run(v.run_id).data.tags[NOTE] and f"--model {name} --version {number}" in v.description
        assert tool.past.forecast_again(lab.uri, name, str(number)) == 0
    exec(versions[max(versions)].description.split("```python\n")[1].split("```")[0], {})
    capsys.readouterr()
    lab.run(*args)
    assert "Total: 0 changes" in capsys.readouterr().out
    lab.run("--undo", journal, "--apply")
    after = lab.dump()
    assert after["models"] == before["models"] and after["model tags"] == before["model tags"]
    lab.apply(*args)  # and once more: the runs are opened again and the models are registered again
    assert len(lab.client.search_model_versions(f"name = '{name}'")) == len(versions)
    lab.client.update_model_version(name, "1", "A person wrote this.")
    with pytest.raises(SystemExit):
        lab.run("--undo", sorted(lab.folder.glob("*.undo.json"))[-1], "--apply")
    assert lab.client.get_registered_model(name)


def test_a_study_of_older_code_is_refused_in_plain_words(lab, studies, monkeypatch):
    def older(folder, s):
        return s["plain_average_days"]
    monkeypatch.setattr(nightly, "incomplete_tables", older)
    with pytest.raises(SystemExit, match="made by other code, or is damaged"):
        lab.run(*studies)


def test_only_a_study_of_the_public_data_is_taken(lab, studies):
    folder = studies[1]
    known, looked = tool.read(folder / "study.yaml"), []
    tool.study.DATA.with_name("PRIVATE.csv").write_text("private\n")
    for change in ({"data_dvc_md5": hashlib.md5(b"private\n").hexdigest()}, {"data_dvc_folder_md5": "other"}, {"values": {**known["values"], "source": {"name": "hospital"}}}):
        (folder / "study.yaml").write_text(yaml.safe_dump({**known, **change}))
        seal(folder)
        with pytest.raises(SystemExit, match="its data is not the public file"):
            lab.run("--policy-study", folder)
    # It says that it is of the public file, and names another: the public one is used, or there is none.
    (folder / "study.yaml").write_text(yaml.safe_dump({**known, "values": {**known["values"], "source": {"name": "zenodo_platelet", "path": str(tool.study.DATA.with_name("PRIVATE.csv"))}}}))
    seal(folder)
    nightly.incomplete_tables = lambda out, s: looked.append(s["source"]["path"]) or ""  # put back by the fixture
    lab.run("--policy-study", folder)
    assert looked == [str(tool.study.DATA)]
    tool.study.DATA.unlink()
    with pytest.raises(SystemExit, match="public file is not at hand"):
        lab.run("--policy-study", folder)
    assert PUBLIC()["data_dvc_md5"] == result("3_selected_cadence.yaml")["data_dvc_md5"]


def test_nothing_but_the_named_tables_and_words_enters_mlflow(lab, studies):
    for folder in (studies[1], studies[3]):
        (folder / "extra.csv").write_text("SECRET\n")
        seal(folder)
    text = tool.read(studies[3] / "study.yaml")
    text["policy_study"]["content_sha256"] = tool.faults.content_hash(studies[1])
    (studies[3] / "study.yaml").write_text(yaml.safe_dump(text))
    seal(studies[3])
    lab.apply(*studies)
    dump = lab.dump()
    assert not [x for name in ("run tags", "params", "metrics", "experiment tags") for x in dump[name] if "SECRET" in x]
    for run in lab.runs("6. Chính sách và lỗi 2018").values():
        kind = "policy" if run.data.tags[tool.KEY].startswith("policy") else "fault"
        names = {Path(a.path).name for a in lab.client.list_artifacts(run.info.run_id, "study")}
        assert names in (set(), {*(f"{t}.csv" for t in (tool.POLICY_TABLES if kind == "policy" else tool.FAULT_TABLES)), "study.yaml", "seal.json"})


def test_a_changed_session_line_does_not_become_a_tag(lab, studies):
    (studies[1] / "sessions.log").write_text("the patient's name\n")  # the seal does not cover this file
    with pytest.raises(SystemExit, match="something else than times"):
        lab.run(*studies)


def test_four_fault_days_fit_into_the_description(lab, studies):
    days = tool.read(tool.faults.BASIS)["checks"]["fault_day_of_month"]["options"]
    args = [*studies, *(x for d in days if d != 15 for x in ("--fault-study", fault_folder(lab.folder / f"INVENTED_day{d}", studies[1], d)))]
    lab.run(*args)  # the dry run looks at the lengths
    lab.apply(*args)
    note = lab.note("6. Chính sách và lỗi 2018")
    assert len(days) == 4 and len(note) <= tool.LONGEST["experiment"] and all(f"ngày {d} mỗi tháng" in note for d in days)
    runs = lab.runs("6. Chính sách và lỗi 2018")
    assert all(f"/runs/{r.info.run_id}?" in note for r in runs.values() if r.data.tags["kind"] == "comparison") and tool.NEW_RUN not in note
    assert "nhiều thiệt hại hơn ở 1 (gõ thừa một số 0)" in note


def test_a_description_that_is_too_long_stops_the_dry_run(lab, studies, monkeypatch):
    monkeypatch.setitem(tool.LONGEST, "experiment", 1500)
    with pytest.raises(SystemExit, match="MLflow keeps 1500"):
        lab.run(*studies)


def of_2019(lab, monkeypatch):
    """The numbers of this folder are made up."""
    folder = policy_folder(lab.folder / "INVENTED_policy_2019", 2019)
    monkeypatch.setattr(tool, "tags_of", lambda commit: ["prod2019-protocol-v2"])
    lines = [{"time": "2026-12-26T00:00:00+00:00", "event": "start", "study": "policy study", "year": 2019, "folder": str(folder)}, {"time": "x", "event": "finished", "study": "policy study", "year": 2019, "folder": str(folder), "seal_sha256": nightly.seal_digest(folder)}]
    nightly.ledger().write_text("".join(json.dumps(x) + "\n" for x in lines))
    return folder


def test_the_2019_page_with_an_invented_study(lab, monkeypatch):
    """Without the tag and the ledger of the locked year it is refused."""
    folder = policy_folder(lab.folder / "INVENTED_without", 2019)
    with pytest.raises(SystemExit, match="counts only from the commit tagged prod2019-protocol-v2"):
        lab.run("--policy-study", folder)
    monkeypatch.setattr(tool, "tags_of", lambda commit: ["prod2019-protocol-v2"])
    with pytest.raises(SystemExit, match="the ledger does not know it"):
        lab.run("--policy-study", folder)
    lab.apply("--policy-study", of_2019(lab, monkeypatch))
    note = lab.note("7. Thử cuối 2019")
    assert "chưa thấy B hoặc C dự báo chính xác hơn A" in note and "đã xem năm 2019 trước đó" in note and "một năm thử" in note
    assert lab.experiment("6. Chính sách và lỗi 2018") is None
    assert "Chưa thấy B hoặc C dự báo chính xác hơn A" in lab.note("0. Bắt đầu ở đây")
    tags = lab.runs("7. Thử cuối 2019")["1 · So sánh A, B, C năm 2019"].data.tags
    assert tags["study_git_tag"] == "prod2019-protocol-v2" and tags["study_started"] == "2026-12-26T00:00:00+00:00" and "ledger" in tags["study_started_source"]


def test_apply_waits_for_the_locked_year(lab, studies, monkeypatch, capsys):
    monkeypatch.setattr(tool, "final_year", FINAL_YEAR)
    lab.run(*studies)
    assert "would be refused" not in capsys.readouterr().out  # a copy in a file may be put in order at any time
    monkeypatch.setattr(tool, "WORKBENCH", lab.uri)
    before = lab.dump()
    lab.run(*studies)
    assert "--apply would be refused: the finished policy study of 2019" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="prod2019-protocol-v2, must be given"):
        lab.apply(*studies)
    assert lab.dump() == before
    lab.apply(*studies, "--policy-study", of_2019(lab, monkeypatch))
    assert lab.experiment("7. Thử cuối 2019")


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


def test_a_link_to_the_store_and_an_old_file_are_no_backup(lab):
    link, record = lab.folder / "link.db", lab.folder / "link.sha256"
    os.link(lab.db, link)
    record.write_text(f"{hashlib.sha256(link.read_bytes()).hexdigest()}  {link}\n")
    with pytest.raises(SystemExit, match="is the store itself"):
        lab.run("--apply", "--backup-record", record)
    link.unlink()
    record = lab.backup()
    copy = Path(record.read_text().split()[1])
    os.link(copy, lab.folder / "second-name.db")  # so may be the file of a server, whose path is not known here
    with pytest.raises(SystemExit, match="hard link"):
        lab.run("--apply", "--backup-record", record)
    (lab.folder / "second-name.db").unlink()
    for when, why in ((1_000_000_000, "is of 2001-09-09"), (copy.stat().st_mtime - 3700, "from the last hour"), (copy.stat().st_mtime + 900, "in the future")):
        os.utime(copy, (when, when))
        with pytest.raises(SystemExit, match=why):
            lab.run("--apply", "--backup-record", record)


@pytest.mark.parametrize("change, what", [
    (lambda c, e, r: c.create_experiment("later"), "same experiments"),
    (lambda c, e, r: c.set_experiment_tag(e, NOTE, "later"), "same experiments|same experiment tags"),
    (lambda c, e, r: c.set_tag(r, "a", "later"), "same run tags"),
    (lambda c, e, r: c.log_metric(r, "pinball", 9.0, step=1), "as many metrics"),
    (lambda c, e, r: c.log_param(r, "later", "1"), "as many metrics and parameters"),
    (lambda c, e, r: c.update_run(r, name="later"), "same metrics, parameters, names|same run"),
    (lambda c, e, r: c.delete_run(r), "same states of runs"),
    (lambda c, e, r: c.update_registered_model("recovered_replay_dev2018", "later"), "same registered models"),
    (lambda c, e, r: c.set_registered_model_tag("recovered_replay_dev2018", "a", "later"), "same registered models"),
])
def test_a_backup_from_before_any_change_is_refused(lab, change, what):
    record, e = lab.backup(), lab.experiment(OLD)
    change(lab.client, e.experiment_id, lab.client.search_runs([e.experiment_id])[0].info.run_id)
    with pytest.raises(SystemExit, match=what):
        lab.run("--apply", "--backup-record", record)


def test_a_backup_that_lost_the_history_of_a_metric_is_refused(lab):
    with closing(sqlite3.connect(lab.db)) as db:  # in the store too, so that the counts agree
        db.execute("DELETE FROM metrics WHERE rowid = (SELECT MIN(rowid) FROM metrics)")
        db.commit()
    with pytest.raises(SystemExit, match="lacks values of metrics"):
        lab.apply()


@pytest.mark.parametrize("uri", ["http://127.0.0.1:15000", "http://127.0.0.1:5000", "http://localhost:15001", "https://mlflow.example", "http://127.0.0.1:15001/other", "postgresql://x/y", "mlruns", "sqlite:///a.db?mode=ro"])
def test_other_addresses_are_refused_before_any_contact(uri, monkeypatch):
    monkeypatch.setattr(tool.mlflow, "MlflowClient", lambda *a, **k: pytest.fail("it was contacted"))
    with pytest.raises(SystemExit, match="neither the workbench"):
        tool.main(["--tracking-uri", uri, "--mlflow-url", URL])
    assert tool.check_address("http://127.0.0.1:15001/") == "http://127.0.0.1:15001"


def test_a_file_that_is_no_mlflow_database_is_refused_and_untouched(tmp_path):
    path = tmp_path / "empty.db"
    for content in (b"", b"not a database" * 100):
        path.write_bytes(content)
        with pytest.raises(SystemExit, match="is not a"):
            tool.main(["--tracking-uri", f"sqlite:///{path}", "--mlflow-url", URL])
        assert path.read_bytes() == content and [p.name for p in tmp_path.iterdir()] == ["empty.db"]
    path.unlink()
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE experiments (a)")
        db.commit()
    content = path.read_bytes()
    with pytest.raises(SystemExit, match="not a database of MLflow"):
        tool.main(["--tracking-uri", f"sqlite:///{path}", "--mlflow-url", URL])
    assert path.read_bytes() == content


def test_a_journal_is_only_for_its_own_store(lab, tmp_path):
    """Store B has the same numbers and names of experiments, and the old one is archived there too."""
    journal, other = lab.apply(), tmp_path / "other"
    other.mkdir()
    fill(f"sqlite:///{other / 'store.db'}")
    b = Lab.__new__(Lab)
    b.folder, b.db, b.uri, b.n = other, other / "store.db", f"sqlite:///{other / 'store.db'}", 0
    b.client = mlflow.MlflowClient(b.uri, b.uri)
    b.client.delete_experiment(b.experiment(OLD).experiment_id)
    assert b.experiment(OLD).experiment_id == lab.experiment(OLD).experiment_id
    before = b.dump()
    with pytest.raises(SystemExit, match="belongs to another store"):
        b.run("--undo", journal, "--apply")
    text = json.loads(journal.read_text())
    journal.write_text(json.dumps({**text, "store": b.uri}))  # the address alone does not say it
    with pytest.raises(SystemExit, match="belongs to another store"):
        b.run("--undo", journal, "--apply")
    assert b.dump() == before


def test_a_registry_that_does_not_answer_is_a_refusal(lab, monkeypatch):
    def broken(self, *_, **__):
        raise mlflow.exceptions.MlflowException("no answer")
    monkeypatch.setattr(mlflow.MlflowClient, "search_experiments", broken)
    with pytest.raises(SystemExit, match="does not say whether it holds"):
        lab.run()


def test_production_is_refused(lab):
    """The workbench and Production share the generic names, so a name alone refuses nothing that belongs to the workbench."""
    from bloodcast.ops.records import system

    production = yaml.safe_load(tool.track_zenodo.PRODUCTION_CONFIG.read_text(encoding="utf-8"))
    dev = lab.client.create_experiment(production["experiment"])
    lab.client.create_registered_model(production["registered_model"])
    lab.client.set_experiment_tag(dev, "mlflow.note.content", system({**production, "tracking_role": "development"}))
    tool.track_zenodo.refuse_production(lab.uri)
    lab.client.set_experiment_tag(dev, "mlflow.note.content", system(production))
    with pytest.raises(SystemExit, match="holds Production"):
        lab.run()
    lab.client.delete_experiment_tag(dev, "mlflow.note.content")
    lab.client.create_experiment("monitoring")
    with pytest.raises(SystemExit, match="holds Production"):
        lab.run()


def test_a_missing_or_doubtful_decision_stops_the_tool(lab):
    experiment = lab.experiment(CURRENT[2]).experiment_id
    run = lab.runs(CURRENT[2])["cadence decision"]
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


def test_an_interrupted_undo_deletes_again_what_was_deleted_before(lab, monkeypatch):
    before, journal, original = lab.dump(), lab.apply(), mlflow.MlflowClient.delete_run
    monkeypatch.setattr(mlflow.MlflowClient, "delete_run", lambda self, i: (_ for _ in ()).throw(ConnectionError("cut")))
    with pytest.raises(ConnectionError):
        lab.run("--undo", journal, "--apply")
    monkeypatch.setattr(mlflow.MlflowClient, "delete_run", original)
    assert "deleted before" in lab.runs(OLD)  # MLflow brought it back
    lab.run("--undo", journal, "--apply")
    after = lab.dump()
    assert [x for x in after["runs"] if x in before["runs"]] == before["runs"] and "deleted before" not in lab.runs(OLD)


def edit_text(lab, page, run):
    lab.client.set_experiment_tag(page, NOTE, "Words of a person.")


def edit_label(lab, page, run):
    lab.client.set_experiment_tag(page, "reviewed", "yes")


def add_run(lab, page, run):
    finished(lab.client, page, "a run of a person", metrics={"pinball": 1.0})


def edit_run(lab, page, run):
    lab.client.set_tag(run, NOTE, "Words of a person.")


def add_number(lab, page, run):
    lab.client.log_metric(run, "of a person", 1.0)


def add_file(lab, page, run):
    lab.client.log_text(run, "of a person", "person.txt")


@pytest.mark.parametrize("person", [edit_text, edit_label, add_run, edit_run, add_number, add_file])
def test_undo_leaves_a_page_that_a_person_worked_on(lab, studies, person, capsys):
    journal, name = lab.apply(*studies), "6. Chính sách và lỗi 2018"
    page = lab.experiment(name).experiment_id
    person(lab, page, lab.runs(name)["1 · So sánh A, B, C năm 2018"].info.run_id)
    count, note = len(lab.runs(name)), lab.note(name)
    with pytest.raises(SystemExit):
        lab.run("--undo", journal, "--apply")
    assert f"CONFLICT: somebody changed the page {name!r}" in capsys.readouterr().out
    assert lab.experiment(name).lifecycle_stage == "active" and len(lab.runs(name)) == count and lab.note(name) == note
    assert lab.experiment("0. Bắt đầu ở đây").lifecycle_stage == "deleted" and lab.experiment(OLD).lifecycle_stage == "active"


def test_undo_leaves_a_page_that_was_opened_again_and_then_edited(lab, studies):
    lab.run("--undo", lab.apply(*studies), "--apply")
    journal, name = lab.apply(*studies), "6. Chính sách và lỗi 2018"
    lab.client.set_tag(lab.runs(name)["7 · Lỗi thiếu ngày"].info.run_id, "reviewed", "yes")
    with pytest.raises(SystemExit):
        lab.run("--undo", journal, "--apply")
    assert lab.experiment(name).lifecycle_stage == "active"


def test_undo_brings_back_an_unfinished_run_that_was_put_aside(lab, studies, monkeypatch):
    original = mlflow.MlflowClient.log_artifact
    monkeypatch.setattr(mlflow.MlflowClient, "log_artifact", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("cut")))
    with pytest.raises(ConnectionError):
        lab.apply(*studies)
    monkeypatch.setattr(mlflow.MlflowClient, "log_artifact", original)
    name = "6. Chính sách và lỗi 2018"
    partial = next(r.info.run_id for r in lab.runs(name).values())
    between = lab.dump()
    second = lab.apply(*studies)
    assert lab.client.get_run(partial).info.lifecycle_stage == "deleted"
    lab.run("--undo", second, "--apply")
    assert lab.client.get_run(partial).info.lifecycle_stage == "active"
    assert set(between["runs"]) <= set(lab.dump()["runs"])


def test_numbers_come_from_the_result_files_and_must_agree(lab, tmp_path, monkeypatch):
    results = tmp_path / "results"
    shutil.copytree(tool.RESULTS, results)
    monkeypatch.setattr(tool, "RESULTS", results)
    lab.run()
    for name, old, new, why in (("3_selected_cadence.yaml", "chosen_pinball: 3.90478", "chosen_pinball: 3.80478", "chosen_pinball of the cadence is 3.9048 in the decision run and 3.8048"),
                                ("4_calibration.csv", "0.80274", "0.70274", "the coverage with the window 56"), ("2_model_trials.csv", "3.915958", "3.815958", "the pinball of the starting model")):
        text = (results / name).read_text()
        assert old in text
        (results / name).write_text(text.replace(old, new, 1))
        with pytest.raises(SystemExit, match=why):
            lab.run()
        (results / name).write_text(text)
    path = results / "4_margin.csv"
    path.write_text(path.read_text().replace("3.947573", "3.847573"))
    with pytest.raises(SystemExit, match="have other numbers than the result tables"):
        lab.run()


def test_the_decision_views_show_only_finished_decisions_that_hold(lab):
    lab.apply()
    for name, count in ((CURRENT[0], 1), (CURRENT[2], 1), (CURRENT[4], len(result("basis/verdicts.yaml")["values"]) + len(result("basis/extra_verdicts.yaml")["values"]))):
        e = lab.experiment(name)
        where = json.loads(json.loads(e.tags["mlflow.sharedViewState.decisions"])["state"])["searchFilter"]
        shown = lab.client.search_runs([e.experiment_id], where)
        assert len(shown) == count and all(r.info.status == "FINISHED" and r.data.tags.get("verdict") != "failed" and r.data.params["chosen"] != "an older answer" for r in shown), name
