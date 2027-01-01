"""The three operating policies inside the nightly loop, on synthetic days in the format of the Zenodo file.

Every window here differs from the values of the study on purpose: none of them may be assumed by the code."""

import contextlib
import copy
import hashlib
import json
import shutil

import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml
from test_daily import _dump

from bloodcast import policy as reference
from bloodcast.backtest import rolling_origin_quantiles
from bloodcast.ops import lineage, policies, registry
from bloodcast.ops.daily import bootstrap, flush_run_outcomes, load_context, model_spec, propose_challenger, run_day
from bloodcast.sources import MONTHS, WEEKDAYS

Q = [0.1, 0.5, 0.9]
FIRST, START = pd.Timestamp("2018-01-01"), pd.Timestamp("2018-06-01")
WARM_UP = 40
RULES = {"cadence_days": 34, "extreme_value_ratio": 4.5, "comparison_days": 10, "recheck_days": 13, "shadow_days": 6, "margin_percent": 1}
LEVEL, WINDOW, ERRORS = 2, 10, 21
LEVELS = {"level_window": 30, "level_min_periods": 10}
POOL = {name: {"name": name, "kind": "residual_quantile", "base": base, "lookback_days": None}
        for name, base in (("weekly", "seasonal_naive"), ("average", "moving_average_7"), ("last", "naive"))}


def day(n):
    return START + pd.Timedelta(days=n)


def demand(nights, seed=4):
    """Regimes in which another model is best: first a weekly pattern, then a wandering level, then the pattern again."""
    rng, days = np.random.default_rng(seed), pd.date_range(FIRST, day(nights))
    weekly, level, y = np.array([0, 25, 5, 30, 10, 20, -10]), 60.0, []
    for d in days:
        n = (d - START).days
        if 15 <= n < 60:
            level += rng.normal(1.5, 9)
            y.append(level)
        else:
            level = 60.0 + 1.2 * max(n - 60, 0)
            y.append(level + weekly[d.day_of_week])
    return pd.Series(np.maximum(np.round(np.array(y) + rng.normal(0, 2, len(days))), 0), days)


def mark_unknown(store, days):
    """A person has said that these days have no number: the row that ops/entry.py writes, for the night after the day."""
    from bloodcast.ops import received

    with contextlib.closing(received.entry_log(received.folder(store))) as con:
        for d in days:
            con.execute("INSERT INTO entries (day, action, old_known, confirmed, entered_by, entered_at, dvc_md5, file_sha256, used_from) VALUES (?, 'new', 0, 0, 'lan', 't', 'm', 's', ?)",
                        (str(d.date()), str((d + pd.Timedelta(days=1)).date())))


def write(path, y, missing=()):
    d = y.index
    raw = pd.DataFrame({
        **{w: ((d.day_of_week + 1) % 7 == i).astype(int) for i, w in enumerate(WEEKDAYS)}, **{m: (d.month == i + 1).astype(int) for i, m in enumerate(MONTHS)},
        "Y2018": 1, "MaxTemp": 20.0, "MinTemp": 10.0, "rainy": 0, "D1": 0, "D2": y.to_numpy(int)})
    raw[~d.isin(pd.DatetimeIndex(missing))].to_csv(path, index=False)


@pytest.fixture(scope="module")
def empty_mlflow(tmp_path_factory):
    """One migrated MLflow database; making it takes seconds, copying it does not."""
    old, path = mlflow.get_tracking_uri(), tmp_path_factory.mktemp("mlflow") / "empty.db"
    mlflow.set_tracking_uri(f"sqlite:///{path}")
    mlflow.search_experiments()
    mlflow.set_tracking_uri(old)
    return path


