"""Biểu đồ v3: hệ thống vận hành trong năm 2019, kịch bản nhu cầu tăng 40% từ 01/07 (giả lập).

Chạy sau 2 lần mô phỏng:  .venv/bin/python notebooks/04_plot_ops.py
Lưu docs/figures/ops_demand_shift_2019.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

BASE = Path("reports/ops-zenodo")
OUT = Path("docs/figures/ops_demand_shift_2019.png")
INK, MUTED, GRID, ACTUAL, ORDER, ALERT, PROMOTE, SURFACE = ("#1B1F2A", "#5B6170", "#E4E1DC", "#9AA0AA",
                                                            "#2F5BB7", "#C2410C", "#15803D", "#FBFAF7")

mon = pd.read_csv(BASE / "demand_shift/monitoring.csv", parse_dates=["date"]).set_index("date")
ev = pd.read_csv(BASE / "demand_shift/model_events.csv", parse_dates=["date"])
al = pd.read_csv(BASE / "demand_shift/alerts.csv", parse_dates=["date"])
normal = pd.read_csv(BASE / "normal/monitoring.csv", parse_dates=["date"]).set_index("date")

fig, (a, b) = plt.subplots(2, 1, figsize=(14, 7.5), sharex=True, facecolor=SURFACE,
                           gridspec_kw={"height_ratios": [1.3, 1]})
for ax in (a, b):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.axvspan(pd.Timestamp("2019-07-01"), mon.index.max(), color="#F3EFE8", zorder=0)

a.plot(mon.index, mon["actual"], color=ACTUAL, linewidth=1.3, label="Nhu cầu thực tế (từ 01/07 tăng 40%, giả lập)")
a.plot(mon.index, mon["order_qty"], color=ORDER, linewidth=1.8, label="Lượng đặt của model đang dùng (champion)")
for d in ev.loc[ev["event"] == "promote", "date"].iloc[1:]:
    a.axvline(d, color=PROMOTE, linewidth=1.5)
a.set_title("Hệ thống tự phát hiện nhu cầu thay đổi và thay model (kịch bản demand_shift)", loc="left", color=INK, fontsize=12)
a.set_ylabel("đơn vị/ngày", color=MUTED)
a.legend(frameon=False, loc="upper left", labelcolor=INK)
a.text(pd.Timestamp("2019-07-03"), a.get_ylim()[1] * 0.97, "nhu cầu tăng 40%", color=MUTED, va="top", fontsize=10)

b.plot(normal.index, normal["rolling_cost_per_day"], color=ACTUAL, linewidth=1.5, label="Kịch bản bình thường")
b.plot(mon.index, mon["rolling_cost_per_day"], color=ORDER, linewidth=2, label="Kịch bản nhu cầu tăng 40%")
crit = al[al["level"] == "CRITICAL"]
b.scatter(crit["date"], [b.get_ylim()[0] if False else 0] * len(crit), marker="|", s=200, color=ALERT, label="Cảnh báo CRITICAL", zorder=3)
for d in ev.loc[ev["event"] == "promote", "date"].iloc[1:]:
    b.axvline(d, color=PROMOTE, linewidth=1.5)
b.plot([], [], color=PROMOTE, linewidth=1.5, label="Đổi sang model mới (promote)")
b.set_title("Chi phí đặt hàng trung bình 28 ngày", loc="left", color=INK, fontsize=12)
b.set_ylabel("chi phí / ngày", color=MUTED)
b.set_ylim(bottom=0)
b.legend(frameon=False, loc="upper left", labelcolor=INK, ncols=2)

fig.text(0.01, 0.01, "Dữ liệu Zenodo 10.5281/zenodo.14651033; kịch bản tăng 40% là giả lập để kiểm tra hệ thống. "
         "Nền màu: giai đoạn sau khi nhu cầu thay đổi.", fontsize=9, color=MUTED)
fig.tight_layout(rect=(0, 0.03, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print("Đã lưu", OUT)
