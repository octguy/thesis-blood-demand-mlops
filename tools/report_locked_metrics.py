"""Set additional thesis tables from stored study summaries and the reliability protocol."""

import argparse
import json
from pathlib import Path

import pandas as pd

from report_study_tables import AVERAGE, MODEL, ROOT, Source, faults, need, policies, study, summary_hash, tex, year_chart

UNDECIDED = "chưa phân biệt được"
NO_CI = "không có khoảng"
CHECK = "Cần kiểm tra thêm"
CALM = "Có thể tham khảo"


def interval(low, high, digits):
    return f"$[{low:.{digits}f};\\,{high:.{digits}f}]$"


def verdict(low, high):
    return "tốt hơn rõ ràng" if low > 0 else "kém rõ ràng" if high < 0 else UNDECIDED


def estimate(gain, low, high, digits=3):
    return f"${gain:.{digits}f}$", interval(low, high, digits), verdict(low, high)


def values(source, key, **fields):
    source.numbers.update({f"{key}/{name.replace('_', '-')}": value for name, value in fields.items()})


def gain_values(source, key, gain, low, high, digits=3):
    result = estimate(gain, low, high, digits)
    source.numbers.update(zip((f"{key}/{n}" for n in ("chenh", "khoang", "ket-luan")), result))
    return result


def references(source, runs):
    reliability, arima, annual = [], [], []
    for year, run in runs.items():
        hospital = source.csv(f"{run}/hospital.csv").set_index("policy")
        for policy in ("S1", "B"):
            r = hospital.loc[policy]
            for key, label, own, base, digits in (
                ("mae", "MAE / MA7", "mae", "reference_mae", 2),
                ("upper", "Pinball Q90 / MA7 + ResQ", "upper_pinball", "reference_upper_pinball", 3),
            ):
                prefix = f"{year}/{policy}/{key}"
                a, b = f"{r[own]:.{digits}f}", f"{r[base]:.{digits}f}"
                values(source, prefix, mo_hinh=a, moc=b)
                gain = gain_values(source, prefix, *(r[f"{key}_gain{s}"] for s in ("", "_low", "_high")), digits)
                reliability.append((year, policy, label, a, b, *gain))
        ref = source.csv(f"{run}/against_references.csv")
        for r in ref[(ref["against"] == "ARIMA") & (ref["measure"] == "pinball") &
                     (ref["range"] == "before adjustment") & ref["policy"].isin(("A", "B"))].itertuples():
            prefix = f"{year}/{r.policy}/arima"
            a, b = f"{r.value:.3f}", f"{r.reference_value:.3f}"
            values(source, prefix, mo_hinh=a, moc=b)
            arima.append((year, r.policy, a, b, *gain_values(source, prefix, r.gain, r.gain_low, r.gain_high)))
        r = ref[(ref["policy"] == "A") & (ref["against"] == AVERAGE) &
                (ref["measure"] == "pinball") & (ref["range"] == "after adjustment")].iloc[0]
        gain = gain_values(source, f"{year}/A/giam-phan-tram",
                           *(100 * r[k] / r.reference_value for k in ("gain", "gain_low", "gain_high")), 1)
        annual.append((year, f"{r.value:.3f}", f"{r.reference_value:.3f}", *gain))
    source.table("do-tin-cay", "Sai số dự báo so với hai mốc đơn giản", "l l Y r r r r p{2.3cm}",
                 "Năm & Cách & Chỉ số / mốc & Mô hình & Mốc & Giảm & Khoảng 95\\% & Kết luận", reliability,
                 ". MAE tính bằng túi. Số dương: mô hình tốt hơn mốc")
    source.table("arima", "Pinball trước khi chỉnh khoảng, so với ARIMA", "l l r r r r Y",
                 "Năm & Cách & Mô hình & ARIMA & Giảm & Khoảng 95\\% & Kết luận", arima)
    source.table("moc-nam", "Pinball cả năm của A và S1 so với MA7 + ResQ", "l r r r r Y",
                 "Năm & A, S1 & Mốc & Giảm (\\%) & Khoảng 95\\% & Kết luận", annual)


