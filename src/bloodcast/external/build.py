"""Tổng hợp tất cả nguồn thành bảng dùng được cho model, ghi vào reports/external-factors-hcmc/.

Bảng đầu ra chính:
- factors_hcmc_daily.csv:      mỗi ngày một dòng: thời tiết, lịch lễ/Tết, COVID, số bài báo theo chủ đề,
                               số ca sốt xuất huyết tuần gần nhất đã biết
- news_topic_daily.csv:        số bài theo chủ đề mỗi ngày (tất cả / có TP.HCM), kèm tổng số bài của 2 báo
- dengue_hcmc_weekly.csv:      số ca sốt xuất huyết TP.HCM theo tuần (đồng thuận giữa nhiều bài)
- dengue_hcmc_extractions.csv: từng con số trích ra + link bài (để kiểm tra lại)
- traffic_hcmc_extractions.csv
- factors_hcmc_daily_numeric.csv (+ _dictionary.csv): bản toàn số của bảng ngày, xem numeric.py
Không có nội dung bài báo trong reports/ (chỉ link, ngày, con số).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def _news_daily(raw_dir: Path, topics: list[str]) -> pd.DataFrame:
    idx = pd.concat([pd.read_parquet(p) for p in sorted(raw_dir.glob("news_index_*.parquet"))], ignore_index=True)
    idx["date"] = pd.to_datetime(idx["published"]).dt.normalize()
    out = []
    for t in topics:
        m = idx["topics"].str.split("|").apply(lambda x: t in x)
        all_ = idx[m].groupby("date").size().rename(f"news_{t}")
        hcm = idx[m & idx["hcmc"]].groupby("date").size().rename(f"news_{t}_hcmc")
        out += [all_, hcm]
    totals = []
    for p in sorted(raw_dir.glob("news_daily_total_*.csv")):
        totals.append(pd.read_csv(p, parse_dates=["date"]).set_index("date")["n_articles"])
    total = pd.concat(totals, axis=1).sum(axis=1).rename("news_total_articles")
    return pd.concat(out + [total], axis=1).fillna(0).astype(int).rename_axis("date")


def _dengue_weekly(ext: pd.DataFrame) -> pd.DataFrame:
    """Số ca/tuần: lấy trung vị các bài cùng (năm, tuần); số cộng dồn cũng lấy trung vị rồi tính chênh lệch."""
    if ext.empty:
        return pd.DataFrame()
    e = ext.dropna(subset=["report_year", "report_week"])
    agg = []
    for kind in ("weekly", "cumulative"):
        g = e[e["kind"] == kind].groupby(["report_year", "report_week"])["value"]
        agg.append(pd.DataFrame({f"{kind}_median": g.median(), f"{kind}_min": g.min(), f"{kind}_max": g.max(),
                                 f"{kind}_n_mentions": g.size()}))
    w = pd.concat(agg, axis=1).reset_index()
    w["report_year"], w["report_week"] = w["report_year"].astype(int), w["report_week"].astype(int)
    w["week_start"] = [pd.Timestamp.fromisocalendar(y, k, 1) for y, k in zip(w["report_year"], w["report_week"])]
    w = w.sort_values("week_start")
    # Chênh lệch cộng dồn giữa 2 tuần liên tiếp cùng năm = số ca tuần đó (cách tính thứ hai để đối chiếu)
    prev = w.groupby("report_year")["cumulative_median"].shift(1)
    prev_week = w.groupby("report_year")["report_week"].shift(1)
    w["weekly_from_cumulative"] = np.where(w["report_week"] - prev_week == 1, w["cumulative_median"] - prev, np.nan)
    w["dengue_cases_week"] = w["weekly_median"].fillna(w["weekly_from_cumulative"])
    w["agreement"] = np.where(w["weekly_max"] > 0, w["weekly_min"] / w["weekly_max"], np.nan)
    return w


def _dengue_full_grid(w: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Lưới đủ mọi tuần ISO trong giai đoạn. Mỗi tuần có:
    - observed:      số ca tuần trích trực tiếp từ báo (trung vị nhiều bài) hoặc từ chênh lệch cộng dồn liền kề
    - interpolated:  nội suy tuyến tính đường CỘNG DỒN giữa hai điểm cộng dồn có thật trong cùng năm rồi lấy chênh lệch
                     (chỉ giữa hai điểm, không ngoại suy; bỏ điểm làm đường cộng dồn đi xuống)
    - source:        observed / interpolated / missing
    """
    weeks = pd.date_range(start - pd.Timedelta(days=start.weekday()), end, freq="W-MON")
    g = pd.DataFrame({"week_start": weeks})
    iso = g["week_start"].dt.isocalendar()
    g["report_year"], g["report_week"] = iso["year"].astype(int), iso["week"].astype(int)
    g = g.merge(w[["report_year", "report_week", "dengue_cases_week", "cumulative_median"]],
                on=["report_year", "report_week"], how="left")
    g["interpolated"] = np.nan
    for year, grp in g.groupby("report_year"):
        cum = grp["cumulative_median"]
        pts = cum.dropna()
        pts = pts[pts.cummax() == pts]                     # giữ đường cộng dồn không giảm
        if len(pts) < 2:
            continue
        lo, hi = pts.index.min(), pts.index.max()
        curve = pts.reindex(range(lo, hi + 1)).interpolate()
        g.loc[lo + 1:hi, "interpolated"] = curve.diff().loc[lo + 1:hi].round()
    g = g.rename(columns={"dengue_cases_week": "observed"})
    g["dengue_cases_week_best"] = g["observed"].fillna(g["interpolated"])
    g["source"] = np.select([g["observed"].notna(), g["interpolated"].notna()], ["observed", "interpolated"], "missing")
    return g


