"""Test data contract nhật ký cấp phát và loader. Chỉ dùng vài dòng viết tay trong test, không dùng dữ liệu bệnh viện."""

import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast import pipeline, privacy
from bloodcast.hospital import ContractError, daily_counts, read_log, to_demand
from bloodcast.sources import load
from bloodcast.validate import DataValidationError, validate

META = {
    "contract_version": "0.2",
    "day_cutoff_local": "07:00",
    "returns_booked_on": "return_date",
    "row_unit": "quantity",
    "coverage_start": "2024-01-01",
    "coverage_end": "2024-02-29",
}
BAG = {**META, "row_unit": "bag"}


def _csv(tmp_path, df, name="log.csv"):
    path = tmp_path / name
    df.to_csv(path, index=False)
    return path


def _log(rows, quantity=True):
    cols = ["event_time", "event_type", "product", "abo", "rh"] + (
        ["quantity"] if quantity else []
    )
    return pd.DataFrame(rows, columns=cols).astype(str)


# Nhật ký viết tay đủ mọi loại dòng: xuất / trả, nhiều chế phẩm và nhóm máu, trong khoảng 01/01–29/02/2024.
SAMPLE = [
    ("2024-01-01 08:00", "ISSUE", "RBC", "O", "POS", "2"),
    ("2024-01-01 09:30", "ISSUE", "FFP", "A", "POS", "1"),
    ("2024-01-02 14:00", "RETURN", "RBC", "O", "POS", "1"),
    ("2024-01-15 10:00", "ISSUE", "PLT_APH", "B", "POS", "1"),
    ("2024-02-01 07:00", "ISSUE", "RBC", "AB", "NEG", "3"),
    ("2024-02-29 20:00", "ISSUE", "CRYO", "O", "POS", "2"),
]


@pytest.fixture
def fake():
    return _log(SAMPLE)


def _daily(path, meta):
    events, notes = read_log(path, meta)
    return daily_counts(events, meta).set_index(["date", "product", "abo", "rh"]), notes


def test_hand_made_log_counts_by_business_day(tmp_path):
    # giờ chốt 07:00: 06:59 ngày 02/01 vẫn thuộc ngày nghiệp vụ 01/01
    rows = [
        ("2024-01-01 07:00", "ISSUE", "RBC", "O", "POS", "2"),
        ("2024-01-02 06:59", "ISSUE", "RBC", "O", "POS", "3"),
        ("2024-01-02 07:00", "ISSUE", "RBC", "O", "POS", "1"),
        ("2024-01-02 10:00", "RETURN", "RBC", "O", "POS", "2"),
        ("2024-01-02 11:00", "ISSUE", "FFP", "A", "NEG", "4"),
    ]
    meta = {**META, "coverage_end": "2024-01-03"}
    d, _ = _daily(_csv(tmp_path, _log(rows)), meta)
    assert d.loc[
        ("2024-01-01", "RBC", "O", "POS"), ["issued", "returned"]
    ].tolist() == [5, 0]
    assert d.loc[
        ("2024-01-02", "RBC", "O", "POS"), ["issued", "returned"]
    ].tolist() == [1, 2]
    assert d.loc[
        ("2024-01-03", "RBC", "O", "POS"), ["issued", "returned"]
    ].tolist() == [0, 0]  # ngày không có sự kiện
    assert d.loc[("2024-01-01", "FFP", "A", "NEG"), "issued"] == 0
    assert len(d) == 3 * 2  # 3 ngày × 2 nhóm có trong nhật ký
    net = to_demand(d.reset_index(), "net").set_index(["series", "date"])["y"]
    assert (
        net[("RBC_O_POS", pd.Timestamp("2024-01-02"))] == -1
    )  # ròng theo ngày có thể âm


@pytest.mark.parametrize("cutoff, expected", [("00:00", [2, 4]), ("07:00", [5, 1])])
def test_cutoff_changes_business_day(tmp_path, cutoff, expected):
    rows = [
        ("2024-01-01 07:00", "ISSUE", "RBC", "O", "POS", "2"),
        ("2024-01-02 06:59", "ISSUE", "RBC", "O", "POS", "3"),
        ("2024-01-02 07:00", "ISSUE", "RBC", "O", "POS", "1"),
    ]
    meta = {**META, "day_cutoff_local": cutoff, "coverage_end": "2024-01-02"}
    d, _ = _daily(_csv(tmp_path, _log(rows)), meta)
    assert d["issued"].tolist() == expected


