"""Entering a day by hand: the command line, the web page behind a sign-in, and what the nights do with the entries.
Synthetic data in the format of the Zenodo file."""

import contextlib
import importlib
import re
import subprocess
import sys
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml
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
    ("2019-01-01", "0000000", 2, "tối đa 6 chữ số"), ("2019-01-01", 2, "1234567", "tối đa 6 chữ số"),
    ("2019-01-01", "", 2, "Chưa nhập số cấp cứu"), ("2018-12-31", 1, 2, "đã có số liệu"),
])
def test_wrong_input_is_refused_and_leaves_no_trace(desk, day, emergency, regular, says):
    with pytest.raises(entry.Refused, match=says):
        entry.save(desk.cfg, day, emergency, regular, by="lan")
    assert log(desk) == []


def test_without_a_policy_an_unusual_value_is_asked_about_but_stops_no_night(desk, monkeypatch):
    """The limit is the compared one: the ratio in the file of that comparison, times level_90."""
    ratio = yaml.safe_load(entry.RATIO.read_text())["values"]["extreme_value_ratio"]["chosen"]
    y = [sum(map(int, line.decode().strip().split(",")[-2:])) for line in desk.path.read_bytes().splitlines()[1:]]
    limit = ratio * sum(y[-90:]) / 90
    client = signed_in(page(desk, monkeypatch))
    for value in (0, int(limit) + 1):
        ask = post(client, day="01/01/2019", emergency="0", regular=str(value))
        assert ask.status_code == 422 and "dừng" not in ask.text.lower()
        assert ("Tổng bằng 0 túi" in ask.text) == (value == 0)
        assert (f"cao hơn {ratio:g} lần mức thường ngày" in ask.text) == (value > 0)
        assert f"Trung bình 90 ngày trước đó: {sum(y[-90:]) / 90:.1f} túi/ngày".replace(".", ",") in ask.text
    assert log(desk) == []
    key = ask.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    assert post(client, day="01/01/2019", emergency="0", regular=str(value), confirm=key).status_code == 303
    assert "Cần xác nhận" not in client.get("/").text
    with pytest.raises(entry.NeedsConfirmation, match="Cao hơn mọi ngày trong 90 ngày"):  # below that limit, and still a likely slip
        entry.save(desk.cfg, "2019-01-01", 0, int(limit), by="lan", reason="typing")
    assert entry.save(desk.cfg, "2019-01-01", 0, max(y[-90:]), by="lan", reason="typing")["confirmed"] == 0


def test_a_value_that_reached_the_file_unasked_stops_nothing_without_a_policy(desk, monkeypatch, capsys):
    add = ["add", "--config", desk.cfg, "--day", "2019-01-01", "--emergency", "0", "--regular", "0", "--by", "lan"]
    assert entry.main(add) == 3
    said = capsys.readouterr().err
    assert "DỪNG" not in said and entry.main([*add, "--confirm", said.split("--confirm ")[1].strip()]) == 0
    with contextlib.closing(received.entry_log(received.folder(desk.db))) as con:
        con.execute("UPDATE entries SET confirmed = 0")  # as if it had come with the source
    assert "Cần xác nhận" not in signed_in(page(desk, monkeypatch)).get("/").text  # nothing waits for an answer
    assert run(desk) == ["2019-01-02"]


