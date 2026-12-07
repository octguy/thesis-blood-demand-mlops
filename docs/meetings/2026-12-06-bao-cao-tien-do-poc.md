# Báo cáo tiến độ: hệ thống MLOps dự báo nhu cầu tiểu cầu trên dữ liệu công khai Zenodo

> Công việc từ 28/11 đến 06/12/2026. Mọi kết quả trong báo cáo dùng dữ liệu thật công khai Zenodo 14651033. Chưa dùng dữ liệu bệnh viện.
> Cập nhật 06/12/2026: đặt Zenodo làm dữ liệu trung tâm, bỏ toàn bộ kết quả trên dữ liệu mô phỏng và cách chấm theo chi phí của bài báo, thêm phần cải tiến vòng lặp bằng cách cho thời gian chạy qua từng đêm.
> Chi tiết kỹ thuật: tài liệu 07 và 11–16 trong `docs/notes/`. [Bản chia sẻ](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX) là bản trước khi cập nhật.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu trong `docs/notes/` không nhắc lại, xem lại phần đầu các tài liệu đó.

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Năm dev / năm test | | Năm dev: năm dùng để thử và chọn thông số. Năm test: năm chỉ chạy một lần với thông số đã chọn, để kết quả không bị "chọn theo đề" |
| Proper scoring rule | | Cách chấm điểm mà model chỉ đạt điểm tốt nhất khi báo đúng điều nó thật sự ước lượng; không "ăn gian" được, ví dụ bằng cách báo khoảng dự báo thật rộng |

### Giám sát và train lại
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ACI | Adaptive conformal inference | Biến thể của CQR cho dữ liệu theo thời gian: mỗi ngày tự chỉnh mức nới theo việc hôm qua số thật có rơi ra ngoài khoảng không |
| CQR | Conformalized quantile regression | Cách nới hoặc thu khoảng dự báo theo mức trượt thật của các ngày gần đây, để khoảng 80% chứa số thật ở khoảng 80% số ngày |
| Khoảng phục vụ | | Khoảng dự báo hiển thị cho người dùng, đã qua lớp hiệu chỉnh; khác khoảng gốc do model đưa ra |
| Khởi động (lớp hiệu chỉnh) | Warm start | Trạng thái ban đầu của lớp hiệu chỉnh trong đêm vận hành đầu tiên, lấy từ năm validation |
| Kiểm soát quá trình bằng thống kê | Statistical process control | Đặt ngưỡng báo động ở ngoài mức dao động bình thường đã đo được, thay vì đặt tay |
| Replay | | Cho hệ thống chạy lại từng đêm trên các ngày thật trong quá khứ, mỗi đêm chỉ được biết dữ liệu đến hôm trước |

---

## 1. Dữ liệu trung tâm: Zenodo 14651033

| | |
|---|---|
| Là gì | Nhu cầu tiểu cầu theo ngày của một bệnh viện ở Nam Ninh (Trung Quốc), lấy từ hồ sơ trung tâm máu khu vực; dữ liệu kèm bài báo Liang và cộng sự (2026) |
| Thời gian | 01/01/2016 → 31/12/2019, 1.460 ngày; thiếu đúng ngày 01/03/2019 |
| Cột | `D1` cấp cứu, `D2` thường (tổng = D1 + D2); nhiệt độ cao nhất, thấp nhất, có mưa không; cột thứ, tháng, năm dạng 0/1; không có cột ngày |
| Giấy phép | CC BY 4.0, không có thông tin bệnh nhân |
| Đơn vị | Dataset và bài báo không ghi (túi, đơn vị điều trị hay đơn vị người lớn), nên báo cáo ghi "đơn vị" |

- Tổng trung bình theo năm: 57,9 (2016), 66,1 (2017), 72,1 (2018), 82,5 (2019) đơn vị/ngày, tức tăng 43% trong 4 năm.
- Cấp cứu: trung bình 0,92 đơn vị/ngày, 56% số ngày bằng 0 (cả 2016–2019). Chiếm 1,3% tổng.
- File không có cột ngày. Ngày được dựng lại từ thứ tự dòng và kiểm tra khớp với cột thứ, tháng, năm ở 1.460/1.460 dòng; cột thứ trong file bị đặt tên lệch một ngày, đã sửa ở bước đọc.
- Ngày thiếu 01/03/2019 được điền (cùng thứ tuần trước) chỉ để tính lag; không dùng làm nhãn khi train và không chấm điểm.
- Vì sao dùng bộ này: là bộ nhu cầu máu thật, theo ngày, của một bệnh viện duy nhất nhóm tìm được mà được phép dùng (tài liệu 14). Các bộ khác: Madhya Pradesh có tên bệnh nhân (loại), Ghana theo tháng và không có giấy phép, Malaysia là số người hiến (nguồn cung).

