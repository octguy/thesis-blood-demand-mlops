# Đề xuất thí nghiệm: trả lời ba câu hỏi của giảng viên

**Đề xuất ngày 23/12/2026 · Viết lại ngày 24/12/2026 · Xin ý kiến giảng viên hướng dẫn**

| Câu hỏi | Trả lời được đến đâu |
|---|---|
| 1. Người dùng biết dự báo đáng tin đến mức nào bằng cách nào? | Đã có số liệu. Còn thiếu ý kiến của bệnh viện về mức sai chấp nhận được. |
| 2. MLOps cải thiện được gì so với ML truyền thống? | Mới có một nửa. Sai số dự báo gần như nhau; phần vận hành chưa đo. |
| 3. Các chính sách và ngưỡng có căn cứ hay chỉ là số tự đặt? | Nhiều ngưỡng chưa có căn cứ. Nhóm đề xuất cách kiểm tra từng ngưỡng. |

Đây là bản thiết kế. Hệ thống theo thiết kế này chưa được xây và chưa được chạy.

## Năm điểm xin ý kiến

| Cần quyết định | Đề xuất của nhóm |
|---|---|
| 1. ML truyền thống gồm những gì? | Huấn luyện một lần, không tự chỉnh khoảng dự báo. Một người kiểm tra mỗi tuần theo danh sách viết sẵn. |
| 2. Dùng lỗi dữ liệu nào để thử? | Năm lỗi: thiếu ngày, trùng ngày, số âm, gõ thừa một số 0, ghi 0 thay vì để trống. |
| 3. Thế nào là có lợi? | Khoảng tin cậy 95% của mức giảm sai số không chứa 0. Riêng việc hiệu chỉnh khoảng xét theo độ phủ, vì nó được đặt ra để giữ độ phủ gần 80%. |
| 4. Có được chạy lại năm 2018 và 2019? | Có, theo quy tắc khóa trước. Nói rõ đây không phải kiểm tra trên dữ liệu chưa từng thấy. |
| 5. Chính sách không có lợi thì có bỏ không? | Có. Bỏ khỏi hệ thống nhưng vẫn ghi lại đã thử gì và kết quả ra sao. |

## Câu hỏi 1: Người dùng tin dự báo đến mức nào?

Màn hình hiện ba thông tin, tính bằng đơn vị máu và số ngày:

| Thông tin | Trả lời câu hỏi | Kết quả năm 2019 |
|---|---|---|
| Khoảng dự báo của ngày mai | Cần chuẩn bị cho mức nào? | Nhu cầu nằm trong khoảng ở 79% số ngày, mục tiêu là 80% |
| Mức lệch trung bình | Thường sai bao nhiêu? | 15 đơn vị mỗi ngày |
| Số ngày nhu cầu cao hơn khoảng | Bao lâu thì có thể thiếu? | 42 trên 364 ngày, cao hơn nhiều nhất 80 đơn vị |

Các số này cho biết hệ thống **thường** sai bao nhiêu. Chúng không cho biết dự báo ngày mai có đúng hay không: khoảng hẹp, hoặc 28 ngày vừa qua tốt, gần như không liên quan đến mức sai của ngày kế tiếp. Vì vậy màn hình không nên hiện điểm tin cậy hay nhãn "Độ tin cậy ổn định".

**Cần hỏi bệnh viện:** lệch 15 đơn vị trong một ngày bình thường có làm thay đổi lượng máu cần chuẩn bị không?

## Câu hỏi 2: MLOps cải thiện được gì?

### Các quy trình được so sánh

Tất cả bắt đầu với cùng mô hình, nhận cùng dữ liệu vào cùng ngày.

