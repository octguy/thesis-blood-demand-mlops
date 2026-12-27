#!/usr/bin/env python3
"""Check that every number in the study settings has an entry in configs/public/decisions.yaml.

    .venv/bin/python tools/check_decisions.py            # every value is listed, and every basis that is claimed exists
    .venv/bin/python tools/check_decisions.py --strict   # also fails while any basis is still open

One entry per number, or per list of numbers, named by its place in the file (bootstrap.block_days):
    {basis: comparison | paper | consequence | no effect | open, source, note}
- comparison, no effect: source is {file, row}, or a list of them: the table with the results, from the root of the repository,
  and the cells {column: content} of the row of that value, so not of another option (see `row_values`). `value` repeats the number that was compared, so that changing
  the number fails until it is compared again. When basis_study.yaml compares the value under a name, the table of that name
  must be among the sources. A row of an extra_*.csv table also names the value it compares (see `extra_names`).
  A comparison also has `if_changed`: one sentence that says how much the result moves. "no effect" may rest on a test
  instead, source {test: "<file>::<function>"}, which shows that the forecasts are the same with other values.
- paper: source is {work, locator}, where the locator is the page or section that holds the conclusion.
- consequence: source names what it follows from, and the note gives the calculation. Three kinds are checked here instead:
  - a copy: `copy_of: "<file>: <path>"` names the entry it repeats. The value must equal that one, or be a part of that list.
    The basis is then the one of the original, which must not be a copy itself.
  - a list of values to choose from: `source: {file, at}`, or a list of them when several models choose from it, says where
    the chosen value is written. It must stand inside the list (rule K of docs/giao-thuc-can-cu-bo-sung.md, see `place`), or `settled` says why no further value is needed.
  - a value that was chosen elsewhere: `source: {file, at}` of a number says where. It must be the same number.
`compared: {file, row}` names a result about a value whose basis is another one; the row must exist.
- open: nothing supports the value yet. The note may say which comparison is planned; a plan is not a basis.
Constants that decide something but stand in the code are listed under `code:`, each with the file and the symbol that holds
it, and its number as `value` when it is one. The check fails when the file no longer defines that symbol with that number; it
cannot find constants that nobody listed.
Numbers that only a sealed configuration still holds stand under `sealed:`, named "<file>: <path>", with `value`, `result` (one
sentence: what came out when it was compared) and `source` {file, row}. The number must still be the one in that file, and no
checked file may hold it under the same name. They are counted by themselves and are never open.
A list whose numbers rest on different evidence has `parts`: one entry for each group of `values`, which together are the list.
"""

from __future__ import annotations

import argparse
import ast
import csv
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "configs/public/decisions.yaml"
CONFIGS = ("thesis_study.yaml", "threshold_study.yaml", "basis_study.yaml", "policy_study.yaml", "extra_basis_study.yaml", "forecast_page.yaml", "ops_zenodo_prod2019.yaml")
EXTRA_NAMES = {"fill_from_days_before": "missing_day_fill", "missing_day.options": "missing_day_fill", "schedule_start.offset_days": "schedule_start", "features.lags": "lag_1", "missing_day.median_of": "missing_day_median_of", "missing_day.score_days": "missing_day_score_days", "equal weights of the three quantiles": "quantile_weights"}
SEALED = "sealed"  # the section of the registry for values that only a finished run used
CODE = "code"  # the section of the registry for constants that are in no settings file
ROW_KEYS = ("option", "defect", "draws", "seed", "cadence_days", "candidate")  # the column that says what a row of a result table is about
SEEDS = (("thesis_study.yaml", "bootstrap.seed"), ("basis_study.yaml", "statistics.seeds"))  # other tables also have a column with seeds
NO_ROW = {"alert.start_from": "4_alert.csv"}  # 4_alert.csv was made with this shadow length and has no column for it
BASES = ("comparison", "paper", "consequence", "no effect", "open")


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def numbers(value, path: str = "") -> dict:
    """Path -> value for every number and every list that holds numbers, also lists of lists. A list is one value."""
    if isinstance(value, dict):
        return {k: v for name, inner in value.items() for k, v in numbers(inner, f"{path}.{name}" if path else str(name)).items()}
    if is_number(value):
        return {path: value}
    if isinstance(value, list):
        if any(isinstance(x, dict) for x in value):
            return {k: v for i, x in enumerate(value) for k, v in numbers(x, f"{path}[{i}]").items()}
        if any(is_number(x) or (isinstance(x, list) and numbers(x, path)) for x in value):
            return {path: value}
    return {}


