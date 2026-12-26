"""The forecast page as people read it: wording, unit, sign and strip (docs/giao-thuc-do-tin-cay.md, part I). What it counts
is tested in test_reliability.py."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd
import pytest

from bloodcast import dashboard as dash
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
    for part in ("Thứ Hai, 31/12/2018", "Dự báo nhu cầu 79 túi Có thể tham khảo", "Sai số trung bình 2,0 túi 28 ngày có số thật",
                 "Có thể thấp đến – cao đến 56 – 98 túi cho ngày 31/12", "70 túi Trung bình 7 ngày qua", "70 túi Trung bình tuần trước (24/12–30/12)",
                 "70 túi Thứ Hai tuần trước (24/12)", "28 ngày có số thật gần nhất, nhu cầu thật có nằm trong mức đã báo không?", "03/12 30/12",
                 "Trong mức: 27 ngày Cao hơn: 0 ngày Thấp hơn: 1 ngày"):
        assert part in page.text, part
    assert page.labels == ["Từ 03/12 đến 30/12: 27 ngày trong mức, 0 ngày cao hơn, 1 ngày thấp hơn"]
    assert page.classes.count("f usable") == 1 and not any("warning" in (c or "") for c in page.classes)


def test_a_warning_colours_one_box_and_has_a_sign_and_a_reason():
    page = read(show(scored([70] * 21 + [150] * 7)))
    assert "Cần kiểm tra thêm Gần đây nhu cầu hay cao hơn mức đã báo" in page.text
    assert "Cao hơn: 7 ngày , vượt mức cao đã báo nhiều nhất 41 túi" in page.text
    assert page.classes.count("f warning") == 1 and page.labels[0] == "Cảnh báo"
    assert sum("warning" in (c or "") for c in page.classes) == 1


def test_an_excess_below_half_a_bag_is_not_called_zero():
    assert "nhiều nhất chưa đến 1 túi" in read(show(scored([70] * 27 + [109]))).text


@pytest.mark.parametrize(("ours", "average", "says"), [
    (13.8, 16.2, "Trong 365 ngày so được, dự báo sai ít hơn cách lấy trung bình 7 ngày: 13,8 so với 16,2 túi."),
    (16.2, 13.8, "Trong 365 ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày: 16,2 so với 13,8 túi."),
    (13.81, 13.84, "Trong 365 ngày so được, dự báo sai ít hơn cách lấy trung bình 7 ngày: 13,81 so với 13,84 túi."),
    (2.0, 2.0, "Trong 365 ngày so được, dự báo sai ngang với cách lấy trung bình 7 ngày: 2,0 so với 2,0 túi."),
])
def test_the_last_line_says_the_direction_of_the_result(ours, average, says):
    assert dash.against_the_average(rel.Reliability(rel.USABLE, compared_days=365, error_year=ours, average_error_year=average)) == says


def test_the_last_line_names_the_real_number_of_days(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    rows = scored([60, 80] * 20, forecast=[60.0, 80.0] * 20)
    assert "Trong 33 ngày so được, dự báo sai ít hơn" in show(rows).markdown[-1].value
    rows["forecast"] = 200.0
    assert "Trong 33 ngày so được, dự báo sai nhiều hơn" in show(rows).markdown[-1].value


OFTEN, WORSE = "Gần đây nhu cầu hay cao hơn mức đã báo", "Trong 365 ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày"


@pytest.mark.parametrize(("actual", "says"), [([60, 80] * 190, WORSE), ([60, 80] * 186 + [150] * 8, f"{OFTEN} {WORSE}")])
def test_a_clearly_worse_year_is_a_reason_to_warn_after_the_first_one(actual, says):
    """The same box and sign, and the page names no other number to use."""
    page = read(show(scored(actual, forecast=200.0)))
    assert f"Cần kiểm tra thêm {says} Sai số trung bình" in page.text
    assert page.classes.count("f warning") == 1 and page.labels[0] == "Cảnh báo"


def test_the_first_day_shows_the_forecast_and_what_is_not_there_yet(monkeypatch):
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    page = read(show(pd.DataFrame()))
    assert "79 túi Chưa có kết luận Chưa có số thật của hôm qua (30/12)" in page.text
    assert "f" in page.classes and not {"f usable", "f warning"} & set(page.classes)
    assert page.text.count("chưa có") == 4  # the error and the three numbers of recent demand
    assert "Chưa có ngày nào có số thật." in page.text and "Chưa có ngày nào so được" in show(pd.DataFrame()).markdown[-1].value


def test_a_missing_day_is_said_and_never_filled():
    rows = scored(NORMAL)
    rows.loc[rows["date"] == "2018-12-24", "actual"] = None
    page = read(show(rows))
    assert "chưa có Trung bình 7 ngày qua" in page.text and "chưa có Thứ Hai tuần trước (24/12)" in page.text
    assert "27 ngày có số thật gần nhất, nhu cầu thật" in page.text


def test_a_late_forecast_gives_no_conclusion_and_names_its_day():
    page = read(show(scored(NORMAL), {**DEMO, "run_mode": "live"}))
    assert "Chưa có kết luận Chưa có dự báo cho ngày mai. Dự báo mới nhất là cho ngày 31/12/2018" in page.text


def test_entry_is_separate_and_off_by_default(monkeypatch):
    """Where the data comes from and where operations are shown is said by the sandbox, not by the page."""
    monkeypatch.delenv("BLOODCAST_ENTRY_URL", raising=False)
    monkeypatch.setenv("BLOODCAST_GRAFANA_URL", "https://grafana.example")
    app = show(scored(NORMAL), {**DEMO, "display": {"data_source": "Zenodo 14651033"}})
    assert "chỉ để xem" in app.caption[0].value and "chưa được bật" in app.caption[0].value
    assert "Zenodo" not in str(app.caption) and "grafana.example" not in str(app)
    assert not app.get("link_button")
    monkeypatch.setenv("BLOODCAST_ENTRY_URL", "https://desk.example/")
    link = show(pd.DataFrame(), latest=None).get("link_button")[0].proto
    assert link.url == "https://desk.example/" and "cần đăng nhập" in link.label


def test_without_any_forecast_the_page_says_so():
    app = show(pd.DataFrame(), latest=None)
    assert [i.value for i in app.info] == ["Chưa có kết luận: chưa có dự báo cho ngày mai."] and not app.get("html")


def test_the_words_the_rules_forbid_are_not_in_the_page():
    source = Path(dash.__file__).read_text(encoding="utf-8").lower()
    for words in ("khoảng dự báo", "chứa số thực", "cận trên", "cận dưới", "mục tiêu", "dữ liệu mẫu", "đơn vị", "nên dùng"):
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
        for text, ground in (("text", "card"), ("muted", "card"), ("warning-text", "warning-surface"), ("usable", "card")):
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


def test_month_choice_and_missing_days():
    app = show(scored([50] * 10 + [None, 115] + [70] * 28))
    panel = next(e for e in app.expander if e.label == "Xem theo tháng")
    assert not app.dataframe
    app.session_state[panel.proto.id] = True
    app.run()
    assert not app.exception
    assert app.selectbox[0].options == ["12/2018", "11/2018"]
    assert any("không tính vào tổng" in c.value and "01/12" in c.value for c in app.caption)
    assert any("2075 túi" in m.value and "1 ngày" in m.value for m in app.markdown)
    assert list(app.dataframe[0].value.iloc[0]) == ["01/12", "chưa có", "69", "44 – 109", "—"]
    app.selectbox[0].select("11/2018").run()
    assert any("Từ 21/11 đến 30/11" in m.value and "500 túi" in m.value for m in app.markdown)
    assert not any("không tính vào tổng" in c.value for c in app.caption)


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


DEFINED = ("trung vị", "hôm trước", "8 trong 10", "chênh lệch", "28 ngày lịch", "ít nhất 7 ngày", "365 ngày", "95%", "ngày so được")


def test_only_the_presenter_sees_the_technical_definitions(monkeypatch):
    app = show(scored(NORMAL))
    assert [e.label for e in app.expander] == ["Xem theo tháng"]
    assert not any(word in str(app.markdown) for word in ("trung vị", "95%", "ngày so được"))
    monkeypatch.setenv("BLOODCAST_DEMO_OVERLAY", "1")
    app = show(scored(NORMAL))
    assert [e.label for e in app.expander] == ["Định nghĩa kỹ thuật", "Xem theo tháng"]
    said = " ".join(m.value for m in app.expander[0].markdown)
    for phrase in DEFINED:
        assert phrase in said, phrase


def said(step):
    return "".join(part if isinstance(part, str) else part["say"] for part in step["text"])


def test_the_tour_says_four_plain_sentences_with_the_numbers_of_the_card():
    seen = rel.assess(scored(NORMAL), LATEST, dash._rules())
    steps = tour.steps(seen, "Thứ Hai, 31/12/2018")
    assert [said(step) for step in steps] == [
        "Đây là số túi dự kiến sẽ dùng trong ngày ghi ở đầu thẻ: 79 túi cho Thứ Hai, 31/12/2018.",
        "Khoảng 8 trong 10 ngày, số túi thật sự dùng nằm trong mức 56\u00a0–\u00a098; những ngày còn lại có thể thấp hơn hoặc cao hơn.",
        "Dự báo thường lệch khoảng 2,0 túi, cao hơn hoặc thấp hơn; đây là trung bình của 28 ngày gần nhất đã có số thật.",
        "Muốn xem một ngày đã qua, mở Xem theo tháng; số túi đã dùng thì nhập ở trang riêng, xem dòng ở phía trên thẻ.",
    ]
    for word in ("trung vị", "sai số", "tin cậy", "xác suất", "%", "dự báo điểm"):
        assert word not in " ".join(map(said, steps)).lower()


def test_the_tour_points_only_at_places_that_are_on_the_page():
    app = show(scored(NORMAL))
    classes = {name for names in read(app).classes for name in (names or "").split()}
    source = Path(dash.__file__).read_text(encoding="utf-8")
    for step in tour.steps(rel.assess(scored(NORMAL), LATEST, dash._rules()), ""):
        for where in (place for spot in step["spots"] for place in spot):
            name = where.split(".")[-1]
            assert name in classes or f'key="{name.removeprefix("st-key-")}"' in source, where


def test_the_tour_on_the_first_day_names_no_number_that_is_not_there():
    steps = tour.steps(rel.assess(pd.DataFrame(), LATEST, dash._rules()), "Thứ Hai, 31/12/2018")
    assert "chưa có ngày nào có số thật" in said(steps[2])


def test_the_card_says_what_the_range_means_without_the_tour():
    assert "56 – 98 túi cho ngày 31/12 khoảng 8 trong 10 ngày nằm trong mức này" in read(show(scored(NORMAL))).text


def test_the_tour_needs_nothing_from_outside():
    for text in (tour.HTML, tour.CSS, Path(tour.__file__).with_name("tour.js").read_text(encoding="utf-8")):
        assert "http" not in text and "@import" not in text and "url(" not in text
