"""Every number in the study settings must be listed with its basis."""

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_decisions as decisions  # noqa: E402

SETTINGS = {"a.yaml": {"seed": 42, "on": True, "name": "level_90", "none": None, "dates": ["2017-01-01"], "windows": [7, 28], "mixed": ["none", 28], "groups": [[2], [2, 3]], "words": [["x"]], "deep": {"x": 0.5}, "rows": [{"k": 1}]}}
OPEN = {"basis": "open", "source": None, "note": ""}
LISTED = {"a.yaml": {p: OPEN for p in ("seed", "windows", "mixed", "groups", "deep.x", "rows[0].k")}}


MADE = {"basis": "comparison", "value": 42, "source": {"file": "made.csv", "row": {"option": 42, "role": "decision"}}, "if_changed": "By 2%."}


def with_entry(**entry):
    registry = copy.deepcopy(LISTED)
    registry["a.yaml"]["seed"] = entry
    return registry


def test_the_real_registry_is_complete():
    configs = {name: decisions.settings(name) for name in decisions.CONFIGS}
    assert decisions.problems(configs, decisions.load(decisions.REGISTRY)) == []


def real():
    return {name: decisions.settings(name) for name in decisions.CONFIGS}, decisions.load(decisions.REGISTRY)


def test_a_number_that_was_changed_after_the_comparison_is_found():
    configs, registry = real()
    configs["thesis_study.yaml"]["models"]["lasso"]["base"]["params"]["alpha"] = 999
    assert decisions.problems(configs, registry) == ["thesis_study.yaml: models.lasso.base.params.alpha = 999, but the comparison was made with 0.5"]
    configs, registry = real()
    configs["basis_study.yaml"]["statistics"]["confidence_percent"]["current"] = 37
    assert "basis_study.yaml: statistics.confidence_percent.current = 37 is not the value of code: confidence interval, 95" in decisions.problems(configs, registry)


def test_a_constant_that_was_changed_in_the_code_is_found(tmp_path):
    (tmp_path / "m.py").write_text("PERCENT = 37\ndef rule():\n    return 7\n")
    entry = lambda symbol, value: {**LISTED, "code": {"x": {"file": "m.py", "symbol": symbol, "value": value, **OPEN}}}  # noqa: E731
    assert decisions.problems(SETTINGS, entry("PERCENT", 95), root=tmp_path) == ["code: x: PERCENT no longer holds 95"]
    assert decisions.problems(SETTINGS, entry("PERCENT", 37), root=tmp_path) == decisions.problems(SETTINGS, entry("rule", 7), root=tmp_path) == []


@pytest.mark.parametrize("file", ["seeds.csv", "calibration_days.csv", "monitor_days.csv"])
def test_the_table_of_another_value_is_no_basis(file):
    configs, registry = real()
    source = registry["thesis_study.yaml"]["features.level_min_periods" if file != "seeds.csv" else "features.level_window"]["source"]
    source["file"] = f"reports/thesis_study/basis/{file}"  # the last two also have a row for 28 days
    assert any("does not rest on the table level_" in x for x in decisions.problems(configs, registry))


@pytest.mark.parametrize("file, path, source", [
    ("thesis_study.yaml", "features.level_window", {"file": "level_window.csv", "row": {"option": 28}}),
    ("thesis_study.yaml", "models.ridge.base.params.alpha", {"file": "stage_1_settings.csv", "row": {"option": "base", "model": "lasso"}}),
    ("thesis_study.yaml", "models.elasticnet.grid.alpha", {"file": "grid_edge_elasticnet.csv", "row": {"option": "alpha=10, l1_ratio=0.2"}}),
    ("thesis_study.yaml", "quantiles", {"file": "interval_percent.csv", "row": {"option": 90}}),
    ("basis_study.yaml", "grid_edges.xgboost.n_estimators", {"file": "grid_edge_xgboost.csv", "row": {"option": "n_estimators=600"}}),
])
def test_the_row_of_another_option_is_no_basis(file, path, source):
    configs, registry = real()
    registry[file][path]["source"] = {**source, "file": f"reports/thesis_study/basis/{source['file']}"}
    found = decisions.problems(configs, registry)
    assert len(found) == 1 and f"{file}: {path}: the rows named are about" in found[0]