**Chia năm.** Chọn thông số và báo cáo kết quả trên các năm khác nhau, để kết quả cuối không bị "chọn theo đề":

| Năm | Vai trò |
|---|---|
| 2016 | Chỉ để train |
| 2017 | Năm validation của bản dev: đo mức tham chiếu trước khi vận hành năm 2018 |
| 2018 | **Năm dev**: chạy thử vòng lặp, chọn mọi thông số mới ở mục 5 |
| 2019 | **Năm test**: chạy một lần với thông số đã chọn; không dùng để chọn gì |

## 2. Hệ thống MLOps xây quanh dữ liệu này

```mermaid
flowchart TD
    Z["Zenodo 14651033<br/>tiểu cầu theo ngày, Nam Ninh, 2016–2019<br/>cấp cứu, thường, thời tiết"] --> V
    V["Đọc và kiểm tra dữ liệu<br/>dựng lại ngày, sửa cột thứ lệch<br/>lỗi nặng thì dừng"] --> F
    F["Feature<br/>lag 1, 2, 3, 7, 14, 28 ngày · trung bình 7 và 28 ngày<br/>thứ, tháng, lễ Trung Quốc, thời tiết hôm trước"] --> P
    F --> O
    P["Pipeline phát triển model<br/>backtest theo thời gian, MLflow"] --> O
    O["Vòng lặp mỗi đêm<br/>dự báo trung vị + khoảng 80%<br/>giám sát, train lại, quality gate, shadow<br/>hiệu chỉnh khoảng dự báo"] --> R["Model registry (MLflow)<br/>champion, challenger"]
    R --> O
    O --> D["API, dashboard, Prometheus + Grafana<br/>Prefect, Docker Compose"]
    H["Sổ cấp phát của bệnh viện<br/>(nét đứt: chưa có dữ liệu)"] -.-> V
```

- **Pipeline phát triển model** (`configs/public/zenodo_daily.yaml`): backtest rolling-origin trên 2019, train lại mỗi 30 ngày, chỉ dùng dữ liệu trước ngày được dự báo. Gói code đi kèm dataset chia train/test ngẫu nhiên 70/30 (ngày test xen giữa ngày train); không làm theo vì như vậy model được train bằng dữ liệu tương lai.
- **Vòng lặp mỗi đêm** (`configs/public/ops_zenodo_daily.yaml`): mỗi đêm T nhận số thật của ngày T−1, chấm điểm, giám sát, quyết định train lại, rồi dự báo cho ngày T. Trạng thái lưu trong kho SQLite giữa các đêm; dừng giữa chừng rồi chạy tiếp cho kết quả giống hệt chạy liền (có test).
- **Đầu ra:** trung vị (dự báo chính) và khoảng dự báo 80% (phân vị 0,1 và 0,9). Không đề xuất lượng đặt hàng.
- **Cách chấm:** pinball loss trung bình trên 3 phân vị, đơn vị như dữ liệu. Chấm cả trung vị lẫn khoảng, và là proper scoring rule. Không dùng công thức chi phí của bài báo gốc vì hệ số chi phí do tác giả đặt.
- **Quy tắc giám sát:** điểm 28 ngày gần nhất quá cao so với năm validation; độ phủ của khoảng quá thấp; phân bố nhu cầu đổi (PSI mỗi 7 ngày, ngưỡng 0,1 / 0,25 theo Siddiqi 2006).
- **Train lại:** theo lịch hoặc khi có cảnh báo nghiêm trọng về sai số / độ phủ. Ứng viên phải qua quality gate (chấm trên các ngày champion chưa thấy lúc train), rồi chạy shadow song song với champion trước khi được thay.
- **Demo:** dashboard ghi rõ dữ liệu là của bệnh viện Zenodo, không phải của bệnh viện trong khóa luận.

## 3. Các bước đã làm

