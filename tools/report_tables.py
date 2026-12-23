"""Write the result tables, charts and inline numbers of the thesis from sealed bundles.

    python tools/report_tables.py --bundle-2018 DIR [--bundle-2019 DIR] --out report/generated

Nothing is typed by hand: every file starts with the SHA-256 of the bundle's SHA256SUMS, and every table shows its first
twelve digits. A bundle whose files changed, or whose verification is not COMPLETE, is refused before anything is written.
The thesis reads inline numbers as \\so{2019/adaptive_6_retry/pinball}.

Exit status: 0 written, 2 refused.
"""

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

import pandas as pd

POLICY = {"adaptive_6_retry": "Adaptive 6 có thử lại (đang dùng)", "scheduled": "Theo lịch 90 ngày",
          "fixed": "Giữ nguyên mô hình", "ma7": "MA7 kèm phân vị phần dư"}
SHORT = {"adaptive_6_retry": "Adaptive 6 có thử lại", "scheduled": "theo lịch", "fixed": "giữ nguyên", "ma7": "MA7"}
RULE = {"upper_misses": "Vượt cận trên", "lower_misses": "Dưới cận dưới", "error_too_high": "Sai số cao",
        "coverage_too_low": "Độ phủ thấp", "demand_drift": "Trôi dạt nhu cầu"}
COLOUR = {"adaptive_6_retry": "#257de0", "scheduled": "#f47230", "fixed": "#00b894"}
INK, GRID = "#666666", "#e4e4e4"


class Refused(Exception):
    pass


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def day(value):
    return pd.Timestamp(value).strftime("%d/%m")


def signed(value, digits=3):
    return f"${value:+.{digits}f}$" if digits != 3 else f"${value:.{digits}f}$"


def tex(value):
    return re.sub(r"([_%&#])", r"\\\1", str(value))


class Bundle:
    def __init__(self, folder, year):
        self.year, self.folder = year, folder
        sums = folder / "SHA256SUMS"
        if not sums.is_file():
            raise Refused(f"{folder} has no SHA256SUMS")
        for line in sums.read_text(encoding="utf-8").splitlines():
            expected, name = line.split("  ", 1)
            if not (folder / name).is_file() or sha256(folder / name) != expected:
                raise Refused(f"{folder / name} is not the sealed file")
        self.seal = sha256(sums)
        self.report = json.loads((folder / "verify.json").read_text(encoding="utf-8"))
        if self.report.get("verdict") != "COMPLETE":
            raise Refused(f"{folder}: verification is {self.report.get('verdict')}, not COMPLETE")
        self.passed = int(re.search(r"RESULT: COMPLETE: (\d+) passed", (folder / "verify.txt").read_text(encoding="utf-8"))[1])
        with zipfile.ZipFile(folder / "export.zip") as z:
            self.state = json.loads(z.read("state.json"))
            for name in ("model_events", "alerts", "incident_history", "night_runs"):
                setattr(self, name, pd.read_csv(z.open(f"{name}.csv")))
        if not self.state["ops_start"].startswith(str(year)):
            raise Refused(f"{folder} starts on {self.state['ops_start']}, not in {year}")
        self.daily = pd.read_csv(folder / "evaluation/daily.csv", parse_dates=["date"])
        self.daily["above"] = self.daily.actual > self.daily.served_upper.fillna(self.daily.upper)  # MA7 has no served bounds
        self.summary = pd.read_csv(folder / "evaluation/summary.csv", index_col="policy")
        self.pairs = pd.read_csv(folder / "evaluation/pairs.csv")

    def table(self, name, caption, columns, header, rows, note=""):
        """One LaTeX table that carries the hash of its bundle."""
        body = "\\\\\n".join(" & ".join(str(c) for c in row) for row in rows)
        return (f"% {self.folder.name} SHA256SUMS {self.seal}. Sinh bởi tools/report_tables.py, không sửa tay.\n"
                f"\\begin{{table}}[H]\\caption{{{caption}}}\\label{{tab:{self.year}-{name}}}\\small\n"
                f"\\begin{{tabularx}}{{\\linewidth}}{{@{{}}{columns}@{{}}}}\\toprule\n{header}\\\\\\midrule\n{body}\\\\\\bottomrule\n"
                f"\\end{{tabularx}}\\nguon{{gói {self.year}, mã băm {self.seal[:12]}{note}}}\\end{{table}}\n")


