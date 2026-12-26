# Báo cáo tiến độ 24/12 – 26/12/2026

Báo cáo này chỉ ghi phần **khác** so với [báo cáo 07/12 – 23/12](2026-12-20-bao-cao-tien-do.md). Dữ liệu vẫn là bộ công khai Zenodo 14651033, không phải số liệu của bệnh viện trong đề tài. Đơn vị nay viết là "túi"; tệp gốc chỉ ghi "unit".

<!-- TR = /home/ubuntu/thesis-runs. Bảng 2018: TR/R2018_paid, R2018_paid_F15, R2018_paid_table.
Bảng 2019: TR/R2019/P, F15, F1, F8, F22, table (chạy một lần, mã 87f8730). -->

| Góp ý của giảng viên | Phần mới | Kết quả |
|---|-----|-----|
| Người dùng chưa có cách đánh giá độ tin cậy của dự báo | Trang dự báo mới, ba phép thử về độ tin cậy (Mục 2.1) | Người dùng xem được dự báo đã sai bao nhiêu. Chưa có dấu hiệu nào báo trước ngày mai sẽ sai nhiều |
| Kỹ sư chưa có cách đánh giá MLOps có tốt hơn không | So năm cách vận hành theo chín khía cạnh (Mục 2.2) | Tốt hơn ở việc chặn dữ liệu sai, nếu có người sửa ngay trong tối. Chưa đủ bằng chứng ở độ chính xác |

**Quy ước.** Pinball thấp hơn là tốt hơn. "Rõ ràng" nghĩa là khoảng tin cậy 95% nằm hẳn về một phía của 0; nếu không thì ghi "chưa phân biệt được" hoặc "chưa đủ bằng chứng". Trong mọi bảng chênh lệch, **số dương nghĩa là phương án nêu trước tốt hơn**, ngược với báo cáo trước.

## 1. Thay đổi về kết luận

**Kết luận chung.** Nhu cầu có thay đổi trong giai đoạn nghiên cứu: trung bình năm 2019 cao hơn năm 2018 khoảng 15%. Dù vậy:

- **Con số dự báo:** Mô hình huấn luyện một lần vẫn tốt hơn `MA7 + ResQ` ở cả tám quý. Chưa thấy huấn luyện lại hay đổi mô hình giúp dự báo chính xác hơn một cách rõ ràng.
- **Khoảng dự báo:** Đây là điểm yếu. Năm 2019, khoảng của mô hình này chỉ bao được 72,3% số ngày; có hiệu chỉnh mỗi đêm thì đạt 79,7%.
- **Lợi ích đo được của MLOps:** Giảm ảnh hưởng của dữ liệu sai, khi có người sửa ngay trong tối.
- **Chưa thử:** Thay đổi nhu cầu đột ngột hơn mức có trong dữ liệu, và lỗi trong mã nguồn của hệ thống.

<!-- Tám quý: pinball trung bình theo quý của A và mốc, từ daily_scores.csv của R2018_paid và R2019/P -->

| Vấn đề | Báo cáo trước | Hiện nay | Vì sao đổi |
|---|-----|-----|----|
| Mô hình khởi đầu | Ridge | Quantile regression | Chọn lại sau khi đổi cách tạo biến (Mục 3.1) |
| Mô hình tuyến tính và mô hình cây | Đủ căn cứ để chọn nhóm tuyến tính; cả ba mô hình cây kém `MA7 + ResQ` | Không còn đủ căn cứ: so với mô hình khởi đầu, chỉ LightGBM kém rõ ràng | Sau khi đổi biến và thông số, mô hình cây giảm sai số nhiều nhất (Hình 4) |
| Biến thời tiết | Bỏ, 0/7 mô hình chọn | Dùng lại, 5/7 mô hình chọn, gồm mô hình khởi đầu | Chọn lại với cách tạo biến mới |
| MLOps có ích gì | Mới chỉ xét độ chính xác, chưa chứng minh được lợi ích | Chặn dữ liệu sai trước khi có dự báo; độ chính xác vẫn chưa chứng minh được | Thêm phép thử đưa lỗi vào (Mục 2.2) |
| Cấu hình khuyên dùng | Adaptive 6 | S1: mô hình cố định, kiểm tra số liệu tự động mỗi đêm | Chỉ phần này cho thấy lợi ích trên cả 2017 và 2018 (Mục 2.3) |
| Hiệu chỉnh khoảng | Cải thiện độ phủ, không cải thiện pinball | Pinball kém rõ ràng năm 2018; chưa phân biệt được năm 2019 | Tách riêng để so (S2 với S1) |
| Độ phủ năm 2019 | 78,8%, gần mục tiêu 80% | S1 chỉ đạt 72,3% [67,0; 77,7]; có hiệu chỉnh thì 79,7% (Hình 6) | S1 không hiệu chỉnh khoảng |
| So với phương pháp thống kê cổ điển | Chưa so | Chưa phân biệt được với ARIMA, ở cả hai năm | Thêm ARIMA làm mốc (Mục 2.4) |
| Quay về mô hình trước | Có lệnh `rollback` | Lệnh này **chưa chạy được** với hai cách huấn luyện lại mới (B, C) | Quy trình huấn luyện lại đã đổi |

