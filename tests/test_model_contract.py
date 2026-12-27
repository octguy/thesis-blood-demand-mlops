"""Unit and lifecycle tests for per-model feature contracts and heterogeneous challengers (synthetic data only)."""

from __future__ import annotations

import mlflow
import numpy as np
import pandas as pd
import pytest
from sklearn.preprocessing import StandardScaler
import yaml

from bloodcast.backtest import rolling_origin, rolling_origin_quantiles
from bloodcast.features import build_features
from bloodcast.models import (
    GradientBoostingModel,
    LassoResidualQuantileModel,
    make_model,
    model_quantile,
    quantile_member_specs,
    quantile_model_spec,
)
from bloodcast.ops.daily import (
    bootstrap,
    catch_up,
    load_context,
    propose_challenger,
    run_day,
)
from bloodcast.ops.registry import Registry
from bloodcast.ops.candidates import candidate_from_config, validate_candidate
from bloodcast.sources import MONTHS, WEEKDAYS


def test_named_contract_requires_approval_and_preserves_legacy_specs():
    spec = {"kind": "lightgbm", "columns": ["lag_1"]}
    assert candidate_from_config(spec) == candidate_from_config({"model": spec}) == spec
    catalog = {"candidates": {"lag_variant": spec}}
    with pytest.raises(ValueError, match="candidate_name"):
        candidate_from_config(catalog)
    with pytest.raises(ValueError, match="approved"):
        candidate_from_config(catalog, "lag_variant")
    spec["status"] = "proposed"
    with pytest.raises(ValueError, match="approved"):
        validate_candidate(spec, ["lag_1"])
    spec["status"] = "approved"
    assert candidate_from_config(catalog, "lag_variant") == {
        **spec,
        "name": "lag_variant",
    }
    for kind in ("residual_quantile", "seasonal_naive", "ets"):
        validate_candidate({"kind": kind}, [])
    validate_candidate(
        {"kind": "lightgbm", "columns": ["dev_lag_1"], "target_anchor": "level_90", "status": "approved"},
        ["dev_lag_1", "level_90"],
    )
    with pytest.raises(ValueError, match="target_anchor"):
        validate_candidate(
            {"kind": "lightgbm", "columns": ["dev_lag_1"], "target_anchor": "missing", "status": "approved"},
            ["dev_lag_1"],
        )


@pytest.mark.parametrize(
    "columns", [None, [], "lag_1", ["lag_1", "lag_1"], [""], [1], ["y"], ["lag_9"]]
)
def test_proposal_rejects_invalid_columns_before_gate(columns):
    from types import SimpleNamespace

    ctx = SimpleNamespace(ops={}, frame=pd.DataFrame(columns=["lag_1", "y"]))
    spec = {"kind": "xgboost"}
    if columns is not None:
        spec["columns"] = columns
    with pytest.raises(ValueError, match="columns"):
        propose_challenger(ctx, spec)


def _synthetic_frame(n_days: int = 240, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n_days, freq="D")
    holidays = [
        {"name": "hol1", "start": "2024-02-12", "end": "2024-02-16"},
        {"name": "hol2", "start": "2024-06-03", "end": "2024-06-07"},
    ]
    in_hol = np.zeros(n_days, dtype=int)
    for h in holidays:
        in_hol |= ((idx >= h["start"]) & (idx <= h["end"])).astype(int)
    y = np.zeros(n_days, dtype=float)
    y[0] = 35.0
    for i in range(1, n_days):
        base = 38.0
        if idx[i].day_of_week == 5:
            base = 24.0
        elif idx[i].day_of_week == 6:
            base = 16.0
        elif in_hol[i]:
            base = 18.0
        y[i] = max(1.0, 0.75 * base + 0.25 * y[i - 1] + rng.normal(0.0, 2.0))
    return build_features(
        pd.Series(y, index=idx),
        None,
        {
            "lags": [1, 7],
            "rolling_windows": [7],
            "rolling_sums": [7],
            "weekday_indicators": True,
            "holiday_indicators": True,
            "holidays": holidays,
        },
    )