def test_a_seed_rests_on_the_table_of_the_seeds():
    for file, path in decisions.SEEDS:
        configs, registry = real()
        registry[file][path]["source"] = [{"file": "reports/thesis_study/basis/draws.csv", "row": {"seed": k}} for k in [42, *range(1, 10)]]
        assert decisions.problems(configs, registry) == [f"{file}: {path} does not rest on seeds.csv alone"]


@pytest.mark.parametrize("file, path, row", [
    ("thesis_study.yaml", "models.hist_gbdt.base.params.min_samples_leaf", {"value": "lightgbm_min_child_samples"}),
    ("thesis_study.yaml", "models.xgboost.grid.max_leaves", {"value": "lightgbm_num_leaves", "option": "num_leaves=7"}),
    ("policy_study.yaml", "fill_from_days_before", {"value": "missing_day"}),
    ("ops_zenodo_prod2019.yaml", "monitoring.rules.psi_warning", {"value": "alert_psi_critical"}),
    ("code", "equal weights of the three quantiles", {"value": "schedule_start"}),
])
def test_a_row_about_another_value_of_the_extra_study_is_no_basis(tmp_path, file, path, row):
    """The rows exist in the table made here, so only the name of the value is wrong."""
    _, registry = real()
    entry = copy.deepcopy(registry[file][path])
    entry["source"]["row"] = {**entry["source"]["row"], **row}
    table = tmp_path / entry["source"]["file"]
    table.parent.mkdir(parents=True)
    table.write_text(",".join(entry["source"]["row"]) + "\n" + ",".join(f'"{x}"' for x in entry["source"]["row"].values()) + "\n")
    assert decisions.basis_problems(f"{file}: {path}", entry, False, tmp_path) == [f"{file}: {path}: the rows named compare {row['value']}"]


def test_the_level_of_an_alert_is_the_one_that_was_compared():
    configs, registry = real()
    configs["ops_zenodo_prod2019.yaml"]["monitoring.rules.lower_misses"] = registry["ops_zenodo_prod2019.yaml"]["monitoring.rules.lower_misses"]["value"] = 5
    assert decisions.problems(configs, registry) == ["ops_zenodo_prod2019.yaml: monitoring.rules.lower_misses: the rows named are about [6], not about 5"]


def test_no_effect_may_rest_on_a_test_that_exists(tmp_path):
    (tmp_path / "test_x.py").write_text("def test_same():\n    pass\ndef helper():\n    pass\n")
    find = lambda test, basis="no effect": decisions.problems(SETTINGS, with_entry(basis=basis, value=42, source={"test": test}, if_changed="No."), root=tmp_path)  # noqa: E731
    assert find("test_x.py::test_same") == []
    assert all(len(find(x)) == 1 for x in ("test_x.py::test_gone", "gone.py::test_same", "test_x.py", "test_x.py::helper")) and len(find("test_x.py::test_same", "comparison")) == 1


def test_a_list_that_several_models_choose_from_is_checked_for_each(tmp_path):
    (tmp_path / "made.yaml").write_text("a: 28\nb: 90\n")
    registry = {**LISTED, "a.yaml": {**LISTED["a.yaml"], "windows": {"basis": "consequence", "source": [{"file": "made.yaml", "at": x} for x in "ab"]}}}
    assert decisions.problems({"a.yaml": {**SETTINGS["a.yaml"], "windows": [7, 28, 90]}}, registry, root=tmp_path) == ["a.yaml: windows: 90 was chosen, at the end of the list [7, 28, 90]"]


def test_a_list_with_mixed_evidence_is_made_of_its_parts(tmp_path):
    (tmp_path / "made.csv").write_text("option\n7\n")
    known = {"values": [7], "basis": "comparison", "source": {"file": "made.csv", "row": {"option": 7}}, "if_changed": "By 2%."}
    find = lambda *parts, strict=False: decisions.problems(SETTINGS, {"a.yaml": {**LISTED["a.yaml"], "windows": {"parts": [*parts]}}}, strict, tmp_path)  # noqa: E731
    assert find(known, {"values": [28], **OPEN}) == []
    assert "is not made of its parts" in find(known)[0] and "a.yaml: windows [28] is still open" in find(known, {"values": [28], **OPEN}, strict=True)
    assert "has no row" in find({**known, "source": {"file": "made.csv", "row": {"option": 28}}}, {"values": [28], **OPEN})[0]


