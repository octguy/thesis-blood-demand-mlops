"""Regenerate the Vietnamese robustness report from the locked public study tables."""

import re
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "reports/thesis_study/robustness"
OUT = ROOT / "docs/ket-qua-kiem-tra-do-ben.md"
MODELS = {
    "ridge": "Hồi quy Ridge",
    "lasso": "Hồi quy Lasso",
    "elasticnet": "Hồi quy Elastic Net",
    "quantile_regression": "Hồi quy phân vị",
    "hist_gbdt": "Cây tăng cường theo biểu đồ tần số",
    "lightgbm": "LightGBM",
    "xgboost": "XGBoost",
}
YEARS = (2018, 2019)
GAP = "> **Chưa có kết quả.**"
QR = "quantile_regression"


def csv(path):
    return pd.read_csv(RESULTS / path)


def y(path):
    return yaml.safe_load((RESULTS / path).read_text())


def n(x, d=3):
    return "–" if pd.isna(x) else f"{x:.{d}f}".replace(".", ",").replace("-", "−")


def pc(x, d=1):
    return n(100 * x, d) + "%"


def ci(r, d=3):
    return f"{n(r.gain, d)} [{n(r.gain_low, d)}; {n(r.gain_high, d)}]"


def table(head, rows):
    def row(cells):
        return "| " + " | ".join(str(MODELS.get(c, c)) for c in cells) + " |"

    sep = [
        "---:" if all(re.fullmatch(r"[0-9,−%– \[\];]+", str(c)) for c in col) else "---"
        for col in zip(*rows, strict=True)
    ]
    assert len(head) == len(sep)
    return "\n".join([row(head), row(sep), *map(row, rows)])


def add(*parts):
    doc.append("\n\n".join(parts))


def pick(c, year, comparison, model="mean"):
    return c[(c.year.astype(str) == str(year)) & (c.comparison == comparison) & (c.model == model)].iloc[0]


doc = []
stars = csv("stars/comparisons.csv").set_index("check")
r1 = y("T1/result.yaml")
pairs = csv("t6_pairs.csv").query("block==14")
cal = csv("t9_calibration.csv")
sc = csv("t7_scenarios.csv")
one = sc.query("months=='all_12_months' and faults_per_year==1")
weekly = one.query("year==2019 and fault=='missing day' and A_check=='weekly'").set_index("policy")
saved = int(weekly.loc["A", "baseline_actions"] - weekly.loc["C", "baseline_actions"])
cross = int(weekly.loc["C", "faults_at_equality"])
stable = csv("T12/stability.csv").set_index("model")
repeat = f"{pc(stable.same_as_current.min())} đến {pc(stable.same_as_current.max())}"


def q9(sp, g, k, p):
    return cal[(cal.split == sp) & (cal.group == g) & (cal.year == k) & (cal.policy == p)].coverage.iloc[0]


def detection(refs):
    v = pairs[(pairs.year == 2019) & pairs.against.isin(refs)].mde80_pos_pct_ref
    return f"{n(v.min(), 1)}–{n(v.max(), 1)}%"


power = f"Năm 2019, mức giảm có thể phát hiện với xác suất 80% là {detection(['A'])} khi so với A và {detection(['B', 'S2'])} cho C so với B hoặc B so với S2."
selection = f"Bộ biến phụ thuộc mạnh vào năm chọn. Khi lấy mẫu lại năm 2017, tỷ lệ chọn đúng bộ đang dùng chỉ từ {repeat} tùy mô hình."
verdict = "Không thêm chức năng chọn lại biến theo cảnh báo, kể cả ở trạng thái tắt. Không khuyến nghị bật."
fault_status = "Đang thử lỗi phần mềm. Chưa có kết luận về nơi phát hiện lỗi."
drill_status = "Chưa có báo cáo hoàn chỉnh về thời gian phục hồi."


def introduction():
    add(
        "# Kết quả kiểm tra độ bền của phương pháp",
        "Các phép thử dự báo ngoài T10 dùng chuỗi nhu cầu tiểu cầu hằng ngày của Zenodo 14651033. Nhóm đã biết kết quả chính của tiểu cầu năm 2018 và 2019 trước khi viết [giao thức kiểm tra độ bền](giao-thuc-kiem-tra-do-ben.md). Các phép thử này không thay đổi cấu hình vận hành.",
        "## 1. Tóm tắt",
        "**Chỉ T5 còn rõ sau hiệu chỉnh Holm.** Trên hai mô hình dự báo tiểu cầu được thử, huấn luyện lại giúp nhiều hơn khi dự báo thẳng nhu cầu. Khi dự báo phần lệch so với trung bình 90 ngày, lợi ích của huấn luyện lại chưa rõ.",
        table(
            ["Câu hỏi", "Kết quả"],
            [
                [
                    "T1. Chọn thiết lập lần lượt có bỏ sót phương án tốt hơn?",
                    f"Thiết lập đang dùng đứng thứ {r1['current_rank']}/{r1['distinct_cells']} năm 2018. Ô đứng đầu năm đó chưa cho thấy lợi ích rõ khi chuyển sang năm 2019.",
                ],
                [
                    "T2. Phần nào của C có ích?",
                    "Chỉnh khoảng đưa độ phủ gần mục tiêu 80%. Chưa thấy phần nào giảm rõ điểm phạt dự báo trung bình của bảy mô hình.",
                ],
                [
                    "T3. Đổi mô hình có ích khi nào?",
                    "Năm 2018 chỉ thấy lợi ích rõ theo từng mô hình khi bắt đầu từ LightGBM hoặc XGBoost. Các lần đổi cùng thuộc một đợt. Năm 2019 chưa thấy lợi ích rõ.",
                ],
                [
                    "T3. Có thể lấy trung bình đều bảy dự báo?",
                    "Chưa phân biệt được cách này với C bắt đầu từ hồi quy phân vị.",
                ],
                [
                    "T4. Mô hình cũ có kém đi?",
                    "Chưa tách được tuổi mô hình khỏi năm quan sát. Học trên toàn bộ quá khứ có lợi hơn chỉ học trên 337 ngày gần nhất.",
                ],
                [
                    "T5. Mức nền có vai trò gì?",
                    f"Lợi ích của huấn luyện lại giảm {n(stars.loc['T5'].gain)} túi khi có mức nền.",
                ],
                ["T6. Nghiên cứu phát hiện được khác biệt cỡ nào?", power],
                [
                    "T7. Nếu lỗi dữ liệu hiếm thì sao?",
                    f"Trong kịch bản không lỗi năm 2019, C bớt {saved} thao tác so với A kiểm tra hằng tuần.",
                ],
                ["T8. Lỗi phần mềm được bắt ở đâu?", fault_status],
                [
                    "T9. Khoảng dự báo có đáng tin?",
                    f"Năm 2019, độ phủ của A là {pc(q9('year', 1, 2019, 'A'))}, của C là {pc(q9('year', 1, 2019, 'C'))}. Độ phủ không đều giữa các ngày trong tuần.",
                ],
                [
                    "T10. Có cần huấn luyện lại với hồng cầu?",
                    "Huấn luyện lại giảm rõ pinball. Chưa đủ bằng chứng về độ phủ. Không xảy ra lần đổi mô hình nào.",
                ],
                [
                    "T11. Phản ứng nhanh hơn có giúp không?",
                    "Chưa thấy lợi ích rõ của việc cảnh báo sớm hơn hoặc huấn luyện lại ngay.",
                ],
                ["T12. Có nên chọn lại biến?", selection + " " + verdict],
                ["O2. Mất bao lâu để phục hồi?", drill_status],
            ],
        ),
        "**Kết luận chung có thể bảo vệ.** Lợi ích của huấn luyện lại phụ thuộc vào chuỗi. Trên tiểu cầu, khi đã có mức nền tự cập nhật thì lợi ích tăng thêm chưa rõ. Trên hồng cầu tại bệnh viện, pinball giảm rõ. Hệ thống cần đo liên tục hiệu quả từng bước.",
        "## 2. Cách làm chung cho tiểu cầu",
        "Giao thức được khóa lúc 14:48 UTC ngày 27/12/2026 sau hai lượt rà soát độc lập (28 điểm rồi 8 điểm, theo giao thức). Nhóm đã sửa nguy cơ dùng dữ liệu tương lai và một phép so thiên vị cho C trước khi chạy.",
        f"Nhóm phát lại năm cách vận hành trên 2018 và 2019. Sai lệch lớn nhất so với dự báo đã lưu là {format(csv('verify/agreement.csv').max_abs_error.max(), '.2e').replace('.', ',')} túi. Ngày 01/03/2019 thiếu số thật. Giá trị của tuần trước chỉ dùng để tạo biến cho ngày sau. Ngày khuyết bị loại khi học, chỉnh khoảng, chấm và đếm ngày.",
        "- **A** giữ nguyên mô hình, không chỉnh khoảng. **S1** thêm kiểm tra dữ liệu. **S2** thêm chỉnh khoảng dựa trên 56 sai số gần nhất.\n"
        "- **B** thêm huấn luyện lại mỗi 90 ngày. **C** còn theo dõi số ngày vượt cận trên. Khi có ít nhất 7 ngày vượt cận trong 28 ngày, hệ thống có thể so bảy mô hình. Ứng viên phải qua 28 ngày chạy thử song song trước khi thay mô hình đang dùng.\n"
        "- **Pinball** là điểm phạt dự báo phân vị, tính bằng túi. Điểm càng thấp càng tốt. Nhóm lấy trung bình ba phân vị 10%, 50% và 90% sau chỉnh khoảng, trừ T5 và T12.1–T12.5 dùng điểm trước chỉnh. **Chênh lệch dương có lợi cho phương án nêu trước.**\n"
        "- **Độ phủ** là tỷ lệ ngày nhu cầu nằm trong khoảng dự báo. **Trung bình bảy mô hình khởi đầu** là trung bình điểm từng ngày của bảy lần chạy. Cách này khác với lấy trung bình dự báo rồi mới chấm.",
        "Khoảng trong ngoặc vuông là khoảng tin cậy 95%. Nhóm lấy mẫu lại theo cặp bằng khối 14 ngày liên tiếp, riêng từng năm, rồi tính trung bình theo số ngày. Các khối không qua ngày thiếu. Tệp kết quả có thêm khối 7 và 28 ngày. Các bảng điểm còn ghi sai số tuyệt đối trung bình, độ phủ và độ rộng. T2–T4 có điểm riêng của hai cận và điểm Winkler, tính cả độ rộng lẫn phần vượt khoảng.",
        "Sáu phép ★ dùng 50.000 lần lấy mẫu lại. Kết luận dựa vào p hai phía đã hiệu chỉnh Holm ở mức 5%. Các đối chiếu khác chỉ để mô tả, thường dùng 10.000 lần và gọi là rõ nếu khoảng không chứa 0. T6 ghi riêng các hiệu chỉnh cho nghiên cứu cũ. Chưa phân biệt được vẫn có thể có nghĩa là dữ liệu quá ít.",
        "## 3. Kết quả từng phép thử",
    )


