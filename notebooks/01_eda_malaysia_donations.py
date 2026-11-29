"""EDA nhanh dữ liệu hiến máu Malaysia (Bộ Y tế Malaysia, CC BY 4.0).

Nguồn: https://data.moh.gov.my/data-catalogue/blood_donations
Tải dữ liệu về data/external/malaysia/ (không commit), rồi chạy từ thư mục gốc repo:
    curl -L -o data/external/malaysia/blood_donations.csv https://storage.data.gov.my/healthcare/blood_donations.csv
    .venv/bin/python notebooks/01_eda_malaysia_donations.py
Kết quả: in thống kê ra màn hình và lưu biểu đồ vào docs/figures/malaysia_donations_overview.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

DATA = Path("data/external/malaysia/blood_donations.csv")
OUT = Path("docs/figures/malaysia_donations_overview.png")

INK, MUTED, GRID, SERIES, SURFACE = "#1B1F2A", "#5B6170", "#E4E1DC", "#2F5BB7", "#FBFAF7"

df = pd.read_csv(DATA, parse_dates=["date"])
total = df[df.blood_type == "all"].set_index("date")["donations"].asfreq("D")
groups = df[df.blood_type != "all"].groupby("blood_type")["donations"].sum()

print(f"Khoảng thời gian: {total.index.min().date()} → {total.index.max().date()} ({len(total)} ngày)")
print(f"Trung bình {total.mean():.0f} lượt/ngày, ngày thấp nhất {total.min()}, cao nhất {total.max()}")
print("Ngày bằng 0:", [d.date().isoformat() for d in total[total == 0].index])

plt.rcParams.update({"font.size": 11, "axes.edgecolor": GRID, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlecolor": INK})
fig, axes = plt.subplots(1, 3, figsize=(15, 4.2), gridspec_kw={"width_ratios": [2.2, 1, 1]},
                         facecolor=SURFACE)
for ax in axes:
    ax.set_facecolor(SURFACE)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)

# 1. Xu hướng: trung bình theo tháng
monthly = total.resample("MS").mean()
axes[0].plot(monthly.index, monthly.values, color=SERIES, linewidth=2)
axes[0].set_title("Lượt hiến máu trung bình mỗi ngày, theo tháng", loc="left", fontsize=12)
covid = monthly["2020-03":"2020-05"].idxmin()
axes[0].annotate("COVID-19\n(3–5/2020)", xy=(covid, monthly[covid]), xytext=(covid, monthly[covid] - 380),
                 ha="center", fontsize=10, color=MUTED, arrowprops={"arrowstyle": "-", "color": MUTED})
axes[0].set_ylim(0, monthly.max() * 1.1)

# 2. Mùa vụ trong tuần
labels = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
by_dow = total.groupby(total.index.day_of_week).mean()
axes[1].bar(labels, by_dow.values, color=SERIES, width=0.6)
axes[1].set_title("Trung bình theo thứ trong tuần", loc="left", fontsize=12)

# 3. Tỷ lệ theo nhóm máu
share = (groups / groups.sum() * 100).reindex(["o", "b", "a", "ab"])
axes[2].bar([g.upper() for g in share.index], share.values, color=SERIES, width=0.6)
for i, v in enumerate(share.values):
    axes[2].text(i, v + 1, f"{v:.0f}%", ha="center", color=INK, fontsize=10)
axes[2].set_title("Tỷ lệ theo nhóm máu (2006–2026)", loc="left", fontsize=12)
axes[2].set_ylim(0, share.max() * 1.2)

fig.text(0.01, 0.01, "Nguồn: Bộ Y tế Malaysia, data.moh.gov.my (CC BY 4.0). Số lượt hiến máu, không phải số máu sử dụng.",
         fontsize=9, color=MUTED)
fig.tight_layout(rect=(0, 0.04, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print("Đã lưu", OUT)
