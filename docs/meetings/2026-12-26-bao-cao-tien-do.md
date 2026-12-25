# Báo cáo tiến độ 24/12 – 26/12/2026

Gửi giảng viên hướng dẫn. Tiếp theo [báo cáo 07/12 – 23/12](2026-12-20-bao-cao-tien-do.md).

<!-- Số năm 2018 lấy từ kết quả đã lưu; nguồn ghi trong chú thích cạnh từng phần. TR = /home/ubuntu/thesis-runs.
Chỗ có dạng {{năm | tệp | dòng | cột}} đang chờ lần diễn tập 2018 mới hoặc lần chạy 2019. Điền từ tệp, không gõ theo trí nhớ. -->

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

**Người dùng.** Trang dự báo cho thấy dự báo gần đây sai bao nhiêu túi, và trong 28 ngày qua có bao nhiêu ngày nhu cầu cao hơn mức đã báo. Dưới con số dự báo có một câu kết luận: "Có thể tham khảo", "Cần kiểm tra thêm" hoặc "Chưa có kết luận". Câu này chỉ tóm tắt những gì đã xảy ra. Khi thử trên năm 2017 và 2018, nhóm chưa tìm được dấu hiệu nào báo trước rằng ngày mai sẽ sai nhiều (Mục 2).

**Kỹ sư.** Trên năm 2018, so với một mô hình huấn luyện một lần và được người kiểm tra mỗi tuần:

- **Tốt hơn** ở bốn trong năm loại dữ liệu sai, với điều kiện có người sửa ngay trong tối.
- **Chưa đủ bằng chứng** ở độ chính xác, khoảng dự báo và việc huấn luyện lại.
- **Không khác** khi hệ thống ngừng giữa đêm. Phần cảnh báo và đổi mô hình cũng không tạo ra khác biệt nào trong năm này.
- **Tốn hơn** về thời gian máy.
- **Chưa làm được** việc quay về mô hình trước.

Kết quả này không cho thấy MLOps làm dự báo chính xác hơn (Mục 3).

**Khuyến nghị sau vòng rà soát trên hai năm 2017 và 2018.** Chỉ một phần của MLOps có đủ bằng chứng để khuyên dùng: **kiểm tra số liệu mỗi đêm**. Việc rà soát cũng cho thấy nên chặn các lần huấn luyện lại bất thường, nên hệ thống có thêm một cổng chặn (Mục 3.4).

**Năm 2019.** Quy tắc đã viết trước khi chạy. {{2019 | sổ ghi các lần chạy | trạng thái: đã xong hay chưa, ngày chạy}}. Kết quả ở Mục 5.

**Vì sao phải chạy lại 2019.** Lần chạy trong báo cáo trước dùng mô hình và quy tắc đã được thay. Các con số 2019 của báo cáo đó vẫn đúng với hệ thống cũ, nhưng không mô tả hệ thống hiện tại.

| Phần | Báo cáo trước | Hiện nay | Căn cứ |
|---|---|---|---|
| Mô hình khởi đầu | Ridge, 2 biến | Hồi quy phân vị tuyến tính | Chọn lại sau khi sửa cách tạo biến; biến chọn trên 2017, mô hình chọn trên 2018 |
| Khi có cảnh báo | Từ 6 ngày vượt trong 28 ngày thì huấn luyện lại | Từ 7 ngày vượt thì so bảy mô hình | Phép thử năm 2018 (Mục 4) |
| Chạy song song trước khi thay | 14 ngày, bằng nhau thì thay | 28 ngày, phải tốt hơn mới thay | Phép thử với mô hình cố ý làm hỏng |
| Cho phép kém tối đa 5% | Có | Bỏ | Mô hình mới nay phải tốt hơn |
| Bảy cảnh báo chỉ để xem | Có | Bỏ | Không loại nào được theo sau bởi giai đoạn dự báo kém đi rõ ràng |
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

