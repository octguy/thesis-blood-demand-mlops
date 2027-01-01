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
bugs = csv("t8_faults.csv").set_index("fault")
first = bugs["first"].value_counts()
fault_status = (
    f"Trong {len(bugs)} lỗi đã cài, kiểm thử hành vi phát hiện trước tiên {first['tests']} lỗi, "
    f"đối chiếu cấu hình phát hiện {first['file comparison']} lỗi và kiểm tra trong đêm phát hiện {first['night']} lỗi (F10)."
)
log_status = "Nhật ký AWS còn được thu thập đến hết 26/01/2027. Chưa kết luận về độ ổn định."
drills = csv("o2_drills.csv").sort_values("repeat")
fixed = csv("o2_drill2_fixed.csv").sort_values("repeat")
retry = fixed.seconds_later_tick_to_forecast
drill_status = (
    f"Trên bản sao, sau khi sửa và đợi đủ 15 phút từ lúc nhận lượt, {fixed.exact_baseline.sum()}/{len(fixed)} lần thử "
    f"cho dự báo khớp sau {n(retry.min())}–{n(retry.max())} giây kể từ lúc gọi lại. Trong diễn tập, người vận hành gọi lại thủ công."
)
g15_status = "LSTM dự báo thẳng kém C. Rừng ngẫu nhiên dự báo lệch có điểm phạt thấp hơn C 0,007 túi, nhưng khoảng 95% chứa 0."
repro_status = "Cả hai tác nhân đều cho rằng hướng dẫn cũ chưa đủ. Cả hai tái lập được năm 2018. Chỉ một tác nhân tái lập được năm 2019 sau khi tự tạo tag."
traces = csv("o3_tracing.csv")
runs = traces.drop_duplicates("run")
trace_scores = pd.crosstab(traces.kit, traces.corrected_mark)
trace_status = (
    f"Hai bên hòa, mỗi bên đúng {trace_scores.loc['A', 'right']}/{trace_scores.loc['A'].sum()} câu. "
    "Chỉ dùng tệp của A tốn ít bước và ít thời gian hơn. Hệ thống lưu thêm bằng chứng theo đêm."
)


def introduction():
    add(
        "# Kết quả kiểm tra độ bền của phương pháp",
        "Các phép thử dự báo ngoài T10 dùng chuỗi nhu cầu tiểu cầu hằng ngày của Zenodo 14651033. Nhóm đã biết kết quả chính của tiểu cầu năm 2018 và 2019 trước khi viết [giao thức kiểm tra độ bền](giao-thuc-kiem-tra-do-ben.md). Nhóm giữ nguyên các lựa chọn dự báo. Sau diễn tập O2, nhóm đã sửa cách xử lý lượt chạy bị ngắt.",
        "Nhóm lập kế hoạch cho vòng bổ sung sau khi đã biết kết quả của các phép thử trước đó. G5, G6 và G15 dùng nhu cầu thực. G8 và G9 giả lập thay đổi dữ liệu đầu vào. G14 thêm một lần sửa số liệu mô phỏng vào lịch sử đã lưu.",
        "## 1. Tóm tắt",
        "**Trong sáu phép chính ★ của vòng đầu, chỉ T5 còn rõ sau hiệu chỉnh Holm.** Trên hai mô hình dự báo tiểu cầu được thử, huấn luyện lại giúp nhiều hơn khi dự báo thẳng nhu cầu. Khi dự báo phần lệch so với trung bình 90 ngày, lợi ích của huấn luyện lại chưa rõ.",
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
                    "Huấn luyện lại giảm rõ pinball. Chưa đủ bằng chứng về tác động riêng của huấn luyện lại lên độ phủ. Không xảy ra lần đổi mô hình nào.",
                ],
                [
                    "T11. Phản ứng nhanh hơn có giúp không?",
                    "Chưa thấy lợi ích rõ của việc cảnh báo sớm hơn hoặc huấn luyện lại ngay.",
                ],
                ["T12. Có nên chọn lại biến?", selection + " " + verdict],
                ["O1. Các đêm trên AWS có đúng giờ?", log_status],
                ["O2. Mất bao lâu để phục hồi?", drill_status],
                ["O3. Chỉ đọc hướng dẫn có đủ để tái lập?", repro_status],
                ["O3. Hồ sơ nào giúp truy vết tốt hơn?", trace_status],
                ["G5. Có lợi khi bắt đầu vào tháng 1?", "Chưa thấy lợi thế rõ so với trung bình các tháng còn lại. C có điểm phạt cao hơn B ở cả 12 lịch."],
                ["G6. So với mô hình học sẵn thì sao?", "Năm 2019, điểm phạt của C thấp hơn Chronos-Bolt Tiny nhưng cao hơn Small và Base. Cả ba khoảng 95% đều chứa 0."],
                ["G8. Có tệp sai nào lọt qua?", "Trong 20 tệp giả lập, hệ thống nhận hai tệp sai mà không cảnh báo. Một tệp làm sai tổng, một tệp làm sai thành phần."],
                ["G9. Dự báo có đổi khi thay dữ liệu tương lai?", "Không đổi tại 17 mốc giả lập, kể cả khi chạy quy trình hằng đêm của C."],
                ["G14. Khôi phục có giữ đủ nội dung?", "Cả hai bản thử có điều chỉnh mô phỏng đều khớp từng dòng và từng tệp trong phạm vi sao lưu."],
                ["G15. LSTM và ba mốc bổ sung so với C?", "Năm 2019, " + g15_status],
            ],
        ),
        "**Kết luận chung có thể bảo vệ.** Lợi ích của huấn luyện lại phụ thuộc vào chuỗi. Trên tiểu cầu, khi đã có mức nền tự cập nhật thì lợi ích tăng thêm chưa rõ. Trên hồng cầu tại bệnh viện, pinball giảm rõ. Hệ thống cần đo liên tục hiệu quả từng bước.",
        "## 2. Cách làm chung cho tiểu cầu",
        "Giao thức được khóa lúc 14:48 UTC ngày 27/12/2026 sau hai lượt rà soát độc lập (28 điểm rồi 8 điểm, theo giao thức). Nhóm đã sửa nguy cơ dùng dữ liệu tương lai và một phép so thiên vị cho C trước khi chạy.",
        f"Trong bản phát lại dùng để phân tích thống kê, nhóm chạy năm cách vận hành trên 2018 và 2019. Sai lệch lớn nhất so với dự báo đã lưu là {format(csv('verify/agreement.csv').max_abs_error.max(), '.2e').replace('.', ',')} túi. Ngày 01/03/2019 thiếu số thật. Giá trị của tuần trước chỉ dùng để tạo biến cho ngày sau. Ngày khuyết không được dùng để học, chỉnh khoảng hay tính số ngày có điểm. Hệ thống vẫn phát dự báo cho ngày đó.",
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
        f"C đổi mô hình {r4['switches']} lần trong {r4['independent_episodes']} đợt. Có {r4['switches_right']}/{r4['switches_judged']} lần và {r4['episodes_right']}/{r4['episodes_judged']} đợt đủ ngày đi đúng hướng. Cổng kiểm tra sẽ chặn {r4['gate']['would_be_blocked']}/{r4['gate']['refits']} lần huấn luyện lại.",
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
        "S1, B và C ở T7 và các bảng lỗi dùng quy tắc lúc nghiên cứu (hỏi tổng mới nhất bằng 0 hoặc trên 5 lần mức nền). Số thao tác chưa tính [giới hạn dưới bổ sung ngày 28/12/2026](so-can-cu.md).",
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