def test_models_enforce_column_contract_and_ignore_extra_columns():
    frame = _synthetic_frame(180)
    tr, te = frame.iloc[:-20], frame.iloc[-20:]
    cols = ["weekday_Saturday", "weekday_Sunday", "holiday_x_weekday"]

    gb = GradientBoostingModel(
        "gb",
        {"max_iter": 15, "loss": "quantile", "quantile": 0.5, "random_state": 0},
        columns=cols,
    )
    gb.fit(tr)
    assert gb.required_columns == cols
    # Extra columns in serving frame are cleanly ignored; missing required column fails explicitly.
    pred_full = gb.predict(te)
    pred_narrow = gb.predict(te[cols])
    np.testing.assert_allclose(pred_full, pred_narrow)
    with pytest.raises(ValueError, match="Thiếu cột feature bắt buộc"):
        gb.predict(te.drop(columns=["weekday_Sunday"]))

    lasso = LassoResidualQuantileModel(
        "lasso",
        [0.1, 0.5, 0.9],
        params={"cv_splits": 2, "n_alphas": 7, "max_iter": 5000},
        columns=["lag_1", "roll_sum_7", "holiday_x_weekday"],
    ).fit(tr)
    assert lasso.required_columns == ["lag_1", "roll_sum_7", "holiday_x_weekday"]
    q = lasso.predict(te)
    assert q.shape == (len(te), 3)
    assert (
        np.all(q >= 0.0) and np.all(q[:, 0] <= q[:, 1]) and np.all(q[:, 1] <= q[:, 2])
    )
    np.testing.assert_allclose(q, lasso.predict(te[lasso.required_columns]))
    with pytest.raises(ValueError, match="Thiếu cột feature bắt buộc"):
        lasso.predict(te.drop(columns=["roll_sum_7"]))

    # Empty columns list falls back to historical quantiles cleanly.
    empty = LassoResidualQuantileModel("empty", [0.1, 0.5, 0.9], columns=[]).fit(tr)
    assert empty.required_columns == []
    qe = empty.predict(te)
    assert (
        qe.shape == (len(te), 3)
        and np.all(qe[:, 0] <= qe[:, 1])
        and np.all(qe[:, 1] <= qe[:, 2])
    )

    # Target column 'y' cannot be listed as a feature contract column.
    with pytest.raises(ValueError, match="'y'"):
        GradientBoostingModel("bad", columns=["y"]).fit(tr)


@pytest.mark.parametrize("kind", ["lasso_resq", "ridge_resq", "elasticnet_resq"])
def test_linear_resq_scaler_fits_inside_inner_cv_splits(monkeypatch, kind):
    dates = pd.date_range("2024-01-01", periods=60, freq="D")
    tr = pd.DataFrame(
        {"trend_x": np.arange(60.0), "y": np.arange(60.0) + 5.0}, index=dates
    )
    fitted = []
    original = StandardScaler.fit

    def record_fit(self, values, *args, **kwargs):
        fitted.append(tuple(np.asarray(values)[:, 0]))
        return original(self, values, *args, **kwargs)

    monkeypatch.setattr(StandardScaler, "fit", record_fit)
    base = {
        "kind": kind,
        "params": {"cv_splits": 2, "n_alphas": 5, "max_iter": 2000},
        "columns": ["trend_x"],
    }
    model = make_model(quantile_model_spec(base, [0.1, 0.5, 0.9])).fit(tr)
    assert type(model.pipe_[-1]).__name__.lower() == kind.removesuffix("_resq")
    assert set(fitted[:-1]) == {tuple(range(20)), tuple(range(40))}
    assert fitted[-1] == tuple(range(60))
    np.testing.assert_allclose(model.pipe_.named_steps["scaler"].mean_, [29.5])


def test_direct_quantile_regression_fits_different_slopes():
    # The conditional median stays at 10 while the spread increases with x.
    x = np.repeat(np.arange(1, 8), 3)
    frame = pd.DataFrame({"x": x, "y": 10 + x * np.tile([-1, 0, 1], 7)})
    base = {"kind": "quantile_regression", "columns": ["x"]}
    qs = [0.1, 0.5, 0.9]
    assert [model_quantile(s) for s in quantile_member_specs(base, qs)] == qs
    model = make_model(quantile_model_spec(base, qs)).fit(frame)
    pred = model.predict(pd.DataFrame({"x": [2, 5]}))
    np.testing.assert_allclose(pred, [[8, 10, 12], [5, 10, 15]])


@pytest.mark.parametrize(
    "kind,objective,level",
    [
        ("lightgbm", "quantile", "alpha"),
        ("xgboost", "reg:quantileerror", "quantile_alpha"),
    ],
)
def test_native_tree_quantiles_use_requested_levels(kind, objective, level):
    qs = [0.15, 0.5, 0.85]
    base = {"kind": kind, "params": {"n_estimators": 10}, "columns": ["lag_1"]}
    members = quantile_member_specs(base, qs)
    assert [model_quantile(spec) for spec in members] == qs
    model = make_model(quantile_model_spec(base, qs))
    for member, q in zip(model.members, qs, strict=True):
        params = member.model.get_params()
        assert params["objective"] == objective and params[level] == q
    frame = _synthetic_frame(100)
    result = rolling_origin_quantiles(
        frame, quantile_model_spec(base, qs), "2024-03-01", 20
    )
    assert result.index.equals(frame.loc["2024-03-01":].index)
    assert np.isfinite(result[qs]).all().all()
    assert (result[qs[0]] < result[qs[-1]]).any()


