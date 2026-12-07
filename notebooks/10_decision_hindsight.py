"""Quyết định promote / reject của vòng lặp có đúng không, nhìn lại sau 90 ngày?

Với mỗi lần shadow kết thúc (promote hoặc reject) trong replay, lấy hai model đã đối đầu (champion lúc đó và
challenger) từ registry, dự báo cho 90 ngày SAU quyết định (dữ liệu thật, cả hai model đều chưa thấy), chấm
cùng một cách (pinball TB 3 phân vị). Quyết định "đúng" nếu model được giữ lại có điểm tốt hơn trên 90 ngày đó.
Chỉ dùng để đánh giá độ dài cửa sổ shadow; vòng lặp không thể biết trước 90 ngày này.

Chạy (sau replay):  .venv/bin/python notebooks/10_decision_hindsight.py --config configs/public/ops_zenodo_dev2018.yaml
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from bloodcast.ops.daily import load_context

HORIZON = 90


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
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
        days = days[~days.isin(list(ctx.imputed))]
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
                     "right_in_hindsight": score[kept] <= score[other]})
        if e["event"] == "promote":
            champion = challenger
    res = pd.DataFrame(rows)
    out = ctx.ops["output_dir"]
    res.to_csv(f"{out}/decision_hindsight.csv", index=False)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
