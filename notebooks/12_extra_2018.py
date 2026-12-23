"""Three 2018 analyses promised in the 20/12 report, as fixed in docs/phan-tich-bo-sung-2018.md.

    .venv/bin/python notebooks/12_extra_2018.py --tracking-uri URI --out DIR [--only refit,median,alert]

refit: retrain every 1, 7 or 90 days. median: add the median error of the last 14 days to Q50. alert: weigh how far
demand went over the range, not only how often. All read the Zenodo file to 2018-12-31 only. `median` and `alert` use
the forecasts issued in the 2018 policy comparison logged at the tracking URI. Nothing here changes Production.
"""

import argparse
import json
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from bloodcast import development, sources
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.evaluate import contiguous_block_indices, pinball_daily
from bloodcast.features import build_features
from bloodcast.models import quantile_model_spec
from bloodcast.ops import calibration
from bloodcast.pipeline import _resolve_config, _series_frame, source_identity

CONFIG = "configs/public/ops_zenodo_dev2018.yaml"
POLICIES = "zenodo-2018-policies"
CORRECTION_DAYS = 14
WINDOW, MISSES = 28, 6  # the Production alert: 6 of the last 28 scored days
BLOCK_DAYS, RESAMPLES, SEED = (14, 7, 28), 2000, 42


def paired(name, a, b):
    """Mean daily difference with its 95% paired block bootstrap interval, for the planned blocks."""
    difference, rows = a - b, []
    for block_days in BLOCK_DAYS:
        index = contiguous_block_indices(difference.index, block_days, RESAMPLES, np.random.default_rng(SEED))
        low, high = np.quantile(difference.to_numpy()[index].mean(axis=1), [0.025, 0.975])
        rows.append({"pair": name, "days": len(difference), "mean_difference": difference.mean(),
                     "block_days": block_days, "low": low, "high": high})
    return rows


def correct_median(rows):
    """Q50 plus the median error of the issued Q50 on the 14 scored days before, held inside the served range."""
    error = rows.actual - rows.forecast
    shift = error.rolling(CORRECTION_DAYS).median().shift(1).fillna(0.0)
    moved = rows.forecast + shift
    held = moved.clip(rows.served_lower, rows.served_upper)
    return rows.assign(forecast=held, held=held != moved)


def count_rule(rows):
    over = (rows.actual > rows.served_upper).astype(int)
    return over.rolling(WINDOW).sum() >= MISSES


def excess(rows, mean_demand):
    """Demand above the served range over the last 28 scored days, in days of mean demand."""
    over = (rows.actual - rows.served_upper).clip(lower=0)
    return pd.Series([over.iloc[i + 1 - WINDOW:i + 1].sum() / mean_demand if i + 1 >= WINDOW else np.nan
                      for i in range(len(over))], index=over.index)


def episodes(fired, loss, reference):
    """Each opening, how long it stayed open, and the mean loss of the next 28 days against the reference year."""
    opened = fired & ~fired.shift(1, fill_value=False)
    group = opened.cumsum()
    return pd.DataFrame([{"opened": day.date(), "days_open": int(fired[group == group[day]].sum()),
                          "days_after": len(after := loss[loss.index > day].head(WINDOW)),
                          "after_opening": after.mean() - reference} for day in fired.index[opened]],
                        columns=["opened", "days_open", "days_after", "after_opening"])


