# Báo cáo tiến độ 07/12 – 23/12/2026

## Minh họa khi bảo vệ

Bản trình diễn dùng dữ liệu nhu cầu tiểu cầu công khai Zenodo 14651033. Năm 2018 là giai đoạn phát triển, năm 2019 là lần chạy Production. Cả hai đều phát lại dữ liệu lịch sử, mỗi đêm mất 20 giây. Dự báo chỉ dùng để tham khảo nhu cầu.

| Trong giao diện | Nội dung cần xem |
|---|---|
| **Trang dự báo (Streamlit)** | Dự báo ngày 31/12/2019: 85,9, khoảng 56,9–120,3. Số thực tế đến 30/12 và liên kết sang Grafana. |
| **Grafana, Operations · Prod** | Sai số, độ phủ, cảnh báo và thời gian chạy từng đêm của năm 2019. Khoảng ngày phải nằm trong năm 2019, nếu không biểu đồ sẽ trống. |
| **MLflow Production** | Bảy phiên bản mô hình của năm 2019 và bằng chứng của từng lần promote, reject. `champion` là v5, `challenger` là v7. |
| **MLflow nghiên cứu** | Trong `zenodo-2018-policies`, chọn **Views → Chính sách** để đối chiếu Bảng 3.3. |
| **Prefect** | Lượt chạy và nhật ký từng đêm, các tác vụ kiểm chứng, rollback, tạm dừng. |

## 1. Tiến độ thực hiện

### 1.1. Dữ liệu và quản lý phiên bản

- **Pipeline thời tiết và DVC trên Cloudflare R2 (07/12, đã commit):** Xây dựng luồng thu thập dữ liệu thời tiết TP.HCM từ Open-Meteo (lịch sử, hiện tại và dự báo) và quản lý 5 năm dữ liệu bằng DVC trên Cloudflare R2. Dữ liệu bệnh viện đã ẩn danh không đi vào Git hay Docker image.
- **Bỏ thời tiết khỏi mô hình (22/12):** Không mô hình nào trong bảy mô hình chọn các cột thời tiết, nên chúng được gỡ khỏi cấu hình chạy công khai (Mục 3.2).

### 1.2. Phân tích và lựa chọn mô hình

- **EDA, đánh giá feature tiềm năng và bổ sung các họ model khác nhau (13–19/12):** Xây dựng bộ notebook phân tích (`notebooks/eda.ipynb`, `predictor_screening.ipynb`, `predictor_selection.ipynb`) và CLI `notebooks/freeze_predictors.py` theo hướng Motamedi et al. (2024): đánh giá từng đặc trưng độc lập trước khi kiểm tra tác động có điều kiện khi ghép nhóm, đồng thời tách riêng dịp Tết với các ngày lễ thường.
- **Mở rộng sang 7 họ mô hình:** Bên cạnh `Lasso + ResQ` và `HistGBDT`, nhóm bổ sung `Ridge + ResQ`, `ElasticNet + ResQ`, `Quantile regression`, `LightGBM` và `XGBoost` (điều chỉnh cấu hình XGBoost 3.4 lên 300 cây và `min_child_weight = 1` để cải thiện tốc độ hội tụ ở hai phân vị đuôi Q10/Q90).
- **Chọn Ridge làm mô hình khởi đầu (22/12):** Nhóm bắt đầu với `HistGBDT` theo đánh giá chủ quan. Kết quả 2018 cho thấy lựa chọn đó sai nên nhóm đổi sang `Ridge + ResQ`. Mục `ridge_resq` trong catalog được duyệt (`status: approved`). Backtest, chọn biến, so sánh chính sách, lịch huấn luyện lại, hiệu chỉnh khoảng, ngưỡng cảnh báo và nhìn lại quyết định đều được chạy lại và ghi vào MLflow nghiên cứu.
- **Bốn phân tích bổ sung trên 2018 (22/12):** Điểm thay đổi nhu cầu (PELT), tần suất huấn luyện lại, cộng trung vị sai lệch vào Q50, cảnh báo có xét độ lớn (Mục 3.4). Phương pháp được commit trước khi chạy.

### 1.3. Hoàn thiện hệ thống MLOps