def primary():
    labels = {
        "T1": "Ô tốt nhất 2018 so với thiết lập đang dùng, chấm năm 2019",
        "T3": "C so với B năm 2019",
        "T4-B": "B so với S2, chạy liên tục, gộp 2018–2019",
        "T4-C": "C so với B, chạy liên tục, gộp 2018–2019",
        "T5": "Lợi ích huấn luyện lại khi bỏ mức nền trừ đi lợi ích khi có mức nền, gộp 2018–2019",
        "T12": "Bộ chọn trên 2017 so với hai biến đầu, chấm năm 2019",
    }
    assert set(stars.index) == set(labels)
    assert stars.index[stars.reject].tolist() == ["T5"]
    add(
        "### Sáu phép so chính ★",
        "Mỗi phép lấy trung bình bảy mô hình khởi đầu, riêng T5 lấy trung bình hai mô hình. Nhóm tính p từ độ lệch của từng mẫu so với trung bình các mẫu. Phép kiểm tra bổ sung dùng khối vòng nối cuối năm với đầu năm trên các ngày có điểm. Cách này cho mỗi ngày cơ hội được chọn như nhau.",
        table(
            ["Phép", "So sánh", "Ngày", "Chênh lệch [95%]", "p", "p Holm", "p vòng", "p vòng Holm", "Kết luận chính"],
            [
                [
                    k,
                    labels[k],
                    r.days,
                    ci(r),
                    n(r.p, 5),
                    n(r.p_holm, 5),
                    n(r.p_circular, 5),
                    n(r.p_circular_holm, 5),
                    r.adjusted_conclusion,
                ]
                for k, r in stars.iterrows()
            ],
        ),
        f"Chỉ T5 còn rõ với cả hai cách lấy mẫu. Ở T12, khoảng riêng nằm trên 0 nhưng p tăng từ {n(stars.loc['T12'].p, 5)} lên {n(stars.loc['T12'].p_holm, 5)} sau hiệu chỉnh. Vì vậy chưa đủ bằng chứng cho lợi ích của bộ chọn trên 2017.",
        "*Tệp:* `stars/comparisons.csv` và `daily_losses.csv` của từng phép.",
    )


def grid():
    g = csv("T1/grid.csv")
    m = g[g.model == "mean"]
    an = csv("T1/anova.csv")
    tr = csv("T1/transfer.csv")
    rng = {k: (v.pinball.min(), v.pinball.max()) for k, v in m.groupby("year")}
    spread = {k: 100 * (b - a) / a for k, (a, b) in rng.items()}
    cur = {k: v[(v.cadence == 90) & (v.alert == 7) & (v.shadow == 28)].iloc[0] for k, v in m.groupby("year")}

    def cell(d):
        return f"({int(d['cadence']) or 'không'}, {int(d['alert']) or 'không'}, {int(d['shadow'])})"

    alerts = csv("T1/alert_on_off.csv")
    best = [m[m.year == k].sort_values("rank").head(5) for k in (2018, 2019)]
    add(
        "### T1. Toàn bộ 216 tổ hợp thiết lập",
        "**Câu hỏi.** Nhịp huấn luyện lại, mức cảnh báo và số ngày chạy thử được chọn lần lượt. Nếu thử mọi tổ hợp thì có ra thiết lập tốt hơn không?",
        "**Cách làm.** Nhịp {1, 3, 7, 30, 90, không} × cảnh báo {không, 4, 5, 6, 7, 8 trong 28 ngày} × chạy thử {0, 7, 14, 21, 28, 42 ngày}. Khi tắt cảnh báo, thời gian chạy thử không ảnh hưởng kết quả. Mỗi ô là trung bình bảy mô hình khởi đầu.",
        "**Bảng T1a. Thiết lập đang dùng (90, 7, 28) so với toàn bộ lưới**\n\n"
        + table(
            ["Chỉ tiêu", "2018", "2019"],
            [
                ["Pinball tốt nhất và kém nhất trong lưới"]
                + [f"{n(rng[k][0])} – {n(rng[k][1])}" for k in (2018, 2019)],
                ["Chênh giữa tốt nhất và kém nhất"] + [n(spread[k], 1) + "%" for k in (2018, 2019)],
                ["Pinball của thiết lập đang dùng"] + [n(cur[k].pinball) for k in (2018, 2019)],
                ["Kém ô tốt nhất"] + [n(100 * (cur[k].pinball - rng[k][0]) / rng[k][0], 2) + "%" for k in (2018, 2019)],
                ["Thứ hạng trong lưới", r1["current_rank"], r1["current_rank_next_year"]],
            ],
        ),
        f"Năm 2018, {r1['not_clearly_worse']} trong {r1['distinct_cells']} ô không kém rõ so với ô tốt nhất. Tương quan hạng (Spearman) giữa hai năm chỉ là **{n(r1['spearman'], 2)}**.",
        "**Bảng T1b. Năm ô tốt nhất mỗi năm** (nhịp, cảnh báo, chạy thử)\n\n"
        + table(
            ["Hạng", "2018", "Pinball", "2019", "Pinball"],
            [
                [i + 1, cell(a), n(a.pinball, 4), cell(b), n(b.pinball, 4)]
                for i, (a, b) in enumerate(zip(*[[r for _, r in t.iterrows()] for t in best]))
            ],
        ),
        "**Bảng T1c. Ô đứng đầu năm 2018 có còn đứng đầu năm 2019 không?** Chênh lệch với thiết lập đang dùng, chấm trên 2019\n\n"
        + table(
            ["Ô được chọn trên 2018", "Hạng năm 2019", "Chênh lệch [95%]", "Kết luận"],
            [
                [
                    f"★ Tốt nhất {cell(r1['best'])}",
                    tr.iloc[0]["rank"],
                    ci(stars.loc["T1"]),
                    stars.loc["T1"].adjusted_conclusion,
                ],
                [
                    f"Tốt nhất khi chạy thử từ 28 ngày {cell(r1['best_long_shadow'])}",
                    tr.iloc[1]["rank"],
                    ci(tr.iloc[1]),
                    tr.iloc[1].conclusion,
                ],
            ],
        ),
        "**Bảng T1d. Phần đóng góp vào khác biệt giữa các ô có cảnh báo** (tỷ lệ tổng bình phương)\n\n"
        + table(
            ["Thành phần", "2018", "2019"],
            [
                [
                    {
                        "cadence": "Nhịp huấn luyện lại",
                        "alert": "Mức cảnh báo",
                        "shadow": "Số ngày chạy thử",
                        "cadence:alert": "Nhịp × cảnh báo",
                        "cadence:shadow": "Nhịp × chạy thử",
                        "alert:shadow": "Cảnh báo × chạy thử",
                        "cadence:alert:shadow": "Cả ba",
                    }[t]
                ]
                + [pc(an[(an.year == k) & (an.term == t)].share.iloc[0]) for k in (2018, 2019)]
                for t in an.term.unique()
            ],
        ),
        "**Bảng T1e. Có cảnh báo so với không cảnh báo**. Trung bình qua các mức cảnh báo và thời gian chạy thử.",
        table(
            ["Nhịp (ngày)", "2018", "2019"],
            [
                [int(k) or "Không huấn luyện lại", *[n(v) for v in (t.no_alert - t.mean_with_alert)]]
                for k, t in alerts.groupby("cadence")
            ],
        ),
        f"Các tương tác chiếm {pc(an[(an.year == 2018) & an.term.str.contains(':')].share.sum())} tổng bình phương năm 2018 và {pc(an[(an.year == 2019) & an.term.str.contains(':')].share.sum())} năm 2019. Tỷ lệ này mô tả sự khác nhau trong một lưới có biên độ nhỏ.",
        f"**Câu có thể dùng.** Ô tốt nhất năm 2018 chỉ đứng thứ {tr.iloc[0]['rank']} năm sau. Chưa thấy lợi ích rõ khi chuyển sang ô đó. Thiết lập đang dùng được chọn trên 2018 nên có lợi thế trong năm này. Lưới chỉ chấm trên dữ liệu đúng và không đo khả năng chặn mô hình hỏng.",
        "*Tệp:* `T1/grid.csv`, `T1/transfer.csv`, `T1/anova.csv`, `T1/alert_on_off.csv`.",
    )