def release(b):
    r = b.state["release"]
    rows = [("Commit", r["commit"]), ("Cấu hình (SHA-256)", r["config_bundle_sha256"]), ("Dữ liệu (SHA-256)", r["data_sha256"]),
            ("Image", r["image_id"]), ("Gói (SHA-256 của SHA256SUMS)", b.seal)]
    return b.table("phat-hanh", f"Bản phát hành của lần chạy {b.year}", "p{4.6cm} Y", "Mục & Giá trị",
                   [(k, f"{{\\footnotesize\\ttfamily\\seqsplit{{{tex(v)}}}}}") for k, v in rows])


def operations(b):
    runs = b.night_runs
    ok = runs[runs.status == "ok"].sort_values("forecast_date")
    gaps = pd.to_datetime(ok.started_at, utc=True, format="ISO8601").diff().dt.total_seconds().dropna()
    b.numbers = {"nights": len(ok), "planned": b.report["planned"], "failed": int((runs.status == "failed").sum()),
                 "interrupted": int(runs.status.isin(["interrupted", "started"]).sum()), "pass": b.passed,
                 "seconds/median": f"{ok.seconds.median():.1f}", "seconds/p95": f"{ok.seconds.quantile(.95):.1f}",
                 "seconds/max": f"{ok.seconds.max():.1f}", "gap/median": f"{gaps.median():.1f}"}
    n = b.numbers
    rows = [("Đêm chạy thành công", f"{n['nights']} trên {n['planned']}"), ("Lần chạy lỗi, sau đó chạy lại", n["failed"]),
            ("Lần chạy bị ngắt, sau đó chạy lại", n["interrupted"]),
            ("Thời gian một đêm: trung vị; phân vị 95\\%; lâu nhất (giây)", f"{n['seconds/median']}; {n['seconds/p95']}; {n['seconds/max']}"),
            ("Khoảng cách giữa hai đêm, trung vị (giây)", n["gap/median"]),
            ("Kiểm chứng độc lập", f"\\code{{COMPLETE}}, đạt {b.passed} phép, {b.report['skipped']} bị bỏ qua")]
    return b.table("van-hanh", f"Vận hành trong lần chạy {b.year}", "Y r", "Mục & Kết quả", rows)


def quality(b):
    rows, best = [], b.summary.served_pinball.min()
    for p, s in b.summary.iterrows():
        above = int(b.daily[b.daily.policy == p].above.sum())
        b.numbers |= {f"{p}/pinball": f"{s.served_pinball:.3f}", f"{p}/raw": f"{s.raw_pinball:.3f}", f"{p}/mae": f"{s.mae:.2f}",
                      f"{p}/coverage": f"{100 * s.coverage:.1f}", f"{p}/above": above, f"{p}/width": f"{s.width:.1f}",
                      f"{p}/worse": f"{100 * (s.served_pinball / best - 1):.1f}"}
        rows.append((POLICY[p], f"{s.served_pinball:.3f}", f"{s.raw_pinball:.3f}", f"{s.mae:.2f}", f"{100 * s.coverage:.1f}", above, f"{s.width:.1f}"))
    b.numbers["days"] = int(b.summary.days.iloc[0])
    return b.table("chat-luong", f"Chất lượng dự báo trên {b.numbers['days']} ngày được chấm của năm {b.year}", "Y r r r r r r",
                   "Phương án & Pinball phục vụ & Pinball gốc & MAE & Độ phủ (\\%) & Ngày vượt & Độ rộng", rows,
                   ", \\code{evaluation/}. Ngày vượt: thực tế cao hơn cận trên phục vụ")


