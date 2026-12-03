"""Phân tích sâu bộ dữ liệu Zenodo 14651033 (phần tiếp theo của 05_eda_zenodo.py).

Chỉ MÔ TẢ dữ liệu: không train model, không thử chính sách đặt hàng, không chọn tham số nào
(năm 2019 đã bị nhìn quá nhiều lần, không dùng để chọn gì).
Đọc thẳng từ file zip gốc:
    .venv/bin/python -I notebooks/06_eda_zenodo_sau.py
Kết quả in ra màn hình; được tóm tắt trong docs/notes/14-phan-tich-dataset-cong-khai.md, mục 1.
"""
from io import StringIO
from pathlib import Path
import warnings
import zipfile

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.stattools import adfuller, kpss

warnings.filterwarnings("ignore")  # cảnh báo InterpolationWarning của KPSS khi p nằm ngoài bảng

ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "data/external/zenodo_procurement/data+code.zip"
WD_FILE = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
VI_WD = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
# Mùng 1 Tết (Xuân Tiết) 2016–2019, cùng nguồn với configs/holidays_cn.yaml
TET = {2016: "2016-02-08", 2017: "2017-01-28", 2018: "2018-02-16", 2019: "2019-02-05"}


def section(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


with zipfile.ZipFile(ZIP) as zf:
    raw = pd.read_csv(StringIO(zf.read("data+code/All16-19_feature+demand.csv").decode("utf-8-sig")))

# Dựng ngày như 05_eda_zenodo.py: 2016-01-01 → 2019-12-31, thiếu 2019-03-01.
dates = pd.date_range("2016-01-01", "2019-12-31", freq="D").drop(pd.Timestamp("2019-03-01"))
assert len(dates) == len(raw)
real_wd = (raw[WD_FILE].to_numpy().argmax(axis=1) - 1) % 7  # cột "Monday" thật ra là Chủ nhật
assert (real_wd == dates.day_of_week).all()
df = pd.DataFrame({"D1": raw.D1.to_numpy(), "D2": raw.D2.to_numpy()}, index=dates)
df["tot"] = df.D1 + df.D2
df["year"], df["month"], df["wd"] = df.index.year, df.index.month, df.index.day_of_week

# ------------------------------------------------------------------ 1. Phân phối
section("1. Phân phối D1 (cấp cứu): Poisson hay negative binomial?")
d1 = df.D1.to_numpy()
m, v = d1.mean(), d1.var(ddof=1)
# Negative binomial theo moment: var = m + m²/r
r = m**2 / (v - m)
p = r / (r + m)
obs = np.bincount(np.minimum(d1, 6), minlength=7)
pois = stats.poisson.pmf(np.arange(6), m)
nb = stats.nbinom.pmf(np.arange(6), r, p)
pois = np.append(pois, 1 - pois.sum()) * len(d1)
nb = np.append(nb, 1 - nb.sum()) * len(d1)
print(f"TB {m:.3f}, phương sai {v:.3f}; NB theo moment: r = {r:.3f}")
print(pd.DataFrame({"quan sát": obs, "Poisson": pois.round(0), "NB": nb.round(0)},
                   index=["0", "1", "2", "3", "4", "5", "≥6"]).T.to_string())
for name, exp in [("Poisson", pois), ("NB", nb)]:
    chi = ((obs - exp) ** 2 / exp).sum()
    print(f"  {name}: chi² = {chi:.1f}")
print("D1 theo năm (TB, phương sai/TB, tỷ lệ ngày = 0, tỷ lệ = 0 nếu là Poisson):")
for y, g in df.groupby("year").D1:
    print(f"  {y}: TB {g.mean():.2f}, var/TB {g.var() / g.mean():.2f}, "
          f"ngày = 0: {(g == 0).mean():.1%}, Poisson dự kiến {np.exp(-g.mean()):.1%}")

section("1b. Tổng nhu cầu: overdispersion còn không sau khi bỏ xu hướng và mùa vụ?")
for keys, label in [(["year"], "trong từng năm"), (["year", "month"], "trong từng (năm, tháng)"),
                    (["year", "month", "wd"], "trong từng (năm, tháng, thứ)")]:
    g = df.groupby(keys).tot
    ratio = (g.var() / g.mean()).dropna()
    print(f"  var/TB {label}: trung vị {ratio.median():.2f}, P10–P90 {ratio.quantile(.1):.2f}–{ratio.quantile(.9):.2f}")
print(f"  Độ lệch (skew) của tổng: {stats.skew(df.tot):.2f}; của log(tổng): {stats.skew(np.log(df.tot)):.2f}")
resid = df.tot - df.groupby(["year", "month"]).tot.transform("mean")
print(f"  Phần dư sau khi trừ TB (năm, tháng): SD {resid.std():.1f}, skew {stats.skew(resid):.2f}, "
      f"kurtosis thừa {stats.kurtosis(resid):.2f}")

section("2. Quan hệ giữa D1 và D2")
print(f"  Tương quan ngày (thô): {df.D1.corr(df.D2):.3f}")
r1 = df.D1 - df.groupby(["year", "month"]).D1.transform("mean")
r2 = df.D2 - df.groupby(["year", "month"]).D2.transform("mean")
print(f"  Tương quan sau khi trừ TB (năm, tháng): {r1.corr(r2):.3f}")
print(f"  D2 trung bình khi D1 = 0: {df.D2[df.D1 == 0].mean():.1f}; khi D1 > 0: {df.D2[df.D1 > 0].mean():.1f}")
print(f"  Tỷ lệ D1/tổng theo năm: " + ", ".join(
    f"{y}: {g.D1.sum() / g.tot.sum():.2%}" for y, g in df.groupby("year")))

# ------------------------------------------------------------------ 3. Tính dừng
section("3. Kiểm định tính dừng (ADF: H0 = có nghiệm đơn vị; KPSS: H0 = dừng)")
full = df.tot.asfreq("D").interpolate()  # chỉ điền 1 ngày thiếu (2019-03-01) để có chuỗi liên tục
variants = {
    "tổng (thô)": full,
    "tổng − TB từng năm": full - full.groupby(full.index.year).transform("mean"),
    "sai phân bậc 1": full.diff().dropna(),
}
for name, s in variants.items():
    adf = adfuller(s, autolag="AIC")
    kp = kpss(s, regression="c", nlags="auto")
    print(f"  {name:22s} ADF = {adf[0]:6.2f} (p = {adf[1]:.3f}) | KPSS = {kp[0]:.2f} (p ≈ {kp[1]:.3f})")

# ------------------------------------------------------------------ 4. Xu hướng
section("4. Xu hướng: TB theo tháng, độ dốc, điểm gãy")
monthly = df.tot.resample("MS").mean()
t = np.arange(len(monthly))
slope, icpt = np.polyfit(t, monthly.to_numpy(), 1)
print(f"  48 tháng, hồi quy tuyến tính: +{slope:.2f} đơn vị/ngày mỗi tháng (+{slope * 12:.1f}/năm)")
best = None
for k in range(12, len(monthly) - 12):  # mỗi đoạn tối thiểu 12 tháng
    sse = 0.0
    fits = []
    for seg_t, seg_y in [(t[:k], monthly.iloc[:k]), (t[k:], monthly.iloc[k:])]:
        b = np.polyfit(seg_t, seg_y.to_numpy(), 1)
        sse += ((np.polyval(b, seg_t) - seg_y.to_numpy()) ** 2).sum()
        fits.append(b)
    if best is None or sse < best[0]:
        best = (sse, k, fits)
sse1 = ((np.polyval([slope, icpt], t) - monthly.to_numpy()) ** 2).sum()
_, k, fits = best
print(f"  Một điểm gãy tốt nhất (2 đoạn thẳng, mỗi đoạn ≥ 12 tháng): bắt đầu đoạn 2 = "
      f"{monthly.index[k]:%m/%Y}; độ dốc {fits[0][0]:+.2f} → {fits[1][0]:+.2f}/tháng; "
      f"SSE {sse1:.0f} → {best[0]:.0f}")


def sup_f(y: np.ndarray) -> float:
    """F lớn nhất qua mọi điểm gãy (mỗi đoạn ≥ 12 tháng): 1 đường thẳng so với 2 đường thẳng."""
    tt = np.arange(len(y))
    s1 = ((np.polyval(np.polyfit(tt, y, 1), tt) - y) ** 2).sum()
    out = 0.0
    for kk in range(12, len(y) - 12):
        s2 = sum(((np.polyval(np.polyfit(a, b, 1), a) - b) ** 2).sum()
                 for a, b in [(tt[:kk], y[:kk]), (tt[kk:], y[kk:])])
        out = max(out, ((s1 - s2) / 2) / (s2 / (len(y) - 4)))
    return out


# Điểm gãy được chọn bằng cách dò mọi vị trí, nên không dùng được p-value Chow thông thường.
# So F lớn nhất với phân phối của nó khi KHÔNG có gãy: mô phỏng đường thẳng + nhiễu AR(1)
# có cùng độ lệch chuẩn và tự tương quan với phần dư thật.
y = monthly.to_numpy()
res = y - np.polyval([slope, icpt], t)
phi = np.corrcoef(res[:-1], res[1:])[0, 1]
sd_e = res.std(ddof=2) * np.sqrt(1 - phi**2)
f_obs = sup_f(y)
rng = np.random.default_rng(0)
sims = []
for _ in range(2000):
    e = np.empty(len(y))
    e[0] = rng.normal(0, res.std(ddof=2))
    for i in range(1, len(y)):
        e[i] = phi * e[i - 1] + rng.normal(0, sd_e)
    sims.append(sup_f(np.polyval([slope, icpt], t) + e))
sims = np.array(sims)
print(f"  Kiểm định điểm gãy (sup-F, mô phỏng 2000 lần, phần dư AR(1) với hệ số {phi:.2f}): "
      f"F lớn nhất = {f_obs:.2f}, ngưỡng 5% = {np.quantile(sims, 0.95):.2f}, p ≈ {(sims >= f_obs).mean():.2f}")
q = df.tot.resample("QS").mean()
yoy =(q / q.shift(4) - 1).dropna()
print("  Tăng so với cùng quý năm trước: " + ", ".join(f"{i:%Y}Q{i.quarter} {v:+.0%}" for i, v in yoy.items()))

# ------------------------------------------------------------------ 5. Mùa vụ ổn định không
section("5. Mùa vụ có ổn định giữa các năm không")
mprof = df.groupby(["year", "month"]).tot.mean().unstack(0)
mprof = mprof / mprof.mean()
print("  Hệ số tháng (TB tháng / TB năm):")
print((mprof.T.round(2)).to_string())
c = mprof.corr().to_numpy()
print(f"  Tương quan hệ số tháng giữa các cặp năm: trung bình {c[np.triu_indices(4, 1)].mean():.2f}, "
      f"thấp nhất {c[np.triu_indices(4, 1)].min():.2f}")
mprof_no_feb = mprof.drop(index=[1, 2])
c2 = mprof_no_feb.corr().to_numpy()
print(f"  Bỏ tháng 1–2 (Tết rơi vào 1 trong 2 tháng): trung bình {c2[np.triu_indices(4, 1)].mean():.2f}")
wprof = df.groupby(["year", "wd"]).tot.mean().unstack(0)
wprof = wprof / wprof.mean()
wprof.index = VI_WD
print("  Hệ số thứ (TB thứ / TB năm):")
print(wprof.T.round(3).to_string())

# ------------------------------------------------------------------ 6. Cửa sổ Tết
section("6. Tết: từng ngày từ −10 đến +15 so với mùng 1")
base = df.groupby(["year", "wd"]).tot.transform("median")
ratio = df.tot / base
rows = {}
for y, d in TET.items():
    d0 = pd.Timestamp(d)
    rel = ratio[(ratio.index >= d0 - pd.Timedelta(days=10)) & (ratio.index <= d0 + pd.Timedelta(days=15))]
    rows[y] = pd.Series(rel.to_numpy(), index=(rel.index - d0).days)
tet = pd.DataFrame(rows)
tet["TB"] = tet.mean(axis=1)
print("  Tỷ số = nhu cầu / trung vị cùng thứ cùng năm (1,00 = bình thường)")
print(tet.T.round(2).to_string())
for y in TET:
    after = tet[y].loc[0:]
    back = after[after >= 0.9]
    print(f"  {y}: thấp nhất {tet[y].min():.2f} (ngày {int(tet[y].idxmin()):+d}); "
          f"ngày đầu tiên từ mùng 1 trở đi đạt ≥ 0,9: {int(back.index[0]) if len(back) else 'không'}; "
          f"tổng hụt (ngày −10…+15) = {(1 - tet[y]).sum():.1f} ngày-bình-thường")

# ------------------------------------------------------------------ 7. Ngoại lai
section("7. Ngoại lai so với trung vị trượt 29 ngày (robust z = (y − trung vị) / (1,4826·MAD))")
med = full.rolling(29, center=True, min_periods=15).median()
mad = (full - med).abs().rolling(29, center=True, min_periods=15).median() * 1.4826
z = ((full - med) / mad).reindex(df.index)
out = z[z.abs() > 4].round(1)
print(f"  {len(out)} ngày có |z| > 4:")
for d, val in out.items():
    print(f"    {d.date()} ({VI_WD[d.day_of_week]}): tổng {df.tot[d]}, z = {val}")
print(f"  Số ngày |z| > 3: {(z.abs() > 3).sum()}  (nếu phân phối chuẩn thì kỳ vọng ≈ {len(z) * 0.0027:.0f})")

# ------------------------------------------------------------------ 8. Gộp theo chu kỳ
section("8. Gộp theo chu kỳ k ngày (tổng trượt k ngày liên tiếp, tính trong từng năm)")
print("  k | TB | SD | CV | SD / (√k·SD ngày) | P95 tổng k ngày | k × P95 ngày | chênh")
for k in [1, 2, 3, 4, 7]:
    res = []
    for y, g in full.groupby(full.index.year):
        s = g.rolling(k).sum().dropna()
        res.append((s.mean(), s.std(), g.std(), s.quantile(.95), k * g.quantile(.95)))
    a = np.array(res).mean(axis=0)
    print(f"  {k} | {a[0]:6.1f} | {a[1]:5.1f} | {a[1] / a[0]:.3f} | {a[1] / (np.sqrt(k) * a[2]):.2f} | "
          f"{a[3]:6.1f} | {a[4]:6.1f} | {a[4] / a[3] - 1:+.1%}")
print("  (SD / (√k·SD ngày) > 1 nghĩa là các ngày liền nhau cùng cao/cùng thấp,"
      " nên coi các ngày độc lập sẽ đánh giá thấp dao động của cả chu kỳ.)")
