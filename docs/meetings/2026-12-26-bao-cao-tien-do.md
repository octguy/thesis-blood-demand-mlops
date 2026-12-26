# Báo cáo tiến độ 24/12 – 26/12/2026

Gửi giảng viên hướng dẫn. Tiếp theo [báo cáo 07/12 – 23/12](2026-12-20-bao-cao-tien-do.md).

<!-- TR = /home/ubuntu/thesis-runs. Nguồn ghi trong chú thích cạnh từng phần. Bảng 2018: TR/R2018_paid, R2018_paid_F15, R2018_paid_table.
Bảng 2019: TR/R2019/P, F15, F1, F8, F22, table (chạy một lần, mã 87f8730). Các ô được điền bằng TR/report-fill/fill.py, không gõ tay. -->

Mọi số liệu dùng bộ công khai Zenodo 14651033: nhu cầu tiểu cầu mỗi ngày của một bệnh viện, nhiều khả năng ở Nam Ninh, Trung Quốc. Đơn vị viết là "túi"; tệp gốc chỉ ghi "unit". Đây không phải số liệu của bệnh viện trong đề tài.

**Bốn từ dùng nhiều trong báo cáo**

| Từ | Nghĩa |
|---|----------|
| Sai số trung bình (MAE) | Trung bình mỗi ngày dự báo lệch bao nhiêu túi so với thực tế |
| Pinball | Điểm sai số của cả con số dự báo lẫn mức thấp và mức cao đi kèm. Thấp hơn là tốt hơn |
| Độ phủ | Tỷ lệ ngày có nhu cầu thật nằm giữa mức thấp và mức cao. Mục tiêu là 80% |
| Rõ ràng | Kết quả tốt hơn (hoặc kém hơn), và cả khoảng tin cậy 95% cùng nằm về một phía. Nếu không thì ghi "chưa phân biệt được", tức là chưa đủ bằng chứng, không phải là bằng nhau |

## 1. Tóm tắt

Giảng viên nhận xét hướng làm đúng, nhưng còn thiếu hai phần: cách để người dùng biết dự báo đáng tin đến đâu, và cách để kỹ sư biết MLOps có tốt hơn ở khía cạnh nào không. Hai phần này nay là kết quả chính của khóa luận.

**Người dùng.** Trang dự báo cho thấy dự báo gần đây sai bao nhiêu túi, và trong 28 ngày qua có bao nhiêu ngày nhu cầu cao hơn mức đã báo. Dưới con số dự báo có một câu kết luận: "Có thể tham khảo", "Cần kiểm tra thêm" hoặc "Chưa có kết luận". Câu này chỉ tóm tắt những gì đã xảy ra. Khi thử trên năm 2017 và 2018, nhóm chưa tìm được dấu hiệu nào báo trước rằng ngày mai sẽ sai nhiều (Mục 2). Năm 2019, trong 54 ngày trang cảnh báo, dự báo sai trung bình 24,3 túi, so với 12,6 túi ở những ngày trang ghi "Có thể tham khảo". Như vậy vẫn chưa đủ bằng chứng rằng cảnh báo có ích (Mục 5.2).

**Kỹ sư.** So với một mô hình huấn luyện một lần và được người kiểm tra mỗi tuần, trên hai năm 2018 và 2019:

- **Tốt hơn** khi dữ liệu bị sai, với điều kiện có người sửa ngay trong tối: bốn trong năm loại lỗi năm 2018, cả năm loại năm 2019.
- **Chưa đủ bằng chứng** ở độ chính xác, khoảng dự báo và việc huấn luyện lại, ở cả hai năm.
- **Chưa thấy lợi ích** từ phần cảnh báo và đổi mô hình. Năm 2019 phần này đã đổi mô hình hai lần, nhưng chưa phân biệt được dự báo có tốt hơn hay không.
- **Không khác** khi hệ thống ngừng giữa đêm.
- **Có được có mất** về công của người: bớt việc kiểm tra định kỳ, nhưng thêm thao tác khi có lỗi. Nếu người ta vốn đã kiểm tra số liệu mỗi tối thì lợi thế chặn dữ liệu sai không còn, và năm 2018 còn kém hơn ở lỗi gõ thừa một số 0.
- **Tốn hơn** về thời gian máy, khoảng 5 đến 11 phút cho cả một năm.
- **Chưa làm được** việc quay về mô hình trước.

Kết quả này không cho thấy MLOps làm dự báo chính xác hơn. Lợi ích đo được là chặn số liệu sai trước khi có dự báo (Mục 3).

**Khuyến nghị sau vòng rà soát trên hai năm 2017 và 2018.** Chỉ một phần của MLOps có đủ bằng chứng để khuyên dùng: **kiểm tra số liệu mỗi đêm**. Năm 2019 cho cùng kết quả ở phần này. Việc rà soát cũng cho thấy nên chặn các lần huấn luyện lại bất thường, nên hệ thống có thêm một cổng chặn (Mục 3.4).

**Năm 2019.** Quy tắc được khóa trước, rồi chạy đúng một lần, sáng 26/12/2026. Mô hình sai trung bình 14,4 túi mỗi ngày, ít hơn rõ ràng so với 15,9 túi của cách lấy trung bình 7 ngày. Điểm yếu lộ ra: khoảng dự báo của cấu hình khuyên dùng quá hẹp, chỉ bao được 72,3% số ngày thay vì 80%. Kết quả ở Mục 5.

**Vì sao phải chạy lại 2019.** Lần chạy trong báo cáo trước dùng mô hình và quy tắc đã được thay. Các con số 2019 của báo cáo đó vẫn đúng với hệ thống cũ, nhưng không mô tả hệ thống hiện tại.

| Phần | Báo cáo trước | Hiện nay | Căn cứ |
|---|---|---|---|
| Mô hình khởi đầu | Ridge, 2 biến | Hồi quy phân vị tuyến tính | Chọn lại sau khi sửa cách tạo biến; biến chọn trên 2017, mô hình chọn trên 2018 |
| Khi có cảnh báo | Từ 6 ngày vượt trong 28 ngày thì huấn luyện lại | Từ 7 ngày vượt thì so bảy mô hình | Phép thử năm 2018 (Mục 4) |
| Chạy song song trước khi thay | 14 ngày, bằng nhau thì thay | 28 ngày, phải tốt hơn mới thay | Phép thử với mô hình cố ý làm hỏng |
| Cho phép kém tối đa 5% | Có | Bỏ | Mô hình mới nay phải tốt hơn |
| Bảy cảnh báo chỉ để xem | Có | Bỏ | Sáu loại không được theo sau bởi giai đoạn dự báo kém đi rõ ràng; loại còn lại (PSI 0,25) mở quá ít lần để kết luận |
| Số 0 hoặc số cao khác thường | Vẫn dự báo | Dừng cho đến khi có người xem | Phép thử đưa lỗi vào |

