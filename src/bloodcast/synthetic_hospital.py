"""Sinh nhật ký cấp phát GIẢ theo data contract của bệnh viện (src/bloodcast/hospital.py).

Mọi con số ở đây là tự đặt, KHÔNG lấy từ bệnh viện nào. Mục đích: chạy thử loader, kiểm tra và pipeline
từ đầu đến cuối trước khi có dữ liệu thật, mà không cần cho công cụ AI đọc dữ liệu thật.

Cách sinh (mỗi chế phẩm × nhóm máu, từng ngày nghiệp vụ):
- Số lần cấp phát: phân phối negative binomial; ít hơn cuối tuần và quanh Tết; dao động nhẹ theo năm.
- Mỗi lần cấp phát 1–3 túi, vào một thời điểm ngẫu nhiên trong ngày nghiệp vụ (tính từ giờ chốt).
- Trả về: mỗi túi có xác suất `return_rate` được trả lại sau 2–48 giờ. Dòng trả ghi thời điểm trả
  (returns_booked_on: return_date). Lần trả rơi sau ngày cuối thì bỏ.
- row_unit "quantity": một dòng cho mỗi lần cấp phát / trả, có cột quantity.
  row_unit "bag": tách thành một dòng cho mỗi túi, không có cột quantity.

Chạy:  .venv/bin/python -m bloodcast.synthetic_hospital --out data/synthetic/hospital_log.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .hospital import ABO, BASE_COLUMNS, RH, business_day

# Tất cả là số tự đặt
MEAN_DAILY_BAGS = {"RBC": 40.0, "FFP": 15.0, "PLT_APH": 4.0, "PLT_POOL": 3.0, "CRYO": 2.0, "WB": 1.0}
BAGS_PER_REQUEST = (1, 2, 3)                                         # trung bình 2 túi mỗi lần
ABO_SHARE = {"O": 0.45, "B": 0.28, "A": 0.21, "AB": 0.06}
RH_NEG_SHARE = 0.01
WEEKDAY_FACTOR = np.array([1.1, 1.1, 1.1, 1.1, 1.1, 0.7, 0.5])     # thứ Hai → Chủ nhật
TET_WINDOWS = [("2024-02-08", "2024-02-14"), ("2025-01-25", "2025-02-02"), ("2026-02-14", "2026-02-22")]
RETURN_RATE = {"RBC": 0.3, "FFP": 0.3, "CRYO": 0.3, "WB": 0.3, "PLT_APH": 0.05, "PLT_POOL": 0.05}


def generate(start: str = "2024-01-01", days: int = 730, seed: int = 0, row_unit: str = "quantity",
             day_cutoff: str = "07:00", dispersion: float = 5.0, blank_rate: float = 0.0) -> pd.DataFrame:
    """Trả về nhật ký đúng contract (mọi cột là chuỗi, như đọc từ file xuất ra).

    File phủ các ngày nghiệp vụ start → start + days − 1; khai báo coverage tương ứng trong cấu hình.
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    season = 1 + 0.1 * np.sin(2 * np.pi * dates.day_of_year / 365.25)
    tet = np.ones(days)
    for a, b in TET_WINDOWS:
        tet[(dates >= a) & (dates <= b)] = 0.5
    base = WEEKDAY_FACTOR[dates.day_of_week] * season * tet
    h, m = map(int, day_cutoff.split(":"))
    day_start = dates + pd.Timedelta(hours=h, minutes=m)
    end_time = day_start[-1] + pd.Timedelta(days=1)
    mean_bags = np.mean(BAGS_PER_REQUEST)

    frames = []
    for product, mean in MEAN_DAILY_BAGS.items():
        for abo in ABO:
            for rh in RH:
                share = ABO_SHARE[abo] * (RH_NEG_SHARE if rh == "NEG" else 1 - RH_NEG_SHARE)
                mu = mean * share * base / mean_bags                         # số lần cấp phát trung bình
                n_req = rng.negative_binomial(dispersion, dispersion / (dispersion + mu))
                day_idx = np.repeat(np.arange(days), n_req)
                qty = rng.choice(BAGS_PER_REQUEST, size=len(day_idx))
                t_issue = day_start[day_idx] + pd.to_timedelta(rng.uniform(0, 86400, len(day_idx)), unit="s")
                back = rng.binomial(qty, RETURN_RATE[product])
                has = back > 0
                t_return = t_issue[has] + pd.to_timedelta(rng.uniform(2, 48, int(has.sum())), unit="h")
                keep = t_return < end_time
                frames.append(pd.DataFrame({"event_time": t_issue, "event_type": "ISSUE", "quantity": qty}))
                frames.append(pd.DataFrame({"event_time": t_return[keep], "event_type": "RETURN",
                                            "quantity": back[has][keep]}))
                for f in frames[-2:]:
                    f["product"], f["abo"], f["rh"] = product, abo, rh
    log = pd.concat(frames, ignore_index=True).sort_values("event_time", kind="stable")
    log["event_time"] = log["event_time"].dt.floor("min")
    log = log[business_day(log["event_time"], day_cutoff) <= dates[-1]]      # sau khi làm tròn phút
    if row_unit == "bag":
        log = log.loc[log.index.repeat(log["quantity"])]
        out = log[BASE_COLUMNS]
    elif row_unit == "quantity":
        out = log[BASE_COLUMNS + ["quantity"]]
    else:
        raise ValueError(f"row_unit {row_unit!r}")
    out = out.assign(event_time=out["event_time"].dt.strftime("%Y-%m-%d %H:%M")).astype(str).reset_index(drop=True)
    if blank_rate > 0:
        if row_unit != "quantity":
            raise ValueError("blank_rate chỉ dùng với row_unit quantity")
        out["quantity"] = out["quantity"].mask(rng.random(len(out)) < blank_rate, "")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Sinh nhật ký cấp phát giả theo data contract của bệnh viện")
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2024-01-01")
    p.add_argument("--days", type=int, default=730)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--row-unit", choices=["quantity", "bag"], default="quantity")
    p.add_argument("--day-cutoff", default="07:00")
    p.add_argument("--blank-rate", type=float, default=0.0)
    a = p.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df = generate(a.start, a.days, a.seed, a.row_unit, a.day_cutoff, blank_rate=a.blank_rate)
    df.to_csv(out, index=False, encoding="utf-8")
    last = (pd.Timestamp(a.start) + pd.Timedelta(days=a.days - 1)).date()
    print(f"[synthetic] {len(df)} dòng ({a.row_unit}), ngày nghiệp vụ {a.start} → {last}, "
          f"giờ chốt {a.day_cutoff} → {out}")


if __name__ == "__main__":
    main()