def components():
    e2, sc2 = csv("T2/effects.csv"), csv("T2/scores.csv")
    nm = {"adjust": "Chỉnh khoảng mỗi đêm", "refit": "Huấn luyện lại 90 ngày", "alert": "Cảnh báo và đổi mô hình"}

    def cov(k, a):
        return sc2[(sc2.model == "mean") & (sc2.year == k) & (sc2.adjust == a)].coverage_80.mean()

    effects = e2[e2.model == "mean"].set_index(["component", "year"])
    add(
        "### T2. Phần nào của C tạo ra khác biệt?",
        "**Cách làm.** Tám tổ hợp có hoặc không của ba phần. Tác động của một phần là trung bình chênh lệch giữa có và không có nó, qua bốn tổ hợp của hai phần kia. Trung bình bảy mô hình khởi đầu.",
        "**Bảng T2. Tác động đến pinball** (dương là có lợi)\n\n"
        + table(
            ["Phần", "2018", "2019"],
            [[label, *[ci(effects.loc[(key, year)]) for year in YEARS]] for key, label in nm.items()],
        ),
        f"Độ phủ trung bình khi **không** chỉnh khoảng là {pc(cov(2018, 0))} (2018) và {pc(cov(2019, 0))} (2019). Khi **có** chỉnh, độ phủ lần lượt là {pc(cov(2018, 1))} và {pc(cov(2019, 1))}. Mục tiêu là 80%.",
        "**Câu có thể dùng.** Chỉnh khoảng đưa độ phủ trung bình gần mục tiêu hơn. Các khoảng tin cậy của tác động lên pinball đều chứa 0.",
        "*Tệp:* `T2/effects.csv`, `T2/scores.csv`.",
    )


def switches():
    c3, s3, r3 = csv("T3/comparisons.csv"), csv("T3/scores.csv"), y("T3/result.yaml")
    sw = csv("T3/switches.csv")

    avg = s3[(s3.model == "mean") & (s3.policy == "average")].set_index("year")
    gate = r3["gate"].values()
    add(
        "### T3. C có giúp khi bắt đầu từ mô hình khác?",
        "Ở mỗi năm, nhóm lần lượt chạy B và C từ từng mô hình. Cả hai cùng huấn luyện lại mỗi 90 ngày. C có thêm cảnh báo và đổi mô hình.",
        "**Bảng T3a. C so với B**. Phép ★ dùng trung bình cả bảy mô hình năm 2019.",
        table(
            ["Mô hình khởi đầu", "2018", "2019"],
            [
                [name, ci(pick(c3, 2018, "C-B", m)), ci(stars.loc["T3"] if m == "mean" else pick(c3, 2019, "C-B", m))]
                for m, name in {"mean": "**Trung bình cả bảy**", "except_qr": "Trừ hồi quy phân vị", **MODELS}.items()
            ],
        ),
        "Năm 2018, chỉ LightGBM và XGBoost có lợi rõ khi xét riêng từng mô hình. Hồi quy Ridge và Elastic Net cũng có điểm tốt hơn nhưng khoảng còn chứa 0. Năm 2019 chưa thấy lợi ích rõ sau hiệu chỉnh.",
        "**Bảng T3b. Mọi lần C đổi mô hình**\n\n"
        + table(
            [
                "Ngày",
                "Bắt đầu từ",
                "Mô hình cũ",
                "Mô hình mới",
                "Số ngày theo dõi",
                "Pinball cũ",
                "Pinball mới",
                "Đúng hướng?",
            ],
            [
                [
                    r.date,
                    r.model,
                    r.old_model,
                    r.new_model,
                    r.days,
                    n(r.old_pinball),
                    n(r.new_pinball),
                    "chưa đủ 90 ngày"
                    if pd.isna(r.still_better)
                    else "có"
                    if str(r.still_better) == "True"
                    else "không",
                ]
                for r in sw.itertuples()
            ],
        ),
        f"Nhóm theo dõi riêng mô hình cũ và mới trong 90 ngày chấm được. Đổi đúng hướng nếu điểm mới thấp hơn. Các lần chuyển đến cùng một mô hình trong vòng 14 ngày từ lần đầu tính là một đợt. Có {r3['switches']} lần đổi, thuộc {r3['episodes_by_year']['2018']} đợt năm 2018 và {r3['episodes_by_year']['2019']} đợt năm 2019. Có {r3['switches_right']}/{r3['switches_judged']} lần đủ ngày đi đúng hướng. Tính theo điểm trung bình từng đợt thì có {r3['episodes_right']}/{r3['episodes_judged']} đợt đúng hướng.",
        f"Nếu áp dụng cổng kiểm tra trước khi dùng mô hình vừa học lại, cổng sẽ chặn {sum(x['would_be_blocked'] for x in gate)}/{sum(x['refits'] for x in gate)} lần.",
        "#### Mốc đơn giản bằng cách lấy trung bình đều bảy mô hình",
        "Lấy trung bình dự báo ở từng phân vị rồi chỉnh khoảng như B. Cách này vẫn phải chạy cả bảy mô hình mỗi đêm, nhưng không cần chọn mô hình thay thế.",
        "**Bảng T3c. Trung bình đều so với các cách vận hành**",
        table(
            ["Mốc đối chiếu", "2018", "2019", "Gộp"],
            [
                [name, *[ci(pick(c3, k, comp, m)) for k in (*YEARS, "pooled")]]
                for name, comp, m in (
                    ("C bắt đầu từ hồi quy phân vị", "average-C", QR),
                    ("C, trung bình bảy lần chạy", "average-C", "mean"),
                    ("B, trung bình bảy lần chạy", "average-B", "mean"),
                )
            ],
        ),
        f"Trung bình đều có pinball {n(avg.loc['2018'].pinball)} năm 2018 và {n(avg.loc['2019'].pinball)} năm 2019. Độ phủ lần lượt là {pc(avg.loc['2018'].coverage_80)} và {pc(avg.loc['2019'].coverage_80)}.",
        "**Câu có thể dùng.** Chưa phân biệt được trung bình đều với C bắt đầu từ hồi quy phân vị. Do tính lồi của hàm pinball, điểm của trung bình các dự báo không vượt trung bình điểm của chính các dự báo ấy trước khi chỉnh khoảng. Khi chỉnh riêng từng khoảng hoặc khi C đổi mô hình, bất đẳng thức đó không còn bảo đảm thứ tự điểm.",
        "*Tệp:* `T3/comparisons.csv`, `T3/scores.csv`, `T3/switches.csv`, `T3/events.csv`, `T3/gate_2018.csv`, `T3/gate_2019.csv`.",
    )


