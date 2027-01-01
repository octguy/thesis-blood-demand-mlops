"""Numbers and the figure of chapter 7 from the public tables of tools/compare_levels.py, tools/judge_decisions.py and tools/run_false_alarms.py.

    python tools/level_tables.py

Every number of these runs in the thesis is a macro \\so{muc/...} made here, so that text and tables cannot differ from the results."""

from __future__ import annotations

from pathlib import Path

import matplotlib as mpl
import pandas as pd

mpl.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "reports/thesis_study/config_driven", ROOT / "report/generated"
SERIES = {"cta_bus": "bus", "cta_rail": "tau", "gb_power": "dien"}
WAYS = {"same weekdays": "thu", "chosen every year": "nam", "chosen every quarter": "quy", "4 same weekdays": "tuan"}
BLUE, ORANGE, GREY, GREEN = "#006CA6", "#BA4D00", "#8894A0", "#2E7D4F"


def number(value, digits: int) -> str:
    text = f"{float(value):.{digits}f}"
    return text.replace("-", "") if float(text) == 0 else text


def holm(p) -> str:
    return "<0.001" if p < 0.001 else number(p, 3)


def collect() -> dict[str, str]:
    read = lambda name: pd.read_csv(DATA / f"{name}.csv")  # noqa: E731
    out = {}
    for r in read("levels_main").itertuples():
        key = f"tc/{r.days}/{r.new}-{WAYS.get(r.old, r.old)}"
        out |= {f"{key}/{k}": number(getattr(r, k), 3) for k in ("gain", "low", "high")} | {f"{key}/kem": number(-r.gain, 3), f"{key}/kem-low": number(-r.high, 3), f"{key}/kem-high": number(-r.low, 3), f"{key}/holm": holm(r.p_holm)}
    scores = read("levels_scores")
    for r in scores.itertuples():
        out |= {f"tc/{r.part}/{WAYS.get(r.way, r.way)}/{r.days}/{k}": v for k, v in (("pinball", number(r.pinball, 3)), ("phu", number(100 * r.inside, 1)), ("rong", number(r.width, 1)), ("mae", number(r.abs_error, 1)))}
    s1 = scores[(scores.way == "S1") & (scores.days == 30)]
    worse = read("levels_main").query("days == 30 and new == 'C' and old == 'S1'")["gain"].item()
    out["tc/30/C-S1/phan-tram"] = number(-100 * worse / ((s1.pinball * s1.periods).sum() / s1.periods.sum()), 0)
    for r in read("levels_coverage").itertuples():
        out |= {f"tc/phu/{r.run}/{k}": number(100 * v, 1) for k, v in (("gan", r.closer_by), ("low", r.low), ("high", r.high))}
    for r in read("changed_main").itertuples():
        key = f"{SERIES[r.series]}/C-{WAYS.get(r.old, r.old)}"
        out |= {f"{key}/{k}": number(getattr(r, k), 2) for k in ("gain", "low", "high")} | {f"{key}/kem": number(-r.gain, 2), f"{key}/kem-low": number(-r.high, 2), f"{key}/kem-high": number(-r.low, 2), f"{key}/holm": holm(r.p_holm)}
    changed = read("changed_scores")
    for r in changed.itertuples():
        name, part = r.part.split(" ")
        out[f"{SERIES[name]}/{part}/{WAYS.get(r.way, r.way)}/{r.days}/pinball"] = number(r.pinball, 2)
        if pd.notna(r.inside):
            out[f"{SERIES[name]}/{part}/{WAYS.get(r.way, r.way)}/{r.days}/phu"] = number(100 * r.inside, 1)
    whole = changed[changed.part.str.endswith("2018-2022") & (changed.days == 1)].assign(name=lambda t: t.part.str.split(" ").str[0]).set_index(["name", "way"]).pinball
    for name, short in SERIES.items():
        out[f"{short}/C-B/phan-tram"] = number(100 * (1 - whole[name, "C"] / whole[name, "B"]), 0)
    for r in read("changed_first_weeks").itertuples():
        days = r[4]
        out[f"{SERIES[r.series]}/{WAYS.get(r.way, r.way)}/hoi-phuc"] = "chưa" if pd.isna(days) else number(days, 0)
        if pd.notna(r[3]):
            out[f"{SERIES[r.series]}/{WAYS.get(r.way, r.way)}/phu-dau"] = number(100 * r[3], 0)
    speed = read("changed_adaptation").set_index(["series", "level"])
    for name, short in SERIES.items():
        for column, key in (("first action by a signal", "tin-hieu"), ("model replaced", "thay")):
            value = speed.loc[(name, "C"), column]
            out[f"{short}/{key}"] = "không" if pd.isna(value) else number(value, 0)
    for table, short in (("decisions_platelets", "tc"), ("decisions_changed", None)):
        d = read(table)
        d["group"] = short or d.run.str.rsplit("-", n=1).str[0].map(SERIES)
        d["level"] = d.run.str.rsplit("-", n=1).str[1]
        for group, g in [*d.groupby("group"), *((("duong", d[d.group.isin(["bus", "tau"])]),) if short is None else ())]:
            for level, x in (("BC", g), ("C", g[g.level == "C"])):
                out |= {f"{group}/quyet-dinh/{level}/dung": str(int(x.chosen_was_better.sum())), f"{group}/quyet-dinh/{level}/tong": str(len(x))}
            new = g[(g.kind == "model replaced") & (g.level == "C")]
            out |= {f"{group}/thay-dung": str(int(new.chosen_was_better.sum())), f"{group}/thay-tong": str(len(new))}
    for table in ("levels_workload", "changed_workload"):
        for r in read(table).to_dict("records"):
            name, level = r["run"].rsplit("-", 1)
            key = f"viec/{SERIES.get(name, name)}/{level}"
            out |= {f"{key}/mo": number(100 * r["nights with an open alert"], 0), f"{key}/hoi": number(r["asked"] * r["nights"] / 365, 0), f"{key}/doi": number(r["models changed by itself"], 1)}
    f = read("false_alarms")
    acted, swapped = f[[c for c in f if c.startswith("signal ")]].sum(axis=1), f[["promote", "week promote", "month promote"]]
    out |= {"nham/nam": str(len(f)), "nham/tin-hieu": number(acted.mean(), 1), "nham/nam-co-tin-hieu": str(int((acted > 0).sum())), "nham/nam-thay": str(int((swapped.sum(axis=1) > 0).sum())), "nham/thay": number(swapped.sum(axis=1).mean(), 1),
            "nham/thay-ngay-mai": number(f["promote"].mean(), 1), "nham/thu": str(int(f["proposal"].sum())), "nham/thay-tong": str(int(f["promote"].sum())), "nham/phu": number(100 * f["coverage"].mean(), 1), "nham/tong-tin-hieu": str(int(acted.sum()))}
    return out | memory()


