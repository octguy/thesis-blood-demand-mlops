"""The threshold runner: its decision rules on hand-made series, and one whole study on synthetic data."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_threshold_study as thresholds  # noqa: E402

study = thresholds.study
CFG = yaml.safe_load(study.CONFIG.read_text(encoding="utf-8"))
RULES = yaml.safe_load(thresholds.CONFIG.read_text(encoding="utf-8"))
Q = CFG["quantiles"]
BOOT = {"block_days": 14, "sensitivity_block_days": [7, 28], "draws": 300, "seed": 42}
DAYS = pd.date_range("2018-01-01", periods=364)


def loss(mean, unsure=0.0):
    """A daily loss with this mean. `unsure` swings the two halves of the year apart, so a small gain is not clear."""
    return pd.Series(mean + np.repeat([unsure, -unsure], 182), DAYS)


def rate(share, unsure=0.0):
    return pd.Series(share + np.tile(np.repeat([unsure, -unsure], 6), 4)[:43], pd.date_range("2018-01-29", periods=43, freq="7D"))


# --- the choice of each value ---------------------------------------------------------------------------------------
def test_alert_picks_the_highest_level_not_clearly_worse_than_the_best():
    losses = {None: loss(5), 4: loss(4.0), 5: loss(4.01, 0.5), 6: loss(4.02, 0.5), 7: loss(4.5)}
    made = thresholds.choose_alert(losses, {4: 3, 5: 2, 6: 1, 7: 1}, BOOT)
    assert (made["chosen"], made["verdict"]) == (6, "keep")
    assert "highest tested level not clearly worse than level 4" in made["reason"] and "clearly better than no alert" in made["reason"]


def test_alert_level_that_opened_nothing_is_never_chosen():
    losses = {None: loss(5), 4: loss(4.0), 8: loss(3.0)}
    made = thresholds.choose_alert(losses, {4: 1, 8: 0}, BOOT)
    assert made["chosen"] == 4 and made["reason"].endswith("Not tested, because no comparison opened from the starting model: 8.")


@pytest.mark.parametrize("none, words", [(4.0, "not clearly better than no alert"), (3.0, "clearly worse than no alert")])
def test_alert_that_does_not_help_is_still_used_and_says_so(none, words):
    made = thresholds.choose_alert({None: loss(none), 4: loss(4.0), 5: loss(4.0)}, {4: 1, 5: 1}, BOOT)
    assert (made["chosen"], made["verdict"]) == (5, "practical choice")  # equal levels: the one with less work
    assert words in made["reason"] and "still used in policy C" in made["reason"]


def test_alert_without_any_comparison_keeps_the_old_level_untested():
    made = thresholds.choose_alert({k: loss(4) for k in (None, 4, 5, 6)}, {4: 0, 5: 0, 6: 0}, BOOT)
    assert (made["chosen"], made["verdict"]) == (6, "not tested")


def test_alert_reason_when_the_best_level_wins_outright():
    made = thresholds.choose_alert({None: loss(5), 4: loss(4.0), 5: loss(4.5)}, {4: 1, 5: 1}, BOOT)
    assert made["chosen"] == 4 and "every higher tested level is clearly worse" in made["reason"]


def test_shadow_picks_the_shortest_length_not_clearly_worse_than_the_best():
    made = thresholds.choose_shadow({0: rate(0.9), 14: rate(0.5), 28: rate(0.21, 0.1), 42: rate(0.2)}, BOOT, 6)
    assert (made["chosen"], made["verdict"]) == (28, "keep")
    assert "shortest length not clearly worse than 42 days" in made["reason"]
    made = thresholds.choose_shadow({0: rate(0.9), 14: rate(0.5), 28: rate(0.4), 42: rate(0.2)}, BOOT, 6)
    assert made["chosen"] == 42 and "every shorter length is clearly worse" in made["reason"]
    assert thresholds.choose_shadow({0: rate(1.0), 14: rate(0.0), 28: rate(0.0)}, BOOT, 6)["chosen"] == 14


def test_shadow_is_dropped_when_no_length_helps():
    made = thresholds.choose_shadow({0: rate(0.2), 14: rate(0.2), 28: rate(0.19, 0.1), 42: rate(0.3)}, BOOT, 6)
    assert (made["chosen"], made["verdict"]) == (0, "dropped")


def test_shadow_shortest_length_may_itself_not_beat_no_shadow():
    made = thresholds.choose_shadow({0: rate(0.3), 14: rate(0.21, 0.3), 28: rate(0.2)}, BOOT, 6)
    assert (made["chosen"], made["verdict"]) == (14, "practical choice") and "It is not clearly better than no shadow" in made["reason"]


def test_margin_is_added_only_when_clearly_better_than_zero():
    made = thresholds.choose_margin({0: loss(4), 1: loss(3.9), 2: loss(3.8), 5: loss(3.7, 0.9)}, 3, BOOT)
    assert (made["chosen"], made["verdict"]) == (2, "keep")  # 5% is lower still, but not clearly
    made = thresholds.choose_margin({0: loss(4), 1: loss(4), 2: loss(3.99, 0.5), 5: loss(4.2)}, 3, BOOT)
    assert (made["chosen"], made["verdict"]) == (0, "dropped")
    made = thresholds.choose_margin({0: loss(4), 1: loss(4)}, 0, BOOT)
    assert (made["chosen"], made["verdict"]) == (0, "not tested")


def test_calibration_is_kept_only_if_coverage_moves_closer_to_80_percent():
    assert thresholds.choose_calibration({None: 280, 56: 290}, 365, 56)["verdict"] == "keep"  # the target is 292 days
    assert thresholds.choose_calibration({None: 280, 56: 304}, 365, 56)["chosen"] == "none"  # 12 days off on both sides
    assert thresholds.choose_calibration({None: 290, 56: 280}, 365, 56)["verdict"] == "dropped"


# --- broken candidates ----------------------------------------------------------------------------------------------
def test_broken_copies_by_hand():
    raw = pd.DataFrame([[40.0, 50, 70], [44, 60, 80]], columns=Q, index=DAYS[:2])
    made = thresholds.broken(raw, pd.Series([45.0, 45], DAYS[:2]), RULES["injected"])
    assert len(made) == 7 + 8
    assert made["always", "half interval"].iloc[0].tolist() == [45, 50, 60]
    assert made["live", "shift -10%"].iloc[0].tolist() == pytest.approx([36, 45, 63])
    assert made["live", "one day late"].iloc[1].tolist() == [40, 50, 70]
    assert made["live", "missing level"].iloc[0].tolist() == [0, 5, 25]


def test_candidate_must_pass_the_comparison_and_then_the_shadow():
    active = np.full(60, 5.0)
    fades = np.r_[np.full(28, 4.0), np.full(14, 4.5), np.full(18, 9.0)]  # better for 14 more days, then much worse
    decide = lambda candidate, days, gate="better", good=False, margin=0: thresholds.try_candidate(active, candidate, 28, days, margin, gate, 28, good)  # noqa: E731
    assert decide(fades, 0) == decide(fades, 14) == (True, True)
    assert decide(fades, 28) == (True, False)
    assert decide(fades, 14, margin=20) == (True, False)
    worse = np.full(60, 5.2)
    assert decide(worse, 0) == (False, False) and decide(worse, 0, "within_5_percent") == (True, True) and decide(worse, 14, "none") == (True, False)
    assert decide(worse, 0, good=True) == (True, True) and decide(worse, 14, good=True) == (True, False)


def test_defects_are_counted_per_kind_and_pooled():
    rows = [("always", "x", True, True, True), ("always", "x", True, True, False), ("live", "y", True, True, True), ("live", "z", False, True, False)]
    table = thresholds.defect_summary(pd.DataFrame(rows, columns=["group", "defect", "bad", "proposed", "used"])).set_index(["group", "defect"])
    assert table.loc[("always", "x"), "let_through_rate"] == 0.5 and table.loc[("live", "all"), "let_through_rate"] == 1
    pooled = table.loc[("all", "all")]
    assert (pooled["bad"], pooled["bad_proposed"], pooled["bad_let_through"], pooled["good"], pooled["good_rejected"]) == (3, 3, 2, 1, 1)
    assert np.isnan(table.loc[("live", "z"), "let_through_rate"])


def test_origins_and_the_natural_candidate():
    days = thresholds.origin_days(RULES)
    assert len(days) == 43 and days[-1] == pd.Timestamp("2018-11-19")
    index = pd.date_range("2018-01-01", "2018-12-31")
    pool = {m: pd.DataFrame(np.full((365, 3), v), index=index, columns=Q).assign(y_true=100.0) for m, v in (("a", 90.0), ("b", 95.0), ("c", 80.0))}
    made = thresholds.natural_trials(pool, RULES, Q, 14)
    assert made["origin"].max() == pd.Timestamp("2018-10-01") and len(made) == 36 * 3  # 90 days must fit in the year
    by_model = made.groupby("model").first()
    assert by_model["candidate"].to_dict() == {"a": "b", "b": "a", "c": "b"}
    assert by_model["used"].to_dict() == by_model["better_later"].to_dict() == {"a": True, "b": False, "c": True}


# --- the whole study ------------------------------------------------------------------------------------------------
@pytest.fixture
def finished_cadence(tmp_path, monkeypatch):
    """Synthetic data whose cadence stage is done for two models."""
    monkeypatch.setattr(study, "OUT", tmp_path)
    monkeypatch.setattr(thresholds, "OUT", tmp_path)
    rng, index = np.random.default_rng(0), pd.date_range("2016-01-01", "2018-12-31", name="date")
    x = pd.DataFrame({"a": rng.normal(size=len(index)), "b": rng.normal(size=len(index)), "level_90": 50.0}, index=index)
    frame = x.assign(y=50 + 6 * x["a"] + 6 * x["b"] + rng.normal(size=len(index)))
    late = frame.index >= "2018-04-01"  # what "a" says stops being true, so the starting model goes bad and "b" wins
    frame.loc[late, "y"] = 55 + 9 * frame["b"][late] + rng.normal(size=late.sum())
    pool = {"ridge": {"columns": ["a"], "params": {"alpha": 1.0}}, "lasso": {"columns": ["b"], "params": {"alpha": 0.1}}}
    cfg = {"quantiles": Q, "bootstrap": BOOT, "experiment_prefix": "toy", "study_version": "v2", "target_anchor": "level_90", "windows": [90],
           "score": RULES["period"], "models": {m: {"base": CFG["models"][m]["base"]} for m in pool}}
    (tmp_path / "2_selected_models.yaml").write_text(yaml.safe_dump({
        "study_version": "v2", "data_dvc_md5": "d" * 32, "scored_on": list(RULES["period"].values()), "starting_model": "ridge", "pool": pool}))
    identity = {"commit": "c", "data_dvc_md5": "d" * 32, "data_sha256": "s", "code_sha256": "x", "policy_sha256": "p", "features": {}}
    uri = f"sqlite:///{tmp_path / 'm.db'}"
    with ThreadPoolExecutor(1) as workers:
        study.stage_cadence(workers, study.Book(uri, "toy-3-cadence", identity, cfg, frame), cfg, frame)
        yield workers, thresholds.ThresholdBook(uri, "toy-4-thresholds", identity, cfg, frame), cfg, {**RULES, "bootstrap": BOOT}, frame


def test_whole_study_and_resume(finished_cadence, tmp_path, monkeypatch):
    workers, book, cfg, rules, frame = finished_cadence
    made = thresholds.run_study(workers, book, cfg, rules, frame)
    files = {p.name: p.read_bytes() for p in tmp_path.glob("4_*")}
    assert set(files) == {"4_selected_thresholds.yaml", *(f"4_{n}.csv" for n in ("alert", "shadow_defects", "shadow_natural", "margin", "gate", "calibration", "recheck"))}
    assert yaml.safe_load(files["4_selected_thresholds.yaml"]) == made
    for value in made["thresholds"].values():
        assert set(value) == {"tested", "chosen", "verdict", "reason"} and value["verdict"] in {"keep", "practical choice", "dropped", "not tested"}
    assert set(made["thresholds"]) >= {"alert_level", "shadow_days", "minimum_margin_percent", "gate", "calibration_window_days"}

    alert = pd.read_csv(tmp_path / "4_alert.csv").set_index(["option", "start"])
    mean, singles = alert.loc[("4", "mean of all starting models")], alert.loc["4"].loc[["ridge", "lasso"]]
    assert mean["pinball"] == pytest.approx(singles["pinball"].mean(), abs=2e-6) and mean["switches"] == singles["switches"].sum() > 0
    assert alert.loc[("4", "ridge"), "pinball"] < alert.loc[("none", "ridge"), "pinball"]  # leaving a broken model pays
    defects = pd.read_csv(tmp_path / "4_shadow_defects.csv").set_index(["shadow_days", "group", "defect"])
    assert len(defects) == 4 * (15 + 2 + 1) and defects.loc[(0, "live", "all"), "let_through_rate"] == 1
    assert defects.loc[(14, "all", "all"), "vs_none_gain"] == pytest.approx(defects.loc[(0, "all", "all"), "let_through_rate"] - defects.loc[(14, "all", "all"), "let_through_rate"], abs=2e-6)

    runs = book.client.search_runs([book.experiment_id], max_results=1000)
    kinds = pd.Series([(r.data.tags["kind"], r.data.tags["test"]) for r in runs]).value_counts()
    assert kinds[("trial", "warm-up")] == 2 and kinds[("trial", "1-alert")] == 6 * 2 and kinds[("trial", "2-shadow")] == 4
    # 'must be better' with the chosen shadow and no margin is the shadow trial again, so it is not stored twice
    assert (made["thresholds"]["shadow_days"]["chosen"], made["thresholds"]["minimum_margin_percent"]["chosen"]) == (14, 0) and kinds[("trial", "4-gate")] == 2
    assert sum(n for (kind, _), n in kinds.items() if kind == "decision") == 6
    keys = [r.data.tags["trial_key"] for r in runs if r.data.tags["kind"] == "trial"]
    assert len(keys) == len(set(keys))
    replayed = next(r for r in runs if r.data.tags["test"] == "1-alert" and r.data.tags["kind"] == "trial")
    names = {a.path for a in book.client.list_artifacts(replayed.info.run_id)}
    assert {"daily.csv", "events.json", "source_runs.json", "threshold_settings.yaml", "threshold_protocol.md"} <= names
    cadence = book.client.get_experiment_by_name("toy-3-cadence").experiment_id
    assert {s["cadence_trial"] for s in book.sources.values()} <= {r.info.run_id for r in book.client.search_runs([cadence])}

    monkeypatch.setattr(study, "fit_trial", lambda job: pytest.fail("a finished trial was fitted again"))
    book.sources = {}
    assert thresholds.run_study(workers, book, cfg, rules, frame) == made
    assert {p.name: p.read_bytes() for p in tmp_path.glob("4_*")} == files
    assert len(book.client.search_runs([book.experiment_id], max_results=1000)) == len(runs)


def test_a_missing_cadence_trial_stops_the_study_before_any_fit(finished_cadence, monkeypatch):
    workers, book, cfg, rules, frame = finished_cadence
    monkeypatch.setattr(study, "fit_trial", lambda job: pytest.fail("nothing may be fitted"))
    cadence = book.client.get_experiment_by_name("toy-3-cadence").experiment_id
    lost = next(r for r in book.client.search_runs([cadence]) if r.data.params.get("model") == "lasso")
    book.client.delete_run(lost.info.run_id)
    with pytest.raises(SystemExit, match="no finished 90-day trial .* for: lasso"):
        thresholds.run_study(workers, book, cfg, rules, frame)


def test_locked_rules_match_the_study_they_build_on():
    assert RULES["bootstrap"] == CFG["bootstrap"] and RULES["period"] == CFG["score"]
    assert len(pd.date_range(RULES["warm_up"]["start"], RULES["warm_up"]["end"])) == max(RULES["calibration"]["sensitivity"])
    assert thresholds.OLD_LEVEL in RULES["alert"]["levels"] and tuple(RULES["gate"]["options"]) == thresholds.policy.GATES