| Câu hỏi | Hệ thống | Mốc so | Chênh lệch | Kết luận |
|--------|---:|------:|------|-----|
| Mỗi ngày thường lệch bao nhiêu túi? | 12,15 | 13,15 (trung bình 7 ngày) | ít hơn 1,00 túi [0,39; 1,56] | tốt hơn rõ ràng |
| Mức "cao đến" bao được ngày nhu cầu cao đến đâu? (pinball của mức cao) | 3,04 | 3,05 (trung bình 7 ngày + sai số quá khứ) | 0,01 [−0,14; 0,18] | chưa phân biệt được |

Hai mốc khác nhau. "Trung bình 7 ngày" chỉ là một con số. "Trung bình 7 ngày + sai số quá khứ" có thêm mức thấp và mức cao, lấy từ các lần lệch trước đó, nên so được cả khoảng. Nhu cầu vượt mức cao 44 ngày ở cả hai cách. Vì vậy chưa thể nói hệ thống giúp tránh thiếu máu tốt hơn; khóa luận cũng không có số liệu tồn kho.

### 2.5. Giới hạn đã biết

<!-- Tính từ TR/page_periods_first/days.csv: cột ours, avg, above; 28 ngày kết thúc 19/02/2018 và 365 ngày kết thúc cùng ngày -->
- **Trang có thể vẫn ghi "Có thể tham khảo" trong một tháng kém.** Trong 28 ngày đến hết 19/02/2018, dịp Tết Nguyên đán, sai số trung bình là 18,9 túi, so với 11,6 túi khi tính 365 ngày. Chỉ 5 ngày vượt mức cao, chưa đến mức 7, nên trang vẫn không cảnh báo. Người dùng chỉ thấy điều này qua con số sai số. Trung bình 7 ngày khi đó cũng lệch 17,2 túi.
- **Cảnh báo rất hiếm.** Với cấu hình khuyên dùng, trong hai năm chỉ có 8 ngày, đều thuộc năm 2018: 3 ngày trong tháng 4 và 5 ngày cuối tháng 12. Với cấu hình đầy đủ (B và C) là 11 ngày liền, từ 21 đến 31/12/2018. Như vậy là quá ít để biết cảnh báo có ích hay không. <!-- TR/page_periods_S1/days.csv, TR/page_periods_first/days.csv: trên 7 trong 28 ngày trước đó -->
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

<!-- 2018: TR/engineer_table_2018_trial/aspects.md (ghi "bản thử"), từ TR/trial_49_54/whole và TR/faults_2018_v3 (verdicts.csv, script_time.csv). Hàng 4a, 4b theo quy tắc mới, bản thử chưa có. Bảng cuối: tools/engineer_table.py -->

Trong năm 2018, B và C cho cùng một dự báo ở mọi ngày, nên dùng chung một cột. "Lệch" là số dự báo sai hoặc thiếu trong cả năm.

