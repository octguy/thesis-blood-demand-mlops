# Tóm tắt: *Designing Machine Learning Systems* (Chip Huyen, O'Reilly 2022)

> File gốc: [`docs/references/Designing Machine Learning Systems Oreilly Chip Huyen.pdf`](../references/Designing%20Machine%20Learning%20Systems%20Oreilly%20Chip%20Huyen.pdf) (389 trang, 11 chương)
> Mục đích: hiểu **quy trình MLOps** đủ để (1) báo cáo thầy, (2) thiết kế hệ thống dự báo nhu cầu máu, (3) viết chương lý thuyết của khóa luận.
> Mỗi phần có mục **"→ Áp dụng cho đề tài máu"** để nối lý thuyết với bài toán thật.
> Quy trình MLOps chi tiết từng bước (việc cần làm, artifact, điều kiện hoàn thành) nằm ở [04-quy-trinh-mlops-chi-tiet.md](04-quy-trinh-mlops-chi-tiet.md).

---

> 📖 **Gặp từ viết tắt / thuật ngữ tiếng Anh chưa hiểu?** Tra trong [Bảng thuật ngữ](00-thuat-ngu.md).

---

## 0. Đọc cái này trước: ML system ≠ model

Người mới thường nghĩ làm ML = chọn model xịn + train. Thông điệp lớn nhất của sách là: **model chỉ là một phần nhỏ**. Một *hệ thống ML* gồm:

```
Yêu cầu nghiệp vụ → Dữ liệu → Feature → Model → Đánh giá → Triển khai → Giám sát → Cập nhật lại
        ↑                                                                           │
        └───────────────────────────── vòng lặp liên tục ───────────────────────────┘
```

**MLOps** (Machine Learning Operations) = tập hợp công cụ + quy trình để vòng lặp trên chạy được **lặp lại, tự động, kiểm soát được** — giống DevOps nhưng thêm 2 thứ mà phần mềm thường không có: **dữ liệu** và **model**, cả hai đều thay đổi theo thời gian.

Khác biệt nghiên cứu vs. thực tế (Ch.1, tr.12):

| | Nghiên cứu (bài báo, Kaggle) | Thực tế (production) |
|---|---|---|
| Mục tiêu | Điểm số cao nhất trên benchmark | Đáp ứng yêu cầu của nhiều bên (bác sĩ, ngân hàng máu, IT) |
| Ưu tiên tính toán | Train nhanh | Dự đoán nhanh, ổn định |
| Dữ liệu | Tĩnh, sạch | **Thay đổi liên tục**, bẩn, thiếu |
| Công bằng/giải thích | Ít quan tâm | Bắt buộc phải có |

**Khi nào nên dùng ML** (Ch.1, tr.3): có pattern để học, có dữ liệu, bài toán lặp lại nhiều lần, sai thì chi phí thấp, và pattern đó *thay đổi theo thời gian* (nếu không thay đổi thì viết luật cứng là đủ).
→ **Áp dụng:** nhu cầu máu có pattern (thứ trong tuần, mùa dịch, lịch mổ), lặp lại hằng ngày, và thay đổi theo thời gian → hợp lý để dùng ML. Nhưng sai = thiếu máu cho bệnh nhân hoặc máu hết hạn bị hủy → cần có **người duyệt cuối** (model chỉ *hỗ trợ* quyết định đặt hàng).

---

## 1. Thiết kế hệ thống (Ch.2) — bước mà sinh viên hay bỏ qua nhất

### 1.1 Từ mục tiêu kinh doanh → mục tiêu ML
Không ai trả tiền cho "MAE giảm 5%". Bệnh viện quan tâm: **giảm số đơn vị máu bị hủy do hết hạn** và **giảm số lần thiếu máu**. Phải viết rõ mối nối:

> Mục tiêu nghiệp vụ: giảm hủy tiểu cầu hết hạn X%, không để tồn kho dưới mức an toàn
> → Mục tiêu ML: dự báo số đơn vị tiểu cầu cần dùng trong 1–3 ngày tới với sai số nhỏ nhất
> → Chỉ số đo: MAE / MASE + mô phỏng tồn kho (số ngày thiếu, số đơn vị hủy)

