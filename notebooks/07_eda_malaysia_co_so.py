"""Phân tích các file Malaysia theo bang và theo cơ sở, đặc biệt cột tiểu cầu gạn tách.

Bổ sung cho 01_eda_malaysia_donations.py (chỉ xem file toàn quốc). Đây là số lượt HIẾN máu
(nguồn cung), KHÔNG phải nhu cầu sử dụng. Chỉ mô tả dữ liệu, không train model.

Tải dữ liệu (không commit; mã băm trong data/external/malaysia/SHA256SUMS):
    R=https://raw.githubusercontent.com/MoH-Malaysia/data-darah-public/main
    curl -L -o data/external/malaysia/gh_donations_facility.csv  $R/donations_facility.csv
    curl -L -o data/external/malaysia/gh_donations_state.csv     $R/donations_state.csv
    curl -L -o data/external/malaysia/gh_newdonors_state.csv     $R/newdonors_state.csv
    curl -L -o data/external/malaysia/blood_donations.csv https://storage.data.gov.my/healthcare/blood_donations.csv
Chạy:
    .venv/bin/python -I notebooks/07_eda_malaysia_co_so.py
Kết quả được tóm tắt trong docs/notes/14-phan-tich-dataset-cong-khai.md, mục 2.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data/external/malaysia"
VI_WD = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def section(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


fac = pd.read_csv(D / "gh_donations_facility.csv", parse_dates=["date"])
st = pd.read_csv(D / "gh_donations_state.csv", parse_dates=["date"])
nat_old = pd.read_csv(D / "blood_donations.csv", parse_dates=["date"])
newd = pd.read_csv(D / "gh_newdonors_state.csv", parse_dates=["date"])

# ------------------------------------------------------------------ 1. Hình dạng
section("1. Các file: số dòng, cột, khoảng thời gian")
for name, df, key in [("donations_facility", fac, "hospital"), ("donations_state", st, "state"),
                      ("newdonors_state", newd, "state"), ("blood_donations (data.gov.my)", nat_old, "blood_type")]:
    print(f"{name}: {df.shape[0]:,} dòng × {df.shape[1]} cột; {df.date.min().date()} → {df.date.max().date()}; "
          f"{df[key].nunique()} giá trị '{key}'")
print("Cột của file cơ sở:", ", ".join(fac.columns))
print("Danh sách bang:", ", ".join(sorted(st.state.unique())))

# ------------------------------------------------------------------ 2. Tính nhất quán
section("2. Các cột có cộng khớp với nhau không")
groups = {
    "nhóm máu A+B+O+AB": ["blood_a", "blood_b", "blood_o", "blood_ab"],
    "địa điểm (trung tâm + lưu động)": ["location_centre", "location_mobile"],
    "loại hiến (toàn phần + tiểu cầu + huyết tương + khác)":
        ["type_wholeblood", "type_apheresis_platelet", "type_apheresis_plasma", "type_other"],
    "đối tượng (dân sự + sinh viên + công an/quân đội)": ["social_civilian", "social_student", "social_policearmy"],
    "người hiến (mới + thường xuyên + không thường xuyên)": ["donations_new", "donations_regular", "donations_irregular"],
}
for label, cols in groups.items():
    diff = fac[cols].sum(axis=1) - fac["daily"]
    print(f"  {label}: khớp {(diff == 0).mean():.2%} số dòng; lệch lớn nhất {diff.abs().max()}")
nat = st[st.state == "Malaysia"].set_index("date")
sum_fac = fac.groupby("date").daily.sum()
d = (sum_fac - nat.daily).dropna()
print(f"  Tổng các cơ sở vs dòng 'Malaysia' của file bang: khớp {(d == 0).mean():.2%} số ngày, lệch lớn nhất {d.abs().max()}")
noname = fac[fac.hospital.isna()]
nn_day = noname.groupby("date").daily.sum()
nn_nz = noname[noname.daily > 0]
print(f"  Lý do lệch: {noname.groupby('date').size().iloc[0]} dòng/ngày không có tên cơ sở; khác 0 từ "
      f"{nn_nz.date.min():%d/%m/%Y}, TB {nn_nz.groupby('date').daily.sum().mean():.0f} lượt/ngày "
      f"({nn_nz.location_mobile.sum() / nn_nz.daily.sum():.0%} ở điểm hiến lưu động)")
d_named = (fac[fac.hospital.notna()].groupby("date").daily.sum() - nat.daily).dropna()
print(f"  Bỏ các dòng không tên: tổng các cơ sở khớp 'Malaysia' {(d_named == 0).mean():.2%} số ngày; "
      f"phần lệch trước đó = đúng tổng các dòng không tên ở {((d[d != 0]) == nn_day.reindex(d[d != 0].index)).mean():.0%} số ngày lệch")
sum_states = st[st.state != "Malaysia"].groupby("date").daily.sum()
d2 = (sum_states - nat.daily).dropna()
print(f"  Tổng các bang vs 'Malaysia': khớp {(d2 == 0).mean():.2%} số ngày, lệch lớn nhất {d2.abs().max()}")
old_all = nat_old[nat_old.blood_type == "all"].set_index("date").donations
d3 = (old_all - nat.daily).dropna()
print(f"  File data.gov.my (cột all) vs file GitHub: khớp {(d3 == 0).mean():.2%} số ngày chung ({len(d3)} ngày)")
full_days = pd.date_range(fac.date.min(), fac.date.max())
per_fac_days = fac.groupby("hospital").date.nunique()
print(f"  Mỗi cơ sở có đủ {len(full_days)} ngày? {(per_fac_days == len(full_days)).all()} "
      f"(ngày không hoạt động được ghi 0, không bỏ dòng)")

# ------------------------------------------------------------------ 3. Cơ sở
section("3. Các cơ sở: quy mô và thời gian hoạt động")
active = fac[fac.daily > 0].groupby("hospital").date.agg(["min", "max"])
size = fac[fac.date >= "2023-01-01"].groupby("hospital").daily.mean().sort_values(ascending=False)
print(f"  {fac.hospital.nunique()} cơ sở. Lượt hiến TB/ngày từ 2023: trung vị {size.median():.0f}, "
      f"lớn nhất {size.max():.0f}, nhỏ nhất {size.min():.1f}")
print("  5 cơ sở lớn nhất (TB/ngày từ 2023):", "; ".join(f"{h} {v:.0f}" for h, v in size.head(5).items()))
late = active[active["min"] > "2006-12-31"]
print(f"  Cơ sở có lượt hiến đầu tiên sau 2006: {len(late)} — " +
      "; ".join(f"{h} ({r['min'].date()})" for h, r in late.iterrows()))
gone = active[active["max"] < fac.date.max() - pd.Timedelta(days=90)]
print(f"  Cơ sở ngừng ghi nhận (không có lượt nào trong 90 ngày cuối): {len(gone)} — " +
      "; ".join(f"{h} (lần cuối {r['max'].date()})" for h, r in gone.iterrows()))
zero_share = fac[fac.date >= "2023-01-01"].groupby("hospital").daily.apply(lambda s: (s == 0).mean())
print(f"  Tỷ lệ ngày = 0 từ 2023, theo cơ sở: trung vị {zero_share.median():.0%}, "
      f"P10–P90 {zero_share.quantile(.1):.0%}–{zero_share.quantile(.9):.0%}")

# ------------------------------------------------------------------ 4. Tiểu cầu gạn tách
section("4. Tiểu cầu gạn tách (type_apheresis_platelet), toàn quốc")
plt_nat = nat.type_apheresis_platelet.asfreq("D")
first = plt_nat[plt_nat > 0].index.min()
print(f"  Ngày đầu tiên > 0: {first.date()}")
yr = plt_nat.groupby(plt_nat.index.year).agg(["mean", "std", lambda s: (s == 0).mean()])
yr.columns = ["TB/ngày", "SD", "tỷ lệ ngày = 0"]
yr["% tổng lượt hiến"] = (nat.type_apheresis_platelet.groupby(nat.index.year).sum()
                          / nat.daily.groupby(nat.index.year).sum() * 100)
print(yr.round(2).to_string())
recent = plt_nat["2023-01-01":]
wd = recent.groupby(recent.index.day_of_week).mean()
print("  TB theo thứ từ 2023: " + ", ".join(f"{VI_WD[i]} {v:.1f}" for i, v in wd.items()))
print(f"  Từ 2023: TB {recent.mean():.1f}/ngày, CV {recent.std() / recent.mean():.2f}, "
      f"ACF lag 1 = {recent.autocorr(1):.2f}, lag 7 = {recent.autocorr(7):.2f}")
low = recent.nsmallest(8)
print("  8 ngày thấp nhất từ 2023: " + ", ".join(f"{d.date()} ({VI_WD[d.day_of_week]}) {v}" for d, v in low.items()))

section("4b. Tiểu cầu gạn tách theo cơ sở")
pf = fac.groupby("hospital").type_apheresis_platelet.sum()
has = pf[pf > 0].sort_values(ascending=False)
print(f"  {len(has)}/{fac.hospital.nunique()} cơ sở từng có lượt hiến tiểu cầu gạn tách. "
      f"Cơ sở lớn nhất chiếm {has.iloc[0] / has.sum():.0%} tổng, 3 cơ sở lớn nhất {has.head(3).sum() / has.sum():.0%}")
top = has.index[0]
s = fac[fac.hospital == top].set_index("date").type_apheresis_platelet
s23 = s["2023-01-01":]
print(f"  Cơ sở lớn nhất: {top}. Từ 2023: TB {s23.mean():.1f}/ngày, SD {s23.std():.1f}, "
      f"var/TB {s23.var() / s23.mean():.2f}, ngày = 0: {(s23 == 0).mean():.0%}")
print("    TB theo thứ: " + ", ".join(f"{VI_WD[i]} {v:.1f}" for i, v in s23.groupby(s23.index.day_of_week).mean().items()))
for h in has.index[1:4]:
    x = fac[(fac.hospital == h) & (fac.date >= "2023-01-01")].type_apheresis_platelet
    print(f"  {h}: TB {x.mean():.1f}/ngày, ngày = 0: {(x == 0).mean():.0%}")

# ------------------------------------------------------------------ 5. Cú sốc và ngày lễ
section("5. COVID-19 và ngày lễ (toàn quốc, tổng lượt hiến)")
tot = nat.daily.asfreq("D")
base = tot["2019-03-01":"2019-05-31"].mean()
covid = tot["2020-03-18":"2020-05-03"].mean()  # lệnh hạn chế di chuyển (MCO) đợt đầu
print(f"  TB 18/03–03/05/2020: {covid:.0f}/ngày, so với 03–05/2019: {base:.0f} ({covid / base - 1:+.0%})")
pc = plt_nat
print(f"  Tiểu cầu gạn tách cùng giai đoạn: {pc['2020-03-18':'2020-05-03'].mean():.1f} vs "
      f"{pc['2019-03-01':'2019-05-31'].mean():.1f}/ngày")
by_year_min = tot.groupby(tot.index.year).idxmin()
print("  Ngày thấp nhất mỗi năm (2015–2025): " + ", ".join(
    f"{d.date()} ({tot[d]})" for y, d in by_year_min.items() if 2015 <= y <= 2025))
# Ngày đầu nghỉ lễ Hari Raya Puasa (Aidilfitri) chính thức, chép từ thư viện Python `holidays` 0.110
# (holidays.Malaysia), không thêm thư viện này vào dependency của repo.
HARI_RAYA = {2015: "2015-07-17", 2016: "2016-07-06", 2017: "2017-06-25", 2018: "2018-06-15",
             2019: "2019-06-05", 2020: "2020-05-24", 2021: "2021-05-13", 2022: "2022-05-02",
             2023: "2023-04-22", 2024: "2024-04-10", 2025: "2025-03-31"}
lag = {y: (by_year_min[y] - pd.Timestamp(d)).days for y, d in HARI_RAYA.items()}
print("  Ngày thấp nhất trừ ngày đầu nghỉ Hari Raya chính thức (ngày): "
      + ", ".join(f"{y} {v:+d}" for y, v in lag.items())
      + f" → {sum(v in (0, 1) for v in lag.values())}/{len(lag)} năm rơi vào ngày nghỉ thứ 1 hoặc 2")

# ------------------------------------------------------------------ 6. Người hiến mới
section("6. File người hiến mới theo nhóm tuổi (newdonors_state)")
nn = newd[newd.state == "Malaysia"].set_index("date")
age_cols = [c for c in nn.columns if c not in ("state", "total")]
print(f"  Tổng các nhóm tuổi = total ở {(nn[age_cols].sum(axis=1) == nn.total).mean():.2%} số ngày")
share = nn[age_cols].sum() / nn.total.sum() * 100
print("  Tỷ lệ theo tuổi (cả giai đoạn): " + ", ".join(f"{c} {v:.0f}%" for c, v in share.items()))
