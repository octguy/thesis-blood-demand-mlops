"""Write the tables, charts and inline numbers of the policy and fault studies for the thesis.

    python tools/report_study_tables.py --policy-study DIR [--fault-study DIR [--engineer-table DIR] [--other-day DIR ...]]
        --out report/generated

Reads reports/thesis_study/ and the configuration (files nc-*), one finished run of tools/run_policy_study.py and one of
tools/run_fault_study.py on it (files vh<year>-*, the year is that of the run). Nothing is typed by hand: every file starts
with the folder it comes from and the SHA-256 of each input, and every table shows the first twelve digits of the hash over
those. A folder without all its evidence is refused before anything is written, and so is a sentence whose conclusion the
numbers no longer support. Without --fault-study the fault tables of that year are removed, so that none outlives its run.
--engineer-table is the output of tools/engineer_table.py on the same two folders; a trial is refused. --other-day is a fault
study of another day of the month: it may hold fewer policies, and each day stands by itself, never added to the main one.
--sealed-summary accepts exports that retain the seal and every top-level file, with nested files omitted.
The thesis reads inline numbers as \\so{nc/...} and \\so{vh2018/...}.

Exit status: 0 written, 2 refused.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import yaml
from report_tables import GRID, INK, Refused, sha256, tex

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/public"
MODEL = {"quantile_regression": "Hồi quy phân vị tuyến tính", "ridge": "Ridge", "lasso": "Lasso", "elasticnet": "ElasticNet",
         "hist_gbdt": "HistGBDT", "lightgbm": "LightGBM", "xgboost": "XGBoost", "ma7": "Trung bình 7 ngày cộng sai số quá khứ"}
GROUP = {"weekday": "thứ trong tuần", "holiday": "ngày lễ", "holiday_window": "tuần trước và sau lễ", "short_lags": "nhu cầu 2 và 3 ngày trước",
         "medium_lags": "nhu cầu 1, 2 và 4 tuần trước", "weather": "thời tiết hôm trước"}
KIND = {"once": "một mô hình, người kiểm tra hằng tuần", "checked": "như A, thêm kiểm tra số liệu mỗi đêm", "adjusted": "như S1, thêm chỉnh khoảng mỗi đêm", "scheduled": "huấn luyện lại theo lịch", "pool": "theo lịch, thêm cảnh báo và so bảy mô hình"}
AVERAGE, OLD_AVERAGE = "average of 7 days plus past errors", "average of 7 days"  # the name in tools/usage_tables.py, and the one before it
NO_DIFFERENCE = "không có khác biệt nào xảy ra"  # both policies gave the same forecast on every day (protocol, change 54)
# The verdicts of comparisons.csv: how the report prints each, and whether an interval may carry it.
VERDICT = {"clearly better": ("tốt hơn rõ", lambda r: r.gain_low > 0), "clearly worse": ("kém rõ", lambda r: r.gain_high < 0),
           "not told apart": ("chưa phân biệt được", lambda r: r.gain_low <= 0 <= r.gain_high), NO_DIFFERENCE: (NO_DIFFERENCE, lambda r: max(abs(r.gain), abs(r.gain_low), abs(r.gain_high)) < 1e-8)}
FAULT = {"missing day": "Thiếu một ngày", "duplicated day": "Trùng một ngày", "negative number": "Số âm", "zero instead of empty": "Số 0 thay cho ô trống",
         "one zero too many": "Gõ thừa một số 0", "outage": "Ngắt giữa đêm"}
CHECK = {"daily": "mỗi ngày", "weekly": "mỗi tuần", "monthly": "mỗi tháng"}
RESULT = {"passed": "đạt", "failed": "không đạt", "report": "chỉ báo cáo"}
OLD_ALERT = {"alert_lower_misses": "Nhiều ngày thấp hơn cận dưới", "alert_score_ratio_warning": "Sai số cao, mức 1", "alert_score_ratio_critical": "Sai số cao, mức 2",
             "alert_coverage_drop": "Độ phủ giảm, mức 1", "alert_coverage_drop_critical": "Độ phủ giảm, mức 2", "alert_psi_warning": "PSI, mức 1", "alert_psi_critical": "PSI, mức 2"}
POLICY_FILES = ("study.yaml", "metrics.csv", "comparisons.csv", "daily_scores.csv", "monthly.csv", "events.csv", "differences.csv")
FAULT_FILES = ("study.yaml", "cases.csv", "summary.csv", "verdicts.csv", "criteria.csv", "false_stops.csv", "script_time.csv")
ENGINEER_FILES = ("aspects.csv", "traceability.csv", "sentences.csv", "aspects.md")
FINAL, NO_PART = "chính thức", "–"  # of tools/engineer_table.py: not a trial; the policy does not have this part
FAULT_VERDICTS = ("ít thiệt hại hơn", "nhiều thiệt hại hơn", "như nhau", "mỗi chỉ số một hướng")
COLOUR = {"once": "#f47230", "checked": "#8a5cd1", "adjusted": "#c2456e", "scheduled": "#00b894", "pool": "#257de0"}


def need(condition, message):
    """The sentences below state conclusions. Where the numbers stop supporting one, nothing is written."""
    if not condition:
        raise Refused(message)


def content_hash(folder):
    """The same hash as tools/run_fault_study.py, which writes it into study.yaml (kept apart: that tool loads the whole system)."""
    outside = ("seal.json", "seal.json.part", "sessions.log")
    digests = {name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.rglob("*"))
               if path.is_file() and (name := path.relative_to(folder).as_posix()) not in outside}
    return hashlib.sha256(json.dumps(digests).encode()).hexdigest()


def summary_hash(folder):
    """Check every retained file against the manifest before using the original content identity."""
    sealed = json.loads((folder / "seal.json").read_text(encoding="utf-8"))
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    for name in ("seal.json", "seal.json.part", "sessions.log"):
        files.pop(name, None)
    need(sealed and {n for n in sealed if "/" not in n} <= files.keys() <= sealed.keys(),
         f"{folder}: files differ from the sealed summary")
    for name, path in files.items():
        need(sha256(path) == sealed[name], f"{folder}: {name} disagrees with the seal")
    return hashlib.sha256(json.dumps(sealed).encode()).hexdigest()


def p3(x):
    return f"{x:.3f}"


def g4(x):
    return f"${x + 0.0:.4f}$"


def ci(low, high):
    return f"$[{low + 0.0:.4f},\\,{high + 0.0:.4f}]$"


def pct(x, digits=1):
    return f"{100 * x:.{digits}f}"


def thin(x):
    return f"{int(x):,}".replace(",", "\\,")


def listed(values):
    return ", ".join(str(v) for v in values)


class Source:
    """A folder, the files read from it, and the LaTeX made from them."""

    def __init__(self, folder, names, prefix):
        self.folder, self.prefix, self.numbers, self.made = folder, prefix, {}, {}
        missing = [n for n in names if not (folder / n).is_file()]
        need(not missing, f"{folder} lacks {', '.join(missing)}")
        self.inputs = {n: sha256(folder / n) for n in names}

    @property
    def seal(self):
        return hashlib.sha256("".join(f"{h}  {n}\n" for n, h in self.inputs.items()).encode()).hexdigest()

    @property
    def shown(self):
        return str(self.folder.relative_to(ROOT)) if self.folder.is_relative_to(ROOT) else self.folder.name

    def head(self):
        lines = [f"% {self.shown}: {n} SHA-256 {h}" for n, h in self.inputs.items()]
        return "\n".join([f"% Thư mục {self.shown}, mã băm chung {self.seal}. Sinh bởi tools/report_study_tables.py, không sửa tay.", *lines]) + "\n"

    def csv(self, name):
        return pd.read_csv(self.folder / name)

    def yaml(self, name):
        return yaml.safe_load((self.folder / name).read_text(encoding="utf-8"))

    def table(self, name, caption, columns, header, rows, note="", long=False):
        key, source = f"{self.prefix}-{name}", f"\\nguon{{\\code{{{tex(self.shown)}}}, mã băm {self.seal[:12]}{note}}}"
        body = "\\\\\n".join(" & ".join(str(c) for c in row) for row in rows)
        if long:
            text = (f"{{\\small\\begin{{longtable}}{{@{{}}{columns}@{{}}}}\n\\caption{{{caption}}}\\label{{tab:{key}}}\\\\\\toprule\n{header}\\\\\\midrule\\endfirsthead\n"
                    f"\\toprule {header}\\\\\\midrule\\endhead\\bottomrule\\endfoot\n{body}\\\\\n\\end{{longtable}}\\vspace{{-10pt}}{source}\\par}}\n")
        else:
            text = (f"\\begin{{table}}[H]\\caption{{{caption}}}\\label{{tab:{key}}}\\small\n\\begin{{tabularx}}{{\\linewidth}}{{@{{}}{columns}@{{}}}}\\toprule\n"
                    f"{header}\\\\\\midrule\n{body}\\\\\\bottomrule\n\\end{{tabularx}}{source}\\end{{table}}\n")
        self.made[f"{key}.tex"] = self.head() + text

    def macros(self):
        self.numbers["seal"] = self.seal[:12]
        self.numbers["thu-muc"] = tex(self.shown)
        self.made[f"{self.prefix}-so-lieu.tex"] = self.head() + "\n".join(
            f"\\expandafter\\def\\csname so@{self.prefix}/{k}\\endcsname{{{v}}}" for k, v in self.numbers.items()) + "\n"


# --- 1. the choices made on 2017 and 2018 ----------------------------------------------------------------------------
STUDY_FILES = ("1_predictor_trials.csv", "1_selected_predictors.yaml", "2_feature_check_2018.csv", "2_model_trials.csv", "2_selected_models.yaml", "3_cadence_trials.csv",
               "3_selected_cadence.yaml", "4_alert.csv", "4_calibration.csv", "4_gate.csv", "4_margin.csv", "4_selected_thresholds.yaml", "4_shadow_defects.csv",
               "4_shadow_natural.csv", *(f"basis/{n}" for n in ("verdicts.yaml", "extra_verdicts.yaml", "extra_alerts.csv", "extra_lag_1.csv", "extreme_value_ratio.csv",
               "seeds.csv", "draws.csv", "confidence_percent.csv", "calibration_days.csv", "interval_percent.csv", "fault_day_of_month.csv")))


def study(folder):
    b = Source(folder, STUDY_FILES, "nc")
    n, t = b.numbers, b.yaml("4_selected_thresholds.yaml")["thresholds"]
    values = {**b.yaml("basis/verdicts.yaml")["values"], **b.yaml("basis/extra_verdicts.yaml")["values"]}
    config = {name: yaml.safe_load((CONFIG / f"{name}.yaml").read_text(encoding="utf-8")) for name in ("thesis_study", "threshold_study", "policy_study")}
    for name in config:
        b.inputs[f"configs/public/{name}.yaml"] = sha256(CONFIG / f"{name}.yaml")

    def against(value, option):
        i = values[value]["intervals"][option]
        return i["gain"], *i["block_14"]

    # predictors
    trials, picked, checks = b.csv("1_predictor_trials.csv"), b.yaml("1_selected_predictors.yaml")["models"], b.csv("2_feature_check_2018.csv").set_index("model")
    selected = b.yaml("2_selected_models.yaml")
    start, pool = selected["starting_model"], selected["pool"]
    rows = []
    for m in pool:
        mine = trials[trials["model"] == m]
        first, last = mine.loc[mine["outcome"] == "reference", "pinball"].iloc[0], mine.loc[mine["outcome"] == "added", "pinball"].iloc[-1]
        c = checks.loc[m]
        rows.append((MODEL[m], ", ".join(GROUP[g] for g in picked[m]["added"]), p3(first), p3(last), g4(c["gain"]), ci(c["gain_low"], c["gain_high"])))
        n |= {f"bien/{m}/truoc": p3(first), f"bien/{m}/sau": p3(last), f"bien/{m}/cot": len(pool[m]["columns"])}
    b.table("bien", "Nhóm biến được thêm vào từng mô hình, theo thứ tự được chọn trên năm 2017, và lợi ích đo lại trên năm 2018", "p{2.2cm} Y r r r r",
            "Mô hình & Nhóm biến được thêm & \\multicolumn{2}{r}{Pinball 2017} & \\multicolumn{2}{r}{Mức giảm pinball 2018}\\\\\n & & trước & sau & & khoảng 95\\%", rows,
            ". Số dương: thêm biến thì tốt hơn")
    clear = checks[checks["gain_low"] > 0].index
    n |= {"bien/ro2018": len(clear), "bien/ro2018/ten": ", ".join(MODEL[m] for m in clear) or "không mô hình nào", "bien/nhom": len(config["thesis_study"]["predictors"]["candidates"])}
    need(not any("medium_lags" in v["added"] for v in picked.values()), "the medium lags are now in a model")

    # models
    tried = b.csv("2_model_trials.csv")
    score = tried[tried["step"] == "score"].set_index("model")
    need(score["pinball"].idxmin() == start, "the starting model no longer has the lowest pinball")
    rows, worse = [], []
    for m, r in score.iterrows():
        gain = r[["vs_ma7_gain", "vs_ma7_gain_low", "vs_ma7_gain_high"]] if m == start else r[["leader_gain", "leader_gain_low", "leader_gain_high"]]
        other = ("là mốc", "") if m == start else (g4(gain.iloc[0]), ci(*gain.iloc[1:]))
        worse += [m] if m != start and gain.iloc[1] > 0 and m != "ma7" else []
        rows.append((f"\\textbf{{{MODEL[m]}}}" if m == start else MODEL[m], p3(r["pinball"]), f"{r['mae']:.2f}", pct(r["coverage_80"]), int(r["days_above"]), *other))
        n |= {f"mo-hinh/{m}/pinball": p3(r["pinball"]), f"mo-hinh/{m}/phu": pct(r["coverage_80"]), f"mo-hinh/{m}/tren": int(r["days_above"])}
    b.table("mo-hinh", "Bảy mô hình và trung bình 7 ngày trên 365 ngày của năm 2018, huấn luyện lại 30 ngày một lần, trước khi chỉnh khoảng", "Y r r r r r r",
            "Mô hình & Pinball & MAE & Độ phủ (\\%) & Ngày vượt & Kém hơn & khoảng 95\\%", rows,
            ". Ngày vượt: thực tế cao hơn cận trên. Kém hơn: phần pinball cao hơn mô hình đứng đầu")
    s = score.loc[start]
    n |= {"mo-hinh/kem-ro": ", ".join(MODEL[m] for m in worse), "mo-hinh/kem-ro/so": len(worse), "mo-hinh/hon-ma7": f"{s['vs_ma7_gain_pct']:.1f}", "mo-hinh/hon-ma7/muc": f"{s['vs_ma7_gain']:.3f}",
          "mo-hinh/hon-ma7/khoang": f"$[{s['vs_ma7_gain_low']:.3f},\\,{s['vs_ma7_gain_high']:.3f}]$", "mo-hinh/cau-hinh": len(tried[(tried["step"] == "tuning") & (tried["model"] == start)])}
    need(s["vs_ma7_gain_low"] > 0, "the starting model is no longer clearly better than the 7-day average")
    b.score, b.start = score, start

    def settings(params):
        return ", ".join(f"\\code{{{tex(k)}}} = {v}" for k, v in params.items())

    b.table("mo-hinh-tham-so", "Thông số được chọn trên năm 2017 cho bảy mô hình", "p{4.6cm} r Y", "Mô hình & Số biến & Thông số",
            [(MODEL[m], len(v["columns"]), settings(v["params"])) for m, v in pool.items()], ". Các biến theo từng nhóm: Bảng~\\ref{tab:nc-bien}")

    # cadence
    cadence, chosen = b.csv("3_cadence_trials.csv"), b.yaml("3_selected_cadence.yaml")["chosen_cadence_days"]
    mine = cadence[cadence["role"] == "starting_model"].set_index("window")
    rows = []
    for w, r in mine.iterrows():
        name = "Không huấn luyện lại" if w == 0 else f"Mỗi {w} ngày"
        rows.append((f"\\textbf{{{name}}}" if w == chosen else name, int(r["fits"]), f"{r['fit_seconds']:.1f}", p3(r["pinball"]), pct(r["coverage_80"]),
                     *(("", "") if w == 0 else (g4(r["vs_no_retrain_gain"]), ci(r["vs_no_retrain_gain_low"], r["vs_no_retrain_gain_high"])))))
        n |= {f"nhip/{w}/pinball": p3(r["pinball"]), f"nhip/{w}/lan": int(r["fits"]), f"nhip/{w}/giay": f"{r['fit_seconds']:.1f}"}
    b.table("nhip", "Nhịp huấn luyện lại của mô hình khởi đầu trên năm 2018, trước khi chỉnh khoảng", "Y r r r r r r",
            "Huấn luyện lại & Số lần & Giây máy & Pinball & Độ phủ (\\%) & Tốt hơn không huấn luyện lại & khoảng 95\\%", rows, ". Số lần gồm cả lần đầu")
    c = mine.loc[chosen]
    need(c["vs_no_retrain_gain_low"] < 0 < c["vs_no_retrain_gain_high"], "the chosen cadence is now clearly different from no retraining")
    n |= {"nhip": chosen, "nhip/loi": f"{c['vs_no_retrain_gain']:.4f}", "nhip/khoang": ci(c["vs_no_retrain_gain_low"], c["vs_no_retrain_gain_high"])}

    # alert
    alert, level = b.csv("4_alert.csv"), str(t["alert_level"]["chosen"])
    alert["option"] = alert["option"].astype(str)
    mean = alert[alert["role"] == "decision"].set_index("option")
    rows = [("Không có cảnh báo" if o == "none" else f"\\textbf{{{o} ngày trong 28 ngày}}" if o == level else f"{o} ngày trong 28 ngày", p3(r["pinball"]), int(r["comparisons"]), int(r["switches"]),
             *(("", "") if o == "none" else (g4(r["vs_first_gain"]), ci(r["vs_first_gain_low"], r["vs_first_gain_high"])))) for o, r in mean.iterrows()]
    b.table("canh-bao", "Mức cảnh báo thử trên năm 2018, trung bình của bảy lần chạy, mỗi lần khởi đầu bằng một mô hình", "Y r r r r r",
            "Mức mở cảnh báo & Pinball & Số lần so & Số lần thay & Tốt hơn không có & khoảng 95\\%", rows, f". Chạy song song {config['threshold_study']['alert']['start_from']} ngày trong phép thử này")
    each = alert[alert["role"] != "decision"].pivot(index="start", columns="option", values=["pinball", "switches"])
    moved = each[("switches", level)].gt(0)
    need(not moved[start], "the alert now changes the real starting model")
    need(mean.loc[level, "vs_first_gain_low"] > 0, "the chosen alert is no longer clearly better than none")
    b.table("canh-bao-mo-hinh", f"Tác dụng của mức {level} ngày trong 28 ngày theo từng mô hình khởi đầu, năm 2018", "Y r r r",
            "Khởi đầu bằng & Pinball, không cảnh báo & Pinball, có cảnh báo & Số lần thay",
            [(f"\\textbf{{{MODEL[m]}}} (đang dùng)" if m == start else MODEL[m], p3(each.loc[m, ("pinball", "none")]), p3(each.loc[m, ("pinball", level)]), int(each.loc[m, ("switches", level)])) for m in pool])
    a = mean.loc[level]
    n |= {"canh-bao": level, "canh-bao/loi": f"{a['vs_first_gain']:.4f}", "canh-bao/khoang": ci(a["vs_first_gain_low"], a["vs_first_gain_high"]), "canh-bao/thay": int(moved.sum()),
          "canh-bao/thay/ten": ", ".join(MODEL[m] for m in pool if moved[m]), "canh-bao/khong/pinball": p3(mean.loc["none", "pinball"]), "canh-bao/pinball": p3(a["pinball"])}
    old = b.csv("basis/extra_alerts.csv")
    old = old[(old["year"] == "both") & (old["role"] == "decision")].set_index("value")
    n |= {"canh-bao/lan": int(old.loc["alert_upper_misses", "openings"]), "canh-bao/ngay": int(old.loc["alert_upper_misses", "opening_dates"])}
    key, rows = "after an opening, against days without an alert", []
    for k, name in OLD_ALERT.items():
        i = values[k]["intervals"][key]
        need(i["block_14"] is None or i["block_14"][0] <= 0, f"{k} is now clearly followed by worse forecasts")
        rows.append((name, int(old.loc[k, "openings"]), int(old.loc[k, "opening_dates"]), *(("", "quá ít lần mở") if i["block_14"] is None else (g4(i["gain"]), ci(*i["block_14"])))))
    b.table("canh-bao-bo", "Bảy cảnh báo của phiên bản cũ, đo trên hai năm 2017 và 2018 với bảy mô hình", "Y r r r r",
            "Cảnh báo & Số lần mở & Số ngày mở khác nhau & Pinball tăng thêm & khoảng 95\\%", rows,
            ". Pinball tăng thêm: 28 ngày sau khi mở so với ngày không có cảnh báo, cùng mô hình và cùng năm. Số âm: dự báo không kém đi")

    # shadow, gate, margin
    bad, natural = b.csv("4_shadow_defects.csv"), b.csv("4_shadow_natural.csv").set_index("shadow_days")
    bad = bad[(bad["group"] == "all") & (bad["defect"] == "all")].set_index("shadow_days")
    days = t["shadow_days"]["chosen"]
    b.table("song-song", "Số ngày chạy song song: phần mô hình hỏng vẫn lọt qua, và phần quyết định đúng giữa hai mô hình bình thường", "Y r r r",
            "Số ngày & Mô hình hỏng lọt qua & Tỷ lệ lọt (\\%) & Quyết định đúng (\\%)",
            [("Không chạy song song" if d == 0 else f"\\textbf{{{d} ngày}}" if d == days else f"{d} ngày", f"{thin(r['bad_let_through'])} trên {thin(r['bad'])}", pct(r["let_through_rate"]), pct(natural.loc[d, "correct_rate"])) for d, r in bad.iterrows()],
            ". Mô hình hỏng là bản sao cố ý làm sai")
    n |= {"song-song": days, **{f"song-song/{d}/lot": pct(r["let_through_rate"]) for d, r in bad.iterrows()}, "song-song/thu": int(bad["bad"].iloc[0]), "song-song/cap": int(natural["trials"].iloc[0])}
    gate = b.csv("4_gate.csv")
    gate = gate[(gate["group"] == "all") & (gate["defect"] == "all")].set_index("gate")["bad_let_through"].astype(int)
    n |= {f"dieu-kien/{k}": v for k, v in {"khong": gate["none"], "tot-hon": gate["better"], "nam": gate["within_5_percent"]}.items()}
    margin = b.csv("4_margin.csv")
    margin = margin[margin["role"] == "decision"].set_index("option")
    need(t["minimum_margin_percent"]["chosen"] == 0 and not (margin["vs_first_gain_low"] > 0).any(), "a margin is now clearly better than none")
    need(margin.loc[5, "vs_first_gain_high"] < 0, "a margin of 5% is no longer clearly worse")
    n["muc-hon/5"] = f"{margin.loc[5, 'vs_first_gain']:.4f}"

    # interval
    calibration, window = b.csv("4_calibration.csv").set_index("window_days"), str(t["calibration_window_days"]["chosen"])
    calibration.index = calibration.index.astype(str)
    b.table("chinh-khoang", "Chỉnh khoảng dự báo của mô hình khởi đầu trên năm 2018", "Y r r r r", "Số ngày dùng để chỉnh & Pinball & Độ phủ (\\%) & Ngày vượt & Độ rộng",
            [("Không chỉnh" if w == "none" else f"\\textbf{{{w} ngày}}" if w == window else f"{w} ngày", p3(r["pinball"]), pct(r["coverage_80"]), int(r["days_above"]), f"{r['mean_width']:.1f}")
             for w, r in ((w, calibration.loc[w]) for w in ("none", "28", "56", "112"))])
    far = b.csv("basis/calibration_days.csv")
    far = far[far["role"] == "decision"].assign(option=lambda x: x["option"].astype(str)).set_index("option")["distance_from_nominal"]
    n |= {"chinh": window, "chinh/khong/phu": pct(calibration.loc["none", "coverage_80"]), "chinh/phu": pct(calibration.loc[window, "coverage_80"]), "chinh/khong/pinball": p3(calibration.loc["none", "pinball"]),
          "chinh/pinball": p3(calibration.loc[window, "pinball"]), "chinh/xa": pct(far[window]), "chinh/khong/xa": pct(far["none"]),
          "chinh/rong": f"{100 * (calibration.loc[window, 'mean_width'] / calibration.loc['none', 'mean_width'] - 1):.0f}"}

    # input check
    ratio, limit = b.csv("basis/extreme_value_ratio.csv").set_index("option"), values["extreme_value_ratio"]["chosen"]
    b.table("so-khac-thuong", "Mức coi một số là cao khác thường, thử trên số liệu 2016--2018", "Y r r", "Cao hơn mức nền & Số thật bị báo nhầm & Số gõ thừa một số 0 bị phát hiện",
            [(f"\\textbf{{{o:g} lần}}" if o == limit else f"{o:g} lần", f"{int(r['false_alarms'])} trên {int(r['real_days'])}", f"{int(r['typed_zeros_caught'])} trên {int(r['typed_zeros'])}") for o, r in ratio.iterrows()],
            ". Mức nền: trung bình 90 ngày trước đó")
    x = ratio.loc[limit]
    n |= {"khac-thuong": f"{limit:g}", "khac-thuong/nham": int(x["false_alarms"]), "khac-thuong/ngay": int(x["real_days"]), "khac-thuong/bat": int(x["typed_zeros_caught"])}

    # the other comparisons, one line for each option
    names = {"lag_1": "Dùng nhu cầu ngày hôm trước", "level_window": "Số ngày của mức nền", "recent_mean_days": "Số ngày của trung bình gần đây", "short_lags": "Các ngày trước đó được thêm",
             "holiday_side_days": "Số ngày quanh kỳ lễ", "calibration_gamma": "Tốc độ tự đổi mức chỉnh ($\\gamma$)", "monitor_days": "Số ngày đếm ngày vượt", "compare_days": "Số ngày so bảy mô hình",
             "schedule_start": "Dời ngày bắt đầu lịch", "missing_day_fill": "Ngày lấy số để điền tạm"}
    word = {"none": "không dùng", "median of the same weekday": "trung vị cùng thứ", "1": "1", "[2]": "2", "[2, 3, 4, 5, 6]": "2 đến 6"}
    current = {"lag_1": "có", "short_lags": "2 và 3"}
    rows = []
    for k, name in names.items():
        v = values[k]
        for i, o in enumerate(v["intervals"]):
            gain, low, high = against(k, o)
            state = "tốt hơn rõ" if low > 0 else "kém rõ" if high < 0 else "chưa phân biệt"
            rows.append((name if i == 0 else "", current.get(k, v["chosen"]) if i == 0 else "", word.get(o, o), g4(gain), ci(low, high), state))
    need(not any(r[-1] == "tốt hơn rõ" for r in rows), "another option is now clearly better than a value in use")
    b.table("so-bo-sung", "Các phép so bổ sung: đổi giá trị đang dùng sang giá trị khác", "p{3.7cm}p{1.3cm}p{2.2cm}rrp{2.3cm}", "Giá trị & Đang dùng & Đổi thành & Tốt hơn & khoảng 95\\% & Kết luận", rows,
            ". Tốt hơn: mức giảm pinball khi đổi; với $\\gamma$ là mức độ phủ gần 80\\% hơn. Số âm: kém hơn", long=True)

    changed = {}
    for name in ("seeds", "draws", "confidence_percent"):
        d = b.csv(f"basis/{name}.csv")
        changed[name] = d.loc[d["changed"], "decision"].nunique(), d["decision"].nunique()
    seeds = b.csv("basis/seeds.csv")
    seeds = seeds[(seeds["draws"] == 10000) & (seeds["decision"] == "shadow_days")].drop_duplicates("seed")["chosen"].astype(str)
    lag, bracket = b.csv("basis/extra_lag_1.csv"), b.csv("basis/interval_percent.csv")
    lag = lag[(lag["role"] == "decision") & (lag["option"] != "1")].iloc[0]
    bracket = bracket[bracket["role"] == "decision"].set_index("option")["distance_from_nominal"]
    boot = config["thesis_study"]["bootstrap"]
    n |= {"phep-so/tong": int(b.yaml("basis/extra_verdicts.yaml")["chance"].split()[0]), "thong-ke/doi": changed["seeds"][0], "thong-ke/quyet-dinh": changed["seeds"][1], "hat-giong/21": int((seeds == "21").sum()), "hat-giong": len(seeds), "lag1/phan-tram": f"{-lag['vs_current_gain_pct']:.1f}",
          "phep-so/bo-sung": sum(b.yaml("basis/extra_verdicts.yaml")["comparisons"][k]["planned"] for k in ("trees", "lag 1", "missing day", "alerts")), "phep-so/cay": b.yaml("basis/extra_verdicts.yaml")["comparisons"]["trees"]["planned"],
          "khoi": boot["block_days"], "mau": thin(boot["draws"]), "hat": boot["seed"],
          "cua-so-so/mat": f"{-against('compare_days', '14')[0]:.4f}", "goc": len(pd.date_range(config["threshold_study"]["origins"]["start"], config["threshold_study"]["origins"]["end"], freq="7D"))}
    need(all(against("compare_days", o)[2] < 0 for o in ("14", "56", "84")), "another comparison window is no longer clearly worse")

    level_gain = {o: against("level_window", o) for o in ("none", "28", "56", "180", "365")}
    need(all(i["block_14"][0] <= 0 <= i["block_14"][1] for i in values["interval_percent"]["intervals"].values()), "another width of the interval is now clearly closer to its nominal coverage")
    need([o for o, i in level_gain.items() if i[2] < 0] == ["28", "56"], "the comparison of the level changed")
    rest = {"lap-lai": against("recheck_days", "14")[0] == against("recheck_days", "56")[0] == 0}
    need(rest["lap-lai"], "the distance between two comparisons now matters")
    others = listed(MODEL[m] for m in pool if m != start)
    rows = [
        ("Mô hình khởi đầu: hồi quy phân vị tuyến tính", f"{others}; trung bình 7 ngày", f"Pinball {n[f'mo-hinh/{start}/pinball']}, thấp nhất. Kém rõ: {n['mo-hinh/kem-ro']}; năm mô hình còn lại chưa phân biệt được. Thấp hơn trung bình 7 ngày {n['mo-hinh/hon-ma7']}\\%", "Chỉ học quan hệ tuyến tính"),
        ("Nhu cầu ngày hôm trước là biến bắt buộc", "Bỏ biến này", f"Bỏ đi thì pinball tăng {n['lag1/phan-tram']}\\%, kém rõ", "Số của hôm trước đến muộn thì dự báo cũng muộn"),
        ("Mức nền là trung bình 90 ngày", "Không dùng; 28, 56, 180, 365 ngày", "Thấp nhất trong các mức thử. Tốt hơn rõ mức 28 và 56 ngày; chưa phân biệt với ba cách còn lại. Lựa chọn thực tế", "Chậm theo kịp khi nhu cầu đổi mức"),
        (f"Huấn luyện lại {chosen} ngày một lần", "Mỗi 1, 3, 7, 30 ngày; không huấn luyện lại", f"Chưa tốt hơn rõ so với không huấn luyện lại (giảm {n['nhip/loi']}). Lấy nhịp thưa nhất không kém rõ nhịp tốt nhất. Lựa chọn thực tế", f"{n[f'nhip/{chosen}/lan']} lần huấn luyện trong năm 2018, tính cả lần đầu"),
        (f"Cảnh báo khi {level} trong 28 ngày vượt cận trên", "Không cảnh báo; 4, 5, 6, 8 ngày", f"Giảm {n['canh-bao/loi']}, trung bình của bảy lần chạy. Không lần nào thay được mô hình khởi đầu thật", "Căn cứ chỉ từ một đợt cảnh báo"),
        ("So bảy mô hình trên 28 ngày gần nhất", "14, 56, 84 ngày", f"Các mức khác kém rõ, {n['cua-so-so/mat']}", "Cùng một đợt cảnh báo ở trên"),
        (f"Chạy song song {days} ngày", "0, 7, 14, 21, 42 ngày", f"Mô hình hỏng lọt qua giảm từ {n['song-song/0/lot']}\\% xuống {n[f'song-song/{days}/lot']}\\%. Mức 21 ngày gần như ngang ({n['song-song/21/lot']}\\%)", "Thay mô hình chậm bốn tuần"),
        ("Hai lần so cách nhau ít nhất 28 ngày", "14, 56 ngày", "Kết quả như nhau. Quy ước, để hai lần so không dùng chung ngày", "Phải chờ nếu cảnh báo mở lại sớm"),
        ("Mô hình mới phải tốt hơn, không cần hơn thêm bao nhiêu", "Hơn ít nhất 1, 2, 5\\%", "Không mức nào tốt hơn rõ; mức 5\\% kém rõ", "Có thể thay vì một chênh lệch nhỏ"),
        ("Bỏ cổng chất lượng dung sai 5\\%", "Không điều kiện; dung sai 5\\%", f"Trong {thin(n['song-song/thu'])} bản sao hỏng, lọt qua {thin(gate['none'])} khi không có điều kiện, {gate['within_5_percent']} khi dung sai 5\\%, {gate['better']} khi phải tốt hơn. Đo sau khi đã quyết định", "Mô hình ngang nhau không được thay"),
        (f"Chỉnh khoảng bằng {window} ngày gần nhất", "Không chỉnh; 28, 84, 112 ngày", f"Độ phủ từ {n['chinh/khong/phu']}\\% lên {n['chinh/phu']}\\%. Trung bình bảy mô hình thì chưa phân biệt. Lựa chọn thực tế", f"Khoảng rộng thêm {n['chinh/rong']}\\%, pinball từ {n['chinh/khong/pinball']} lên {n['chinh/pinball']}"),
        (f"Hỏi lại số bằng 0 hoặc cao hơn {limit:g} lần mức nền", "1.5, 2, 3 lần", f"Không báo nhầm trên {n['khac-thuong/ngay']} ngày; phát hiện {n['khac-thuong/bat']} trên {int(x['typed_zeros'])} số gõ thừa một số 0", "Bỏ sót khi số thật nhỏ"),
        ("Điền tạm ngày thiếu bằng số của 7 ngày trước", "Ngày liền trước; trung vị cùng thứ", "Không cách nào tốt hơn rõ", "Số điền tạm vẫn là số đoán"),
        ("Khoảng dự báo 80\\%", "50, 90, 95\\%", "Độ phủ thật đều gần mức đã định, chưa phân biệt. Quy ước", "Cứ mười ngày có khoảng hai ngày nằm ngoài"),
        (f"Khoảng tin cậy: khối {boot['block_days']} ngày, {n['mau']} lần lấy mẫu", "Khối 1, 7, 28 ngày; 1\\,000 và 50\\,000 lần; mười hạt giống", f"Đổi hạt giống làm đổi {n['thong-ke/doi']} trong {n['thong-ke/quyet-dinh']} quyết định, đều về số ngày chạy song song. Quy ước", f"{n['hat-giong/21']} trong {n['hat-giong']} hạt giống chọn 21 thay vì 28 ngày"),
    ]
    b.table("quyet-dinh", "Các giá trị của hệ thống: đã so với gì, kết quả và cái giá", "p{3.5cm}p{3.1cm}p{4.7cm}p{3.0cm}", "Quyết định & Đã so với & Kết quả & Cái giá", rows, ". Kém rõ, tốt hơn rõ: khoảng tin cậy 95\\% không chứa 0", long=True)
    need(len(worse) == 1 and all(k in {"shadow_days"} or "shadow" in k for k in b.csv("basis/seeds.csv").query("changed")["decision"].unique()), "the sentence on models or on seeds no longer holds")

    f, th, po = config["thesis_study"], config["threshold_study"], config["policy_study"]
    rows = [("Phân vị", listed(f["quantiles"]), "Quy ước, có so với khoảng 50, 90 và 95\\%"), ("Mức nền (ngày)", f["features"]["level_window"], "Lựa chọn thực tế sau khi so"),
            ("Số ngày tối thiểu để tính mức nền", f["features"]["level_min_periods"], "Giữ trọn Tết 2016 trong phần học; mức 14 cho cùng kết quả"),
            ("Nhịp huấn luyện lại khi chọn biến và mô hình (ngày)", f["development_refit_days"], "Không đổi mô hình đứng đầu ở năm nhịp đã thử"),
            ("Nhịp huấn luyện lại khi vận hành (ngày)", chosen, "Lựa chọn thực tế sau khi so"), ("Mức mở cảnh báo (ngày vượt cận trên)", level, "So sánh năm 2018, dựa trên một đợt"),
            ("Số ngày đếm ngày vượt", th["monitor_days"], "Giữ lại sau khi so với 14 và 56"), ("Số ngày so bảy mô hình", th["monitor_days"], "So sánh năm 2018, dựa trên cùng đợt"),
            ("Khoảng cách giữa hai lần so (ngày)", th["recheck_days"], "Quy ước; 14 và 56 cho cùng kết quả"), ("Chạy song song (ngày)", days, "So sánh năm 2018; 21 ngày gần như ngang"),
            ("Mức hơn tối thiểu (\\%)", t["minimum_margin_percent"]["chosen"], "Không mức nào khác tốt hơn rõ"), ("Số ngày chỉnh khoảng; $\\gamma$", f"{window}; {po['calibration_gamma']:g}", "Lựa chọn thực tế; $\\gamma$ lớn hơn 0 không tốt hơn"),
            ("Mức số cao khác thường (lần mức nền)", f"{limit:g}", "Mức nhỏ nhất trong danh sách không báo nhầm"), ("Điền tạm ngày thiếu", f"{po['fill_from_days_before']} ngày trước", "Giữ lại sau khi so"),
            ("Khối, số lần lấy mẫu, hạt giống", f"{boot['block_days']}; {n['mau']}; {boot['seed']}", f"Quy ước; báo kèm khối {listed(boot['sensitivity_block_days'])} ngày"),
            ("Sai số cho phép khi tính lại", f"$10^{{{len(str(round(1 / po['agreement_tolerance']))) * -1 + 1}}}$", "Lớn hơn sai số làm tròn, nhỏ hơn chênh lệch giữa hai mô hình bất kỳ"),
            ("Ngày đưa lỗi vào trong tháng", values["fault_day_of_month"]["chosen"], "Quy ước; ngày 1, 8 và 22 phát hiện thêm một số gõ thừa một số 0")]
    b.table("tham-so", "Giá trị đang dùng, đọc từ tệp cấu hình và kết quả nghiên cứu", "Y p{3.0cm} p{6.2cm}", "Tham số & Giá trị & Căn cứ", rows, " và \\code{configs/public}. Căn cứ đầy đủ: \\code{configs/public/decisions.yaml}")
    b.chosen = {"alert_level": int(level), "cadence_days": chosen, "shadow_days": days, "calibration_days": int(window), "extreme_value_ratio": limit}
    return b


# --- 2. one year through the nightly loop ------------------------------------------------------------------------------
def policies(folder, chosen, prefix=None):
    b = Source(folder, POLICY_FILES, "vh")
    s = b.yaml("study.yaml")
    v, m = s["values"], b.csv("metrics.csv").set_index("policy")
    b.year, b.values = pd.Timestamp(v["start"]).year, v
    b.prefix, year = prefix or f"vh{b.year}", b.year
    need(not len(b.csv("differences.csv")), f"{folder}: the loop and the replay disagree")
    need(OLD_AVERAGE not in m.index, f"{folder} is from before protocol change 54: its metrics.csv says {OLD_AVERAGE!r} instead of {AVERAGE!r}, and its comparisons.csv cannot say that no difference occurred. "
         "Run tools/run_policy_study.py again, then the fault study on it")
    need(set(m.index) == {*v["policies"], AVERAGE}, f"{folder}: metrics.csv lacks a policy")
    need(m["days"].eq(v["calendar"]["scored_days"]).all(), f"{folder}: not every day has a score")
    for k, x in chosen.items():
        need(v[k] == x, f"{folder}: {k} is {v[k]}, but reports/thesis_study chose {x}")
    need(set(v["policies"].values()) <= KIND.keys() and {"once", "scheduled", "pool"} <= set(v["policies"].values()), f"{folder}: unknown policies, or not all of the three main ones: {v['policies']}")
    pairs = b.csv("comparisons.csv")[["policy", "against"]].apply(tuple, axis=1).tolist()
    need(sorted(pairs) == sorted(map(tuple, v["comparisons"])), f"{folder}: comparisons.csv does not have the comparisons that were declared")
    v["policies"] = dict(sorted(v["policies"].items(), key=lambda x: list(KIND).index(x[1])))  # study.yaml has them by name, the tables from the simplest on
    b.names = {p: f"{p}, {KIND[k]}" for p, k in v["policies"].items()} | {AVERAGE: MODEL["ma7"]}
    n, days = b.numbers, v["calendar"]["scored_days"]
    n |= {"ngay": days, "commit": s["commit"][:12], "du-lieu": s["data_sha256"][:12]}
    rows = []
    for p, name in b.names.items():
        r, key = m.loc[p], "tb7" if p == AVERAGE else p
        rows.append((name, p3(r["pinball"]), f"{r['mae']:.2f}", pct(r["coverage_80"]), int(r["days_above"]), int(r["days_below"]), f"{r['mean_width']:.1f}"))
        n |= {f"{key}/pinball": p3(r["pinball"]), f"{key}/mae": f"{r['mae']:.2f}", f"{key}/phu": pct(r["coverage_80"]), f"{key}/tren": int(r["days_above"]), f"{key}/rong": f"{r['mean_width']:.1f}"}
    b.table("chinh-sach", f"Các cách vận hành trên {days} ngày của năm {year}, chấm trên khoảng người dùng nhìn thấy", "Y r r r r r r", "Cách vận hành & Pinball & MAE & Độ phủ (\\%) & Ngày vượt & Ngày dưới & Độ rộng", rows,
            ". Ngày vượt, ngày dưới: thực tế nằm trên, nằm dưới khoảng")
    rows = []
    for r in b.csv("comparisons.csv").itertuples():
        need(r.verdict in VERDICT, f"{folder}: comparisons.csv has an unknown verdict for {r.policy} against {r.against}: {r.verdict!r}")
        verdict, possible = VERDICT[r.verdict]
        need(possible(r), f"{folder}: the verdict of {r.policy} against {r.against}, {r.verdict!r}, contradicts its interval")
        rows.append((f"{r.policy} so với {r.against}", g4(r.gain), ci(r.gain_low, r.gain_high), ci(r.gain_low_block7, r.gain_high_block7), ci(r.gain_low_block28, r.gain_high_block28), verdict))
        n |= {f"{r.policy}-{r.against}": f"{abs(r.gain):.4f}", f"{r.policy}-{r.against}/dau": f"${r.gain:.4f}$", f"{r.policy}-{r.against}/khoang": ci(r.gain_low, r.gain_high), f"{r.policy}-{r.against}/ket-luan": verdict}
    b.table("chenh-lech", f"Mức giảm pinball giữa các cách vận hành năm {year} và khoảng tin cậy 95\\% theo độ dài khối", "Y r r r r p{2.4cm}", "Cặp & Mức giảm & 14 ngày & 7 ngày & 28 ngày & Kết luận", rows, ". Số dương: cách nêu trước tốt hơn")
    count = {"canh-bao": "alerts", "ngay-canh-bao": "alert_days", "so": "comparisons", "de-xuat": "proposals", "thay": "switches", "xac-nhan": "confirmations", "huan-luyen": "fits_in_the_year"}
    for p in v["policies"]:
        n |= {f"{p}/{k}": int(m.loc[p, c]) for k, c in count.items()} | {f"{p}/giay": f"{m.loc[p, 'fit_seconds_in_the_year']:.1f}", f"{p}/ca-nam": f"{m.loc[p, 'evening_seconds'] / 60:.1f}", f"{p}/ngay-chay": int(m.loc[p, "evenings_timed"])}
    lines = [("Số lần cảnh báo mở", "alerts", 0), ("Số ngày cảnh báo mở", "alert_days", 0), ("Số lần so bảy mô hình", "comparisons", 0), ("Số lần đề xuất mô hình khác", "proposals", 0), ("Số lần thay mô hình", "switches", 0),
             ("Số thật phải xác nhận", "confirmations", 0), ("Số lần huấn luyện trong năm", "fits_in_the_year", 0), ("Giây máy huấn luyện trong năm", "fit_seconds_in_the_year", 1), (f"Giây máy cho {days if days == 365 else v['calendar']['forecast_days']} đêm", "evening_seconds", 0)]
    b.table("hoat-dong", f"Việc hệ thống đã làm trong năm {year}, không có lỗi được đưa vào", "Y " + "r " * len(v["policies"]), "Mục & " + " & ".join(v["policies"]), [(name, *(f"{m.loc[p, c]:.{d}f}" for p in v["policies"])) for name, c, d in lines],
            ". " + "; ".join(b.names[p] for p in v["policies"]) + ". Lần huấn luyện đầu tiên không tính")
    monthly = b.csv("monthly.csv")
    once, best = next(p for p, k in v["policies"].items() if k == "once"), next(p for p, k in v["policies"].items() if k == "pool")
    at = monthly.set_index(["policy", "month"])
    months = sorted(monthly["month"].unique())
    need(len(months) == v["calendar"]["months"], f"{folder}: monthly.csv lacks a month")
    b.table("thang", f"Kết quả theo tháng năm {year}: {once} ({KIND['once']}) và {best} ({KIND['pool']})", "Y r r r r r r",
            f"Tháng & \\multicolumn{{2}}{{r}}{{Pinball}} & \\multicolumn{{2}}{{r}}{{Độ phủ (\\%)}} & \\multicolumn{{2}}{{r}}{{Ngày vượt}}\\\\\n & {once} & {best} & {once} & {best} & {once} & {best}",
            [(int(x[5:]), *(p3(at.loc[(p, x), "pinball"]) for p in (once, best)), *(pct(at.loc[(p, x), "coverage_80"]) for p in (once, best)), *(int(at.loc[(p, x), "days_above"]) for p in (once, best))) for x in months])
    n |= {f"{p}/thang{int(x[5:])}/{k}": f(at.loc[(p, x), c]) for p in (once, best) for x in months for k, c, f in (("phu", "coverage_80", pct), ("pinball", "pinball", p3), ("tren", "days_above", int))}
    e = b.csv("events.csv")
    for p in v["policies"]:
        n[f"{p}/su-kien"] = len(e[e["policy"] == p])
    return b


# --- 3. faults put into that year ----------------------------------------------------------------------------------------
def faults(folder, run, policy_hash):
    b = Source(folder, FAULT_FILES, f"{run.prefix}-loi")
    s, criteria = b.yaml("study.yaml"), b.csv("criteria.csv")
    last = criteria.iloc[-1]
    need(last["goal"] == "Cả bảng" and last["result"] in ("passed", "failed"), f"{folder} is not marked complete: the last row of criteria.csv says {last['goal']!r}, {last['result']!r}")
    need(str(s["day_of_the_month"]).startswith("main"), f"{folder} is not the main fault study: {s['day_of_the_month']}")
    need(s["policy_study"]["content_sha256"] == policy_hash, f"{folder} was not made from {run.folder} as it is now")
    n, table, kinds = b.numbers, b.csv("summary.csv"), run.values["policies"]
    once, others = next(p for p, k in kinds.items() if k == "once"), [p for p, k in kinds.items() if k != "once"]
    led = [p for p, k in kinds.items() if k in ("scheduled", "pool")]  # B and C: the sentences of the report speak of these two
    main = table[table["check"] == table["policy"].map({p: "weekly" if p == once else "system" for p in kinds})].set_index(["fault", "policy"])
    need(set(main.index) == {(f, p) for f in FAULT for p in kinds}, f"{folder}: summary.csv lacks a fault or a policy")

    def row(r):
        return f"{int(r['recovered'])}/{int(r['injected'])}", int(r["wrong_days"]), int(r["missing_days"]), f"{r['total_deviation']:.0f}", int(r["manual_actions"])

    rows = []
    for f, name in FAULT.items():
        for i, p in enumerate(kinds):
            r = main.loc[(f, p)]
            rows.append((name if i == 0 else "", p, "" if f == "outage" else f"{int(r['blocked'])}/{int(r['injected'])}", *row(r)))
            n |= {f"{f}/{p}/{k}": x for k, x in zip(("khoi-phuc", "sai", "thieu", "lech", "thao-tac"), row(r))} | ({} if f == "outage" else {f"{f}/{p}/chan": f"{int(r['blocked'])}/{int(r['injected'])}"})
    for i, p in enumerate(kinds):
        mine = main.xs(p, level="policy")
        total = mine[["recovered", "injected", "wrong_days", "missing_days", "total_deviation", "manual_actions"]].sum()
        rows.append(("\\textbf{Cộng}" if i == 0 else "", p, "", *row(total)))
        n |= {f"{p}/{k}": x for k, x in zip(("khoi-phuc", "sai", "thieu", "lech", "thao-tac"), row(total))} | {f"{p}/dua-vao": int(total["injected"])}
    b.table("bang", f"Kết quả khi đưa lỗi vào năm {run.year}, tính trên mọi lần đưa lỗi", "p{2.9cm} l r r r r r r",
            "Lỗi & Cách & Chặn được & Khôi phục & Dự báo sai & Dự báo thiếu & Tổng độ lệch & Thao tác", rows,
            f". {once}: {KIND['once']}; " + "; ".join(f"{p}: {KIND[k]}" for p, k in kinds.items() if p != once), long=True)
    verdict = b.csv("verdicts.csv")
    at = verdict[verdict["fault"] != "total"].set_index(["fault", "policy"])["verdict"]
    need(set(at.index) == {(f, p) for f in FAULT for p in others} and at.isin(FAULT_VERDICTS).all(), f"{folder}: verdicts.csv lacks a verdict")
    b.table("ket-luan", f"So với {once} ({KIND['once']}): mức thiệt hại theo từng loại lỗi, năm {run.year}", "Y " + "p{2.5cm} " * len(others), "Lỗi & " + " & ".join(others),
            [(name, *(at[(f, p)] for p in others)) for f, name in FAULT.items()], ". Quy tắc: xét số lần khôi phục, số dự báo sai hoặc thiếu, và tổng độ lệch")
    a, rows = table[(table["policy"] == once) & (table["fault"] != "outage")], []
    for check, name in CHECK.items():
        mine = a[a["check"] == check]
        need(len(mine) == len(FAULT) - 1, f"{folder}: summary.csv lacks the {check} check")
        total = mine[["recovered", "injected", "wrong_days", "missing_days", "total_deviation", "manual_actions"]].sum()
        routine = int(mine["routine_checks_in_the_year"].iloc[0])
        rows.append((f"Kiểm tra {name}", routine, *row(total)))
        n |= {f"{once}/{check}/{k}": x for k, x in zip(("khoi-phuc", "sai", "thieu", "lech", "thao-tac"), row(total))} | {f"{once}/{check}/dinh-ky": routine}
    b.table("kiem-tra", f"Cách {once} phụ thuộc vào nhịp kiểm tra được giả định, năm lỗi số liệu, năm {run.year}", "Y r r r r r r",
            "Nhịp & Lần kiểm tra định kỳ & Khôi phục & Dự báo sai & Dự báo thiếu & Tổng độ lệch & Thao tác", rows, ". Lần kiểm tra định kỳ không nằm trong cột thao tác")
    judged, rows = criteria.iloc[:-1], []
    judged = judged[judged["result"].isin(["passed", "failed"])]
    for goal, g in judged.groupby("goal", sort=False):
        at = g.set_index("policy")
        rows.append((tex(goal), *(f"{int(at.loc[p, 'hits'])}/{int(at.loc[p, 'of'])}, {RESULT[at.loc[p, 'result']]}" if p in at.index else "không xét" for p in kinds)))
    b.table("tieu-chi", f"Các tiêu chí có đạt hoặc không đạt, năm {run.year}", "Y " + "p{1.9cm} " * len(kinds), "Tiêu chí & " + " & ".join(kinds), rows)
    stops = b.csv("false_stops.csv")
    gap = stops["why"].eq("real gap")
    n |= {"tieu-chi": f"{int(last['hits'])}/{int(last['of'])}", "tieu-chi/ket-luan": RESULT[last["result"]],
          "bao-nham": stops.loc[~gap, "night"].nunique(), "thieu-that": stops.loc[gap, "day"].nunique(),
          "lan-dua": int(main.xs(once, level="policy")["injected"].sum())}
    cases = b.csv("cases.csv")
    missed = cases[(cases["policy"] == led[-1]) & (cases["fault"] == "one zero too many") & cases["blocked"].ne(True) & cases["not_injected"].isna()].drop_duplicates("fault_day")
    n["lot"] = len(missed)
    n["lot/ngay"] = ", ".join(pd.to_datetime(missed["fault_day"]).dt.strftime("%d/%m/%Y")) or "không có"
    n["lot/so"] = ", ".join(f"{x:.0f}" for x in missed["real_demand_of_missed"]) or "không có"
    n["ngat/kip"] = int(cases.loc[cases["fault"] == "outage", "next_day_forecast"].eq("right").sum())
    # A sentence of the report holds only while its number exists: with other results xelatex stops at \so{.../cau/...}.
    typo, data = "one zero too many", [f for f in FAULT if f != "outage"]

    def at(f, p, k):
        return float(main.loc[(f, p), k])

    def lost(f, p):
        return at(f, p, "wrong_days") + at(f, p, "missing_days")

    work = {p: main.xs(p, level="policy")["manual_actions"].sum() for p in kinds}
    drift = [a.loc[a["check"] == c, "total_deviation"].sum() for c in CHECK]
    n |= {f"cau/{name}": "" for name, true in {
        "ngat": all(at("outage", p, "recovered") <= at("outage", once, "recovered") and lost("outage", p) >= lost("outage", once) for p in led),
        "thao-tac": all(work[p] > work[once] for p in led),
        "go-thua": all(lost(typo, p) > lost(typo, once) and at(typo, p, "total_deviation") < at(typo, once, "total_deviation") for p in led),
        "chan-du": all(at(f, p, "blocked") == at(f, p, "injected") for f in data if f != typo for p in led),
        "it-hon": all(lost(f, p) < lost(f, once) for f in data if f != typo for p in led),
        "nhip": drift[0] < drift[1] < drift[2],
        "kip": n["ngat/kip"] == 0 and all(at("outage", p, "recovered") == at("outage", p, "injected") for p in kinds),
        "khong-bao-nham": n["bao-nham"] == 0}.items() if true}
    script = b.csv("script_time.csv").iloc[0]
    n["kich-ban/giay"] = f"{script['night_seconds']:.1f}"
    return b


def other_days(folders, run, policy_hash):
    """The same faults on other days of the month: a table of its own, one column per day. Nothing is added up over days."""
    found = {}
    for folder in folders:
        b = Source(folder, ("study.yaml", "summary.csv", "verdicts.csv", "criteria.csv"), f"{run.prefix}-loi-ngay")
        s, last = b.yaml("study.yaml"), b.csv("criteria.csv").iloc[-1]
        need(last["goal"] == "Cả bảng" and last["result"] in ("passed", "failed"), f"{folder} is not marked complete: the last row of criteria.csv says {last['goal']!r}, {last['result']!r}")
        need(str(s["day_of_the_month"]).startswith("secondary"), f"{folder} is not a fault study of another day: {s['day_of_the_month']}")
        need(s["policy_study"]["content_sha256"] == policy_hash, f"{folder} was not made from {run.folder} as it is now")
        day = int(s["fault_day_of_month"])
        need(day not in found, f"two fault studies of day {day}")
        found[day] = b
    kinds, days = run.values["policies"], sorted(found)
    led = [p for p, k in kinds.items() if k in ("scheduled", "pool")]  # S1 and S2 are not run on these days
    cells = {}
    for day, b in found.items():
        blocked = b.csv("summary.csv").query("check == 'system'").set_index(["fault", "policy"])
        verdict = b.csv("verdicts.csv").set_index(["fault", "policy"])["verdict"]
        for f in FAULT:
            for p in led:
                need((f, p) in blocked.index and verdict.get((f, p)) in FAULT_VERDICTS, f"{b.folder}: no result of {p} for {f}")
                r = blocked.loc[(f, p)]
                cells[(f, p, day)] = verdict[(f, p)] + ("" if f == "outage" else f"; chặn {int(r['blocked'])}/{int(r['injected'])}")
    out = Source(found[days[0]].folder, (), f"{run.prefix}-loi-ngay")
    out.inputs = {f"{b.shown}/{n}": h for _, b in sorted(found.items()) for n, h in b.inputs.items()}
    out.table("bang", f"Kết luận khi đưa lỗi vào ngày khác trong tháng, năm {run.year}, so với cách kiểm tra hằng tuần", "Y l " + "p{3.3cm} " * len(days), "Lỗi & Cách & " + " & ".join(f"Ngày {d}" for d in days),
              [(name if i == 0 else "", p, *(cells[(f, p, d)] for d in days)) for f, name in FAULT.items() for i, p in enumerate(led)], ". Phép thử phụ, mỗi ngày đọc riêng")
    return out


# --- 4. the table of the engineers -----------------------------------------------------------------------------------------
def engineers(folder, run, fault_run):
    """tools/engineer_table.py made the conclusions; here they are only set in LaTeX."""
    b = Source(folder, ENGINEER_FILES, f"{run.prefix}-ky-su")
    aspects, trace, said = b.csv("aspects.csv"), b.csv("traceability.csv"), b.csv("sentences.csv")
    for t in (aspects, trace, said):
        need(len(t) and t["status"].eq(FINAL).all(), f"{folder} is a trial, not a result")
    origin = (folder / "aspects.md").read_text(encoding="utf-8")
    for of in (run, fault_run):
        need((of.folder / "seal.json").is_file() and sha256(of.folder / "seal.json") in origin, f"{folder} was not made from {of.folder} as it is now")
    kinds = run.values["policies"]
    once, others = next(p for p, k in kinds.items() if k == "once"), [p for p, k in kinds.items() if k != "once"]
    led = [p for p, k in kinds.items() if k in ("scheduled", "pool")]
    aspects["row"], aspects["fault"] = aspects["row"].astype(str), aspects["fault"].fillna("")
    keys = list(dict.fromkeys(zip(aspects["row"], aspects["fault"])))
    at = aspects.set_index(["row", "fault", "policy"])
    need(at.index.is_unique and set(at.index) == {(*k, p) for k in keys for p in others}, f"{folder}: aspects.csv lacks a policy or has a row twice")

    def shown(v):
        return f"{v:.0f}" if float(v).is_integer() else f"{v:.3f}" if abs(v) < 10 else f"{v:.1f}"

    def aspect(k):
        return tex(at.loc[(*k, led[0]), "aspect"] + (f": {k[1]}" if k[1] else ""))

    def judged(r):
        away = "" if pd.isna(r["against"]) or r["against"] == once else f" (so với {tex(str(r['against']))})"
        amount = "" if pd.isna(r["gain"]) else f" ${r['gain']:.3f}$" + ("" if pd.isna(r["gain_low"]) else f" $[{r['gain_low']:.3f};\\,{r['gain_high']:.3f}]$")
        return f"\\textbf{{{tex(r['conclusion'])}}}{away}{amount}"

    def compact(group, p):
        mine = group[group["policy"] == p]
        r = mine.iloc[0]
        if mine["fault"].ne("").any():
            conclusions = mine.groupby("conclusion", sort=False)["fault"].agg(list)
            return "; ".join(tex(f"{verdict} ({', '.join(names)})" if len(conclusions) > 1 and len(names) == 1
                                 else f"{verdict} ({len(names)} loại lỗi)") for verdict, names in conclusions.items())
        value, base = json.loads(r[p]), json.loads(r[once])
        if r["row"] in ("8", "9"):
            unit = " giây" if r["row"] == "9" else ""
            pair = [" / ".join(shown(x) for x in d.values()) + unit for d in (value, base)]
            return f"{tex(r['conclusion'])}. {pair[0]} so với {pair[1]}"
        activity = f". {int(value['cảnh báo'])} cảnh báo, {int(value['đổi'])} lần đổi" if r["row"] == "7" and p == led[-1] else ""
        return judged(r) + activity

    conditions = {"3": "khi sửa ngay trong tối", "4a": "khi B và C chờ đến sáng thứ Hai", "4b": "khi A kiểm tra mỗi tối",
                  "8": "khi dữ liệu đúng / do lỗi; A kiểm tra hằng tuần"}
    b.table("tom-tat", f"Chín khía cạnh khi so B và C với A, năm {run.year}", "p{4cm} Y Y",
            "Khía cạnh & " + " & ".join(led),
            [(tex(f"{key}. {group['aspect'].iloc[0]}" + (f" ({conditions[key]})" if key in conditions else "")),
              *(compact(group, p) for p in led)) for key, group in aspects.groupby("row", sort=False)],
            ". Số dương: cách nêu trước tốt hơn. Mức gần độ phủ 80\\% tính bằng điểm phần trăm. Khoảng tin cậy 95\\%")

    rows = []
    for k in keys:
        first = at.loc[(*k, led[0])]
        cells = ["; ".join(f"{tex(name)} {shown(v)}" for name, v in json.loads(first[p]).items()) or "không có số" for p in (once, *led)]
        rows.append((aspect(k), *cells, *(judged(at.loc[(*k, p)]) for p in led)))
    b.table("bang", f"MLOps so với cách làm đơn giản theo từng khía cạnh, năm {run.year}", "p{2.1cm}p{2.0cm}p{2.1cm}p{2.1cm}p{2.5cm}p{2.5cm}", "Khía cạnh & " + " & ".join((once, *led)) + " & " + " & ".join(f"{p} so với {once}" for p in led), rows,
            ". Số dương: tốt hơn bên được so. Trong ngoặc vuông: khoảng tin cậy 95\\%. Khoảng dự báo tính bằng điểm phần trăm gần mức 80\\% hơn, thời gian máy bằng giây", long=True)
    b.table("dieu-kien", "Kết luận của từng khía cạnh đúng trong điều kiện nào và do phần nào tạo ra", "p{4.0cm}p{5.6cm}p{5.0cm}", "Khía cạnh & Điều kiện & Phần tạo ra",
            [tuple(tex(x) for x in r) for r in aspects.drop_duplicates("row")[["aspect", "condition", "part"]].itertuples(index=False)], long=True)
    b.table("tung-bac", f"Kết luận khi thêm từng phần của MLOps, năm {run.year}", "p{4.3cm}" + "p{2.35cm}" * len(others), "Khía cạnh & " + " & ".join(others),
            [(aspect(k), *(tex(at.loc[(*k, p), "conclusion"]) for p in others)) for k in keys], f". {'; '.join(f'{p}: {KIND[k]}' for p, k in kinds.items())}. Dấu {NO_PART}: không có phần này", long=True)
    b.table("truy-vet", "Khả năng truy vết và quay lại của từng cách vận hành", "p{5.2cm} l l p{6.4cm}", "Câu hỏi & Cách & Trả lời & Ghi chú",
            [(tex(r.question), r.policy, f"\\textbf{{{tex(r.answer)}}}", "" if pd.isna(r.note) else tex(r.note)) for r in trace.itertuples()], long=True)
    b.numbers |= {f"cau/{r.policy}": tex(r.sentence) for r in said.itertuples()}
    return b


# --- 5. charts -----------------------------------------------------------------------------------------------------------
def plot():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42})
    return plt


def clean(axis, grid):
    axis.grid(axis=grid, color=GRID, linewidth=.7)
    axis.set_axisbelow(True)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.spines["bottom"].set_color(GRID)
    axis.tick_params(colors=INK, length=0)


def model_chart(b, path):
    plt = plot()
    rows = b.score.drop(b.start).iloc[::-1]
    figure, axis = plt.subplots(figsize=(6.4, 2.9), layout="constrained")
    y = range(len(rows))
    axis.hlines(y, rows["leader_gain_low"], rows["leader_gain_high"], color="#257de0", linewidth=2)
    axis.plot(rows["leader_gain"], y, "o", color="#257de0", markersize=6)
    axis.axvline(0, color=INK, linewidth=1.2, dashes=(5, 3))
    axis.set_yticks(y, [MODEL[m] for m in rows.index])
    axis.set_title("Pinball cao hơn hồi quy phân vị tuyến tính (bên phải số 0: kém hơn)", loc="left", fontsize=9, color="#191919")
    clean(axis, "x")
    figure.savefig(path, metadata={"CreationDate": None, "Subject": f"{b.shown} {b.seal}"})
    plt.close(figure)


def year_chart(b, path):
    plt = plot()
    scores = b.csv("daily_scores.csv")
    scores["date"] = pd.to_datetime(scores["date"])
    seen = []
    for p, k in b.values["policies"].items():  # two policies with the same forecasts share one line
        d = scores[scores["policy"] == p].set_index("date")[["pinball", "covered"]].astype(float)
        same = next((x for x in seen if d.equals(x[1])), None)
        if same:
            same[0].append(p)
        else:
            seen.append(([p], d, COLOUR[k]))
    figure, axes = plt.subplots(2, 1, figsize=(6.6, 4.4), sharex=True, layout="constrained")
    for axis, column, scale, title in ((axes[0], "pinball", 1, "Pinball, trung bình 28 ngày (thấp hơn là tốt hơn)"), (axes[1], "covered", 100, "Độ phủ trong 28 ngày (%)")):
        for names, d, colour in seen:
            line = d[column].dropna().rolling(28).mean() * scale
            axis.plot(line.index, line, color=colour, linewidth=1.6, label=" và ".join(names) if len(names) > 1 else b.names[names[0]])
        axis.set_title(title, loc="left", fontsize=9, color="#191919")
        clean(axis, "y")
    axes[0].set_ylim(bottom=0)
    axes[1].axhline(80, color=INK, linewidth=1.2, dashes=(5, 3), zorder=1)
    ticks = pd.date_range(f"{b.year}-01-01", f"{b.year}-12-31", freq="MS")
    axes[1].set_xticks(ticks, [f"{x.month}/{b.year}" if x.month == 1 else str(x.month) for x in ticks])
    figure.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=min(len(seen), 2), frameon=False, fontsize=8.5, labelcolor=INK)
    figure.savefig(path, metadata={"CreationDate": None, "Subject": f"{b.shown} {b.seal}"})
    plt.close(figure)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--thesis-study", type=Path, default=ROOT / "reports/thesis_study")
    ap.add_argument("--policy-study", required=True, type=Path)
    ap.add_argument("--fault-study", type=Path)
    ap.add_argument("--engineer-table", type=Path)
    ap.add_argument("--other-day", type=Path, action="append", default=[])
    ap.add_argument("--sealed-summary", action="store_true")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    if (args.engineer_table or args.other_day) and not args.fault_study:
        ap.error("--engineer-table and --other-day need --fault-study")
    try:
        choices = study(args.thesis_study.resolve())
        run = policies(args.policy_study.resolve(), choices.chosen)
        sources = [choices, run]
        if args.sealed_summary:
            policy_hash = summary_hash(run.folder)
            for folder in (args.fault_study, *args.other_day):
                if folder:
                    summary_hash(folder.resolve())
        elif args.fault_study:
            policy_hash = content_hash(run.folder)
        if args.fault_study:
            sources.append(faults(args.fault_study.resolve(), run, policy_hash))
        if args.engineer_table:
            sources.append(engineers(args.engineer_table.resolve(), run, sources[-1]))
        if args.other_day:
            sources.append(other_days([p.resolve() for p in args.other_day], run, policy_hash))
    except (Refused, OSError, KeyError, IndexError, TypeError, ValueError) as exc:
        print(f"refused: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    for old in (*args.out.glob(f"{run.prefix}-loi-*"), *args.out.glob(f"{run.prefix}-ky-su-*")):
        old.unlink()
    for b in sources:
        b.macros()
        for name, text in b.made.items():
            (args.out / name).write_text(text, encoding="utf-8")
    model_chart(choices, args.out / "nc-mo-hinh.pdf")
    year_chart(run, args.out / f"{run.prefix}-28-ngay.pdf")
    print(json.dumps({b.prefix: b.seal[:12] for b in sources}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
