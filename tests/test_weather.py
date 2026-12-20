"""Unit tests cho pipeline thu thập thời tiết (chạy hoàn toàn offline qua mock fetcher)."""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from bloodcast.features import build_features
from bloodcast.weather import (
    ARCHIVE_URL,
    FORECAST_URL,
    NUMERIC_WEATHER_COLS,
    OPEN_METEO_DAILY_FIELDS,
    STORE_COLUMNS,
    fetch_archive,
    fetch_range,
    load_weather_exog,
    sync_weather,
    upsert_weather_store,
)


def _make_payload(days: list[date], *, precip_offset: float = 0.0) -> dict:
    daily: dict[str, list] = {"time": [d.isoformat() for d in days]}
    for i, d in enumerate(days):
        prcp = round(
            precip_offset + (0.0 if i % 3 == 0 else (5.0 if i % 3 == 1 else 25.0)), 2
        )
        vals = {
            "temperature_2m_max": 33.0 + (i % 4),
            "temperature_2m_min": 24.0 + (i % 2),
            "temperature_2m_mean": 28.5 + (i % 3) * 0.5,
            "apparent_temperature_max": 37.5 + (i % 3),
            "relative_humidity_2m_mean": 75.0 + (i % 10),
            "precipitation_sum": prcp,
            "precipitation_hours": 0.0 if prcp == 0 else 4.0,
            "wind_speed_10m_max": 12.0 + (i % 5),
            "weather_code": 0 if prcp == 0 else (61 if prcp < 20 else 95),
        }
        for k in OPEN_METEO_DAILY_FIELDS:
            daily.setdefault(k, []).append(vals[k])
    return {"daily": daily}


def _mock_fetcher(
    ref_today: date,
    calls: list[str],
    *,
    archive_offset: float = 0.0,
    forecast_offset: float = 0.5,
):
    def _fetch(url: str) -> dict:
        calls.append(url)
        parsed = urlparse(url)
        q = parse_qs(parsed.query)
        if url.startswith(ARCHIVE_URL):
            s = date.fromisoformat(q["start_date"][0])
            e = date.fromisoformat(q["end_date"][0])
            days = [s + timedelta(days=i) for i in range((e - s).days + 1)]
            return _make_payload(days, precip_offset=archive_offset)
        if url.startswith(FORECAST_URL):
            p = int(q["past_days"][0])
            f = int(q["forecast_days"][0])
            start = ref_today - timedelta(days=p)
            days = [start + timedelta(days=i) for i in range(p + f)]
            return _make_payload(days, precip_offset=forecast_offset)
        raise AssertionError(f"Unexpected URL: {url}")

    return _fetch


def _cfg(tmp_path) -> dict:
    return {
        "location_id": "hcmc",
        "latitude": 10.8231,
        "longitude": 106.6297,
        "timezone": "Asia/Ho_Chi_Minh",
        "output_path": str(tmp_path / "hcmc_daily.csv"),
        "archive_lag_days": 5,
        "update_lookback_days": 14,
        "forecast_days": 4,
        "rain_threshold_mm": 1.0,
        "heavy_rain_threshold_mm": 20.0,
    }


def test_archive_chunks_multi_year_range(tmp_path):
    calls: list[str] = []
    fetcher = _mock_fetcher(date(2026, 12, 7), calls)
    df = fetch_archive(
        _cfg(tmp_path), "2024-01-01", "2025-06-30", chunk_days=365, fetcher=fetcher
    )
    assert len(calls) == 2
    assert len(df) == (date(2025, 6, 30) - date(2024, 1, 1)).days + 1
    assert list(df.columns) == STORE_COLUMNS
    assert (df["record_type"] == "archive").all()
    assert (df["temp_range"] == (df["temp_max"] - df["temp_min"]).round(3)).all()
    assert set(df["is_rainy"].unique()) <= {0.0, 1.0}
    assert set(df["is_heavy_rain"].unique()) <= {0.0, 1.0}
    # Ngày precip_mm == 0 -> is_rainy == 0; precip_mm == 5 -> is_rainy == 1, is_heavy_rain == 0; >=20 -> both 1
    assert (df.loc[df["precip_mm"] == 0.0, "is_rainy"] == 0.0).all()
    assert (df.loc[df["precip_mm"] == 5.0, "is_rainy"] == 1.0).all()
    assert (df.loc[df["precip_mm"] == 5.0, "is_heavy_rain"] == 0.0).all()
    assert (df.loc[df["precip_mm"] >= 20.0, "is_heavy_rain"] == 1.0).all()