def aging():
    c4, s4, r4 = csv("T4/comparisons.csv"), csv("T4/scores.csv"), y("T4/result.yaml")

    def delta(k, comp):
        if k == "pooled" and comp in ("B-S2", "C-B"):
            return stars.loc["T4-" + comp[0]]
        return pick(c4, k, comp)

    add(
        "### T4. Một mô hình để càng lâu có càng kém không?",
        "**Cách làm.** Bảy mô hình chỉ học đến hết 31/12/2016, rồi chạy liền ba năm 2017 đến 2019. So việc để nguyên (có chỉnh khoảng), huấn luyện lại 90 ngày (B), C, và huấn luyện lại nhưng chỉ nhớ 337 ngày gần nhất.",
        "**Bảng T4a. Chênh lệch theo năm** (trung bình bảy mô hình)\n\n"
        + table(
            ["So sánh", "2017 (năm thứ 1)", "2018 (năm thứ 2)", "2019 (năm thứ 3)", "Gộp 2018–2019"],
            [
                [lab] + [ci(delta(k, comp)) for k in (2017, 2018, 2019, "pooled")]
                for lab, comp in (
                    ("Huấn luyện lại 90 ngày (B) so với để nguyên", "B-S2"),
                    ("C so với B", "C-B"),
                    ("C so với để nguyên", "C-S2"),
                    ("B học toàn bộ quá khứ so với B chỉ nhớ 337 ngày", "B-B_short"),
                    ("Chỉ nhớ 337 ngày so với để nguyên", "B_short-S2"),
                    ("Trung bình đều so với C", "average-C"),
                )
            ],
        ),
        "**Bảng T4b. Độ phủ của khoảng 80%**\n\n"
        + table(
            ["Cách", "2017", "2018", "2019"],
            [
                [lab]
                + [
                    pc(
                        s4[(s4.model == "mean") & (s4.year.astype(str) == str(k)) & (s4.policy == p)].coverage_80.iloc[
                            0
                        ]
                    )
                    for k in (2017, 2018, 2019)
                ]
                for lab, p in (
                    ("Để nguyên, không chỉnh khoảng", "A"),
                    ("Để nguyên, có chỉnh khoảng", "S2"),
                    ("B", "B"),
                    ("C", "C"),
                )
            ],
        ),
        "Nhóm chỉ có dữ liệu học từ 30/01 đến 31/12/2016 cho lần đầu. Năm 2017 đã dùng để chọn biến và thông số. Khi bước sang 2018, C giữ lịch sử điều chỉnh và mô hình đã chọn.",
        f"C đổi mô hình {r4['switches']} lần trong {r4['independent_episodes']} đợt độc lập. Có {r4['switches_right']}/{r4['switches_judged']} lần và {r4['episodes_right']}/{r4['episodes_judged']} đợt đủ ngày đi đúng hướng. Cổng kiểm tra sẽ chặn {r4['gate']['would_be_blocked']}/{r4['gate']['refits']} lần huấn luyện lại.",
        "**Câu có thể dùng.** Sau hiệu chỉnh, chưa phân biệt được B với S2 hoặc C với B khi gộp hai năm cuối. Không chỉnh khoảng thì độ phủ giảm qua các năm. Tuổi mô hình tăng cùng năm lịch nên chưa thể tách hai tác động. Trong phép so mô tả, B học trên toàn bộ quá khứ có lợi rõ so với chỉ học 337 ngày gần nhất.",
        "*Tệp:* `T4/comparisons.csv`, `T4/scores.csv`, `T4/switches.csv`, `T4/gate_2017.csv`.",
    )


def baseline():
    c5, s5 = csv("T5/comparisons.csv"), csv("T5/scores.csv")
    lab5 = {
        "mean": "**Trung bình hai mô hình**",
        "quantile_regression": "Hồi quy phân vị (tuyến tính)",
        "lightgbm": "LightGBM (cây)",
    }
    add(
        "### T5. Mức nền 90 ngày thay đổi lợi ích của huấn luyện lại ra sao?",
        "**Câu hỏi.** Các mô hình tiểu cầu dự báo **phần lệch** so với trung bình 90 ngày gần nhất, rồi cộng lại trung bình đó. Trung bình này tự đổi mỗi đêm. Mức nền này có làm giảm lợi ích của việc huấn luyện lại trên chuỗi tiểu cầu không?",
        "**Cách làm.** Hai mô hình, hai cách đặt bài toán: có mức nền như hiện nay, và dự báo thẳng nhu cầu. Với mỗi cách, so huấn luyện lại 90 ngày với không huấn luyện lại. Pinball trước khi chỉnh khoảng.",
        "**Bảng T5a. Lợi ích của huấn luyện lại 90 ngày so với không huấn luyện lại**\n\n"
        + table(
            ["Mô hình", "2018", "2019", "Gộp"],
            [
                [f"{lab5[k]}, **{'không có' if comp == 'direct' else 'có'}** mức nền"]
                + [ci(pick(c5, yr, comp, k)) for yr in (2018, 2019, "pooled")]
                for k in lab5
                for comp in ("direct", "level")
            ],
        ),
        "**Bảng T5b. Hiệu của hai lợi ích** (dương: huấn luyện lại giúp nhiều hơn khi không có mức nền)\n\n"
        + table(
            ["Mô hình", "2018", "2019", "Gộp"],
            [
                [lab5[k]]
                + [
                    ci(stars.loc["T5"] if yr == "pooled" and k == "mean" else pick(c5, yr, "direct-level", k))
                    for yr in (2018, 2019, "pooled")
                ]
                for k in lab5
            ],
        ),
        "**Bảng T5c. Pinball của bốn cách** (trung bình hai mô hình)\n\n"
        + table(
            ["Cách", "2018", "2019"],
            [
                [lab]
                + [
                    n(s5[(s5.model == "mean") & (s5.year.astype(str) == str(k)) & (s5.policy == p)].pinball.iloc[0])
                    for k in (2018, 2019)
                ]
                for lab, p in (
                    ("Không mức nền, không huấn luyện lại", "direct_fixed"),
                    ("Không mức nền, huấn luyện lại 90 ngày", "direct_refit"),
                    ("Có mức nền, không huấn luyện lại", "level_fixed"),
                    ("Có mức nền, huấn luyện lại 90 ngày", "level_refit"),
                )
            ],
        ),
        "Không có mức nền, huấn luyện lại giảm điểm ở cả hai mô hình trong cả hai năm. LightGBM có mức giảm lớn hơn, có thể vì mô hình cây khó dự báo mức cao hơn mức đã thấy. Thí nghiệm chưa kiểm tra cơ chế này. Có mức nền, huấn luyện lại còn làm điểm LightGBM năm 2019 xấu đi trong phép so mô tả.",
        "Thông số được dò cho cách dùng mức nền. Bảng T5c chỉ giúp đọc hiệu của hai lợi ích. Không dùng bảng này để xếp hạng hai cách đặt bài toán.",
        "**Câu có thể dùng.** Trên chuỗi tiểu cầu, lợi ích của huấn luyện lại nhỏ hơn rõ rệt khi có mức nền cập nhật mỗi đêm. Kết luận này áp dụng cho trung bình hai mô hình trong hai năm đã xét.",
        "*Tệp:* `T5/comparisons.csv`, `T5/scores.csv`.",
    )