| Khía cạnh | A, 2018 | B và C, 2018 | Kết luận 2018, so với A | B và C, 2019 |
|---|---|---|---|---|
| 1. Độ chính xác (pinball) | 3,906 | 3,918 | **Chưa đủ bằng chứng**: −0,013 [−0,040; 0,014] | {{2019 \| aspects.csv \| hàng 1, B và C \| conclusion, gain, gain_low, gain_high}} |
| 2. Khoảng dự báo (độ phủ, mục tiêu 80%) | 76,7% | 80,3% | **Chưa đủ bằng chứng**: gần 80% hơn 3,0 điểm [−10,4; 10,4] | {{2019 \| aspects.csv \| hàng 2, B và C \| conclusion, gain, gain_low, gain_high}} |
| 3. Dữ liệu sai: thiếu ngày | lệch 46 | lệch 0 | **Tốt hơn** | {{2019 \| aspects.csv \| hàng 3, thiếu ngày, B và C \| conclusion}} |
| 3. Trùng ngày | lệch 34 | lệch 0 | **Tốt hơn** | {{2019 \| aspects.csv \| hàng 3, trùng ngày, B và C \| conclusion}} |
| 3. Số âm | lệch 46 | lệch 0 | **Tốt hơn** | {{2019 \| aspects.csv \| hàng 3, số âm, B và C \| conclusion}} |
| 3. Ghi 0 thay ô trống | lệch 46 | lệch 0 | **Tốt hơn** | {{2019 \| aspects.csv \| hàng 3, ghi 0 thay ô trống, B và C \| conclusion}} |
| 3. Gõ thừa một số 0 | lệch 132, tổng 4.328 túi | lệch 319, tổng 91 túi | **Mỗi chỉ số một hướng** | {{2019 \| aspects.csv \| hàng 3, gõ thừa một số 0, B và C \| conclusion}} |
| 4a. Dữ liệu sai, nếu người của B và C đến thứ Hai mới xử lý | – | – | {{2018 \| aspects.csv \| hàng 4a, năm loại lỗi, B và C \| conclusion}} | {{2019 \| aspects.csv \| hàng 4a, năm loại lỗi, B và C \| conclusion}} |
| 4b. Dữ liệu sai, nếu người của A kiểm tra mỗi tối | – | – | {{2018 \| aspects.csv \| hàng 4b, năm loại lỗi, B và C \| conclusion}} | {{2019 \| aspects.csv \| hàng 4b, năm loại lỗi, B và C \| conclusion}} |
| 5. Hệ thống ngừng giữa đêm | lệch 12 | lệch 12 | **Không khác** | {{2019 \| aspects.csv \| hàng 5, B và C \| conclusion}} |
| 6. Huấn luyện lại (so B với S2) | – | 4 lần trong năm | {{2018 \| aspects.csv \| hàng 6, B \| conclusion, gain, gain_low, gain_high}} | {{2019 \| aspects.csv \| hàng 6, B \| conclusion, gain, gain_low, gain_high}} {{2019 \| aspects.csv \| hàng 6, C \| conclusion}} |
| 7. Cảnh báo và đổi mô hình (so C với B) | – | 1 cảnh báo, 0 lần thay | **Không khác** | B không có phần này. C: {{2019 \| aspects.csv \| hàng 7, C \| conclusion, C}} |
| 8. Công của người: khi dữ liệu đúng / do 60 lỗi | 53 / 118 thao tác | 0 / 177 thao tác | **Mỗi chỉ số một hướng** | {{2019 \| aspects.csv \| hàng 8, B \| conclusion, B}} {{2019 \| aspects.csv \| hàng 8, C \| conclusion, C}} |
| 9. Thời gian máy, giây cả năm | {{2018 \| aspects.csv \| hàng 9 \| A}} | {{2018 \| aspects.csv \| hàng 9 \| B, C}} | **Tốn hơn** | {{2019 \| aspects.csv \| hàng 9, B và C \| conclusion, gain}} |

**Cách đọc các hàng dễ hiểu nhầm**