### 1.2 Bốn yêu cầu của một hệ thống ML (tr.29)
| Yêu cầu | Ý nghĩa | Ví dụ với đề tài |
|---|---|---|
| **Reliability** (tin cậy) | Hệ thống chạy đúng kể cả khi có lỗi; ML hay "sai im lặng" (không crash nhưng dự báo sai) | Dữ liệu hôm nay không về → phải báo lỗi chứ không âm thầm dự báo 0 |
| **Scalability** (mở rộng) | Thêm dữ liệu, thêm model, thêm khoa/bệnh viện | Nhiều loại chế phẩm × nhiều nhóm máu = nhiều chuỗi thời gian |
| **Maintainability** (bảo trì) | Người khác đọc/chạy lại được | Code có cấu trúc, version dữ liệu + model, ghi log thí nghiệm |
| **Adaptability** (thích nghi) | Theo kịp khi dữ liệu thay đổi | Mùa sốt xuất huyết, COVID → nhu cầu đổi → retrain |

### 1.3 Quy trình lặp (tr.32)
Sách mô tả 6 bước, **không đi thẳng** mà quay vòng nhiều lần:
1. Xác định phạm vi dự án (scoping) — mục tiêu, ràng buộc, các bên liên quan
2. Data engineering — thu thập, xử lý dữ liệu
3. Phát triển model — feature, train, chọn model
4. Triển khai (deployment)
5. Giám sát và học liên tục (monitoring & continual learning)
6. Phân tích kinh doanh — model có thực sự giúp ích không → quay lại bước 1

### 1.4 Đóng khung bài toán (framing, tr.35)
Cùng một vấn đề có thể đóng khung nhiều cách — **chọn cách đóng khung quan trọng hơn chọn model**:
- **Regression** (hồi quy): dự báo một con số → *"ngày mai cần bao nhiêu đơn vị hồng cầu nhóm O+?"*
- **Classification** (phân loại): *"ngày mai có thiếu máu không?"*
- **Multi-output**: dự báo cùng lúc nhiều chuỗi (8 nhóm máu × 3 chế phẩm)

**Objective function** (hàm mất mát, tr.40): ví dụ MSE phạt nặng lỗi lớn; MAE ổn định hơn với ngoại lai; **quantile loss** cho phép dự báo "mức 90%" — rất hữu ích vì với máu, *dự báo thiếu nguy hiểm hơn dự báo dư*.

**Mind vs Data** (tr.43): tranh luận "kiến trúc model thông minh" hay "nhiều dữ liệu tốt". Trong thực tế dữ liệu chất lượng thường thắng. → Với đề tài: dành nhiều thời gian cho dữ liệu hơn là thử model lạ.

---

## 2. Dữ liệu (Ch.3 – Ch.4)

### 2.1 Data engineering cơ bản (Ch.3)
- **Nguồn dữ liệu**: dữ liệu người dùng nhập (hay sai), dữ liệu hệ thống sinh ra (log), CSDL nội bộ (HIS/LIS của bệnh viện), dữ liệu bên thứ ba.
- **Định dạng**: CSV/JSON (dễ đọc, nặng) vs Parquet (dạng cột, nén tốt, đọc nhanh cho phân tích) → nên lưu dữ liệu đã xử lý dạng **Parquet**.
- **OLTP vs OLAP**: CSDL giao dịch (ghi từng lần xuất máu) vs CSDL phân tích (tổng hợp theo ngày). Pipeline của mình đọc từ dạng giao dịch → tổng hợp thành chuỗi thời gian theo ngày.
- **ETL** (Extract–Transform–Load): rút dữ liệu → biến đổi → nạp vào kho. Đây chính là bước đầu của pipeline.
- **Batch vs Stream processing** (tr.78): xử lý theo lô (mỗi đêm) vs liên tục (từng sự kiện). → Dự báo nhu cầu máu theo ngày: **batch là đủ**, đừng làm stream cho phức tạp.

### 2.2 Training data (Ch.4)
- **Sampling** (lấy mẫu): random, stratified (phân tầng), weighted, reservoir... Với chuỗi thời gian **không được random** (xem leakage bên dưới).
- **Nhãn (labels)**: sách phân biệt *hand labels* (người gán, đắt) và **natural labels** (nhãn tự có theo thời gian). → Bài toán dự báo nhu cầu có *natural label*: ngày mai sẽ biết thực tế dùng bao nhiêu đơn vị. Đây là thuận lợi lớn — đánh giá model trong production rất dễ.
- **Class imbalance** (mất cân bằng lớp, tr.102): quan trọng nếu đóng khung dạng phân loại (ví dụ "thiếu máu" là sự kiện hiếm). Cách xử lý: chọn metric đúng (PR-AUC, không dùng accuracy), resampling, class weight, focal loss.
- **Data augmentation**: ít dùng cho chuỗi thời gian dạng bảng; có thể bỏ qua.

