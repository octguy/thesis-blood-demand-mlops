"""Faults of the daily feed and the entry page that a second review reproduced, one test for each. Synthetic data."""

import contextlib
import math
import os
import signal
import subprocess
import sys

import mlflow
import pytest
import yaml
from fastapi.testclient import TestClient
from test_entry import HEAD, desk, page, post, run, signed_in, usual  # noqa: F401  (fixtures)
from test_growing_data import feed, ops_config  # noqa: F401  (fixtures)
from test_policies import FIRST, RULES, day, demand, empty_mlflow, make  # noqa: F401  (fixtures)
from test_unusual_day import LAST, evenings, usual_level  # noqa: F401  (fixtures)

from bloodcast import flows
from bloodcast.ops import entry, policies, received
from bloodcast.ops.daily import load_context
from bloodcast.ops.store import night_started


def table(db, name):
    with contextlib.closing(received.entry_log(received.folder(db))) as con:
        return [dict(r) for r in con.execute(f"SELECT * FROM {name} ORDER BY id")]


def edit(path, **changes):
    content = yaml.safe_load(open(path))
    open(path, "w").write(yaml.safe_dump({**content, **changes}))


def pipeline(cfg):
    return yaml.safe_load(open(cfg))["pipeline_config"]


def allow_missing(cfg, days):
    edit(pipeline(cfg), validation={"max_missing_days": days})


# --- 1. One limit on the rows -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("of_pipeline", "of_ops"), [(730, 735), (735, 730)])
def test_the_smaller_limit_holds_for_entry_receipt_and_the_night(desk, of_pipeline, of_ops):  # noqa: F811
    """Until 31 December 2018 the file has 730 rows."""
    source = yaml.safe_load(open(pipeline(desk.cfg)))["source"]
    edit(pipeline(desk.cfg), source={**source, "nrows": of_pipeline})
    edit(desk.cfg, source_nrows=of_ops)
    with pytest.raises(entry.Refused, match="chỉ được đặt để đọc 730 ngày"):
        entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")
    assert table(desk.db, "entries") == []
    ctx = load_context(desk.cfg)
    ctx.store.close()
    assert received.upstream(desk.cfg)[1]["nrows"] == ctx.pcfg["source"]["nrows"] == 730


# --- 2. Days taken out ------------------------------------------------------------------------------------------------


def two_marks(feed):  # noqa: F811
    """1 January was received by a night. Now it and 2 January are marked unknown: the file is that of the first release."""
    allow_missing(feed.cfg, 5)
    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    feed.night("2019-01-01")
    feed.until("2019-01-01")
    feed.night("2019-01-02")
    entry.save(feed.cfg, "2019-01-01", unknown=True, by="lan", reason="unreliable")
    entry.save(feed.cfg, "2019-01-02", unknown=True, by="lan")


def test_taking_out_a_used_day_needs_a_decision_also_when_the_file_is_an_old_one_again(feed, monkeypatch):  # noqa: F811
    two_marks(feed)
    flows.bootstrap_flow.fn(feed.cfg, if_empty=True)  # the services start all the same
    assert len(feed.state()["releases"]) == 1
    with pytest.raises(RuntimeError, match="removed past days: 2019-01-01"):
        feed.night("2019-01-03")
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "no paper for that day")
    flows.bootstrap_flow.fn(feed.cfg, if_empty=True)  # the decision is given to the start ...
    monkeypatch.delenv("BLOODCAST_RELEASE_NOTE")
    feed.night("2019-01-03")  # ... and holds for the night after it
    assert [r["note"] for r in feed.state()["releases"]] == ["bootstrap", "no paper for that day"]
    feed.night("2019-01-04")


# --- 3. The log is only added to --------------------------------------------------------------------------------------


def test_a_recovery_is_added_to_the_log_and_changes_no_row_of_it(desk):  # noqa: F811
    _, source, db = received.upstream(desk.cfg)
    received.receive(source, received.folder(db) / "received.csv", "2019-01-02", night=True)  # and killed
    entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")
    before = table(db, "entries"), table(db, "reads")
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2019-01-01"  # in time
    assert table(db, "entries") == before[0] and table(db, "reads")[: len(before[1])] == before[1]
    flows.bootstrap_flow.fn(desk.cfg)  # the history starts again: also then nothing is taken out
    assert table(db, "entries") == before[0] and table(db, "reads")[: len(before[1])] == before[1]
    assert entry.history(desk.cfg)[0]["first_night"] == "2019-01-02" and table(db, "recoveries")


# --- 4. One owner of the store ----------------------------------------------------------------------------------------


