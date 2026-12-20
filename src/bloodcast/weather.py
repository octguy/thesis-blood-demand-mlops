"""Thu thập và đồng bộ dữ liệu thời tiết theo ngày (lịch sử + hiện tại + dự báo) từ Open-Meteo.

Nguồn: Open-Meteo (CC BY 4.0, miễn phí, không cần API key):
- Archive API (ERA5 reanalysis): lịch sử đầy đủ từ 1940 đến ~5 ngày trước, không thiếu lượng mưa/độ ẩm.
- Forecast API (`past_days` + `forecast_days`): phủ 5–92 ngày gần đây, hôm nay và dự báo tới 16 ngày tới.

Nguyên tắc MLOps:
- Lưu cả giá trị liên tục (`precip_mm`, `temp_max/min/mean`, `humidity_mean`) lẫn cờ suy diễn
  (`is_rainy`, `is_heavy_rain`, `temp_range`) để không mất thông tin cường độ mưa hay biên độ nhiệt.
- Gắn nhãn nguồn cho từng dòng: `record_type` ∈ {"archive", "recent", "forecast"} và `fetched_at`.
  Khi upsert idempotent, thứ tự ưu tiên luôn là `archive > recent > forecast` (không bao giờ hạ cấp).
- `load_weather_exog(..., include_forecast=False)` chặn lẫn dữ liệu dự báo tương lai khi train/backtest.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import yaml

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Ánh xạ trường Open-Meteo -> tên cột chuẩn trong bloodcast.
OPEN_METEO_DAILY_FIELDS: dict[str, str] = {
    "temperature_2m_max": "temp_max",
    "temperature_2m_min": "temp_min",
    "temperature_2m_mean": "temp_mean",
    "apparent_temperature_max": "apparent_temp_max",
    "relative_humidity_2m_mean": "humidity_mean",
    "precipitation_sum": "precip_mm",
    "precipitation_hours": "precip_hours",
    "wind_speed_10m_max": "wind_max_kmh",
    "weather_code": "weather_code",
}

NUMERIC_WEATHER_COLS: list[str] = [
    "temp_max",
    "temp_min",
    "temp_mean",
    "temp_range",
    "apparent_temp_max",
    "humidity_mean",
    "precip_mm",
    "precip_hours",
    "is_rainy",
    "is_heavy_rain",
    "wind_max_kmh",
    "weather_code",
]

STORE_COLUMNS: list[str] = [
    "date",
    *NUMERIC_WEATHER_COLS,
    "record_type",
    "location_id",
    "fetched_at",
]

RECORD_PRIORITY: dict[str, int] = {"forecast": 0, "recent": 1, "archive": 2}

Fetcher = Callable[[str], dict]


def _default_fetch_json(url: str, *, retries: int = 3, timeout: float = 20.0) -> dict:
    last_err: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(
            url, headers={"User-Agent": "bloodcast-weather/0.1"}
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.0 * (2**attempt))
    raise RuntimeError(
        f"Không gọi được Open-Meteo sau {retries} lần thử: {last_err}"
    ) from last_err


def _to_date(val: str | date | pd.Timestamp) -> date:
    if isinstance(val, pd.Timestamp):
        return val.date()
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val))


def _build_url(base_url: str, params: dict) -> str:
    return f"{base_url}?{urllib.parse.urlencode(params)}"


def _parse_daily_payload(
    payload: dict,
    *,
    cfg: dict,
    record_type_fn: Callable[[date], str],
    fetched_at: str,
) -> pd.DataFrame:
    if payload.get("error"):
        raise RuntimeError(f"Open-Meteo trả lỗi: {payload.get('reason', payload)}")
    daily = payload.get("daily")
    if not daily or "time" not in daily:
        raise ValueError("Phản hồi Open-Meteo thiếu khóa 'daily.time'.")

    times = [date.fromisoformat(t) for t in daily["time"]]
    if not times:
        return pd.DataFrame(columns=STORE_COLUMNS)

    data: dict[str, object] = {"date": [t.isoformat() for t in times]}
    for api_key, col in OPEN_METEO_DAILY_FIELDS.items():
        if api_key not in daily:
            raise ValueError(f"Phản hồi Open-Meteo thiếu cột '{api_key}'.")
        data[col] = pd.to_numeric(pd.Series(daily[api_key]), errors="coerce")

    df = pd.DataFrame(data)
    # Bỏ các dòng rỗng hoàn toàn ở rìa ERA5 nếu archive chưa đóng sổ ngày cuối.
    core_cols = ["temp_max", "temp_min", "temp_mean", "precip_mm"]
    df = df.dropna(subset=core_cols, how="all").reset_index(drop=True)
    if df.empty:
        return pd.DataFrame(columns=STORE_COLUMNS)

    rain_thr = float(cfg.get("rain_threshold_mm", 1.0))
    heavy_thr = float(cfg.get("heavy_rain_threshold_mm", 20.0))

    df["temp_range"] = (df["temp_max"] - df["temp_min"]).round(3)
    df["is_rainy"] = np.where(
        df["precip_mm"].notna(), (df["precip_mm"] >= rain_thr).astype(float), np.nan
    )
    df["is_heavy_rain"] = np.where(
        df["precip_mm"].notna(), (df["precip_mm"] >= heavy_thr).astype(float), np.nan
    )
    df["record_type"] = [record_type_fn(date.fromisoformat(d)) for d in df["date"]]
    df["location_id"] = str(cfg.get("location_id", "unknown"))
    df["fetched_at"] = fetched_at
    return df[STORE_COLUMNS]


def fetch_archive(
    cfg: dict,
    start_date: str | date,
    end_date: str | date,
    *,
    chunk_days: int = 365,
    fetcher: Fetcher | None = None,
) -> pd.DataFrame:
    """Lấy dữ liệu lịch sử từ Open-Meteo Archive API (tự động chia nhỏ theo năm)."""
    start = _to_date(start_date)
    end = _to_date(end_date)
    if start > end:
        return pd.DataFrame(columns=STORE_COLUMNS)

    fetch = fetcher or _default_fetch_json
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    daily_param = ",".join(OPEN_METEO_DAILY_FIELDS.keys())

    frames: list[pd.DataFrame] = []
    cur = start
    while cur <= end:
        chunk_end = min(end, cur + timedelta(days=chunk_days - 1))
        url = _build_url(
            ARCHIVE_URL,
            {
                "latitude": cfg["latitude"],
                "longitude": cfg["longitude"],
                "start_date": cur.isoformat(),
                "end_date": chunk_end.isoformat(),
                "daily": daily_param,
                "timezone": cfg.get("timezone", "Asia/Ho_Chi_Minh"),
            },
        )
        payload = fetch(url)
        frames.append(
            _parse_daily_payload(
                payload,
                cfg=cfg,
                record_type_fn=lambda _: "archive",
                fetched_at=fetched_at,
            )
        )
        cur = chunk_end + timedelta(days=1)

    non_empty = [f for f in frames if not f.empty]
    if not non_empty:
        return pd.DataFrame(columns=STORE_COLUMNS)
    return pd.concat(non_empty, ignore_index=True).drop_duplicates(
        subset=["date"], keep="last"
    )


def fetch_current(
    cfg: dict,
    *,
    past_days: int = 7,
    forecast_days: int | None = None,
    today: date | None = None,
    fetcher: Fetcher | None = None,
) -> pd.DataFrame:
    """Lấy thời tiết các ngày gần đây (`past_days`), hôm nay và dự báo (`forecast_days`)."""
    ref_today = today or date.today()
    f_days = int(
        cfg.get("forecast_days", 7) if forecast_days is None else forecast_days
    )
    p_days = max(0, min(int(past_days), 92))
    f_days = max(1, min(f_days, 16))

    fetch = fetcher or _default_fetch_json
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    url = _build_url(
        FORECAST_URL,
        {
            "latitude": cfg["latitude"],
            "longitude": cfg["longitude"],
            "past_days": p_days,
            "forecast_days": f_days,
            "daily": ",".join(OPEN_METEO_DAILY_FIELDS.keys()),
            "timezone": cfg.get("timezone", "Asia/Ho_Chi_Minh"),
        },
    )
    payload = fetch(url)
    return _parse_daily_payload(
        payload,
        cfg=cfg,
        record_type_fn=lambda d: "recent" if d <= ref_today else "forecast",
        fetched_at=fetched_at,
    )


def merge_weather_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    """Gộp nhiều bảng thời tiết theo khóa `date`, ưu tiên `archive > recent > forecast`."""
    valid = [f[STORE_COLUMNS].copy() for f in frames if f is not None and not f.empty]
    if not valid:
        return pd.DataFrame(columns=STORE_COLUMNS)

    combined = pd.concat(valid, ignore_index=True)
    combined["_prio"] = (
        combined["record_type"].map(RECORD_PRIORITY).fillna(-1).astype(int)
    )
    combined = combined.sort_values(
        ["date", "_prio", "fetched_at"], ascending=[True, True, True]
    )
    combined = combined.drop_duplicates(subset=["date"], keep="last").drop(
        columns=["_prio"]
    )
    return combined.sort_values("date").reset_index(drop=True)


def fetch_range(
    cfg: dict,
    start_date: str | date,
    end_date: str | date | None = None,
    *,
    today: date | None = None,
    fetcher: Fetcher | None = None,
) -> pd.DataFrame:
    """Lấy thời tiết cho bất kỳ khoảng ngày nào (tự động ghép Archive + Forecast/Recent)."""
    ref_today = today or date.today()
    lag = int(cfg.get("archive_lag_days", 5))
    f_days = int(cfg.get("forecast_days", 7))

    start = _to_date(start_date)
    end = (
        _to_date(end_date)
        if end_date is not None
        else (ref_today + timedelta(days=f_days))
    )
    if start > end:
        raise ValueError(f"start_date ({start}) không được lớn hơn end_date ({end}).")

    archive_cutoff = ref_today - timedelta(days=lag)
    frames: list[pd.DataFrame] = []

    if start <= archive_cutoff:
        arch_end = min(end, archive_cutoff)
        frames.append(fetch_archive(cfg, start, arch_end, fetcher=fetcher))

    if end > archive_cutoff:
        # Kéo phủ qua đường nối archive_cutoff để không bao giờ rỗng ngày biên.
        needed_past = max(
            lag + 2, (ref_today - max(start, archive_cutoff - timedelta(days=2))).days
        )
        needed_forecast = max(1, (end - ref_today).days + 1)
        cur_df = fetch_current(
            cfg,
            past_days=min(needed_past, 92),
            forecast_days=min(needed_forecast, 16),
            today=ref_today,
            fetcher=fetcher,
        )
        cur_df = cur_df[
            (cur_df["date"] >= start.isoformat()) & (cur_df["date"] <= end.isoformat())
        ]
        frames.append(cur_df)

    return merge_weather_frames(*frames)


def upsert_weather_store(path: str | Path, new_df: pd.DataFrame) -> pd.DataFrame:
    """Ghi gộp idempotent vào file CSV (ghi file tạm rồi đổi tên nguyên tử)."""
    target = Path(path)
    existing = (
        pd.read_csv(target) if target.exists() else pd.DataFrame(columns=STORE_COLUMNS)
    )
    merged = merge_weather_frames(existing, new_df)

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".weather_", suffix=".csv", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            merged.to_csv(f, index=False)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return merged


def sync_weather(
    cfg: dict,
    *,
    mode: str = "update",
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    today: date | None = None,
    fetcher: Fetcher | None = None,
) -> pd.DataFrame:
    """Chạy tác vụ `backfill` (kéo toàn bộ khoảng ngày) hoặc `update` (đồng bộ hằng đêm)."""
    ref_today = today or date.today()
    out_path = Path(cfg["output_path"])
    lookback = int(cfg.get("update_lookback_days", 14))
    f_days = int(cfg.get("forecast_days", 7))

    if mode == "backfill":
        if start_date is None:
            raise ValueError("Chế độ backfill cần --start YYYY-MM-DD.")
        df = fetch_range(cfg, start_date, end_date, today=ref_today, fetcher=fetcher)
        return upsert_weather_store(out_path, df)

    if mode == "update":
        if out_path.exists():
            existing = pd.read_csv(out_path)
            arch = existing[existing["record_type"] == "archive"]
            if not arch.empty:
                last_arch = date.fromisoformat(str(arch["date"].max()))
                auto_start = min(
                    last_arch + timedelta(days=1), ref_today - timedelta(days=lookback)
                )
            elif not existing.empty:
                auto_start = date.fromisoformat(str(existing["date"].min()))
            else:
                auto_start = ref_today - timedelta(days=lookback)
        else:
            auto_start = ref_today - timedelta(days=lookback)

        eff_start = _to_date(start_date) if start_date is not None else auto_start
        eff_end = (
            _to_date(end_date)
            if end_date is not None
            else (ref_today + timedelta(days=f_days))
        )
        df = fetch_range(cfg, eff_start, eff_end, today=ref_today, fetcher=fetcher)
        return upsert_weather_store(out_path, df)

    raise ValueError(
        f"mode không hợp lệ: '{mode}' (chỉ hỗ trợ 'backfill' hoặc 'update')."
    )


def load_weather_exog(
    path: str | Path,
    *,
    include_forecast: bool = False,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """Đọc bảng thời tiết dạng chuẩn (`DatetimeIndex` + cột số) để nối thẳng vào `SourceData.exog`."""
    df = pd.read_csv(Path(path), parse_dates=["date"])
    if not include_forecast and "record_type" in df.columns:
        df = df[df["record_type"] != "forecast"]

    use_cols = list(columns) if columns is not None else list(NUMERIC_WEATHER_COLS)
    missing = [c for c in use_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Thiếu cột thời tiết trong {path}: {missing}")

    out = df.set_index("date")[use_cols].sort_index().astype(float)
    out.index.name = "date"
    return out


def _cli() -> int:
    parser = argparse.ArgumentParser(
        description="Thu thập và đồng bộ thời tiết theo ngày (Open-Meteo)."
    )
    parser.add_argument(
        "--config",
        required=True,
        help="Đường dẫn file YAML cấu hình (vd: configs/weather_hcmc.yaml)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_back = sub.add_parser(
        "backfill", help="Kéo dữ liệu lịch sử + hiện tại từ ngày bắt đầu."
    )
    p_back.add_argument("--start", required=True, help="Ngày bắt đầu YYYY-MM-DD")
    p_back.add_argument(
        "--end",
        default=None,
        help="Ngày kết thúc YYYY-MM-DD (mặc định: hôm nay + forecast_days)",
    )

    p_upd = sub.add_parser(
        "update",
        help="Cập nhật hằng đêm: nâng cấp archive + làm mới hiện tại & dự báo.",
    )
    p_upd.add_argument(
        "--start", default=None, help="Ghi đè ngày bắt đầu YYYY-MM-DD (tùy chọn)"
    )
    p_upd.add_argument(
        "--end", default=None, help="Ghi đè ngày kết thúc YYYY-MM-DD (tùy chọn)"
    )

    args = parser.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    merged = sync_weather(
        cfg, mode=args.command, start_date=args.start, end_date=args.end
    )
    counts = merged["record_type"].value_counts().to_dict() if not merged.empty else {}
    print(
        f"weather sync ({args.command}) -> {cfg['output_path']} | "
        f"{len(merged)} rows ({merged['date'].min()} -> {merged['date'].max()}) | {counts}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
