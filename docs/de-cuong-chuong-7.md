# Đề cương Chương 7: hệ thống thích nghi được gì, không được gì

> **Cập nhật 01/01/2027.** Chương 7 giữ bốn câu hỏi của đề cương này, nhưng bằng chứng chính lấy từ hệ thống đang chạy trên AWS. Các lượt chạy của thiết kế mới chuyển thành thử nghiệm mở rộng ở Mục 7.6.

**Bản nháp đã viết theo đề cương này ngày 31/12/2026 (`report/chuong/7-thuc-nghiem.tex`).** Chương 7 hiện sắp theo từng thí nghiệm. Bản này sắp theo điều người đọc muốn biết. Các thí nghiệm giữ nguyên, chỉ đổi chỗ.
Số liệu của mức B, C và ba tầm dự báo lấy từ các lượt chạy mới; phần khác dùng lại.

**Câu nối cả chương:** một hệ thống thích nghi bằng nhiều lớp, từ rẻ đến đắt. Mỗi lớp chữa được một loại thay đổi, có cái giá riêng, và có loại thay đổi không lớp nào thấy được.

| Mục | Người đọc được trả lời điều gì | Nội dung | Câu của giảng viên |
|---|---|---|---|
| 7.1 Thiết lập | Đo bằng cách nào, tin đến đâu | Bốn mức S1, S2, B, C và ba tầm; dữ liệu nào đã xem trước; "rõ" nghĩa là gì; năm giả lập không có thay đổi | |
| **7.2 Thích nghi được gì** | Loại thay đổi nào có lớp nào chữa | | |
| 7.2.1 Mức nhu cầu tăng chậm | Mức nền 90 ngày làm phần việc của học lại | Có và không có mức nền | Câu 4, tiểu cầu |
| 7.2.2 Sai số lớn lên | Chỉnh khoảng mỗi đêm | S2 so với S1, độ phủ và độ rộng | |
| 7.2.3 Quan hệ thay đổi | Tín hiệu, cập nhật, thay mô hình | C so với B; xe buýt, tàu, điện; hồng cầu bằng lời; gọi tên nhóm đặc trưng | Câu 3, câu 4 |
| 7.2.4 Ba tầm dự báo | Cùng một vòng đời, biết đúng sai chậm dần | Mô hình riêng so với trung bình cùng thứ | Câu 2 |
| **7.3 Không thích nghi được gì** | Giới hạn nằm ở đâu, vì sao | | |
| 7.3.1 Sai mà trông vẫn bình thường | Lỗi nhập liệu bị bỏ sót | 13 trên 48 lỗi | |
| 7.3.2 Cú sốc đột ngột | Phải sai trước rồi mới học được | Tốc độ thích nghi, tháng 3/2020 | |
| 7.3.3 Phản hồi chậm | Tầm 30 ngày một tháng sau mới biết sai | Chỉ khoảng hai kỳ độc lập trong 28 kỳ | Câu 2 |
| 7.3.4 Điều hệ thống không được cho biết | Lịch mổ, dịch bệnh, đổi cách ghi số | Nêu như giới hạn, không có phép thử | |
| **7.4 Máy làm gì, người làm gì** | Ranh giới nằm ở đâu | | |
| 7.4.1 Quyết định tự động có giúp không | Chọn đúng bao nhiêu lần | So phương án được chọn với phương án bị bỏ | |
| 7.4.2 Việc còn lại cho người | Mỗi năm bao nhiêu câu hỏi và cảnh báo | Số lần hỏi, cảnh báo, báo nhầm | |
| 7.4.3 Bảng phân vai | Máy tự làm, máy dừng và hỏi, chỉ người quyết | Một bảng, dẫn về các mục trên | |
| **7.5 Đánh đổi và tác dụng phụ** | Mỗi lớp lấy đi điều gì | | |
| 7.5.1 Nhớ lâu hay quên nhanh | Cửa sổ học | Toàn bộ so với 90, 180, 365 ngày | Câu 1 |
| 7.5.2 Học lại hay tinh chỉnh | Nhanh hơn, nhưng cây cũ không quên số sai | Hai cách cập nhật | Câu 5 |
| 7.5.3 Dừng để hỏi hay vẫn dự báo | Đúng hơn nhưng có thể không có dự báo | 226 và 240 dự báo bị thiếu khi chờ đến thứ Hai | |
| 7.5.4 Tự động làm lỗi lan rộng | Học trên số sai | 90 dự báo bị ảnh hưởng thành 319 | |
| 7.5.5 Cẩn thận thì chậm | Cổng và chạy song song | 60 % xuống 11 % bản hỏng lọt qua, đổi lấy 28 ngày | |
| 7.6 Thảo luận | Bức tranh chung | Một bảng: loại thay đổi, lớp chữa, bằng chứng, cái giá, ai quyết | Tất cả |

## Những gì bị bỏ hoặc thu gọn

- "Vì sao khuyến nghị S1": bỏ. Bảng năm cách vận hành: thay bằng bốn mức của thiết kế mới, đặt trong 7.2.
- Lượt thuê xe đạp, 93 phép so cũ: chuyển xuống phụ lục hoặc một câu.
- So bảy mô hình: còn một bảng ngắn ở 7.1, vì chênh lệch giữa các mô hình nhỏ và không phải trọng tâm.

## Hai câu chuyện nên kể theo ngày

1. **Xe buýt Chicago, tháng 3/2020.** Mỗi ngày hệ thống thấy gì, cảnh báo gì, làm gì, và khi nào dự báo dùng lại được. Một hình, bốn mốc.
2. **Một số gõ thừa số 0, ngày 15/02/2018.** Vì sao không bị chặn, ảnh hưởng bao nhiêu dự báo, và vì sao mức tự động cao hơn lại làm nó lan xa hơn.

Hai câu chuyện này cho thấy cả mặt làm được và mặt không làm được bằng việc cụ thể, thay vì chỉ bằng bảng.
