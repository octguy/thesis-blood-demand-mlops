"""What policies B and C do before they forecast: the newest value that needs a person, and weather that a day lacks."""

import json
import shutil

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, RULES, START, day, demand, empty_mlflow, happened, make, mark_unknown, nights, write  # noqa: F401  (fixtures)

from bloodcast.features import build_features
from bloodcast.ops import entry, policies, received
from bloodcast.ops.daily import _demand_frame, bootstrap, load_context, run_day
from bloodcast.ops.store import Store, reported_days
from bloodcast.sources import SourceData, load
from bloodcast.validate import DataValidationError, validate

RATIO, LAST = RULES["extreme_value_ratio"], 9


def usual_level(y, d):
    return y.loc[d - pd.Timedelta(days=LEVELS["level_window"]) : d - pd.Timedelta(days=1)].mean()


@pytest.fixture
def evenings(make, tmp_path, monkeypatch):  # noqa: F811
    """evenings(kind, y, name) -> run(n, **settings): the night for day n, reading its data as the nightly flow does."""
    from bloodcast import flows

    monkeypatch.setattr(received, "add_version", lambda home, path, sha256, cache=None: {"dvc_md5": sha256[:32], "size": 1, "sha256": sha256, "file": "f"})

    def start(kind, y, name):
        path = make.config(kind, LAST, y=y, name=name)
        ops = yaml.safe_load(open(path))
        open(path, "w").write(yaml.safe_dump({**ops, "daily_feed": True}))
        ctx = flows._load.fn(path, reset=True, before=START)
        bootstrap(ctx, START)
        ctx.store.close()

        def run(n, arrived=None):
            ctx = None
            try:
                ctx = flows._load.fn(path, before=day(n), arrived=arrived)
            except BaseException:
                received.give_up(tmp_path / name / f"{name}.db")
                raise
            ctx.defer_outcomes = True
            try:
                return flows.night.fn(ctx, str(day(n).date()))["forecasts"]["champion"]
            except BaseException:
                received.give_up(ctx.store.path)
                raise
            finally:
                ctx.store.close()

        run.path, run.csv, run.db = path, tmp_path / name / "data.csv", tmp_path / name / f"{name}.db"
        return run

    return start


def rows(run, sql):
    store = Store(run.db, readonly=True)
    try:
        return store.query(sql)
    finally:
        store.conn.close()


@pytest.mark.parametrize("kind", ["scheduled", "pool"])
@pytest.mark.parametrize("value", ["zero", "high"])
def test_an_unusual_value_stops_the_night_until_a_person_confirms_it(evenings, monkeypatch, kind, value):
    y = demand(LAST)
    y.loc[day(1)] = 0 if value == "zero" else np.ceil(RATIO * usual_level(y, day(1)))
    run = evenings(kind, y, "seen")
    run(0), run(1)
    kept = "SELECT * FROM state WHERE key NOT LIKE '%_pending' AND key != 'decision_runs' ORDER BY key"  # what MLflow has or lacks is not a decision
    before = rows(run, kept)
    with pytest.raises(policies.UnusualValue) as stop:
        run(2)
    assert (stop.value.day, stop.value.value) == (day(1), y.loc[day(1)])
    assert rows(run, "SELECT * FROM forecasts WHERE target_date = '2018-06-03'") == [] and rows(run, kept) == before
    with pytest.raises(policies.UnusualValue):  # asking again changes nothing
        run(2)

    said = entry.confirm(run.path, day(1), by="lan")
    shown = run(2)
    event, = [json.loads(r["details"]) for r in rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed'")]
    assert (event["day"], event["value"], event["by"], event["at"]) == ("2018-06-02", y.loc[day(1)], "lan", said["entered_at"])
    run(3)  # one confirmation is enough

    # The forecast is what it would have been without the check.
    monkeypatch.setattr(policies, "unusual", lambda *a: False)
    free = evenings(kind, y, "free")
    assert [free(n) for n in range(3)][2] == shown


def test_the_limit_is_the_configured_ratio_times_the_level_of_the_days_before(evenings):
    y = demand(LAST)
    limit = RATIO * usual_level(y, day(1))
    y.loc[day(1)] = np.floor(limit)  # not above it, and far above what a level that knew this day would allow
    run = evenings("scheduled", y, "t")
    for n in range(3):
        run(n)
    assert limit > np.floor(limit)


def test_a_value_exactly_at_the_limit_is_not_unusual(evenings):
    y = demand(LAST)
    y.loc[day(1) - pd.Timedelta(days=LEVELS["level_window"]) : day(0)] = 60
    limit = RATIO * 60
    assert limit == int(limit)
    y.loc[day(1)] = limit
    run = evenings("scheduled", y, "at")
    run(0), run(1), run(2)
    y.loc[day(1)] = limit + 1
    run = evenings("scheduled", y, "above")
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)


