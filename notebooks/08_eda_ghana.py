"""Kiểm tra dữ liệu nhu cầu máu theo tháng của Tema General Hospital (Ghana), Twumasi & Twumasi (2022).

Nguồn: https://github.com/twumasiclement/TimeSeries-Forecasting (file Blood_data_Tema.csv; repo không có LICENSE).
Tải về data/external/ghana_twumasi/ (không commit), mã băm trong SHA256SUMS. KHÔNG chạy code R của tác giả.
So các con số bài báo công bố (93 tháng, 13 tháng thiếu trong 11 khoảng, 3 ngoại lai, ADF −4,305)
với file gốc. Chỉ mô tả dữ liệu, không train model.
    .venv/bin/python -I notebooks/08_eda_ghana.py
Kết quả được tóm tắt trong docs/notes/14-phan-tich-dataset-cong-khai.md, mục 3.
"""
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.structural import UnobservedComponents
from statsmodels.tsa.stattools import acf, adfuller

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data/external/ghana_twumasi/Blood_data_Tema.csv"


def section(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


df = pd.read_csv(CSV)
df.index = pd.to_datetime(df.YEAR.astype(str) + "-" + df.MONTH, format="%Y-%B")
dem, sup = df.QTY_DEMANDED.astype(float), df.QTY_SUPPLIED.astype(float)

section("1. Hình dạng")
print(f"{len(df)} dòng × {df.shape[1]} cột ({', '.join(df.columns)}); {df.index.min():%m/%Y} → {df.index.max():%m/%Y}")
print(f"Tháng liên tục, không thiếu dòng: {len(pd.date_range(df.index.min(), df.index.max(), freq='MS')) == len(df)}")

section("2. Giá trị thiếu (bài báo: 13 tháng, 11 khoảng trống, trung bình 1,18 tháng/khoảng)")
for name, s in [("QTY_DEMANDED", dem), ("QTY_SUPPLIED", sup)]:
    na = s.isna()
    runs = (na != na.shift()).cumsum()[na]
    lengths = runs.value_counts().to_numpy()
    print(f"  {name}: {na.sum()} tháng thiếu ({na.mean():.1%}), {len(lengths)} khoảng trống, "
          f"TB {lengths.mean():.2f} tháng/khoảng, dài nhất {lengths.max()}")
    print("    tháng thiếu:", ", ".join(f"{d:%m/%Y}" for d in s.index[na]))
print(f"  Cả hai cột cùng thiếu: {(dem.isna() & sup.isna()).sum()} tháng; "
      f"thiếu nhu cầu nhưng có cung: {(dem.isna() & sup.notna()).sum()} tháng")
print(f"  Từ 2018-06 trở đi, nhu cầu thiếu {dem['2018-06':].isna().sum()} tháng; trước đó {dem[:'2018-05'].isna().sum()} tháng")

section("3. Thống kê mô tả (các tháng có số liệu)")
for name, s in [("Nhu cầu", dem), ("Cung", sup)]:
    x = s.dropna()
    print(f"  {name}: TB {x.mean():.0f}, SD {x.std():.0f}, min {x.min():.0f} ({x.idxmin():%m/%Y}), "
          f"max {x.max():.0f} ({x.idxmax():%m/%Y}), trung vị {x.median():.0f}")
by_year = pd.DataFrame({"nhu cầu TB": dem.groupby(df.YEAR).mean(), "cung TB": sup.groupby(df.YEAR).mean(),
                        "tháng thiếu nhu cầu": dem.isna().groupby(df.YEAR).sum()})
print(by_year.round(0).to_string())
both = pd.concat([dem, sup], axis=1).dropna()
print(f"  Tháng có cả hai cột: {len(both)}; cung > nhu cầu ở {(both.iloc[:, 1] > both.iloc[:, 0]).mean():.0%} số tháng; "
      f"tương quan {both.iloc[:, 0].corr(both.iloc[:, 1]):.2f}")
print("  Nhận xét về định nghĩa: README và bài báo chỉ dùng QTY_DEMANDED; QTY_SUPPLIED không được mô tả.")

section("4. Giá trị bất thường (bài báo: 3 ngoại lai cộng, phát hiện bằng tsoutliers trong R)")
x = dem.dropna()
med = x.rolling(13, center=True, min_periods=7).median()
mad = (x - med).abs().rolling(13, center=True, min_periods=7).median() * 1.4826
z = ((x - med) / mad).round(1)
print("  robust z so với trung vị trượt 13 tháng, |z| > 3:")
for d, v in z[z.abs() > 3].items():
    print(f"    {d:%m/%Y}: {x[d]:.0f} (z = {v})")
print("  Không chạy được tsoutliers (R) nên không xác nhận đúng 3 điểm bài báo sửa; danh sách trên chỉ để đối chiếu.")

section("5. Điền thiếu bằng Kalman (gần giống na_kalman/StructTS của R) rồi kiểm định ADF")
uc = UnobservedComponents(dem.to_numpy(), level="local level").fit(disp=False)
filled = pd.Series(np.where(dem.isna(), uc.smoothed_state[0], dem), index=dem.index)
print("  Giá trị điền (Python, local level):", ", ".join(f"{d:%m/%Y} {filled[d]:.0f}" for d in dem.index[dem.isna()]))
for name, s in [("sau khi điền", filled), ("điền + thay |z|>3 bằng trung vị trượt", filled.where(
        ~filled.index.isin(z[z.abs() > 3].index), med.reindex(filled.index)))]:
    a0 = adfuller(s.dropna(), maxlag=0, regression="ct")
    a1 = adfuller(s.dropna(), autolag="AIC")
    print(f"  {name}: ADF (k = 0, có xu hướng) = {a0[0]:.3f} (p = {a0[1]:.3f}); ADF (lag theo AIC, hằng số) = {a1[0]:.3f} (p = {a1[1]:.3f})")
print("  Bài báo: ADF = −4,305 (adf.test của R, k = 0, có hằng số + xu hướng) trên chuỗi đã điền và đã sửa ngoại lai.")

section("6. Mùa vụ theo tháng và tự tương quan")
prof = (dem / dem.groupby(df.YEAR).transform("mean")).groupby(dem.index.month).mean()
print("  Hệ số tháng (nhu cầu / TB năm), TB qua các năm:", ", ".join(f"T{m} {v:.2f}" for m, v in prof.items()))
a = acf(filled, nlags=12, missing="drop")
print(f"  ACF chuỗi đã điền: lag 1 = {a[1]:.2f}, lag 2 = {a[2]:.2f}, lag 12 = {a[12]:.2f}")
print(f"  Số điểm: {len(df)} tháng. Nếu để 12 tháng cuối làm test thì chỉ còn {len(df) - 12} tháng để train.")
