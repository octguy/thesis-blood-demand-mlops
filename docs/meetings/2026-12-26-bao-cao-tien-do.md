# Báo cáo tiến độ 24/12 – 26/12/2026

Tiếp theo [báo cáo 07/12 – 23/12](2026-12-20-bao-cao-tien-do.md). Mọi số liệu dùng bộ công khai Zenodo 14651033 (nhu cầu tiểu cầu mỗi ngày của một bệnh viện, nhiều khả năng ở Nam Ninh, Trung Quốc), không phải số liệu của bệnh viện trong đề tài. Đơn vị viết là "túi"; tệp gốc chỉ ghi "unit".

<!-- TR = /home/ubuntu/thesis-runs. Bảng 2018: TR/R2018_paid, R2018_paid_F15, R2018_paid_table.
Bảng 2019: TR/R2019/P, F15, F1, F8, F22, table (chạy một lần, mã 87f8730). -->

| Góp ý của giảng viên | Việc đã làm | Kết quả |
|---|-----|-----|
| Người dùng chưa có cách đánh giá độ tin cậy của dự báo | Thiết kế lại trang dự báo: sai số gần đây, mức thấp và mức cao, câu kết luận (Mục 2.4) | Người dùng xem được dự báo đã sai bao nhiêu. Chưa có dấu hiệu nào báo trước được ngày mai sẽ sai nhiều (Mục 3.5) |
| Kỹ sư chưa có cách đánh giá MLOps có tốt hơn không | So năm cách vận hành theo chín khía cạnh, trên năm 2018 và 2019 (Mục 3.3, 3.4) | Tốt hơn ở việc chặn dữ liệu sai, nếu có người sửa ngay trong tối. Chưa đủ bằng chứng ở độ chính xác |

## Minh họa

| Trong giao diện | Nội dung cần xem |
|---|-------|
| **Trang dự báo (Streamlit)** | Thiết kế mới, đã mở công khai (Hình 1, 2). |
| **MLflow nghiên cứu** | So bảy mô hình và so bản cũ với bản mới (Hình 3, 5). Cách sắp xếp mới chỉ có trên bản sao dùng thử, chưa đưa vào bản đang dùng. |
| **Grafana** | Vẫn là lần chạy 2019 ngày 23/12 theo quy tắc cũ (Phụ lục C). Các số và cảnh báo trên đó không phải kết quả của báo cáo này. |

Bản trình diễn chưa chuyển sang mô hình và quy tắc mới. Các kết quả dưới đây lấy từ công cụ nghiên cứu, gọi đúng các hàm chạy đêm của hệ thống.

## 1. Tiến độ thực hiện

### 1.1. Dữ liệu và quản lý phiên bản

- **Lưu phiên bản dữ liệu từng đêm (24/12):** Hệ thống nhận dữ liệu tăng dần theo ngày và ghi phiên bản DVC cho mỗi đêm. Mỗi mô hình đăng ký lưu kèm phiên bản dữ liệu đã dùng.
- **Nhập và sửa số liệu bằng tay (24/12):** Có trang nhập một ngày, sửa một ngày và nhập nhiều ngày từ tệp CSV.
- **Dừng khi số liệu bất thường (24–25/12):** Đêm dừng khi thiếu ngày, có dòng của ngày sau, số âm, số 0 hoặc số cao hơn 5 lần mức thường ngày. Hệ thống chỉ chạy tiếp khi có người sửa hoặc xác nhận.

### 1.2. Phân tích và lựa chọn mô hình

- **Làm lại nghiên cứu chọn mô hình (24/12):** Sửa cách tạo biến: biến nhu cầu nay tính theo mức nền trung bình 90 ngày. Biến và thông số của bảy mô hình được chọn trên năm 2017, mô hình được chọn trên năm 2018.
- **Đổi mô hình khởi đầu (24/12):** Từ `Ridge + ResQ` sang `Quantile regression` (Mục 3.2).
- **Dùng lại biến thời tiết (24/12):** Báo cáo trước ghi đã bỏ thời tiết vì 0/7 mô hình chọn. Với cách tạo biến mới, năm trong bảy mô hình chọn nhóm này, gồm cả mô hình khởi đầu.
- **Chọn lại nhịp huấn luyện và các ngưỡng (24–25/12):** Quy tắc chọn được commit trước khi chạy. Mỗi con số trong cấu hình có một dòng trong [sổ quyết định](../so-can-cu.md): đã so với gì, kết quả ra sao.
- **Thêm ARIMA và chỉ số cho người dùng (25/12):** ARIMA là mốc so thứ hai, theo gợi ý từ tài liệu. Các chỉ số cho người dùng tính bằng túi.
- **Rà soát phương pháp trên 2017 và 2018 (25–26/12):** Kiểm tra lựa chọn của năm 2018 có đứng vững trên 2017 không, và từng phần của MLOps có ích gì (Mục 3.4).

### 1.3. Hoàn thiện hệ thống MLOps và bằng chứng

- **Năm cách vận hành trong vòng chạy đêm (24–25/12):** A, S1, S2, B và C (Mục 2.2). Mỗi đêm được tính theo hai đường riêng và phải khớp nhau.
- **Phép thử đưa lỗi vào (25/12):** Năm loại dữ liệu sai và một loại hệ thống ngừng giữa đêm, mỗi loại 12 lần một năm.
- **Cổng chặn lần huấn luyện lại bất thường (26/12):** Bản mới lệch quá xa bản cũ thì giữ bản cũ và báo cho người (Mục 3.4).
- **Bảng chín khía cạnh (25–26/12):** Mỗi khía cạnh nhận một kết luận theo quy tắc cố định, không có điểm tổng và không có trọng số.
- **Thiết kế lại trang dự báo (25/12):** Một điều dưỡng đã xem và cho là đủ tốt. Đây là nhận xét của một người, được kể lại, không phải đánh giá người dùng.
- **Khóa giao thức, diễn tập 2018 và chạy 2019 (26/12):** [Giao thức](../giao-thuc-2019-v2.md) có 62 điểm thay đổi, mỗi điểm có ngày và lý do.

