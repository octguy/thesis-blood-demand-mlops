# Giá trị nào tốt nhất, và khi nào? Kết quả

Chạy xong ngày 01/01/2027, theo [quy tắc viết trước khi có điểm](giao-thuc-tot-nhat-khi-nao.md): 40 chuỗi giả lập cho mỗi tình huống, cả bảy mô hình. Số liệu ở [`reports/thesis_study/best_when/`](../reports/thesis_study/best_when).

## Tóm tắt

Bốn trong năm giá trị đang dùng là lựa chọn an toàn: không tình huống nào làm chúng thua quá nhiều. **Giá trị thứ năm, cảnh báo 7 trong 28 ngày, không đạt.** Cứ 28 ngày so bảy mô hình một lần, không cần chờ cảnh báo, cho điểm tốt hơn trong cả bảy tình huống, và hơn trên 1% ở ba tình huống: ổn định, giảm đột ngột và đổi nhịp tuần.

"Kém" trong bảng dưới là kém giá trị tốt nhất của tình huống đó, tính theo pinball. Với dữ liệu thật, "rõ" nghĩa là khoảng tin cậy 95% không chứa 0; phần này chỉ để đối chiếu nên không hiệu chỉnh Holm.

| Lựa chọn | Đang dùng | Kém nhiều nhất | Giá trị an toàn nhất | Kết luận theo quy tắc |
|---|---|---|---|---|
| Baseline | 90 ngày | 2,9% (giảm đột ngột) | 90 ngày | An toàn |
| Dữ liệu để học | tất cả | 0,5% (đổi nhịp tuần) | tất cả | An toàn trong giả lập, **sai trên xe buýt và tàu sau 2020** |
| Nhịp retrain | 90 ngày | 0,4% (giảm đột ngột) | 28 ngày, 0,02% | An toàn |
| Cảnh báo | 7 trong 28 ngày | 1,25% (ổn định) | cứ 28 ngày so một lần, 0,06% | **Không an toàn** (ngưỡng 1,06%) |
| Chỉnh khoảng | 56 ngày | 0,4% (ổn định) | 112 ngày, 0,42% | An toàn |

## Từng lựa chọn

### Baseline 90 ngày

| Kém bao nhiêu (%) | Ổn định | Tăng dần | Tăng đột ngột | Giảm đột ngột | Đổi nhịp tuần | Tăng tạm thời | Dao động mạnh |
|---|---|---|---|---|---|---|---|
| Không có | 0 | 7,4 | 7,0 | 27,1 | 0 | 0 | 0 |
| 28 ngày | 3,3 | 1,9 | 0,1 | 0 | 1,8 | 2,2 | 1,9 |
| **90 ngày** | 1,9 | 0,6 | 0 | 2,9 | 0,9 | 1,6 | 0,8 |
| 180 ngày | 1,2 | 0,1 | 1,0 | 7,3 | 0,4 | 1,2 | 0,3 |
| 365 ngày | 0,9 | 0 | 3,0 | 14,6 | 0,3 | 0,9 | 0,2 |

Baseline 90 ngày **chỉ tốt nhất khi nhu cầu tăng đột ngột**. Nhu cầu đứng yên thì không cần baseline. Nhu cầu tăng dần thì 180 hoặc 365 ngày nhỉnh hơn. Nhu cầu sụt mạnh thì 28 ngày tốt hơn. Dùng 90 ngày vì không biết trước sẽ gặp tình huống nào: trường hợp xấu nhất của nó chỉ kém 2,9%, còn không có baseline có thể kém 27%.

28 ngày gần như an toàn ngang (kém nhiều nhất 3,3%), và trên ba chuỗi ngoài y tế nó tốt hơn 90 ngày ở năm trong sáu giai đoạn, rõ ở bốn.

### Học từ tất cả dữ liệu

Trong giả lập, học từ tất cả tốt nhất ở sáu tình huống. Học 365 ngày chỉ hơn khi nhịp tuần đổi, và chỉ hơn 0,5%.

**Giả lập đoán sai ở đây.** Trên xe buýt và tàu từ 2020 đến 2022, học từ tất cả kém hơn hẳn: xe buýt kém 22% so với học 365 ngày, tàu kém 48% so với học 180 ngày. Lý do có thể là: trong giả lập, nhu cầu chỉ đổi một kiểu và chỉ có một năm sau đó. Trong đại dịch, mức chung và nhịp tuần đổi cùng lúc rồi kéo dài ba năm. Vì vậy chỉ nên nói: học từ tất cả tốt nhất **khi cách nhu cầu lặp lại theo tuần không đổi**, như tiểu cầu 2018 và 2019, điện, và xe buýt, tàu trước 2020.

### Retrain mỗi 90 ngày

Retrain mỗi 28 ngày không kém ở đâu, nhưng phần hơn nhiều nhất chỉ 0,4%. Không retrain kém 0,1–0,3% ở năm tình huống, 0,8% khi giảm đột ngột và 1,7% khi nhịp tuần đổi. Nhịp này ít quan trọng vì baseline đã theo mức nhu cầu mỗi đêm. Dùng 90 ngày vì số lần học chỉ bằng khoảng một phần ba mà gần như không mất gì.

### Cảnh báo 7 trong 28 ngày

