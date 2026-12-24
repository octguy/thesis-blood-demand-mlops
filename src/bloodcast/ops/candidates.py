"""Developer sign-off and feature checks for new model proposals."""

from ..features import BASELINE_COLUMNS
from ..models import LINEAR_RESQ_KINDS, QUANTILE_MEMBER_KINDS, StatsModel


def candidate_from_config(config: dict, name: str = "") -> dict:
    """Select a signed entry or accept a legacy inline/model specification."""
    if not isinstance(config, dict):
        raise ValueError("Expected a candidate mapping")
    if "candidates" in config:
        entries = config["candidates"]
        if not name or not isinstance(entries, dict) or name not in entries:
            raise ValueError("Provide a valid candidate_name from candidates")
        spec = entries[name]
        if not isinstance(spec, dict) or spec.get("status") != "approved":
            raise ValueError(f"Candidate {name!r} requires status: approved")
        return {**spec, "name": name}
    if name:
        raise ValueError("candidate_name requires a candidates mapping")
    return config.get("model", config)


def validate_candidate(spec: dict, available, *, preview: bool = False) -> None:
    """Keep implicit all-column defaults out of new feature-based proposals."""
    if not isinstance(spec, dict) or not isinstance(spec.get("kind"), str):
        raise ValueError("Candidate requires a model kind")
    if "status" in spec and spec["status"] != "approved":
        if not (preview and spec["status"] == "proposed"):
            raise ValueError("Candidate requires status: approved")
    kind = spec["kind"]
    if (
        kind in BASELINE_COLUMNS
        or kind in StatsModel.CLASSES
        or kind == "residual_quantile"
    ):
        return
    if kind not in LINEAR_RESQ_KINDS | QUANTILE_MEMBER_KINDS | {"gradient_boosting"}:
        raise ValueError(f"Unknown candidate kind: {kind!r}")
    if not isinstance(spec.get("params", {}), dict):
        raise ValueError("Candidate params must be a mapping")
    cols = spec.get("columns")
    if (
        not isinstance(cols, list)
        or not cols
        or any(not isinstance(c, str) or not c.strip() for c in cols)
        or len(set(cols)) != len(cols)
    ):
        raise ValueError(
            "Candidate columns must be an explicit non-empty list of unique feature names"
        )
    invalid = [c for c in cols if c == "y" or c not in available]
    if invalid:
        raise ValueError(
            f"Invalid candidate columns (target or unavailable): {invalid}"
        )
    anchor = spec.get("target_anchor")
    if anchor is not None and (
        not isinstance(anchor, str) or not anchor.strip() or anchor == "y" or anchor not in available
    ):
        raise ValueError(f"Invalid candidate target_anchor: {anchor!r}")
