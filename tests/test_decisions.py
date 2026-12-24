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


def with_entry(**entry):
    registry = copy.deepcopy(LISTED)
    registry["a.yaml"]["seed"] = entry
    return registry


def test_the_real_registry_is_complete():
    configs = {name: decisions.settings(name) for name in decisions.CONFIGS}
    assert decisions.problems(configs, decisions.load(decisions.REGISTRY)) == []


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
    ({"basis": "comparison", "source": "gone.csv", "if_changed": "By 2%."}, {"basis": "comparison", "source": "made.csv", "if_changed": "By 2%."}, "does not exist"),
    ({"basis": "comparison", "source": "made.csv"}, {"basis": "comparison", "source": "made.csv", "if_changed": "By 2%."}, "if_changed"),
    ({"basis": "comparison", "source": "made.csv", "if_changed": " "}, {"basis": "comparison", "source": "made.csv", "if_changed": "Not at all."}, "if_changed"),
    ({"basis": "no effect", "source": None}, {"basis": "no effect", "source": "made.csv"}, "does not exist"),
    ({"basis": "paper", "source": {"work": "W (2020)"}}, {"basis": "paper", "source": {"work": "W (2020)", "locator": "p. 3"}}, "locator"),
    ({"basis": "paper", "source": "W (2020)"}, {"basis": "paper", "source": {"work": "W (2020)", "locator": "section 2"}}, "locator"),
    ({"basis": "consequence", "source": "windows"}, {"basis": "consequence", "source": "windows", "note": "sum"}, "calculation"),
    ({"basis": "habit"}, OPEN, "unknown basis"),
])
def test_a_claimed_basis_must_exist(tmp_path, bad, good, words):
    (tmp_path / "made.csv").write_text("x")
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
    assert "cannot be found" in find([7, 28], 30)[0]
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
    assert read == set(decisions.PARTS[name]) == set(decisions.load(decisions.REGISTRY)[name])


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