def symbols(path: Path) -> dict[str, set]:
    """Name -> the numbers written in it, for the constants, functions and classes that a Python file defines at its top level."""
    found = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        names = [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [t.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target]) if isinstance(t, ast.Name)] if isinstance(node, (ast.Assign, ast.AnnAssign)) else []
        found |= {name: {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and is_number(n.value)} for name in names}
    return found


def place(chosen, options: list, none: str = "first", smallest=None) -> str:
    """Where the chosen value stands in the list it was chosen from: "inside", "end", "next to none" or "cannot go further".

    Only "end" fails rule K. None, "none" and 0 all mean "without it"; `none` says at which side of the numbers that lies (no
    retraining is the longest cadence, no shadow the shortest one). `smallest` is a value that nothing can be below."""
    without = lambda x: x is None or x in ("none", 0)  # noqa: E731
    if chosen not in options and not (without(chosen) and any(map(without, options))):
        raise ValueError(f"{chosen} is not one of {options}")
    ladder = [x for x in options if not without(x)]
    ladder = sorted(ladder) if all(map(is_number, ladder)) else ladder
    if without(chosen):
        return "cannot go further"
    at, beside = ladder.index(chosen), len(ladder) < len(options)
    lowest, highest = at == 0, at == len(ladder) - 1
    if (lowest and chosen != smallest and not (beside and none == "first")) or (highest and not (beside and none == "last")):
        return "end"
    return "inside" if not (lowest or highest) else "cannot go further" if lowest and chosen == smallest else "next to none"


def dig(doc, path: str):
    for name in path.split("."):
        doc = doc[int(name) if isinstance(doc, list) else name]
    return doc


def copy_problems(where: str, value, copy_of: str, values: dict, registry: dict) -> list[str]:
    file, _, path = copy_of.partition(": ")
    original = (registry.get(file) or {}).get(path)
    if not original or original.get("copy_of"):
        return [f"{where} copies {copy_of}, which {'is a copy itself' if original else 'has no entry'}"]
    there = original.get("value") if file == CODE else values.get(file, {}).get(path)
    part = isinstance(there, list) and (all(x in there for x in value) if isinstance(value, list) else value in there)
    return [] if value == there or part else [f"{where} = {value} is not the value of {copy_of}, {there}"]


def list_problems(where: str, value, entry: dict, root: Path) -> list[str]:
    return [x for source in result_files(entry) for x in place_problems(where, value, entry, source, root)]


def place_problems(where: str, value, entry: dict, source: dict, root: Path) -> list[str]:
    try:
        chosen = dig(load(root / source["file"]), source["at"])
        stands = place(chosen, value, entry.get("none", "first"), entry.get("smallest"))
    except (OSError, KeyError, IndexError, TypeError, ValueError) as problem:
        return [f"{where}: the value chosen from this list cannot be found: {problem!r}"]
    return [f"{where}: {chosen} was chosen, at the end of the list {value}"] if stands == "end" and not entry.get("settled") else []


def chosen_problems(where: str, value, entry: dict, root: Path) -> list[str]:
    source = entry["source"]
    try:
        there = dig(load(root / source["file"]), source["at"])
    except (OSError, KeyError, IndexError, TypeError, ValueError) as problem:
        return [f"{where}: the value it was taken from cannot be found: {problem!r}"]
    return [] if value == there else [f"{where} = {value}, but {source['file']} chose {there}"]


def result_files(entry: dict) -> list[dict]:
    source = entry.get("source")
    return source if isinstance(source, list) else [source]


def result_problems(where: str, value, entry: dict, root: Path) -> list[str]:
    """Is the value the one that was compared, and does each table hold the row that is named?"""
    if value is not None and entry.get("value") != value:
        return [f"{where} = {value}, but the comparison was made with {entry.get('value')}"]
    if entry["basis"] == "no effect" and isinstance(entry.get("source"), dict) and "test" in entry["source"]:
        file, _, name = entry["source"]["test"].partition("::")
        return [] if name.startswith("test_") and (root / file).is_file() and name in symbols(root / file) else [f"{where} rests on a test that does not exist: {entry['source']['test']}"]
    return missing_rows(where, entry, root) or row_problems(where, entry)


def missing_rows(where: str, entry: dict, root: Path) -> list[str]:
    out = []
    for source in result_files(entry):
        if not isinstance(source, dict) or not (root / str(source.get("file"))).is_file() or not source.get("row"):
            out.append(f"{where} rests on a file that does not exist, or names no row of it: {source}")
            continue
        with open(root / source["file"], encoding="utf-8", newline="") as f:
            if not any(all(same(line.get(column), cell) for column, cell in source["row"].items()) for line in csv.DictReader(f)):
                out.append(f"{where}: {source['file']} has no row with {source['row']}")
    return out


