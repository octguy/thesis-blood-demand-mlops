# Pipeline dự báo nhu cầu máu — phiên bản 2

> Những gì thay đổi so với [phiên bản 1](07-pipeline-v1.md), vì sao thay đổi, và kết quả (29/11/2026).
> Viết để đưa vào báo cáo khóa luận. Kết quả tự sinh: [`reports/zenodo-platelet-v2/metrics.md`](../../reports/zenodo-platelet-v2/metrics.md), [`reports/malaysia-donations/metrics.md`](../../reports/malaysia-donations/metrics.md).
> Cấu hình: [`configs/zenodo_v2.yaml`](../../configs/zenodo_v2.yaml), [`configs/holidays_cn.yaml`](../../configs/holidays_cn.yaml), [`configs/malaysia.yaml`](../../configs/malaysia.yaml).

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–07 không nhắc lại.

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Chính sách đặt hàng | Ordering policy | Quy tắc quyết định mỗi ngày đặt bao nhiêu đơn vị (ví dụ: đặt bằng dự báo, hoặc đặt ở phân vị 80%) |
| Critical ratio | | Phân vị tối ưu khi đặt hàng dễ hỏng: chi phí thiếu / (chi phí thiếu + chi phí dư). Ở đây 500 / 700 ≈ 0,71 |
| Dự báo điểm / dự báo phân vị | Point / quantile forecast | Đoán một con số trung tâm / đoán mức mà nhu cầu thấp hơn với xác suất q |
| Quantile regression | | Cách train model để dự báo trực tiếp một phân vị thay vì giá trị trung bình |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Phân tích độ nhạy | Sensitivity analysis | Thay đổi một thông số (ở đây là phân vị) để xem kết quả thay đổi thế nào |
| Pinball loss | | Sai số dành cho dự báo phân vị: phạt lệch hai phía khác nhau, càng nhỏ càng tốt |

---

## 1. Ba thay đổi chính

| # | Thay đổi | Lý do (từ kết quả v1) |
|---|---|---|
| 1 | **Feature ngày lễ** | Biểu đồ v1 cho thấy nhu cầu tụt gần về 0 đúng dịp Tết Nguyên Đán, model không bắt được |
| 2 | **Dự báo phân vị để đặt hàng** | Ở v1, đặt hàng bằng dự báo trung bình, trong khi thiếu bị phạt 500 còn dư chỉ 200 → nên đặt nhỉnh hơn trung bình |
| 3 | **Chọn phân vị trên năm validation** | Phân vị lý thuyết chỉ đúng khi dự báo phân vị chính xác; phải kiểm tra trên dữ liệu thật mà không chạm vào tập test |

Thêm: chạy **cùng pipeline trên dữ liệu Malaysia** chỉ bằng một file cấu hình mới, không sửa code.

## 2. Chi tiết

### 2.1 Feature ngày lễ
- Lịch nghỉ nằm trong file cấu hình [`configs/holidays_cn.yaml`](../../configs/holidays_cn.yaml), không viết cứng trong code. Gồm 3 đợt nghỉ dài ở Trung Quốc 2016–2019: **Tết Nguyên Đán**, **Quốc khánh**, **Quốc tế Lao động**. Khi có dữ liệu bệnh viện Việt Nam thì chỉ cần thay bằng file lịch Tết và các ngày lễ Việt Nam.
- Feature cho mỗi ngày *t*:
  - đang trong đợt nghỉ hay không
  - còn bao nhiêu ngày đến đợt nghỉ kế tiếp (tối đa 14)
  - đã qua bao nhiêu ngày từ khi đợt nghỉ kết thúc (tối đa 14)

  Ba feature này có cả bản chung lẫn bản riêng cho từng loại lễ.
- **Không bị leakage**, vì lịch nghỉ biết trước. Có test xác nhận feature ngày lễ không phụ thuộc giá trị nhu cầu.

