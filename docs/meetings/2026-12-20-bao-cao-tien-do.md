# Báo cáo tiến độ 07/12 – 23/12/2026

Bản đầu lập ngày 20/12/2026, cập nhật ngày 23/12/2026. Thay đổi chính so với bản đầu: mô hình khởi đầu chuyển từ `HistGBDT` sang `Ridge + ResQ`, các biến thời tiết bị bỏ, các nghiên cứu 2018 được chạy lại, và lần chạy 2019 theo giao thức cố định đã xong. Bản ngày 20/12 xem lại được bằng `git show a2396bf:docs/meetings/2026-12-20-bao-cao-tien-do.md`.

## Minh họa khi bảo vệ

Hệ thống dùng dữ liệu nhu cầu tiểu cầu công khai Zenodo 14651033. Năm 2018 dùng để phát triển, năm 2019 là lần chạy Production. Cả hai là phát lại dữ liệu lịch sử, mỗi đêm mất 20 giây. Dự báo chỉ dùng để tham khảo nhu cầu.

| Giao diện | Người dùng | Nội dung cần xem |
|---|---|---|
| **Trang dự báo (Streamlit)** | Nhân viên bệnh viện | Dự báo ngày 31/12/2019: 85,9, khoảng 56,9–120,3. Số thực tế đến 30/12 và liên kết sang Grafana. |
| **Grafana, Operations · Prod** | Người giám sát | Sai số, độ phủ, cảnh báo, thời gian chạy từng đêm của năm 2019. Trang chỉ đọc. |
| **MLflow Production** | Người giám sát, kỹ sư ML | Bảy phiên bản mô hình của năm 2019, bằng chứng của từng lần promote và reject. `champion` là v5, `challenger` là v7. |
| **MLflow bàn làm việc** | Kỹ sư ML | Trong `zenodo-2018-policies`, chọn **Views → Chính sách** để đối chiếu Bảng 3.3. |
| **Prefect** | Người bảo trì | Lượt chạy và nhật ký từng đêm, các tác vụ kiểm chứng, rollback, tạm dừng. |

Khi mở Grafana, khoảng ngày phải nằm trong năm 2019. Chọn khoảng "30 ngày gần nhất" thì biểu đồ trống, vì dữ liệu mang ngày của năm 2019.

## 1. Tiến độ thực hiện

### 1.1. Dữ liệu và quản lý phiên bản

- **Pipeline thời tiết và DVC trên Cloudflare R2 (07/12, đã commit):** Xây dựng luồng thu thập dữ liệu thời tiết TP.HCM từ Open-Meteo (lịch sử, hiện tại và dự báo) và quản lý 5 năm dữ liệu bằng DVC trên Cloudflare R2, tách remote riêng cho dữ liệu bệnh viện đã ẩn danh để không đi vào Git hay Docker image.
- **Bỏ thời tiết khỏi mô hình (22/12):** Ba cột thời tiết không còn trong cấu hình chạy công khai (Mục 4).

### 1.2. Phân tích và lựa chọn mô hình

- **EDA, đánh giá feature tiềm năng và bổ sung các họ model khác nhau (13–19/12):** Xây dựng bộ notebook phân tích (`notebooks/eda.ipynb`, `predictor_screening.ipynb`, `predictor_selection.ipynb`) và CLI `notebooks/freeze_predictors.py` theo hướng Motamedi et al. (2024): đánh giá từng đặc trưng độc lập trước khi kiểm tra tác động có điều kiện khi ghép nhóm, đồng thời tách riêng dịp Tết với các ngày lễ thường.
- **Mở rộng sang 7 họ mô hình:** Bên cạnh `Lasso + ResQ` và `HistGBDT`, nhóm bổ sung `Ridge + ResQ`, `ElasticNet + ResQ`, `Quantile regression`, `LightGBM` và `XGBoost` (điều chỉnh cấu hình XGBoost 3.4 lên 300 cây và `min_child_weight = 1` để cải thiện tốc độ hội tụ ở hai phân vị đuôi Q10/Q90).
- **Chuyển mô hình khởi đầu sang Ridge và chạy lại nghiên cứu 2018 (22/12):** Mục `ridge_resq` trong catalog được duyệt (`status: approved`). Backtest, chọn biến, so sánh chính sách, lịch huấn luyện lại, hiệu chỉnh khoảng, ngưỡng cảnh báo và nhìn lại quyết định đều được chạy lại và ghi vào MLflow bàn làm việc.
- **Bốn phân tích bổ sung trên 2018 (22/12):** Điểm thay đổi nhu cầu (PELT), tần suất huấn luyện lại, cộng trung vị sai lệch vào Q50, cảnh báo có xét độ lớn (Mục 3.4). Phương pháp được commit trước khi chạy.

### 1.3. Hoàn thiện hệ thống MLOps

- **Feature và quy trình duyệt mô hình ứng viên (16–20/12):** Người thêm mô hình phải khai báo tường minh danh sách `columns` cho từng cấu hình; lớp bọc `FeatureModel` trên MLflow lưu `required_columns` để lọc bỏ cột thừa và báo lỗi ngay khi thiếu cột lúc dự báo hoặc tải lại mô hình. Bổ sung `src/bloodcast/ops/candidates.py` yêu cầu các mục khai báo theo tên trong catalog phải có `columns` và `status: approved` trước khi đưa vào vận hành (các đặc tả inline kế thừa vẫn có thể bỏ qua trường `status`).
- **SQLite làm source of truth và đồng bộ alias MLflow (20/12):** Chuyển sang ghi trạng thái vận hành vào SQLite trước rồi đồng bộ alias lên MLflow sau, kèm cơ chế tự đồng bộ bù ở đêm kế tiếp nếu quá trình chạy gặp sự cố (đã có kiểm thử mô phỏng gián đoạn).
- **Công cụ replay so sánh chính sách trên năm 2018 (20/12):** Xây dựng `bloodcast.ops.compare` để mô phỏng vận hành cả năm 2018 cho 4 chính sách huấn luyện lại (`Fixed`, `Schedule-only`, `Adaptive 4`, `Adaptive 6`).
- **Tách hai MLflow và chuyển giám sát sang Grafana (22/12):** MLflow Production chỉ chứa các lần chạy thật; MLflow bàn làm việc chứa nghiên cứu 2018. Grafana đọc kho vận hành ở chế độ chỉ đọc. Trang Streamlit chỉ còn phần dự báo.
- **Can thiệp thủ công (22/12):** Có lệnh `rollback`, `pause`, `resume`, ghi vào SQLite trước rồi đồng bộ alias MLflow ([hướng dẫn](../van-hanh.md)).
- **Bằng chứng cho từng đêm (22/12):** Mỗi dự báo lưu thời điểm phát hành, commit, băm cấu hình, mã lượt chạy và trace. Mỗi đêm lưu đầu vào, giá trị phải điền và thời gian từng bước.
- **Kiểm chứng độc lập và gói bằng chứng (22–23/12):** `tools/verify_production.py` tính lại lịch sử vận hành từ dữ liệu gốc mà không dùng code của hệ thống, gồm 19 phép kiểm tra. `./demo seal` kiểm chứng, sao lưu, khôi phục thử rồi đóng gói kết quả kèm mã băm.
- **Tổng duyệt 2018 và lần chạy 2019 (23/12):** Cùng commit `46280f9`, cùng image. Kết quả ở Mục 3.3 và 3.5.

