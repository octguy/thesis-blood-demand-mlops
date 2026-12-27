"""T12.2 sensitivity using the replayed 2017 choice, which can differ from the stored model."""

import numpy as np
import pandas as pd
import run_robustness_study as replay


def main():
    home = replay.OUT / "T12"
    cfg, _, _, runs, _, identity = replay.prepare(replay.statistics.locked_commit())
    result = replay.read(home / "result.yaml")
    if result["cache"] != identity["cache"] or result["protocol_commit"] != identity["protocol_commit"]:
        raise ValueError("Run T12 with the same study inputs first")
    run = runs[-1]
    s = run.s
    transfer = pd.read_csv(home / "transfer.csv")
    sets = transfer[(transfer.year == s["year"]) & (transfer.model != "mean")].pivot(
        index="model", columns="policy", values="groups"
    )

    def loss(model, name):
        groups = tuple(g for g in cfg["predictors"]["candidates"] if g in sets.loc[model, name].split("+"))
        _, _, frame = replay.predictor_job((run, cfg, model, groups, s["start"], s["end"], "tuned"))
        return replay.study.daily_loss(frame.drop(index=run.gaps), cfg["quantiles"])

    baseline = {m: loss(m, "initial") for m in cfg["models"]}
    rows = []
    for name in ("current", "selected_2017"):
        gains = pd.DataFrame({m: base - loss(m, name) for m, base in baseline.items()})
        rows.append(dict(selection=name, **replay.compare(gains.mean(axis=1), cfg["bootstrap"])))
    original = pd.read_csv(home / "comparisons.csv")
    check = original.query("model=='mean' and comparison=='current-initial, tuned settings'").iloc[0]
    for key in ("gain", "gain_low", "gain_high"):
        np.testing.assert_allclose(rows[0][key], check[key], atol=1e-12, rtol=0)
    replay.save(
        home,
        "tuned",
        pd.DataFrame(rows).assign(
            protocol_commit=result["protocol_commit"], command="python tools/check_robustness_predictors.py"
        ),
    )


if __name__ == "__main__":
    main()
