"""Test cho phần thu thập yếu tố bên ngoài: chuẩn hóa chữ, phân loại chủ đề, trích số liệu, đọc sitemap."""
from datetime import date

import pandas as pd

from bloodcast.external.build import _dengue_weekly
from bloodcast.external.extract import extract_dengue, extract_traffic
from bloodcast.external.sitemaps import parse_sitemap
from bloodcast.external.topics import TopicMatcher, normalize

TOPICS = "configs/external/news_topics.yaml"


def test_normalize_removes_vietnamese_accents():
    assert normalize("Sốt xuất huyết ở TP.HCM, Đồng Nai") == " sot xuat huyet o tp hcm dong nai "


def test_topic_matcher_uses_slug_and_title_with_excludes():
    m = TopicMatcher(TOPICS)
    topics, hcmc = m.match("tp-hcm-so-ca-sot-xuat-huyet-tang-nhanh", "")
    assert "dengue" in topics and hcmc
    topics, _ = m.match("sach-ban-chay-nhat-nam", "")          # "bán chạy" không phải cháy nổ
    assert "fire_explosion" not in topics
    topics, _ = m.match("", "Thiếu máu dự trữ, bệnh viện kêu gọi hiến máu")
    assert "blood_supply" in topics


def test_dengue_extraction_weekly_cumulative_and_scope():
    rec = {"url": "u", "title": "TP.HCM: sốt xuất huyết tăng", "published": "2026-08-05T10:00:00",
           "text": "Trong tuần 31, TP.HCM ghi nhận 1.105 ca sốt xuất huyết. "
                   "Lũy kế từ đầu năm, thành phố có 24.651 ca sốt xuất huyết, 3 ca tử vong. "
                   "Cả nước ghi nhận 80.000 ca sốt xuất huyết."}
    d = extract_dengue([rec])
    got = {(r.kind, r.value) for r in d.itertuples()}
    assert ("weekly", 1105) in got and ("cumulative", 24651) in got
    assert all(v != 80000 for v in d["value"])                 # phạm vi cả nước bị loại
    assert all(v != 3 for v in d["value"])                     # số ca tử vong không tính là số ca
    assert set(d["report_week"]) == {31}


def test_traffic_extraction_month_and_cumulative():
    rec = {"url": "u", "title": "TP.HCM: tai nạn giao thông giảm", "published": "2025-01-05",
           "text": "Trong 11 tháng đầu năm, TP.HCM xảy ra 1.234 vụ tai nạn giao thông, làm chết 456 người, "
                   "bị thương 789 người. Riêng tháng 11, thành phố xảy ra 120 vụ tai nạn giao thông, 40 người chết."}
    t = extract_traffic([rec])
    assert t.iloc[0][["period", "cases", "deaths", "injured"]].tolist() == ["cumulative_months", 1234, 456, 789]
    assert t.iloc[1][["period", "month_in_text", "cases", "deaths"]].tolist() == ["month", 11, 120, 40]


def test_parse_sitemap_tuoitre_title_and_time():
    xml = ("<urlset><url><loc>https://tuoitre.vn/tp-hcm-vao-mua-dich-sot-xuat-huyet-20190704113737426.htm</loc>"
           "<lastmod>2019-07-06T06:50+07:00</lastmod><image:image><image:title>&lt;![CDATA[TP.HCM vào mùa dịch]]&gt;"
           "</image:title></image:image></url></urlset>")
    r = parse_sitemap(xml, "tuoitre", date(2019, 7, 1))[0]
    assert r["title"] == "TP.HCM vào mùa dịch"
    assert r["published"].isoformat() == "2019-07-04T11:37:37"


def test_dengue_weekly_uses_median_and_cumulative_difference():
    ext = pd.DataFrame([
        {"kind": "weekly", "value": 100, "report_year": 2026, "report_week": 30},
        {"kind": "weekly", "value": 110, "report_year": 2026, "report_week": 30},
        {"kind": "cumulative", "value": 1000, "report_year": 2026, "report_week": 30},
        {"kind": "cumulative", "value": 1150, "report_year": 2026, "report_week": 31},
    ])
    w = _dengue_weekly(ext).set_index("report_week")
    assert w.loc[30, "dengue_cases_week"] == 105                  # trung vị 2 bài
    assert w.loc[31, "dengue_cases_week"] == 150                  # từ chênh lệch cộng dồn
