"""Exploratory Zenodo comparison of update rules. No writes to the locked G15 or T4/T5 studies."""

import argparse
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import run_gaps_b as b
from gaps_e_models import CALENDAR, HISTORY, OUTSIDE, SEEDS, Q, sequences

METHODS = ("fixed", "full", "window", "continue")
COLUMNS = CALENDAR + OUTSIDE + HISTORY
# Direct G15 winner on 2017. Median epochs over its 5 origins x 10 seeds.
STEPS, HIDDEN, EPOCHS = 14, 8, 19
WINDOW = 337


def fit(x, y, rows, seed, previous=None):
    import torch
    from torch import nn

    if previous is None:
        torch.manual_seed(seed)
        net, head = nn.LSTM(x.shape[1], HIDDEN, batch_first=True), nn.Linear(HIDDEN, len(Q))
        scale = x[rows].std(axis=0)
        scaler = x[rows].mean(axis=0), np.where(scale == 0, 1, scale), y[rows].mean(), y[rows].std() or 1
        epochs, rate = EPOCHS, 0.01
    else:
        net, head, scaler = previous
        epochs, rate = 10, 0.001
    mu, scale, center, sd = scaler
    batch = torch.tensor(sequences((x - mu) / scale, STEPS)[rows], dtype=torch.float32)
    labels = torch.tensor((y[rows] - center) / sd, dtype=torch.float32)
    opt = torch.optim.Adam([*net.parameters(), *head.parameters()], lr=rate)
    q = torch.tensor(Q)
    for _ in range(epochs):
        opt.zero_grad()
        error = labels[:, None] - head(net(batch)[0][:, -1])
        loss = torch.maximum(q * error, (q - 1) * error).mean()
        loss.backward()
        opt.step()
    return net, head, scaler


def predict(model, x, start):
    import torch

    net, head, (mu, scale, center, sd) = model
    batch = torch.tensor(sequences((x - mu) / scale, STEPS)[start:], dtype=torch.float32)
    with torch.no_grad():
        pred = head(net(batch)[0][:, -1]).numpy() * sd + center
    if not np.isfinite(pred).all():
        raise ValueError("Non-finite LSTM forecast")
    return np.sort(pred, axis=1).clip(min=0)


def walk(frame, gaps, start, cadence, seed):
    """Each test sequence ends at its own shifted feature row, with no recurrent state across examples."""
    dates = frame.index
    x, y = frame[COLUMNS].to_numpy(float), frame.y.to_numpy(float)
    outputs, costs, models = {name: [] for name in METHODS}, [], {}

    def update(name, origin, rows, previous=None):
        n = dates.get_loc(origin)
        began = perf_counter()
        models[name] = fit(x[:n], y[:n], rows, seed, previous)
        costs.append({"method": name, "seed": seed, "origin": origin, "first": dates[rows[0]],
                      "last": dates[rows[-1]], "rows": len(rows), "seconds": perf_counter() - began})

    for origin in pd.date_range(start, dates[-1], freq=cadence * b.DAY):
        n = dates.get_loc(origin)
        end = min(n + cadence, len(frame))
        past = np.flatnonzero(~dates[:n].isin(gaps))
        if origin == start:
            update("fixed", origin, past)
            models["full"] = models["fixed"]
            models["continue"] = deepcopy(models["fixed"])
        else:
            update("full", origin, past)
            update("continue", origin, past[dates[past] >= origin - cadence * b.DAY], models["continue"])
        update("window", origin, past[dates[past] >= origin - WINDOW * b.DAY])
        for name, model in models.items():
            outputs[name].append(pd.DataFrame(predict(model, x[:end], n), index=dates[n:end], columns=Q))
    return {name: pd.concat(parts) for name, parts in outputs.items()}, costs


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    settings = b.inputs(args.source)
    args.work.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    daily, costs, scores, seeds = [], [], [], []
    for year, s in settings.items():
        frame, gaps = b.nightly.make_frame(s)
        start = pd.Timestamp(s["start"])
        days, scored = b.nightly.expected_days(s)
        parts = {name: [] for name in METHODS}
        for seed in SEEDS:
            forecasts, records = walk(frame, gaps, start, s["cadence_days"], seed)
            costs.extend(records)
            for name, pred in forecasts.items():
                if not pred.index.equals(days):
                    raise ValueError(f"Incomplete forecast for {name}")
                parts[name].append(pred)
                loss = b.study.daily_loss(pred.loc[scored].assign(y_true=frame.y), Q)
                seeds.append({"year": year, "method": name, "seed": seed, "pinball": loss.mean()})
        for name, members in parts.items():
            table = pd.concat(members).groupby(level=0).mean().loc[scored].assign(y_true=frame.y)
            scores.append(dict(year=year, method=name, **b.study.score(table, Q)))
            daily.append(table.assign(method=name, loss=b.study.daily_loss(table, Q),
                                      updated=table.index >= start + s["cadence_days"] * b.DAY))
    table = pd.concat(daily).rename_axis("date").reset_index()
    paired = []
    for period, selected in [("pooled", table), ("after_first_update", table[table.updated]),
                             *table.groupby(table.date.dt.year)]:
        losses = selected.pivot(index="date", columns="method", values="loss")
        for ref, candidate in combinations(METHODS, 2):
            gain = losses[ref] - losses[candidate]
            result = b.rob.compare(gain, settings[2018]["bootstrap"])
            result.pop("conclusion")  # Exploratory intervals, no confirmatory verdict.
            paired.append(dict(period=period, candidate=candidate, reference=ref, days=len(gain), **result))
    for file, data in [("daily", table), ("fits", costs), ("scores", scores), ("paired", paired), ("seeds", seeds)]:
        pd.DataFrame(data).to_csv(args.work / f"{file}.csv", index=False)


if __name__ == "__main__":
    main()
