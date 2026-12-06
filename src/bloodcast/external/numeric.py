"""Bảng yếu tố bên ngoài TOÀN SỐ, dùng thẳng cho model, kèm bảng giải thích cột (data dictionary).

Đầu vào: factors_hcmc_daily.csv và dengue_hcmc_weekly_full.csv (do build.py tạo).
Đầu ra:
- factors_hcmc_daily_numeric.csv:            mỗi ngày một dòng, mọi cột là số (0/1, thang thứ bậc, số đếm,
                                             số đo thực tế, tỉ lệ đã chuẩn hóa, z-score)
- factors_hcmc_daily_numeric_dictionary.csv: tên cột, loại, đơn vị, cách tính, nguồn, tỉ lệ thiếu

Nguyên tắc:
- Không có cột chữ: chữ được đổi thành cờ 0/1 (one-hot) hoặc thang số.
- Không bịa số: chỗ thiếu thật thì để trống (NaN) và có cờ 0/1 báo thiếu, để bước tạo feature của
  model tự chọn cách điền. Chỉ điền 0 khi chắc chắn bằng 0 (COVID-19 trước khi có ca đầu tiên).
- Không leakage: giá trị ở ngày t chỉ dùng thông tin đã có đến hết ngày t. Các cột rolling chỉ nhìn về quá khứ.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

MERGER_DATE = pd.Timestamp("2025-07-01")          # TP.HCM sáp nhập Bình Dương, Bà Rịa – Vũng Tàu
COVID_FIRST_REPORT = pd.Timestamp("2020-01-04")   # ngày đầu tiên có trong dữ liệu WHO cho Việt Nam
NEWS_WINDOW_DAYS = 7
ZSCORE_WINDOW_DAYS = 365
DENGUE_MAX_AGE_DAYS = 21                          # giống build.py: số ca tuần cũ tối đa 3 tuần thì bỏ

# Nhóm ngày lễ (Tết Nguyên Đán đã có is_tet_period): (tên cột, các cụm chữ nhận diện trong holiday_name)
HOLIDAY_GROUPS = [
    ("holiday_new_year", ["Tết Dương lịch"]),
    ("holiday_hung_kings", ["Giỗ Tổ Hùng Vương"]),
    ("holiday_reunification", ["Ngày Chiến thắng"]),
    ("holiday_labour_day", ["Quốc tế Lao động"]),
    ("holiday_national_day", ["Quốc khánh"]),
]

DROP_EMPTY = ["weather_wpgt", "weather_tsun"]     # trạm Tân Sơn Nhất không có hai số đo này (100% trống)
WEATHER = ["weather_tavg", "weather_tmin", "weather_tmax", "weather_prcp", "weather_wdir", "weather_wspd",
           "weather_pres"]


def _holiday_flags(name: pd.Series) -> pd.DataFrame:
    name = name.fillna("")
    out = pd.DataFrame(index=name.index)
    for col, keys in HOLIDAY_GROUPS:
        out[col] = name.apply(lambda s: int(any(k in s for k in keys)))
    out["holiday_compensatory"] = name.str.contains("nghỉ bù|Ngày nghỉ", regex=True).astype(int)
    return out


def _news_features(d: pd.DataFrame) -> pd.DataFrame:
    """Số bài theo chủ đề → tỉ lệ trên 1.000 bài (7 ngày gần nhất) và z-score so với 365 ngày trước đó.

    Lý do chuẩn hóa: tổng số bài mỗi ngày của hai báo dao động 109–1.505, nên số đếm thô lẫn lộn
    "chủ đề được nói nhiều hơn" với "hôm đó báo đăng nhiều bài hơn"."""
    counts = [c for c in d.columns if c.startswith("news_") and c != "news_total_articles"]
    total7 = d["news_total_articles"].rolling(NEWS_WINDOW_DAYS, min_periods=NEWS_WINDOW_DAYS).sum()
    out = pd.DataFrame(index=d.index)
    for c in counts:
        rate = 1000 * d[c].rolling(NEWS_WINDOW_DAYS, min_periods=NEWS_WINDOW_DAYS).sum() / total7.replace(0, np.nan)
        out[f"{c}_per1k_7d"] = rate.round(3)
        # Trung bình / độ lệch chuẩn của 365 ngày TRƯỚC ngày t (shift 1) → không dùng thông tin tương lai
        hist = rate.shift(1).rolling(ZSCORE_WINDOW_DAYS, min_periods=90)
        z = (rate - hist.mean()) / hist.std().replace(0, np.nan)
        out[f"{c}_per1k_7d_z"] = z.round(3)
    return out


def _dengue_features(d: pd.DataFrame, grid: pd.DataFrame | None) -> pd.DataFrame:
    """Số ca sốt xuất huyết của tuần gần nhất đã biết + cờ cho biết số đó từ đâu ra.

    Một tuần (thứ Hai → Chủ nhật) được coi là biết từ thứ Hai tuần sau; dùng tối đa 21 ngày sau đó."""
    out = pd.DataFrame(index=d.index)
    cols = ["dengue_cases_last_week", "dengue_value_age_days", "dengue_from_observed",
            "dengue_from_interpolated", "dengue_missing"]
    if grid is None or grid.empty:
        for c in cols:
            out[c] = np.nan if c in cols[:2] else (1 if c == "dengue_missing" else 0)
        return out
    g = grid.dropna(subset=["dengue_cases_week_best"]).copy()
    g["known_from"] = pd.to_datetime(g["week_start"]) + pd.Timedelta(days=7)
    left = pd.DataFrame({"date": d.index})
    m = pd.merge_asof(left, g[["known_from", "dengue_cases_week_best", "source"]].sort_values("known_from"),
                      left_on="date", right_on="known_from", direction="backward")
    age = (m["date"] - m["known_from"]).dt.days
    ok = age.notna() & (age <= DENGUE_MAX_AGE_DAYS)
    out["dengue_cases_last_week"] = m["dengue_cases_week_best"].where(ok).to_numpy()
    out["dengue_value_age_days"] = age.where(ok).to_numpy()
    out["dengue_from_observed"] = (ok & (m["source"] == "observed")).astype(int).to_numpy()
    out["dengue_from_interpolated"] = (ok & (m["source"] == "interpolated")).astype(int).to_numpy()
    out["dengue_missing"] = (~ok).astype(int).to_numpy()
    return out


def to_numeric(d: pd.DataFrame, dengue_grid: pd.DataFrame | None = None) -> pd.DataFrame:
    d = d.sort_index()
    out = pd.DataFrame(index=d.index)

    # Lịch
    out["day_of_week"] = d.index.dayofweek                     # 0 = thứ Hai … 6 = Chủ nhật
    out["month"] = d.index.month
    out["day_of_year_sin"] = np.sin(2 * np.pi * d.index.dayofyear / 365.25).round(4)
    out["day_of_year_cos"] = np.cos(2 * np.pi * d.index.dayofyear / 365.25).round(4)
    for c in ["is_holiday", "is_weekend", "is_tet_period", "days_to_tet", "days_since_tet"]:
        if c in d:
            out[c] = d[c]
    if "holiday_name" in d:
        out = out.join(_holiday_flags(d["holiday_name"]))

    # Thời tiết: giữ số đo thật, thêm cờ thiếu
    for c in WEATHER:
        if c in d:
            out[c] = d[c]
    if "weather_tavg" in d:
        out["weather_missing"] = d["weather_tavg"].isna().astype(int)
    if "weather_prcp" in d:
        out["weather_prcp_missing"] = d["weather_prcp"].isna().astype(int)

    # COVID-19
    if "covid_restriction_level" in d:
        lvl = d["covid_restriction_level"].fillna(0).astype(int)
        out["covid_restriction_level"] = lvl                   # 0 không, 1 thấp … 4 rất cao
        out["covid_restriction_any"] = (lvl > 0).astype(int)
        out["covid_restriction_high"] = (lvl >= 3).astype(int)
    for c in ["covid_vn_new_cases", "covid_vn_new_deaths"]:
        if c in d:
            s = d[c].copy()
            s[d.index < COVID_FIRST_REPORT] = 0                # chưa có dịch → chắc chắn 0
            out[c] = s
            # WHO có ngày báo cáo 0 rồi dồn số vào ngày sau → tổng 7 ngày ổn định hơn số từng ngày
            out[f"{c}_7d"] = s.rolling(7, min_periods=7).sum()
    if "covid_vn_new_cases" in d:
        out["covid_vn_reported"] = (out["covid_vn_new_cases"].notna()).astype(int)

    # Báo chí
    if "news_total_articles" in d:
        news_raw = [c for c in d.columns if c.startswith("news_")]
        out = out.join(d[news_raw]).join(_news_features(d))

    # Sốt xuất huyết
    out = out.join(_dengue_features(d, dengue_grid))

    # Gãy cấu trúc: TP.HCM mở rộng địa giới
    out["hcmc_merged_2025"] = (d.index >= MERGER_DATE).astype(int)
    return out.drop(columns=[c for c in DROP_EMPTY if c in out])


# --------------------------------------------------------------------------- data dictionary

_STATIC = {
    "day_of_week": ("ordinal", "0–6", "Thứ trong tuần, 0 = thứ Hai", "calendar"),
    "month": ("ordinal", "1–12", "Tháng", "calendar"),
    "day_of_year_sin": ("continuous", "-1…1", "sin(2π·ngày trong năm/365,25): mùa vụ dạng vòng tròn", "calendar"),
    "day_of_year_cos": ("continuous", "-1…1", "cos(2π·ngày trong năm/365,25)", "calendar"),
    "is_holiday": ("binary", "0/1", "Ngày nghỉ lễ chính thức (kể cả nghỉ bù)", "holidays (python)"),
    "is_weekend": ("binary", "0/1", "Thứ Bảy hoặc Chủ nhật", "calendar"),
    "is_tet_period": ("binary", "0/1", "Ngày nghỉ Tết Nguyên Đán (29 Tết, giao thừa, mùng 1–5)", "holidays (python)"),
    "days_to_tet": ("count", "ngày", "Số ngày tới mùng 1 Tết kế tiếp", "holidays (python)"),
    "days_since_tet": ("count", "ngày", "Số ngày kể từ mùng 1 Tết gần nhất (trống ở đầu chuỗi)", "holidays (python)"),
    "holiday_new_year": ("binary", "0/1", "Tết Dương lịch", "holidays (python)"),
    "holiday_hung_kings": ("binary", "0/1", "Giỗ Tổ Hùng Vương", "holidays (python)"),
    "holiday_reunification": ("binary", "0/1", "30/4", "holidays (python)"),
    "holiday_labour_day": ("binary", "0/1", "1/5", "holidays (python)"),
    "holiday_national_day": ("binary", "0/1", "Quốc khánh 2/9 (và ngày liền kề)", "holidays (python)"),
    "holiday_compensatory": ("binary", "0/1", "Ngày nghỉ bù / nghỉ thay", "holidays (python)"),
    "weather_tavg": ("continuous", "°C", "Nhiệt độ trung bình ngày", "Meteostat, trạm Tân Sơn Nhất 48900"),
    "weather_tmin": ("continuous", "°C", "Nhiệt độ thấp nhất", "Meteostat 48900"),
    "weather_tmax": ("continuous", "°C", "Nhiệt độ cao nhất", "Meteostat 48900"),
    "weather_prcp": ("continuous", "mm", "Lượng mưa ngày (thiếu nhiều, xem weather_prcp_missing)", "Meteostat 48900"),
    "weather_wdir": ("continuous", "độ (0–360)", "Hướng gió trung bình", "Meteostat 48900"),
    "weather_wspd": ("continuous", "km/h", "Tốc độ gió trung bình", "Meteostat 48900"),
    "weather_pres": ("continuous", "hPa", "Áp suất mực nước biển", "Meteostat 48900"),
    "weather_missing": ("binary", "0/1", "1 = trạm không có số đo nhiệt độ ngày này", "tính từ Meteostat"),
    "weather_prcp_missing": ("binary", "0/1", "1 = không có số đo lượng mưa", "tính từ Meteostat"),
    "covid_restriction_level": ("ordinal", "0–4", "Mức giãn cách ở TP.HCM: 0 không, 1 thấp, 2 trung bình, 3 cao, 4 rất cao",
                                "configs/external/hcmc_events.yaml (văn bản chỉ thị, có link)"),
    "covid_restriction_any": ("binary", "0/1", "Có bất kỳ biện pháp giãn cách nào", "hcmc_events.yaml"),
    "covid_restriction_high": ("binary", "0/1", "Giãn cách mức cao trở lên (≥ 3)", "hcmc_events.yaml"),
    "covid_vn_new_cases": ("count", "ca", "Ca COVID-19 mới toàn quốc (0 trước 04/01/2020; trống sau 01/12/2023)", "WHO"),
    "covid_vn_new_deaths": ("count", "ca", "Ca tử vong COVID-19 mới toàn quốc", "WHO"),
    "covid_vn_new_cases_7d": ("count", "ca/7 ngày", "Tổng ca mới 7 ngày gần nhất (kể cả ngày t)", "WHO"),
    "covid_vn_new_deaths_7d": ("count", "ca/7 ngày", "Tổng ca tử vong 7 ngày gần nhất", "WHO"),
    "covid_vn_reported": ("binary", "0/1", "1 = WHO còn số liệu ngày này", "WHO"),
    "news_total_articles": ("count", "bài", "Tổng số bài Tuổi Trẻ + Thanh Niên đăng trong ngày", "sitemap 2 báo"),
    "dengue_cases_last_week": ("count", "ca/tuần", "Số ca sốt xuất huyết TP.HCM của tuần gần nhất đã kết thúc và đã biết",
                               "trích từ bài báo (dengue_hcmc_weekly_full.csv)"),
    "dengue_value_age_days": ("count", "ngày", "Số ngày từ lúc tuần đó được biết đến ngày t (0–21)", "tính toán"),
    "dengue_from_observed": ("binary", "0/1", "Số ca lấy trực tiếp từ báo", "tính toán"),
    "dengue_from_interpolated": ("binary", "0/1", "Số ca nội suy từ số cộng dồn", "tính toán"),
    "dengue_missing": ("binary", "0/1", "1 = không có số ca nào trong 3 tuần gần nhất", "tính toán"),
    "hcmc_merged_2025": ("binary", "0/1", "1 từ 01/07/2025: TP.HCM sáp nhập Bình Dương, Bà Rịa – Vũng Tàu", "Nghị quyết 202/2025/QH15"),
}

_TOPIC_VI = {"dengue": "sốt xuất huyết", "covid": "COVID-19", "traffic_accident": "tai nạn giao thông",
             "fire_explosion": "cháy nổ", "blood_supply": "hiến máu / thiếu máu", "flood_storm": "ngập lụt, bão",
             "hand_foot_mouth": "tay chân miệng"}


def _describe(col: str) -> tuple[str, str, str, str]:
    if col in _STATIC:
        return _STATIC[col]
    if col.startswith("news_"):
        base = col[5:]
        hcmc = "_hcmc" in base
        topic = base.split("_hcmc")[0].replace("_per1k_7d_z", "").replace("_per1k_7d", "")
        what = f"bài về {_TOPIC_VI.get(topic, topic)}" + (" có nhắc TP.HCM" if hcmc else "")
        if col.endswith("_per1k_7d_z"):
            return ("z-score", "độ lệch chuẩn",
                    f"Tỉ lệ {what} (7 ngày) so với trung bình 365 ngày trước đó: (x − mean) / std", "tính toán")
        if col.endswith("_per1k_7d"):
            return ("normalized", "bài / 1.000 bài", f"Số {what} trên 1.000 bài của 7 ngày gần nhất", "tính toán")
        return ("count", "bài", f"Số {what} trong ngày", "sitemap Tuổi Trẻ, Thanh Niên")
    return ("unknown", "", "", "")


def dictionary(num: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c in num.columns:
        kind, unit, desc, src = _describe(c)
        s = num[c]
        rows.append({"column": c, "type": kind, "unit": unit, "description": desc, "source": src,
                     "missing_rate": round(float(s.isna().mean()), 3),
                     "min": s.min(), "max": s.max()})
    return pd.DataFrame(rows)


def build_numeric(out_dir: Path, log=print) -> dict:
    daily = pd.read_csv(out_dir / "factors_hcmc_daily.csv", parse_dates=["date"]).set_index("date")
    gpath = out_dir / "dengue_hcmc_weekly_full.csv"
    grid = pd.read_csv(gpath, parse_dates=["week_start"]) if gpath.exists() else None
    num = to_numeric(daily, grid)
    bad = [c for c in num.columns if not pd.api.types.is_numeric_dtype(num[c])]
    if bad:
        raise ValueError(f"Còn cột không phải số: {bad}")
    num.to_csv(out_dir / "factors_hcmc_daily_numeric.csv")
    dic = dictionary(num)
    dic.to_csv(out_dir / "factors_hcmc_daily_numeric_dictionary.csv", index=False)
    info = {"numeric_rows": len(num), "numeric_columns": num.shape[1],
            "numeric_types": dic["type"].value_counts().to_dict()}
    log(f"[numeric] {info}")
    return info