| Quy trình | Huấn luyện lại | Đổi loại mô hình | Kiểm tra trước khi thay |
|---|---|---|---|
| **ML truyền thống** | Không | Không | Không áp dụng |
| **Scheduled** | Mỗi 90 ngày | Không | Không |
| **MLOps, một loại mô hình** | Khi có cảnh báo | Không | Quality gate và shadow |
| **MLOps đầy đủ** | Khi có cảnh báo | **Có** | Quality gate và shadow |

- MLOps đầy đủ so với ML truyền thống là kết quả chính.
- Hai dòng cuối chỉ khác nhau ở việc đổi loại mô hình, nên chênh lệch giữa chúng là giá trị của việc đổi.
- Trung bình 7 ngày được đặt bên cạnh làm mốc đơn giản.

### MLOps đầy đủ hoạt động thế nào

1. Số liệu mới được nhập, kiểm tra và lưu thành một phiên bản DVC.
2. Chỉ mô hình đang dùng đưa ra dự báo và được giám sát.
3. **Khi có cảnh báo**, hệ thống huấn luyện lại mọi loại mô hình trong danh sách đã duyệt. Chúng được so với mô hình đang dùng trên những ngày gần đây chưa dùng để huấn luyện.
4. Mô hình tốt nhất chỉ được đề xuất nếu có sai số thấp hơn mô hình đang dùng. Sau đó nó chạy song song (shadow) trước khi được thay.
5. MLflow ghi lại cảnh báo, phiên bản dữ liệu, điểm của mọi loại mô hình và quyết định cuối cùng.

Cảnh báo chỉ mở một cuộc so sánh, không tự thay mô hình. Khi sai số tăng, thường mọi loại mô hình cùng kém đi: năm 2018, sai số 28 ngày của các loại khác tương quan với Ridge từ 0,89 trở lên.

| Phần | Đã có | Cần thêm |
|---|---|---|
| Phiên bản dữ liệu | Mỗi đêm một phiên bản DVC, có ghi trong MLflow của đêm đó | Ghi phiên bản DVC vào từng mô hình |
| Nhập số liệu mới | Trang nhập hoặc sửa từng ngày, có đăng nhập và nhật ký | Nhập nhiều ngày một lần |
| Đổi loại mô hình | Người dùng kỹ thuật đề xuất từng mô hình | Tự so mọi loại khi có cảnh báo |

Nếu dùng dữ liệu bệnh viện, số liệu và kết quả chỉ nằm trong MLflow riêng, không đưa lên trang công khai.

### Vì sao chờ cảnh báo thay vì cho các mô hình cạnh tranh liên tục?

Nhóm thử nhanh trên dự báo đã lưu của năm 2018, chưa có gate và shadow. Số trong bảng là pinball trước khi hiệu chỉnh khoảng, mọi mô hình được huấn luyện lại mỗi 30 ngày, nên không so trực tiếp với bảng "Kết quả đã có". Càng thấp càng tốt:

| Mô hình khởi đầu | Không đổi | Đổi khi có cảnh báo | Xét mỗi 90 ngày |
|---|---:|---:|---:|
| Ridge | 3,976 | 3,981 | 3,976 |
| Hồi quy phân vị | 3,990 | 3,969 | 3,965 |
| LightGBM | 4,273 | 4,041 | 4,078 |
| XGBoost | 4,261 | 4,044 | 4,086 |

Hai cách cho kết quả gần nhau, và không mức giảm nào so với "không đổi" là rõ ràng về thống kê. Nhóm chọn cách theo cảnh báo vì đơn giản hơn. Cách xét định kỳ vẫn được chạy để đối chiếu.

**Hạn chế đã biết:** nếu mô hình đang dùng chỉ ở mức trung bình nhưng ổn định, cảnh báo không mở và hệ thống không biết có loại tốt hơn.

### Bảy chỉ số