def test_numbers_and_lists_of_numbers_are_values_and_nothing_else_is():
    assert decisions.numbers(SETTINGS["a.yaml"]) == {"seed": 42, "windows": [7, 28], "mixed": ["none", 28], "groups": [[2], [2, 3]], "deep.x": 0.5, "rows[0].k": 1}
    assert decisions.problems(SETTINGS, LISTED) == []


def test_a_value_without_an_entry_and_an_entry_without_a_value():
    missing, extra = copy.deepcopy(LISTED), copy.deepcopy(LISTED)
    del missing["a.yaml"]["deep.x"]
    extra["a.yaml"]["gone"] = OPEN
    assert decisions.problems(SETTINGS, missing) == ["a.yaml: deep.x = 0.5 has no entry"]
    assert decisions.problems(SETTINGS, extra) == ["a.yaml: gone has an entry but no value"]
    assert decisions.problems(SETTINGS, {**LISTED, "b.yaml": {}}) == ["b.yaml: not one of the checked files"]


@pytest.mark.parametrize("bad, good, words", [
    ({**MADE, "source": {"file": "gone.csv", "row": {"option": 42}}}, MADE, "does not exist"),
    ({**MADE, "source": "made.csv"}, MADE, "names no row"),
    ({**MADE, "source": {"file": "made.csv", "row": {"option": 43}}}, MADE, "has no row"),
    ({**MADE, "source": [MADE["source"], {"file": "made.csv", "row": {"seed": 42}}]}, {**MADE, "source": [MADE["source"], {"file": "made.csv", "row": {"option": "7.0"}}]}, "has no row"),
    ({**MADE, "value": 41}, MADE, "was made with 41"),
    ({**MADE, "if_changed": " "}, MADE, "if_changed"),
    ({"basis": "no effect", "source": None, "value": 42}, {**MADE, "basis": "no effect"}, "does not exist"),
    ({"basis": "paper", "source": {"work": "W (2020)"}}, {"basis": "paper", "source": {"work": "W (2020)", "locator": "p. 3"}}, "locator"),
    ({"basis": "paper", "source": "W (2020)"}, {"basis": "paper", "source": {"work": "W (2020)", "locator": "section 2"}}, "locator"),
    ({"basis": "consequence", "source": "windows"}, {"basis": "consequence", "source": "windows", "note": "sum"}, "calculation"),
    ({"basis": "habit"}, OPEN, "unknown basis"),
])
def test_a_claimed_basis_must_exist(tmp_path, bad, good, words):
    (tmp_path / "made.csv").write_text("option,role\n7,reference\n42,decision\n")
    found = decisions.problems(SETTINGS, with_entry(**bad), root=tmp_path)
    assert len(found) == 1 and words in found[0]
    assert decisions.problems(SETTINGS, with_entry(**good), root=tmp_path) == []


@pytest.mark.parametrize("chosen, options, more, stands", [
    (30, [1, 7, 30, 90], {}, "inside"), (90, [1, 7, 30, 90], {}, "end"), (1, [1, 7, 30], {}, "end"), (1, [1, 7, 30], {"smallest": 1}, "cannot go further"),
    (90, [1, 3, 90, 0], {"none": "last"}, "next to none"), (1, [1, 3, 90, 0], {"none": "last"}, "end"), (8, ["none", 4, 8], {}, "end"), (4, ["none", 4, 8], {}, "next to none"),
    ("none", ["none", 4, 8], {}, "cannot go further"), (0, [0, 14], {}, "cannot go further"), (0.02, [0.05, 0.02], {}, "end"), (1, [0.03, 1, 0.3, 3], {}, "inside"), ([2, 3], [[2], [2, 3], [2, 3, 4]], {}, "inside"), ([7, 14], [[7], [7, 14]], {}, "end"),
])
def test_where_a_chosen_value_stands_in_its_list(chosen, options, more, stands):
    assert decisions.place(chosen, options, **more) == stands
    with pytest.raises(ValueError, match="not one of"):
        decisions.place(12345, options)