def test_rolling_origin_quantiles_matches_legacy_loop_and_supports_lasso_resq():
    frame = _synthetic_frame(200)
    quantiles = [0.1, 0.5, 0.9]
    gb_cfg = {
        "kind": "gradient_boosting",
        "params": {"max_iter": 15, "random_state": 0},
        "columns": ["weekday_Saturday", "weekday_Sunday", "holiday_x_weekday"],
    }
    unified = rolling_origin_quantiles(
        frame, quantile_model_spec(gb_cfg, quantiles), "2024-06-01", 14
    )
    legacy_parts = [
        rolling_origin(frame, s, "2024-06-01", 14).set_index("date")["y_pred"]
        for s in quantile_member_specs(gb_cfg, quantiles)
    ]
    legacy = np.sort(np.column_stack(legacy_parts), axis=1)
    np.testing.assert_allclose(unified[quantiles].to_numpy(), legacy)

    lasso_cfg = {
        "kind": "lasso_resq",
        "params": {"cv_splits": 2, "n_alphas": 7, "max_iter": 5000},
        "columns": ["lag_1", "roll_sum_7", "holiday_x_weekday"],
    }
    lasso_bt = rolling_origin_quantiles(
        frame, quantile_model_spec(lasso_cfg, quantiles), "2024-06-01", 14
    )
    assert list(lasso_bt.columns) == [*quantiles, "y_true"]
    assert np.all(lasso_bt[0.1] <= lasso_bt[0.5]) and np.all(
        lasso_bt[0.5] <= lasso_bt[0.9]
    )


def test_quantile_calendar_excludes_imputed_labels_and_rejects_invalid_dates():
    dates = pd.date_range("2024-01-01", periods=6)
    frame = pd.DataFrame({"y": [10, 1000, 20, 30, 40, 50]}, index=dates)
    spec = quantile_model_spec(
        {"kind": "residual_quantile", "base": "weekday_avg"}, [0.5]
    )
    result = rolling_origin_quantiles(
        frame, spec, "2024-01-04", 3, test_end="2024-01-05", exclude_train={dates[1]}
    )
    # Both weekdays are unseen. The fallback mean excludes the imputed 1000.
    assert result.index.equals(dates[3:5])
    np.testing.assert_allclose(result[0.5], [15, 15])
    for invalid in (dates[[3, 3]], dates[[4, 3]], dates[[2]], dates[[5]], dates[:0]):
        with pytest.raises(ValueError, match="Evaluation dates"):
            rolling_origin_quantiles(
                frame,
                spec,
                "2024-01-04",
                3,
                test_end="2024-01-05",
                evaluation_dates=invalid,
            )


@pytest.mark.parametrize(
    "kind",
    [
        "lasso_resq",
        "ridge_resq",
        "elasticnet_resq",
        "quantile_regression",
        "lightgbm",
        "xgboost",
    ],
)
def test_registry_enforces_narrow_column_contract_after_mlflow_reload(tmp_path, kind):
    frame = _synthetic_frame(160)
    tr, te = frame.iloc[:-15], frame.iloc[-15:]
    old_uri = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(f"sqlite:///{tmp_path / 'mlflow.db'}")
    mlflow.create_experiment(
        "contract-test", artifact_location=str(tmp_path / "artifacts")
    )
    mlflow.set_experiment("contract-test")
    try:
        reg = Registry("contract_model")
        cols = ["lag_1", "weekday_Saturday", "weekday_Sunday"]
        spec = quantile_model_spec(
            {
                "kind": kind,
                "params": {}
                if kind in ("quantile_regression", "lightgbm", "xgboost")
                else {"cv_splits": 2, "n_alphas": 7, "max_iter": 3000},
                "columns": cols,
            },
            [0.1, 0.5, 0.9],
        )
        ver = reg.train_and_register(
            tr, spec, "2024-05-20", {"reason": "contract_check"}
        )
        mv = reg.client.get_model_version("contract_model", ver)
        params = reg.client.get_run(mv.run_id).data.params
        from bloodcast.tracking import algorithm, model_name
        assert (params["model_kind"], params["selected_columns"]) == (model_name(algorithm(kind)), ",".join(cols))

        pred_mem = reg.predict(ver, te)
        assert pred_mem.shape == (len(te), 3)
        assert (pred_mem >= 0).all() and (np.diff(pred_mem, axis=1) >= 0).all()
        np.testing.assert_allclose(pred_mem, reg.predict(ver, te[cols]))
        # Fresh Registry forces loading MLflow pyfunc from disk (simulating container restart).
        reg2 = Registry("contract_model")
        pred_reloaded = reg2.predict(ver, te)
        np.testing.assert_allclose(pred_mem, pred_reloaded)
        with pytest.raises(ValueError, match="Thiếu cột feature bắt buộc"):
            reg2.predict(ver, te.drop(columns=["weekday_Sunday"]))
    finally:
        mlflow.set_tracking_uri(old_uri)


