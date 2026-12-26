"""The hospital's table of daily totals as a source of the nightly loop, policy C included. Made-up numbers only."""

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, day, demand, empty_mlflow, make  # noqa: F401  (fixtures)
from test_unusual_day import RATIO, evenings, rows, usual_level  # noqa: F401  (fixtures)

from bloodcast import privacy, sources
from bloodcast.ops import entry, policies

LAST = 9


def table(path, y, missing=()):
    """The same demand as test_policies.write, in the hospital's format: dates, and another product that is not read."""
    kept = y[~y.index.isin(pd.DatetimeIndex(missing))]
    pd.DataFrame({"date": kept.index.strftime("%Y-%m-%d"), "red": kept.to_numpy(int), "plasma": 7}).to_csv(path, index=False)


@pytest.fixture
def hospital(evenings, make, monkeypatch, tmp_path):  # noqa: F811
    """hospital(kind, y, name) -> run(n), as `evenings`, but reading the hospital's format."""
    monkeypatch.setattr(privacy, "PRIVATE_REPORTS", tmp_path)
    config = make.config

    def start(kind, y, name, missing=()):
        def changed(*args, **kwargs):
            path = config(*args, **kwargs)
            ops = yaml.safe_load(open(path))
            pipe = yaml.safe_load(open(ops["pipeline_config"]))
            table(tmp_path / name / "data.csv", y, missing)
            pipe["source"] = {"name": "hospital_daily", "path": str(tmp_path / name / "data.csv"), "start_date": str(FIRST.date()), "series": "RBC_ALL", "column": "red"}
            open(ops["pipeline_config"], "w").write(yaml.safe_dump(pipe))
            open(path, "w").write(yaml.safe_dump({**ops, "target_series": "RBC_ALL"}))
            return path

        monkeypatch.setattr(make, "config", changed)
        try:
            return evenings(kind, y, name)
        finally:
            monkeypatch.setattr(make, "config", config)

    return start


@pytest.mark.parametrize("kind", ["pool", "once"])
def test_the_same_demand_gives_the_same_forecasts_in_either_format(evenings, hospital, kind):  # noqa: F811
    y = demand(LAST)
    shown = []
    for start, name in ((evenings, "public"), (hospital, "private")):  # one after the other: each has its own MLflow
        run = start(kind, y, name)
        shown.append([run(n) for n in range(5)])
    assert shown[0] == shown[1]


def test_an_unusual_number_stops_policy_c_until_a_person_confirms_it(hospital):
    y = demand(LAST)
    y.loc[day(1)] = np.ceil(RATIO * usual_level(y, day(1)))
    run = hospital("pool", y, "t")
    run(0), run(1)
    with pytest.raises(policies.UnusualValue):
        run(2)
    entry.confirm(run.path, day(1), by="lan")
    run(2)
    assert len(rows(run, "SELECT * FROM model_events WHERE event = 'value_confirmed'")) == 1


def test_a_missing_month_stops_policy_c_until_each_day_is_marked_unknown(hospital):
    y, gap = demand(LAST), pd.date_range(day(-100), day(-70))
    run = hospital("pool", y, "t", missing=gap)
    with pytest.raises(policies.UnknownDays) as stop:
        run(0)
    assert stop.value.days == list(gap)
    for d in gap:
        entry.save(run.path, d.date(), unknown=True, by="lan")
    run(0)


def test_operation_can_begin_right_after_a_missing_month(hospital):
    """Learn from the days before the gap, operate from the first day after it: the table ends when the gap begins."""
    y, gap = demand(LAST), pd.date_range(day(-31), day(-1))
    run = hospital("pool", y, "t", missing=gap)
    with pytest.raises(policies.UnknownDays) as stop:
        run(0)
    assert stop.value.days == list(gap)
    for d in gap:
        entry.save(run.path, d.date(), unknown=True, by="lan")
    run(0), run(1)


def test_a_total_can_be_entered_and_corrected_but_not_split(hospital):
    run = hospital("pool", demand(LAST), "t", missing=[day(0)])
    run(0)
    with pytest.raises(entry.Refused, match="chỉ có tổng"):
        entry.save(run.path, day(0).date(), 3, 60, by="lan")
    assert entry.save(run.path, day(0).date(), 0, 63, by="lan")["regular"] == 63
    assert entry.save(run.path, day(0).date(), 0, 64, by="lan", reason="typing")["old_regular"] == 63
    run(1)
    assert rows(run, "SELECT y FROM actuals ORDER BY date DESC LIMIT 1")[0]["y"] == 64


def source(path, **more):
    return {"name": "hospital_daily", "path": str(path), "start_date": "2025-01-01", "series": "RBC_ALL", "column": "red", **more}


def test_an_empty_cell_is_unknown_and_the_weather_ends_with_the_table(tmp_path):
    (tmp_path / "t.csv").write_text("date,red\n2025-01-01,5\n2025-01-02,\n2025-01-04,0\n")
    pd.DataFrame({"date": pd.date_range("2024-12-30", "2025-01-09"), "hot": range(11)}).to_csv(tmp_path / "w.csv", index=False)
    data = sources.load(source(tmp_path / "t.csv", weather={"path": str(tmp_path / "w.csv"), "columns": {"max_temp": "hot"}}))
    assert data.demand["y"].isna().tolist() == [False, True, False] and data.demand["y"].iloc[2] == 0
    assert data.exog["max_temp"].tolist() == [2, 3, 4, 5]  # 3 January has no line, yet its weather is known


@pytest.mark.parametrize(("lines", "why"), [
    ("2025-01-02,5\n2025-01-01,5\n", "tăng dần"), ("2025-01-01,5\n2025-01-01,5\n", "một dòng"), ("01/02/2025,5\n", "YYYY-MM-DD"),
    ("2025-01-01,-1\n", "số nguyên"), ("2025-01-01,2.5\n", "số nguyên"), ("2024-12-31,5\n", "start_date"),
])
def test_a_table_that_could_be_read_wrongly_is_refused(tmp_path, lines, why):
    (tmp_path / "t.csv").write_text("date,red\n" + lines)
    with pytest.raises(ValueError, match=why):
        sources.load(source(tmp_path / "t.csv"))


def test_results_of_the_hospital_stay_in_the_private_folder(tmp_path):
    with pytest.raises(privacy.PrivacyError):
        privacy.check_output_dir(tmp_path, source(tmp_path / "t.csv"))