def test_without_the_comparison_that_chose_the_ratio_nothing_is_saved(desk, monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(entry, "RATIO", tmp_path / "none.yaml")
    with pytest.raises(entry.Refused, match="chưa lưu gì"):
        entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")
    assert "none.yaml" in caplog.text  # for the engineer
    assert log(desk) == []


def test_unknown_is_a_missing_day_and_zero_is_a_value(desk):
    entry.save(desk.cfg, "2019-01-01", by="lan", unknown=True)
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2018-12-31"
    with pytest.raises(entry.NeedsConfirmation) as asked:
        entry.save(desk.cfg, "2019-01-01", 0, 0, by="lan")
    entry.save(desk.cfg, "2019-01-01", 0, 0, by="lan", confirmed=asked.value.key)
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
        entry.save(desk.cfg, "2018-12-31", a, b, by="lan")
    saved = entry.save(desk.cfg, "2018-12-31", a, b, by="lan", reason="typing")
    row = log(desk)[0]
    assert (row["old_emergency"], row["old_regular"], row["reason"]) == (int(old[-2]), int(old[-1]), "typing")
    assert saved["needs_release"] and "DỪNG" in saved["message"] and "giữ nguyên" in saved["message"]
    assert saved["waits"] and "Bạn không cần nhập lại" in saved["message"] and "KỊP" not in saved["message"]
    assert not re.search(r"\./|--|\w_\w|\.py|\.ya?ml|release", saved["message"])  # nothing an engineer would type
    client = signed_in(page(desk, monkeypatch))
    assert "Báo người phụ trách duyệt ngày 31/12/2018" in client.get("/").text
    with pytest.raises(RuntimeError, match="changed past days: 2018-12-31"):
        run(desk)
    assert desk.rows("SELECT * FROM forecasts") == issued
    monkeypatch.setenv("BLOODCAST_RELEASE_NOTE", "corrected by hand")
    assert run(desk) == ["2019-01-02"]
    assert "Báo người phụ trách" not in client.get("/").text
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
    entry.save(desk.cfg, "2018-12-31", a, b + 1, by="lan", reason="typing")  # usable from 3 January
    flows.bootstrap_flow.fn(desk.cfg)
    assert run(desk) == ["2019-01-01"]
    with contextlib.closing(received.entry_log(received.folder(desk.db))) as con:
        assert list(received.latest_entries(con, "2019-01-01")) == []
        assert list(received.latest_entries(con, "2019-01-02")) == ["2019-01-01"]
        assert set(received.latest_entries(con, "2019-01-03")) == {"2019-01-01", "2018-12-31"}


def test_a_night_with_entered_days_can_be_brought_back(desk, monkeypatch, capsys):
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(desk.db.parent))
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
    assert 'href="./?day=01/01/2019"' in bad.text
    assert post(client, day="01/01/2019", emergency=a, regular=b).status_code == 303
    assert "Đã lưu 01/01/2019" in client.get("/").text
    client.post("/logout", data={"token": client.get("/").text.split('name="token" value="')[1].split('"')[0]})
    assert "Nhật ký" not in client.get("/").text


def test_a_file_that_cannot_take_the_day_saves_nothing_and_the_log_says_why(desk, monkeypatch, caplog):
    data = pd.read_csv(desk.path).drop(columns="Y2019")
    data.to_csv(desk.path, index=False)
    answer = post(signed_in(page(desk, monkeypatch)), day="01/01/2019", emergency=7, regular=20)
    assert answer.status_code == 422 and "chưa lưu gì" in answer.text and "Y2019" not in answer.text
    assert "Tệp thiếu cột Y2019 để ghi ngày 01/01/2019" in caplog.text
    assert log(desk) == []


def test_the_public_api_has_no_way_to_enter_data():
    from bloodcast import api

    def addresses(routes):
        for r in routes:  # an included router (the operations page) is one entry that holds its own routes
            inner = getattr(r, "original_router", None)
            yield from addresses(inner.routes) if inner else [r.path]

    found = set(addresses(api.app.routes))
    assert "/operations" in found and "/snapshot" in found
    assert not any("entry" in path or path in ("/save", "/save-days", "/confirm", "/login", "/logout") for path in found)


def test_the_page_is_a_separate_service_that_is_off_by_default():
    compose = yaml.safe_load(open("docker-compose.yml", encoding="utf-8"))["services"]
    assert compose["entry"]["profiles"] == ["entry"]
    assert compose["entry"]["ports"] == ["127.0.0.1:${ENTRY_PORT:-8600}:8600"]
    assert "ops-data:/ops:ro" in compose["api"]["volumes"]


def test_development_mode_accepts_a_correction_and_marks_the_night(desk, monkeypatch):
    monkeypatch.setenv(development.SETTING, "1")
    a, b = usual(desk, "2018-12-31")
    saved = entry.save(desk.cfg, "2018-12-31", a, b - 1, by="lan", reason="source")
    assert "DỪNG" not in saved["message"]
    assert run(desk) == ["2019-01-02"]
    assert desk.state()["evidence"] == development.MARK


