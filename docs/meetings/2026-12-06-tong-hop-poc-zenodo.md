# Báo cáo PoC: khảo sát dữ liệu, phân tích Zenodo, kiến trúc ML + MLOps và các giả định

> **Ngày:** 06/12/2026 · **Phạm vi:** bản chạy thử minh họa trên dữ liệu công khai Zenodo 14651033 (CC BY 4.0). **Không chứa số liệu hay thông tin định danh của bệnh viện.**
> **Tài liệu liên quan:** [tài liệu 07](../notes/07-kien-thuc-he-thong-va-mlops.md) · [tài liệu 13](../notes/13-tong-quan-dataset-zenodo-va-bai-bao.md) · [tài liệu 14](../notes/14-phan-tich-dataset-cong-khai.md) · [tài liệu 16](../notes/16-he-thong-v4-devops.md)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Các từ đã giải thích ở `docs/notes/` và báo cáo trước không nhắc lại.

### Học thuật và dữ liệu y tế
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Credentialing | | Quá trình PhysioNet xác minh danh tính và mục đích nghiên cứu trước khi cấp quyền tải dữ liệu y tế hạn chế (như MIMIC-IV) |
| DUA | Data Use Agreement | Thỏa thuận sử dụng dữ liệu: cam kết không chia sẻ lại dữ liệu và không tìm cách nhận diện bệnh nhân |

---

## 1. Khảo sát dữ liệu thực tế và lý do chọn Zenodo

Hiện không có bộ dữ liệu công khai nào về nhu cầu máu của bệnh viện tại Việt Nam. Trước khi chốt dữ liệu cho PoC, nhóm đã khảo sát 7 nguồn dữ liệu công khai liên quan đến máu:

| Nguồn dữ liệu | Nội dung | Độ chi tiết & độ dài | Giấy phép / Vấn đề | Quyết định |
|---|---|---|---|---|
| **Zenodo 14651033** | Nhu cầu tiểu cầu (1 bệnh viện ở Nam Ninh) | Theo ngày, 4 năm (`1.460` ngày) | CC BY 4.0, không thông tin bệnh nhân | **Chọn làm dữ liệu PoC chính** |
| **Malaysia (`data.gov.my`)** | Lượt hiến máu (toàn quốc, 13 bang, 22 cơ sở) | Theo ngày, 21 năm (`7.606` ngày) | CC BY 4.0 (file tổng) | **Chỉ dùng thử độ tổng quát** (là nguồn cung, không phải nhu cầu) |
| **Ghana (Tema General Hospital)** | Tổng nhu cầu máu (1 bệnh viện) | Theo tháng, `93` tháng (thiếu `14%`) | Không ghi giấy phép | **Không dùng cho vòng lặp ngày** (dữ liệu tháng ngắn, thiếu nhiều) |
| **Madhya Pradesh (GitHub)** | Cấp phát máu | Theo ngày (~8 tháng) | Không giấy phép, **lộ tên và mã bệnh nhân thật** | **Loại** (vi phạm quyền riêng tư) |
| **Kaggle (`blood-demand-dataset`)** | Nhu cầu máu | Không truy cập được (`404`) | Dữ liệu giả lập | **Loại** |
| **GitHub (`BloodBank-AI`)** | Nhu cầu / tồn kho | Không có file CSV trong repo | Tự ghi không phải dữ liệu thật | **Loại** |
| **MIMIC-IV** | Dữ liệu lâm sàng ICU (Mỹ) | Theo sự kiện | Phải xin quyền (`CITI`, credentialing, DUA) | **Dự phòng** |

**Vì sao chọn Zenodo cho PoC:**
- Là bộ dữ liệu **nhu cầu thật, theo ngày, nhiều năm của một bệnh viện** duy nhất vừa có giấy phép mở (CC BY 4.0), vừa không chứa thông tin bệnh nhân.
- Đúng chế phẩm **tiểu cầu** (hạn dùng ngắn 5–7 ngày), phù hợp để minh họa bài toán dự báo theo ngày.
- Có bài báo gốc (Liang và cộng sự, 2026) để đối chiếu phương pháp. Nhóm cũng bỏ toàn bộ dữ liệu mô phỏng (chế phẩm tự tạo bằng tỷ lệ cố định) để PoC chỉ chạy trên số liệu thật.

