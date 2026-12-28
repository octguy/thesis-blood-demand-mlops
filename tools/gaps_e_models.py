"""One-step comparators for G15. All fitted parameters use rows strictly before the origin."""

import logging
from itertools import product

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from statsforecast.models import ARIMA

from bloodcast.features import WEEKDAY_NAMES

Q = [0.1, 0.5, 0.9]
SEEDS = range(42, 52)
OUTSIDE = ["exog_max_temp", "exog_min_temp", "exog_rainy", "holiday", "holiday_x_weekday",
           "week_before_holiday", "week_after_holiday"]
CALENDAR = [f"weekday_{d}" for d in WEEKDAY_NAMES]
HISTORY = [f"lag_{n}" for n in (1, 2, 3, 7, 14, 28)] + ["roll_mean_7", "roll_mean_28"]
TARGETS = ["direct", "deviation"]
GRID = {
    "LSTM": list(product(TARGETS, [7, 14], [8, 16, 32])),
    "RF": list(product(TARGETS, [5, 15, 30], [0.5, 1.0])),
    "Prophet": list(product([0.001, 0.01, 0.05], [0.1, 1.0], [0, 3])),
    "ARIMAX": list(product([(1, 0, 0), (0, 0, 1), (1, 0, 1), (1, 1, 0), (0, 1, 1), (1, 1, 1)],
                           [(1, 0, 0), (0, 0, 1)])),
}


def sequences(x, steps):
    return x[np.maximum(np.arange(len(x))[:, None] - np.arange(steps-1, -1, -1), 0)]


def lstm(x, y, rows, n, steps, hidden, seed):
    import torch
    from torch import nn

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    q = torch.tensor(Q)

    def train(learn, epochs=None):
        torch.manual_seed(seed)
        network = nn.LSTM(x.shape[1], hidden, batch_first=True)
        head = nn.Linear(hidden, 3)
        opt = torch.optim.Adam([*network.parameters(), *head.parameters()], lr=0.01)
        mu, scale = x[learn].mean(0), x[learn].std(0)
        inputs = torch.tensor(sequences((x-mu) / np.where(scale == 0, 1, scale), steps), dtype=torch.float32)
        center, sd = y[learn].mean(), y[learn].std() or 1
        target = torch.tensor((y-center) / sd, dtype=torch.float32)

        def predict(batch):
            return head(network(batch)[0][:, -1])

        def loss(batch, labels):
            error = labels[:, None] - predict(batch)
            return torch.maximum(q * error, (q-1) * error).mean()

        batch, labels = inputs[learn], target[learn]
        if epochs is None:
            valid = rows[-56:]
            check, truth = inputs[valid], target[valid]
        best, chosen = np.inf, 0
        for epoch in range(1, (epochs or 100) + 1):
            opt.zero_grad()
            loss(batch, labels).backward()
            opt.step()
            if epochs is None:
                with torch.no_grad():
                    score = loss(check, truth).item()
                if not np.isfinite(score):
                    raise ValueError("Nonfinite validation loss")
                if score < best:
                    best, chosen = score, epoch
                if epoch - chosen == 10:
                    break
        if epochs is None:
            return chosen
        with torch.no_grad():
            return predict(inputs[n:]).numpy() * sd + center

    count = train(rows[:-56])
    return train(rows, count), count


def prophet(frame, rows, n, change, prior, yearly):
    from prophet import Prophet

    logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
    model = Prophet(changepoint_prior_scale=change, seasonality_prior_scale=prior, weekly_seasonality=3,
                    yearly_seasonality=yearly or False, daily_seasonality=False, uncertainty_samples=0)
    for name in OUTSIDE:
        model.add_regressor(name, prior_scale=prior)
    data = frame[OUTSIDE].assign(ds=frame.index)
    train = data.iloc[rows].assign(y=frame.y.iloc[rows])
    model.fit(train, seed=42)
    fitted = model.predict(data).yhat.to_numpy()
    errors = train.y.to_numpy() - fitted[rows]
    return fitted[n:, None] + np.quantile(errors, Q)


def arimax(frame, rows, n, order, seasonal):
    x = frame[OUTSIDE].to_numpy(float)
    y = frame.y.to_numpy(float)
    model = ARIMA(order=order, season_length=7, seasonal_order=seasonal, include_mean=order[1] == 0)
    model.fit(y[:n], X=x[:n])
    errors = y[:n] - model.predict_in_sample()["fitted"]
    offsets = np.quantile(errors[rows[rows >= 28]], Q)
    point = [model.forward(y[:i], h=1, X=x[:i], X_future=x[i:i+1])["mean"][0] for i in range(n, len(y))]
    return np.maximum(point, 0)[:, None] + offsets, model.model_["code"]


def predict(frame, gaps, origin, family, params, seed=42):
    n = frame.index.get_loc(origin)
    rows = np.flatnonzero(~frame.index[:n].isin(gaps))
    info = {}
    if family == "ARIMAX":
        pred, info["optimizer_code"] = arimax(frame, rows, n, *params)
    elif family == "Prophet":
        pred = prophet(frame, rows, n, *params)
    else:
        target, first, second = params
        prefix = "dev_" if target == "deviation" else ""
        anchor = frame.level_90.to_numpy() if prefix else np.zeros(len(frame))
        x = frame[CALENDAR + OUTSIDE + [prefix + c for c in HISTORY]].to_numpy(float)
        y = frame.y.to_numpy()[:n] - anchor[:n]
        if family == "RF":
            model = RandomForestRegressor(n_estimators=300, min_samples_leaf=first, max_features=second,
                                          oob_score=True, random_state=seed, n_jobs=1)
            model.fit(x[rows], y[rows])
            offsets = np.quantile(y[rows] - model.oob_prediction_, Q)
            pred = model.predict(x[n:])[:, None] + offsets
        elif family == "LSTM":
            pred, info["epochs"] = lstm(x, y, rows, n, first, second, seed)
        else:
            raise ValueError(family)
        pred = pred + anchor[n:, None]
    if not np.isfinite(pred).all():
        raise ValueError(f"Invalid {family} forecast")
    return pd.DataFrame(np.sort(pred, axis=1).clip(min=0), index=frame.index[n:], columns=Q), info