def test_fetch_range_stitches_archive_recent_and_forecast(tmp_path):
    today = date(2026, 12, 7)
    calls: list[str] = []
    fetcher = _mock_fetcher(today, calls)
    df = fetch_range(
        _cfg(tmp_path), "2026-11-25", "2026-12-10", today=today, fetcher=fetcher
    )

    assert len(calls) == 2  # 1 archive call + 1 forecast call
    assert len(df) == 16
    assert df["date"].is_unique
    by_date = df.set_index("date")["record_type"]
    # archive_lag_days=5 -> <= 2026-12-02 phải là archive (dù forecast có phủ chồng qua đường nối)
    assert by_date["2026-11-25"] == "archive"
    assert by_date["2026-12-02"] == "archive"
    assert by_date["2026-12-03"] == "recent"
    assert by_date["2026-12-07"] == "recent"
    assert by_date["2026-12-08"] == "forecast"
    assert by_date["2026-12-10"] == "forecast"


def test_upsert_upgrades_priority_and_never_downgrades(tmp_path):
    store = tmp_path / "weather.csv"
    today1 = date(2026, 12, 7)
    calls: list[str] = []
    # Ngày 1: kéo 2026-12-01..2026-12-09 (2026-12-08 là forecast)
    df1 = fetch_range(
        _cfg(tmp_path),
        "2026-12-01",
        "2026-12-09",
        today=today1,
        fetcher=_mock_fetcher(today1, calls, archive_offset=0.0, forecast_offset=1.0),
    )
    res1 = upsert_weather_store(store, df1)
    assert res1.set_index("date").loc["2026-12-08", "record_type"] == "forecast"

    # Ngày 2 (10 ngày sau): sync update -> 2026-12-08 được nâng cấp lên archive, không hạ cấp ngày archive cũ
    today2 = date(2026, 12, 17)
    cfg = _cfg(tmp_path)
    cfg["output_path"] = str(store)
    res2 = sync_weather(
        cfg,
        mode="update",
        today=today2,
        fetcher=_mock_fetcher(today2, calls, archive_offset=0.0, forecast_offset=2.0),
    )
    by_date = res2.set_index("date")
    assert by_date.loc["2026-12-01", "record_type"] == "archive"
    assert by_date.loc["2026-12-08", "record_type"] == "archive"
    assert by_date.loc["2026-12-17", "record_type"] == "recent"
    assert by_date.loc["2026-12-20", "record_type"] == "forecast"


def test_load_weather_exog_blocks_forecast_by_default_and_integrates_with_build_features(
    tmp_path,
):
    today = date(2026, 12, 7)
    cfg = _cfg(tmp_path)
    calls: list[str] = []
    sync_weather(
        cfg,
        mode="backfill",
        start_date="2026-10-01",
        end_date="2026-12-10",
        today=today,
        fetcher=_mock_fetcher(today, calls),
    )

    exog_obs = load_weather_exog(cfg["output_path"], include_forecast=False)
    assert exog_obs.index.max() == pd.Timestamp("2026-12-07")
    assert list(exog_obs.columns) == NUMERIC_WEATHER_COLS

    exog_all = load_weather_exog(
        cfg["output_path"],
        include_forecast=True,
        columns=["temp_max", "humidity_mean", "precip_mm", "is_rainy"],
    )
    assert exog_all.index.max() == pd.Timestamp("2026-12-10")

    # Tích hợp trực tiếp với build_features() không sinh NaN hay leakage
    idx = pd.date_range("2026-10-01", "2026-12-07", freq="D")
    y = pd.Series(25.0 + (idx.day_of_week < 5).astype(float) * 5.0, index=idx)
    feat = build_features(
        y,
        exog_obs,
        {
            "lags": [1, 7],
            "rolling_windows": [7],
            "exogenous": ["temp_max", "humidity_mean", "precip_mm", "is_rainy"],
        },
    )
    assert not feat.empty
    for col in [
        "exog_temp_max",
        "exog_humidity_mean",
        "exog_precip_mm",
        "exog_is_rainy",
    ]:
        assert col in feat.columns
        assert feat[col].notna().all()
    # Kiểm chứng dịch 1 ngày (same_day_exogenous=False): exog_temp_max ở ngày t bằng temp_max ở ngày t-1
    t = feat.index[-1]
    assert feat.loc[t, "exog_temp_max"] == pytest.approx(
        exog_obs.loc[t - pd.Timedelta(days=1), "temp_max"]
    )