| Kém bao nhiêu (%) | Ổn định | Tăng dần | Tăng đột ngột | Giảm đột ngột | Đổi nhịp tuần | Tăng tạm thời | Dao động mạnh |
|---|---|---|---|---|---|---|---|
| Không bao giờ so | 1,7 | 0,8 | 0,5 | 1,3 | 1,7 | 1,0 | 0,5 |
| **7 trong 28 ngày vượt cận trên** | 1,3 | 0,5 | 0,3 | 1,1 | 1,2 | 0,6 | 0,3 |
| 5 trong 28 ngày | 0,5 | 0 | 0 | 0,7 | 0,5 | 0,5 | 0 |
| Cứ 28 ngày so một lần | 0 | 0,1 | 0 | 0 | 0 | 0 | 0,1 |

Cách theo lịch tốt hơn **nhiều nhất khi nhu cầu ổn định**, tức là khi không có gì để cảnh báo. Lý do hợp lý nhất: cảnh báo chờ đến khi dự báo xấu hẳn, còn so theo lịch tìm ra mô hình tốt hơn ngay cả khi không có gì hỏng.

Ba điều cần đọc kèm:

- **Trên tiểu cầu chưa thấy khác biệt rõ.** Năm 2018 cách theo lịch tốt hơn 0,1%, năm 2019 kém hơn 1,0%; cả hai khoảng tin cậy đều chứa 0.
- **Trên xe buýt, tàu và điện** nó tốt hơn 4,5–9,6% ở năm trong sáu giai đoạn (rõ ở bốn), và kém 1,3% với điện 2020–2022.
- **Nó đổi mô hình thường xuyên hơn nhiều:** trong giả lập khoảng 4 lần mỗi năm thay vì khoảng 0,6 lần. Mỗi lần đổi là một lần kỹ sư phải xem lại.

Vì vậy cảnh báo đáng dùng khi muốn ít lần thay mô hình và chấp nhận dự báo kém đi một chút. Nếu chỉ nhìn sai số thì so theo lịch tốt hơn. Hệ thống trên AWS không đổi.

*Xem thêm sau khi đã thấy kết quả, không phải phép thử đặt trước:* phần hơn phụ thuộc vào mô hình ban đầu. Trên ba chuỗi ngoài y tế trước 2020, bắt đầu từ ElasticNet thì cách theo lịch hơn 13–28%, còn bắt đầu từ hồi quy phân vị, mô hình của hệ thống, thì hai cách gần như bằng nhau ([bảng](../reports/thesis_study/best_when/alert_by_start.csv)).

### Chỉnh khoảng theo 56 ngày

56 và 112 ngày ngang nhau. Không chỉnh thì kém 3,0% khi nhu cầu giảm đột ngột và 3,5% khi dao động mạnh hơn, nhưng lại tốt nhất khi ổn định. 28 ngày kém 56 ngày ở mọi tình huống vì làm khoảng rộng hơn mức cần; riêng xe buýt và tàu sau 2020, nó tốt hơn 1,1–1,2%.

### Hai lựa chọn chưa từng được so

- **Hỏi lại khi số dưới 1/5 baseline: có căn cứ.** Trong 1.068 ngày, mức này hỏi thừa 6 ngày và bắt được 1.064 lần gõ thiếu chữ số cuối. Không mức nào vừa hỏi thừa ít hơn, vừa bắt được nhiều hơn.
- **Nới hai cận cùng một lượng: đủ tốt trên tiểu cầu, không tốt khi nhu cầu đổi mạnh.** Trên tiểu cầu, chỉnh riêng từng cận không hơn (kém 0,7% và 1,0%, chưa rõ). Trên xe buýt và tàu sau 2020, chỉnh riêng từng cận tốt hơn 4,1% và 5,3%, rõ.

## Giả lập có đoán đúng dữ liệu thật không?

Đúng **28 trong 40 lần**.

| Lựa chọn | Đoán đúng |
|---|---|
| Nhịp retrain | 8/8 |
| Dữ liệu để học | 6/8 |
| Cảnh báo | 6/8 |
| Baseline | 4/8 |
| Chỉnh khoảng | 4/8 |

Baseline sai nhiều nhất: giả lập nói nhu cầu ổn định thì không cần baseline, nhưng xe buýt, tàu và điện trước 2020 vẫn cần. Các chuỗi này được ghép với "ổn định" nhưng có mùa và xu hướng mà giả lập không có. Vì vậy phần giả lập chỉ nên dùng để nói *khi nào* một giá trị bắt đầu thua, không dùng để nói *thua bao nhiêu* ở một bệnh viện thật.

## Giới hạn

- "An toàn" phụ thuộc vào bảy tình huống đã chọn. Đại dịch cho thấy vẫn còn tình huống bị bỏ sót.
- Mức 1% là quy ước. Ở mức này cảnh báo 7 trong 28 ngày thiếu 0,2 điểm phần trăm để được gọi là an toàn.
- Giả lập không có ngày lễ và thời tiết.
- Thông số và feature của bảy mô hình được chọn khi dùng baseline 90 ngày và học từ tất cả, nên hai giá trị này có thể được lợi một chút.
- Mọi chuỗi thật đã được xem trong các nghiên cứu trước.

## Chạy lại

Các lệnh ở [cuối giao thức](giao-thuc-tot-nhat-khi-nao.md#chạy-lại), thêm `python tools/explore_alert_start.py KET-QUA --out …/alert_by_start.csv`. Khoảng 3 giờ trên 3 lõi ARM. Ba trong 40 chuỗi đã được tạo hai lần và giống hệt nhau.