| Nhóm | Chỉ số | Cách đo |
|---|---|---|
| Dự báo | **Pinball** (chính) | Sai số của cả khoảng và dự báo chính |
| Dự báo | MAE | Mức lệch trung bình, đơn vị/ngày |
| Dự báo | Bias | Dự báo trừ thực tế; số âm là dự báo thấp |
| Vận hành | Lỗi dữ liệu bị chặn | Đưa cùng năm lỗi vào mỗi quy trình, đếm số lỗi bị chặn trước khi ra dự báo |
| Vận hành | Thời gian khôi phục | Gây cùng sự cố, đếm số ngày đến khi dự báo đúng trở lại |
| Vận hành | Thao tác thủ công | Đếm số bước người phải làm trong cùng một năm |
| Chi phí | Chi phí chạy | Số lần huấn luyện và thời gian máy tính mỗi năm, đo trên cùng một máy |

Thời gian khôi phục của ML truyền thống phụ thuộc vào việc bao lâu có người kiểm tra. Ngoài mức mỗi tuần, nhóm tính thêm mức mỗi ngày và mỗi tháng để thấy kết luận có đổi không.

Chi phí chạy cho biết phải trả gì để có các cải thiện ở trên. MLOps đầy đủ có thể tốn hơn, vì mỗi cảnh báo huấn luyện lại mọi loại mô hình. Chi phí được báo cạnh lợi ích, không gộp thành một điểm. Công xây dựng và bảo trì hệ thống được nêu riêng bằng lời, vì nhóm chưa ghi lại số giờ.

Báo thêm số lần đổi loại mô hình và số lần mô hình mới vẫn tốt hơn sau 90 ngày. Khả năng tái lập dự báo cũ được báo riêng, vì ML truyền thống chưa có số để so.

### Kết quả đã có

Các số này đến từ **hệ thống cũ**: MLOps khi đó huấn luyện lại theo cả lịch 90 ngày lẫn cảnh báo, và chỉ dùng Ridge. Chúng không phải kết quả của thiết kế mới.

| Phương án | Pinball 2018 | Pinball 2019 | MAE 2018 | MAE 2019 | Bias 2018 | Bias 2019 |
|---|---:|---:|---:|---:|---:|---:|
| Không huấn luyện lại | 4,022 | 5,087 | 12,34 | 15,54 | −2,85 | −5,37 |
| Lịch 90 ngày, có gate và shadow | 3,984 | 5,054 | 12,36 | 15,35 | −2,85 | −4,64 |
| MLOps cũ | 3,976 | 5,057 | 12,36 | 15,32 | −2,80 | −3,90 |
| Trung bình 7 ngày | 4,228 | 5,423 | 13,17 | 15,95 | −0,34 | −0,50 |

- **Pinball và MAE gần như nhau.** Pinball của MLOps cũ thấp hơn không huấn luyện lại 0,046 năm 2018, vừa đủ rõ về thống kê, và 0,030 năm 2019, chưa rõ.
- **Năm 2019, MLOps cũ ít dự báo thấp hơn nhu cầu.** Năm 2018 không thấy điều này, và nhóm chỉ xét bias sau khi đã xem kết quả, nên đây là kết quả thăm dò.
- **Phần vận hành chưa được đo.**

## Câu hỏi 3: Các ngưỡng có căn cứ không?

Nhóm đã [liệt kê 43 giá trị tự chọn](../kiem-ke-so-lieu.md). Trong 37 giá trị không thuộc phần vận hành, 14 giá trị vẫn chưa từng được so với cách khác. Những giá trị quan trọng nhất:

