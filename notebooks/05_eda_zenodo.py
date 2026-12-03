"""EDA bộ dữ liệu Zenodo 14651033 (nhu cầu tiểu cầu theo ngày, 2016–2019, CC BY 4.0).

Chỉ MÔ TẢ dữ liệu: không train model, không chạy code đi kèm của tác giả.
Đọc thẳng từ file zip gốc nên chạy lại được trên bất kỳ bản sao nào của repo:
    .venv/bin/python notebooks/05_eda_zenodo.py
Kết quả in ra màn hình; được tóm tắt trong docs/notes/13-tong-quan-dataset-zenodo-va-bai-bao.md.
"""
from collections import defaultdict
from io import StringIO
from pathlib import Path
import zipfile

import numpy as np
import pandas as pd
import yaml

ZIP = Path("data/external/zenodo_procurement/data+code.zip")
HOLIDAYS = Path("configs/holidays_cn.yaml")
WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
VI_WD = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def read(zf: zipfile.ZipFile, name: str, header: bool = True) -> pd.DataFrame:
    text = zf.read(f"data+code/{name}").decode("utf-8-sig")
    return pd.read_csv(StringIO(text), header=0 if header else None)


def section(title: str) -> None:
    print(f"\n{'=' * 8} {title} {'=' * 8}")


zf = zipfile.ZipFile(ZIP)

# ---------------------------------------------------------------- 1. Các file và kích thước
section("1. Các file trong zip (đếm bằng pandas)")
files = {}
for info in zf.infolist():
    if info.filename.endswith(".csv"):
        name = info.filename.split("/")[-1]
        header = name.startswith("All")
        files[name] = read(zf, name, header=header)
        df = files[name]
        print(f"{name:40s} {df.shape[0]:5d} dòng x {df.shape[1]:2d} cột  ({info.file_size:,} byte)")
    elif not info.is_dir():
        print(f"{info.filename.split('/')[-1]:40s} code ({info.file_size:,} byte)")

full = files["All16-19_feature+demand.csv"].copy()
print("\nCột của All16-19:", list(full.columns))
print("Giá trị thiếu (NaN) trong All16-19:", int(full.isna().sum().sum()))

# ---------------------------------------------------------------- 2. Ngày tháng
section("2. Kiểm tra ngày tháng bằng cột 日期 (ngày) của All17-19 và All2019")
for name in ["All17-19_feature+demand.csv", "All2019_feature+demand.csv"]:
    df = files[name]
    dates = pd.to_datetime(df["日期"], format="%Y/%m/%d")
    labelled = df[WD].to_numpy().argmax(axis=1)          # 0 = cột "Monday"
    shift = (labelled - dates.dt.day_of_week.to_numpy()) % 7
    expected = pd.date_range(dates.min(), dates.max(), freq="D")
    missing = expected.difference(dates)
    print(f"{name}: {dates.min().date()} → {dates.max().date()}, {len(dates)} ngày; "
          f"thiếu: {[d.date().isoformat() for d in missing]}; "
          f"độ lệch (cột thứ ghi trong file − thứ thật) = {sorted(int(v) for v in set(shift))} ngày")

# Dựng ngày cho All16-19: 2016-01-01 → 2019-12-31 bỏ 2019-03-01, rồi đối chiếu
dates = pd.date_range("2016-01-01", "2019-12-31", freq="D").drop(pd.Timestamp("2019-03-01"))
assert len(dates) == len(full)
real_wd = (full[WD].to_numpy().argmax(axis=1) - 1) % 7
month = full[MONTHS].to_numpy().argmax(axis=1) + 1
year = 2016 + full[["Y2016", "Y2017", "Y2018", "Y2019"]].to_numpy().argmax(axis=1)
ok = (real_wd == dates.day_of_week) & (month == dates.month) & (year == dates.year)
print(f"All16-19: ngày dựng lại khớp thứ (đã sửa lệch) + tháng + năm ở {ok.sum()}/{len(ok)} dòng")
full.insert(0, "date", dates)

# Các file All* có chồng lấn nhau: phần trùng có giống hệt nhau không?
section("3. Các file All* có nhất quán với nhau không")
core = ["MaxTemp", "MinTemp", "rainy", "D1", "D2"]
for name, start in [("All17-19_feature+demand.csv", "2017-01-01"),
                    ("All18-19_feature+demand.csv", "2018-01-01"),
                    ("All2019_feature+demand.csv", "2019-01-01")]:
    part = files[name][core].reset_index(drop=True)
    ref = full[full.date >= start][core].reset_index(drop=True)
    same = (part.to_numpy() == ref.to_numpy()).all(axis=1)
    print(f"{name}: {len(part)} dòng, giống All16-19 ở {same.sum()}/{len(same)} dòng")