def pairs(b):
    rows = []
    for pair, group in b.pairs[b.pairs.metric == "served_pinball"].groupby("pair", sort=False):
        first, second = pair.split(" - ")
        at = group.set_index("block_days")
        for block, r in at.iterrows():
            b.numbers[f"{first}-{second}/{block}"] = f"[{r.low:.3f},\\,{r.high:.3f}]"
        b.numbers[f"{first}-{second}"] = f"{at.mean_difference.iloc[0]:.3f}"
        name = f"{SHORT[first]} so với {SHORT[second]}"
        rows.append((name[0].upper() + name[1:] + (" (chính)" if group.kind.iloc[0] == "primary" else " (phụ)"),
                     signed(at.mean_difference.iloc[0]), *(f"${b.numbers[f'{first}-{second}/{k}']}$" for k in (14, 7, 28))))
    return b.table("cap", f"Chênh lệch pinball phục vụ năm {b.year} và khoảng tin cậy 95\\% theo độ dài khối. Số âm: phương án nêu trước tốt hơn",
                   "Y r r r r", "Cặp & Chênh lệch & 14 ngày & 7 ngày & 28 ngày", rows, ", bootstrap 2000 lần, hạt giống 42")


def decisions(b):
    def why(reason):
        return RULE.get(reason.removeprefix("alert:"), reason).lower() if reason.startswith("alert:") else {"schedule": "lịch"}.get(reason, reason)

    def change(d, other):
        return f"${100 * (d[other] / d['champion_pinball'] - 1):+.1f}$\\%"

    events = [(r.date, r.event, str(r.model_version), json.loads(r.details)) for r in b.model_events.itertuples()]
    rows, waiting = [], None
    for date, event, version, d in events:
        if event in ("gate_pass", "gate_fail"):
            rows.append([day(date), why(d["reason"]) + (", thử lại" if d.get("retry") else ""), change(d, "candidate_pinball"),
                         "không qua cổng" if event == "gate_fail" else "chưa xong khi hết năm", ""])
            waiting = rows[-1] if event == "gate_pass" else None
        elif waiting and event in ("promote", "reject"):
            waiting[3] = f"{day(date)}, v{version} thay v{d['replaced']}" if event == "promote" else f"{day(date)}, loại v{version}"
            waiting[4], waiting = change(d, "challenger_pinball"), None
    kinds = [e for _, e, _, _ in events]
    b.numbers |= {"gates": len(rows), "retries": sum(bool(d.get("retry")) for _, e, _, d in events if e.startswith("gate_")),
                  "gate_pass": kinds.count("gate_pass"), "gate_fail": kinds.count("gate_fail"),
                  "promotions": kinds.count("promote") - 1, "rejections": kinds.count("reject"),
                  "pending": sum(r[3].startswith("chưa xong") for r in rows)}
    return b.table("quyet-dinh", f"Các lần xét ứng viên trong lần chạy {b.year}", "l l r Y r",
                   "Ngày xét & Kích hoạt & Ở cổng & Kết thúc chạy song song & Khi song song", rows,
                   ". Số dương: ứng viên kém hơn champion")


def alerts(b):
    rows = []
    history = [{i["rule"]: i for i in json.loads(x)} for x in b.incident_history.incidents]
    for rule, name in RULE.items():
        seen = [found[rule] for found in history if rule in found]  # one row per night that began with the alert open
        opened = sorted({i["first_seen"] for i in seen})  # the measured day, as on Grafana
        total, serious = len(seen), sum(i["level"] == "CRITICAL" for i in seen)
        b.numbers |= {f"alert/{rule}/episodes": len(opened), f"alert/{rule}/days": total}
        rows.append((name, len(opened), total, ", ".join(day(d) for d in opened) or "không mở", serious))
    return b.table("canh-bao", f"Cảnh báo trong lần chạy {b.year}", "l r r Y r",
                   "Quy tắc & Số đợt & Số ngày mở & Ngày mở của từng đợt & Ngày nghiêm trọng", rows,
                   ". Ngày mở là ngày dữ liệu làm cảnh báo mở, như trên Grafana; hệ thống thấy nó vào đêm kế tiếp")