| | Tổng duyệt 2018 | Lần chạy 2019 |
|---|---|---|
| Số đêm thành công | 365/365 | 365/365 |
| Lượt chạy bị ngắt rồi chạy lại | 1 | 0 |
| Thời gian một đêm (trung vị / lâu nhất) | 4,1 / 14,5 giây | 4,1 / 14,4 giây |
| Kiểm chứng độc lập | Đạt 19/19 | Đạt 19/19 |
| Trace dự báo đọc lại được | 435/435 | 447/447 |

Bộ kiểm thử có 622 test đạt trên commit `46280f9`. Từ gói 2019, một máy x86-64 khác tính lại được cùng kết quả, sai lệch lớn nhất 7,11 × 10⁻¹⁴. Chi tiết từng việc: [bản nghiệm thu](../nghiem-thu-viec-2-21.md).

---

## 2. Kiến trúc và quy trình vận hành

### 2.1. Kiến trúc tổng thể

![Kiến trúc MLOps Bloodcast — Code, Model, Data](../figures/2026-12-20-fig-mlops-architecture.svg)

*Hình 1. Kiến trúc MLOps phân theo môi trường triển khai (trục ngang) và luồng Code, Model, Data (trục dọc). Hình vẽ ngày 20/12. Hiện nay khác ở ba điểm: thời tiết (Open-Meteo) không còn là đầu vào của mô hình; MLflow gồm hai máy chủ riêng; cảnh báo xem ở Grafana, không ở Streamlit.*

**Đẩy mã nguồn và khai báo mô hình thay vì đẩy file mô hình đã huấn luyện (*Deploy Code, Not Models*):** Dữ liệu bệnh viện không nằm trên máy phát triển và không được phép đi vào Git hay Docker image. Do đó, nhánh phát triển chỉ đưa mã nguồn cùng file `Model Spec` (các mục theo tên trong catalog phải khai báo `columns` và `status: approved`; đặc tả inline cũ có thể bỏ qua `status`) qua CI/CD và `Contract Guard`. Ở runtime, thứ tự thực tế trong `daily.py` là: **vượt quality gate → huấn luyện & đăng ký phiên bản mới vào MLflow Registry → chạy shadow 14 ngày → promote hoặc reject**. Tổng duyệt 2018 và lần chạy 2019 chạy trên **Docker Compose** ở một máy chủ; nhánh triển khai AWS/Terraform được quản lý riêng và chưa kiểm chứng đầu-cuối trong báo cáo này.

**Tách biệt đường dữ liệu riêng tư và kiểm soát rò rỉ theo thời gian:** Mọi bộ dữ liệu lịch sử được quản lý phiên bản bằng DVC trên Cloudflare R2 với remote tách riêng cho dữ liệu bệnh viện đã ẩn danh, đảm bảo cùng một codebase chạy được trên cả dữ liệu công khai lẫn dữ liệu thực tế mà không phát sinh nguy cơ lộ dữ liệu qua repo hay image. Trước khi đưa vào vòng chạy đêm, tầng chuẩn bị dữ liệu luôn cắt chặt mốc trước thời điểm dự báo và loại các ngày phải điền khỏi tập huấn luyện và đánh giá.

**SQLite làm source of truth cho trạng thái vận hành, đồng bộ alias MLflow sau:** Vì tác vụ hằng đêm chỉ có một tiến trình ghi trong khi ở cấu hình vận hành chuẩn FastAPI và Streamlit chỉ đọc, toàn bộ trạng thái vận hành, dự báo và cảnh báo được commit trọn trong một transaction SQLite trước khi **đồng bộ alias (`champion`/`challenger`)** lên MLflow (lưu ý: bước đăng ký phiên bản artifact diễn ra trước khi vào shadow, nên nếu sự cố xảy ra ngay sau bước đăng ký có thể để lại một phiên bản chưa dùng cần đối soát). Cách thiết kế này tránh lệch trạng thái đọc giữa các dịch vụ khi tác vụ dừng giữa chừng (alias chưa đồng bộ sẽ tự bù ở đêm tiếp theo), đổi lại hạ tầng cần gắn persistent volume cho SQLite và mọi thao tác rollback phải đi qua lệnh `rollback` (ghi vào SQLite), không chỉnh trực tiếp trên MLflow.

**Hai MLflow tách biệt:** Không có mô hình hay bản ghi nào được chép từ bàn làm việc sang Production. Thứ duy nhất đi qua là commit chứa code và cấu hình. Production tự huấn luyện mô hình trên dữ liệu của nó. Đổi lại, muốn đưa một ứng viên mới vào vận hành thì phải build bản phát hành mới.

### 2.2. Quy trình vận hành hằng ngày

![Quy trình vận hành hằng ngày](../figures/2026-12-20-fig-daily-decision-tree.svg)

*Hình 2. Quy trình vận hành hằng ngày. Hệ thống đánh giá dự báo của ngày trước, quyết định có thay thế hoặc huấn luyện lại mô hình, sau đó tạo dự báo cho ngày tiếp theo.*