---

## 2. Phân tích bộ dữ liệu Zenodo 14651033

### 2.1 Nguồn gốc và cấu trúc dữ liệu (`All16-19_feature+demand.csv`, 1.460 dòng × 28 cột)
- Dữ liệu là nhu cầu tiểu cầu theo ngày của một bệnh viện ở Nam Ninh (Trung Quốc), `01/01/2016` → `31/12/2019`, trích từ hồ sơ trung tâm máu khu vực.
- Gồm 2 cột nhu cầu (`D1` cấp cứu, `D2` thường), 3 cột thời tiết trong ngày (`MaxTemp`, `MinTemp`, `rainy`) và các cột `0/1` cho thứ (`Monday`–`Sunday`), tháng (`January`–`December`), năm (`Y2016`–`Y2019`).
- **Hai lỗi dữ liệu gốc đã phát hiện và sửa:** file chính không có cột ngày và cột thứ bị đặt tên lệch +1 ngày (`Monday` thực chất là Chủ nhật); đồng thời thiếu đúng ngày `01/03/2019`. Sau khi dựng lại trục ngày và đối chiếu 2 file phụ có cột ngày trong gói (`All17-19`, `All2019`), toàn bộ `1.460` dòng khớp 100%.
- Dataset và bài báo gốc không ghi rõ `D1`/`D2` đếm theo túi hay đơn vị điều trị, nên gọi thống nhất là **"đơn vị"**.

### 2.2 Thống kê cơ bản và 4 đặc điểm chính

| Chuỗi | Trung bình (đơn vị/ngày) | SD | Trung vị | P95 | Max | Tỷ lệ ngày = 0 |
|---|---|---|---|---|---|---|
| `D1` cấp cứu | 0,92 | 1,48 | 0 | 4 | 12 | 55,9% (1,33% tổng) |
| `D2` thường | 68,70 | 21,64 | 67 | 104 | 207 | 0% |
| Tổng (`D1 + D2`) | 69,63 | 21,85 | 68 | 105 | 208 | 0% |

- **Xu hướng tăng mạnh:** tổng nhu cầu tăng **43%** trong 4 năm (`57,9 → 66,1 → 72,1 → 82,6` đơn vị/ngày, khoảng +13%/năm).
- **Cấp cứu quá thưa:** `D1` chỉ chiếm 1,33% tổng và 47% số ngày năm 2019 bằng 0 → dự báo điểm theo ngày không hữu ích, nên demo chỉ chạy trên chuỗi tổng (`platelet_total`).
- **Ảnh hưởng lịch và Tết:** cuối tuần không giảm rõ (thứ Hai 65,8 · thứ Năm cao nhất 74,3 · Chủ nhật 68,1); Tết Nguyên Đán làm nhu cầu giảm **46–54%** (một số năm tăng vọt 7 ngày trước Tết).
- **Tín hiệu dự báo:** nhu cầu hôm qua (`lag 1`, tự tương quan `0,55`) là tín hiệu mạnh nhất; thời tiết hầu như không liên quan (tương quan ≤ `0,09`).

---

## 3. Kiến trúc và quy trình triển khai pipeline ML + MLOps

### 3.1 Kiến trúc tổng thể

```mermaid
flowchart LR
    Z["Dữ liệu Zenodo (công khai)"] --> IV["Đọc & kiểm tra dữ liệu"]
    H["Sổ cấp phát bệnh viện (chưa có dữ liệu)"] -.-> IV
    IV --> ML["Pipeline ML offline (feature, backtest)"]
    IV --> OPS["Vòng lặp MLOps mỗi đêm"]
    ML --> REG["MLflow (thí nghiệm & registry)"]
    OPS <--> REG
    OPS --> DB["Kho trạng thái SQLite"]
    DB --> API["FastAPI (chỉ đọc)"]
    API --> UI["Dashboard Streamlit"]
    API --> MON["Prometheus & Grafana"]
```

- Toàn bộ hệ thống đóng gói bằng Docker Compose (8 dịch vụ) chạy theo lịch Prefect; các cổng chỉ mở nội bộ `127.0.0.1` và khóa thư viện trong [`requirements.lock.txt`](../../requirements.lock.txt).
- Dữ liệu bệnh viện thật đi vào cùng pipeline qua data contract 0.3, kết quả bị cách ly vào `data/private_reports/`, và `bloodcast.profiles check` ép cấu hình thật dùng chung quy tắc đánh giá với bản Zenodo.