def test_bag_and_quantity_rows_give_same_daily_counts(tmp_path, fake):
    q = fake
    b = (
        q.loc[q.index.repeat(q["quantity"].astype(int))]
        .drop(columns="quantity")
        .reset_index(drop=True)
    )
    assert len(b) == q["quantity"].astype(int).sum()
    dq, _ = _daily(_csv(tmp_path, q, "q.csv"), META)
    db, _ = _daily(_csv(tmp_path, b, "b.csv"), BAG)
    pd.testing.assert_frame_equal(dq, db)


def test_sample_log_meets_contract(tmp_path, fake):
    events, notes = read_log(_csv(tmp_path, fake), META)
    d = daily_counts(events, META)
    groups = fake[["product", "abo", "rh"]].drop_duplicates()
    assert d["date"].nunique() == 60 and len(d) == 60 * len(
        groups
    )  # chỉ nhóm có trong nhật ký
    assert (
        d["issued"].sum()
        == fake.loc[fake["event_type"] == "ISSUE", "quantity"].astype(int).sum()
    )
    assert (d[["issued", "returned"]] >= 0).all().all()
    assert "Ô quantity trống (= không biết): 0." in notes


def test_blank_quantity_is_unknown_not_zero(tmp_path):
    rows = [
        ("2024-01-01 08:00", "ISSUE", "RBC", "O", "POS", ""),
        ("2024-01-01 09:00", "ISSUE", "RBC", "O", "POS", "2"),
        ("2024-01-01 09:00", "ISSUE", "RBC", "A", "POS", "1"),
        ("2024-01-02 09:00", "ISSUE", "RBC", "O", "POS", "1"),
    ]
    meta = {**META, "coverage_end": "2024-01-03"}
    path = _csv(tmp_path, _log(rows))
    d, notes = _daily(path, meta)
    assert np.isnan(
        d.loc[("2024-01-01", "RBC", "O", "POS"), "issued"]
    )  # không biết, không phải 2
    assert (
        d.loc[("2024-01-01", "RBC", "O", "POS"), "returned"] == 0
    )  # không có dòng trả: biết là 0
    assert d.loc[("2024-01-02", "RBC", "O", "POS"), "issued"] == 1
    demand = to_demand(d.reset_index(), "issued").set_index(["series", "date"])["y"]
    assert np.isnan(
        demand[("RBC_ALL", pd.Timestamp("2024-01-01"))]
    )  # thiếu một phần thì tổng không biết
    assert "Ô quantity trống (= không biết): 1." in notes
    with pytest.raises(DataValidationError):  # pipeline dừng, không coi là 0
        validate(
            load(
                {
                    "name": "hospital_log",
                    "path": str(path),
                    "metadata": meta,
                    "measure": "issued",
                }
            ),
            ["RBC_O_POS"],
        )


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d.assign(patient_id="x"), "không có trong contract"),
        (lambda d: d.drop(columns="event_type"), "thiếu cột bắt buộc"),
        (lambda d: d.drop(columns="quantity"), "thiếu cột bắt buộc"),
        (lambda d: d.replace({"event_type": {"RETURN": "TRA"}}), "event_type"),
        (lambda d: d.replace({"product": {"RBC": "HC"}}), "product"),
        (lambda d: d.assign(abo=d["abo"].mask(d.index == 0, "")), "abo"),
        (
            lambda d: d.assign(quantity=d["quantity"].mask(d.index == 0, "0")),
            "quantity",
        ),
        (
            lambda d: d.assign(quantity=d["quantity"].mask(d.index == 0, "-1")),
            "quantity",
        ),
        (
            lambda d: d.assign(quantity=d["quantity"].mask(d.index == 0, "1.5")),
            "quantity",
        ),
        (
            lambda d: d.assign(quantity=d["quantity"].mask(d.index == 0, "NA")),
            "quantity",
        ),
        (
            lambda d: d.assign(
                event_time=d["event_time"].mask(d.index == 0, "01/01/2024 08:00")
            ),
            "event_time",
        ),
        (
            lambda d: d.assign(
                event_time=d["event_time"].mask(d.index == 0, "2024-01-01")
            ),
            "event_time",
        ),
        (
            lambda d: d.assign(
                event_time=d["event_time"].mask(d.index == 0, "2024-03-01 08:00")
            ),
            "ngoài khoảng",
        ),
        (
            lambda d: d.assign(
                event_time=d["event_time"].mask(d.index == 0, "2024-01-01 06:00")
            ),
            "ngoài khoảng",
        ),
    ],
)
def test_contract_violations_stop(tmp_path, fake, change, message):
    with pytest.raises(ContractError, match=message):
        read_log(_csv(tmp_path, change(fake.copy())), META)