@pytest.mark.parametrize("chosen", [0, "none", None])
def test_doing_without_must_be_on_the_list_before_it_counts_as_the_end_of_it(chosen):
    with pytest.raises(ValueError, match="not one of"):
        decisions.place(chosen, [4, 5, 8])
    assert decisions.place(chosen, [0, 4, 5]) == "cannot go further"


def test_a_copy_must_have_the_value_of_an_original():
    settings = {**SETTINGS, "b.yaml": {"seed": 42, "part": 28, "some": [28], "other": 7}}
    registry = {**copy.deepcopy(LISTED), "b.yaml": {k: {"basis": "consequence", "copy_of": f"a.yaml: {v}"} for k, v in (("seed", "seed"), ("part", "windows"), ("some", "windows"), ("other", "windows"))}}
    assert decisions.problems(settings, registry) == []
    settings["b.yaml"] |= {"seed": 43, "some": [28, 29]}
    assert decisions.problems(settings, registry) == ["b.yaml: seed = 43 is not the value of a.yaml: seed, 42", "b.yaml: some = [28, 29] is not the value of a.yaml: windows, [7, 28]"]
    registry["b.yaml"] = {"seed": {"basis": "consequence", "copy_of": "a.yaml: gone"}, "part": OPEN, "some": OPEN, "other": {"basis": "consequence", "copy_of": "b.yaml: other"}}
    assert [x.split(", which ")[1] for x in decisions.problems(settings, registry)] == ["has no entry", "is a copy itself"]


def test_a_list_needs_a_chosen_value_that_is_not_at_its_end(tmp_path):
    entry = {"basis": "consequence", "source": {"file": "made.yaml", "at": "pool.m.k"}}
    registry = {**LISTED, "a.yaml": {**LISTED["a.yaml"], "windows": entry}}
    find = lambda value, chosen: ((tmp_path / "made.yaml").write_text(f"pool: {{m: {{k: {chosen}}}}}"), decisions.problems({"a.yaml": {**SETTINGS["a.yaml"], "windows": value}}, registry, root=tmp_path))[1]  # noqa: E731
    assert find([7, 28, 90], 28) == []
    assert find([7, 28], 28) == ["a.yaml: windows: 28 was chosen, at the end of the list [7, 28]"]
    entry["settled"] = "why"
    assert find([7, 28], 28) == [] and "cannot be found" in find([7, 28], 30)[0]
    (tmp_path / "made.yaml").unlink()
    assert "cannot be found" in decisions.problems(SETTINGS, registry, root=tmp_path)[0]


def test_the_new_policies_read_exactly_the_checked_numbers_of_the_old_configuration(tmp_path):
    """Change one number of the file at a time and see whether the configuration that a policy runs with changes."""
    import inspect

    import run_policy_study as tool

    name = "ops_zenodo_prod2019.yaml"
    assert inspect.getsource(tool.resolve).count('plan["other_alerts_from"])["monitoring"]') == 1  # nothing else of the file is taken
    old = decisions.load(decisions.REGISTRY.parent / name)
    fixed = {"features": {}, **dict.fromkeys(("source_rows", "quantiles", "holidays_file", "source", "target_series", "calibration_days", "calibration_gamma", "max_missing_days"), 1), "policies": {"C": "pool", "B": "scheduled"}, "specs": {"m": {"name": "m"}}, "starting_model": "m",
             "warm_up_days": 5, "start": "2018-01-01", "end": "2018-12-31", "alert_level": 3, "miss_window_days": 19, **dict.fromkeys(("cadence_days", "comparison_days", "recheck_days", "shadow_days", "margin_percent"), 2)}
    made = lambda doc: [tool.write_config(tmp_path / "x", p, {**fixed, "other_alerts": doc["monitoring"]}).read_text() for p in "BC"]  # noqa: E731
    before, read = made(old), set()
    for path in decisions.numbers(old):
        doc = copy.deepcopy(old)
        *parents, last = path.split(".")
        (decisions.dig(doc, ".".join(parents)) if parents else doc)[last] = 12345
        if made(doc) != before:
            read.add(path)
    assert read == set(decisions.PARTS[name]) == set(decisions.load(decisions.REGISTRY).get(name) or {})


