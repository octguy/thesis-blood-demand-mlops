# Dùng dự báo để minh họa quyết định vận động hiến tiểu cầu

Chỉ dùng bản trình diễn với lịch sử công khai. Ví dụ tách dự báo từ mô hình khỏi lượng cung giả định do người trình bày nhập. Không kết nối kho bệnh viện, không ghi vào cơ sở dữ liệu, không liên hệ người hiến. Ngưỡng 20% dùng để minh họa, chưa được xác nhận cho hoạt động thực tế.

## Mở lại ngày đã dự báo

Dùng kho thử năm 2019 tạo theo [hướng dẫn phát lại](du-bao-nhieu-ky.md#chạy-lại-từ-thư-mục-gốc). Từ gốc dự án, trong cửa sổ đã đặt biến `WORK` trỏ đến thư mục kết quả, chạy API.

```bash
test -f "$WORK/prod_zenodo_2019.db" &&
PYTHONPATH=src BLOODCAST_STORE_URL='' BLOODCAST_DB="$WORK/prod_zenodo_2019.db" \
BLOODCAST_DEMO_OVERLAY=1 python -m uvicorn bloodcast.api:app --host 127.0.0.1 --port 8000
```

Trong cửa sổ thứ hai, mở giao diện tại [localhost](http://127.0.0.1:8501).

```bash
PYTHONPATH=src BLOODCAST_DEMO_OVERLAY=1 BLOODCAST_API_URL=http://127.0.0.1:8000 \
python -m streamlit run src/bloodcast/dashboard.py --server.address 127.0.0.1 --server.port 8501
```

1. Mở **Xem ngày khác**, chọn **12/10/2019**. Mô hình dự kiến 90 túi, khoảng 72–108. So với thứ Bảy 05/10 đã dùng 68 túi, mức tăng dự báo là 32,4%. Bên dưới là tổng 555 túi cho bảy ngày và 2.372 túi cho 30 ngày. Hai tổng đã bao gồm ngày đầu.
2. Mở **Mô phỏng vận động hiến tiểu cầu**. Chưa nhập nguồn cung thì chỉ có lời nhắc kiểm tra. Nhập 80 và xác nhận. Mức cung giả định thấp hơn trung vị 10 túi, nên điều phối viên được gợi ý xem xét vận động sau khi xác minh khả năng đáp ứng kịp thời.
3. Bỏ dấu xác nhận. Thử 100 rồi 108. Ở 100 túi, nguồn cung đủ cho trung vị nhưng thấp hơn cận trên 8 túi nên cần theo dõi. Ở 108, kịch bản không gợi ý vận động. Nguồn cung bằng cận trên vẫn có thể thiếu nếu nhu cầu vượt khoảng.
4. Chọn **19/10/2019**. Dự báo 80 túi so với 108 túi cùng thứ tuần trước. Không xuất hiện ô nhập nguồn cung. Ví dụ này minh họa trường hợp không có tín hiệu tăng, không xác nhận là đủ tồn kho.

## Kiểm tra độ nhạy của ngưỡng minh họa

Ở từng ngày, lấy lại đúng dự báo và các cảnh báo đã có khi phát hành. Chỉ đánh giá những ngày thẻ không báo lỗi hoặc thiếu dữ liệu, có mốc cùng thứ hợp lệ và có số thật để chấm về sau. Giữ nguyên tiêu chí quan sát là nhu cầu thực tăng ít nhất 20% so với cùng thứ tuần trước. Thay ngưỡng sàng lọc trên **trung vị dự báo** để đếm số lần người dùng được nhắc kiểm tra nguồn cung. Không có dữ liệu nguồn cung thực để đánh giá số lần cần vận động.

Chạy trong môi trường đã đặt `WORK`, không cần mở giao diện. Đầu tiên chương trình in trạng thái thẻ, số ngày, MAE theo túi, số ngày vượt cận trên và thống kê lý do. Ba dòng cuối lần lượt là ngưỡng, số ngày đủ điều kiện, số lần nhắc, số lần trúng, số lần nhắc không trúng và số ngày tăng bị bỏ sót.

```bash
test -f "$WORK/prod_zenodo_2019.db" &&
PYTHONPATH=src BLOODCAST_STORE_URL='' BLOODCAST_DB="$WORK/prod_zenodo_2019.db" \
BLOODCAST_DEMO_OVERLAY=1 python - <<'PY'
from collections import Counter
from bloodcast import api, reliability as rel
from bloodcast.replay_player import recorded_snapshot

bundle = api.replay_bundle("prod")
observed = {r["d"]: r["a"] for r in bundle["monitoring"]}
rules = rel.load_rules()
rows = []
cards = []
for i, f in enumerate(bundle["forecasts"]):
    snap = recorded_snapshot(bundle, i)
    seen = rel.assess_snapshot(snap, rules, interval=True)
    base, actual = seen.same_weekday, observed.get(f["d"])
    if actual is not None:
        cards.append((seen.conclusion, seen.warnings, abs(seen.bags - actual), actual > seen.upper))
    if seen.conclusion != rel.CALM or seen.missing or not base or actual is None:
        continue
    assert base > 0 and base.is_integer() and 0 <= seen.lower <= seen.bags <= seen.upper
    rows.append((seen.bags, base, actual))
assert len(cards) == 363 and len(rows) == 236
for label in (rel.CHECK, rel.CALM, rel.FEW):
    group = [r for r in cards if r[0] == label]
    print(label, len(group), round(sum(r[2] for r in group) / len(group), 2), sum(r[3] for r in group))
print(Counter(r[1] for r in cards if r[0] == rel.CHECK))
for cutoff in (10, 20, 30):
    hits = sum((m - b) * 100 >= cutoff * b and (a - b) * 100 >= 20 * b for m, b, a in rows)
    alerts = sum((m - b) * 100 >= cutoff * b for m, b, a in rows)
    events = sum((a - b) * 100 >= 20 * b for m, b, a in rows)
    print(cutoff, len(rows), alerts, hits, alerts - hits, events - hits)
PY
```

```text
check 98 19.15 8
no warning 237 12.38 26
few days 28 14.93 5
Counter({('high error',): 85, ('often above', 'high error'): 8, ('often above',): 5})
10 236 70 48 22 14
20 236 46 33 13 29
30 236 30 23 7 39
```

**Phạm vi chấm.** Trong 365 dự báo của cách C, ngày 01/03 không có số thực và ngày 31/12 chưa có lượt đêm tiếp theo để nhận nhãn. Có 363 ngày để kiểm tra thẻ. Trong 237 ngày không cảnh báo có một ngày thiếu số cùng thứ của tuần trước, nên còn 236 ngày để xét nhắc kiểm tra nguồn cung. MAE dùng trung vị làm tròn trên thẻ. Trạng thái được dựng từ lịch sử có lúc phát hành, số thực của ngày đích chỉ dùng để chấm.

Trên 236 ngày có thể đánh giá, 62 ngày đạt mức tăng đã quy ước. Có 129 ngày nằm ngoài phép so, gồm những ngày chưa đủ lịch sử, có cảnh báo hoặc không đủ số liệu. Giảm ngưỡng từ 20% xuống 10% tạo thêm 24 lần nhắc, trong đó 15 lần trúng thêm và 9 lần không trúng. Chưa có chi phí để chọn ngưỡng phù hợp cho bệnh viện.
