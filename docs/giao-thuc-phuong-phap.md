# Giao thức rà soát phương pháp, trước khi khóa năm 2019

**BẢN NHÁP, chưa khóa, chưa chạy phép thử nào.** Bản này được khóa sau khi người làm khóa luận đã đọc. Chỉ dùng số liệu đến 31/12/2018. Làm **một lần**; sau đó phương pháp được giữ nguyên dù kết quả thế nào, rồi mới khóa và chạy năm 2019.

## Vì sao cần vòng này

1. B khác A ở ba phần cùng lúc (kiểm tra dữ liệu, chỉnh khoảng, huấn luyện lại), nên chưa biết phần nào có ích.
2. Bản huấn luyện lại được dùng ngay, không có phép kiểm tra chất lượng nào.
3. Nhiều lựa chọn chỉ dựa trên năm 2018.
4. Chưa biết cảnh báo của C có phản ứng với thay đổi nhu cầu thật hay không.

## Quy ước chung

- Pinball, bootstrap theo cặp (khối 14 ngày, kèm 7 và 28; 10.000 lần; hạt giống 42) và nghĩa của "rõ ràng" (khoảng tin cậy danh nghĩa 95% nằm hẳn một phía của 0) giữ như [giao thức 2019](giao-thuc-2019-v2.md) và [giao thức ngưỡng](giao-thuc-nguong.md).
- Mỗi năm 2017 và 2018 là một lần chạy riêng, bắt đầu từ 01/01 với mô hình học đến hết năm trước. "Gộp hai năm" nghĩa là lấy mọi ngày của hai lần chạy; khối bootstrap không vắt qua hai năm.
- Phép thử theo mốc dùng một mốc mỗi tuần (43 mốc mỗi năm; năm 2018 từ 29/01 đến 19/11) và bootstrap theo khối 6 mốc, như phép thử shadow.
- **Năm 2017 không độc lập:** bộ biến và thông số đã được chọn trên năm này. Vì vậy 2017 không được một mình lật một lựa chọn.
- Không hiệu chỉnh cho việc so nhiều lần. Số phép so dùng để quyết định được ghi trong kết quả.
- "Chưa thấy lợi ích" không có nghĩa là "đã chứng minh không có lợi ích".
- Mọi phép thử được lưu trong MLflow, kể cả phép không đạt.

## 1. Từng phần của hệ thống có ích gì?

Thêm từng phần một, mỗi bậc chỉ khác bậc trước đúng một phần:

| Bậc | Thêm vào | Phần này nhằm |
|---|---|---|
| S0 = A | – | |
| S1 | Kiểm tra dữ liệu mỗi đêm, thay cho việc người kiểm tra mỗi tuần | Giảm thiệt hại khi dữ liệu lỗi |
| S2 | Chỉnh khoảng mỗi đêm | Đưa độ phủ về gần 80% |
| S3 = B | Huấn luyện lại mỗi 90 ngày | Giảm sai số |
| S4 = C | Cảnh báo, so sánh, shadow, đổi mô hình | Giảm sai số khi nhu cầu thay đổi |

**Quy tắc.** Mỗi phần được xét theo đúng mục đích của nó:

- **Kiểm tra dữ liệu** đạt nếu, so S1 với S0 theo thay đổi 33, có ít nhất một loại lỗi "ít thiệt hại hơn" và không loại nào "nhiều thiệt hại hơn".
- **Chỉnh khoảng** đạt nếu, gộp hai năm, độ phủ của S2 gần 80% hơn S1 một cách rõ ràng (cách tính có dấu của thay đổi 54) và pinball không kém rõ ràng.
- **Huấn luyện lại** đạt nếu pinball của S3 thấp hơn S2 rõ ràng khi gộp hai năm; hoặc thấp hơn rõ ràng khi nhu cầu bị thay đổi (mục 4) mà không kém rõ ràng khi gộp hai năm.
- **Cảnh báo và đổi mô hình** được xét ở mục 4.

Phần không đạt được ghi "chưa thấy lợi ích". A, B, C vẫn giữ nguyên định nghĩa để trả lời câu hỏi của khóa luận. **Cấu hình nhóm khuyên dùng** chỉ gồm các phần đạt, và được ghi ra trước khi chạy 2019. Nếu cảnh báo đạt mà huấn luyện lại không đạt thì vẫn giữ huấn luyện lại, vì cảnh báo chỉ được thử cùng với nó. Năm 2019 chạy thêm S1 và S2 cạnh A, B, C.