---

## 3. Feature engineering (Ch.5) — ⚠️ chương quan trọng nhất cho khóa luận

### 3.1 Các thao tác thường gặp
| Thao tác | Nội dung | Lưu ý |
|---|---|---|
| Xử lý giá trị thiếu (tr.123) | Xóa hoặc điền (mean/median/0) | Phải hỏi *vì sao thiếu*: thiếu vì không dùng máu (=0) khác thiếu vì lỗi hệ thống |
| Scaling (tr.126) | Đưa về cùng thang (min-max, z-score, log) | Tính tham số scale **chỉ trên tập train** |
| Discretization | Chia biến liên tục thành khoảng | |
| Encoding categorical (tr.129) | One-hot, label, hashing | |
| Feature crossing (tr.132) | Kết hợp 2 feature (thứ trong tuần × khoa) | |
| Positional embedding | Mã hóa vị trí/thời gian (sin/cos cho ngày trong năm) | |

Feature điển hình cho chuỗi thời gian: **lag** (giá trị t-1, t-7), **rolling** (trung bình 7/14/28 ngày), **calendar** (thứ, tháng, ngày lễ, Tết), **biến ngoại sinh** (số ca mổ dự kiến, số bệnh nhân nằm viện).

### 3.2 Data leakage — rò rỉ dữ liệu (tr.135) 🚨
**Định nghĩa:** thông tin về nhãn (tương lai) "lọt" vào feature lúc train, nhưng lúc dự báo thật thì không có → model trông rất tốt khi thử nghiệm nhưng thất bại khi chạy thật. Đây là **lỗi số 1** hội đồng hay bắt.

Các nguyên nhân sách liệt kê (tr.137–140):
1. **Chia dữ liệu chuỗi thời gian ngẫu nhiên thay vì theo thời gian** → train có dữ liệu tương lai. *Với đề tài: BẮT BUỘC chia theo thời gian.*
2. **Scale trước khi chia** → thống kê của tập test lọt vào train.
3. **Điền giá trị thiếu bằng thống kê tính trên cả tập test.**
4. **Trùng lặp dữ liệu trước khi chia.**
5. **Group leakage** — các mẫu tương quan mạnh nằm ở cả train và test.
6. **Leakage từ quá trình sinh dữ liệu** — ví dụ feature chỉ có *sau khi* sự việc đã xảy ra (số đơn vị đã truyền hôm nay dùng để dự báo hôm nay).

Cách phát hiện (tr.140): feature nào có tương quan *bất thường cao* với nhãn → nghi ngờ; thử bỏ từng feature xem hiệu suất có sụt mạnh không; **không bao giờ nhìn tập test khi đang phát triển**.

### 3.3 Feature tốt (tr.141)
- **Feature importance**: dùng SHAP (hoặc built-in của XGBoost/LightGBM) để biết feature nào có ích — vừa để giải thích cho bác sĩ, vừa để phát hiện leakage.
- **Feature generalization**: feature phải xuất hiện đủ thường xuyên và có ý nghĩa với dữ liệu tương lai. Quá nhiều feature → overfit + khó bảo trì.

---

## 4. Phát triển model & đánh giá offline (Ch.6)

### 4.1 Sáu mẹo chọn model (tr.150–154) — nên trích dẫn vào khóa luận
1. **Tránh bẫy "state-of-the-art"**: model mới nhất trên paper chưa chắc tốt nhất cho dữ liệu của bạn.
2. **Bắt đầu từ model đơn giản nhất**: dễ debug, làm baseline, và chứng minh pipeline chạy đúng.
3. **Tránh thiên kiến khi so sánh**: model mình thích thì tune kỹ, model khác thì không → so sánh không công bằng. Phải tune ngang nhau.
4. **Tốt bây giờ vs tốt về sau**: model nào cải thiện khi có thêm dữ liệu.
5. **Cân nhắc đánh đổi**: độ chính xác vs tốc độ vs khả năng giải thích.
6. **Hiểu giả định của model**: ARIMA giả định chuỗi dừng (stationary), LSTM cần nhiều dữ liệu...

### 4.2 Ensemble (tr.156)
Kết hợp nhiều model (bagging, boosting, stacking). XGBoost/LightGBM là boosting — thường rất mạnh với dữ liệu dạng bảng.