def _fake_zenodo_csv(path, start="2017-01-01", end="2019-03-15", seed=3):
    rng = np.random.default_rng(seed)
    d = pd.date_range(start, end, freq="D")
    y = np.zeros(len(d), dtype=float)
    y[0] = 35.0
    for i in range(1, len(d)):
        base = (
            42.0 if d[i].day_of_week < 5 else (26.0 if d[i].day_of_week == 5 else 15.0)
        )
        y[i] = max(2.0, 0.7 * base + 0.3 * y[i - 1] + rng.normal(0.0, 1.8))
    d1 = np.round(0.3 * y).astype(int)
    d2 = np.maximum(0, np.round(y).astype(int) - d1)
    raw = pd.DataFrame(
        {
            **{
                w: ((d.day_of_week + 1) % 7 == i).astype(int)
                for i, w in enumerate(WEEKDAYS)
            },
            **{m: (d.month == i + 1).astype(int) for i, m in enumerate(MONTHS)},
            **{
                f"Y{yr}": (d.year == yr).astype(int)
                for yr in range(d.year.min(), d.year.max() + 1)
            },
            "MaxTemp": 25 + rng.normal(0, 2, len(d)),
            "MinTemp": 18 + rng.normal(0, 2, len(d)),
            "rainy": rng.integers(0, 2, len(d)),
            "D1": d1,
            "D2": d2,
        }
    )
    raw.to_csv(path, index=False)


