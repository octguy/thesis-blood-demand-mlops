# Báo cáo tiến độ 07/12 – 20/12/2026

> **Phạm vi:** Dữ liệu, mô hình dự báo và vòng đời MLOps giai đoạn 07/12 – 20/12/2026 (tiếp theo báo cáo 06/12). Phần hạ tầng triển khai (chuyển từ thử nghiệm k3s/Argo CD sang Docker Compose nội bộ và AWS) do thành viên phụ trách hạ tầng thực hiện và tách riêng khỏi báo cáo này.
> **Dữ liệu:** Mọi kết quả thực nghiệm trong báo cáo này sử dụng bộ dữ liệu công khai Zenodo 14651033 (nhu cầu tiểu cầu tại Nam Ninh), không chứa số liệu bệnh viện. Các phiên bản trước của hệ thống đã được đánh giá trên dữ liệu năm 2019 (chẳng hạn [commit `7d37a41`](https://github.com/octguy/thesis-blood-demand-mlops/commit/7d37a414a893c1cf570c880d24ca1b6feae7b8d0) ngày 07/12 có bảng monitoring 363 ngày từ `01/01` đến `30/12/2019`). Trong đợt này, nhóm sử dụng dữ liệu năm 2018 để phát triển và so sánh chính sách; lần chạy kế tiếp trên năm 2019 sẽ là **đánh giá lại theo thời gian sau khi cố định quy tắc (frozen temporal re-evaluation)**, không phải kiểm chứng hoàn toàn chưa từng quan sát.
> **Thuật ngữ chính:** *pinball loss* là hàm mất mát đo sai số dự báo phân vị (trung bình trên Q10, Q50, Q90; phân biệt *raw pinball* trước hiệu chỉnh và *served pinball* sau hiệu chỉnh CQR); *champion* là mô hình đang phục vụ; *challenger* là mô hình mới được đề xuất; *quality gate* là bước kiểm tra đầu vào ngoài mẫu trước khi đưa mô hình mới vào thử nghiệm; *shadow* là giai đoạn chạy song song challenger với champion mà chưa phát hành dự báo của challenger ra giao diện.

---

## Tóm tắt kết quả chính

Trong hai tuần qua, nhóm đã hoàn thiện quản lý phiên bản dữ liệu/thời tiết bằng DVC trên Cloudflare R2, mở rộng sang 7 họ mô hình kèm ràng buộc `columns` tường minh, chuyển trạng thái vận hành sang mô hình SQLite-first (đồng bộ alias MLflow sau khi commit) và xây dựng công cụ replay so sánh 4 chính sách huấn luyện lại trên năm 2018.

- **Lựa chọn mô hình & đặc trưng (Mục 3.2, refit mỗi 30 ngày, raw pinball):** Nhóm 4 mô hình tuyến tính đạt raw pinball thấp hơn khoảng **7%** so với 3 mô hình cây (**3,98–3,99** so với **4,26–4,27**) và tốt hơn baseline `MA7 + ResQ` **5,6–6,0%**; các biến thời tiết bị loại ở cả **7/7** mô hình.
- **So sánh chính sách huấn luyện lại (Mục 3.3, HistGBDT, served pinball):** So với `Schedule-only` (4,216), `Adaptive 6` đạt **4,095** (**+2,87%** tốt hơn), nhưng khoảng tin cậy 95% block bootstrap 14 ngày vẫn cắt qua 0 (**−0,02% đến +5,47%**; độ nhạy 7 ngày: **+0,27% đến +5,26%**, 28 ngày: **−0,26% đến +5,41%**) và **91,65%** phần cải thiện tập trung vào hai đợt ngắn (`14–31/05` và tháng 12; 316 ngày còn lại chỉ **0,30%**).
- **Minh bạch lịch sử đánh giá & giới hạn hiện tại:** Các phiên bản cũ đã từng chạy trên dữ liệu 2019 (commit `7d37a41`). Đường chạy tự động hiện vẫn huấn luyện lại theo `champion_spec` cũ (`HistGBDT`), trong khi chọn mô hình đa họ nằm ở đường đề xuất riêng. Nhóm cần cố định giao thức thí nghiệm, hợp nhất tập đặc trưng và chạy lại bản 2018 sạch (không `dirty`) trước khi thực hiện đánh giá lại trên năm 2019.

---

## 1. Tiến độ thực hiện

### 1.1. Dữ liệu và quản lý phiên bản

- **Pipeline thời tiết và DVC trên Cloudflare R2 (07/12, đã commit):** Xây dựng luồng thu thập dữ liệu thời tiết TP.HCM từ Open-Meteo (lịch sử, hiện tại và dự báo) và quản lý 5 năm dữ liệu bằng DVC trên Cloudflare R2, tách remote riêng cho dữ liệu bệnh viện đã ẩn danh để không đi vào Git hay Docker image.

### 1.2. Phân tích và lựa chọn mô hình

- **EDA, đánh giá feature tiềm năng và bổ sung các họ model khác nhau (13–19/12):** Xây dựng bộ notebook phân tích (`notebooks/eda.ipynb`, `predictor_screening.ipynb`, `predictor_selection.ipynb`) và CLI `notebooks/freeze_predictors.py` theo hướng Motamedi et al. (2024): đánh giá từng đặc trưng độc lập trước khi kiểm tra tác động có điều kiện khi ghép nhóm, đồng thời tách riêng dịp Tết với các ngày lễ thường.
- **Mở rộng sang 7 họ mô hình:** Bên cạnh `Lasso + ResQ` và `HistGBDT`, nhóm bổ sung `Ridge + ResQ`, `ElasticNet + ResQ`, `Quantile regression`, `LightGBM` và `XGBoost` (điều chỉnh cấu hình XGBoost 3.4 lên 300 cây và `min_child_weight = 1` để cải thiện tốc độ hội tụ ở hai phân vị đuôi Q10/Q90).

### 1.3. Hoàn thiện hệ thống MLOps

- **Feature và quy trình duyệt mô hình ứng viên (16–20/12):** Người thêm mô hình phải khai báo tường minh danh sách `columns` cho từng cấu hình; lớp bọc `FeatureModel` trên MLflow lưu `required_columns` để lọc bỏ cột thừa và báo lỗi ngay khi thiếu cột lúc dự báo hoặc tải lại mô hình. Bổ sung `src/bloodcast/ops/candidates.py` yêu cầu các mục khai báo theo tên trong catalog phải có `columns` và `status: approved` trước khi đưa vào vận hành (các đặc tả inline kế thừa vẫn có thể bỏ qua trường `status`).
- **SQLite làm source of truth và đồng bộ alias MLflow (20/12):** Chuyển sang ghi trạng thái vận hành vào SQLite trước rồi đồng bộ alias lên MLflow sau, kèm cơ chế tự đồng bộ bù ở đêm kế tiếp nếu quá trình chạy gặp sự cố (đã có kiểm thử mô phỏng gián đoạn).
- **Công cụ replay so sánh chính sách trên năm 2018 (20/12):** Xây dựng `bloodcast.ops.compare` để mô phỏng vận hành cả năm 2018 cho 4 chính sách huấn luyện lại (`Fixed`, `Schedule-only`, `Adaptive 4`, `Adaptive 6`).

---

## 2. Kiến trúc và quy trình vận hành

### 2.1. Kiến trúc tổng thể

![Kiến trúc MLOps Bloodcast — Code, Model, Data](../figures/2026-12-20-fig-mlops-architecture.svg)

*Hình 1. Kiến trúc MLOps phân theo môi trường triển khai (trục ngang) và luồng Code, Model, Data (trục dọc).*

**Đẩy mã nguồn và khai báo mô hình thay vì đẩy file mô hình đã huấn luyện (*Deploy Code, Not Models*):** Dữ liệu bệnh viện không nằm trên máy phát triển và không được phép đi vào Git hay Docker image. Do đó, nhánh phát triển chỉ đưa mã nguồn cùng file `Model Spec` (các mục theo tên trong catalog phải khai báo `columns` và `status: approved`; đặc tả inline cũ có thể bỏ qua `status`) qua CI/CD và `Contract Guard`. Ở runtime, thứ tự thực tế trong `daily.py` là: **vượt quality gate → huấn luyện & đăng ký phiên bản mới vào MLflow Registry → chạy shadow 14 ngày → promote hoặc reject**. Bản demo trực tiếp hiện chạy trên **Docker Compose** cục bộ; nhánh triển khai AWS/Terraform được quản lý riêng và chưa kiểm chứng đầu-cuối trong báo cáo này.

**Tách biệt đường dữ liệu riêng tư và kiểm soát rò rỉ theo thời gian:** Mọi bộ dữ liệu lịch sử được quản lý phiên bản bằng DVC trên Cloudflare R2 với remote tách riêng cho dữ liệu bệnh viện đã ẩn danh, đảm bảo cùng một codebase chạy được trên cả dữ liệu công khai lẫn dữ liệu thực tế mà không phát sinh nguy cơ lộ dữ liệu qua repo hay image. Trước khi đưa vào vòng chạy đêm, tầng chuẩn bị dữ liệu luôn cắt chặt mốc trước thời điểm dự báo và loại các ngày phải điền khỏi tập huấn luyện và đánh giá.

**SQLite làm source of truth cho trạng thái vận hành, đồng bộ alias MLflow sau:** Vì tác vụ hằng đêm chỉ có một tiến trình ghi trong khi ở cấu hình vận hành chuẩn FastAPI và Streamlit chỉ đọc (riêng chế độ demo cục bộ mở thêm endpoint điều khiển vào kho Dev tách biệt), toàn bộ trạng thái vận hành, dự báo và cảnh báo được commit trọn trong một transaction SQLite trước khi **đồng bộ alias (`champion`/`challenger`)** lên MLflow (lưu ý: bước đăng ký phiên bản artifact diễn ra trước khi vào shadow, nên nếu sự cố xảy ra ngay sau bước đăng ký có thể để lại một phiên bản chưa dùng cần đối soát). Cách thiết kế này tránh lệch trạng thái đọc giữa các dịch vụ khi tác vụ dừng giữa chừng (alias chưa đồng bộ sẽ tự bù ở đêm tiếp theo), đổi lại hạ tầng cần gắn persistent volume cho SQLite và mọi thao tác rollback cần thực hiện qua SQLite thay vì chỉnh trực tiếp trên MLflow.

### 2.2. Quy trình vận hành hằng ngày

![Quy trình vận hành hằng ngày](../figures/2026-12-20-fig-daily-decision-tree.svg)

*Hình 2. Quy trình vận hành hằng ngày. Hệ thống đánh giá dự báo của ngày trước, quyết định có thay thế hoặc huấn luyện lại mô hình, sau đó tạo dự báo cho ngày tiếp theo.*

Quy trình tách hai lớp kiểm soát độc lập trước khi thay đổi mô hình đang phục vụ: **quality gate** thực hiện kiểm tra hồi cứu ngoài mẫu trên 28 ngày gần nhất (loại bỏ các mô hình có chất lượng không đạt yêu cầu với dung sai 5% so với champion trước khi tốn chi phí theo dõi), còn giai đoạn **shadow** đánh giá trực tiếp trên 14 ngày thực tế kế tiếp sau thời điểm huấn luyện để kiểm chứng khả năng thích ứng trên dữ liệu mới phát sinh. Hai bước này bổ sung cho nhau: quality gate chặn sớm các phiên bản kém ổn định ngay trong đêm huấn luyện, trong khi shadow giảm rủi ro sai lệch do chỉ đánh giá hồi cứu trên quá khứ.

---

## 3. Kết quả thực nghiệm trên dữ liệu 2018

### 3.1. Thiết lập thực nghiệm

Các thí nghiệm trên năm phát triển 2018 (365 ngày) được chia thành hai quy trình đánh giá độc lập với thiết lập khác nhau:

- **Sàng lọc đặc trưng và so sánh 7 họ mô hình (Mục 3.2):** Mỗi mô hình được huấn luyện lại định kỳ mỗi 30 ngày trên dữ liệu trước thời điểm dự báo và đánh giá trực tiếp bằng **raw pinball** (không áp hiệu chỉnh CQR), lấy hai baseline `MA7 + ResQ` (trung bình trượt 7 ngày ghép phân vị sai số quá khứ) và `WeekdayAvg + ResQ` làm mốc so sánh.
- **Replay so sánh 4 chính sách huấn luyện lại (Mục 3.3):** Mô phỏng vận hành từng đêm trên năm 2018, xuất phát từ cùng một bản `HistGBDT` ban đầu (huấn luyện trên 2016–2017, lấy 2017 làm mốc giám sát, áp hiệu chỉnh khoảng CQR cửa sổ 56 ngày), chỉ huấn luyện lại khi tới lịch hoặc có cảnh báo và phải qua quality gate lẫn shadow 14 ngày.

Do khác biệt về tần suất huấn luyện lại và lớp hiệu chỉnh CQR, giá trị pinball ở Mục 3.2 (chẳng hạn `Ridge + ResQ = 3,976`) và Mục 3.3 (`Adaptive 6 = 4,095`) **không so sánh trực tiếp với nhau**. Ngoài ra, trong code hiện hành, đường chạy tự động hằng đêm (`daily.py`) vẫn huấn luyện lại đúng cấu hình `champion_spec` đang phục vụ (`HistGBDT`), còn việc đề xuất mô hình khác họ đi qua đường riêng (`propose_challenger`). Do đó thí nghiệm replay ở Mục 3.3 đánh giá cơ chế kích hoạt huấn luyện lại cùng họ trước khi hợp nhất tập mô hình ứng viên đa họ.

*(Ghi chú truy vết: kết quả lưu trữ của lần chạy 2018 hiện gắn nhãn `e99d3e3-dirty` dù mã băm dữ liệu nguồn khớp với file Zenodo cục bộ; nhóm cần chạy lại trên một commit sạch, cố định cấu hình và lưu đầy đủ bảng điểm từng ngày trước khi bảo vệ.)*

### 3.2. Lựa chọn đặc trưng và mô hình

![So sánh 7 họ mô hình và 2 baseline trên năm dev 2018](../figures/2026-12-20-fig-model-selection.png)

*Hình 3. Raw pinball (trái) và tỷ lệ ngày thực tế vượt cận trên Q90 (phải) của 7 họ mô hình và 2 baseline trên năm dev 2018 (refit định kỳ 30 ngày). Số liệu chi tiết từng mô hình xem Phụ lục A.*

| Họ mô hình | Các mô hình đánh giá | Tập đặc trưng được chọn trên 2018 |
|---|---|---|
| Tuyến tính | Ridge + ResQ, ElasticNet + ResQ, Lasso + ResQ, Quantile regression | `roll_sum_7`, `holiday_x_weekday` |
| Cây quyết định (LightGBM / XGBoost) | LightGBM, XGBoost | `lag_1`, `lag_7` |
| Cây quyết định (HistGBDT) | HistGBDT | `lag_1`, `roll_mean_28`, 4 biến ngày lễ (`holiday*`) |

Trên dữ liệu 2018, cả bốn mô hình tuyến tính đạt raw pinball trong khoảng **3,98–3,99** (tốt hơn baseline `MA7 + ResQ` khoảng **5,6–6,0%** và thấp hơn nhóm mô hình cây khoảng **7%**), đồng thời cùng hội tụ về hai đặc trưng `roll_sum_7` và `holiday_x_weekday`. Ngược lại, cả ba mô hình cây đạt **4,26–4,27** (kém nhẹ `MA7 + ResQ`), độ phủ khoảng 80% giảm xuống **71,5–72,3%** và tỷ lệ ngày vượt cận trên Q90 tăng lên **20,5–21,4%** (so với mức mục tiêu 10%). Một giả thuyết hợp lý cho chênh lệch này là nhu cầu tiểu cầu năm 2018 tăng **15,6%** so với giai đoạn 2016–2017, khiến hạn chế ngoại suy của nhóm mô hình cây lộ rõ khi nhu cầu vượt vùng giá trị huấn luyện.

Về đặc trưng ngoại sinh, cả ba biến thời tiết (`max_temp`, `min_temp`, `rainy`) chỉ được chọn ở **0/7** mô hình (tức bị loại hoàn toàn ở cả bảy họ mô hình); khi kiểm tra tác động có điều kiện trên tập rút gọn, **4/21** trường hợp cho kết quả xấu đi có ý nghĩa thống kê (`Harm`, khoảng tin cậy 95% nằm dưới 0, mạnh nhất là `min_temp` làm HistGBDT giảm **−3,05%**). Cần lưu ý rằng các kết quả trên mới mang tính tham khảo vì việc chọn đặc trưng và đánh giá đều thực hiện trên năm 2018 nên kết quả có thể lạc quan do sai lệch lựa chọn; toàn bộ các cấu hình trong `configs/public/zenodo_candidates.yaml` hiện vẫn giữ `status: proposed` chờ duyệt.

### 3.3. So sánh chính sách huấn luyện lại

Bốn chính sách đều khởi đầu từ cùng bản HistGBDT ban đầu (mỗi đêm chỉ sử dụng dữ liệu tới `T−1`):

- **Fixed:** giữ nguyên mô hình ban đầu suốt năm, không huấn luyện lại.
- **Schedule-only:** kích hoạt tìm kiếm mô hình định kỳ mỗi 90 ngày.
- **Adaptive 4:** theo lịch 90 ngày + kích hoạt thêm khi có **≥ 4 ngày vượt Q90** (sau hiệu chỉnh) trong 28 ngày gần nhất (thời gian chờ giữa hai lần huấn luyện lại: 14 ngày).
- **Adaptive 6:** theo lịch 90 ngày + kích hoạt thêm khi có **≥ 6 ngày vượt Q90** (sau hiệu chỉnh) trong 28 ngày gần nhất (thời gian chờ: 14 ngày).

**Bảng 3.3a. Chất lượng dự báo và độ tin cậy (365 ngày, năm dev 2018):**

| Policy | Served pinball ↓ | Raw pinball ↓ | Coverage 80% | Số ngày vượt Q90 | Dưới Q10 | Bề rộng TB |
|---|---:|---:|---:|---:|---:|---:|
| Fixed | 4,256 | 4,412 | 79,7% | 53 (14,5%) | 5,8% | 41,09 |
| Schedule-only | 4,216 | 4,373 | 78,4% | 54 (14,8%) | 6,8% | 40,23 |
| Adaptive 4 | 4,220 | 4,384 | 78,6% | 50 (13,7%) | 7,7% | 40,12 |
| Adaptive 6 | 4,095 | 4,184 | 79,7% | 44 (12,1%) | 8,2% | 40,53 |

*(Ở đuôi trên, tổng phần chênh dương giữa nhu cầu thực tế và cận trên Q90 đã hiệu chỉnh giảm từ **550,0** xuống **420,5 đơn vị** khi chuyển từ Schedule-only sang Adaptive 6, nhưng mức vượt lớn nhất trong một ngày vẫn là **63,14 đơn vị** ở cả 4 chính sách. Lưu ý: phần vượt cận trên **không** phải số ca thiếu máu thực tế vì nghiên cứu không mô phỏng tồn kho, lịch cung ứng và hạn dùng.)*

**Bảng 3.3b. Hoạt động vận hành (tìm kiếm & vòng đời mô hình):**

| Policy | Trigger tìm kiếm (theo lịch + cảnh báo) | Qua quality gate (vào shadow) | Promote / Giữ nguyên |
|---|---|---:|---|
| Fixed | 0 | 0 | 0 / 0 |
| Schedule-only | 4 + 0 | 2 | 1 / 0 |
| Adaptive 4 | 1 + 7 | 8 | 5 / 3 |
| Adaptive 6 | 3 + 2 | 2 | 1 / 1 |

> *Cột cuối ghi nhận kết quả sau 14 ngày shadow: số lần challenger thắng và được promote làm champion mới / số lần challenger thua nên giữ nguyên champion hiện tại. Ở Schedule-only, đợt shadow mở ngày 27/12 chưa kịp kết thúc vào cuối năm nên chỉ ghi nhận 1 / 0 trong tổng 2 lần vào shadow.*

So sánh served pinball trên cùng 365 ngày (giá trị dương thể hiện chính sách đứng trước tốt hơn; khoảng tin cậy 95% tính bằng block bootstrap 14 ngày):

| Cặp so sánh | Chênh lệch (95% CI, block 14 ngày) |
|---|---|
| Schedule vs Fixed | +0,95% (−0,64% đến +2,18%) |
| Adaptive 4 vs Schedule | −0,10% (−1,97% đến +1,91%) |
| Adaptive 6 vs Schedule | +2,87% (−0,02% đến +5,47%) |
| Adaptive 6 vs Adaptive 4 | +2,97% (−0,09% đến +5,43%) |

Ở cặp Adaptive 6 so với Schedule-only, khoảng tin cậy 95% nhạy với độ dài block (`+0,27% đến +5,26%` với block 7 ngày; `−0,26% đến +5,41%` với block 28 ngày), nên chỉ dựa trên năm 2018 chưa đủ cơ sở khẳng định sự vượt trội có ý nghĩa thống kê. Bên cạnh đó, **91,65%** phần cải thiện của Adaptive 6 tập trung vào hai giai đoạn ngắn (`14–31/05` và tháng 12), đều nhờ cùng một phiên bản mô hình v2 huấn luyện tới `29/04` (trên 316 ngày còn lại mức cải thiện là **0,30%**).

![Served pinball theo tháng của các policy năm 2018](../figures/2026-12-20-fig1-pinball.png)

*Hình 4. Served pinball trung bình theo từng tháng năm 2018 (đơn vị/ngày, thấp hơn là tốt hơn). Chênh lệch chủ yếu tập trung ở tháng 5 và tháng 12 (vùng xám). Lưu ý mốc so sánh trên nhãn tháng 12: biểu đồ đánh dấu `Fixed` (7,34), trong khi phân tích ở Mục 3.3 so sánh `Schedule-only` (6,82) với `Adaptive 6` (6,10).*

### 3.4. Phân tích sai số tháng 12

Nhu cầu tiểu cầu tháng 12/2018 tăng mạnh lên trung bình **87,8 đơn vị/ngày** so với **70,6 đơn vị/ngày** trong 11 tháng đầu năm; trung bình trượt 28 ngày đạt **89,6** vào `28/12`, vượt mức cao nhất **78,9** trong tập huấn luyện ban đầu của mô hình v1. Trong giai đoạn này, toàn bộ 11 phiên bản HistGBDT sinh ra trong quá trình replay đều dự báo thấp hơn thực tế **15–22 đơn vị/ngày** — phù hợp với hạn chế ngoại suy của nhóm mô hình cây. Đồng thời, lớp hiệu chỉnh CQR phản ứng chậm trong tuần đầu (`q` giữ ở mức 4,0–4,2 trong `09–16/12` và chỉ tăng lên 13,1 từ `23/12`), khiến độ phủ tháng 12 giảm xuống **58–61%**.

![Nhu cầu và dự báo tháng 12/2018](../figures/2026-12-20-fig2-december.png)

*Hình 5. Nhu cầu thực tế tháng 12/2018 so với dải giá trị dự báo trung vị Q50 của 11 phiên bản HistGBDT (đây là độ trải giữa các phiên bản mô hình, không phải khoảng dự báo; đường cận trên vẽ trên hình là cận trên của `Fixed v1`) và mức nới biên `q` của hiệu chỉnh CQR (dưới).*

### 3.5. Hạn chế của kết quả hiện tại

1. **Quy tắc phát hiện đổi chế độ 3× Median Absolute Deviation (MAD) bỏ sót đợt tăng mùa xuân:** Biến động nhu cầu quanh Tết làm tăng MAD lên 70,5–82, khiến quy tắc hai tuần liên tiếp vượt 3× MAD chỉ phát hiện hai mốc (`17/09` và `10/12`) và bỏ sót đợt tăng mùa xuân. Hệ quả là chỉ số đo tốc độ thích ứng sớm bị giới hạn ở mức tối thiểu 7 ngày.
2. **Độ nhiễu cao của cửa sổ shadow 14 ngày khi so các phiên bản cùng họ mô hình:** Trong **11 lần chạy shadow đã chốt** ở Phụ lục B, **9 lần** có đủ 28 ngày theo dõi sau đó và **5/9 lần** chọn đúng mô hình có raw pinball thấp hơn (2 lần còn lại mới có 21 ngày và 2 ngày). Riêng phân tích hồi cứu trên **728 cặp so sánh** giữa các phiên bản HistGBDT năm 2018 (gồm các cửa sổ chồng lấp lịch sử, không phải 728 quyết định triển khai độc lập) cho thấy mô hình tốt hơn trong 14 ngày đầu chỉ duy trì chiều ưu thế ở 28 ngày tiếp theo với tỷ lệ **47,4%** (7 ngày: 49,9%; 21 ngày: 48,9%; 28 ngày: 53,8%; 42 ngày: 60,8%).
3. **Cấu hình replay 2018 chưa khớp đặc trưng với catalog ứng viên mới:** File cấu hình `configs/public/zenodo_daily.yaml` vẫn chạy bản HistGBDT cũ kèm 3 cột thời tiết và thiếu một số cột yêu cầu bởi 5/7 đề xuất trong `configs/public/zenodo_candidates.yaml` (4 mô hình tuyến tính thiếu `roll_sum_7` và `holiday_x_weekday`; HistGBDT mới thiếu 4 biến ngày lễ — chỉ LightGBM và XGBoost đủ cột). Cần đồng bộ feature builder, duyệt tập mô hình ứng viên chung rồi chạy lại đánh giá 2018 sạch trước khi cố định cho lần đánh giá lại năm 2019.

---

## 4. Các quyết định thiết kế và cơ sở lựa chọn

Các quyết định dưới đây cập nhật các hạng mục còn mở trong `thesis-decisions.md` (bản 08/12):

- **Bối cảnh sử dụng dự báo:** Dự báo hằng ngày đóng vai trò hỗ trợ tham khảo cho nhân viên, không tự động đặt hàng. Vì chi phí khi promote nhầm một mô hình yếu hơn chỉ là giảm tạm thời độ chính xác cho tới lần huấn luyện lại kế tiếp, cơ chế quality gate và shadow ưu tiên hạn chế việc chặn nhầm mô hình tốt thay vì siết ngưỡng quá chặt.
- **Ngưỡng cảnh báo (`k = 6` ngày vượt Q90 trong 28 ngày):** Chọn `k = 6` thay cho `k = 4` (tính trên khoảng sau hiệu chỉnh; số ngày thấp hơn Q10 chỉ ghi báo cáo, không kích hoạt huấn luyện lại). Ngay cả khi mô hình hoạt động đúng thiết kế (10% số ngày vượt Q90), mô phỏng giả định **các ngày vượt ngưỡng độc lập (i.i.d.)** cho thấy `k = 4` phát sinh trung bình **6,4 lần báo động giả/năm** còn `k = 6` giảm xuống **2,1 lần/năm** *(lưu ý: mô phỏng không xét tương quan chuỗi giữa các ngày hay tương tác đầy đủ với quality gate/shadow)*. Trong thực tế 2018, `k = 4` ghi nhận 7 lần kích hoạt và thay mô hình 5 lần (2 cải thiện, 2 kém đi ở 28 ngày sau), trong khi `k = 6` ghi nhận 2 lần kích hoạt (lần chuyển đổi ngày `14/05` cải thiện **+18,9%** trong 28 ngày kế tiếp). Hạn chế hiện tại là quy tắc mới đếm số ngày vượt ngưỡng chứ chưa xét độ lớn mức vượt — nhóm sẽ thử nghiệm thêm phiên bản có tính độ lớn trên dữ liệu 2018.
- **Quality gate giữ dung sai 5% (28 ngày ngoài mẫu):** Quality gate đóng vai trò lớp lọc sơ bộ nhằm loại bỏ các mô hình có chất lượng không đạt yêu cầu, không phải bước chọn mô hình tối ưu tuyệt đối. Trong 12 lần vượt qua quality gate năm 2018, có 5 trường hợp challenger có raw pinball cao hơn nhẹ so với champion trong cửa sổ gate (0,6–2,0%), bao gồm hai lần chuyển đổi mang lại mức cải thiện cao nhất so với mốc cố định `v1` ở 28 ngày kế tiếp (`14/05`: +18,9%; `12/10`: +2,4%; riêng lần `25/04` cải thiện +3,8% so với champion hiện tại nhưng vẫn thấp hơn `v1` −2,5% và đạt gate dưới mức 0%). Nếu siết dung sai về 0%, cả hai lần chuyển đổi `14/05` và `12/10` đều bị chặn.
- **Cửa sổ shadow 14 ngày ghép cặp, trần tối đa 28 ngày lịch, hòa thì promote:**
  - Giữ 14 ngày ghép cặp vì mở rộng lên 28–42 ngày chỉ tăng tỷ lệ đúng chiều hồi cứu lên 53,8–60,8% nhưng làm chậm thời điểm đưa mô hình mới vào sử dụng.
  - Không áp biên thắng tối thiểu theo phần trăm (mức 5% sẽ chặn lần chuyển đổi `14/05` vốn chỉ thắng shadow 3,05% rồi cải thiện +18,9% sau đó) và loại bỏ luật *worst upper miss* vì trong 14 ngày trung bình chỉ có khoảng 2 ngày vượt Q90, quá ít mẫu để kết luận.
  - Bổ sung trần **28 ngày lịch**: nếu quá 28 ngày vẫn chưa thu đủ 14 ngày so sánh hợp lệ, hệ thống đóng shadow ở trạng thái `inconclusive`, giữ nguyên champion và lưu challenger trên registry để chuyển sang đánh giá thủ công.
- **Thay quy tắc 3× MAD bằng thuật toán change-point chuẩn:** Áp dụng thuật toán change-point (như PELT, Killick et al., 2012) trên tổng nhu cầu theo tuần, tách riêng tuần Tết. Tham số penalty được chọn một lần trên dữ liệu 2016–2017 và cố định trước năm 2019 (kiểm tra độ nhạy tại 0,5× và 2×). Vì bước này chỉ dùng cho phân tích hậu kiểm sau replay, không tham gia suy luận trực tuyến, việc quan sát toàn chuỗi không gây rò rỉ dữ liệu.
- **Không refit hằng ngày trong pipeline vận hành chính (tách thành thí nghiệm riêng):** Pipeline chính chỉ huấn luyện lại theo lịch hoặc khi có cảnh báo; nếu refit mỗi ngày, bài toán thời điểm huấn luyện lại và bước shadow mất ý nghĩa, mô hình dễ chạy theo nhiễu ngắn hạn và sinh 365 phiên bản/năm. So sánh tần suất refit 1 / 7 / 90 ngày sẽ thực hiện thành thí nghiệm độc lập. Song song, nhóm sẽ kiểm thử phương án cộng độ lệch trung vị (median error) của 14 ngày gần nhất vào Q50 trên năm 2018 để đánh giá khả năng giảm sai số trong các đợt tăng đột ngột như tháng 12 (tầng giám sát vẫn theo dõi dự báo gốc để tránh che lấp suy giảm của mô hình).
- **Tiêu chí và điều kiện so sánh công bằng cho năm 2019:** Đánh giá các chính sách bằng served pinball trung bình trên cả 3 phân vị (giữ Q50), sử dụng block bootstrap 14 ngày (kèm độ nhạy 7 và 28 ngày), ấn định trước hai cặp so sánh chính là *Schedule vs Fixed* và *Adaptive 6 vs Schedule*. Quality gate và shadow tiếp tục dùng raw pinball vì challenger mới chưa tích lũy đủ lịch sử hiệu chỉnh. Trên năm 2019, mọi chính sách sẽ dùng chung một tập mô hình ứng viên.
- **SQLite làm source of truth và cơ chế đồng bộ MLflow:** Vòng chạy đêm đọc phiên bản mô hình trực tiếp từ SQLite; MLflow lưu artifact và chỉ được đồng bộ lại alias khi `champion`/`challenger` thay đổi hoặc khi cờ `aliases_pending` đang bật (sau lỗi đồng bộ trước đó). Do đó, chỉnh sửa alias thủ công trên MLflow sẽ không ảnh hưởng tới pipeline dự báo và sẽ bị ghi đè ở lần thay đổi trạng thái hoặc đồng bộ kế tiếp; thao tác rollback cần ghi trực tiếp vào SQLite và hạ tầng cần gắn persistent volume cho cơ sở dữ liệu này.

---

## 5. Vấn đề cần trao đổi với giảng viên

1. **Tính công bằng trong bước quality gate:** Hiện tại, quality gate backtest challenger với `refit_days = 7` trong khi champion giữ cố định; cần thống nhất xem có nên bỏ refit trong gate để hai mô hình được so sánh trên cùng điều kiện hay không.
2. **Định nghĩa ngày đột biến (spike) và chỉ số tốc độ thích ứng sớm:** Cần thống nhất định nghĩa ngày đột biến cho thí nghiệm tần suất refit độc lập (1 / 7 / 90 ngày) và cách tính chỉ số "tốt hơn sớm hơn" sau khi chuyển sang thuật toán change-point mới.
3. **Xử lý ngày thiếu dữ liệu `01/03/2019`:** Cần thống nhất quy tắc điền tạm để tính các đặc trưng trễ (lag) và kiểm tra độ nhạy khi loại bỏ tuần chứa ngày thiếu.
4. **Xác định tập mô hình ứng viên dùng chung cho năm 2019:** Gỡ hoàn toàn 3 cột thời tiết khỏi cấu hình chạy và duyệt tập mô hình ứng viên từ `configs/public/zenodo_candidates.yaml` (bao gồm cả nhóm mô hình tuyến tính để đánh giá khả năng khắc phục hạn chế ngoại suy).
5. **Yêu cầu phối hợp hạ tầng:** Thống nhất lệnh rollback ghi trực tiếp vào SQLite và xác nhận cấu hình persistent volume cho SQLite với thành viên phụ trách hạ tầng.

---

## 6. Kế hoạch tiếp theo

1. Cập nhật tác vụ hằng đêm: đưa ngưỡng `k = 6` vào cấu hình, bổ sung trần 28 ngày lịch cho shadow và điều chỉnh cơ chế quality gate theo phương án đã thống nhất.
2. Cài đặt thuật toán change-point (PELT), chọn tham số penalty trên dữ liệu 2016–2017, cố định và kiểm tra trên năm 2018 để xác nhận khả năng phát hiện đợt tăng mùa xuân.
3. Chạy các thí nghiệm bổ sung trên năm 2018: cộng độ lệch trung vị 14 ngày vào Q50, quy tắc cảnh báo có xét độ lớn mức vượt Q90, và thí nghiệm tần suất refit độc lập (1 / 7 / 90 ngày).
4. Xác định tập mô hình ứng viên dùng chung và chạy lại đầy đủ replay năm 2018 theo bộ quy tắc mới.
5. Khóa toàn bộ quy tắc vận hành và tập mô hình ứng viên, sau đó chạy **đánh giá lại theo thời gian (frozen temporal re-evaluation)** trên dữ liệu năm **2019** và công bố kèm kết quả các lần chạy trước đó (như commit `7d37a41`).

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

## Phụ lục B. Đánh giá các lần chạy shadow (năm dev 2018)

Đối chiếu 11 lần chạy shadow đã hoàn tất trong thí nghiệm replay năm 2018 bằng raw pinball giữa challenger, champion hiện tại và mốc cố định `v1` trên cùng giai đoạn (số dương = tốt hơn mốc so sánh):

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