- **Hàng 1 và 6.** Chưa có bằng chứng rằng vận hành phức tạp hơn giúp dự báo đúng hơn. Khi so riêng từng lần huấn luyện lại năm 2018, bản mới ngày 28/09 còn **kém rõ ràng** bản cũ (pinball −0,026 [−0,052; −0,004]). Hai lần khác chưa phân biệt được, lần cuối chỉ có 5 ngày để so. <!-- TR/trial_49_54/whole/refits.csv -->
- **Hàng 2.** Độ phủ tăng đến từ bước chỉnh khoảng, không đến từ huấn luyện lại: trước khi chỉnh, độ phủ của B là 76,4%, còn của A là 76,7%. Khi chỉ thêm bước chỉnh này vào A, pinball kém đi rõ ràng (−0,026 [−0,046; −0,002]). Khoảng rộng hơn, bao được nhiều ngày hơn, nhưng phải trả giá. <!-- TR/trial_49_54/whole/metrics.csv: raw_coverage_80; interval_adjustment.csv, against A -->
- **Hàng 3.** Lợi thế này phụ thuộc vào một giả định: người của B và C sửa ngay trong tối, còn người của A chỉ xem mỗi tuần. Hàng 4a và 4b kiểm tra lại khi giả định đó đổi.
- **Gõ thừa một số 0.** Hệ thống chặn 11 trong 12 lần. Lần lọt qua là 4 bị gõ thành 40, một số trông vẫn bình thường. B và C đã học từ số sai này, nên dự báo lệch rất nhỏ nhưng kéo dài đến hết năm. A lệch ít ngày hơn nhưng lệch nhiều túi hơn hẳn. <!-- TR/faults_2018_v3/summary.csv, verdicts.csv, cases.csv; docs/giao-thuc-2019-v2.md điểm 32 -->
- **Đổi ngày đưa lỗi vào.** Kết quả chính đưa lỗi vào ngày 15 mỗi tháng. Khi thử lại với ngày 1, 8 và 22 của năm 2018, B và C ít thiệt hại hơn A ở cả năm loại lỗi, kể cả gõ thừa một số 0, và như nhau khi hệ thống ngừng giữa đêm. Ba lần thử này là phụ, không thay kết quả chính. <!-- TR/R2018_home_sec/F1, F8, F22: verdicts.csv -->
- **Hàng 7.** Cảnh báo mở một lần vào tháng 12/2018, nhưng năm kết thúc trước khi chạy song song đủ 28 ngày. Năm 2018 vì vậy **không cho biết** phần này có giá trị hay không.
- **Lỗi do nhóm đưa vào.** Kết quả cho biết hệ thống xử lý được lỗi nào, không cho biết lỗi đó hay xảy ra ngoài thực tế.

### 3.3. Phần nào tạo ra khác biệt?

| Phần được thêm | So | 2018 | 2019 |
|---|---|---|---|
| Kiểm tra số liệu mỗi đêm | S1 với A, năm loại lỗi | {{2018 \| aspects.csv \| hàng 3, S1 \| conclusion}} | {{2019 \| aspects.csv \| hàng 3, S1 \| conclusion}} |
| Chỉnh khoảng mỗi đêm | S2 với S1, hàng 2 | {{2018 \| aspects.csv \| hàng 2, B \| rung_conclusion}} | {{2019 \| aspects.csv \| hàng 2, B \| rung_conclusion}} |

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
- **Cảnh báo chưa được thử thật sự.** Hai năm chỉ có bảy đợt nhu cầu tăng từ 10% trở lên. Với mô hình đang dùng, cảnh báo không mở sau đợt nào trong sáu đợt có đủ ngày để theo dõi. Không được khuyên dùng vì thiếu dữ liệu, không phải vì đã chứng minh là vô ích.

**Cổng chặn lần huấn luyện lại bất thường.** Trước đây, bản huấn luyện lại được dùng ngay. Nay hệ thống cho bản mới và bản cũ cùng dự báo 28 ngày vừa qua. Nếu hai bản lệch nhau trung bình quá 2,6 túi thì giữ bản cũ và báo cho người. Mức 2,6 lấy từ các lần huấn luyện bình thường của năm 2017, rồi thử trên năm 2018:

| Bản huấn luyện lại, năm 2018 | Bị chặn |
|---|---:|
| Bình thường | 2 trên 301 |
| Mô hình bị cố ý làm hỏng | 2.765 trên 3.311 (84%) |
| Mô hình học 28 ngày số liệu bị ghi sai | 484 trên 602 (80%) |

Mô hình hỏng lọt qua chủ yếu là loại lệch nhỏ 2,5% (527 trên 546 bản). Số liệu sai lọt qua chủ yếu là loại ghi thiếu một nửa (113 trên 118 bản). Đây là bằng chứng rằng cổng chặn được lỗi do nhóm tạo ra; nó không cho biết lỗi như vậy hay xảy ra ngoài thực tế. Trong 28 lần huấn luyện lại thật của năm 2018 (bảy mô hình, mỗi mô hình bốn lần), cổng không chặn lần nào, nên không số nào của 2018 thay đổi.

### 3.5. Truy vết

Đây là khả năng của hệ thống, trả lời có hoặc không. <!-- TR/engineer_table_2018_trial/traceability.csv -->