def build(cfg: dict, log=print) -> dict:
    out = Path(cfg["paths"]["out_dir"])
    raw_dir = Path(cfg["paths"]["raw_dir"])
    info = {}
    start = pd.Timestamp(cfg["period"]["start"])
    end = pd.Timestamp(cfg["period"]["end"]) if cfg["period"]["end"] else pd.Timestamp.today().normalize()
    daily = pd.DataFrame(index=pd.date_range(start, end, freq="D").rename("date"))

    def load(name):
        p = out / name
        return pd.read_csv(p, parse_dates=["date"]).set_index("date") if p.exists() else None

    w = load("weather_hcmc_daily.csv")
    if w is not None:
        daily = daily.join(w.add_prefix("weather_"))
    cal = load("calendar_vn_daily.csv")
    if cal is not None:
        daily = daily.join(cal)
    cov = load("covid_hcmc_restrictions_daily.csv")
    if cov is not None:
        daily = daily.join(cov)
    who = load("covid_vn_who_daily.csv")
    if who is not None:
        daily = daily.join(who[["new_cases", "new_deaths"]].add_prefix("covid_vn_"))

    if list(raw_dir.glob("news_index_*.parquet")):
        topics = list(__import__("yaml").safe_load(Path(cfg["news"]["topics_file"]).read_text(encoding="utf-8"))["topics"])
        news = _news_daily(raw_dir, topics)
        news.to_csv(out / "news_topic_daily.csv")
        daily = daily.join(news)
        info["news_days"] = int((news["news_total_articles"] > 0).sum())

    dpath = raw_dir / "dengue_extractions_with_text.parquet"
    if dpath.exists():
        ext = pd.read_parquet(dpath)
        ext.drop(columns=["sentence"]).to_csv(out / "dengue_hcmc_extractions.csv", index=False)
        wk = _dengue_weekly(ext)
        wk.to_csv(out / "dengue_hcmc_weekly.csv", index=False)
        if not wk.empty:
            full = _dengue_full_grid(wk, start, end)
            full.to_csv(out / "dengue_hcmc_weekly_full.csv", index=False)
            info["dengue_weeks_by_source"] = full["source"].value_counts().to_dict()
            s = full.set_index("week_start")["dengue_cases_week_best"].dropna()
            # Gắn vào bảng ngày: mỗi ngày mang số ca của tuần báo cáo GẦN NHẤT ĐÃ KẾT THÚC trước ngày đó
            # (tuần bắt đầu thứ Hai, kết thúc Chủ nhật → biết được từ thứ Hai tuần sau), tránh leakage.
            known_from = s.copy()
            known_from.index = known_from.index + pd.Timedelta(days=7)
            daily["dengue_cases_last_week"] = known_from.reindex(daily.index, method="ffill", limit=21)
            info["dengue_weeks"] = int(s.size)
            info["dengue_years"] = sorted(set(int(d.year) for d in s.index))
    tpath = raw_dir / "traffic_extractions_with_text.parquet"
    if tpath.exists():
        pd.read_parquet(tpath).drop(columns=["sentence"]).to_csv(out / "traffic_hcmc_extractions.csv", index=False)

    daily.to_csv(out / "factors_hcmc_daily.csv")
    info.update({"daily_rows": len(daily), "daily_columns": daily.shape[1]})
    from .numeric import build_numeric                  # bảng toàn số + data dictionary
    info.update(build_numeric(out, log))
    log(f"[build] {info}")
    return info