def software_faults():
    assert bugs.index.is_unique and bugs.planted.eq("yes").all()
    assert bugs.index[bugs["first"] == "night"].tolist() == ["F10"]
    assert first.sum() == len(bugs) and set(first.index) == {
        "tests",
        "file comparison",
        "night",
    }
    layers = [
        ("Kiểm thử hành vi", "tests", bugs.test.notna().sum()),
        ("Đối chiếu cấu hình", "file comparison", bugs.file_comparison.notna().sum()),
        ("Kiểm tra hoặc dừng trong đêm", "night", bugs.night.notna().sum()),
        ("Cổng huấn luyện lại", "refit_gate", bugs.refit_gate.notna().sum()),
        ("So sánh và chạy thử song song", "shadow", "Không có lỗi riêng của ứng viên"),
        (
            "Cảnh báo mới cho người trong 28 đêm đầu",
            "alert",
            bugs.alert_28d.notna().sum(),
        ),
        (
            "Kiểm chứng độc lập có huấn luyện lại",
            "verify_refit",
            bugs.verify_refit.eq("phát hiện").sum(),
        ),
    ]
    add(
        "### T8. Lỗi trong phần mềm được bắt ở đâu?",
        "**Câu hỏi.** Lỗi nào lọt qua kiểm thử trước khi phát hành và lớp nào phát hiện tiếp?",
        f"**Cách làm.** Một mô hình ngôn ngữ đã đọc mã nguồn nhưng chưa xem kiểm thử chọn {len(bugs)} lỗi. Nhóm khóa danh sách bằng mã băm rồi cài từng lỗi vào một bản sao riêng. Chỉ thử kịch bản phát hành ngày 01/07/2019, từ cùng trạng thái cuối tháng 6. Mỗi bản chạy trực tiếp với SQLite và MLflow cục bộ đến hết năm hoặc khi bị chặn.",
        "**Bảng T8. Số lỗi phát hiện theo lớp**",
        table(
            ["Lớp", "Phát hiện đầu tiên", "Kể cả lỗi lớp khác đã bắt"],
            [[label, first.get(key, 0), total] for label, key, total in layers],
        ),
        "**Cách đọc.** Cột “Phát hiện đầu tiên” chỉ tính mỗi lỗi một lần theo thứ tự lớp trong bảng. Cột cuối có thể trùng. Ở F21–F24, đối chiếu cấu hình là bằng chứng yếu hơn kiểm thử hành vi vì chỉ cho biết giá trị khác lựa chọn đã khóa. Chưa thể kết luận dự báo sai. Chỉ tính sai khác mới so với đối chứng vì chính đối chứng đã có lỗi thứ tự thời gian trong bước kiểm chứng.",
        f"F10 ghi nhiệt độ cao nhất vào cột nhiệt độ thấp nhất. Cả {bugs.loc['F10', 'ci_checks']} mục kiểm tra trước phát hành đã chạy đều qua. Ngay đêm đầu, hệ thống từ chối chạy vì dữ liệu cũ thay đổi. Nếu bỏ phần kiểm tra trước phát hành, các lớp sau không phát hiện thêm gì ở {', '.join(bugs.index[bugs.first_without_ci == 'none observed'])}. Với F03, chương trình kiểm chứng dừng vì lỗi trước khi kết luận.",
        "Trong T8, nhóm không chạy các kiểm tra cần Docker, PostgreSQL hoặc Terraform. Một đêm dừng vì lỗi cũng được ghi nhận, dù thông báo có thể chưa chỉ đúng nguyên nhân.",
        f"**Câu có thể dùng.** Trong {len(bugs)} lỗi đã định trước, {first['tests'] + first['file comparison']} lỗi được phát hiện trước phát hành, trong đó {first['file comparison']} lỗi nhờ đối chiếu cấu hình. Lỗi còn lại khiến đêm đầu tiên từ chối chạy. Không lỗi nào trong danh sách lọt qua tất cả các lớp đã chạy.",
        "**Không được viết.** “Kiểm thử hành vi bắt được mọi lỗi trước phát hành” hoặc “Hệ thống phát hiện được mọi lỗi phần mềm”.",
        "*Tệp:* `t8_faults.csv`.",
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
        "Để mở phép so mô hình, C chỉ đếm ngày vượt cận trên. Trong khi ứng viên đang chạy thử, cảnh báo có thể mở lại nhưng không bắt đầu phép so mới. Bản nhạy hơn cho phép so lại sau 7 ngày. Bản huấn luyện ngay giữ nguyên loại mô hình. Hai lần học do cảnh báo phải cách nhau ít nhất 28 ngày.",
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


def recovery():
    cases = {
        1: "Nối lại PostgreSQL rồi chạy lại",
        2: "Ngắt trước khi ghi, xóa dấu nhận lượt bằng SQL rồi chạy lại (trước sửa)",
        3: "Quay từ mô hình 5 về mô hình 4",
        4: "Tạm dừng rồi bật lại tự đổi mô hình",
        5: "Nạp bản sao lưu vào hai kho trống",
        6: "Lùi phiên bản phần mềm rồi đổi lại",
    }

    def times(values):
        return " / ".join(n(x) for x in values)

    rows = []
    for case, group in drills.groupby("drill"):
        later = times(group.seconds_full) if case in (4, 6) else "–"
        rows.append(
            [
                cases[case],
                times(group.seconds_first),
                later,
                f"{group.forecast_matches.sum()}/{len(group)}",
            ]
        )
        if case == 2:
            rows.append(
                [
                    "Ngắt trước khi ghi, đợi rồi gọi lại (sau sửa)",
                    times(fixed.seconds_first),
                    "–",
                    f"{fixed.exact_baseline.sum()}/{len(fixed)}",
                ]
            )
    history = pd.concat([drills, fixed]).historical_forecasts_unchanged
    assert history.nunique() == 1 and drills.forecast_matches.all() and fixed.exact_baseline.all()
    assert set(drills.drill) == set(cases) and fixed.drill.eq(2).all()
    assert drills.groupby("drill").size().eq(len(fixed)).all()
    add(
        "### O1. Nhật ký vận hành trên Amazon Web Services (AWS)",
        "**Đang theo dõi.** " + log_status + " Nhóm sẽ báo số đêm đúng giờ, số đêm lỗi và thời gian mỗi đêm.",
        "### O2. Diễn tập phục hồi trên bản sao",
        "**Câu hỏi.** Khi xảy ra sự cố, người vận hành phải làm gì và mất bao lâu để đọc lại được dự báo đúng?",
        f"**Cách làm.** Từ cùng bản lưu đến hết 30/11/2019, nhóm diễn tập {len(cases)} tình huống, mỗi tình huống {len(fixed)} lần trên một máy chủ dùng PostgreSQL và kho mô phỏng S3. Riêng tình huống ngắt tiến trình được thử lại sau khi sửa. Đồng hồ chạy từ lúc ngắt hoặc từ lệnh đầu tiên đến khi đọc được dự báo chính trong PostgreSQL. Người thực hiện biết trước các bước. Khi cần chạy đêm kế tiếp, nhóm lùi mốc nhận lượt để chạy ngay.",
        "**Bảng O2. Thời gian tính bằng giây, theo thứ tự lần thử.** Hai cột thời gian cùng tính từ đầu. Dấu gạch ngang chỉ tình huống không cần chạy đêm kế tiếp.",
        table(["Thao tác", "Đến dự báo đầu", "Đến dự báo kế tiếp", "Lượt khớp"], rows),
        "**Cách đọc.** Khớp nghĩa là đúng theo mô hình cần dùng. Khi quay về mô hình 4, nhóm đối chiếu với phép tính riêng của mô hình này nên dự báo khác lần chạy bình thường của mô hình 5. Phép thử không đo sai số so với nhu cầu thật.",
        f"**Ngắt ngay trước khi ghi dự báo.** Gọi lại ngay trả mã thành công nhưng không làm gì. Trước sửa, muốn chạy lại ngay phải kiểm tra kho rồi xóa dấu nhận lượt bằng SQL. Sau sửa, khi đủ 15 phút từ lúc nhận lượt và tiến trình cũ đã nhả khóa, người vận hành có thể gọi lại mà không cần SQL. Tính riêng từ lần gọi lại đó đến khi có dự báo mất {times(retry)} giây. Thời gian từ lúc ngắt trong bảng bao gồm cả thời gian chờ thực.",
        "Bản sửa [PR #43](https://github.com/octguy/thesis-blood-demand-mlops/pull/43) đã được hợp nhất và triển khai trên AWS. Khi diễn tập, lịch chỉ gọi tác vụ một lần mỗi ngày. [Cấu hình sau đó](../infra/ecs/README.md) thêm lần gọi lúc 20 giờ 30. O2 chưa đo hiệu quả của lịch mới trên AWS.",
        f"**Câu có thể dùng.** Trên bản sao, cả {len(history)} lượt đều cho dự báo khớp theo mô hình cần dùng và giữ nguyên {history.iloc[0]} dự báo cũ. Phép đo không bao gồm thời gian phát hiện và chẩn đoán sự cố bất ngờ, cũng không đợi sao lưu xong.",
        "**Không được viết.** “AWS tự khôi phục sau 15 phút” hoặc “Mọi bản sao lưu đều nguyên vẹn”. Chỉ thử ngắt trước lúc ghi. Ở lần cuối sau sửa, PostgreSQL có đủ dấu vết của cả hai mô hình nhưng thiếu tệp truy vết riêng của mô hình chạy thử trong bản sao lưu mới.",
        "**Đối chiếu bổ sung.** O2 kiểm tra dự báo sau phục hồi. [G14](ket-qua-bo-sung-D.md) đã đối chiếu toàn bộ dòng và tệp thuộc phạm vi sao lưu trên hai bản thử. Cả hai đều khớp với nguồn.",
        "*Tệp:* `o2_drills.csv`, `o2_drill2_fixed.csv`.",
    )


def reproduction():
    values = csv("o3_reproduction.csv")
    verified = csv("o3_verification.csv")
    rows = []
    for agent, col in (("repro-1", "repro_1"), ("repro-2", "repro_2")):
        for year, group in values.groupby("year"):
            if group[col].isna().all():
                rows.append([agent, year, "Dừng vì thiếu tag", "–"])
                continue
            matched = group[col].round(3).eq(group.published)
            for metric, digits in (("mae", 2), ("coverage_80_percent", 1)):
                mask = group.metric.eq(metric)
                matched[mask] = group.loc[mask, col].round(digits).eq(group.loc[mask, "published"])
            metrics = matched[group.against.isna()]
            pairs = matched.groupby([group.policy, group.against]).all()
            assert metrics.all() and pairs.all()
            rows.append([agent, year, f"{metrics.sum()}/{len(metrics)}", f"{pairs.sum()}/{len(pairs)}"])
    add(
        "### O3. Tái lập và truy vết bởi tác nhân phần mềm",
        "#### O3a. Chỉ đọc hướng dẫn có đủ để tái lập?",
        "**Cách làm.** Giao thức dự kiến ba tác nhân. Nhóm có kết quả của hai tác nhân bắt đầu từ bản công khai `34d65e2` và dữ liệu Zenodo. Với năm cách vận hành và mốc MA7 + ResQ, nhóm đối chiếu pinball, sai số tuyệt đối trung bình và độ phủ. Với từng cặp, nhóm so chênh lệch và hai đầu khoảng tin cậy theo [bảng 4a và 4b](meetings/2026-12-26-bao-cao-tien-do.md). Tính khớp đến chữ số đã công bố. Riêng repro-2 tự đối chiếu năm cách vận hành. Nhóm kiểm tra thêm mốc dự báo và các cặp so từ tệp tác nhân để lại.",
        "**Bảng O3a. Kết quả sau khi tác nhân đọc thêm mã nguồn**",
        table(["Tác nhân", "Năm", "Chỉ số khớp", "Cặp so khớp"], rows),
        "**Nhận xét của cả hai tác nhân.** Hướng dẫn lúc đó chưa đủ để làm lại nghiên cứu. Cả hai phải tìm lệnh chạy trong mã nguồn và xử lý hai đường dẫn khác nhau đến tệp Zenodo. Kho công khai còn thiếu tag `prod2019-protocol-v2`. Tác nhân repro-2 dừng phép so năm 2019 tại đây. Tác nhân repro-1 tự tạo tag cục bộ ở bản đang có. Lượt này cho số khớp nhưng dùng commit khác bản khóa.",
        "**Bảng O3b. Kiểm chứng lịch sử do từng tác nhân tự dựng và so với cách C**",
        table(
            [
                "Tác nhân",
                "Lịch sử",
                "Đêm",
                "Kiểm tra đạt",
                "Ngày chấm",
                "Độ lệch dự báo lớn nhất (túi)",
            ],
            [
                [
                    r.agent,
                    f"{r.history} {r.year}",
                    f"{r.nights}/{r.planned}",
                    f"{r.passed}/{r.checks}",
                    r.scored_days,
                    f"{r.largest_difference:g}".replace(".", ","),
                ]
                for r in verified.itertuples()
            ],
        ),
        "**Cách đọc.** Repro-1 phải tìm cách ghi phiên bản mã, xuất kho và kiểm chứng có huấn luyện lại. Năm 2019 có dự báo cho cả ngày thiếu số thật nhưng ngày đó không được chấm. Độ lệch trong bảng đo giữa lịch sử mới và kết quả nghiên cứu do cùng tác nhân tính. Gói bằng chứng Production gốc chưa công khai.",
        "**Câu có thể dùng.** "
        + repro_status
        + " Sau phép thử, nhóm đã công bố tag gốc, tệp ZIP kết quả và [hướng dẫn mới](tai-lap.md). Các lượt trên chưa đánh giá hướng dẫn mới.",
        "**Không được viết.** “Chỉ cần làm theo hướng dẫn cũ là tái lập được cả hai năm” hoặc “Đã kiểm chứng độc lập gói Production gốc”.",
        "*Tệp:* `o3_reproduction.csv` (cột `repro_2` để trống năm 2019 vì chưa chạy được), `o3_verification.csv`.",
    )


def tracing():
    assert not traces.duplicated(["run", "question"]).any()
    assert traces.groupby("run").size().eq(5).all()
    assert trace_scores.loc["A"].equals(trace_scores.loc["system"])
    assert traces.groupby("run")[["kit", "run_steps", "run_seconds"]].nunique().eq(1).all().all()
    rows = []
    for kit, group in runs.groupby("kit"):
        score = trace_scores.loc[kit]
        rows.append(
            [
                "Chỉ tệp của A" if kit == "A" else "Hệ thống",
                len(group),
                score.right,
                score.get("partial", 0),
                score.wrong,
                group.run_steps.sum(),
                group.run_seconds.sum(),
            ]
        )
    evidence = traces[traces.question.isin([2, 5])]
    a = evidence[evidence.kit == "A"]
    system = evidence[evidence.kit == "system"]
    assert evidence.corrected_mark.eq("right").all()
    assert a.label.eq("cannot_be_known").all() and system.label.eq("right").all()
    add(
        "#### O3b. Hồ sơ nào giúp trả lời câu hỏi truy vết?",
        f"**Cách làm.** Nhóm mở {len(runs)} phiên mới của cùng mô hình Gemini 4 Neon để đọc hồ sơ dự báo năm 2019. Khác với thiết kế ghép cặp ban đầu, không phiên nào làm cả hai bộ. Mỗi phiên chỉ nhận một bộ hồ sơ và trả lời năm câu về mô hình, dữ liệu, thay đổi, sự cố và tính lại dự báo. Cách A có cả sổ kiểm tra tuần được dựng theo quy trình. Mô hình soạn đáp án cũng là mô hình làm bài. Một mô hình khác kiểm tra lại đáp án. Hai biến thể đề được phân không đều giữa hai bên.",
        "**Bảng O3c. Điểm theo quy tắc đã định và tổng công việc của từng bên**",
        table(["Hồ sơ", "Phiên", "Đúng", "Đúng một phần", "Sai", "Bước", "Giây"], rows),
        "**Cách đọc.** "
        + trace_status
        + " Mỗi bước là một mục được đánh số, có thể gồm nhiều lệnh. Nhóm cộng thời gian tự ghi của từng phiên, kể cả chuẩn bị và kết thúc. Một số phiên dùng hệ thống còn thử huấn luyện lại ngoài yêu cầu.",
        "Cả hai câu sai đều ở câu hỏi về sự cố ngày 09/03. Một phiên của A suy từ thiếu nhật ký ra không ai can thiệp. Một phiên dùng hệ thống phủ nhận mọi sự kiện trong tháng dù có bản ghi xác nhận ngày thiếu.",
        f"**Mô tả bổ sung, không phải thước đo định trước.** Quy tắc chấm tính đúng cả câu trả lời “không thể biết” nếu tác nhân trả lời đủ phần kiểm tra được và chỉ ra bằng chứng thiếu. Ở câu 2 (dữ liệu có bị sửa hoặc xóa về sau) và câu 5 (căn cứ xác nhận dữ liệu và mã gốc), A trả lời như vậy cho phần này {a.label.eq('cannot_be_known').sum()}/{len(a)} lần. Hệ thống cung cấp bằng chứng {system.label.eq('right').sum()}/{len(system)} lần qua bản chụp DVC và mã băm gói phần mềm lưu cùng mô hình. Phạm vi xác nhận chỉ gồm các mốc và gói mã đã lưu.",
        "**Câu có thể dùng.** Hai cách hòa điểm và đều tính lại được dự báo đã phát hành. Chỉ dùng tệp của A cần ít bước hơn trong các phiên này, còn hồ sơ hệ thống cho phép kiểm tra thêm nguồn gốc dự báo.",
        "**Không được viết.** “Hai bộ hồ sơ có khả năng kiểm toán như nhau” hoặc “Nhân viên bệnh viện thao tác nhanh hơn với A”. Đây là các phiên của một mô hình, không có người dùng tham gia. Nhật ký do tác nhân tự ghi. Các phiên của A có tạo rồi xóa tệp đệm. Không có bản ghi công cụ độc lập để xác nhận mọi thao tác và việc cách ly.",
        "*Tệp:* `o3_tracing.csv`. Các cột `run_*` chỉ tính một lần mỗi phiên.",
    )


def extra_forecasts():
    main = csv("../gaps/B/primary.csv").set_index("gap")
    assert main.verdict.to_dict() == {"G5": "inconclusive", "G6": "inconclusive"}
    scores = csv("../gaps/B/scores.csv")
    starts = scores.query("gap == 'G5' and policy == 'C'").sort_values("start").pinball
    descriptive = csv("../gaps/B/descriptive.csv")
    gains = descriptive.query("gap == 'G5' and candidate == 'C' and reference == 'B'")
    assert len(starts) == len(gains) == 12 and gains.gain.lt(0).all()
    assert gains.gain_low.lt(0).all() and gains.gain_high.gt(0).all()
    g5, g6 = main.loc["G5"], main.loc["G6"]
    add(
        "### Vòng bổ sung sau T1–T12 và O1–O3",
        "Khi lập kế hoạch bổ sung, nhóm đã biết toàn bộ kết quả trước đó. Nhóm đã dùng năm 2018 để chọn thiết lập và đã xem kết quả năm 2019. Nhóm khóa riêng [G5 và G6](giao-thuc-bo-sung-B.md), [G8 và G9](giao-thuc-bo-sung-C.md), [G14](giao-thuc-bo-sung-D.md) và [G15](giao-thuc-bo-sung-E.md). Không thay đổi thiết lập hay khuyến nghị đang dùng.",
        "Mỗi nhóm phép thử bắt đầu bằng việc đối chiếu dự báo của cả năm cách vận hành trong hai năm với nghiên cứu gốc. Mô hình và ngày đều khớp, sai lệch dự báo dưới ngưỡng $10^{-8}$ túi. Trong G5, G6 và G15, B và C khởi đầu bằng hồi quy phân vị. Với hai phép so chính G5 và G6, nhóm lấy mẫu lại theo cặp bằng khối 14 ngày và hiệu chỉnh Holm chung ở mức 5%, tách khỏi sáu phép ★ trước đó. G8, G9 và G14 kiểm tra từng trường hợp, không kiểm định chênh lệch trung bình.",
        "### G5. Ngày bắt đầu có làm thay đổi kết quả của C?",
        f"**Cách làm.** Cho cả năm cách vận hành bắt đầu vào ngày đầu từng tháng năm 2018 và chạy liên tục qua năm mới. Chấm cùng {g5.days} ngày năm 2019. Với C, lấy trung bình điểm từng ngày của các lịch từ tháng 2 đến tháng 12 rồi so với lịch tháng 1.",
        "**Bảng G5. Pinball của C năm 2019** (túi). Chênh lệch bằng điểm của lịch bắt đầu vào tháng 1 trừ điểm trung bình của các lịch còn lại.",
        table(
            ["Bắt đầu tháng 1", "Trung bình tháng 2–12", "Chênh lệch [95%]", "p Holm"],
            [[n(starts.iloc[0], 5), n(starts.iloc[1:].mean(), 5), ci(g5, 5), n(g5.p_holm)]],
        ),
        f"**Câu có thể dùng.** Chưa thấy lợi thế hay bất lợi rõ của tháng 1 so với trung bình các tháng còn lại. Ở cả 12 lịch, C có điểm phạt cao hơn B từ {n(-gains.gain.max())} đến {n(-gains.gain.min())} túi. Khoảng tin cậy của từng phép so với B đều chứa 0.",
        "**Giới hạn.** Các lịch dùng chung một năm để chấm nên không độc lập. Đổi ngày bắt đầu cũng đổi lượng dữ liệu học và lịch huấn luyện lại. Lấy trung bình có thể che khuất thay đổi trái chiều.",
        "*Tệp:* [Bảng từng tháng](ket-qua-bo-sung-B.md) và [dữ liệu G5](../reports/thesis_study/gaps/B/) trong `scores.csv`, `primary.csv`, `descriptive.csv`.",
    )
    points = scores.query("gap == 'G6'").pivot(index="policy", columns="year", values="pinball")
    labels = {
        "B": "B", "C": "C", "weekday": "Trung bình cùng thứ", "ETS": "ETS",
        "Chronos": "Chronos-Bolt Tiny", "Chronos-Small": "Chronos-Bolt Small", "Chronos-Base": "Chronos-Bolt Base",
    }
    larger = descriptive.query("reference in ['Chronos-Small', 'Chronos-Base']")
    assert len(larger) == 8 and larger.gain_low.lt(0).all() and larger.gain_high.gt(0).all()
    contrasts = larger.query("candidate == 'C'").set_index(["reference", "year"])
    assert contrasts.xs(2018, level="year").gain.gt(0).all() and contrasts.xs(2019, level="year").gain.lt(0).all()
    add(
        "### G6. C so với các mốc đơn giản và mô hình học sẵn ra sao?",
        "**Cách làm.** Khởi động lại đầu mỗi năm, nên điểm năm 2019 khác G5. So B và C với trung bình bốn ngày cùng thứ gần nhất, san bằng mũ theo tuần (ETS) và Chronos-Bolt Tiny không học thêm. Tất cả cùng chỉnh khoảng bằng 56 sai số gần nhất. Phép chính so C với Tiny năm 2019.",
        "Sau khi xem kết quả Tiny, nhóm bổ sung Small và Base theo cùng cách dự báo và chỉ dùng để mô tả. Lần chạy Base đầu tiên dừng ở giới hạn 600 giây trên CPU. Sau khi biết điểm Small và trước khi biết điểm Base, nhóm nâng giới hạn lên ba giờ. Lần chạy lại hoàn tất cả 842 ngày, gồm cả giai đoạn khởi động.",
        "**Bảng G6. Pinball sau chỉnh khoảng** (túi, thấp hơn là tốt hơn)",
        table(
            ["Cách dự báo", *YEARS],
            [[label, *(n(points.at[key, year]) for year in YEARS)] for key, label in labels.items()],
        ),
        f"**Câu có thể dùng.** Trong các đối chiếu mô tả, B và C có điểm phạt thấp hơn trung bình cùng thứ và ETS ở cả hai năm. Năm 2019, mức giảm của C so với Tiny là {ci(g6)} túi (p Holm = {n(g6.p_holm)}). Chưa đủ bằng chứng để chọn giữa hai cách dựa vào chênh lệch này.",
        "**Chênh lệch so với C** (điểm của từng bản trừ điểm của C, túi). Khoảng 95% dùng khối 14 ngày.",
        table(
            ["Bản Chronos-Bolt", *YEARS],
            [[size, *(ci(contrasts.loc[(f"Chronos-{size}", year)]) for year in YEARS)] for size in ("Small", "Base")],
        ),
        "Small và Base có điểm cao hơn C năm 2018 và thấp hơn C năm 2019. Base có điểm thấp nhất trong bảng năm 2019. Cả tám khoảng 95% khi so hai bản này với B và C đều chứa 0. Chưa đủ bằng chứng để kết luận mô hình lớn hơn dự báo tốt hơn.",
        "**Giới hạn.** Các mốc mới chỉ nhận lịch sử nhu cầu. B và C giữ bộ biến đã chọn. Chưa loại trừ khả năng một bản khác của chuỗi đã có trong dữ liệu học trước của Chronos.",
        "*Tệp:* [Phương pháp và khoảng tin cậy](ket-qua-bo-sung-B.md), [bảng G6](../reports/thesis_study/gaps/B/) trong `baselines.csv`, `scores.csv`, `primary.csv`, `descriptive.csv`.",
    )


def extra_inputs():
    files = csv("../gaps/C/G8_files.csv").set_index("case")
    cases = files.query("scenario == 'simulated'")
    counts = cases.outcome.value_counts()
    cut, swap = cases.loc["cut_digit"], cases.loc["swapped_labels"]
    assert files.at["clean", "outcome"] == "correct" and len(cases) == 20
    assert set(cases.query("outcome == 'silent_wrong'").index) == {"cut_digit", "swapped_labels"}
    assert cut.wrong_total == 1 and swap.wrong_total == 0 and cases.at["missing_7", "outcome"] == "refused_wrong_dates"
    add(
        "### G8. Bộ đọc có chặn tệp sai trước khi dự báo?",
        "**Cách làm.** Đưa tệp Zenodo gốc và 20 biến thể giả lập qua các bước nhận và kiểm tra dữ liệu của cùng một đêm. Đối chiếu từng ngày, từng thành phần nhu cầu, tổng và thời tiết với bản gốc. Tệp gốc được đọc đúng.",
        "**Bảng G8. Kết quả trên các tệp giả lập**",
        table(
            ["Kết quả", "Số tệp"],
            [
                ["Đọc đúng", counts.correct],
                ["Từ chối và nêu đúng chi tiết lỗi", counts.refused_clear],
                ["Từ chối nhưng báo sai tuần bị thiếu", counts.refused_wrong_dates],
                ["Nhận số sai mà không cảnh báo", counts.silent_wrong],
            ],
        ),
        f"**Câu có thể dùng.** Hệ thống chặn {counts.refused_clear + counts.refused_wrong_dates} tệp, trong đó có một lần báo sai tuần. Hai tệp sai lọt qua mà không có cảnh báo. Khi mất chữ số cuối, D2 từ 60 thành 6, làm tổng một ngày giảm {cut.max_total_error:.0f} túi. Tráo nhãn D1 và D2 làm sai thành phần của cả {swap.wrong_days:.0f} ngày nhưng giữ nguyên tổng.",
        "**Giới hạn.** Chỉ thử bộ đọc Zenodo với nhật ký nhập trống. Các trường hợp này không cho biết tỷ lệ lỗi thực tế. Bản sửa trên nhánh khác nằm ngoài kết quả này.",
        "*Tệp:* [Từng tình huống](ket-qua-bo-sung-C.md) và [G8_files.csv](../reports/thesis_study/gaps/C/G8_files.csv).",
    )
    replay = pd.concat([csv(f"../gaps/C/G9_replay_{year}.csv") for year in YEARS]).set_index("date")
    nights = csv("../gaps/C/G9_nights.csv").set_index("date")
    assert replay.index.equals(nights.index) and nights.index.nunique() == len(nights) == 17
    assert replay[["features", "weather", "training"]].eq(True).all().all()
    assert nights.events.eq("promote").sum() == 2 and nights.reference_error.eq(0).all()
    assert replay.filter(regex="_(decisions|events)$").eq(True).all().all()
    assert nights.filter(like="same_").eq(True).all().all()
    rows = []
    for name, columns in [
        ("Bảy mô hình học lại theo lịch", [f"{model}_90" for model in MODELS]),
        ("Hồi quy phân vị cố định", [f"{QR}_0"]),
        ("Năm cách vận hành", ["A", "S1", "S2", "B", "C"]),
    ]:
        values = replay[columns]
        assert values.eq(0).all().all()
        rows.append([name, f"{values.size}/{values.size}"])
    rows.append(["Quy trình hằng đêm của C", f"{len(nights)}/{len(nights)}"])
    add(
        "### G9. Dự báo có dùng thông tin tương lai?",
        "**Cách làm.** Tại 17 ngày T quanh các lần học lại, ngày thiếu số thật, cảnh báo và đổi mô hình, nhóm giả lập thay đổi nhu cầu và thời tiết từ chính T đến cuối năm. Giữ nguyên phần trước T. So dự báo với bản gốc và chạy riêng quy trình hằng đêm của C ở chế độ phát lại.",
        "**Bảng G9. Số cặp khớp sau khi thay dữ liệu từ T**. Mỗi cặp ứng với một ngày và một mô hình, cách vận hành hoặc đêm thử.",
        table(["Phần kiểm tra", "Cặp khớp / tổng"], rows),
        "**Câu có thể dùng.** Tại các mốc đã thử, thay dữ liệu từ ngày dự báo trở đi không làm thay đổi các biến đầu vào, giá trị dự báo hay quyết định vận hành. Hai lần đổi mô hình của C vẫn diễn ra đúng ngày.",
        "**Giới hạn.** Các mốc được chọn sau khi biết lịch sự kiện. Chỉ C được thử qua quy trình hằng đêm. Phép thử không loại trừ rò rỉ khi chọn biến hoặc thông số sau khi xem kết quả cả năm.",
        "*Tệp:* [Các mốc và cách đối chiếu](ket-qua-bo-sung-C.md), [bảng G9](../reports/thesis_study/gaps/C/) trong `G9_replay_2018.csv`, `G9_replay_2019.csv`, `G9_nights.csv`.",
    )


def extra_restore():
    rows = []
    for store, label in [("demo", "Demo"), ("postgres", "PostgreSQL")]:
        prefix = f"../gaps/D/g14_{store}_"
        tables, files, links = [csv(prefix + kind + ".csv") for kind in ("tables", "files", "links")]
        assert tables.same_columns.eq(True).all()
        for frame in (tables, files):
            assert frame.source.equals(frame.restored) and frame.source_sha256.equals(frame.restored_sha256)
            assert frame[["missing", "extra"]].eq(0).all().all()
        assert links.source_present.equals(links.restored_present) and links.source_total.equals(links.restored_total)
        linked = links.set_index("check")
        assert linked.at["database_spans", "source_present"] == linked.at["separate_json", "source_total"] == 372
        assert linked.at["separate_json", "source_present"] == 136
        complete = linked.drop(index="separate_json")
        assert complete.source_total.equals(complete.source_present)
        rows.append([label, len(tables), *(f"{df.source.sum():,}".replace(",", ".") for df in (tables, files))])
    add(
        "### G14. Khôi phục vào nơi trống có giữ đủ nội dung đã sao lưu?",
        "**Cách làm.** Dùng chung lịch sử O2 đến hết 30/11/2019, thêm một lần sửa số liệu mô phỏng trên mỗi bản rồi dừng ghi. Khôi phục bản demo và bản PostgreSQL vào hai môi trường trống riêng. Với PostgreSQL, dùng thư mục cục bộ thay S3. So hai chiều cấu trúc bảng, từng dòng, đường dẫn và mã băm từng tệp thường, rồi kiểm tra liên kết đến mô hình và dấu vết dự báo.",
        "**Bảng G14. Số lượng đối chiếu khớp ở nguồn và đích**",
        table(["Bản sao", "Bảng", "Dòng", "Tệp thường"], rows),
        "**Câu có thể dùng.** Cả hai lần khôi phục đều giữ đủ các dòng và tệp thuộc phạm vi sao lưu. Ở mỗi bản, cả 372 mã truy vết đều có bản ghi trong cơ sở dữ liệu. Chỉ 136 mã có tệp JSON riêng ngay từ nguồn và số này giữ nguyên sau khôi phục.",
        "**Giới hạn.** Hai lần thử dùng chung lịch sử. Kết quả không giải thích vì sao thiếu tệp ở một đêm khác của O2. Chưa thử khi đang ghi, nạp lại mô hình để dự báo hay khôi phục trên AWS. Bản demo không chứa tệp nguồn gắn ngoài. Cả hai bản đều không chứa cấu hình triển khai bên ngoài.",
        "*Tệp:* [Phạm vi và liên kết đã kiểm tra](ket-qua-bo-sung-D.md), [bảng G14](../reports/thesis_study/gaps/D/) trong hai nhóm `g14_demo_*.csv` và `g14_postgres_*.csv`.",
    )


def extra_models():
    primary = csv("../gaps/E/primary.csv").iloc[0]
    check = csv("../gaps/E/arimax_check.csv").set_index("year")
    assert check.converged.to_dict() == {2018: 7, 2019: 7} and check.new_minus_old.abs().max() < 0.0001
    scores = csv("../gaps/E/scores.csv")
    points = scores.pivot(index="policy", columns="year", values="pinball")
    chosen = scores[scores.year.eq(2019) & scores.selected.eq(True)].policy.tolist()
    assert primary.verdict == "harm" and primary.candidate == "LSTM-direct" and "RF-deviation" in chosen
    assert len(chosen) == 4 and primary.candidate in chosen and primary.reference == "C" and primary.year == 2019
    labels = {"LSTM-direct": "LSTM thẳng", "LSTM-deviation": "LSTM lệch", "RF-direct": "Rừng ngẫu nhiên thẳng",
              "RF-deviation": "Rừng ngẫu nhiên lệch", "Prophet": "Prophet", "ARIMAX": "ARIMA có biến ngoài"}
    add(
        "### G15. Bốn mốc bổ sung có dự báo tốt hơn C?",
        "**Cách làm.** Dò 12 cấu hình mỗi họ trên 2017. Rừng ngẫu nhiên và LSTM thử cả nhu cầu và phần lệch so với mức nền 90 ngày. Bảng chỉ ghi phương án thắng trong từng họ trên 2017. Cả bốn mốc có lịch nghỉ và thời tiết hôm trước. Bốn mốc học lại mỗi 90 ngày, chỉnh khoảng bằng 56 sai số thật và bắt đầu lại đầu mỗi năm. Phép chính duy nhất của G15 so dự báo trung bình mười mạng LSTM với C năm 2019.",
        "**Bảng G15. Pinball sau chỉnh khoảng** (túi, thấp hơn là tốt hơn)",
        table(["Cách dự báo", *YEARS], [[labels.get(key, key), *(n(points.at[key, year], 4) for year in YEARS)]
                                       for key in ["B", "C", *chosen]]),
        f"**Câu có thể dùng.** Năm 2019, lấy điểm C trừ điểm LSTM được {ci(primary)} túi (p Holm = {n(primary.p_holm, 5)}). " + g15_status,
        "**Giới hạn.** Ít ngày học là bất lợi cho LSTM. Chuỗi này không có biến lâm sàng như trong nghiên cứu của Motamedi và cộng sự. ARIMA có biến ngoài cho dự báo hữu hạn nhưng trình tối ưu không xác nhận hội tụ ở cả 14 lượt học hai năm, kể cả khởi động. Ngoài phép chính, các đối chiếu chỉ để mô tả.",
        "**Kiểm tra bổ sung sau khi xem kết quả.** Giữ nguyên bậc và biến ngoài, chuẩn hóa trên tập học và dùng SARIMAX với L-BFGS cho 14/14 lượt hội tụ. Pinball mỗi năm thay đổi dưới 0,0001 túi. Giữ nguyên kết quả G15 đã khóa.",
        "*Tệp* [Cả hai đích, từng hạt và đối chiếu với bốn mốc](ket-qua-bo-sung-E.md), [bảng G15](../reports/thesis_study/gaps/E/).",
    )


def closing():
    add(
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
                    "Có. Trong sáu phép chính ban đầu, chỉ T5 còn rõ sau Holm. Hai phép chính G5 và G6 được hiệu chỉnh chung trong vòng bổ sung và đều chưa rõ. G15 khóa sau, có một phép chính riêng nên Holm giữ nguyên p.",
                    "★, G5, G6, G15",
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
                ["Có lỗi nào qua hết kiểm thử trước phát hành?", fault_status, "T8"],
                ["Vì sao không dùng AI hiện đại?", "Nhóm đã thử LSTM và Chronos-Bolt. Năm 2019, LSTM dự báo thẳng được chọn trên 2017 kém C. Chưa phân biệt được LSTM dự báo lệch với C. Chronos-Bolt Small và Base có điểm thấp hơn C, Tiny cao hơn C. Cả ba khoảng 95% đều chứa 0. Nhóm bổ sung Small và Base sau khi xem kết quả Tiny.", "G6, G15"],
                ["Ngày bắt đầu có phải do may mắn?", "Trên cùng các ngày năm 2019, chưa thấy lợi thế rõ của tháng 1 so với trung bình các tháng khác. Các lịch dùng chung dữ liệu.", "G5"],
                ["Có rò rỉ tương lai không?", "Thay nhu cầu và thời tiết từ ngày dự báo trở đi không làm đổi kết quả tại 17 mốc giả lập. Phép thử không bao quát việc chọn biến và thông số.", "G9"],
                ["Bản sao lưu có đủ không?", "Hai bản thử có điều chỉnh mô phỏng giữ đủ nội dung thuộc phạm vi sao lưu khi dừng ghi. Cần cấp lại cấu hình bên ngoài. Chưa thử trên AWS.", "O2, G14"],
                ["Đã đo độ ổn định trên AWS chưa?", log_status, "O1"],
                ["Đêm bị ngắt có tự chạy lại không?", "Cấu hình đã thêm lần gọi thứ hai. O2 chưa kiểm tra lịch mới trên AWS. " + drill_status, "O2"],
                ["Hướng dẫn cũ có đủ để tái lập?", repro_status, "O3a"],
                ["Hệ thống có giúp trả lời đúng nhiều câu hơn?", trace_status, "O3b"],
            ],
        ),
        "## 5. Hạn chế phải nêu cùng kết quả",
        "- Các phép ★ xét chuỗi tiểu cầu công khai. Nhóm đã xem cả hai năm. Trước khi viết T5, nhóm đã thấy dự báo của mô hình cây thay đổi nhiều hơn mô hình tuyến tính khi huấn luyện lại trên năm 2018.\n"
        "- Khoảng tin cậy theo ngày phụ thuộc vào những đợt đổi đã xảy ra. Số đợt ít nên khoảng có thể quá hẹp. Thử nghiệm trước trong giao thức cho độ bao phủ khoảng 92–94% với khối 14 ngày. Mức ý nghĩa 5% chỉ gần đúng.\n"
        "- Bảy mô hình là một tập cố định. Bản phát lại thống kê ở T3 và T4 chỉ đếm các lần cổng sẽ chặn huấn luyện lại. Khi thử lỗi phần mềm ở T8, cổng thực sự hoạt động.\n"
        "- T12 dùng cả các đối chiếu biết trước kết quả. Không dùng chúng để dự báo lợi ích khi vận hành. Sự khác nhau về thứ tự cột cũng ảnh hưởng việc chọn biến.\n"
        "- Với hồng cầu, các lượt chạy bắt đầu trước khi khóa giao thức. Phép so theo quy tắc đã khóa chỉ xét chuỗi ở bệnh viện này. Người đọc không thể kiểm tra số liệu riêng.\n"
        "- T8 chỉ xét danh sách lỗi đã chọn và đợt phát hành tháng 7. O2 diễn tập theo kịch bản trên bản sao, chưa đo thời gian phục hồi trên AWS. "
        + log_status
        + "\n"
        "- O3 chỉ có hai lượt tái lập, đều cần đọc mã nguồn. Điểm truy vết chấp nhận câu trả lời có căn cứ về thiếu bằng chứng. Các phiên của cùng mô hình không cho biết người dùng sẽ làm nhanh hay chính xác đến đâu.",
        "**Phạm vi vòng bổ sung.** Trong 14 câu hỏi ban đầu, chủ đề tài giữ G5, G6, G8, G9 và G14. Ngày 28/12/2026, chủ đề tài bổ sung G15. Đây là quyết định sau khi đã biết kết quả các vòng trước. Các mục còn lại được xử lý như sau.",
        "- **Tạm hoãn G1** về biến động nhu cầu để hỏi ý kiến giảng viên hướng dẫn.\n"
        "- **Bỏ G2, G3 và G7.** Theo nhận định của chủ đề tài, số liệu đến muộn (G2) và lỗi khó nhận biết (G7) ít có khả năng xảy ra, nhu cầu dự báo thêm các chuỗi khác (G3) cũng ít có khả năng phát sinh. Nhóm chưa đo các khả năng này.\n"
        "- **Bỏ G4** vì dự báo trước từ 2 đến 7 ngày nằm ngoài phạm vi khóa luận.\n"
        f"- **Bỏ G11** vì chủ đề tài coi T8 đã đáp ứng nhu cầu kiểm tra phần mềm. T8 chỉ thử {len(bugs)} lỗi cài trước. Nhóm chưa đo khả năng phát hiện lỗi nói chung của bộ kiểm thử.\n"
        "- **Bỏ G10, G12 và G13** theo quyết định của chủ đề tài. Nhóm không kết luận về tác động lên tồn kho (G10), khả năng chịu tải (G12) hay quyền truy cập và điểm yếu bảo mật (G13).",
        "Khi thu hẹp phạm vi, G3 đã có một phần dự báo, G4 mới đối chiếu ở tầm một ngày, G10 đã chạy mô phỏng tồn kho, G11 đã bắt đầu chạy đối chứng và G13 đã quét thư viện. Các phần này dừng trước khi dùng kết quả. G7 và G12 chưa chạy.",
        "G15 chỉ xét bốn họ bổ sung, mỗi họ có 12 cấu hình. Nhóm ưu tiên các họ trong bài báo chính về tiểu cầu nên chưa mở rộng lưới sang SVR, TBATS và CatBoost, còn với Transformer chỉ thử mô hình học sẵn ở G6 vì chuỗi ngắn ít dữ liệu để học từ đầu.",
        "G5, G6 và G15 dùng lại năm đã xem. G8 và G9 chỉ xét các tình huống giả lập đã chọn. G14 chỉ đối chiếu khi đã dừng ghi trên hai bản dùng chung lịch sử. Các kết quả này không cho biết tần suất lỗi trong vận hành.",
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
                ["Ngày bắt đầu và các mốc dự báo mới (G5, G6, G15)", "Chương 5, phần kiểm tra độ bền và so sánh mô hình"],
                ["Tệp đầu vào và nguy cơ rò rỉ dữ liệu tương lai (G8, G9)", "Chương 6, phần kiểm tra dữ liệu trước dự báo"],
                ["Đối chiếu bằng lời với hồng cầu tại bệnh viện", "Phần thảo luận và hạn chế"],
                [
                    "Lỗi phần mềm, diễn tập phục hồi và đối chiếu bản sao (T8, O2, G14)",
                    "Chương 6, phần kiểm soát lỗi và khôi phục",
                ],
                [
                    "Tái lập và truy vết (O3)",
                    "Chương 6, phần bằng chứng vận hành. Đưa bảng chi tiết vào phụ lục.",
                ],
                ["Nhật ký AWS (O1)", "Bổ sung vào chương 6 sau khi kết thúc theo dõi"],
            ],
        ),
        "## 7. Chạy lại",
        "Để dựng lại tài liệu từ các bảng công khai đã lưu, chạy `python tools/write_robustness_results.py` ở thư mục gốc. Phần T10 chỉ chứa lời kết luận đã được phép công bố.",
        "### Vòng bổ sung",
        "Dùng [hướng dẫn tái lập](tai-lap.md) để chuẩn bị môi trường, tệp Zenodo và kết quả từng ngày của hai năm. Trở về phiên bản chứa các chương trình bổ sung. Dùng thư mục làm việc riêng ngoài kho mã. Trong [các bảng công khai](../reports/thesis_study/gaps/), mỗi nhóm có `agreement.csv` để kiểm tra phát lại trước khi đọc kết quả.",
        "- [G5 và G6](ket-qua-bo-sung-B.md) dùng `tools/run_gaps_b.py` và môi trường riêng cho Chronos. Chạy bước `--verify-only` trước khi tải trọng số.\n"
        "- [G8 và G9](ket-qua-bo-sung-C.md) dùng `tools/run_gaps_c.py`. Ba kiểm thử đánh dấu `xfail` ghi nhận hai tệp lọt qua và một lần báo sai tuần.\n"
        "- [G14](ket-qua-bo-sung-D.md) dùng `tools/gaps_d.py`, rồi `tools/gaps_d_restore.py` cho demo và PostgreSQL. Có thể đối chiếu các bảng công khai. Muốn chạy lại đúng mẫu cần thêm gói lịch sử O2 chưa công bố.\n"
        "- [G15](ket-qua-bo-sung-E.md) dùng `tools/run_gaps_e.py` trong môi trường riêng có PyTorch và Prophet.",
        "Để kiểm tra các chương trình bằng dữ liệu nhân tạo, chạy `python -m pytest -q tests/test_gaps_b.py tests/test_gaps_c.py tests/test_gaps_d_restore.py tests/test_gaps_e.py`.",
        "### Vòng đầu",
        "Các lệnh dưới đây ghi lại cách nhóm tính các bảng thống kê. Ngoài dữ liệu Zenodo, chúng cần tag khóa giao thức độ bền không công khai, dự báo và bằng chứng của nghiên cứu gốc. Phần tập tin cậy mô hình và đối chiếu biến đã dò thông số cần dự báo của T3 và T12. Đặt `REFS` trỏ đến thư mục chứa các kết quả gốc. Các lệnh này không cài lại lỗi T8, diễn tập O2 hay chạy các phiên O3.",
        "```bash\npython tools/run_robustness_study.py --stage all --workers 5 --references \"$REFS\"\npython tools/robustness_statistics.py\npython tools/robustness_statistics.py --stage mcs\npython tools/check_robustness_predictors.py\npython tools/write_robustness_results.py\n```",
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
    software_faults()
    calibration()
    hospital()
    reaction()
    predictors()
    recovery()
    reproduction()
    tracing()
    extra_forecasts()
    extra_inputs()
    extra_restore()
    extra_models()
    closing()
    OUT.write_text("\n\n".join(doc) + "\n")