## 2. Người dùng: dự báo ngày mai đáng tin đến đâu?

### 2.1. Trang dự báo hiển thị gì

![Trang dự báo ngày 18/10/2018](../figures/bao-cao-2026-12-26/trang-tham-khao.png)

*Hình 1. Một ngày "Có thể tham khảo". Hình 1 và 2 là trang thật, chạy lại trên số liệu năm 2018 với cấu hình khuyên dùng (S1, Mục 3.4).*

![Trang dự báo ngày 28/12/2018](../figures/bao-cao-2026-12-26/trang-can-kiem-tra.png)

*Hình 2. Một ngày "Cần kiểm tra thêm": 7 trong 28 ngày gần nhất có nhu cầu cao hơn mức đã báo.*

| Trên trang | Vì sao có |
|---|---|
| Dự báo nhu cầu, và "Có thể thấp đến – cao đến" | Một con số đơn lẻ không cho biết nó có thể lệch đến đâu |
| Sai số trung bình 28 ngày gần nhất, tính bằng túi | Người dùng so được ngay với số túi đang quản lý. Không đổi thành điểm hay phần trăm |
| Ba con số nhu cầu gần đây: trung bình 7 ngày qua, trung bình tuần trước, cùng thứ tuần trước | Người dùng tự đối chiếu với kinh nghiệm |
| Dải 28 ô: trong mức, cao hơn, thấp hơn | Cho thấy điều đã xảy ra, thay cho một lời hứa "đúng 80%" |
| Một câu kết luận và lý do | Người bận chỉ cần đọc dòng này |
| So sai số với cách lấy trung bình 7 ngày, tối đa 365 ngày | Cho biết dự báo có hơn một phép tính đơn giản hay không |

Trang chỉ nói về nhu cầu, không nói cần đặt bao nhiêu túi. Trang cũng không khuyên dùng một con số khác.

### 2.2. Quy tắc của câu kết luận

Xét từ trên xuống, dòng đầu tiên đúng là câu được hiện.

| Câu | Khi nào |
|---|---------|
| **Chưa có kết luận** | Chưa có số thật của hôm qua, hoặc chưa có dự báo cho ngày mai |
| **Cần kiểm tra thêm** | Từ 7 trong 28 ngày gần nhất có nhu cầu cao hơn mức đã báo; **hoặc** trong 365 ngày gần nhất, dự báo kém hơn trung bình 7 ngày một cách rõ ràng |
| **Có thể tham khảo** | Còn lại |

"Có thể tham khảo" chỉ có nghĩa là hôm nay không có lý do nào để cảnh báo. Nó không có nghĩa là dự báo sẽ đúng.

### 2.3. Căn cứ của quy tắc

Quy tắc của hai phép so được viết trước khi chạy. Cả hai dùng dự báo từng ngày của năm 2017 và 2018.

<!-- docs/giao-thuc-do-tin-cay.md, phần I (quy tắc: commit f3af5f9); số từng ngày: TR/page_periods_first/days.csv -->

**Phép so 1. Nếu gần đây nhu cầu hay vượt mức đã báo, hôm sau có dễ vượt nữa không?** Chưa thấy.

| Mức thử | Số ngày cảnh báo (số đợt) | Hôm sau vượt: có / không có cảnh báo | Chênh lệch, điểm % |
|---|---:|---:|---|
| 3 trong 7 ngày | 26 (9) | 15,4% / 10,9% | +4,4 [−12,3; 23,7] |
| 7 trong 28 ngày | 11 (1) | 18,2% / 11,0% | +7,2 [−12,2; 22,3] |
| 15 trong 90 ngày | 13 (1) | 0% / 11,3% | −11,3 [−13,9; −9,0] |

Theo quy tắc đã viết, nhóm giữ mức 7 trong 28 ngày của hệ thống. Vì vậy câu cảnh báo chỉ kể điều đã xảy ra.

**Phép so 2. Nếu gần đây dự báo thua trung bình 7 ngày, có nên chuyển sang trung bình 7 ngày không?** Không nên. Sau khi thua trong 7, 28 hoặc 90 ngày, người chuyển sang sẽ sai **nhiều hơn** trung bình 0,96; 0,99 và 2,03 túi mỗi ngày, cả ba đều rõ ràng. Khi xét 365 ngày, năm 2018 không có ngày nào cần khuyên như vậy, nên chưa kiểm được lời khuyên ở mức này. Do đó trang dùng mức 365 ngày để cảnh báo, không để khuyên đổi con số.

**Chạy lại một lần.** Sau khi vòng rà soát khuyên dùng cấu hình đơn giản hơn (Mục 3.4), hai phép so được chạy lại đúng các quy tắc trên với cấu hình đó. Kết luận không đổi: không mức nào báo trước được một ngày vượt mức, và chuyển sang trung bình 7 ngày vẫn sai nhiều hơn (1,20; 1,21 và 1,36 túi mỗi ngày). Riêng mức 7 trong 28 ngày có 8 ngày cảnh báo; không ngày nào trong đó vượt mức, so với 12,2% ở các ngày khác. Vậy câu cảnh báo nói về 28 ngày đã qua, không dự báo ngày mai. <!-- TR/page_periods_S1/output.txt; docs/giao-thuc-do-tin-cay.md, "Kết quả lần chạy lại" -->

**Một thay đổi sau khi thấy số liệu.** Lúc đầu, trang chỉ ghi "Có thể tham khảo" khi 365 ngày qua *tốt hơn rõ ràng*. Ở đầu 4 trong 12 tháng của năm 2018, dự báo sai ít hơn nhưng chưa rõ ràng, nên trang sẽ không kết luận được. Nhóm đổi thành "trừ khi *kém hơn rõ ràng*". Thay đổi này làm trang dễ ghi "Có thể tham khảo" hơn.

### 2.4. Dự báo có hơn một phép tính đơn giản không? (năm 2018)