def test_bag_rows_must_not_have_quantity(tmp_path, fake):
    with pytest.raises(ContractError, match="row_unit là bag"):
        read_log(_csv(tmp_path, fake), BAG)


@pytest.mark.parametrize(
    "meta, message",
    [
        (
            {k: v for k, v in META.items() if k != "day_cutoff_local"},
            "day_cutoff_local",
        ),
        ({k: v for k, v in META.items() if k != "row_unit"}, "row_unit"),
        ({k: v for k, v in META.items() if k != "coverage_end"}, "coverage_end"),
        ({**META, "day_cutoff_local": "7h"}, "HH:MM"),
        ({**META, "returns_booked_on": "unknown"}, "returns_booked_on"),
        ({**META, "row_unit": "ml"}, "row_unit"),
        ({**META, "coverage_start": "01/01/2024"}, "coverage_start"),
        ({**META, "coverage_end": "2023-12-31"}, "trước coverage_start"),
        ({**META, "contract_version": "0.1"}, "contract_version"),
    ],
)
def test_metadata_is_required(tmp_path, fake, meta, message):
    with pytest.raises(ContractError, match=message):
        read_log(_csv(tmp_path, fake), meta)


def test_warnings_do_not_stop(tmp_path):
    rows = [
        (
            "2024-01-01 08:00",
            "RETURN",
            "RBC",
            "O",
            "POS",
            "1",
        ),  # trả trước khi có xuất trong file
        ("2024-01-01 09:00", "ISSUE", "RBC", "O", "POS", "1"),
        ("2024-01-01 09:00", "ISSUE", "RBC", "O", "POS", "1"),
    ]  # hai dòng giống hệt
    _, notes = read_log(
        _csv(tmp_path, _log(rows)), {**META, "coverage_end": "2024-01-01"}
    )
    assert "Dòng giống hệt nhau: 1" in notes[2]
    assert "CẢNH BÁO" in notes[3]


def test_measure_must_be_chosen(tmp_path, fake):
    events, _ = read_log(_csv(tmp_path, fake), META)
    d = daily_counts(events, META)
    with pytest.raises(ValueError, match="measure"):
        to_demand(d, "demand")
    with pytest.raises(ValueError, match="measure"):
        load(
            {
                "name": "hospital_log",
                "path": str(_csv(tmp_path, fake)),
                "metadata": META,
            }
        )


def test_pipeline_runs_on_fake_log_into_private_reports(tmp_path, monkeypatch):
    private = tmp_path / "private_reports"
    monkeypatch.setattr(privacy, "PRIVATE_REPORTS", private)
    # 150 ngày, số túi theo một mẫu cố định (không ngẫu nhiên): chỉ để pipeline có đủ ngày mà chạy.
    days = pd.date_range("2024-01-01", periods=150, freq="D")
    rows = [
        (f"{d.date()} 10:00", "ISSUE", p, "O", "POS", str(1 + (i + k) % 5))
        for i, d in enumerate(days)
        for k, p in enumerate(["RBC", "FFP"])
    ]
    data = _csv(tmp_path, _log(rows))
    meta = {**META, "coverage_end": "2024-05-29"}
    cfg = {
        "experiment": "t",
        "series": ["RBC_ALL", "FFP_O_POS"],
        "source": {
            "name": "hospital_log",
            "path": str(data),
            "metadata": meta,
            "measure": "issued",
        },
        "validation": {"max_missing_days": 0},
        "features": {"lags": [1, 7], "rolling_windows": [7]},
        "backtest": {"test_start": "2024-04-01", "refit_every_days": 30},
        "models": [{"name": "naive"}, {"name": "moving_average_7"}],
        "output_dir": str(private / "run"),
        "mlflow_tracking_uri": f"sqlite:///{(tmp_path / 'm.db').as_posix()}",
    }
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    metrics = pipeline.run(str(path))
    assert set(metrics["series"]) == {"RBC_ALL", "FFP_O_POS"}
    assert (private / "run" / "predictions.csv").exists()
    cfg["output_dir"] = str(tmp_path / "reports")
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(privacy.PrivacyError):
        pipeline.run(str(path))