| | Diễn tập 2018 | Lần chạy 2019 |
|---|---|---|
| Số ngày được chấm | 365 | 364 (tệp gốc thiếu ngày 01/03) |
| Hai đường tính độc lập | Khớp cả năm | Khớp cả năm |
| Tiêu chí có chấm điểm của phép thử đưa lỗi | Đạt 33/33 | Đạt 33/33 |
| Truy từ dự báo về dữ liệu, mã nguồn và mô hình (B và C) | 365/365 đêm | 365/365 đêm |
| Làm lại một đêm ra cùng con số | Khớp, thử 2 đêm | Khớp, thử 2 đêm |

<!-- TR/R2018_paid_F15/criteria.csv, R2018_home_F15/criteria.csv; TR/R2019/F15/criteria.csv; */P/differences.csv; */table/traceability.csv -->

Diễn tập 2018 chạy trên hai máy khác nhau và cho cùng kết quả. Lần chạy 2019 diễn ra một lần, từ 6:18 đến 7:47 ngày 26/12, mỗi phần một lần bắt đầu, không phần nào hỏng. Bộ kiểm thử đầy đủ chưa chạy lại trên commit cuối. <!-- TR/R2019/bloodcast-study-starts.jsonl -->

## 2. Thiết kế và quy trình vận hành

### 2.1. Thay đổi so với báo cáo trước

| Phần | Báo cáo trước | Hiện nay | Căn cứ |
|---|---|---|----|
| Mô hình khởi đầu | Ridge, 2 biến | Quantile regression, 18 biến | Mục 3.2 |
| Khi có cảnh báo | Từ 6/28 ngày vượt Q90 thì huấn luyện lại | Từ 7/28 ngày thì so bảy mô hình | Phép thử năm 2018 |
| Shadow | 14 ngày, hòa thì promote | 28 ngày, phải tốt hơn mới promote | Phép thử với mô hình cố ý làm hỏng |
| Quality gate cho phép kém 5% | Có | Bỏ | Mô hình mới nay phải tốt hơn |
| Cổng chặn khi huấn luyện lại định kỳ | Không | Có | Mục 3.4 |
| Bảy cảnh báo chỉ để xem | Có | Bỏ | Sáu loại không được theo sau bởi giai đoạn dự báo kém đi rõ ràng; PSI 0,25 mở quá ít lần để kết luận |
| Số 0 hoặc số cao bất thường | Vẫn dự báo | Dừng đến khi có người xem | Phép thử đưa lỗi vào |

Vì mô hình và quy tắc đã đổi, năm 2019 phải chạy lại. Các số 2019 của báo cáo trước vẫn đúng với hệ thống cũ, nhưng không mô tả hệ thống hiện tại.

### 2.2. Các cách vận hành được so sánh

| Cách | Nội dung |
|---|--------|
| **A** | Huấn luyện một lần. Một người kiểm tra số liệu mỗi thứ Hai. Quy trình này do nhóm mô tả, chưa quan sát ở bệnh viện nào |
| **S1** | A, thêm kiểm tra số liệu tự động mỗi đêm. **Đây là cấu hình khuyên dùng** (Mục 3.4) |
| **S2** | S1, thêm hiệu chỉnh khoảng dự báo mỗi đêm (cửa sổ 56 ngày) |
| **B** | S2, thêm huấn luyện lại mỗi 90 ngày, có cổng chặn |
| **C** | B, thêm cảnh báo 7/28; khi cảnh báo mở thì so bảy mô hình, chạy shadow 28 ngày, tốt hơn thì tự thay |

### 2.3. Quy trình hằng đêm

1. Nhận số liệu của ngày hôm trước và kiểm tra. Bất thường thì dừng, chờ người.
2. Chấm dự báo của ngày hôm trước, cập nhật khoảng dự báo (từ S2).
3. Đến lịch 90 ngày thì huấn luyện lại, so với bản cũ trên 28 ngày vừa qua, lệch quá 2,6 túi thì giữ bản cũ (B, C).
4. Xét cảnh báo và shadow (C).
5. Tạo dự báo cho ngày tiếp theo.

### 2.4. Trang dự báo

![Trang dự báo ngày 18/10/2018](../figures/bao-cao-2026-12-26/trang-tham-khao.png)

*Hình 1. Trang dự báo ngày 18/10/2018, kết luận "Có thể tham khảo". Hình 1 và 2 chạy trên số liệu năm 2018 với cấu hình S1.*

![Trang dự báo ngày 28/12/2018](../figures/bao-cao-2026-12-26/trang-can-kiem-tra.png)

*Hình 2. Trang dự báo ngày 28/12/2018, kết luận "Cần kiểm tra thêm": 7 trong 28 ngày gần nhất có nhu cầu cao hơn mức đã báo.*

Trang hiển thị dự báo kèm mức thấp và mức cao, sai số trung bình 28 ngày, nhu cầu gần đây (trung bình 7 ngày qua, trung bình tuần trước, cùng thứ tuần trước), dải 28 ngày trong hoặc ngoài khoảng, và so sánh với trung bình 7 ngày. Câu kết luận xét từ trên xuống, lấy dòng đầu tiên đúng:

| Câu kết luận | Điều kiện |
|---|-------|
| **Chưa có kết luận** | Chưa có số thật của hôm qua, hoặc chưa có dự báo cho ngày mai |
| **Cần kiểm tra thêm** | Từ 7/28 ngày gần nhất có nhu cầu vượt mức cao; hoặc trong 365 ngày gần nhất, dự báo kém trung bình 7 ngày một cách rõ ràng |
| **Có thể tham khảo** | Còn lại. Chỉ có nghĩa là không có lý do để cảnh báo, không có nghĩa là dự báo sẽ đúng |

## 3. Kết quả thực nghiệm

### 3.1. Thiết lập thực nghiệm

- **Lựa chọn mô hình (Mục 3.2):** 365 ngày của năm 2018, huấn luyện lại mỗi 30 ngày, khoảng gốc chưa hiệu chỉnh.
- **So sánh cách vận hành (Mục 3.3):** Mô phỏng từng đêm của năm 2018 và 2019 từ cùng một mô hình khởi đầu. Mọi lựa chọn được chốt từ năm 2016–2018. Quy tắc kết luận được khóa trước khi chạy 2019.
- **Đưa lỗi vào (Mục 3.3):** Kết quả chính đưa lỗi vào ngày 15 mỗi tháng. Ngày 1, 8 và 22 là thử phụ.
- **Rà soát từng phần (Mục 3.4):** Gộp năm 2017 và 2018, quy tắc viết trước, chạy một lần.

| Thuật ngữ | Nghĩa |
|---|--------|
| Pinball | Sai số trung bình của ba phân vị 0,1; 0,5 và 0,9. Thấp hơn là tốt hơn. "Served" là sau hiệu chỉnh khoảng, "raw" là trước hiệu chỉnh |
| MAE | Sai số trung bình của con số dự báo, tính bằng túi |
| Coverage 80% | Tỷ lệ ngày có nhu cầu thật nằm trong khoảng dự báo. Mục tiêu 80% |
| Rõ ràng | Khoảng tin cậy 95% nằm hẳn về một phía của 0. Nếu không thì ghi "chưa phân biệt được" hoặc "chưa đủ bằng chứng", không có nghĩa là bằng nhau |
| Mốc `MA7` | Trung bình 7 ngày gần nhất. `MA7 + ResQ` có thêm mức thấp và mức cao, lấy từ các sai số trước đó |

Khoảng tin cậy 95% tính bằng block bootstrap ghép cặp, khối 14 ngày, 10.000 lần. Trong mọi bảng chênh lệch, **số dương nghĩa là phương án nêu trước tốt hơn** (ngược với quy ước của báo cáo trước).

### 3.2. Lựa chọn đặc trưng và mô hình

![MLflow so bảy mô hình](../figures/bao-cao-2026-12-26/mlflow-so-mo-hinh.png)

*Hình 3. So bảy mô hình trên năm 2018: mức giảm pinball so với mốc (trái) và MAE (phải). Số liệu chi tiết ở Phụ lục A.*

| Mô hình | Nhóm đặc trưng được thêm trên 2017, ngoài nhu cầu hôm trước và trung bình 7 ngày |
|---|------|
| Quantile regression, HistGBDT | Thứ, thời tiết, ngày lễ, trễ 2–3 ngày, tuần trước và sau lễ |
| Ridge, ElasticNet, Lasso | Thứ, thời tiết, trễ 2–3 ngày |
| XGBoost | Thứ, ngày lễ, trễ 2–3 ngày, tuần trước và sau lễ |
| LightGBM | Thứ, ngày lễ, tuần trước và sau lễ |

<!-- reports/thesis_study/1_selected_predictors.yaml -->

- **Quantile regression có pinball thấp nhất, 3,916**, tốt hơn mốc `MA7 + ResQ` (4,219) một cách rõ ràng. So với sáu mô hình còn lại, chỉ LightGBM kém rõ ràng; năm mô hình kia chưa phân biệt được.
- **Thứ hạng mô hình không ổn định.** Quantile regression đứng cuối trong bảy mô hình khi chấm trên năm 2017 và đứng đầu trên năm 2018. <!-- docs/giao-thuc-phuong-phap.md, phần I, "Đã biết" -->
- **Nhu cầu hôm trước là đặc trưng quan trọng.** Bỏ đi thì pinball tăng 3,6% và cả bảy mô hình đều kém đi.
- **Chưa phân biệt được với ARIMA.** Trên 2018, raw pinball của B là 3,905, của ARIMA là 3,959, chênh lệch 0,054 [−0,021; 0,122]. Trên 2019 là 4,793 và 4,888, chênh lệch 0,095 [−0,038; 0,221]. <!-- against_references.csv, B, before adjustment -->

### 3.3. So sánh các cách vận hành, năm 2018 và 2019

**Bảng 3.3a. Chất lượng dự báo:**

| Năm | Cách | Served pinball ↓ | Raw pinball ↓ | MAE ↓ | Coverage 80% | Số ngày vượt Q90 | Dưới Q10 | Bề rộng TB |
|---|----|---:|---:|---:|---:|---:|---:|---:|
| 2018 | A, S1 | 3,906 | 3,906 | 12,14 | 76,7% | 51 (14,0%) | 9,3% | 35,23 |
| | S2 | 3,932 | 3,906 | 12,14 | 79,7% | 45 (12,3%) | 7,9% | 37,86 |
| | B, C | 3,918 | 3,905 | 12,15 | 80,3% | 44 (12,1%) | 7,7% | 38,42 |
| | `MA7 + ResQ` | 4,216 | 4,216 | 13,17 | 79,7% | 44 (12,1%) | 8,2% | 39,95 |
| 2019 | A, S1 | 4,777 | 4,777 | 14,35 | 72,3% | 54 (14,8%) | 12,9% | 36,94 |
| | S2 | 4,742 | 4,777 | 14,35 | 79,7% | 39 (10,7%) | 9,6% | 45,75 |
| | B | 4,760 | 4,793 | 14,39 | 80,8% | 39 (10,7%) | 8,5% | 46,02 |
| | C | 4,772 | 4,808 | 14,37 | 79,7% | 39 (10,7%) | 9,6% | 45,24 |
| | `MA7 + ResQ` | 5,462 | 5,462 | 15,95 | 72,0% | 53 (14,6%) | 13,5% | 41,16 |

