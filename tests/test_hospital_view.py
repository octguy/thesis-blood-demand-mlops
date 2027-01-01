"""The forecast page as people read it: wording, unit, sign and strip (docs/giao-thuc-do-tin-cay.md, part I). What it counts
is tested in test_reliability.py."""

import re
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from bloodcast import dashboard as dash
from bloodcast import months
from bloodcast import reliability as rel
from bloodcast import tour

LATEST = {"target_date": "2018-12-31", "lower": 60, "forecast": 79.4, "upper": 90, "served_lower": 55.7, "served_upper": 98.2}
DEMO = {"run_mode": "demo", "target_series": "platelet_total"}


def scored(actual, end="2018-12-30", forecast=69.0):
    return pd.DataFrame({"date": pd.date_range(end=end, periods=len(actual)).astype(str), "actual": actual, "forecast": forecast,
                         "lower": 50.0, "upper": 90.0, "served_lower": 43.9, "served_upper": 108.6})


def show(rows, state=DEMO, latest=LATEST, **extra):
    from streamlit.testing.v1 import AppTest

    def page(snap):
        from bloodcast.dashboard import _render_dashboard_body
        _render_dashboard_body("prod", snap)

    snap = {**extra, "state": state, "latest": latest, "monitoring": rows.astype(object).where(rows.notna(), None).to_dict("records")}
    app = AppTest.from_function(page, kwargs={"snap": snap}).run(timeout=60)
    assert not app.exception
    return app


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.said, self.labels, self.classes, self.style = [], [], [], False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.style = tag == "style"
        self.classes += [attrs.get("class")]
        self.labels += [attrs["aria-label"]] if "aria-label" in attrs else []

    def handle_data(self, data):
        if not self.style:
            self.said.append(data)


def read(app):
    page = Text()
    page.feed(app.get("html")[0].proto.body)
    page.text = re.sub(r"\s+", " ", " ".join(page.said))
    return page


NORMAL = [70] * 16 + [40] + [70] * 11


def test_a_usual_day_shows_the_five_parts_in_bags():
    page = read(show(scored(NORMAL)))
    for part in ("Thứ Hai, 31/12/2018", "Dự kiến dùng 79 túi Chưa có cảnh báo sai số", "Sai số 28 ngày gần nhất 2,0 túi",
                 "Có thể thấp đến – cao đến 56 – 98 túi Khoảng 8 trong 10 ngày nằm trong mức đã báo", "70 túi Trung bình 7 ngày qua (24/12–30/12)",
                 "70 túi Thứ Hai tuần trước (24/12)", "28 ngày gần nhất, nhu cầu thật có nằm trong mức đã báo không?", "03/12 30/12",
                 "Trong mức: 27 trên 28 ngày Cao hơn: 0 ngày Thấp hơn: 1 ngày"):
        assert part in page.text, part
    assert page.labels[0] == "Từ 03/12 đến 30/12: 27 ngày trong mức, 0 ngày cao hơn, 1 ngày thấp hơn"
    assert page.labels[1] == "03/12: đã dùng 70 túi, dự kiến 69, mức 44 – 108, trong mức" and len(page.labels) == 29
    assert page.labels[17] == "19/12: đã dùng 40 túi, dự kiến 69, mức 44 – 108, thấp hơn"
    assert page.classes.count("f") == 1 and "31/12" not in page.text.split("Lịch sử")[0].replace("Thứ Hai, 31/12/2018", "") and not any("warning" in (c or "") for c in page.classes)


def test_the_same_seven_days_are_named_once():
    monday, tuesday = (read(show(scored(NORMAL, end=end), latest={**LATEST, "target_date": day})).text for end, day in (("2018-12-30", "2018-12-31"), ("2018-12-31", "2019-01-01")))
    assert "Trung bình 7 ngày qua (24/12–30/12)" in monday and "Trung bình tuần trước" not in monday
    assert "Trung bình 7 ngày qua (25/12–31/12)" in tuesday and "Trung bình tuần trước (24/12–30/12)" in tuesday


@pytest.mark.parametrize("outside, aim", [(5, False), (6, True)])
def test_the_range_claims_nothing_that_the_strip_denies(outside, aim):
    """23 of 28 days are more than 8 in 10, 22 are fewer; no warning is open in either case."""
    page = read(show(scored([70] * (28 - outside) + [40] * outside)))
    assert "f warning" not in page.classes and f"Trong mức: {28 - outside} trên 28 ngày" in page.text
    assert ("Mục tiêu: 8 trong 10 ngày nằm trong mức đã báo" in page.text) == aim and ("Khoảng 8 trong 10 ngày nằm trong mức đã báo" in page.text) != aim