### 4.3 Experiment tracking & versioning (tr.162) — đây là phần "MLOps" trong giai đoạn train
- **Tracking**: ghi lại mọi thí nghiệm — tham số, metric, loss curve, thời gian, phần cứng. Công cụ: **MLflow**, Weights & Biases.
- **Versioning**: version cả **code + dữ liệu + model**. Git cho code, **DVC** cho dữ liệu.
- Lý do: khóa luận phải **tái lập được** (reproducible). Khi thầy hỏi "kết quả bảng 4.2 chạy với cấu hình nào?" phải trả lời được.

### 4.4 Baselines — điểm so sánh (tr.179) ⚠️
Một con số đứng một mình **vô nghĩa**. "MAE = 3.2" là tốt hay dở? Phải so với:
- **Random baseline**
- **Simple heuristic**: ví dụ *"ngày mai dùng bằng hôm nay"* (naive), *"bằng cùng thứ tuần trước"* (seasonal naive), trung bình 7 ngày
- **Zero rule**: luôn dự báo giá trị phổ biến nhất
- **Human baseline**: nhân viên ngân hàng máu đang ước lượng thế nào
- **Existing solution**: cách bệnh viện đang làm hiện tại (Excel, kinh nghiệm)

> Nếu LSTM của bạn không thắng được "trung bình 7 ngày gần nhất" thì không có giá trị. Hội đồng rất hay hỏi câu này.

### 4.5 Các phương pháp đánh giá ngoài metric (tr.181)
| Kiểm tra | Ý nghĩa | Ví dụ |
|---|---|---|
| **Perturbation test** | Thêm nhiễu nhỏ vào input, kết quả có ổn định không | Số ca mổ ±1 thì dự báo không được nhảy vọt |
| **Invariance test** | Thay đổi thứ không nên ảnh hưởng | Đổi mã bệnh nhân không được đổi dự báo |
| **Directional expectation** | Thay đổi phải đi đúng hướng | Lịch mổ tăng → dự báo nhu cầu máu phải tăng |
| **Calibration** | Xác suất / khoảng dự báo có khớp thực tế không | Khoảng dự báo 90% phải chứa giá trị thật ~90% số ngày |
| **Confidence measurement** | Model không chắc chắn thì báo | |
| **Slice-based evaluation** | Đánh giá theo từng nhóm, không chỉ trung bình | Tốt với O+ nhưng tệ với AB- (hiếm)? Tốt ngày thường nhưng tệ dịp Tết? |

---

## 5. Triển khai (Ch.7)

### 5.1 Bốn "huyền thoại" về deployment (tr.194)
1. "Chỉ deploy 1–2 model" → thực tế nhiều (mỗi nhóm máu × chế phẩm có thể là 1 model).
2. **"Không làm gì thì model vẫn tốt như cũ"** → SAI, model xuống cấp theo thời gian (data drift).
3. "Không cần cập nhật model thường xuyên" → SAI.
4. "Không cần lo về scale" → tùy.

### 5.2 Batch prediction vs Online prediction (tr.197) — quyết định kiến trúc quan trọng
| | Batch prediction | Online prediction |
|---|---|---|
| Khi nào chạy | Định kỳ (mỗi đêm), lưu kết quả vào DB | Khi có request |
| Độ trễ | Không quan trọng | Phải nhanh (ms) |
| Phù hợp | Dự báo nhu cầu, báo cáo | Gợi ý sản phẩm, phát hiện gian lận |

→ **Áp dụng:** Dự báo nhu cầu máu → **batch prediction mỗi ngày** (ví dụ 23h chạy, sáng hôm sau ngân hàng máu xem dashboard). Luận văn mẫu cũng làm vậy. Có thể bọc thêm API (FastAPI) để dashboard đọc kết quả.

### 5.3 Model compression, edge, browser (tr.206–222)
Quantization, pruning, distillation... → **Không cần cho đề tài này** (model nhỏ, chạy server). Chỉ cần nhắc qua trong lý thuyết.

---

## 6. Data distribution shift & giám sát (Ch.8) — phần "Ops" quan trọng nhất