**Kết luận không đổi:** chưa thấy lợi ích rõ rệt của việc huấn luyện lại; năm 2019 không phải dữ liệu chưa từng xem; dữ liệu chỉ từ một bệnh viện.

Vì mô hình và quy tắc đã đổi, năm 2019 được chạy lại một lần vào ngày 26/12. Các số 2019 của báo cáo trước vẫn đúng với hệ thống cũ.

## 2. Góc nhìn và phép so mới

### 2.1. Độ tin cậy đối với người dùng

![Trang dự báo ngày 28/12/2018](../figures/bao-cao-2026-12-26/trang-can-kiem-tra.png)

*Hình 1. Trang dự báo mới, ngày 28/12/2018, cấu hình S1.*

Trang có thêm: sai số trung bình 28 ngày tính bằng túi, nhu cầu gần đây để đối chiếu, dải 28 ngày trong hoặc ngoài khoảng, và một câu kết luận. Câu "Cần kiểm tra thêm" hiện khi từ 7/28 ngày gần nhất vượt mức cao, hoặc khi 365 ngày gần nhất kém trung bình 7 ngày (`MA7`) một cách rõ ràng. Còn lại là "Có thể tham khảo", chỉ có nghĩa là không có lý do để cảnh báo.

**Bảng 2.1a. Dự báo có hơn một phép tính đơn giản không?**

| Chỉ số (cách B) | 2018 | 2019 |
|---|----|----|
| MAE so với `MA7` | 12,15 và 13,15; ít hơn 1,00 túi [0,39; 1,56], **rõ ràng** | 14,39 và 15,94; ít hơn 1,55 túi [0,68; 2,56], **rõ ràng** |
| Pinball của mức cao so với `MA7 + ResQ` | 3,04 và 3,05; 0,01 [−0,14; 0,18], chưa phân biệt được | 3,830 và 4,309; 0,479 [0,144; 0,898], **rõ ràng** |

<!-- hospital.csv của hai năm, dòng B; S1 cho cùng kết luận -->

**Bảng 2.1b. Vượt mức cao nhiều trong quá khứ có báo trước hôm sau vượt tiếp không?** (2017 và 2018)

| Mức thử | Số ngày cảnh báo (số đợt) | Hôm sau vượt: có / không cảnh báo | Chênh lệch, điểm % |
|---|---:|---:|---|
| 3/7 ngày | 26 (9) | 15,4% / 10,9% | +4,4 [−12,3; 23,7] |
| 7/28 ngày | 11 (1) | 18,2% / 11,0% | +7,2 [−12,2; 22,3] |
| 15/90 ngày | 13 (1) | 0% / 11,3% | −11,3 [−13,9; −9,0] |

<!-- docs/giao-thuc-do-tin-cay.md, phần I; TR/page_periods_first/days.csv -->

![Năm 2019: nhu cầu, dự báo và ngày trang cảnh báo](../figures/bao-cao-2026-12-26/nam-2019.png)

*Hình 2. Năm 2019 với cấu hình S1. Nền vàng là những ngày trang ghi "Cần kiểm tra thêm". Đường sai số tính trên 28 ngày gần nhất có số thật.*