def sealed_problems(name: str, entry: dict, every: dict, root: Path) -> list[str]:
    file, _, path = name.partition(": ")
    where = f"{SEALED}: {name}"
    try:
        there = dig(load(root / "configs/public" / file), path)
    except (OSError, KeyError, IndexError, TypeError, ValueError):
        return [f"{where} is not in that file"]
    if path in every.get(file, {}):
        return [f"{where} is still a setting of a checked file"]
    if entry.get("value") != there:
        return [f"{where} = {there}, but {entry.get('value')} was compared"]
    if not str(entry.get("result") or "").strip():
        return [f"{where} does not say what came out"]
    named = {s["row"].get("value") for s in result_files(entry) if isinstance(s, dict) and s.get("row")}
    if path.startswith("monitoring.rules.") and (other := named - extra_names(path)):
        return [f"{where}: the rows named compare {', '.join(sorted(map(str, other)))}"]
    return missing_rows(where, entry, root)


def extra_names(path: str) -> set[str]:
    """What the extra basis study calls the value at this place of the settings."""
    parts = path.split(".")
    if parts[0] == "models":  # models.<model>.base.params.<parameter> and models.<model>.grid.<parameter>
        return {f"{parts[1]}_{parts[-1]}{year}" for year in ("", "_2017", "_2018")}
    if path.startswith("monitoring.rules."):
        return {f"alert_{parts[-1]}"}
    return {EXTRA_NAMES.get(path)}


def row_values(path: str, value, row: dict) -> list:
    """The values that a row of a result table is about."""
    if str(row.get("value")).startswith("alert_"):  # one level against doing without: it stands in the entry, not in the table
        return [load(ROOT / "reports/thesis_study/basis/extra_verdicts.yaml")["values"][row["value"]]["current"]]
    key = next((k for k in ROW_KEYS if k in row), None)
    cell = row.get(key)
    if key == "candidate":  # a group of columns, such as dev_lag_7 and dev_lag_14
        return [int(n) for column in load(REGISTRY.parent / "thesis_study.yaml")["predictors"]["candidates"][cell] for n in re.findall(r"\d+$", column)]
    if cell == "base":  # all the settings of step 1 of one model
        return [value] if path.startswith(f"models.{row.get('model')}.base.") else []
    if path == "quantiles":  # compared as the share between the outer two
        return value if same(str(round(100 * (value[-1] - value[0]), 6)), cell) else []
    if not isinstance(cell, str):
        return [cell]
    if "=" in cell:  # settings: only the one of this name counts
        return [yaml.safe_load(v) for k, v in (part.split("=") for part in cell.split(", ")) if k == path.split(".")[-1]]
    found = yaml.safe_load(cell.removeprefix("shift ").removesuffix("%"))
    return found if isinstance(found, list) else [found]


def row_problems(where: str, entry: dict) -> list[str]:
    """Are the rows those of the value? A list needs a row for each of its numbers. The lists of step 2 need one for the chosen
    number at their end: the others were compared in 2_model_trials.csv."""
    path, value, sources = where.partition(": ")[2].split(" [")[0], entry.get("value"), result_files(entry)
    if path in NO_ROW:
        return [] if any(Path(s["file"]).name == NO_ROW[path] for s in sources) else [f"{where} does not rest on {NO_ROW[path]}, which was made with it"]
    if other := [s["row"].get("value") for s in sources if Path(s["file"]).name.startswith("extra_") and s["row"].get("value") not in extra_names(path)]:
        return [f"{where}: the rows named compare {', '.join(map(str, other))}"]
    if value is None:  # a choice in the code that is no number
        return []
    about = [x for s in sources for x in row_values(path, value, s["row"])]
    found = [any(same(str(x), a) for a in about) for x in (value if isinstance(value, list) else [value])]
    return [] if (any if ".grid." in path else all)(found) else [f"{where}: the rows named are about {about}, not about {value}"]


def same(text: str | None, cell) -> bool:
    try:
        return float(text) == float(cell)
    except (TypeError, ValueError):
        return text == str(cell)


def link_problems(registry: dict) -> list[str]:
    """A value that basis_study.yaml compares under a name must rest on the table of that name, and a seed on that of the seeds."""
    out = [f"{file}: {path} does not rest on seeds.csv alone" for file, path in SEEDS if (entry := (registry.get(file) or {}).get(path) or {}).get("basis") == "comparison" and any(not isinstance(s, dict) or Path(str(s.get("file"))).name != "seeds.csv" for s in result_files(entry))]
    for path, entry in (registry.get("basis_study.yaml") or {}).items():
        if path.endswith(".current") and (entry or {}).get("copy_of"):
            file, _, there = entry["copy_of"].partition(": ")
            original, name = (registry.get(file) or {}).get(there) or {}, path.split(".")[-2]
            parts = [p for p in original.get("parts", [original]) if p.get("basis") in ("comparison", "no effect")]
            if parts and not any(Path(str(s.get("file"))).stem == name for p in parts for s in result_files(p) if isinstance(s, dict)):
                out.append(f"{file}: {there} does not rest on the table {name}, which compares it")
    return out


