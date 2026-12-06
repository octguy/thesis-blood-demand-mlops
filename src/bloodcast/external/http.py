"""HTTP client "lịch sự" cho việc thu thập dữ liệu.

- Tôn trọng robots.txt của từng website (không tải đường dẫn bị cấm).
- Giãn cách tối thiểu `min_interval_seconds` giữa 2 request tới cùng một website.
- Thử lại khi gặp lỗi tạm thời (429, 5xx, mất kết nối), chờ tăng dần.
- Cache trên đĩa (nén gzip): chạy lại không tải lại, crawl bị dừng thì chạy tiếp được.
"""
from __future__ import annotations

import gzip
import hashlib
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlparse

import requests


class RobotsDisallowed(Exception):
    pass


class PoliteClient:
    def __init__(self, user_agent: str, min_interval_seconds: float = 1.0, timeout_seconds: float = 60,
                 max_retries: int = 4, cache_dir: str | Path | None = None):
        self.ua = user_agent
        self.min_interval = min_interval_seconds
        self.timeout = timeout_seconds
        self.max_retries = max_retries
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "vi,en;q=0.8"})
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.stats = {"requests": 0, "cache_hits": 0, "errors": 0}

    # ---- robots.txt ----
    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.session.get(root + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.ok else [])
            except requests.RequestException:
                rp.parse([])
            self._robots[root] = rp
        return self._robots[root].can_fetch(self.ua, url)

    # ---- cache ----
    def _cache_path(self, url: str) -> Path | None:
        if not self.cache_dir:
            return None
        host = urlparse(url).netloc
        return self.cache_dir / host / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".gz")

    def cached(self, url: str) -> bool:
        p = self._cache_path(url)
        return bool(p and p.exists())

    # ---- fetch ----
    def get_bytes(self, url: str, use_cache: bool = True) -> bytes:
        path = self._cache_path(url)
        if use_cache and path and path.exists():
            self.stats["cache_hits"] += 1
            return gzip.decompress(path.read_bytes())
        if not self.allowed(url):
            raise RobotsDisallowed(url)

        host = urlparse(url).netloc
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
            try:
                r = self.session.get(url, timeout=self.timeout)
                self.stats["requests"] += 1
                if r.status_code == 200:
                    if path:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(gzip.compress(r.content))
                    return r.content
                if r.status_code in (429, 500, 502, 503, 504):
                    retry_after = r.headers.get("Retry-After")
                    time.sleep(float(retry_after) if retry_after and retry_after.isdigit() else delay)
                    delay *= 2
                    continue
                r.raise_for_status()
            except requests.RequestException:
                if attempt == self.max_retries:
                    self.stats["errors"] += 1
                    raise
                time.sleep(delay)
                delay *= 2
        self.stats["errors"] += 1
        raise RuntimeError(f"Hết số lần thử: {url}")

    def get_text(self, url: str, use_cache: bool = True, encoding: str = "utf-8") -> str:
        return self.get_bytes(url, use_cache).decode(encoding, errors="replace")