@pytest.fixture
def make(tmp_path, empty_mlflow, monkeypatch):
    """make(kind, nights, missing=…, name=…, **changed numbers) -> a context whose first model is registered."""
    old, opened = mlflow.get_tracking_uri(), []
    # MLflow loads each model in another process to list its packages: ten seconds a version, and nothing here reads it.
    monkeypatch.setattr("mlflow.utils.environment._infer_requirements", lambda *a, **k: ["mlflow"])

    def config(kind, nights, *, missing=(), name="t", y=None, people=None, **changed):
        home = tmp_path / name
        home.mkdir()
        shutil.copyfile(empty_mlflow, home / "m.db")
        write(home / "data.csv", demand(nights) if y is None else y, missing)
        if kind != "once":
            mark_unknown(home / f"{name}.db", missing)
        numbers, once = {**RULES, "models": copy.deepcopy(POOL), **changed}, kind in policies.FIXED
        (home / "pipe.yaml").write_text(yaml.safe_dump({
            "source": {"name": "zenodo_platelet", "path": str(home / "data.csv"), "start_date": str(FIRST.date())},
            "features": {"lags": [1, 7], "rolling_windows": [7], "exogenous": [], **LEVELS}}))
        ops = {
            "pipeline_config": str(home / "pipe.yaml"), "target_series": "platelet_total", "quantiles": Q, "experiment": name,
            "store_name": name, "store_dir": str(home), "registered_model": name, "mlflow_tracking_uri": f"sqlite:///{home / 'm.db'}",
            "model": copy.deepcopy(POOL["weekly"]), "simulation": {"start": str(START.date()), "end": str(day(nights - 1).date())},
            "initial_validation": {"start": str(day(-WARM_UP).date()), "end": str(day(-1).date()), "refit_every_days": WARM_UP if once else numbers["cadence_days"]},
            "calibration": None if kind in policies.RAW else {"window_days": ERRORS, "gamma": 0.0},
            "monitoring": {"window_days": WINDOW, "rules": {**({"upper_misses": LEVEL} if kind == "pool" else {}), **(people or {})}},
            "policy": {"kind": kind, **{k: numbers[k] for k in policies.NUMBERS[kind]}, **{k: v for k, v in changed.items() if k == "refit_gate"}},
        }
        path = home / "ops.yaml"
        path.write_text(yaml.safe_dump(ops, sort_keys=False))
        mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
        mlflow.create_experiment(name, artifact_location=str(home / "artifacts"))
        return str(path)

    def context(*args, **kwargs):
        ctx = load_context(config(*args, **kwargs))
        ctx.defer_outcomes = True
        ctx.data_version = {"dvc_md5": "d" * 32, "size": 1, "sha256": "s", "file": "f"}
        opened.append(ctx)
        bootstrap(ctx, START)
        return ctx

    context.config = config
    yield context
    for ctx in opened:
        ctx.store.close()
    mlflow.set_tracking_uri(old)


def nights(ctx, until, since=0):
    for n in range(since, until):
        run_day(ctx, day(n))


def happened(ctx, *names):
    """[(event, night, details)]"""
    rows = ctx.store.query("SELECT * FROM model_events ORDER BY rowid")
    return [(r["event"], (pd.Timestamp(r["date"]) - START).days, {**json.loads(r["details"]), "version": r["model_version"]}) for r in rows if not names or r["event"] in names]


def served(ctx):
    """One row per night: the model in use, whether the alert was open, and the raw and shown quantiles."""
    f = pd.DataFrame(ctx.store.query("SELECT * FROM forecasts WHERE role = 'champion' ORDER BY target_date"))
    models = {d["version"]: d.get("model") for _, _, d in happened(ctx, "train")}
    alerts = [any(a["rule"] == "upper_misses" for a in json.loads(r["incidents"])) for r in ctx.store.query("SELECT incidents FROM incident_history ORDER BY forecast_date")]
    shown = [f[f"served_{b}"].fillna(f[b]) for b in ("lower", "upper")]
    return pd.DataFrame({"model": f["model_version"].map(models).to_numpy(), "alert_open": alerts, "raw_lower": f["lower"], "raw_median": f["forecast"], "raw_upper": f["upper"],
                         "served_lower": shown[0], "served_median": f["forecast"], "served_upper": shown[1]}).set_index(pd.DatetimeIndex(f["target_date"], name="date"))


def replayed(ctx, **changed):
    """The same policy from forecasts made by the study's backtest, through bloodcast.policy."""
    p, end = ctx.ops["policy"], pd.Timestamp(ctx.ops["simulation"]["end"])
    begins, never = day(-WARM_UP), 10_000
    specs = p.get("models") or {ctx.ops["model"]["name"]: ctx.ops["model"]}
    n = p.get("cadence_days", never)
    pool = {name: pd.concat([rolling_origin_quantiles(ctx.frame, model_spec(ctx, spec), str(a.date()), n, str(b.date()), exclude_train=ctx.imputed)
                             for a, b in ((begins, day(-1)), (START, end))])[Q] for name, spec in specs.items()}
    pool_c = p["kind"] == "pool"
    settings = reference.Settings(**{"alert_level": LEVEL if pool_c else None, "shadow_days": p.get("shadow_days", 0), "margin_percent": p.get("margin_percent", 0), "gate": "better",
                                     "recheck_days": p.get("recheck_days", 0), "monitor_days": WINDOW, "compare_days": p.get("comparison_days"), "calibration_days": ERRORS if ctx.ops["calibration"] else None, **changed})
    y = ctx.total.loc[begins:end]
    return reference.replay(pool, y, "weekly", settings, START, unscored=[d for d in ctx.imputed if begins <= d <= end])