<!-- TR/R2018_paid/metrics.csv, TR/R2019/P/metrics.csv -->

**Bảng 3.3b. Sáu phép so served pinball đã định trước:**

| Cặp so sánh | 2018 | 2019 |
|---|---|---|
| C với A *(chính)* | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| B với A *(chính)* | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| C với B *(chính)* | dự báo giống hệt | −0,011 [−0,077; 0,046] |
| S1 với A | dự báo giống hệt | dự báo giống hệt |
| S2 với S1 | −0,026 [−0,046; −0,002], **kém rõ ràng** | 0,035 [−0,039; 0,177] |
| B với S2 | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

<!-- TR/R2018_paid/comparisons.csv, TR/R2019/P/comparisons.csv -->

![So hai năm 2018 và 2019](../figures/bao-cao-2026-12-26/hai-nam.png)

*Hình 4. Pinball giảm bao nhiêu phần trăm, năm 2018 và 2019. Vạch cắt số 0 nghĩa là chưa phân biệt được. "Mô hình" là mô hình của A. Dấu \*: `MA7 + ResQ`.*

- **Mô hình tốt hơn `MA7 + ResQ` ở cả hai năm.** Pinball giảm 7,4% năm 2018 và 12,5% năm 2019, đều rõ ràng.
- **Chưa chứng minh được MLOps làm dự báo chính xác hơn.** Không phép so chính nào phân biệt được, ở cả hai năm.
- **Khoảng dự báo của A và S1 quá hẹp trong năm 2019:** coverage 72,3% [67,0; 77,7], thấp hơn mục tiêu 80%. Hiệu chỉnh khoảng (S2) đưa lên 79,7% [74,2; 83,8]. Năm 2018, bước này làm pinball kém đi rõ ràng; năm 2019 thì chưa phân biệt được. <!-- TR/R2019/P/engineer.csv -->
- **Đổi mô hình tự động chưa thấy lợi ích.** Năm 2019, C mở 5 cảnh báo, so mô hình 2 lần và đổi 2 lần. Lần đầu (20/09, sang Lasso) tốt hơn 2,0% trong shadow nhưng kém 0,7% trong 90 ngày sau đó. Lần hai (19/12, sang Ridge) chỉ có 13 ngày để theo dõi.
- **Huấn luyện lại chưa thấy lợi ích.** Trong sáu lần đủ 90 ngày của B ở hai năm, một lần (28/09/2018) kém bản cũ rõ ràng, năm lần chưa phân biệt được (Phụ lục B).
- **Năm 2019 khó hơn.** Độ lệch chuẩn của nhu cầu là 23,9 túi, năm 2018 là 18,3. MAE của A lên 22,7 trong tháng 2 và 25,3 trong tháng 12, các tháng khác từ 8,1 đến 16,7. `MA7 + ResQ` cũng kém ở hai tháng đó (28,7 và 26,7). <!-- TR/R2019/P/monthly.csv, daily_scores.csv -->

**Bảng 3.3c. Chín khía cạnh vận hành, B và C so với A.** "Lệch" là số dự báo sai hoặc thiếu trong cả năm sau 12 lần đưa lỗi vào.

| Khía cạnh | 2018 | 2019 |
|---|----|----|
| 1. Độ chính xác | **Chưa đủ bằng chứng** (Bảng 3.3b) | **Chưa đủ bằng chứng** (Bảng 3.3b) |
| 2. Coverage gần 80% hơn | **Chưa đủ bằng chứng**: 3,0 điểm [−10,4; 10,4] | **Chưa đủ bằng chứng**: B 7,0 [−2,6; 17,4]; C 7,4 [−1,8; 18,8] điểm |
| 3. Thiếu ngày | **Tốt hơn**: lệch 0; A lệch 46 | **Tốt hơn**: lệch 0; A lệch 48 |
| 3. Trùng ngày | **Tốt hơn**: lệch 0; A lệch 34 | **Tốt hơn**: lệch 0; A lệch 36 |
| 3. Số âm | **Tốt hơn**: lệch 0; A lệch 46 | **Tốt hơn**: lệch 0; A lệch 48 |
| 3. Ghi 0 thay ô trống | **Tốt hơn**: lệch 0; A lệch 46 | **Tốt hơn**: lệch 0; A lệch 48 |
| 3. Gõ thừa một số 0 | **Mỗi chỉ số một hướng**: lệch 319 lần, tổng 91 túi; A lệch 132 lần, tổng 4.328 túi | **Tốt hơn**: lệch 0; A lệch 48 lần, tổng 5.212 túi |
| 4a. Dữ liệu sai, người của B và C đến thứ Hai mới xử lý | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi | **Mỗi chỉ số một hướng** ở cả 5 loại lỗi |
| 4b. Dữ liệu sai, người của A kiểm tra mỗi tối | **Không khác** ở 4 loại; **kém hơn** khi gõ thừa một số 0 | **Không khác** ở cả 5 loại lỗi |
| 5. Hệ thống ngừng giữa đêm | **Không khác**: đều lệch 12 | **Không khác** |
| 6. Huấn luyện lại (B với S2) | **Chưa đủ bằng chứng** (4 lần huấn luyện) | **Chưa đủ bằng chứng** |
| 7. Cảnh báo và đổi mô hình (C với B) | **Không khác** (1 cảnh báo, 0 lần đổi) | **Chưa đủ bằng chứng** (5 cảnh báo, 2 lần đổi) |
| 8. Thao tác của người: khi dữ liệu đúng / do 60 lỗi | **Mỗi chỉ số một hướng**: 0 / 177; A 53 / 118 | **Mỗi chỉ số một hướng**: 2 / 180; A 53 / 120 |
| 9. Thời gian máy cả năm | **Tốn hơn**: B 615,7 và C 647,2 giây; A 33,7 | **Tốn hơn**: B 320,0 và C 347,7 giây; A 20,4 |