def test_the_usual_error_is_the_initial_validation_mae_even_without_a_warning():
    state = {**DEMO, "reference_score": 3.2}
    assert "Bình thường khoảng" not in read(show(scored(NORMAL), state)).text
    for alerts in ([], [["error_too_high", "CRITICAL"]]):
        page = read(show(scored(NORMAL), {**state, "reference_mae": 12.34, "active_alerts": alerts}))
        assert "túi Bình thường khoảng 12,3 túi" in page.text


def test_a_warning_colours_one_box_and_has_a_sign_and_a_reason():
    page = read(show(scored([70] * 21 + [150] * 7)))
    assert "Cần kiểm tra thêm Gần đây nhu cầu hay cao hơn mức đã báo" in page.text
    assert "Cao hơn: 7 ngày , vượt mức cao đã báo nhiều nhất 42 túi" in page.text
    assert "Mục tiêu: 8 trong 10 ngày nằm trong mức đã báo" in page.text and "Khoảng 8 trong" not in page.text
    assert page.classes.count("f warning") == 1 and page.labels[0] == "Cảnh báo"
    assert sum("warning" in (c or "") for c in page.classes) == 1


def strip(rows):
    return re.findall(r'<(i class="\w+")', show(rows).get("html")[0].proto.body.split('class="p"')[1].split('class="a"')[0])


def test_the_strip_always_has_28_places_and_a_dashed_mark_for_a_skipped_day():
    assert len(strip(scored(NORMAL))) == 28
    few = scored([70, 70, 120])
    assert strip(few) == ['i class="empty"'] * 25 + ['i class="inside"'] * 2 + ['i class="above"']
    page = read(show(few))
    assert "Mới có 3 ngày" in page.text and "Chưa đủ ngày để nhận xét" in page.text and "Ô trống: chưa có ngày 28/12–30/12" in page.text
    gone = scored([70] * 40)
    gone.loc[gone["date"] == "2018-12-24", "actual"] = None
    places = strip(gone)
    assert len(places) == 29 and places.count('i class="empty"') == 1 and places[-7] == 'i class="empty"'
    page = read(show(gone))
    assert "24/12: chưa có số" in page.labels and "Không tính 24/12 vì chưa có số." in page.text
    gone.loc[gone["date"].between("2018-12-05", "2018-12-20"), "actual"] = None  # a long outage is one mark, regardless of its age
    page = read(show(gone))
    assert strip(gone).count('i class="empty"') == 5 + 2 and "05/12–20/12: chưa có số" in page.labels
    assert "Không tính 05/12–20/12, 24/12 vì chưa có số." in page.text


def test_the_smallest_excess_is_one_bag():
    assert "nhiều nhất 1 túi" in read(show(scored([70] * 27 + [109]))).text


@pytest.mark.parametrize(("ours", "average", "says"), [
    (13.8, 16.2, "Trong 365 ngày so được, dự báo sai ít hơn cách lấy trung bình 7 ngày: 13,8 so với 16,2 túi."),
    (16.2, 13.8, "Trong 365 ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày: 16,2 so với 13,8 túi."),
    (13.81, 13.84, "Trong 365 ngày so được, dự báo sai ít hơn cách lấy trung bình 7 ngày: 13,81 so với 13,84 túi."),
    (2.0, 2.0, "Trong 365 ngày so được, dự báo sai ngang với cách lấy trung bình 7 ngày: 2,0 so với 2,0 túi."),
])
def test_the_last_line_says_the_direction_of_the_result(ours, average, says):
    assert dash.against_the_average(rel.Reliability(rel.CALM, compared_days=365, error_year=ours, average_error_year=average)) == says


