"""When the entry page asks for a confirmation, and what one confirmation covers: the values on which a night of policy B
or C would stop, asked about under every configuration, shown exactly, for one user and one state of the log. Synthetic data."""

import contextlib
import html
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml
from test_entry import HEAD, page, post, send, signed_in
from test_policies import FIRST, RULES, day, demand, empty_mlflow, make  # noqa: F401  (fixtures)
from test_unusual_day import LAST, arriving, evenings, rows, usual_level  # noqa: F401  (fixtures)

from bloodcast.ops import entry, policies, received

Y = demand(LAST)
HIGH = 9999


@pytest.fixture
def store(arriving):  # noqa: F811
    """Two forecasts are out and 2 June has not arrived: today is 2 June, the next forecast is for the 3rd."""
    run = arriving("scheduled", {day(1): 0})
    run(0), run(1)
    run.cfg = run.path
    return run


def asked(run, *args, by="lan", **kw):
    with pytest.raises(entry.NeedsConfirmation) as stop:
        entry.save(run.path, *args, by=by, **kw)
    return stop.value


def log(run):
    with contextlib.closing(received.entry_log(received.folder(run.db))) as con:
        return [dict(r) for r in con.execute("SELECT * FROM entries ORDER BY id")]


def vn(n):
    return day(n).strftime("%d/%m/%Y")


def test_the_question_is_the_one_of_the_night(store):
    limit = RULES["extreme_value_ratio"] * usual_level(Y, day(1))
    for value in (0, int(limit) + 1):
        assert f"{value} (cấp cứu 0, thường {value})" in str(asked(store, day(1).date(), 0, value))
    # Below the limit the night would go on. Whoever types a value that no day of the window had is still asked, once.
    key = asked(store, day(1).date(), int(limit), 0).key
    assert entry.save(store.path, day(1).date(), int(limit), 0, by="lan", confirmed=key)["confirmed"] == 1
    store(2)
    # A night looks at the newest day only; a wrong number typed for an earlier day is asked about as well.
    asked(store, day(-30).date(), 0, HIGH, reason="typing")


def test_policy_a_asks_and_its_night_goes_on(arriving):  # noqa: F811
    run = arriving("once", {day(1): 0})
    run(0), run(1)
    asked(run, day(1).date(), 0, HIGH)
    key = asked(run, day(1).date(), 0, 0).key
    assert entry.save(run.path, day(1).date(), 0, 0, by="lan", confirmed=key)["confirmed"] == 1
    run(2)


def test_a_value_confirmed_while_typing_does_not_stop_the_night(store):
    key = asked(store, day(1).date(), 0, 0).key
    assert entry.save(store.path, day(1).date(), 0, 0, by="lan", confirmed=key)["confirmed"] == 1
    store(2)
    assert len(rows(store, "SELECT * FROM model_events WHERE event = 'value_confirmed'")) == 1


def test_a_key_is_for_one_user_these_numbers_and_the_log_as_it_was(store):
    first = asked(store, day(1).date(), 0, HIGH)
    assert asked(store, day(1).date(), 0, HIGH, by="minh", confirmed=first.key).key != first.key
    assert asked(store, day(1).date(), 1, HIGH - 1, confirmed=first.key).key != first.key  # another split, the same total
    asked(store, day(1).date(), 0, HIGH, confirmed="yes")
    entry.save(store.path, day(0).date(), 0, 61, by="minh", reason="typing")  # any save in between
    second = asked(store, day(1).date(), 0, HIGH, confirmed=first.key)
    entry.save(store.path, day(1).date(), 0, HIGH, by="lan", confirmed=second.key)
    entry.save(store.path, day(1).date(), 0, 60, by="lan", reason="typing")
    asked(store, day(1).date(), 0, HIGH, reason="typing", confirmed=second.key)  # used once
    assert [r["confirmed"] for r in log(store)] == [0, 1, 0]


def test_the_key_of_a_table_covers_every_row_and_its_reason(store):
    def ask(ordinary, high, reason="typing", key=""):
        with pytest.raises(entry.NeedsConfirmation) as stop:
            entry.save_csv(store.path, HEAD + f"{vn(-3)},0,{ordinary},,{reason}\n{vn(1)},{high},,\n", by="lan", confirmed=key)
        assert [line for line, _ in stop.value.rows] == [3]
        return stop.value.key

    key = ask(61, "0,9999")
    assert len({key, ask(62, "0,9999", key=key), ask(61, "1,9998", key=key), ask(61, "0,9999", "double", key=key)}) == 4
    entry.save_csv(store.path, HEAD + f"{vn(-3)},0,61,,typing\n{vn(1)},0,9999,,\n", by="lan", confirmed=key)
    assert [r["confirmed"] for r in log(store)] == [0, 1]


