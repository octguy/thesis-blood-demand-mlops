"""Did a rerun give the published result? Compares tables (csv) and decisions (yaml, json) value by value.

    python tools/compare_results.py PUBLISHED RERUN            # two files, or two folders: the files that both have

Numbers may differ by --relative (default 1e-6) because processors round differently; every other value must be the same. Columns that
name a run and not a result (ids, commits, paths, times) are left out. Ends with 1 when something differs."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import pandas as pd
import yaml

OF_THE_RUN = re.compile(r"(^|_)(run_id|runs?|commit|uri|path|folder|seconds|started_at|finished_at|created_at|recorded_at|machine|code_sha256|settings_sha256|study_code_sha256|sources?_runs?|trace_id|git_head)$|run_id|fit_seconds|mlflow")


def number(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def flat(x, at="") -> dict:
    if isinstance(x, dict):
        return {k: v for name, inner in x.items() if not OF_THE_RUN.search(str(name)) for k, v in flat(inner, f"{at}.{name}").items()}
    if isinstance(x, list):
        return {k: v for i, inner in enumerate(x) for k, v in flat(inner, f"{at}[{i}]").items()}
    return {at: x}


def values(path: Path) -> dict:
    if path.suffix == ".csv":
        t = pd.read_csv(path, dtype=str, keep_default_na=False)
        return {"columns": " ".join(c for c in t if not OF_THE_RUN.search(c)), "rows": len(t)} | {f"row {i + 2}, {c}": v for c in t if not OF_THE_RUN.search(c) for i, v in enumerate(t[c])}
    return flat(json.loads(path.read_text()) if path.suffix == ".json" else yaml.safe_load(path.read_text()))


def compare(old: Path, new: Path, relative: float) -> tuple[int, float, list]:
    """(values compared, largest relative difference of a number, what differs)"""
    a, b, worst, wrong = values(old), values(new), 0.0, []
    for k in [*a, *(k for k in b if k not in a)]:
        if k not in a or k not in b:
            wrong.append((k, a.get(k, "missing"), b.get(k, "missing")))
            continue
        x, y = number(a[k]), number(b[k])
        if x is None or y is None or math.isnan(x) or math.isnan(y):
            if str(a[k]) != str(b[k]):
                wrong.append((k, a[k], b[k]))
            continue
        gap = abs(x - y) / max(abs(x), abs(y), 1e-3)  # below a thousandth the difference itself counts
        worst = max(worst, gap)
        if gap > relative:
            wrong.append((k, a[k], b[k]))
    return len(a), worst, wrong


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("published", type=Path)
    ap.add_argument("rerun", type=Path)
    ap.add_argument("--relative", type=float, default=1e-6)
    ap.add_argument("--show", type=int, default=3, help="differences to print for each file")
    a = ap.parse_args()
    pairs = [(a.published, a.rerun)] if a.published.is_file() else [(a.published / p.relative_to(a.rerun), p) for p in sorted(a.rerun.rglob("*")) if p.suffix in (".csv", ".yaml", ".json") and (a.published / p.relative_to(a.rerun)).is_file()]
    if not pairs:
        sys.exit("No file is in both places")
    bad = 0
    for old, new in pairs:
        n, worst, wrong = compare(old, new, a.relative)
        bad += bool(wrong)
        print(f"{'DIFFERENT' if wrong else 'the same '}  {new.name}: {n} values, largest difference {worst:.1e}" + (f", {len(wrong)} beyond the limit" if wrong else ""))
        for k, x, y in wrong[: a.show]:
            print(f"    {k}: published {str(x)[:80]}, rerun {str(y)[:80]}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