# --- Several days at once -------------------------------------------------------------------------------------------


@pytest.fixture
def fresh_behind(feed):  # noqa: F811
    """Two forecasts are out and no day of 2019 has arrived: today is 2 January, 1 and 2 January are missing."""
    feed.until("2018-12-31")
    flows.bootstrap_flow.fn(feed.cfg)
    assert run(feed) == ["2019-01-01"]
    assert run(feed) == ["2019-01-02"]
    return feed


@pytest.fixture(scope="module")
def built():
    return {}


@pytest.fixture
def behind(built, request):
    """The same, for tests that run no further night: entering days only adds to the log, so one store serves them all
    and only the log starts again. Building a store takes far longer than any of these tests."""
    if not built:
        built["feed"] = request.getfixturevalue("fresh_behind")
    shared = built["feed"]
    with contextlib.closing(received.entry_log(received.folder(shared.db))) as con:
        built.setdefault("reads", con.execute("SELECT COALESCE(MAX(id), 0) FROM reads").fetchone()[0])
        con.execute("DELETE FROM entries")
        con.execute("DELETE FROM reads WHERE id > ?", (built["reads"],))
        con.execute("DELETE FROM recoveries WHERE last_read > ?", (built["reads"],))
    return shared


HEAD = "ngay,cap_cuu,thuong,chua_biet,ly_do\n"


def two_days(feed):  # noqa: F811
    (a, b), (c, d) = usual(feed, "2019-01-01"), usual(feed, "2019-01-02")
    return f"01/01/2019,{a},{b},,\n02/01/2019,{c},{d},,\n"


def problems(feed, text, **kw):  # noqa: F811
    with pytest.raises(entry.BadRows) as caught:
        entry.save_csv(feed.cfg, text, by="lan", **kw)
    assert log(feed) == []
    return dict(caught.value.rows)


def test_several_days_are_saved_together_with_one_version(fresh_behind):
    saved = entry.save_csv(fresh_behind.cfg, HEAD + two_days(fresh_behind), by="lan")
    rows = log(fresh_behind)
    assert [(r["day"], r["entered_by"], r["action"], r["confirmed"]) for r in rows] == [
        ("2019-01-01", "lan", "fill", 0), ("2019-01-02", "lan", "new", 0)]
    assert len({r["dvc_md5"] for r in rows}) == 1
    assert saved["in_time"] and "2 ngày" in saved["message"] and "KỊP cho dự báo tiếp theo (03/01/2019)" in saved["message"]
    assert run(fresh_behind) == ["2019-01-03"]
    version = fresh_behind.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]
    assert (version["dvc_md5"], version["last_data_date"]) == (rows[0]["dvc_md5"], "2019-01-02")


def test_a_file_from_a_spreadsheet_is_read(behind):
    text = "\ufeff" + (HEAD + two_days(behind)).replace(",", ";").replace("\n", "\r\n") + "\r\n;;;;\r\n"
    entry.save_csv(behind.cfg, text, by="lan")
    assert len(log(behind)) == 2


def test_optional_columns_may_be_left_out_and_a_day_may_be_unknown(behind):
    a, b = usual(behind, "2019-01-01")
    entry.save_csv(behind.cfg, f"ngay\tcap_cuu\tthuong\n01/01/2019\t{a}\t{b}\n", by="lan")
    entry.save_csv(behind.cfg, HEAD + "02/01/2019,,,x,\n", by="lan")
    assert [(r["emergency"], r["regular"]) for r in log(behind)] == [(a, b), (None, None)]


