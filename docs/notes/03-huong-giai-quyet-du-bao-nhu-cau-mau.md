# Hướng giải quyết: Dự báo nhu cầu máu cho bệnh viện

> Tài liệu làm việc của nhóm — cập nhật khi có thông tin mới từ thầy / bệnh viện.
> Đọc kèm: [01 — Tóm tắt sách MLOps](01-tom-tat-sach-DMLS-MLOps.md), [02 — Nhận xét luận văn mẫu](02-nhan-xet-luan-van-tham-khao.md)

---

> 📖 **Gặp từ viết tắt / thuật ngữ tiếng Anh chưa hiểu?** Tra trong [Bảng thuật ngữ](00-thuat-ngu.md).

---

## 1. Hiểu bài toán (kiến thức nghiệp vụ tối thiểu)

### 1.1 Vì sao cần dự báo
Máu là hàng **dễ hỏng, không sản xuất được, phụ thuộc người hiến**. Ngân hàng máu bệnh viện luôn bị kẹp giữa hai rủi ro:
- **Thiếu (shortage)** → hoãn mổ, nguy hiểm tính mạng
- **Dư (wastage)** → máu hết hạn phải hủy, lãng phí tiền và công người hiến

Dự báo tốt giúp đặt hàng từ trung tâm truyền máu đúng lượng, đúng lúc.

### 1.2 Các chế phẩm máu và hạn dùng — quyết định horizon dự báo
| Chế phẩm | Hạn dùng (tham khảo) | Hệ quả cho bài toán |
|---|---|---|
| Hồng cầu lắng (RBC) | ~35–42 ngày | Dùng nhiều nhất, chuỗi ổn định → dễ dự báo nhất. Horizon 1–7 ngày |
| **Tiểu cầu (Platelets)** | **~5–7 ngày** | Biến động mạnh nhất, hủy nhiều nhất → **giá trị dự báo cao nhất** (paper Stanford tập trung vào đây). Horizon 1–3 ngày |
| Huyết tương tươi đông lạnh (FFP) | ~1 năm (đông lạnh) | Ít áp lực hạn dùng |
| Tủa lạnh (Cryo) | Đông lạnh | Dùng ít, chuỗi thưa |

Mỗi chế phẩm × **8 nhóm máu** (A/B/AB/O × Rh+/−) → có thể có tới vài chục chuỗi thời gian. Nhóm Rh− rất hiếm ở Việt Nam → chuỗi thưa, nhiều ngày = 0.

### 1.3 Yếu tố ảnh hưởng nhu cầu (gợi ý feature)
- **Lịch**: thứ trong tuần (cuối tuần ít mổ phiên → ít dùng), ngày lễ, **Tết Nguyên Đán** (giảm mổ phiên, đồng thời giảm người hiến)
- **Hoạt động bệnh viện**: số ca mổ *đã lên lịch* (biết trước → feature rất mạnh), số bệnh nhân nội trú, ICU, cấp cứu
- **Xét nghiệm**: số bệnh nhân có Hb thấp / tiểu cầu thấp (paper Stanford dùng số lượng xét nghiệm công thức máu bất thường)
- **Dịch bệnh**: **sốt xuất huyết** (mùa mưa) → nhu cầu tiểu cầu tăng mạnh — đặc thù Việt Nam, đáng khai thác
- **Bệnh lý**: khoa huyết học, ung bướu (hóa trị), sản khoa, chấn thương

### 1.4 Bẫy quan trọng: "đã dùng" ≠ "nhu cầu"
Dữ liệu chỉ ghi số đơn vị *đã xuất/truyền*. Ngày thiếu máu, bác sĩ phải hạn chế truyền → số liệu thấp hơn nhu cầu thật (**censored demand**). Đồng thời có thể có **feedback loop** (sách Ch.8). → Nêu rõ trong phần hạn chế; nếu có dữ liệu *yêu cầu dự trù* (request) thì nên dùng làm target thay vì *số đã xuất*.

---

## 2. Đóng khung bài toán ML (đề xuất)