Quy trình tách hai lớp kiểm soát độc lập trước khi thay đổi mô hình đang phục vụ: **quality gate** thực hiện kiểm tra hồi cứu ngoài mẫu trên 28 ngày gần nhất (loại bỏ các mô hình có chất lượng không đạt yêu cầu với dung sai 5% so với champion trước khi tốn chi phí theo dõi), còn giai đoạn **shadow** đánh giá trực tiếp trên 14 ngày thực tế kế tiếp sau thời điểm huấn luyện để kiểm chứng khả năng thích ứng trên dữ liệu mới phát sinh. Hai bước này bổ sung cho nhau: quality gate chặn sớm các phiên bản kém ổn định ngay trong đêm huấn luyện, trong khi shadow giảm rủi ro sai lệch do chỉ đánh giá hồi cứu trên quá khứ.

Từ 22/12, quy trình có thêm hai quy tắc:

- **Xét lại khi cảnh báo còn mở:** nếu cảnh báo vượt cận trên vẫn mở, hệ thống xét lại sau mỗi 14 ngày, khi không có shadow đang chạy và không bị tạm dừng.
- **Cảnh báo dưới cận dưới:** báo cho người giám sát khi có ít nhất 6 trong 28 ngày thực tế thấp hơn khoảng dự báo. Quy tắc này không kích hoạt huấn luyện lại.

---

## 3. Kết quả thực nghiệm

### 3.1. Thiết lập thực nghiệm

| Mục | Cách chạy | Chỉ số |
|---|---|---|
| **3.2. Chọn đặc trưng và mô hình** | Backtest trên 365 ngày của 2018, huấn luyện lại mỗi 30 ngày, không hiệu chỉnh khoảng | Raw pinball |
| **3.3. So sánh chính sách trên 2018** | Phát lại từng đêm của 2018, bắt đầu từ cùng một bản Ridge, có quality gate, shadow và hiệu chỉnh CQR 56 ngày | Served pinball |
| **3.4. Bốn phân tích bổ sung** | Chỉ dùng dữ liệu đến hết 2018, trừ phần PELT cho 2019 chạy sau khi có kết quả 2019 | Tùy phân tích |
| **3.5. Lần chạy 2019** | Phát lại từng đêm của 2019 theo [giao thức cố định](../giao-thuc-2019.md) | Served pinball |
| **3.6. Kết quả gradient boosting** | Kết quả của bản báo cáo 20/12, trước khi đổi sang Ridge | Served pinball |

**Raw pinball** tính trên khoảng gốc của mô hình. **Served pinball** tính trên khoảng sau hiệu chỉnh, tức là khoảng người dùng nhìn thấy. Hai chỉ số này, cũng như các mục có cách huấn luyện lại khác nhau, không so sánh trực tiếp với nhau. Quality gate và shadow dùng raw pinball.

Khoảng tin cậy 95% tính bằng block bootstrap ghép cặp theo ngày, khối 14 ngày. Trong các bảng chênh lệch ở Mục 3.3–3.5, số âm nghĩa là phương án nêu trước tốt hơn.

### 3.2. Lựa chọn đặc trưng và mô hình

![So sánh 7 họ mô hình và 2 baseline trên năm dev 2018](../figures/2026-12-20-fig-model-selection.png)

*Hình 3. Raw pinball (trái) và tỷ lệ ngày thực tế vượt cận trên Q90 (phải) của 7 họ mô hình và 2 baseline trên năm dev 2018 (refit định kỳ 30 ngày). Số liệu chi tiết từng mô hình xem Phụ lục A.*

| Họ mô hình | Các mô hình đánh giá | Tập đặc trưng được chọn trên 2018 |
|---|---|---|
| Tuyến tính | Ridge + ResQ, ElasticNet + ResQ, Lasso + ResQ, Quantile regression | `roll_sum_7`, `holiday_x_weekday` |
| Cây quyết định (LightGBM / XGBoost) | LightGBM, XGBoost | `lag_1`, `lag_7` |
| Cây quyết định (HistGBDT) | HistGBDT | `lag_1`, `roll_mean_28`, 4 biến ngày lễ (`holiday*`) |

Trên dữ liệu 2018, cả bốn mô hình tuyến tính đạt raw pinball trong khoảng **3,98–3,99** (tốt hơn baseline `MA7 + ResQ` khoảng **5,6–6,0%** và thấp hơn nhóm mô hình cây khoảng **7%**), đồng thời cùng hội tụ về hai đặc trưng `roll_sum_7` và `holiday_x_weekday`. Ngược lại, cả ba mô hình cây đạt **4,26–4,27** (kém nhẹ `MA7 + ResQ`), độ phủ khoảng 80% giảm xuống **71,5–72,3%** và tỷ lệ ngày vượt cận trên Q90 tăng lên **20,5–21,4%** (so với mức mục tiêu 10%). Một giả thuyết hợp lý cho chênh lệch này là nhu cầu tiểu cầu năm 2018 tăng **15,7%** so với giai đoạn 2016–2017, khiến hạn chế ngoại suy của nhóm mô hình cây lộ rõ khi nhu cầu vượt vùng giá trị huấn luyện.

Về đặc trưng ngoại sinh, cả ba biến thời tiết (`max_temp`, `min_temp`, `rainy`) chỉ được chọn ở **0/7** mô hình (tức bị loại hoàn toàn ở cả bảy họ mô hình); khi kiểm tra tác động có điều kiện trên tập rút gọn, **4/21** trường hợp cho kết quả xấu đi có ý nghĩa thống kê (`Harm`, khoảng tin cậy 95% nằm dưới 0, mạnh nhất là `min_temp` làm HistGBDT giảm **−3,05%**). Việc chọn đặc trưng và đánh giá đều thực hiện trên năm 2018 nên kết quả có thể lạc quan do sai lệch lựa chọn. Bốn mô hình tuyến tính gần như bằng nhau: kết quả đủ để chọn nhóm tuyến tính thay cho nhóm cây, không đủ để nói Ridge tốt hơn ba mô hình tuyến tính còn lại. Trong `configs/public/zenodo_candidates.yaml`, chỉ `ridge_resq` được duyệt, các mục khác vẫn là `proposed`.

