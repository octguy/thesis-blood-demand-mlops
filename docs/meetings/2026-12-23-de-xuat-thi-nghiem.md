# Khi có sự cố, MLOps giúp ích gì cho việc dự báo nhu cầu tiểu cầu?

**Đề xuất ngày 23/12/2026 · Cập nhật ngày 24/12/2026 · Xin ý kiến giảng viên hướng dẫn**

**Nếu dữ liệu đến muộn, người dùng có dự báo vào giờ chốt không? Dự báo lệch bao nhiêu và người vận hành mất bao lâu để xử lý?**

Trong lần chạy thử trên dữ liệu năm 2019, hai chính sách huấn luyện lại đều chạy tự động và có sai số trung bình chênh nhau chưa tới 0,04 đơn vị tiểu cầu/ngày. **Điều còn thiếu là so sánh MLOps với cách vận hành có người giám sát khi cả hai cùng gặp một sự cố.**

## Bốn điểm xin ý kiến

| Cần quyết định | Đề xuất của nhóm |
|---|---|
| Chọn đối chứng nào? | Cả hai bên đều tự chạy mỗi tối. Bên đối chứng có người kiểm tra, xử lý lỗi và quyết định thay mô hình theo hướng dẫn. |
| Đánh giá bằng gì? | Đo năm nhóm chỉ số. So sánh độ chính xác chủ yếu trên cùng 7 ngày kể từ khi xảy ra sự cố. |
| Chạy trên năm nào? | Thử quy trình trên dữ liệu năm 2018, khóa giao thức rồi chạy trên bản sao dữ liệu công khai năm 2019. Giữ nguyên kết quả cũ. |
| Nếu sai số chưa giảm rõ rệt thì sao? | Ghi nhận riêng số ngày giao đúng giờ và số phút công tiết kiệm được. Báo cáo cả những mặt kém đi. |

## Năm câu hỏi để đánh giá hai quy trình

| Câu hỏi | Cách đo |
|---|---|
| 1. Dự báo lệch bao nhiêu mỗi ngày? | Sai số tuyệt đối trung bình (MAE), tính bằng đơn vị tiểu cầu/ngày. Báo cáo thêm tổng sai số tuyệt đối theo % tổng nhu cầu (WAPE). |
| 2. Khi sai nhiều, dự báo thường cao hay thấp? | Tính mức lệch mà khoảng 9 trong 10 ngày không vượt quá (P90). Trong các ngày vượt mức này, đếm số ngày dự báo thấp hơn thực tế. |
| 3. Có dự báo đúng giờ không? | Trong 365 ngày, đếm riêng số ngày có dự báo chính, chỉ có số dự phòng hoặc không có số nào vào giờ chốt. |
| 4. Có chặn được lỗi trước khi ảnh hưởng tới người dùng? | Số lỗi bị chặn trên tổng số lỗi đưa vào, tách riêng dữ liệu sai và mô hình kém. Đếm cả báo động giả trong lượt chạy bình thường. |
| 5. Khôi phục mất bao lâu và tốn bao nhiêu công? | Thời gian trung vị từ lúc xảy ra sự cố đến khi có lại dự báo chính hợp lệ. Ghi riêng số lần chưa khôi phục và số phút công mỗi tháng, kể cả kiểm tra định kỳ. |

### Ví dụ màn hình dự báo tối 30/12/2019

> **Dự báo ngày 31/12 · 86 đơn vị tiểu cầu**
>
> Khoảng tham khảo từ **57 đến 120 đơn vị**.

| Kết quả đã biết đến hết 30/12 | 28 ngày gần nhất | Từ đầu năm |
|---|---:|---:|
| Trung bình mỗi ngày lệch | **27 đơn vị** | **15 đơn vị** |
| Số ngày lệch hơn 31 đơn vị | **7/28** | **36/363** |
| Trong số đó, số ngày dự báo thấp hơn thực tế | 4/7 | 26/36 |