> **Dự báo chuỗi thời gian đa biến (multivariate time-series forecasting)**: với mỗi chế phẩm (và nhóm máu), dự báo **số đơn vị sẽ dùng mỗi ngày trong H ngày tới** (H = 1…7), kèm **khoảng dự báo** (ví dụ phân vị 10%–90%).

- **Đầu vào**: lịch sử dùng máu + feature lịch + feature bệnh viện (nếu có)
- **Đầu ra**: điểm dự báo + khoảng dự báo
- **Cấp độ tổng hợp**: bắt đầu từ *tổng theo chế phẩm* (dễ nhất), sau đó mới tách theo nhóm máu (có thể dùng *hierarchical forecasting* để tổng các nhóm khớp với tổng)
- **Phạm vi khả thi trong 1 tháng**: **hồng cầu + tiểu cầu**, tổng theo ngày, có thể thêm 4 nhóm ABO chính

---

## 3. Dữ liệu — cần gì, hỏi ai

### 3.1 Dữ liệu tối thiểu (bắt buộc)
Một bảng giao dịch xuất máu, mỗi dòng = 1 đơn vị máu được xuất:

| Cột | Ví dụ | Ghi chú |
|---|---|---|
| `issue_datetime` | 2024-03-15 09:12 | Ngày giờ xuất kho |
| `product_type` | RBC / PLT / FFP / CRYO | Loại chế phẩm |
| `abo_rh` | O+ | Nhóm máu |
| `volume_ml` / `units` | 250 ml / 1 | Đơn vị đo phải thống nhất |
| `department` | Ngoại tổng quát | Khoa yêu cầu (rất có ích) |
| `status` | Truyền / trả lại / hủy | Để tách dùng thật vs trả về |

**Độ dài**: tối thiểu **2 năm**, lý tưởng **3–5 năm** theo ngày (để học được mùa vụ năm, Tết, mùa sốt xuất huyết). Paper Canada cho thấy có 8 năm dữ liệu thì ngay cả ARIMA cũng gần bằng model phức tạp.

### 3.2 Dữ liệu bổ sung (nếu xin được — càng nhiều càng tốt)
- **Tồn kho hằng ngày** + số đơn vị **hủy do hết hạn** + ngày hết hạn từng đơn vị → để mô phỏng tồn kho và tính metric nghiệp vụ
- **Phiếu dự trù máu** (request) — gần với "nhu cầu thật" hơn
- **Lịch phẫu thuật** (số ca mổ đã lên lịch theo ngày, theo loại mổ)
- **Số bệnh nhân nội trú / ICU / cấp cứu** theo ngày
- **Số xét nghiệm Hb / tiểu cầu thấp** theo ngày
- Số đơn vị máu **nhận về** từ trung tâm truyền máu

### 3.3 Dữ liệu ngoài (tự thu thập, để vào `data/external/`)
- Lịch ngày lễ Việt Nam, Tết âm lịch (thư viện `holidays` của Python có Việt Nam)
- Số ca sốt xuất huyết theo tuần (báo cáo của Sở Y tế / Bộ Y tế, Viện Pasteur TP.HCM)
- (Tùy) thời tiết

### 3.4 Pháp lý & đạo đức — PHẢI hỏi thầy sớm
- Dữ liệu y tế: cần **phê duyệt của bệnh viện / hội đồng đạo đức**, thỏa thuận sử dụng dữ liệu
- Chỉ nhận dữ liệu **đã ẩn danh** (không mã bệnh nhân, không họ tên). Với bài toán này, **dữ liệu tổng hợp theo ngày là đủ** — dễ xin hơn nhiều
- Không commit dữ liệu lên GitHub (đã cấu hình `.gitignore`)

### 3.5 Phương án dự phòng nếu chưa có dữ liệu bệnh viện
Dữ liệu là **đường găng (critical path)** của cả đề tài. Nếu đến ~09/12 vẫn chưa có:

| Phương án | Ưu | Nhược |
|---|---|---|
| **A. Dữ liệu tổng hợp giả lập (synthetic)** dựa trên thống kê từ paper (mức TB, mùa vụ theo thứ, Tết, sốt xuất huyết) | Làm được ngay, xây trọn pipeline MLOps | Kết quả model không có ý nghĩa thực tế |
| **B. MIMIC-IV** (PhysioNet) — CSDL ICU công khai có ghi nhận truyền máu → tổng hợp thành chuỗi nhu cầu theo ngày | Dữ liệu thật, có trích dẫn | Phải hoàn thành khóa CITI + xin cấp quyền (có thể mất 1–2 tuần); thời gian bị dịch chuyển ngày (date-shifted); chỉ ICU |
| **C. Dữ liệu công bố kèm paper** (một số paper có số liệu theo tháng/tuần trong phụ lục) | Thật | Thường quá ngắn / theo tháng |

**Khuyến nghị:** làm song song — xây pipeline trên **dữ liệu synthetic có cùng schema** với dữ liệu bệnh viện dự kiến, khi có dữ liệu thật chỉ cần đổi nguồn. Đây cũng chính là điểm mạnh của MLOps để trình bày.

---

## 4. Phương pháp đề xuất

### 4.1 Chia dữ liệu & đánh giá — làm đúng từ đầu
- **Chia theo thời gian**: ví dụ train đến 30/06/2024, validation 07–12/2024, test 2025 (tùy độ dài dữ liệu)
- **Rolling-origin backtest** (cross-validation chuỗi thời gian): lặp lại "train đến ngày T → dự báo T+1…T+H → dịch T lên" nhiều lần → kết quả ổn định hơn 1 lần chia
- Tham số scale / điền thiếu **chỉ tính trên train**; feature lag/rolling luôn `shift` để không dùng dữ liệu tương lai

### 4.2 Lộ trình model — từ đơn giản đến phức tạp
| Bậc | Model | Thư viện | Vai trò |
|---|---|---|---|
| 0 | Naive (= hôm qua), Seasonal naive (= cùng thứ tuần trước), Moving average 7/28 ngày | tự code / `statsforecast` | **Baseline bắt buộc** |
| 1 | ETS (Holt-Winters), SARIMA/SARIMAX, Prophet | `statsforecast`, `prophet` | Thống kê cổ điển — paper Taiwan cho thấy thường rất mạnh |
| 2 | **LightGBM / XGBoost** với feature lag, rolling, lịch, ngoại sinh | `mlforecast`, `lightgbm` | **Ứng viên chính** — thường tốt nhất với dữ liệu bảng, có SHAP, nhanh |
| 3 | LSTM, N-BEATS/N-HiTS, TFT, TSMixer | `neuralforecast`, `darts` | Deep learning — chỉ làm nếu còn thời gian; cần nhiều dữ liệu |
| 4 (tùy) | Foundation model zero-shot: Chronos, TimesFM | `chronos-forecasting`, `timesfm` | Điểm mới lạ: dự báo không cần train, so sánh với model tự train |

> Mục tiêu khóa luận **không phải** tìm model mới nhất, mà là **so sánh công bằng + hệ thống MLOps chạy được**.

### 4.3 Metric
- **Độ chính xác**: MAE, RMSE, **MASE** (so với seasonal naive — dễ diễn giải: <1 là tốt hơn baseline), sMAPE (cẩn thận MAPE khi có ngày = 0)
- **Khoảng dự báo**: pinball (quantile) loss, coverage (khoảng 80% có chứa thực tế ~80% số ngày không)
- **Nghiệp vụ** (điểm cộng lớn): mô phỏng chính sách đặt hàng "đặt = dự báo phân vị q − tồn kho" trên dữ liệu test → **số ngày thiếu**, **số đơn vị hủy do hết hạn**, so với cách làm hiện tại / baseline (paper Stanford làm đúng kiểu này)
- **Slice**: theo chế phẩm, nhóm máu, ngày thường vs lễ Tết, mùa sốt xuất huyết vs không

### 4.4 Giải thích
SHAP cho LightGBM → feature nào quan trọng (ví dụ: số ca mổ lên lịch, thứ trong tuần). Dùng để thuyết phục bác sĩ / ngân hàng máu và phát hiện leakage.

---

## 5. Kiến trúc MLOps đề xuất (vừa sức 1 tháng)

