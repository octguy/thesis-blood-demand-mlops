"""Put the 2019 replay of 6 December 2026 (commit 7d37a41) beside the sealed one, on the days both runs scored.

    PYTHONPATH=src python tools/compare_2019_runs.py --bundle BUNDLE_2019 --out report/generated

The old daily forecasts are read from Git. Every number is recomputed here with one definition for both runs, and the old
pinball loss must equal the one recorded at the time. The comparison was written after the 2019 run was sealed.
"""
import argparse
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from bloodcast.evaluate import contiguous_block_indices

OLD, FOLDER = "7d37a41", "reports/ops-public-zenodo"
NAMES = {"adaptive_6_retry": "Mới: Adaptive 6 có thử lại (Production)", "scheduled": "Mới: theo lịch", "fixed": "Mới: giữ nguyên"}


def old_file(name):
    return subprocess.run(["git", "show", f"{OLD}:{FOLDER}/{name}"], capture_output=True, text=True, check=True).stdout


def pinball(t, prefix=""):
    y = t.actual
    return np.mean([np.maximum(q * (y - p), (q - 1) * (y - p)) for q, p in
                    ((.1, t[prefix + "lower"]), (.5, t.forecast), (.9, t[prefix + "upper"]))], axis=0)


def row(t):
    inside = (t.actual >= t.served_lower) & (t.actual <= t.served_upper)
    return (f"{pinball(t, 'served_').mean():.3f}", f"{pinball(t).mean():.3f}", f"{(t.actual - t.forecast).abs().mean():.2f}",
            f"{100 * inside.mean():.1f}", int((t.actual > t.served_upper).sum()), f"{(t.served_upper - t.served_lower).mean():.1f}")


def interval(difference, block):
    rows = contiguous_block_indices(difference.index, block, 2000, np.random.default_rng(42))
    low, high = np.quantile(difference.to_numpy()[rows].mean(axis=1), [.025, .975])
    return f"$[{low:.3f},\\,{high:.3f}]$"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if "RESULT: COMPLETE" not in (args.bundle / "verify.txt").read_text(encoding="utf-8"):
        ap.error("the bundle is not COMPLETE")
    old = pd.read_csv(io.StringIO(old_file("monitoring.csv")), parse_dates=["date"]).set_index("date")
    recorded = json.loads(old_file("summary.json"))["served_pinball_per_day"]
    assert abs(pinball(old, "served_").mean() - recorded) < 1e-9, "the old result does not recompute"
    daily = pd.read_csv(args.bundle / "evaluation" / "daily.csv", parse_dates=["date"])
    rows, pairs = [("Cũ: gradient boosting, chính sách cũ", *row(old))], []
    for policy, name in NAMES.items():
        new = daily[daily.policy == policy].set_index("date").loc[old.index]
        assert (new.actual == old.actual).all(), "the two runs saw different demand"
        rows.append((name, *row(new)))
        for label, prefix in (("phục vụ", "served_"), ("gốc", "")):
            d = pd.Series(pinball(new, prefix) - pinball(old, prefix), index=old.index)
            pairs.append((f"{name}, pinball {label}", f"${d.mean():+.3f}$", *(interval(d, b) for b in (14, 7, 28))))
    text = lambda table: "\\\\\n".join(" & ".join(str(c) for c in r) for r in table)
    note = f"\\nguon{{dự báo cũ: commit \\code{{{OLD}}}; dự báo mới: gói 2019; tính bằng \\code{{tools/compare\\_2019\\_runs.py}}}}"
    (args.out / "2019-cu-moi.tex").write_text(
        "% Sinh bởi tools/compare_2019_runs.py, không sửa tay.\n"
        f"\\begin{{table}}[H]\\caption{{Lượt 2019 cũ và mới trên cùng {len(old)} ngày}}\\label{{tab:2019-cu-moi}}\\small\n"
        "\\begin{tabularx}{\\linewidth}{@{}Y r r r r r r@{}}\\toprule\n"
        f"Lượt chạy & Phục vụ & Gốc & MAE & Phủ (\\%) & Vượt & Rộng\\\\\\midrule\n{text(rows)}\\\\\\bottomrule\n"
        f"\\end{{tabularx}}{note}\\end{{table}}\n"
        "\\begin{table}[H]\\caption{Pinball của lượt mới trừ lượt cũ, khoảng tin cậy 95\\% theo độ dài khối. Số dương: lượt mới kém hơn}"
        "\\label{tab:2019-cu-moi-cap}\\small\n\\begin{tabularx}{\\linewidth}{@{}Y r r r r@{}}\\toprule\n"
        f"Lượt mới & Chênh lệch & 14 ngày & 7 ngày & 28 ngày\\\\\\midrule\n{text(pairs)}\\\\\\bottomrule\n"
        f"\\end{{tabularx}}{note}\\end{{table}}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