| Giá trị | Căn cứ hiện có | Cần thử |
|---|---|---|
| Cảnh báo khi 6 trong 28 ngày vượt khoảng | Ít báo động giả hơn mức 4. Tính lại: khoảng 2,4–2,7 so với 7,1–8,0 lần mỗi năm; số cũ trong khóa luận (2,1 và 6,4) không tái lập được | Không cảnh báo; mức 4, 5, 7, 8. **Làm trước**, vì cảnh báo khởi động mọi việc còn lại |
| Huấn luyện lại mỗi 90 ngày (Scheduled) | Không phân biệt được với 1, 7, 30, 180 ngày hay không huấn luyện lại | Báo là lựa chọn thực dụng nếu kết quả không đổi |
| Quality gate: kém tối đa 5% trên 28 ngày | Chưa loại ứng viên Ridge nào | Không có gate; đưa vào mô hình cố ý làm kém |
| Shadow 14 ngày | Với mô hình cũ chỉ chọn đúng 47%, gần như tung đồng xu | Không có shadow; 28 và 42 ngày |
| Mức thắng tối thiểu để đổi loại mô hình | Chưa có | Từ 0% trở lên |
| Khoảng tính từ 365 ngày sai số gần nhất | **Có**: tốt hơn dùng toàn bộ lịch sử (2018) | Không cần thêm |

Mỗi giá trị nhận một kết luận:

- **Giữ:** có lợi so với không dùng.
- **Lựa chọn thực dụng:** các mức gần nhau cho kết quả như nhau, nên chọn mức ít việc hoặc ít báo động giả nhất.
- **Bỏ:** không có lợi và không có lý do khác. Kết quả vẫn được ghi lại.
- **Chưa được thử:** chưa có phép thử công bằng.

Gate và shadow được đặt ra để chặn mô hình kém, nên không thể đánh giá khi hầu như không có mô hình kém. Với chúng, "có lợi" là chặn được nhiều mô hình kém hơn so với không kiểm tra, kèm số mô hình tốt bị từ chối nhầm.

## Cách chạy

1. Chọn mô hình khởi đầu, biến đầu vào và danh sách loại mô hình **chỉ từ dữ liệu 2016–2017**. Trước đây Ridge được chọn trên chính năm 2018.
2. So các ngưỡng trên năm 2018.
3. Khóa mọi quy tắc và cách chấm điểm bằng văn bản.
4. Chạy liên tục từ đầu 2018 đến hết 2019, báo cáo riêng từng năm. Ngưỡng được so trên 2018, nên kết quả 2019 đáng tin hơn.
5. Báo cáo mọi kết quả, kể cả khi MLOps kém hơn. Giữ nguyên bản lưu của lần chạy 2019 cũ và nêu lý do chạy lại.

## Giới hạn

- Nhóm đã xem kết quả của cả hai năm. Chạy lại đúng quy tắc vẫn không thành kiểm tra độc lập; muốn vậy cần dữ liệu chưa ai xem.
- Mỗi năm chỉ có vài lần cảnh báo, nên có thể không đủ để kết luận về việc đổi loại mô hình.
- ML truyền thống là quy trình do nhóm mô tả, không phải quan sát tại bệnh viện.
- Dữ liệu của một bệnh viện ở Nam Ninh, Trung Quốc; không suy ra được cho bệnh viện khác.
- Năm 2019, lượt chạy cũ bằng gradient boosting có pinball 4,840, hệ thống Ridge là 5,064 trên cùng 363 ngày. Chênh lệch chưa rõ về thống kê và hai lượt khác cả chính sách.

## Nghiên cứu tham khảo

- [Motamedi và cộng sự (2024)](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0297391) ghi nhận MAE của Lasso lần lượt là 5,15, 5,12 và 5,13 khi huấn luyện lại mỗi 7, 30 và 90 ngày với hai năm dữ liệu tiểu cầu.
- [Poenaru-Olaru và cộng sự (2025)](https://doi.org/10.1109/ISSRE66568.2025.00047) ghi nhận số lần huấn luyện lại giảm 50–67% khi dựa vào thay đổi phân phối dữ liệu. Tác động lên độ chính xác tùy chuỗi.
- [Critchfield và cộng sự (1985)](https://pubmed.ncbi.nlm.nih.gov/4061386/) đánh giá cả độ chính xác của dự báo tiểu cầu tự động, công của nhân viên và tỷ lệ tiểu cầu hết hạn.