def test_every_bad_row_is_named_by_line_and_the_good_rows_are_not_saved(behind):
    good = two_days(behind)
    found = problems(behind, HEAD + good + "03/01/2019,1,2,,\n30/12/2018,-1,2,,\n2018-12-29,1,2,,\n28/12/2018,1,2,,\n"
                     "27/12/2018,1\n26/12/2018,1,2,co,\n25/12/2018,1,2,,abc\n24/12/2018,1,2,x,\n01/01/2019,1,2,,\n")
    says = {4: "tương lai", 5: "không được âm", 6: "Ngày không hợp lệ", 7: "đã có số liệu", 8: "2 ô", 9: "chua_biet",
            10: "ly_do chỉ nhận", 11: "để trống", 12: "dòng 2"}
    assert found.keys() == says.keys()
    assert all(says[n] in found[n] for n in says)


@pytest.mark.parametrize(("text", "says"), [
    ("", "trống"), (HEAD, "không có dòng"), ("01/01/2019,1,2\n", "thiếu cột"), ("ngay,cap_cuu,thuong,ghi_chu\n01/01/2019,1,2,x\n", "ghi_chu"),
    ("ngay,ngay,cap_cuu,thuong\n01/01/2019,01/01/2019,1,2\n", "hai lần"), (HEAD + '"01/01/2019,1,2,,\n', "không đọc được"),
])
def test_a_file_that_is_not_the_expected_table_is_refused(behind, text, says):
    with pytest.raises(entry.Refused, match=says):
        entry.save_csv(behind.cfg, text, by="lan")
    assert log(behind) == []


def test_a_file_over_the_limit_is_refused(behind):
    with pytest.raises(entry.Refused, match="KB"):
        entry.save_csv(behind.cfg, HEAD + "\n" * entry.MAX_CSV, by="lan")


def test_corrections_in_a_file_need_a_reason_and_keep_the_old_values(behind):
    a, _ = usual(behind, "2018-12-31")
    old = [line.split(",")[-2:] for line in behind.path.read_text().splitlines()[-2:]]
    text = HEAD + f'30/12/2018,{a},{int(old[0][1]) + 1},,typing\n31/12/2018,,,x,"{entry.REASONS["unreliable"]}"\n'
    saved = entry.save_csv(behind.cfg, text, by="lan")
    assert [(str(r["old_emergency"]), str(r["old_regular"]), r["reason"]) for r in log(behind)] == [(*old[0], "typing"), (*old[1], "unreliable")]
    assert saved["needs_release"] and "DỪNG" in saved["message"]


@pytest.mark.parametrize("published", [False, True])
def test_a_failure_inside_dvc_leaves_nothing_that_was_not_saved(behind, monkeypatch, published, caplog):
    home, real = received.folder(behind.db), received._dvc

    def broken(*args):
        if published:
            real(*args)
        raise RuntimeError("disk full")

    files = lambda: {p: p.read_bytes() for p in home.rglob("*") if p.is_file() and not {"cache", "tmp"} & {*p.parts}}  # noqa: E731
    before = files()
    monkeypatch.setattr(received, "_dvc", broken)
    with pytest.raises(entry.Refused, match="chưa lưu gì"):
        entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")
    assert "disk full" in caplog.text
    assert log(behind) == [] and files() == before
    monkeypatch.setattr(received, "_dvc", real)
    entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")


def test_rows_saved_after_the_night_read_its_data_say_so(behind):
    _, source, store = received.upstream(behind.cfg)
    received.receive(source, received.folder(store) / "received.csv", "2019-01-03", night=True)
    saved = entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")
    assert not saved["in_time"] and "KHÔNG KỊP" in saved["message"] and "04/01/2019" in saved["message"]


def send(client, text="", upload=None, token=None, **fields):
    token = token or client.get("/").text.split('name="token" value="')[1].split('"')[0]
    return client.post("/save-days", data={"token": token, "rows": text, **fields}, files={"other" if upload is None else "file": ("days.csv", upload or b"")})