<!-- Hình 2 đến 6: TR/figs_26_12.py; Hình 7: TR/fig_two_years.py -->

**Bảng 2.1c. Câu kết luận trên trang trong năm 2019 (S1):**

| Trang ghi | Số ngày (số đợt) | MAE (túi) | Số ngày vượt mức cao |
|---|---:|---:|---:|
| Cần kiểm tra thêm | 54 (6) | 24,3 | 8 (14,8%) |
| Có thể tham khảo | 308 | 12,6 | 46 (14,9%) |

<!-- TR/label_2019.csv, dòng S1 (tools/page_label_check.py). Không tính 01/01 và 02/03 ("Chưa có kết luận") và 01/03 -->

- **Chưa mức nào báo trước được một ngày vượt mức cao.** Câu kết luận chỉ kể điều đã xảy ra.
- **Chưa đủ bằng chứng rằng cảnh báo có ích.** Ngày có cảnh báo sai nhiều hơn 11,6 túi, nhưng khoảng tin cậy [−0,6; 24,0] còn chứa 0 và 44/54 ngày nằm trong hai đợt. Sai số 28 ngày vẫn cao đến đầu tháng 3, trong khi cảnh báo đã tắt từ 06/02 (Hình 2).
- **Số cảnh báo nhiều là do khoảng của S1 quá hẹp.** Khi có hiệu chỉnh khoảng (S2), trang chỉ cảnh báo 7 ngày, và MAE những ngày đó còn thấp hơn ngày thường (7,7 so với 14,5 túi). <!-- TR/label_2019.csv, dòng S2 -->
- **Trang không khuyên dùng con số khác.** Sau khi dự báo thua `MA7` trong 7, 28 hoặc 90 ngày, người chuyển sang `MA7` sẽ sai nhiều hơn 0,96; 0,99 và 2,03 túi mỗi ngày, đều rõ ràng.
- **Ý kiến ban đầu:** Một điều dưỡng xem trang và cho là đủ tốt. Đây là nhận xét của một người, được kể lại, không phải đánh giá người dùng.

### 2.2. MLOps tốt hơn ở khía cạnh nào

Báo cáo trước so bốn lịch huấn luyện lại. Báo cáo này so năm cách vận hành, mỗi cách thêm một phần:

| Cách | Nội dung |
|---|--------|
| **A** | Huấn luyện một lần, một người kiểm tra số liệu mỗi thứ Hai. Quy trình do nhóm mô tả, chưa quan sát ở bệnh viện nào |
| **S1** | A, thêm kiểm tra số liệu tự động mỗi đêm |
| **S2** | S1, thêm hiệu chỉnh khoảng dự báo mỗi đêm |
| **B** | S2, thêm huấn luyện lại mỗi 90 ngày, có cổng chặn |
| **C** | B, thêm cảnh báo; khi cảnh báo mở thì so bảy mô hình, chạy shadow, tốt hơn thì tự thay |

**Bảng 2.2. Chín khía cạnh, B và C so với A.**

| Khía cạnh | 2018 | 2019 |
|---|----|----|
| 1. Độ chính xác | **Chưa đủ bằng chứng** (Bảng 4b) | **Chưa đủ bằng chứng** (Bảng 4b) |
| 2. Độ phủ gần 80% hơn | **Chưa đủ bằng chứng**: 3,0 điểm [−10,4; 10,4] | **Chưa đủ bằng chứng**: B 7,0 [−2,6; 17,4]; C 7,4 [−1,8; 18,8] điểm |
| 3. Dữ liệu sai: thiếu ngày, trùng ngày, số âm, ghi 0 thay ô trống | **Tốt hơn** ở cả 4 loại lỗi (Hình 3) | **Tốt hơn** ở cả 4 loại lỗi (Hình 3) |
| 3. Dữ liệu sai: gõ thừa một số 0 | **Mỗi chỉ số một hướng**: nhiều dự báo bị lệch hơn A, nhưng tổng số túi lệch ít hơn hẳn | **Tốt hơn** |
| 4a. Dữ liệu sai, người của B và C đến thứ Hai mới xử lý | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi |
| 4b. Dữ liệu sai, người của A kiểm tra mỗi tối | **Không khác** ở 4 loại; **kém hơn** khi gõ thừa một số 0 | **Không khác** ở cả 5 loại lỗi |
| 5. Hệ thống ngừng giữa đêm | **Không khác** | **Không khác** |
| 6. Huấn luyện lại (B với S2) | **Chưa đủ bằng chứng** | **Chưa đủ bằng chứng** |
| 7. Cảnh báo và đổi mô hình (C với B) | **Không khác** (1 cảnh báo, 0 lần đổi) | **Chưa đủ bằng chứng** (5 cảnh báo, 2 lần đổi) |
| 8. Thao tác của người: khi dữ liệu đúng / do 60 lỗi | **Mỗi chỉ số một hướng**: 0 / 177; A 53 / 118 | **Mỗi chỉ số một hướng**: 2 / 180; A 53 / 120 |
| 9. Thời gian máy cả năm | **Tốn hơn**: B 615,7 và C 647,2 giây; A 33,7 | **Tốn hơn**: B 320,0 và C 347,7 giây; A 20,4 |

