"""The trial of a candidate beside the version in service, in numbers and words, for the section "Shadow model".

Read from the stored rows only. The decision itself is taken in ops/daily.py and ops/policies.py: the two means here are the
means it compared, over the same nights, and tests/test_decisions_table.py holds the verdict against the one that was stored.
"""

from __future__ import annotations



import json

import numpy as np
import pandas as pd

from ..evaluate import pinball_daily
from . import baseline, lineage, registry

def simple_scores(store, quantiles: list[float]) -> dict[str, float]:
    """Night -> pinball loss of the 7-day average, for the nights that have a real number."""
    rows = store.query("SELECT d.forecast_date AS day, d.baseline, m.actual FROM night_details d JOIN monitoring m ON m.date = d.forecast_date WHERE d.baseline IS NOT NULL AND m.actual IS NOT NULL")
    return {r["day"]: float(pinball_daily(np.array([r["actual"]], dtype=float), np.array([made], dtype=float), np.asarray(quantiles))[0]) for r in rows if (made := json.loads(r["baseline"]))}


def _simple_rows(store, nights: list[dict]) -> list[dict] | None:
    """The nights as the 7-day average forecast them, or None when one is missing: only the same nights are compared."""
    kept = {r["forecast_date"]: json.loads(r["baseline"] or "null") for r in store.query("SELECT forecast_date, baseline FROM night_details")}
    if not all(kept.get(n["day"]) for n in nights):
        return None
    return [{"actual": n["actual"], "s_lower": kept[n["day"]][0], "s_forecast": kept[n["day"]][1], "s_upper": kept[n["day"]][2], "s_served_lower": None, "s_served_upper": None,
             "s_score": float(pinball_daily(np.array([n["actual"]], dtype=float), np.array([kept[n["day"]]], dtype=float), np.array(n["q"]))[0])} for n in nights]


def _nights(store, versions: list[str], quantiles: list[float], limit: int | None) -> tuple[list[dict], int, list[tuple[str, str]]]:
    """(scored nights, missing nights, pairs that issued forecasts together). As the decision counts them: the first `limit` with a score."""
    marks = ", ".join("?" * len(versions))
    rows = store.query(
        f"""SELECT f.target_date AS day, m.actual, m.score, m.lower, m.forecast, m.upper, m.served_lower, m.served_upper, a.model_version AS version,
                   f.lower AS c_lower, f.forecast AS c_forecast, f.upper AS c_upper, f.served_lower AS c_served_lower, f.served_upper AS c_served_upper, f.model_version AS c_version
            FROM forecasts f JOIN forecasts a ON a.target_date = f.target_date AND a.role = 'champion'
            LEFT JOIN monitoring m ON m.date = f.target_date
            WHERE f.role = 'challenger' AND f.model_version IN ({marks}) ORDER BY f.target_date""", tuple(versions))
    last = store.query("SELECT MAX(target_date) AS day FROM forecasts WHERE role = 'champion'")[0]["day"]
    scored = [r for r in rows if r["actual"] is not None and r["score"] is not None][:limit]
    end = scored[-1]["day"] if limit and len(scored) == limit else last
    for r in scored:
        r["q"] = quantiles
        r["c_score"] = float(pinball_daily(np.array([r["actual"]], dtype=float), np.array([[r["c_lower"], r["c_forecast"], r["c_upper"]]], dtype=float), np.asarray(quantiles))[0])
    # A refit can replace either side before its first new forecast has a score.
    pairs = list(dict.fromkeys((r["c_version"], r["version"]) for r in rows if r["day"] <= end))
    return scored, sum(1 for r in rows if (r["actual"] is None or r["score"] is None) and r["day"] < end), pairs


def _side(rows: list[dict], p: str) -> dict:
    y = np.array([r["actual"] for r in rows], dtype=float)
    pick = lambda name: np.array([r[f"{p}served_{name}"] if r[f"{p}served_{name}"] is not None else r[f"{p}{name}"] for r in rows], dtype=float)  # noqa: E731
    low, high, mid = pick("lower"), pick("upper"), np.array([r[f"{p}forecast"] for r in rows], dtype=float)
    return {"error": np.abs(y - mid), "score": np.array([r[f"{p}score"] for r in rows], dtype=float), "inside": (low <= y) & (y <= high), "above": y > high, "below": y < low, "width": high - low}


