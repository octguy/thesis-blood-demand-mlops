# Vì sao làm như vậy: lập luận từng bước

Tài liệu này trả lời câu "tại sao" của từng bước, để người đọc có thể tự đánh giá và tự đi đến kết luận, kể cả một kết luận khác. Cách chạy lại ở [README.md](README.md).

**Muốn tự suy luận trước rồi mới đọc:** [notebooks/18_from_data_to_conclusions.ipynb](../notebooks/18_from_data_to_conclusions.ipynb) đi qua các câu hỏi chính bằng một mô hình 20 dòng, không dùng hệ thống của khóa luận.

## Câu hỏi lớn

> Một hệ thống MLOps tự thích nghi được với điều gì, không được với điều gì, và phần nào vẫn cần con người?

Đây **không phải** câu "mô hình nào tốt nhất" hay "bệnh viện nên làm gì". Một chuỗi tiểu cầu của một bệnh viện không đủ để trả lời hai câu đó.

## Mười bước

| # | Câu hỏi | Làm gì | Vì sao hợp lý | Nếu làm khác thì sai ở đâu |
|---|---|---|---|---|
| 1 | Nhu cầu thay đổi kiểu nào? | Xem mức chung, nhịp tuần, ngày đặc biệt | Loại thay đổi quyết định cần loại thích nghi nào | Chọn công cụ trước rồi mới tìm vấn đề cho nó |
| 2 | Chỉ dùng thông tin nào? | Dự báo ngày *t* chỉ dùng số liệu trước ngày *t*; nhu cầu của ngày hôm đó không bao giờ là đầu vào | Khi vận hành thật cũng chỉ biết chừng ấy | Điểm rất đẹp nhưng không bao giờ lặp lại được ngoài đời |
| 3 | Chấm điểm bằng gì? | Pinball cho ba mức thấp, giữa, cao | Người dùng cần biết cả mức dự phòng, không chỉ con số giữa | MAE chỉ chấm con số giữa, không phạt một khoảng quá hẹp hay quá rộng |
| 4 | So với cái gì? | Mô hình cố định, cách làm thủ công, và cách tính đơn giản | "Tốt" chỉ có nghĩa khi so với một lựa chọn khác có thật | Hệ thống phức tạp luôn trông tốt nếu không ai hỏi cách đơn giản làm được bao nhiêu |
| 5 | Phần nào tạo ra khác biệt? | Thêm từng phần một: S1, S2, B, C. Mọi thứ khác giữ nguyên | Hai mức chỉ khác một phần, nên chênh lệch là do phần đó | So hệ thống đầy đủ với không có gì thì không biết công của ai |
| 6 | Chênh lệch có chắc không? | Lấy mẫu lại theo khối ngày liên tiếp; hiệu chỉnh Holm | Các ngày gần nhau giống nhau; so 14 cặp thì dễ có một cặp khác do may rủi | Coi mỗi ngày là độc lập thì khoảng tin cậy hẹp giả tạo |
| 7 | Ổn định thì sao, thay đổi thì sao? | Tiểu cầu, và ba chuỗi có thay đổi biết trước | Không thể biết thích nghi có ích không nếu không có gì để thích nghi | Chỉ thử trên tiểu cầu sẽ kết luận oan là vô ích; chỉ thử trên năm 2020 sẽ kết luận là luôn có ích |
| 8 | Khi không có gì đổi, hệ thống có ngồi yên không? | 24 năm giả lập không có thay đổi | Đo được phần hành động thừa, thứ không thấy được trên dữ liệu thật | Mọi lần thay mô hình đều được kể như một thành công |
| 9 | Từng quyết định có đúng không? | So phương án được chọn với phương án bị bỏ trong 28 ngày sau đó | Điểm trung bình có thể che nhiều quyết định sai | Không biết hệ thống giỏi hay may |
| 10 | Có tính nhầm không? | Một chương trình viết riêng tính lại từ dữ liệu gốc; một mô hình nhỏ đi lại các bước | Lỗi trong mã khó lọt qua hai cách viết khác nhau | Tự kiểm tra bằng chính mã đã sai |

## Từ kết quả đến kết luận

Mỗi kết luận cần đủ một chuỗi. Đứt ở đâu thì kết luận yếu ở đó.

