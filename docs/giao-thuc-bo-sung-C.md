# Giao thức bổ sung C — G8 và G9

Khóa trước phép thử, ngày 28/12/2026. Không đổi cách vận hành hay lời khuyên. Nhu cầu thực duy nhất là tiểu cầu Zenodo 14651033. Năm 2018 đã dùng để chọn, 2019 đã xem. Trước mọi kết quả, dùng `agreement` của [vòng trước](giao-thuc-kiem-tra-do-ben.md) phát lại cả năm cách với thiết lập hiện hành, cả hai năm, dừng nếu khác mô hình hoặc lệch dự báo đã lưu quá 1e-8 túi. Loại 01/03/2019 khỏi học, chỉnh khoảng và chấm, giữ giá trị điền để tạo biến và kiểm tra chính dự báo hôm đó.

## G8. Tệp giả lập hỏng đi được bao xa?

[T8](ket-qua-kiem-tra-do-ben.md) đổi mã, ở đây đổi tệp. Từ đầu nguồn đến 20/06/2018, chạy đường nhận tệp Zenodo của đêm 21/06 (`refuse_later`, `file_until`, đọc lại, kiểm định, dựng biến và `look_at_data`), so mọi ngày, ba chuỗi và thời tiết với bản sạch. Không có cột ngày trực tiếp, do đó thử thay cả nhóm cột lịch bằng ngày ISO và ngày/tháng/năm, thêm đổi sai thứ, tháng, năm. Đổi tên D2, bỏ D1 hoặc MaxTemp, đảo thứ tự cột, UTF-8 không BOM, UTF-16, byte hỏng, nhân đôi dòng, bỏ 1 hoặc 7 dòng, cắt dòng cuối hoặc một chữ số cuối, chữ trong D1 hoặc nhiệt độ, hoán đổi nhãn D1 và D2. Lỗi dòng đặt ở cuối trừ thiếu ngày ở giữa (từ 05/06). Bản sạch, đảo cột và UTF-8 không BOM phải đọc đúng. Đúng hoàn toàn hoặc từ chối nêu được cột, ngày, dòng, mã hóa hay giá trị lỗi là tốt. Nhận sai âm thầm là xấu, dừng mơ hồ ghi riêng. Phân biệt lỗi về cấu trúc với thay số vẫn hợp lệ về cú pháp.

## G9. Đổi tương lai giả lập có đổi dự báo hôm nay?

Đã có kiểm thử từng phần (`test_features.py`, `test_stats_models.py`, `test_thesis_study.py`) và đối chiếu [O3](ket-qua-kiem-tra-do-ben.md). Tại mỗi T, đổi mọi D1, D2 (+11, +17), MaxTemp, MinTemp (+3), rainy (đảo 0/1) từ T đến hết năm, giữ lịch và ngày thiếu. Đọc lại để kiểm tra mỗi cột đã đổi. Mỗi T bắt đầu từ nguồn gốc, hai nhánh độc lập, không dùng chung bộ nhớ đệm mô hình. Chọn 31/03, 01–02/04 cả hai năm (lịch học lại), thêm 28/02, 01–02/03, 23/08, 19–21/09, 21/11, 18–20/12 năm 2019 theo ngày thiếu và hai đợt shadow, đổi mô hình đã biết trong `replay_events.csv`.

- So hai lượt từ tệp sạch và giả lập, biến đến T kể cả thời tiết trễ (bỏ nhãn T), dòng học thực tại lần học gần nhất, ba phân vị bảy mô hình nhịp 90 và mô hình cố định, năm cách từ mô hình đang dùng. So cả khoảng đã chỉnh, tên mô hình, cảnh báo và sự kiện so, shadow và đổi đến T. Không cắt tương lai trước khi đưa vào hàm cần thử.
- Còn chạy C qua đêm thật trên SQLite và MLflow riêng tại các T với nguồn sạch và giả lập, chế độ phát lại, nhận tệp trước T qua `flows._load`, chạy `flows.night`. Dùng `daily.run_day` để tạo lịch sử ở các đêm xen giữa. Đưa cả tệp vào trước khi cắt theo T, đối chiếu từng byte đầu vào đã nhận, dự báo, cảnh báo, trạng thái shadow và mô hình. Bỏ thời gian chạy, mã lượt và nhãn ngày T. Kiểm tra đêm sạch với dự báo đã lưu ở biên 1e-8. Đạt nếu số trùng chính xác trong cùng máy và quyết định giống nhau, khác là phải điều tra, thiếu một nhánh là chưa rõ. Chỉ kết luận trên T và phép thay đã thử.

## Thay đổi

- 28/12/2026, sau khóa `b08fb3955ec5fd00f78a2769d6a8fd465a67e76d`, theo yêu cầu của chủ đề tài, bỏ G7 (chưa chạy) và G10 (đã chạy mô phỏng, bỏ trước khi dùng kết quả). Không giữ chương trình hay bảng của hai phần này. Giữ nguyên quy tắc G8 và G9. Hai phép còn lại là kiểm tra từng trường hợp, không có phép so chính về trung bình, nên không lấy mẫu lại hay hiệu chỉnh Holm.
- 28/12/2026, sau lượt đọc tệp giả lập G8, tách riêng trường hợp dừng nhưng báo sai ngày thiếu. Lý do là chỉ xét có ngày trong thông báo sẽ tính cả trường hợp chỉ sai ngày là từ chối rõ. Báo cả hai cách đếm. Đối chiếu thêm với cột gốc theo lịch liên tục để bản sạch cũng được kiểm tra độc lập.