### 3.3. So sánh chính sách huấn luyện lại trên 2018, bắt đầu từ Ridge

- **Fixed:** giữ mô hình ban đầu suốt năm.
- **Schedule-only:** xét huấn luyện lại mỗi 90 ngày.
- **Adaptive 4, Adaptive 6:** theo lịch 90 ngày, và thêm khi có ít nhất 4 hoặc 6 ngày vượt cận trên trong 28 ngày. Hai lần xét cách nhau ít nhất 14 ngày.
- **Adaptive 6 có thử lại (`adaptive_6_retry`):** như Adaptive 6, và xét lại khi cảnh báo còn mở. Đây là chính sách của Production.

**Bảng 3.3. Kết quả trên 365 ngày của năm 2018**

| Chính sách | Served pinball ↓ | Raw pinball ↓ | Độ phủ | Số ngày vượt Q90 | Số lần xét (lịch + cảnh báo) | Promote / Reject / Chưa xong |
|---|---:|---:|---:|---:|---|---|
| Fixed | 4,022 | 4,004 | 79,7% | 52 | 0 | 0 / 0 / 0 |
| Schedule-only | 3,984 | 3,982 | 79,2% | 46 | 4 + 0 | 3 / 0 / 1 |
| Adaptive 4 | 3,971 | 3,975 | 79,2% | 46 | 2 + 4 | 3 / 3 / 0 |
| Adaptive 6 | 3,976 | 3,978 | 80,0% | 42 | 2 + 3 | 4 / 0 / 1 |
| Adaptive 6 có thử lại | 3,976 | 3,978 | 80,0% | 42 | 2 + 3 | 4 / 0 / 1 |
| MA7 *(baseline)* | 4,228 | 4,228 | 77,3% | 46 | – | – |

| Chênh lệch served pinball | Trung bình | Khoảng tin cậy 95% |
|---|---:|---|
| Schedule-only − Fixed | −0,038 | −0,101 đến 0,005 |
| Adaptive 6 có thử lại − Schedule-only | −0,008 | −0,023 đến 0,003 |
| Adaptive 6 có thử lại − Fixed | −0,046 | −0,109 đến −0,003 |
| Adaptive 6 có thử lại − MA7 | −0,252 | −0,413 đến −0,043 |

- Hai cặp so sánh chính (hai dòng đầu) đều có khoảng tin cậy chứa 0. Năm 2018 không cho thấy huấn luyện lại theo cảnh báo tốt hơn lịch 90 ngày.
- Quy tắc xét lại khi cảnh báo còn mở chưa kích hoạt lần nào trong 2018, nên hai dòng Adaptive 6 giống hệt nhau. Chưa có bằng chứng quy tắc này tốt hay xấu.
- Với Ridge, khác biệt giữa các chính sách nhỏ hơn nhiều so với gradient boosting (Mục 3.6).
- Hiệu chỉnh khoảng không làm pinball của Ridge giảm (3,984 khi để nguyên, 3,990 khi hiệu chỉnh). Nó đưa độ phủ từ 76,4% lên 79,7%.
- Tháng 12/2018 vẫn là đoạn khó: served pinball của chính sách Production là 5,07, trong khi MA7 đạt 4,98.

![Pinball và độ phủ 28 ngày của năm 2018](../figures/2026-12-23-fig-2018-28-ngay.png)

*Hình 4. Served pinball và độ phủ trung bình 28 ngày trong năm 2018, bắt đầu từ Ridge. MA7 không có trong hình.*

### 3.4. Bốn phân tích bổ sung trên 2018

Phương pháp và số liệu đầy đủ: [phân tích bổ sung 2018](../phan-tich-bo-sung-2018.md).

| Phân tích | Kết quả | Kết luận |
|---|---|---|
| **Điểm thay đổi nhu cầu (PELT)**, thay quy tắc 3× MAD | Trên dữ liệu đến hết 2018 chỉ có một mốc: tuần 09/01/2017, từ 409 lên 489 đơn vị mỗi tuần | Bỏ sót đợt tăng mùa xuân 2018 và không báo gì cho tháng 12. Tham số không được chọn lại |
| **Huấn luyện lại mỗi 1 / 7 / 90 ngày** | Raw pinball 3,971 / 3,987 / 3,978, với 365 / 53 / 5 lần huấn luyện | Không phân biệt được ba tần suất |
| **Cộng trung vị sai lệch 14 ngày vào Q50** | MAE của chính sách Production tăng từ 12,36 lên 13,24; riêng tháng 12 từ 15,6 lên 19,1 | Dự báo kém đi, không áp dụng |
| **Cảnh báo có xét độ lớn mức vượt** | Không mở lần nào trong 2018. Quy tắc đếm đang dùng mở 7 đợt trên Fixed và 4 đợt trên Schedule-only | Với ngưỡng đã chọn, quy tắc này bỏ qua cả đợt tháng 12, không áp dụng |

Sau khi có kết quả 2019, PELT được chạy trên 2016–2019 với đúng tham số cũ. Nó tìm thấy hai mốc: tuần 12/03/2018 (từ 440 lên 539 đơn vị mỗi tuần) và tuần 11/11/2019 (lên 736). Mốc tháng 3/2018 chỉ hiện ra khi có thêm dữ liệu 2019. Các mốc này chỉ dùng để đọc kết quả.

### 3.5. Lần chạy 2019

Giao thức được cố định trước đêm đầu tiên (tag `prod2019-protocol-v1`). Lần chạy diễn ra đúng một lần ngày 23/12/2026, không ai can thiệp, không chỉnh gì theo kết quả ([nhật ký](../nhat-ky-2019.md)).

Năm 2019 **không phải tập kiểm tra chưa từng xem**. Ngày 06/12/2026 nhóm đã chạy backtest và replay 2019 với phiên bản cũ (các commit `bebdd04`, `bb19072`, `7d37a41`).

**Bảng 3.5a. Kết quả trên 364 ngày của năm 2019** (ngày 01/03 không có số thực)

