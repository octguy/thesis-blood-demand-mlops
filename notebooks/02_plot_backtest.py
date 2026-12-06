"""Vẽ kết quả backtest: nhu cầu tiểu cầu tổng thực tế vs dự báo, năm 2019.

Chạy sau pipeline:  .venv/bin/python notebooks/02_plot_backtest.py
Đọc reports/public-zenodo-daily/predictions.csv, lưu docs/figures/zenodo_backtest_2019.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

PRED = Path("reports/public-zenodo-daily/predictions.csv")
OUT = Path("docs/figures/zenodo_backtest_2019.png")
INK, MUTED, GRID, ACTUAL, MODEL, SURFACE = "#1B1F2A", "#5B6170", "#E4E1DC", "#9AA0AA", "#2F5BB7", "#FBFAF7"

p = pd.read_csv(PRED, parse_dates=["date"])
p = p[p["series"] == "platelet_total"]
actual = p[p["model"] == "naive"].set_index("date")["y_true"]
gb = p[p["model"] == "gradient_boosting"].set_index("date")["y_pred"]

fig, ax = plt.subplots(figsize=(14, 4.2), facecolor=SURFACE)
ax.set_facecolor(SURFACE)
ax.plot(actual.index, actual.values, color=ACTUAL, linewidth=1.5, label="Thực tế")
ax.plot(gb.index, gb.values, color=MODEL, linewidth=2, label="Dự báo gradient boosting (1 ngày tới)")
ax.set_title("Nhu cầu tiểu cầu tổng theo ngày năm 2019: thực tế và dự báo", loc="left", color=INK, fontsize=12)
ax.set_ylabel("đơn vị/ngày", color=MUTED)
ax.grid(axis="y", color=GRID, linewidth=0.8)
ax.set_axisbelow(True)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.tick_params(colors=MUTED, length=0)
ax.legend(frameon=False, loc="upper left", labelcolor=INK)
ax.set_ylim(0, None)
fig.text(0.01, 0.01, "Dữ liệu: Zenodo 10.5281/zenodo.14651033 (CC BY 4.0). Backtest train lại mỗi 30 ngày.", fontsize=9, color=MUTED)
fig.tight_layout(rect=(0, 0.04, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print("Đã lưu", OUT)
