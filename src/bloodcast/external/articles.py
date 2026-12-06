"""Tải nội dung các bài báo cần trích số liệu, rồi chạy bộ trích xuất.

Chỉ tải những bài đã lọc ở bước sitemap (chủ đề + có dấu hiệu TP.HCM + điều kiện trong cấu hình).
Văn bản bài được lưu ở data/raw/external (không commit). Chỉ số liệu trích ra kèm link nguồn
mới được đưa vào reports/.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

from .extract import extract_dengue, extract_traffic
from .http import PoliteClient, RobotsDisallowed
from .topics import normalize

CONTENT_SELECTORS = ["div.detail-content", "div[data-role=content]", "div.detail__cmain-main",
                     "div.detail-cmain", "div.cms-body", "article"]


def article_text(html: str) -> dict:
    s = BeautifulSoup(html, "lxml")
    meta = {(m.get("property") or m.get("name")): m.get("content") for m in s.find_all("meta")
            if m.get("property") or m.get("name")}
    body = None
    for sel in CONTENT_SELECTORS:
        body = s.select_one(sel)
        if body and len(body.get_text(strip=True)) > 200:
            break
    paras = [p.get_text(" ", strip=True) for p in (body.find_all("p") if body else [])]
    text = "\n".join(p for p in paras if p) or (body.get_text("\n", strip=True) if body else "")
    return {"title": meta.get("og:title") or (s.title.get_text(strip=True) if s.title else ""),
            "published": meta.get("article:published_time") or meta.get("pubdate"),
            "section": meta.get("article:section"), "text": text}


def select_articles(cfg: dict) -> pd.DataFrame:
    raw_dir = Path(cfg["paths"]["raw_dir"])
    frames = [pd.read_parquet(p) for p in sorted(raw_dir.glob("news_index_*.parquet"))]
    idx = pd.concat(frames, ignore_index=True)
    keep = []
    for topic, rule in cfg["news"]["fetch"].items():
        m = idx["topics"].str.split("|").apply(lambda t: topic in t)
        if rule.get("require_hcmc"):
            m &= idx["hcmc"]
        blob = (idx["slug"].str.replace("-", " ") + " " + idx["title"].fillna("")).map(normalize)
        for key in ("require_any", "require_any_2"):
            terms = [normalize(t) for t in rule.get(key, [])]
            if terms:
                m &= blob.apply(lambda b: any(t in b for t in terms))
        keep.append(idx[m].assign(fetch_topic=topic))
    sel = pd.concat(keep, ignore_index=True)
    return sel.groupby("url", as_index=False).agg({**{c: "first" for c in sel.columns if c not in ("url", "fetch_topic")},
                                                   "fetch_topic": lambda s: "|".join(sorted(set(s)))})


def fetch_and_extract(cfg: dict, client: PoliteClient, log=print) -> dict:
    raw_dir = Path(cfg["paths"]["raw_dir"])
    text_path = raw_dir / "articles_text.jsonl.gz"
    done = {}
    if text_path.exists():
        with gzip.open(text_path, "rt", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                done[r["url"]] = r
    sel = select_articles(cfg)
    todo = sel[~sel["url"].isin(done)]
    log(f"[articles] cần tải {len(todo)} bài (đã có {len(sel) - len(todo)}), theo chủ đề: "
        f"{sel['fetch_topic'].value_counts().to_dict()}")
    with gzip.open(text_path, "at", encoding="utf-8") as fh:
        for i, row in enumerate(todo.itertuples(index=False), 1):
            try:
                art = article_text(client.get_text(row.url))
            except RobotsDisallowed:
                continue
            except Exception as e:
                log(f"[articles] lỗi {row.url}: {e}")
                continue
            rec = {"url": row.url, "site": row.site, "fetch_topic": row.fetch_topic,
                   "index_published": str(row.published), **art}
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[row.url] = rec
            if i % 200 == 0:
                fh.flush()
                log(f"[articles] {i}/{len(todo)} ({client.stats})")

    recs = [r for r in done.values() if r["url"] in set(sel["url"])]
    dengue = extract_dengue([r for r in recs if "dengue" in r["fetch_topic"]])
    traffic = extract_traffic([r for r in recs if "traffic_accident" in r["fetch_topic"]])
    dengue.to_parquet(raw_dir / "dengue_extractions_with_text.parquet", index=False)
    traffic.to_parquet(raw_dir / "traffic_extractions_with_text.parquet", index=False)
    return {"articles_selected": len(sel), "articles_with_text": len(recs),
            "dengue_numbers": len(dengue), "traffic_numbers": len(traffic), **client.stats}