| Chính sách | Served pinball ↓ | Raw pinball ↓ | MAE | Độ phủ | Số ngày vượt Q90 | Bề rộng TB |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive 6 có thử lại *(Production)* | 5,057 | 5,087 | 15,32 | 78,8% | 42 | 48,3 |
| Schedule-only | 5,054 | 5,080 | 15,35 | 79,4% | 42 | 48,2 |
| Fixed | 5,087 | 5,136 | 15,54 | 78,6% | 45 | 48,0 |
| MA7 *(baseline)* | 5,423 | 5,423 | 15,95 | 76,1% | 42 | 45,4 |

| Chênh lệch served pinball | Trung bình | Khoảng tin cậy 95% |
|---|---:|---|
| Schedule-only − Fixed *(chính)* | −0,033 | −0,086 đến 0,010 |
| Adaptive 6 có thử lại − Schedule-only *(chính)* | +0,003 | −0,027 đến 0,029 |
| Adaptive 6 có thử lại − Fixed | −0,030 | −0,087 đến 0,019 |
| Adaptive 6 có thử lại − MA7 | −0,366 | −0,844 đến −0,111 |

- Cả hai cặp so sánh chính đều có khoảng tin cậy chứa 0. Năm 2019 không cho thấy chính sách nào trong ba chính sách tốt hơn.
- Chính sách Production tốt hơn MA7. Khoảng 52% phần hơn này đến từ tháng 2/2019. MA7 không được hiệu chỉnh khoảng, nên chênh lệch gồm cả ảnh hưởng của bước hiệu chỉnh.
- Sai số cao nhất ở tháng 2 và tháng 12, served pinball lần lượt là 8,55 và 9,17. Trong tháng 12, nhu cầu trung bình là 105,6 đơn vị/ngày, so với 80,4 của 11 tháng trước, và không chính sách nào có pinball dưới 9.

![Pinball và độ phủ 28 ngày của năm 2019](../figures/2026-12-23-fig-2019-28-ngay.png)

*Hình 5. Served pinball và độ phủ trung bình 28 ngày trong năm 2019. MA7 không có trong hình.*

**Bảng 3.5b. Sáu lần xét ứng viên trong năm 2019.** Số dương nghĩa là ứng viên kém hơn champion.

| Ngày xét | Lý do | Ở quality gate | Kết thúc shadow | Trong shadow |
|---|---|---:|---|---:|
| 02/02 | Vượt cận trên | +1,1% | 16/02: promote v2 | −0,0% |
| 03/05 | Lịch 90 ngày | +2,0% | 17/05: promote v3 | −3,0% |
| 01/08 | Lịch 90 ngày | +0,7% | 15/08: reject v4 | +0,5% |
| 25/10 | Vượt cận trên | −1,3% | 08/11: promote v5 | −3,0% |
| 05/12 | Vượt cận trên | −2,5% | 19/12: reject v6 | +1,1% |
| 20/12 | Vượt cận trên, xét lại | −0,3% | v7 còn chạy khi hết năm | – |

Trong năm có 5 đợt cảnh báo vượt cận trên, 1 đợt dưới cận dưới, 5 đợt sai số cao, 3 đợt độ phủ thấp và 6 đợt trôi dạt nhu cầu.

**So với lần chạy 2019 cũ (kết quả không có lợi).** Trên cùng 363 ngày, lần chạy cũ dùng gradient boosting và chính sách cũ đạt served pinball **4,840**, còn lần chạy mới đạt **5,064**.

| Lần mới − lần cũ | Trung bình | Khoảng tin cậy 95% |
|---|---:|---|
| Served pinball | +0,224 | −0,026 đến 0,439 |
| Raw pinball | +0,288 | 0,013 đến 0,564 |

Ridge tốt hơn gradient boosting trên 2018, nhưng thứ tự này không lặp lại trên 2019. Hai lần chạy khác nhau cả về mô hình lẫn chính sách, nên chưa tách được nguyên nhân. Nhóm không đổi lại mô hình theo kết quả này, vì giao thức không cho phép chỉnh theo 2019.

### 3.6. Kết quả gradient boosting trước khi đổi sang Ridge

Đây là kết quả của bản báo cáo 20/12. Bốn chính sách bắt đầu từ cùng một bản `HistGBDT`. Số liệu gốc nằm trong `reports/zenodo_policy_comparison.csv` ở commit `70831ea`; tệp cùng tên hiện nay chứa kết quả của Ridge.

| Chính sách | Served pinball ↓ | Raw pinball ↓ | Độ phủ | Số ngày vượt Q90 | Số lần xét (lịch + cảnh báo) | Qua gate | Promote / Reject |
|---|---:|---:|---:|---:|---|---:|---|
| Fixed | 4,256 | 4,412 | 79,7% | 53 | 0 | 0 | 0 / 0 |
| Schedule-only | 4,216 | 4,373 | 78,4% | 54 | 4 + 0 | 2 | 1 / 0 |
| Adaptive 4 | 4,220 | 4,384 | 78,6% | 50 | 1 + 7 | 8 | 5 / 3 |
| Adaptive 6 | 4,095 | 4,184 | 79,7% | 44 | 3 + 2 | 2 | 1 / 1 |

- Adaptive 6 tốt hơn Schedule-only **2,87%** (khoảng tin cậy −0,02% đến +5,47%, số dương là tốt hơn). **91,65%** phần cải thiện nằm ở hai giai đoạn 14–31/05 và tháng 12, đều nhờ cùng một phiên bản v2.
- Nhu cầu tháng 12/2018 tăng lên **87,8 đơn vị/ngày**, so với **70,6** trong 11 tháng đầu năm. 11 mô hình `HistGBDT` có sẵn ngày 01/12 đều dự báo thiếu trung bình **15–22 đơn vị/ngày**, và độ phủ tháng 12 giảm xuống **58–61%**. Điều này phù hợp với hạn chế ngoại suy của mô hình cây.
- Với Ridge trong cùng tháng 12, độ phủ của chính sách Production là 71,0% và mức dự báo thiếu trung bình là 7,5 đơn vị/ngày.

![Nhu cầu và dự báo tháng 12/2018](../figures/2026-12-20-fig2-december.png)

*Hình 6. Nhu cầu thực tế từ 26/11 đến 31/12/2018 và dải dự báo Q50 của 11 mô hình `HistGBDT` có sẵn vào ngày 01/12/2018. Đường cận trên là Q90 sau hiệu chỉnh của `Fixed v1`.*