### 2.2 Dự báo phân vị và chính sách đặt hàng
Bài toán đặt tiểu cầu mỗi ngày là **bài toán newsvendor**: thiếu tốn `cu` = 500/đơn vị, dư tốn `co` = 200/đơn vị. Lời giải lý thuyết là đặt ở **phân vị** `cu / (cu + co)` = 500 / 700 ≈ **0,71** của phân phối nhu cầu, tức đặt sao cho khoảng 71% số ngày đủ hàng.

Hai cách tạo lượng đặt hàng theo phân vị:

| Model | Cách làm |
|---|---|
| `moving_average_7_q` | Trung bình 7 ngày **+ một khoản dự phòng** = phân vị 0,71 của sai số (thực tế − trung bình 7 ngày) trên 365 ngày train gần nhất |
| `gradient_boosting_q` | Gradient boosting train bằng **quantile regression**, học trực tiếp phân vị 0,71 |
| `gradient_boosting_q_val` | Như trên, nhưng phân vị **chọn trên năm validation 2018** (mục 2.3) |

Metric thêm cho dự báo phân vị: **pinball loss** và **coverage** (tỷ lệ ngày thực tế ≤ lượng đặt, mong muốn ≈ q).

### 2.3 Chọn phân vị trên năm validation
- Thử 7 mức phân vị (0,5 → 0,9) với gradient boosting, backtest trên **năm 2018** (train lại mỗi 30 ngày, chỉ dùng dữ liệu trước 2019), tính chi phí cho từng mức.
- Mức rẻ nhất trên 2018 được dùng cho model `gradient_boosting_q_val` trên năm test 2019.
- **Tập test 2019 không được dùng để chọn bất cứ thứ gì.** Đây là chỗ luận văn mẫu làm sai (chọn ngưỡng trên tập test).
- Trong file cấu hình: `quantile: auto` là critical ratio lý thuyết; `quantile: validation` là chọn trên năm validation.

## 3. Kết quả năm 2019 (dữ liệu Zenodo)

> Số liệu đầy đủ: [`reports/zenodo-platelet-v2/metrics.md`](../../reports/zenodo-platelet-v2/metrics.md).

![Chi phí theo chính sách đặt hàng và độ nhạy theo phân vị](../figures/zenodo_v2_ordering.png)

**Chi phí đặt hàng (chuỗi tổng, 364 ngày):**

| Chính sách đặt hàng | Chi phí / ngày | So với tốt nhất v1 | Số ngày thiếu | Đơn vị thiếu | Đơn vị dư |
|---|---|---|---|---|---|
| Tốt nhất v1: trung bình 7 ngày (điểm) | 5.612 | — | 172 | 2.935 | 2.877 |
| Trung bình 7 ngày + dự phòng q 0,71 | 5.056 | −9,9% | 99 | 1.663 | 5.045 |
| Gradient boosting phân vị 0,71 (lý thuyết) | 4.737 | −15,6% | 135 | 2.167 | 3.204 |
| **Gradient boosting phân vị 0,80 (chọn trên 2018)** | **4.583** | **−18,3%** | **113** | 1.659 | 4.193 |

**Độ chính xác dự báo điểm, sau khi thêm feature ngày lễ (chuỗi tổng):** gradient boosting MAE 15,39 → **15,04** (−2,2%), MASE 0,877 → 0,857. Chuỗi cấp cứu: MAE 1,51 → 1,47.

