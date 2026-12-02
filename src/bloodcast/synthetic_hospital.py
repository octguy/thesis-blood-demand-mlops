"""Sinh dữ liệu GIẢ theo data contract của bệnh viện (src/bloodcast/hospital.py).

Mọi con số ở đây là tự đặt, KHÔNG lấy từ bệnh viện nào. Mục đích: chạy thử loader, kiểm tra và pipeline
từ đầu đến cuối trước khi có dữ liệu thật, mà không cần cho công cụ AI đọc dữ liệu thật.

Cách sinh (mỗi chế phẩm × nhóm máu, từng ngày):
- Xuất: phân phối negative binomial; ít hơn cuối tuần và quanh Tết; dao động nhẹ theo năm.
- Trả về: mỗi túi đã xuất có xác suất `return_rate` được trả lại sau 0–2 ngày (ghi vào ngày trả).
- Nhận theo lịch: vào các thứ trong `delivery_weekdays`, bù tồn kho lên một mức cố định (kiểu đặt hàng
  hiện tại được mô tả: bù lên mức cố định, không theo công thức).
- Nhận khẩn: khi không đủ hàng để xuất thì lấy khẩn đúng phần thiếu.
- Hủy: một tỷ lệ nhỏ của tồn kho mỗi ngày. Tiểu cầu không giữ tồn: phần trả về còn dư bị hủy.
Cân bằng tồn kho luôn đúng: tồn cuối = tồn đầu + nhận theo lịch + nhận khẩn + trả về − xuất − hủy.

Chạy:  .venv/bin/python -m bloodcast.synthetic_hospital --out data/synthetic/hospital_daily.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .hospital import ABO, COLUMNS, PRODUCTS, RH

# Tất cả là số tự đặt
MEAN_DAILY = {"RBC": 40.0, "FFP": 15.0, "PLT_APH": 4.0, "PLT_POOL": 3.0, "CRYO": 2.0, "WB": 1.0}
ABO_SHARE = {"O": 0.45, "B": 0.28, "A": 0.21, "AB": 0.06}
RH_NEG_SHARE = 0.01
WEEKDAY_FACTOR = np.array([1.1, 1.1, 1.1, 1.1, 1.1, 0.7, 0.5])     # thứ Hai → Chủ nhật
TET_WINDOWS = [("2024-02-08", "2024-02-14"), ("2025-01-25", "2025-02-02"), ("2026-02-14", "2026-02-22")]
STOCKED = {"RBC", "FFP", "CRYO", "WB"}                              # tiểu cầu không giữ tồn


def generate(start: str = "2024-01-01", days: int = 730, seed: int = 0, delivery_weekdays=(0, 2, 4),
             cover_days: float = 4.0, return_rate: float = 0.3, discard_rate: float = 0.002,
             dispersion: float = 5.0, blank_rate: float = 0.0) -> pd.DataFrame:
    """Trả về bảng đúng contract (mọi cột là chuỗi, như đọc từ file Excel/CSV xuất ra)."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    season = 1 + 0.1 * np.sin(2 * np.pi * dates.day_of_year / 365.25)
    tet = np.ones(days)
    for a, b in TET_WINDOWS:
        tet[(dates >= a) & (dates <= b)] = 0.5
    base = WEEKDAY_FACTOR[dates.day_of_week] * season * tet

    frames = []
    for product, mean in MEAN_DAILY.items():
        for abo in ABO:
            for rh in RH:
                share = ABO_SHARE[abo] * (RH_NEG_SHARE if rh == "NEG" else 1 - RH_NEG_SHARE)
                mu = mean * share * base
                issued = rng.negative_binomial(dispersion, dispersion / (dispersion + mu))
                rate = return_rate if product in STOCKED else 0.05
                returned = np.zeros(days, dtype=int)
                for t in range(days):
                    back = rng.binomial(issued[t], rate)
                    lag = rng.integers(0, 3, size=back)
                    np.add.at(returned, np.minimum(t + lag, days - 1), 1)
                level = int(np.ceil(mean * share * cover_days)) + 1 if product in STOCKED else 0
                rec_s, rec_e, disc, close = (np.zeros(days, dtype=int) for _ in range(4))
                stock = level
                for t in range(days):
                    if level and dates[t].day_of_week in delivery_weekdays:
                        rec_s[t] = max(0, level - stock)
                    available = stock + rec_s[t] + returned[t]
                    rec_e[t] = max(0, issued[t] - available)
                    left = available + rec_e[t] - issued[t]
                    disc[t] = rng.binomial(left, discard_rate) if product in STOCKED else left
                    stock = close[t] = left - disc[t]
                frames.append(pd.DataFrame({
                    "date": dates.strftime("%Y-%m-%d"), "product": product, "abo": abo, "rh": rh,
                    "issued": issued, "returned": returned, "received_scheduled": rec_s,
                    "received_emergency": rec_e, "discarded": disc, "closing_stock": close}))
    out = pd.concat(frames, ignore_index=True)[COLUMNS].astype(str)
    if blank_rate > 0:
        counts = COLUMNS[4:]
        mask = rng.random((len(out), len(counts))) < blank_rate
        out[counts] = out[counts].mask(mask, "")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Sinh dữ liệu giả theo data contract của bệnh viện")
    p.add_argument("--out", required=True)
    p.add_argument("--start", default="2024-01-01")
    p.add_argument("--days", type=int, default=730)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--blank-rate", type=float, default=0.0)
    a = p.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df = generate(a.start, a.days, a.seed, blank_rate=a.blank_rate)
    df.to_csv(out, index=False, encoding="utf-8")
    print(f"[synthetic] {len(df)} dòng, {df['date'].iloc[0]} → {df['date'].iloc[-1]}, "
          f"{df[['product', 'abo', 'rh']].drop_duplicates().shape[0]} tổ hợp → {out}")


if __name__ == "__main__":
    main()
