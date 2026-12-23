"""Quyết định promote / reject của vòng lặp có đúng không, nhìn lại sau 90 ngày?

Với mỗi lần shadow kết thúc (promote hoặc reject) trong replay, lấy hai model đã đối đầu (champion lúc đó và
challenger) từ registry, dự báo cho 90 ngày SAU quyết định (dữ liệu thật, cả hai model đều chưa thấy), chấm
cùng một cách (pinball TB 3 phân vị). Quyết định "đúng" nếu model được giữ lại có điểm tốt hơn trên 90 ngày đó.
Chỉ dùng để đánh giá độ dài cửa sổ shadow; vòng lặp không thể biết trước 90 ngày này.

Chạy (sau replay):  .venv/bin/python notebooks/10_decision_hindsight.py --config configs/public/ops_zenodo_dev2018.yaml

RECOVERED PROTOCOL (restored 2026-12-22 from commit 8f983a4, removed by d329509). Protocol, grids and criteria are
unchanged. Adaptations required by the present code and by D20, nothing else:
- uses the store and registry of a replay made with the CURRENT code; each decision is logged as a run.
- the original run read 2019 data: the 90 days after the decision of 2018-11-10 reach February 2019. Here only days with
  a 2018 actual are scored, and `full_window` is False when fewer than 90 days exist, so that decision has no full verdict.
Read at most 1096 rows of the Zenodo file (to 2018-12-31) through the pipeline configuration. Every trial is logged to
the workbench MLflow (experiment zenodo-2018-decision-hindsight). Results may differ from the ones that justified the frozen settings: the
comparison is made by tools/run_development_studies.py and reported, never used to change a setting.
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

import _recovered

from bloodcast.ops.daily import load_context

HORIZON = 90


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    ops0, exp = _recovered.start(args.config, "decision-hindsight")
    ctx = load_context(args.config)                       # không reset: dùng kho và registry của replay
    ev = pd.DataFrame(ctx.store.query("SELECT * FROM model_events ORDER BY date, rowid"))
    champion, rows = None, []
    for _, e in ev.iterrows():
        d = json.loads(e["details"])
        if e["event"] == "promote" and "replaced" not in d:
            champion = e["model_version"]                 # champion đầu tiên
            continue
        if e["event"] not in ("promote", "reject"):
            continue
        challenger, T = e["model_version"], pd.Timestamp(e["date"])
        days = ctx.frame.index[(ctx.frame.index >= T) & (ctx.frame.index < T + pd.Timedelta(days=HORIZON))]
        days = days[~days.isin(list(ctx.imputed)) & ctx.total.reindex(days).notna().to_numpy()]
        x = ctx.frame.loc[days]
        score = {v: ctx.scorer.period(pd.DataFrame(ctx.registry.predict(v, x), index=days, columns=ctx.quantiles))
                 for v in (champion, challenger)}
        kept = challenger if e["event"] == "promote" else champion
        other = champion if kept == challenger else challenger
        rows.append({"date": str(T.date()), "decision": e["event"], "champion": champion, "challenger": challenger,
                     "shadow_champion": d.get(f"champion_{ctx.scorer.key}"),
                     "shadow_challenger": d.get(f"challenger_{ctx.scorer.key}"),
                     f"next{HORIZON}_champion": round(score[champion], 3),
                     f"next{HORIZON}_challenger": round(score[challenger], 3), "days": len(days),
                     "full_window": bool(days.max() >= T + pd.Timedelta(days=HORIZON - 1)),
                     "right_in_hindsight": score[kept] <= score[other]})
        _recovered.trial(args.config, ctx.ops, f"{rows[-1]['date']} {e['event']} v{challenger}",
                         {"decision": e["event"], "champion": champion, "challenger": challenger,
                          "right_in_hindsight": rows[-1]["right_in_hindsight"], "full_window": rows[-1]["full_window"]},
                         {k: v for k, v in rows[-1].items() if isinstance(v, (int, float)) and not isinstance(v, bool)})
        if e["event"] == "promote":
            champion = challenger
    res = pd.DataFrame(rows)
    out = ctx.ops["output_dir"]
    res.to_csv(f"{out}/decision_hindsight.csv", index=False)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
