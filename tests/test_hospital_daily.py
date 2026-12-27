"""The hospital's table of daily totals as a source of the nightly loop, policy C included. Made-up numbers only."""

import numpy as np
import pandas as pd
import pytest
import yaml
from test_policies import FIRST, LEVELS, day, demand, empty_mlflow, make  # noqa: F401  (fixtures)
from test_unusual_day import RATIO, evenings, rows, usual_level  # noqa: F401  (fixtures)

from bloodcast import privacy, sources
from bloodcast.hospital import ContractError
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
            pipe["source"] = source(tmp_path / name / "data.csv", FIRST.date(), "2018-12-31")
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
    with pytest.raises(entry.Refused, match="chỉ ghi tổng số"):
        entry.save(run.path, day(0).date(), 3, 60, by="lan")
    assert entry.save(run.path, day(0).date(), 0, 63, by="lan")["regular"] == 63
    assert entry.save(run.path, day(0).date(), 0, 64, by="lan", reason="typing")["old_regular"] == 63
    run(1)
    assert rows(run, "SELECT y FROM actuals ORDER BY date DESC LIMIT 1")[0]["y"] == 64


def contract(first="2025-01-01", last="2025-12-31", **more):
    return {"contract_version": "0.4", "layout": "daily_totals", "counts": "issued", "day_cutoff_local": "unknown", "coverage_start": str(first), "coverage_end": str(last),
            "columns": {"red": "RBC"}, "not_used": ["plasma"], **more}


def source(path, first="2025-01-01", last="2025-12-31", **more):
    return {"name": "hospital_daily", "path": str(path), "start_date": str(first), "product": "RBC", "metadata": contract(first, last), **more}


def test_an_empty_cell_or_an_absent_day_is_unknown_and_the_weather_ends_with_the_table(tmp_path):
    (tmp_path / "t.csv").write_text("date,red,plasma\n2025-01-01,5,1\n2025-01-02,,1\n2025-01-04,0,1\n")
    pd.DataFrame({"date": pd.date_range("2024-12-30", "2025-01-09"), "hot": range(11)}).to_csv(tmp_path / "w.csv", index=False)
    data = sources.load(source(tmp_path / "t.csv", weather={"path": str(tmp_path / "w.csv"), "columns": {"max_temp": "hot"}}))
    assert data.demand["y"].isna().tolist() == [False, True, False] and data.demand["y"].iloc[2] == 0 and set(data.demand["series"]) == {"RBC_ALL"}
    assert data.exog["max_temp"].tolist() == [2, 3, 4, 5]  # 3 January has no line, yet its weather is known
    assert "CHƯA XÁC NHẬN" in " ".join(data.notes) and "không có dòng (= không biết): 1" in " ".join(data.notes)


@pytest.mark.parametrize(("lines", "why"), [
    ("2025-01-02,5,1\n2025-01-01,5,1\n", "thứ tự"), ("2025-01-01,5,1\n2025-01-01,5,1\n", "hai dòng"), ("01/02/2025,5,1\n", "YYYY-MM-DD"),
    ("2025-01-01,-1,1\n", "số nguyên"), ("2025-01-01,2.5,1\n", "số nguyên"), ("2024-12-31,5,1\n", "ngoài khoảng"), ("", "không có dòng nào"),
])
def test_a_table_that_breaks_the_contract_is_refused(tmp_path, lines, why):
    (tmp_path / "t.csv").write_text("date,red,plasma\n" + lines)
    with pytest.raises(ContractError, match=why):
        sources.load(source(tmp_path / "t.csv"))


@pytest.mark.parametrize(("change", "why"), [
    ({"counts": "maybe"}, "counts"), ({"day_cutoff_local": "7h"}, "day_cutoff_local"), ({"columns": {"red": "BLOOD"}}, "chế phẩm"), ({"not_used": []}, "không có trong contract"),
    ({"columns": {"red": "RBC", "plasma": "RBC"}, "not_used": []}, "hai cột"), ({"contract_version": "0.3"}, "0.4"), ({"patient": "x"}, "metadata lạ"), ({"coverage_end": "2024-01-01"}, "thứ tự"),
])
def test_what_the_table_does_not_say_must_be_declared(tmp_path, change, why):
    (tmp_path / "t.csv").write_text("date,red,plasma\n2025-01-01,5,1\n")
    with pytest.raises(ContractError, match=why):
        sources.load(source(tmp_path / "t.csv", metadata=contract(**change)))
    with pytest.raises(ContractError, match="counts"):
        sources.load(source(tmp_path / "t.csv", metadata={k: v for k, v in contract().items() if k != "counts"}))


def test_results_of_the_hospital_stay_in_the_private_folder(tmp_path):
    with pytest.raises(privacy.PrivacyError):
        privacy.check_output_dir(tmp_path, source(tmp_path / "t.csv"))