Trong 28 ngày gần nhất, **1 trong 4 ngày** lệch hơn 31 đơn vị, so với khoảng **1 trong 10 ngày** từ đầu năm. Đây là lịch sử sai số. Chưa có căn cứ để cảnh báo rằng dự báo ngày mai sẽ sai nhiều.

Mốc 31 đơn vị là P90 làm tròn của 363 ngày có số thực tế đến hết 30/12. Khi đủ dữ liệu, dùng 12 tháng gần nhất làm mốc so sánh.

## Ba thí nghiệm và bằng chứng hiện có

| Câu hỏi | Kết quả sơ bộ năm 2019 |
|---|---|
| 1. Mô hình có dự báo sát hơn cách đơn giản? | Trên 364 ngày có số thực tế, MAE của Ridge có xét cảnh báo là **15,32** đơn vị/ngày, so với **15,95** của trung bình 7 ngày hiệu chỉnh theo sai số quá khứ (MA7 + ResQ). |
| 2. Huấn luyện lại theo cảnh báo có đáng công? | Khi bổ sung cảnh báo vào lịch 90 ngày, MAE giảm từ **15,35 xuống 15,32** và số mô hình ứng viên tăng từ **4 lên 6**. Chưa đo thời gian máy. |
| 3. MLOps có giảm tác động của sự cố? | **Chưa thực hiện.** Đây là thí nghiệm chính xin ý kiến lần này. |

[Giao thức 2019](../giao-thuc-2019.md) dùng *served pinball loss* làm chỉ số chính. [Kết quả cũ](2026-12-20-bao-cao-tien-do.md) chưa cho thấy khác biệt rõ giữa hai chính sách ở thí nghiệm 2 theo chỉ số này. Các số liệu [cần được đo lại](../bang-chung-can-lam-lai.md) vì hệ thống đã chuyển từ đọc cả tệp sang [nhận dữ liệu từng ngày](../van-hanh.md). Nhóm đã dùng năm 2018 để chọn tham số và đã xem kết quả năm 2019.

## Thiết kế thí nghiệm 3

Hai bên dùng cùng mô hình Ridge ban đầu, dữ liệu công khai Zenodo, thời điểm nhận dữ liệu, giờ chốt và lịch trực.

- **ML có người giám sát.** Người vận hành kiểm tra hằng ngày, rà soát chất lượng hằng tuần, huấn luyện lại mỗi 90 ngày và xử lý sự cố theo hướng dẫn.
- **MLOps.** Hệ thống tự thử lại, cảnh báo, xét huấn luyện lại theo lịch hoặc cảnh báo, kiểm tra chất lượng và chạy thử song song trước khi quyết định thay mô hình.

Mỗi bên chạy **một lượt bình thường và một lượt có sự cố** trên cùng các ngày. Chỉ thay đổi đầu vào hoặc điều kiện vận hành. Giữ riêng số thực tế đã xác minh để chấm điểm.

| Tình huống | Điều cần kiểm tra |
|---|---|
| 1. Lần chạy đầu thất bại | Có kịp phát hành dự báo chính trước giờ chốt? Ai phải can thiệp? |
| 2. Số liệu mới nhất đến muộn một ngày | Đã dùng dữ liệu nào để dự báo? Khi số thực tế đến, có chấm đúng bản đã phát hành? |
| 3. Một ngày cũ được đính chính | Có duyệt và lưu vết lần sửa? Có giữ nguyên bản dự báo người dùng đã nhận? |
| 4. Gõ sai một giá trị nhưng đúng định dạng | Có phát hiện trước khi dùng giá trị sai? Nếu để lọt, dự báo lệch thêm bao nhiêu? |
| 5. Đưa cùng một mô hình kém vào xét thay thế | Có đưa nhầm vào sử dụng? Thử cả ứng viên đạt yêu cầu để phát hiện việc từ chối nhầm. |
| 6. Yêu cầu dựng lại một đêm cũ | Nếu chỉ biết ngày, có tìm được đúng phiên bản dữ liệu và tái tạo được dự báo đã lưu? Mất bao lâu? |

### Cách chấm điểm