<!-- TR/trial_49_54/whole/hospital.csv, dòng B: mae, reference_mae, mae_gain*, upper_pinball, reference_upper_pinball, upper_gain*, days_above, reference_days_above; metrics.csv cho mức 44 ngày -->

Bảng này dùng số của cấu hình đầy đủ B (Mục 3.1). Với cấu hình khuyên dùng S1, cả hai kết luận giống hệt: sai số 12,14 túi, pinball của mức cao 3,00, nhu cầu vượt mức cao 51 ngày. <!-- TR/R2018_paid/hospital.csv, dòng S1 -->

| Câu hỏi | Hệ thống | Mốc so | Chênh lệch | Kết luận |
|--------|---:|------:|------|-----|
| Mỗi ngày thường lệch bao nhiêu túi? | 12,15 | 13,15 (trung bình 7 ngày) | ít hơn 1,00 túi [0,39; 1,56] | tốt hơn rõ ràng |
| Mức "cao đến" bao được ngày nhu cầu cao đến đâu? (pinball của mức cao) | 3,04 | 3,05 (trung bình 7 ngày + sai số quá khứ) | 0,01 [−0,14; 0,18] | chưa phân biệt được |

Hai mốc khác nhau. "Trung bình 7 ngày" chỉ là một con số. "Trung bình 7 ngày + sai số quá khứ" có thêm mức thấp và mức cao, lấy từ các lần lệch trước đó, nên so được cả khoảng. Nhu cầu vượt mức cao 44 ngày ở cả B và mốc so. Vì vậy chưa thể nói hệ thống giúp tránh thiếu máu tốt hơn; khóa luận cũng không có số liệu tồn kho.

### 2.5. Giới hạn đã biết

<!-- Tính từ TR/page_periods_first/days.csv: cột ours, avg, above; 28 ngày kết thúc 19/02/2018 và 365 ngày kết thúc cùng ngày -->
- **Trang có thể vẫn ghi "Có thể tham khảo" trong một tháng kém.** Trong 28 ngày đến hết 19/02/2018, dịp Tết Nguyên đán, sai số trung bình là 18,9 túi, so với 11,6 túi khi tính 365 ngày. Chỉ 5 ngày vượt mức cao, chưa đến mức 7, nên trang vẫn không cảnh báo. Người dùng chỉ thấy điều này qua con số sai số. Trung bình 7 ngày khi đó cũng lệch 17,2 túi.
- **Cảnh báo rất hiếm trong hai năm dùng để chọn quy tắc.** Với cấu hình khuyên dùng, năm 2017 và 2018 chỉ có 8 ngày, đều thuộc năm 2018: 3 ngày trong tháng 4 và 5 ngày cuối tháng 12. Với cấu hình đầy đủ (B và C) là 11 ngày liền, từ 21 đến 31/12/2018. Như vậy là quá ít để biết cảnh báo có ích hay không. <!-- TR/page_periods_S1/days.csv, TR/page_periods_first/days.csv: trên 7 trong 28 ngày trước đó -->
- **Năm 2019 trang cảnh báo nhiều hơn hẳn:** 54 ngày trong 6 đợt, với cấu hình khuyên dùng. Kết quả ở Mục 5.2.
- **Nhiều ngày thấp hơn mức đã báo** thì trang không cảnh báo.

**Ý kiến ban đầu.** Một điều dưỡng đã xem trang và cho là đủ tốt. Đây là nhận xét của một người, được kể lại, không theo bộ câu hỏi. Nhóm chưa có đánh giá của người dùng.

## 3. Kỹ sư: MLOps tốt hơn ở khía cạnh nào?

### 3.1. So cái gì với cái gì

| Cách vận hành | Nội dung |
|---|----------|
| **A**, cách làm đơn giản | Huấn luyện một lần. Một người kiểm tra số liệu mỗi thứ Hai. Quy trình này do nhóm mô tả, chưa quan sát ở bệnh viện nào |
| S1 | A, thêm máy kiểm tra số liệu mỗi đêm |
| S2 | S1, thêm chỉnh mức thấp và mức cao mỗi đêm |
| **B** | S2, thêm huấn luyện lại 90 ngày một lần, có cổng chặn (Mục 3.4) |
| **C** | B, thêm cảnh báo; khi cảnh báo mở thì so bảy mô hình, chạy song song 28 ngày rồi tự thay nếu tốt hơn |

A, B và C là phần chính. S1 và S2 được thêm để biết phần nào tạo ra khác biệt. Mỗi khía cạnh nhận một kết luận theo quy tắc cố định. Không có điểm tổng và không có trọng số.

### 3.2. Bảng theo từng khía cạnh

<!-- TR/R2018_paid_table/aspects.md và TR/R2019/table/aspects.md (tools/engineer_table.py --recommended S1) -->

Trong năm 2018, B và C cho cùng một dự báo ở mọi ngày, nên dùng chung một cột. "Lệch" là số dự báo sai hoặc thiếu trong cả năm, sau khi nhóm đưa lỗi vào 12 lần.