### 3.7. Hạn chế của kết quả hiện tại

1. **Năm 2019 đã được xem trước khi cố định giao thức**, và Ridge được chọn trên chính năm 2018. Kết quả 2019 cho thấy hệ thống chạy đúng quy trình đã công bố, không phải bằng chứng độc lập về chất lượng mô hình.
2. **Phát lại nhanh, chưa vận hành thật.** Mỗi đêm mất 20 giây. Chưa có nhân viên bệnh viện nào dùng thử. Dữ liệu là của một bệnh viện ở Nam Ninh, Trung Quốc.
3. **Quality gate lọc yếu.** Cả 5 ứng viên của 2018 và 6 ứng viên của 2019 đều qua gate. Trong gate, ứng viên được huấn luyện lại mỗi 7 ngày còn champion thì không, nên phép so sánh có thể lợi cho ứng viên.
4. **Shadow 14 ngày nhiễu.** Trong phân tích cũ trên 728 cặp phiên bản gradient boosting, mô hình tốt hơn trong 14 ngày chỉ giữ được ưu thế ở 28 ngày sau trong **47,4%** trường hợp (28 ngày: 53,8%; 42 ngày: 60,8%). Với Ridge, trên một lần phát lại 2018 theo cấu hình Dev, 4 quyết định có đủ 90 ngày theo dõi thì chỉ 1 quyết định đúng; chênh lệch giữa hai bản sau mỗi quyết định tối đa 0,02 đơn vị. Quyết định thứ năm chỉ có 31 ngày theo dõi và sai.
5. **Quyết định dùng raw pinball, còn kết quả báo cáo dùng served pinball.** Trong 5 lần shadow đã kết thúc của 2019, có 3 lần (v2, v3, v6) hai chỉ số cho hướng ngược nhau. Hệ thống áp dụng đúng quy tắc đã định; đây là hạn chế của quy tắc.
6. **Một số thông số chưa có căn cứ từ dữ liệu:** ngưỡng cảnh báo sai số (1,5) và độ phủ (0,15), dung sai gate 5%, khoảng cách 14 ngày giữa hai lần xét.

---

## 4. Các quyết định thiết kế và cơ sở lựa chọn

### 4.1. Quyết định ngày 20/12, còn hiệu lực

- **Bối cảnh sử dụng dự báo:** Dự báo hằng ngày đóng vai trò hỗ trợ tham khảo cho nhân viên, không tự động đặt hàng. Vì chi phí khi promote nhầm một mô hình yếu hơn chỉ là giảm tạm thời độ chính xác cho tới lần huấn luyện lại kế tiếp, cơ chế quality gate và shadow ưu tiên hạn chế việc chặn nhầm mô hình tốt thay vì siết ngưỡng quá chặt.
- **Ngưỡng cảnh báo (`k = 6` ngày vượt Q90 trong 28 ngày):** Chọn `k = 6` thay cho `k = 4` (tính trên khoảng sau hiệu chỉnh; số ngày thấp hơn Q10 chỉ báo cho người giám sát, không kích hoạt huấn luyện lại). Ngay cả khi mô hình hoạt động đúng thiết kế (10% số ngày vượt Q90), mô phỏng giả định **các ngày vượt ngưỡng độc lập (i.i.d.)** cho thấy `k = 4` phát sinh trung bình **6,4 lần báo động giả/năm** còn `k = 6` giảm xuống **2,1 lần/năm** *(lưu ý: mô phỏng không xét tương quan chuỗi giữa các ngày hay tương tác đầy đủ với quality gate/shadow)*. Trong thực tế 2018, `k = 4` ghi nhận 7 lần kích hoạt và thay mô hình 5 lần (2 cải thiện, 2 kém đi ở 28 ngày sau), trong khi `k = 6` ghi nhận 2 lần kích hoạt (lần chuyển đổi ngày `14/05` cải thiện **+18,9%** trong 28 ngày kế tiếp). Các số trên là của gradient boosting. Với Ridge, Adaptive 4 đạt served pinball 3,971 và Adaptive 6 đạt 3,976; chênh lệch nằm trong mức nhiễu nên giữ `k = 6`. Phiên bản có xét độ lớn đã được thử và không áp dụng (Mục 3.4).
- **Quality gate giữ dung sai 5% (28 ngày ngoài mẫu):** Quality gate đóng vai trò lớp lọc sơ bộ nhằm loại bỏ các mô hình có chất lượng không đạt yêu cầu, không phải bước chọn mô hình tối ưu tuyệt đối. Trong 12 lần vượt qua quality gate của gradient boosting năm 2018, có 5 trường hợp challenger có raw pinball cao hơn nhẹ so với champion trong cửa sổ gate (0,6–2,0%), bao gồm hai lần chuyển đổi mang lại mức cải thiện cao nhất so với mốc cố định `v1` ở 28 ngày kế tiếp (`14/05`: +18,9%; `12/10`: +2,4%; riêng lần `25/04` cải thiện +3,8% so với champion hiện tại nhưng vẫn thấp hơn `v1` −2,5% và đạt gate dưới mức 0%). Nếu siết dung sai về 0%, cả hai lần chuyển đổi `14/05` và `12/10` đều bị chặn.
- **Cửa sổ shadow 14 ngày ghép cặp, hòa thì promote:**
  - Giữ 14 ngày ghép cặp vì mở rộng lên 28–42 ngày chỉ tăng tỷ lệ đúng chiều hồi cứu lên 53,8–60,8% nhưng làm chậm thời điểm đưa mô hình mới vào sử dụng.
  - Không áp biên thắng tối thiểu theo phần trăm (mức 5% sẽ chặn lần chuyển đổi `14/05` vốn chỉ thắng shadow 3,05% rồi cải thiện +18,9% sau đó) và loại bỏ luật *worst upper miss* vì trong 14 ngày trung bình chỉ có khoảng 2 ngày vượt Q90, quá ít mẫu để kết luận.