def _performance(rows: list[dict], unit: str, simple: list[dict] | None) -> list[dict]:
    c, a, s = _side(rows, "c_"), _side(rows, ""), _side(simple, "s_") if simple else None
    third = [s["error"].mean(), s["score"].mean(), s["inside"].sum(), s["above"].sum(), s["below"].sum(), s["width"].mean(), None] if s else [None] * 7
    lines = [
        (f"average error ({unit})", c["error"].mean(), a["error"].mean(), "lower", 2), ("pinball loss", c["score"].mean(), a["score"].mean(), "lower", 3),
        ("nights inside the range", c["inside"].sum(), a["inside"].sum(), "higher", 0), ("nights above the range", c["above"].sum(), a["above"].sum(), "lower", 0),
        ("nights below the range", c["below"].sum(), a["below"].sum(), "lower", 0), (f"average width ({unit})", c["width"].mean(), a["width"].mean(), "narrower", 1),
        ("nights it was closer", (c["error"] < a["error"] - 1e-9).sum(), (a["error"] < c["error"] - 1e-9).sum(), "higher", 0)]
    out = []
    for (what, mine, theirs, good, digits), plain in zip(lines, third, strict=True):
        gap = float(mine) - float(theirs)
        equal = abs(gap) < 0.5 * 10 ** -digits
        better = "equal" if equal else "candidate" if (gap > 0) == (good == "higher") else "in service"
        out.append({"measure": what, "candidate": f"{mine:.{digits}f}", "in service": f"{theirs:.{digits}f}", baseline.NAME: "not compared" if plain is None else f"{plain:.{digits}f}", "difference": "0" if equal else f"{gap:+.{digits}f}".replace("-", "−"),
                    "better": better})
    return out


NO_NUMBERS = "no plain coefficients"
TREES = {"HistGBDT", "LightGBM", "XGBoost"}


def _side_by_side(state: dict, record: dict, version: str, against: str, models: dict[str, str]) -> list[dict]:
    runs, kinds = state.get("runs", {}), {}
    if state.get("champion") == against:
        kinds[against] = (state.get("champion_spec") or {}).get("kind")
    kinds[version] = record["kind"]
    lines = []
    for what, value in (
        ("version", lambda v, r: f"v{v}"), ("model kind", lambda v, r: models.get(v) or lineage._name({"model_kind": r.get("model_kind") or kinds.get(v)})), ("inputs", lambda v, r: r.get("columns")),
        ("settings", lambda v, r: r.get("settings")), ("trained on", lambda v, r: f"{r['train_start']} to {r['train_end']}" if r.get("train_end") else None),
        ("dataset version", lambda v, r: r.get("data_version")),
    ):
        mine, theirs = (value(v, runs.get(v, {})) or "not recorded" for v in (version, against))
        lines.append({"what": what, "candidate": str(mine), "in service": str(theirs), "differs": "yes" if mine != theirs else "same"})
    # What each learned, one number a row: a model may have more than twenty, too many for one cell.
    mine, theirs = (registry.numbers(runs.get(v, {}).get("learned")) for v in (version, against))
    missing = ["tree model" if models.get(v) in TREES else NO_NUMBERS for v in (version, against)]
    if not mine and not theirs:
        return [*lines, {"what": "learned", "candidate": missing[0], "in service": missing[1], "differs": "not compared"}]
    for name in [*mine, *(n for n in theirs if n not in mine)]:
        a, b = (side.get(name, "not an input" if side else empty) for side, empty in zip((mine, theirs), missing))
        lines.append({"what": f"learned · {name}", "candidate": a, "in service": b, "differs": "yes" if a != b else "same"})
    return lines


def _average(scores: dict[str, float], nights: list[dict]) -> float | None:
    found = [scores.get(n["day"]) for n in nights]
    return float(np.mean(found)) if found and None not in found else None


def rule(state: dict) -> tuple[float, str]:
    """(margin in percent, the rule in words), from the stored policy."""
    margin = (state.get("policy") or {}).get("margin_percent")
    if margin is None:
        return 0.0, "promoted if its mean pinball loss over the trial is not above that of the version in service"
    return float(margin), "promoted only if its mean pinball loss over the trial is lower" + (f" by at least {margin:g} %" if margin else "")


def wins(state: dict, candidate: float, active: float) -> bool:
    from .policies import lower

    margin = (state.get("policy") or {}).get("margin_percent")
    return candidate <= active if margin is None else lower(candidate, active * (1 - margin / 100))


