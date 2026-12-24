"""The forecast page shows facts a hospital user can check against the ledger, and no verdict on trust."""

import re
from pathlib import Path

import pandas as pd
import pytest

from bloodcast import dashboard as dash

LATEST = {"target_date": "2018-12-31", "lower": 60, "forecast": 75.0998, "upper": 90}
VERDICT = re.compile(r"tin cậy|Cần theo dõi|Chưa đủ dữ liệu|Đối chiếu sổ xuất", re.IGNORECASE)


def scored(actual):
    return pd.DataFrame({"date": pd.date_range(end="2018-12-30", periods=len(actual)), "actual": actual, "forecast": 69.0,
                         "lower": 50.0, "upper": 90.0, "served_lower": 43.9, "served_upper": 108.6})


def show(rows, state=None):
    from streamlit.testing.v1 import AppTest

    def page(rows, state, latest):
        from bloodcast.dashboard import PALETTE, _render_planning_view
        _render_planning_view("prod", state, latest, rows, c=PALETTE["light"], unit="đv")

    app = AppTest.from_function(page, kwargs={"rows": rows, "state": {"run_mode": "demo", "quantiles": [0.1, 0.5, 0.9], **(state or {})}, "latest": LATEST}).run(timeout=60)
    assert not app.exception
    return app


def text(app):
    kinds = ("header", "subheader", "caption", "markdown", "info", "success", "warning", "error")
    return " ".join([str(e.value) for kind in kinds for e in app.get(kind)] + [f"{m.label} {m.value} {m.delta}" for m in app.metric])


def test_the_facts_count_the_same_days_as_the_ledger():
    rows = scored([120] + [70] * 16 + [40] + [109] * 11)  # 29 days: the first is outside the window
    facts = dash.compute_operational_summary(rows, LATEST, {})
    assert (facts["n_days"], facts["inside"], facts["upper_misses"]) == (28, 16, 11)
    assert facts["max_shortfall"] == pytest.approx(0.4)
    assert facts["mae"] == pytest.approx((16 * 1 + 29 + 11 * 40) / 28)
    ledger = dash.build_operational_ledger(rows)
    assert len(ledger) == 28
    assert ledger["Đánh giá"].str.contains("Vượt cận trên").sum() == 11
    assert ledger["Đánh giá"].str.contains("Trong khoảng").sum() == 16


def test_the_page_shows_three_facts_in_units_and_days():
    app = show(scored([120] + [70] * 16 + [40] + [109] * 11))
    assert [(m.label, m.value, m.delta) for m in app.metric][1:] == [
        ("Khoảng dự báo", "60.0–90.0 đv", "16/28 ngày trong khoảng · mục tiêu 80%"),
        ("Sai số trung bình", "17.3 đv/ngày", "28 ngày"),
        ("Cao hơn khoảng", "11/28 ngày", "nhiều nhất +0.4 đv"),
    ]


@pytest.mark.parametrize("n", [1, 3])
def test_a_few_compared_days_are_shown_with_their_real_number(n):
    app = show(scored([200] * n))
    assert [m.delta for m in app.metric][1:] == [f"0/{n} ngày trong khoảng · mục tiêu 80%", f"{n} ngày", "nhiều nhất +91.4 đv"]
    assert app.metric[3].value == f"{n}/{n} ngày"


@pytest.mark.parametrize(("state", "says"), [
    ({"nominal_coverage": 0.9}, " · mục tiêu 90%"), ({"nominal_coverage": None, "quantiles": [0.05, 0.5, 0.75]}, " · mục tiêu 70%"),
    ({"nominal_coverage": None, "quantiles": None}, ""),
])
def test_the_target_is_the_stored_one_or_none(state, says):
    assert show(scored([70] * 5), state).metric[1].delta == "5/5 ngày trong khoảng" + says


def test_a_recording_without_a_target_gets_none():
    from bloodcast.replay_player import recorded_snapshot

    bundle = {"meta": {}, "forecasts": [{"d": "2018-12-31", "f": 1}], "monitoring": [], "alerts": []}
    assert recorded_snapshot(bundle, 0)["state"]["nominal_coverage"] is None


