# Tài liệu làm căn cứ cho các giá trị

**Đọc ngày 24/12/2026.** Chỉ ghi những bài đã mở và đọc đoạn được trích. Trang là số trang trong tệp PDF. Một bài báo chỉ là căn cứ cho đúng điều nó kết luận; nếu bài chỉ ủng hộ cách làm thì con số vẫn phải so trên dữ liệu của nhóm ([giao thức](giao-thuc-can-cu.md)).

## Bài báo đủ làm căn cứ

| Giá trị | Bài báo, vị trí | Câu kết luận |
|---|---|---|
| 10.000 lần lấy mẫu | MacKinnon 2007, *Bootstrap Hypothesis Testing*, QED WP 1127, tr. 5 | "it might be dangerous to use a value of B less than 999, and it would not be unreasonable to use B = 9999" |
| Khối chồng nhau, độ dài cố định | MacKinnon 2007, tr. 19, dẫn Lahiri 1999 | "the best approach is to use overlapping blocks of fixed length" |

Bài viết về giá trị P; nhóm dùng cho khoảng tin cậy lấy từ cùng cách lấy mẫu. Phép so E.2 vẫn chạy để biết kết luận của nhóm có đổi theo số lần lấy mẫu không.

## Bài báo chỉ ủng hộ cách làm, con số vẫn phải so

| Giá trị | Bài báo, vị trí | Bài báo nói gì | Còn thiếu gì |
|---|---|---|---|
| Các nhịp huấn luyện lại đem so (1, 7, 30, 90 ngày) | Motamedi 2024, PLOS ONE, tr. 11 | Bài đã so đúng bốn nhịp này cho nhu cầu tiểu cầu dự báo trước một ngày | Bài không chọn nhịp nào cho dữ liệu của nhóm. Mức 3 ngày là nhóm thêm |
| Huấn luyện lại thường xuyên hơn thì tốt hơn | Motamedi 2024, tr. 24–25 | "in general all the models benefit from retraining more frequently"; lasso được lợi nhiều, rừng ngẫu nhiên và LSTM ít nhạy hơn | Không phải kiểm định thống kê; bước 3 của nhóm tự so |
| Dùng toàn bộ lịch sử | Motamedi 2024, tr. 23 | Mô hình nhiều biến "is not affected by a larger training window" | So 2 với 8 năm, bằng mô hình khác |
| Biến thứ trong tuần và ngày lễ | Motamedi 2024, tr. 13–14 | Có khác biệt rõ giữa ngày thường và cuối tuần; gần như mọi ngày lễ có nhu cầu thấp hơn | Không nói số ngày trước và sau lễ |
| So định kỳ và chọn mô hình theo kết quả gần đây | Turkulainen 2022, Transfusion, tr. 4–5 | Chọn theo 12 tuần gần nhất tốt nhất trên dữ liệu tạo thêm (4,33%); trên dữ liệu thật phần lớn khác biệt không có ý nghĩa thống kê | Dữ liệu theo tuần, hồng cầu. 12 tuần bằng 84 ngày, dài hơn cửa sổ 28 ngày của nhóm |
| Độ dài cửa sổ chỉnh khoảng | *Rolling-Origin Conformal Prediction*, arXiv 2605.08422, tr. 4 | Khuyên chọn bằng cách so điểm Winkler trên dữ liệu kiểm chứng | Không cho con số dùng chung |
| Hệ số $\gamma$ | Gibbs và Candès 2021, arXiv 2106.00170, tr. 4 | Dùng 0,005 vì thấy đủ ổn định trên dữ liệu của họ | Là lựa chọn cho dữ liệu của họ |
| Hệ số $\gamma$ | Zaffran 2022, arXiv 2202.07282, tr. 7–8 | Kết quả tốt "with a well chosen γ"; đã thử 0,01 và 0,05 | Phải chọn theo dữ liệu |
| Cửa sổ là bội số của 7 ngày | Li và Yu 2024, arXiv 2408.02830, mục 7 | Chạy trọn tuần là "a common practice" | Là thông lệ, bài không thử |
| Độ dài khối tự động | Politis và White 2004, tr. 59–62; Patton, Politis và White 2009, bản thảo, tr. 1–4 | Độ dài khối ước lượng bằng 90–110% mức tối ưu trong mô phỏng | Phải tính trên chuỗi của nhóm |

## Hai điều tài liệu cho thấy nhóm phải sửa cách nói

1. **Nhóm dùng moving-block bootstrap**, không phải circular bootstrap như bản đầu của tài liệu này viết: các khối chồng nhau, dài cố định, không nối cuối năm với đầu năm. Đây là cách code đã làm từ đầu, và cũng là cách MacKinnon dẫn ở trên. Politis và White 2004 (tr. 61 của tạp chí) nói độ dài khối tối ưu của circular bootstrap cũng dùng được cho moving-block. Bản sửa năm 2009 chỉ sửa hằng số của stationary bootstrap, nên công thức này giữ nguyên.
2. **Cửa sổ so mô hình 28 ngày ngắn hơn mức tốt nhất trong tài liệu gần nhất với đề tài** (12 tuần). Vì vậy phép so D.3 phải thêm mức 84 ngày.

## Chưa đọc được, không được trích

- Lahiri 1999: chỉ biết qua MacKinnon 2007.