| Câu hỏi | A | B và C (2018) |
|---|---|---|
| Từ một dự báo, có tìm lại được đúng dữ liệu, mã nguồn và mô hình không? | không | có, 365 trên 365 đêm |
| Làm lại đêm đó có ra cùng con số không? | không | có; mới thử một đêm. Bản mới thử hai đêm: {{2018 \| traceability.csv \| làm lại đêm, B và C \| answer, note}} |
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

**So với phương pháp thống kê cổ điển.** Theo gợi ý từ tài liệu, nhóm thêm ARIMA làm mốc thứ hai. Trên năm 2018, trước khi chỉnh khoảng, pinball của mô hình là 3,905, của ARIMA là 3,959; chênh lệch 0,054 [−0,021; 0,122], **chưa phân biệt được**. Vì vậy chưa thể nói học máy tốt hơn phương pháp cổ điển trên dữ liệu này. <!-- TR/trial_49_54/whole/against_references.csv, B, ARIMA, pinball, before adjustment -->

**Rà soát phương pháp trước khi khóa.** Nhóm viết thêm một vòng kiểm tra, chạy một lần: các lựa chọn của năm 2018 có đứng vững trên năm 2017 không, có nên chặn một bản huấn luyện lại kém không, và từng phần của hệ thống có ích gì. Đã biết trước một điểm: mô hình khởi đầu đứng cuối trong bảy mô hình khi chấm trên năm 2017 và đứng đầu trên năm 2018, nên thứ hạng mô hình không ổn định. <!-- docs/giao-thuc-phuong-phap.md, phần I, "Đã biết" --> Kết quả: mô hình khởi đầu, nhịp 90 ngày và mức cảnh báo 7 được giữ, vì trên năm 2017 không lựa chọn nào khác tốt hơn rõ ràng. Điều này không chứng minh chúng là tốt nhất. Thêm một cổng chặn, và chỉ khuyên dùng phần kiểm tra số liệu (Mục 3.4). <!-- reports/thesis_study/method_review/I/result.yaml -->

Nhóm quyết định không nhân nhu cầu lên để tạo ra một đợt tăng giả. Hệ quả là C không có đủ dữ liệu để được khuyên dùng, dù không có nghĩa là C vô ích.

## 5. Kiểm chứng trên năm 2019

### 5.1. Cách làm

1. Mô hình, biến và mọi ngưỡng được chốt từ năm 2016–2018. Không chỉnh gì theo năm 2019.
2. Quy tắc kết luận được viết và khóa trước khi chạy. Mỗi thay đổi có ngày và lý do; đến nay có 62 điểm. <!-- docs/giao-thuc-2019-v2.md -->
3. Diễn tập trọn năm 2018 trước. Trong lần diễn tập đã xong, mỗi đêm được tính theo hai đường riêng và khớp nhau ở cả 365 ngày. <!-- TR/faults_2018_v3/criteria.csv --> Lần diễn tập mới, có thêm S1 và S2: {{2018 | criteria.csv | Cả bảng | hits, of, result}}.
4. Chạy năm 2019 một lần. Có 364 ngày được chấm, vì tệp gốc thiếu ngày 01/03/2019. Chỉ chạy lại khi mã sai so với giao thức hoặc máy hỏng, và phải giữ kết quả cũ.
5. Báo cáo đủ sáu phép so, dù kết quả tốt hay xấu cho MLOps.

**Năm 2019 không phải dữ liệu chưa từng thấy.** Nhóm đã xem năm này trong các lần chạy ngày 06/12 và 23/12/2026. Hai việc giảm bớt vấn đề này nhưng không xóa được nó: không quyết định nào được tính từ số liệu 2019, và quy tắc kết luận được khóa trước.

Phép thử gọi đúng các hàm chạy đêm của hệ thống, nhưng không đi qua Docker, trang web, Prefect hay Grafana. Vì vậy nó không chứng minh toàn bộ hệ thống đã cài đặt chạy ổn định trong một năm.

