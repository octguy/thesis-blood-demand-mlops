"""Entering a day by hand: the command line, the web page behind a sign-in, and what the nights do with the entries.
Synthetic data in the format of the Zenodo file."""

import contextlib
import importlib
import subprocess
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from test_growing_data import feed, ops_config, restore  # noqa: F401  (fixtures)

from bloodcast import development, flows
from bloodcast.ops import entry, received


def run(feed):  # noqa: F811
    return [r["date"] for r in flows.nightly_flow.fn(feed.cfg, "replay")]


def log(feed):  # noqa: F811
    with contextlib.closing(received.entry_log(received.folder(feed.db))) as con:
        return [dict(r) for r in con.execute("SELECT * FROM entries ORDER BY id")]


def usual(feed, day):  # noqa: F811
    """The values of an ordinary day a week earlier: nothing to confirm."""
    cells = feed.lines[(pd.Timestamp(day) - pd.Timestamp("2017-01-01")).days + 1 - 7].decode().strip().split(",")
    return int(cells[-2]), int(cells[-1])


@pytest.fixture
def desk(feed):  # noqa: F811
    """The upstream file ends on 2018-12-31 and one forecast is out: today is 1 January, the next one is for the 2nd."""
    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    assert run(feed) == ["2019-01-01"]
    return feed


def test_a_new_day_reaches_the_next_forecast_and_its_version_is_the_one_in_the_log(desk):
    upstream = desk.path.read_bytes()
    a, b = usual(desk, "2019-01-01")
    saved = entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    assert saved["in_time"] and saved["used_from"] == "2019-01-02" and saved["action"] == "new"
    assert run(desk) == ["2019-01-02"]
    version = desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]
    assert version["last_data_date"] == "2019-01-01"
    assert (version["dvc_md5"], version["file_sha256"]) == (saved["dvc_md5"], saved["file_sha256"])
    assert desk.path.read_bytes() == upstream  # the source is only read


def test_the_command_line_and_the_page_write_through_the_same_function(desk, monkeypatch, capsys):
    a, b = usual(desk, "2019-01-01")
    calls = []
    real = entry.save
    monkeypatch.setattr(entry, "save", lambda *args, **kw: calls.append(kw["by"]) or real(*args, **kw))
    assert entry.main(["add", "--config", desk.cfg, "--day", "2019-01-01", "--emergency", str(a), "--regular", str(b), "--by", "cli"]) == 0
    client = signed_in(page(desk, monkeypatch))
    answer = post(client, day="01/01/2019", emergency=a + 1, regular=b, reason="typing")
    assert answer.status_code == 303, answer.text
    assert calls == ["cli", "lan"] and [r["entered_by"] for r in log(desk)] == calls


@pytest.mark.parametrize(("day", "emergency", "regular", "says"), [
    ("2019-01-02", 1, 2, "tương lai"), ("2016-12-31", 1, 2, "trước ngày đầu tiên"), ("31/12/2018", 1, 2, "Ngày không hợp lệ"),
    ("2019-01-01", -1, 2, "không được âm"), ("2019-01-01", "abc", 2, "số nguyên"), ("2019-01-01", "1.5", 2, "số nguyên"),
    ("2019-01-01", "", 2, "Chưa nhập số cấp cứu"), ("2018-12-31", 1, 2, "đã có số liệu"),
])
def test_wrong_input_is_refused_and_leaves_no_trace(desk, day, emergency, regular, says):
    with pytest.raises(entry.Refused, match=says):
        entry.save(desk.cfg, day, emergency, regular, by="lan", confirmed=True)
    assert log(desk) == []


def test_an_unusual_value_waits_for_confirmation_and_is_then_saved(desk):
    with pytest.raises(entry.NeedsConfirmation, match="nằm ngoài khoảng"):
        entry.save(desk.cfg, "2019-01-01", 0, 99999, by="lan")
    assert log(desk) == []
    assert entry.save(desk.cfg, "2019-01-01", 0, 99999, by="lan", confirmed=True)["regular"] == 99999


