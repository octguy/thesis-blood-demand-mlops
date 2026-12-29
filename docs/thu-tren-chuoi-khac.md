# Chuyển quy trình dự báo sang lượt thuê xe đạp

**Mức cải thiện nhờ học lại phụ thuộc vào cách dự báo.** Số lượt thuê trung bình tăng từ 3.406 lượt/ngày năm 2011 lên 5.600 năm 2012. Mô hình cố định dự báo trực tiếp tổng lượt thuê cho kết quả quá thấp đến mức 278 trong 366 ngày vượt cận trên. Nếu chỉ nới khoảng, trung vị sai như cũ. Học lại cho phép cập nhật cả trung vị. So sánh hồi cứu này không tách riêng nguyên nhân thay đổi của nhu cầu.

Nguồn là [Hadi Fanaee-T, Bike Sharing, UCI, 2013](https://doi.org/10.24432/C5W894), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Chỉ dùng ngày và tổng lượt thuê trong `day.csv`. Mỗi ngày dự báo ngày kế tiếp bằng Gradient Boosting cho ba phân vị 10%, 50%, 90%. Lần đầu dùng năm 2011, sau đó giữ nguyên hoặc học lại mỗi 28 ngày trên toàn bộ lịch sử hợp lệ. Hai cách đều nhận biến lịch, xu hướng, độ trễ 1 và 7 ngày cùng thống kê 7 ngày. Không dùng thông tin thời tiết hay lượt thuê thành phần trong ngày đích.

| Cập nhật trong năm 2012 | Pinball | MAE | Độ phủ | Độ rộng | Ngày vượt trên | Cửa sổ cảnh báo |
|---|---:|---:|---:|---:|---:|---:|
| Giữ nguyên | 725,94 | 1.726,44 | 18,9% | 1.938 | 278 | 339 |
| Chỉ chỉnh khoảng | 499,99 | 1.726,44 | 74,9% | 5.292 | 85 | 187 |
| Chỉ học lại | 296,88 | 858,19 | 60,1% | 2.293 | 104 | 273 |
| Học lại và chỉnh khoảng | 287,77 | 858,19 | 77,6% | 3.074 | 52 | 80 |

Chỉnh khoảng dùng tối đa 56 sai số đã có, bắt đầu với danh sách trống và mục tiêu 80%. Cảnh báo khi có ít nhất 6 lần vượt cùng một cận trong 28 ngày. Có 339 cửa sổ chồng lấn. Cảnh báo chỉ dùng để đếm, không kích hoạt học. Nhịp 28 và ngưỡng 6 là giả định minh họa riêng cho lượt thuê xe.

Chạy `PYTHONPATH=src python tools/run_bike_trial.py` từ gốc dự án. Lệnh tải tệp công khai, kiểm tra SHA-256 và in [bảng kết quả](../reports/thesis_study/exploratory/bikes.csv). Thử nghiệm dùng lại các hàm tạo biến, dự báo theo thời gian, hiệu chỉnh, chấm điểm và cảnh báo. Chưa kiểm tra giao diện, lưu trữ và triển khai cho ngành khác. Không so trị số điểm giữa lượt thuê và túi tiểu cầu.

## Học lại có hơn một dự báo đơn giản không?

Sau khi xem kết quả năm 2012, nhóm so thêm ba cách chỉ dùng số lượt thuê đã biết. Nhóm cũng giữ nguyên Gradient Boosting và các biến đầu vào, chỉ đổi đại lượng cần học. Với dự báo phần dư, mô hình học chênh lệch so với trung bình bảy ngày trước ngày đích. Khi dự báo, nhóm cộng lại trung bình này. Cả hai cách đều cập nhật đầu vào mỗi tối. Cách dự báo phần dư còn cộng trực tiếp mức nền mới vào kết quả dù trọng số không đổi.

Dùng thêm tùy chọn `--point` để tạo [bảng MAE theo quý](../reports/thesis_study/exploratory/bike_mae.csv). MAE cả năm tính trên 366 ngày. Dự báo trực tiếp dù học lại vẫn sai 858,19 lượt/ngày, cao hơn trung bình trượt bảy ngày (847,85). Với phần dư, học lại giảm MAE từ 838,99 xuống 810,55 nhưng làm quý I kém đi. Đây là phân tích thăm dò trên tổng lượt thuê thực tế của toàn hệ thống. Dữ liệu không cho biết số lượt muốn thuê nhưng không có xe hay nhu cầu điều chuyển xe giữa các trạm.
