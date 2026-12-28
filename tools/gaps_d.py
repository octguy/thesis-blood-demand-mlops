"""Common provenance and the mandatory replay check for G14."""
import csv
import hashlib
import os
from pathlib import Path

LOCK = "a77a70977139c1c0a70e502c307a04d8eac0092d"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/thesis_study/gaps/D"


def write(name, command, rows):
    rows = list(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.csv"
    with path.with_suffix(".part").open("w", newline="") as f:
        writer = csv.DictWriter(f, ["lock", "command", *rows[0]], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(lock=LOCK, command=command, **row))
    path.with_suffix(".part").replace(path)


def replay(refs, cache):
    import run_robustness_study as study

    _, _, _, runs, _, identity = study.prepare(LOCK)
    if identity["data_sha256"] != "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4":
        raise SystemExit("Unexpected Zenodo input")
    rows = []
    for run, path in zip(runs, ("R2018_paid", "R2019/P"), strict=True):
        run.cache = cache
        for n in (0, run.s["cadence_days"]):
            for model in run.s["specs"] if n else [run.s["starting_model"]]:
                study.generate((run, model, n, "level"))
        reference = refs / path / "daily_scores.csv"
        for row in study.agreement(run, reference):
            rows.append(dict(**row, reference_sha256=hashlib.sha256(reference.read_bytes()).hexdigest()))
    assert len(rows) == 10 and max(row["max_abs_error"] for row in rows) <= 1e-8
    write("agreement", "python tools/gaps_d.py", rows)


if __name__ == "__main__":
    replay(Path(os.environ["REFERENCES"]), Path(os.environ["CACHE"]))