def test_nothing_that_starts_while_a_night_runs_takes_its_data_away(desk, monkeypatch):  # noqa: F811
    _, _, db = received.upstream(desk.cfg)
    seen, real = {}, flows.night

    def night(ctx, when):
        assert not seen, "a second night ran"
        file = received.folder(db) / "received.csv"
        seen["file"] = file.stat().st_mtime_ns
        flows.bootstrap_flow.fn(desk.cfg, if_empty=True)
        flows.pause_flow.fn(desk.cfg, "check", "lan")
        assert file.stat().st_mtime_ns == seen["file"]
        seen["saved"] = entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")
        for second in (lambda: run(desk), lambda: flows.bootstrap_flow.fn(desk.cfg)):
            with pytest.raises(RuntimeError, match="Another night"):
                second()
        return real(ctx, when)

    monkeypatch.setattr(flows, "night", night)
    assert run(desk) == ["2019-01-02"]
    assert not seen["saved"]["in_time"] and seen["saved"]["used_from"] == "2019-01-03"
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2018-12-31"


def test_a_control_settles_nothing(desk):  # noqa: F811
    _, source, db = received.upstream(desk.cfg)
    file = received.folder(db) / "received.csv"
    received.receive(source, file, "2019-01-02", night=True)
    night_started(db, "2019-01-02")
    before = table(db, "reads"), file.stat().st_mtime_ns, desk.rows("SELECT * FROM night_runs")
    flows.pause_flow.fn(desk.cfg, "check", "lan")
    assert (table(db, "reads"), file.stat().st_mtime_ns, desk.rows("SELECT * FROM night_runs")) == before
    assert not entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")["in_time"]


def test_a_killed_process_gives_the_store_back(tmp_path):
    code = "import sys; from bloodcast.ops import received; held = received.owned(sys.argv[1]); print(held.__enter__(), flush=True); sys.stdin.read()"
    with subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "t.db")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as other:
        try:
            assert other.stdout.readline() == "True\n"
            with received.owned(tmp_path / "t.db") as mine:
                assert not mine
        finally:
            os.kill(other.pid, signal.SIGKILL)
    with received.owned(tmp_path / "t.db") as mine:
        assert mine


# --- 5. A key is for what it was shown with ---------------------------------------------------------------------------


def test_a_key_is_refused_when_the_value_is_no_longer_unusual(evenings):  # noqa: F811
    y = demand(LAST)
    run_ = evenings("scheduled", y, "t")
    run_(0), run_(1)
    value = int(RULES["extreme_value_ratio"] * usual_level(y, day(1))) + 1

    def ask(key="", save=lambda **kw: entry.save(run_.path, day(1).date(), 0, value, by="lan", reason="typing", **kw)):
        with pytest.raises(entry.NeedsConfirmation) as stop:
            save(confirmed=key)
        return stop.value

    old = ask()
    higher = dict(by="minh", reason="typing")  # raises the usual level, and is itself above the value: that one is ordinary now
    with pytest.raises(entry.NeedsConfirmation) as stop:
        entry.save(run_.path, day(0).date(), 0, value + 60, **higher)
    entry.save(run_.path, day(0).date(), 0, value + 60, **higher, confirmed=stop.value.key)
    again = ask(old.key)
    assert str(value) in str(again) and again.key != old.key
    text = HEAD + f"{day(1):%d/%m/%Y},0,{value},,typing\n"
    ask(old.key, lambda **kw: entry.save_csv(run_.path, text, by="lan", **kw))
    assert len(table(run_.db, "entries")) == 1
    assert entry.save(run_.path, day(1).date(), 0, value, by="lan", reason="typing", confirmed=again.key)["confirmed"] == 0


# --- 6. The file of the ratio -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("content", ["", "values: [", "values: 3", *(f"values: {{extreme_value_ratio: {{chosen: {v}}}}}" for v in (".nan", ".inf", "0", "-5", "true", "five"))])
def test_without_a_usable_ratio_nothing_is_saved(desk, monkeypatch, tmp_path, content):  # noqa: F811
    broken = tmp_path / "broken.yaml"
    broken.write_text(content)
    monkeypatch.setattr(entry, "RATIO", broken)
    a, b = usual(desk, "2019-01-01")
    answer = post(signed_in(page(desk, monkeypatch)), day="01/01/2019", emergency=a, regular=b)
    assert answer.status_code == 422 and "chưa lưu gì" in answer.text and table(desk.db, "entries") == []


