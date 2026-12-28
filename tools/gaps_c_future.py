"""Paired suffix mutations on the public study and isolated nightly stores."""

import json

import numpy as np
import pandas as pd
import run_robustness_study as rob

from bloodcast import policy, sources
from bloodcast.ops import policies, received

nightly = rob.nightly


def fitted(run):
    s = run.s
    fitted_rows, pools = {}, {}
    for cadence, models in [(s["cadence_days"], s["specs"]), (0, [s["starting_model"]])]:
        pool = pools[cadence] = {}
        for name in models:

            def capture(model, fold, origin, train, test, preds, cadence=cadence, name=name):
                if train.index.max() >= origin or train.index.intersection(run.gaps).size:
                    raise ValueError("Training contains future or imputed labels")
                fitted_rows[cadence, name, origin] = train

            pieces = []
            for start, end in [(nightly.warm_up_start(s), pd.Timestamp(s["start"]) - rob.DAY), (s["start"], s["end"])]:
                pieces.append(
                    nightly.rolling_origin_quantiles(
                        run.frame,
                        s["specs"][name],
                        start,
                        cadence or rob.study.NO_RETRAIN_DAYS,
                        end,
                        exclude_train=run.gaps,
                        capture=capture,
                    )
                )
            pool[name] = pd.concat(pieces)
            if not np.isfinite(pool[name].to_numpy()).all():
                raise ValueError("Nonfinite forecast or label")
    replays = {}
    for name, kind in s["policies"].items():
        pool = pools[0 if kind in policies.FIXED else s["cadence_days"]]
        replays[name] = run.replay(pool, s["starting_model"], nightly.settings(s, kind))
    return fitted_rows, pools, replays


def check_suffix(s, changed, t):
    def values(spec):
        raw = sources.load({**spec["source"], "nrows": spec["source_rows"]})
        return raw.demand.pivot(index="date", columns="series", values="y").join(raw.exog)

    a, b = values(s), values(changed)
    if a.loc[t:].empty or not a.index.equals(b.index) or not (
        a.loc[: t - rob.DAY].equals(b.loc[: t - rob.DAY]) and (a.loc[t:] != b.loc[t:]).all(axis=None)
    ):
        raise ValueError("Suffix not fully changed")
    return len(a.loc[t:])


def future(run, out, save, dates, alter):
    s = run.s
    rows = []
    clean = None
    for t in dates(s["year"]):
        path = out / f"future-{t.date()}.json"
        if not path.exists():
            if clean is None:
                clean = fitted(run)
            train, pools, replays = clean
            changed = alter(s, t, out / f"future-{s['year']}.csv")
            n = check_suffix(s, changed, t)
            other = rob.Run(changed, *nightly.make_frame(changed), None)
            train2, pools2, replays2 = fitted(other)
            a, b = [r.frame.loc[:t].drop(columns="y") for r in (run, other)]
            row = {
                "date": str(t.date()),
                "changed_rows": n,
                "features": a.equals(b),
                "weather": a.filter(like="exog_").equals(b.filter(like="exog_")),
                "training": all(v.equals(train2[k]) for k, v in train.items() if k[2] <= t),
            }
            for cadence, pool in pools.items():
                for name, table in pool.items():
                    cols = s["quantiles"]
                    row[f"{name}_{cadence}"] = float(
                        (table.loc[:t, cols] - pools2[cadence][name].loc[:t, cols]).abs().max().max()
                    )
            for name, (table, events) in replays.items():
                second, other_events = replays2[name]
                columns = policy.RAW + policy.SERVED
                row[name] = float((table.loc[:t, columns] - second.loc[:t, columns]).abs().max().max())
                decisions = ["model", "misses", "alert_open"]
                row[f"{name}_decisions"] = table.loc[:t, decisions].equals(second.loc[:t, decisions])
                row[f"{name}_events"] = [e for e in events if e["date"] <= t] == [
                    e for e in other_events if e["date"] <= t
                ]
            row["events_today"] = "|".join(e["event"] for e in replays["C"][1] if e["date"] == t)
            nightly.write(path, json.dumps(row))
            print(t.date(), flush=True)
        rows.append(json.loads(path.read_text()))
    save(out, f"G9_replay_{s['year']}", rows)


def night_rows(config):
    def rows(sql):
        return {r["forecast_date"]: r for r in nightly.query(config, sql)}

    cache = received.folder(config.parent / "C.db") / ".dvc/cache"
    versions = rows("SELECT forecast_date, dvc_md5 FROM data_versions")
    alerts = rows("SELECT forecast_date, incidents FROM incident_history")
    details = rows("SELECT forecast_date, calibration, features FROM night_details")
    forecasts = nightly.query(
        config,
        "SELECT target_date, role, model_version, lower, forecast, upper, "
        "served_lower, served_upper FROM forecasts ORDER BY role",
    )
    events = nightly.query(config, "SELECT date, event, model_version, details FROM model_events ORDER BY rowid")
    models = {e["model_version"]: json.loads(e["details"])["model"] for e in events if e["event"] == "train"}
    result = {}
    for day, item in versions.items():
        roles = {r["role"]: r for r in forecasts if r["target_date"] == day}
        current = roles["champion"]
        result[day] = dict(
            file=received._cached(cache, item["dvc_md5"]).read_bytes(),
            alerts=alerts[day]["incidents"],
            **details[day],
            roles=roles,
            model=models[current["model_version"]],
            shadow=models[roles["challenger"]["model_version"]] if "challenger" in roles else "",
            events=[e["event"] for e in events if e["date"] == day],
        )
    return result


def compare_nights(runs, out, save, dates, nights):
    rows = []
    for year, (run, ref) in runs.items():
        actual = pd.read_csv(ref / "daily_scores.csv", index_col="date").query("policy == 'C'")
        clean, altered = [
            night_rows(nights(run, out / f"{year}-{arm}", arm == "altered")) for arm in ("clean", "altered")
        ]
        for t in dates(year):
            day = str(t.date())
            a, b = clean[day], altered[day]
            f = a["roles"]["champion"]
            values = [f[k] for k in ["lower", "forecast", "upper", "served_lower", "forecast", "served_upper"]]
            reference = actual.loc[day, policy.RAW + policy.SERVED].to_numpy(float)
            error = np.max(np.abs(reference - values))
            if not error <= 1e-8 or a["model"] != actual.at[day, "model"]:
                raise ValueError(f"Clean night differs from the original on {day}")
            alert = any(item["rule"] == policies.ALERT for item in json.loads(a["alerts"]))
            rows.append(
                dict(
                    date=day,
                    alert=alert,
                    model=a["model"],
                    shadow=a["shadow"],
                    events="|".join(a["events"]),
                    reference_error=error,
                    **{f"same_{k}": a[k] == b[k] for k in a if k != "forecast_date"},
                )
            )
    save(out, "G9_nights", rows)