def assert_equal_to_replay(ctx):
    table, events = replayed(ctx)
    loop = served(ctx)
    assert loop["model"].tolist() == table["model"].tolist() and loop["alert_open"].tolist() == table["alert_open"].tolist()
    np.testing.assert_allclose(loop.iloc[:, 2:].to_numpy(float), table[loop.columns[2:]].to_numpy(float), rtol=0, atol=1e-8)
    names = {"comparison": "comparison", "proposal": "proposal", "promote": "switch", "reject": "rejection"}
    mine = [(names[e], n) for e, n, d in happened(ctx, *names) if "decision" in d]
    assert mine == [(e["event"], (e["date"] - START).days) for e in events if e["event"] != "shadow start"]
    return mine


# --- the numbers of the policy ----------------------------------------------------------------------------------------
def test_no_number_is_guessed(make):
    good = yaml.safe_load(open(make.config("pool", 20)))
    policies.check(good)
    places = [("policy", k) for k in good["policy"]] + [("initial_validation", "refit_every_days"), ("calibration", "window_days"), ("calibration", "gamma")]
    for block, key in places:
        for change in ("gone", "empty"):
            ops = copy.deepcopy(good)
            ops[block].pop(key) if change == "gone" else ops[block].update({key: None})
            with pytest.raises(ValueError):
                policies.check(ops)
    for broken in ({"calibration": None, "drop": "calibration"}, {"policy": {**good["policy"], "gate": 5}}, {"policy": {"kind": "once"}}, {"policy": {"kind": "scheduled", "cadence_days": 7, "extreme_value_ratio": 3}}):
        ops = {**copy.deepcopy(good), **broken}
        if broken.get("drop"):
            del ops["calibration"]
        with pytest.raises(ValueError):
            policies.check(ops)
    ops = copy.deepcopy(good)
    del ops["monitoring"]["rules"]["upper_misses"]
    with pytest.raises(ValueError, match="upper_misses"):
        policies.check(ops)
    with pytest.raises(ValueError, match="begin"):
        policies.check(good, day(1))
    for ratio in (0, -5, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="extreme_value_ratio"):
            policies.check({**good, "policy": {**good["policy"], "extreme_value_ratio": ratio}})


PEOPLE = {"lower_misses": 1, "score_ratio_critical": 1.01, "coverage_drop_critical": "validation_max", "psi_warning": 0.01, "psi_critical": 0.02}  # so tight that every one of them opens


@pytest.mark.parametrize("kind", list(policies.NUMBERS))
def test_alerts_for_people_change_no_forecast_and_no_decision(make, kind):
    n, seen = 60 if kind == "pool" else 25, []
    for name, people in (("without", {}), ("with", PEOPLE)):
        ctx = make(kind, n, name=name, people=people)
        nights(ctx, n)
        seen.append([ctx.store.query(q) for q in (
            "SELECT target_date, role, model_version, lower, forecast, upper, served_lower, served_upper FROM forecasts ORDER BY target_date, role",
            "SELECT date, event, model_version FROM model_events ORDER BY rowid", "SELECT date, level, value FROM alerts WHERE rule = 'upper_misses'")])
        opened = {r["rule"] for r in ctx.store.query("SELECT rule FROM alerts")} - {policies.ALERT}
        state = ctx.store.get_state()
        assert ("error_too_high" in opened) == bool(people) and ("score_ratio_critical" in state["rule_thresholds"]) == bool(people)
        assert state["policy"].get("psi_warning") == people.get("psi_warning") and state["policy"]["trigger_rules"] == (["upper_misses"] if kind == "pool" else [])
        assert opened == ({"error_too_high", "coverage_too_low", "lower_misses", "demand_drift"} & opened if people else set())
    assert seen[0] == seen[1]
    if kind == "pool":
        assert {"comparison", "proposal"} <= {e["event"] for e in seen[0][1]}