def test_the_caption_names_the_last_day_behind_the_numbers():
    from streamlit.testing.v1 import AppTest

    def page(snap):
        from bloodcast.dashboard import _render_dashboard_body
        _render_dashboard_body("prod", snap)

    rows = scored([70, 70, 70, None])
    rows["date"] = rows["date"].astype(str)
    snap = {"state": {"run_mode": "demo"}, "latest": LATEST, "monitoring": rows.to_dict("records"), "last_scored_date": "2018-12-25"}
    assert "Thực tế đến 29/12/2018" in text(AppTest.from_function(page, kwargs={"snap": snap}).run(timeout=60))


def test_no_day_above_the_interval_has_no_largest_amount():
    metric = show(scored([70] * 5)).metric[3]
    assert (metric.value, metric.delta) == ("0/5 ngày", "")


@pytest.mark.parametrize("rows", [pd.DataFrame(), scored([None, None])])
def test_without_a_compared_day_the_page_says_so_once(rows):
    app = show(rows)
    assert [m.label for m in app.metric] == ["Dự báo trung vị", "Khoảng dự báo"]
    assert not app.metric[1].delta
    assert text(app).count("Chưa có ngày nào được đối chiếu") == 1 and "Chưa có ngày nào có" not in text(app)


@pytest.mark.parametrize("actual", [[70] * 28, [200] * 28, [40] * 28, [70] * 2, [70] * 20 + [200] * 8])
def test_good_or_bad_days_give_no_verdict_colour_or_advice(actual):
    app = show(scored(actual), {"active_alerts": [["error_too_high", "CRITICAL"]]})
    assert not VERDICT.search(text(app))
    assert not (app.success or app.warning or app.error or app.info)
    assert {m.proto.color for m in app.metric} == {m.proto.color for m in show(scored([70] * 28)).metric}


def test_an_open_alert_is_named_and_nothing_is_said_without_one():
    rows = scored([70] * 28)
    assert "Cảnh báo đang mở: PSI drift nhu cầu" in text(show(rows, {"active_alerts": [["demand_drift", "WARNING"]]}))
    assert "Cảnh báo đang mở" not in text(show(rows, {"active_alerts": []}))


def test_no_trust_label_is_left_in_the_page_source():
    assert not VERDICT.search(Path(dash.__file__).read_text(encoding="utf-8"))


def test_tiny_misses_retain_bound_precision_in_ledger_and_chart():
    rows = pd.DataFrame(
        {
            "date": pd.date_range("2018-12-01", periods=3),
            "actual": [50, 70, 50],
            "forecast": 60,
            "lower": [50.003, 50, 50],
            "upper": [70, 69.98, 70],
        }
    )
    ledger = dash.build_operational_ledger(rows)
    assert ledger["Đánh giá"].tolist() == [
        "✅ Trong khoảng",
        "🔴 Vượt cận trên (+0.02 đv)",
        "🔵 Dưới cận dưới (−0.003 đv)",
    ]
    chart = dash.forecast_vs_actual(rows, dash.PALETTE["light"], "đv").to_dict()
    assert any(
        item.get("lo_text") == "50.003" and "0.003" in item["status_txt"]
        for dataset in chart["datasets"].values()
        for item in dataset
    )


def test_stock_gap_uses_the_displayed_forecast():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(
        """
import pandas as pd
from bloodcast.dashboard import PALETTE, _render_planning_view

latest = {"target_date": "2018-12-31", "lower": 52.6684, "forecast": 75.0998, "upper": 104.9313}
_render_planning_view(
    "prod", {"run_mode": "demo"}, latest, pd.DataFrame(),
    c=PALETTE["light"], unit="đơn vị",
)
"""
    ).run(timeout=30)
    assert not app.exception
    assert app.number_input[0].value is None
    assert [m.value for m in app.metric] == ["75.1 đơn vị", "52.7–104.9 đơn vị"]
    app.number_input[0].set_value(75.0).run(timeout=30)
    assert not app.exception
    assert any("Tồn kho − trung vị  **-0.1 đơn vị**" in m.value for m in app.markdown)