def memory() -> dict[str, str]:
    """The exploratory runs on how much history to learn from (tools/compare_memories.py), tomorrow only."""
    home, out = ROOT / "reports/thesis_study/exploratory/memory", {}
    ways = {"whole history": "tat-ca", "365 days": "365", "chosen once": "mot-lan", "chosen at every step": "moi-buoc"}
    for r in pd.read_csv(home / "memory_scores.csv").query("days == 1").itertuples():
        out[f"nho/{SERIES.get(r.series, 'tc')}/{'ca' if r.series == 'platelets' else r.part}/{ways[r.way]}"] = number(r.pinball, 2)
    for r in pd.read_csv(home / "memory_adaptation.csv").to_dict("records"):
        out[f"nho/{SERIES[r['series']]}/hoi-phuc/{ways[r['way']]}"] = number(r["days until as good as before"], 0)
    for r in pd.read_csv(home / "memory_signals.csv").itertuples():
        key = f"nho/{SERIES[r.series]}/{r.part}/{r.new[0]}-{ways[r.new[2:]]}-{r.old[0]}-{ways[r.old[2:]]}"
        out |= {f"{key}/{k}": number(getattr(r, k), 2) for k in ("gain", "low", "high")} | {f"nho/{SERIES[r.series]}/{r.part}/{r.new[0]}-{ways[r.new[2:]]}": number(r.new_pinball, 2), f"nho/{SERIES[r.series]}/{r.part}/{r.old[0]}-{ways[r.old[2:]]}": number(r.old_pinball, 2)}
    f = pd.read_csv(home / "false_alarms_chosen.csv")
    changed, swapped = f[["memory changed", "week memory changed", "month memory changed"]].sum(axis=1), f[["promote", "week promote", "month promote"]].sum(axis=1)
    return out | {"nho/nham/doi": number(changed.mean(), 1), "nho/nham/nam-doi": str(int((changed > 0).sum())), "nho/nham/thay": number(swapped.mean(), 1), "nho/nham/nam-thay": str(int((swapped > 0).sum()))}