def test_the_page_takes_pasted_rows_or_a_file(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    first, second = two_days(behind).splitlines(keepends=True)
    assert send(client, HEAD + first).status_code == 303
    assert "Đã lưu 01/01/2019" in client.get("/").text
    assert send(client, "", (HEAD + second).encode()).status_code == 303
    assert [(r["day"], r["entered_by"]) for r in log(behind)] == [("2019-01-01", "lan"), ("2019-01-02", "lan")]


def test_the_page_lists_bad_lines_keeps_the_text_and_escapes_it(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    answer = send(client, HEAD + two_days(behind) + "</textarea><b>x,1,2,,\n")
    assert answer.status_code == 422 and "<td class=n>4</td>" in answer.text and "Ngày không hợp lệ" in answer.text
    assert "<b>x" not in answer.text and "&lt;/textarea&gt;&lt;b&gt;x" in answer.text and 'name="confirm"' not in answer.text
    assert log(behind) == []


def test_days_are_not_saved_from_a_wrong_session_or_an_oversized_or_unreadable_upload(behind, monkeypatch):
    client = page(behind, monkeypatch)
    good = HEAD + two_days(behind)
    assert send(client, good, token="x").status_code == 401
    signed_in(client)
    assert send(client, good, token="x").status_code == 403
    token = client.get("/").text.split('name="token" value="')[1].split('"')[0]
    assert client.post("/save-days", data={"token": token, "rows": good}).status_code == 422  # not the form of the page
    swapped = client.post("/save-days", data={"file": good}, files={"token": ("t", token.encode()), "rows": ("r", good.encode())})
    assert swapped.status_code == 422
    big = send(client, "", good.encode() + b"\n" * 200_000)
    assert big.status_code == 422 and "KB" in big.text
    assert send(client, "", good.encode() + b"\n" * entry.MAX_CSV).status_code == 422
    unreadable = send(client, "", good.encode("utf-16"))
    assert unreadable.status_code == 422 and "UTF-8" in unreadable.text
    assert log(behind) == []


def multipart(parts):
    """The body a browser sends: (name, file name or None, content)."""
    head = lambda n, f: f'Content-Disposition: form-data; name="{n}"' + ("" if f is None else f'; filename="{f}"')  # noqa: E731
    return b"".join(b"--xyz\r\n" + head(n, f).encode() + b"\r\n\r\n" + c + b"\r\n" for n, f, c in parts) + b"--xyz--\r\n"


def test_a_selected_file_that_is_empty_or_cut_off_does_not_save_the_pasted_table(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    token = client.get("/").text.split('name="token" value="')[1].split('"')[0].encode()
    pasted = [("token", None, token), ("rows", None, (HEAD + two_days(behind)).encode())]
    sent = lambda body: client.post("/save-days", content=body, headers={"Content-Type": "multipart/form-data; boundary=xyz"})  # noqa: E731
    empty = sent(multipart([*pasted, ("file", "days.csv", b"")]))
    assert empty.status_code == 422 and "Bảng trống" in empty.text
    whole = multipart([*pasted, ("file", "days.csv", HEAD.encode())])
    for cut in (whole.index(HEAD.encode(), len(whole) // 2) + 5, len(whole) - 4):
        assert sent(whole[:cut]).status_code == 422
    assert log(behind) == []
    assert sent(multipart([*pasted, ("file", "", b"")])).status_code == 303  # no file selected
    assert len(log(behind)) == 2


def test_the_limit_counts_the_bytes_that_were_sent(behind):
    text = HEAD + two_days(behind)
    lines = (entry.MAX_CSV - len(text)) // 2 + 100  # as \n it fits, as \r\n it does not
    with pytest.raises(entry.Refused, match="KB"):
        entry.save_csv(behind.cfg, text + "\r\n" * lines, by="lan")


# --- Nights that stopped or died ------------------------------------------------------------------------------------


def test_a_store_that_stopped_on_its_data_starts_again_once_the_data_is_repaired(desk, monkeypatch):
    monkeypatch.setenv(development.SETTING, "1")
    assert run(desk) == ["2019-01-02"]  # 1 January is missing, and one missing day is allowed
    desk.until("2019-01-02", missing=["2019-01-01"])
    entry.save(desk.cfg, "2018-12-20", unknown=True, by="lan", reason="unreliable")
    for _ in range(2):
        with pytest.raises(Exception, match="thiếu 2 ngày"):
            run(desk)
    entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")
    assert flows.bootstrap_flow.fn(desk.cfg, if_empty=True)["last_run_day"] == "2019-01-02"
    assert run(desk) == ["2019-01-03"]


def test_a_changed_past_day_stops_the_night_but_not_the_start_of_the_services(desk):
    a, b = usual(desk, "2018-12-31")
    entry.save(desk.cfg, "2018-12-31", a, b - 1, by="lan", reason="typing")
    releases = desk.state()["releases"]
    flows.bootstrap_flow.fn(desk.cfg, if_empty=True)
    assert desk.state()["releases"] == releases
    with pytest.raises(RuntimeError, match="changed past days"):
        run(desk)


def test_what_is_entered_after_a_night_that_died_is_in_time_for_its_second_attempt(desk):
    _, source, store = received.upstream(desk.cfg)
    received.receive(source, received.folder(store) / "received.csv", "2019-01-02", night=True)  # and killed
    assert not entry.save(desk.cfg, "2019-01-01", *usual(desk, "2019-01-01"), by="lan")["in_time"]
    assert run(desk) == ["2019-01-02"]
    assert desk.rows("SELECT * FROM data_versions ORDER BY forecast_date")[-1]["last_data_date"] == "2019-01-01"
    received.give_up(store)  # the read of a forecast that is out stays
    with contextlib.closing(received.entry_log(received.folder(store))) as con:
        assert [r["night"] for r in con.execute("SELECT night FROM reads")] == ["2019-01-01", "2019-01-02", "2019-01-02"]
        assert len(con.execute("SELECT * FROM recoveries").fetchall()) == 1


def test_a_day_entered_for_the_night_after_is_still_known_once_that_read_is_gone(behind):
    _, source, store = received.upstream(behind.cfg)
    received.receive(source, received.folder(store) / "received.csv", "2019-01-03", night=True)
    entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")
    received.give_up(store)
    with pytest.raises(entry.BadRows, match="đã được ghi đúng như vậy"):
        entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")


def test_the_page_speaks_to_the_staff(desk, monkeypatch):
    client = signed_in(page(desk, monkeypatch))
    empty = client.get("/").text
    assert "<h2>Nhật ký nhập</h2>" in empty and "UTC)" not in empty and "DVC" not in empty
    assert '<details class="card"><summary>' in empty and 'type="file"' in empty  # the table for a technician is closed
    policy = client.get("/").headers["content-security-policy"]
    assert "script-src 'sha256-" in policy and "unsafe-inline'; script" not in policy and "script-src 'unsafe" not in policy
    refused = send(client, HEAD + "01/01/2019,-1,2,,")
    assert refused.status_code == 422 and '<details class="card" open>' in refused.text
    a, b = usual(desk, "2018-12-31")
    entry.save(desk.cfg, "2019-01-01", a, b, by="lan")
    with contextlib.closing(received.entry_log(received.folder(desk.db))) as con:
        con.execute("UPDATE entries SET entered_at = '2026-12-26T18:05:00+00:00'")
        con.commit()
    kept = client.get("/").text
    assert "27/12/2026 01:05" in kept and "(1 lần gần nhất)" in kept and log(desk)[0]["dvc_md5"][:8] not in kept


def test_an_unreliable_number_can_only_be_replaced_by_unknown(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    reason = entry.REASONS["unreliable"]
    for response, says in ((post(client, day="31/12/2018", emergency=12, regular=56, reason="unreliable"), "chỉ dùng khi chọn “Chưa biết”"),
                           (send(client, HEAD + f'31/12/2018,12,56,,"{reason}"\n01/01/2019,0,60,,\n'), "chỉ dùng khi cột chua_biet ghi x")):
        assert response.status_code == 422 and says in response.text
    assert log(behind) == []
    assert post(client, day="31/12/2018", known="no", reason="unreliable").status_code == 303


def test_entry_heading_uses_the_configured_product(behind, monkeypatch, tmp_path):
    assert "Nhập số túi tiểu cầu đã dùng" in page(behind, monkeypatch).get("/").text
    with open(behind.cfg) as config:
        ops = yaml.safe_load(config)
    cfg = tmp_path / "red.yaml"
    cfg.write_text(yaml.safe_dump({**ops, "display": {"series_label": "khối hồng cầu"}}))
    client = page(SimpleNamespace(cfg=cfg), monkeypatch)
    for response in (client.get("/"), signed_in(client).get("/")):
        assert "<h1>Nhập số túi khối hồng cầu đã dùng</h1>" in response.text


def test_the_gap_limit_outlasts_a_save_and_clears_when_enough_days_arrive(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    assert post(client, day="01/01/2019", known="no").status_code == 303
    saved, reopened = client.get("/").text, client.get("/?day=01/01/2019").text
    assert "Đã lưu 01/01/2019" in saved and "Đã lưu" not in reopened
    for body in (saved, reopened):
        assert "Dự báo sẽ dừng" in body and "Cần nhập số cho ít nhất 1 ngày" in body
        assert "kịp" not in body.lower() and "Đã ghi “Chưa biết”" in body
        assert "Lưu trước lượt dự báo tối nay" in body
    assert post(client, day="02/01/2019", emergency=5, regular=26).status_code == 303
    assert "Dự báo sẽ dừng" not in client.get("/").text


def test_deadline_uses_the_stored_schedule_and_current_read(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    schedule = {"cron": "5 19 * * *"}
    monkeypatch.setattr(entry.Store, "get_state", lambda self: {**behind.state(), "schedule": schedule})
    assert "Lưu trước 19:05 theo lịch" in client.get("/").text
    schedule["cron"] = "0 19 * * 1"
    assert "Lưu trước lượt dự báo tiếp theo" in client.get("/").text
    schedule["cron"] = "5 19 * * *"
    _, source, store = received.upstream(behind.cfg)
    received.receive(source, received.folder(store) / "received.csv", "2019-01-03", night=True)
    body = client.get("/").text
    assert "19:05" not in body and "đang chạy và đã đọc số liệu" in body and "dùng từ dự báo 04/01/2019" in body


def test_date_and_log_distinguish_first_unknown_and_confirmed_correction(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    assert 'aria-describedby="saved"' in client.get("/").text
    assert post(client, day="01/01/2019", known="no").status_code == 303
    assert '>Đã ghi “Chưa biết”.</div>' in client.get("/?day=01/01/2019").text
    assert post(client, day="01/01/2019", emergency="5", regular="23").status_code == 303
    body = client.get("/?day=01/01/2019").text
    assert ">Đã có: 28 (cấp cứu 5, thường 23).</div>" in body
    question = post(client, day="01/01/2019", emergency="0", regular="0", reason="typing")
    key = question.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    assert post(client, day="01/01/2019", emergency="0", regular="0", reason="typing", confirm=key).status_code == 303
    body = client.get("/").text
    assert "Lúc nhập (giờ thật)" in body and "—</td>" not in body and "Ngày dùng túi" in body
    zero, filled, first = body.split('<table class="log">')[1].split("<tbody>")[1].split("</tr>")[:3]
    assert "Nhập nhầm số" in zero and "Xác nhận số đúng" in zero and "0 (0 + 0)" in zero
    assert 'data-label="Số cũ">chưa biết' in filled and "Bổ sung số" in filled
    assert 'data-label="Số cũ">chưa có' in first and "Nhập lần đầu" in first


def test_the_page_says_which_forecast_uses_what_was_saved(desk, monkeypatch):
    client = signed_in(page(desk, monkeypatch))
    a, b = usual(desk, "2019-01-01")
    assert post(client, day="01/01/2019", known="no").status_code == 303
    said = client.get("/").text
    assert "Đã lưu 01/01/2019: chưa biết. Kịp cho dự báo ngày 02/01/2019. Dự báo vẫn chạy, tạm lấy số của tuần trước" in said
    assert post(client, day="01/01/2019", emergency=a, regular=b).status_code == 303
    said = client.get("/").text
    assert "Kịp cho dự báo ngày 02/01/2019." in said and "tuần trước" not in said.split("<form class")[0]
    assert '<a href="./?day=01/01/2019">01/01/2019</a></td>' in said  # the log leads to the day


def test_a_link_leads_back_to_the_forecast_only_when_its_address_is_known(desk, monkeypatch):
    client = signed_in(page(desk, monkeypatch))
    for url, shown in (("", False), ("javascript:alert(1)", False), ('https://staff.example/"x', True)):
        monkeypatch.setenv("BLOODCAST_FORECAST_URL", url)
        assert ("Xem trang dự báo" in client.get("/").text) is shown
    assert 'href="https://staff.example/&quot;x"' in client.get("/").text


def test_a_table_is_told_about_its_columns_not_about_choices(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    assert send(client, HEAD + two_days(behind)).status_code == 303
    text = client.get("/").text
    assert all(f"<li>{reason}</li>" in text for reason in entry.REASONS.values())
    said = send(client, HEAD + "01/01/2019,5,60,,\n02/01/2019,5,60,,không rõ").text
    assert f"ghi lý do vào cột ly_do, ví dụ: {entry.REASONS['typing']}." in said and "Cột ly_do chỉ nhận:" in said and "hãy chọn" not in said


def test_csv_example_and_feedback_belong_to_the_table(behind, monkeypatch):
    client = page(behind, monkeypatch)
    assert client.get("/template.csv").status_code == 401
    sample = signed_in(client).get("/template.csv")
    assert sample.headers["content-disposition"].startswith("attachment")
    assert entry.REASONS["unreliable"] in sample.content.decode("utf-8-sig") and not any("," in reason for reason in entry.REASONS.values())  # nobody has to quote one
    assert entry._table(sample.content)[-1][1]["chua_biet"] == "x"
    for reply, message in ((send(client, HEAD + "01/01/2019,-1,2,,"), "Chưa lưu dòng nào"),
                           (send(client, HEAD + "01/01/2019,0,0,,"), "Cần xác nhận, chưa lưu")):
        before, table = reply.text.split('<details class="card" open>')
        assert message not in before and message in table.split("</details>")[0]
    assert send(client, HEAD + two_days(behind)).status_code == 303
    assert "Đã lưu 2 ngày" in client.get("/").text.split('<details class="card" open>')[1]


def test_snapshot_separates_late_totals_from_issued_forecasts_even_on_a_cache_hit(fresh_behind, monkeypatch):
    from bloodcast import api

    monkeypatch.setenv("BLOODCAST_DB", str(fresh_behind.db))
    client = TestClient(api.app)
    before = client.get("/snapshot").json()
    assert "pending_totals" not in before and before["unscored"][0]["date"] == "2019-01-01"
    entry.save(fresh_behind.cfg, "2019-01-01", unknown=True, by="lan")
    assert client.get("/snapshot").json()["pending_totals"][0]["total"] is None
    entry.save(fresh_behind.cfg, "2019-01-01", 12, 15, by="lan")
    after = client.get("/snapshot").json()
    assert after.pop("pending_totals") == [{"day": "2019-01-01", "total": 27, "first_night": "2019-01-03"}]
    assert before == after
    assert run(fresh_behind) == ["2019-01-03"]
    settled = client.get("/snapshot").json()
    assert "pending_totals" not in settled
    assert settled["monitoring"][0]["actual"] == 27


def test_a_slip_of_the_hand_is_asked_about_and_stops_no_night(desk, monkeypatch):
    """One bag breaks the ratio. Ten is below every day in the window but inside the ratio."""
    client = signed_in(page(desk, monkeypatch))
    a, b = usual(desk, "2019-01-01")
    for units, says in (((0, 1), "Tổng thấp hơn 1/5"), ((0, 10), "Thấp hơn mọi ngày trong"), ((a, 4 * b), "Cao hơn mọi ngày trong")):
        asked = post(client, day="01/01/2019", emergency=units[0], regular=units[1])
        assert asked.status_code == 422 and says in asked.text and log(desk) == []
    key = asked.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    assert post(client, day="01/01/2019", emergency=a, regular=4 * b, confirm=key).status_code == 303
    received_desk = entry.Desk(desk.cfg)
    with received.log_for(received_desk.store) as con:
        assert received_desk.unusual(received_desk.file(received_desk.entries(con)[0]), [pd.Timestamp("2019-01-01")]) == {}
    assert run(desk) == ["2019-01-02"]
