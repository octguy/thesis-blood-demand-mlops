"""What the measures and limits of one store mean, in one line each, for the operations board.

Every number comes from the stored state, which holds what the configuration and the reference year gave. A limit that the
store does not have is not mentioned.
"""

from __future__ import annotations


def _check(policy: dict, unit: str) -> str:
    """How a candidate comes to a trial, and what happens to a refit."""
    kind, gate = policy.get("kind"), policy.get("refit_gate")
    if kind is None:
        return "A slightly worse candidate may pass the quality check within the tolerance and go on trial."
    if kind not in ("scheduled", "pool"):
        return "This setup keeps its first model."
    if rule := policy.get("life_cycle"):
        n = rule["periods"]
        update = f"An update is used the same night, if it forecasts the last {n} days better than the version in use; neither has learned them. A tie keeps the version in use."
        return update if kind == "scheduled" else (
            f"{update} A signal asks for an update first. All {len(policy.get('models') or {})} kinds of model are compared only when that is not enough: the update was refused, the new version is still wrong, or the version in use is too new to be judged. "
            f"Only a better model goes on trial, for {n} nights, in which nothing learns.")
    refit = "A refit by the calendar has no trial. It is used the same night" + (
        f", unless its forecasts of the {gate['window_days']} days before it differ from those of the version before by more than {gate['tolerance']:.2f} {unit} on average." if gate else ".")
    if tuned := policy.get("finetune"):
        refit += f" {', '.join(tuned)} is fine-tuned: it keeps its trees and learns more of them from the new days. Every other model is fitted again from nothing."
    if kind == "pool" and not all(policy.get(k) is not None for k in ("models", "comparison_days", "shadow_days")):
        return "The check compares the models in the pool. " + refit
    return refit if kind == "scheduled" else (
        f"While the alert for nights above the range is open, the quality check compares all {len(policy.get('models') or {})} kinds of model on the same last {policy['comparison_days']} days; "
        f"only one that is better than the version in service goes on trial, for {policy['shadow_days']} nights. {refit}")


def build(state: dict) -> dict:
    policy, limits = state.get("policy") or {}, state.get("rule_thresholds") or {}
    unit = (state.get("display") or {}).get("unit") or "units"
    unit = "bags" if unit == "túi" else unit
    known = state.get("configurations") or []
    first = (known[0]["settings"]["operations"].get("initial_validation") or {}) if known else {}
    year = f"the check on {first['start']} to {first['end']}" if first.get("start") and first.get("end") else "the check before operation"
    window, q = policy.get("window_days"), state.get("quantiles") or []
    shares = ", ".join(f"{100 * v:g} %" for v in q[:-1]) + f" and {100 * q[-1]:g} %" if len(q) > 1 else "the forecast quantiles"
    reference, base = state.get("reference_score"), state.get("reference_coverage")
    warning, critical = limits.get("score_ratio_warning"), limits.get("score_ratio_critical")
    pinball = [f"Mean over the quantiles {shares}; the middle one is the median, which is the middle forecast. Unit: {unit}."]
    if reference is not None:
        pinball.append(f"Reference {reference:.2f}: the mean loss in {year}.")
        if critical is not None and warning is None:
            pinball.append(f"Alert above {reference * critical:.2f} = {critical:.2f} times the reference: the highest mean of {window} nights in that check.")
        elif critical is not None:
            pinball.append(f"Critical above {reference * critical:.2f} = {critical:.2f} times the reference" + (f"; warning would begin at {warning:g} times, which is higher, so it is never drawn" if warning and warning >= critical else "") + ".")
        if state.get("error_limit") is not None:
            pinball.append("The alert counts the loss as a share of the 90-day level, so its limit in units rises and falls with demand.")
        if warning is not None and (critical is None or warning < critical):
            pinball.append(f"{'Alert' if critical is None else 'Warning'} above {reference * warning:.2f} = {warning:g} times the reference.")
    coverage = ["Served is the raw range of the model, widened or narrowed every night by how far recent real numbers fell outside it." if state.get("cal_scores")
                else "This setup shows the raw range of the model without adjustment, so both lines are the same."]
    if state.get("nominal_coverage") is not None:
        coverage.append(f"Target {100 * state['nominal_coverage']:.0f} % of the nights.")
    low, lowest = limits.get("coverage_drop"), limits.get("coverage_drop_critical")
    if base is not None and low is None and lowest is not None:
        coverage.append(f"The raw range covered {100 * base:.0f} % in {year}; alert below {100 * (base - lowest):.0f} %, the lowest share of {window} nights in that check.")
    elif base is not None and low is not None:
        said = [f"alert below {100 * (base - low):.0f} %"] if lowest is None else [f"warning below {100 * (base - low):.0f} %"] * (low < lowest) + [f"critical below {100 * (base - lowest):.0f} %"]
        coverage.append(f"The raw range covered {100 * base:.0f} % in {year}; {', '.join(said)}.")
    psi_days, reference_days = policy.get("psi_window_days"), policy.get("psi_reference_days") or 365
    psi = [f"Compares the last {psi_days} days of demand with the {reference_days} days before the model in service was trained. Measured every {policy.get('psi_every_days') or 7} nights."]
    if policy.get("psi_warning") is not None:
        psi.append(f"Warning above {policy['psi_warning']:g}, critical above {policy['psi_critical']:g}: the usual limits for PSI, not proven for blood demand.")
    else:
        psi.append("This setup only measures it: no limit and no alert.")
    nights = f"in the last {window} nights" if window else "in the last nights"
    margin = policy.get("margin_percent")
    triggers = policy.get("trigger_rules")
    if triggers is None:
        triggers = ["upper_misses"] if policy.get("kind") == "pool" else []
    return {
        "unit": unit, "pinball": " ".join(pinball), "coverage": " ".join(coverage), "psi": " ".join(psi),
        "misses": " ".join(f"Alert from {policy[k]} nights {side} {nights}{act}." for k, side, act in (
            ("upper_misses", "above", ", which asks for an update first" if policy.get("life_cycle") and policy.get("kind") == "pool" else "" if policy.get("level") else ", which starts a comparison of all models" if policy.get("kind") == "pool" else ", which also starts a check of a new model" if "upper_misses" in triggers else ""),
            ("lower_misses", "below", ", for information only")) if policy.get(k) is not None) or "This setup has no alert for it.",
        "rule": f"The candidate must be better by at least {margin:g} %." if margin else "The candidate must be better." if margin == 0
                else "The rule is \"not worse\", so a difference of 0.0 % is promoted: the candidate has learned from newer data.",
        "check": _check(policy, unit),
        "rules": {
            "error_too_high": f"mean pinball loss {nights}, in {unit} · chart Pinball loss",
            "coverage_too_low": f"share of nights inside the raw range {nights} · chart Inside the range",
            "upper_misses": f"nights with demand above the range {nights} · chart Nights outside the range",
            "lower_misses": f"nights with demand below the range {nights} · chart Nights outside the range",
            "demand_drift": f"PSI of the last {psi_days} days of demand, no unit · chart Shift of demand",
        },
    }