@pytest.mark.parametrize("content", ["", "features: {level_window: .nan, level_min_periods: 28}"])
def test_without_a_usable_level_nothing_is_saved(desk, monkeypatch, tmp_path, content):  # noqa: F811
    broken = tmp_path / "broken.yaml"
    broken.write_text(content)
    monkeypatch.setattr(entry, "LEVEL", broken)
    with pytest.raises(entry.Refused, match="chưa lưu gì"):
        entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")


# --- 7. Half a day ----------------------------------------------------------------------------------------------------


def test_a_row_with_an_empty_cell_is_a_day_without_a_number(desk, monkeypatch):  # noqa: F811
    desk.until("2019-01-01")
    *lines, last = desk.path.read_text().splitlines()
    *marks, _, regular = last.split(",")
    desk.path.write_text("\n".join([*lines, ",".join([*marks, "", regular])]) + "\n")
    client = signed_in(page(desk, monkeypatch))
    shown = client.get("/")
    assert shown.status_code == 200 and "?day=01/01/2019" in shown.text
    a, b = usual(desk, "2019-01-01")
    assert post(client, day="01/01/2019", emergency=a, regular=b).status_code == 303
    row, = table(desk.db, "entries")
    assert (row["old_known"], row["old_emergency"], row["old_regular"]) == (0, None, int(regular))
    assert f"chưa đủ (cấp cứu chưa biết, thường {regular})" in client.get("/").text
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT y FROM actuals WHERE date = '2019-01-01'") == [{"y": float(a + b)}]


# --- 8. The first day -------------------------------------------------------------------------------------------------


def test_a_missing_first_day_stops_the_night_and_can_be_entered(evenings):  # noqa: F811
    run_ = evenings("scheduled", demand(LAST), "t")
    header, first, *rest = run_.csv.read_text().splitlines()
    run_.csv.write_text("\n".join([header, *rest]) + "\n")
    with pytest.raises(policies.UnknownDays) as stop:
        run_(0)
    assert stop.value.days == [FIRST]
    entry.save(run_.path, FIRST.date(), 0, int(first.split(",")[-1]), by="lan")
    run_(0)


# --- 9. The version of a confirmation ---------------------------------------------------------------------------------


def test_the_version_named_by_a_confirmation_can_be_brought_back(desk):  # noqa: F811
    desk.until("2019-01-01")
    said = entry.confirm(desk.cfg, "2019-01-01", by="lan")
    kept = received._cached(received.folder(desk.db) / ".dvc" / "cache", said["dvc_md5"])
    assert kept.exists() and kept.read_bytes() == desk.path.read_bytes()


# --- 10. No scored day left -------------------------------------------------------------------------------------------


def test_after_the_only_scored_day_is_withdrawn_no_error_and_no_last_day_is_given(feed, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "accepted")
    logged, real = [], mlflow.MlflowClient.log_batch
    two_marks(feed)
    monkeypatch.setattr(mlflow.MlflowClient, "log_batch", lambda self, run_id, metrics=(), *a, **kw: logged.extend(metrics) or real(self, run_id, metrics, *a, **kw))
    feed.night("2019-01-03")
    said = {m.key: m.value for m in logged if m.key.startswith(("live_", "nights_with"))}
    assert said == {"nights_with_real_number": 0} and not any(math.isnan(m.value) for m in logged)
    left = [r.data for r in mlflow.search_runs(search_all_experiments=True, output_format="list") if "live_mae" in r.data.metrics]
    assert left and all(r.metrics["nights_with_real_number"] == 0 and r.tags["served_to"] == "2019-01-03" and r.metrics["nights_served"] == 3 for r in left)
    monkeypatch.setenv("BLOODCAST_DB", str(feed.db))
    from bloodcast.api import app

    snapshot = TestClient(app).get("/snapshot").json()
    assert [r["date"] for r in snapshot["unscored"]] == ["2019-01-02", "2019-01-01"]
    assert (snapshot["last_scored_date"], snapshot["n_scored"], snapshot["monitoring"]) == (None, 0, [])


# --- 11. A dead attempt before a failed start -------------------------------------------------------------------------


def test_a_dead_attempt_is_settled_also_when_the_data_does_not_load(desk):  # noqa: F811
    night_started(desk.db, "2019-01-02")
    desk.until("2019-01-01", missing=["2018-12-20", "2018-12-21"])
    with pytest.raises(Exception, match="thiếu"):
        run(desk)
    assert [r["status"] for r in desk.rows("SELECT status FROM night_runs ORDER BY rowid")] == ["ok", "interrupted"]


# --- Fixed text -------------------------------------------------------------------------------------------------------


def test_no_fixed_text_names_a_coverage():
    from bloodcast.api import app

    assert "80" not in app.description and "80" not in flows._report([])