def test_the_page_asks_with_a_key_and_refuses_other_numbers(store, monkeypatch):
    client = signed_in(page(store, monkeypatch))
    ask = post(client, day=vn(1), emergency="0", regular="9999")
    key = ask.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    assert ask.status_code == 422 and ask.text.count('type="checkbox" name="confirm"') == 1
    assert post(client, day=vn(1), emergency="0", regular="8888", confirm=key).status_code == 422
    assert post(client, day=vn(1), emergency="0", regular="9999", confirm="yes").status_code == 422
    assert log(store) == []
    assert post(client, day=vn(1), emergency="0", regular="9999", confirm=key).status_code == 303
    assert [r["confirmed"] for r in log(store)] == [1]


def test_the_page_confirms_a_table_from_a_file(store, monkeypatch):
    client = signed_in(page(store, monkeypatch))
    ask = send(client, "", (HEAD + f"{vn(1)},0,9999,,\n").encode())
    key = ask.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    text = html.unescape(ask.text.split("<textarea")[1].split(">", 1)[1].split("</textarea>")[0]).removeprefix("\n")  # as a browser does
    assert send(client, text, confirm="yes").status_code == 422
    assert send(client, text, confirm=key).status_code == 303


def test_a_value_that_stopped_the_night_is_confirmed_on_the_page_without_typing_it(arriving, monkeypatch):  # noqa: F811
    y = Y.copy()
    y.loc[day(1)] = 0
    run = arriving("scheduled", y=y)
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)
    client = signed_in(page(SimpleNamespace(cfg=run.path), monkeypatch))
    shown = client.get("/").text
    assert "Cần xác nhận" in shown and "0 (cấp cứu 0, thường 0)" in shown
    token, key = (shown.split(f'name="{name}" value="')[1].split('"')[0] for name in ("token", "confirm"))
    assert client.post("/confirm", data={"token": "x", "day": vn(1), "confirm": key}).status_code == 403
    assert client.post("/confirm", data={"token": token, "day": "x", "confirm": key}).status_code == 422
    entry.save(run.path, day(1).date(), 0, HIGH, by="minh", reason="typing",
               confirmed=asked(run, day(1).date(), 0, HIGH, by="minh", reason="typing").key)
    changed = client.post("/confirm", data={"token": token, "day": vn(1), "confirm": key})
    assert changed.status_code == 422 and "9999" in changed.text and log(run)[-1]["entered_by"] == "minh"
    entry.save(run.path, day(1).date(), 0, 0, by="minh", reason="typing", confirmed=asked(run, day(1).date(), 0, 0, by="minh", reason="typing").key)
    assert "Cần xác nhận" not in client.get("/").text  # confirmed by the one who typed it
    run(2)


def test_the_confirm_button_lets_the_stopped_night_go_on(arriving, monkeypatch):  # noqa: F811
    y = Y.copy()
    y.loc[day(1)] = 0
    run = arriving("scheduled", y=y)
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)
    client = signed_in(page(SimpleNamespace(cfg=run.path), monkeypatch))
    shown = client.get("/").text
    token, key = (shown.split(f'name="{name}" value="')[1].split('"')[0] for name in ("token", "confirm"))
    assert client.post("/confirm", data={"token": token, "day": vn(1), "confirm": key}).status_code == 303
    after = client.get("/").text
    assert "Đã xác nhận" in after and "Cần xác nhận" not in after and "Xác nhận số đúng" in after
    run(2)


def test_the_command_line_shows_the_numbers_before_it_takes_a_word_for_them(arriving, capsys):  # noqa: F811
    y = Y.copy()
    y.loc[day(1)] = 0
    run = arriving("scheduled", y=y)
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)
    right = ["confirm", "--config", run.path, "--day", str(day(1).date()), "--by", "lan"]
    add = ["add", "--config", run.path, "--day", str(day(1).date()), "--by", "lan", "--reason", "typing", "--emergency", "0", "--regular", "9999"]

    def key(args):
        assert entry.main(args) == 3
        said = capsys.readouterr().err
        return said, said.split("--confirm ")[1].strip()

    said, old = key(right)
    assert "0 (cấp cứu 0, thường 0)" in said
    said, new = key(add)
    assert "9999" in said and entry.main([*add, "--confirm", new]) == 0
    said, now = key([*right, "--confirm", old])
    assert "9999" in said and entry.main([*right, "--confirm", now]) == 0


# --- What the format of the source can hold ---------------------------------------------------------------------------


def test_days_that_the_file_would_read_as_other_days_are_refused(store, monkeypatch):
    """The source has no dates. After 7 missing days in one month the next row is read as the first missing one."""
    monkeypatch.setenv("OPS_MODE", "live")  # today is the real date
    a = [int(Y.loc[day(0)]), 70]
    with pytest.raises(entry.Refused, match=f"từ {vn(1)} đến {vn(7)}.*7 ngày liền"):
        entry.save_csv(store.path, HEAD + f"{vn(8)},0,{a[0]},,\n{vn(9)},0,{a[1]},,\n", by="lan")
    assert log(store) == []
    entry.save_csv(store.path, HEAD + f"{vn(4)},0,60,,\n{vn(8)},0,{a[0]},,\n{vn(9)},0,{a[1]},,\n", by="lan")
    _, source, db = received.upstream(store.path)
    with contextlib.closing(received.entry_log(received.folder(db))) as con:
        content = received.file_until(source, received.latest_entries(con), day(30))
    demand_ = received.read(source, content).demand.query("series == 'platelet_total'").set_index("date")["y"]
    assert demand_.loc[[day(4), day(8), day(9)]].tolist() == [60, *a] and demand_.index[-1] == day(9)
    with pytest.raises(entry.Refused, match="7 ngày liền"):  # taking out the day between them
        entry.save(store.path, day(4).date(), unknown=True, by="lan", reason="unreliable")