def test_the_last_line_names_the_real_number_of_days(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    rows = scored([60, 80] * 20, forecast=[60.0, 80.0] * 20)
    assert "Trong 33 ngày so được, dự báo sai ít hơn" in show(rows).markdown[-1].value
    assert "không chứa 0" in show(rows).markdown[-1].value
    rows["forecast"] = 200.0
    assert "Trong 33 ngày so được, dự báo sai nhiều hơn" in show(rows).markdown[-1].value


OFTEN, WORSE = "Gần đây nhu cầu hay cao hơn mức đã báo", "Trong 365 ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày"


@pytest.mark.parametrize(("actual", "says"), [([60, 80] * 190, WORSE), ([60, 80] * 186 + [150] * 8, f"{OFTEN} {WORSE}")])
def test_a_clearly_worse_year_is_a_reason_to_warn_after_the_first_one(actual, says):
    """The same box and sign, and the page names no other number to use."""
    page = read(show(scored(actual, forecast=200.0)))
    assert f"Cần kiểm tra thêm {says} Sai số 28 ngày gần nhất" in page.text
    assert page.classes.count("f warning") == 1 and page.labels[0] == "Cảnh báo"


def test_the_first_day_shows_the_forecast_and_what_is_not_there_yet(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    page = read(show(pd.DataFrame()))
    assert "79 túi Chưa đủ ngày để nhận xét Sai số" in page.text and "hôm qua" not in page.text
    assert "f" in page.classes and "f warning" not in page.classes
    assert page.text.count("chưa có") == 3  # the error and the two numbers of recent demand, on a Monday
    assert "Chưa có ngày nào để so." in page.text and "Chưa có ngày nào so được" in show(pd.DataFrame()).markdown[-1].value


def test_a_missing_day_is_said_and_never_filled():
    rows = scored(NORMAL)
    rows.loc[rows["date"] == "2018-12-24", "actual"] = None
    page = read(show(rows))
    assert "chưa có số Trung bình 7 ngày qua" in page.text and "chưa có số Thứ Hai tuần trước (24/12)" in page.text
    assert "27 ngày gần nhất, nhu cầu thật" in page.text and "Không tính 24/12 vì chưa có số." in page.text
    assert "Không tính" not in read(show(scored(NORMAL))).text and "có số thật" not in page.text


def test_a_late_forecast_gives_no_conclusion_and_names_its_day():
    page = read(show(scored(NORMAL), {**DEMO, "run_mode": "live"}))
    assert "Chưa có kết luận Chưa có dự báo cho ngày mai. Dự báo mới nhất là cho ngày 31/12/2018" in page.text


def test_entry_is_separate_and_off_by_default(monkeypatch):
    """Where the data comes from and where operations are shown is said by the sandbox, not by the page."""
    monkeypatch.delenv("BLOODCAST_ENTRY_URL", raising=False)
    monkeypatch.setenv("BLOODCAST_GRAFANA_URL", "https://grafana.example")
    app = show(scored(NORMAL), {**DEMO, "display": {"data_source": "Zenodo 14651033"}})
    assert [c.value for c in app.caption] == ["Không phải số lượng cần đặt hàng."]
    assert "Zenodo" not in str(app.caption) and "grafana.example" not in str(app)
    assert "desk.example" not in str(app) and not any("Nhập số túi" in m.value for m in app.markdown)
    monkeypatch.setenv("BLOODCAST_ENTRY_URL", "https://desk.example/")
    assert "[Nhập số túi tiểu cầu đã dùng](<https://desk.example/>)" in [m.value for m in show(pd.DataFrame(), latest=None).markdown]
    red = show(scored(NORMAL), {"target_series": "RBC_ALL", "display": {"series_label": "khối hồng cầu"}})
    assert "[Nhập số túi khối hồng cầu đã dùng](<https://desk.example/>)" in [m.value for m in red.markdown]


def test_without_any_forecast_the_page_says_so():
    app = show(pd.DataFrame(), latest=None)
    assert [i.value for i in app.info] == ["Chưa có kết luận: chưa có dự báo cho ngày mai."] and not app.get("html")


def test_the_words_the_rules_forbid_are_not_in_the_page():
    source = Path(dash.__file__).read_text(encoding="utf-8").lower()
    for words in ("khoảng dự báo", "chứa số thực", "cận trên", "cận dưới", "có số thật", "dữ liệu mẫu", "đơn vị", "nên dùng"):
        assert words not in source, words


def test_both_modes_have_the_same_colours_and_the_text_can_be_read():
    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def contrast(a, b):
        high, low = sorted((light(a), light(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    assert dash.COLOURS["light"].keys() == dash.COLOURS["dark"].keys()
    for mode, c in dash.COLOURS.items():
        for text, ground in (("text", "card"), ("muted", "card"), ("warning-text", "warning-surface")):
            assert contrast(c[text], c[ground]) >= 4.5, (mode, text)
        for mark, ground in (("inside", "card"), ("above", "card"), ("below", "card"), ("warning", "warning-surface")):
            assert contrast(c[mark], c[ground]) >= 3, (mode, mark)


def test_a_recording_without_a_target_gets_none():
    from bloodcast.replay_player import recorded_snapshot

    bundle = {"meta": {}, "forecasts": [{"d": "2018-12-31", "f": 1}], "monitoring": [], "alerts": []}
    assert recorded_snapshot(bundle, 0)["state"]["nominal_coverage"] is None


def test_every_public_configuration_counts_in_bags():
    for path in Path("configs/public").glob("ops_zenodo_*.yaml"):
        assert rel.yaml.safe_load(path.read_text(encoding="utf-8"))["display"]["unit"] == "túi", path.name


def test_one_snapshot_holds_the_year_and_the_days_before_it(monkeypatch):
    from bloodcast.ops.store import SNAPSHOT_DAYS

    asked = {}
    monkeypatch.setattr(dash.st, "fragment", lambda run_every: lambda fn: fn)
    monkeypatch.setattr(dash, "get", lambda path, **kw: asked.update(kw) or {"latest": None})
    monkeypatch.setattr(dash, "_render_dashboard_body", lambda *a: None)
    dash._render_live("prod")
    rules = dash._rules()
    assert asked["days"] == SNAPSHOT_DAYS >= rules.comparison_days + rules.plain_average_days + 1


def month(app):
    page = Text()
    page.feed(app.get("html")[1].proto.body)
    page.text = re.sub(r"\s+", " ", " ".join(page.said))
    page.rows = [[re.sub("<.*?>", "", cell) for cell in re.findall(r"<t[hd].*?</t[hd]>", row)] for row in re.findall(r"<tr.*?</tr>", app.get("html")[1].proto.body)][1:]
    return page


def test_a_month_shows_every_day_and_names_the_days_without_a_number():
    app = show(scored([50] * 10 + [None, 115] + [70] * 28))
    panel = next(e for e in app.expander if e.label == "Xem theo tháng")
    assert len(app.get("html")) == 1
    app.session_state[panel.proto.id] = True
    app.run()
    assert not app.exception and not app.dataframe
    page = month(app)
    assert ("Tháng 12/2018 (01/12–30/12) Chưa có số ngày 01/12. "
            "Lệch: số đã dùng trừ số dự kiến. Ngày") in page.text
    assert "2.075" not in page.text  # the totals are in the list of the months, once
    assert len(page.rows) == 30
    assert page.rows[0] == ["01/12", "–", "69", "44 – 108", "chưa có số", "–"]
    assert page.rows[1] == ["02/12", "115", "69", "44 – 108", "▲cao hơn", "+46"]
    assert page.rows[2] == ["03/12", "70", "69", "44 – 108", "✓trong mức", "+1"]
    app.session_state["bc_month_chosen"] = "11/2018"
    app.run()
    assert "Tháng 11/2018 (21/11–30/11) Lệch:" in month(app).text and "Chưa có số" not in month(app).text


def test_a_month_without_a_scored_day_has_no_days_outside():
    """02/03/2019: March held only 01/03, which had no number."""
    rows = scored([70] * 27 + [None], end="2019-03-01")
    history = rel.monthly_history(rows, pd.Timestamp("2019-03-02"))
    assert rel.month_totals(history.loc["2019-03"]) == (None, None, None) and rel.month_totals(history.loc["2019-02"])[2] == 0
    given = {}
    with patch.object(months, "choose", lambda overview: given.update({m["month"]: m for m in overview}) or overview[0]["month"]), patch.object(dash.st, "expander") as panel:
        panel.return_value.__enter__.return_value.open = True
        empty = scored([None] * 30, end="2019-03-31")
        for days, target in ((rows, "2019-03-02"), (pd.concat([rows, empty]), "2019-04-20")):
            dash._monthly({"monitoring": days.to_dict("records")}, pd.Timestamp(target))
            assert [given["03/2019"][name] for name in ("used", "error", "outside")] == ["–"] * 3
            assert "ngày chưa có số" in given["03/2019"]["note"]
    assert given["02/2019"]["outside"] == 0


@pytest.mark.parametrize("gone", ["2018-12-24", "2018-12-23"])
def test_missing_numbers_keep_the_same_wording_after_seven_days(gone):
    rows = scored([70] * 30)
    rows.loc[rows["date"] == gone, "actual"] = None
    target = pd.Timestamp("2018-12-31")
    assert 'chưa có số</td><td>–</td>' in dash._days_table(rel.monthly_history(rows, target))


def test_colour_stands_only_at_the_result_and_means_the_same_as_in_the_strip():
    target = pd.Timestamp("2018-12-31")
    table = dash._days_table(rel.monthly_history(scored([70, 150, 10]), target))
    assert re.findall(r'<td class="r (\w+)"><i aria-hidden="true">(.)</i>([^<]+)</td><td>([^<]+)', table) == [
        ("inside", "✓", "trong mức", "+1"), ("above", "▲", "cao hơn", "+81"), ("below", "▼", "thấp hơn", "−59")]
    assert "<tr class" not in table
    for where in ("above", "below"):
        assert f".bm .{where}{{color:var(--{where})}}" in dash.STYLE and f".bc .p i.{where}{{background:var(--{where})" in dash.STYLE


def test_the_numbers_of_every_row_agree_with_each_other():
    import numpy as np

    draw = np.random.default_rng(3)
    rows = scored(draw.integers(0, 160, 60), forecast=draw.uniform(60, 90, 60))
    rows["served_lower"], rows["served_upper"] = rows["forecast"] - draw.gamma(1, 25, 60), rows["forecast"] + draw.gamma(1, 25, 60)
    days = rel.monthly_history(rows, pd.Timestamp("2018-12-31"))
    cells = [[re.sub("<.*?>", "", cell) for cell in re.findall(r"<t[hd].*?</t[hd]>", row)] for row in re.findall(r"<tr.*?</tr>", dash._days_table(days))][1:]
    assert len(cells) == 60
    for _, used, forecast, limits, result, missed in cells:
        used, forecast, low, high = int(used), int(forecast), *map(int, limits.split(" – "))
        assert int(missed.replace("−", "-")) == used - forecast and low <= forecast <= high
        assert result[1:] == ("cao hơn" if used > high else "thấp hơn" if used < low else "trong mức")


@pytest.mark.parametrize(("actual", "message"), [
    (None, "Nguồn chưa có số thực tế ngày 01/03/2019"),
    (98, "98 túi**, trong mức đã báo"),
    (99, "99 túi**, cao hơn mức đã báo"),
])
def test_outcome_is_separate_from_the_forecast(actual, message):
    latest = {**LATEST, "target_date": "2019-03-01"}
    rows = scored(NORMAL, end="2019-02-28")
    app = show(rows, latest=latest, review_actual=actual)
    assert any(message in m.value for m in app.markdown)
    assert read(app).text == read(show(rows, latest=latest)).text


DEFINED = ("trung vị", "hôm trước", "8 trong 10", "chênh lệch", "28 ngày lịch", "nằm trong mức đã báo", "10%", "90%", "Dự báo đầu tiên", "ít nhất 7 ngày", "##### So với cách lấy trung bình 7 ngày", "ngày so được")


def definitions(app):
    return next(e for e in app.expander if e.label == "Định nghĩa kỹ thuật").markdown


def test_only_the_presenter_sees_the_technical_definitions(monkeypatch):
    app = show(scored(NORMAL))
    assert [e.label for e in app.expander] == ["Dùng con số này thế nào?", "Xem theo tháng"]
    assert not any(word in str(app.markdown) for word in ("trung vị", "95%", "ngày so được"))
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    app = show(scored(NORMAL))
    assert [e.label for e in app.expander] == ["Mô phỏng vận động hiến tiểu cầu", "Định nghĩa kỹ thuật", "Xem theo tháng"]
    said = " ".join(m.value for m in definitions(app))
    for phrase in DEFINED:
        assert phrase in said, phrase
    for absent in ("upper_misses", "error_too_high", "`", "pinball", "ấu hình", "làm tròn nên", "số nguyên", "365 ngày", "lúc kiểm tra mô hình"):
        assert absent not in said, absent


def test_the_definitions_explain_only_the_reasons_this_system_can_give(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    said = lambda rows, **state: " ".join(m.value for m in definitions(show(rows, {**DEMO, **state})))  # noqa: E731
    limits = {"score_ratio_warning": 1.5, "score_ratio_critical": 1.41}
    assert "điểm phạt dự báo (pinball) trung bình trong 28 ngày" in said(scored(NORMAL), rule_thresholds=limits)
    assert "lớn hơn 1,41 lần so với lúc kiểm tra mô hình" in said(scored(NORMAL), rule_thresholds=limits)
    assert "trong 365 ngày so được, dự báo sai nhiều hơn rõ ràng" in said(scored([60, 80] * 190))


def test_the_tour_says_four_plain_sentences_with_the_numbers_of_the_card():
    seen = rel.assess(scored(NORMAL), LATEST, dash._rules())
    steps = tour.steps(seen, "Thứ Hai, 31/12/2018")
    assert [step["text"] for step in steps] == [
        "Đây là số túi dự kiến sẽ dùng trong ngày ghi ở đầu thẻ: 79\u00a0túi cho Thứ Hai, 31/12/2018.",
        "Trong 28 ngày gần nhất, dự báo lệch trung bình 2,0\u00a0túi, cao hơn hoặc thấp hơn.",
        "Ngày 31/12 có thể dùng 56\u00a0–\u00a098\u00a0túi. 27 trong 28 ngày gần nhất nằm trong mức đã báo cho từng ngày. Mục tiêu là 8 trong 10 ngày.",
        "Muốn xem lịch sử dự đoán, mở Xem theo tháng.",
    ]
    for word in ("trung vị", "sai số", "tin cậy", "xác suất", "%", "dự báo điểm"):
        assert word not in " ".join(step["text"] for step in steps).lower()


def test_with_a_warning_the_page_gives_the_error_of_the_last_week_too():
    """Two nurses took the warning for "bad right up to today"; a third took twelve blocks inside a wide range for precision."""
    seen = lambda rows, **kw: rel.assess(scored(rows), LATEST, dash._rules(), **kw)  # noqa: E731
    text = dash.card(seen([160] * 21 + [72] * 7, alerts={rel.ERROR_ALERT}), reference_mae=12.3)
    assert "<b>Bình thường khoảng 12,3 túi</b>Riêng 7 ngày gần nhất: 3,0 túi" in text and "Trong mức: <b>7 trên 28 ngày</b>" in text
    assert "Riêng 7 ngày" not in dash.card(seen(NORMAL)) and "Riêng 7 ngày" not in dash.card(seen([160] * 7, alerts={rel.ERROR_ALERT}))
    assert "Bình thường khoảng 12,3\u00a0túi." in tour.steps(seen(NORMAL), "", 12.3)[1]["text"]


def test_the_tour_points_only_at_places_that_are_on_the_page():
    app = show(scored(NORMAL))
    classes = {name for names in read(app).classes for name in (names or "").split()}
    source = Path(dash.__file__).read_text(encoding="utf-8")
    for step in tour.steps(rel.assess(scored(NORMAL), LATEST, dash._rules()), ""):
        for where in step["places"]:
            name = where.split()[0].split(".")[-1]
            assert name in classes or f'key="{name.removeprefix("st-key-")}"' in source, where


def test_the_tour_on_the_first_day_names_no_number_that_is_not_there():
    steps = tour.steps(rel.assess(pd.DataFrame(), LATEST, dash._rules()), "Thứ Hai, 31/12/2018")
    assert "chưa có ngày nào để tính" in steps[1]["text"] and "gần nhất" not in steps[2]["text"]


def test_the_tour_explains_the_yellow_box_only_when_it_is_yellow():
    said = [tour.steps(rel.assess(scored(NORMAL), LATEST, dash._rules(), alerts=alerts), "")[0]["text"] for alerts in ((), {rel.ERROR_ALERT})]
    assert ["Ô màu vàng" in text for text in said] == [False, True] and said[1].endswith(" Ô màu vàng: lý do ghi ngay dưới con số.")


def test_the_days_named_before_the_table_of_2019():
    """The mornings the inspectors looked at, with made-up numbers: first day, 20 days, and a missing number under an open warning."""
    first = {**LATEST, "target_date": "2019-01-01"}
    assert "Chưa đủ ngày để nhận xét Sai số" in read(show(pd.DataFrame(), latest=first)).text
    assert "Chưa đủ ngày để nhận xét Sai số" in read(show(scored([70] * 20))).text
    assert "Chưa có số của hôm qua (30/12)" in read(show(pd.DataFrame(), unscored=[{"date": "2018-12-30", "forecast": 69.0, "lower": 50.0, "upper": 90.0}])).text
    rows = scored([70] * 59 + [None], end="2019-03-01")
    state = {**DEMO, "active_alerts": [["error_too_high", "CRITICAL"]]}
    page = read(show(rows, state, {**LATEST, "target_date": "2019-03-02"}))
    assert "Cần kiểm tra thêm 28 ngày gần nhất dự báo sai nhiều hơn bình thường Chưa có số của hôm qua (01/03)" in page.text
    assert "f warning" in page.classes
    assert "01/02 01/03 Chỉ vào" in page.text  # the last place of the strip is the dashed mark of 01/03


def test_the_open_error_alert_of_the_system_warns_on_the_card():
    page = read(show(scored(NORMAL), {**DEMO, "active_alerts": [["demand_drift", "CRITICAL"], ["error_too_high", "WARNING"]]}))
    assert "Cần kiểm tra thêm 28 ngày gần nhất dự báo sai nhiều hơn bình thường" in page.text
    assert "Chưa có cảnh báo sai số" in read(show(scored(NORMAL), {**DEMO, "active_alerts": [["demand_drift", "CRITICAL"]]})).text


def test_a_recorded_day_knows_only_the_alerts_open_when_it_was_forecast():
    from bloodcast.replay_player import recorded_snapshot

    days = pd.date_range("2018-12-29", periods=3).strftime("%Y-%m-%d")
    high = [{"rule": "error_too_high", "level": "CRITICAL"}]
    bundle = {"meta": {"latest_active_alerts": [["error_too_high", "CRITICAL"]]}, "forecasts": [{"d": d, "f": 1} for d in days], "monitoring": [], "alerts": [],
              "incidents": {days[0]: [], days[1]: high, days[2]: high}}
    assert [any(rule == "error_too_high" for rule, _ in recorded_snapshot(bundle, n)["state"]["active_alerts"]) for n in range(3)] == [False, True, True]


def test_the_tour_needs_nothing_from_outside():
    for text in (tour.HTML, tour.CSS, Path(tour.__file__).with_name("tour.js").read_text(encoding="utf-8")):
        assert "http" not in text and "@import" not in text and "url(" not in text


def test_the_definitions_name_the_level_that_is_in_force(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    said = " ".join(m.value for m in definitions(show(scored(NORMAL), {**DEMO, "policy": {"upper_misses": 6, "window_days": 28}})))
    assert "ít nhất 6 ngày trong 28 ngày" in said and "ít nhất 7 ngày" not in said


@pytest.mark.parametrize(("low", "high", "says"), [(-2.5, -0.5, "không chứa 0"), (-1.0, 0.4, "chứa 0 nên chưa chắc"), (0.5, 2.0, "không chứa 0")])
def test_the_difference_is_given_with_its_interval_in_both_directions(low, high, says):
    seen = rel.Reliability(rel.CALM, compared_days=365, error_year=13.0, average_error_year=14.0, extra=(low, high))
    assert says in dash.against_the_average(seen) and "95%" in dash.against_the_average(seen)


def test_demand_before_the_first_forecast_and_later_entries_are_labelled_separately():
    rows = scored([40, 70, 70, 90], end="2018-04-23")
    missed = scored([None], end="2018-04-24").to_dict("records")
    pending = [{"day": "2018-04-24", "total": 67, "first_night": "2018-04-26"}]
    app = show(rows, {**DEMO, "ops_start": "2018-04-20"}, {**LATEST, "target_date": "2018-04-25"},
               unscored=missed, pending_totals=pending)
    assert "tính từ dự báo đầu tiên ngày 20/04" in read(app).text
    assert "— Thứ Tư tuần trước (18/04)" in read(app).text
    assert any("lúc lập dự báo ngày 25/04/2018" in c.value for c in app.caption)
    assert any("24/04** đã nhập 67 túi, dùng từ dự báo ngày 26/04/2018" in m.value for m in app.markdown)
    monthly = rel.monthly_history(pd.concat([rows, pd.DataFrame(missed)]), pd.Timestamp("2018-04-25"), pending)
    assert rel.month_totals(monthly)[0] == 337
    assert len(monthly) == 5 and len(rows) == 4
    changes = [{"day": "2018-04-20", "total": None}, {"day": "2018-04-23", "total": 0}]
    corrected = rel.monthly_history(rows, pd.Timestamp("2018-04-25"), changes)
    assert rel.month_totals(corrected)[0] == 140 and rows.actual.sum() == 270