- **Feature và quy trình duyệt mô hình ứng viên (16–20/12):** Người thêm mô hình phải khai báo tường minh danh sách `columns` cho từng cấu hình; lớp bọc `FeatureModel` trên MLflow lưu `required_columns` để lọc bỏ cột thừa và báo lỗi ngay khi thiếu cột lúc dự báo hoặc tải lại mô hình. Bổ sung `src/bloodcast/ops/candidates.py` yêu cầu các mục khai báo theo tên trong catalog phải có `columns` và `status: approved` trước khi đưa vào vận hành (các đặc tả inline kế thừa vẫn có thể bỏ qua trường `status`).
- **SQLite làm source of truth và đồng bộ alias MLflow (20/12):** Chuyển sang ghi trạng thái vận hành vào SQLite trước rồi đồng bộ alias lên MLflow sau, kèm cơ chế tự đồng bộ bù ở đêm kế tiếp nếu quá trình chạy gặp sự cố (đã có kiểm thử mô phỏng gián đoạn).
- **Công cụ replay so sánh chính sách trên năm 2018 (20/12):** Xây dựng `bloodcast.ops.compare` để mô phỏng vận hành cả năm 2018 cho 4 chính sách huấn luyện lại (`Fixed`, `Schedule-only`, `Adaptive 4`, `Adaptive 6`).
- **Tách hai MLflow và chuyển giám sát sang Grafana (22/12):** MLflow Production chỉ chứa lần chạy Production; MLflow nghiên cứu chứa nghiên cứu 2018. Grafana đọc kho vận hành ở chế độ chỉ đọc. Trang Streamlit chỉ còn phần dự báo.
- **Can thiệp thủ công (22/12):** Có lệnh `rollback`, `pause`, `resume`, ghi vào SQLite trước rồi đồng bộ alias MLflow ([hướng dẫn](../van-hanh.md)).
- **Bằng chứng cho từng đêm (22/12):** Mỗi dự báo lưu thời điểm phát hành, commit, băm cấu hình, mã lượt chạy và trace. Mỗi đêm lưu đầu vào, giá trị phải điền và thời gian từng bước.
- **Kiểm chứng độc lập và gói bằng chứng (22–23/12):** `tools/verify_production.py` tính lại lịch sử vận hành từ dữ liệu gốc mà không dùng code của hệ thống, gồm 19 phép kiểm tra. `./demo seal` kiểm chứng, sao lưu, khôi phục thử rồi đóng gói kết quả kèm mã băm.
- **Tổng duyệt 2018 và lần chạy 2019 (23/12):** Cùng commit `46280f9`, cùng image. Kết quả dự báo ở Mục 3.3 và 3.5, kết quả vận hành ở bảng dưới.

| | Tổng duyệt 2018 | Lần chạy 2019 |
|---|---|---|
| Số đêm thành công | 365/365 | 365/365 |
| Lượt chạy bị ngắt rồi chạy lại | 1 | 0 |
| Thời gian một đêm (trung vị / lâu nhất) | 4,1 / 14,5 giây | 4,1 / 14,4 giây |
| Kiểm chứng độc lập | Đạt 19/19 | Đạt 19/19 |
| Trace dự báo đọc lại được | 435/435 | 447/447 |

