"""What policies B and C do before they forecast: the newest value that needs a person, and weather that a day lacks."""

import json
import shutil

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, RULES, START, day, demand, empty_mlflow, happened, make, nights  # noqa: F401  (fixtures)

from bloodcast.features import build_features
from bloodcast.ops import entry, policies, received
from bloodcast.ops.daily import _demand_frame, bootstrap, load_context, run_day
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

        def run(n):
            ctx = flows._load.fn(path, before=day(n))
            ctx.defer_outcomes = True
            try:
                return flows.night.fn(ctx, str(day(n).date()))["forecasts"]["champion"]
            except BaseException:
                received.give_up(ctx.store.path, day(n))
                raise
            finally:
                ctx.store.close()

        run.path, run.csv, run.db = path, tmp_path / name / "data.csv", tmp_path / name / f"{name}.db"
        return run

    return start


def rows(run, sql):
    from bloodcast.ops.store import Store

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
    kept = "SELECT * FROM state WHERE key NOT LIKE '%_pending' ORDER BY key"  # what MLflow still lacks is not a decision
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
    entry.save(run.path, day(1).date(), 0, 9999, by="lan", reason="late_paper", confirmed=True)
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