def test_a_sealed_number_is_the_one_that_was_compared_and_is_read_by_nothing_new(tmp_path):
    (tmp_path / "configs/public").mkdir(parents=True)
    (tmp_path / "configs/public/old.yaml").write_text("rules: {limit: 6}\n")
    (tmp_path / "made.csv").write_text("value,role\nalert_limit,decision\n")
    entry = {"value": 6, "result": "It was dropped.", "source": {"file": "made.csv", "row": {"value": "alert_limit"}}}
    find = lambda name="old.yaml: rules.limit", settings=SETTINGS, listed=LISTED, **changed: decisions.problems(settings, {**listed, "sealed": {name: {**entry, **changed}}}, root=tmp_path)  # noqa: E731
    assert find() == []
    assert [x for x in decisions.problems(SETTINGS, {**LISTED, "sealed": {"old.yaml: rules.limit": entry}}, True, tmp_path) if "sealed" in x] == []  # never open
    assert find(value=5) == ["sealed: old.yaml: rules.limit = 6, but 5 was compared"]
    assert find(result=" ") == ["sealed: old.yaml: rules.limit does not say what came out"]
    assert len(find(source={"file": "made.csv", "row": {"value": "alert_other"}})) == len(find(source=None)) == 1
    assert find("old.yaml: rules.gone") == ["sealed: old.yaml: rules.gone is not in that file"]
    assert find(settings={**SETTINGS, "old.yaml": {"rules": {"limit": 6}}}, listed={**LISTED, "old.yaml": {"rules.limit": OPEN}}) == ["sealed: old.yaml: rules.limit is still read by the new policies"]


def test_a_constant_in_the_code_must_still_be_defined(tmp_path):
    (tmp_path / "m.py").write_text("LIMIT = 3\nTYPED: int = 4\ndef rule():\n    hidden = 1\n")
    entry = lambda **changed: {**LISTED, "code": {"x": {"file": "m.py", "symbol": "LIMIT", **OPEN, **changed}}}  # noqa: E731
    for symbol in ("LIMIT", "TYPED", "rule"):
        assert decisions.problems(SETTINGS, entry(symbol=symbol), root=tmp_path) == []
    for changed in ({"symbol": "hidden"}, {"symbol": "GONE"}, {"symbol": None}, {"file": "gone.py"}, {"file": None}):
        found = decisions.problems(SETTINGS, entry(**changed), root=tmp_path)
        assert len(found) == 1 and "does not define" in found[0]
    assert "code: x is still open" in decisions.problems(SETTINGS, entry(), True, tmp_path)
    assert "calculation" in decisions.problems(SETTINGS, entry(basis="consequence"), root=tmp_path)[0]


def test_the_constants_that_decide_are_listed():
    listed = {(e["file"].split("/")[-1], e["symbol"]) for e in decisions.load(decisions.REGISTRY)["code"].values()}
    assert listed >= {("policy.py", "ROUNDING"), ("run_thesis_study.py", "CONFIDENCE_PERCENT"), ("run_threshold_study.py", "TARGET_COVERAGE"), ("run_basis_study.py", "matching_level"), ("block_length.py", "estimated_block")}


def test_strict_mode_fails_on_open_values(monkeypatch, capsys, tmp_path):
    found = decisions.problems(SETTINGS, LISTED, strict=True)
    assert len(found) == 6 and all(x.endswith("is still open") for x in found)
    assert decisions.main([]) == 0 and "Every value has an entry." in capsys.readouterr().out
    monkeypatch.setattr(decisions, "problems", lambda *a, **k: ["x is still open"] if a[2] else [])
    assert decisions.main(["--strict"]) == 1 and decisions.main([]) == 0