@pytest.mark.parametrize("kind", list(policies.NUMBERS))
def test_an_alert_is_given_whole_or_refused(make, kind):
    ops = yaml.safe_load(open(make.config(kind, 1, name="refused")))
    with_rules = lambda **extra: {**ops, "monitoring": {**ops["monitoring"], "rules": {**ops["monitoring"]["rules"], **extra}}}  # noqa: E731
    policies.check(with_rules(**PEOPLE))
    policies.check(with_rules(lower_misses=6))
    policies.check(with_rules(score_ratio_warning=1.2, score_ratio_critical=1.5, coverage_drop=0.1))
    with pytest.raises(ValueError, match="needs both psi_warning and psi_critical"):
        policies.check(with_rules(psi_warning=0.1))
    # No level that can never be seen: today's warning at 1.5 times lay above the critical level that was measured.
    for pair in ({"score_ratio_warning": 1.5, "score_ratio_critical": "validation_max"}, {"score_ratio_warning": 1.5, "score_ratio_critical": 1.4}, {"coverage_drop": "validation_p95", "coverage_drop_critical": 0.2}):
        with pytest.raises(ValueError, match="may never be reached"):
            policies.check(with_rules(**pair))
    for unknown in ({"another": 1}, *([] if kind == "pool" else [{"upper_misses": 7}])):
        with pytest.raises(ValueError, match="has no use for"):
            policies.check(with_rules(**unknown))
    with pytest.raises(ValueError, match="another_window"):
        policies.check({**ops, "monitoring": {**ops["monitoring"], "another_window": 7}})
    answers = lambda *given: {**ops, "simulation": {**ops["simulation"], "answers": [*given]}}  # noqa: E731
    policies.check(answers({"day": "2018-07-01", "unknown": True, "by": "lan"}))
    for wrong in ({"day": "2018-07-01", "unknown": True}, {"day": "2018-07-01", "unknown": False, "by": "lan"}, {"day": "2018-07-01", "unknown": True, "by": " "}):
        with pytest.raises(ValueError, match="simulation.answers"):
            policies.check(answers(wrong))


def test_equal_up_to_rounding_is_a_tie():
    a, b = (reference.pinball_daily([100], [q], Q)[0] for q in ([86, 99, 99], [91, 98, 99]))
    assert a != b and not policies.lower(a, b) and not policies.lower(b, a)
    assert policies.lower(4.99, 5) and not policies.lower(5, 5) and not policies.lower(0, 0) and policies.lower(0, 1)


def test_valid_forecast():
    assert policies.valid([[1, 2, 3]]) and policies.valid([0, 0, 3])
    for bad in ([1, 2], [1, np.nan, 3], [1, 2, np.inf], [2, 1, 3]):
        assert not policies.valid(bad)


# --- policies A and B -------------------------------------------------------------------------------------------------
def test_once_never_changes_its_model_or_its_interval(make):
    ctx = make("once", 25)
    nights(ctx, 25)
    assert [(e, n) for e, n, _ in happened(ctx)] == [("train", 0), ("promote", 0)]
    assert_equal_to_replay(ctx)
    assert all(r["served_upper"] is None for r in ctx.store.query("SELECT served_upper FROM forecasts"))


@pytest.mark.parametrize("kind, shown_as_made", [("checked", True), ("adjusted", False)])
def test_the_rungs_between_a_and_b_look_at_the_data_and_never_fit_again(make, kind, shown_as_made):
    """S1 has the forecasts of A to the last digit where no value is wrong, S2 those with the interval step alone."""
    ctx, plain = make(kind, 25, missing=[day(8)]), make("once", 25, missing=[day(8)], name="plain")
    for c in (ctx, plain):
        nights(c, 25)
    assert [(e, n) for e, n, _ in happened(ctx) if e != "value_confirmed"] == [("train", 0), ("promote", 0)]
    assert [(n, d["day"]) for _, n, d in happened(ctx, "value_confirmed")] == [(9, str(day(8).date()))] and not happened(plain, "value_confirmed")
    assert_equal_to_replay(ctx)
    pd.testing.assert_frame_equal(served(ctx)[reference.RAW], served(plain)[reference.RAW])
    assert (served(ctx)[reference.SERVED].to_numpy() == served(ctx)[reference.RAW].to_numpy()).all() == shown_as_made


@pytest.mark.parametrize("kind", ["checked", "adjusted"])
def test_the_rungs_between_a_and_b_stop_like_b(make, kind):
    y = demand(12)
    y.loc[day(5)] = 0
    ctx = make(kind, 12, y=y)
    nights(ctx, 6)
    with pytest.raises(policies.UnusualValue):
        run_day(ctx, day(6))


def test_each_rung_has_exactly_its_own_parts(make):
    checked, adjusted = (yaml.safe_load(open(make.config(kind, 20, name=kind))) for kind in ("checked", "adjusted"))
    policies.check(checked), policies.check(adjusted)
    for wrong in ({**checked, "calibration": adjusted["calibration"]}, {**adjusted, "calibration": None}, {**checked, "policy": {**checked["policy"], "cadence_days": 9}}):
        with pytest.raises(ValueError):
            policies.check(wrong)


