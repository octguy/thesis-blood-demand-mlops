"""Thu thập danh mục bài báo từ sitemap của Tuổi Trẻ và Thanh Niên (được robots.txt cho phép).

Mỗi website có một sitemap index liệt kê file sitemap cho từng 5 ngày (ví dụ sitemaps-2019-7-1-5.xml).
Mỗi file liệt kê link, thời gian và (với Tuổi Trẻ) tiêu đề bài. Bước này KHÔNG tải nội dung bài:
chỉ đọc danh mục, phân loại chủ đề theo link + tiêu đề, và đếm tổng số bài mỗi ngày (làm mẫu số).

Kết quả (data/raw/external, không commit):
- news_index_<site>.parquet: các bài khớp ít nhất một chủ đề
- news_daily_total_<site>.csv: tổng số bài mỗi ngày của website
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

from .http import PoliteClient, RobotsDisallowed
from .topics import TopicMatcher

URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.S)
LOC = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.S)
LASTMOD = re.compile(r"<lastmod>\s*(.*?)\s*</lastmod>", re.S)
IMG_TITLE = re.compile(r"<image:title>(.*?)</image:title>", re.S)
TT_ID = re.compile(r"-(\d{14})\d*\.htm")          # Tuổi Trẻ: id bắt đầu bằng thời điểm đăng YYYYMMDDhhmmss


def _clean_title(raw: str) -> str:
    t = html.unescape(raw or "")
    return re.sub(r"^<!\[CDATA\[|\]\]>$", "", t.strip()).strip()


def list_sitemaps(client: PoliteClient, index_url: str, pattern: str, start: date, end: date) -> list[tuple[date, date, str]]:
    xml = client.get_text(index_url, use_cache=False)
    rx = re.compile(pattern)
    out = []
    for loc in LOC.findall(xml):
        m = rx.search(loc)
        if not m:
            continue
        y, mo, d1, d2 = map(int, m.groups())
        try:
            a, b = date(y, mo, d1), date(y, mo, min(d2, 28 if mo == 2 else 31))
        except ValueError:
            continue
        if b >= start and a <= end:
            out.append((a, b, loc))
    return sorted(out)


def parse_sitemap(xml: str, site: str, window_start: date) -> list[dict]:
    rows = []
    for block in URL_BLOCK.findall(xml):
        loc = LOC.search(block)
        if not loc:
            continue
        url = html.unescape(loc.group(1))
        lastmod = LASTMOD.search(block)
        title = IMG_TITLE.search(block)
        published = None
        m = TT_ID.search(url) if site == "tuoitre" else None
        if m:
            try:
                published = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
            except ValueError:
                published = None
        if published is None and lastmod:
            # lastmod có múi giờ (+07:00) và có thể thiếu giây: đổi về giờ Việt Nam, bỏ thông tin múi giờ
            t = pd.to_datetime(lastmod.group(1), errors="coerce", utc=True)
            published = None if pd.isna(t) else t.tz_convert("Asia/Ho_Chi_Minh").tz_localize(None).to_pydatetime()
        rows.append({"site": site, "url": url, "slug": urlparse(url).path.rsplit("/", 1)[-1],
                     "title": _clean_title(title.group(1)) if title else "",
                     "published": published or datetime.combine(window_start, datetime.min.time())})
    return rows


def crawl(cfg: dict, client: PoliteClient, log=print) -> None:
    start = date.fromisoformat(cfg["period"]["start"])
    end = date.fromisoformat(cfg["period"]["end"]) if cfg["period"]["end"] else date.today()
    raw_dir = Path(cfg["paths"]["raw_dir"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    matcher = TopicMatcher(cfg["news"]["topics_file"])
    recent = date.today() - timedelta(days=10)       # file của 10 ngày gần nhất còn thay đổi → không dùng cache

    for site, s in cfg["news"]["sites"].items():
        maps = list_sitemaps(client, s["index"], s["sitemap_pattern"], start, end)
        log(f"[sitemaps] {site}: {len(maps)} file sitemap từ {start} đến {end}")
        matched, totals = [], {}
        for i, (a, b, url) in enumerate(maps, 1):
            try:
                xml = client.get_text(url, use_cache=b < recent)
            except RobotsDisallowed:
                log(f"[sitemaps] robots.txt cấm: {url}")
                continue
            except Exception as e:                    # một file lỗi không làm dừng cả quá trình
                log(f"[sitemaps] lỗi {url}: {e}")
                continue
            for r in parse_sitemap(xml, site, a):
                d = r["published"].date()
                if not (start <= d <= end):
                    continue
                totals[d] = totals.get(d, 0) + 1
                topics, hcmc = matcher.match(r["slug"].replace("-", " "), r["title"])
                if topics:
                    matched.append({**r, "topics": "|".join(topics), "hcmc": hcmc})
            if i % 50 == 0 or i == len(maps):
                log(f"[sitemaps] {site}: {i}/{len(maps)} file, {len(matched)} bài khớp chủ đề, "
                    f"{sum(totals.values())} bài tổng ({client.stats})")
        idx = pd.DataFrame(matched).drop_duplicates("url")
        idx.to_parquet(raw_dir / f"news_index_{site}.parquet", index=False)
        pd.Series(totals, name="n_articles").sort_index().rename_axis("date").to_csv(raw_dir / f"news_daily_total_{site}.csv")
        log(f"[sitemaps] {site}: xong, {len(idx)} bài khớp chủ đề")