| Khía cạnh | A, 2018 | B và C, 2018 | Kết luận 2018, so với A | B và C so với A, 2019 |
|---|---|---|---|---|
| 1. Độ chính xác (pinball) | 3,906 | 3,918 | **Chưa đủ bằng chứng**: −0,013 [−0,040; 0,014] | B: **Chưa đủ bằng chứng**: 0,016 [−0,064; 0,167]; C: **Chưa đủ bằng chứng**: 0,005 [−0,062; 0,132] |
| 2. Khoảng dự báo (độ phủ, mục tiêu 80%) | 76,7% | 80,3% | **Chưa đủ bằng chứng**: gần 80% hơn 3,0 điểm [−10,4; 10,4] | B: **Chưa đủ bằng chứng**: 7,0 [−2,6; 17,4] điểm; C: **Chưa đủ bằng chứng**: 7,4 [−1,8; 18,8] điểm |
| 3. Dữ liệu sai: thiếu ngày | lệch 46 | lệch 0 | **Tốt hơn** | **Tốt hơn** (lệch 0; A lệch 48) |
| 3. Trùng ngày | lệch 34 | lệch 0 | **Tốt hơn** | **Tốt hơn** (lệch 0; A lệch 36) |
| 3. Số âm | lệch 46 | lệch 0 | **Tốt hơn** | **Tốt hơn** (lệch 0; A lệch 48) |
| 3. Ghi 0 thay ô trống | lệch 46 | lệch 0 | **Tốt hơn** | **Tốt hơn** (lệch 0; A lệch 48) |
| 3. Gõ thừa một số 0 | lệch 132, tổng 4.328 túi | lệch 319, tổng 91 túi | **Mỗi chỉ số một hướng** | **Tốt hơn** (lệch 0; A lệch 48, tổng 5.212 túi) |
| 4a. Dữ liệu sai, nếu người của B và C đến thứ Hai mới xử lý | – | – | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi |
| 4b. Dữ liệu sai, nếu người của A kiểm tra mỗi tối | – | – | **Không khác**: thiếu ngày, trùng ngày, số âm, ghi 0 thay ô trống; **Kém hơn**: gõ thừa một số 0 | **Không khác** ở cả 5 loại lỗi |
| 5. Hệ thống ngừng giữa đêm | lệch 12 | lệch 12 | **Không khác** | **Không khác** |
| 6. Huấn luyện lại (so B với S2) | – | 4 lần trong năm | B: **Chưa đủ bằng chứng**: 0,013 [−0,006; 0,028] | **Chưa đủ bằng chứng**: −0,018 [−0,042; 0,008] |
| 7. Cảnh báo và đổi mô hình (so C với B) | – | 1 cảnh báo, 0 lần thay | **Không khác** | **Chưa đủ bằng chứng**: −0,011 [−0,077; 0,046]. 5 cảnh báo, 2 lần thay |
| 8. Công của người: khi dữ liệu đúng / do 60 lỗi | 53 / 118 thao tác | 0 / 177 thao tác | **Mỗi chỉ số một hướng** | **Mỗi chỉ số một hướng**: 2 / 180 thao tác; A: 53 / 120 |
| 9. Thời gian máy, giây cả năm | 33,7 | B: 615,7; C: 647,2 | **Tốn hơn** | **Tốn hơn**. A: 20,4; B: 320,0; C: 347,7 |

**Cách đọc các hàng dễ hiểu nhầm**

- **Hàng 1 và 6.** Chưa có bằng chứng rằng vận hành phức tạp hơn giúp dự báo đúng hơn. Khi so riêng từng lần huấn luyện lại năm 2018, bản mới ngày 28/09 còn **kém rõ ràng** bản cũ (pinball −0,026 [−0,052; −0,004]). Hai lần khác chưa phân biệt được, lần cuối chỉ có 5 ngày để so. Năm 2019, ba lần đủ dài của B đều chưa phân biệt được. <!-- 2019: TR/R2019/P/refits.csv -->  <!-- TR/trial_49_54/whole/refits.csv -->
- **Hàng 2.** Độ phủ tăng đến từ bước chỉnh khoảng, không đến từ huấn luyện lại: trước khi chỉnh, độ phủ của B là 76,4%, còn của A là 76,7%. Khi chỉ thêm bước chỉnh này vào A, pinball kém đi rõ ràng (−0,026 [−0,046; −0,002]). Khoảng rộng hơn, bao được nhiều ngày hơn, nhưng phải trả giá. Năm 2019 thì khác: bước này đưa độ phủ từ 72,3% lên 79,7%, và pinball không kém đi rõ ràng (0,035 [−0,039; 0,177], chưa phân biệt được). Hai năm cho hai kết quả khác nhau. <!-- 2019: TR/R2019/P/metrics.csv, comparisons.csv, S2–S1 --> <!-- TR/trial_49_54/whole/metrics.csv: raw_coverage_80; interval_adjustment.csv, against A -->
- **Hàng 3, 4a và 4b.** Lợi thế ở hàng 3 phụ thuộc vào một giả định: người của B và C sửa ngay trong tối, còn người của A chỉ xem mỗi tuần. Nếu người của B và C đến thứ Hai mới xử lý (4a), hệ thống không đưa ra dự báo sai nhưng để thiếu dự báo: năm 2019 thiếu 48 đêm cho mỗi loại lỗi. Nếu người của A kiểm tra mỗi tối (4b) thì hai bên như nhau, trừ lỗi gõ thừa số 0 năm 2018, khi B và C kém hơn. Lợi ích vì vậy là máy làm thay việc kiểm tra mỗi tối.
- **Gõ thừa một số 0.** Năm 2019 hệ thống chặn cả 12 lần. Năm 2018 hệ thống chặn 11 trong 12 lần. Lần lọt qua là 4 bị gõ thành 40, một số trông vẫn bình thường. B và C đã học từ số sai này, nên dự báo lệch rất nhỏ nhưng kéo dài đến hết năm. A lệch ít ngày hơn nhưng lệch nhiều túi hơn hẳn. <!-- TR/faults_2018_v3/summary.csv, verdicts.csv, cases.csv; docs/giao-thuc-2019-v2.md điểm 32 -->
- **Đổi ngày đưa lỗi vào.** Kết quả chính đưa lỗi vào ngày 15 mỗi tháng. Khi thử lại với ngày 1, 8 và 22 của năm 2018, B và C ít thiệt hại hơn A ở cả năm loại lỗi, kể cả gõ thừa một số 0, và như nhau khi hệ thống ngừng giữa đêm. Năm 2019 cũng cho kết quả như vậy ở cả ba ngày thử; riêng ngày 1 chỉ đưa được 11 trên 12 lần cho mỗi loại dữ liệu sai, vì tệp gốc thiếu ngày 01/03/2019. Ba lần thử này là phụ, không thay kết quả chính. <!-- TR/R2018_home_sec/F1, F8, F22: verdicts.csv; TR/R2019/F1, F8, F22: verdicts.csv -->
- **Hàng 7.** Cảnh báo mở một lần vào tháng 12/2018, nhưng năm kết thúc trước khi chạy song song đủ 28 ngày. Năm 2018 vì vậy **không cho biết** phần này có giá trị hay không. Năm 2019 thì có: phần này đã chạy trọn hai lần, nhưng chưa thấy dự báo tốt hơn (Mục 5.2).
- **Hàng 8.** Khi dữ liệu đúng, A cần 53 thao tác mỗi năm, còn B và C gần như không cần. Khi có lỗi, B và C cần nhiều thao tác hơn A. Hai thao tác của B và C năm 2019 (một lần xác nhận, một lần chạy lại) là do ngày 01/03/2019 thật sự bị thiếu trong tệp gốc: hệ thống đã dừng lại và hỏi. Ngoài lần này, hệ thống không dừng nhầm đêm nào. <!-- TR/R2019/F15/false_stops.csv, real_gaps.csv; criteria.csv "Báo nhầm" -->
- **Hàng 9.** Hai năm đo trên hai máy khác nhau, nên chỉ so trong cùng một năm.
- **Lỗi do nhóm đưa vào.** Kết quả cho biết hệ thống xử lý được lỗi nào, không cho biết lỗi đó hay xảy ra ngoài thực tế.