def test_scheduled_refits_exactly_on_the_calendar_and_trains_on_every_scored_day(make):
    ctx = make("scheduled", 25, missing=[day(8)], cadence_days=9)
    nights(ctx, 25)
    fits = happened(ctx, "train")
    assert [n for _, n, _ in fits] == [0, 9, 18] and [e for e, _, _ in happened(ctx)].count("promote") == 1
    trained = [ctx.registry.client.get_run(ctx.registry.run_metadata[d["version"]]["run_id"]).data.params for _, _, d in fits]
    assert [p["train_end"] for p in trained] == [str(day(n).date()) for n in (-1, 7, 17)]  # night 8 has no real demand
    assert int(trained[2]["n_train"]) - int(trained[1]["n_train"]) == 9  # nights 9 to 17
    flush_run_outcomes(ctx, strict=True)
    version = ctx.registry.client.get_model_version("t", fits[1][2]["version"])
    assert version.tags["data_id"].endswith("d" * 8) and trained[1]["data_dvc_md5"] == "d" * 32
    assert f"Học từ đầu trên toàn bộ lịch sử đủ điều kiện trước {day(9).date()}" in version.description
    assert "loại 10 ngày thiếu đầu vào và 1 ngày còn lại thiếu nhãn" in version.description
    used = {r["target_date"]: r["model_version"] for r in ctx.store.query("SELECT * FROM forecasts")}
    assert [used[str(day(n).date())] for n in (8, 9, 17, 18)] == [fits[i][2]["version"] for i in (0, 1, 1, 2)]
    assert_equal_to_replay(ctx)


def test_every_version_keeps_the_evidence_of_the_first(make, tmp_path):
    """Protocol, change 47. Only the evaluation before the first model has files that a refit cannot have."""
    ctx = make("pool", 40, missing=[day(8)], cadence_days=9)
    nights(ctx, 40)
    client, kept = ctx.registry.client, {}
    for _, night, d in happened(ctx, "train"):
        run = client.get_model_version("t", d["version"]).run_id
        folder = tmp_path / "evidence" / d["version"]
        folder.mkdir(parents=True)
        client.download_artifacts(run, "", str(folder))
        manifest, params = json.loads((folder / "manifest.json").read_text())["files"], client.get_run(run).data.params
        assert all(hashlib.sha256((folder / name).read_bytes()).hexdigest() == f["sha256"] for name, f in manifest.items())
        kept[d["version"]] = set(manifest)
        said = json.loads((folder / "configuration.json").read_text())
        assert said["operations"]["policy"] == ctx.ops["policy"] and said["model"]["name"] == d["model"]
        # Equal scores go to the first model of the pool (protocol, change 40), and the keys of the file are sorted.
        assert said["model_pool_order"] == list(ctx.ops["policy"]["models"]) != sorted(ctx.ops["policy"]["models"])
        cutoff = pd.Timestamp(d.get("as_of", day(night)))
        assert params["fit_as_of"] == str(cutoff.date()) <= params["day"]
        assert (params["fit_method"], params["train_window"]) == ("from_scratch", "expanding")
        source = ctx.source_rows.index[ctx.source_rows.index < cutoff]
        assert params["source_start"] == str(FIRST.date()) and params["source_end"] == str(source[-1].date())
        assert int(params["n_source"]) == len(source)
        assert int(params["history_days"]) == (cutoff - FIRST).days
        assert int(params["excluded_features"]) == 10  # level_min_periods in this fixture
        assert int(params["excluded_labels"]) == int(cutoff > day(8))
        assert said["excluded_dates"] == ([str(day(8).date())] if cutoff > day(8) else [])
        assert json.loads((folder / "parameters.json").read_text()) == params and params["data_dvc_md5"] == "d" * 32
        table = pd.read_csv(folder / "training.csv")
        assert pd.DatetimeIndex(table.date).equals(source[10:])
        assert (len(table), table["date"].iloc[-1]) == (int(params["n_train"]), params["train_end"])
    first, *later = kept.values()
    of_the_evaluation = {"evaluation-attempt.json", "fold-models.zip", "inputs.csv", "predictions.csv", "evaluation.png"}
    assert first >= {"training.csv", "configuration.json", "model.json", "environment.json", "parameters.json"}
    assert later and all(files == first - of_the_evaluation for files in later)
    assert {d["role"] for _, _, d in happened(ctx, "train") if "role" in d} == {"champion", "challenger (shadow)"}


def test_older_training_runs_keep_their_record_without_inventing_missing_counts(make, monkeypatch):
    monkeypatch.setattr("bloodcast.ops.evidence.fit_params", lambda *args: {})
    ctx = make("scheduled", 2)
    nights(ctx, 1)
    flush_run_outcomes(ctx, strict=True)
    version = ctx.registry.client.get_model_version("t", "1")
    assert "history_days" not in ctx.registry.client.get_run(version.run_id).data.params
    assert "Học dữ liệu từ" in version.description and "ngày thiếu đầu vào" not in version.description