@pytest.mark.parametrize("kind", ["lasso_resq", "lightgbm", "xgboost"])
def test_heterogeneous_challenger_shadow_promotion_and_restart(tmp_path, kind):
    """Bootstrap a weak 1-col GBDT champion, propose a richer challenger with different columns,
    restart mid-shadow, and verify promotion updates champion_spec cleanly."""
    _fake_zenodo_csv(tmp_path / "fake.csv")
    holidays = [
        {"name": "ny", "start": "2018-01-01", "end": "2018-01-02"},
        {"name": "ny2", "start": "2019-01-01", "end": "2019-01-02"},
    ]
    pipe = {
        "models": [],
        "source": {
            "name": "zenodo_platelet",
            "path": str(tmp_path / "fake.csv"),
            "start_date": "2017-01-01",
        },
        "features": {
            "lags": [1, 7],
            "rolling_windows": [7],
            "rolling_sums": [7],
            "weekday_indicators": True,
            "holiday_indicators": True,
            "holidays": holidays,
            "exogenous": [],
            "same_day_exogenous": False,
        },
    }
    (tmp_path / "pipe.yaml").write_text(yaml.safe_dump(pipe), encoding="utf-8")
    # Deliberately weak champion so this test exercises the promotion branch.
    champion_cfg = {
        "kind": "gradient_boosting",
        "params": {"max_iter": 10, "random_state": 0},
        "columns": ["weekday_Monday"],
    }
    challenger_cfg = {
        "kind": kind,
        "params": {"cv_splits": 2, "n_alphas": 7, "max_iter": 5000}
        if kind == "lasso_resq"
        else {"n_estimators": 50, "random_state": 42},
        "columns": ["lag_1", "roll_sum_7", "weekday_Saturday", "weekday_Sunday"],
    }
    ops = {
        "pipeline_config": str(tmp_path / "pipe.yaml"),
        "target_series": "platelet_total",
        "quantiles": [0.1, 0.5, 0.9],
        "experiment": "hetero-test",
        "calibration": {"window_days": 28, "gamma": 0.01},
        "store_name": "h",
        "model": champion_cfg,
        "initial_validation": {"start": "2018-12-01", "end": "2018-12-31"},
        "simulation": {"start": "2019-01-01", "end": "2019-02-10"},
        "monitoring": {
            "window_days": 14,
            "psi_window_days": 28,
            "psi_bins": 5,
            "psi_reference_days": 180,
            "psi_every_days": 7,
            "rules": {
                "score_ratio_warning": 2.5,
                "coverage_drop": 0.4,
                "psi_warning": 0.5,
                "psi_critical": 0.9,
            },
        },
        "retraining": {
            "schedule_days": 90,
            "min_days_between": 7,
            "trigger_rules": [],
            "gate": {"days": 14, "refit_days": 7, "tolerance": 0.05},
            "shadow_days": 7,
        },
        "registered_model": "hetero_forecast",
        "store_dir": str(tmp_path / "ops"),
        "mlflow_tracking_uri": f"sqlite:///{tmp_path / 'mlflow.db'}",
    }
    cfg_path = tmp_path / "ops.yaml"
    cfg_path.write_text(yaml.safe_dump(ops), encoding="utf-8")

    old_uri = mlflow.get_tracking_uri()
    mlflow.set_tracking_uri(ops["mlflow_tracking_uri"])
    mlflow.create_experiment(
        "hetero-test", artifact_location=str(tmp_path / "artifacts")
    )
    try:
        ctx = load_context(str(cfg_path), reset=True, store_path=tmp_path / "h.db")
        bootstrap(ctx, "2019-01-01")
        st0 = ctx.store.get_state()
        assert st0["champion_spec"] == champion_cfg
        assert st0["ops_end"] == "2019-02-10"
        assert st0["shadow_days"] == 7
        assert set(champion_cfg["columns"]).issubset(set(st0["available_features"]))

        # Run 10 days so out-of-sample gate dates exist after champion_trained_until (2019-01-01).
        catch_up(ctx, "2019-01-10")
        res = propose_challenger(
            ctx, challenger_cfg, reason=f"watchlist_{kind}_proposal"
        )
        assert res["passed"] is True
        assert res["challenger"] is not None
        assert res["gate_days"] == 10
        assert ctx.registry.version_of("challenger") == res["challenger"]

        # Refuses a second proposal while shadow is still running.
        with pytest.raises(RuntimeError, match="Đang có challenger"):
            propose_challenger(ctx, challenger_cfg)

        # Run 3 days of shadow, close, reload fresh Context (forces MLflow pyfunc reload of both models), finish shadow.
        catch_up(ctx, "2019-01-13")
        ctx.store.close()
        ctx2 = load_context(str(cfg_path), store_path=tmp_path / "h.db")
        ctx2.imputed.add(pd.Timestamp("2019-01-13"))
        catch_up(ctx2, "2019-01-18")
        shadow = ctx2.store.get_state()
        # Seven calendar days have elapsed but only six outcomes are paired.
        assert shadow["challenger"] == res["challenger"]
        assert len(shadow["shadow_scores"]) == 6
        run_id = shadow["runs"][res["challenger"]]["run_id"]
        partial = ctx2.registry.client.get_run(run_id).data
        assert partial.tags["outcome"] == "on trial"
        assert partial.tags["decision_id"] in shadow["decision_runs"]
        assert partial.metrics["trial_nights_with_real_number"] == 6
        assert partial.metrics["trial_pinball"] == pytest.approx(
            sum(pair[1] for pair in shadow["shadow_scores"]) / 6
        )
        assert len(shadow["challenger_cal_scores"]) == res["gate_days"] + 6
        assert shadow["cal_scores"] != shadow["challenger_cal_scores"]
        run_day(ctx2, "2019-01-19")

        st = ctx2.store.get_state()
        assert st["challenger"] is None
        assert st["champion"] == res["challenger"]
        assert st["champion_spec"] == challenger_cfg
        decided = ctx2.registry.client.get_run(run_id).data
        assert decided.tags["outcome"] == "in service"
        decision = ctx2.registry.client.get_run(st["decision_runs"][decided.tags["decision_id"]]["run"]).data
        assert decision.tags["outcome"] == "promoted" and decision.tags["decided_on"] == "2019-01-19"
        assert st["shadow_trials"][-1]["to"] == "2019-01-18"
        assert decision.metrics["trial_nights_with_real_number"] == 7
        assert st["cal_scores"][:-1] == shadow["challenger_cal_scores"]
        assert not st["challenger_cal_scores"]
        assert ctx2.registry.version_of("champion") == res["challenger"]
        # The newly promoted champion must still forecast on its own columns.
        day_out = run_day(ctx2, "2019-01-20")
        fc = day_out["forecasts"]["champion"]
        assert fc["lower"] <= fc["forecast"] <= fc["upper"]
        ctx2.store.close()
    finally:
        mlflow.set_tracking_uri(old_uri)