### 5.2. Kết quả

**Sáu phép so về pinball.** Số dương: cách nêu trước tốt hơn.

| Phép so | 2018 | 2019 |
|---|---|---|
| C với A (chính) | −0,013 [−0,040; 0,014], chưa phân biệt được | {{2019 \| comparisons.csv \| C–A \| gain, gain_low, gain_high, verdict}} |
| B với A (chính) | −0,013 [−0,040; 0,014], chưa phân biệt được | {{2019 \| comparisons.csv \| B–A \| gain, gain_low, gain_high, verdict}} |
| C với B (chính) | không có khác biệt nào xảy ra | {{2019 \| comparisons.csv \| C–B \| gain, gain_low, gain_high, verdict}} |
| S1 với A | {{2018 \| comparisons.csv \| S1–A \| gain, gain_low, gain_high, verdict}} | {{2019 \| comparisons.csv \| S1–A \| gain, gain_low, gain_high, verdict}} |
| S2 với S1 | {{2018 \| comparisons.csv \| S2–S1 \| gain, gain_low, gain_high, verdict}} | {{2019 \| comparisons.csv \| S2–S1 \| gain, gain_low, gain_high, verdict}} |
| B với S2 | {{2018 \| comparisons.csv \| B–S2 \| gain, gain_low, gain_high, verdict}} | {{2019 \| comparisons.csv \| B–S2 \| gain, gain_low, gain_high, verdict}} |

<!-- 2018: TR/trial_49_54/whole/comparisons.csv, metrics.csv -->

| Cách | Pinball 2018 | Sai số TB 2018 (túi) | Độ phủ 2018 | Pinball 2019 | Sai số TB 2019 (túi) | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| A | 3,906 | 12,14 | 76,7% | {{2019 \| metrics.csv \| A \| pinball}} | {{2019 \| metrics.csv \| A \| mae}} | {{2019 \| metrics.csv \| A \| coverage_80}} |
| B | 3,918 | 12,15 | 80,3% | {{2019 \| metrics.csv \| B \| pinball}} | {{2019 \| metrics.csv \| B \| mae}} | {{2019 \| metrics.csv \| B \| coverage_80}} |
| C | 3,918 | 12,15 | 80,3% | {{2019 \| metrics.csv \| C \| pinball}} | {{2019 \| metrics.csv \| C \| mae}} | {{2019 \| metrics.csv \| C \| coverage_80}} |
| Trung bình 7 ngày + sai số quá khứ | 4,216 | 13,17 | 79,7% | {{2019 \| metrics.csv \| average of 7 days plus past errors \| pinball}} | {{2019 \| metrics.csv \| average of 7 days plus past errors \| mae}} | {{2019 \| metrics.csv \| average of 7 days plus past errors \| coverage_80}} |

Quy tắc khuyến nghị đã viết trước. Với kết quả 2018, nó cho: giữ dự báo của A, vì không có lý do về độ chính xác để dùng B hay C. <!-- TR/trial_49_54/whole/recommendation.csv --> Với năm 2019: {{2019 | recommendation.csv | dòng duy nhất | condition, recommendation}}.

**Cho người dùng, năm 2019**

- Sai số so với trung bình 7 ngày: {{2019 | hospital.csv | B | mae, reference_mae, mae_gain, mae_gain_low, mae_gain_high, mae_verdict}}.
- Mức cao so với trung bình 7 ngày + sai số quá khứ: {{2019 | hospital.csv | B | upper_pinball, reference_upper_pinball, upper_gain, upper_gain_low, upper_gain_high, upper_verdict}}.
- So với ARIMA: {{2019 | against_references.csv | B, ARIMA, pinball, before adjustment | value, reference_value, gain, gain_low, gain_high, verdict}}.
- Sai số của những ngày trang ghi "Cần kiểm tra thêm" và "Có thể tham khảo": {{2019 | chưa có công cụ tạo bảng này | hai loại ngày | số ngày, sai số trung bình}}.