class Study:
    def __init__(self, args):
        self.uri, self.out = args.tracking_uri, args.out
        self.ops = yaml.safe_load(Path(CONFIG).read_text(encoding="utf-8"))
        pipe = _resolve_config(yaml.safe_load(Path(self.ops["pipeline_config"]).read_text(encoding="utf-8")))
        pipe["source"]["nrows"] = 1096  # to 2018-12-31
        data = sources.load(pipe["source"])
        self.demand, imputed = _series_frame(data, self.ops["target_series"])
        self.imputed = set(imputed) | set(data.unscored)
        self.frame = build_features(self.demand, data.exog, pipe["features"])
        self.quantiles = [float(q) for q in self.ops["quantiles"]]
        self.identity = source_identity(CONFIG, self.ops["pipeline_config"], data=pipe["source"]["path"])
        mlflow.set_tracking_uri(self.uri)

    def log(self, experiment, name, params, metrics, *files):
        mlflow.set_experiment(experiment)
        with mlflow.start_run(run_name=name, tags=development.tags()):
            mlflow.log_params({**self.identity, "method": "docs/phan-tich-bo-sung-2018.md", **params})
            mlflow.log_metrics({k: float(v) for k, v in metrics.items() if np.isfinite(v)})
            for file in files:
                mlflow.log_artifact(str(file))

    def issued(self, policy):
        """The scored forecasts of one policy in the newest finished 2018 comparison."""
        client = mlflow.MlflowClient()
        experiment = client.get_experiment_by_name(POLICIES)
        run = client.search_runs([experiment.experiment_id], f"run_name = '{policy}' and status = 'FINISHED'",
                                 order_by=["start_time DESC"], max_results=1)[0]
        rows = pd.read_csv(client.download_artifacts(run.info.run_id, "predictions.csv"), index_col="target_date",
                           parse_dates=True, float_precision="round_trip")
        if len(rows) != 365 or rows.index[-1] != pd.Timestamp("2018-12-31"):
            raise SystemExit(f"{policy}: expected the 365 scored days of 2018")
        return rows, run.info.run_id

    def backtest(self, start, end, every, state=(None, None)):
        """Expanding-window forecasts, then the served range with Production's calibration."""
        spec = quantile_model_spec(self.ops["model"], self.quantiles)
        raw = rolling_origin_quantiles(self.frame, spec, start, every, end, exclude_train=self.imputed)
        y = raw.y_true.where(~raw.index.isin(self.imputed)).to_numpy(dtype=float)
        served, alpha, scores = calibration.run(
            raw[self.quantiles].to_numpy(dtype=float), y, 1 - (self.quantiles[-1] - self.quantiles[0]),
            self.ops["calibration"]["gamma"], self.ops["calibration"]["window_days"], *state)
        rows = raw[self.quantiles].set_axis(["lower", "forecast", "upper"], axis=1).assign(
            actual=y, served_lower=served[:, 0], served_upper=served[:, 1]).dropna(subset="actual")
        rows["raw_pinball"] = self.loss(rows, "lower", "upper")
        rows["pinball"] = self.loss(rows, "served_lower", "served_upper")
        return rows, (alpha, scores)

    def loss(self, rows, low="served_lower", high="served_upper"):
        return pd.Series(pinball_daily(rows.actual, rows[[low, "forecast", high]], self.quantiles), index=rows.index)

    def refit(self):
        year = self.ops["simulation"]
        validation = self.ops["initial_validation"]
        _, state = self.backtest(validation["start"], validation["end"], validation["refit_every_days"])
        daily, summary = {}, []
        for every in (1, 7, 90):
            rows, _ = self.backtest(year["start"], year["end"], every, state)
            daily[every] = rows
            summary.append({"refit_every_days": every, "fits": int(np.ceil(365 / every)), "days": len(rows),
                            "raw_pinball": rows.raw_pinball.mean(), "served_pinball": rows.pinball.mean(),
                            "mae": (rows.actual - rows.forecast).abs().mean(),
                            "coverage": rows.actual.between(rows.served_lower, rows.served_upper).mean(),
                            "upper_misses": (rows.actual > rows.served_upper).sum()})
        pairs = [{"metric": m, **row} for every in (7, 1) for m in ("raw_pinball", "pinball")
                 for row in paired(f"{every} - 90", daily[every][m], daily[90][m])]
        files = self.save(refit_summary=pd.DataFrame(summary), refit_pairs=pd.DataFrame(pairs),
                          refit_months=self.months({f"every_{k}": v.raw_pinball for k, v in daily.items()}))
        for row in summary:
            self.log("zenodo-2018-refit-frequency", f"refit every {row['refit_every_days']}",
                     {"refit_every_days": row["refit_every_days"]}, row, *files)

    def median(self):
        summary, pairs, months = [], [], {}
        for policy in ("fixed", "adaptive_6_retry"):
            before, run_id = self.issued(policy)
            after = correct_median(before)
            loss = {}
            for name, rows in (("as issued", before), ("corrected", after)):
                error = rows.actual - rows.forecast
                loss[name] = {"q50_pinball": error.abs() / 2, "pinball": self.loss(rows)}
                summary.append({"policy": policy, "median": name, "days": len(rows), "mae": error.abs().mean(),
                                "q50_pinball": loss[name]["q50_pinball"].mean(), "pinball": loss[name]["pinball"].mean(),
                                "mean_error": error.mean(), "days_held": int(rows.held.sum()) if "held" in rows else 0,
                                "mae_december": error[error.index.month == 12].abs().mean(), "source_run_id": run_id})
                months[f"{policy}, {name}"] = error.abs()
            for metric in ("q50_pinball", "pinball"):
                pairs += [{"policy": policy, "metric": metric, **row} for row in
                          paired("corrected - as issued", loss["corrected"][metric], loss["as issued"][metric])]
        files = self.save(median_summary=pd.DataFrame(summary), median_pairs=pd.DataFrame(pairs),
                          median_months=self.months(months))
        for row in summary:
            numbers = {k: v for k, v in row.items() if not isinstance(v, str)}
            self.log("zenodo-2018-median-correction", f"{row['policy']}, {row['median']}",
                     {k: v for k, v in row.items() if isinstance(v, str)}, numbers, *files)

    def alert(self):
        validation = self.ops["initial_validation"]
        reference, _ = self.backtest(validation["start"], validation["end"], validation["refit_every_days"])
        mean_demand = float(self.demand[validation["start"]:validation["end"]].mean())
        size = excess(reference, mean_demand)
        threshold = float(size.max())
        in_reference = episodes(count_rule(reference), reference.pinball, reference.pinball.mean())
        rules, opened = [], [in_reference.assign(forecasts="2017 reference", rule="count")]
        for policy in ("fixed", "scheduled"):
            rows, run_id = self.issued(policy)
            for rule, fired in (("count", count_rule(rows)), ("size", excess(rows, mean_demand) > threshold)):
                found = episodes(fired, rows.pinball, reference.pinball.mean())
                opened.append(found.assign(forecasts=policy, rule=rule))
                rules.append({"forecasts": policy, "rule": rule, "episodes": len(found), "days_open": int(fired.sum()),
                              "after_opening": found.after_opening.mean(), "source_run_id": run_id})
        files = self.save(alert_rules=pd.DataFrame(rules), alert_episodes=pd.concat(opened))
        for row in rules:
            numbers = {k: v for k, v in row.items() if not isinstance(v, str)}
            self.log("zenodo-2018-size-aware-alert", f"{row['forecasts']}, {row['rule']}",
                     {**{k: v for k, v in row.items() if isinstance(v, str)}, "size_threshold": threshold,
                      "mean_demand_2017": mean_demand}, {**numbers, "episodes_2017_count_rule": len(in_reference)}, *files)
        print(json.dumps({"size_threshold": threshold, "mean_demand_2017": mean_demand}))

    def months(self, columns):
        rows = pd.DataFrame(columns)
        return rows.groupby(rows.index.month).mean().rename_axis("month").reset_index()

    def save(self, **tables):
        self.out.mkdir(parents=True, exist_ok=True)
        files = []
        for name, table in tables.items():
            files.append(self.out / f"{name}.csv")
            table.to_csv(files[-1], index=False)
            print(name, table.to_string(index=False), sep="\n", flush=True)
        return files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracking-uri", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="refit,median,alert")
    args = ap.parse_args()
    study = Study(args)
    for name in args.only.split(","):
        {"refit": study.refit, "median": study.median, "alert": study.alert}[name]()


if __name__ == "__main__":
    main()