**Đã biết trước khi viết quy tắc:** trên 2018 không có đêm nào bị dừng nhầm, nên S1 cho dự báo y hệt A; độ phủ của A là 76,7%, thêm chỉnh khoảng là 79,7%, B là 80,3%; huấn luyện lại mỗi 90 ngày gần như bằng không huấn luyện lại (chênh 0,0009; từ −0,0160 đến 0,0135); C giống B cả năm. Kết quả gộp hai năm, kết quả của S1 và S2 khi có lỗi, và kết quả khi nhu cầu thay đổi thì chưa biết.

## 2. Có nên chặn một bản huấn luyện lại kém không?

**Các cách đem so**

| Cách | Giữ bản cũ và báo cho người khi |
|---|---|
| G0 (hiện nay) | dự báo không hợp lệ |
| G1 | bản **thử** kém bản cũ quá mức cho phép trên 28 ngày gần nhất. Bản thử được huấn luyện **không có** 28 ngày này, vì chấm một mô hình trên ngày nó đã học là không công bằng |
| G2 | dự báo của bản mới lệch khỏi bản cũ quá mức cho phép trên 28 ngày gần nhất |
| G3 | G1 hoặc G2 |

**Mức cho phép không do nhóm đặt.** Nó là phân vị 95 của chính số đo đó trên các lần huấn luyện lại bình thường của năm **2017** (bảy mô hình, 43 mốc), rồi được thử trên năm **2018**. Phân vị 95 nghĩa là chấp nhận chặn nhầm khoảng 1 trong 20 bản tốt, cùng mức với khoảng tin cậy 95%.

**Các bản hỏng đem thử**, ở 43 mốc của 2018 và cả bảy mô hình, bản cũ học trước đó 90 ngày:

- Hỏng mô hình: đúng các lỗi của phép thử shadow (lệch mức ±2,5 đến ±40%, khoảng thu một nửa).
- Hỏng dữ liệu mà bước kiểm tra không bắt được: 28 ngày trước mốc bị ghi **một nửa** (chỉ có một trong hai loại tiểu cầu được cộng) hoặc **gấp đôi** (cộng hai lần). Cổng chỉ thấy số sai, như ngoài thực tế; thiệt hại được đo bằng số đúng.
- Lỗi chỉ xuất hiện khi phục vụ (dữ liệu trễ một ngày, quên cộng mức nền): báo riêng, không dùng để chọn, vì không cổng nào trong ba cổng nhìn thấy được.

Bản hỏng được tính là **kém** nếu pinball 90 ngày sau đó cao hơn bản huấn luyện đúng cùng ngày. Báo theo từng loại lỗi, vì tỷ lệ giữa các loại do nhóm đặt.

**Quy tắc.** Một cổng đạt khi đủ ba điều:

1. tỷ lệ bản kém lọt qua thấp hơn G0 rõ ràng;
2. tỷ lệ chặn nhầm bản huấn luyện đúng trên 2018 không cao hơn 5% một cách rõ ràng;
3. B có cổng không kém B rõ ràng khi dữ liệu bình thường, gộp hai năm.

Trong các cổng đạt, lấy cổng **đơn giản nhất** (G1, G2, rồi G3) mà tỷ lệ lọt qua không cao hơn rõ ràng so với cổng tốt nhất. Cổng được chọn dùng cho cả B và C trong năm 2019 và **thay** quyết định "chỉ ghi điểm, không chặn" (thay đổi 51). Không cổng nào đạt thì giữ quyết định đó.

**Đã biết:** một số nhập nhầm nhỏ (4 thành 40) lọt qua bước kiểm tra và được học, nhưng ảnh hưởng rất nhỏ: tổng độ lệch 91 túi trên 319 dự báo. Cổng nhiều khả năng không bắt được lỗi này, và cũng không cần. Trong phép thử shadow, so điểm 28 ngày bắt được gần hết các bản lệch từ 20% trở lên nhưng bỏ sót nhiều bản lệch 2,5–5%.

## 3. Các lựa chọn của 2018 có đứng vững trên 2017 không?

Tính lại trên 2017 theo đúng cách đã làm trên 2018: bảy mô hình; nhịp 1, 3, 7, 30, 90 ngày và không huấn luyện lại; mức cảnh báo 4 đến 8 và không có cảnh báo.