**Khi đưa lỗi vào, năm 2019:** xem hàng 3 đến 5 ở Mục 3.2. Số tiêu chí đạt: {{2019 | criteria.csv | Cả bảng | hits, of, result}}.

## 6. Hạn chế

1. **Một bệnh viện, một chuỗi số liệu.** Chưa có căn cứ để áp dụng cho bệnh viện của đề tài.
2. **Năm 2019 đã được xem trước.** Năm 2018 vừa dùng để chọn vừa dùng để báo cáo, nên điểm 2018 có thể đẹp hơn thực tế.
3. **Ít giai đoạn độc lập.** Chỉ có một đợt cảnh báo trong năm 2018 và ba giai đoạn đủ dài để so bản cũ với bản mới. Khi so nhiều lần, một vài kết quả có thể do ngẫu nhiên.
4. **Thứ hạng mô hình không ổn định** giữa hai năm 2017 và 2018.
5. **Ngày lễ là lúc dự báo kém nhất.** Trong 17 ngày lễ của năm 2018, sai số trung bình của bảy mô hình là 16,7 đến 19,7 túi, so với 12,2 đến 12,5 túi khi tính cả năm. ARIMA và trung bình 7 ngày + sai số quá khứ cũng vậy (19,6 và 20,0 túi). 17 ngày là quá ít để xếp hạng các mô hình. <!-- Tính từ TR/trial_49_54/whole/forecasts/*.csv (cột 0.5, y_true, 365 ngày năm 2018) và configs/holidays_cn.yaml -->
6. **Trang có thể không cảnh báo trong một tháng kém** (Mục 2.5).
7. **Con người là giả định.** Lịch kiểm tra và tốc độ sửa lỗi chưa được quan sát ở bệnh viện nào.
8. **Chưa có đánh giá của người dùng.** Mới có nhận xét của một điều dưỡng.
9. **Phần vận hành còn thiếu:** chưa quay về được mô hình trước với B và C; cảnh báo chưa gửi đi; cổng chặn mới chỉ được thử với lỗi do nhóm tạo ra, có thể giữ lại một bản mới đúng khi nhu cầu thật sự đổi nhanh, và trong một phép thử nhỏ đã nhận nhầm bản học số sai.
10. **Hệ thống trình diễn đang cài đặt vẫn chạy quy tắc cũ** về mô hình. Thiết kế mới đã chạy trong công cụ nghiên cứu. Đến ngày 26/12, bản trình diễn chưa chuyển sang thiết kế mới; riêng trang dự báo đã là trang mới.

## 7. Việc tiếp theo và câu hỏi cho giảng viên

### Việc tiếp theo

1. Hoàn tất các lần chạy còn thiếu và điền kết quả vào báo cáo này.
2. Đưa kết quả 2019 vào chương 6 và 7 của khóa luận, và bỏ các số của hệ thống cũ khỏi phần tóm tắt.
3. Chuyển bản trình diễn sang thiết kế mới, rồi chụp lại màn hình.
4. Sửa lệnh quay về mô hình trước cho B và C.
5. Giữ nguyên phương pháp. Từ đây chỉ đổi khi có lỗi làm sai một con số đã báo, có một khẳng định sai, hoặc giảng viên yêu cầu.

### Câu hỏi cho giảng viên

1. Trang dự báo như ở Mục 2 đã trả lời đủ câu hỏi "đáng tin đến đâu" chưa? Có cần thêm đánh giá có bộ câu hỏi với nhân viên bệnh viện không, và tối thiểu bao nhiêu người?
2. Bảng chín khía cạnh ở Mục 3 có thiếu khía cạnh nào không?
3. Nếu MLOps không làm dự báo chính xác hơn mà chỉ có lợi ở việc chặn dữ liệu sai và truy vết, khóa luận trình bày kết luận như vậy có được không?
4. Năm 2019 đã được xem trước và chỉ có một bệnh viện. Mức kết luận nào là phù hợp?
5. Hiện chưa phân biệt được mô hình với ARIMA. Nên nêu đây là một kết quả chính hay chỉ là phần so sánh thêm?