def test_unknown_is_a_missing_day_and_zero_is_a_value(desk):
    entry.save(desk.cfg, "2019-01-01", by="lan", unknown=True)
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2018-12-31"
    entry.save(desk.cfg, "2019-01-01", 0, 0, by="lan", confirmed=True)
    assert run(desk) == ["2019-01-03"]
    # one missing day (2 January) again, and the day of zero demand is in the data
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2019-01-01"
    assert [(r["emergency"], r["regular"]) for r in log(desk)] == [(None, None), (0, 0)]


def test_a_correction_needs_a_reason_keeps_the_old_value_and_stops_until_it_is_accepted(desk, monkeypatch):
    issued = desk.rows("SELECT * FROM forecasts")
    a, b = usual(desk, "2018-12-31")
    old = desk.path.read_text().splitlines()[-1].split(",")  # the last line of the upstream file is 31 December
    b += b == int(old[-1])
    with pytest.raises(entry.Refused, match="lý do"):
        entry.save(desk.cfg, "2018-12-31", a, b, by="lan", confirmed=True)
    saved = entry.save(desk.cfg, "2018-12-31", a, b, by="lan", reason="typing", confirmed=True)
    row = log(desk)[0]
    assert (row["old_emergency"], row["old_regular"], row["reason"]) == (int(old[-2]), int(old[-1]), "typing")
    assert saved["needs_release"] and "DỪNG" in saved["message"] and "giữ nguyên" in saved["message"]
    with pytest.raises(RuntimeError, match="changed past days: 2018-12-31"):
        run(desk)
    assert desk.rows("SELECT * FROM forecasts") == issued
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "corrected by hand")
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT * FROM forecasts WHERE target_date = '2019-01-01'") == issued


def test_an_entry_saved_after_the_night_read_its_data_is_for_the_night_after(desk):
    """Also when that night is run again."""
    _, source, store = received.upstream(desk.cfg)
    target = received.folder(store) / "received.csv"
    received.receive(source, target, "2019-01-02", night=True)
    before = target.read_bytes()
    a, b = usual(desk, "2019-01-01")
    saved = entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    assert not saved["in_time"] and saved["used_from"] == "2019-01-03" and "KHÔNG KỊP" in saved["message"]
    with pytest.raises(entry.Refused, match="đã được ghi đúng như vậy"):
        entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    received.receive(source, target, "2019-01-02", night=True)
    assert target.read_bytes() == before
    received.receive(source, target, "2019-01-03", night=True)
    assert target.read_bytes() != before


def test_a_night_that_stopped_for_missing_days_accepts_the_day_that_was_missing(desk):
    assert run(desk) == ["2019-01-02"]
    with pytest.raises(Exception, match="thiếu 2 ngày"):
        run(desk)
    a, b = usual(desk, "2019-01-02")
    assert entry.save(desk.cfg, "2019-01-02", a, b, by="lan")["in_time"]
    assert run(desk) == ["2019-01-03"]


def test_a_store_started_again_does_not_show_early_nights_what_was_entered_later(desk):
    a, b = usual(desk, "2019-01-01")
    entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    assert run(desk) == ["2019-01-02"]
    entry.save(desk.cfg, "2018-12-31", a, b + 1, by="lan", reason="typing", confirmed=True)  # usable from 3 January
    flows.bootstrap_flow.fn(desk.cfg)
    assert run(desk) == ["2019-01-01"]
    with contextlib.closing(received.entry_log(received.folder(desk.db))) as con:
        assert list(received.latest_entries(con, "2019-01-01")) == []
        assert list(received.latest_entries(con, "2019-01-02")) == ["2019-01-01"]
        assert set(received.latest_entries(con, "2019-01-03")) == {"2019-01-01", "2018-12-31"}


def test_a_night_with_entered_days_can_be_brought_back(desk, monkeypatch, capsys):
    a, b = usual(desk, "2019-01-01")
    entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    run(desk)
    night = desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]
    assert (night["forecast_date"], night["last_data_date"]) == ("2019-01-02", "2019-01-01")
    assert restore(monkeypatch, "--run-id", night["mlflow_run_id"]) == 0
    assert "SAME FORECAST" in capsys.readouterr().out


# --- The page -------------------------------------------------------------------------------------------------------

PASSWORD = "only-for-this-test"