### 6.1 Vì sao hệ thống ML hỏng (tr.226)
- **Lỗi phần mềm**: phụ thuộc thư viện, deploy sai, phần cứng, sập server. (Theo một khảo sát sách dẫn, phần lớn sự cố là lỗi kiểu này, không phải lỗi ML.)
- **Lỗi đặc thù ML**:
  - Dữ liệu production khác dữ liệu train
  - **Edge cases**: trường hợp cực đoan (thảm họa, tai nạn hàng loạt → nhu cầu máu tăng vọt)
  - **Degenerate feedback loop**: dự báo ảnh hưởng ngược lại dữ liệu tương lai. *Ví dụ với máu: nếu model dự báo thấp → bệnh viện đặt ít → có ít máu → bác sĩ hạn chế truyền → dữ liệu "nhu cầu" thấp thật → model càng dự báo thấp.* Đây là điểm rất hay để đưa vào khóa luận: **số đơn vị đã truyền ≠ nhu cầu thật** (nhu cầu bị cắt bởi tồn kho — gọi là *censored demand*).

### 6.2 Các loại shift (tr.237)
| Loại | Định nghĩa đơn giản | Ví dụ |
|---|---|---|
| **Covariate shift** | Phân phối input thay đổi, quan hệ input→output giữ nguyên | Bệnh viện mở thêm khoa ngoại → nhiều ca mổ hơn |
| **Label shift** | Phân phối output thay đổi | Nhu cầu trung bình tăng theo năm |
| **Concept drift** | Quan hệ input→output thay đổi | Quy trình truyền máu mới (Patient Blood Management) → cùng số ca mổ nhưng dùng ít máu hơn |

### 6.3 Phát hiện shift (tr.242)
- So sánh thống kê (mean, variance, min/max) giữa dữ liệu train và dữ liệu mới
- Kiểm định giả thuyết: **KS test** (Kolmogorov–Smirnov), MMD, chi-square; trong ngành tài chính hay dùng **PSI** (luận văn mẫu dùng PSI)
- Chú ý cửa sổ thời gian: so sánh tuần này vs tháng train

### 6.4 Monitoring vs Observability (tr.250)
Theo dõi 4 tầng, từ dễ đến khó:
1. **Chỉ số vận hành**: pipeline có chạy không, thời gian chạy, lỗi
2. **Chỉ số độ chính xác**: khi có nhãn thật (ngày hôm sau) → tính MAE thực tế hằng ngày ← *đề tài này làm được vì có natural label*
3. **Phân phối dự báo**: dự báo hôm nay có lạ so với thường lệ không
4. **Phân phối feature**: feature input có lệch không (data validation)

Công cụ: dashboard (Grafana), cảnh báo (alert), log. Thư viện drift: **Evidently AI**. Kiểm tra dữ liệu: Great Expectations / Pandera.

---

## 7. Học liên tục & kiểm thử trong production (Ch.9)

### 7.1 Continual learning
- **Stateless retraining**: train lại từ đầu mỗi lần. **Stateful training**: train tiếp từ model cũ với dữ liệu mới.
- **Bốn giai đoạn trưởng thành** (tr.274) — dùng để định vị hệ thống của mình:
  1. **Manual, stateless retraining** — train lại bằng tay khi nhớ ra
  2. **Automated retraining** — script tự chạy định kỳ (cron/Airflow) ← *mục tiêu thực tế cho khóa luận*
  3. **Automated, stateful training**
  4. **Continual learning** — tự retrain khi phát hiện drift
- **Bao lâu retrain một lần** (tr.279): làm thí nghiệm — train model trên dữ liệu đến tháng X, đo lỗi trên tháng X+1, X+2,... để thấy model "cũ" nhanh cỡ nào. *Đây là một thí nghiệm rất đáng đưa vào khóa luận.*

### 7.2 Test in production (tr.281)
Model mới không được thay model cũ ngay:
- **Shadow deployment**: model mới chạy song song, chỉ ghi log, không dùng kết quả ← *phù hợp nhất với bệnh viện (an toàn)*
- **A/B testing**, **Canary release**, **Interleaving**, **Bandits**: chia lưu lượng cho model mới — ít phù hợp vì chỉ có 1 bệnh viện / 1 chuỗi.

---

## 8. Hạ tầng & công cụ MLOps (Ch.10)

Bốn tầng hạ tầng:
1. **Storage & compute** — lưu dữ liệu ở đâu, chạy ở đâu (laptop / server trường / cloud)
2. **Development environment** — môi trường code chuẩn hóa; **container (Docker)** để "máy tôi chạy được thì máy khác cũng chạy được" (tr.308)
3. **Resource management** — lập lịch chạy:
   - **Cron**: chạy theo giờ, đơn giản
   - **Scheduler/Orchestrator**: quản lý chuỗi tác vụ phụ thuộc nhau (DAG) — **Airflow, Prefect, Dagster, Kubeflow, Metaflow** (tr.314)