def inference():

    old = csv("t6_previous.csv")
    ev = csv("t6_events.csv")
    ca18 = pairs.query("year==2018 and policy=='C' and against=='A'").iloc[0]
    ca = pairs.query("year==2019 and policy=='C' and against=='A'").iloc[0]
    sets = pd.concat([csv(f"t6_mcs_{k}.csv") for k in YEARS])

    def removed(t):
        return ", ".join(MODELS[m] for m in t.loc[~t.kept_90, "model"]) or "Không có"

    add(
        "### T6. Nghiên cứu này thấy được khác biệt cỡ nào?",
        '**Câu hỏi.** "Chưa phân biệt được" có nghĩa là không có khác biệt, hay là nghiên cứu quá nhỏ để thấy?',
        "**Bảng T6a. Ngưỡng phát hiện thay đổi pinball với xác suất 80% và mức kém hơn còn chưa bị loại trừ**\n\n"
        + table(
            [
                "Cặp",
                "Năm",
                "Chênh lệch [95%]",
                "Giảm (túi)",
                "Giảm (%)",
                "Tăng (túi)",
                "Tăng (%)",
                "Mốc 2,8 lần độ lệch chuẩn (túi)",
                "Mức kém chưa loại trừ (%)",
                "p bootstrap",
                "p Diebold–Mariano",
            ],
            [
                [
                    f"{r.policy} so với {r.against}",
                    r.year,
                    ci(r),
                    n(r.mde80_pos),
                    n(r.mde80_pos_pct_ref, 1),
                    n(r.mde80_neg),
                    n(r.mde80_neg_pct_ref, 1),
                    n(r.mde80_normal),
                    n(r.harm_not_excluded_pct_ref, 1),
                    n(r.bootstrap_p),
                    n(r.dm_p),
                ]
                for r in pairs.itertuples()
                if not pd.isna(r.mde80_pos)
            ],
        ),
        "Bảng T6a xét nghiên cứu gốc, bắt đầu từ hồi quy phân vị. Mức tăng và giảm tính theo điểm của cách làm mốc. Cột p bootstrap dùng phép lấy mẫu khối cho từng cặp. Bảng T6b tính lại p với 50.000 mẫu cho từng nhóm quyết định.",
        "Các cặp S1 với A (cả hai năm) và C với B (2018) có dự báo trùng nhau nên không có gì để ước lượng.",
        power
        + f" Năm 2018, ngưỡng phát hiện khi so C với A là {n(ca18.mde80_pos_pct_ref, 2)}%. Đây là ước lượng sau khi có dữ liệu.",
        f"Không dùng ngưỡng phát hiện làm giới hạn của lợi ích. Năm 2019, pinball của A là {n(ca.pinball_reference, 5)}. Chia hai đầu khoảng của C so với A cho điểm này cho thấy C có thể kém tới {pc(-ca.gain_low / ca.pinball_reference, 2)} hoặc tốt hơn tới {pc(ca.gain_high / ca.pinball_reference, 2)} trong khoảng 95%.",
        "Kiểm định Diebold–Mariano dùng độ trễ 13 ngày và hiệu chỉnh cho dự báo trước một ngày. Kiểm định giả định chênh lệch ổn định theo thời gian. Đổi mô hình giữa năm có thể làm giả định này sai.",
        "**Bảng T6b. Hiệu chỉnh cho việc so nhiều lần** (Holm và Benjamini–Hochberg, theo từng họ quyết định cũ)\n\n"
        + table(
            ["Họ", "Phương án", "So với", "Chênh lệch", "p", "p Holm", "p Benjamini–Hochberg"],
            [
                [
                    {
                        "predictors_2018": "Bộ biến, 2018",
                        "cadence_2018": "Nhịp, 2018",
                        "alert_level_2018_shadow14": "Cảnh báo, chạy thử 14 ngày",
                        "alert_level_2018_shadow28": "Cảnh báo, chạy thử 28 ngày",
                        "policies_2018": "Cách vận hành, 2018",
                        "policies_2019": "Cách vận hành, 2019",
                    }[r.family],
                    r.candidate,
                    {"none": "không", "initial": "hai biến đầu"}.get(r.reference, r.reference),
                    n(r.gain, 4),
                    n(r.p),
                    n(r.holm_p),
                    n(r.bh_p),
                ]
                for r in old[old.status == "recomputed"].itertuples()
            ],
        ),
        f"Không phép nào trong {int((old.status == 'recomputed').sum())} phép tính lại còn rõ sau hiệu chỉnh theo từng nhóm. Thiếu điểm từng ngày cho {int((old.status != 'recomputed').sum())} phép khác nên không thể kết luận về chúng.",
        "**Bảng T6c. Mức cảnh báo 7 của 2018, có và không có đợt tháng 4, chưa hiệu chỉnh** (C so với B, trung bình bảy mô hình)\n\n"
        + table(
            ["Chạy thử", "Đợt tháng 4/2018", "Số lần đổi", "Chênh lệch [95%]", "Kết luận"],
            [
                [f"{r.shadow_days} ngày", "bỏ" if r.exclude_April else "giữ", r.switches, ci(r), r.conclusion]
                for r in ev.itertuples()
            ],
        ),
        "**Cách đọc.** Toàn bộ lợi ích đo được của cảnh báo năm 2018 đến từ một đợt. Bỏ đợt đó thì không còn lần đổi nào và chênh lệch bằng 0. Khi giữ đợt đó, khoảng riêng không chứa 0 nhưng phép so chưa đủ bằng chứng sau hiệu chỉnh ở bảng T6b.",
        "**Bảng T6d. Tập tin cậy mô hình ở mức 90%**",
        "Nhóm so bảy mô hình của B sau chỉnh khoảng. Phương pháp Hansen và cộng sự lần lượt loại mô hình có bằng chứng kém hơn. Thống kê chính T_R xét các cặp. Thống kê bổ sung T_max xét từng mô hình so với trung bình.",
        table(
            ["Năm", "Thống kê", "Số giữ lại", "Mô hình bị loại"],
            [[yr, stat, int(t.kept_90.sum()), removed(t)] for (yr, stat), t in sets.groupby(["year", "stat"])],
        ),
        "Năm 2018, cả hai cách giữ toàn bộ mô hình. Năm 2019, hai cách loại hai mô hình khác nhau. Kết quả chưa xác định một mô hình duy nhất nên dùng.",
        "*Tệp:* `t6_pairs.csv`, `t6_previous.csv`, `t6_events.csv`, `t6_switches.csv`, `t6_mcs_2018.csv`, `t6_mcs_2019.csv`.",
    )


def faults():
    F = {
        "missing day": "Thiếu một ngày",
        "duplicated day": "Ghi trùng một ngày",
        "negative number": "Số âm",
        "one zero too many": "Gõ thừa một số 0",
        "zero instead of empty": "Ghi 0 thay ô trống",
    }
    scenarios = one.set_index(["year", "fault", "A_check", "policy"])

    def ofp(yr, f, chk, pol):
        return scenarios.loc[(yr, f, chk, pol)]

    add(
        "### T7. Nếu lỗi dữ liệu hiếm, hệ thống còn giúp được gì?",
        f"Nhóm đưa từng loại lỗi vào ngày 15 của từng tháng, {int(weekly.loc['C'].injections)} lần mỗi loại mỗi năm. Giả sử tác động cộng dồn, số thao tác bằng số thao tác khi không lỗi cộng số lỗi nhân với số thao tác thêm cho mỗi lỗi. Hai bảng đầu dùng lỗi thiếu một ngày.",
        "**Bảng T7a. Thao tác của người mỗi năm** (số liệu 2019)\n\n"
        + table(
            ["Cách", "Năm không có lỗi", "Thêm cho mỗi lỗi"],
            [
                [
                    lab,
                    n(ofp(2019, "missing day", chk, pol).baseline_actions, 0),
                    n(ofp(2019, "missing day", chk, pol).actions_per_fault, 1),
                ]
                for lab, chk, pol in (
                    ("A, xem lại mỗi tháng", "monthly", "A"),
                    ("A, xem lại mỗi tuần", "weekly", "A"),
                    ("A, xem lại mỗi ngày", "daily", "A"),
                    ("S1, B, C", "weekly", "C"),
                )
            ],
        ),
        "**Bảng T7b. Số lỗi mỗi năm mà thao tác của C bằng của A** (dưới mức này C ít việc hơn)\n\n"
        + table(
            ["A xem lại", "2018", "2019"],
            [
                [lab] + [n(ofp(k, "missing day", chk, "C").faults_at_equality, 2) for k in (2018, 2019)]
                for lab, chk in (("mỗi tháng", "monthly"), ("mỗi tuần", "weekly"), ("mỗi ngày", "daily"))
            ],
        ),
        "**Bảng T7c. Mỗi lỗi, C tránh được bao nhiêu so với A xem lại mỗi tuần?**\n\n"
        + table(
            ["Loại lỗi", "Túi lệch, 2018", "Túi lệch, 2019", "Dự báo sai, 2018", "Dự báo sai, 2019"],
            [
                [F[f]]
                + [n(ofp(k, f, "weekly", "C").bags_avoided, 0) for k in (2018, 2019)]
                + [n(ofp(k, f, "weekly", "C").wrong_forecasts_avoided, 1) for k in (2018, 2019)]
                for f in F
            ],
        ),
        f"‘Túi lệch’ là tổng độ lệch so với dự báo khi không có lỗi. Với lỗi gõ thừa số 0 năm 2018, C giảm tổng độ lệch nhưng lại làm tăng số dự báo bị ảnh hưởng. Cùng phép so với A, S1 tránh được {n(ofp(2018, 'one zero too many', 'weekly', 'S1').wrong_forecasts_avoided, 1)} dự báo sai mỗi lỗi.",
        f"**Câu có thể dùng.** Trong kịch bản không lỗi năm 2019, C bớt {saved} thao tác so với A kiểm tra hằng tuần. Với lỗi thiếu ngày, hai cách cần số thao tác bằng nhau ở {cross} lỗi mỗi năm. Khi hệ thống ngừng, không có điểm cắt trong kịch bản kiểm tra hằng tuần. Tệp kết quả tách riêng trường hợp này và có cả phép tính bỏ tháng 12.",
        "S1, B và C kiểm tra và chặn năm loại lỗi dữ liệu theo cùng quy tắc. Lợi ích chặn lỗi thuộc bước kiểm tra dữ liệu. Tác động lên dự báo sau khi lỗi lọt qua có thể khác nhau. Theo người làm khóa luận, lỗi rất hiếm vì sổ được đối chiếu chặt. Đây là lời kể, chưa có số đếm. Chưa thể đổi số thao tác thành thời gian hay tiền.",
        "*Tệp:* `t7_scenarios.csv`.",
    )


