#!/usr/bin/env python3
"""Check that every number in the study settings has an entry in configs/public/decisions.yaml.

    .venv/bin/python tools/check_decisions.py            # every value is listed, and every basis that is claimed exists
    .venv/bin/python tools/check_decisions.py --strict   # also fails while any basis is still open

One entry per number, or per list of numbers, named by its place in the file (bootstrap.block_days):
    {basis: comparison | paper | consequence | no effect | open, source, note}
- comparison, no effect: source is the file with the results, from the root of the repository.
- paper: source is {work, locator}, where the locator is the page or section that holds the conclusion.
- consequence: source names what it follows from, and the note gives the calculation.
- open: nothing supports the value yet. The note may say which comparison is planned; a plan is not a basis.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "configs/public/decisions.yaml"
CONFIGS = ("thesis_study.yaml", "threshold_study.yaml", "basis_study.yaml")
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


def problems(configs: dict[str, dict], registry: dict[str, dict], strict: bool = False, root: Path = ROOT) -> list[str]:
    """What is wrong, one line each. configs: file name -> settings. registry: file name -> path -> entry."""
    out = [f"{name}: not one of the checked files" for name in registry if name not in configs]
    for name, settings in configs.items():
        values, entries = numbers(settings), registry.get(name) or {}
        out += [f"{name}: {p} = {values[p]} has no entry" for p in values if p not in entries]
        out += [f"{name}: {p} has an entry but no value" for p in entries if p not in values]
        for path, entry in entries.items():
            where = f"{name}: {path}"
            basis, source = (entry or {}).get("basis"), (entry or {}).get("source")
            if basis not in BASES:
                out.append(f"{where} has the unknown basis {basis!r}")
            elif basis in ("comparison", "no effect") and not (isinstance(source, str) and source and (root / source).is_file()):
                out.append(f"{where} rests on a file that does not exist: {source}")
            elif basis == "paper" and not (isinstance(source, dict) and all(str(source.get(k) or "").strip() for k in ("work", "locator"))):
                out.append(f"{where} rests on a paper without work and locator")
            elif basis == "consequence" and not (source and entry.get("note")):
                out.append(f"{where} follows from something that is not named, or gives no calculation")
            elif strict and basis == "open":
                out.append(f"{where} is still open")
    return out


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--strict", action="store_true", help="also fail on any value whose basis is open")
    args = ap.parse_args(argv)
    registry = load(REGISTRY)
    found = problems({name: load(REGISTRY.parent / name) for name in CONFIGS}, registry, args.strict)
    entries = [e for part in registry.values() for e in part.values()]
    print("\n".join(found) if found else "Every value has an entry.", file=sys.stderr if found else sys.stdout)
    print(f"{len(entries)} entries: " + ", ".join(f"{b} {n}" for b in BASES if (n := sum((e or {}).get("basis") == b for e in entries))))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