def daily(source, runs):
    quarters, coverage, switches, refits = [], [], [], []
    demand = {}
    short_model = {"quantile_regression": "Hồi quy phân vị", "lasso": "Lasso", "ridge": "Ridge"}
    for year, run in runs.items():
        daily = source.csv(f"{run}/daily_scores.csv")
        scores = daily.pivot(index="date", columns="policy", values="pinball")[["A", "S1", AVERAGE]]
        need(scores.A.equals(scores.S1) and scores.A.notna().equals(scores[AVERAGE].notna()), f"{run}: daily scores are not paired")
        scored = daily.loc[(daily.policy == "A") & daily.pinball.notna(), "y_true"]
        need(scored.notna().all() and len(scored) == scores.A.count(), f"{run}: missing paired truth")
        demand[year] = scored.mean()
        for quarter, r in scores.groupby(pd.DatetimeIndex(scores.index).quarter):
            ours, base = r[["A", AVERAGE]].mean()
            reduced = f"{100 * (base - ours) / base:.1f}"
            values(source, f"{year}/quy{quarter}", ngay=r.A.count(), mo_hinh=f"{ours:.3f}", moc=f"{base:.3f}", giam=reduced)
            quarters.append((year, quarter, r.A.count(), f"{ours:.3f}", f"{base:.3f}", reduced))
        e = source.csv(f"{run}/engineer.csv").query('`range` == "after adjustment"').set_index("policy")
        columns = ["share_inside", "share_inside_low", "share_inside_high"]
        need(e.loc["A", columns].equals(e.loc["S1", columns]), f"{run}: different coverage for A and S1")
        for p in ("A", "S1", "S2", "B", "C"):
            share, low, high = 100 * e.loc[p, columns]
            ci = interval(low, high, 1)
            values(source, f"{year}/{p}", phu=f"{share:.1f}", phu_khoang=ci)
            if p != "S1":
                coverage.append((year, "A, S1" if p == "A" else p, f"{share:.1f}", ci, f"{demand[year]:.1f}" if p == "A" else ""))
        values(source, str(year), nhu_cau=f"{demand[year]:.1f}", ngay=len(scored))
        events = source.csv(f"{run}/events.csv").query('policy == "C" and event == "promote" and decision == "switch"').set_index("date")
        track = source.csv(f"{run}/after_switches.csv")
        need(set(events.index) == set(track.date) and not track.date.duplicated().any(), f"{run}: switch dates disagree")
        source.numbers[f"{year}/doi/lan"] = len(track)
        if track.empty:
            switches.append((year, "Không đổi mô hình", "", "", "", ""))
        for r in track.itertuples():
            shadow = json.loads(events.loc[r.date, "details"])
            shadow_gain = 100 * (1 - shadow["challenger_pinball"] / shadow["champion_pinball"])
            after_gain = 100 * (1 - r.new_pinball / r.old_pinball)
            raw_gain = 100 * (1 - r.raw_new_pinball / r.raw_old_pinball)
            date = pd.Timestamp(r.date).strftime("%d/%m/%Y")
            values(source, f"{year}/doi/{r.date}", ngay=date, cu=short_model[r.old_model], moi=short_model[r.new_model],
                   shadow=f"{shadow_gain:.1f}", theo_doi=r.days, sau=f"{after_gain:.1f}", sau_raw=f"{raw_gain:.1f}")
            switches.append((date, short_model[r.old_model], short_model[r.new_model], f"{shadow_gain:.1f}",
                             r.days, f"{after_gain:.1f}" + ("" if r.full_period else " (chưa đủ ngày)")))
        for r in source.csv(f"{run}/refits.csv").query('policy == "B"').itertuples():
            date = pd.Timestamp(r.refit_on).strftime("%d/%m/%Y")
            key = f"{year}/huan-luyen/{r.refit_on}"
            values(source, key, ngay=r.days)
            if pd.notna(r.gain_low):
                result = gain_values(source, key, r.gain, r.gain_low, r.gain_high)
            else:
                result = (f"${r.gain:.3f}$", NO_CI, "chưa đủ bằng chứng")
                values(source, key, chenh=result[0], khoang=result[1], ket_luan=result[2])
            refits.append((date, r.days, *result))
    source.numbers["nhu-cau/tang"] = f"{100 * (demand[2019] / demand[2018] - 1):.1f}"
    source.table("quy", "Pinball theo quý của A và S1 so với MA7 + ResQ", "l l r r r r",
                 "Năm & Quý & Ngày có số & A, S1 & Mốc & Giảm (\\%)", quarters,
                 ". Mức giảm mô tả; chưa tính khoảng tin cậy theo quý")
    source.table("do-phu", "Độ phủ của khoảng dự báo và nhu cầu trung bình", "l Y r r r",
                 "Năm & Cách & Độ phủ (\\%) & Khoảng 95\\% & Nhu cầu (túi/ngày)", coverage,
                 ". Mục tiêu độ phủ là 80\\%. Chưa tính khoảng tin cậy cho nhu cầu trung bình")
    source.table("doi-mo-hinh", "Kết quả chạy song song và theo dõi sau khi C đổi mô hình", "l Y Y r r p{2.2cm}",
                 "Ngày & Mô hình cũ & Mô hình mới & Giảm lúc thử (\\%) & Ngày sau & Giảm sau (\\%)", switches,
                 ". Số dương: mô hình mới tốt hơn. Cột sau chấm trên khoảng đã chỉnh. Chưa có khoảng tin cậy")
    source.table("huan-luyen-lai", "Pinball của bản mới so với bản cũ sau mỗi lần B huấn luyện lại", "l r r l Y",
                 "Ngày & Ngày so & Mức giảm & Khoảng 95\\% & Kết luận", refits,
                 ". Chấm trước khi chỉnh khoảng. Số dương: bản mới tốt hơn")