def trials(store, records: list[dict] | None = None) -> list[dict]:
    """Every trial, oldest first."""
    state, out = store.get_state(), []
    unit = (state.get("display") or {}).get("unit", "units")
    unit = "bags" if unit == "túi" else unit
    planned = state.get("shadow_days")
    # A pool names each of its models; two of them can be of one kind.
    trained = ((e["model_version"], json.loads(e["details"])) for e in store.query("SELECT model_version, details FROM model_events WHERE event = 'train'"))
    models = {v: lineage._name(d) for v, d in trained if d.get("model")}
    for r in reversed(records if records is not None else lineage.build(store)):
        if "nights" not in r["trial"]:
            continue
        running = r["status"] == "trial"
        nights, left_out, pairs = _nights(store, r["versions"], state["quantiles"], None if running else r["trial"]["nights"])
        version, against = pairs[-1] if pairs else (r["versions"][-1], r["compared_with"])
        begun = r["trial"].get("from") or r["started"]
        last = nights[-1]["day"] if nights else begun
        margin, says = rule(state)
        means = [float(np.mean([n[k] for n in nights])) for k in ("c_score", "score")] if nights else None
        change = lineage.percent(*means) if means else None
        would = means and wins(state, *means)
        if running:
            head = f"v{version} on trial beside v{against}, night {len(nights)} of {planned}"
            stand = (f"would be {'promoted' if would else 'discarded'} if the trial ended today: pinball {lineage.signed(change)}" if means else "no night scored yet")
            stand += f"; provisional until night {planned}"
        else:
            head = f"v{version} beside v{against}, {begun} to {last}, {r['outcome']}"
            stand = f"{r['outcome']}: pinball {lineage.signed(change)}" if means else r["outcome"]
        if len(pairs) > 1:
            head += "; earlier " + ", ".join(f"v{c} beside v{a}" for c, a in pairs[:-1])
        sure = baseline.certainty([n["day"] for n in nights], [n["c_score"] for n in nights], [n["score"] for n in nights]) if nights else None
        due = str((pd.Timestamp(begun) + pd.Timedelta(days=int(planned) + left_out)).date()) if running and planned else r["on"]
        total, line = 0.0, []
        for n in nights:
            total += n["c_score"] - n["score"]
            errors = abs(n["actual"] - n["c_forecast"]), abs(n["actual"] - n["forecast"])
            line.append({
                "day": n["day"], "real": n["actual"], "candidate": n["c_forecast"], "in_service": n["forecast"],
                "c_lower": n["c_served_lower"] if n["c_served_lower"] is not None else n["c_lower"], "c_upper": n["c_served_upper"] if n["c_served_upper"] is not None else n["c_upper"],
                "a_lower": n["served_lower"] if n["served_lower"] is not None else n["lower"], "a_upper": n["served_upper"] if n["served_upper"] is not None else n["upper"],
                "error_candidate": errors[0], "error_in_service": errors[1], "pinball_candidate": n["c_score"], "pinball_in_service": n["score"], "running": total,
                "closer": "equal" if abs(errors[0] - errors[1]) < 1e-9 else "candidate" if errors[0] < errors[1] else "in service"})
        out.append({
            "id": r["id"], "from": begun, "to": last, "running": running, "version": version, "against": against, "title": head,
            "means": means, "certainty": sure, "average": _average(simple_scores(store, state["quantiles"]), nights), "would_win": bool(would) if means else None,
            "who": [*_side_by_side(state, r, version, against, models)],
            "progress": [{"what": k, "said": v} for k, v in (
                ("status", "running" if running else "finished"), ("nights compared", f"{len(nights)} of {planned}" + (f", {left_out} without a real number left out of both sides" if left_out else "")),
                ("started", begun), ("decision expected" if running else "decided", str(due)), ("why it started", r["why"]), ("decision record", r["id"]),
                ("rule", says), ("where it stands" if running else "result", stand), ("how certain", baseline.said(sure, means and means[1]) or "no night scored yet"))],
            # Every planned night, so that the axis of a chart shows whole nights from the first day of a trial on.
            "axis": [{"day": str((pd.Timestamp(begun) + pd.Timedelta(days=i)).date())} | next((x for x in line if x["day"] == str((pd.Timestamp(begun) + pd.Timedelta(days=i)).date())), {})
                     for i in range(max((pd.Timestamp(last) - pd.Timestamp(begun)).days + 1, int(planned or 0)))],
            "performance": _performance(nights, unit, _simple_rows(store, nights)) if nights else [], "nights": line})
    return out


def flag(state: dict, records: list[dict], found: list[dict]) -> dict:
    """Is a trial running, in one line. Never a bare dash."""
    if found and found[-1]["running"]:
        return {"active": True, "text": f"yes · {found[-1]['title'].replace(' on trial beside ', ' against ')}"}
    if not state.get("shadow_days"):
        return {"active": False, "text": "no · this system does not use shadow trials"}
    if not found:
        return {"active": False, "text": "no · no candidate has been on trial yet"}
    last = next(r for r in records if r["id"] == found[-1]["id"])
    return {"active": False, "text": f"no · no candidate on trial; last trial v{found[-1]['version']}, {last['outcome']}"}
