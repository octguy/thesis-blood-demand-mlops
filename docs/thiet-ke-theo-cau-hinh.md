# Hệ thống làm theo cấu hình

Tệp `configs/public/ops_zenodo_auto2019.yaml`. Người dùng quyết định trong cấu hình, hệ thống thực hiện và ghi lại lý do. AWS vẫn chạy
`ops_zenodo_prod2019.yaml`; lịch sử của hai thiết kế không nối tiếp nhau (`ops/design.py`).

**Chưa có kết quả so sánh hai năm của bản này.** Lần phát lại đầu tiên (31/12/2026, commit `61f6fb8`) dùng bản chưa có cổng chất lượng và
gọi tên đặc trưng theo cách cũ, nên không dùng số của lần đó.

## Năm câu hỏi của hội đồng

| Câu hỏi | Cấu hình | Hệ thống làm gì |
|---|---|---|
| Dùng dữ liệu nào để train? | `policy.training_window: all` hoặc số ngày | Mỗi lần train lấy toàn bộ hoặc N ngày gần nhất |
| Dự báo tuần, tháng? | `horizons` | Mỗi đêm chạy ba mô hình: ngày mai, 7 ngày, 30 ngày. Cùng đầu vào, cùng cách train, cùng registry, cùng cổng chất lượng |
| Đặc trưng nào làm phải train lại? | `policy.retrain_on_change` | Mỗi tuần xem sai số còn phụ thuộc vào nhóm nào, ghi tên nhóm và đặc trưng rõ nhất, rồi train ngay |
| Bắt đầu bằng mô hình nào? | `policy.starting_model: auto` hoặc tên | So bảy mô hình trên 365 ngày trước ngày vận hành, không đọc ngày nào sau đó |
| Retrain hay fine-tune? | `policy.update` | Mô hình tuyến tính học lại từ đầu, mô hình cây giữ cây cũ và thêm cây từ ngày mới |

## Bản mới được dùng khi nào?

`policy.update_gate`: thử đúng cách cập nhật đó nhưng bỏ 28 ngày cuối, rồi để bản mới và bản đang dùng cùng dự báo 28 ngày ấy. Bản mới chỉ
được dùng nếu dự báo tốt hơn. Nếu bản đang dùng đã học một phần 28 ngày đó thì không so được, và bản cũ ở lại. Số của cả hai bản được ghi trong
sự kiện `train` (được dùng) hoặc `update_refused` (không được dùng).

Cổng cũ (`refit_gate`) chỉ hỏi hai bản có dự báo giống nhau không. Hai bản cùng sai vẫn qua, còn một bản sửa đúng sau thay đổi lớn lại bị chặn.

## Vì sao gọi tên đặc trưng theo sai số?

Bản đầu so từng đặc trưng với cùng kỳ năm trước. Trung bình 90 ngày bị báo thay đổi ở 92 trên 106 lần kiểm tra. So với lúc mô hình học lần
gần nhất cũng cho kết quả như vậy, vì đường trung bình này lúc nào cũng dịch chuyển. Cái tên đó không nói gì về mô hình.

Bản hiện tại hỏi: sai số của 84 ngày gần nhất còn phụ thuộc vào **mức nhu cầu chung, thứ trong tuần, nhu cầu gần đây hay thời tiết** không?
Thử trên sai số xáo trộn của 2017 và 2018 (80 năm giả lập mỗi loại):

| Giả lập | Có báo động | Báo đúng nhóm |
|---|---:|---:|
| Nhu cầu theo thứ đổi 10 % | 90 % số năm | 88 % |
| Mức nhu cầu chung đổi 10 % | 100 % | 100 % |
| Không đổi gì | 50 % | báo nhầm |

Khoảng hai năm có một lần báo nhầm. Vì vậy báo động chỉ khởi động việc train; bản mới vẫn phải qua cổng chất lượng.

## Mô hình 7 và 30 ngày

- Học mức trung bình mỗi ngày của kỳ, nên dùng được thông số của mô hình ngày mai. Nhãn chỉ có khi kỳ đã kết thúc.
- Tổng 30 ngày không nhỏ hơn tổng 7 ngày, tổng 7 ngày không nhỏ hơn số của ngày mai, và từng ngày cộng lại đúng bằng tổng.
- `horizon_rules`: sai số tăng quá `error_ratio` lần thì so lại bảy mô hình; mô hình tốt nhất chạy thử song song rồi mới được thay.
- Quay lui: `python -m bloodcast.flows rollback --horizon week --reason "..." --by TÊN`.
- Mô hình này lỗi thì dự báo ngày mai vẫn ra; tổng tạm tính từ trung bình cùng thứ và trang nói rõ.
- **Giới hạn:** khoảng dự báo 30 ngày chứa đúng 74–79 % số kỳ trên 2017 và 2018, thấp hơn mục tiêu 80 %. Nới theo số kỳ độc lập thì lên 86–93 %
  và pinball kém hơn, nên không dùng.

## Báo cho người đúng lúc

- Nguồn có số khác với số đã nhập tay: trang nhập số liệu hỏi chọn số nào (`ops/entry.py settle`). Số đã nhập giữ nguyên cho đến khi có người chọn.
- Quá giờ chạy đêm một tiếng mà chưa có dự báo ngày mai: trang báo ngay (chỉ khi chạy `live`).
- Trên 3 trong 7 ngày gần nhất chưa có số: trang không kết luận.
- `BLOODCAST_NOTIFY_URL`: nơi nhận tin khi đêm dừng hoặc có cảnh báo mới (Slack, Teams...). Tin không chứa số liệu. Để trống thì chỉ ghi nhật ký.
  AWS vẫn dùng email SNS sẵn có cho lỗi hạ tầng; bản này không đổi hạ tầng AWS.
- Dự báo chạy bù sau khi ngày đã bắt đầu không tính vào sai số trên trang.

## Tinh chỉnh có tốt hơn không?

Trên năm 2017, fine-tune không giúp mô hình cây nào chính xác hơn học lại (`reports/thesis_study/config_driven/trees_2017.csv`): LightGBM gần như
không đổi (3,723 so với 3,722), HistGBDT và XGBoost kém 1–2 %. Chọn fine-tune cho mô hình cây là để hệ thống chạy được cả hai cách cập nhật.