@pytest.mark.parametrize("stops_at", [1, 2])  # the first model, and a refit
def test_a_registered_version_always_has_its_files(make, monkeypatch, stops_at):
    """Stopped while the files are written: MLflow must not have a version without them, not even an abandoned one."""
    publish, calls = registry.publish, []

    def stops(*args):
        calls.append(args)
        if len(calls) == stops_at:
            raise KeyboardInterrupt("the machine went down")
        return publish(*args)

    monkeypatch.setattr(registry, "publish", stops)
    client = mlflow.MlflowClient
    versions = lambda: {str(v.version): {f.path for f in client().list_artifacts(v.run_id)} for v in client().search_model_versions("name='t'")}  # noqa: E731
    if stops_at == 1:
        with pytest.raises(KeyboardInterrupt):
            make("scheduled", 7, cadence_days=3)
        assert versions() == {}
        return
    ctx = make("scheduled", 7, cadence_days=3)
    nights(ctx, 3)
    with pytest.raises(KeyboardInterrupt):
        run_day(ctx, day(3))
    assert set(versions()) == {"1"}
    nights(ctx, 7, since=3)
    assert set(versions()) == {"1", "2", "3"} and all({"manifest.json", "training.csv", "configuration.json"} <= files for files in versions().values())
    assert not ctx.store.get_state().get("abandoned_versions")
    for v in client().search_model_versions("name='t'"):  # what log_model did before, when it registered the model itself
        assert v.source.startswith("models:/m-") and client().get_run(v.run_id).data.metrics["version"] == int(v.version)
        links = json.loads(client().get_logged_model(v.source.removeprefix("models:/")).tags["mlflow.modelVersions"])
        assert [str(x["version"]) for x in links] == [str(v.version)]


def test_no_version_of_private_data_has_a_file_with_days(make, monkeypatch):
    ctx = make("scheduled", 7, cadence_days=3)
    ctx.save_bundles = False  # daily.load_context: private data whose files could end up outside the private folder
    nights(ctx, 7)
    later = [ctx.registry.client.get_model_version("t", d["version"]).run_id for _, _, d in happened(ctx, "train")][1:]
    assert len(later) == 2 and not any(ctx.registry.client.list_artifacts(run) for run in later)


def test_an_invalid_refit_keeps_the_version_in_use(make, monkeypatch):
    ctx = make("scheduled", 16, cadence_days=5)
    nights(ctx, 5)
    predict, first = ctx.registry.predict, happened(ctx, "train")[0][2]["version"]
    broken = str(int(first) + 1)
    monkeypatch.setattr(ctx.registry, "predict", lambda v, f: np.full((len(f), 3), np.nan) if v == broken else predict(v, f))
    nights(ctx, 11, since=5)
    (_, night, details), = happened(ctx, "refit_invalid")
    assert (night, details["version"], details["replaced"]) == (5, broken, first)
    used = [r["model_version"] for r in ctx.store.query("SELECT * FROM forecasts ORDER BY target_date")]
    assert used == [first] * 10 + [str(int(first) + 2)]


@pytest.mark.parametrize("kind", ["once", "scheduled"])
@pytest.mark.parametrize("answer", [[1, np.nan, 3], [1, 2, np.inf], [2, 1, 3]])
def test_an_invalid_forecast_on_an_ordinary_night_stops_it(make, monkeypatch, kind, answer):
    ctx = make(kind, 9)
    nights(ctx, 3)
    predict, known = ctx.registry.predict, ctx.store.get_state()
    monkeypatch.setattr(ctx.registry, "predict", lambda v, f: np.array([answer], dtype=float))
    with pytest.raises(policies.InvalidForecast, match="No forecast was issued"):
        run_day(ctx, day(3))
    assert ctx.store.get_state() == known and len(ctx.store.query("SELECT * FROM forecasts")) == 3
    monkeypatch.setattr(ctx.registry, "predict", predict)
    nights(ctx, 5, since=3)


# --- policy C ---------------------------------------------------------------------------------------------------------
LONG = 100


@pytest.mark.parametrize("window", [4, 24])
def test_a_comparison_window_of_its_own(make, window):
    ctx = make("pool", 50, missing=[day(12)], comparison_days=window)
    nights(ctx, 50)
    mine = assert_equal_to_replay(ctx)
    first = next(n for e, n in mine if e == "comparison")
    opened = np.flatnonzero(served(ctx)["alert_open"])
    # A long window waits until operation has that many scored days (one night has none), and never reaches into the warm-up.
    assert opened[0] < 25 and first == (opened[0] if window == 4 else opened[opened >= 25][0])