### 3.2 Quy trình xử lý dữ liệu, tạo feature và backtest offline

```mermaid
flowchart LR
    RAW["CSV gốc"] --> FIX["Dựng ngày & sửa lệch thứ"]
    FIX --> VAL["Kiểm tra tự động (lỗi nặng dừng)"]
    VAL --> IMP["Điền ngày thiếu để giữ mạch lag"]
    IMP --> FEAT["Tạo feature (1 hàm cho cả train & dự báo)"]
    FEAT --> BT["Backtest cuốn chiếu theo thời gian"]
    BT --> EVAL["So sánh baseline & model (WAPE, pinball, độ phủ)"]
```

- Ngày thiếu `01/03/2019` chỉ được điền (cùng thứ tuần trước) để giữ mạch tính `lag`, không dùng làm nhãn train và không tính điểm.
- Hàm [`build_features`](../../src/bloodcast/features.py) dùng chung cho cả train và dự báo: `lag` (`1, 2, 3, 7, 14, 28`), trung bình/độ lệch trượt `7` và `28` ngày (dịch 1 ngày), lịch & ngày lễ Trung Quốc ([`holidays_cn.yaml`](../../configs/holidays_cn.yaml)), và thời tiết ngày `t−1` (tránh rò rỉ dữ liệu).
- Backtest cuốn chiếu (`2016–2018` train, `2019` test, train lại mỗi 30 ngày) — tránh lỗi chia ngẫu nhiên 70/30 trong gói code bài báo gốc.
- Đầu ra là **trung vị + khoảng dự báo 80%** (`q0.10 / q0.50 / q0.90`), chấm bằng WAPE, pinball loss (trung bình 3 phân vị) và độ phủ thật; đối chiếu `gradient_boosting` với các baseline (`naive`, `seasonal_naive`, `moving_average_7`, `ets`).

### 3.3 Vòng lặp vận hành mỗi đêm (MLOps)

```mermaid
flowchart TD
    S1["1. Nhận số thật hôm qua & chấm pinball, độ phủ"] --> S2["2. Giám sát 28 ngày & PSI 56 ngày"]
    S2 -->|"PSI đổi"| W1["Chỉ cảnh báo (không train lại)"]
    S2 -->|"Vượt đỉnh năm validation"| C1["Cảnh báo CRITICAL (báo người)"]
    S2 -->|"Đủ 90 ngày hoặc WARNING (1,5x / -0,15)"| S3["3. Train ứng viên mới"]
    S3 --> G1{"4. Quality gate 28 ngày (ngoài tập train)"}
    G1 -->|"Trượt"| K1["Giữ champion cũ"]
    G1 -->|"Đạt"| SH["5. Chạy shadow 14 ngày"]
    SH -->|"Thắng champion"| PR["Promote làm champion mới"]
    SH -->|"Thua"| K1
    PR --> F1["6. Dự báo ngày mai (trung vị + khoảng 80%)"]
    K1 --> F1
    F1 --> CAL["7. Hiệu chỉnh khoảng hiển thị (CQR 56 ngày)"]
    CAL --> OUT["Lưu SQLite -> API & Dashboard"]
```

- Tách riêng **năm dev 2018** (chọn thông số vòng lặp) và **năm test 2019** (chạy kiểm tra một lần) để tránh tự "chọn theo đề".
- Tách cảnh báo thành hai mức: `WARNING` kích hoạt train lại tự động (an toàn vì gate + shadow chặn model kém); `CRITICAL` (vượt đỉnh dao động năm validation) mới báo người để tránh báo động giả. PSI chỉ để cảnh báo.
- Lớp hiệu chỉnh CQR 56 ngày chỉ nới/thu khoảng hiển thị cho người dùng, không ảnh hưởng việc chọn model; Prometheus giám sát tình trạng tác vụ chạy đêm (`NightlyRunMissing`).

### 3.4 Kết quả chạy thử minh họa (trên dữ liệu công khai Zenodo)