- **29/11.** Pipeline phiên bản 1 trên Zenodo: đọc, kiểm tra dữ liệu, feature, backtest theo thời gian, MLflow. Bước kiểm tra dữ liệu dừng pipeline vì cột thứ lệch một ngày; đã sửa ở bước đọc.
- **29/11–01/12.** Thêm feature ngày lễ Trung Quốc, dự báo phân vị, ETS và SARIMA. Chạy cùng pipeline trên dữ liệu Malaysia bằng một file cấu hình khác, không sửa code.
- **29/11.** Vòng lặp vận hành mỗi đêm: registry, giám sát, train lại, quality gate, shadow, API.
- **03–04/12.** Phân tích dataset Zenodo, Malaysia, Ghana; đọc toàn văn 8 bài liên quan. Xác nhận dữ liệu Zenodo là của một bệnh viện ở Nam Ninh.
- **04/12.** Đóng gói: Docker Compose (bộ lập lịch Prefect, API, dashboard, MLflow, Prometheus, Grafana). Đã viết cấu hình CI/CD, chưa chạy lần nào.
- **02–05/12.** Định dạng file cho sổ cấp phát viết tay của bệnh viện (data contract 0.3) và bộ sinh dữ liệu giả cùng định dạng.
- **06/12.** Bỏ dữ liệu giả và kết quả trên đó: các "chế phẩm" trong dữ liệu giả chỉ là chuỗi Zenodo nhân tỷ lệ tự đặt cộng nhiễu. Bỏ công thức chi phí của bài báo. Vòng lặp chuyển sang dự báo trung vị + khoảng 80%. Sửa hai lỗi: ngày được điền từng được dùng làm nhãn khi train; quality gate có thể chấm champion trên chính dữ liệu nó đã train.
- **06/12.** Cải tiến vòng lặp bằng cách cho thời gian chạy qua từng đêm trên năm dev 2018, kiểm tra trên 2019 (mục 5).

## 4. Backtest năm 2019

Dự báo 1 ngày tới, train lại mỗi 30 ngày, chỉ dùng dữ liệu trước ngày được dự báo. Cấu hình `configs/public/zenodo_daily.yaml`, kết quả `reports/public-zenodo-daily/`.

**WAPE (sai bao nhiêu % tổng nhu cầu)**

| Model | Tổng | Thường | Cấp cứu |
|---|---|---|---|
| Hôm qua | 20,5% | 20,4% | 122% |
| Trung bình 7 ngày | 19,3% | 19,3% | 105% |
| ETS | 18,0% | 18,0% | 102% |
| Gradient boosting | 18,1% | 18,4% | 119% |
| Gradient boosting, trung vị | 17,8% | 17,8% | 100% |

- Với tổng: ETS và gradient boosting ngang nhau, hơn trung bình 7 ngày khoảng 1,2–1,5 điểm phần trăm.
- Cấp cứu năm 2019: 47% số ngày bằng 0, trung vị 1 đơn vị. Model trung vị dự báo 0 mọi ngày (WAPE 100%), nên không dự báo được theo ngày. Demo chỉ dùng tổng.
- Khoảng 80% của gradient boosting chỉ chứa số thật ở 68% số ngày (trung bình 7 ngày + phân vị sai số: 76%): khoảng quá hẹp.

## 5. Cải tiến vòng lặp bằng cách cho thời gian chạy qua từng đêm

Vòng lặp được chạy lại từng đêm trên các ngày thật (replay), đúng như khi vận hành: mỗi đêm chỉ biết dữ liệu đến hôm qua. Không có dữ liệu mô phỏng hay kịch bản tự tạo. Mọi thông số mới được chọn trên **năm dev 2018** (cấu hình `configs/public/ops_zenodo_dev2018.yaml`, giống hệt bản chính, chỉ lùi một năm; có test kiểm tra). Sau đó chạy **một lần** trên **năm test 2019**. Kết quả: `reports/ops-public-zenodo-dev2018/` và `reports/ops-public-zenodo/`; script: `notebooks/06`–`10`.

### 5.1 Trước khi cải tiến (replay 2019, commit `2d40eee`)

- Pinball 4,81 đơn vị/ngày, bằng đúng khi giữ nguyên model đầu năm (4,81). Model chỉ được thay một lần (20/12).
- Khoảng 80% chứa số thật ở 81% số ngày, nhưng năm validation 2018 chỉ 64%.
- 13 cảnh báo, 7 mức nghiêm trọng.
- Sáu thông số của vòng lặp ghi "CHƯA CÓ CĂN CỨ" (đặt tay).

### 5.2 Dự báo thấp hơn thực tế

Nhu cầu tăng đều 43% trong 4 năm. Trung vị dự báo thấp hơn thực tế trung bình 5,5 đơn vị/ngày năm 2018 nếu không bao giờ train lại, 2,9 nếu train lại mỗi 30 ngày, và 4,4 trong backtest 2019. Model dạng cây không ngoại suy được mức cao hơn mọi mức đã thấy lúc train. Hiệu chỉnh khoảng ở 5.5 không sửa được lệch này. **Chưa sửa**, ghi ở mục 7.

