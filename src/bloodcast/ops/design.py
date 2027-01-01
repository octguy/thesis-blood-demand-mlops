"""Is a stored history of the design that this configuration describes?

Two designs never go on in one chain of decisions: the models, the alerts and the rules of a trial would change in the middle, and
nobody could say later which rule a decision followed. So everything that continues a history asks here first, before it writes
anything to the store or to MLflow. Reading is always allowed: the pages show an old history until the new one is loaded.
A change of a number inside one design is not decided here: that is a release (flows._release_gate).
"""

from __future__ import annotations

import contextlib
import copy
import json

from . import database, store as stores

WHAT_TO_DO = (
    "Nothing was changed, and the pages still show this history. Load a history of this design first. "
    "On AWS (infra/ecs): ./job.sh load s3://BUCKET/history/2019.tar --replace, which saves the present history before it replaces it. "
    "With ./demo: ./demo backup, then ./demo reset, then ./demo up. "
    "To go on with this history instead, use the image that made it")


class OtherDesign(RuntimeError):
    """The history was made by another design. It was not touched."""


def _words(policy: dict | None) -> str:
    kind = (policy or {}).get("kind")
    if kind is None:
        return "one kind of model, trained again on an alert or by the calendar"
    return f"policy '{kind}'" + (f" with {len(policy['models'])} kinds of model ({', '.join(policy['models'])})" if policy.get("models") else "")


def differences(state: dict, ops: dict) -> list[str]:
    """What sets the two apart, one phrase each. An empty state is of every design."""
    if not state:
        return []
    from .policies import resolve

    ops = copy.deepcopy(ops)
    resolve(ops)
    ours, found = ops.get("policy") or {}, []
    if (theirs := state.get("policy")) is not None and (theirs.get("kind"), sorted(theirs.get("models") or {})) != (ours.get("kind"), sorted(ours.get("models") or {})):
        found.append(f"the history has {_words(theirs)}, the configuration {_words(ours)}")
    if theirs is not None and (theirs.get("finetune") or {}) != (ours.get("finetune") or {}):
        said = lambda p: ", ".join(p.get("finetune") or {}) or "no model"  # noqa: E731
        found.append(f"the history fine-tunes {said(theirs)}, the configuration {said(ours)}" if set(theirs.get("finetune") or {}) != set(ours.get("finetune") or {})
                     else "the two add another number of trees when they fine-tune")
    if theirs is not None and (old := theirs.get("training_window", "all")) != (new := ours.get("training_window", "all")):
        said = lambda w: f"{' or '.join(map(str, w['any_of']))} (changes after: {w['changes_after']})" if isinstance(w, dict) else w  # noqa: E731
        found.append(f"the history learns from {said(old)} days, the configuration from {said(new)}")
    if theirs is not None and (theirs.get("life_cycle") or {}) != (ours.get("life_cycle") or {}):
        found.append("the two find a problem and act on it by other rules")
    # What the history began with, not what serves now: a model that won its trial is no other design.
    began = {k: (v["days"], state.get("starting_models", {}).get(k, {}).get("model")) for k, v in (state.get("horizons_in_use") or {}).items()}
    asked = {k: (v["days"], began.get(k, (None, None))[1] if v["model"] == "auto" else v["model"]) for k, v in (ops.get("horizons") or {}).items()}
    if theirs is not None and began != asked:
        found.append(f"the history has these models for longer periods (days, first model): {began or 'none'}, the configuration {asked or 'none'}")
    if (name := state.get("registered_model")) and name != ops["registered_model"]:
        found.append(f"its model is registered as {name!r}, not {ops['registered_model']!r}")
    return found


def check(place, ops: dict, what: str = "This history") -> None:
    """Refuse a store of another design. `place`: its file or address; one that does not exist yet is fine."""
    if not database.exists(place):
        return
    # Not read-only: after a crash only a connection that may write can undo what SQLite had begun. It writes nothing itself.
    with contextlib.closing(database.connect(place, stores.BUSY_TIMEOUT_SECONDS)) as conn:
        if not stores.has_table(conn, "state"):
            return
        state = {r["key"]: json.loads(r["value"]) for r in database.query(conn, "SELECT key, value FROM state WHERE key IN ('policy', 'registered_model', 'horizons_in_use', 'starting_models')")}
    if found := differences(state, ops):
        raise OtherDesign(f"{what} was made by another design: {'; '.join(found)}. {WHAT_TO_DO}.")