### 3.3. Phần nào tạo ra khác biệt?

| Phần được thêm | So | 2018 | 2019 |
|---|---|---|---|
| Kiểm tra số liệu mỗi đêm | S1 với A, năm loại lỗi | **Tốt hơn** ở cả 5 loại lỗi | **Tốt hơn** ở cả 5 loại lỗi |
| Chỉnh khoảng mỗi đêm | S2 với S1, hàng 2 | **Chưa đủ bằng chứng** | **Chưa đủ bằng chứng** |

Phần huấn luyện lại (B với S2) và phần cảnh báo (C với B) được so bằng pinball ở Mục 5.2.

### 3.4. Phần nào đáng dùng? Vòng rà soát trên 2017 và 2018

<!-- docs/giao-thuc-phuong-phap.md; reports/thesis_study/method_review/ I, II, IIIa, IV: result.yaml, by_defect.csv, rungs.csv, rises.csv -->

Các quy tắc được viết và khóa trước, rồi chạy một lần. Mỗi phần được thêm vào từng bước và phải tự cho thấy lợi ích trên cả hai năm.

| Phần của MLOps | Kết quả gộp hai năm | Khuyên dùng? |
|---|---|---|
| Kiểm tra số liệu mỗi đêm | Ít thiệt hại hơn ở cả năm loại lỗi | **Có** |
| Chỉnh khoảng mỗi đêm | Pinball kém rõ ràng: −0,019 [−0,035; −0,003]. Độ phủ chưa đủ bằng chứng | Không |
| Huấn luyện lại 90 ngày một lần | 0,004 [−0,013; 0,020], chưa phân biệt được | Chưa đủ bằng chứng |
| Cảnh báo và đổi mô hình | Không có khác biệt nào xảy ra | Chưa đủ bằng chứng |

Hai điều cần nói rõ:

- **Lợi ích của việc kiểm tra số liệu phụ thuộc vào con người.** Nếu một người kiểm tra tay mỗi tối, trước khi có dự báo, thì kết quả như nhau. Máy có ích vì nó không quên và không cần ai làm việc đó mỗi tối.
- **Cảnh báo chưa được thử thật sự trong hai năm này.** Hai năm chỉ có bảy đợt nhu cầu tăng từ 10% trở lên. Với mô hình đang dùng, cảnh báo không mở sau đợt nào trong sáu đợt có đủ ngày để theo dõi. Không được khuyên dùng vì thiếu dữ liệu, không phải vì đã chứng minh là vô ích.

**Cổng chặn lần huấn luyện lại bất thường.** Trước đây, bản huấn luyện lại được dùng ngay. Nay hệ thống cho bản mới và bản cũ cùng dự báo 28 ngày vừa qua. Nếu hai bản lệch nhau trung bình quá 2,6 túi thì giữ bản cũ và báo cho người. Mức 2,6 lấy từ các lần huấn luyện bình thường của năm 2017, rồi thử trên năm 2018:

| Bản huấn luyện lại, năm 2018 | Bị chặn |
|---|---:|
| Bình thường | 2 trên 301 |
| Mô hình bị cố ý làm hỏng | 2.765 trên 3.311 (84%) |
| Mô hình học 28 ngày số liệu bị ghi sai | 484 trên 602 (80%) |

Mô hình hỏng lọt qua chủ yếu là loại lệch nhỏ 2,5% (527 trên 546 bản). Số liệu sai lọt qua chủ yếu là loại ghi thiếu một nửa (113 trên 118 bản). Đây là bằng chứng rằng cổng chặn được lỗi do nhóm tạo ra; nó không cho biết lỗi như vậy hay xảy ra ngoài thực tế. Trong 28 lần huấn luyện lại thật của năm 2018 (bảy mô hình, mỗi mô hình bốn lần), cổng không chặn lần nào, nên không số nào của 2018 thay đổi.

### 3.5. Truy vết

Đây là khả năng của hệ thống, trả lời có hoặc không. <!-- TR/R2018_paid_table/traceability.csv, TR/R2019/table/traceability.csv -->

| Câu hỏi | A | B và C, năm 2018 và 2019 |
|---|---|---|
| Từ một dự báo, có tìm lại được đúng dữ liệu, mã nguồn và mô hình không? | không | có, 365 trên 365 đêm mỗi năm |
| Làm lại đêm đó có ra cùng con số không? | không | có, lệch 0. Mới thử hai đêm mỗi năm |
| Có quay về mô hình trước được không? | không | **không**. Lệnh hiện có chưa chạy được với B và C |

### 3.6. Kỹ sư xem ở đâu

![MLflow so bảy mô hình](../figures/bao-cao-2026-12-26/mlflow-so-mo-hinh.png)

*Hình 3. So bảy mô hình trên năm 2018: mức giảm pinball so với mốc (trái) và sai số trung bình (phải). Hình 3 và 4 chụp trên một bản sao dùng thử của MLflow; cách sắp xếp này chưa được đưa vào bản đang dùng.*

![MLflow so bản cũ và bản mới](../figures/bao-cao-2026-12-26/mlflow-huan-luyen-lai.png)

*Hình 4. Bốn lần huấn luyện lại của năm 2018. Dưới 0 nghĩa là bản mới kém hơn bản cũ. Lần cuối chỉ có 5 ngày để so.*

![Grafana](../figures/bao-cao-2026-12-26/grafana.png)

*Hình 5. Màn hình giám sát của bản trình diễn. Bản này còn chạy quy tắc cũ, trên lần chạy năm 2019 ngày 23/12, nên các số và cảnh báo trong hình không phải kết quả của báo cáo này.*

MLflow lưu từng lần thử, cùng tham số, dữ liệu và kết quả. Grafana cho xem hệ thống chạy từng đêm. Cảnh báo hiện chỉ có trên màn hình, chưa gửi thông báo cho ai.

## 4. Các con số được chọn dựa trên căn cứ nào?