def calibration():
    yr9 = cal[cal.split == "year"]
    add(
        "### T9. Khoảng dự báo đáng tin đến đâu?",
        "**Bảng T9a. Cả năm** (mục tiêu: 10%, 50%, 90% số ngày không vượt từng phân vị; 80% số ngày nằm trong khoảng)\n\n"
        + table(
            [
                "Năm",
                "Cách",
                "Trong khoảng",
                "≤ phân vị 10%",
                "≤ trung vị",
                "≤ phân vị 90%",
                "Chuỗi ngày vượt cận trên dài nhất",
                "Chuỗi ngày ngoài khoảng dài nhất",
            ],
            [
                [
                    r.year,
                    r.policy,
                    pc(r.coverage),
                    pc(r.le_q10),
                    pc(r.le_q50),
                    pc(r.le_q90),
                    int(r.longest_above),
                    int(r.longest_outside),
                ]
                for r in yr9.itertuples()
            ],
        ),
        "**Bảng T9b. Độ phủ theo quý, theo thứ và theo mức nhu cầu dự báo**\n\n"
        + table(
            ["Nhóm ngày", "2018 A", "2018 C", "2019 A", "2019 S2", "2019 C"],
            [
                [lab]
                + [
                    pc(q9(sp, g, k, p), 0)
                    for k, p in ((2018, "A"), (2018, "C"), (2019, "A"), (2019, "S2"), (2019, "C"))
                ]
                for sp, items in (
                    ("quarter", [(i, f"Quý {i}") for i in range(1, 5)]),
                    (
                        "weekday",
                        [
                            (i, d)
                            for i, d in enumerate(
                                ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"), 1
                            )
                        ],
                    ),
                    ("tertile", [(1, "Dự báo thấp"), (2, "Dự báo vừa"), (3, "Dự báo cao")]),
                )
                for g, lab in items
            ],
        ),
        "Ba nhóm thấp, vừa và cao chia đều theo trung vị dự báo của A trong từng năm. Mọi cách dùng cùng ngày trong mỗi nhóm. Ngày thiếu ngắt chuỗi.",
        f"**Câu có thể dùng.** Năm 2019, chỉ thêm bước chỉnh khoảng trên dữ liệu đúng đã đưa độ phủ từ {pc(q9('year', 1, 2019, 'A'))} ở A lên {pc(q9('year', 1, 2019, 'S2'))} ở S2. Trong quý đầu năm, độ phủ của A là {pc(q9('quarter', 1, 2019, 'A'))}, của C là {pc(q9('quarter', 1, 2019, 'C'))}. Độ phủ cả năm gần mục tiêu vẫn có thể che khuất chênh lệch giữa các ngày trong tuần.",
        "*Tệp:* `t9_calibration.csv`.",
    )


def reaction():
    c11, d11, f11 = csv("T11/comparisons.csv"), csv("T11/delays_by_rise.csv"), csv("T11/refits.csv")
    s11 = csv("T11/scores.csv")
    B = {k: s11[(s11.model == "mean") & (s11.year == k) & (s11.policy == "B")].pinball.iloc[0] for k in (2018, 2019)}

    def g11(k, comp):
        return c11[(c11.year == k) & (c11.comparison == comp)].iloc[0]

    add(
        "### T11. Phát hiện và phản ứng nhanh hơn có giúp dự báo tiểu cầu không?",
        "C chỉ đếm ngày vượt cận trên. Trong khi ứng viên đang chạy thử, cảnh báo có thể mở lại nhưng không bắt đầu phép so mới. Bản nhạy hơn cho phép so lại sau 7 ngày. Bản huấn luyện ngay giữ nguyên loại mô hình. Hai lần học do cảnh báo phải cách nhau ít nhất 28 ngày.",
        "**Bảng T11a. Chênh lệch với B, trừ dòng cuối** (trung bình bảy mô hình)\n\n"
        + table(
            ["Cách", "2018", "2019"],
            [
                [lab] + [ci(g11(k, comp)) for k in (2018, 2019)]
                for lab, comp in (
                    ("Nhạy, 4/28 ngày, so trên 14 ngày, chạy thử 7 ngày", "fast-B"),
                    ("Cảnh báo thì huấn luyện lại ngay", "reactive-B"),
                    ("Biết trước tương lai (mức trần)", "hindsight-B"),
                )
            ]
            + [["Nhạy so với C đang dùng"] + [ci(g11(k, "fast-C")) for k in (2018, 2019)]],
        ),
        f"Nếu biết trước mô hình tốt nhất của từng khối 28 ngày, mức giảm so với B là {pc(g11(2018, 'hindsight-B').gain / B[2018])} năm 2018 và {pc(g11(2019, 'hindsight-B').gain / B[2019])} năm 2019. Mức trần này chỉ áp dụng cho các khối cố định. Không thể biết trước kết quả khi vận hành.",
        "**Bảng T11b. Độ trễ từ đầu đợt tăng đến cảnh báo mới trong 56 ngày**",
        table(
            [
                "Bắt đầu",
                "Tăng (túi/ngày)",
                "Số mô hình có cảnh báo",
                "Trễ trung vị (ngày)",
                "Ngắn nhất",
                "Dài nhất",
                "Thay đổi nền (túi)",
                "Tỷ lệ so với mức tăng",
                "Thay đổi phần nới (túi)",
                "Phần nới cuối kỳ (túi)",
            ],
            [
                [
                    r.rise,
                    n(r.demand_change, 1),
                    r.opened,
                    n(r.median_delay, 0),
                    n(r.shortest, 0),
                    n(r.longest, 0),
                    n(r.level_change, 1),
                    pc(r.level_share, 0),
                    n(r.adjustment_change, 1),
                    n(r.adjustment, 1),
                ]
                for r in d11.itertuples()
            ],
        ),
        "Mức tăng là nhu cầu trung bình trong 28 ngày kể từ đầu đợt trừ đi trung bình 28 ngày trước đó. Mức nền và phần điều chỉnh cận trên của B được so giữa ngày đầu và ngày thứ 28. Phần nới âm nghĩa là cận trên được hạ xuống.",
        f"**Câu có thể dùng.** Không mô hình nào mở cảnh báo mới trong {int((d11.opened == 0).sum())}/{len(d11)} đợt tăng. Có {len(f11)} lần huấn luyện do cảnh báo trên cả hai năm và bảy lần chạy. Chưa thấy lợi ích rõ của việc huấn luyện ngay hoặc phản ứng nhạy hơn.",
        "*Tệp:* `T11/comparisons.csv`, `T11/delays.csv`, `T11/delays_by_rise.csv`, `T11/hindsight.csv`, `T11/refits.csv`.",
    )


