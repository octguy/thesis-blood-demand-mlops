# Giao thức bổ sung B — ngày bắt đầu và mốc so sánh

Ngày 28/12/2026. Khóa bằng commit đầu tiên chứa tệp này sau rà soát, trước khi tính kết quả. Ghi mã khóa trong từng bảng. Không đổi thiết lập hay khuyến nghị đang dùng. Các năm đều đã được xem, đặc biệt 2017 chọn biến và thông số, 2018 chọn mô hình và quy tắc.

## Quy ước

- Chỉ dùng nhu cầu tiểu cầu thật Zenodo 14651033 theo [hướng dẫn tái lập](tai-lap.md). Trước hết phát lại đủ A, S1, S2, B, C trên tổng từng năm 2018, 2019 bằng `agreement` của `tools/run_robustness_study.py`. So cả ngày, mô hình và ba phân vị gốc, ba phân vị đã phục vụ với `daily_scores.csv` gốc, kể cả ngày khuyết. Dừng nếu khác mô hình, lịch hoặc sai số tuyệt đối vượt 1e-8.
- Như [T3–T4](ket-qua-kiem-tra-do-ben.md), phát lại thống kê, không có cổng chặn huấn luyện lại, giả định xác nhận ngay mọi số thật bị hỏi. A và S1 cùng dự báo. Giữ hồi quy phân vị khởi đầu, bộ bảy mô hình, lịch 90 ngày, mức 7/28, so và chạy thử 28 ngày. Khởi động 112 ngày đích trước mỗi lần bắt đầu với lịch huấn luyện riêng cùng nhịp. S2, B, C chỉnh khoảng bằng 56 sai số gần nhất của từng mô hình, gamma bằng 0. Ngày 01/03/2019 chỉ dùng số tuần trước làm đầu vào lịch sử, thời tiết lấy ngày có số gần nhất. Loại khỏi nhãn học, hiệu chỉnh, đếm và chấm điểm. Chạy lại riêng từng năm, trừ G5. Dừng nếu thiếu dự báo hay phân vị không hữu hạn.
- Pinball trung bình ba phân vị 0,1/0,5/0,9 người dùng thấy, đơn vị túi. Kèm MAE, độ phủ và độ rộng khoảng 80%, số lần C đổi mô hình. Khoảng tin cậy có điều kiện theo các lần đổi đã xảy ra. Mỗi so sánh lấy điểm mốc trừ điểm cách xét trên cùng ngày đích. Dương có lợi cho cách xét.
- Dùng `compare` của vòng [kiểm tra độ bền](giao-thuc-kiem-tra-do-ben.md). Bootstrap cặp theo khối liền 14 ngày, kèm 7 và 28, không vượt năm hay ngày thiếu, hạt giống 42. Báo khoảng 95% với 10.000 lần cho mô tả và 50.000 cho hai phép ★. Cả hai xét riêng 2019. Dùng p hai phía quy tâm khối 14 và hiệu chỉnh Holm chung ở 5% (kèm p khối vòng trên dãy ngày được chấm tham khảo). Nếu đạt thì lợi rõ khi dương, kém rõ khi âm. Nếu trùng điểm mọi ngày thì ghi riêng, p bằng 1. Còn lại chưa đủ bằng chứng, không suy ra tương đương. Mọi so sánh khác chỉ mô tả.

## G5. Nếu bắt đầu vào tháng khác?

Tổng, đầu mỗi tháng từ 01/01 đến 01/12/2018. Bắt đầu là ngày đích đầu, học từ toàn bộ quá khứ sẵn có và chạy liên tục đủ năm cách đến 31/12/2019. Không đặt lại lịch, khoảng hay mô hình ngày 01/01/2019. Chỉ chấm 364 ngày chung năm 2019. Đếm lần đổi riêng trước và trong 2019. Báo điểm và chênh lệch C với B từng lịch, khoảng biến thiên giữa các lịch và đối chiếu từng lịch với tháng 1 của cùng cách. ★ C trung bình 11 lịch tháng 2–12 so với C tháng 1/2018, lấy trung bình điểm từng ngày trước khi lấy mẫu. Các lịch dùng chung dữ liệu, tuổi mô hình và thời điểm học cùng thay đổi. Phép chính đo hướng trung bình, có thể bỏ sót dao động trái chiều.

## G6. So với các mốc mới thì sao?

Không lặp lại [ARIMA và trung bình bảy ngày](giao-thuc-2019-v2.md) hay trung bình bảy mô hình ở T3. So B và C trên tổng, một ngày, từng năm 2018 và 2019 với ba mốc sau. Cùng ngày nhận thông tin, chỉ dùng nhu cầu từ 01/01/2016 đến hết hôm trước, không có biến lịch lễ hoặc thời tiết cho mốc. Mọi mốc qua đúng bước chỉnh khoảng 56 sai số như B, cùng 112 ngày khởi động. Sắp ba phân vị và chặn dưới tại 0 trước chỉnh.

1. Trung bình bốn ngày cùng thứ gần nhất làm trung tâm. Cận bằng trung tâm cộng phân vị 0,1 và 0,9 của sai số có dấu (thật trừ trung tâm) từ khi đủ bốn tuần đến hôm trước, bỏ sai số ngày khuyết, nội suy tuyến tính, chặn cận dưới và trên tại trung tâm nếu vượt qua nó.
2. ETS cộng, không xu thế, mùa cộng chu kỳ 7. Dùng `statsmodels.tsa.statespace.exponential_smoothing.ExponentialSmoothing`, khởi tạo heuristic, ước lượng hợp lý cực đại mỗi 90 ngày như B, cập nhật trạng thái từng ngày. Để khuyết quan sát 01/03 trong bộ lọc. Dùng trung bình và khoảng dự báo 80% theo mô hình. Chỉ lọc một bước, cố định cả phương sai ước lượng từ tập học trong mỗi đoạn, không làm trơn bằng số tương lai. Dùng L-BFGS tối đa 200 bước, giữ nghiệm hữu hạn và báo lần không hội tụ.
3. [Amazon Chronos-Bolt Tiny](https://huggingface.co/amazon/chronos-bolt-tiny/tree/b2a474ce261ca45f27a2113e01fc731cf34f9095), bản `b2a474ce261ca45f27a2113e01fc731cf34f9095`, trọng số SHA-256 `75068728d376d2bec670379eeef4bfb4d24c0cfe24d957451f8d19b447030a32`, lưu ngoài kho. `chronos-forecasting==2.2.2`, `torch==2.9.1`, `transformers==4.57.3`. CPU float32, không học thêm, đọc ba phân vị trực tiếp, lịch sử dưới 2.048 ngày. Nêu khả năng dữ liệu trùng tập học trước. ★ C so với Chronos.

## Thay đổi

- Ngày 28/12/2026, sau khi khóa tại `89bd1b04134f420d004d48c82ac248dd0298a04e`, theo yêu cầu của người làm khóa luận, chỉ giữ G5 và G6. G3 đã tạo một phần dự báo. G4 đã đối chiếu vòng lặp ở tầm một ngày, chưa chạy các tầm dài. Đã dừng cả hai trước khi dùng kết quả. Đến lúc đổi phạm vi, mô hình học sẵn đã phát dự báo nhưng chưa chấm điểm G5 hay G6. Hiệu chỉnh Holm chỉ còn hai phép chính. Giữ nguyên các quy tắc đo của hai phép này.
