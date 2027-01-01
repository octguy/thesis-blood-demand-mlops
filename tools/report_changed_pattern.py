"""Numbers and the figure of the thesis section on changed patterns, from the stored result tables.

    python tools/report_changed_pattern.py"""

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RESULTS, OUT = ROOT / "reports/thesis_study/exploratory/changed_pattern", ROOT / "report/generated"
BLUE, ORANGE, GREY = "#006CA6", "#BA4D00", "#526476"
SERIES = {"cta_bus": ("xe-buyt", "Xe buýt Chicago"), "cta_rail": ("tau", "Tàu Chicago"), "gb_power": ("dien", "Điện nước Anh")}
WAYS = {"M-year": "m-nam", "M-half-year": "m-nua-nam", "M-react": "m-phan-ung", "S2": "S2", "B": "B", "C": "C", "last week": "tuan-truoc", "4 same weekdays": "bon-tuan", "7-day mean": "tb7",
        "quarterly choice": "quy", "quarterly choice, adjusted": "quy-chinh", "M-year, adjusted": "m-nam-chinh", "C, LightGBM fine-tuned": "C-tinh-chinh"}


def main():
    scores, tests, choices = (pd.read_csv(RESULTS / f"{n}.csv") for n in ("scores", "tests", "choices"))
    n = {}
    for r in scores.itertuples():
        at = f"{SERIES[r.series][0]}/{WAYS[r.way]}" + ("" if r.year == "2018-2022" else f"/{r.year}")
        n |= {f"{at}/pinball": f"{r.pinball:.2f}", f"{at}/mae": f"{r.abs_error:.2f}", f"{at}/phu": f"{100 * r.inside:.1f}"}
    whole = scores[scores["year"] == "2018-2022"].set_index(["series", "way"])["pinball"]
    for r in tests.itertuples():
        at = f"{SERIES[r.series][0]}/{WAYS[r.option]}-{WAYS[r.against]}"
        n |= {f"{at}/giam": f"{r.gain:.2f}", f"{at}/low": f"{r.low_28:.2f}", f"{at}/high": f"{r.high_28:.2f}", f"{at}/phan-tram": f"{100 * r.gain / whole[r.series, r.against]:.0f}"}
        if r.main:
            n[f"{at}/holm"] = "< 0.001" if r.p_holm < 1e-3 else f"{r.p_holm:.3f}" if r.p_holm < 1 else "1"
    for r in choices.itertuples():
        n[f"{SERIES[r.series][0]}/doi"] = r.switches
    n["phep-chinh"] = int(tests["main"].sum())
    n["ro"] = int(tests["clear"].sum())
    (OUT / "qd-so-lieu.tex").write_text("% Sinh bởi tools/report_changed_pattern.py, không sửa tay.\n" + "".join(f"\\expandafter\\def\\csname so@qd/{k}\\endcsname{{{str(v).replace('-0.00', '0.00') if str(v) == '-0.00' else v}}}\n" for k, v in n.items()))

    mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GREY, "axes.grid": True, "grid.color": "#E3E8EC", "axes.axisbelow": True})
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 3.5), sharey=True, layout="constrained")
    years = [str(y) for y in range(2018, 2023)]
    for ax, (k, (_, name)) in zip(axes, SERIES.items(), strict=True):
        for way, color, mark, label in (("M-react", ORANGE, "s", "Thủ công, có phản ứng"), ("quarterly choice, adjusted", GREY, "^", "Chọn lại mỗi quý, chỉnh khoảng mỗi đêm"), ("C", BLUE, "o", "MLOps đầy đủ (C)")):
            v = scores[(scores["series"] == k) & (scores["way"] == way)].set_index("year")["pinball"].reindex(years)
            ax.plot(years, v, marker=mark, color=color, lw=2.2, ms=6, label=label, ls="--" if way.startswith("quarterly") else "-")
        ax.set(title=name, ylim=(0, None))
    axes[0].set_ylabel("Pinball (% mức nhu cầu)")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside upper center", ncols=3, frameon=False)
    fig.savefig(OUT / "qd-nam.pdf", metadata={"CreationDate": None})


if __name__ == "__main__":
    main()
