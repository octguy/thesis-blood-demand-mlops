# Giao thức tìm căn cứ, phần bổ sung

**Viết ngày 24/12/2026, trước khi chạy phép so nào dưới đây.** Phần này bổ sung [giao thức tìm căn cứ](giao-thuc-can-cu.md) cho những giá trị chưa có phép so và chưa có bài báo. Lúc viết đã thấy kết quả năm 2017 của phần A (mức nền, các nhóm biến, thông số bước 1, khoảng 80%), chưa thấy kết quả thử ngưỡng nào.

Quy tắc chung không đổi: so trên trung bình bảy mô hình; chỉ đổi khi mức khác tốt hơn rõ ràng (khoảng tin cậy 95%, khối 14 ngày); không tốt hơn "không có" thì ghi là lựa chọn thực dụng. **Không dùng năm 2019.** Mọi lần chạy ghi vào MLflow `thesis-v2-basis`.

**Mỗi giá trị trong sổ căn cứ trả lời ba câu:** lấy từ đâu, đã so với mức nào, và nếu đổi thì kết quả thay đổi bao nhiêu. Câu thứ ba lấy từ nhận xét phản biện của một khóa luận trước ([ghi chú](tham-khao-khoa-luan-truoc.md)).

## G. Mô hình

1. **Thông số cố định của ba mô hình cây**, chưa được dò ở bước 2. Đổi từng thông số, giữ nguyên phần còn lại, chọn trên 2017, xem lại trên 2018:
   - số mẫu tối thiểu mỗi lá: 5, 10, 20, 40;
   - phạt L2: 0, 1, 5, 20;
   - hạt giống của mô hình: 42 và 1 đến 9 (chỉ xem kết quả có đổi không).
2. **Trọng số ba phân vị.** Pinball trung bình với trọng số bằng nhau là điểm số hợp lệ (Bracher 2021), nhưng bài báo không nói đây là bộ trọng số tốt nhất. Đọc lại kết quả bước 2, không chạy thêm: mô hình khởi đầu có đổi không nếu chỉ xét từng phân vị hoặc MAE.
3. **Ngày bắt đầu đếm nhịp 90 ngày.** Lùi lịch 0, 30 và 60 ngày trên 2018. Chỉ xem pinball có phụ thuộc vào ngày bắt đầu không, không chọn mức nào.

## H. Ngày thiếu số liệu

Bỏ lần lượt từng ngày của năm 2018, mỗi lần một ngày, rồi điền theo ba cách: số của 7 ngày trước, số của hôm trước, trung vị bốn ngày cùng thứ gần nhất. Đo pinball của 28 ngày sau đó khi dùng số đã điền, trừ pinball khi dùng số thật. Mô hình giữ nguyên trong 28 ngày đó. Mức "7 ngày trước" chỉ bị thay nếu cách khác tốt hơn rõ ràng.

## I. Các cảnh báo

Hệ thống có sáu loại cảnh báo: vượt cận trên, dưới cận dưới, sai số cao (1,5 lần mức tham chiếu; mức xấu nhất của năm trước), độ phủ thấp (thấp hơn 0,15; mức xấu nhất của năm trước), PSI 0,10 và PSI 0,25. Chỉ cảnh báo vượt cận trên mở việc so mô hình; các loại khác chỉ báo cho người.

1. **Đo trên cả 2017 và 2018,** vì mỗi năm chỉ có vài lần cảnh báo: số lần mở, số ngày mở, và pinball của 28 ngày sau so với những ngày không có cảnh báo.
2. **Giữ** một cảnh báo nếu 28 ngày sau khi nó mở có pinball cao hơn rõ ràng. **Không đạt thì bỏ khỏi cấu hình** và ghi lại kết quả, theo quyết định của nhóm: không có lợi thì bỏ nhưng vẫn ghi lại.
3. Cảnh báo vượt cận trên không bị bỏ theo quy tắc này, vì nó được xét ở [giao thức thử ngưỡng](giao-thuc-nguong.md). Kết quả của nó được báo ở đây để so.
4. Với mỗi loại, báo thêm tỷ lệ các mốc hằng tuần đang có cảnh báo mà mô hình tốt nhất lúc đó thắng mô hình đang dùng trong 90 ngày sau, so với các mốc không có cảnh báo. Con số này cho biết tín hiệu nào đáng dùng để mở việc so mô hình. Nếu một loại khác tốt hơn vượt cận trên rõ ràng thì ghi là hướng cần thử, **không đổi chính sách C** ở nghiên cứu này.