**Chấm con số người dùng có vào giờ chốt.** Bên nào thiếu dự báo chính thì dùng trung bình 7 giá trị thực tế gần nhất đã nhận làm số dự phòng. Giữ nguyên bản đã phát hành kể cả khi chạy bù.

**Tách ngày thiếu dự báo khỏi ngày thiếu số thực tế.** Chỉ so sai số trên những ngày có đủ dữ liệu để chấm ở tất cả các lượt so sánh. Công bố số ngày bị loại và lý do. Ngày 01/03/2019 thiếu số thực tế vẫn được tính khi đánh giá giao đúng giờ.

**So cùng 7 ngày từ khi xảy ra sự cố**, kể cả khi một bên phục hồi sớm. Giả sử chỉ một ngày lệch thêm 14 đơn vị. MAE tăng 2 đơn vị/ngày trong tuần đó nhưng chỉ tăng 0,04 đơn vị/ngày trên 364 ngày.

Với tình huống 1–4, báo cáo MAE trong tuần sự cố và cả năm. Để biết bên nào chịu ảnh hưởng ít hơn, tính riêng cho mỗi bên mức tăng MAE so với cùng tuần ở lượt bình thường rồi so sánh hai mức tăng. Chấm riêng tình huống 5 và 6 theo kết quả xử lý.

### Khi nào có thể kết luận MLOps có ích?

Lấy **MAE của MLOps trừ MAE của đối chứng** trong các tuần sự cố. Ước lượng khoảng tin cậy 95% bằng cách lấy mẫu lại theo từng tuần sự cố ghép cặp (paired block bootstrap).

- Nếu toàn bộ khoảng dưới 0 và tỷ lệ giao dự báo chính đúng giờ không giảm, kết luận MLOps dự báo chính xác hơn trong các tuần đã thử.
- Nếu toàn bộ khoảng trên 0, MLOps có sai số lớn hơn. Nếu khoảng chứa 0, chưa đủ bằng chứng về khác biệt hay tương đương.
- Kết luận riêng về giao đúng giờ, chặn lỗi, phục hồi và công vận hành. Nếu tiết kiệm công nhưng dự báo sai nhiều hơn, nêu rõ cả hai mức thay đổi.

### Cần chốt trước khi chạy

- Chọn trước số lần thử, các tuần không chồng lấn và tiêu chí xác định mô hình kém. Giờ chốt, lịch trực và tần suất sự cố là giả định, chưa được bệnh viện xác nhận.
- Phân biệt thời gian mô phỏng với thời gian đo thực tế. Nếu chỉ mô phỏng thao tác, báo cáo số thao tác thay cho phút công.
- Trong phụ lục, ghi tỷ lệ ngày có nhu cầu thực tế nằm trong khoảng dự báo 80%, độ rộng trung bình và số ngày có khoảng.
- Kiểm tra lại việc nhận ngày đến trễ sau 01/03, duyệt dữ liệu sửa rồi quay về bản cũ và khôi phục từ MLflow khi có giá trị không hợp lệ hoặc chỉ số không khớp.

## Nghiên cứu tham khảo

- [King và cộng sự (2022)](https://www.nature.com/articles/s41746-022-00649-y) báo cáo MAE dự báo nhập viện là 4,0 lượt mỗi 8 giờ, so với 6,5 lượt theo cách bệnh viện đang dùng.
- [Motamedi và cộng sự (2024)](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0297391) ghi nhận MAE của Lasso lần lượt là 5,15, 5,12 và 5,13 khi huấn luyện lại mỗi 7, 30 và 90 ngày với hai năm dữ liệu tiểu cầu.
- [Poenaru-Olaru và cộng sự (2025)](https://doi.org/10.1109/ISSRE66568.2025.00047) ghi nhận số lần huấn luyện lại giảm 50–67% khi dựa vào thay đổi phân phối dữ liệu. Tác động lên độ chính xác tùy chuỗi.
- [Critchfield và cộng sự (1985)](https://pubmed.ncbi.nlm.nih.gov/4061386/) đánh giá cả độ chính xác của dự báo tiểu cầu tự động, công của nhân viên và tỷ lệ tiểu cầu hết hạn.