```
                 ┌──────────── Git (code) + DVC (data) + GitHub Actions (CI: lint, test) ─────────────┐
                 │                                                                                    │
 data/raw ──► [1. Ingest + Validate] ──► [2. Aggregate daily + Features] ──► data/processed (Parquet)
                 (Pandera: schema,           (cùng 1 module dùng cho                │
                  thiếu, ngoại lai)            train và predict)                     │
                                                       ┌─────────────────────────────┴───────────┐
                                                       ▼                                         ▼
                                        [3. Train + Backtest]                       [4. Batch predict mỗi đêm]
                                         log → MLflow Tracking                       load model @Production
                                         best → MLflow Registry ─────────────────►   ghi bảng forecasts (SQLite/Postgres)
                                                       ▲                                         │
                                                       │                                         ▼
                                        [6. Retrain trigger] ◄── [5. Monitor] ◄──── FastAPI ──► Streamlit dashboard
                                         (định kỳ / drift /       MAE thực tế hôm qua,
                                          MAE vượt ngưỡng)        drift (Evidently), pipeline health

 Orchestration: Prefect (flow ingest→features→predict→monitor hằng ngày; flow train hằng tuần/khi trigger)
 Đóng gói: Docker Compose (mlflow, api, dashboard, prefect)
```

Điểm "đáng giá" để nhấn mạnh với thầy:
- **Natural label mỗi ngày** → có thể giám sát **hiệu suất thật** (không chỉ drift) — điều mà luận văn churn phải chờ 3–6 tháng
- **Shadow deployment**: model mới chạy song song model cũ, so MAE trên dữ liệu thật trước khi chuyển
- **Fallback**: pipeline lỗi / dữ liệu thiếu → tự động dùng seasonal naive và cảnh báo (smooth failing)
- **Thí nghiệm "model cũ nhanh cỡ nào"** để chọn tần suất retrain có căn cứ (sách Ch.9)

---

## 6. Nguồn tham khảo