def protocol_rows(text, columns, first_cells):
    """Read the reported B and S1 results in the protocol, which preserves their original bootstrap."""
    tables = [block.splitlines() for block in text.split("\n\n") if block.startswith("|")]
    found = []
    for lines in tables:
        if lines[0].split("|")[1].strip().lower().split()[-1] != columns.lower():
            continue
        cells = [tuple(c.strip() for c in line.strip("|").split("|")) for line in lines[2:]]
        need(tuple(row[0] for row in cells[:len(first_cells)]) == first_cells, f"Unexpected rows for {columns}")
        found.append(cells[:len(first_cells)])
    need(len(found) == 2, f"Expected a B and an S1 table for {columns}")
    return zip(("B", "S1"), found)


def protocol(source):
    text = (source.folder / "giao-thuc-do-tin-cay.md").read_text(encoding="utf-8")
    warning, advice = [], []
    # Preserve direction and distinguish an interval below zero from a useful positive warning.
    for p, rows in protocol_rows(text, "Mức", ("3 trên 7", "7 trên 28", "15 trên 90")):
        for rule, counts, hit, delta in rows:
            key = f"canh-bao/{p}/{rule.replace(' trên ', '-')}"
            days, episodes = counts.strip(")").split(" (")
            on, off = hit.replace(",", ".").split(" / ")
            gain, ci = delta.replace(",", ".").replace("−", "-").replace(" điểm", "").split(" ", 1)
            result = "ít vượt hơn khi cảnh báo" if float(ci.rstrip("]").split("; ")[-1]) < 0 else UNDECIDED
            # Flagged-vs-calm benefit is the reduction in exceedance risk.
            low, high = (float(x) for x in ci.strip("[]").split("; "))
            risk = estimate(-float(gain), -high, -low, 1)
            values(source, key, ngay=days, dot=episodes, co=tex(on), khong=tex(off),
                   chenh=risk[0], khoang=risk[1], ket_luan=result)
            warning.append((p, rule, counts, tex(on), tex(off), risk[0], risk[1], result))
    for p, rows in protocol_rows(text, "Xét", ("7 ngày", "28 ngày", "90 ngày")):
        for rule, counts, delta, y17, y18, _ in rows:
            key = f"doi-ma7/{p}/{rule.split()[0]}"
            gain, ci = delta.replace(",", ".").replace("−", "-").split(" ", 1)
            low, high = (float(x) for x in ci.strip("[]").split("; "))
            result = gain_values(source, key, float(gain), low, high, 2)
            days, episodes = counts.strip(")").split(" (")
            values(source, key, ngay=days, dot=episodes)
            advice.append((p, rule, counts, *result[:2], y17.replace(",", ".").replace("−", "-"),
                           y18.replace(",", ".").replace("−", "-")))
    source.table("canh-bao-som", "Ngày vượt Q90 khi có và khi không có cảnh báo, gộp 2017 và 2018", "l l r r r r r Y",
                 "Cách & Mức & Ngày (đợt) & Có & Không & Giảm & Khoảng 95\\% & Kết luận", warning,
                 ". Mức giảm tính bằng điểm phần trăm: không cảnh báo trừ có cảnh báo. Các đợt ít, đặc biệt với mức 7 trên 28")
    source.table("doi-ma7", "Lợi khi chuyển sang MA7 vào những ngày quy tắc đề nghị, gộp 2017 và 2018", "l Y r r r r r",
                 "Cách & Xét & Ngày (đợt) & Lợi (túi) & Khoảng 95\\% & 2017 & 2018", advice,
                 ". Số âm: chuyển sang MA7 làm tăng sai số. Hai cột cuối là ước lượng riêng từng năm")


