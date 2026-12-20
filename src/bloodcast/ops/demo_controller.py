"""Interactive replay controller for the Dev sandbox database during live demos.

Strictly scoped to the configured Dev SQLite store — never touches the Production store.
Keeps the `daily.Context` (validated feature frame + MLflow model cache) warm in memory
so single-day stepping, fast-forward playback, jump-to-next-event, and cross-family
challenger proposals stay fast and responsive.
"""

from __future__ import annotations

import os
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pandas as pd

from .daily import (
    Context,
    _publish_aliases,
    bootstrap,
    load_context,
    propose_challenger,
    run_day,
)
from .store import Store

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
                pass
            self._ctx = None

    @contextmanager
    def _borrow_ctx_unlocked(self):
        """Yield a warm Context with a thread-local SQLite Store closed cleanly on exit."""
        ctx = self._ensure_ctx_unlocked()
        store = Store(self.dev_db_path)
        prev_store = ctx.store
        ctx.store = store
        try:
            yield ctx
        finally:
            try:
                store.close()
            finally:
                ctx.store = prev_store

    def _ensure_ctx_unlocked(self) -> Context:
        if self._ctx is not None:
            return self._ctx

        # Restore from seed if dev DB does not exist yet
        if (
            not self.dev_db_path.exists()
            and self.seed_db_path is not None
            and self.seed_db_path.exists()
        ):
            self.dev_db_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.seed_db_path, self.dev_db_path)

        ctx = load_context(self.config_path, store_path=self.dev_db_path)
        try:
            st = ctx.store.get_state()
            if not st:
                start = ctx.ops["simulation"]["start"]
                bootstrap(ctx, start)
                if self.seed_db_path is not None and not self.seed_db_path.exists():
                    self.seed_db_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self.dev_db_path, self.seed_db_path)
            else:
                sim_end = (ctx.ops.get("simulation") or {}).get("end")
                updates: dict[str, Any] = {}
                if st.get("run_mode") != "demo":
                    updates["run_mode"] = "demo"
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
                "run_mode": "demo",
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
        """Reset the Dev DB cleanly (sub-second from seed snapshot if available) and optionally
        fast-forward to a milestone date (e.g. `2018-04-28`)."""
        with self._lock:
            self._validate_paths()
            self._close_unlocked()
            if self.seed_db_path is not None and self.seed_db_path.exists():
                self.dev_db_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.dev_db_path.with_name(
                    f".{self.dev_db_path.name}.restore.tmp"
                )
                shutil.copy2(self.seed_db_path, tmp_path)
                # Remove stale WAL/SHM files before atomically replacing the DB file.
                for suffix in ("-wal", "-shm"):
                    p = Path(f"{self.dev_db_path}{suffix}")
                    if p.exists():
                        p.unlink()
                os.replace(tmp_path, self.dev_db_path)
                ctx = load_context(self.config_path, store_path=self.dev_db_path)
                try:
                    ctx.store.set_state(
                        {
                            "run_mode": "demo",
                            "ops_end": str(ctx.ops["simulation"]["end"]),
                            "replay_completed": False,
                            "aliases_pending": True,
                        }
                    )
                    ctx.store.commit()
                    _publish_aliases(ctx)
                finally:
                    ctx.store.close()
                self._ctx = ctx
            else:
                ctx = load_context(
                    self.config_path, reset=True, store_path=self.dev_db_path
                )
                try:
                    bootstrap(ctx, ctx.ops["simulation"]["start"])
                    ctx.store.set_state(
                        {
                            "run_mode": "demo",
                            "ops_end": str(ctx.ops["simulation"]["end"]),
                            "replay_completed": False,
                        }
                    )
                    ctx.store.commit()
                finally:
                    ctx.store.close()
                if self.seed_db_path is not None:
                    self.seed_db_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self.dev_db_path, self.seed_db_path)
                self._ctx = ctx

            # Always run at least day 1 so Streamlit has a forecast immediately after reset
            with self._borrow_ctx_unlocked() as bctx:
                target = (
                    pd.Timestamp(fast_forward_to)
                    if fast_forward_to
                    else pd.Timestamp(bctx.ops["simulation"]["start"])
                )
                stepped = 0
                while True:
                    nxt, end = self._next_day_unlocked(bctx)
                    if nxt is None or nxt > target:
                        break
                    self._run_one_unlocked(bctx, nxt, end)
                    stepped += 1

                st = bctx.store.get_state()
                return {
                    "reset": True,
                    "days_stepped": stepped,
                    "last_run_day": st.get("last_run_day"),
                    "champion": st.get("champion"),
                    "challenger": st.get("challenger"),
                }