def page(feed, monkeypatch):  # noqa: F811
    monkeypatch.setenv("BLOODCAST_ENTRY_USERS", entry.password_line("lan", PASSWORD))
    monkeypatch.setenv("OPS_CONFIG", str(feed.cfg))
    sys.modules.pop("bloodcast.entry_page", None)
    return TestClient(importlib.import_module("bloodcast.entry_page").app, follow_redirects=False)


def signed_in(client):
    assert client.post("/login", data={"name": "lan", "password": PASSWORD}).status_code == 303
    return client


def post(client, **fields):
    token = client.get("/").text.split('name="token" value="')[1].split('"')[0]
    return client.post("/save", data={"token": token, "known": "yes", **fields})


@pytest.mark.parametrize("users", ["", "  ", "lan:secret"])
def test_the_page_does_not_start_without_a_user(users):
    done = subprocess.run([sys.executable, "-c", "import bloodcast.entry_page"], capture_output=True, text=True,
                          env={"PATH": "", "BLOODCAST_ENTRY_USERS": users}, check=False)
    assert done.returncode != 0 and "BLOODCAST_ENTRY_USERS" in done.stderr


def test_nothing_is_shown_or_saved_without_signing_in(desk, monkeypatch):
    client = page(desk, monkeypatch)
    for answer in (client.get("/"), client.get("/?day=01/01/2019")):
        assert "Đăng nhập" in answer.text and "Nhật ký" not in answer.text and "2019" not in answer.text
    assert client.post("/save", data={"day": "01/01/2019", "known": "yes", "emergency": "1", "regular": "2"}).status_code == 401
    assert client.post("/login", data={"name": "lan", "password": "wrong"}).status_code == 401
    signed_in(client)
    answer = client.post("/save", data={"day": "01/01/2019", "known": "yes", "emergency": "1", "regular": "2", "confirm": "yes"})
    assert answer.status_code == 403  # another site cannot send the form for the user
    assert log(desk) == []


def test_repeated_wrong_passwords_are_slowed_down(desk, monkeypatch):
    client = page(desk, monkeypatch)
    codes = [client.post("/login", data={"name": "lan", "password": "wrong"}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    assert client.post("/login", data={"name": "lan", "password": PASSWORD}).status_code == 429


def test_the_page_says_what_happened(desk, monkeypatch):
    client = signed_in(page(desk, monkeypatch))
    a, b = usual(desk, "2019-01-01")
    assert "01/01/2019</a>" in client.get("/").text  # the missing day is offered
    bad = post(client, day="01/01/2019", emergency="<b>x", regular="2")
    assert bad.status_code == 422 and "số nguyên" in bad.text and "<b>x" not in bad.text
    ask = post(client, day="01/01/2019", emergency="0", regular="99999")
    assert ask.status_code == 422 and 'name="confirm"' in ask.text
    assert post(client, day="01/01/2019", emergency=a, regular=b).status_code == 303
    assert "kịp cho dự báo tiếp theo" in client.get("/").text
    client.post("/logout", data={"token": client.get("/").text.split('name="token" value="')[1].split('"')[0]})
    assert "Nhật ký" not in client.get("/").text


def test_the_public_api_has_no_way_to_enter_data():
    from bloodcast import api
    assert not any("entry" in r.path or r.path in ("/save", "/login") for r in api.app.routes)


def test_the_page_is_a_separate_service_that_is_off_by_default():
    import yaml
    compose = yaml.safe_load(open("docker-compose.yml", encoding="utf-8"))["services"]
    assert compose["entry"]["profiles"] == ["entry"]
    assert compose["entry"]["ports"] == ["127.0.0.1:${ENTRY_PORT:-8600}:8600"]
    assert "ops-data:/ops:ro" in compose["api"]["volumes"]


def test_development_mode_accepts_a_correction_and_marks_the_night(desk, monkeypatch):
    monkeypatch.setenv(development.SETTING, "1")
    a, b = usual(desk, "2018-12-31")
    saved = entry.save(desk.cfg, "2018-12-31", a, b + 1, by="lan", reason="source", confirmed=True)
    assert "DỪNG" not in saved["message"]
    assert run(desk) == ["2019-01-02"]
    assert desk.state()["evidence"] == development.MARK
