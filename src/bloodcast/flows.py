"""Lập lịch bằng Prefect (v4): đưa vòng lặp mỗi đêm (`ops/daily.py`) lên một scheduler thật.

Hai flow:
- `bootstrap_flow`: chạy MỘT lần trước khi vận hành (đo mức tham chiếu, train champion đầu tiên).
- `nightly_flow`:   mỗi tối. Chạy bù mọi đêm còn thiếu đến ngày cần dự báo, mỗi đêm là một task có retry.
    * mode="live": tối ngày D đã có số thực tế ngày D → chuẩn bị cho ngày D+1 (dùng khi có dữ liệu thật).
    * mode="demo": mỗi lần chạy tiến MỘT ngày trong khoảng mô phỏng. Lập lịch mỗi vài chục giây để xem
      hệ thống "sống" qua cả năm 2019 (cảnh báo, train lại, shadow, promote) ngay trong buổi bảo vệ.

Chạy thử không cần Prefect server (Prefect tự mở server tạm):
    python -m bloodcast.flows bootstrap --config configs/public/ops_zenodo_daily.yaml
    python -m bloodcast.flows night --config configs/public/ops_zenodo_daily.yaml --mode demo
Chạy như dịch vụ (scheduler giữ lịch, xem trên giao diện Prefect):
    python -m bloodcast.flows serve --config configs/public/ops_zenodo_daily.yaml --mode demo --every-seconds 20
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

import pandas as pd
import yaml
from prefect import flow, get_run_logger, task
from prefect.artifacts import create_markdown_artifact
from prefect.cache_policies import NO_CACHE

from .ops.daily import bootstrap, load_context, propose_challenger, run_day


@task(cache_policy=NO_CACHE)
def _load(config: str, reset: bool = False):
    return load_context(config, reset=reset)


@task(cache_policy=NO_CACHE, retries=2, retry_delay_seconds=10)
def night(ctx, day: str) -> dict:
    """Một đêm. Lỗi giữa chừng thì kho vận hành không ghi gì (một đêm = một giao dịch) nên chạy lại an toàn."""
    return run_day(ctx, day)


def _report(results: list[dict]) -> str:
    lines = ["| Ngày dự báo | Dự báo champion [khoảng 80%] | Shadow (challenger) | Cảnh báo mới | Sự kiện model |",
             "|---|---|---|---|---|"]

    def fmt(f):
        return "–" if f is None else f"{f['forecast']:.1f} [{f['lower']:.1f}; {f['upper']:.1f}]"
    for r in results:
        alerts = ", ".join(f"{a['level']} {a['rule']}" for a in r["alerts"]) or "–"
        events = ", ".join(f"{e['event']} v{e['model_version']}" for e in r["events"]) or "–"
        lines.append(f"| {r['date']} | {fmt(r['forecasts'].get('champion'))} | {fmt(r['forecasts'].get('challenger'))} | "
                     f"{alerts} | {events} |")
    return "\n".join(lines)


@flow(name="bootstrap")
def bootstrap_flow(config: str = "configs/public/ops_zenodo_daily.yaml", start: str | None = None,
                   if_empty: bool = False) -> dict:
    """Bắt đầu vận hành từ đầu: XÓA kho vận hành và registry của cấu hình này.

    if_empty=True: kho đã có trạng thái thì giữ nguyên, không làm gì (dùng khi container khởi động lại).
    """
    log = get_run_logger()
    ops = yaml.safe_load(open(config, encoding="utf-8"))
    start = start or ops["simulation"]["start"]
    if if_empty:
        ctx = _load(config)
        st = ctx.store.get_state()
        ctx.store.close()
        if st:
            log.info("Kho vận hành đã có trạng thái (đêm gần nhất %s): bỏ qua bootstrap.", st["last_run_day"])
            return st
    ctx = _load(config, reset=True)
    val = bootstrap(ctx, start)
    st = ctx.store.get_state()
    ctx.store.close()
    log.info("Champion v%s · %s tham chiếu %.4g/ngày · độ phủ tham chiếu %.2f",
             st["champion"], st["score_label"], st["reference_score"], st["reference_coverage"])
    create_markdown_artifact(key="initial-validation", markdown=val.to_markdown(index=False),
                             description="Mức tham chiếu đo trên năm validation")
    return st


@flow(name="nightly")
def nightly_flow(config: str = "configs/public/ops_zenodo_daily.yaml", mode: str = "demo",
                 until: str | None = None) -> list[dict]:
    log = get_run_logger()
    ctx = _load(config)
    st = ctx.store.get_state()
    if not st:
        raise RuntimeError("Kho vận hành chưa bootstrap: chạy bootstrap_flow trước.")
    nxt = (pd.Timestamp(st["ops_start"]) if st["last_run_day"] is None
           else pd.Timestamp(st["last_run_day"]) + pd.Timedelta(days=1))
    if until is None:
        if mode == "demo":
            end = pd.Timestamp(ctx.ops["simulation"]["end"])
            until = str(min(nxt, end).date()) if nxt <= end else None
        else:
            until = str(date.today() + timedelta(days=1))
    if until is None or pd.Timestamp(until) < nxt:
        log.info("Không còn đêm nào cần chạy (đêm gần nhất: %s).", st["last_run_day"])
        ctx.store.close()
        return []

    results = [night(ctx, str(d.date())) for d in pd.date_range(nxt, pd.Timestamp(until), freq="D")]
    ctx.store.close()
    for r in results:
        log.info("%s · dự báo %s · cảnh báo %d · sự kiện %s", r["date"], r["forecasts"], len(r["alerts"]),
                 [e["event"] for e in r["events"]])
    create_markdown_artifact(key="nightly", markdown=_report(results),
                             description=f"Kết quả các đêm {results[0]['date']} → {results[-1]['date']}")
    return results


@flow(name="challenger")
def challenger_flow(
    config: str = "configs/public/ops_zenodo_daily.yaml",
    candidate_config: str = "",
    reason: str = "proposal",
) -> dict:
    """Đề xuất một Challenger mới (khác model/tập feature) vào đúng quality gate → shadow."""
    if not candidate_config:
        raise ValueError("Cần truyền --candidate-config trỏ tới file YAML chứa spec model ứng viên.")
    log = get_run_logger()
    raw = yaml.safe_load(open(candidate_config, encoding="utf-8"))
    candidate_model = raw["model"] if isinstance(raw, dict) and "model" in raw else raw
    ctx = _load(config)
    try:
        res = propose_challenger(ctx, candidate_model, reason=reason)
    finally:
        ctx.store.close()
    log.info(
        "Challenger (%s) · %s · candidate=%.4g vs champion=%.4g (%d gate days) · version=%s",
        candidate_model.get("kind"),
        "PASS" if res["passed"] else "FAIL",
        res["candidate_score"],
        res["champion_score"],
        res["gate_days"],
        res["challenger"],
    )
    status = "PASS → shadow" if res["passed"] else "FAIL"
    md = (
        f"| Ngày | Model ứng viên | Kết quả gate | Candidate | Champion | Số ngày gate | Phiên bản |\n"
        f"|---|---|---|---|---|---|---|\n"
        f"| {res['date']} | `{candidate_model.get('kind')}` | {status} | "
        f"{res['candidate_score']:.4g} | {res['champion_score']:.4g} | {res['gate_days']} | "
        f"{res['challenger'] or '–'} |"
    )
    create_markdown_artifact(key="challenger-proposal", markdown=md, description="Đánh giá quality gate cho challenger")
    return res


def main() -> None:
    p = argparse.ArgumentParser(description="Chạy hoặc lập lịch vòng lặp vận hành bằng Prefect")
    p.add_argument("command", choices=["bootstrap", "night", "challenger", "serve"])
    p.add_argument("--config", default="configs/public/ops_zenodo_daily.yaml")
    p.add_argument("--candidate-config", default="", help="challenger: file YAML mô tả model ứng viên")
    p.add_argument("--reason", default="proposal", help="challenger: lý do đề xuất")
    p.add_argument("--mode", choices=["demo", "live"], default="demo")
    p.add_argument("--every-seconds", type=int, default=30, help="demo: mỗi bao nhiêu giây chạy một 'đêm'")
    p.add_argument("--cron", default="0 20 * * *", help="live: giờ chạy mỗi tối (mặc định 20:00)")
    p.add_argument("--if-empty", action="store_true", help="bootstrap: bỏ qua nếu kho vận hành đã có trạng thái")
    a = p.parse_args()
    params = {"config": a.config}
    if a.command == "bootstrap":
        bootstrap_flow(**params, if_empty=a.if_empty)
    elif a.command == "night":
        nightly_flow(**params, mode=a.mode)
    elif a.command == "challenger":
        challenger_flow(**params, candidate_config=a.candidate_config, reason=a.reason)
    else:
        from prefect import serve
        sched = {"interval": a.every_seconds} if a.mode == "demo" else {"cron": a.cron}
        serve(nightly_flow.to_deployment(name=f"nightly-{a.mode}", parameters={**params, "mode": a.mode}, **sched),
              # Bấm chạy trên giao diện Prefect mặc định KHÔNG xóa gì; muốn làm lại từ đầu thì đặt if_empty=false.
              bootstrap_flow.to_deployment(name="bootstrap", parameters={**params, "if_empty": True}),
              limit=1)   # không bao giờ chạy hai đêm cùng lúc trên cùng một kho vận hành


if __name__ == "__main__":
    main()