**Trên tiểu cầu, thích nghi nhiều hơn không giúp dự báo tốt hơn.**
Nhu cầu chủ yếu đổi mức chung, chậm (bước 1) → trung bình 90 ngày đã theo kịp mỗi đêm → phần việc còn lại cho học lại rất ít → các mức S2, B, C không hơn rõ mức trước (bước 5, 6) → và các quyết định tự động đúng 10 trên 21 lần, như tung đồng xu (bước 9).

**Khi quy luật thật sự đổi, tự động hóa có ích nhưng chậm.**
Năm 2020 nhu cầu đi lại sụt và đổi nhịp (bước 7) → mô hình cũ sai mãi → C giảm khoảng 20 % sai số so với chỉ học theo lịch (bước 5, 6) → nhưng cần khoảng 200 ngày để tốt lại, trong khi trung bình bốn tuần cần 35 ngày (bước 4).

**Vẫn cần con người.**
Số gõ sai trông bình thường đi lọt; Tết bị nhầm là thay đổi; hệ thống hành động thừa ngay cả khi không có gì đổi (bước 8) → máy thấy *có gì đó khác* nhưng không biết *vì sao* → người biết lý do phải quyết định có nên thích nghi hay không.

## Chỗ yếu của cách làm

Nêu để người đọc cân nhắc, không phải để xin bỏ qua.

1. **Dữ liệu đã được xem trước.** Các ngưỡng được chọn trên năm 2018, rồi 2018 lại được dùng để chấm. Năm 2019 và ba chuỗi ngoài y tế cũng đã xem trong các nghiên cứu trước. Kết quả có thể đẹp hơn trên dữ liệu hoàn toàn mới.
2. **Phần lớn con số cấu hình không được chứng minh là tốt nhất.** Năm con số quan trọng nhất đã được thử trong bảy tình huống: bốn là lựa chọn an toàn, còn cảnh báo 7 trong 28 ngày thua cách so lại theo lịch. Bằng chứng: [bang-lua-chon.md](../docs/bang-lua-chon.md), [so-can-cu.md](../docs/so-can-cu.md).
3. **Tín hiệu và cách sửa chưa khớp nhau.** Hệ thống báo quy luật đã đổi, nhưng cập nhật lại học từ toàn bộ lịch sử, phần lớn là quy luật cũ. Kiểm tra thêm cho thấy điều này ảnh hưởng lớn: khi chỉ nhớ 365 ngày, phần hơn của mức C so với mức B trên xe buýt và tàu gần như biến mất ([kết quả](../docs/ket-qua-bon-muc.md#nhớ-dài-hay-nhớ-ngắn-thăm-dò)). Đọc kết luận "C tốt hơn B" kèm điều kiện này.
4. **Tín hiệu nhanh nhất chỉ nhìn một phía.** Nó báo khi nhu cầu vượt mức cao, vì thiếu máu tốn kém hơn. Khi nhu cầu sụt, hệ thống phản ứng chậm hơn hẳn.
5. **Cổng 28 ngày có ít sức phân biệt.** Hai bản của cùng một mô hình thường chỉ khác nhau 1–2 %, trong khi nhiễu mỗi ngày lớn hơn nhiều. Cổng vì vậy vừa chặn bản tốt, vừa cho qua bản xấu.
6. **Dự báo 30 ngày có quá ít bằng chứng.** Mỗi năm chỉ khoảng 12 kỳ không chồng nhau.
7. **Hai tầm dài phụ thuộc vào ngày mai.** Tín hiệu của ngày mai cũng khởi động cập nhật ở kỳ 7 và 30 ngày, nên một thay đổi nhỏ ở ngày mai có thể dẫn đến mô hình khác ở hai tầm này. Khoảng bootstrap không đo được dao động đó.
8. **Xe buýt và tàu là một sự kiện, không phải hai.** Cùng thành phố, cùng đại dịch. Và chúng được chọn vì đã biết có thay đổi, nên không nói được thích nghi có ích *thường xuyên* đến đâu.
9. **Chưa thử với người thật.** Phần "người trả lời ngay trong tối" là giả định.
10. **Hồng cầu không kiểm tra được từ bên ngoài**, vì số liệu không được công bố.

## Nếu bạn đi đến kết luận khác

Hãy xem bạn tách ra ở bước nào. Cùng số nhưng khác cách hiểu là chuyện của lập luận, xem lại bước 4 đến 7. Khác số là chuyện của tính toán, dùng `tools/run_records.py check`.
