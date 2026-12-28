from dataclasses import replace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from bloodcast import donation, reliability as rel


@pytest.mark.parametrize(("supply", "action"), [
    (71, "Cân nhắc"), (89, "Cân nhắc"), (90, "Theo dõi"), (107, "Theo dõi"), (108, "Chưa cần"),
])
def test_outreach_only_below_the_median(supply, action):
    title, reason = donation.decision(72, 90, 108, supply)
    assert title.startswith(action)
    if supply < 72:
        assert "mức thấp cũng thiếu 1 túi" in reason


def test_demo_requires_a_reliable_rise_and_fresh_confirmation():
    seen = rel.Reliability(rel.CALM, target=pd.Timestamp("2019-10-12"), forecast=90, lower=72, upper=108, same_weekday=75.0)
    state = {"target_series": "platelet_total", "run_mode": "demo", "last_run_day": "2019-10-12"}
    app = AppTest.from_string("""
import streamlit as st
from bloodcast import donation
donation.show(st.session_state.seen, st.session_state.snap, 'prod')
""")
    app.session_state.snap = {"state": state}
    app.session_state.seen = seen
    app.run()
    assert "Kiểm tra tồn kho" in app.info[0].value
    app.text_input[0].set_value("8.5").run()
    assert app.warning and not app.checkbox
    app.text_input[0].set_value("80").run()
    assert not app.info
    app.checkbox[0].check().run()
    assert "thiếu 10 túi" in app.info[0].value
    app.session_state.seen = replace(seen, forecast=91)
    app.run()
    assert not app.checkbox and not app.text_input[0].value
    for other in (replace(seen, same_weekday=76.0), replace(seen, same_weekday=0.0),
                  replace(seen, missing="yesterday"), replace(seen, conclusion=rel.CHECK)):
        app.session_state.seen = other
        app.run()
        assert app.info and not app.text_input and not app.exception
    app.session_state.seen = seen
    for patch in ({"state": {**state, "run_mode": "live"}}, {"state": {**state, "last_run_day": "2019-10-11"}},
                  {"state": state, "pending_totals": [1]}):
        app.session_state.snap = patch
        app.run()
        assert not app.text_input and not app.exception