Bộ kiểm thử có 622 test đạt trên commit `46280f9`. Từ gói 2019, một máy x86-64 khác tính lại được cùng kết quả, sai lệch lớn nhất 7,11 × 10⁻¹⁴. Từ trang dự báo, mỗi trang xem cần nhiều nhất 2 lần bấm, chạy tác vụ kiểm chứng cần 5 lần (đo bằng trình duyệt tự động, chưa có người dùng thật). Chi tiết từng việc: [bản nghiệm thu](https://github.com/octguy/thesis-blood-demand-mlops/blob/fc4dacb/docs/nghiem-thu-viec-2-21.md).

---

## 2. Kiến trúc và quy trình vận hành

### 2.1. Kiến trúc tổng thể

![Kiến trúc MLOps Bloodcast — Code, Model, Data](../figures/2026-12-20-fig-mlops-architecture.svg)

*Hình 1. Kiến trúc MLOps phân theo môi trường triển khai (trục ngang) và luồng Code, Model, Data (trục dọc). Nhánh DVC là đường dữ liệu của máy phát triển; vòng chạy đêm đọc tệp nguồn đã có trên máy chủ.*

**Đẩy mã nguồn và khai báo mô hình thay vì đẩy file mô hình đã huấn luyện (*Deploy Code, Not Models*):** Dữ liệu bệnh viện không được phép đi vào Git hay Docker image. Do đó, nhánh phát triển chỉ đưa mã nguồn cùng file `Model Spec` (các mục theo tên trong catalog phải khai báo `columns` và `status: approved`; đặc tả inline cũ có thể bỏ qua `status`) qua CI/CD và `Contract Guard`. Ở runtime, thứ tự thực tế trong `daily.py` là: **vượt quality gate → huấn luyện & đăng ký phiên bản mới vào MLflow Registry → chạy shadow 14 ngày → promote hoặc reject**. Tổng duyệt 2018 và lần chạy 2019 chạy trên **Docker Compose** ở một máy chủ; nhánh triển khai AWS/Terraform được quản lý riêng và chưa kiểm chứng đầu-cuối trong báo cáo này.

**Tách biệt đường dữ liệu riêng tư và kiểm soát rò rỉ theo thời gian:** Mọi bộ dữ liệu lịch sử được quản lý phiên bản bằng DVC trên Cloudflare R2, nằm ngoài repo và image. Cùng một codebase chạy được trên cả dữ liệu công khai lẫn dữ liệu bệnh viện. Mọi kết quả trong báo cáo này chỉ dùng dữ liệu công khai. Trước khi đưa vào vòng chạy đêm, tầng chuẩn bị dữ liệu luôn cắt chặt mốc trước thời điểm dự báo và loại các ngày phải điền khỏi tập huấn luyện và đánh giá.

**SQLite làm source of truth cho trạng thái vận hành, đồng bộ alias MLflow sau:** Vì tác vụ hằng đêm chỉ có một tiến trình ghi trong khi ở cấu hình vận hành chuẩn FastAPI và Streamlit chỉ đọc, toàn bộ trạng thái vận hành, dự báo và cảnh báo được commit trọn trong một transaction SQLite trước khi **đồng bộ alias (`champion`/`challenger`)** lên MLflow (lưu ý: bước đăng ký phiên bản artifact diễn ra trước khi vào shadow, nên nếu sự cố xảy ra ngay sau bước đăng ký có thể để lại một phiên bản chưa dùng cần đối soát). Cách thiết kế này tránh lệch trạng thái đọc giữa các dịch vụ khi tác vụ dừng giữa chừng (alias chưa đồng bộ sẽ tự bù ở đêm tiếp theo), đổi lại hạ tầng cần gắn persistent volume cho SQLite và mọi thao tác rollback phải đi qua lệnh `rollback` (ghi vào SQLite), không chỉnh trực tiếp trên MLflow.

**Hai MLflow tách biệt:** Không có mô hình hay bản ghi nào được chép từ MLflow nghiên cứu sang Production. Thứ duy nhất đi qua là commit chứa code và cấu hình. Production tự huấn luyện mô hình trên dữ liệu của nó. Đổi lại, muốn đưa một ứng viên mới vào vận hành thì phải build bản phát hành mới.

### 2.2. Quy trình vận hành hằng ngày

![Quy trình vận hành hằng ngày](../figures/2026-12-20-fig-daily-decision-tree.svg)

*Hình 2. Quy trình vận hành hằng ngày. Hệ thống đánh giá dự báo của ngày trước, quyết định có thay thế hoặc huấn luyện lại mô hình, sau đó tạo dự báo cho ngày tiếp theo.*

Quy trình tách hai lớp kiểm soát độc lập trước khi thay đổi mô hình đang phục vụ: **quality gate** thực hiện kiểm tra hồi cứu ngoài mẫu trên 28 ngày gần nhất (loại bỏ các mô hình có chất lượng không đạt yêu cầu với dung sai 5% so với champion trước khi tốn chi phí theo dõi), còn giai đoạn **shadow** đánh giá trực tiếp trên 14 ngày thực tế kế tiếp sau thời điểm huấn luyện để kiểm chứng khả năng thích ứng trên dữ liệu mới phát sinh. Hai bước này bổ sung cho nhau: quality gate chặn sớm các phiên bản kém ổn định ngay trong đêm huấn luyện, trong khi shadow giảm rủi ro sai lệch do chỉ đánh giá hồi cứu trên quá khứ.

Hai quy tắc xử lý cảnh báo:

- **Xét lại khi cảnh báo còn mở:** nếu cảnh báo vượt cận trên vẫn mở, hệ thống xét lại sau mỗi 14 ngày, khi không có shadow đang chạy và không bị tạm dừng.
- **Cảnh báo dưới cận dưới:** báo cho người giám sát khi có ít nhất 6 trong 28 ngày thực tế thấp hơn khoảng dự báo. Quy tắc này không kích hoạt huấn luyện lại.

---

## 3. Kết quả thực nghiệm

### 3.1. Thiết lập thực nghiệm

- **Sàng lọc đặc trưng và so sánh 7 họ mô hình (Mục 3.2):** 365 ngày của năm 2018. Mỗi mô hình được huấn luyện lại mỗi 30 ngày trên dữ liệu trước thời điểm dự báo và đánh giá bằng **raw pinball** (không áp hiệu chỉnh CQR). Hai baseline là `MA7 + ResQ` và `WeekdayAvg + ResQ`.
- **Replay so sánh chính sách huấn luyện lại (Mục 3.3):** Mô phỏng vận hành từng đêm của năm 2018 từ cùng một bản Ridge huấn luyện trên 2016–2017, có hiệu chỉnh CQR cửa sổ 56 ngày, quality gate và shadow 14 ngày.
- **Phân tích bổ sung (Mục 3.4):** Bốn thí nghiệm riêng trên năm 2018.
- **Lần chạy 2019 (Mục 3.5):** Chạy một lần theo [giao thức cố định](../giao-thuc-2019.md) trên hệ thống đầy đủ với chính sách Adaptive 6, đánh giá trên 364 ngày có số thực (thiếu ngày 01/03). Fixed và Schedule-only được phát lại riêng trên cùng cấu hình để so sánh.

**Raw pinball** tính trên khoảng gốc của mô hình. **Served pinball** tính trên khoảng sau hiệu chỉnh, là khoảng người dùng nhìn thấy. Quality gate và shadow dùng raw pinball. Mục 3.2 và các mục còn lại khác nhau về tần suất huấn luyện lại và hiệu chỉnh nên **không so sánh trực tiếp với nhau**.

Khoảng tin cậy 95% tính bằng block bootstrap ghép cặp, khối 14 ngày. Trong mọi bảng chênh lệch, số âm nghĩa là phương án nêu trước tốt hơn.

Nguồn số liệu: Bảng 3.3 lấy từ [bảng đối chiếu chính sách](../../reports/zenodo_policy_comparison.csv) và gói tổng duyệt 2018. Mục 3.5 lấy từ gói 2019. Phụ lục A lấy từ [bảng chọn mô hình](../../reports/zenodo_selection.csv).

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

### 3.3. So sánh chính sách huấn luyện lại

Các chính sách đều khởi đầu từ cùng một bản Ridge (mỗi đêm chỉ sử dụng dữ liệu tới `T−1`):

- **Fixed:** giữ nguyên mô hình ban đầu suốt năm.
- **Schedule-only:** xét huấn luyện lại mỗi 90 ngày.
- **Adaptive 4:** theo lịch 90 ngày, thêm khi có **≥ 4 ngày vượt Q90** (sau hiệu chỉnh) trong 28 ngày gần nhất. Hai lần xét cách nhau ít nhất 14 ngày.
- **Adaptive 6:** như trên với ngưỡng **≥ 6 ngày**, và xét lại khi cảnh báo còn mở. Đây là chính sách của Production (`adaptive_6_retry`).

**Bảng 3.3a. Chất lượng dự báo và độ tin cậy (365 ngày, năm 2018):**

| Policy | Served pinball ↓ | Raw pinball ↓ | Coverage 80% | Số ngày vượt Q90 | Dưới Q10 | Bề rộng TB |
|---|---:|---:|---:|---:|---:|---:|
| Fixed | 4,022 | 4,004 | 79,7% | 52 (14,2%) | 6,0% | 40,09 |
| Schedule-only | 3,984 | 3,982 | 79,2% | 46 (12,6%) | 8,2% | 39,48 |
| Adaptive 4 | 3,971 | 3,975 | 79,2% | 46 (12,6%) | 8,2% | 39,58 |
| Adaptive 6 | 3,976 | 3,978 | 80,0% | 42 (11,5%) | 8,5% | 39,59 |
| `MA7 + ResQ` *(baseline)* | 4,228 | 4,228 | 77,3% | 46 (12,6%) | 10,1% | 38,50 |

**Bảng 3.3b. Hoạt động vận hành (tìm kiếm & vòng đời mô hình):**

| Policy | Trigger tìm kiếm (theo lịch + cảnh báo) | Qua quality gate (vào shadow) | Promote / Giữ nguyên / Chưa xong |
|---|---|---:|---|
| Fixed | 0 | 0 | 0 / 0 / 0 |
| Schedule-only | 4 + 0 | 4 | 3 / 0 / 1 |
| Adaptive 4 | 2 + 4 | 6 | 3 / 3 / 0 |
| Adaptive 6 | 2 + 3 | 5 | 4 / 0 / 1 |

| Cặp so sánh (served pinball) | Chênh lệch | 95% CI |
|---|---:|---|
| Schedule-only − Fixed *(chính)* | −0,038 | −0,101 đến 0,005 |
| Adaptive 6 − Schedule-only *(chính)* | −0,008 | −0,023 đến 0,003 |
| Adaptive 6 − Fixed | −0,046 | −0,109 đến −0,003 |
| Adaptive 6 − MA7 | −0,252 | −0,413 đến −0,043 |

- **Chưa chứng minh được lợi ích của huấn luyện lại theo cảnh báo.** Cả hai cặp so sánh chính đều có khoảng tin cậy chứa 0. Adaptive 6 chỉ tốt hơn Schedule-only 0,2%.
- **Chọn mô hình ảnh hưởng nhiều hơn chọn chính sách.** Bảng dưới chạy cùng các chính sách từ hai mô hình khởi đầu. Đổi sang Ridge giảm served pinball ở cả bốn chính sách. Khoảng cách giữa chính sách tốt nhất và kém nhất cũng giảm từ 0,161 xuống 0,051.
- **Quy tắc xét lại khi cảnh báo còn mở chưa kích hoạt lần nào trong 2018**, nên chưa có bằng chứng nó tốt hay xấu.
- **Hiệu chỉnh khoảng cải thiện độ phủ, không cải thiện pinball của Ridge.** Độ phủ tăng từ 76,4% lên 79,7%, pinball đổi từ 3,984 thành 3,990.

| Served pinball 2018 theo mô hình khởi đầu | Fixed | Schedule-only | Adaptive 4 | Adaptive 6 |
|---|---:|---:|---:|---:|
| `HistGBDT` | 4,256 | 4,216 | 4,220 | 4,095 |
| `Ridge + ResQ` | 4,022 | 3,984 | 3,971 | 3,976 |

*(Các lần chạy `HistGBDT` có ba cột thời tiết và chưa có quy tắc xét lại. Số liệu gốc ở commit `70831ea`.)*

![Pinball và độ phủ 28 ngày của năm 2018](../figures/2026-12-23-fig-2018-28-ngay.png)

*Hình 4. Served pinball và độ phủ trung bình 28 ngày trong năm 2018. MA7 không có trong hình.*

### 3.4. Phân tích bổ sung trên 2018

Phương pháp được commit trước khi chạy. Số liệu đầy đủ: [phân tích bổ sung 2018](../phan-tich-bo-sung-2018.md).

| Phân tích | Kết quả | Kết luận |
|---|---|---|
| **Điểm thay đổi nhu cầu (PELT)** | Trên dữ liệu đến hết 2018 chỉ có một mốc: tuần 09/01/2017, từ 409 lên 489 đơn vị/tuần | Bỏ sót đợt tăng mùa xuân và tháng 12/2018 |
| **Huấn luyện lại mỗi 1 / 7 / 90 ngày** | Raw pinball 3,971 / 3,987 / 3,978, với 365 / 53 / 5 lần huấn luyện | Không phân biệt được ba tần suất |
| **Cộng trung vị sai lệch 14 ngày vào Q50** | MAE của Adaptive 6 tăng từ 12,36 lên 13,24; riêng tháng 12 từ 15,6 lên 19,1 | Dự báo kém đi, không áp dụng |
| **Cảnh báo có xét độ lớn mức vượt** | Không mở lần nào trong 2018. Quy tắc đếm mở 7 đợt trên Fixed và 4 đợt trên Schedule-only | Bỏ qua cả đợt tháng 12, không áp dụng |

Sau lần chạy 2019, PELT được chạy trên 2016–2019 với đúng tham số cũ và tìm thấy hai mốc: tuần 12/03/2018 (440 lên 539 đơn vị/tuần) và tuần 11/11/2019 (lên 736). Mốc tháng 3/2018 chỉ hiện ra khi có thêm dữ liệu 2019, nên phương pháp này không dùng để cảnh báo sớm được.

### 3.5. Lần chạy 2019

Giao thức được cố định trước đêm đầu tiên. Hệ thống chạy một lần ngày 23/12/2026, không ai can thiệp ([nhật ký](../luu-tru/nhat-ky-2019.md)). Năm 2019 **không phải tập kiểm tra chưa từng xem**: ngày 06/12/2026 nhóm đã chạy backtest và replay trên năm này.

**Bảng 3.5. Chất lượng dự báo (364 ngày, năm 2019):**

| Policy | Served pinball ↓ | Raw pinball ↓ | MAE | Coverage 80% | Số ngày vượt Q90 | Dưới Q10 | Bề rộng TB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | 5,087 | 5,136 | 15,54 | 78,6% | 45 (12,4%) | 9,1% | 47,97 |
| Schedule-only | 5,054 | 5,080 | 15,35 | 79,4% | 42 (11,5%) | 9,1% | 48,16 |
| Adaptive 6 *(Production)* | 5,057 | 5,087 | 15,32 | 78,8% | 42 (11,5%) | 9,6% | 48,33 |
| `MA7 + ResQ` *(baseline)* | 5,423 | 5,423 | 15,95 | 76,1% | 42 (11,5%) | 12,4% | 45,41 |

| Cặp so sánh (served pinball) | Chênh lệch | 95% CI |
|---|---:|---|
| Schedule-only − Fixed *(chính)* | −0,033 | −0,086 đến 0,010 |
| Adaptive 6 − Schedule-only *(chính)* | +0,003 | −0,027 đến 0,029 |
| Adaptive 6 − Fixed | −0,030 | −0,087 đến 0,019 |
| Adaptive 6 − MA7 | −0,366 | −0,844 đến −0,111 |

- **Không chính sách nào trong ba chính sách tốt hơn rõ rệt.** Mọi khoảng tin cậy giữa ba chính sách đều chứa 0.
- **Production tốt hơn MA7.** Khoảng 52% phần hơn đến từ tháng 2. MA7 không được hiệu chỉnh khoảng, nên chênh lệch gồm cả ảnh hưởng của bước hiệu chỉnh.
- **Độ phủ 78,8%**, gần mức mục tiêu 80%.
- **Sai số tăng so với 2018**, từ 3,976 lên 5,057. Nhu cầu trung bình cũng tăng từ 72,1 lên 82,6 đơn vị/ngày.

**Vòng đời mô hình trong năm 2019:** 6 lần xét, 3 promote, 2 reject, 1 chưa xong khi hết năm. Chi tiết ở Phụ lục B. Có 5 đợt cảnh báo vượt cận trên, 1 đợt dưới cận dưới, 5 đợt sai số cao, 3 đợt độ phủ thấp, 6 đợt trôi dạt nhu cầu. Quy tắc xét lại kích hoạt một lần (20/12) và chưa có kết quả.

**Ridge không giữ được ưu thế trên 2019.** Lần chạy ngày 06/12 dùng gradient boosting và chính sách khi đó đạt điểm tốt hơn trên cùng 363 ngày:

| Lần chạy 2019 | Served pinball ↓ | Raw pinball ↓ | MAE | Coverage 80% | Số ngày vượt Q90 |
|---|---:|---:|---:|---:|---:|
| Gradient boosting (commit `7d37a41`) | **4,840** | **4,807** | **14,59** | 81,5% | 35 |
| Ridge, Adaptive 6 *(Production)* | 5,064 | 5,095 | 15,35 | 78,8% | 42 |
| Chênh lệch, Ridge − gradient boosting (95% CI) | +0,224 (−0,026 đến 0,439) | +0,288 (0,013 đến 0,564) | – | – | – |

Với raw pinball, khoảng tin cậy không chứa 0; với served pinball thì có. Hai lần chạy khác nhau cả về mô hình lẫn chính sách nên chưa tách được nguyên nhân. Nhóm không đổi mô hình theo kết quả này vì giao thức không cho phép chỉnh theo 2019.

![Pinball và độ phủ 28 ngày của năm 2019](../figures/2026-12-23-fig-2019-28-ngay.png)

*Hình 5. Served pinball và độ phủ trung bình 28 ngày trong năm 2019. MA7 không có trong hình.*

### 3.6. Phân tích sai số tháng 12

| Adaptive 6 | Nhu cầu TB tháng 12 | 11 tháng trước | Served pinball tháng 12 | Coverage tháng 12 | Dự báo thiếu TB |
|---|---:|---:|---:|---:|---:|
| 2018 | 87,8 | 70,6 | 5,07 | 71,0% | 7,5 đơn vị/ngày |
| 2019 | 105,6 | 80,4 | 9,17 | 71,0% | 7,8 đơn vị/ngày |

Cả hai năm, nhu cầu tăng mạnh trong tháng 12 và mô hình không theo kịp. Năm 2018, nhu cầu đổi mức từ ngày 13/12 và dự báo mất khoảng một tuần để bắt kịp; MA7 đạt 4,98, tốt hơn Production trong tháng này. Năm 2019, sai số tập trung ở ba ngày nhu cầu vượt xa khoảng dự báo: 05/12 (208), 13/12 (186) và 15/12 (207). Không chính sách nào có served pinball tháng 12/2019 dưới 9.

Với `HistGBDT`, 11 mô hình có sẵn ngày 01/12/2018 dự báo thiếu trung bình **15–22 đơn vị/ngày**, phù hợp với hạn chế ngoại suy của mô hình cây. Ridge giảm mức thiếu này nhưng không loại bỏ được.

![Nhu cầu và dự báo tháng 12](../figures/2026-12-23-fig-thang-12.png)

*Hình 6. Nhu cầu thực tế, dự báo Q50 và khoảng dự báo sau hiệu chỉnh của Adaptive 6, từ 15/11 đến 31/12 của hai năm.*

### 3.7. Hạn chế của kết quả hiện tại

1. **Chưa có đánh giá độc lập về chất lượng mô hình.** Ridge được chọn trên chính năm 2018, còn năm 2019 đã được xem trước khi cố định giao thức.
2. **Chưa vận hành thật.** Hệ thống phát lại dữ liệu lịch sử với nhịp 20 giây mỗi đêm. Chưa có nhân viên bệnh viện dùng thử. Dữ liệu là của một bệnh viện ở Nam Ninh, Trung Quốc.
3. **Quality gate chưa loại ứng viên nào.** Cả 11 ứng viên của hai năm đều qua gate. Trong gate, challenger được huấn luyện lại mỗi 7 ngày còn champion giữ cố định, nên phép so sánh có thể lợi cho challenger.
4. **Shadow 14 ngày nhiễu.** Trên 728 cặp phiên bản `HistGBDT` năm 2018, mô hình tốt hơn trong 14 ngày chỉ giữ được ưu thế ở 28 ngày sau với tỷ lệ **47,4%** (28 ngày: 53,8%; 42 ngày: 60,8%). Với Ridge, nhìn lại 4 quyết định có đủ 90 ngày theo dõi trong một replay 2018 theo cấu hình Dev, chỉ 1 quyết định đúng; chênh lệch giữa hai bản tối đa 0,02. Quyết định thứ năm chỉ có 31 ngày theo dõi và sai.
5. **Tiêu chí quyết định lệch với tiêu chí báo cáo.** Shadow quyết định bằng raw pinball, còn người dùng nhận khoảng sau hiệu chỉnh. Trong 9 lần shadow đã chốt của hai năm, 5 lần hai chỉ số cho hướng ngược nhau (Phụ lục B).
6. **Một số thông số chưa có căn cứ từ dữ liệu:** ngưỡng cảnh báo sai số (1,5) và độ phủ (0,15), khoảng cách 14 ngày giữa hai lần xét.

---

## 4. Các quyết định thiết kế và cơ sở lựa chọn

- **Bối cảnh sử dụng dự báo:** Dự báo hằng ngày hỗ trợ nhân viên tham khảo, không tự động đặt hàng. Promote nhầm một mô hình yếu hơn chỉ làm giảm độ chính xác cho tới lần huấn luyện lại kế tiếp, nên quality gate và shadow ưu tiên không chặn nhầm mô hình tốt.
- **Mô hình khởi đầu là `Ridge + ResQ`:** Nhóm chọn gradient boosting trước theo đánh giá chủ quan. Trên 2018, raw pinball của Ridge là 3,976, của ba mô hình cây là 4,26–4,27, nên nhóm đổi sang Ridge và chạy lại các nghiên cứu. Đánh đổi: trên 2019, lần chạy Ridge có điểm kém hơn lần chạy gradient boosting (Mục 3.5).
- **Bỏ ba cột thời tiết:** 0/7 mô hình chọn chúng. Hệ thống bớt được một nguồn dữ liệu phải thu thập.
- **Ngưỡng cảnh báo (`k = 6` ngày vượt Q90 trong 28 ngày):** Khi mô hình hoạt động đúng thiết kế (10% số ngày vượt Q90), mô phỏng giả định **các ngày độc lập (i.i.d.)** cho thấy `k = 4` phát sinh trung bình **6,4 lần báo động giả/năm**, còn `k = 6` là **2,1 lần/năm**. Mô phỏng không xét tương quan giữa các ngày. Trên 2018, hai ngưỡng cho served pinball gần như bằng nhau (3,971 và 3,976), trong khi `k = 4` cần thêm một lần xét.
- **Xét lại khi cảnh báo còn mở, mỗi 14 ngày:** Nếu không có quy tắc này, cảnh báo bị chặn ngay đêm đầu (đang có shadow hoặc đang tạm dừng) sẽ không bao giờ được xét lại. Quy tắc kích hoạt 0 lần trong 2018 và 1 lần trong 2019.
- **Cảnh báo dưới cận dưới (`6/28` ngày) chỉ báo cho người:** Bổ sung vì hệ thống chưa có cảnh báo sớm khi nhu cầu giảm. Quy tắc này không kích hoạt huấn luyện lại. Năm 2019 mở một đợt, 17 ngày.
- **Quality gate giữ dung sai 5% (28 ngày ngoài mẫu):** Gate chỉ là lớp lọc sơ bộ. Nếu siết dung sai về 0%, 6 trong 11 ứng viên của hai năm sẽ bị chặn, trong đó 5 ứng viên sau đó thắng shadow. Đánh đổi: với mức 5%, gate chưa loại ứng viên nào.
- **Gate vẫn huấn luyện lại challenger mỗi 7 ngày:** Nhóm chấp nhận và nêu là giới hạn. Ảnh hưởng chưa đo.
- **Cửa sổ shadow 14 ngày ghép cặp, hòa thì promote:**
  - Mở rộng lên 28–42 ngày chỉ tăng tỷ lệ đúng chiều lên 53,8–60,8% nhưng làm chậm thời điểm dùng mô hình mới.
  - Không đặt biên thắng tối thiểu. Mức thắng lớn nhất trong 9 lần shadow đã chốt là 3,0%, nên biên 5% sẽ chặn mọi lần thay mô hình.
  - Không đặt trần ngày lịch cho 2019, vì năm này chỉ thiếu một ngày nên trần 28 ngày không thể có tác dụng.
- **Điền ngày thiếu 01/03/2019 bằng số của cùng thứ tuần trước:** Ngày này không dùng để huấn luyện hay chấm điểm. Quy tắc đặt trước là chỉ đổi cách điền nếu nó kém cách tốt nhất hơn 1% và thua ít nhất 8/12 tháng. Trên 2018, nó kém 0,09% và thua 6/12 tháng nên được giữ.
- **Dùng PELT (Killick et al., 2012) để đọc kết quả, không dùng để ra quyết định:** Penalty chọn một lần trên dữ liệu 2016–2017 rồi cố định. PELT bỏ sót đợt tăng mùa xuân 2018 khi chỉ có dữ liệu đến hết 2018.
- **Không huấn luyện lại hằng ngày:** Nếu huấn luyện lại mỗi ngày, bước shadow mất ý nghĩa và sinh 365 phiên bản/năm. Thí nghiệm ở Mục 3.4 không thấy lợi ích rõ rệt.
- **Tiêu chí so sánh:** Served pinball trung bình trên ba phân vị, block bootstrap 14 ngày kèm độ nhạy 7 và 28 ngày, ấn định trước hai cặp so sánh chính. Gate và shadow dùng raw pinball vì challenger mới chưa đủ lịch sử hiệu chỉnh.
- **SQLite làm source of truth:** Vòng chạy đêm đọc phiên bản mô hình từ SQLite. MLflow lưu artifact và được đồng bộ alias sau. Chỉnh alias thủ công trên MLflow không ảnh hưởng tới dự báo và sẽ bị ghi đè. Rollback đi qua lệnh `rollback`. Hạ tầng cần gắn persistent volume cho cơ sở dữ liệu này.
- **Hai MLflow, và Grafana cho giám sát:** Tách nghiên cứu khỏi hồ sơ chạy thật. Người giám sát chỉ theo dõi; vòng chạy đêm ra quyết định. Đánh đổi: thêm một máy chủ phải duy trì.

Các mức 1% và 8/12 tháng, cùng các mức tương tự trong giao thức 2019, do Claude đề xuất và nhóm chấp nhận, không suy ra từ dữ liệu.

---

## 5. Vấn đề cần trao đổi với giảng viên

1. **Trình bày kết quả 2019:** Lần chạy Ridge theo giao thức có điểm kém hơn lần chạy gradient boosting trước đó. Cần thống nhất cách trình bày và mức kết luận về lựa chọn mô hình.
2. **Tiêu chí của shadow:** Raw pinball và served pinball cho hướng ngược nhau trong 5/9 lần. Cần thống nhất đây là hạn chế cần nêu hay hướng phát triển tiếp.
3. **Mốc thời gian độc lập cho giao thức:** Giao thức và kết quả hiện chỉ có trên máy của nhóm. Cần gửi giảng viên mã băm của hai gói.
4. **Tái lập bởi người ngoài nhóm:** Cần một người chạy lại từ gói theo [hướng dẫn](../tai-lap.md).
5. **Yêu cầu phối hợp hạ tầng:** Xác nhận cấu hình persistent volume cho SQLite với thành viên phụ trách hạ tầng.

---

## 6. Kế hoạch tiếp theo

1. Sửa khóa luận, slide và kịch bản theo các điểm phát hiện khi rà soát, rồi biên dịch lại.
2. Hoàn thiện các phép kiểm tra bổ sung của bộ kiểm chứng và chạy trên hai gói đã niêm phong.
3. Sửa Grafana để biểu đồ báo rõ khi khoảng ngày đang chọn không có dữ liệu.
4. Chạy lại toàn bộ bộ kiểm thử trên commit cuối.
5. Bổ sung thông tin hành chính, thông tin bệnh viện và bảng phân công còn thiếu trong khóa luận.
6. Đẩy mã lên GitHub, chạy CI và chọn giấy phép.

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

## Phụ lục B. Đánh giá các lần chạy shadow (Adaptive 6, năm 2018 và 2019)

So sánh challenger với champion trên cùng 14 ngày shadow. Phần trăm dương nghĩa là challenger kém hơn. Quyết định dựa trên cột raw pinball.

| Ngày xét | Trigger | Ở gate | Kết quả | Raw pinball: champ → chall | Served pinball: champ → chall | Hai chỉ số |
|---|---|---:|---|---|---|---|
| 29/01/2018 | Cảnh báo | −0,5% | `12/02` promote v1 → v2 | 3,262 → 3,243 (−0,6%) | 3,156 → 3,292 (+4,3%) | Ngược |
| 05/04/2018 | Cảnh báo | +1,9% | `19/04` promote v2 → v3 | 5,638 → 5,623 (−0,3%) | 5,547 → 5,375 (−3,1%) | Cùng |
| 04/07/2018 | Theo lịch | +1,1% | `18/07` promote v3 → v4 | 4,002 → 3,937 (−1,6%) | 3,945 → 3,983 (+1,0%) | Ngược |
| 02/10/2018 | Theo lịch | +0,1% | `16/10` promote v4 → v5 | 4,194 → 4,122 (−1,7%) | 4,157 → 4,049 (−2,6%) | Cùng |
| 18/12/2018 | Cảnh báo | −0,2% | v6 chưa chốt khi hết năm | – | – | – |
| 02/02/2019 | Cảnh báo | +1,1% | `16/02` promote v1 → v2 | 11,684 → 11,684 (−0,0%) | 10,675 → 10,744 (+0,6%) | Ngược |
| 03/05/2019 | Theo lịch | +2,0% | `17/05` promote v2 → v3 | 4,147 → 4,021 (−3,0%) | 4,127 → 4,166 (+1,0%) | Ngược |
| 01/08/2019 | Theo lịch | +0,7% | `15/08` giữ v3 (bỏ v4) | 4,791 → 4,816 (+0,5%) | 4,950 → 5,059 (+2,2%) | Cùng |
| 25/10/2019 | Cảnh báo | −1,3% | `08/11` promote v3 → v5 | 4,351 → 4,221 (−3,0%) | 4,396 → 4,340 (−1,3%) | Cùng |
| 05/12/2019 | Cảnh báo | −2,5% | `19/12` giữ v5 (bỏ v6) | 15,347 → 15,515 (+1,1%) | 14,828 → 14,702 (−0,9%) | Ngược |
| 20/12/2019 | Cảnh báo, xét lại | −0,3% | v7 chưa chốt khi hết năm | – | – | – |