> **Lưu ý:** Các số liệu dưới đây chỉ mang tính **minh họa** cách pipeline và vòng lặp vận hành trên dữ liệu công khai Zenodo, **không phải** kết quả hay độ chính xác cho bệnh viện trong khóa luận.

**Backtest 1 ngày năm 2019** ([`reports/public-zenodo-daily/metrics.md`](../../reports/public-zenodo-daily/metrics.md), `364` ngày):

| Chuỗi | Model | Loại đầu ra | MAE (đơn vị) | MASE | WAPE |
|---|---|---|---|---|---|
| `platelet_total` | `naive` | điểm | 16,912 | 0,964 | 20,5% |
| `platelet_total` | `seasonal_naive` | điểm | 21,739 | 1,239 | 26,3% |
| `platelet_total` | `moving_average_7` | điểm | 15,940 | 0,909 | 19,3% |
| `platelet_total` | `ets` | điểm | 14,877 | 0,848 | 18,0% |
| `platelet_total` | `gradient_boosting` | điểm | 14,951 | 0,852 | 18,1% |
| `platelet_total` | `gradient_boosting_q50` | trung vị (`q0.50`) | 14,738 | 0,840 | 17,8% |
| `platelet_regular` | `ets` | điểm | 14,644 | 0,841 | 18,0% |
| `platelet_regular` | `gradient_boosting_q50` | trung vị (`q0.50`) | 14,459 | 0,830 | 17,8% |
| `platelet_emergency` | `ets` | điểm | 1,246 | 1,078 | 102,1% |
| `platelet_emergency` | `gradient_boosting_q50` | trung vị (`q0.50`) | 1,220 | 1,056 | 100,0% |

**Vòng lặp mỗi đêm — năm dev 2018 và năm test 2019** ([`dev2018/summary.json`](../../reports/ops-public-zenodo-dev2018/summary.json), [`ops-public-zenodo/summary.json`](../../reports/ops-public-zenodo/summary.json), [`decision_hindsight.csv`](../../reports/ops-public-zenodo/decision_hindsight.csv)):

| Chỉ số | Năm dev 2018 (`364` ngày) | Năm test 2019 (`363` ngày) |
|---|---|---|
| Pinball gốc (`live` / `static`) | **4,21** / 4,42 (−4,7%) | **4,81** / 4,81 (backtest 30 ngày: 4,92) |
| Pinball khoảng phục vụ | **4,11** | **4,84** (từ tháng 3–12: 4,55 vs 4,54) |
| Độ phủ gốc → khoảng phục vụ | 67,0% → **79,7%** | 80,7% → **81,5%** (tháng 1–2 bị nới lên 92%) |
| Sự kiện model | 4 promote, 1 reject, 3 trượt gate | 1 promote (20/12), 3 reject, 1 trượt gate |
| Đối chiếu shadow sau 90 ngày | Khớp 4/5 lần | Khớp 3/4 lần (loại đúng 2/3 ứng viên qua gate) |
| Cảnh báo (`CRITICAL` / `WARNING`) | 4 / 12 (sai số `CRITICAL` giảm 10 → 1) | 6 / 5 (sai số `CRITICAL` giảm 2 → 1) |

- `gradient_boosting` ngang `ets` (~18% WAPE); model cây dự báo thấp hơn thực tế 2,9–5,5 đơn vị/ngày trên xu hướng tăng 43%.
- Lợi ích train lại thay đổi theo năm: giúp rõ trên 2018 (−4,7% pinball), nhưng trên 2019 giữ model đầu năm ngang bằng và tốt hơn train lại mỗi 30 ngày.
- Hiệu chỉnh khoảng 56 ngày sửa tốt độ phủ trên 2018 (`67,0% → 79,7%`), nhưng kém 0,7% trên 2019 vì khởi động từ sai số backtest 2018 làm tháng 1–2 bị nới quá rộng.

---

## 4. Các giả định của PoC và đối chiếu với khảo sát bệnh viện

### 4.1 Giả định của PoC so với thực tế đã ghi nhận qua khảo sát nghiệp vụ