def test_a_confirmation_is_about_one_value_and_does_not_replace_the_source(evenings):
    y = demand(LAST)
    y.loc[day(1)] = 0
    run = evenings("scheduled", y, "t")
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)
    entry.confirm(run.path, day(1), by="lan")
    lines = run.csv.read_text().splitlines()
    at = 1 + (day(1) - FIRST).days
    changed = lines[at].split(",")
    changed[-1] = "9999"
    run.csv.write_text("\n".join([*lines[:at], ",".join(changed), *lines[at + 1 :]]) + "\n")
    with pytest.raises(policies.UnusualValue, match="9999"):  # another number: the word of the person was not about it
        run(2)
    changed[-1] = "61"
    run.csv.write_text("\n".join([*lines[:at], ",".join(changed), *lines[at + 1 :]]) + "\n")
    run(2)
    assert rows(run, "SELECT y FROM actuals WHERE date = '2018-06-02'") == [{"y": 61.0}]


def test_an_unusual_value_confirmed_while_typing_is_not_asked_about_again(evenings):
    y = demand(LAST)
    run = evenings("scheduled", y, "t")
    run(0), run(1)
    with pytest.raises(entry.NeedsConfirmation) as asked:
        entry.save(run.path, day(1).date(), 0, 9999, by="lan", reason="late_paper")
    entry.save(run.path, day(1).date(), 0, 9999, by="lan", reason="late_paper", confirmed=asked.value.key)
    run(2)
    assert len(rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed'")) == 1


def test_policy_a_is_not_stopped(evenings):
    y = demand(LAST)
    y.loc[day(1)] = 0
    run = evenings("once", y, "t")
    for n in range(4):
        run(n)
    assert rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed'") == []


def test_no_level_window_is_refused(make, tmp_path):  # noqa: F811
    path = make.config("scheduled", LAST)
    pipe = yaml.safe_load(open(tmp_path / "t" / "pipe.yaml"))
    del pipe["features"]["level_window"]
    open(tmp_path / "t" / "pipe.yaml", "w").write(yaml.safe_dump(pipe))
    with pytest.raises(ValueError, match="level_window"):
        load_context(path)


# --- days without a number, and rows that cannot be there yet ---------------------------------------------------------
@pytest.fixture
def arriving(evenings, tmp_path):
    """arriving(kind, broken) -> run(n): as `evenings`, but the source holds only what had arrived by that evening.
    `broken`: {day: how many times its row stands in the file}."""
    def start(kind, broken=None, y=None, name="a"):
        run, broken = evenings(kind, demand(LAST) if y is None else y, name), {} if broken is None else broken
        header, *lines = run.csv.read_text().splitlines()

        def night(n, again=False, arrived=None):
            newest = day(n) - pd.Timedelta(days=1) if arrived is None else arrived
            kept = [line for k, line in enumerate(lines[: (newest - FIRST).days + 1]) for _ in range(broken.get(FIRST + pd.Timedelta(days=k), 1))]
            run.csv.write_text("\n".join([header, *kept]) + "\n")
            return run(n, newest)

        night.path, night.db, night.broken = run.path, run.db, broken
        return night

    return start


def said_unknown(run):
    found = [json.loads(r["details"]) for r in rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed' ORDER BY rowid")]
    return [d["day"] for d in found if d["value"] is None]


@pytest.mark.parametrize("kind", ["scheduled", "pool"])
def test_a_missing_day_stops_every_night_until_it_is_marked_and_is_then_filled_as_before(arriving, kind):
    run = arriving(kind, {day(1): 0})
    run(0), run(1)
    for _ in range(2):
        with pytest.raises(policies.UnknownDays, match="2018-06-02") as stop:
            run(2)
        assert stop.value.days == [day(1)] and rows(run, "SELECT * FROM forecasts WHERE target_date = '2018-06-03'") == []
    entry.save(run.path, day(1).date(), unknown=True, by="lan")
    shown = [run(n) for n in (2, 3)]
    assert said_unknown(run) == ["2018-06-02"]  # one action, not one per night
    # Policy A fills the day without asking. All of them have the same first model, so its raw numbers must be the same.
    filled = arriving("once", {day(1): 0}, name="b")
    raw = [{k: f[k] for k in ("lower", "forecast", "upper")} for f in shown]
    assert [{k: f[k] for k in ("lower", "forecast", "upper")} for f in [filled(n) for n in range(4)][2:]] == raw and said_unknown(filled) == []


def test_two_missing_days_in_a_row_are_two_marks(arriving):
    run = arriving("scheduled", {day(1): 0, day(2): 0})
    run(0), run(1)
    with pytest.raises(policies.UnknownDays):
        run(2)
    entry.save(run.path, day(1).date(), unknown=True, by="lan")
    run(2)
    with pytest.raises(policies.UnknownDays) as stop:  # the mark was about one day
        run(3)
    assert stop.value.days == [day(2)]
    entry.save(run.path, day(2).date(), unknown=True, by="lan")
    run(3), run(4)
    assert said_unknown(run) == ["2018-06-02", "2018-06-03"]


def test_one_stop_names_every_open_day_and_the_entry_says_what_is_left(arriving):
    run = arriving("scheduled", {day(1): 0})
    run(0), run(1)
    run.broken[day(0)] = 0  # the source has lost a day it had
    with pytest.raises(policies.UnknownDays) as stop:
        run(2)
    assert stop.value.days == [day(0), day(1)]
    first = entry.save(run.path, day(1).date(), unknown=True, by="lan")["message"]
    assert "Còn 1 ngày" in first and "DỪNG" in first and "01/06/2018" in first and "cho phép" not in first
    with pytest.raises(policies.UnknownDays):
        run(2)
    assert "ngày chưa có số liệu" not in entry.save(run.path, day(0).date(), unknown=True, by="lan")["message"]
    run(2)


def test_days_that_arrive_late_need_no_mark(arriving):
    run = arriving("scheduled", {day(1): 0})
    run(0), run(1)
    with pytest.raises(policies.UnknownDays):
        run(2)
    run.broken.clear()  # the row came
    run(2)
    assert said_unknown(run) == [] and rows(run, "SELECT y FROM actuals WHERE date = '2018-06-02'") == [{"y": float(demand(LAST).loc[day(1)])}]


def test_a_day_marked_unknown_can_get_its_number_later(arriving):
    run, y = arriving("scheduled", {day(1): 0}), demand(LAST)
    run(0), run(1)
    entry.save(run.path, day(1).date(), unknown=True, by="lan")
    run(2), run(3)
    entry.save(run.path, day(1).date(), 0, int(y.loc[day(1)]), by="lan")
    shown = run(4)
    received_, = rows(run, "SELECT late_days, changed_days FROM data_versions WHERE forecast_date = '2018-06-05'")
    assert json.loads(received_["late_days"]) == ["2018-06-02"] and rows(run, "SELECT y FROM actuals WHERE date = '2018-06-02'") == [{"y": float(y.loc[day(1)])}]
    whole = arriving("scheduled", name="b")
    assert [whole(n) for n in range(5)][4]["forecast"] == shown["forecast"]


def test_a_number_that_is_marked_unknown_again_stops_nothing(arriving):
    run = arriving("scheduled")
    for n in range(3):
        run(n)
    entry.save(run.path, day(1).date(), unknown=True, by="lan", reason="unreliable")
    seen = "SELECT * FROM monitoring WHERE date = '2018-06-02'"
    before = rows(run, seen)
    run(3)
    assert said_unknown(run) == ["2018-06-02"]
    # The number is in no reported error any more. What the night saw then stays.
    assert rows(run, "SELECT * FROM actuals WHERE date = '2018-06-02'") == [] and before == rows(run, seen) != []
    store = Store(run.db, readonly=True)
    assert [r["date"] for r in reported_days(store)] == ["2018-06-01", "2018-06-03"]
    store.conn.close()


@pytest.mark.parametrize("first", ["later row", "unusual value"])
def test_a_missing_day_shows_after_another_stop_was_settled(arriving, first):
    y = demand(LAST)
    if first == "later row":  # day 1 is missing, and day 0 has come to stand there twice
        run = arriving("scheduled", {day(1): 0})
        run(0), run(1)
        run.broken[day(0)] = 2
        with pytest.raises(received.LaterRow):
            run(2)
        run.broken[day(0)] = 1
        with pytest.raises(policies.UnknownDays):
            run(2)
        entry.save(run.path, day(1).date(), unknown=True, by="lan")
        run(2), run(3)
    else:  # the newest day is a real 0, and an old number has been taken out of the source since
        y.loc[day(2)] = 0
        run = arriving("scheduled", y=y)
        for n in range(3):
            run(n)
        with pytest.raises(policies.UnusualValue):
            run(3)
        entry.confirm(run.path, day(2), by="lan")
        run.broken[day(1)] = 0
        with pytest.raises(policies.UnknownDays) as stop:
            run(3)
        assert stop.value.days == [day(1)]
        entry.save(run.path, day(1).date(), unknown=True, by="lan")
        run(3)  # the word about the 0 still counts
        assert len(rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed'")) == 2


@pytest.mark.parametrize("kind", ["scheduled", "pool", "once"])
def test_a_row_entered_twice_stops_the_same_evening_except_under_policy_a(arriving, kind):
    run = arriving(kind, {day(1): 2})
    run(0), run(1)
    if kind == "once":
        return run(2)
    with pytest.raises(received.LaterRow, match="2018-06-09"):  # read as the same weekday of the next week
        run(2)
    run.broken.clear()
    run(2), run(3)


def test_missing_and_doubled_days_are_found_on_the_first_evening_in_every_month(tmp_path):
    """The calendar of the public file: 2016 to 2019, without 1 March 2019, which a person has marked by then."""
    from types import SimpleNamespace

    days = pd.date_range("2016-01-01", "2019-12-31")
    write(tmp_path / "data.csv", pd.Series(60 + np.arange(len(days)) % 7, days), missing=[pd.Timestamp("2019-03-01")])
    raw = pd.read_csv(tmp_path / "data.csv")
    kept = days[days != "2019-03-01"]
    for year in range(2016, 2020):
        raw[f"Y{year}"] = (kept.year == year).astype(int)
    raw.to_csv(tmp_path / "data.csv", index=False)
    header, *lines = (tmp_path / "data.csv").read_text().splitlines()
    source, target = {"name": "zenodo_platelet", "path": str(tmp_path / "now.csv"), "start_date": "2016-01-01"}, "platelet_total"
    mark_unknown(tmp_path / "s.db", [pd.Timestamp("2019-03-01")])

    def stopped_by(evening, times):
        """`times`: how often the row of this evening stands in the file."""
        n = kept.get_loc(evening)
        (tmp_path / "now.csv").write_text("\n".join([header, *lines[:n], *[lines[n]] * times]) + "\n")
        ctx = SimpleNamespace(data=None, target=target, pcfg={"source": source}, store=SimpleNamespace(path=tmp_path / "s.db", query=lambda sql: []))
        try:
            received.refuse_later(source, evening)
            ctx.data = load(source)
            policies.look_for_gaps(ctx, evening + pd.Timedelta(days=1))
        except (policies.UnknownDays, received.LaterRow) as stop:
            return type(stop).__name__

    table = {(year, month): [stopped_by(pd.Timestamp(year, month, 15), times) for times in (0, 1, 2)] for year in (2018, 2019) for month in range(1, 13)}
    assert table == dict.fromkeys(table, ["UnknownDays", None, "LaterRow"]) and len(table) == 24


def test_a_night_made_up_later_may_find_newer_days_in_the_file(arriving):
    run = arriving("scheduled")
    run(0), run(1)
    run(2, arrived=day(3))  # the night was lost, and day 3 is over
    run(3, arrived=day(3)), run(4)


def test_the_live_flow_says_which_day_can_have_arrived(monkeypatch):
    from bloodcast import flows

    seen = []
    monkeypatch.setattr(received, "refuse_later", lambda source, last, store: seen.append(last))
    monkeypatch.setattr(received, "receive", lambda *a, **k: None)
    monkeypatch.setattr(flows, "load_context", lambda *a, **k: "ctx")
    for policy, arrived in (({"kind": "pool"}, day(4)), ({"kind": "once"}, day(4)), (None, day(4)), ({"kind": "scheduled"}, None)):
        monkeypatch.setattr(received, "upstream", lambda config, policy=policy: ({"policy": policy, "daily_feed": True, "simulation": {"start": "2018-06-01"}}, {}, "x.db"))
        monkeypatch.setattr(flows.yaml, "safe_load", lambda text: {"daily_feed": True})
        flows._load.fn(__file__, before=day(4), arrived=arrived)
    assert seen == [day(4)]


# --- weather ----------------------------------------------------------------------------------------------------------
WEATHER = ["max_temp", "min_temp", "rainy"]


def with_weather(path, lack=()):
    """Weather that differs on every day, left empty on the days in `lack`."""
    raw = pd.read_csv(path)
    raw["MaxTemp"], raw["MinTemp"], raw["rainy"] = 20 + np.arange(len(raw)) / 100, 10 + np.arange(len(raw)) / 100, np.arange(len(raw)) % 2
    for d in lack:
        raw.loc[(d - FIRST).days, ["MaxTemp", "MinTemp", "rainy"]] = np.nan
    raw.to_csv(path, index=False)


def weather_config(make, tmp_path, name, lack=(), **pipe_changes):  # noqa: F811
    path = make.config("scheduled", LAST, name=name)
    home = tmp_path / name
    with_weather(home / "data.csv", lack)
    pipe = yaml.safe_load(open(home / "pipe.yaml"))
    pipe["features"]["exogenous"] = WEATHER
    open(home / "pipe.yaml", "w").write(yaml.safe_dump(pipe))
    return path


def test_a_day_without_weather_uses_the_last_day_that_has_it_and_says_so(make, tmp_path, caplog):  # noqa: F811
    path = weather_config(make, tmp_path, "t", lack=[day(1), day(2)])
    ctx = load_context(path)
    ctx.defer_outcomes = True
    bootstrap(ctx, START)
    # Only what was known on each evening may be in the record of that evening.
    nights_seen = []
    for n in range(5):
        whole = ctx.data
        known = whole.exog.index < day(n)
        ctx.data = SourceData(whole.demand[whole.demand["date"] < day(n)], whole.exog[known])
        run_day(ctx, day(n))
        ctx.data = whole
        nights_seen.append(len(happened(ctx, "weather_filled")))
    ctx.store.close()
    filled = [(n, d["day"], d["taken_from"]) for _, n, d in happened(load_context(path), "weather_filled") if d["column"] == "rainy"]
    assert filled == [(2, "2018-06-02", "2018-06-01"), (3, "2018-06-03", "2018-06-01")] and nights_seen == [0, 0, 3, 6, 6]
    assert "2018-06-03 has no max_temp: that of 2018-06-01 is used" in caplog.text
    # Weather of day n is an input of day n + 1. Later weather is used by nobody earlier.
    frame, whole = ctx.frame, load({"name": "zenodo_platelet", "path": tmp_path / "t" / "data.csv", "start_date": str(FIRST.date())}).exog
    assert frame.at[day(3), "exog_max_temp"] == frame.at[day(2), "exog_max_temp"] == whole.at[day(0), "max_temp"]
    assert frame.at[day(4), "exog_max_temp"] == whole.at[day(3), "max_temp"]


def test_without_a_policy_missing_weather_still_stops_and_nothing_before_it_always_does():
    dates = pd.date_range("2020-01-01", periods=4)
    data = lambda w: SourceData(pd.DataFrame({"date": dates, "series": "s", "y": 1.0}), pd.DataFrame({"t": w}, index=dates))  # noqa: E731
    gap, first = data([1, np.nan, 3, 4]), data([np.nan, 2, 3, 4])
    with pytest.raises(DataValidationError, match="1 giá trị rỗng"):
        validate(gap, ["s"])
    check = next(c for c in validate(gap, ["s"], exog_filled=True) if c.name == "exog_no_missing")
    assert (check.level, check.passed) == ("WARNING", False) and "1 được lấy" in check.detail
    with pytest.raises(DataValidationError):
        validate(first, ["s"], exog_filled=True)


def test_full_weather_gives_byte_identical_frames_and_both_paths_fill_alike(make, tmp_path):  # noqa: F811
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import run_policy_study as tool

    features = {"lags": [1, 7], "rolling_windows": [7], "exogenous": WEATHER, **LEVELS}
    (tmp_path / "h.yaml").write_text("holidays: []\n")
    for lack in ((), (day(1), day(2)), (day(4),)):
        path = tmp_path / "data.csv"
        shutil.copyfile(Path(make.config("scheduled", LAST, name=f"w{len(lack)}{len(str(lack))}")).parent / "data.csv", path)
        with_weather(path, lack)
        rows_, source = len(pd.read_csv(path)), {"name": "zenodo_platelet", "path": str(path), "start_date": str(FIRST.date())}
        raw = load(source)
        s = {"source": source, "source_rows": rows_, "target_series": "platelet_total", "end": str(day(LAST).date()), "holidays_file": str(tmp_path / "h.yaml"),
             "fill_from_days_before": 7, "features": features}
        mine, _ = tool.make_frame(s)
        loop = _demand_frame(raw, "platelet_total", features)[2].loc[: mine.index[-1]]
        y = raw.demand[raw.demand["series"] == "platelet_total"].set_index("date")["y"].asfreq("D")
        as_before = build_features(y, raw.exog, {**features, "holidays": []})
        for frame in (loop, mine):
            assert list(frame.columns) == list(as_before.columns) and frame.to_numpy().tobytes() == as_before.to_numpy().tobytes()


def test_a_validation_error_names_each_failed_check_with_its_days():
    dates = pd.date_range("2020-01-01", periods=4)
    data = SourceData(pd.DataFrame({"date": dates, "series": "s", "y": [1.0, -2, 3, -4]}), pd.DataFrame({"t": [1, 2, 3, 4.0]}, index=dates))
    with pytest.raises(DataValidationError) as stop:
        validate(data, ["s"])
    assert stop.value.failed == {"non_negative": [dates[1], dates[3]]}
    data.exog.iloc[0] = np.nan
    with pytest.raises(DataValidationError) as stop:
        validate(data, ["s"])
    assert set(stop.value.failed) == {"non_negative", "exog_no_missing"}


def test_public_lows_and_strict_limits():
    # Real Zenodo totals and sums of the preceding 90 days (including the filled day in March).
    for value, preceding in [(12, 5686), (4, 5611), (3, 5542), (2, 5954), (4, 6091), (6, 6032),
                             (9, 7694), (5, 7628), (4, 7511)]:
        assert policies.unusual(value, preceding / 90, 5)
    assert [policies.unusual(v, 60, 5) for v in (0, 11, 12, 300, 301)] == [True, True, False, False, True]
    assert not policies.unusual(1, float("nan"), 5)
    assert policies.unusual(0, float("nan"), 5)


def test_lost_digit_and_late_correction_stop_until_confirmed(evenings):
    y = demand(LAST)
    y.loc[day(1)] = 12  # G8: 6 + 60 read as 6 + 6
    run = evenings("pool", y, "low")
    run(0), run(1)
    with pytest.raises(policies.UnusualValue, match="thấp hơn"):
        run(2)
    entry.confirm(run.path, day(1), by="lan")
    run(2)
    y.loc[day(1)] = 11
    write(run.csv, y)
    with pytest.raises(policies.UnusualValue, match="11 túi"):
        run(3)
    with received.log_for(run.db) as log:
        assert [d for d, _, _ in entry.Desk(run.path).waiting(log, "lan")] == [day(1)]
    entry.confirm(run.path, day(1), by="lan")
    run(3), run(4)


@pytest.mark.parametrize("count,end", [(7, 19), (14, 19), (7, 35)])
def test_missing_whole_weeks_do_not_name_guessed_dates(tmp_path, count, end):
    path = tmp_path / "short.csv"
    write(path, demand(end), missing=pd.date_range(day(4), periods=count))
    source = {"name": "zenodo_platelet", "path": path, "start_date": str(FIRST.date())}
    with pytest.raises(DataValidationError, match=f"thiếu {count} dòng.*không xác định.*[Kk]iểm tra") as stop:
        received.refuse_later(source, day(end))
    assert "2018" not in str(stop.value)


def test_a_week_supplied_by_hand_is_not_a_missing_week(arriving):
    run = arriving("pool", {day(i): 0 for i in range(7)})
    run(0)
    for i in range(7):
        entry.save(run.path, day(i).date(), 0, 70, by="lan")
        run(i + 1)