**Quy tắc.** Một lựa chọn chỉ bị thay khi một mức khác tốt hơn nó **rõ ràng trên 2017 và rõ ràng khi gộp hai năm**. Khi đó lấy mức có pinball gộp thấp nhất. Trường hợp khác thì giữ, và ghi một trong hai câu:

- "đứng vững": mức đã chọn không kém rõ ràng mức nào trên 2017;
- "không ổn định giữa hai năm": có mức tốt hơn rõ ràng trên 2017 nhưng không rõ khi gộp.

Riêng "không huấn luyện lại" do mục 1 quyết định.

**Đã biết:** với nhịp 30 ngày, mô hình khởi đầu (hồi quy phân vị) đứng **cuối** trong bảy mô hình trên 2017 (3,733; tốt nhất 3,687) và đứng **đầu** trên 2018 (3,916). Cộng hai năm nó vẫn thấp nhất nhưng sát nút. Vì vậy theo quy tắc trên nó sẽ được giữ, và báo cáo phải nói thứ hạng của bảy mô hình không ổn định. Điểm 2017 lấy từ lúc dò thông số nên lạc quan, và mô hình nào được dò nhiều mức hơn thì lạc quan hơn. Cảnh báo mức 7 chỉ mở 3 lần trên 2017, tính cả bảy mô hình.

## 4. Cảnh báo của C có phản ứng với thay đổi nhu cầu không?

Trong hai năm, cảnh báo chỉ mở 16 lần vào 8 ngày khác nhau, quá ít để kết luận. Vì vậy cần đưa vào một thay đổi đã biết, giống cách thử lỗi dữ liệu: lấy chuỗi nhu cầu **thật** và nhân mọi ngày từ mốc trở đi với cùng một tỷ lệ. Đây là số liệu thật có sửa, **không phải diễn biến đã xảy ra**, và báo cáo phải gọi đúng như vậy.

- **Độ lớn dùng để quyết định:** mức tăng và mức giảm lớn nhất giữa hai đoạn 28 ngày liền nhau (không chồng) của năm 2017–2018. Báo thêm ±10, ±20 và ±40% để biết cảnh báo bắt đầu phản ứng từ mức nào.
- Các mốc của cả hai năm, bảy mô hình khởi đầu, lấy trung bình như phép thử mức cảnh báo. Chỉ dùng mốc còn đủ 90 ngày trước khi hết năm 2018. Biến trễ, huấn luyện lại và chỉnh khoảng đều chạy trên chuỗi đã sửa.

**Phần cảnh báo và đổi mô hình của C đạt khi đủ hai điều**, ở mức tăng nói trên:

1. **Phản ứng:** tỷ lệ mốc có cảnh báo mở trong 56 ngày sau thay đổi (hai cửa sổ 28 ngày) cao hơn rõ ràng so với cùng mốc đó khi không có thay đổi;
2. **Có ích:** pinball 90 ngày sau thay đổi của C thấp hơn B rõ ràng.

Chỉ đạt điều 1 thì viết "cảnh báo báo được cho người, nhưng chưa thấy lợi ích của việc tự đổi mô hình". Không đạt điều 1 thì viết "chưa thấy cảnh báo phản ứng với thay đổi nhu cầu", và C được trình bày là **phương án chưa được chứng minh**. Cả hai trường hợp, C vẫn chạy năm 2019 và không được khuyên dùng.

Nhu cầu giảm chỉ được báo kèm, vì cảnh báo của C chỉ đếm ngày vượt cận trên. Mức giảm được dùng cho phép xét huấn luyện lại ở mục 1: S3 so với S2, trung bình của mức tăng và mức giảm, pinball 90 ngày sau mốc.

**Dự đoán ghi trước:** các mô hình dùng nhu cầu vài ngày gần nhất nên có thể tự theo kịp thay đổi sau vài ngày. Khi đó cảnh báo ít mở, và huấn luyện lại hay đổi mô hình cũng ít có ích.

## Sau vòng này

1. Ghi kết quả và các thay đổi vào [giao thức 2019](giao-thuc-2019-v2.md), rồi giữ nguyên phương pháp. Ý tưởng mới được ghi vào hướng phát triển.
2. Chạy thử toàn bộ trên 2018, khóa giao thức, rồi chạy 2019 một lần.
3. Năm 2019 dùng để kiểm tra cấu hình đã khuyên, không dùng để chọn lại. Nếu 2019 cho kết quả ngược thì báo đúng như vậy.