### 6.1 Paper về dự báo nhu cầu máu (đã kiểm tra tồn tại)
| Paper | Vì sao nên đọc |
|---|---|
| Guan L. et al. (2017). *Big data modeling to predict platelet usage and minimize wastage in a tertiary care system.* **PNAS** 114(43). [PMC5664553](https://pmc.ncbi.nlm.nih.gov/articles/PMC5664553) | Stanford, dữ liệu bệnh viện thật, dùng feature từ EHR (xét nghiệm, census theo khoa), dự báo trước 3 ngày, **đánh giá bằng mô phỏng tồn kho** (giảm ~950 đơn vị hủy/năm). **Paper mẫu nhất cho đề tài.** |
| Motamedi M. et al. (2024). *Demand forecasting for platelet usage: From univariate time series to multivariable models.* **PLOS ONE** 19(4). [PMC11037532](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11037532/) · [arXiv 2101.02305](https://arxiv.org/abs/2101.02305) | So sánh ARIMA, Prophet, Lasso, Random Forest, LSTM bằng rolling window trên 4 bệnh viện Canada 2010–2018. Có phần tổng quan tài liệu tốt. |
| Twumasi C., Twumasi J. (2022). *Machine learning algorithms for forecasting and backcasting blood demand data with missing values and outliers: A study of Tema General Hospital of Ghana.* **Int. J. of Forecasting** 38(3). [PDF mở](https://orca.cardiff.ac.uk/146317/8/1-s2.0-S0169207021001710-main.pdf) | Bệnh viện ở nước đang phát triển, **dữ liệu thiếu và ngoại lai** (rất giống tình huống thực tế VN), rolling-origin |
| Shih H., Rajendran S. (2019). *Comparison of Time Series Methods and Machine Learning Algorithms for Forecasting Taiwan Blood Services Foundation's Blood Supply.* **J. Healthcare Engineering**. [PMC6766103](https://pmc.ncbi.nlm.nih.gov/articles/PMC6766103) | Châu Á; kết quả: **ETS mùa vụ và ARIMA thắng ANN** → lý do bắt buộc có baseline thống kê |
| Fanoodi B., Malmir B., Jahantigh F.F. (2019). *Reducing demand uncertainty in the platelet supply chain through artificial neural networks and ARIMA models.* **Computers in Biology and Medicine** 113 | ANN vs ARIMA cho 8 loại tiểu cầu theo ngày |
| *Prediction paradigm involving time series applied to total blood issues data from England* — [PMC7079144](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7079144/) | Dữ liệu cấp quốc gia (NHS Anh) |
| Scoping review: *Machine learning in transfusion medicine* — [UCL PDF](https://discovery.ucl.ac.uk/10182002/1/Machine%20learning%20in%20transfusion%20medicine%20%20A%20scoping%20review.pdf) | Tổng quan để viết phần nghiên cứu liên quan |

> Gợi ý tìm thêm: Google Scholar với từ khóa `blood demand forecasting`, `platelet demand forecasting`, `blood inventory management machine learning`, `transfusion demand prediction`; xem mục "Cited by" của paper Guan 2017.

### 6.2 Sách / khóa học
- **Chip Huyen — Designing Machine Learning Systems** (đã có, xem [tóm tắt](01-tom-tat-sach-DMLS-MLOps.md))
- **Hyndman & Athanasopoulos — *Forecasting: Principles and Practice*** (miễn phí: otexts.com/fpp3, bản Python: otexts.com/fpppy) — **đọc chương 1, 2, 3, 5, 9 (ARIMA)** là đủ nền tảng dự báo. Cực kỳ phù hợp cho người mới.
- **Made With ML** (madewithml.com) — khóa MLOps miễn phí, thực hành
- **DataTalksClub MLOps Zoomcamp** (GitHub) — MLflow, Prefect, Evidently: đúng bộ công cụ đề xuất
- Google Cloud — *MLOps: Continuous delivery and automation pipelines in machine learning* (định nghĩa MLOps level 0/1/2 — nên trích dẫn)

### 6.3 Tài liệu thư viện
- Nixtla: `statsforecast`, `mlforecast`, `neuralforecast` (cùng một API, có sẵn backtest `cross_validation`)
- MLflow docs (Tracking + Model Registry), Prefect docs, Evidently docs, FastAPI docs

---

## 7. Kế hoạch 4 tuần (dự kiến nộp ~28/12/2026)

| Tuần | Thời gian | Việc chính | Đầu ra | Họp |
|---|---|---|---|---|
| 1 | 29/11 – 05/12 | Chốt đề tài + phạm vi với thầy; **xin dữ liệu**; đọc FPP3 ch.1–3; dựng repo, môi trường, MLflow; sinh dữ liệu synthetic cùng schema | Đề cương, repo chạy được, dữ liệu synthetic | T4 02/12: báo cáo quy trình MLOps (file meeting) · T7 05/12 |
| 2 | 06/12 – 12/12 | EDA dữ liệu thật (hoặc synthetic/MIMIC); pipeline ingest → validate → feature; baseline + SARIMA + LightGBM với backtest | Bảng kết quả v1 trên MLflow | T4 09/12 · T7 12/12 |
| 3 | 13/12 – 19/12 | Batch predict + FastAPI + dashboard; monitoring (Evidently); Prefect lịch chạy; retrain trigger; Docker Compose; (tùy) LSTM/Chronos | Hệ thống demo end-to-end | T4 16/12 · T7 19/12 |
| 4 | 20/12 – 28/12 | Mô phỏng tồn kho, SHAP, slice; **viết báo cáo**; slide; quay video demo phòng sự cố | Báo cáo hoàn chỉnh + slide | T4 23/12 · T7 26/12 |

> ⚠️ Rủi ro lớn nhất: **không có dữ liệu đúng hạn** và **viết báo cáo dồn cuối**. Nên viết song song: tuần 1 viết Ch.1–2, tuần 2 viết Ch.3, tuần 3 viết Ch.4–5.

### Phân công gợi ý cho 2 người
- **Người A — Data & Model**: EDA, feature, backtest, các model, SHAP, mô phỏng tồn kho
- **Người B — MLOps & Hệ thống**: repo, MLflow, Prefect, FastAPI, dashboard, monitoring, Docker, CI
- Cả hai: viết báo cáo (mỗi người viết phần mình làm), họp nội bộ trước mỗi buổi với thầy