<!-- TR/R2018_paid_table/aspects.md, TR/R2019/table/aspects.md (tools/engineer_table.py --recommended S1) -->

- **Lợi ích ở khía cạnh 3 phụ thuộc vào người sửa.** Nếu người của B và C đến thứ Hai mới xử lý, hệ thống không đưa ra dự báo sai nhưng để thiếu dự báo: năm 2019 thiếu 48 đêm cho mỗi loại lỗi. Nếu người của A kiểm tra mỗi tối thì hai bên như nhau, trừ lỗi gõ thừa số 0 năm 2018.
- **Lỗi gõ thừa số 0 lọt qua 1/12 lần năm 2018** (4 gõ thành 40, trông vẫn bình thường). B và C học từ số này nên lệch rất nhỏ nhưng kéo dài đến hết năm. Năm 2019 chặn cả 12 lần.
- **Đổi ngày đưa lỗi (1, 8, 22) không đổi kết luận chung:** B và C ít thiệt hại hơn A ở cả năm loại dữ liệu sai, ở cả hai năm. Ngày 1 của năm 2019 chỉ đưa được 11/12 lần vì tệp gốc thiếu ngày 01/03. <!-- TR/R2018_home_sec/F1, F8, F22; TR/R2019/F1, F8, F22: verdicts.csv -->
- **Coverage tăng nhờ hiệu chỉnh khoảng, không nhờ huấn luyện lại.** Trước hiệu chỉnh, coverage năm 2018 của B là 76,4%, của A là 76,7%.
- **Hệ thống không dừng nhầm đêm nào.** Lần dừng duy nhất ngoài các lỗi đưa vào là ngày 01/03/2019, thật sự thiếu trong tệp gốc, cần 2 thao tác. <!-- TR/R2019/F15/false_stops.csv, real_gaps.csv -->
- **Chưa quay về được mô hình trước.** Lệnh `rollback` hiện có chưa chạy được với B và C.
- **Thời gian máy đo trên hai máy khác nhau**, chỉ so trong cùng một năm.

### 3.4. Rà soát từng phần của MLOps, năm 2017 và 2018

| Phần | Kết quả gộp hai năm | Khuyên dùng |
|---|-----|---|
| Kiểm tra số liệu mỗi đêm | Ít thiệt hại hơn ở cả năm loại lỗi | **Có** |
| Hiệu chỉnh khoảng mỗi đêm | Pinball kém rõ ràng: −0,019 [−0,035; −0,003]. Coverage chưa đủ bằng chứng | Không |
| Huấn luyện lại mỗi 90 ngày | 0,004 [−0,013; 0,020], chưa phân biệt được | Chưa đủ bằng chứng |
| Cảnh báo và đổi mô hình | Không có khác biệt nào xảy ra | Chưa đủ bằng chứng |

<!-- docs/giao-thuc-phuong-phap.md; reports/thesis_study/method_review/ I, II, IIIa, IV -->

- **Các lựa chọn của năm 2018 được giữ.** Trên 2017, không mô hình khởi đầu, nhịp huấn luyện hay mức cảnh báo nào khác tốt hơn rõ ràng.
- **Cảnh báo chưa được thử thật sự.** Hai năm chỉ có bảy đợt nhu cầu tăng từ 10% trở lên. Với mô hình đang dùng, cảnh báo không mở sau đợt nào trong sáu đợt có đủ ngày theo dõi.
- **Quy tắc khuyến nghị cho cùng kết quả trên 2018 và 2019:** giữ dự báo của A, vì không có lý do về độ chính xác để dùng B hay C. <!-- recommendation.csv của hai năm -->

**Cổng chặn lần huấn luyện lại bất thường.** Ngưỡng 2,6 túi lấy từ các lần huấn luyện bình thường của năm 2017, thử trên năm 2018:

| Bản huấn luyện lại, năm 2018 | Bị chặn |
|---|---:|
| Bình thường | 2/301 |
| Mô hình bị cố ý làm hỏng | 2.765/3.311 (84%) |
| Mô hình học 28 ngày số liệu bị ghi sai | 484/602 (80%) |

Loại lọt qua nhiều nhất là mô hình lệch nhỏ 2,5% (527/546 bản) và số liệu ghi thiếu một nửa (113/118 bản). Trong 28 lần huấn luyện lại thật của năm 2018, cổng không chặn lần nào.

### 3.5. Độ tin cậy của dự báo đối với người dùng

**Bảng 3.5a. So với phép tính đơn giản:**

| Chỉ số (cách B) | 2018 | 2019 |
|---|----|----|
| MAE so với `MA7` | 12,15 và 13,15; ít hơn 1,00 túi [0,39; 1,56], **rõ ràng** | 14,39 và 15,94; ít hơn 1,55 túi [0,68; 2,56], **rõ ràng** |
| Pinball của mức cao so với `MA7 + ResQ` | 3,04 và 3,05; 0,01 [−0,14; 0,18], chưa phân biệt được | 3,830 và 4,309; 0,479 [0,144; 0,898], **rõ ràng** |