| Giả định trong PoC (Zenodo) | Thực tế ghi nhận qua khảo sát bệnh viện | Hệ quả khi triển khai thật |
|---|---|---|
| Dự báo theo ngày độc lập, không mang tồn kho | Bệnh viện đặt máu theo chu kỳ giao định kỳ vài lần/tuần (khoảng cách giữa các đợt không đều, dài hơn qua cuối tuần), kiểm tra tủ rồi đặt bù lên cơ số cố định | Cần cân nhắc bài toán theo chu kỳ đặt máu hoặc theo tháng thay vì cộng dự báo từng ngày |
| Cân bằng thiếu / hủy tiểu cầu theo ngày | Hầu như không có máu hủy (bảo quản theo nguyên tắc hạn gần dùng trước và lượng dùng lớn); tiểu cầu không trữ dài ngày mà đặt cấp cứu khi cần và luôn về kịp | Bài toán thực tế không phải giảm hủy tiểu cầu theo ngày, mà là lập kế hoạch nhu cầu/tồn kho cho các chế phẩm chính |
| Số ghi nhận = nhu cầu thật (không bị cắt ngọn) | Một tỷ lệ lớn máu dự trù cho ca mổ không dùng tới và trả về kho | Biến mục tiêu phải là lượng đã xuất kho hoặc đã truyền thực tế, không dùng lượng dự trù; nhật ký cần tách rõ xuất và trả |
| Chuỗi tăng đều, không có cú sốc dịch bệnh | Giai đoạn COVID-19 làm giảm mạnh số ca mổ và lượng dùng máu (điểm gãy cấu trúc); nhu cầu giữa các tháng dao động mạnh trong khi cơ số giữ cố định quanh năm | Khi có dữ liệu nhiều năm của bệnh viện, cần gắn cờ COVID (hoặc loại giai đoạn dịch) và khai thác biến động theo tháng |
| Nhãn thực tế có ngay vào tối hôm sau | Dữ liệu lịch sử nằm trên sổ sách giấy, cần phê duyệt, chụp ảnh, số hóa (OCR) và đối chiếu dòng tổng | Độ trễ cập nhật nhãn phụ thuộc quy trình số hóa; không giả định tự động có số liệu mỗi đêm |
| `D1 + D2` cùng đơn vị và dùng lịch lễ Trung Quốc | Đơn vị gốc của Zenodo chưa rõ; bệnh viện Việt Nam chịu ảnh hưởng lịch nghỉ lễ Việt Nam và đặc thù địa phương | Khai báo rõ đơn vị trong cấu hình thật, tạo `configs/holidays_vn.yaml`, không suy diễn đặc điểm Nam Ninh sang bệnh viện mình |

### 4.2 Giả định kỹ thuật của model và vòng lặp MLOps

| Giả định kỹ thuật | Lý do trong PoC | Giới hạn cần lưu ý |
|---|---|---|
| Dùng khoảng dự báo 80% thay cho 95% | Với ~3 năm train, mỗi đuôi 10% (~109 ngày) ước lượng ổn định hơn đuôi 2,5% (~27 ngày) | Khoảng gốc của model cây vẫn hẹp hơn danh nghĩa, cần đo độ phủ thực tế |
| Giữ tham số `gradient_boosting` cố định, chưa tune | Tránh tune theo năm test 2019 | Model cây không ngoại suy được xu hướng tăng (dự báo thấp hơn 2,9–5,5 đơn vị/ngày) |
| Chọn thông số vòng lặp mới trên duy nhất năm dev `2018` | Giữ `2019` làm tập kiểm tra cuối độc lập | Một năm dev chưa đại diện cho mọi biến động dài hạn |
| Giữ `min_days_between = 14` ngày, `gate.tolerance = 5%` và ngưỡng PSI `0,10 / 0,25` | Đặt theo kinh nghiệm và quy ước chung (Siddiqi 2006) | Chưa có căn cứ định lượng riêng cho dữ liệu nhu cầu máu |
| Khởi động lớp hiệu chỉnh CQR từ sai số năm validation | Tránh trạng thái rỗng ở những tuần đầu vận hành | Nếu khoảng gốc đầu năm đã đủ rộng (như đầu 2019), khoảng tháng 1–2 bị nới quá mức |
| Đầu vào bệnh viện theo data contract 0.3 và lưu kho SQLite | Khớp cấu trúc sổ viết tay và quy mô một bệnh viện | Cần đối chiếu lại cột thực tế khi nhận được ảnh sổ thật |
