"""Contract 0.3 (hình dạng sổ viết tay: không nhóm máu, không trả về) và lỗi chép sổ mô phỏng. Chỉ dữ liệu giả."""
import numpy as np
import pandas as pd
import pytest

from bloodcast.hospital import ContractError, daily_counts, read_log, to_demand
from bloodcast.sources import SourceData
from bloodcast.synthetic_hospital import add_transcription_noise, generate, parse_noise, to_book
from bloodcast.validate import DataValidationError, validate

BOOK = {"contract_version": "0.3", "day_cutoff_local": "07:00", "row_unit": "quantity",
        "coverage_start": "2024-01-01", "coverage_end": "2024-02-29", "has_abo": False, "has_returns": False}
FULL = {**BOOK, "has_abo": True, "has_returns": True, "returns_booked_on": "return_date"}


@pytest.fixture(scope="module")
def full():
    return generate(days=60, seed=4)


def _csv(tmp_path, df, name="log.csv"):
    path = tmp_path / name
    df.to_csv(path, index=False)
    return path


def test_book_profile_keeps_only_issue_counts_by_product(tmp_path, full):
    book = to_book(full)
    assert list(book.columns) == ["event_time", "product", "quantity"]
    events, notes = read_log(_csv(tmp_path, book), BOOK)
    d = daily_counts(events, BOOK)
    ref = daily_counts(*[read_log(_csv(tmp_path, full, "full.csv"), FULL)[0]], FULL)
    by_product = lambda t: t.groupby(["date", "product"])["issued"].sum()   # noqa: E731
    pd.testing.assert_series_equal(by_product(d), by_product(ref))
    assert d["returned"].eq(0).all()
    series = set(to_demand(d, "issued")["series"])
    assert series == {f"{p}_ALL" for p in book["product"].unique()}            # không có chuỗi theo nhóm máu
    assert "không ghi túi trả về" in notes[0] and "không có nhóm máu" in notes[0]


def test_contract_02_files_still_read(tmp_path, full):
    meta = {k: v for k, v in FULL.items() if k not in ("has_abo", "has_returns")} | {"contract_version": "0.2"}
    events, _ = read_log(_csv(tmp_path, full), meta)
    assert set(events["abo"]) <= {"O", "A", "B", "AB"}


@pytest.mark.parametrize("meta, change, message", [
    ({k: v for k, v in BOOK.items() if k != "has_abo"}, None, "has_abo"),
    ({**BOOK, "has_returns": "no"}, None, "true hoặc false"),
    (BOOK, lambda d: d.assign(abo="O"), "không có trong contract"),            # khai không có nhóm máu mà lại có cột
    (BOOK, lambda d: d.assign(event_type=np.where(d.index == 0, "RETURN", "ISSUE")), "event_type"),
    (BOOK, lambda d: d.assign(quantity=d["quantity"].mask(d.index == 3, "//")), "ditto"),
    (BOOK, lambda d: d.assign(product=d["product"].mask(d.index == 3, "//")), "ditto"),
])
def test_book_contract_violations_stop(tmp_path, full, meta, change, message):
    book = to_book(full)
    with pytest.raises(ContractError, match=message):
        read_log(_csv(tmp_path, change(book) if change else book), meta)


def test_book_without_returns_needs_no_returns_booked_on(tmp_path, full):
    assert "returns_booked_on" not in BOOK
    read_log(_csv(tmp_path, to_book(full)), BOOK)
    with pytest.raises(ContractError, match="returns_booked_on"):
        read_log(_csv(tmp_path, full), {k: v for k, v in FULL.items() if k != "returns_booked_on"})


@pytest.mark.parametrize("kind, message", [("outside", "ngoài khoảng"), ("product", "product")])
def test_fatal_transcription_errors_stop_the_contract(tmp_path, full, kind, message):
    noisy, done = add_transcription_noise(to_book(full), {kind: 2}, seed=0)
    assert len(done) == 1
    with pytest.raises(ContractError, match=message):
        read_log(_csv(tmp_path, noisy), BOOK)


def test_blank_quantities_become_missing_days_within_the_allowance(tmp_path, full):
    noisy, _ = add_transcription_noise(to_book(full), {"blank": 3}, seed=0)
    events, notes = read_log(_csv(tmp_path, noisy), BOOK)
    demand = to_demand(daily_counts(events, BOOK), "issued")
    blanks = noisy[noisy["quantity"] == ""]
    series = [f"{p}_ALL" for p in blanks["product"].unique()]
    unknown = int(demand[demand["series"].isin(series)]["y"].isna().sum())
    assert 1 <= unknown <= 3 and "Ô quantity trống (= không biết): 3." in notes
    data = SourceData(demand=demand)
    with pytest.raises(DataValidationError, match="không biết"):
        validate(data, series, max_missing_days=0)
    checks = validate(data, series, max_missing_days=3)
    assert any(c.name == "unknown_values" and not c.passed for c in checks)   # vẫn được ghi lại để người đọc thấy


def test_duplicated_rows_are_only_visible_in_the_notes(tmp_path, full):
    book = to_book(full)
    _, base = read_log(_csv(tmp_path, book, "a.csv"), BOOK)
    noisy, _ = add_transcription_noise(book, {"dup": 4}, seed=0)
    events, notes = read_log(_csv(tmp_path, noisy, "b.csv"), BOOK)
    count = lambda n: int(n[2].split(": ")[1].split(" ")[0])                  # noqa: E731
    assert count(notes) == count(base) + 4
    assert events["quantity"].sum() > read_log(_csv(tmp_path, book, "c.csv"), BOOK)[0]["quantity"].sum()


def test_parse_noise():
    assert parse_noise("blank=20, dup=5") == {"blank": 20, "dup": 5}
    assert parse_noise("") == {}
    with pytest.raises(ValueError, match="không có"):
        parse_noise("typo=1")
