import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report_locked_metrics import Source, page, protocol


def test_pooled_warning_sign_and_advice_from_protocol():
    source = Source(ROOT / "docs", ("giao-thuc-do-tin-cay.md",), "nc-tin-cay")
    protocol(source)
    assert source.numbers["canh-bao/B/3-7/chenh"] == "$-4.4$"
    assert source.numbers["canh-bao/B/3-7/khoang"] == r"$[-23.7;\,12.3]$"
    assert source.numbers["canh-bao/B/3-7/ket-luan"] == "chưa phân biệt được"
    assert source.numbers["canh-bao/S1/7-28/ket-luan"] == "ít vượt hơn khi cảnh báo"
    assert source.numbers["doi-ma7/S1/90/chenh"] == "$-1.36$"


def test_page_counts_labels_separately_from_scored_days(tmp_path):
    (tmp_path / "label_2019.csv").write_text(
        "policy,conclusion,days,scored_days,episodes,mean_error,share_above,error_more,error_more_low,error_more_high,draws_without_both\n"
        + "".join(f"{p},usable,4,3,2,8.0,0.333333333,,,,\n"
                  f"{p},check,2,2,1,9.0,0.5,1.0,-1.0,2.0,10\n"
                  f"{p},none,1,1,1,4.0,0.0,,,,\n" for p in ("S1", "S2")),
        encoding="utf-8",
    )
    source = Source(tmp_path, ("label_2019.csv",), "vh2019-nhan")
    page(source)
    assert source.numbers["S1/usable/ngay"] == 4
    assert source.numbers["S1/usable/cham"] == 3
    assert source.numbers["S1/usable/vuot"] == 1
    assert source.numbers["S2/trang/ket-luan"] == "chưa phân biệt được"
