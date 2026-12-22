"""Hospital operators can reproduce the warning from the displayed ledger."""

import pandas as pd

from bloodcast import dashboard as dash


def test_warning_counts_and_filtered_ledger_share_the_same_scored_days():
    rows = pd.DataFrame(
        {
            "date": pd.date_range("2018-12-02", periods=29),
            "actual": [120] + [70] * 16 + [40] + [109] * 11,
            "forecast": 69.03678,
            "lower": 50.0,
            "upper": 90.0,
            "served_lower": 43.8923,
            "served_upper": 108.6196,
        }
    )
    latest = {"target_date": "2018-12-31", "lower": 60, "forecast": 75.0998, "upper": 90}
    stats = dash.compute_operational_summary(rows, latest, {})
    banner = dash.assess_operational_trust(stats, {})
    assert banner["level"] == "critical"
    assert "Mục tiêu 80% · Thực tế 57% (16/28 ngày)" in banner["message"]
    assert "11/28" in banner["message"]
    misses = dash.build_operational_ledger(rows, days=28, upper_only=True)
    assert len(misses) == 11 and misses["Thực tế"].eq(109).all()
    assert misses["Khoảng dự báo"].eq("43.9–108.6").all()
    assert "Vượt cận trên (+0.4 đv)" in misses.to_csv(index=False)
    assert len(dash.build_operational_ledger(rows)) == 14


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
    "prod", {"run_mode": "demo"}, latest, pd.DataFrame(), pd.DataFrame(),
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