Mỗi con số trong cấu hình có một dòng trong sổ quyết định: đã so với gì, kết quả ra sao. Bảng dưới xếp theo độ mạnh của căn cứ.

<!-- docs/so-can-cu.md; configs/public/decisions.yaml; reports/thesis_study/2_model_trials.csv, 3_cadence_trials.csv, 4_alert.csv, 4_shadow_defects.csv, 4_calibration.csv, basis/ -->

| Quyết định | Đã so với | Kết quả | Căn cứ mạnh đến đâu |
|------|-----|-------|--------|
| Dùng nhu cầu ngày hôm trước làm biến | Bỏ biến này | Bỏ đi thì pinball tăng 3,6%; cả bảy mô hình đều kém đi | **Rõ** |
| Hỏi lại khi số cao hơn 5 lần mức thường ngày | 1,5; 2; 3 lần | Không báo nhầm ngày nào trong 1.068 ngày; bắt được 1.031 trên 1.068 lần gõ thừa số 0 | **Rõ**, trên dữ liệu này |
| Chạy song song trước khi thay mô hình | Không chạy; 7, 14, 21, 42 ngày | Mô hình hỏng lọt qua giảm từ 60,4% xuống 11,2% với 28 ngày | **Rõ** là nên có. Số 28 thì yếu: 21 ngày gần như ngang (12,0%) |
| Mô hình khởi đầu: hồi quy phân vị tuyến tính | Sáu mô hình khác, trung bình 7 ngày + sai số quá khứ | Pinball thấp nhất: 3,916, so với 4,219 của mốc | **Rõ** so với mốc. **Yếu** so với các mô hình khác: chỉ LightGBM kém rõ ràng, năm mô hình còn lại chưa phân biệt được |
| Chỉnh khoảng bằng 56 ngày gần nhất | Không chỉnh; 28, 84, 112 ngày | Độ phủ từ 76,4% lên 80,3%; pinball từ 3,905 lên 3,918 | **Lựa chọn thực tế**, có đánh đổi |
| Huấn luyện lại 90 ngày một lần | 1, 3, 7, 30 ngày; không huấn luyện lại | Chỉ hơn "không huấn luyện lại" 0,0009 [−0,0160; 0,0135] | **Yếu**. Số 90 chỉ trả lời "nếu huấn luyện lại thì bao lâu một lần" |
| Cảnh báo từ 7 trong 28 ngày | Không cảnh báo; 4, 5, 6, 8 ngày | Giảm pinball 0,042 [0,008; 0,090], trung bình khi lần lượt bắt đầu từ bảy mô hình | **Yếu**. Toàn bộ phần lợi đến từ một sự kiện tháng 4/2018. Với mô hình khởi đầu thật, không có lần thay nào |
| So bảy mô hình trên 28 ngày | 14, 56, 84 ngày | Các mức khác kém hơn 0,052 | **Yếu**, do đúng sự kiện trên |
| Khoảng 80%; mức tin cậy 95%; khối 14 ngày | Các mức khác | Không mức nào tốt hơn rõ ràng | **Quy ước** |

**Ba điều cần nhớ khi đọc bảng**

- Phần lớn giá trị được giữ vì không giá trị nào khác tốt hơn rõ ràng. Điều đó không chứng minh chúng là tốt nhất.
- Có 39 phép so bổ sung, không hiệu chỉnh cho việc so nhiều lần. Một vài kết quả "rõ ràng" có thể do ngẫu nhiên.
- Các bài báo đã đọc hỗ trợ cách làm, nhưng không bài nào đủ để tự nó chọn ra một con số.

**So với phương pháp thống kê cổ điển.** Theo gợi ý từ tài liệu, nhóm thêm ARIMA làm mốc thứ hai. Trên năm 2018, trước khi chỉnh khoảng, pinball của mô hình (cấu hình B) là 3,905, của ARIMA là 3,959; chênh lệch 0,054 [−0,021; 0,122], **chưa phân biệt được**. Vì vậy chưa thể nói học máy tốt hơn phương pháp cổ điển trên dữ liệu này. <!-- TR/trial_49_54/whole/against_references.csv, B, ARIMA, pinball, before adjustment -->

**Rà soát phương pháp trước khi khóa.** Nhóm viết thêm một vòng kiểm tra, chạy một lần: các lựa chọn của năm 2018 có đứng vững trên năm 2017 không, có nên chặn một bản huấn luyện lại kém không, và từng phần của hệ thống có ích gì. Đã biết trước một điểm: mô hình khởi đầu đứng cuối trong bảy mô hình khi chấm trên năm 2017 và đứng đầu trên năm 2018, nên thứ hạng mô hình không ổn định. <!-- docs/giao-thuc-phuong-phap.md, phần I, "Đã biết" --> Kết quả: mô hình khởi đầu, nhịp 90 ngày và mức cảnh báo 7 được giữ, vì trên năm 2017 không lựa chọn nào khác tốt hơn rõ ràng. Điều này không chứng minh chúng là tốt nhất. Thêm một cổng chặn, và chỉ khuyên dùng phần kiểm tra số liệu (Mục 3.4). <!-- reports/thesis_study/method_review/I/result.yaml -->

Nhóm quyết định không nhân nhu cầu lên để tạo ra một đợt tăng giả. Hệ quả là trong hai năm 2017 và 2018, C không có đủ dữ liệu để được khuyên dùng.

## 5. Kiểm chứng trên năm 2019

### 5.1. Cách làm

1. Mô hình, biến và mọi ngưỡng được chốt từ năm 2016–2018. Không chỉnh gì theo năm 2019.
2. Quy tắc kết luận được viết và khóa trước khi chạy. Mỗi thay đổi có ngày và lý do; đến nay có 62 điểm. <!-- docs/giao-thuc-2019-v2.md -->
3. Diễn tập trọn năm 2018 trước. Mỗi đêm được tính theo hai đường riêng và khớp nhau ở cả 365 ngày. Cả 33 tiêu chí có chấm điểm đều đạt. Hai máy khác nhau cho cùng kết quả. <!-- TR/R2018_paid_F15/criteria.csv, TR/R2018_home_F15/criteria.csv -->
4. Chạy năm 2019 một lần, trên một máy, từ 6:18 đến 7:47 sáng 26/12/2026. Mỗi phần chỉ có một lần bắt đầu và không phần nào hỏng. <!-- TR/R2019/bloodcast-study-starts.jsonl --> Có 364 ngày được chấm, vì tệp gốc thiếu ngày 01/03/2019. Chỉ chạy lại khi mã sai so với giao thức hoặc máy hỏng, và phải giữ kết quả cũ.
5. Báo cáo đủ sáu phép so, dù kết quả tốt hay xấu cho MLOps.

