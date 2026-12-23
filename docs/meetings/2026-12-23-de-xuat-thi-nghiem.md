# Đề xuất thí nghiệm: MLOps có ích gì so với ML quản lý thủ công?

Ngày 23/12/2026. **Bản nháp xin ý kiến giảng viên hướng dẫn. Chưa chạy thí nghiệm sự cố nào.**

## Một con số để đánh giá

**Sai số trung bình mỗi ngày (MAE), tính bằng đơn vị tiểu cầu.** Ví dụ: "dự báo lệch trung bình 15 đơn vị/ngày". Con số này dùng cho cả hai mục đích:

- **Người dùng** xem sai số 28 ngày và 12 tháng gần nhất để biết nên tin dự báo đến mức nào.
- **Khóa luận** so sai số của hai hệ thống trên cùng ngày, cùng dữ liệu, cùng sự cố.

Dự báo được chấm là con số người dùng thực sự có trong tay lúc chốt, kể cả khi đó là số dự phòng.

## Ba thí nghiệm

| | Câu hỏi | Đo bằng | Tình trạng |
|---|---|---|---|
| 1 | Dự báo có chính xác không? | MAE, so với trung bình 7 ngày | Có số liệu 2019: 15,3 so với 15,9. Chưa kết luận được là tốt hơn |
| 2 | Huấn luyện lại theo cảnh báo có đáng không? | MAE, số lần huấn luyện, thời gian máy | Có một phần: 6 lần so với 4 lần theo lịch, MAE chỉ giảm 0,04. Chưa đo thời gian máy |
| 3 | Khi có sự cố, MLOps có bảo vệ được dự báo không? | MAE tăng thêm trong những ngày có sự cố; tỷ lệ giao đúng giờ; thời gian phục hồi; thời gian làm tay | **Chưa chạy** |

## Thí nghiệm 3

| Hệ thống | Cách làm |
|---|---|
| ML quản lý thủ công | Script tự chạy mỗi tối. Người vận hành kiểm tra hằng ngày, rà soát hằng tuần và tự quyết định huấn luyện lại mỗi 90 ngày |
| MLOps | Hệ thống hiện tại: tự thử lại, cảnh báo, kiểm tra chất lượng, chạy thử song song, thay hoặc từ chối mô hình |

Hai bên có cùng dữ liệu, mô hình ban đầu, giờ chốt và số dự phòng (trung bình 7 ngày). Có một lần chạy không sự cố để đối chiếu và đếm báo động giả.

**Bốn sự cố:** lần chạy bị lỗi, dữ liệu đến trễ, dữ liệu sai nhưng đúng định dạng, mô hình mới bị lỗi. Sự cố được chủ động đưa vào dữ liệu thật; nhu cầu thực tế giữ nguyên.

## Hai vấn đề cần biết trước

1. **MAE cả năm gần như không phản ánh được sự cố.** Trên số liệu 2019, một ngày phải dùng trung bình 7 ngày chỉ lệch thêm khoảng 0,6 đơn vị. Tám ngày như vậy làm MAE cả năm tăng khoảng 0,01. Vì vậy, đề xuất so MAE **trong những ngày có sự cố** và báo cáo MAE cả năm bên cạnh. Với lần chạy lỗi hoặc dữ liệu trễ, lợi ích của MLOps, nếu có, có thể nằm ở việc giao đúng giờ và giảm công sức, không nằm ở độ chính xác.
2. **Hệ thống hiện tại chưa chạy được với dữ liệu đến từng ngày.** Bước kiểm tra bản phát hành coi tệp dữ liệu có thêm dòng mới là một thay đổi cần người xác nhận, nên sẽ dừng. Phải sửa và chạy thử không sự cố trước khi so sánh.

## Xin ý kiến

| | Câu hỏi | Đề xuất |
|---|---|---|
| 1 | Dùng MAE làm con số chính? | Có |
| 2 | "ML thuần" là script tự chạy hằng ngày có người giám sát? | Có. Nếu người phải tự bấm chạy, kết quả dễ bị cho là chỉ nhờ đặt lịch |
| 3 | Chạy trên năm nào? | 2018, vì đã cam kết chỉ chạy 2019 một lần. Hạn chế: hệ thống được tinh chỉnh trên 2018, có thể có lợi cho MLOps |
| 4 | Nếu MLOps không giảm sai số nhưng giao đúng giờ hơn hoặc tốn ít công hơn thì có được coi là có ích? | Có, nhưng chỉ kết luận đúng phần đã đo |

Giờ chốt, lịch trực và tần suất sự cố đều là giả định, chưa được bệnh viện xác nhận.

## Nghiên cứu tham khảo

- [King và cộng sự, 2022](https://www.nature.com/articles/s41746-022-00649-y): dự báo nhập viện, MAE 4,0 so với 6,5 của cách tính bệnh viện đang dùng.
- [Motamedi và cộng sự, 2024](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0297391): dự báo tiểu cầu. MAE của Lasso gần như không đổi khi huấn luyện lại mỗi 7, 30 hay 90 ngày.
- [Poenaru-Olaru và cộng sự, 2025](https://doi.org/10.1109/ISSRE66568.2025.00047): huấn luyện lại khi dữ liệu thay đổi giảm 50–67% số lần huấn luyện; độ chính xác có chuỗi tăng, có chuỗi giảm.
- [Critchfield và cộng sự, 1985](https://pubmed.ncbi.nlm.nih.gov/4061386/): dự báo tiểu cầu tự động kém chính xác hơn điều phối viên một chút, nhưng giảm chi phí nhân sự và tỷ lệ hết hạn.

Chưa tìm thấy nghiên cứu nào dùng đúng thiết kế của thí nghiệm 3. Phần tìm tài liệu chưa đầy đủ nên không khẳng định đây là nghiên cứu đầu tiên.