# ---------------------------------------------------------------- 4. File Train/Test
section("4. Các file Year*Train / Year*Test: cột thêm và cách chia train/test")
y1619 = files["Year16-19Train_feature+demand.csv"]
extra = y1619.iloc[:, 26:31]
print("Year16-19 có 33 cột = 26 cột đặc trưng như All16-19 + 5 cột thêm + D1 + D2.")
print("Tổ hợp (tháng → 4 cột thêm thứ 27–30):")
m_train = y1619.iloc[:, 10:22].to_numpy().argmax(axis=1) + 1
print(pd.crosstab(m_train, extra.iloc[:, :4].to_numpy().argmax(axis=1),
                  rownames=["tháng"], colnames=["cột one-hot thêm"]).to_string())
avg = (y1619.iloc[:, 7] + y1619.iloc[:, 8]) / 2
print("Cột thứ 31 = (MaxTemp + MinTemp)/2 ở",
      int(np.isclose(avg, y1619.iloc[:, 30]).sum()), "/", len(y1619), "dòng")

# Ghép từng dòng train/test về ngày thật bằng (thứ, tháng, năm, thời tiết, D1, D2)
def keys(df: pd.DataFrame, years: list[int]) -> list[tuple]:
    wd = df.iloc[:, 0:7].to_numpy().argmax(axis=1)
    weather = df.iloc[:, 7:10].to_numpy()
    mon = df.iloc[:, 10:22].to_numpy().argmax(axis=1)
    if len(years) > 1:
        yr = np.array(years)[df.iloc[:, 22:22 + len(years)].to_numpy().argmax(axis=1)]
    else:
        yr = np.full(len(df), years[0])
    d1, d2 = df.iloc[:, -2].to_numpy(), df.iloc[:, -1].to_numpy()
    return [tuple([int(a), *map(float, w), int(m), int(y), float(x1), float(x2)])
            for a, w, m, y, x1, x2 in zip(wd, weather, mon, yr, d1, d2)]


pool = defaultdict(list)
for i, k in enumerate(keys(full.drop(columns="date"), [2016, 2017, 2018, 2019])):
    pool[k].append(full.date.iloc[i])

for tag, years in [("16-19", [2016, 2017, 2018, 2019]), ("17-19", [2017, 2018, 2019]),
                   ("18-19", [2018, 2019]), ("2019", [2019])]:
    used = defaultdict(int)
    out = {}
    for part in ["Train", "Test"]:
        df = files[f"Year{tag}{part}_feature+demand.csv"]
        found = []
        for k in keys(df, years):
            cand = pool.get(k, [])
            j = used[k]
            found.append(cand[j] if j < len(cand) else pd.NaT)
            used[k] += 1
        out[part] = pd.DatetimeIndex(found)
    tr, te = out["Train"], out["Test"]
    n_all = int(((full.date.dt.year >= years[0]) & (full.date.dt.year <= years[-1])).sum())
    by_year = te.year.value_counts().sort_index().to_dict()
    print(f"\nYear{tag}: train {len(tr)} + test {len(te)} = {len(tr) + len(te)} / {n_all} ngày; "
          f"ghép được {tr.notna().sum() + te.notna().sum()} dòng; trùng nhau: {len(tr.intersection(te))}")
    print(f"  test: {te.min().date()} → {te.max().date()}, theo năm {by_year}, "
          f"có mặt ở {te.to_period('M').nunique()} tháng khác nhau; "
          f"tỷ lệ test = {len(te) / (len(tr) + len(te)):.1%}; "
          f"test theo thứ tự thời gian: {te.is_monotonic_increasing}")
    gap = pd.Series(1, index=te).reindex(pd.date_range(te.min(), te.max()), fill_value=0)
    print(f"  ngày test liền kề một ngày train ở cả hai phía: "
          f"{int(((gap == 1) & (gap.shift(1) == 0) & (gap.shift(-1) == 0)).sum())} / {len(te)}")