def test_rows_that_source_nrows_would_cut_off_are_refused(store):
    ops = yaml.safe_load(open(store.path))
    with open(store.path, "w") as file:
        yaml.safe_dump({**ops, "source_nrows": (day(0) - FIRST).days + 1}, file)
    with pytest.raises(entry.Refused, match="chưa nhận thêm ngày mới. Hãy báo người phụ trách"):
        entry.save(store.path, day(1).date(), 0, 60, by="lan")
    assert log(store) == []


def test_the_first_day_can_be_marked_unknown_and_filled_again(store):
    entry.save(store.path, FIRST.date(), unknown=True, by="lan", reason="unreliable")
    assert "2 ngày" not in entry.save(store.path, day(1).date(), 0, 60, by="lan")["message"]
    assert "Chưa đủ ngày" in str(asked(store, FIRST.date(), 0, 0))
    entry.save(store.path, FIRST.date(), 0, 61, by="lan")
    with pytest.raises(entry.Refused, match="trước ngày đầu tiên"):
        entry.save(store.path, (FIRST - pd.Timedelta(days=1)).date(), 0, 61, by="lan")


def test_pool_requires_only_unmarked_days_and_accepts_unknown(arriving, monkeypatch):  # noqa: F811
    run = arriving("pool", {day(1): 0})
    run(0), run(1)
    client = signed_in(page(SimpleNamespace(cfg=run.path), monkeypatch))
    assert "Chưa có số thì chọn “Chưa biết”" in client.get("/").text
    assert post(client, day=vn(1), known="no").status_code == 303
    body = client.get("/").text
    assert "Dự báo sẽ dừng" not in body and "Đã ghi “Chưa biết”" in body
    run(2)


def test_one_missing_day_reads_as_a_reminder_and_the_page_opens_today_and_yesterday(store, monkeypatch):
    """Two nurses who came to correct yesterday took the warning about today for a block of what they were doing."""
    client = signed_in(page(store, monkeypatch))
    today, before, coming = "02/06/2018", "01/06/2018", "03/06/2018"
    a = int(Y[day(0)])
    assert post(client, day=before, emergency=a - 1, regular=0, reason="typing").status_code == 303
    body = client.get("/").text
    assert f"Nhớ nhập ngày {today} (hôm nay)" in body and f"dự báo ngày {coming} sẽ dừng" in body and "nếu chưa bổ sung" not in body
    assert f'<a href="./?day={today}">hôm nay {today}</a> · <a href="./?day={before}">hôm qua {before}</a>' in body
    said = body.split('class="note done"')[1].split("</div>")[0]
    assert f"Dự báo ngày {today} đã phát hành, không đổi." in said


def test_page_explains_low_total_and_confirms_it_once(store, monkeypatch):
    client = signed_in(page(store, monkeypatch))
    ask = post(client, day=vn(1), emergency="6", regular="6")
    assert ask.status_code == 422 and "Tổng thấp hơn" in ask.text and "4,5" in ask.text
    key = ask.text.split('type="checkbox" name="confirm" value="')[1].split('"')[0]
    assert post(client, day=vn(1), emergency="6", regular="6", confirm=key).status_code == 303
    store(2)
    assert [r["confirmed"] for r in log(store)] == [1]


def test_first_full_average_is_checked_even_before_all_model_features_exist(store):
    cfg = yaml.safe_load(open(store.path))
    path = cfg["pipeline_config"]
    pipe = yaml.safe_load(open(path))
    pipe["features"].update(level_window=90, level_min_periods=28, rolling_windows=[7, 28])
    with open(path, "w") as output:
        yaml.safe_dump(pipe, output)
    desk = entry.Desk(store.path)
    early = FIRST + pd.Timedelta(days=28)
    content = desk.file({str(early.date()): (0, 6)})
    assert "Tổng thấp hơn" in desk.unusual(content, [early])[early]


def test_page_avoids_guessed_dates_for_a_missing_week(store, monkeypatch):
    _, source, _ = received.upstream(store.path)
    raw = pd.read_csv(source["path"])
    raw.iloc[:-6].to_csv(source["path"], index=False)
    page_text = signed_in(page(store, monkeypatch)).get("/").text
    assert "thiếu 7 dòng" in page_text and "không xác định" in page_text
    assert "Chưa nhập:" not in page_text
