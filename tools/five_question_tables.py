"""Generate the five exploratory platelet tables and slide figures from public CSVs only.

    PYTHONPATH=src:tools python tools/five_question_tables.py
"""

import json
from pathlib import Path

import matplotlib as mpl
import numpy as np
import pandas as pd

mpl.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports/thesis_study/exploratory"
OUT = ROOT / "report/generated"
BLUE, ORANGE, GREY = "#006CA6", "#BA4D00", "#526476"
NAMES = {"ridge": "Ridge", "lasso": "Lasso", "elasticnet": "Elastic Net", "quantile_regression": "Hồi quy phân vị",
         "hist_gbdt": "HistGBDT", "lightgbm": "LightGBM", "xgboost": "XGBoost"}
HEADER = "% Sinh bởi tools/five_question_tables.py từ CSV tiểu cầu công khai.\n"
LOOKUP = r"\providecommand{\kq}[1]{\ifcsname so@#1\endcsname\csname so@#1\endcsname\else\errmessage{Khong co so lieu #1}\fi}"


def table(q, header, rows):
    assert len(rows) <= 8 and all(len(r) == len(header) for r in rows)
    lines = [HEADER + r"\begin{tabular}{@{}l" + "r" * (len(header) - 1) + r"@{}}\toprule",
             " & ".join(header) + r"\\\midrule", *[" & ".join(r) + r"\\" for r in rows], r"\bottomrule\end{tabular}"]
    (OUT / f"nam-cau-hoi-{q}.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def save(fig, name):
    fig.savefig(OUT / f"nam-cau-hoi-{name}.pdf", metadata={"CreationDate": None})
    plt.close(fig)


def forest(ax, labels, data, color, title, limits=None, values=True):
    y = np.arange(len(labels))
    ax.axvline(0, color=GREY, lw=1.3)
    ax.hlines(y, data.low, data.high, color=color, lw=4)
    ax.scatter(data.estimate, y, color=color, s=130, edgecolor="white", zorder=3)
    for i, value in enumerate(data.estimate if values else []):
        ax.text(1.02, i, f"{value:.3f}".replace("-", "−"), transform=ax.get_yaxis_transform(),
                ha="left", va="center", color=color, weight="bold")
    ax.set(yticks=y, yticklabels=labels, ylim=(len(y) - .45, -.55), xlim=limits, title=title)
    ax.locator_params(axis="x", nbins=5)


def bars(ax, labels, values, colors, title, digits=2, suffix=""):
    bars = ax.bar(labels, values, width=.6, color=colors)
    ax.bar_label(bars, labels=[f"{v:.{digits}f}{suffix}" for v in values], padding=6, weight="bold")
    ax.set(yticks=[], title=title, ylim=(0, max(values) * 1.17))
    ax.axhline(0, color=GREY)


def main():
    OUT.mkdir(exist_ok=True)
    mpl.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "figure.facecolor": "white",
                         "font.size": 17, "axes.titlesize": 19, "axes.titleweight": "bold", "axes.titlepad": 14,
                         "xtick.major.size": 0, "ytick.major.size": 0, "ytick.major.pad": 9, "xtick.major.pad": 10,
                         **{f"axes.spines.{side}": False for side in ("left", "right", "top", "bottom")}})
    updates = DATA / "updates"
    evidence = pd.read_csv(updates / "evidence.csv")
    scores = pd.read_csv(updates / "scores.csv")
    gain = pd.read_csv(updates / "refit_gain.csv").set_index(["way", "model"])
    power = pd.read_csv(updates / "relation_power.csv").sort_values("size")
    calm = power[power["kind"] == "no change, blocks kept"].iloc[0]
    late = power[power["kind"] == "weekday effect changed, any day"].iloc[0]
    power = power[power["kind"].isin(["no change", "weekday effect changed"])]
    checks = pd.read_csv(updates / "relation_checks.csv")
    funnel = pd.read_csv(updates / "funnel.csv").pivot(index="year", columns="step", values="checks")
    lstm = pd.read_csv(DATA / "lstm.csv")
    q1, q2, q3, q4, q5 = [g.set_index("claim") for _, g in evidence.groupby("question")]
    tested = evidence.dropna(subset=["p"]).sort_values("p")
    adjusted = np.maximum.accumulate(tested.p * np.arange(len(tested), 0, -1)).clip(upper=1)
    np.testing.assert_allclose(adjusted, tested.p_holm, atol=len(tested) * 1e-6)
    macros = {}

    def number(key, value, places=0):
        text = f"{value:.{places}f}"
        assert np.isfinite(value) and macros.get(key, text) == text
        macros[key] = text
        return r"\kq{nam/" + key + "}"

    def result(key, row, digits=4):
        est, lo, hi = [number(f"{key}/{k}", getattr(row, k), digits) for k in ("estimate", "low", "high")]
        p = number(key + "/holm", row.p_holm, 4) if pd.notna(row.p_holm) else "--"
        if pd.notna(row.p):
            number(key + "/p", row.p, 6)
            number(key + "/khoi", row.block)
        return [f"${est}$", rf"$[{lo};\,{hi}]$", number(key + "/n", row.n), p]

    number("phep-thu", len(tested))
    tail = [r"Khoảng 95\%", "$n$", "$p$ Holm"]
    # Pool scored days within model, then average models. The tuning year has no full-history row.
    years = scores.loc[scores.option == "full", "year"].unique()
    scored = scores[scores.year.isin(years)]
    points = (scored.assign(total=scored.days * scored.pinball).groupby(["option", "model"])[["total", "days"]].sum())
    pinball = (points.total / points.days).unstack()
    windows = sorted(int(k.split("_")[1]) for k in pinball.index if k.startswith("window_"))
    q1 = q1.loc[[f"learn from everything, against the last {w} days" for w in windows]]
    absolute = pinball.loc[[*(f"window_{w}" for w in windows), "full"]].mean(axis=1)
    np.testing.assert_allclose(absolute.iloc[:-1] - absolute.iloc[-1], q1.estimate, atol=2e-6)
    rows = []
    for w, (_, row), score in zip(windows, q1.iterrows(), absolute.iloc[:-1], strict=True):
        key = f"1/{w}"
        rows.append([number(key + "/ngay", w) + " ngày", number(key + "/pinball", score, 3), *result(key, row)])
    rows.append(["Toàn bộ", number("1/full/pinball", absolute.iloc[-1], 3), "--", "--", number("1/full/n", q1.n.iloc[0]), "--"])
    table(1, ["Lịch sử", "Pinball", "So với toàn bộ", *tail], rows)
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 4), layout="constrained", gridspec_kw={"wspace": .12})
    labels = [f"{w} ngày" for w in windows] + ["Toàn bộ"]
    a.plot(absolute, range(len(absolute)), "o-", color=BLUE, lw=3, ms=12)
    for i, v in enumerate(absolute):
        a.annotate(f"{v:.3f}", (v, i), (12, 0), textcoords="offset points", va="center", weight="bold", color=BLUE)
    a.margins(x=.26)
    a.locator_params(axis="x", nbins=5)
    a.set(yticks=range(len(labels)), yticklabels=labels, ylim=(len(labels) - .45, -.55), title="Pinball (túi)")
    forest(b, [""] * len(windows), q1, ORANGE, "Kém hơn toàn bộ (khoảng 95%)", (0, .75))
    b.set_ylim(a.get_ylim())
    save(fig, 1)

    learnt = pd.read_csv(updates / "training_rows.csv")
    for i, r in enumerate(learnt.itertuples(), 1):
        number(f"1/hoc/{i}/n", r.labels)
        for k, day in (("moc", r.fit_as_of), ("cuoi", r.last_label), ("dau", r.first_label)):
            macros[f"1/hoc/{i}/{k}"] = pd.Timestamp(day).strftime("%d/%m/%Y")

    names = {"average 7": ("tb7", "Trung bình 7 ngày"), "average 28": ("tb28", "Trung bình 28 ngày"), "average 90": ("tb90", "Trung bình 90 ngày"),
             "same weekday": ("thu", "Cách của trang"), "own model": ("rieng", "Mô hình riêng")}
    np.testing.assert_allclose(q2.reference - q2.option, q2.estimate, atol=2e-6)
    rows = []
    for claim, row in q2.iterrows():
        head, option, reference = claim.split(", ")
        h, (a, first), (b, second) = head.split("-")[0], names[option], names[reference.removeprefix("against ")]
        first, second = ("Trang" if x == "Cách của trang" else x for x in (first, second))
        rows.append([rf"{h} ngày: {first} so với {second[0].lower() + second[1:]}", *result(f"2/{h}/{a}-{b}", row, 2 if h == "7" else 1)])
    table(2, ["Phép so", "Giảm sai số", *tail], rows)
    mae = pd.read_csv(updates / "horizon_scores.csv")
    for r in mae.itertuples():
        number(f"2/{r.h}/{names[r.method][0]}/{r.year}", r.mae, 1)
        number(f"2/{r.h}/n/{r.year}", r.n)
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4), layout="constrained")
    for ax, (h, group) in zip(axes, mae[mae.year == "pooled"].groupby("h"), strict=True):
        values = group.set_index("method")["mae"].loc[list(names)]
        y = np.arange(len(values))
        ax.barh(y, values, height=.6, color=[GREY, GREY, GREY, BLUE, ORANGE])
        for i, v in enumerate(values):
            ax.text(v * 1.02, i, f"{v:.0f}", va="center", weight="bold")
        ax.set(yticks=y, yticklabels=[n.replace(" (", "\n(") for _, n in names.values()] if h == 7 else [""] * len(y), xticks=[], xlim=(0, values.max() * 1.15), ylim=(len(y) - .45, -.55),
               title=f"Tổng {h} ngày (túi)")
    save(fig, 2)

    alarms = checks.filter(regex="^alarm ").any(axis=1)
    trial = q3.iloc[0].copy()
    number("3/thang", round(trial.estimate * trial.n))
    number("3/bao", alarms.sum())
    rows = []
    for r in power.itertuples():
        key = f"3/{r.size * 100:.0f}"
        if pd.notna(r.median_days):
            number(key + "/tre", r.median_days)
        size = number(key + "/doi", r.size * 100)
        rate = number(key + "/thu", r.weekday * 100, 1)
        rows.append(["Theo thứ, đổi " + size + r"\%", rate, "--", number(key + "/n", r.runs), "--"])
    for k in ("recent_demand", "weather"):
        number("3/0/" + k, power.iloc[0][k] * 100, 1)
    rows.append(["Báo trên dữ liệu thật", number("3/that/ty-le", alarms.mean() * 100, 1), "--", number("3/that/n", len(checks)), "--"])
    trial[["estimate", "low", "high"]] *= 100
    rows.append(["Bản mới thắng (nhánh theo lịch)", *result("3/thu", trial, 1)])
    table(3, ["Sự kiện", r"Tỷ lệ (\%)", *tail], rows)
    fig, ax = plt.subplots(figsize=(7, 4.6), layout="constrained")
    bars(ax, ["Không đổi\n(nhầm)", *(f"Đổi {s:.0%}" for s in power["size"].iloc[1:])],
         power.weekday * 100, [ORANGE, *([BLUE] * (len(power) - 1))], "Số năm có báo động về thứ (%)", 1, "%")
    save(fig, 3)

    total, flags = funnel.checks.sum(), funnel["a feature moved"].sum()
    number("3/cu/n", total)
    number("3/cu/co", flags)
    fig, axes = plt.subplots(1, len(funnel), figsize=(7, 4.4), layout="constrained")
    fig.suptitle(f"Cờ dịch chuyển ở {flags}/{total} lần đo", weight="bold", fontsize=19)
    for ax, (year, row) in zip(axes, funnel.iterrows(), strict=True):
        n, moved = row["checks"], row["a feature moved"]
        number(f"3/cu/{year}/n", n)
        number(f"3/cu/{year}/co", moved)
        i = np.arange(n)
        side = int(np.ceil(np.sqrt(n)))
        ax.scatter(i % side, i // side, c=np.where(i < moved, ORANGE, GREY), s=220, marker="s")
        ax.set(aspect="equal", xlabel=f"{year} · {moved}/{n}", xticks=[], yticks=[])
        ax.margins(.10)
    save(fig, "3-cu")

    level, = q4.index.str.extract(r"the (\d+)-day level", expand=False).dropna().astype(int)
    q4 = q4.loc[["refit gain, learning demand itself", f"refit gain, learning the distance to the {level}-day level",
                 "difference between those two gains", "refit gain from the weekday coefficients alone"]]
    labels = [("thang", "Không có mức nền"), ("nen", "Có mức nền"), ("hieu", "Chênh lệch"), ("thu", "Chỉ sửa phần thứ trong tuần")]
    table(4, ["Phép so", "Giảm pinball", *tail],
          [[label, *result("4/" + key, row)] for (key, label), (_, row) in zip(labels, q4.iterrows(), strict=True)])
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 5.1), layout="constrained")
    fig.suptitle("Tiểu cầu: mức giảm pinball khi học lại (túi)", fontsize=18, weight="bold")
    lo, hi = gain.gain_low.min(), gain.gain_high.max()
    number("4/ngay", level)
    for ax, way, title, color in [(axes[0], "direct", "Không có mức nền", BLUE), (axes[1], "level", f"Có mức nền {level} ngày", ORANGE)]:
        d = gain.loc[way].loc[list(NAMES)].rename(columns={"gain": "estimate", "gain_low": "low", "gain_high": "high"})
        np.testing.assert_allclose(d.estimate.mean(), q4.estimate.iloc[0 if way == "direct" else 1], atol=1e-6)
        for model, row in d.iterrows():
            for k in ("estimate", "low", "high"):
                number(f"4/{way}/{model}/{k}", row[k], 4)
        forest(ax, list(NAMES.values()) if way == "direct" else [""] * len(d), d, color, title, (lo - .01, hi + .01), values=False)
        ax.locator_params(axis="x", nbins=4)
    save(fig, 4)

    chosen, = scores.loc[scores.chosen_on_2017, "option"].unique()
    number("5/vong", int(chosen.split("_")[1]))
    number("5/nam-chon", scores.loc[scores.chosen_on_2017, "year"].min())
    # The first master comparison averages two models. Only the level row gives the LightGBM-only contrast.
    cadence, = q5.index.str.extract(r"retrain every (\d+) days", expand=False).dropna().astype(int)
    number("5/nhip", cadence)
    q5 = q5.loc[[f"retrain every {cadence} days, against no update", "LightGBM fine-tuned, against retrained",
                 "LightGBM fine-tuned, against no update"]]
    refit = gain.loc["level", "lightgbm"].rename({"gain": "estimate", "gain_low": "low", "gain_high": "high"})
    refit["n"] = points.loc[("full", "lightgbm"), "days"]
    refit["p_holm"] = np.nan
    refit["block"] = q5.block.iloc[0]
    lgb = pd.concat([q5.iloc[1:], refit.to_frame().T]).astype({"estimate": float, "low": float, "high": float})
    scores_lgb = pinball.lightgbm
    np.testing.assert_allclose(lgb.estimate, [scores_lgb.full - scores_lgb[chosen], scores_lgb.fixed - scores_lgb[chosen],
                                              scores_lgb.fixed - scores_lgb.full], atol=2e-6)
    labels = ["Tinh chỉnh so với học lại", "Tinh chỉnh so với giữ nguyên", "Học lại so với giữ nguyên"]
    rows = [[label, *result("5/" + key, row)] for label, key, (_, row) in
            zip(labels, ["tinh-hoc", "tinh-giu", "hoc-giu"], lgb.iterrows(), strict=True)]
    rows.append(["Học lại so với giữ (TB hai mô hình)", *result("5/trung-binh", q5.iloc[0])])
    table(5, ["LightGBM (trừ dòng cuối)", "Giảm pinball", *tail], rows)
    fig, ax = plt.subplots(figsize=(14, 5.5), layout="constrained")
    forest(ax, labels, lgb, BLUE, "LightGBM · mức giảm pinball (túi) và khoảng 95%")
    save(fig, 5)
    for r in lstm.itertuples():
        key = f"5/lstm/{r.year}/{r.method}"
        number(key + "/pinball", r.pinball, 5)
        number(key + "/vuot", r.days_above)
        number(key + "/n", r.days)
    for year, group in lstm.groupby("year"):
        by_method = group.set_index("method")
        number(f"5/lstm/{year}/giam", by_method.pinball["full"] - by_method.pinball["continue"], 5)
        number(f"5/lstm/{year}/them", by_method.days_above["continue"] - by_method.days_above["full"])
    number("3/0/any", power.iloc[0].any_group * 100, 0)
    number("3/10/bat-ky", late.weekday * 100, 0)
    number("3/0/any-khoi", calm.any_group * 100, 0)
    old = {}
    for year in years:
        for name, weeks in json.loads((DATA / f"summary-{year}.json").read_text())["metrics"]["scheduled_trial"]["changed"].items():
            old[name] = old.get(name, 0) + weeks
    for name in ("level_90", "dev_roll_mean_7"):
        number(f"3/cu/{name}", old[name])
    total = pd.read_csv(DATA / "horizons/summary.csv").set_index(["h", "mode"])
    for h in (7, 30):
        for mode, code in (("adaptive", "tu-chon"), ("current", "trang"), ("scheduled", "rieng")):
            number(f"2/{h}/{code}/mae", total.loc[(h, mode), "mae"], 2)
            number(f"2/{h}/{code}/phu", total.loc[(h, mode), "coverage"] * 100, 1)
    short = pd.read_csv(updates / "comparisons.csv")
    short = short[(short.option == "refit") & (short.year == "pooled")].set_index("against")
    for days in (180, 270, 365):
        for k in ("gain", "gain_low", "gain_high"):
            number(f"4/ngan/{days}/{k.replace('gain_', '')}", short.loc[f"no refit, history {days}", k], 4)
    qr = pd.read_csv(updates / "comparisons.csv")
    qr = qr[(qr.against == "window_365") & (qr.model == "quantile_regression") & (qr.year == "pooled")].iloc[0]
    for k in ("gain", "gain_low", "gain_high"):
        number(f"1/365-qr/{k.replace('gain_', '')}", qr[k], 4)

    changed = pd.read_csv(updates / "changed_demand.csv").set_index(["model", "way"])
    cases = pd.read_csv(updates / "changed_demand_cases.csv")
    ways = {"schedule, everything": ("lich-het", "Học lại, toàn bộ lịch sử"), "schedule, last 365 days": ("lich-365", "Học lại, 365 ngày gần nhất"),
            "schedule, last 180 days": ("lich-180", "Học lại, 180 ngày gần nhất"), "alarm, everything": ("bao-het", "Học lại khi có báo động, toàn bộ"),
            "fine-tune every 90 days": ("tinh", "Tinh chỉnh")}
    rows = []
    for way, (code, label) in ways.items():
        row = [label]
        for model, short_name in (("quantile_regression", "qr"), ("lightgbm", "lgb")):
            if (model, way) in changed.index:
                r, key = changed.loc[(model, way)], f"6/{short_name}/{code}"
                n = number("6/ca", r.cases)
                row += [f"${number(key + '/giam', r.gain, 3)}$", number(key + "/hon", r.better) + "/" + n]
                number(key + "/lan", cases[(cases.model == model) & (cases.way == way)].updates_in_window.mean(), 2)
            else:
                row += ["--", "--"]
        rows.append(row)
    table(6, ["Cách cập nhật", "Hồi quy phân vị", "Số ca tốt hơn", "LightGBM", "Số ca tốt hơn"], rows)
    wide = cases[cases.model == "lightgbm"].pivot(index=["year", "change_after_days"], columns="way", values="gain")
    number("6/tinh-hon-hoc", (wide["fine-tune every 90 days"] > wide["schedule, everything"]).sum())
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharex=True, sharey=True, layout="constrained")
    for ax, (model, name) in zip(axes, (("quantile_regression", "Hồi quy phân vị"), ("lightgbm", "LightGBM")), strict=True):
        shown = [(w, label) for w, (_, label) in ways.items() if w != "alarm, everything"]
        for i, (w, _) in enumerate(shown):
            points = cases[(cases.model == model) & (cases.way == w)].gain
            if points.empty:
                ax.text(.02, i, "không áp dụng", va="center", color=GREY, fontsize=15)
                continue
            ax.scatter(points, np.full(len(points), i), color=GREY, s=60, alpha=.55)
            ax.scatter(points.mean(), i, color=BLUE, s=230, marker="D", edgecolor="white", zorder=3)
        ax.axvline(0, color=GREY, lw=1.3)
        ax.set(yticks=range(len(shown)), yticklabels=[label.replace(" lịch sử", "").replace(" gần nhất", "") for _, label in shown], ylim=(len(shown) - .5, -.5), title=name)
        ax.locator_params(axis="x", nbins=5)
    fig.supxlabel("Giảm pinball so với giữ nguyên (túi). Chấm: từng ca. Hình thoi: trung bình", fontsize=14)
    save(fig, 6)
    for r in pd.read_csv(updates / "timing.csv").itertuples():
        number(f"5/giay/{r.way}", r.median_seconds, 2)
        number(f"5/giay/{r.way}/nhan", r.labels)
    for r in pd.read_csv(updates / "weekday_change.csv").itertuples():
        number(f"4/nhip-thu/{r.year}/p", r.p, 2)
    lines = [HEADER + LOOKUP, *[rf"\expandafter\def\csname so@nam/{k}\endcsname{{{v}}}" for k, v in macros.items()]]
    (OUT / "nam-cau-hoi-so-lieu.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
