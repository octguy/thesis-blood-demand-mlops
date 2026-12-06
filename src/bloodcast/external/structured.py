"""Nguồn có cấu trúc: thời tiết, lịch lễ Việt Nam, COVID-19."""
from __future__ import annotations

import gzip
import io
from datetime import date, timedelta
from pathlib import Path

import holidays
import pandas as pd
import yaml

from .http import PoliteClient


def _period(cfg: dict, lag_days: int = 0) -> tuple[str, str]:
    end = cfg["period"]["end"] or (date.today() - timedelta(days=lag_days)).isoformat()
    return cfg["period"]["start"], end


def weather(cfg: dict, client: PoliteClient) -> pd.DataFrame:
    """Thời tiết theo ngày tại trạm Tân Sơn Nhất (TP.HCM) từ Meteostat bulk data.

    Cột: tavg/tmin/tmax (°C), prcp (lượng mưa, mm), wspd (gió, km/h), pres (hPa)...
    Trạm có thể thiếu một số ngày hoặc một số cột (để trống, không tự điền).
    """
    start, end = _period(cfg)
    w = cfg["weather"]
    raw = client.get_bytes(w["url"].format(station=w["station_id"]), use_cache=False)
    df = pd.read_csv(io.BytesIO(gzip.decompress(raw)), header=None, names=w["columns"], parse_dates=["date"])
    df = df[(df["date"] >= start) & (df["date"] <= end)].drop(columns=["snow"])
    return df.reset_index(drop=True)


def calendar(cfg: dict) -> pd.DataFrame:
    """Lịch theo ngày: ngày lễ chính thức Việt Nam (thư viện `holidays`), Tết, cuối tuần."""
    start, end = _period(cfg)
    days = pd.date_range(start, end, freq="D")
    vn = holidays.country_holidays("VN", years=range(days[0].year, days[-1].year + 2))
    df = pd.DataFrame({"date": days})
    df["holiday_name"] = [vn.get(d.date()) for d in days]
    df["is_holiday"] = df["holiday_name"].notna().astype(int)
    df["is_weekend"] = (df["date"].dt.day_of_week >= 5).astype(int)
    tet_days = sorted(d for d, n in vn.items() if n == "Tết Nguyên Đán")      # mùng 1 Tết mỗi năm
    tet = pd.to_datetime(pd.Series(tet_days))
    df["is_tet_period"] = df["holiday_name"].fillna("").str.contains("Tết Nguyên Đán|Giao thừa|29 Tết|Mùng").astype(int)

    def nearest(d):
        diffs = (tet - d).dt.days
        future = diffs[diffs >= 0]
        past = diffs[diffs <= 0]
        return (int(future.min()) if len(future) else None, int(-past.max()) if len(past) else None)

    pairs = [nearest(d) for d in df["date"]]
    df["days_to_tet"] = [p[0] for p in pairs]          # còn bao nhiêu ngày đến mùng 1 Tết
    df["days_since_tet"] = [p[1] for p in pairs]       # đã qua bao nhiêu ngày từ mùng 1 Tết
    return df


def covid(cfg: dict, client: PoliteClient) -> dict[str, pd.DataFrame]:
    """COVID-19: (1) WHO số ca/tử vong theo ngày toàn quốc, (2) Open Development Mekong số ca theo tỉnh
    (chỉ có giai đoạn ngắn 2021), lọc TP.HCM, (3) mốc giãn cách của TP.HCM (nhập tay, có nguồn)."""
    c = cfg["covid"]
    who = pd.read_csv(io.BytesIO(client.get_bytes(c["who_daily_url"])), encoding="utf-8-sig")
    who = who[who["Country"] == c["who_country"]][["Date_reported", "New_cases", "Cumulative_cases",
                                                   "New_deaths", "Cumulative_deaths"]]
    who = who.rename(columns=str.lower).rename(columns={"date_reported": "date"})
    who["date"] = pd.to_datetime(who["date"])

    odm_raw = client.get_bytes(c["odm_province_url"])
    odm = pd.read_csv(io.BytesIO(odm_raw), sep="\t", encoding="utf-16")
    odm.columns = ["province", "cumulative_cases", "new_cases", "cumulative_deaths", "date"]
    odm = odm[odm["province"].str.contains("Hồ Chí Minh")].copy()
    odm["date"] = pd.to_datetime(odm["date"], format="%m-%d-%Y")

    events = yaml.safe_load(Path(c["events_file"]).read_text(encoding="utf-8"))["events"]
    start, end = _period(cfg)
    days = pd.DataFrame({"date": pd.date_range(start, end, freq="D")})
    level_rank = {"low": 1, "medium": 2, "high": 3, "very_high": 4}
    days["covid_restriction_level"] = 0
    days["covid_restriction_event"] = None
    for e in events:
        if e["kind"] != "covid_restriction":
            continue
        m = (days["date"] >= e["start"]) & (days["date"] <= e["end"])
        days.loc[m, "covid_restriction_level"] = level_rank[e["level"]]
        days.loc[m, "covid_restriction_event"] = e["name"]
    return {"covid_vn_who_daily": who.sort_values("date"),
            "covid_hcmc_odm_daily": odm.sort_values("date"),
            "covid_hcmc_restrictions_daily": days,
            "events": pd.DataFrame(events)}
