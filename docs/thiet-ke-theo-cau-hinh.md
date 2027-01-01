# Hệ thống làm theo cấu hình

> **Thử nghiệm (từ 01/01/2027).** Hệ thống chính của khóa luận là bản đang chạy trên AWS (`configs/public/ops_zenodo_prod2019.yaml`, mô tả ở Chương 5 và 6). Thiết kế trong tài liệu này được xây và đo như một thử nghiệm mở rộng, trình bày ở Mục 7.6, và không được đưa lên AWS.

Tệp `configs/public/ops_zenodo_auto2019.yaml`. Người dùng quyết định trong cấu hình, hệ thống thực hiện và ghi lại lý do. AWS vẫn chạy
`ops_zenodo_prod2019.yaml`; lịch sử của hai thiết kế không nối tiếp nhau (`ops/design.py`).

Luận điểm và kiến trúc ở [kien-truc-khoa-luan.md](kien-truc-khoa-luan.md). Luật chi tiết và giao thức của các phép thử ở
[dac-ta-vong-doi.md](dac-ta-vong-doi.md). Tệp này nói cấu hình nào điều khiển phần nào.

## Năm câu hỏi của hội đồng

| Câu hỏi | Cấu hình | Hệ thống làm gì |
|---|---|---|
| Dùng dữ liệu nào để train? | `policy.training_window: all` hoặc số ngày, hoặc `{any_of: [all, 365], changes_after: 84}` | Mỗi lần train lấy toàn bộ hoặc N ngày gần nhất. Dạng thứ hai: mỗi bước có huấn luyện thử cả hai trên những ngày chưa học, và bản cập nhật chỉ đổi khi cách kia tốt hơn trên 84 kỳ (`dac-ta-vong-doi.md`, 3.6) |
| Dự báo tuần, tháng? | `horizons` | Mỗi đêm chạy ba mô hình: ngày mai, 7 ngày, 30 ngày. Cùng đầu vào, cùng cách train, cùng registry, cùng cổng chất lượng |
| Tự động đến mức nào? | `policy.level`: A, S1, S2, B, C | Một chữ quyết định phần nào được bật, cho cả ba tầm dự báo |
| Đặc trưng nào làm phải train lại? | `policy.life_cycle.signals` | Mỗi tuần xem sai số còn phụ thuộc vào nhóm nào, ghi tên nhóm và đặc trưng rõ nhất, rồi thử cập nhật ngay |
| Bắt đầu bằng mô hình nào? | `policy.starting_model: auto` hoặc tên | So bảy mô hình trên 365 ngày trước ngày vận hành, không đọc ngày nào sau đó |
| Retrain hay fine-tune? | `policy.update` | Mô hình tuyến tính học lại từ đầu, mô hình cây giữ cây cũ và thêm cây từ ngày mới |

## Khi có dấu hiệu sai

`policy.life_cycle`, chung cho dự báo ngày mai, 7 ngày và 30 ngày (`src/bloodcast/ops/lifecycle.py`):

1. **Tín hiệu.** Nhiều ngày vượt cận trên, sai số cao, hoặc sai số còn phụ thuộc vào mức chung, thứ, nhu cầu gần đây hay thời tiết.
2. **Cập nhật trước.** Thử đúng cách cập nhật đó nhưng bỏ 28 kỳ cuối, rồi để bản mới và bản đang dùng cùng dự báo 28 kỳ ấy. Tốt hơn hẳn thì dùng ngay.
3. **Đổi mô hình khi cập nhật không đủ.** Bản cập nhật không tốt hơn, đã dùng mà vẫn sai, hoặc bản đang dùng còn quá mới để thử cập nhật: khi đó mới so
   bảy mô hình. Mô hình tốt nhất chạy song song 28 kỳ rồi mới được thay.

Lịch 90 ngày qua cùng một cổng và không bao giờ mở lượt so. Lỗi trong vòng đời được ghi lại, còn bản đang dùng vẫn dự báo đêm đó.

## Vì sao gọi tên đặc trưng theo sai số?

Bản đầu so từng đặc trưng với cùng kỳ năm trước. Trung bình 90 ngày bị báo thay đổi ở 92 trên 106 lần kiểm tra. So với lúc mô hình học lần
gần nhất cũng cho kết quả như vậy, vì đường trung bình này lúc nào cũng dịch chuyển. Cái tên đó không nói gì về mô hình.

Bản hiện tại hỏi: sai số của 84 ngày gần nhất còn phụ thuộc vào **mức nhu cầu chung, thứ trong tuần, nhu cầu gần đây hay thời tiết** không?

Tín hiệu nào cũng có thể báo nhầm, nên không tín hiệu nào được tự thay mô hình. Số lần báo nhầm trên các năm giả lập không có thay đổi:
`tools/run_false_alarms.py`, `reports/thesis_study/config_driven/false_alarms.csv`.

## Mô hình 7 và 30 ngày

- Học mức trung bình mỗi ngày của kỳ, nên dùng được thông số của mô hình ngày mai. Nhãn chỉ có khi kỳ đã kết thúc.
- Tổng 30 ngày không nhỏ hơn tổng 7 ngày, tổng 7 ngày không nhỏ hơn số của ngày mai, và từng ngày cộng lại đúng bằng tổng.
- Nghe tín hiệu của dự báo ngày mai, vì sai số của ngày mai biết sớm nhất. Sau đó mỗi mô hình tự qua cổng, tự so và tự chạy thử, đếm theo kỳ đã kết thúc.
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