### 5.3 Bao lâu train lại một lần (chọn trên 2018)

Backtest cùng model trên 2018, chỉ khác khoảng train lại:

| Train lại | Không bao giờ | 180 ngày | 90 ngày | 30 ngày |
|---|---|---|---|---|
| Pinball | 4,41 | 4,37 | 4,37 | 4,35 |

Có lịch thì tốt hơn không có. Giữa 30, 90 và 180 ngày chênh dưới 0,4%, nên **giữ 90 ngày** (ít lần train hơn). Cả vòng lặp năm 2018 (lịch 90 ngày + train lại khi có cảnh báo, qua gate và shadow) đạt 4,21, tốt hơn giữ nguyên model đầu năm (4,42) 4,7%. Năm 2019 thì không có khác biệt (5.1), và backtest train lại mỗi 30 ngày còn kém hơn (4,92). Lợi ích của việc train lại thay đổi theo năm.

### 5.4 Ngưỡng cảnh báo (chọn trên 2018)

- Ngưỡng cũ (điểm 28 ngày > 1,5 × mức tham chiếu; độ phủ < tham chiếu − 0,15) nằm **trong** dao động bình thường: chính năm validation 2017 đã vượt ở 31 và 46 ngày.
- Nhưng trên 2018, các lần train lại do chính ngưỡng đó kích hoạt lại làm model tốt hơn. So 4 cách đặt ngưỡng kích hoạt train lại bằng cách chạy cả vòng lặp năm 2018:

| Ngưỡng kích hoạt train lại | Pinball 2018 | Số lần thay model |
|---|---|---|
| 1,5× và 0,15 (cũ) | **4,21** | 4 |
| Phân vị 0,95 dao động năm validation | 4,27 | 2 |
| Lớn nhất dao động năm validation | 4,38 | 1 |
| Chỉ train lại theo lịch | 4,38 | 1 |

- **Đổi thành hai mức.** Vượt 1,5× / 0,15: WARNING, đủ để train lại (rẻ, vì gate và shadow chặn model kém). Vượt mọi cửa sổ 28 ngày của năm validation (đo lúc bootstrap, như giới hạn kiểm soát trong kiểm soát quá trình bằng thống kê): CRITICAL, cần người xem. Lịch sử model không đổi so với bản cũ.
- Kết quả: năm 2018, cảnh báo nghiêm trọng về sai số / độ phủ giảm từ 10 xuống 1. Năm 2019 (test) giảm từ 2 xuống 1 (13/12, ngưỡng 1,94× đo trên validation 2018). Cảnh báo PSI không đổi cách đặt ngưỡng.

### 5.5 Hiệu chỉnh khoảng dự báo (chọn trên 2018)

- Thêm một lớp hiệu chỉnh khi phục vụ: nới hoặc thu hai cận theo mức trượt của 56 ngày gần nhất (conformalized quantile regression, Romano và cộng sự 2019, cửa sổ trượt). Model, gate, shadow và giám sát vẫn dùng khoảng gốc, nên lịch sử model không đổi (có test).
- Chọn trên 2018 trong 25 cách (cửa sổ 28–365 ngày; có hoặc không tự chỉnh mức theo adaptive conformal inference, Gibbs & Candès 2021). Cách nào cũng giảm pinball (4,21 → 4,11–4,20). Thấp nhất: cửa sổ 56 ngày, không tự chỉnh mức.

| | Pinball, khoảng gốc | Pinball, khoảng đã hiệu chỉnh | Độ phủ gốc | Độ phủ đã hiệu chỉnh |
|---|---|---|---|---|
| 2018 (dev) | 4,21 | **4,11** | 67% | 80% |
| 2019 (test) | 4,81 | 4,84 | 81% | 82% |

- **Trên năm test, hiệu chỉnh không giúp**, kém 0,7%. Khoảng gốc của model năm 2019 đã gần đúng 80%, nên không còn gì để sửa.
- Phần kém nằm ở tháng 1–2. Lớp hiệu chỉnh được khởi động bằng sai số của năm validation 2018, lấy từ backtest train lại mỗi 30 ngày. Các model đó có khoảng hẹp hơn champion, nên đầu năm khoảng bị nới quá rộng (độ phủ 92%). Từ tháng 3 đến tháng 12, độ phủ 79,6%, điểm ngang khoảng gốc (4,55 so với 4,54).
- Cách khởi động khác (chờ đủ 56 ngày sai số của chính champion) chưa thử. Thử trên 2019 rồi chọn thì là chọn theo năm test, nên để lại.