def year_end(bundles):
    """December 2018 beside the rest of 2018 and, when it exists, the start of 2019 (served forecasts of Production)."""
    parts = []
    for b in bundles:
        d = b.daily[b.daily.policy == "adaptive_6_retry"].set_index("date")
        cut = [("01--11/2018", d[d.index.month <= 11]), ("12/2018", d[d.index.month == 12]), ("28 ngày cuối 2018", d.iloc[-28:])] \
            if b.year == 2018 else [("01/2019", d[d.index.month == 1]), ("02--12/2019", d[d.index.month >= 2])]
        for name, x in cut:
            key = f"{b.year}/" + {"01--11/2018": "truoc", "12/2018": "thang12", "28 ngày cuối 2018": "cuoi28", "01/2019": "thang1", "02--12/2019": "sau"}[name]
            values = {"days": len(x), "covered": int(x.covered.sum()), "coverage": f"{100 * x.covered.mean():.1f}", "above": int(x.above.sum()),
                      "pinball": f"{x.served_pinball.mean():.2f}", "bias": f"{(x.actual - x.forecast).mean():.1f}"}
            b.numbers |= {f"{key.split('/')[1]}/{k}": v for k, v in values.items()}
            parts.append((name, values["days"], values["coverage"], values["above"], values["pinball"], f"${values['bias']}$"))
    first, last = bundles[0], bundles[-1]
    text = first.table("cuoi", "Dự báo Production quanh thời điểm chuyển năm", "Y r r r r r",
                       "Giai đoạn & Số ngày & Độ phủ (\\%) & Ngày vượt & Pinball phục vụ & Thực tế trừ trung vị", parts,
                       f"; gói {last.year}, mã băm {last.seal[:12]}" if last is not first else "")
    return text.replace("tab:2018-cuoi", "tab:cuoi-nam")


def chart(b, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42})
    figure, axes = plt.subplots(2, 1, figsize=(6.6, 4.6), sharex=True, layout="constrained")
    for axis, column, scale, title in ((axes[0], "served_pinball", 1, "Pinball phục vụ, trung bình 28 ngày (thấp hơn là tốt hơn)"),
                                       (axes[1], "covered", 100, "Độ phủ của khoảng phục vụ trong 28 ngày (%)")):
        for policy, colour in COLOUR.items():
            d = b.daily[b.daily.policy == policy].set_index("date")[column].astype(float).rolling(28).mean() * scale
            axis.plot(d.index, d, color=colour, linewidth=1.6, label=POLICY[policy], solid_capstyle="round")
        axis.set_title(title, loc="left", fontsize=9, color="#191919")
        axis.grid(axis="y", color=GRID, linewidth=.7)
        axis.set_axisbelow(True)
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.spines["bottom"].set_color(GRID)
        axis.tick_params(colors=INK, length=0)
    axes[0].set_ylim(bottom=0)
    axes[1].axhline(80, color=INK, linewidth=1.2, dashes=(5, 3), zorder=1)
    axes[1].annotate("mục tiêu 80", (0, 80), xycoords=("axes fraction", "data"), xytext=(2, 3), textcoords="offset points", color=INK, fontsize=8)
    ticks = pd.date_range(f"{b.year}-01-01", f"{b.year}-12-31", freq="MS")
    axes[1].set_xticks(ticks, [f"{t.month}/{b.year}" if t.month == 1 else str(t.month) for t in ticks])
    figure.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=3, frameon=False, fontsize=8.5, labelcolor=INK)
    figure.savefig(path, metadata={"CreationDate": None, "Subject": f"SHA256SUMS {b.seal}"})
    plt.close(figure)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle-2018", required=True, type=Path)
    ap.add_argument("--bundle-2019", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    try:
        bundles = [Bundle(folder, year) for folder, year in ((args.bundle_2018, 2018), (args.bundle_2019, 2019)) if folder]
    except (Refused, OSError, KeyError, TypeError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    for b in bundles:
        for name, make in (("phat-hanh", release), ("van-hanh", operations), ("chat-luong", quality), ("cap", pairs),
                           ("quyet-dinh", decisions), ("canh-bao", alerts)):
            (args.out / f"{b.year}-{name}.tex").write_text(make(b), encoding="utf-8")
        chart(b, args.out / f"{b.year}-28-ngay.pdf")
    (args.out / "cuoi-nam.tex").write_text(year_end(bundles), encoding="utf-8")
    lines = [f"% {b.folder.name} SHA256SUMS {b.seal}" for b in bundles]
    lines += [f"\\expandafter\\def\\csname so@{b.year}/{k}\\endcsname{{{v}}}" for b in bundles
              for k, v in {**b.numbers, "commit": b.state["release"]["commit"][:12], "seal": b.seal[:12]}.items()]
    (args.out / "so-lieu.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(bundles)} bundle(s) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