def predictors():
    settings = y("T12/result.yaml")
    tuned = csv("T12/tuned.csv").set_index("selection")
    transfer = csv("T12/transfer.csv")
    means = transfer.query("model=='mean'").pivot(index="policy", columns="year", values="pinball")
    choices = csv("T12/selection.csv").pivot(index="model", columns="year", values="groups")
    current = transfer.query("year==2019 and policy=='current' and model!='mean'").set_index("model").groups
    hindsight = transfer.query("year==2019 and policy=='hindsight' and model!='mean'").set_index("model").groups
    comparisons = csv("T12/comparisons.csv").query("model=='mean'").set_index("comparison")
    fields = {
        "weekday": "Thứ",
        "holiday": "Lễ",
        "holiday_window": "Quanh lễ",
        "short_lags": "Trễ ngắn",
        "medium_lags": "Trễ vừa",
        "weather": "Thời tiết",
    }

    def group_list(value):
        return ", ".join(label.lower() for k, label in fields.items() if k in value.split("+"))

    trials = pd.read_csv(RESULTS.parent / "1_predictor_trials.csv")
    original = trials.query("model=='hist_gbdt' and candidate=='holiday_window' and outcome=='added'").iloc[0]
    tree = transfer.query("model=='hist_gbdt' and year==2017").set_index("policy")
    assert all(choices.loc[m, 2019] == hindsight[m] for m in MODELS)
    draws = yaml.safe_load((ROOT / "configs/public/robustness_study.yaml").read_text())["selection_draws"]
    add(
        "### T12. Việc chọn biến dự báo tiểu cầu có phụ thuộc quá nhiều vào năm chọn không?",
        "**Có, nếu muốn xác định một bộ biến ổn định.** "
        + selection
        + " Tuy vậy, chưa thấy chọn lại khi vận hành giúp giảm sai số một cách nhất quán.",
        f"**T12.1. Chuyển bộ biến giữa các năm.** Hai biến ban đầu là nhu cầu ngày trước và trung bình bảy ngày trước, mỗi biến đều trừ mức nền hiện tại. Mỗi bước thêm nhóm làm pinball giảm nhiều nhất. Dừng khi không còn nhóm nào làm giảm điểm. Nhóm tính đủ {settings['combinations']} tổ hợp cho mỗi mô hình, học lại mỗi 30 ngày với thông số ban đầu.",
        table(
            ["Bộ biến", "Pinball 2017", "Pinball 2018", "Pinball 2019"],
            [
                [label, *[n(means.loc[k, yr], 4) for yr in (2017, *YEARS)]]
                for k, label in (
                    ("initial", "Chỉ hai biến đầu"),
                    ("selected_2017", "Chọn trên 2017"),
                    ("selected_2018", "Chọn trên 2018"),
                    ("selected_2019", "Chọn trên 2019"),
                    ("current", "Bộ đang dùng"),
                    ("all", "Thêm cả sáu nhóm"),
                )
            ],
        ),
        "Bảng lấy trung bình bảy mô hình. Chấm cùng năm chọn hoặc dùng năm sau để chọn cho năm trước chỉ có ý nghĩa mô tả.",
        table(
            ["Mô hình", "Đang dùng", "Chọn trên 2017", "Chọn trên 2018", "Chọn trên 2019"],
            [[m, group_list(current[m]), *[group_list(choices.loc[m, k]) for k in (2017, *YEARS)]] for m in MODELS],
        ),
        "‘Thứ’ là ngày trong tuần. ‘Quanh lễ’ là khoảng thời gian trước và sau ngày lễ, mỗi phía hai tuần. Độ trễ ngắn dùng ngày thứ hai và thứ ba trước ngày dự báo. Độ trễ vừa dùng các mốc 7, 14, 28 ngày và trung bình 28 ngày. Thời tiết lấy từ ngày trước.",
        f"**Vì sao bộ đang dùng khác bộ chọn lại trên 2017?** Với cây tăng cường theo biểu đồ tần số, nghiên cứu gốc xếp cột theo thứ tự thêm nhóm. Thêm nhóm quanh lễ giảm pinball {n(original.gain, 5)} túi. T12 xếp theo thứ tự trong cấu hình để mỗi tổ hợp chỉ có một thứ tự cột. Cùng nhóm đó làm tăng pinball {n(tree.loc['current'].pinball - tree.loc['selected_2017'].pinball, 5)} túi. Học lại riêng hai cặp với cùng dữ liệu và thông số xác nhận chỉ đổi thứ tự cột đã đủ đảo chiều. T12.6 giữ thứ tự gốc cho bộ đang dùng.",
        "**T12.2. Bộ chọn trên 2017 so với hai biến đầu, chấm năm 2019**",
        table(
            ["Mô hình", "Chênh lệch [95%]"],
            [
                [r.model, ci(r, 4)]
                for r in csv("T12/comparisons.csv")
                .query("comparison=='selected_2017-initial' and model!='mean'")
                .itertuples()
            ]
            + [["★ Trung bình bảy mô hình", ci(stars.loc["T12"])]],
        ),
        f"Sau Holm, p = {n(stars.loc['T12'].p_holm, 5)}. Chưa đủ bằng chứng về lợi ích trung bình. Khi dùng thông số đã dò, chênh lệch với hai biến đầu là {ci(tuned.loc['selected_2017'], 5)} cho bộ chọn lại trên 2017 và {ci(tuned.loc['current'], 5)} cho bộ đang dùng. Đây là các đối chiếu mô tả, không thuộc sáu phép chính.",
        f"**T12.3. Độ ổn định khi chọn lại trên {draws:,} mẫu khối của năm 2017**".replace(",", "."),
        table(
            ["Mô hình", *fields.values(), "Đúng bộ đang dùng"],
            [[m, *[pc(row[g]) for g in fields], pc(row.same_as_current)] for m, row in stable.iterrows()],
        ),
        f"Các cột nhóm biến ghi tỷ lệ mẫu có chọn nhóm đó. Cột cuối đòi hỏi toàn bộ lựa chọn trùng với bộ đang dùng. Khi chuyển từ 2017 sang 2018, {int((choices[2018] != choices[2017]).sum())}/{len(choices)} mô hình đổi bộ. Từ 2017 sang 2019, con số này là {int((choices[2019] != choices[2017]).sum())}/{len(choices)}.",
        "**T12.4–T12.5. Các đối chiếu mô tả trên 2019**",
        table(
            ["So sánh", "Chênh lệch [95%]"],
            [
                [label, ci(comparisons.loc[key])]
                for label, key in (
                    ("Cả sáu nhóm so với hai biến đầu", "all-initial"),
                    ("Tốt nhất khi biết trước 2019 so với bộ đang dùng", "hindsight-current"),
                    ("Chọn từng nhóm trên 2019 so với bộ đang dùng", "selected_2019-current"),
                    ("Chọn trên 2018 so với chọn trên 2017", "selected_2018-selected_2017"),
                )
            ],
        ),
        f"Đối chiếu riêng toàn bộ dự báo lưu cho {settings['combinations']} tổ hợp xác nhận quy tắc thêm từng nhóm tìm đúng bộ duy nhất có điểm thấp nhất năm 2019 ở cả {len(choices)} mô hình. Vì thế hai dòng giữa trùng nhau. Cả hai đều dùng kết quả tương lai. Không thể coi phần chênh lệch này là lợi ích sẽ thu được khi vận hành. Chuyển năm chọn từ 2017 sang 2018 chưa có lợi rõ.",
        "*Tệp:* `T12/transfer.csv`, `T12/selection.csv`, `T12/stability.csv`, `T12/comparisons.csv`, `T12/tuned.csv` và `../1_predictor_trials.csv`.",
    )

    gains = csv("T12/operational_gains.csv").set_index(["policy", "year"])
    ops = csv("T12/operational.csv")
    versions = {"scheduled": "C + lịch", "alert": "C + cảnh báo"}
    assert gains.loc[("alert", "2018")].gain < 0 < gains.loc[("alert", "2019")].gain
    assert gains.loc[("alert", "pooled")].gain_low < 0 and gains.loc[("scheduled", "pooled")].gain_high < 0
    assert not settings["alert_version_may_be_added_switched_off"] and not settings["alert_version_recommended"]
    add(
        "#### T12.6. Có nên chọn lại biến khi vận hành?",
        "Dùng thông số vận hành và nhịp 90 ngày. **C + lịch** chọn lại cho bảy mô hình mỗi lần học lại sau lần đầu, trên 365 ngày có điểm ngay trước đó. **C + cảnh báo** chỉ chọn lại khi mở phép so. Nhóm chọn biến trên 365 ngày có điểm ngay trước cửa sổ so sánh 28 ngày. Hai cửa sổ không trùng nhau. Mô hình đang phục vụ vẫn giữ bộ cũ. Ứng viên phải qua 28 ngày chạy thử.",
        "Chọn biến, so ứng viên và chạy thử dùng điểm trước chỉnh khoảng. Cảnh báo và kết quả dưới đây dùng khoảng người dùng thấy.",
        table(
            ["So với C", "2018", "2019", "Gộp"],
            [
                [label, *[ci(gains.loc[(k, yr)], 5) for yr in ("2018", "2019", "pooled")]]
                for k, label in versions.items()
            ],
        ),
        table(
            ["Năm", "Cách", "Pinball", "Sai số tuyệt đối trung bình (túi)", "Độ phủ", "Độ rộng (túi)"],
            [
                [r.year, versions.get(r.policy, "C"), n(r.pinball, 5), n(r.mae), pc(r.coverage_80), n(r.mean_width)]
                for r in ops[ops.model == "mean"].itertuples()
            ],
        ),
        "**Chi phí cho một lần chạy theo từng mô hình khởi đầu**",
        table(
            [
                "Năm",
                "Bắt đầu từ",
                "Cách",
                "Lượt chọn",
                "Bộ đổi",
                "Quay lại bộ cũ",
                "Lần học thêm",
                "Lần đổi khi phục vụ",
            ],
            [
                [
                    r.year,
                    r.model,
                    versions[r.policy],
                    int(r.selection_rounds),
                    int(r.changed),
                    int(r.returned),
                    int(r.extra_fits),
                    int(r.switches),
                ]
                for r in ops.query("model!='mean' and policy!='C'").itertuples()
            ],
        ),
        "Mỗi lượt chọn xét cả bảy mô hình. Cột bộ đổi đếm các bộ khác lượt trước, kể cả ứng viên chưa phục vụ. Quay lại là một phần trong số đó. Số lần học thêm là ước tính khi không dùng lại dự báo đã tính. Các dòng là những lần chạy thay thế nhau.",
        "**Quyết định theo giao thức.** Chỉ bản theo cảnh báo được xét để thêm ở trạng thái tắt. Điểm trung bình không được cao hơn C ở bất kỳ năm nào và phải thấp hơn C ở ít nhất một năm, sau khi bỏ qua sai số làm tròn. Năm 2018 điểm cao hơn C, dù khoảng riêng chứa 0. Năm 2019 điểm thấp hơn C. Điều kiện khuyên bật cũng không đạt vì hai năm trái dấu và đầu dưới khoảng gộp âm.",
        "**"
        + verdict
        + "** Bản theo lịch kém C rõ trong phép so mô tả gộp hai năm. Xét riêng thì năm 2018 kém rõ, còn năm 2019 chưa phân biệt được.",
        "*Tệp:* `T12/operational.csv`, `T12/operational_gains.csv`, `T12/result.yaml`.",
    )


