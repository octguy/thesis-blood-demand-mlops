"""Evidence from the actual training and gate evaluations."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd

from ..artifacts import FoldArchive, code_sha256, configuration, csv_bytes, json_bytes
from ..pipeline import _file_sha256, _git_commit
from ..privacy import is_private


def public(ctx):
    return ctx.pcfg["source"]["name"] == "zenodo_platelet" and not is_private(
        ctx.pcfg["source"], ctx.ops["pipeline_config"]
    )


def evaluate(ctx, backtest, hist, start, refit_days, end=None, model_cfg=None):
    if not public(ctx):
        return backtest(ctx, hist, start, refit_days, end, model_cfg), {}
    stream = BytesIO()
    with FoldArchive(stream) as capture:
        preds = backtest(ctx, hist, start, refit_days, end, model_cfg, capture=capture)
    return preds, {
        "fold-models.zip": stream.getvalue(),
        "configuration.json": json_bytes(
            {
                "pipeline": configuration(ctx.pcfg),
                "operations": configuration(ctx.ops),
                "model": model_cfg or ctx.ops["model"],
                "source_sha256": _file_sha256(ctx.pcfg["source"]["path"]),
                "git_commit": _git_commit(),
                "code_sha256": code_sha256(),
                "evaluation_start": str(pd.Timestamp(start).date()),
                "refit_every_days": refit_days,
                "excluded_dates": sorted(
                    str(d.date()) for d in ctx.imputed if d <= hist.index[-1]
                ),
            }
        ),
        "inputs.csv": csv_bytes(hist.rename_axis("date"), index=True),
    }


def scores(ctx, preds, *, champion=None, served=None):
    table = preds[ctx.quantiles].copy()
    table.columns = ["lower", "forecast", "upper"]
    table["actual"] = ctx.total.reindex(table.index)
    table["pinball"] = ctx.scorer._loss(table.actual, preds[ctx.quantiles])
    table["covered"] = table.actual.between(table.lower, table.upper)
    if champion is not None:
        table[["champion_lower", "champion_forecast", "champion_upper"]] = champion[
            ctx.quantiles
        ]
        table["champion_pinball"] = ctx.scorer._loss(
            table.actual, champion[ctx.quantiles]
        )
    if served is not None:
        table[["served_lower", "served_upper"]] = served
        table["served_covered"] = table.actual.between(
            table.served_lower, table.served_upper
        )
    return csv_bytes(table.rename_axis("date"), index=True)


def stage_gate(ctx, files, champion, candidate, incumbent, passed):
    """Keep artifact writes tied to the committed event and retry after tracking errors."""
    if not files:
        return
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
        for name, payload in {
            **files,
            "predictions.csv": scores(ctx, candidate, champion=incumbent),
            "decision.json": json_bytes(
                {
                    "passed": bool(passed),
                    "champion": champion,
                    "champion_run": ctx.store.get_state()["runs"][champion]["run_id"],
                }
            ),
        }.items():
            archive.writestr(name, payload)
    ctx.store.conn.execute(
        "INSERT INTO gate_evidence(event_row, files) VALUES ((SELECT MAX(rowid) FROM model_events), ?)",
        (stream.getvalue(),),
    )


def gate_files(row):
    if row["files"] is None:
        return None
    with ZipFile(BytesIO(row["files"])) as archive:
        return {f: archive.read(f) for f in archive.namelist()}
