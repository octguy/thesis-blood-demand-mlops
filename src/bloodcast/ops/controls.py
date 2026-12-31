"""Can thiệp thủ công của người vận hành: quay về Champion trước và tạm dừng thay đổi model tự động.

- `rollback`: đưa Champion trước đó trở lại, dừng shadow đang chạy và tạm dừng tự động, để lịch train lại không
  thay ngay model vừa khôi phục. Có hiệu lực từ dự báo tiếp theo; dự báo đã phát hành không bị sửa.
- `pause`:    ngừng train lại và promote. Dự báo, giám sát và việc thu số liệu shadow vẫn chạy mỗi đêm.
- `resume`:   bật lại tự động.

Mỗi lần can thiệp ghi vào `model_events` lý do và người thực hiện.
"""

from __future__ import annotations

import json

import pandas as pd

from .daily import Context, _challenger_calibration, _commit


def _required(value: str, label: str) -> str:
    if not (value := str(value or "").strip()):
        raise ValueError(f"Cần ghi {label}.")
    return value


def _state(ctx: Context) -> dict:
    if not (state := ctx.store.get_state()):
        raise RuntimeError("Chưa bootstrap: kho vận hành chưa có trạng thái.")
    return state


def _next_day(state: dict) -> pd.Timestamp:
    if state["last_run_day"] is None:
        return pd.Timestamp(state["ops_start"])
    return pd.Timestamp(state["last_run_day"]) + pd.Timedelta(days=1)


def _previous_champion(ctx: Context, state: dict) -> tuple[str, dict, str]:
    """Return the version replaced by the current champion, its settings and its training cutoff."""
    row = ctx.store.query(
        "SELECT details FROM model_events WHERE event='promote' AND model_version=? ORDER BY rowid DESC LIMIT 1",
        (state["champion"],),
    )
    version = json.loads(row[0]["details"]).get("replaced") if row else None
    if ctx.ops.get("policy"):  # a scheduled refit takes over without a promotion: its training says which version it replaced
        fitted = ctx.store.query("SELECT details FROM model_events WHERE event='train' AND model_version=?", (state["champion"],))
        details = json.loads(fitted[0]["details"]) if fitted else {}
        version = details.get("replaced") if details.get("role") == "champion" else version
    if not version:
        raise ValueError(f"Champion v{state['champion']} không có phiên bản trước để quay về.")
    train = ctx.store.query(
        "SELECT rowid, date, details FROM model_events WHERE event='train' AND model_version=? ORDER BY rowid DESC LIMIT 1",
        (version,),
    )
    if not train:
        raise ValueError(f"Không tìm thấy lần train của v{version}.")
    if policy := ctx.ops.get("policy"):  # the event names the model, whose settings stand in the configuration
        details = json.loads(train[0]["details"])
        spec = (policy.get("models") or {}).get(details["model"], ctx.ops["model"])
        if "learns_from" in details:
            spec = {**spec, "learns_from": details["learns_from"]}
        return version, spec, details.get("as_of", train[0]["date"])
    if version == state.get("initial_version"):
        return version, ctx.ops["model"], train[0]["date"]
    # A registered candidate always follows the gate that approved its settings.
    gate = ctx.store.query(
        "SELECT details FROM model_events WHERE event='gate_pass' AND rowid<? ORDER BY rowid DESC LIMIT 1",
        (train[0]["rowid"],),
    )
    spec = json.loads(gate[0]["details"]).get("candidate_spec") if gate else None
    if not spec:
        raise ValueError(f"Không tìm thấy cấu hình đã duyệt của v{version}.")
    return version, spec, train[0]["date"]


