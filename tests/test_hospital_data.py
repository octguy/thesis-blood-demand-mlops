"""Test data contract của bệnh viện, bộ sinh dữ liệu giả và loader (chỉ dùng dữ liệu giả)."""
import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast import pipeline, privacy
from bloodcast.hospital import COLUMNS, ContractError, read_export, to_demand
from bloodcast.sources import load
from bloodcast.synthetic_hospital import generate
from bloodcast.validate import DataValidationError, validate

META = {"contract_version": "0.1", "day_cutoff_local": "07:00", "returns_booked_on": "return_date",
        "count_unit": "bag"}


def _csv(tmp_path, df, name="h.csv"):
    path = tmp_path / name
    df.to_csv(path, index=False)
    return path


@pytest.fixture(scope="module")
def fake():
    return generate(days=60, seed=1)


def test_generated_data_meets_contract(tmp_path, fake):
    table, notes = read_export(_csv(tmp_path, fake), META)
    assert len(table) == 60 * 6 * 4 * 2
    assert "lệch 0 dòng" in notes[2]                  # cân bằng tồn kho đúng tuyệt đối
    assert (table[COLUMNS[4:]] >= 0).all().all()
    plt = table[table["product"].str.startswith("PLT")]
    assert (plt["closing_stock"] == 0).all() and (plt["received_scheduled"] == 0).all()


def test_blank_is_unknown_not_zero(tmp_path, fake):
    df = fake.copy()
    first = (df["product"] == "RBC") & (df["date"] == df["date"].iloc[0])
    i_blank, i_zero = df.index[first & (df["abo"] == "O") & (df["rh"] == "POS")][0], df.index[first & (df["abo"] == "A") & (df["rh"] == "POS")][0]
    df.loc[i_blank, "issued"], df.loc[i_zero, "issued"] = "", "0"
    table, notes = read_export(_csv(tmp_path, df), META)
    demand = to_demand(table, "issued").set_index(["series", "date"])["y"]
    day = pd.Timestamp(df["date"].iloc[0])
    assert np.isnan(demand[("RBC_O_POS", day)]) and demand[("RBC_A_POS", day)] == 0
    assert np.isnan(demand[("RBC_ALL", day)])           # thiếu một phần thì tổng cũng không biết
    assert "issued 1" in notes[1]
    with pytest.raises(DataValidationError):            # pipeline dừng, không coi ô trống là 0
        validate(load({"name": "hospital_daily", "path": str(_csv(tmp_path, df, "b.csv")), "metadata": META,
                       "measure": "issued"}), ["RBC_O_POS"])


@pytest.mark.parametrize("change, message", [
    (lambda d: d.assign(patient_id="x"), "không có trong contract"),
    (lambda d: d.drop(columns="returned"), "thiếu cột bắt buộc"),
    (lambda d: d.replace({"product": {"RBC": "HC"}}), "product"),
    (lambda d: d.replace({"abo": {"AB": "ab"}}), "abo"),
    (lambda d: d.assign(issued=d["issued"].mask(d.index == 0, "-1")), "issued"),
    (lambda d: d.assign(issued=d["issued"].mask(d.index == 0, "1.5")), "issued"),
    (lambda d: d.assign(returned=d["returned"].mask(d.index == 0, "NA")), "returned"),
    (lambda d: d.assign(date=d["date"].mask(d.index == 0, "2024/01/01")), "YYYY-MM-DD"),
    (lambda d: pd.concat([d, d.iloc[[0]]]), "trùng khóa"),
    (lambda d: d.drop(index=5), "thiếu 1 dòng"),
])
def test_contract_violations_stop(tmp_path, fake, change, message):
    with pytest.raises(ContractError, match=message):
        read_export(_csv(tmp_path, change(fake.copy())), META)


@pytest.mark.parametrize("meta, message", [
    ({k: v for k, v in META.items() if k != "day_cutoff_local"}, "day_cutoff_local"),
    ({**META, "day_cutoff_local": "7h"}, "HH:MM"),
    ({**META, "returns_booked_on": "unknown"}, "returns_booked_on"),
    ({**META, "count_unit": "ml"}, "count_unit"),
    ({**META, "contract_version": "0.2"}, "contract_version"),
])
def test_metadata_is_required(tmp_path, fake, meta, message):
    with pytest.raises(ContractError, match=message):
        read_export(_csv(tmp_path, fake), meta)


def test_stock_mismatch_only_warns(tmp_path, fake):
    df = fake.copy()
    i = df.index[(df["product"] == "RBC") & (df["date"] == df["date"].iloc[10])][0]
    df.loc[i, "closing_stock"] = str(int(df.loc[i, "closing_stock"]) + 1)
    _, notes = read_export(_csv(tmp_path, df), META)
    assert "CẢNH BÁO" in notes[2]


def test_measure_must_be_chosen_and_net_can_be_negative(tmp_path, fake):
    table, _ = read_export(_csv(tmp_path, fake), META)
    net = to_demand(table, "net").set_index(["series", "date"])["y"]
    issued = to_demand(table, "issued").set_index(["series", "date"])["y"]
    returned = to_demand(table, "returned").set_index(["series", "date"])["y"]
    np.testing.assert_array_equal(net, issued - returned)
    assert (net < 0).any()                              # trả về nhiều hơn xuất trong một số ngày
    with pytest.raises(ValueError, match="measure"):
        to_demand(table, "demand")
    with pytest.raises(ValueError, match="measure"):
        load({"name": "hospital_daily", "path": str(_csv(tmp_path, fake)), "metadata": META})


def test_pipeline_runs_on_fake_data_into_private_reports(tmp_path, monkeypatch):
    private = tmp_path / "private_reports"
    monkeypatch.setattr(privacy, "PRIVATE_REPORTS", private)
    data = _csv(tmp_path, generate(start="2024-01-01", days=150, seed=2))
    cfg = {"experiment": "t", "series": ["RBC_ALL", "FFP_O_POS"],
           "source": {"name": "hospital_daily", "path": str(data), "metadata": META, "measure": "issued"},
           "validation": {"max_missing_days": 0}, "features": {"lags": [1, 7], "rolling_windows": [7]},
           "backtest": {"test_start": "2024-04-01", "refit_every_days": 30},
           "models": [{"name": "naive"}, {"name": "moving_average_7"}],
           "output_dir": str(private / "run"), "mlflow_tracking_uri": f"sqlite:///{(tmp_path / 'm.db').as_posix()}"}
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    metrics = pipeline.run(str(path))
    assert set(metrics["series"]) == {"RBC_ALL", "FFP_O_POS"}
    assert (private / "run" / "predictions.csv").exists()
    cfg["output_dir"] = str(tmp_path / "reports")
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(privacy.PrivacyError):
        pipeline.run(str(path))
