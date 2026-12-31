"""Which events of `model_events` belong to one decision.

A decision begins with a quality check (gate), a comparison of models, a refit by the calendar, the first model, or a person.
Everything that follows for its candidate belongs to it: the training, the trial beside the model in use, the promotion or
the rejection. A refit of a candidate during its trial goes on with the same decision, unless that refit was refused: then the
trial goes on with the version it had, and the refused one is a decision of its own. docker/grafana holds the same rule in
SQL, and tests/test_decisions_table.py compares the two.
"""

from __future__ import annotations

import json

from ..run_tags import rule_words
from ..tracking import algorithm, model_name
from . import baseline
from .lifecycle import CAUSES

DATA_EVENTS = ("value_confirmed", "weather_filled", "life_cycle_failed")  # about the data, or about a step that was taken back: no decision
MANUAL = ("rollback", "pause", "resume")


def starts(events: list[dict]) -> dict[int, int]:
    """rowid of an event -> rowid of the event its decision began with. `events`: all rows of the store, oldest first."""
    found, by_version, before, proposed = {}, {}, None, None
    refused = {e["model_version"] for e in events if e["event"] in ("refit_invalid", "refit_blocked")}
    for e in events:
        row, name, version = e["rowid"], e["event"], e["model_version"]
        if name in DATA_EVENTS:
            continue
        d = json.loads(e["details"] or "{}")
        start = row
        if name == "train":
            if before and before["event"] in ("gate_pass", "comparison", "signal") and before["date"] == e["date"] and d.get("reason") not in ("calendar", "initial"):
                start = found[before["rowid"]]
            elif d.get("reason") == "calendar" and "challenger" in d.get("role", "") and proposed is not None and version not in refused:
                start = proposed
            by_version[version] = start
        elif name == "update_refused":  # answers the signal that asked for it, or stands alone on a calendar day
            start = found[before["rowid"]] if before and before["event"] == "signal" and before["date"] == e["date"] else row
        elif name not in ("gate_pass", "gate_fail", "comparison", "signal", *MANUAL):
            start = by_version.get(version, row)
            if name == "proposal":
                proposed = start
            elif name in ("promote", "reject", "shadow_abort"):
                proposed = None  # its trial is over
        found[row], before = start, e
    return found


class Decisions:
    """The decisions of one store: their ids, by event and by version."""

    def __init__(self, store):
        self.events = store.query("SELECT rowid, date, event, model_version, details FROM model_events ORDER BY rowid")
        self.start = starts(self.events)
        day = {e["rowid"]: e["date"] for e in self.events}
        # Counted one by one. With the row of the event (/1, /10, /11) readers looked for the decisions in between.
        number = {start: n for n, start in enumerate(sorted(set(self.start.values())), 1)}
        self.id = {row: f"{day[start]}/{number[start]}" for row, start in self.start.items()}
        self.of_version = {e["model_version"]: self.id[e["rowid"]] for e in self.events if e["event"] == "train"}
        self.reason = {e["model_version"]: json.loads(e["details"]).get("reason", "") for e in self.events if e["event"] == "train"}
        self.trained_on = {e["model_version"]: e["date"] for e in self.events if e["event"] == "train"}
        self.version = {self.id[e["rowid"]]: e["model_version"] for e in self.events if e["event"] == "train"}


# --- one record per decision ----------------------------------------------------------------------------------------
NOT_USED = "not used by this policy"


def percent(candidate, active) -> float | None:
    """How much higher the loss of the candidate is, in percent of the version in service. Negative is better."""
    return None if candidate is None or not active else 100 * (candidate / active - 1)


def signed(value: float | None) -> str:
    return "" if value is None else f"{'+' if value >= 0.05 else '−' if value <= -0.05 else '±'}{abs(value):.1f} %"