def test_pool_equals_the_replay_over_several_switches_and_records_each_decision(make):
    ctx = make("pool", LONG)
    nights(ctx, LONG)
    mine = assert_equal_to_replay(ctx)
    count = pd.Series([e for e, _ in mine]).value_counts()
    assert count["switch"] >= 2 and count["comparison"] > count["proposal"]  # also a comparison that found nothing better
    compared = [n for e, n in mine if e == "comparison"]
    assert min(np.diff(compared)) >= RULES["recheck_days"]
    refits, shadows = {n for _, n, d in happened(ctx, "train") if d["reason"] == "calendar"}, []
    for (e, a), (f, b) in zip(mine, mine[1:]):
        if e == "proposal":
            shadows.append((a, b))
    assert any(a < r < b for a, b in shadows for r in refits)  # a refit day inside a shadow
    # and an alert, its comparison and its switch, all strictly between two refits
    assert any(not any(a <= r <= b for r in refits) for a, b in shadows if dict((n, e) for e, n in mine if e in ("switch", "rejection"))[b] == "switch")

    flush_run_outcomes(ctx, strict=True)
    client = ctx.registry.client
    everything = client.search_runs([client.get_experiment_by_name("t-decisions").experiment_id], max_results=1000)
    runs = [r for r in everything if r.data.tags["run_type"] == "decision step"]
    assert len(runs) == len(mine)
    look = next(r for r in runs if r.data.tags["decision_type"] == "comparison")
    assert {"pinball_in_use", "pinball_candidate", "misses", "alert_level", "fits"} <= set(look.data.metrics)
    assert look.data.params["data_dvc_md5"] == "d" * 32 and look.data.tags["outcome"].endswith(("proposed", "better model"))
    ctx.store.set_state({"last_policy_row": 0})  # a crash before the last commit publishes nothing twice
    policies.publish(ctx, lineage.Decisions(ctx.store), {})
    assert len(client.search_runs(runs[0].info.experiment_id, max_results=1000)) == len(everything)


@pytest.mark.parametrize("gap", [22, 40])
def test_pool_equals_the_replay_with_a_day_that_has_no_demand(make, gap):
    ctx = make("pool", 62, missing=[day(gap)])
    nights(ctx, 62)
    mine = assert_equal_to_replay(ctx)
    assert "switch" in dict(mine)
    assert str(day(gap).date()) not in {r["date"] for r in ctx.store.query("SELECT date FROM monitoring")}


def test_a_candidate_that_loses_its_shadow_is_rejected(make):
    ctx = make("pool", 62, margin_percent=95)  # a margin nobody reaches
    nights(ctx, 62)
    mine = assert_equal_to_replay(ctx)
    assert "rejection" in dict(mine) and "switch" not in dict(mine)
    assert set(served(ctx)["model"]) == {"weekly"}


def test_without_a_shadow_the_switch_is_immediate(make):
    ctx = make("pool", 40, shadow_days=0)
    nights(ctx, 40)
    mine = assert_equal_to_replay(ctx)
    assert "switch" in dict(mine) and dict(mine)["switch"] in [n for e, n in mine if e == "proposal"]


def test_models_that_tie_up_to_rounding_go_by_their_order(make, monkeypatch):
    """Losses 1 + 1e-14 and 1: the exact minimum took the second model, the replay the first."""
    ctx = make("pool", 40)
    scores = iter([2.0, 1 + 1e-14, 1.0])
    monkeypatch.setattr(ctx.scorer, "period", lambda f: next(scores, 1.0))
    nights(ctx, 33)
    details = next(d for e, _, d in happened(ctx) if e == "comparison")
    assert list(details["scores"].values()) == [2.0, 1 + 1e-14, 1.0] and details["decision"] == "propose average"
    assert reference.lowest({m: v for m, v in details["scores"].items() if m != "weekly"})[0] == "average"
    # What each fit of the comparison learned from is kept: the study checks these days.
    assert len(details["learned"]) == details["fits"] >= len(POOL) and all(last < first for _, first, last in details["learned"]) and "invalid_fits" not in details


def test_a_restart_in_the_middle_of_a_shadow_changes_nothing(make):
    whole = make("pool", 45)
    nights(whole, 45)
    begun = next(n for e, n, _ in happened(whole, "proposal"))
    parts = make("pool", 45, name="u")
    nights(parts, begun + 3)
    assert parts.store.get_state()["challenger"]
    path = f"{parts.ops['store_dir']}/ops.yaml"
    parts.store.close()
    again = load_context(path)
    parts.store = again.store  # closed by the fixture
    again.data_version = whole.data_version
    again.defer_outcomes = True
    nights(again, 45, since=begun + 3)
    a, b = _dump(whole.store), _dump(again.store)
    for rows in (*a.values(), *b.values()):
        for r in rows:
            r.pop("config_sha256", None)
            if "details" in r:
                r["details"] = {k: v for k, v in json.loads(r["details"]).items() if k not in ("fit_seconds", "warm_up_seconds")}
    assert a == b


