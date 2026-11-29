"""Biểu đồ v2: chi phí đặt hàng theo từng cách đặt (năm 2019) và độ nhạy theo phân vị (năm 2018).

Chạy sau pipeline v2:  .venv/bin/python notebooks/03_plot_v2_ordering.py
Lưu docs/figures/zenodo_v2_ordering.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import yaml

REPORT = Path("reports/zenodo-platelet-v2")
OUT = Path("docs/figures/zenodo_v2_ordering.png")
INK, MUTED, GRID, BAR, HIGHLIGHT, SURFACE = "#1B1F2A", "#5B6170", "#E4E1DC", "#9DB0D8", "#2F5BB7", "#FBFAF7"

LABELS = {
    "gradient_boosting_q_val": "GB phân vị (chọn trên 2018)",
    "gradient_boosting_q": "GB phân vị 0,71 (lý thuyết)",
    "moving_average_7_q": "TB 7 ngày + dự phòng 0,71",
    "moving_average_7": "TB 7 ngày (điểm)",
    "gradient_boosting": "GB (điểm)",
    "naive": "Naive (điểm)",
    "seasonal_naive": "Cùng thứ tuần trước (điểm)",
}

m = pd.read_csv(REPORT / "metrics.csv").dropna(subset=["cost_per_day"]).sort_values("cost_per_day")
sens = pd.read_csv(REPORT / "ordering_sensitivity.csv")
cfg = yaml.safe_load(Path("configs/zenodo_v2.yaml").read_text(encoding="utf-8"))["cost"]
q_star = cfg["shortage_regular"] / (cfg["shortage_regular"] + cfg["excess"])

plt.rcParams.update({"font.size": 11})
fig, (a, b) = plt.subplots(1, 2, figsize=(15, 4.8), gridspec_kw={"width_ratios": [1.4, 1]}, facecolor=SURFACE)
for ax in (a, b):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)

labels = [LABELS.get(n, n) for n in m["model"]][::-1]
values = m["cost_per_day"].to_numpy()[::-1]
colors = [HIGHLIGHT if i == len(values) - 1 else BAR for i in range(len(values))]
a.barh(labels, values, color=colors, height=0.6)
for i, v in enumerate(values):
    a.text(v + 60, i, f"{v:,.0f}".replace(",", "."), va="center", color=INK, fontsize=10)
a.set_title("Chi phí đặt hàng trung bình mỗi ngày, năm 2019 (thấp hơn là tốt hơn)", loc="left", color=INK, fontsize=12)
a.grid(axis="x", color=GRID, linewidth=0.8)
a.set_axisbelow(True)
a.set_xlim(0, values.max() * 1.15)

b.plot(sens["quantile"], sens["cost_per_day"], color=HIGHLIGHT, linewidth=2, marker="o", markersize=6)
b.axvline(q_star, color=MUTED, linestyle="--", linewidth=1)
b.text(q_star - 0.005, sens["cost_per_day"].max(), f"critical ratio\n{q_star:.2f}", ha="right", va="top", color=MUTED, fontsize=10)
best = sens.loc[sens["cost_per_day"].idxmin()]
b.annotate(f"rẻ nhất: {best['quantile']:.2f}", xy=(best["quantile"], best["cost_per_day"]),
           xytext=(best["quantile"], best["cost_per_day"] + 250), ha="center", color=INK, fontsize=10,
           arrowprops={"arrowstyle": "-", "color": MUTED})
b.set_title("Độ nhạy theo phân vị đặt hàng, năm validation 2018", loc="left", color=INK, fontsize=12)
b.set_xlabel("phân vị q của model gradient boosting", color=MUTED)
b.set_ylabel("chi phí / ngày", color=MUTED)
b.grid(axis="y", color=GRID, linewidth=0.8)
b.set_axisbelow(True)

fig.text(0.01, 0.01, "Chi phí theo bài báo gốc: thiếu cấp cứu 1000, thiếu thường 500, dư 200 mỗi đơn vị. "
         "Dữ liệu Zenodo 10.5281/zenodo.14651033.", fontsize=9, color=MUTED)
fig.tight_layout(rect=(0, 0.04, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print("Đã lưu", OUT)