**Năm 2019 không phải dữ liệu chưa từng thấy.** Nhóm đã xem năm này trong các lần chạy ngày 06/12 và 23/12/2026. Hai việc giảm bớt vấn đề này nhưng không xóa được nó: không quyết định nào được tính từ số liệu 2019, và quy tắc kết luận được khóa trước.

Phép thử gọi đúng các hàm chạy đêm của hệ thống, nhưng không đi qua Docker, trang web, Prefect hay Grafana. Vì vậy nó không chứng minh toàn bộ hệ thống đã cài đặt chạy ổn định trong một năm.

### 5.2. Kết quả

**Sáu phép so về pinball.** Số dương: cách nêu trước tốt hơn.

| Phép so | 2018 | 2019 |
|---|---|---|
| C với A (chính) | −0,013 [−0,040; 0,014], chưa phân biệt được | 0,005 [−0,062; 0,132], chưa phân biệt được |
| B với A (chính) | −0,013 [−0,040; 0,014], chưa phân biệt được | 0,016 [−0,064; 0,167], chưa phân biệt được |
| C với B (chính) | không có khác biệt nào xảy ra | −0,011 [−0,077; 0,046], chưa phân biệt được |
| S1 với A | không có khác biệt nào xảy ra | không có khác biệt nào xảy ra |
| S2 với S1 | −0,026 [−0,046; −0,002], kém rõ ràng | 0,035 [−0,039; 0,177], chưa phân biệt được |
| B với S2 | 0,013 [−0,006; 0,028], chưa phân biệt được | −0,018 [−0,042; 0,008], chưa phân biệt được |

<!-- 2018: TR/R2018_paid/comparisons.csv, metrics.csv; 2019: TR/R2019/P -->

| Cách | Pinball 2018 | Sai số TB 2018 (túi) | Độ phủ 2018 | Pinball 2019 | Sai số TB 2019 (túi) | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| A | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| B | 3,918 | 12,15 | 80,3% | 4,760 | 14,39 | 80,8% |
| C | 3,918 | 12,15 | 80,3% | 4,772 | 14,37 | 79,7% |
| Trung bình 7 ngày + sai số quá khứ | 4,216 | 13,17 | 79,7% | 5,462 | 15,95 | 72,0% |

Quy tắc khuyến nghị đã viết trước. Với kết quả 2018, nó cho: giữ dự báo của A, vì không có lý do về độ chính xác để dùng B hay C. <!-- TR/trial_49_54/whole/recommendation.csv --> Năm 2019 cho cùng khuyến nghị. <!-- TR/R2019/P/recommendation.csv -->

![So hai năm 2018 và 2019](../figures/bao-cao-2026-12-26/hai-nam.png)

*Hình 6. Pinball giảm bao nhiêu phần trăm, năm 2018 và 2019. Vạch cắt số 0 nghĩa là chưa phân biệt được. "Mô hình" là mô hình của A, không huấn luyện lại. Dấu \*: trung bình 7 ngày + sai số quá khứ.*

<!-- Hình 6: /home/ubuntu/thesis-runs/fig_two_years.py từ comparisons.csv, metrics.csv, against_references.csv của hai năm -->

**Đọc kết quả**

- **Mô hình dự báo có ích, và năm 2019 xác nhận điều đó.** So với trung bình 7 ngày + sai số quá khứ, pinball giảm 7,4% năm 2018 và 12,5% năm 2019, đều rõ ràng.
- **Chưa thấy các phần thêm của MLOps làm dự báo chính xác hơn.** Không phép so nào trong ba phép so chính phân biệt được, ở cả hai năm.
- **Cảnh báo và đổi mô hình đã chạy thật trong năm 2019, nhưng chưa thấy lợi ích.** Hệ thống so các mô hình hai lần và thay mô hình hai lần. Lần đầu, ngày 20/09, mô hình mới tốt hơn 2,0% trong 28 ngày chạy song song. Trong 90 ngày sau khi thay, nó lại kém hơn mô hình cũ 0,7% (pinball 5,809 so với 5,769). Lần hai, ngày 19/12, chỉ còn 13 ngày để theo dõi, quá ít để kết luận. <!-- TR/R2019/P/events.csv (C, promote), after_switches.csv -->
- **Khoảng dự báo của A và của cấu hình khuyên dùng (S1) quá hẹp trong năm 2019.** Độ phủ chỉ 72,3% [67,0; 77,7], thấp hơn mục tiêu 80%. Có 54 trên 364 ngày nhu cầu cao hơn mức cao. Bước chỉnh khoảng đưa độ phủ lên 79,7% [74,2; 83,8] (39 ngày). Khuyến nghị ở Mục 3.4 đã khóa trước nên không đổi theo năm 2019, nhưng đây là lý do mạnh nhất để xem lại bước này khi có thêm dữ liệu. <!-- TR/R2019/P/metrics.csv: A, S1, S2: coverage_80, days_above; engineer.csv: share_inside_low, share_inside_high -->
- **Năm 2019 khó hơn năm 2018.** Nhu cầu dao động mạnh hơn (độ lệch chuẩn 23,9 so với 18,3 túi). Sai số trung bình của A lên 22,7 túi trong tháng 2 và 25,3 túi trong tháng 12, còn các tháng khác từ 8,1 đến 16,7 túi. Cách lấy trung bình 7 ngày + sai số quá khứ cũng kém ở hai tháng đó (28,7 và 26,7 túi). <!-- TR/R2019/P/monthly.csv, daily_scores.csv (y_true) -->

**Cho người dùng, năm 2019** (số của B, như Mục 2.4; với cấu hình khuyên dùng S1, cả ba kết luận giống hệt) <!-- TR/R2019/P/hospital.csv, against_references.csv: dòng B và S1 -->

- Sai số so với trung bình 7 ngày: sai số trung bình 14,39 so với 15,94 túi; chênh lệch 1,55 [0,68; 2,56], tốt hơn rõ ràng.
- Mức cao so với trung bình 7 ngày + sai số quá khứ: pinball mức cao 3,830 so với 4,309; chênh lệch 0,479 [0,144; 0,898], tốt hơn rõ ràng.
- So với ARIMA: pinball 4,793 so với 4,888; chênh lệch 0,095 [−0,038; 0,221], chưa phân biệt được.
- Trang cảnh báo có đúng lúc không? Với cấu hình khuyên dùng (S1):