def rows_of(store, table: str, columns: str, rest: str = "") -> list[dict]:
    from .store import has_table  # noqa: PLC0415 - store.py needs nothing of this module, and a tool may read a copy without it

    return store.query(f"SELECT {columns} FROM {table} {rest}") if has_table(store.conn, table) else []


def datasets(store) -> dict[str, tuple[str, str | None]]:
    """Night -> (version of the data it used, last day in it). The DVC version where there is one. Else the hash of the rows
    this night knew, which an older store kept. A night with neither is missing here."""
    found, last = {}, None
    for r in rows_of(store, "night_details", "forecast_date, observed_date, observed_value, data_seen_sha256", "ORDER BY forecast_date"):
        last = r["observed_date"] if r["observed_value"] is not None else last
        if r["data_seen_sha256"]:
            found[r["forecast_date"]] = (r["data_seen_sha256"], last)
    for r in rows_of(store, "data_versions", "forecast_date, dvc_md5, last_data_date"):
        before = found.get(r["forecast_date"], (None, None))[1]
        found[r["forecast_date"]] = (r["dvc_md5"], min(filter(None, (r["last_data_date"], before)), default=None))
    return found


def service_periods(store) -> list[dict]:
    """The versions in service, from the forecasts that were served: consecutive nights of one version are one period."""
    found = []
    for r in store.query("SELECT target_date AS day, model_version AS version FROM forecasts WHERE role = 'champion' ORDER BY target_date"):
        if found and found[-1]["version"] == r["version"]:
            found[-1].update(to=r["day"], nights=found[-1]["nights"] + 1)
        else:
            found.append({"version": r["version"], "from": r["day"], "to": r["day"], "nights": 1, "current": False})
    if found:
        found[-1]["current"] = True
    return found


def _why(first: str, d: dict, follows: str | None) -> str:
    if first == "comparison" and "opened_by" in d:
        return f"alert: {rule_words(','.join(d['signals']))} · {CAUSES[d['opened_by']]}"
    if first == "comparison":
        return f"alert: {rule_words('upper_misses')} since {d['alert_since']} ({d['misses']:g} nights, limit {d['alert_level']:g})"
    if first in MANUAL:
        return " · ".join(filter(None, ("manual", d.get("operator"), d.get("reason"))))
    if first == "signal":
        return f"alert: {rule_words(','.join(d['signals']))}"
    kind, _, rule = str(d.get("reason", "")).partition(":")
    if kind == "alert":
        return f"alert: {rule_words(rule)}" + (f", tried again after the decision of {follows}" if d.get("retry") and follows else "")
    return {"calendar": "schedule", "schedule": "schedule", "initial": "first model", "": "not recorded", "change": f"feature change: {rule_words(rule)}"}.get(kind, f"manual · {d.get('reason')}")


def _simple(average, active) -> tuple[float | None, str]:
    """The 7-day average on the same nights, against the version in service."""
    change = percent(average, active)
    return change, "" if change is None else f"{baseline.NAME}: loss {signed(change)}, {'worse' if change >= 0.05 else 'better' if change <= -0.05 else 'the same'}"


def _sure(change: float | None, d: dict, base: float | None) -> str:
    found = baseline.of_event(d, change)
    return signed(change) + (f" ({baseline.said(found, base)})" if found and change is not None else "")


def _name(d: dict) -> str:
    """The model as people call it: `ridge_resq` is Ridge."""
    name = d.get("model") or d.get("model_kind")
    return model_name(algorithm(name)) if name else ""


