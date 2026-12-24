#!/usr/bin/env python3
"""Check that every number in the study settings has an entry in configs/public/decisions.yaml.

    .venv/bin/python tools/check_decisions.py            # every value is listed, and every basis that is claimed exists
    .venv/bin/python tools/check_decisions.py --strict   # also fails while any basis is still open

One entry per number, or per list of numbers, named by its place in the file (bootstrap.block_days):
    {basis: comparison | paper | consequence | no effect | open, source, note}
- comparison, no effect: source is the file with the results, from the root of the repository. A comparison also has
  `if_changed`: one sentence that says how much the result moves when the value is changed.
- paper: source is {work, locator}, where the locator is the page or section that holds the conclusion.
- consequence: source names what it follows from, and the note gives the calculation. Two kinds are checked here instead:
  - a copy: `copy_of: "<file>: <path>"` names the entry it repeats. The value must equal that one, or be a part of that list.
    The basis is then the one of the original, which must not be a copy itself.
  - a list of values to choose from: `source: {file, at}` says where the chosen value is written. It must stand inside the
    list (rule K of docs/giao-thuc-can-cu-bo-sung.md, see `place`).
- open: nothing supports the value yet. The note may say which comparison is planned; a plan is not a basis.
Constants that decide something but stand in the code are listed under `code:`, each with the file and the symbol that holds
it. The check fails when the file no longer defines that symbol; it cannot find constants that nobody listed.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "configs/public/decisions.yaml"
CONFIGS = ("thesis_study.yaml", "threshold_study.yaml", "basis_study.yaml", "policy_study.yaml", "extra_basis_study.yaml", "ops_zenodo_prod2019.yaml")
# Of this file the new policies take only the `monitoring` block, with their own window and upper_misses in the place of the
# ones given there (resolve and write_config in tools/run_policy_study.py). The rest belongs to the sealed run of 2019.
PARTS = {"ops_zenodo_prod2019.yaml": ("monitoring.psi_window_days", "monitoring.psi_bins", "monitoring.psi_reference_days", "monitoring.psi_every_days", "monitoring.rules.score_ratio_warning",
                                      "monitoring.rules.coverage_drop", "monitoring.rules.psi_warning", "monitoring.rules.psi_critical", "monitoring.rules.lower_misses")}
CODE = "code"  # the section of the registry for constants that are in no settings file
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


def symbols(path: Path) -> set[str]:
    """Names of the constants, functions and classes that a Python file defines at its top level."""
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            names |= {t.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target]) if isinstance(t, ast.Name)}
    return names


def place(chosen, options: list, none: str = "first", smallest=None) -> str:
    """Where the chosen value stands in the list it was chosen from: "inside", "end", "next to none" or "cannot go further".

    Only "end" fails rule K. None, "none" and 0 all mean "without it"; `none` says at which side of the numbers that lies (no
    retraining is the longest cadence, no shadow the shortest one). `smallest` is a value that nothing can be below."""
    without = lambda x: x is None or x in ("none", 0)  # noqa: E731
    ladder = [x for x in options if not without(x)]
    ladder = sorted(ladder) if all(map(is_number, ladder)) else ladder
    if without(chosen):
        return "cannot go further"
    if chosen not in ladder:
        raise ValueError(f"{chosen} is not one of {options}")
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
    if file == CODE:
        return []  # a constant in the code has no value here
    there = values.get(file, {}).get(path)
    part = isinstance(there, list) and (all(x in there for x in value) if isinstance(value, list) else value in there)
    return [] if value == there or part else [f"{where} = {value} is not the value of {copy_of}, {there}"]


def list_problems(where: str, value, entry: dict, root: Path) -> list[str]:
    source = entry["source"]
    try:
        chosen = dig(load(root / source["file"]), source["at"])
        stands = place(chosen, value, entry.get("none", "first"), entry.get("smallest"))
    except (OSError, KeyError, IndexError, TypeError, ValueError) as problem:
        return [f"{where}: the value chosen from this list cannot be found: {problem!r}"]
    return [f"{where}: {chosen} was chosen, at the end of the list {value}"] if stands == "end" else []


def basis_problems(where: str, entry: dict, strict: bool, root: Path) -> list[str]:
    basis, source = entry.get("basis"), entry.get("source")
    if basis not in BASES:
        return [f"{where} has the unknown basis {basis!r}"]
    if basis in ("comparison", "no effect") and not (isinstance(source, str) and source and (root / source).is_file()):
        return [f"{where} rests on a file that does not exist: {source}"]
    if basis == "comparison" and not str(entry.get("if_changed") or "").strip():
        return [f"{where} does not say how much the result moves (if_changed)"]
    if basis == "paper" and not (isinstance(source, dict) and all(str(source.get(k) or "").strip() for k in ("work", "locator"))):
        return [f"{where} rests on a paper without work and locator"]
    if basis == "consequence" and not (source and entry.get("note")):
        return [f"{where} follows from something that is not named, or gives no calculation"]
    return [f"{where} is still open"] if strict and basis == "open" else []


def problems(configs: dict[str, dict], registry: dict[str, dict], strict: bool = False, root: Path = ROOT) -> list[str]:
    """What is wrong, one line each. configs: file name -> settings. registry: file name -> path -> entry."""
    out = [f"{name}: not one of the checked files" for name in registry if name not in configs and name != CODE]
    every = {name: numbers(settings) for name, settings in configs.items()}
    for name, values in every.items():
        entries = registry.get(name) or {}
        out += [f"{name}: {p} = {values[p]} has no entry" for p in values if p not in entries]
        out += [f"{name}: {p} has an entry but no value" for p in entries if p not in values]
        for path, entry in entries.items():
            where, entry = f"{name}: {path}", entry or {}
            if entry.get("basis") == "consequence" and path in values and entry.get("copy_of"):
                out += copy_problems(where, values[path], entry["copy_of"], every, registry)
            elif entry.get("basis") == "consequence" and path in values and isinstance(values[path], list) and isinstance(entry.get("source"), dict):
                out += list_problems(where, values[path], entry, root)
            else:
                out += basis_problems(where, entry, strict, root)
    for name, entry in (registry.get(CODE) or {}).items():
        where, file, symbol = f"{CODE}: {name}", (entry or {}).get("file"), (entry or {}).get("symbol")
        if not file or not (root / file).is_file() or symbol not in symbols(root / file):
            out.append(f"{where}: {file} does not define {symbol}")
        out += basis_problems(where, entry or {}, strict, root)
    return out


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def settings(name: str) -> dict:
    """The settings of one file, without the numbers that only the sealed run of 2019 used."""
    doc = load(REGISTRY.parent / name)
    return {path: dig(doc, path) for path in PARTS[name]} if name in PARTS else doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--strict", action="store_true", help="also fail on any value whose basis is open")
    args = ap.parse_args(argv)
    registry = load(REGISTRY)
    found = problems({name: settings(name) for name in CONFIGS}, registry, args.strict)
    entries = [e for part in registry.values() for e in part.values()]
    print("\n".join(found) if found else "Every value has an entry.", file=sys.stderr if found else sys.stdout)
    print(f"{len(entries)} entries: " + ", ".join(f"{b} {n}" for b in BASES if (n := sum((e or {}).get("basis") == b for e in entries))))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