def page(source):
    labels = source.csv("label_2019.csv").set_index(["policy", "conclusion"])
    rows, contrasts = [], []
    for p in ("S1", "S2"):
        for name, label in (("check", CHECK), ("usable", CALM), ("none", "Chưa có kết luận")):
            r = labels.loc[(p, name)]
            misses = round(r.scored_days * r.share_above)
            values(source, f"{p}/{name}", ngay=r.days, cham=r.scored_days, dot=int(r.episodes),
                   mae=f"{r.mean_error:.1f}", vuot=misses, ty_le=f"{100 * r.share_above:.1f}")
            rows.append((p, label, r.days, r.scored_days, int(r.episodes), f"{r.mean_error:.1f}",
                         f"{misses} ({100 * r.share_above:.1f}\\%)"))
        r = labels.loc[(p, "check")]
        contrasts.append((p, *gain_values(source, f"{p}/trang", r.error_more, r.error_more_low, r.error_more_high, 1),
                          int(r.draws_without_both)))
    source.table("trang", "Nhãn trên trang dự báo khi xem lại năm 2019", "l Y r r r r r",
                 "Cách & Trang ghi & Ngày & Có điểm & Đợt & MAE (túi) & Vượt Q90", rows,
                 ". Số đợt tính theo nhãn của tất cả các ngày. Ngày 01/03 không có nhu cầu thật")
    source.table("trang-chenh-lech", "MAE của ngày có thể tham khảo so với ngày cần kiểm tra thêm", "l r r Y r",
                 "Cách & Giảm (túi) & Khoảng 95\\% & Kết luận & Lượt thiếu nhóm", contrasts,
                 ". Số dương: ngày có thể tham khảo sai ít hơn. Lượt thiếu nhóm là mẫu bootstrap thiếu một trong hai nhãn")