<!-- hospital.csv của hai năm, dòng B; S1 cho cùng kết luận -->

Với S1, các kết luận giống hệt. Không có số liệu tồn kho nên chưa thể nói hệ thống giúp tránh thiếu máu.

**Bảng 3.5b. Vượt mức cao nhiều trong quá khứ có báo trước hôm sau vượt tiếp không?** (2017 và 2018, cách B)

| Mức thử | Số ngày cảnh báo (số đợt) | Hôm sau vượt: có / không cảnh báo | Chênh lệch, điểm % |
|---|---:|---:|---|
| 3/7 ngày | 26 (9) | 15,4% / 10,9% | +4,4 [−12,3; 23,7] |
| 7/28 ngày | 11 (1) | 18,2% / 11,0% | +7,2 [−12,2; 22,3] |
| 15/90 ngày | 13 (1) | 0% / 11,3% | −11,3 [−13,9; −9,0] |

<!-- docs/giao-thuc-do-tin-cay.md, phần I (quy tắc: commit f3af5f9); TR/page_periods_first/days.csv -->

- **Chưa mức nào báo trước được một ngày vượt mức cao.** Chạy lại với S1 cũng cho kết luận này: mức 7/28 có 8 ngày cảnh báo, không ngày nào vượt, so với 12,2% ở các ngày khác. <!-- TR/page_periods_S1/output.txt -->
- **Không nên chuyển sang `MA7` sau khi dự báo thua.** Sau khi thua trong 7, 28 hoặc 90 ngày, người chuyển sang `MA7` sẽ sai nhiều hơn 0,96; 0,99 và 2,03 túi mỗi ngày, đều rõ ràng (với S1: 1,20; 1,21 và 1,36). Khi xét 365 ngày, năm 2018 không có ngày nào để thử lời khuyên này.

**Bảng 3.5c. Câu kết luận trên trang trong năm 2019 (S1):**

| Trang ghi | Số ngày (số đợt) | MAE (túi) | Số ngày vượt mức cao |
|---|---:|---:|---:|
| Cần kiểm tra thêm | 54 (6) | 24,3 | 8 (14,8%) |
| Có thể tham khảo | 308 | 12,6 | 46 (14,9%) |

<!-- TR/label_2019.csv, dòng S1 (tools/page_label_check.py). Không tính 01/01 và 02/03 ("Chưa có kết luận") và 01/03. Đợt: 21/01-05/02 (16), 28/03, 01-06/11, 21/11, 27-28/11, 04-31/12 (28) -->

- **Chưa đủ bằng chứng rằng cảnh báo có ích.** Ngày có cảnh báo sai nhiều hơn 11,6 túi, nhưng khoảng tin cậy [−0,6; 24,0] còn chứa 0, và 44/54 ngày nằm trong hai đợt (đến hết 05/02, và 28 ngày của tháng 12).
- **Số cảnh báo nhiều là do khoảng của S1 quá hẹp.** Với S2, cùng con số dự báo, trang chỉ cảnh báo 7 ngày, và MAE những ngày đó còn thấp hơn ngày thường (7,7 so với 14,5 túi). <!-- TR/label_2019.csv, dòng S2 -->
- **Trang có thể không cảnh báo trong một tháng kém.** Trong 28 ngày đến hết 19/02/2018 (Tết), MAE là 18,9 túi so với 11,6 túi của 365 ngày, nhưng chỉ 5 ngày vượt mức cao nên trang vẫn ghi "Có thể tham khảo". `MA7` khi đó cũng lệch 17,2 túi. <!-- TR/page_periods_first/days.csv -->

### 3.6. Hạn chế của kết quả hiện tại