## J. Mức cảnh báo 6 trong 28 ngày

Khung giám sát ngân hàng ba vùng (xanh, vàng, đỏ) của Ủy ban Basel (MAR99) đặt mức bắt đầu vùng vàng ở số lần vượt nhỏ nhất $k$ sao cho xác suất có không quá $k$ lần đạt ít nhất 95%, và nói rõ cỡ mẫu khác thì tính lại bằng phân phối nhị thức. Áp dụng cho nhóm: mỗi ngày có xác suất vượt cận trên 0,1.

| Cửa sổ | Mức theo quy tắc | Xác suất có không quá mức đó | Xác suất báo nhầm khi mô hình vẫn đúng |
|---|---:|---:|---:|
| 14 ngày | 3 | 95,6% | 15,8% |
| **28 ngày** | **6** | **98,2%** | **5,5%** |
| 56 ngày | 9 | 95,1% | 10,3% |
| 84 ngày | 13 | 96,1% | 7,4% |

Đây là cách tính nhóm mượn từ Basel, không phải kết luận của Basel cho bài toán này. Quy tắc này được dùng cho mức dự phòng dùng khi phép thử không phân biệt được các mức (trước đây ghi "giá trị cũ"). Nó **không thay** phép thử: mức cảnh báo vẫn được chọn theo giao thức thử ngưỡng. Hai điểm khác với Basel phải nêu: Basel dùng độ phủ 99% trên 250 ngày, và công thức giả định các ngày độc lập, trong khi sai số của nhóm có tương quan giữa các ngày.

## K. Danh sách mức được so

Danh sách mức không cần "tốt nhất"; nó chỉ cần đủ rộng. Một danh sách được coi là đủ khi giá trị được chọn **không nằm ở đầu hay cuối** danh sách, hoặc không thể đi xa hơn (ví dụ "không có"). Nếu nằm ở cạnh thì thử thêm một mức kế tiếp và báo kết quả. Áp dụng cho mọi danh sách, gồm lưới dò, nhịp huấn luyện lại, shadow, mức thắng tối thiểu và mức cảnh báo.

## L. Giá trị vận hành

Thời gian chờ, số lần thử lại và mốc báo trễ không ảnh hưởng đến dự báo. Căn cứ là số đo: thời gian chờ phải dài hơn lượt chạy lâu nhất đã ghi; mốc báo trễ bằng một chu kỳ cộng lượt chạy lâu nhất. Phần hạ tầng do thành viên phụ trách DevOps quyết định; ở đây chỉ kiểm tra và ghi lại.

## Những gì vẫn không thể có căn cứ từ dữ liệu này

- Mức sai chấp nhận được và khoảng 80% có đúng với nhu cầu của bệnh viện không: phải hỏi bệnh viện.
- Lịch kiểm tra mỗi tuần của ML truyền thống: giả định của nhóm, nên báo cả mức mỗi ngày và mỗi tháng.
- Kết quả có đúng với bệnh viện khác không.

## Thay đổi

**24/12/2026, trước khi chạy bất kỳ phép so nào của phần này trên dữ liệu thật.** Lúc này đã có kết quả của phần A đến F và của giao thức thử ngưỡng.

1. **K, sáu danh sách của mô hình cây.** Mỗi danh sách chỉ có hai mức và mức được chọn luôn nằm ở một đầu, nên thử thêm mức kế tiếp, chọn trên 2017 và xem lại trên 2018, cùng quy tắc với phần G.1:
   - tốc độ học 0,02 (cả ba mô hình): thêm 0,01, một lần giữ số cây đang dùng và một lần gấp đôi số cây, vì học chậm hơn thường cần nhiều cây hơn;
   - HistGBDT, tối đa 3 lá: thêm 2, là mức nhỏ nhất có thể;
   - LightGBM và XGBoost, tối đa 7 lá: thêm 15.