**Nhận xét:**
1. **Đổi chính sách đặt hàng quan trọng hơn đổi model.** Chỉ cần chuyển từ "đặt bằng dự báo" sang "đặt theo phân vị", chi phí giảm 16–18%. Trong khi đó feature ngày lễ chỉ cải thiện sai số khoảng 2%. Đây là điểm đáng nhấn mạnh trong báo cáo: bài toán của bệnh viện là **ra quyết định đặt hàng**, không chỉ là dự báo cho đúng.
2. **Dự báo phân vị bị "đặt hụt".** Model nhắm phân vị 0,71 nhưng thực tế chỉ đủ hàng **62%** số ngày (coverage 0,621). Vì vậy trên năm 2018, phân vị rẻ nhất là **0,80**, cao hơn lý thuyết: đặt mục tiêu 0,80 thì coverage thật khoảng 0,68–0,69, gần mức tối ưu. Bài học: **phải kiểm tra coverage thật**, không tin hoàn toàn vào con số phân vị danh nghĩa.
3. **Đánh đổi thấy rõ:** chính sách rẻ nhất giảm số ngày thiếu từ 172 xuống 113, nhưng đổi lại số đơn vị dư tăng từ 2.877 lên 4.193. Với tiểu cầu thật, đơn vị dư có thể chưa hết hạn ngay (dùng được 5–7 ngày), nên chi phí dư thực tế có thể thấp hơn giả định của bài báo.
4. Không ngày nào thiếu hàng cấp cứu ở mọi chính sách, vì nhu cầu cấp cứu rất nhỏ so với tổng.

## 4. Chạy trên dữ liệu Malaysia (chứng minh tái sử dụng)

Chỉ thêm file [`configs/malaysia.yaml`](../../configs/malaysia.yaml), **không sửa dòng code nào**. Train 2006–2024, test 01/01/2025 → 28/11/2026 (697 ngày), 3 chuỗi: tổng, nhóm O, nhóm AB.

| Chuỗi (lượt hiến/ngày) | Naive | Cùng thứ tuần trước | TB 7 ngày | Gradient boosting |
|---|---|---|---|---|
| Tổng — MASE | 1,90 | 0,89 | 1,33 | **0,64** |
| Nhóm O — MASE | 1,96 | 0,92 | 1,39 | **0,65** |
| Nhóm AB — MASE | 1,55 | 0,98 | 1,13 | **0,67** |

Nhận xét: ngược với dữ liệu tiểu cầu, ở đây **"cùng thứ tuần trước" mạnh hơn hẳn "hôm qua"**, vì lượt hiến máu phụ thuộc rất mạnh vào thứ trong tuần (Chủ nhật cao gấp đôi thứ Hai). Gradient boosting tốt nhất ở cả 3 chuỗi. Cùng một pipeline nhưng kết luận khác nhau theo dữ liệu, nên **luôn cần so với nhiều baseline**.

## 5. Kiểm tra tính đúng

- **14 test tự động** đều đạt: 8 test từ v1, 6 test mới cho feature ngày lễ, critical ratio, coverage, model phân vị.
- Chạy lại cấu hình v1 bằng code v2 cho **kết quả giống hệt** (lệch 0), chỉ thêm cột `output` trong bảng kết quả. Thay đổi code không làm hỏng kết quả cũ.
- Mọi lần chạy ghi lên MLflow, kèm hash dữ liệu và commit code (`48a22a9`).

## 6. Hạn chế và việc tiếp theo

| Hạn chế | Hướng xử lý |
|---|---|
| Lịch nghỉ lễ Trung Quốc là giả định (chưa xác nhận bệnh viện ở Trung Quốc) | Hỏi tác giả bộ dữ liệu; khi có dữ liệu Việt Nam thì dùng lịch Tết |
| Chi phí theo ngày, không mang tồn kho sang hôm sau (giống bài báo gốc) | Mô phỏng tồn kho nhiều ngày với hạn dùng 5 ngày của tiểu cầu |
| Chưa tune hyperparameter của gradient boosting | Tune trên năm validation 2018, giống cách chọn phân vị |
| Chưa có ETS / SARIMA | Thêm khi cần so sánh với các nghiên cứu khác |
| Mới là pipeline train và đánh giá (bước B1–B5) | v3: model registry, dự báo mỗi đêm, API, dashboard, giám sát drift, train lại tự động (B6–B9) |