### 5.6 Quyết định promote / reject có đúng không

Nhìn lại 90 ngày sau mỗi lần kết thúc shadow, so hai model trên đúng các ngày đó: quyết định của shadow khớp với 90 ngày sau ở 4/5 lần (2018) và 3/4 lần (2019); một trong số đó (20/12/2019) chỉ còn 12 ngày để so. Shadow có vẻ có ích, nhưng 7/9 là bằng chứng yếu: đoán ngẫu nhiên cũng đúng từ 7/9 lần trở lên với xác suất khoảng 9%. Năm 2019, ba ứng viên qua quality gate (28 ngày trước đó) đều bị shadow loại, và shadow đúng ở 2 trong 3 lần: cửa sổ gate mới là chỗ còn nghi vấn.

### 5.7 Tóm tắt

| Thông số | Trước | Sau | Căn cứ |
|---|---|---|---|
| Lịch train lại | 90 ngày, chưa có căn cứ | 90 ngày | Backtest 2018 (5.3) |
| Ngưỡng kích hoạt train lại | 1,5× / 0,15, chưa có căn cứ | Giữ, mức WARNING | So 4 cách trên 2018 (5.4) |
| Ngưỡng báo người | như trên | Lớn nhất dao động năm validation | Đo lúc bootstrap (5.4) |
| Khoảng hiển thị | khoảng gốc | Hiệu chỉnh cửa sổ 56 ngày | Chọn trên 2018; trên 2019 không giúp (5.5) |
| Shadow 14 ngày | chưa có căn cứ | Giữ | Khớp 7/9 lần khi nhìn lại, bằng chứng yếu (5.6) |
| Cửa sổ gate 28 ngày, giãn cách train lại 14 ngày, dung sai gate 5% | chưa có căn cứ | Chưa có căn cứ | Chưa thử; gate bị shadow lật lại 3/3 lần năm 2019 (5.6) |

## 6. Khi có dữ liệu bệnh viện

- Đường dữ liệu: sổ cấp phát → data contract 0.3 (tài liệu 11) → cùng pipeline và vòng lặp.
- Sao chép `configs/templates/real_ops.example.yaml` thành `configs/hospital_ops.yaml` (git bỏ qua). Lệnh `python -m bloodcast.profiles check` bảo đảm cách chấm, model, phân vị, quy tắc giám sát, hiệu chỉnh và train lại giống hệt bản Zenodo. Chỉ phần dữ liệu và tên hiển thị được khác.
- Kết quả chỉ ghi vào `data/private_reports/`.

## 7. Chưa làm, chưa chắc chắn

- Dự báo thấp hơn thực tế khi nhu cầu tăng đều (5.2).
- Cách khởi động lớp hiệu chỉnh (5.5).
- Chỉ có một năm dev; các lựa chọn ở mục 5 dựa trên một năm.
- Giãn cách train lại 14 ngày và dung sai gate 5% chưa có căn cứ.
- Đơn vị của D1/D2 (túi hay đơn vị điều trị): cần hỏi tác giả bài báo.
- Lịch nghỉ lễ Việt Nam; dự báo theo tháng / theo chu kỳ đặt máu; chép sổ viết tay (OCR).
- Docker trên máy chủ vẫn chạy bản cũ; CI/CD chưa chạy lần nào.
- Có thể thêm bộ dữ liệu thứ hai cho phần MLOps: số người hiến máu theo ngày của Malaysia (data.gov.my, CC BY 4.0, 21 năm, có cú sốc COVID-19 năm 2020). Đó là nguồn cung, không phải nhu cầu.

---

## Ghi chú buổi họp

- Dùng dữ liệu công khai + dữ liệu mô phỏng làm kết quả chính là được.
- Ảnh sổ có thể xin được nhưng có thể không kịp; chép sổ bằng OCR.
- Dự báo theo ngày hay theo chu kỳ đặt máu: chưa quyết, chờ có đủ dữ liệu.
- Bệnh viện hiện chỉ mua máu để giữ tồn kho ở mức ngưỡng. Chưa thêm điều kiện về đặt dư vào quality gate; cần hỏi mức ngưỡng của từng chế phẩm.
- *Sau buổi họp (06/12):* nhóm bỏ kết quả trên dữ liệu mô phỏng; mọi kết quả trong báo cáo này chỉ dùng dữ liệu Zenodo.