1. **Một bệnh viện, một chuỗi số liệu.** Chưa có căn cứ để áp dụng cho bệnh viện của đề tài.
2. **Chưa có đánh giá độc lập.** Năm 2018 vừa dùng để chọn vừa dùng để báo cáo. Năm 2019 đã được xem trong các lần chạy ngày 06/12 và 23/12.
3. **Ít lần quan sát.** Hai năm chỉ có 2 lần đổi mô hình và 6 lần huấn luyện lại của B đủ 90 ngày để so.
4. **So nhiều lần.** Có 39 phép so bổ sung, không hiệu chỉnh cho việc so nhiều lần. Một vài kết quả "rõ ràng" có thể do ngẫu nhiên.
5. **Ngày lễ là lúc dự báo kém nhất.** Trong 17 ngày lễ của năm 2018, MAE của bảy mô hình là 16,7–19,7 túi, so với 12,2–12,5 túi khi tính cả năm. ARIMA và `MA7 + ResQ` cũng vậy (19,6 và 20,0). <!-- TR/trial_49_54/whole/forecasts/*.csv và configs/holidays_cn.yaml -->
6. **Lỗi và con người là giả định.** Lỗi do nhóm đưa vào, không cho biết lỗi đó hay xảy ra ngoài thực tế. Lịch kiểm tra và tốc độ sửa lỗi chưa được quan sát ở bệnh viện nào.
7. **Chưa có đánh giá của người dùng.**
8. **Phép thử không đi qua Docker, trang web, Prefect hay Grafana**, nên chưa chứng minh hệ thống đã cài đặt chạy ổn định trong một năm.
9. **Cổng chặn mới chỉ thử với lỗi do nhóm tạo ra.** Nó có thể giữ lại một bản mới đúng khi nhu cầu thật sự đổi nhanh, và trong một phép thử nhỏ đã nhận nhầm bản học số sai.
10. **Cảnh báo chỉ có trên màn hình**, chưa gửi cho ai.

## 4. Các quyết định thiết kế và cơ sở lựa chọn

- **Khuyên dùng S1, không khuyên dùng B hay C:** Chỉ phần kiểm tra số liệu cho thấy lợi ích trên cả hai năm 2017 và 2018. Khuyến nghị được khóa trước khi chạy 2019. Đánh đổi: khoảng dự báo của S1 quá hẹp trong năm 2019. Khuyến nghị không đổi theo năm 2019, nhưng đây là lý do mạnh nhất để xem lại bước hiệu chỉnh khi có thêm dữ liệu.
- **Mô hình khởi đầu là `Quantile regression`:** Pinball thấp nhất trên 2018 (3,916). Căn cứ rõ so với mốc, yếu so với các mô hình khác (Mục 3.2).
- **Dùng lại biến thời tiết:** Thêm nhóm này làm giảm pinball trên 2017 ở năm mô hình, rõ ràng ở mô hình khởi đầu, chưa phân biệt được ở bốn mô hình kia. Đánh đổi: phải thu thập thêm một nguồn dữ liệu. Ngày thiếu thời tiết dùng số của ngày gần nhất.
- **Huấn luyện lại mỗi 90 ngày (B, C):** Đã so với 1, 3, 7, 30 ngày và không huấn luyện lại. Chỉ hơn "không huấn luyện lại" 0,0009 [−0,0160; 0,0135], nên căn cứ yếu. Giữ 90 vì là nhịp ít tốn nhất trong các nhịp không kém rõ ràng.
- **Cảnh báo từ 7/28 ngày vượt Q90 (C):** Đã so với không cảnh báo và mức 4, 5, 6, 8. Giảm pinball 0,042 [0,008; 0,090] khi lần lượt bắt đầu từ bảy mô hình. Căn cứ yếu: toàn bộ phần lợi đến từ một sự kiện tháng 4/2018, và với mô hình khởi đầu thật thì không có lần đổi nào trong 2018.
- **So bảy mô hình trên 28 ngày:** Mức 14, 56 và 84 ngày kém hơn 0,052, do đúng sự kiện trên. Căn cứ yếu.
- **Shadow 28 ngày, phải tốt hơn mới promote:** Tỷ lệ mô hình hỏng lọt qua giảm từ 60,4% xuống 11,2%. Căn cứ rõ là nên có shadow, nhưng yếu cho số 28: 21 ngày gần như ngang (12,0%). Đánh đổi: đổi mô hình chậm hơn 14 ngày so với trước.
- **Cổng chặn 2,6 túi:** Là phân vị 95 của các lần huấn luyện bình thường năm 2017. Tỷ lệ chặn nhầm 5% do nhóm chấp nhận, không phải dữ liệu tìm ra.
- **Dừng khi số cao hơn 5 lần mức thường ngày:** Đã so với 1,5; 2 và 3 lần. Không báo nhầm ngày nào trong 1.068 ngày, bắt được 1.031/1.068 lần gõ thừa số 0. Đánh đổi: khi hệ thống dừng mà chưa có người xử lý thì không có dự báo.
- **Hiệu chỉnh khoảng theo 56 ngày (S2, B, C):** Đã so với không hiệu chỉnh và 28, 84, 112 ngày. Coverage năm 2018 từ 76,4% lên 80,3%, pinball từ 3,905 lên 3,918. Đây là lựa chọn thực tế, có đánh đổi.
- **Khoảng 80%, mức tin cậy 95%, khối 14 ngày:** Quy ước. Không mức nào khác tốt hơn rõ ràng.
- **Trang báo sai số bằng túi, không có điểm tin cậy:** Người dùng so được ngay với số túi đang quản lý. Trang không ghi "đúng 80%" vì đó là mục tiêu, không phải điều đã xảy ra.
- **Trang chỉ cảnh báo, không khuyên dùng con số khác:** Chuyển sang `MA7` sau khi dự báo thua thường làm sai số tăng (Mục 3.5). Trang cũng không nói cần đặt bao nhiêu túi.
- **"Có thể tham khảo" trừ khi 365 ngày kém `MA7` rõ ràng:** Lúc đầu quy tắc đòi *tốt hơn rõ ràng*. Nhóm đổi sau khi thấy đầu 4/12 tháng của năm 2018 dự báo sai ít hơn nhưng chưa rõ ràng, nên trang không kết luận được. Đánh đổi: trang dễ ghi "Có thể tham khảo" hơn.
- **Không nhân nhu cầu lên để tạo đợt tăng giả:** Chỉ dùng nhu cầu có thật. Đánh đổi: năm 2017 và 2018 không đủ dữ liệu để đánh giá phần cảnh báo của C.
- **Chạy lại 2019 đúng một lần:** Mô hình và quy tắc cũ đã được thay. Chỉ được chạy lại khi mã sai so với giao thức hoặc máy hỏng, và phải giữ kết quả cũ. Sáu phép so được báo cáo đủ, dù tốt hay xấu cho MLOps.

Phần lớn giá trị được giữ vì không giá trị nào khác tốt hơn rõ ràng; điều đó không chứng minh chúng là tốt nhất. Các bài báo đã đọc hỗ trợ cách làm, nhưng không bài nào đủ để tự nó chọn ra một con số. <!-- docs/so-can-cu.md; configs/public/decisions.yaml; reports/thesis_study/ -->

## 5. Vấn đề cần trao đổi với giảng viên

1. **Trang dự báo:** Các thông tin ở Mục 2.4 đã đủ để người dùng đánh giá độ tin cậy chưa? Có cần đánh giá có bộ câu hỏi với nhân viên bệnh viện không, tối thiểu bao nhiêu người?
2. **Chín khía cạnh ở Bảng 3.3c:** Có thiếu khía cạnh nào không?
3. **Kết luận về MLOps:** Lợi ích đo được là chặn dữ liệu sai và truy vết, chưa phải độ chính xác. Khóa luận kết luận như vậy có được không?
4. **Mức kết luận từ năm 2019:** Năm này đã được xem trước và chỉ có một bệnh viện. Mức kết luận nào là phù hợp?
5. **So với ARIMA:** Chưa phân biệt được. Nên trình bày là một kết quả chính hay phần so sánh thêm?

## 6. Kế hoạch tiếp theo

1. Đưa kết quả 2019 vào chương 6 và 7 của khóa luận, bỏ các số của hệ thống cũ khỏi phần tóm tắt.
2. Làm slide và kịch bản theo kết quả mới.
3. Chuyển bản trình diễn sang thiết kế mới, chụp lại màn hình.
4. Sửa lệnh `rollback` cho B và C.
5. Chạy lại toàn bộ bộ kiểm thử trên commit cuối.
6. Giữ nguyên phương pháp. Chỉ đổi khi có lỗi làm sai một con số đã báo, có một khẳng định sai, hoặc giảng viên yêu cầu.

## Phụ lục A. Kết quả chi tiết từng mô hình (năm 2018)

Huấn luyện lại mỗi 30 ngày, khoảng gốc chưa hiệu chỉnh.

| Mô hình | Nhóm | Raw pinball | So với `MA7 + ResQ` | RMSE | MAE | Coverage 80% | Dưới Q10 | Vượt Q90 |
|----|---|---:|---:|---:|---:|---:|---:|---:|
| Quantile regression | Tuyến tính | **3,916** | +7,2% | 15,98 | 12,21 | 76,7% | 9,6% | 13,7% |
| Lasso + ResQ | Tuyến tính | 3,942 | +6,6% | 16,08 | 12,27 | 76,2% | 10,4% | 13,4% |
| Ridge + ResQ | Tuyến tính | 3,952 | +6,3% | 16,15 | 12,29 | 76,2% | 9,6% | 14,2% |
| HistGBDT | Cây | 3,977 | +5,7% | 16,13 | 12,42 | 73,2% | 11,8% | 15,1% |
| ElasticNet + ResQ | Tuyến tính | 3,980 | +5,7% | 16,29 | 12,38 | 76,7% | 9,6% | 13,7% |
| XGBoost | Cây | 4,018 | +4,8% | 16,44 | 12,50 | 76,2% | 10,4% | 13,4% |
| LightGBM | Cây | 4,026 | +4,6% | 16,35 | 12,50 | 73,7% | 11,5% | 14,8% |
| `MA7 + ResQ` *(mốc)* | Mốc | 4,219 | 0,0% | 17,04 | 13,18 | 79,5% | 8,5% | 12,1% |

<!-- reports/thesis_study/2_model_trials.csv, step = score -->

## Phụ lục B. Các lần huấn luyện lại và đổi mô hình

**Huấn luyện lại định kỳ của B.** Served pinball của bản cũ và bản mới, cho đến lần huấn luyện sau. Số dương: bản mới tốt hơn.

| Ngày | Số ngày so | Bản cũ → bản mới | Chênh lệch [95% CI] | Kết luận |
|---|---:|---|---|---|
| 01/04/2018 | 90 | 3,907 → 3,900 | 0,006 [−0,038; 0,040] | Chưa phân biệt được |
| 30/06/2018 | 90 | 3,631 → 3,640 | −0,010 [−0,022; 0,014] | Chưa phân biệt được |
| 28/09/2018 | 90 | 3,793 → 3,819 | −0,026 [−0,052; −0,004] | **Kém rõ ràng** |
| 27/12/2018 | 5 | 3,993 → 4,037 | −0,044 | Quá ít ngày |
| 01/04/2019 | 90 | 3,563 → 3,569 | −0,006 [−0,047; 0,047] | Chưa phân biệt được |
| 30/06/2019 | 90 | 3,377 → 3,386 | −0,009 [−0,049; 0,017] | Chưa phân biệt được |
| 28/09/2019 | 90 | 6,177 → 6,165 | 0,012 [−0,014; 0,039] | Chưa phân biệt được |
| 27/12/2019 | 5 | 2,290 → 2,340 | −0,050 | Quá ít ngày |

<!-- TR/R2018_paid/refits.csv, TR/R2019/P/refits.csv, dòng B -->

**Đổi mô hình của C:**

| Ngày so mô hình | Đề xuất | Sau shadow 28 ngày | Theo dõi sau khi đổi: mô hình cũ và mới |
|---|---|---|---|
| 21/12/2018 | Quantile regression → Lasso | Chưa xong khi hết năm | – |
| 23/08/2019 | Quantile regression → Lasso | Đổi ngày 20/09, tốt hơn 2,0% | 90 ngày: 5,769 và 5,809, **kém 0,7%** |
| 21/11/2019 | Lasso → Ridge | Đổi ngày 19/12 | 13 ngày: 4,326 và 4,204, quá ít để kết luận |

<!-- TR/R2018_paid/events.csv, TR/R2019/P/events.csv, after_switches.csv -->

![MLflow so bản cũ và bản mới](../figures/bao-cao-2026-12-26/mlflow-huan-luyen-lai.png)

*Hình 5. Bốn lần huấn luyện lại của năm 2018 trong MLflow. Dưới 0 nghĩa là bản mới kém hơn bản cũ. Lần cuối chỉ có 5 ngày để so.*

## Phụ lục C. Màn hình giám sát hiện tại

![Grafana](../figures/bao-cao-2026-12-26/grafana.png)

*Hình 6. Grafana của bản trình diễn, lần chạy 2019 ngày 23/12 theo quy tắc cũ.*