def rollback(ctx: Context, *, reason: str, operator: str, horizon: str = "") -> dict:
    """Restore the previous champion, stop any shadow and pause automatic model changes. `horizon`: do that for the model of a
    longer period (`week`, `month`) and leave the one for tomorrow as it is."""
    reason, operator = _required(reason, "lý do"), _required(operator, "người thực hiện")
    if horizon:
        from . import longer

        with ctx.store.write():
            state = _state(ctx)
            effective = _next_day(state)
            done = longer.rollback(ctx, horizon, effective, reason=reason, operator=operator)
            if not state.get("automation_paused"):
                why = f"quay về v{done['restored']} ({horizon}): {reason}"
                ctx.store.event(effective.date(), "pause", state["champion"], reason=why, operator=operator)
                ctx.store.set_state({"automation_paused": {"since": str(effective.date()), "reason": why, "operator": operator}})
            _commit(ctx, aliases_changed=False)
        return {**done, "horizon": horizon, "effective_from": str(effective.date())}
    with ctx.store.write():
        state = _state(ctx)
        current, challenger = state["champion"], state["challenger"]
        version, spec, trained_until = _previous_champion(ctx, state)
        effective = _next_day(state)

        # Days since this version was trained are out of sample for it, whoever served them.
        # The latest forecast day has no observation yet.
        observed = ctx.frame.loc[trained_until : effective - pd.Timedelta(days=2)].index
        observed = observed[~observed.isin(list(ctx.imputed))]
        # Predict the next day too, so an unreadable model fails here and not during the night.
        days = observed.union([effective]) if effective in ctx.frame.index else observed
        preds = pd.DataFrame(
            ctx.registry.predict(version, ctx.frame.loc[days]), index=days, columns=ctx.quantiles
        ).loc[observed]
        alpha, scores = _challenger_calibration(ctx, preds, 1 - state["nominal_coverage"])

        if challenger:
            pairs = pd.DataFrame(state["shadow_scores"], columns=["champion", "challenger"])
            means = (
                {f"{role}_{ctx.scorer.key}": float(pairs[role].mean()) for role in pairs}
                if len(pairs) else {}
            )
            ctx.store.event(
                effective.date(), "shadow_abort", challenger,
                shadow_days=len(pairs), **means, reason="rollback", operator=operator,
            )
        ctx.store.event(
            effective.date(), "rollback", version,
            replaced=current, reason=reason, operator=operator, model_kind=spec.get("kind"),
        )
        ctx.store.set_state({
            "champion": version,
            "champion_spec": spec,
            "champion_trained_until": trained_until,
            "cal_alpha": alpha,
            "cal_scores": scores,
            "challenger": None,
            "challenger_spec": None,
            "challenger_cal_alpha": None,
            "challenger_cal_scores": [],
            "shadow_start": None,
            "shadow_scores": [],
            **({"life": {**state["life"], "version": version, "in_use_since": str(effective.date()), "watch": None, **({"now": {**now, "trial": None}} if (now := state["life"].get("now")) else {})}} if state.get("life") else {}),
            "automation_paused": {
                "since": str(effective.date()), "reason": f"quay về v{version}: {reason}", "operator": operator,
            },
        })
        _commit(ctx, aliases_changed=True, previous=(current, challenger))
    return {"restored": version, "replaced": current, "effective_from": str(effective.date())}


def pause(ctx: Context, *, reason: str, operator: str) -> dict:
    """Stop automatic retraining and promotion while forecasts continue."""
    reason, operator = _required(reason, "lý do"), _required(operator, "người thực hiện")
    with ctx.store.write():
        state = _state(ctx)
        if state.get("automation_paused"):
            raise ValueError("Tự động đã tạm dừng từ trước.")
        day = str(_next_day(state).date())
        paused = {"since": day, "reason": reason, "operator": operator}
        ctx.store.event(day, "pause", state["champion"], reason=reason, operator=operator)
        ctx.store.set_state({"automation_paused": paused})
        _commit(ctx, aliases_changed=False)
    return paused


def resume(ctx: Context, *, operator: str) -> dict:
    """Allow automatic retraining and promotion again."""
    operator = _required(operator, "người thực hiện")
    with ctx.store.write():
        state = _state(ctx)
        if not state.get("automation_paused"):
            raise ValueError("Tự động đang không tạm dừng.")
        day = str(_next_day(state).date())
        ctx.store.event(day, "resume", state["champion"], operator=operator)
        ctx.store.set_state({"automation_paused": None})
        _commit(ctx, aliases_changed=False)
    return {"resumed_from": day}