def _check(first: str, events: list[dict], details: dict[str, dict], tolerance: float | None = None, refit_gate: dict | None = None) -> dict:
    """The quality check before a candidate may forecast anything beside the version in service."""
    d, train = details[first], details.get("train", {})
    if first in ("gate_pass", "gate_fail"):
        verdict, change = "passed" if first == "gate_pass" else "failed", percent(d.get("candidate_pinball"), d.get("champion_pinball"))
        simple, words = _simple(d.get("average_pinball"), d.get("champion_pinball"))
        tolerance = d.get("tolerance", tolerance)
        limit = None if tolerance is None else round(100 * tolerance, 6)
        return {"verdict": verdict, "difference": change, "nights": d.get("gate_days"), "first_day": d.get("gate_start"), "last_day": d.get("gate_end"), "certainty": baseline.of_event(d, change), "base": d.get("champion_pinball"), "limit": limit, "average": simple, "text": " · ".join(filter(None, (
            verdict + ("" if limit is None else f", limit +{limit:g} %"), _sure(change, d, d.get("champion_pinball")), f"{d.get('gate_days')} nights before it" + (f" ({d['gate_start']} to {d['gate_end']})" if d.get("gate_end") else ""), words)))}
    if first == "comparison":
        scores, active = d["scores"], d["active_model"]
        others = {m: v for m, v in scores.items() if m != active}
        proposed = d["decision"].removeprefix("propose ") if d["decision"].startswith("propose ") else None
        best = proposed or min(others, key=others.get, default=None)
        change = percent(others.get(best), scores[active])
        simple, words = _simple(d.get("average_pinball"), scores[active])
        verdict = "passed" if proposed else "none better"
        ranked = [(m, scores[m]) for m in sorted(scores, key=scores.get)]
        compared = f"{len(scores)} models compared: " + ", ".join(f"{model_name(m)} {v:.2f}" + (" (in service)" if m == active else "") for m, v in ranked)
        if "refit_invalid" in details:
            verdict = "failed, first forecast not valid"
        return {"verdict": verdict, "difference": change, "nights": None, "first_day": d["first_day"], "last_day": d["last_day"], "best": best, "proposed": proposed, "models": len(scores), "ranked": ranked, "certainty": baseline.of_event(d, change), "base": scores[active], "average": simple,
                "text": " · ".join(filter(None, (verdict, f"{model_name(best)} {'proposed' if proposed else 'is the best of the others'}: {_sure(change, d, scores[active])}", compared, f"{d['first_day']} to {d['last_day']}", words)))}
    if train.get("reason") == "initial":
        p = details.get("promote", {})
        simple, words = _simple(p.get("average_pinball"), p.get("reference_pinball"))
        return {"verdict": "first model", "average": simple, "first_day": p.get("first_day"), "last_day": p.get("last_day"),
                "text": " · ".join(filter(None, ("no version to compare with", f"pinball {p['reference_pinball']:.3g} on {p['first_day']} to {p['last_day']}" if p.get("last_day") else "", words)))}
    if first in MANUAL:
        return {"verdict": "not used", "text": "not used, a person decided"}
    if "refit_invalid" in details:
        return {"verdict": "failed", "text": "failed · first forecast not valid"}
    held = details.get("update_refused") or (train if train.get("new_loss") is not None else {})
    if held.get("new_loss") is not None:
        change = percent(held["new_loss"], held["loss_in_use"])
        verdict = "failed" if "update_refused" in details else "passed"
        return {"verdict": verdict, "difference": change, "nights": held["holdout_days"], "first_day": held["holdout_from"], "last_day": held["holdout_until"], "base": held["loss_in_use"],
                "text": f"{verdict} · {signed(change)} loss on {held['holdout_days']} days that neither had learned ({held['holdout_from']} to {held['holdout_until']})"}
    if held:
        return {"verdict": "not possible", "text": f"not possible · {held.get('why', '')}"}
    if train.get("distance") is not None:
        verdict = "failed" if "refit_blocked" in details else "passed"
        gate = details.get("refit_blocked") or refit_gate or {}
        limit, days = gate.get("tolerance"), gate.get("window_days")
        return {"verdict": verdict, "distance": train["distance"], "gate": {"tolerance": limit, "window_days": days} if limit is not None else None,
                "text": f"{verdict} · forecasts {'of the ' + str(days) + ' days before it are ' if days else ''}{train['distance']:.2f} apart from the version before" + (f", limit {limit:.2f}" if limit is not None else "")}
    return {"verdict": "passed", "text": "passed · first forecast valid, not compared"}