<!-- TR/R2018_paid_table/aspects.md, TR/R2019/table/aspects.md (tools/engineer_table.py --recommended S1) -->

![Ảnh hưởng của dữ liệu sai đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình 3. Khía cạnh 3: dự báo bị lệch sau 12 lần đưa mỗi loại lỗi vào, một lần mỗi tháng.*

- **Lỗi gõ thừa số 0 năm 2018 lọt qua 1/12 lần** (4 gõ thành 40, trông vẫn bình thường). B và C học từ số này nên lệch rất nhỏ nhưng kéo dài đến hết năm.
- **Lợi ích ở khía cạnh 3 phụ thuộc vào người sửa.** Nếu người của B và C đến thứ Hai mới xử lý, hệ thống không đưa ra dự báo sai nhưng để thiếu dự báo: năm 2019 thiếu 48 đêm cho mỗi loại lỗi. Nếu người của A kiểm tra mỗi tối thì hai bên như nhau, trừ lỗi gõ thừa số 0 năm 2018.
- **Không dừng nhầm đêm nào.** Lần dừng duy nhất ngoài các lỗi đưa vào là ngày 01/03/2019, thật sự thiếu trong tệp gốc.
- **Truy vết:** Cả 365 đêm mỗi năm của B và C đều truy lại được dữ liệu, mã nguồn và mô hình. Làm lại hai đêm mỗi năm ra đúng con số cũ. A không có khả năng này.

### 2.3. Từng phần của MLOps có đáng dùng không

Gộp năm 2017 và 2018, quy tắc viết trước, chạy một lần.

| Phần | Kết quả | Khuyên dùng |
|---|-----|---|
| Kiểm tra số liệu mỗi đêm | Ít thiệt hại hơn ở cả năm loại lỗi | **Có** |
| Hiệu chỉnh khoảng mỗi đêm | Pinball kém rõ ràng: −0,019 [−0,035; −0,003]. Độ phủ chưa đủ bằng chứng | Không |
| Huấn luyện lại mỗi 90 ngày | 0,004 [−0,013; 0,020], chưa phân biệt được | Chưa đủ bằng chứng |
| Cảnh báo và đổi mô hình | Không có khác biệt nào xảy ra | Chưa đủ bằng chứng |

<!-- docs/giao-thuc-phuong-phap.md; reports/thesis_study/method_review/ I, II, IIIa, IV -->

Vì vậy nhóm khuyên dùng S1, tức A thêm kiểm tra số liệu mỗi đêm. Khuyến nghị được khóa trước khi chạy 2019 nên không đổi theo năm 2019. Tuy vậy, độ phủ 72,3% của S1 là lý do mạnh nhất để xem lại bước hiệu chỉnh khoảng khi có thêm dữ liệu.

**Phạm vi của khuyến nghị.** Khuyến nghị này dựa trên dữ liệu của một bệnh viện; bệnh viện khác cần thử lại trên số liệu của mình. B và C chưa được khuyên dùng vì chưa đủ bằng chứng, không phải vì đã chứng minh là vô ích. Theo nhận định của nhóm (chưa được kiểm chứng), nên xem lại:

- **B (huấn luyện lại):** khi nhu cầu đổi mức lâu dài và mô hình cố định ngày càng sai nhiều hơn.
- **C (cảnh báo và đổi mô hình):** khi có đủ đợt nhu cầu thay đổi thật để thử. Hai năm 2017 và 2018 chỉ có bảy đợt tăng từ 10% trở lên, và năm 2019 chỉ có hai lần đổi mô hình (Mục 4).

### 2.4. So với ARIMA

| Raw pinball | Mô hình (B) | ARIMA | Chênh lệch | Kết luận |
|---|---:|---:|---|---|
| 2018 | 3,905 | 3,959 | 0,054 [−0,021; 0,122] | Chưa phân biệt được |
| 2019 | 4,793 | 4,888 | 0,095 [−0,038; 0,221] | Chưa phân biệt được |

<!-- against_references.csv, B, before adjustment -->

## 3. Cải tiến

### 3.1. Đặc trưng và mô hình

| | Báo cáo trước | Hiện nay |
|---|-----|------|
| Cách tính biến nhu cầu | Giá trị gốc | So với mức nền trung bình 90 ngày |
| Biến của mô hình khởi đầu | 2 biến: `roll_sum_7`, `holiday_x_weekday` | 18 biến: nhu cầu hôm trước, trung bình 7 ngày, trễ 2–3 ngày, thứ, thời tiết, ngày lễ, tuần trước và sau lễ |
| Năm dùng để chọn biến | 2018, trùng năm báo cáo kết quả | 2017, tách khỏi năm báo cáo kết quả |

<!-- reports/thesis_study/1_selected_predictors.yaml -->

![Bảy mô hình trước và sau](../figures/bao-cao-2026-12-26/bay-mo-hinh.png)

*Hình 4. Raw pinball của bảy mô hình năm 2018, trước và sau. Cùng 365 ngày, cùng nhịp huấn luyện lại 30 ngày. Mốc `MA7 + ResQ` là số hiện nay; báo cáo trước là 4,228.*

<!-- Trước: báo cáo 20/12, Phụ lục A. Nay: reports/thesis_study/2_model_trials.csv, step = score -->

- **Cả bảy mô hình đều có sai số thấp hơn, mô hình cây giảm nhiều nhất** (5,7–6,5%). Biến và thông số cùng đổi nên chưa tách được phần của từng thay đổi. Mức giảm này chưa được tính khoảng tin cậy.
- **Nhu cầu hôm trước là biến quan trọng:** bỏ đi thì pinball tăng 3,6% và cả bảy mô hình đều kém đi.
- **Thời tiết giúp ít:** trên 2017, thêm nhóm này làm giảm pinball rõ ràng ở mô hình khởi đầu, chưa phân biệt được ở bốn mô hình kia. Đánh đổi: phải thu thập thêm một nguồn dữ liệu.
- **Thứ hạng không ổn định:** Quantile regression đứng cuối trong bảy mô hình khi chấm trên 2017 và đứng đầu trên 2018.

### 3.2. Chức năng của hệ thống

| Chức năng | Báo cáo trước | Hiện nay | Căn cứ và đánh đổi |
|---|---|----|-----|
| Số liệu bất thường | Số 0 và số cao vẫn được dự báo | Dừng thêm khi có số 0, số cao hơn 5 lần mức thường, hoặc ngày thiếu chưa ai xác nhận; chờ người xử lý | Mức 5 lần không báo nhầm ngày nào trong 1.068 ngày, bắt được 1.031/1.068 lần gõ thừa số 0. Đánh đổi: chưa có người xử lý thì không có dự báo |
| Nhập số liệu | Đọc từ tệp | Thêm trang nhập, sửa một ngày hoặc nhiều ngày từ CSV | – |
| Phiên bản dữ liệu | DVC cho bộ dữ liệu lịch sử | Ghi phiên bản mỗi đêm, lưu kèm từng mô hình | Để truy vết |
| Khi có cảnh báo | Từ 6/28 ngày thì huấn luyện lại | Từ 7/28 ngày thì so bảy mô hình | Căn cứ yếu: phần lợi đến từ một sự kiện tháng 4/2018 |
| Shadow | 14 ngày, hòa thì promote | 28 ngày, phải tốt hơn mới promote | Mô hình hỏng lọt qua còn 11,2%, so với 60,4% khi không có shadow. Số 28 thì yếu: 21 ngày gần như ngang (12,0%) |
| Huấn luyện lại theo lịch | Qua quality gate và shadow | Cổng chặn mới: lệch bản cũ quá 2,6 túi thì giữ bản cũ | Chặn 84% mô hình cố ý làm hỏng, 80% bản học số liệu sai, và 2/301 bản bình thường. Mô hình lệch nhỏ 2,5% phần lớn vẫn lọt |
| Quality gate cho phép kém 5% | Có | Bỏ | Mô hình mới nay phải tốt hơn |
| Bảy cảnh báo chỉ để xem | Có | Bỏ | Sáu loại không được theo sau bởi giai đoạn dự báo kém đi rõ ràng; PSI 0,25 mở quá ít lần để kết luận |
| Căn cứ của từng con số | Một số chưa có | Mỗi con số có một dòng trong [sổ quyết định](../so-can-cu.md) | Phần lớn được giữ vì không giá trị nào khác tốt hơn rõ ràng |

![Căn cứ của ba ngưỡng](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Hình 5. Căn cứ của ba con số đang dùng (in đậm), thử trên năm 2018. Thấp hơn là tốt hơn. Trục pinball không bắt đầu từ 0.*

- **Nhịp 90 ngày:** các nhịp gần như ngang nhau. Chỉ hơn "không huấn luyện lại" 0,0009 [−0,0160; 0,0135].
- **Mức cảnh báo 7/28:** tốt hơn không cảnh báo 0,042 [0,008; 0,090], nhưng các mức bên cạnh không cho kết quả tương tự, nên căn cứ yếu.
- **Shadow 28 ngày:** có shadow thì tốt hơn hẳn. Từ 21 ngày trở lên, kéo dài thêm chỉ giảm ít.

Trang dự báo mới đã mở công khai. Các phần còn lại mới chạy trong công cụ nghiên cứu; bản trình diễn (Grafana, MLflow Production) vẫn theo quy tắc cũ.

## 4. Kết quả chạy lại

Năm 2019 chạy một lần theo giao thức khóa trước, không phần nào hỏng. Diễn tập 2018 trên hai máy cho cùng kết quả. Cả 33/33 tiêu chí có chấm điểm của phép thử đưa lỗi đều đạt ở cả hai năm.

**Bảng 4a. Chất lượng dự báo:**

| Năm | Cách | Served pinball ↓ | MAE ↓ | Độ phủ 80% | Số ngày vượt Q90 |
|---|-----|---:|---:|---:|---:|
| 2018 | Báo cáo trước (Adaptive 6) | 3,976 | 12,36 | 80,0% | 42 (11,5%) |
| | A, S1 | 3,906 | 12,14 | 76,7% | 51 (14,0%) |
| | S2 | 3,932 | 12,14 | 79,7% | 45 (12,3%) |
| | B, C | 3,918 | 12,15 | 80,3% | 44 (12,1%) |
| | `MA7 + ResQ` | 4,216 | 13,17 | 79,7% | 44 (12,1%) |
| 2019 | Báo cáo trước (Adaptive 6) | 5,057 | 15,32 | 78,8% | 42 (11,5%) |
| | A, S1 | 4,777 | 14,35 | 72,3% | 54 (14,8%) |
| | S2 | 4,742 | 14,35 | 79,7% | 39 (10,7%) |
| | B | 4,760 | 14,39 | 80,8% | 39 (10,7%) |
| | C | 4,772 | 14,37 | 79,7% | 39 (10,7%) |
| | `MA7 + ResQ` | 5,462 | 15,95 | 72,0% | 53 (14,6%) |

<!-- TR/R2018_paid/metrics.csv, TR/R2019/P/metrics.csv; báo cáo 20/12, Bảng 3.3a, 3.4 (MAE 2018), 3.5 -->

Dòng "Báo cáo trước" chỉ để tham khảo: chưa tính khoảng tin cậy cho chênh lệch với hệ thống mới, và cả hai năm đều đã được xem trước.

![Độ phủ của khoảng dự báo](../figures/bao-cao-2026-12-26/do-phu.png)

*Hình 6. Độ phủ của khoảng 80%, năm 2018 và 2019. A và S1 cho cùng dự báo khi dữ liệu đúng; chỉ S1 là cấu hình khuyên dùng.*

**Bảng 4b. Sáu phép so served pinball đã định trước:**

| Cặp so sánh | 2018 | 2019 |
|---|---|---|
| C với A *(chính)* | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| B với A *(chính)* | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| C với B *(chính)* | dự báo giống hệt | −0,011 [−0,077; 0,046] |
| S1 với A | dự báo giống hệt | dự báo giống hệt |
| S2 với S1 | −0,026 [−0,046; −0,002], **kém rõ ràng** | 0,035 [−0,039; 0,177] |
| B với S2 | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

<!-- comparisons.csv của hai năm -->

![So hai năm 2018 và 2019](../figures/bao-cao-2026-12-26/hai-nam.png)

*Hình 7. Pinball giảm bao nhiêu phần trăm, năm 2018 và 2019. Vạch cắt số 0 nghĩa là chưa phân biệt được. "Mô hình" là mô hình của A. Dấu \*: `MA7 + ResQ`.*

- **Mô hình tốt hơn `MA7 + ResQ` ở cả hai năm:** pinball giảm 7,4% năm 2018 và 12,5% năm 2019, đều rõ ràng, dù không huấn luyện lại. Theo từng quý, mức giảm là 4,1; 9,9; 6,4 và 9,0% năm 2018, và 16,9; 11,3; 7,8 và 11,1% năm 2019, trong khi nhu cầu trung bình tăng từ 72,1 lên 82,6 túi mỗi ngày.
- **Đổi mô hình tự động chưa thấy lợi ích.** Năm 2019, C đổi hai lần. Lần đầu (20/09, sang Lasso) tốt hơn 2,0% trong shadow nhưng kém 0,7% trong 90 ngày sau đó. Lần hai (19/12, sang Ridge) chỉ có 13 ngày để theo dõi.
- **Huấn luyện lại chưa thấy lợi ích.** Trong sáu lần đủ 90 ngày của B ở hai năm, một lần (28/09/2018) kém bản cũ rõ ràng, năm lần chưa phân biệt được.

## 5. Hạn chế mới phát hiện

1. **Khoảng dự báo của cấu hình khuyên dùng quá hẹp** trong năm 2019 (Mục 1).
2. **`rollback` chưa chạy được với B và C.**
3. **Lỗi và lịch làm việc của người là giả định.** Lỗi do nhóm đưa vào, không cho biết lỗi đó hay xảy ra ngoài thực tế. Chưa thử lỗi trong mã nguồn.
4. **Chưa thử thay đổi nhu cầu mạnh hơn mức có thật.** Nhóm không tạo đợt tăng giả.
5. **Ngày lễ là lúc dự báo kém nhất.** Trong 17 ngày lễ của năm 2018, MAE của bảy mô hình là 16,7–19,7 túi, so với 12,2–12,5 túi cả năm.
6. **So nhiều lần.** Có 39 phép so bổ sung, không hiệu chỉnh cho việc so nhiều lần. Một vài kết quả "rõ ràng" có thể do ngẫu nhiên.
7. **Bộ kiểm thử đầy đủ chưa chạy lại** trên commit cuối.

## 6. Vấn đề cần trao đổi và kế hoạch

**Cần trao đổi với giảng viên**

1. Các thông tin trên trang dự báo đã đủ để người dùng đánh giá độ tin cậy chưa? Có cần đánh giá có bộ câu hỏi với nhân viên bệnh viện không, tối thiểu bao nhiêu người?
2. Chín khía cạnh ở Bảng 2.2 có thiếu khía cạnh nào không?
3. Lợi ích đo được của MLOps là chặn dữ liệu sai và truy vết, chưa phải độ chính xác. Khóa luận kết luận như vậy có được không?
4. Chưa phân biệt được mô hình với ARIMA. Nên trình bày là kết quả chính hay phần so sánh thêm?

**Kế hoạch**

1. Đưa kết quả mới vào chương 6 và 7 của khóa luận, slide và kịch bản.
2. Chuyển bản trình diễn sang mô hình và quy tắc mới.
3. Sửa `rollback` cho B và C, rồi chạy lại toàn bộ bộ kiểm thử trên commit cuối.
