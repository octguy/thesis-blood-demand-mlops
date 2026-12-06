"""Chạy thu thập dữ liệu yếu tố bên ngoài TP.HCM.

    .venv/bin/python -m bloodcast.external.run --config configs/external_hcmc.yaml --step all
    --step: weather | calendar | covid | sitemaps | articles | build | all
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import yaml

from . import structured
from .http import PoliteClient

STEPS = ["weather", "calendar", "covid", "sitemaps", "articles", "build"]


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {msg}", flush=True)


def run(config_path: str, steps: list[str]) -> None:
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    h = cfg["http"]
    client = PoliteClient(h["user_agent"], h["min_interval_seconds"], h["timeout_seconds"], h["max_retries"], h["cache_dir"])
    out = Path(cfg["paths"]["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    meta_path = out / "collection_log.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    for step in steps:
        started = datetime.now().isoformat(timespec="seconds")
        if step == "weather":
            df = structured.weather(cfg, client)
            df.to_csv(out / "weather_hcmc_daily.csv", index=False)
            info = {"rows": len(df), "from": str(df["date"].min().date()), "to": str(df["date"].max().date())}
        elif step == "calendar":
            df = structured.calendar(cfg)
            df.to_csv(out / "calendar_vn_daily.csv", index=False)
            info = {"rows": len(df), "holidays": int(df["is_holiday"].sum())}
        elif step == "covid":
            tables = structured.covid(cfg, client)
            for name, df in tables.items():
                df.to_csv(out / f"{name}.csv", index=False)
            info = {k: len(v) for k, v in tables.items()}
        elif step == "sitemaps":
            from . import sitemaps
            sitemaps.crawl(cfg, client, log)
            info = dict(client.stats)
        elif step == "articles":
            from . import articles
            info = articles.fetch_and_extract(cfg, client, log)
        elif step == "build":
            from . import build
            info = build.build(cfg, log)
        else:
            raise ValueError(step)
        meta[step] = {"started": started, "finished": datetime.now().isoformat(timespec="seconds"), **info}
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        log(f"[{step}] xong: {info}")


def main() -> None:
    p = argparse.ArgumentParser(description="Thu thập dữ liệu yếu tố bên ngoài ảnh hưởng nhu cầu máu TP.HCM")
    p.add_argument("--config", required=True)
    p.add_argument("--step", default="all", help=f"một trong {STEPS} hoặc 'all'")
    a = p.parse_args()
    run(a.config, STEPS if a.step == "all" else [a.step])


if __name__ == "__main__":
    main()