def tolerance(state: dict, day: str) -> float | None:
    """How much worse a candidate may be in the quality check of this day, for an event that does not say it itself."""
    known = [c for c in state.get("configurations", []) if c["since"] <= day] or state.get("configurations", [])[:1]
    ops = known[-1]["settings"]["operations"] if known else {}
    return ((ops.get("retraining") or {}).get("gate") or (state.get("policy") or {}).get("gate") or {}).get("tolerance")


def build(store) -> list[dict]:
    """One record per decision, newest first. MLflow (ops/decisions.py) and the table in Grafana show these same records."""
    state, decisions = store.get_state(), Decisions(store)
    groups: dict[int, list[dict]] = {}
    for e in decisions.events:
        if e["rowid"] in decisions.start:
            groups.setdefault(decisions.start[e["rowid"]], []).append(e | {"d": json.loads(e["details"] or "{}")})
    periods, data, out, gates = service_periods(store), datasets(store), [], []
    restored = {(e["model_version"], e["date"]) for e in decisions.events if e["event"] == "rollback"}
    for start, events in sorted(groups.items()):
        first, day = events[0]["event"], events[0]["date"]
        details = {e["event"]: e["d"] for e in reversed(events)}
        head, trains = details[first], [e for e in events if e["event"] == "train"]
        versions = [e["model_version"] for e in trains]
        lead = trains[0]["d"] if trains else {}
        initial, manual, calendar = lead.get("reason") == "initial", first in MANUAL, lead.get("reason") == "calendar" or first == "signal"
        against = head.get("champion_version") or (events[0]["model_version"] if first in ("comparison", "signal", "update_refused") else None) or lead.get("replaced") or lead.get("kept") or (
            head.get("replaced") if manual else None)
        used = [n for n in ("refit_invalid", "refit_blocked") if n in details and len(versions) <= 1]
        check = _check(first, events, details, tolerance(state, day), (state.get("policy") or {}).get("refit_gate"))
        kept = details.get("update_refused")
        promote, ended = details.get("promote"), next((e for e in events if e["event"] in ("reject", "shadow_abort")), None)
        promoted_on = next((e["date"] for e in events if e["event"] == "promote"), None)
        trial, status, on, outcome = {"text": NOT_USED}, "kept", None, ""
        result = promote if promote and "challenger_pinball" in promote else ended["d"] if ended else None
        if result and result.get("shadow_days") is not None:
            change = percent(result.get("challenger_pinball"), result.get("champion_pinball"))
            planned = state.get("shadow_days") or result["shadow_days"]
            trial = {"difference": change, "nights": result["shadow_days"], "planned": planned, "from": result.get("shadow_start") or day,
                     "text": " · ".join(filter(None, (signed(change), f"{result['shadow_days']} of {planned} nights")))}
        if first == "gate_fail" or used or (first == "comparison" and not versions):
            trial = {"text": "not started"}
            status, outcome, on = "discarded", "discarded at the quality check", day
            if first == "comparison" and check["verdict"] == "none better":
                status, outcome = "kept", f"kept v{against}"
        elif kept and not versions:
            status, outcome, on = "kept", f"kept v{events[-1]['model_version']}: {kept.get('why') or 'the new one did not forecast better'}", day
        elif manual:
            outcome = {"rollback": f"v{events[0]['model_version']} back in service", "pause": "automatic changes paused", "resume": "automatic changes allowed again"}[first]
            status, on, trial = first, day, {"text": "not used, a person decided"}
        elif initial:
            status, outcome, on, trial = "promoted", "promoted the same day", day, {"text": "not used for the first model"}
        elif promote:
            status, on = "promoted", promoted_on
            outcome = f"promoted on {on}" if "nights" in trial else "promoted the same day"
        elif ended:
            status, on = ("discarded" if ended["event"] == "reject" else "stopped"), ended["date"]
            outcome = f"{status} on {on}"
        elif calendar and "challenger" not in lead.get("role", "champion"):
            status, outcome, on, trial = "promoted", "promoted the same day", day, {"text": "not used for a refit"}
        elif versions and state.get("challenger") in versions:
            pairs, planned = state.get("shadow_scores") or [], state.get("shadow_days")
            change = percent(sum(p[1] for p in pairs) / len(pairs), sum(p[0] for p in pairs) / len(pairs)) if pairs else None
            trial = {"difference": change, "nights": len(pairs), "planned": planned, "from": state.get("shadow_start"),
                     "text": " · ".join(filter(None, (signed(change), f"{len(pairs)} of {planned} nights")))}
            status, outcome = "trial", f"on trial, night {len(pairs)} of {planned}"
        elif versions:
            status, outcome = "stopped", "ended without a stored decision"
        serving = [p for p in periods if (first == "rollback" and p["version"] == events[0]["model_version"] and p["from"] == day)
                   or (p["version"] in versions and (p["version"], p["from"]) not in restored)]
        service = {} if not serving else {
            "from": serving[0]["from"], "to": serving[-1]["to"], "nights": sum(p["nights"] for p in serving), "current": serving[-1]["current"]}
        known = lead.get("data_dvc_md5") or head.get("data_dvc_md5") or data.get(day, (None, None))[0]
        out.append({
            "id": decisions.id[start], "started": day, "versions": versions, "kind": _name(lead) or _name(head) if not manual else "", "why": _why(first if first != "train" else "train", head, gates[-1] if gates else None),
            "trigger": "manual" if manual else {"alert": "alert", "schedule": "schedule", "calendar": "schedule", "initial": "initial", "change": "feature change"}.get(
                "alert" if first in ("comparison", "signal") else str(head.get("reason", "")).partition(":")[0], "manual"),
            "compared_with": against, "check": check, "trial": trial, "status": status, "outcome": outcome, "on": on, "service": service,
            "dataset": known, "through": data.get(day, (None, None))[1], "manual": manual, "initial": initial,
            "first": first, "rule": ",".join(head.get("signals") or ["upper_misses"]) if first in ("comparison", "signal") else str(head.get("reason", "")).partition(":")[2] if str(head.get("reason", "")).startswith("alert:") else "",
            "follows": gates[-1] if head.get("retry") and gates else None,
            "steps": [f"{e['date']} {e['event']}" + (f" v{e['model_version']}" if str(e["model_version"]).isdigit() else "") for e in events],
            "rows": [e["rowid"] for e in events],
        })
        if first in ("gate_pass", "gate_fail"):
            gates.append(day)
    return out[::-1]


def shown(record: dict) -> dict[str, str]:
    """The words of one record, as the table shows them. No cell is empty: what a kind of decision cannot have is said."""
    service, versions = record["service"], " → ".join(f"v{v}" for v in record["versions"])
    never = "no change of model" if record["manual"] or not record["versions"] else "not yet" if record["status"] == "trial" else "never"
    kind = record["kind"] if record["status"] != "kept" else ""
    return {
        "started": record["started"], "candidate": " · ".join(filter(None, (versions or ("none" if record["manual"] or not kind else "not registered"), kind))),
        "why": record["why"], "compared with": f"v{record['compared_with']}" if record["compared_with"] else "none, first model" if record["initial"] else "no version",
        "quality check": record["check"]["text"], "shadow trial": record["trial"]["text"], "outcome": record["outcome"],
        "in service": f"{service['from']} – {'now' if service['current'] else service['to']} · {service['nights']} nights served" if service else never,
        "dataset": f"{record['dataset'][:8]}{' · to ' + record['through'] if record['through'] else ''}" if record["dataset"] else "not recorded",
        "decision": record["id"],
    }