# ---------------------------------------------------------------- 5. Thống kê nhu cầu
section("5. Thống kê nhu cầu (đơn vị tiểu cầu/ngày)")
full["total"] = full.D1 + full.D2
full["weekday"] = full.date.dt.day_of_week
for col, label in [("D1", "D1 cấp cứu"), ("D2", "D2 thường"), ("total", "Tổng")]:
    s = full[col]
    q = s.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    print(f"{label:12s} TB {s.mean():6.2f}  SD {s.std():6.2f}  min {s.min():4.0f}  max {s.max():4.0f}  "
          f"P5/25/50/75/95 = {'/'.join(f'{v:.0f}' for v in q)}  "
          f"var/mean {s.var() / s.mean():5.2f}  CV {s.std() / s.mean():.2f}  ngày = 0: {(s == 0).mean():.1%}")
print(f"D1 chiếm {full.D1.sum() / full.total.sum():.2%} tổng nhu cầu")
print("Phân bố D1 (số ngày):", full.D1.value_counts().sort_index().to_dict())

section("5a. Theo năm")
print(full.groupby(full.date.dt.year)[["D1", "D2", "total"]].agg(["mean", "std"]).round(2).to_string())

section("5b. Theo thứ thật trong tuần (đã sửa lệch tên cột)")
g = full.groupby("weekday")[["D1", "D2", "total"]].mean().round(2)
g.index = VI_WD
print(g.to_string())

section("5c. Theo tháng")
print(full.groupby(full.date.dt.month)[["D1", "D2", "total"]].mean().round(2).T.to_string())

section("5d. Tự tương quan (ACF) của tổng nhu cầu")
s = full.set_index("date").total.asfreq("D")
for lag in [1, 2, 7, 14, 28, 364]:
    print(f"lag {lag:3d}: {s.autocorr(lag):.3f}")
# Trừ trung bình từng năm để xem phần nào của ACF chỉ do xu hướng tăng qua các năm
r = (s - s.groupby(s.index.year).transform("mean"))
print("sau khi trừ TB từng năm:", {lag: round(float(r.autocorr(lag)), 3) for lag in [1, 7, 364]})

section("5e. Thời tiết")
print(full[["MaxTemp", "MinTemp"]].describe().round(1).T.to_string())
print(f"Ngày mưa: {full.rainy.mean():.1%}")
for col in ["MaxTemp", "MinTemp", "rainy"]:
    print(f"tương quan {col} với tổng: {full[col].corr(full.total):.3f}; "
          f"với tổng sau khi trừ TB theo thứ: "
          f"{full[col].corr(full.total - full.groupby('weekday').total.transform('mean')):.3f}")
print(f"Nhu cầu TB ngày mưa {full[full.rainy == 1].total.mean():.1f} vs ngày khô {full[full.rainy == 0].total.mean():.1f}")

section("5f. Ngày lễ dài ở Trung Quốc (configs/holidays_cn.yaml)")
hol = yaml.safe_load(HOLIDAYS.read_text())["holidays"]
for h in hol:
    mask = (full.date >= h["start"]) & (full.date <= h["end"])
    same_wd = full[(full.date.dt.year == pd.Timestamp(h["start"]).year) & ~mask]
    ref = same_wd[same_wd.weekday.isin(full[mask].weekday)].total.mean()
    print(f"{h['name']:16s} {h['start']} → {h['end']}: TB {full[mask].total.mean():5.1f} "
          f"(cùng năm, ngày thường cùng thứ: {ref:5.1f})")

print("\n7 ngày ngay trước Tết (có tăng vọt do chuẩn bị nghỉ dài không?):")
yearly = full.set_index("date")
for h in hol:
    if h["name"] != "spring_festival":
        continue
    start = pd.Timestamp(h["start"])
    pre = yearly.loc[start - pd.Timedelta(days=7): start - pd.Timedelta(days=1), "total"]
    same_year = yearly[yearly.index.year == start.year]
    ref = np.mean([same_year[same_year.weekday == w].total.mean() for w in pre.index.day_of_week])
    print(f"  trước {start.date()}: TB {pre.mean():5.1f}, cao nhất {pre.max():.0f} ({pre.idxmax().date()}); "
          f"TB cả năm theo cùng thứ: {ref:5.1f}")

section("5g. Những ngày nhu cầu thấp nhất / cao nhất")
print(full.nsmallest(8, "total")[["date", "D1", "D2", "total"]].to_string(index=False))
print(full.nlargest(8, "total")[["date", "D1", "D2", "total"]].to_string(index=False))
