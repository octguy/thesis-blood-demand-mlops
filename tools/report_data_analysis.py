"""Numbers, tables and figures of the data chapter, from the public platelet file alone.

    PYTHONPATH=src:tools python tools/report_data_analysis.py CSV

Everything that explains a choice uses 2016-2018. 2019 stands beside it only for comparison."""

import argparse
import hashlib
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import run_robustness_study as t
import verify_production as v
import yaml
from statsmodels.tsa.stattools import adfuller

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report/generated"
BLUE, ORANGE, GREY = "#006CA6", "#BA4D00", "#526476"
DAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
BREAKS = {"spring_festival": "Tết Nguyên đán", "national_day": "Quốc khánh", "labour_day": "Quốc tế Lao động"}


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    csv = ap.parse_args().csv
    if t.study.file_hash(csv) != t.read(t.OUT / "T5/result.yaml")["data_sha256"]:
        raise SystemExit("Expected the public Zenodo CSV")
    raw = pd.read_csv(csv, encoding="utf-8-sig")
    total = v.load_raw(csv, "2016-01-01", None)["y"].astype(float).sort_index()
    if len(total) != 1460 or total.sum() != raw["D1"].sum() + raw["D2"].sum():
        raise SystemExit("The dates were not rebuilt as expected")
    calendar = pd.date_range("2016-01-01", "2019-12-31")
    y, gap = total.reindex(calendar), calendar.difference(total.index)
    fit, later = y.loc[:"2018"], y.loc["2019"]
    known = y.fillna(y.shift(7))
    level = known.shift(1).rolling(90, min_periods=28).mean()
    low = y[y < level / 5]
    inside, name_of = pd.Series(False, calendar), {}
    for p in yaml.safe_load((ROOT / "configs/holidays_cn.yaml").read_text())["holidays"]:
        inside.loc[p["start"]:p["end"]] = True
        name_of |= dict.fromkeys(pd.date_range(p["start"], p["end"]), p["name"])
    kind = pd.Series(name_of).reindex(calendar)

    n = {"ngay": len(total), "lich": len(calendar), "thieu": f"{gap[0]:%d/%m/%Y}", "D1": f"{100 * raw['D1'].sum() / total.sum():.1f}", "sha": hashlib.sha256(csv.read_bytes()).hexdigest()[:12]}
    groups = {"2016": y.loc["2016"], "2017": y.loc["2017"], "2018": y.loc["2018"], "2016-2018": fit, "2019": later}
    stat = {k: {"n": g.count(), "tb": g.mean(), "sd": g.std(), "min": g.min(), "q1": g.quantile(.25), "tv": g.median(), "q3": g.quantile(.75), "max": g.max()} for k, g in groups.items()}
    for k, s in stat.items():
        n |= {f"{k}/{a}": f"{b:.1f}" if a in ("tb", "sd") else f"{b:g}" for a, b in s.items()}
    for k, g in (("2016-2018", fit), ("2019", later)):
        n |= {f"{k}/tre{lag}": f"{g.corr(g.shift(lag)):.2f}" for lag in (1, 7, 14, 28)}
    adf = adfuller(fit.to_numpy(), maxlag=7, regression="c", autolag=None)
    n |= {"adf/t": f"{adf[0]:.2f}", "adf/n": adf[3], "adf/p": "< 0.001" if adf[1] < 1e-3 else f"{adf[1]:.3f}"}
    dow = fit.groupby(fit.index.day_of_week)
    n |= {"thu/cao": DAYS[dow.mean().idxmax()], "thu/cao/tb": f"{dow.mean().max():.1f}", "thu/thap": DAYS[dow.mean().idxmin()], "thu/thap/tb": f"{dow.mean().min():.1f}"}
    n |= {f"thang/{m}": f"{x:.1f}" for m, x in fit.groupby(fit.index.month).mean().items()}
    n |= {f"thang/2019/{m}": f"{x:.1f}" for m, x in later.groupby(later.index.month).mean().items()}
    out = fit[~inside.loc[fit.index]]
    n |= {"le/ngoai": f"{out.mean():.1f}", "le/ngoai/n": len(out)}
    for key in BREAKS:
        g = fit[kind.loc[fit.index] == key]
        n |= {f"le/{key}": f"{g.mean():.1f}", f"le/{key}/n": len(g)}
    n |= {"thap/n": len(low), "thap/fit": int((low.index < "2019").sum()), "thap/le": int(inside.loc[low.index].sum()), "thap/ngay": ", ".join(f"{d:%d/%m/%Y} ({int(x)})" for d, x in low.items())}
    top = fit.nlargest(3)
    n |= {"cao/ngay": f"{top.index[0]:%d/%m/%Y}", "cao/so": f"{top.iloc[0]:g}"}
    n |= {"muc/dau": f"{level.loc['2016-07-01']:.1f}", "muc/cuoi": f"{level.loc['2019-12-31']:.1f}", "tang/18-19": f"{100 * (later.mean() / y.loc['2018'].mean() - 1):.1f}"}
    (OUT / "dl-so-lieu.tex").write_text("% Sinh bởi tools/report_data_analysis.py, không sửa tay.\n" + "".join(f"\\expandafter\\def\\csname so@dl/{k}\\endcsname{{{x}}}\n" for k, x in n.items()))
    head = "Giai đoạn & Số ngày & Trung bình & Độ lệch chuẩn & Nhỏ nhất & $Q_1$ & Trung vị & $Q_3$ & Lớn nhất\\\\\\midrule\n"
    lines = [f"{k.replace('-', '--')} & {s['n']:,} & {s['tb']:.1f} & {s['sd']:.1f} & {s['min']:g} & {s['q1']:g} & {s['tv']:g} & {s['q3']:g} & {s['max']:g}\\\\".replace(",", "\\,") + ("\\midrule" if k in ("2018", "2016-2018") else "") for k, s in stat.items()]
    (OUT / "dl-thong-ke.tex").write_text("% Sinh bởi tools/report_data_analysis.py, không sửa tay.\n\\begin{tabular}{@{}lrrrrrrrr@{}}\\toprule\n" + head + "\n".join(lines) + "\\bottomrule\n\\end{tabular}\n")

    mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GREY, "axes.grid": True, "grid.color": "#E3E8EC", "axes.axisbelow": True})
    fig, ax = plt.subplots(figsize=(9.6, 3.9), layout="constrained")
    ax.plot(y, color="#8FA3B3", lw=.7, label="Nhu cầu từng ngày")
    ax.plot(level, color=BLUE, lw=2.4, label="Mức nền: trung bình tối đa 90 ngày trước")
    ax.scatter(low.index, low, color=ORANGE, s=30, zorder=3, label="Ngày dưới 1/5 mức nền")
    ax.axvline(gap[0], color=ORANGE, lw=1.2, ls="--")
    ax.annotate("Thiếu số\n01/03/2019", (gap[0], 178), (-8, 0), textcoords="offset points", ha="right", va="center", color=ORANGE)
    for year in (2017, 2018, 2019):
        ax.axvline(pd.Timestamp(f"{year}-01-01"), color=GREY, lw=.8)
    ax.set(ylabel="Túi mỗi ngày", ylim=(0, 215), xlim=(calendar[0], calendar[-1]))
    ax.legend(loc="upper center", ncols=3, frameon=False, bbox_to_anchor=(.5, 1.14))
    save(fig, "dl-chuoi")

    fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 3.8), layout="constrained", gridspec_kw={"width_ratios": [1, 1.15]})
    box = a.boxplot([g.to_numpy() for _, g in dow], tick_labels=["T2", "T3", "T4", "T5", "T6", "T7", "CN"], widths=.6, patch_artist=True, showfliers=False, medianprops={"color": ORANGE, "lw": 2}, whiskerprops={"color": GREY}, capprops={"color": GREY})
    for p in box["boxes"]:
        p.set(facecolor="#CFE3EF", edgecolor=BLUE)
    a.plot(range(1, 8), dow.mean(), "o", color=BLUE, ms=6, label="Trung bình")
    a.set(title="Theo thứ, 2016–2018", ylabel="Túi mỗi ngày")
    a.set_ylim(8, 128)
    a.legend(frameon=False, loc="upper left")
    table = y.groupby([y.index.year, y.index.month]).mean().unstack()
    image = b.imshow(table, cmap="Blues", aspect="auto", vmin=40, vmax=110)
    for i in range(4):
        for j in range(12):
            b.text(j, i, f"{table.iloc[i, j]:.0f}", ha="center", va="center", fontsize=10, color="white" if table.iloc[i, j] > 82 else "#13242F")
    b.set(title="Trung bình theo tháng", xlabel="Tháng", xticks=range(12), xticklabels=range(1, 13), yticks=range(4), yticklabels=table.index)
    b.grid(False)
    fig.colorbar(image, ax=b, label="Túi mỗi ngày", shrink=.85)
    save(fig, "dl-lich")

    fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 3.6), layout="constrained")
    names = ["Ngày thường", *BREAKS.values()]
    values = [out, *(fit[kind.loc[fit.index] == k] for k in BREAKS)]
    rng = np.random.default_rng(0)
    for i, g in enumerate(values):
        a.scatter(i + rng.uniform(-.18, .18, len(g)), g, s=9, color="#8FA3B3", alpha=.45, lw=0)
        a.hlines(g.mean(), i - .3, i + .3, color=ORANGE, lw=3)
        a.text(i + .33, g.mean(), f"{g.mean():.0f}", va="center", color=ORANGE, weight="bold")
    a.set(title="Ngày lễ và ngày thường, 2016–2018", ylabel="Túi mỗi ngày", xticks=range(4), xticklabels=[f"{k.replace('Quốc tế ', 'Quốc tế' + chr(10)).replace('Tết ', 'Tết' + chr(10))}\n({len(g)} ngày)" for k, g in zip(names, values)])
    lags = range(1, 29)
    b.bar(lags, [fit.corr(fit.shift(k)) for k in lags], color=[ORANGE if k % 7 == 0 else BLUE for k in lags], width=.7)
    b.axhline(1.96 / np.sqrt(len(fit)), color=GREY, ls="--", lw=1)
    b.set(title="Tự tương quan theo độ trễ, 2016–2018", xlabel="Độ trễ (ngày)", xticks=[1, 7, 14, 21, 28])
    save(fig, "dl-le-tre")
    print(yaml.safe_dump(n, allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main()