4. **ML platform**:
   - **Model deployment** (serving)
   - **Model store / registry** (tr.321): lưu model + metadata (dữ liệu nào, code nào, metric bao nhiêu) — **MLflow Model Registry**
   - **Feature store** (tr.325): đảm bảo feature lúc train và lúc dự báo được tính *cùng một cách* (tránh *train-serving skew*) — Feast. *Với khóa luận: chỉ cần dùng chung một module code tính feature cho cả train và predict là đủ.*
- **Build vs Buy** (tr.327): tự làm hay dùng dịch vụ sẵn → khóa luận nên dùng **công cụ mã nguồn mở có sẵn**, không tự viết lại.

### Bộ công cụ gợi ý (vừa sức 1 tháng, miễn phí)
| Chức năng | Công cụ | Ghi chú |
|---|---|---|
| Version code | Git + GitHub | |
| Version dữ liệu | DVC | Dữ liệu y tế không lên GitHub |
| Theo dõi thí nghiệm + registry | **MLflow** | Một công cụ làm được 2 việc |
| Pipeline / lập lịch | **Prefect** (dễ) hoặc Airflow | Hoặc cron nếu thiếu thời gian |
| Serving | FastAPI + Docker | |
| Giám sát drift | **Evidently AI** | Sinh báo cáo HTML sẵn |
| Dashboard | Streamlit hoặc Grafana | Streamlit nhanh nhất |
| CI | GitHub Actions | Chạy test + kiểm tra code |

---

## 9. Con người (Ch.11)
- **UX**: dự báo phải nhất quán (đừng mỗi lần mở lại ra số khác); khi model không chắc, hiển thị khoảng tin cậy; có phương án dự phòng khi model lỗi (**smooth failing**: quay về baseline "trung bình 7 ngày").
- **Responsible AI** (tr.339): công bằng, minh bạch, quyền riêng tư. → Với dữ liệu y tế: **ẩn danh hóa**, chỉ dùng dữ liệu tổng hợp theo ngày khi có thể, xin phép đạo đức (ethics approval) của bệnh viện.

---

## 10. Tổng kết: quy trình MLOps áp dụng cho đề tài (1 hình để báo cáo thầy)

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│ 1. XÁC ĐỊNH BÀI TOÁN: mục tiêu (giảm hủy/thiếu máu), chế phẩm, horizon, metric   │
└──────────────────────────────────────┬───────────────────────────────────────────┘
                                       ▼
┌─────────────── DATA PIPELINE (chạy mỗi đêm, Prefect/cron) ───────────────────────┐
│ Trích xuất (HIS/LIS) → Kiểm tra dữ liệu (schema, thiếu, ngoại lai) → Tổng hợp    │
│ theo ngày → Feature (lag, rolling, lịch, lễ Tết, ca mổ) → lưu Parquet (DVC)      │
└──────────────────────────────────────┬───────────────────────────────────────────┘
                     ┌─────────────────┴─────────────────┐
                     ▼                                   ▼
┌──── TRAINING PIPELINE (định kỳ/khi drift) ──┐  ┌──── PREDICTION PIPELINE (mỗi đêm) ────┐
│ Backtest theo thời gian (rolling origin)    │  │ Load model "Production" từ registry   │
│ Baseline → SARIMA → LightGBM → (LSTM/...)   │  │ Dự báo 1–7 ngày + khoảng tin cậy      │
│ Log MLflow → chọn model → đăng ký Registry  │──▶ Lưu DB → API (FastAPI) → Dashboard    │
└─────────────────────────────────────────────┘  └──────────────────┬────────────────────┘
                     ▲                                              ▼
┌──────────────── MONITORING (mỗi ngày) ───────────────────────────────────────────┐
│ So dự báo hôm qua vs thực tế (MAE thực) · Drift feature (Evidently/PSI) ·         │
│ Pipeline có chạy không · Cảnh báo → kích hoạt retrain                            │
└──────────────────────────────────────────────────────────────────────────────────┘
```

**Mức trưởng thành mục tiêu**: MLOps level 1 theo cách phân loại của Google (pipeline train tự động + continual training), tương ứng **giai đoạn 2 (automated retraining)** theo Chip Huyen.

---

## Từ điển nhanh

Xem [Bảng thuật ngữ](00-thuat-ngu.md).