2. **I, mức tham chiếu của cảnh báo sai số và độ phủ** lấy từ 112 ngày ngay trước mỗi năm, không phải cả năm trước. Đây là cách các chính sách mới đo, và năm 2016 không đủ số liệu cho một năm trọn.
3. **I.2, cảnh báo mở quá ít lần để kết luận:** vẫn bỏ khỏi cấu hình theo đúng quy tắc, nhưng ghi là "chưa đủ số lần mở", không ghi là "vô ích".
4. **I, số cảnh báo được xét là tám,** vì sai số và độ phủ mỗi loại có hai mức.
5. **H:** chỉ xét 337 ngày đầu của 2018, vì 28 ngày cuối không còn đủ 28 ngày để chấm.
6. **K, mức "5 lần" của phép so F.1** đứng cuối danh sách nhưng không cần thử thêm: quy tắc chọn mức nhỏ nhất không báo nhầm, và mức 5 đã không báo nhầm, nên mức lớn hơn không thể thắng.
7. **K, nhóm biến trễ 7, 14, 28 ngày** cũng đứng cuối danh sách. Không mô hình nào dùng nhóm này sau bước chọn biến, nên không thử độ trễ dài hơn; ghi là "không ảnh hưởng, chưa thử dài hơn".

**24/12/2026, sau lần đọc soát code, vẫn trước khi chạy trên dữ liệu thật.** Lần đọc soát dùng dữ liệu tự tạo và chỉ ra những chỗ quy tắc viết chưa đủ rõ nên code có thể hiểu sai.

8. **I.2, ngày được đo.** Chỉ đo từ **ngày cảnh báo mở**, không đo từ mọi ngày cảnh báo còn mở. Mỗi lần mở được so với những ngày không có cảnh báo **của cùng mô hình và cùng năm**, rồi lấy trung bình trên các lần mở. Nếu gộp chung, một mô hình vừa kém vừa hay báo sẽ làm cảnh báo trông có ích dù sai số của nó không hề tăng. Những ngày cảnh báo còn mở nhưng không phải ngày mở thì không thuộc nhóm nào. Báo thêm, không dùng để quyết định: kết quả khi mỗi mô hình và mỗi năm có trọng số bằng nhau, và kết quả gộp chung.
9. **I.3, thế nào là "quá ít lần mở".** Khoảng tin cậy 95% bỏ 2,5% ở mỗi đầu. Khi hơn 2,5% số lần lấy mẫu lại không có lần mở nào thì không biết đầu của khoảng nằm ở đâu, nên ghi "chưa đủ số lần mở".
10. **I.4, "tốt hơn vượt cận trên"** nghĩa là chênh lệch tỷ lệ thắng giữa mốc có và mốc không có cảnh báo lớn hơn rõ ràng. Cũng so trong cùng mô hình và cùng năm. Ở đây dùng mốc **đang có** cảnh báo, như đã viết.
11. **"Tốt hơn rõ ràng" cần đủ hai điều:** trung bình đo được phải tốt hơn, và cả khoảng tin cậy nằm về phía tốt hơn. Cách lấy mẫu theo khối ít chọn những ngày ở đầu và cuối năm, nên khoảng tin cậy có thể nằm lệch khỏi trung bình; chỉ xét khoảng tin cậy thì một mức bằng hoặc kém hơn vẫn có thể thắng. Đã kiểm tra lại các kết quả đã công bố (141 khoảng của phần A đến F và các bảng trong `reports/thesis_study/`): không có trường hợp nào như vậy, nên không kết luận nào thay đổi.
12. **"Không ảnh hưởng"** chỉ ghi khi các mức cho kết quả giống hệt nhau. Khi khoảng tin cậy chứa số 0 thì ghi "không phân biệt được".
13. **G.1:** kết quả của hạt giống được báo riêng cho 2017 và 2018. Khi một mức phạt L2 khác 0 thắng, vẫn phải so nó với mức 0; không tốt hơn rõ ràng thì ghi là lựa chọn thực dụng.
14. **G.3:** với chu kỳ 90 ngày, lùi lịch 30 và 60 ngày cũng chính là đẩy lịch 60 và 30 ngày. Code đẩy lịch muộn hơn; hai lịch được thử là như nhau.
15. **K chỉ đi thêm một bước.** Nếu mức vừa thêm thắng và lại nằm ở cạnh thì ghi "chưa biết xa hơn có tốt hơn không" và dừng, để số phép so không tăng mãi. Hai trường hợp ở điểm 6 và 7 được ghi là đã xét xong.
16. **Nhiều phép so.** Có 36 phép so có thể làm đổi một giá trị: 27 của mô hình cây, 2 của ngày thiếu, 7 của cảnh báo. Quy tắc 95% giữ nguyên, nên vài mức có thể thắng do ngẫu nhiên. Bảng kết quả phải ghi câu này cạnh kết luận, và ghi riêng số phép so dự định, đã tính và không tính được của từng nhóm.
17. **I, năm 2017 là nhìn lại.** Mô hình được chọn trên 2017 và các mức vận hành được chọn trên 2018, nên kết quả của 2017 không phải kết quả hệ thống đã có thể đạt được lúc đó.
18. **Bổ sung cho điểm 7.** Nhóm biến trễ 7, 14, 28 ngày không được mô hình nào chọn với thông số bước 1 đang dùng. Khi thử lại bước 1 bằng thông số đã dò, hồi quy phân vị (mô hình khởi đầu) có chọn nhóm này; trung bình bảy mô hình không tốt hơn rõ ràng (3,7056 so với 3,7032) nên lựa chọn cũ được giữ. Vì vậy phải viết là "không ảnh hưởng với bộ biến đang dùng", không viết là biến trễ dài vô ích.