| Trang ghi | Số ngày (số đợt) | Sai số trung bình (túi) | Số ngày vượt mức cao |
|---|---:|---:|---:|
| Cần kiểm tra thêm | 54 (6) | 24,3 | 8 (14,8%) |
| Có thể tham khảo | 308 | 12,6 | 46 (14,9%) |

<!-- TR/label_2019.csv, dòng S1 (tools/page_label_check.py). Hai ngày "Chưa có kết luận" không có trong bảng. Đợt: 21/01-05/02 (16 ngày), 28/03, 01-06/11, 21/11, 27-28/11, 04-31/12 (28 ngày). Bộ đếm "usable" có 309 ngày, 308 ngày có số thật -->

Trong những ngày trang cảnh báo, dự báo sai gần gấp đôi: nhiều hơn 11,6 túi mỗi ngày [−0,6; 24,0]. Hai đợt cảnh báo dài rơi đúng vào hai giai đoạn khó nhất của năm: 16 ngày đến hết 05/02 (ngay trước Tết và mùng Một) và 28 ngày của tháng 12. Tuy vậy, **chưa đủ bằng chứng** để nói cảnh báo có ích, vì ba lý do. Khoảng tin cậy còn chứa số 0. 44 trên 54 ngày nằm trong hai đợt. Và số ngày cảnh báo nhiều như vậy là do khoảng dự báo của S1 quá hẹp: với S2, cùng con số dự báo nhưng khoảng được chỉnh, trang chỉ cảnh báo 7 ngày, và sai số những ngày đó còn thấp hơn ngày thường (7,7 so với 14,5 túi). <!-- TR/label_2019.csv, dòng S2 --> Cảnh báo cũng không cho biết ngày mai có vượt mức cao hay không: tỷ lệ vượt ở hai loại ngày như nhau. Bảng không tính hai ngày "Chưa có kết luận" (01/01 và 02/03) và ngày 01/03 không có số thật.

**Khi đưa lỗi vào, năm 2019:** xem hàng 3 đến 5 ở Mục 3.2. Cả 33 tiêu chí có chấm điểm đều đạt. Cả ba lần thử phụ với ngày 1, 8 và 22 cũng đạt mọi tiêu chí. <!-- TR/R2019/F15, F1, F8, F22: criteria.csv -->

## 6. Hạn chế

1. **Một bệnh viện, một chuỗi số liệu.** Chưa có căn cứ để áp dụng cho bệnh viện của đề tài.
2. **Năm 2019 đã được xem trước.** Năm 2018 vừa dùng để chọn vừa dùng để báo cáo, nên điểm 2018 có thể đẹp hơn thực tế.
3. **Ít giai đoạn độc lập.** Cảnh báo chỉ dẫn đến một lần so mô hình trong năm 2018 và hai lần trong năm 2019. Mỗi năm chỉ có ba giai đoạn đủ dài để so bản cũ với bản mới. Khi so nhiều lần, một vài kết quả có thể do ngẫu nhiên.
4. **Thứ hạng mô hình không ổn định** giữa hai năm 2017 và 2018.
5. **Ngày lễ là lúc dự báo kém nhất.** Trong 17 ngày lễ của năm 2018, sai số trung bình của bảy mô hình là 16,7 đến 19,7 túi, so với 12,2 đến 12,5 túi khi tính cả năm. ARIMA và trung bình 7 ngày + sai số quá khứ cũng vậy (19,6 và 20,0 túi). 17 ngày là quá ít để xếp hạng các mô hình. <!-- Tính từ TR/trial_49_54/whole/forecasts/*.csv (cột 0.5, y_true, 365 ngày năm 2018) và configs/holidays_cn.yaml -->
6. **Trang có thể không cảnh báo trong một tháng kém** (Mục 2.5).
7. **Con người là giả định.** Lịch kiểm tra và tốc độ sửa lỗi chưa được quan sát ở bệnh viện nào.
8. **Chưa có đánh giá của người dùng.** Mới có nhận xét của một điều dưỡng.
9. **Phần vận hành còn thiếu:** chưa quay về được mô hình trước với B và C; cảnh báo chưa gửi đi; cổng chặn mới chỉ được thử với lỗi do nhóm tạo ra, có thể giữ lại một bản mới đúng khi nhu cầu thật sự đổi nhanh, và trong một phép thử nhỏ đã nhận nhầm bản học số sai.
10. **Hệ thống trình diễn đang cài đặt vẫn chạy quy tắc cũ** về mô hình. Thiết kế mới đã chạy trong công cụ nghiên cứu. Đến ngày 26/12, bản trình diễn chưa chuyển sang thiết kế mới; riêng trang dự báo đã là trang mới.

## 7. Việc tiếp theo và câu hỏi cho giảng viên

### Việc tiếp theo

1. Đưa kết quả 2019 vào chương 6 và 7 của khóa luận, và bỏ các số của hệ thống cũ khỏi phần tóm tắt.
2. Chuyển bản trình diễn sang thiết kế mới, rồi chụp lại màn hình.
3. Sửa lệnh quay về mô hình trước cho B và C.
4. Giữ nguyên phương pháp. Từ đây chỉ đổi khi có lỗi làm sai một con số đã báo, có một khẳng định sai, hoặc giảng viên yêu cầu.

### Câu hỏi cho giảng viên

1. Trang dự báo như ở Mục 2 đã trả lời đủ câu hỏi "đáng tin đến đâu" chưa? Có cần thêm đánh giá có bộ câu hỏi với nhân viên bệnh viện không, và tối thiểu bao nhiêu người?
2. Bảng chín khía cạnh ở Mục 3 có thiếu khía cạnh nào không?
3. Nếu MLOps không làm dự báo chính xác hơn mà chỉ có lợi ở việc chặn dữ liệu sai và truy vết, khóa luận trình bày kết luận như vậy có được không?
4. Năm 2019 đã được xem trước và chỉ có một bệnh viện. Mức kết luận nào là phù hợp?
5. Hiện chưa phân biệt được mô hình với ARIMA. Nên nêu đây là một kết quả chính hay chỉ là phần so sánh thêm?