def method(source):
    results = {p: source.yaml(f"{p}/result.yaml") for p in ("I", "II", "IIIa", "IV")}
    one, two, three, four = results.values()
    choices, gate = one["choices"], two["gate"]
    need(four["rungs"]["S4"]["why"].find("III.b không chạy") >= 0, "Expected the locked decision to omit III.b")
    chosen = gate["chosen"]
    g2 = source.csv("II/gate_evidence.csv").query('gate == @chosen')
    shares = g2[g2.what == "share blocked against ordinary refits"].set_index("group")
    bad, corrupt = shares.loc["model defects"], shares.loc["data defects"]
    normal = g2.query('group == "normal refit" and what == "pinball"').iloc[0]
    rows = [
        ("I. Kiểm tra lựa chọn", f"Giữ {MODEL[one['starting_model']].lower()}, nhịp {one['cadence_days']} ngày và mức cảnh báo {one['alert_level']}/28.",
         ", ".join(q["verdict"] for q in choices.values()) if len({q["verdict"] for q in choices.values()}) > 1 else choices["starting_model"]["verdict"]),
        ("II. Cổng chặn huấn luyện lại", f"{chosen}, mức {gate['tolerance'][chosen]:.3f} túi. Chặn {bad.blocked}/{bad.trials} bản hỏng, "
         f"{corrupt.blocked}/{corrupt.trials} bản học dữ liệu sai, {normal.blocked}/{normal.trials} bản thường.", "được chọn"),
        ("III.a. Đợt tăng thật", f"{three['rises']} đợt, {three['rises_with_every_day']} đợt đủ ngày. "
         "Với mô hình khởi đầu đang dùng, B và C có cùng pinball trong các đợt đủ ngày.", three["chosen"]),
        ("III.b. Đợt tăng giả định", "Không chạy theo giao thức đã khóa.", "chưa đủ bằng chứng"),
        ("IV. Từng phần vận hành", f"Chỉ {four['chosen']} đạt. Kết quả từng bậc ở bảng kế tiếp.", f"khuyên dùng {four['chosen']}"),
    ]
    values(source, "I", nhip=one["cadence_days"], muc=one["alert_level"], mo_hinh=one["starting_model"], so_sanh=one["deciding_comparisons"])
    values(source, "II", cong=chosen, nguong=f"{gate['tolerance'][chosen]:.3f}", ban_hong=f"{bad.blocked}/{bad.trials}",
           du_lieu_sai=f"{corrupt.blocked}/{corrupt.trials}", ban_thuong=f"{normal.blocked}/{normal.trials}")
    values(source, "IIIa", dot=three["rises"], du_ngay=three["rises_with_every_day"], ket_luan=three["chosen"])
    values(source, "IV", chon=four["chosen"], so_sanh=four["deciding_comparisons"])
    source.table("phan", "Năm phần rà soát phương pháp trên dữ liệu phát triển 2017 và 2018", "p{3.5cm} Y p{3cm}",
                 "Phần & Kết quả & Kết luận", rows, ". Dùng G0 trên 2017 và G2 trên 2018 trong kết quả gộp sau phần II")
    rungs = source.csv("IV/rungs.csv").query('years == "both"').set_index(["rung", "what"])
    rows = []
    for p, d in source.csv("IV/rungs_judged.csv").set_index("rung").iterrows():
        r = rungs.loc[(p, "pinball")]
        coverage = rungs.loc[(p, "coverage")]
        gain = gain_values(source, f"IV/{p}/pinball", r.gain, r.gain_low, r.gain_high)[:2]
        close = gain_values(source, f"IV/{p}/phu", 100 * coverage.gain, 100 * coverage.gain_low, 100 * coverage.gain_high, 1)[:2]
        if r.conclusion == "không có khác biệt nào xảy ra":
            gain = ("Trùng dự báo", "–")
            values(source, f"IV/{p}/pinball", ket_luan=r.conclusion)
        if coverage.conclusion == "không có khác biệt nào xảy ra":
            close = ("–", "–")
            values(source, f"IV/{p}/phu", ket_luan=coverage.conclusion)
        verdicts = json.loads(d.details)
        answer = ("đạt, ít thiệt hại hơn ở cả " + str(len(verdicts["less_harm"])) + " loại lỗi" if d.passes else
                  verdicts.get("conclusion", verdicts.get("pinball")))
        values(source, f"IV/{p}", ket_luan=answer)
        rows.append((tex(f"{p}: {d.adds}"), " ".join(gain), " ".join(close), answer))
    source.table("tung-phan", "Kết quả gộp từng bậc, 2017 và 2018", "p{4cm} Y Y Y",
                 "Phần thêm & Giảm pinball & Gần mục tiêu (điểm \\%) & Kết luận", rows,
                 ". So với bậc ngay trước. Tên S0, S3 và S4 tương ứng với A, B và C")


def locked_2018(runs, chosen):
    policy = policies(runs / "R2018_paid", chosen, "vh2018-chot")
    fault_folder = runs / "R2018_paid_F15"
    summary_hash(fault_folder)
    return policy, faults(fault_folder, policy, summary_hash(policy.folder))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    runs = {2018: "R2018_paid", 2019: "R2019/P"}
    inputs = ("hospital.csv", "against_references.csv", "daily_scores.csv", "engineer.csv", "events.csv",
              "after_switches.csv", "refits.csv")
    metrics = Source(args.runs.resolve(), [f"{run}/{name}" for run in runs.values() for name in inputs], "nc-ket-qua")
    reliability = Source(ROOT / "docs", ("giao-thuc-do-tin-cay.md",), "nc-tin-cay")
    labels = Source(args.runs.resolve(), ("label_2019.csv",), "vh2019-nhan")
    review = Source(ROOT / "reports/thesis_study/method_review",
                    (*(f"{p}/result.yaml" for p in ("I", "II", "IIIa", "IV")), "II/gate_evidence.csv",
                     "IV/rungs.csv", "IV/rungs_judged.csv"), "nc-ra-soat")
    policy2018, faults2018 = locked_2018(args.runs.resolve(), study(ROOT / "reports/thesis_study").chosen)
    references(metrics, runs)
    daily(metrics, runs)
    protocol(reliability)
    page(labels)
    method(review)
    args.out.mkdir(parents=True, exist_ok=True)
    for source in (metrics, reliability, labels, review, policy2018, faults2018):
        source.macros()
        for name, content in source.made.items():
            content = content.replace("Sinh bởi tools/report_study_tables.py", "Sinh bởi tools/report_locked_metrics.py")
            (args.out / name).write_text(content, encoding="utf-8")
    year_chart(policy2018, args.out / f"{policy2018.prefix}-28-ngay.pdf")


if __name__ == "__main__":
    main()