**24/12/2026, sau lần chạy đầu trên dữ liệu thật, trước khi chạy phép so ở điểm 19.**

19. **K, `min_child_weight` của XGBoost.** Mức đang dùng (5) được giữ nhưng đứng đầu danh sách 5, 10, 20, 40, nên theo phần K phải thử tiếp. Thêm 2 và 1, cùng quy tắc với G.1. Dừng ở 1 vì đây là mức mặc định của thư viện; thử trên dữ liệu tự tạo thì mức 0 và mức 1 cho dự báo giống hệt nhau. Số phép so có thể làm đổi một giá trị tăng từ 36 lên 38. Lúc viết đã thấy: 10, 20 và 40 không tốt hơn 5 rõ ràng.

**24/12/2026, sau kết quả của điểm 1 đến 19, trước khi chạy ba phép so dưới đây.** Đây là ba giá trị cuối cùng còn thiếu căn cứ trong sổ, ngoài các mức PSI sẽ bị bỏ cùng cảnh báo.

20. **Biến trễ 1 ngày.** Mọi mô hình đều có biến này từ đầu và chưa lần nào thử bỏ. Bỏ `dev_lag_1` khỏi cả bảy mô hình, giữ nguyên phần còn lại, chọn trên 2017, xem lại trên 2018, cùng quy tắc chung: bỏ mà tốt hơn rõ ràng thì bỏ; có biến mà không tốt hơn rõ ràng thì ghi là lựa chọn thực dụng.
21. **Cách điền ngày thiếu, hai con số của phép so.** Lặp lại phần H với trung vị của 2, 3, 6 và 8 ngày cùng thứ (đang dùng 4), và với 7, 14, 56 và 90 ngày được chấm (đang dùng 28). Chỉ xem kết luận "giữ số của 7 ngày trước" có đổi không, không chọn mức nào. Với 56 và 90 ngày, số ngày thiếu được xét ít hơn vì cuối năm 2018 không còn đủ ngày để chấm.
22. **`alerts.score_days` = 28** lấy theo cửa sổ giám sát 28 ngày: sau 28 ngày, cửa sổ của cảnh báo chỉ còn những ngày sau khi mở. Lý do này được viết sau khi đã có kết quả của phần I.
