"""Malformed public Zenodo inputs, through the nightly ingestion and blocking checks."""

from types import SimpleNamespace

import pandas as pd

from bloodcast import sources
from bloodcast.ops import daily, policies, received
from bloodcast.validate import DataValidationError, validate

LAST = pd.Timestamp("2018-06-20")
CONTROLS = {"clean", "reordered", "utf8"}


def cases(raw):
    def csv(frame):
        return frame.to_csv(index=False).encode("utf-8-sig")

    clean = csv(raw)
    yield "clean", clean
    yield "renamed", csv(raw.rename(columns={"D2": "regular"}))
    yield "missing_D1", csv(raw.drop(columns="D1"))
    yield "missing_weather", csv(raw.drop(columns="MaxTemp"))
    yield "reordered", csv(raw.iloc[:, ::-1])
    yield "utf8", clean[3:]
    yield "utf16", clean.decode("utf-8-sig").encode("utf-16")
    yield "invalid_byte", clean[:-2] + b"\xff\n"
    for name, fmt in [("iso", "%Y-%m-%d"), ("day_first", "%d/%m/%Y")]:
        yield name, csv(raw[["D1", "D2", "MaxTemp", "MinTemp", "rainy"]].assign(date=raw.index.strftime(fmt)))
    for name, cols in [
        ("weekday", sources.WEEKDAYS),
        ("month", sources.MONTHS),
        ("year", ["Y2016", "Y2017", "Y2018", "Y2019"]),
    ]:
        bad = raw.copy()
        bad.loc[LAST, cols] = 0
        bad.loc[LAST, cols[0]] = 1
        yield name, csv(bad)
    yield "duplicate", csv(pd.concat([raw, raw.tail(1)]))
    for days in [1, 7]:
        yield f"missing_{days}", csv(raw.drop(pd.date_range("2018-06-05", periods=days)))
    yield "cut_row", csv(raw.iloc[:-1])
    if len(str(raw.at[LAST, "D2"])) < 2:
        raise ValueError("No final digit to remove")
    yield "cut_digit", clean[:-2]
    for col in ["D1", "MaxTemp"]:
        bad = raw.astype({col: object})
        bad.loc[LAST, col] = "oops"
        yield f"text_{col}", csv(bad)
    yield "swapped_labels", csv(raw.rename(columns={"D1": "D2", "D2": "D1"}))


def ingest(source, features, ops):
    before = LAST + pd.Timedelta(days=1)
    received.refuse_later(source, LAST)
    data = received.read(source, received.file_until(source, {}, before))
    pcfg = {"source": source, "features": features}
    validate(data, ["platelet_total"], received.allowed_gaps(ops, pcfg), through=LAST, exog_filled=True)
    total, imputed, frame = daily._demand_frame(data, "platelet_total", features, LAST)
    ctx = SimpleNamespace(
        data=data,
        pcfg=pcfg,
        ops=ops,
        total=total,
        imputed=imputed,
        frame=frame,
        target="platelet_total",
        store=SimpleNamespace(path=source["path"].with_suffix(".db")),
    )
    policies.look_at_data(ctx, before)
    return data.demand.pivot(index="date", columns="series", values="y").join(data.exog, how="outer")


def files(run, out, save, read):
    s = run.s
    raw = pd.read_csv(s["source"]["path"], nrows=(LAST - pd.Timestamp(s["source"]["start_date"])).days + 1)
    raw.index = pd.date_range(s["source"]["start_date"], LAST)
    source = {**s["source"], "path": out / "broken.csv"}
    features = {**s["features"], "holidays": read(s["holidays_file"])["holidays"]}
    ops = read("configs/public/ops_zenodo_prod2019.yaml")
    expected = raw.rename(
        columns={"D1": "platelet_emergency", "D2": "platelet_regular", "MaxTemp": "max_temp", "MinTemp": "min_temp"}
    )
    expected["platelet_total"] = raw.D1 + raw.D2
    expected = expected[["platelet_emergency", "platelet_regular", "platelet_total", "max_temp", "min_temp", "rainy"]]
    rows = []
    for name, content in cases(raw):
        source["path"].write_bytes(content)
        row = {"case": name, "control": name in CONTROLS, "scenario": "real" if name == "clean" else "simulated"}
        try:
            got = ingest(source, features, ops)
        except (ValueError, KeyError, DataValidationError) as exc:
            if name in CONTROLS:
                raise
            message = " ".join(str(exc).splitlines())
            clear = any(word in message for word in ("D1", "D2", "MaxTemp", "Monday", "dòng", "2018-", "oops", "codec"))
            outcome = "refused_clear" if clear else "refused_unclear"
            if isinstance(exc, policies.UnknownDays):
                missing = (
                    raw.index[-1:]
                    if name == "cut_row"
                    else pd.date_range("2018-06-05", periods=int(name.split("_")[1]))
                )
                if list(missing) != exc.days:
                    outcome = "refused_wrong_dates"
            row.update(outcome=outcome, error=type(exc).__name__, message=message)
        else:
            diff = got.ne(expected)
            if name in CONTROLS and diff.any(axis=None):
                raise ValueError(f"Changed values for {name}")
            row.update(
                outcome="silent_wrong" if diff.any(axis=None) else "correct",
                wrong_days=diff.any(axis=1).sum(),
                wrong_total=diff.platelet_total.sum(),
                max_total_error=(got.platelet_total - expected.platelet_total).abs().max(),
                columns=" ".join(diff.columns[diff.any()]),
            )
        rows.append(row)
    save(out, "G8_files", rows)
