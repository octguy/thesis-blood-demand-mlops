"""Biểu đồ tổng quan dữ liệu yếu tố bên ngoài TP.HCM.

Chạy sau `bloodcast.external.run --step all`:  .venv/bin/python notebooks/05_plot_external_factors.py
Lưu docs/figures/external_factors_hcmc.png
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

R = Path("reports/external-factors-hcmc")
OUT = Path("docs/figures/external_factors_hcmc.png")
INK, MUTED, GRID, MAIN, SOFT, SHADE, SURFACE = "#1B1F2A", "#5B6170", "#E4E1DC", "#2F5BB7", "#9DB0D8", "#F1E3D3", "#FBFAF7"

dengue = pd.read_csv(R / "dengue_hcmc_weekly_full.csv", parse_dates=["week_start"])
news = pd.read_csv(R / "news_topic_daily.csv", parse_dates=["date"]).set_index("date").resample("MS").sum()
covid = pd.read_csv(R / "covid_hcmc_restrictions_daily.csv", parse_dates=["date"])


def style(ax, title):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", color=INK, fontsize=11)


fig = plt.figure(figsize=(14, 9), facecolor=SURFACE)
gs = fig.add_gridspec(3, 2, height_ratios=[1.2, 1, 1])
ax0 = fig.add_subplot(gs[0, :])
style(ax0, "Sốt xuất huyết TP.HCM: số ca mỗi tuần trích từ báo (chấm: quan sát; vạch: nội suy từ số cộng dồn)")
interp = dengue[dengue["source"] == "interpolated"]
obs = dengue[dengue["source"] == "observed"]
ax0.vlines(interp["week_start"], 0, interp["interpolated"], color=SOFT, linewidth=2, label="Nội suy từ số cộng dồn")
ax0.scatter(obs["week_start"], obs["observed"], color=MAIN, s=14, zorder=3, label="Quan sát trực tiếp")
ax0.set_ylim(bottom=0)
ax0.legend(frameon=False, loc="upper left", fontsize=9, labelcolor=INK)

panels = [("news_dengue", "Bài về sốt xuất huyết / tháng"), ("news_covid", "Bài về COVID-19 / tháng"),
          ("news_traffic_accident", "Bài về tai nạn giao thông / tháng"), ("news_blood_supply", "Bài về hiến máu, thiếu máu / tháng")]
for i, (col, title) in enumerate(panels):
    ax = fig.add_subplot(gs[1 + i // 2, i % 2])
    style(ax, title + " (Tuổi Trẻ + Thanh Niên)")
    if col == "news_covid":
        for _, g in covid[covid["covid_restriction_level"] >= 3].groupby((covid["covid_restriction_level"] < 3).cumsum()):
            ax.axvspan(g["date"].min(), g["date"].max(), color=SHADE, zorder=0)
        ax.text(0.99, 0.95, "nền cam: giãn cách mức cao ở TP.HCM", transform=ax.transAxes, ha="right", va="top", fontsize=8, color=MUTED)
    ax.plot(news.index, news[col], color=MAIN, linewidth=1.6)
    ax.set_ylim(bottom=0)

fig.text(0.01, 0.005, "Nguồn: sitemap và bài báo Tuổi Trẻ, Thanh Niên (2016–2026); số ca trích theo quy tắc, độ chính xác ước tính ~97% "
         "trên mẫu 30 số. Mốc giãn cách: configs/external/hcmc_events.yaml.", fontsize=8.5, color=MUTED)
fig.tight_layout(rect=(0, 0.02, 1, 1))
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print("Đã lưu", OUT)