def figure() -> None:
    """The year 2020 on the two transport series: what each way was wrong by, week by week, and what level C did when."""
    w = pd.read_csv(DATA / "changed_weeks_2020.csv", parse_dates=["week_until"])
    mpl.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(3, 1, figsize=(6.6, 6.4), sharex=True, height_ratios=(1, 1.7, 1.7), layout="constrained")
    for name, label, style in (("cta_bus", "Xe buýt", "-"), ("cta_rail", "Tàu", "--")):
        g = w[w.series == name]
        axes[0].plot(g.week_until, g.demand, color="black", ls=style, lw=1.4, label=label)
    axes[0].set(ylabel="Nhu cầu\n(% mức 2013–2016)", ylim=(0, None))
    axes[0].legend(frameon=False, ncols=2, loc="upper right")
    for ax, name, title in ((axes[1], "cta_bus", "Xe buýt"), (axes[2], "cta_rail", "Tàu")):
        g = w[w.series == name]
        for way, colour, width, label in (("S1", GREY, 1.4, "S1: mô hình cố định"), ("B", ORANGE, 1.4, "B: chỉ cập nhật theo lịch"), ("C", BLUE, 2.4, "C: tự phát hiện và thay"), ("4 same weekdays", GREEN, 1.4, "Trung bình bốn tuần cùng thứ")):
            ax.plot(g.week_until, g[way], color=colour, lw=width, label=label)
        ax.set(ylabel="Pinball (%)", ylim=(0, None))
        ax.set_title(title, loc="left", fontsize=9, fontweight="bold")
    for ax in axes[1:]:
        for day, text in (("2020-03-21", "cập nhật\ntheo lịch"), ("2020-05-04", "tín hiệu\nđầu tiên"), ("2020-06-29", "thay\nmô hình")):
            ax.axvline(pd.Timestamp(day), color="black", lw=0.7, ls=":")
            if ax is axes[1]:
                ax.annotate(text, (pd.Timestamp(day), 1.0), xycoords=("data", "axes fraction"), xytext=(3, -2), textcoords="offset points", va="top", fontsize=7.5)
    axes[1].legend(frameon=False, fontsize=7.5, loc="upper right")
    axes[2].xaxis.set_major_locator(mpl.dates.MonthLocator())
    axes[2].xaxis.set_major_formatter(lambda x, _: f"T{mpl.dates.num2date(x).month}")
    fig.savefig(OUT / "muc-2020.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def main() -> None:
    lines = ["% Sinh bởi tools/level_tables.py từ reports/thesis_study/config_driven/*.csv."]
    lines += [rf"\expandafter\def\csname so@muc/{k}\endcsname{{{'$' + v + '$' if v.startswith('<') else v}}}" for k, v in sorted(collect().items())]
    (OUT / "muc-so-lieu.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    figure()
    print(len(lines) - 1, "numbers")


if __name__ == "__main__":
    main()
