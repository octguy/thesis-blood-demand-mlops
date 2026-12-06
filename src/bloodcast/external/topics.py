"""Phân loại bài báo theo chủ đề bằng từ khóa trên link (slug) và tiêu đề đã bỏ dấu."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import yaml


def normalize(text: str) -> str:
    """Bỏ dấu tiếng Việt, đổi đ → d, viết thường, thay mọi ký tự không phải chữ/số bằng dấu cách."""
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return f" {text.strip()} "


class TopicMatcher:
    def __init__(self, topics_file: str | Path):
        cfg = yaml.safe_load(Path(topics_file).read_text(encoding="utf-8"))
        self.hcmc = [normalize(p) for p in cfg["hcmc_markers"]]
        self.topics = {name: ([normalize(p) for p in t["include"]], [normalize(p) for p in t.get("exclude", [])])
                       for name, t in cfg["topics"].items()}

    def match(self, *texts: str) -> tuple[list[str], bool]:
        """Trả về (danh sách chủ đề khớp, có dấu hiệu TP.HCM hay không)."""
        blob = " ".join(normalize(t) for t in texts if t)
        found = []
        for name, (inc, exc) in self.topics.items():
            if any(p in blob for p in inc) and not any(p in blob for p in exc):
                found.append(name)
        return found, any(p in blob for p in self.hcmc)
