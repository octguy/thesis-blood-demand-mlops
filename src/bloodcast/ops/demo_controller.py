"""Interactive replay controller for the Dev sandbox database during live demos.

Strictly scoped to the configured Dev SQLite store — never touches the Production store.
Keeps the `daily.Context` (validated feature frame + MLflow model cache) warm in memory
so single-day stepping, fast-forward playback, jump-to-next-event, and cross-family
challenger proposals stay fast and responsive.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import threading
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from . import controls
from .daily import (
    Context,
    publish_aliases,
    bootstrap,
    flush_run_outcomes,
    load_context,
    propose_challenger,
    run_day,
)
from .store import Store

logger = logging.getLogger(__name__)

# Pre-approved cross-family demo presets using standard pipeline columns.
# Each entry explicitly declares `columns` and `status: approved` per `ops/candidates.py`.
DEMO_CANDIDATE_PRESETS: dict[str, dict[str, Any]] = {
    "ridge_resq": {
        "label": "Ridge + ResQ (Tuyến tính · 4 cột)",
        "description": "Hồi quy tuyến tính L2 + phân vị phần dư — khắc phục hạn chế ngoại suy của nhóm cây.",
        "spec": {
            "kind": "ridge_resq",
            "status": "approved",
            "lookback_days": 365,
            "params": {
                "cv_splits": 5,
                "n_alphas": 31,
                "alpha_min": 0.001,
                "alpha_max": 100.0,
            },
            "columns": ["roll_mean_7", "lag_1", "in_holiday", "dow"],
        },
    },
    "lasso_resq": {
        "label": "Lasso + ResQ (Tuyến tính · 4 cột)",
        "description": "Hồi quy tuyến tính L1 + phân vị phần dư, chọn trọng số thưa.",
        "spec": {
            "kind": "lasso_resq",
            "status": "approved",
            "lookback_days": 365,
            "params": {
                "max_iter": 100000,
                "cv_splits": 5,
                "n_alphas": 31,
                "alpha_min": 0.001,
                "alpha_max": 100.0,
            },
            "columns": ["roll_mean_7", "lag_1", "in_holiday", "dow"],
        },
    },
    "lightgbm": {
        "label": "LightGBM (Cây · 2 cột)",
        "description": "LightGBM quantile regression gọn nhẹ trên hai đặc trưng trễ ngắn hạn.",
        "spec": {
            "kind": "lightgbm",
            "status": "approved",
            "params": {
                "n_estimators": 100,
                "learning_rate": 0.05,
                "reg_lambda": 5.0,
                "random_state": 42,
                "n_jobs": 1,
                "num_leaves": 7,
                "min_child_samples": 5,
            },
            "columns": ["lag_1", "lag_7"],
        },
    },
    "xgboost": {
        "label": "XGBoost 3.4 (Cây · 2 cột)",
        "description": "XGBoost quantile regression (300 cây, min_child_weight=1).",
        "spec": {
            "kind": "xgboost",
            "status": "approved",
            "params": {
                "n_estimators": 300,
                "learning_rate": 0.05,
                "reg_lambda": 5.0,
                "random_state": 42,
                "n_jobs": 1,
                "tree_method": "hist",
                "max_leaves": 7,
                "grow_policy": "lossguide",
                "min_child_weight": 1,
            },
            "columns": ["lag_1", "lag_7"],
        },
    },
}


class DemoController:
    """Thread-safe controller for interactive day-by-day replay on a Dev SQLite DB."""

    def __init__(
        self,
        config_path: str | Path,
        dev_db_path: str | Path,
        seed_db_path: str | Path | None = None,
        prod_db_path: str | Path | None = None,
    ) -> None:
        self.config_path = str(config_path)
        self.dev_db_path = Path(dev_db_path).resolve()
        self.seed_db_path = Path(seed_db_path).resolve() if seed_db_path else None
        self.prod_db_path = Path(prod_db_path).resolve() if prod_db_path else None
        self._validate_paths()
        self._lock = threading.Lock()
        self._ctx: Context | None = None

    def _validate_paths(self) -> None:
        if self.prod_db_path is not None and self.dev_db_path == self.prod_db_path:
            raise ValueError(
                f"dev_db_path must not overlap prod_db_path: {self.dev_db_path}"
            )
        if self.seed_db_path is not None:
            if self.prod_db_path is not None and self.seed_db_path == self.prod_db_path:
                raise ValueError(
                    f"seed_db_path must not overlap prod_db_path: {self.seed_db_path}"
                )
            if self.seed_db_path == self.dev_db_path:
                raise ValueError(
                    f"seed_db_path must not overlap dev_db_path: {self.seed_db_path}"
                )

    def _close_unlocked(self) -> None:
        if self._ctx is not None:
            try:
                self._ctx.store.close()
            except Exception:
                logger.debug("Could not close previous Dev store before reset", exc_info=True)
            self._ctx = None

    @contextmanager
    def _borrow_ctx_unlocked(self):
        """Yield a warm Context with a thread-local SQLite Store closed cleanly on exit."""
        ctx = self._ensure_ctx_unlocked()
        store = Store(self.dev_db_path)
        prev_store = ctx.store
        ctx.store = store
        ctx.defer_outcomes = True
        try:
            publish_aliases(ctx)
            yield ctx
            flush_run_outcomes(ctx)
        finally:
            try:
                store.close()
            finally:
                ctx.store = prev_store

    def _require_seed_exists(self) -> Path:
        if self.seed_db_path is None:
            raise ValueError(
                "Reset requires a configured seed_db_path (BLOODCAST_DEV_SEED_DB) "
                "so existing MLflow models are never deleted unexpectedly."
            )
        if not self.seed_db_path.exists():
            raise FileNotFoundError(
                f"Configured Dev seed store does not exist: {self.seed_db_path}. "
                "Refusing to recreate or delete MLflow models."
            )
        return self.seed_db_path

    def _validate_seed_db(self, seed_path: Path, ops: dict[str, Any]) -> None:
        """Verify that a Dev seed DB matches the configured profile and clean bootstrap state."""
        try:
            s = Store(seed_path, readonly=True)
        except sqlite3.Error as exc:
            raise ValueError(f"Invalid Dev seed database {seed_path}: {exc}") from exc
        try:
            try:
                st = s.get_state()
                fc_count = int(s.query("SELECT COUNT(*) AS n FROM forecasts")[0]["n"])
            except sqlite3.Error as exc:
                raise ValueError(f"Invalid Dev seed database {seed_path}: {exc}") from exc
        finally:
            s.conn.close()

        if not st:
            raise ValueError(f"Dev seed database {seed_path} has empty state.")
        if st.get("target_series") != ops["target_series"]:
            raise ValueError(
                f"Dev seed target_series {st.get('target_series')!r} does not match "
                f"config {ops['target_series']!r}."
            )
        sim_start = str(pd.Timestamp(ops["simulation"]["start"]).date())
        sim_end = str(pd.Timestamp(ops["simulation"]["end"]).date())
        if st.get("ops_start") != sim_start:
            raise ValueError(
                f"Dev seed ops_start {st.get('ops_start')!r} does not match config {sim_start!r}."
            )
        if st.get("ops_end") is not None and str(st.get("ops_end")) != sim_end:
            raise ValueError(
                f"Dev seed ops_end {st.get('ops_end')!r} does not match config {sim_end!r}."
            )
        seed_q = [float(q) for q in (st.get("quantiles") or [])]
        cfg_q = [float(q) for q in ops["quantiles"]]
        if seed_q != cfg_q:
            raise ValueError(
                f"Dev seed quantiles {seed_q!r} do not match config {cfg_q!r}."
            )
        if (
            st.get("registered_model") is not None
            and st.get("registered_model") != ops["registered_model"]
        ):
            raise ValueError(
                f"Dev seed registered_model {st.get('registered_model')!r} does not match "
                f"config {ops['registered_model']!r}."
            )
        champion = st.get("champion")
        if not champion:
            raise ValueError("Dev seed database is missing a bootstrapped champion version.")
        if st.get("challenger") is not None:
            raise ValueError(
                f"Dev seed database must not have an active challenger ({st.get('challenger')!r})."
            )
        if (
            st.get("initial_version") is not None
            and str(st.get("initial_version")) != str(champion)
        ):
            raise ValueError(
                f"Dev seed champion {champion!r} does not match initial_version "
                f"{st.get('initial_version')!r}."
            )
        if st.get("champion_spec") != ops["model"]:
            raise ValueError("Dev seed champion_spec does not match configured model spec.")
        if st.get("last_run_day") is not None:
            raise ValueError(
                f"Dev seed database must be at clean bootstrap state (last_run_day=None), "
                f"got {st.get('last_run_day')!r}."
            )
        if fc_count != 0:
            raise ValueError(
                f"Dev seed database must have 0 forecasts, got {fc_count}."
            )

    def _parse_reset_target(
        self, fast_forward_to: str | None
    ) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
        ops = yaml.safe_load(Path(self.config_path).read_text(encoding="utf-8"))
        sim_start = pd.Timestamp(ops["simulation"]["start"])
        sim_end = pd.Timestamp(ops["simulation"]["end"])
        if fast_forward_to is None:
            return sim_start, sim_start, sim_end
        if not isinstance(fast_forward_to, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", fast_forward_to
        ):
            raise ValueError(
                f"Invalid reset date {fast_forward_to!r}; expected strict YYYY-MM-DD format or null."
            )
        try:
            target = pd.Timestamp(fast_forward_to)
        except ValueError as exc:
            raise ValueError(f"Invalid calendar date {fast_forward_to!r}: {exc}") from exc
        if target < sim_start or target > sim_end:
            raise ValueError(
                f"Reset date {fast_forward_to} is outside simulation bounds "
                f"[{sim_start.date()}, {sim_end.date()}]."
            )
        return target, sim_start, sim_end

    def _ensure_ctx_unlocked(self) -> Context:
        if self._ctx is not None:
            return self._ctx

        # Restore from seed if dev DB does not exist yet (fail closed when seed is configured but missing).
        if not self.dev_db_path.exists() and self.seed_db_path is not None:
            ops = yaml.safe_load(Path(self.config_path).read_text(encoding="utf-8"))
            seed = self._require_seed_exists()
            self._validate_seed_db(seed, ops)
            self.dev_db_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.dev_db_path.with_name(f".{self.dev_db_path.name}.init.tmp")
            for p in (tmp_path, Path(f"{tmp_path}-wal"), Path(f"{tmp_path}-shm")):
                if p.exists():
                    p.unlink()
            try:
                shutil.copy2(seed, tmp_path)
                sim_end = (ops.get("simulation") or {}).get("end")
                tmp_store = Store(tmp_path)
                try:
                    updates: dict[str, Any] = {
                        "aliases_pending": True,
                        "run_mode": "replay",
                    }
                    if sim_end:
                        updates["ops_end"] = str(sim_end)
                    tmp_store.set_state(updates)
                    tmp_store.commit()
                finally:
                    tmp_store.close()
                for suffix in ("-wal", "-shm"):
                    side = Path(f"{tmp_path}{suffix}")
                    if side.exists():
                        side.unlink()
                os.replace(tmp_path, self.dev_db_path)
            except Exception:
                for p in (tmp_path, Path(f"{tmp_path}-wal"), Path(f"{tmp_path}-shm")):
                    if p.exists():
                        p.unlink()
                raise

        ctx = load_context(self.config_path, store_path=self.dev_db_path)
        try:
            st = ctx.store.get_state()
            if not st:
                start = ctx.ops["simulation"]["start"]
                bootstrap(ctx, start)
            else:
                sim_end = (ctx.ops.get("simulation") or {}).get("end")
                updates: dict[str, Any] = {}
                if st.get("run_mode") != "replay":
                    updates["run_mode"] = "replay"
                if "ops_end" not in st and sim_end:
                    updates["ops_end"] = str(sim_end)
                if updates:
                    ctx.store.set_state(updates)
                    ctx.store.commit()
        finally:
            # Close the bootstrap/init SQLite handle so subsequent worker threads never share it.
            ctx.store.close()
        self._ctx = ctx
        return ctx

    def _next_day_unlocked(self, ctx: Context) -> tuple[pd.Timestamp | None, pd.Timestamp]:
        st = ctx.store.get_state()
        end = pd.Timestamp(st.get("ops_end") or ctx.ops["simulation"]["end"])
        nxt = (
            pd.Timestamp(st["ops_start"])
            if st.get("last_run_day") is None
            else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1)
        )
        if nxt > end:
            if not st.get("replay_completed"):
                ctx.store.set_state({"replay_completed": True})
                ctx.store.commit()
            return None, end
        return nxt, end

    def _run_one_unlocked(self, ctx: Context, day: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
        res = run_day(ctx, str(day.date()))
        ctx.store.set_state(
            {
                "run_mode": "replay",
                "ops_end": str(end.date()),
                "replay_completed": day >= end,
            }
        )
        ctx.store.commit()
        return res

    def presets(self) -> list[dict[str, Any]]:
        """List approved cross-family demo candidates compatible with the current feature frame."""
        with self._lock:
            ctx = self._ensure_ctx_unlocked()
            avail = set(ctx.frame.columns)
            out = []
            for key, item in DEMO_CANDIDATE_PRESETS.items():
                cols = item["spec"]["columns"]
                if all(c in avail for c in cols):
                    out.append(
                        {
                            "id": key,
                            "label": item["label"],
                            "description": item["description"],
                            "kind": item["spec"]["kind"],
                            "columns": list(cols),
                        }
                    )
            return out

    def step(self, days: int = 1) -> dict[str, Any]:
        """Advance the Dev replay by up to `days` nights."""
        n = max(1, min(int(days), 60))
        with self._lock, self._borrow_ctx_unlocked() as ctx:
            stepped: list[str] = []
            alerts: list[dict[str, Any]] = []
            events: list[dict[str, Any]] = []
            completed = False
            for _ in range(n):
                nxt, end = self._next_day_unlocked(ctx)
                if nxt is None:
                    completed = True
                    break
                res = self._run_one_unlocked(ctx, nxt, end)
                stepped.append(res["date"])
                alerts.extend(res["alerts"])
                events.extend(res["events"])
                if nxt >= end:
                    completed = True
                    break
            st = ctx.store.get_state()
            return {
                "days_stepped": len(stepped),
                "from_date": stepped[0] if stepped else st.get("last_run_day"),
                "to_date": stepped[-1] if stepped else st.get("last_run_day"),
                "completed": completed or bool(st.get("replay_completed")),
                "alerts": alerts,
                "events": events,
                "champion": st.get("champion"),
                "challenger": st.get("challenger"),
            }

    def next_event(self, max_days: int = 120) -> dict[str, Any]:
        """Fast-forward until the next alert or model lifecycle event (or end of replay)."""
        limit = max(1, min(int(max_days), 366))
        with self._lock, self._borrow_ctx_unlocked() as ctx:
            stepped: list[str] = []
            alerts: list[dict[str, Any]] = []
            events: list[dict[str, Any]] = []
            completed = False
            for _ in range(limit):
                nxt, end = self._next_day_unlocked(ctx)
                if nxt is None:
                    completed = True
                    break
                res = self._run_one_unlocked(ctx, nxt, end)
                stepped.append(res["date"])
                if res["alerts"] or res["events"]:
                    alerts.extend(res["alerts"])
                    events.extend(res["events"])
                    if nxt >= end:
                        completed = True
                    break
                if nxt >= end:
                    completed = True
                    break
            st = ctx.store.get_state()
            return {
                "days_stepped": len(stepped),
                "from_date": stepped[0] if stepped else st.get("last_run_day"),
                "to_date": stepped[-1] if stepped else st.get("last_run_day"),
                "completed": completed or bool(st.get("replay_completed")),
                "alerts": alerts,
                "events": events,
                "champion": st.get("champion"),
                "challenger": st.get("challenger"),
            }

    def rollback(self) -> dict[str, Any]:
        """Restore the previous Dev champion and pause automatic model changes."""
        with self._lock, self._borrow_ctx_unlocked() as ctx:
            return controls.rollback(ctx, reason="trình diễn", operator="Người trình bày")

    def resume(self) -> dict[str, Any]:
        with self._lock, self._borrow_ctx_unlocked() as ctx:
            return controls.resume(ctx, operator="Người trình bày")

    def propose(
        self,
        preset_id: str | None = None,
        candidate_model: dict[str, Any] | None = None,
        reason: str = "demo_proposal",
    ) -> dict[str, Any]:
        """Run a real cross-family candidate through Contract Guard + 28d Quality Gate -> Shadow."""
        if candidate_model is not None:
            spec = candidate_model
        elif preset_id and preset_id in DEMO_CANDIDATE_PRESETS:
            spec = DEMO_CANDIDATE_PRESETS[preset_id]["spec"]
        else:
            raise ValueError(
                f"Unknown candidate preset {preset_id!r}; expected one of {sorted(DEMO_CANDIDATE_PRESETS)}"
            )
        with self._lock, self._borrow_ctx_unlocked() as ctx:
            # Ensure at least 1 day has been run so there is an active forecast/state date
            st = ctx.store.get_state()
            if st.get("last_run_day") is None:
                nxt, end = self._next_day_unlocked(ctx)
                if nxt is not None:
                    self._run_one_unlocked(ctx, nxt, end)
            with ctx.store.conn:
                return propose_challenger(ctx, spec, reason=reason)

    def reset(self, fast_forward_to: str | None = None) -> dict[str, Any]:
        """Atomically reset the Dev DB from its configured seed snapshot and optionally
        fast-forward to a validated milestone date (zero side effects on failure)."""
        with self._lock:
            ops = yaml.safe_load(Path(self.config_path).read_text(encoding="utf-8"))
            self._validate_paths()
            seed = self._require_seed_exists()
            self._validate_seed_db(seed, ops)
            target, _sim_start, sim_end = self._parse_reset_target(fast_forward_to)

            # Stage and fast-forward completely in a sibling temp DB before touching live Dev or aliases.
            self.dev_db_path.parent.mkdir(parents=True, exist_ok=True)
            stage_db = self.dev_db_path.with_name(f".{self.dev_db_path.name}.stage.tmp")
            for p in (stage_db, Path(f"{stage_db}-wal"), Path(f"{stage_db}-shm")):
                if p.exists():
                    p.unlink()

            shutil.copy2(seed, stage_db)
            stage_ctx = None
            stepped = 0
            try:
                stage_ctx = load_context(
                    self.config_path, store_path=stage_db, sync_aliases=False
                )
                stage_ctx.defer_outcomes = True
                orig_set_alias = stage_ctx.registry.set_alias
                orig_del_alias = stage_ctx.registry.delete_alias
                # Suppress live MLflow alias writes while staging so a mid-reset error leaves aliases untouched.
                stage_ctx.registry.set_alias = lambda _alias, _ver: None
                stage_ctx.registry.delete_alias = lambda _alias: None
                try:
                    stage_ctx.store.set_state(
                        {
                            "run_mode": "replay",
                            "ops_end": str(sim_end.date()),
                            "replay_completed": False,
                            "aliases_pending": True,
                        }
                    )
                    stage_ctx.store.commit()
                    while True:
                        nxt, end = self._next_day_unlocked(stage_ctx)
                        if nxt is None or nxt > target:
                            break
                        self._run_one_unlocked(stage_ctx, nxt, end)
                        stepped += 1
                    # Only retire runs that belonged to the replaced Dev history, after swap.
                    retired = set()
                    if self.dev_db_path.exists():
                        previous = Store(self.dev_db_path, readonly=True)
                        try:
                            old = previous.get_state()
                        finally:
                            previous.close()
                        retired.update(old.get("retired_runs_pending", []))
                        retired.update(item["run_id"] for item in old.get("runs", {}).values())
                        retired.difference_update(
                            item["run_id"] for item in stage_ctx.store.get_state().get("runs", {}).values()
                        )
                    stage_ctx.store.set_state({
                        "aliases_pending": True, "retired_runs_pending": sorted(retired)
                    })
                    stage_ctx.store.commit()
                    st = stage_ctx.store.get_state()
                    if st.get("last_run_day") != str(target.date()):
                        raise ValueError(
                            f"Staged reset ended on {st.get('last_run_day')!r}, expected {target.date()}."
                        )
                finally:
                    stage_ctx.registry.set_alias = orig_set_alias
                    stage_ctx.registry.delete_alias = orig_del_alias
                    stage_ctx.store.close()
            except Exception:
                for p in (stage_db, Path(f"{stage_db}-wal"), Path(f"{stage_db}-shm")):
                    if p.exists():
                        p.unlink()
                raise

            # Staging succeeded completely: atomically swap DB file and reconcile MLflow aliases
            # without calling load_context() again (avoids a redundant remote tracking call post-swap).
            self._close_unlocked()
            for suffix in ("-wal", "-shm"):
                side = Path(f"{self.dev_db_path}{suffix}")
                if side.exists():
                    side.unlink()
            os.replace(stage_db, self.dev_db_path)

            # The swap committed the validated state above. Even a failed close
            # can only make reconciliation uncertain, never undo the reset.
            try:
                with closing(Store(self.dev_db_path)) as live_store:
                    stage_ctx.store = live_store
                    publish_aliases(stage_ctx)
                    pending = live_store.get_state()["aliases_pending"]
                    flush_run_outcomes(stage_ctx)
            except Exception:
                logger.exception("Dev reset committed, alias reconciliation unconfirmed")
                status = "unconfirmed"
            else:
                self._ctx = stage_ctx
                status = "pending" if pending else "synced"

            return {
                "reset": True,
                "days_stepped": stepped,
                "last_run_day": st.get("last_run_day"),
                "champion": st.get("champion"),
                "challenger": st.get("challenger"),
                "aliases_pending": status != "synced",
                "alias_sync_status": status,
            }
