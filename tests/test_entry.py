"""Entering a day by hand: the command line, the web page behind a sign-in, and what the nights do with the entries.
Synthetic data in the format of the Zenodo file."""

import contextlib
import html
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
            10: "Lý do không có", 11: "để trống", 12: "dòng 2"}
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


def test_unusual_rows_are_listed_and_the_confirmation_is_only_for_what_was_listed(behind):
    a, b = usual(behind, "2019-01-01")
    text = HEAD + f"01/01/2019,{a},99999,,\n02/01/2019,{a},88888,,\n"
    with pytest.raises(entry.UnusualRows) as asked:
        entry.save_csv(behind.cfg, text, by="lan")
    assert [n for n, _ in asked.value.rows] == [2, 3]  # the second is not hidden by the first
    with pytest.raises(entry.UnusualRows):
        entry.save_csv(behind.cfg, text.replace("88888", "77777"), by="lan", confirmed=asked.value.key)
    assert log(behind) == []
    entry.save_csv(behind.cfg, text.replace("99999", str(b)), by="lan", confirmed=_key(behind, text.replace("99999", str(b))))
    assert [r["confirmed"] for r in log(behind)] == [0, 1]


def _key(feed, text):  # noqa: F811
    with pytest.raises(entry.UnusualRows) as asked:
        entry.save_csv(feed.cfg, text, by="lan")
    return asked.value.key


def test_corrections_in_a_file_need_a_reason_and_keep_the_old_values(behind):
    a, _ = usual(behind, "2018-12-31")
    old = [line.split(",")[-2:] for line in behind.path.read_text().splitlines()[-2:]]
    text = HEAD + f'30/12/2018,{a},{int(old[0][1]) + 1},,typing\n31/12/2018,,,x,"{entry.REASONS["unreliable"]}"\n'
    try:
        saved = entry.save_csv(behind.cfg, text, by="lan")
    except entry.UnusualRows as asked:
        saved = entry.save_csv(behind.cfg, text, by="lan", confirmed=asked.key)
    assert [(str(r["old_emergency"]), str(r["old_regular"]), r["reason"]) for r in log(behind)] == [(*old[0], "typing"), (*old[1], "unreliable")]
    assert saved["needs_release"] and "DỪNG" in saved["message"]


def test_a_failure_while_saving_leaves_nothing(behind, monkeypatch):
    def broken(*args, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(received, "add_version", broken)
    with pytest.raises(RuntimeError):
        entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")
    assert log(behind) == []


def test_rows_saved_after_the_night_read_its_data_say_so(behind):
    _, source, store = received.upstream(behind.cfg)
    received.receive(source, received.folder(store) / "received.csv", "2019-01-03", night=True)
    saved = entry.save_csv(behind.cfg, HEAD + two_days(behind), by="lan")
    assert not saved["in_time"] and "KHÔNG KỊP" in saved["message"] and "04/01/2019" in saved["message"]


def send(client, text="", upload=None, token=None, **fields):
    token = token or client.get("/").text.split('name="token" value="')[1].split('"')[0]
    return client.post("/save-days", data={"token": token, "rows": text, **fields}, files={"file": ("days.csv", upload or b"")})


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


def test_the_page_confirms_the_listed_rows_together(behind, monkeypatch):
    client = signed_in(page(behind, monkeypatch))
    ask = send(client, "", (HEAD + "01/01/2019,0,99999,,\n02/01/2019,0,88888,,\n").encode())
    assert ask.status_code == 422 and ask.text.count('name="confirm"') == 1 and "99999" in ask.text and "88888" in ask.text
    key = ask.text.split('name="confirm" value="')[1].split('"')[0]
    text = html.unescape(ask.text.split("<textarea")[1].split(">", 1)[1].split("</textarea>")[0]).removeprefix("\n")  # as a browser does
    assert send(client, text, confirm="yes").status_code == 422
    assert log(behind) == []
    assert send(client, text, confirm=key).status_code == 303
    assert [r["confirmed"] for r in log(behind)] == [1, 1]


def test_days_are_not_saved_from_a_wrong_session_or_an_oversized_or_unreadable_upload(behind, monkeypatch):
    client = page(behind, monkeypatch)
    good = HEAD + two_days(behind)
    assert send(client, good, token="x").status_code == 401
    signed_in(client)
    assert send(client, good, token="x").status_code == 403
    token = client.get("/").text.split('name="token" value="')[1].split('"')[0]
    assert client.post("/save-days", data={"token": token, "rows": good}).status_code == 403  # not the form of the page
    swapped = client.post("/save-days", data={"file": good}, files={"token": ("t", token.encode()), "rows": ("r", good.encode())})
    assert swapped.status_code == 403
    big = send(client, "", good.encode() + b"\n" * 200_000)
    assert big.status_code == 413 and "KB" in big.text
    assert send(client, "", good.encode() + b"\n" * entry.MAX_CSV).status_code == 422
    unreadable = send(client, "", good.encode("utf-16"))
    assert unreadable.status_code == 422 and "UTF-8" in unreadable.text
    assert log(behind) == []
