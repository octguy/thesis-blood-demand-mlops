"""Read runs from the workbench (mlflow-dev) and Production MLflow into one table, with a few plots. Read only.

    python tools/compare_servers.py --dev-uri http://127.0.0.1:5001 --prod-uri http://127.0.0.1:5000 --out out_dir

Writes runs.csv (one row per run: server, experiment, kind, version, date, scores, outcome) and plots into --out.
Nothing is written to either server. Both servers use the same metric and parameter names, so one table holds both.

READ THIS BEFORE USING THE NUMBERS: Development runs on 2018 and Production on 2019. The two years differ in
demand, calendar and weather. A difference between a Dev 2018 number and a Production 2019 number is NOT a
comparison of models. Compare versions and decisions within one server; use the table to inspect, not to rank across years.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

NOTE = ("Dev is 2018 and Production is 2019: a difference between them is not a model comparison. "
        "Compare within one server.")
KEEP_PARAMS = ("model_version", "champion_version", "decision_date", "as_of", "environment", "reason", "model_kind",
               "train_end", "git_head", "git_dirty", "config_sha256", "data_sha256", "gate_start", "gate_end")
KEEP_METRICS = ("pinball", "backtest_pinball", "backtest_mae", "backtest_raw_coverage", "backtest_width",
                "candidate_pinball", "champion_pinball", "delta_pct", "shadow_pinball", "shadow_champion_pinball",
                "challenger_pinball", "gate_champion_pinball", "mae", "coverage", "width", "days")


def load(uri: str, server: str) -> pd.DataFrame:
    from mlflow import MlflowClient

    client = MlflowClient(uri, registry_uri=uri)
    rows = []
    for exp in client.search_experiments():
        token = None
        while True:
            page = client.search_runs([exp.experiment_id], max_results=1000, page_token=token)
            for run in page:
                p, m, t = run.data.params, run.data.metrics, run.data.tags
                row = {"server": server, "experiment": exp.name, "run_id": run.info.run_id, "name": run.info.run_name,
                       "kind": t.get("run_type") or t.get("origin") or t.get("phase") or t.get("study_role") or "",
                       "verdict": t.get("outcome", t.get("verdict", "")), "status": run.info.status}
                row.update({k: p[k] for k in KEEP_PARAMS if k in p})
                row.update({k: m[k] for k in KEEP_METRICS if k in m})
                if "day" in p:
                    row["decision_date"] = p["day"]
                    if row["kind"] == "training":
                        row["as_of"] = p.get("fit_as_of", p["day"])
                    if "version" in m:
                        row["model_version"] = str(int(m["version"]))
                    if t.get("phase") == "quality_gate":
                        row["candidate_pinball"] = m.get("pinball")
                    if "compared_with" in p:
                        row["champion_version"] = p["compared_with"].removeprefix("v")
                    row["reason"] = p.get("why") or t.get("trigger")
                rows.append(row)
            token = page.token
            if not token:
                break
    return pd.DataFrame(rows)


def plots(table: pd.DataFrame, out: Path) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    made = []
    gates = table[table.get("candidate_pinball").notna() & table.get("champion_pinball").notna()] if {"candidate_pinball", "champion_pinball"} <= set(table) else table.iloc[0:0]
    if len(gates):
        fig, ax = plt.subplots(figsize=(7, 4))
        for server, g in gates.groupby("server"):
            d = pd.to_datetime(g.get("decision_date"), errors="coerce")
            ax.scatter(d, g.candidate_pinball - g.champion_pinball, label=f"{server}: candidate minus champion", s=18)
        ax.axhline(0, color="grey", lw=0.8)
        ax.set_ylabel("pinball: candidate - champion (lower is better for the candidate)")
        ax.legend(fontsize=7)
        ax.set_title("Gate outcomes by decision date\n" + NOTE, fontsize=8)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(out / "gates.png", dpi=130)
        plt.close(fig)
        made.append("gates.png")
    versions = table[table.get("backtest_pinball").notna()] if "backtest_pinball" in table else table.iloc[0:0]
    if len(versions):
        fig, ax = plt.subplots(figsize=(7, 4))
        for server, g in versions.groupby("server"):
            ax.plot(pd.to_datetime(g.as_of, errors="coerce"), g.backtest_pinball, "o-", label=server, ms=4)
        ax.set_ylabel("pinball of the training backtest")
        ax.legend()
        ax.set_title("Versions by training date\n" + NOTE, fontsize=8)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(out / "versions.png", dpi=130)
        plt.close(fig)
        made.append("versions.png")
    return made


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dev-uri", required=True)
    ap.add_argument("--prod-uri", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    table = pd.concat([load(args.dev_uri, "dev"), load(args.prod_uri, "production")], ignore_index=True)
    table.to_csv(args.out / "runs.csv", index=False)
    made = plots(table, args.out)
    print(NOTE)
    summary = table.groupby(["server", "kind"]).size()
    print(summary.to_string())
    print("wrote", args.out / "runs.csv", *made)


if __name__ == "__main__":
    main()