def test_no_night_uses_its_own_day_or_a_later_one(make):
    y = demand(45)
    seen = make("pool", 45, y=y)
    nights(seen, 45)
    begun = next(n for e, n, _ in happened(seen, "proposal"))
    for T in (begun, begun + RULES["shadow_days"]):  # the comparison and the switch
        other = y.copy()
        other.loc[day(T):] = 500
        blind = make("pool", 45, y=other, name=f"v{T}")
        nights(blind, T + 1)
        pd.testing.assert_frame_equal(served(seen).iloc[: T + 1], served(blind))
        assert [(e, n) for e, n, _ in happened(blind)] == [(e, n) for e, n, _ in happened(seen) if n <= T]


def test_a_candidate_without_a_valid_forecast_starts_no_shadow(make, monkeypatch):
    ctx = make("pool", 40)
    predict = ctx.registry.predict
    first = ctx.store.get_state()["champion"]
    monkeypatch.setattr(ctx.registry, "predict", lambda v, f: predict(v, f) if v == first else predict(v, f)[:, ::-1] + np.array([2, 1, 0]))
    nights(ctx, 33)
    assert [e for e, _, _ in happened(ctx)][-3:] == ["comparison", "train", "refit_invalid"]
    assert ctx.store.get_state()["challenger"] is None and set(served(ctx)["model"]) == {"weekly"}


def test_the_usual_loop_never_enters_the_policy_step(tmp_path, monkeypatch):
    import test_daily

    source = test_daily.ops_config
    fixture = getattr(source, "__wrapped__", None) or source.__pytest_wrapped__.obj
    started = fixture(tmp_path)
    path, _ = next(started)
    for name in ("check", "check_features", "look_at_newest", "record_inputs", "step", "publish", "first_fit"):
        monkeypatch.setattr(policies, name, lambda *a, **k: pytest.fail("the policy step ran without a policy"))
    ctx = load_context(path)
    bootstrap(ctx, "2019-01-01")
    run_day(ctx, "2019-01-01")
    assert "last_comparison" not in ctx.store.get_state() and "last_policy_row" not in ctx.store.get_state()
    params = ctx.registry.client.get_run(ctx.store.get_state()["runs"]["1"]["run_id"]).data.params
    assert "data_dvc_md5" not in params  # no version is known here, so none is claimed
    ctx.data_version = {"dvc_md5": "e" * 32, "size": 1, "sha256": "s", "file": "f"}
    ctx.ops["retraining"]["gate"]["tolerance"] = 50.0
    version = propose_challenger(ctx, {**ctx.ops["model"], "columns": ["lag_1", "lag_7"]})["challenger"]
    params = ctx.registry.client.get_run(ctx.store.get_state()["runs"][version]["run_id"]).data.params
    assert params["data_dvc_md5"] == "e" * 32 and ctx.registry.client.get_model_version(ctx.registry.name, version).tags["data_id"].endswith("e" * 8)
    ctx.store.close()
    next(started, None)


@pytest.mark.parametrize("kind", ["once", "checked", "scheduled", "pool"])
def test_every_policy_measures_the_shift_of_demand_without_acting_on_it(make, monkeypatch, kind):
    """PSI is stored once a week. Whatever it is, forecasts, decisions and alerts stay the same."""
    from bloodcast.ops import daily

    seen = []
    for name, found in (("a", 0.5), ("b", 99.0)):
        monkeypatch.setattr(daily, "psi", lambda *_, found=found: found)
        ctx = make(kind, 40, name=name)
        nights(ctx, 40)
        checks = ctx.store.query("SELECT DISTINCT psi_checked_date, psi_demand FROM incident_history WHERE psi_demand IS NOT NULL")
        assert len(checks) >= 3 and {c["psi_demand"] for c in checks} == {found}
        seen.append([ctx.store.query(q) for q in (
            "SELECT target_date, role, lower, forecast, upper, served_lower, served_upper FROM forecasts ORDER BY target_date, role",
            "SELECT date, event, model_version FROM model_events ORDER BY rowid", "SELECT date, rule, level FROM alerts", "SELECT incidents FROM incident_history ORDER BY forecast_date")])
    assert seen[0] == seen[1]
