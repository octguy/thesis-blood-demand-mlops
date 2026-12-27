"""What the Decisions table, the board and MLflow say about a pool of models: who was compared and who was proposed, every refit with
the check it passed or not, versions of different kinds side by side, and no cell that is empty without a meaning."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from test_policies import empty_mlflow, make, nights  # noqa: F401  (fixtures)

from bloodcast.models import make_model, quantile_model_spec
from bloodcast.ops import decisions, explained, lineage, notes, registry
from bloodcast.ops.daily import flush_run_outcomes


def test_every_decision_of_a_pool_can_be_read(make):  # noqa: F811
    ctx = make("pool", 75, refit_gate={"tolerance": 9.0, "window_days": 6}, cadence_days=20)
    ctx.data_version = None
    nights(ctx, 75)
    built, trials = decisions.records_of(ctx.store)
    shown = {r["id"]: lineage.shown(r) for r in built}
    compared = [r for r in built if r["first"] == "comparison"]
    refits = [r for r in built if r["check"].get("distance") is not None]
    assert len(compared) >= 2 and len(refits) >= 2 and trials
    for r in compared:
        text, scores = r["check"]["text"], r["check"]["ranked"]
        assert "3 models compared: " in text and all(f"{m if m not in ('weekly', 'average', 'last') else m} {v:.2f}" in text for m, v in scores) and text.count("(in service)") == 1
        assert scores == sorted(scores, key=lambda x: x[1])
        proposed = r["check"]["proposed"]
        assert (f"{proposed} proposed" in text and text.startswith("passed")) if proposed else text.startswith("none better")
        said = decisions.sentences(r)["Kiểm tra"]
        assert "Đã so ba mô hình (pinball): " in said and (f"đề xuất {proposed}" in said) == bool(proposed)
    for r in refits:
        over = r["check"]["distance"] > 9.0
        assert r["check"]["text"] == f"{'failed' if over else 'passed'} · forecasts of the 6 days before it are {r['check']['distance']:.2f} apart from the version before, limit 9.00"
        assert "cho 6 ngày trước đó khác bản trước trung bình" in decisions.sentences(r)["Kiểm tra"] and "mức cho phép 9,00" in decisions.sentences(r)["Kiểm tra"]
        assert shown[r["id"]]["shadow trial"] == ("not started" if over else "not used for a refit") and r["trigger"] == "schedule"
    assert not [(k, cells) for cells in shown.values() for k, v in cells.items() if not v]
    kept = [shown[r["id"]] for r in compared if not r["versions"]]
    assert kept and all((c["candidate"], c["in service"]) == ("none", "no change of model") and c["outcome"].startswith("kept v") for c in kept)
    kinds = {r["kind"] for r in built if r["versions"]}
    assert len(kinds) >= 2
    [who] = [t for t in trials if t["id"] == trials[-1]["id"]]
    assert next(x for x in who["who"] if x["what"] == "model kind")["differs"] == "yes"

    said = notes.build(ctx.store.get_state())
    assert "which starts a comparison of all models" in said["misses"] and "never drawn" not in said["pinball"]
    ctx.defer_outcomes = False
    flush_run_outcomes(ctx, strict=True)
    client = ctx.registry.client
    runs = client.search_runs([client.get_experiment_by_name("t-decisions").experiment_id], "tags.run_type = 'decision'", max_results=200)
    assert len(runs) == len(built)
    ctx.defer_outcomes = True


def test_a_quantile_regression_tells_what_it_learned_and_gives_back_its_forecast():
    rng, days = np.random.default_rng(0), pd.date_range("2018-01-01", periods=300)
    frame = pd.DataFrame({"y": 0.0, "level": 60.0, "a": rng.normal(0, 5, 300), "b": rng.normal(0, 1, 300)}, index=days)
    frame["y"] = 60 + 0.7 * frame["a"] + rng.normal(0, 3, 300)
    fit = lambda alpha: make_model(quantile_model_spec({"name": "quantile_regression", "kind": "quantile_regression", "params": {"alpha": alpha}, "columns": ["a", "b"], "target_anchor": "level"}, [0.1, 0.5, 0.9])).fit(frame)  # noqa: E731
    model = fit(0.05)
    known, row = registry.learned(model), frame.iloc[[-1]]
    lines = [row["level"].iloc[0] + line["intercept"] + sum(v * row[c].iloc[0] for c, v in line["coefficients"].items()) for line in known["lines"].values()]
    np.testing.assert_allclose(model.predict(row)[0], sorted(lines), atol=1e-9)
    assert (known["anchor"], known["alpha"], known["added"], list(known["lines"])) == ("level", 0.05, {}, ["10 %", "50 %", "90 %"])
    words = registry.in_words(known, registry.learned(fit(0.01)))
    assert words.startswith("anchor level · alpha 0.05 (was 0.01) · intercept") and "line of the 50 % level" in words and "learned.json" in words
    assert {"learned_coef_a", "learned_q10_coef_a", "learned_q90_intercept"} <= set(registry.flat(known)) and registry.learned(object()) is None
    ridge = make_model(quantile_model_spec({"name": "ridge", "kind": "ridge_resq", "params": {"n_alphas": 1, "alpha_min": 3.0, "alpha_max": 3.0, "cv_splits": 2}, "columns": ["a", "b"], "target_anchor": "level"}, [0.1, 0.5, 0.9])).fit(frame)
    assert "was" not in registry.in_words(registry.learned(ridge), known)  # another kind of model: its penalty is no change of this one


def test_the_summary_of_the_configuration_says_which_alert_acts():
    ops = yaml.safe_load(open("configs/public/ops_zenodo_prod2019.yaml"))
    known = [{"sha256": "a", "name": "ops.yaml", "since": "2019-01-01", "settings": {"operations": ops, "pipeline": {}}}]
    text = explained.summary(known, "a")
    assert "số ngày vượt mức cao 7 (mở thì so các mô hình)" in text and text.count("(chỉ báo người)") == 5
    assert "Mô hình được so khi có cảnh báo: ridge, lasso, elasticnet, quantile_regression, hist_gbdt, lightgbm, xgboost" in text
    assert json.dumps(ops["policy"]["models"]) and "Chạy thử song song: 28 ngày" in text


def test_the_board_has_one_limit_for_the_error_and_for_the_coverage():
    state = {"policy": {"window_days": 28, "upper_misses": 7, "lower_misses": 6, "psi_window_days": 56}, "reference_score": 4.0, "reference_coverage": 0.75, "nominal_coverage": 0.8, "cal_scores": [1],
             "rule_thresholds": {"score_ratio_critical": 1.2, "coverage_drop_critical": 0.11}, "quantiles": [0.1, 0.5, 0.9]}
    said = notes.build(state)
    assert "Alert above 4.80 = 1.20 times the reference: the highest mean of 28 nights in that check." in said["pinball"] and "arning" not in said["pinball"]
    gate = {**state["policy"], "kind": "pool", "models": {"a": 1, "b": 2}, "comparison_days": 28, "shadow_days": 21, "refit_gate": {"tolerance": 2.5958, "window_days": 14}}
    check = notes.build({**state, "policy": gate, "display": {"unit": "túi"}})["check"]
    assert "compares all 2 kinds of model on the same last 28 days" in check and "for 21 nights" in check and "of the 14 days before it" in check and "more than 2.60 bags" in check
    assert "within the tolerance" in notes.build({**state, "policy": {"schedule_days": 90}})["check"]
    assert "alert below 64 %, the lowest share of 28 nights in that check." in said["coverage"] and "arning" not in said["coverage"]


def test_trial_pairs_the_versions_that_forecast_together_after_a_refit(make, monkeypatch):  # noqa: F811
    ctx = make("pool", 65, shadow_days=28)
    nights(ctx, 35)
    state = ctx.store.get_state()
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    import compare_servers

    runs = compare_servers.load(ctx.ops["mlflow_tracking_uri"], "test")
    challenger = runs[(runs.kind == "training") & (runs.model_version == "2")].iloc[0]
    assert challenger.as_of == state["runs"]["2"]["as_of"] < challenger.decision_date
    trial = state["shadow_trials"][-1]
    assert state["challenger"] == "4" and state["champion"] == "3"
    assert "v4 on trial beside v3" in trial["title"] and "v4 against v3" in state["shadow_flag"]["text"]
    assert trial["against"] == "3" and trial["who"][0] == {"what": "version", "candidate": "v4", "in service": "v3", "differs": "yes"}
    assert "earlier v2 beside v1" in trial["title"]
    nights(ctx, 65, since=35)
    finished = ctx.store.get_state()["shadow_trials"][0]
    assert not finished["running"] and "v4 beside v3" in finished["title"]
    assert len(finished["nights"]) == 28
