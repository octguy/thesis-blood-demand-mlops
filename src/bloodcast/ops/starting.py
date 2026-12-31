"""Which model does each forecast start with? The configuration decides: a name, or `auto`.

`policy.starting_model` is for tomorrow, `horizons.<name>.model` for a longer period. With `auto` every model of the pool forecasts the
`policy.starting_days` days before operation begins, walking forward: updated every `cadence_days`, by the rule for its kind, from the
days before each update. The lowest pinball starts. Nothing from the first day of operation on is read, so a replay of a year is not
helped by a choice that has seen that year. The choice and all scores are kept in the state (`starting_models`) and in the first
`train` event. If `policy.training_window` names more than one memory, every model is tried with each of them. Later nights read the choice from the state: it is made once.
"""

from __future__ import annotations

import copy
import itertools

import numpy as np
import pandas as pd

from ..evaluate import pinball_daily
from ..models import finetuned, make_model
from ..policy import lowest

AUTO, TOMORROW = "auto", "day"
DAY = pd.Timedelta(days=1)
LEAST = 180  # days a model must be able to learn from at the first of these forecasts


def recall(ops: dict, state: dict) -> None:
    """Put the choice of this history into the configuration of this process."""
    for name, made in (state.get("starting_models") or {}).items():
        _use(ops, name, made["model"], made.get("learns_from"))


def _use(ops: dict, name: str, model: str, learns_from=None) -> None:
    more = {} if learns_from is None else {"learns_from": learns_from}
    if name == TOMORROW:
        ops["model"] = {**ops["policy"]["models"][model], **more} if more else ops["policy"]["models"][model]
    else:
        ops["horizons"][name] |= {"model": model, **more}


def _walk(ctx, rows: pd.DataFrame, spec: dict, trees: int | None, days: int, begin, start, window: int | None) -> pd.DataFrame:
    """Forecasts of the rows from `begin` to the last period that is over before `start`."""
    model = since = None
    parts, step = [], ctx.ops["policy"]["cadence_days"] * DAY
    last = start - days * DAY
    for origin in pd.date_range(begin, last, freq=step):
        keep = rows.index <= origin - days * DAY
        if window:
            keep &= rows.index >= origin - window * DAY
        known = rows[keep].dropna(subset=["y"])
        new = known[known.index > since - days * DAY] if since is not None else known[:0]
        model = (finetuned(model, new, trees) if trees and model is not None and len(new) else None) or make_model(spec).fit(known)
        since, block = origin, rows.loc[origin:min(origin + step - DAY, last)]
        parts.append(pd.DataFrame(model.predict(block), index=block.index, columns=ctx.quantiles))
    return pd.concat(parts)


def compared(ctx, days: int, start, back: int) -> tuple[dict[tuple, float], pd.Index]:
    """Pinball of every model of the pool, with every memory it may have, on the periods of the `back` days before `start`, and the first days of those periods."""
    from .daily import memories, model_spec, training_window
    from .longer import table

    policy, rows = ctx.ops["policy"], table(ctx, days)
    begin = max(start - back * DAY, rows["y"].first_valid_index() + (LEAST + days) * DAY)
    if begin > start - (days + 27) * DAY:
        raise ValueError(f"starting_model: auto has too few days before {start.date()} to compare models on. Name the model instead")
    scores, on = {}, None
    for (name, spec), memory in itertools.product(policy["models"].items(), memories(ctx.ops)):
        f = _walk(ctx, rows, model_spec(ctx, copy.deepcopy(spec)), (policy.get("finetune") or {}).get(name), days, begin, start, training_window(ctx.ops, memory))
        y = rows["y"].reindex(f.index)
        on = y.dropna().index
        loss = pinball_daily(y[on] * days, f.loc[on] * days, ctx.quantiles)
        if not np.isfinite(loss).all():
            raise ValueError(f"starting_model: {name} has no forecast for some of the compared days")
        scores[name, memory] = float(np.mean(loss))
    return scores, on


def choose(ctx, start) -> dict:
    """Decide every `auto` with the days before `start`, and say how each model came to be the first one."""
    from .daily import memories

    start, made, several = pd.Timestamp(start), {}, len(memories(ctx.ops)) > 1
    asked = {TOMORROW: (1, ctx.ops["policy"].get("starting_model") or ctx.ops["model"]["name"]),
             **{name: (h["days"], h["model"]) for name, h in (ctx.ops.get("horizons") or {}).items()}}
    for name, (days, wanted) in asked.items():
        if wanted == AUTO:
            scores, on = compared(ctx, days, start, ctx.ops["policy"]["starting_days"])
            model, memory = lowest(scores)[0]
            made[name] = {"model": model, "chosen_by": "system", "scores": {m: min(v for (n, _), v in scores.items() if n == m) for m, _ in scores},
                          **({"learns_from": memory, "tried": [{"model": n, "learns_from": w, "loss": v} for (n, w), v in scores.items()]} if several else {}),
                          "first_day": str(on[0].date()), "last_day": str((on[-1] + (days - 1) * DAY).date()), "compared": len(on)}
        else:
            made[name] = {"model": wanted, "chosen_by": "configuration", **({"learns_from": memories(ctx.ops)[0]} if several else {})}
        _use(ctx.ops, name, made[name]["model"], made[name].get("learns_from"))
    ctx.store.set_state({"starting_models": made})
    return made
