"""Bước 1 — Ingest: đọc dữ liệu từ từng nguồn và đưa về MỘT dạng chuẩn dùng chung.

Dạng chuẩn (`SourceData`):
- `demand`: bảng dài, mỗi dòng = (date, series, y). `series` là tên chuỗi, `y` là số đơn vị trong ngày.
- `exog`: bảng biến ngoại sinh, index là ngày (thời tiết...). Có thể rỗng.

Mỗi nguồn dữ liệu chỉ cần một hàm loader ở đây. Toàn bộ các bước sau (kiểm tra, feature,
train, đánh giá) chỉ làm việc với dạng chuẩn, nên thêm nguồn mới không phải sửa phần còn lại.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd


@dataclass
class SourceData:
    demand: pd.DataFrame  # cột: date, series, y
    exog: pd.DataFrame = field(default_factory=pd.DataFrame)  # index: date
    notes: list[str] = field(default_factory=list)  # ghi chú sinh ra khi đọc dữ liệu
    # Ngày có số liệu nhưng KHÔNG chấm điểm dự báo (loader tự khai báo nếu có).
    unscored: set = field(default_factory=set)


LOADERS: dict[str, Callable[[dict], SourceData]] = {}


def register(name: str):
    def deco(fn):
        LOADERS[name] = fn
        return fn

    return deco


def load(source_cfg: dict) -> SourceData:
    name = source_cfg["name"]
    if name not in LOADERS:
        raise ValueError(
            f"Không có loader '{name}'. Các loader có sẵn: {sorted(LOADERS)}"
        )
    return LOADERS[name](source_cfg)


WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


class ZenodoCalendarError(ValueError):
    def __init__(self, first: int, dates: pd.DatetimeIndex):
        self.first_mismatch = dates[first]  # Reconstructed, for matching injected faults only.
        self.last = dates[-1]
        super().__init__(f"Thứ tự ngày không khớp cột tháng/năm trong file ở dòng {first + 2}. Kiểm tra các dòng thiếu hoặc trùng trong tệp gốc.")


@register("zenodo_platelet")
def load_zenodo_platelet(cfg: dict) -> SourceData:
    """Nhu cầu tiểu cầu theo ngày, 2016–2019 (Zenodo 10.5281/zenodo.14651033, CC BY 4.0).

    File gốc không có cột ngày, nên phải dựng lại. Hai điều phát hiện khi dựng (29/11/2026):
    - Các cột thứ trong tuần bị đặt tên lệch: cột tên "Monday" thật ra là Chủ nhật
      (thứ tự cột thật: Chủ nhật → thứ Bảy). Dòng đầu tiên là thứ Sáu 01/01/2016.
    - Thiếu 1 ngày (01/03/2019): tháng 3/2019 chỉ có 30 dòng.
    Cách dựng: đi từ `start_date`, mỗi dòng tiến 1 ngày; nếu thứ trong tuần của dòng không khớp
    thì coi như có ngày bị thiếu và tiến tiếp cho đến khi khớp. Sau đó đối chiếu tháng và năm
    với các cột 0/1 trong file: lệch dù chỉ một dòng thì dừng.
    D1 = nhu cầu cấp cứu, D2 = nhu cầu thường (xem docs/notes/03, mục 3.6).
    """
    raw = pd.read_csv(Path(cfg["path"]), encoding="utf-8-sig", nrows=cfg.get("nrows"))

    # Cột tên WEEKDAYS[i] thật ra là thứ (i - 1) mod 7 theo quy ước Thứ Hai = 0.
    real_weekday = (raw[WEEKDAYS].to_numpy().argmax(axis=1) - 1) % 7
    current = pd.Timestamp(cfg["start_date"])
    dates, missing = [], []
    for i, wd in enumerate(real_weekday):
        if i > 0:
            current += pd.Timedelta(days=1)
        steps = 0
        while current.day_of_week != wd:
            if steps >= 6:
                raise ValueError(f"Không dựng được ngày ở dòng {i}")
            missing.append(current)
            current += pd.Timedelta(days=1)
            steps += 1
        dates.append(current)
    dates = pd.DatetimeIndex(dates)

    month_from_file = raw[MONTHS].to_numpy().argmax(axis=1) + 1
    year_cols = [c for c in raw.columns if c.startswith("Y20")]
    year_from_file = pd.Index(
        [int(year_cols[i][1:]) for i in raw[year_cols].to_numpy().argmax(axis=1)]
    )
    mismatch = (month_from_file != dates.month) | (year_from_file != dates.year)
    if mismatch.any():
        first = int(mismatch.argmax())
        raise ZenodoCalendarError(first, dates)

    emergency = raw["D1"].astype(float)
    regular = raw["D2"].astype(float)
    wide = pd.DataFrame(
        {
            "date": dates,
            "platelet_emergency": emergency,
            "platelet_regular": regular,
            "platelet_total": emergency + regular,
        }
    )
    demand = wide.melt(id_vars="date", var_name="series", value_name="y")

    exog = pd.DataFrame(
        {
            "max_temp": raw["MaxTemp"].astype(float).to_numpy(),
            "min_temp": raw["MinTemp"].astype(float).to_numpy(),
            "rainy": raw["rainy"].astype(float).to_numpy(),
        },
        index=pd.DatetimeIndex(dates, name="date"),
    )

    notes = [
        f"Dựng lại ngày {dates[0].date()} → {dates[-1].date()} ({len(dates)} dòng), "
        f"khớp 100% với cột thứ (đã sửa tên lệch), tháng, năm trong file.",
        f"Ngày không có trong file: {[d.date().isoformat() for d in missing]}.",
    ]
    return SourceData(demand=demand, exog=exog, notes=notes)


@register("malaysia_donations")
def load_malaysia_donations(cfg: dict) -> SourceData:
    """Lượt hiến máu theo ngày toàn quốc Malaysia (data.moh.gov.my, CC BY 4.0).

    Lưu ý: đây là nguồn CUNG (lượt hiến), không phải nhu cầu. Dùng để chứng minh pipeline
    chạy được trên nguồn dữ liệu khác chỉ bằng cách đổi file cấu hình.
    """
    raw = pd.read_csv(Path(cfg["path"]), parse_dates=["date"])
    demand = raw.rename(columns={"blood_type": "series", "donations": "y"})
    demand["series"] = "donations_" + demand["series"].astype(str)
    demand["y"] = demand["y"].astype(float)
    return SourceData(demand=demand[["date", "series", "y"]])


@register("public_totals")
def load_public_totals(cfg: dict) -> SourceData:
    """Một chuỗi công khai có ngày và một tổng mỗi ngày, để chạy cùng hệ thống trên nhu cầu khác tiểu cầu.

    cfg: path, column (cột chứa tổng), start_date (ngày đầu tiên của tệp), published_at (địa chỉ nơi dữ liệu được công bố).
    `published_at` là bắt buộc: nguồn này được phép ghi kết quả ra ngoài data/private_reports/, nên phải nói được nó công khai ở đâu.
    Dữ liệu bệnh viện dùng `hospital_daily`, không dùng nguồn này.
    """
    if not str(cfg.get("published_at") or "").startswith("https://"):
        raise ValueError("public_totals needs `published_at`, the https address where the data is public")
    raw = pd.read_csv(Path(cfg["path"]), parse_dates=["date"])
    dates = pd.DatetimeIndex(raw["date"])
    if not dates.is_unique or not dates.is_monotonic_increasing or dates[0] != pd.Timestamp(cfg["start_date"]):
        raise ValueError("public_totals: each day once, in order, beginning on start_date")
    return SourceData(demand=pd.DataFrame({"date": dates, "series": cfg["column"], "y": raw[cfg["column"]].astype(float)}))


@register("hospital_log")
def load_hospital_log(cfg: dict) -> SourceData:
    """Nhật ký cấp phát của bệnh viện theo data contract (src/bloodcast/hospital.py).

    Gộp nhật ký thành số xuất / trả theo ngày nghiệp vụ, rồi chọn giá trị cần dự báo (`measure`).
    Không có trong danh sách nguồn công khai, nên kết quả chỉ được ghi vào data/private_reports/.
    cfg: path, metadata (khai báo của file), measure (issued | returned | net, bắt buộc chọn).
    """
    from .hospital import daily_counts, read_log, to_demand

    if "measure" not in cfg:
        raise ValueError(
            "Cấu hình nguồn hospital_log phải chọn 'measure' (issued | returned | net)"
        )
    events, notes = read_log(cfg["path"], cfg.get("metadata"))
    demand = to_demand(daily_counts(events, cfg["metadata"]), cfg["measure"])
    return SourceData(
        demand=demand, notes=notes + [f"Giá trị dự báo: {cfg['measure']}."]
    )


@register("hospital_daily")
def load_hospital_daily(cfg: dict) -> SourceData:
    """The hospital's table of daily totals, under the data contract (hospital.read_daily).

    Not a public source, so results may only be written under data/private_reports/.
    cfg: path, metadata (what the file declares), product (a code of hospital.PRODUCTS), start_date (= coverage_start), and
    optionally weather: {path, columns: {name used by the features: column of the weather file}}.
    """
    from .hospital import ContractError, daily_column, read_daily

    demand, notes = read_daily(cfg["path"], cfg["metadata"])
    daily_column(cfg)  # refuses a product that the table does not declare
    if str(cfg["start_date"]) != str(cfg["metadata"]["coverage_start"]):
        raise ContractError([f"start_date {cfg['start_date']} khác coverage_start {cfg['metadata']['coverage_start']}"])
    demand = demand[demand["series"] == f"{cfg['product']}_ALL"].reset_index(drop=True)
    exog = pd.DataFrame()
    if weather := cfg.get("weather"):
        table = pd.read_csv(Path(weather["path"]), parse_dates=["date"]).set_index("date")[list(weather["columns"].values())]
        # Only up to the last day of the table: a night must not see the weather of days that have not come.
        exog = table.set_axis(list(weather["columns"]), axis=1).astype(float).loc[cfg["start_date"] : demand["date"].iloc[-1]]
    return SourceData(demand=demand, exog=exog, notes=notes)