- **Thay quy tắc 3× MAD bằng thuật toán change-point chuẩn:** Dùng PELT (Killick et al., 2012) trên tổng nhu cầu theo tuần, tách riêng tuần Tết. Penalty chọn một lần trên dữ liệu 2016–2017 rồi cố định. Bước này chỉ dùng để đọc kết quả sau khi chạy, nên việc nhìn toàn chuỗi không gây rò rỉ dữ liệu. Kết quả ở Mục 3.4: PELT cũng bỏ sót đợt tăng mùa xuân 2018 khi chỉ có dữ liệu đến hết 2018.
- **Không huấn luyện lại hằng ngày:** Nếu huấn luyện lại mỗi ngày, câu hỏi khi nào huấn luyện lại và bước shadow mất ý nghĩa, mô hình dễ chạy theo nhiễu ngắn hạn và sinh 365 phiên bản mỗi năm. Thí nghiệm riêng ở Mục 3.4 không phân biệt được 1, 7 và 90 ngày.
- **Tiêu chí so sánh cho năm 2019:** Served pinball trung bình trên ba phân vị, block bootstrap 14 ngày kèm độ nhạy 7 và 28 ngày. Hai cặp so sánh chính ấn định trước là *Schedule vs Fixed* và *Adaptive 6 vs Schedule*. Quality gate và shadow dùng raw pinball vì ứng viên mới chưa có đủ lịch sử hiệu chỉnh. Mọi chính sách dùng chung một mô hình khởi đầu.
- **SQLite làm source of truth và cơ chế đồng bộ MLflow:** Vòng chạy đêm đọc phiên bản mô hình trực tiếp từ SQLite; MLflow lưu artifact và chỉ được đồng bộ lại alias khi `champion`/`challenger` thay đổi hoặc khi cờ `aliases_pending` đang bật (sau lỗi đồng bộ trước đó). Do đó, chỉnh sửa alias thủ công trên MLflow sẽ không ảnh hưởng tới pipeline dự báo và sẽ bị ghi đè ở lần thay đổi trạng thái hoặc đồng bộ kế tiếp; thao tác rollback đi qua lệnh `rollback`, ghi vào SQLite trước, và hạ tầng cần gắn persistent volume cho cơ sở dữ liệu này.

### 4.2. Quyết định ngày 22–23/12

| Vấn đề | Đã chọn | Lý do | Kết quả và đánh đổi |
|---|---|---|---|
| **Mô hình khởi đầu** | Đổi từ `HistGBDT` sang `Ridge + ResQ`, chạy lại các nghiên cứu 2018 | Chọn gradient boosting lúc đầu là quyết định chủ quan của nhóm. Kết quả 2018 cho thấy lựa chọn đó sai: raw pinball của Ridge là 3,976, ba mô hình cây 4,26–4,27 | Trên 2018, served pinball của Adaptive 6 giảm từ 4,095 xuống 3,976. Trên 2019, lần chạy mới có điểm kém hơn lần chạy gradient boosting cũ (Mục 3.5) |
| **Ba cột thời tiết** | Bỏ | Không cho thấy ảnh hưởng đáng kể: 0/7 mô hình chọn chúng | Bớt một nguồn dữ liệu phải thu thập |
| **Ngày thiếu số thực (01/03/2019)** | Điền tạm bằng số của cùng thứ tuần trước. Ngày này không dùng để huấn luyện hay chấm điểm | Chỉ đổi cách điền nếu nó kém cách tốt nhất hơn 1% và thua ít nhất 8/12 tháng | Thử trên 2018: kém cách tốt nhất 0,09%, thua 6/12 tháng, nên giữ |
| **Trần 28 ngày lịch cho shadow** | Bỏ cho năm 2019 (bản 20/12 định thêm) | Năm 2019 chỉ thiếu một ngày, nên 14 ngày ghép cặp mất nhiều nhất 15 ngày lịch; trần không thể có tác dụng | Nguồn dữ liệu thiếu nhiều ngày hơn sẽ cần xét lại |
| **Huấn luyện lại ứng viên mỗi 7 ngày trong gate** | Giữ và nêu là giới hạn | Nhóm chấp nhận theo phương án đề xuất. Ảnh hưởng chưa đo | Phép so sánh có thể lợi cho ứng viên |
| **Cảnh báo còn mở** | Xét lại sau mỗi 14 ngày | Trước đó, cảnh báo bị chặn ngay đêm đầu (đang có shadow hoặc đang tạm dừng) không bao giờ được xét lại | 2018: chưa kích hoạt. 2019: kích hoạt một lần (20/12), chưa có kết quả |
| **Nhu cầu thấp hơn khoảng dự báo** | Thêm cảnh báo khi có ít nhất 6 trong 28 ngày, chỉ báo cho người | Trước đó không có cảnh báo sớm nào cho chiều giảm | 2019: mở một đợt, 17 ngày |
| **MLflow và giám sát** | Hai MLflow riêng. Giám sát xem ở Grafana, Streamlit chỉ có dự báo | Tách nghiên cứu khỏi hồ sơ chạy thật. Người giám sát chỉ theo dõi, quyết định do vòng chạy đêm đưa ra | Thêm một máy chủ phải duy trì |
| **"Ngày đột biến" và "tốt hơn sớm hơn"** | Bỏ hai chỉ số này | Chưa có định nghĩa thống nhất | Chưa đo tốc độ thích ứng |

Các mức 1%, 2% và 8/12 tháng dùng để quyết định có đổi thông số hay không là do Claude đề xuất và nhóm chấp nhận, không suy ra từ dữ liệu. Trong các lần chạy lại với Ridge, không thông số nào đạt mức phải đổi.

---

## 5. Vấn đề cần trao đổi với giảng viên

Các vấn đề nêu ngày 20/12:

| Vấn đề | Tình trạng ngày 23/12 |
|---|---|
| Tính công bằng của quality gate | Giữ cách làm hiện tại, nêu là giới hạn |
| Định nghĩa ngày đột biến và tốc độ thích ứng | Bỏ hai chỉ số |
| Ngày thiếu 01/03/2019 | Đã chọn cách điền và kiểm tra trên 2018. Năm 2019 chấm 364 ngày |
| Tập mô hình ứng viên cho 2019 | Dùng một mô hình là Ridge, đã bỏ thời tiết |
| Lệnh rollback | Đã có `rollback`, `pause`, `resume` |
| Volume cho SQLite trên hạ tầng triển khai | **Còn mở**, cần thống nhất với thành viên phụ trách hạ tầng |