def basis_problems(where: str, entry: dict, strict: bool, root: Path, value=None) -> list[str]:
    basis, source = entry.get("basis"), entry.get("source")
    if basis not in BASES:
        return [f"{where} has the unknown basis {basis!r}"]
    if basis in ("comparison", "no effect") and (wrong := result_problems(where, value, entry, root)):
        return wrong
    if basis == "comparison" and not str(entry.get("if_changed") or "").strip():
        return [f"{where} does not say how much the result moves (if_changed)"]
    if basis == "paper" and not (isinstance(source, dict) and all(str(source.get(k) or "").strip() for k in ("work", "locator"))):
        return [f"{where} rests on a paper without work and locator"]
    if basis == "consequence" and not (source and entry.get("note")):
        return [f"{where} follows from something that is not named, or gives no calculation"]
    return [f"{where} is still open"] if strict and basis == "open" else []


def problems(configs: dict[str, dict], registry: dict[str, dict], strict: bool = False, root: Path = ROOT) -> list[str]:
    """What is wrong, one line each. configs: file name -> settings. registry: file name -> path -> entry."""
    out = [f"{name}: not one of the checked files" for name in registry if name not in configs and name not in (CODE, SEALED)]
    every = {name: numbers(settings) for name, settings in configs.items()}
    for name, values in every.items():
        entries = registry.get(name) or {}
        out += [f"{name}: {p} = {values[p]} has no entry" for p in values if p not in entries]
        out += [f"{name}: {p} has an entry but no value" for p in entries if p not in values]
        for path, entry in entries.items():
            where, entry = f"{name}: {path}", entry or {}
            if path in values and "parts" in entry:
                parts = entry["parts"]
                if sorted(x for p in parts for x in p["values"]) != sorted(values[path]):
                    out.append(f"{where} = {values[path]} is not made of its parts {[p['values'] for p in parts]}")
                out += [x for p in parts for x in basis_problems(f"{where} {p['values']}", {**p, "value": p["values"]}, strict, root, p["values"])]
                continue
            if entry.get("basis") == "consequence" and path in values and entry.get("copy_of"):
                out += copy_problems(where, values[path], entry["copy_of"], every, registry)
            elif entry.get("basis") == "consequence" and path in values and isinstance(values[path], list) and all(isinstance(s, dict) for s in result_files(entry)):
                out += list_problems(where, values[path], entry, root)
            elif entry.get("basis") == "consequence" and path in values and isinstance(entry.get("source"), dict) and "at" in entry["source"]:
                out += chosen_problems(where, values[path], entry, root)
            else:
                out += basis_problems(where, entry, strict, root, values.get(path))
            if "compared" in entry:
                out += missing_rows(where, {"source": entry["compared"]}, root)
    out += link_problems(registry)
    out += [x for name, entry in (registry.get(SEALED) or {}).items() for x in sealed_problems(name, entry or {}, every, root)]
    for name, entry in (registry.get(CODE) or {}).items():
        where, file, symbol = f"{CODE}: {name}", (entry or {}).get("file"), (entry or {}).get("symbol")
        defined = symbols(root / file) if file and (root / file).is_file() else {}
        if symbol not in defined:
            out.append(f"{where}: {file} does not define {symbol}")
        elif "value" in entry and entry["value"] not in defined[symbol]:
            out.append(f"{where}: {symbol} no longer holds {entry['value']}")
        out += basis_problems(where, entry or {}, strict, root)
    return out


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def settings(name: str) -> dict:
    return load(REGISTRY.parent / name)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--strict", action="store_true", help="also fail on any value whose basis is open")
    args = ap.parse_args(argv)
    registry = load(REGISTRY)
    found = problems({name: settings(name) for name in CONFIGS}, registry, args.strict)
    entries = [e for name, part in registry.items() if name != SEALED for whole in part.values() for e in (whole or {}).get("parts", [whole])]
    print("\n".join(found) if found else "Every value has an entry.", file=sys.stderr if found else sys.stdout)
    print(f"{len(entries)} entries: " + ", ".join(f"{b} {n}" for b in BASES if (n := sum((e or {}).get("basis") == b for e in entries))) + (f"; sealed {len(registry[SEALED])}" if registry.get(SEALED) else ""))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
