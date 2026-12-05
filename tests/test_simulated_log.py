"""Test nhật ký mô phỏng neo vào chuỗi thật (synthetic_hospital.anchored) và loader simulated_log.

Chỉ dùng chuỗi theo ngày tự sinh trong test, không đọc Zenodo (CI không tải dữ liệu).
"""
import numpy as np
import pandas as pd
import pytest
import yaml

from bloodcast import pipeline, privacy
from bloodcast.hospital import daily_counts, read_log
from bloodcast.sources import load
from bloodcast.synthetic_hospital import anchored, write_provenance

META = {"contract_version": "0.2", "day_cutoff_local": "07:00", "returns_booked_on": "return_date",
        "row_unit": "quantity", "coverage_start": "2020-01-01", "coverage_end": "2020-04-09"}


def _daily(n=100, seed=0):
    rng = np.random.default_rng(seed)
    return pd.Series(rng.poisson(30, n).astype(float), index=pd.date_range("2020-01-01", periods=n, freq="D"))


def _write(tmp_path, log, provenance=True, name="sim.csv"):
    path = tmp_path / name
    log.to_csv(path, index=False)
    if provenance:
        write_provenance(path, {"generator": "test", "anchor": "test_series", "scale": 1.0, "seed": 0,
                                "unscored_days": ["2020-01-05"]})
    return path


@pytest.mark.parametrize("row_unit", ["quantity", "bag"])
def test_daily_issued_totals_equal_the_anchor(tmp_path, row_unit):
    y = _daily()
    meta = {**META, "row_unit": row_unit}
    events, _ = read_log(_write(tmp_path, anchored(y, seed=3, row_unit=row_unit)), meta)
    issued = daily_counts(events, meta).groupby("date")["issued"].sum()
    np.testing.assert_array_equal(issued.reindex(y.index).to_numpy(), y.to_numpy())


def test_scale_and_reproducibility():
    y = _daily()
    a, b = anchored(y, seed=1, scale=0.5), anchored(y, seed=1, scale=0.5)
    pd.testing.assert_frame_equal(a, b)
    issued = a[a["event_type"] == "ISSUE"]["quantity"].astype(int).sum()
    assert issued == int(np.round(y.to_numpy() * 0.5).sum())
    assert set(a[a["event_type"] == "ISSUE"]["quantity"].astype(int)) <= {1, 2, 3}


def test_gaps_in_the_anchor_are_rejected():
    y = _daily()
    with pytest.raises(ValueError, match="đủ mọi ngày"):
        anchored(y.drop(y.index[10]))
    y.iloc[5] = np.nan
    with pytest.raises(ValueError, match="đủ mọi ngày"):
        anchored(y)


def test_loader_needs_matching_provenance(tmp_path):
    log = anchored(_daily(), seed=0)
    cfg = {"name": "simulated_log", "metadata": META, "measure": "issued"}
    data = load({**cfg, "path": str(_write(tmp_path, log))})
    assert "RBC_ALL" in set(data.demand["series"])
    assert any("test_series" in n for n in data.notes)
    assert data.unscored == {pd.Timestamp("2020-01-05")}         # ngày tự điền: không chấm điểm

    with pytest.raises(ValueError, match="provenance"):           # nhật ký không do generator sinh ra
        load({**cfg, "path": str(_write(tmp_path, log, provenance=False, name="real.csv"))})

    path = _write(tmp_path, log, name="edited.csv")
    path.write_text(path.read_text(encoding="utf-8") + "2020-04-09 10:00,ISSUE,RBC,O,POS,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="sha256"):              # file bị sửa sau khi sinh
        load({**cfg, "path": str(path)})


def test_simulated_log_may_write_public_reports_but_hospital_log_may_not(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "PRIVATE_REPORTS", tmp_path / "private_reports")
    path = _write(tmp_path, anchored(_daily(), seed=0))
    cfg = {"experiment": "t", "series": ["RBC_ALL"],
           "source": {"name": "simulated_log", "path": str(path), "metadata": META, "measure": "issued"},
           "validation": {"max_missing_days": 0}, "features": {"lags": [1, 7], "rolling_windows": [7]},
           "backtest": {"test_start": "2020-03-15", "refit_every_days": 30},
           "models": [{"name": "naive"}],
           "output_dir": str(tmp_path / "reports"), "mlflow_tracking_uri": f"sqlite:///{(tmp_path / 'm.db').as_posix()}"}
    cfg_path = tmp_path / "c.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert list(pipeline.run(str(cfg_path))["series"]) == ["RBC_ALL"]

    cfg["source"]["name"] = "hospital_log"
    cfg_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(privacy.PrivacyError):
        pipeline.run(str(cfg_path))