Cần thêm:

1. **Gửi giảng viên mã băm của giao thức và gói kết quả 2019.** Hiện chưa có mốc thời gian độc lập nào chứng minh giao thức có trước đêm đầu tiên.
2. **Một người ngoài nhóm tái lập kết quả từ gói**, theo [hướng dẫn](../tai-lap.md).

---

## 6. Kế hoạch tiếp theo

Năm việc trong kế hoạch ngày 20/12 đã xong, trừ trần 28 ngày cho shadow đã bỏ (Mục 4.2). Việc còn lại:

1. Sửa khóa luận, slide và kịch bản theo các điểm phát hiện khi rà soát, rồi biên dịch lại ba tài liệu.
2. Hoàn thiện các phép kiểm tra bổ sung của bộ kiểm chứng, chạy trên hai gói đã niêm phong và báo cáo riêng với kết quả 19/19 ban đầu.
3. Sửa Grafana để biểu đồ báo rõ khi khoảng ngày đang chọn không có dữ liệu.
4. Chạy lại toàn bộ bộ kiểm thử trên commit cuối.
5. Bổ sung thông tin hành chính, thông tin bệnh viện và bảng phân công còn thiếu trong khóa luận.
6. Đẩy mã lên GitHub, chạy CI và chọn giấy phép khi nhóm quyết định.

---

## Phụ lục A. Kết quả chi tiết từng mô hình (năm dev 2018)

Kết quả đánh giá 7 họ mô hình và 2 baseline trên năm dev 2018 với chu kỳ refit 30 ngày (`reports/zenodo_selection.csv`, không áp hiệu chỉnh CQR):

| Mô hình | Nhóm | Raw pinball | So với `MA7 + ResQ` | RMSE | MAE | Coverage 80% | Dưới Q10 | Vượt Q90 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Ridge + ResQ | Tuyến tính | **3,976** | +6,0% | 16,25 | 12,37 | 75,3% | 9,9% | 14,8% |
| ElasticNet + ResQ | Tuyến tính | 3,987 | +5,7% | 16,30 | 12,39 | 75,6% | 9,6% | 14,8% |
| Quantile regression | Tuyến tính | 3,990 | +5,6% | 16,34 | 12,37 | 78,9% | 6,0% | 15,1% |
| Lasso + ResQ | Tuyến tính | 3,991 | +5,6% | 16,32 | 12,40 | 75,6% | 9,6% | 14,8% |
| `MA7 + ResQ` *(baseline)* | Baseline | 4,228 | 0,0% | 17,04 | 13,17 | 77,3% | 10,1% | 12,6% |
| HistGBDT | Cây | 4,256 | −0,6% | 17,20 | 13,19 | 71,5% | 7,7% | 20,8% |
| XGBoost | Cây | 4,261 | −0,8% | 17,04 | 12,99 | 72,1% | 6,6% | 21,4% |
| LightGBM | Cây | 4,273 | −1,0% | 17,22 | 13,13 | 72,3% | 7,1% | 20,5% |
| `WeekdayAvg + ResQ` *(baseline)* | Baseline | 4,648 | −9,9% | 18,89 | 14,00 | 74,5% | 7,7% | 17,8% |

---

## Phụ lục B. Đánh giá các lần chạy shadow của gradient boosting (năm dev 2018)

Số liệu của bản báo cáo 20/12, trước khi đổi sang Ridge. Đối chiếu 11 lần chạy shadow đã hoàn tất trong thí nghiệm replay năm 2018 bằng raw pinball giữa challenger, champion hiện tại và mốc cố định `v1` trên cùng giai đoạn (số dương = tốt hơn mốc so sánh):

| Policy | Trigger | Quyết định | Shadow: champ → chall *(mốc v1)* | 28 ngày sau *(chall vs champ)* | 28 ngày sau *(mô hình sau chốt vs v1)* | 56 ngày sau *(chall vs champ)* |
|---|---|---|---|---:|---:|---:|
| Schedule-only | Theo lịch | `12/10` promote v1 → v2 | 3,99 → 3,39 *(v1: 3,99)* | +2,4% | +2,4% | +2,1% |
| Adaptive 4 | Do cảnh báo | `12/02` giữ v1 (bỏ v2) | 3,23 → 3,49 *(v1: 3,23)* | −1,5% | 0,0% | +0,1% |
| Adaptive 4 | Do cảnh báo | `04/03` promote v1 → v3 | 3,64 → 3,21 *(v1: 3,64)* | −5,9% | −5,9% | −7,4% |
| Adaptive 4 | Do cảnh báo | `25/04` promote v3 → v4 | 6,05 → 5,61 *(v1: 5,54)* | +3,8% | −2,5% | +7,3% |
| Adaptive 4 | Do cảnh báo | `02/06` promote v4 → v5 | 6,66 → 5,49 *(v1: 6,76)* | −5,6% | −4,3% | +0,4% |
| Adaptive 4 | Theo lịch | `31/08` promote v5 → v6 | 3,29 → 3,14 *(v1: 3,28)* | +0,6% | +1,1% | −0,5% |
| Adaptive 4 | Do cảnh báo | `01/10` giữ v6 (bỏ v7) | 4,43 → 4,78 *(v1: 4,80)* | +1,5% | +1,0% | +1,4% |
| Adaptive 4 | Do cảnh báo | `11/12` giữ v6 (bỏ v8) | 1,61 → 1,97 *(v1: 2,11)* | −5,7% *(21 ngày)* | +3,1% *(21 ngày)* | — |
| Adaptive 4 | Do cảnh báo | `30/12` promote v6 → v9 | 11,05 → 9,85 *(v1: 11,59)* | *(còn 2 ngày)* | *(còn 2 ngày)* | — |
| Adaptive 6 | Do cảnh báo | `14/05` promote v1 → v2 | 2,33 → 2,26 *(v1: 2,33)* | **+18,9%** | **+18,9%** | +10,2% |
| Adaptive 6 | Theo lịch | `10/11` giữ v2 (bỏ v3) | 3,24 → 3,44 *(v1: 3,57)* | +9,6% | −4,8% | −3,6% *(52 ngày)* |