def hospital():
    add(
        "### T10. Hồng cầu tại bệnh viện",
        "Nhóm chấm pinball trên khoảng người dùng thấy và tính khoảng tin cậy theo cùng quy tắc lấy mẫu khối như với tiểu cầu. Phần này chỉ nêu kết luận bằng lời.",
        table(
            ["Thay đổi", "Pinball", "Độ phủ"],
            [
                ["Thêm chỉnh khoảng hằng đêm sau kiểm tra dữ liệu", "Tốt hơn rõ", "Tốt hơn rõ"],
                ["Thêm huấn luyện lại định kỳ sau chỉnh khoảng", "Tốt hơn rõ", "Chưa đủ bằng chứng"],
                [
                    "Thêm cảnh báo, so mô hình và chạy thử",
                    "Không có khác biệt nào xảy ra",
                    "Không có khác biệt nào xảy ra",
                ],
                ["Toàn bộ C so với chỉ kiểm tra dữ liệu", "Tốt hơn rõ", "Tốt hơn rõ"],
            ],
        ),
        "Với khối ngắn hơn, chưa đủ bằng chứng về lợi ích của chỉnh khoảng đối với pinball. Khi đó, bằng chứng về việc giảm sai số tuyệt đối trung bình cũng yếu đi ở bước huấn luyện lại và ở toàn bộ quy trình. Với khối dài hơn, kết luận về huấn luyện lại giữ nguyên.",
        "Không có lần đổi mô hình nào nên cơ chế cảnh báo và thay mô hình chưa được kiểm nghiệm trên chuỗi này.",
        "**Câu có thể dùng.** Trên chuỗi hồng cầu này, huấn luyện lại định kỳ giúp giảm pinball rõ ngay cả khi đã chỉnh khoảng. Trên chuỗi tiểu cầu có mức nền tự cập nhật, chưa đo được lợi ích tăng thêm rõ ràng. Vì vậy cần theo dõi hiệu quả huấn luyện lại trên từng chuỗi.",
        "**Không được viết.** “C phù hợp nhất với mọi bệnh viện” hoặc “Cảnh báo đã cải thiện dự báo hồng cầu”. Nghiên cứu chưa kiểm tra nguyên nhân khác biệt giữa các chuỗi.",
        "Các lượt chạy hằng đêm bắt đầu trước khi khóa giao thức. Phép so tuân theo quy tắc đã khóa. Kết luận chỉ áp dụng cho chuỗi ở bệnh viện này. Số liệu được tính từ dữ liệu riêng của bệnh viện và không công bố. Vì vậy người đọc không thể tự kiểm tra kết quả.",
    )


def closing():
    add(
        "### O1. Nhật ký vận hành trên Amazon Web Services (AWS)",
        GAP,
        "### O2. Diễn tập phục hồi trên bản sao",
        GAP,
        "### O3. Tái lập và truy vết bởi tác nhân phần mềm",
        GAP,
        "## 4. Trả lời ngắn cho hội đồng",
        table(
            ["Nếu hội đồng hỏi", "Trả lời", "Mục"],
            [
                [
                    "Chọn lần lượt có bỏ sót thiết lập tốt hơn?",
                    "Ô đứng đầu năm 2018 chưa cho thấy lợi ích rõ trong năm sau.",
                    "T1",
                ],
                ["Nhóm có đủ dữ liệu để kết luận không có khác biệt?", "Không. " + power, "T6"],
                [
                    "Nhóm đã hiệu chỉnh khi so nhiều lần chưa?",
                    "Có. Chỉ tác động của mức nền lên lợi ích huấn luyện lại còn rõ sau Holm trong sáu phép chính.",
                    "★",
                ],
                [
                    "Bằng chứng cho mức cảnh báo đang dùng có bền không?",
                    "Bỏ đợt tháng 4/2018 thì không còn lần đổi nào trong năm đó. Năm sau chưa thấy lợi ích rõ.",
                    "T3, T6",
                ],
                [
                    "Có thể lấy trung bình đều các mô hình?",
                    "Chưa phân biệt được cách này với C bắt đầu từ hồi quy phân vị. Phải chạy đủ bảy mô hình mỗi đêm.",
                    "T3",
                ],
                [
                    "Vì sao cần đo lại hiệu quả huấn luyện lại?",
                    "Trên tiểu cầu có mức nền tự cập nhật, lợi ích tăng thêm chưa rõ. Trên hồng cầu tại bệnh viện, pinball giảm rõ. Chưa biết nguyên nhân khác biệt.",
                    "T4, T5, T10",
                ],
                [
                    "Nếu không có lỗi thì còn lợi ích gì?",
                    f"Năm 2019 trên tiểu cầu, C bớt {saved} thao tác so với kiểm tra tay hằng tuần.",
                    "T7",
                ],
                ["Cảnh báo sớm hơn có giúp không?", "Chưa thấy lợi ích rõ trên chuỗi tiểu cầu.", "T11"],
                ["Bộ biến có ổn định không?", selection + " " + verdict, "T12"],
                ["Đã đo khả năng bắt lỗi phần mềm và phục hồi chưa?", fault_status + " " + drill_status, "T8, O2"],
            ],
        ),
        "## 5. Hạn chế phải nêu cùng kết quả",
        "- Các phép ★ xét chuỗi tiểu cầu công khai. Nhóm đã xem cả hai năm. Trước khi viết T5, nhóm đã thấy dự báo của mô hình cây thay đổi nhiều hơn mô hình tuyến tính khi huấn luyện lại trên năm 2018.\n"
        "- Khoảng tin cậy theo ngày phụ thuộc vào những đợt đổi đã xảy ra. Số đợt ít nên khoảng có thể quá hẹp. Thử nghiệm trước trong giao thức cho độ bao phủ khoảng 92–94% với khối 14 ngày. Mức ý nghĩa 5% chỉ gần đúng.\n"
        "- Bảy mô hình là một tập cố định. Bản phát lại không thực thi cổng chặn huấn luyện lại. T3 và T4 đếm riêng các lần cổng sẽ chặn.\n"
        "- T12 dùng cả các đối chiếu biết trước kết quả. Không dùng chúng để dự báo lợi ích khi vận hành. Sự khác nhau về thứ tự cột cũng ảnh hưởng việc chọn biến.\n"
        "- Với hồng cầu, các lượt chạy bắt đầu trước khi khóa giao thức. Phép so theo quy tắc đã khóa chỉ xét chuỗi ở bệnh viện này. Người đọc không thể kiểm tra số liệu riêng.\n"
        "- T8 và O2 chưa có kết quả hoàn chỉnh. Chưa thể suy ra khả năng bắt lỗi phần mềm hay thời gian phục hồi thực tế.",
        "## 6. Đưa vào khóa luận ở đâu?",
        table(
            ["Nội dung", "Vị trí đề xuất"],
            [
                ["Sáu phép ★, sức phát hiện và tập tin cậy mô hình (T6)", "Chương 5, trước các so sánh chi tiết"],
                [
                    "Lưới thiết lập (T1), mức nền trên tiểu cầu (T5), độ ổn định bộ biến (T12)",
                    "Chương 5, phần kiểm tra độ bền",
                ],
                [
                    "Thành phần của C, cách lấy trung bình, tuổi mô hình, thao tác, độ phủ và phản ứng nhanh (T2–T4, T7, T9, T11)",
                    "Chương 6, phần vận hành",
                ],
                ["Đối chiếu bằng lời với hồng cầu tại bệnh viện", "Phần thảo luận và hạn chế"],
                ["Lỗi phần mềm, diễn tập và tái lập (T8, O2, O3)", "Phần vận hành khi có kết quả"],
            ],
        ),
        "## 7. Chạy lại",
        "Để dựng lại tài liệu từ các bảng công khai đã lưu, chạy `python tools/write_robustness_results.py` ở thư mục gốc. Phần T10 chỉ chứa lời kết luận đã được phép công bố.",
        "Để chạy lại các phép tính công khai, cần dữ liệu Zenodo, các dự báo và bằng chứng của nghiên cứu gốc. Chạy phần tập tin cậy mô hình và đối chiếu biến đã dò thông số trên máy giữ dự báo của T3 và T12.",
        "```bash\npython tools/run_robustness_study.py --stage all --workers 5 --references ~/thesis-runs\npython tools/robustness_statistics.py\npython tools/robustness_statistics.py --stage mcs\npython tools/check_robustness_predictors.py\npython tools/write_robustness_results.py\n```",
        "Các bảng nằm trong [thư mục kết quả](../reports/thesis_study/robustness/). Tệp `result.yaml` của từng bước phát lại ghi phiên bản mã, giao thức, dữ liệu và lệnh chạy. Tệp `result_statistics.yaml` ghi lệnh tạo các bảng thống kê.",
    )


if __name__ == "__main__":
    introduction()
    primary()
    grid()
    components()
    switches()
    aging()
    baseline()
    inference()
    faults()
    add("### T8. Lỗi trong phần mềm được bắt ở đâu?", GAP)
    calibration()
    hospital()
    reaction()
    predictors()
    closing()
    OUT.write_text("\n\n".join(doc) + "\n")
