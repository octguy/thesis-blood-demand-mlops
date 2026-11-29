# Quy trình MLOps chi tiết, từng bước

> Nguồn chính: *Designing Machine Learning Systems* (Chip Huyen, 2022). Số trang ghi theo bản PDF trong [`docs/references/`](../references/).
> File này chỉ nói về **quy trình**: làm gì, theo thứ tự nào, mỗi bước cần đầu vào gì, tạo ra gì, khi nào được xem là xong. Phần tóm tắt cả cuốn sách nằm ở [01-tom-tat-sach-DMLS-MLOps.md](01-tom-tat-sach-DMLS-MLOps.md).
> Mỗi bước có một mục **"Với đề tài máu"** để ráp vào bài toán dự báo nhu cầu máu.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–03 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Khái niệm chung và quy trình
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Business analysis | | Đánh giá hệ thống có thật sự giúp ích cho công việc không |
| Checklist | | Danh sách các việc cần kiểm tra, đánh dấu khi xong |
| Problem statement | | Bản mô tả bài toán: giải quyết gì, cho ai, đo bằng gì |
| Project | | Dự án |
| Stakeholder | | Các bên liên quan: người dùng, người quản lý, phòng CNTT... |

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Data contract | | Bản "cam kết" dữ liệu phải có dạng thế nào, viết thành code để kiểm tra tự động |
| Downsample / Upsample | | Bớt mẫu ở lớp nhiều / thêm mẫu ở lớp ít |
| Feedback loop length | | Thời gian từ lúc dự đoán đến lúc biết kết quả thật |

### Feature engineering
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Feature catalog | | Danh sách mô tả tất cả feature: tên, ý nghĩa, cách tính |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Checkpoint | | Bản lưu trạng thái model giữa chừng để train tiếp |
| Fine-tuning | | Train tiếp một model đã có trên dữ liệu mới |
| Inference | | Dùng model đã train để dự đoán trên dữ liệu mới |
| Seed | | Số khởi tạo cho phần ngẫu nhiên; cố định để chạy lại ra đúng kết quả cũ |

### Đánh giá và metric — Cách chia dữ liệu và đánh giá
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Accuracy-related metrics | | Các metric đo độ chính xác thật, tính được khi đã có nhãn thật |
| Champion / Challenger | | Model đang dùng / model mới đang thách đấu |
| Error analysis | | Phân tích model sai ở đâu, vì sao |
| Quality gate | | Bộ điều kiện bắt buộc model phải đạt mới được đưa vào sử dụng |
| Validation scheme | | Cách chia dữ liệu để đánh giá model |


### Triển khai (deployment)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Dependencies | | Các thư viện và phiên bản mà code cần để chạy |
| Model card | | Tài liệu mô tả model: làm gì, dữ liệu gì, giới hạn ở đâu |
| Model definition / Model parameters | | Kiến trúc model / các trọng số model đã học |
| Rollback | | Quay lại phiên bản model trước |
| Signature | | Mô tả input/output của model (cột gì, kiểu gì) |

### Giám sát và train lại
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Lineage | | Chuỗi truy vết: dự báo ← model ← run ← code + dữ liệu |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Branch / Merge / Push / Pull | | Nhánh (bản sao riêng để sửa code mà không ảnh hưởng code chính) / gộp nhánh vào code chính / đẩy code lên GitHub / kéo code mới về — các thao tác Git |
| Config / YAML | | File cấu hình / một định dạng file cấu hình dễ đọc |
| CPU / GPU / RAM | Central Processing Unit / Graphics Processing Unit / Random Access Memory | Bộ xử lý chính / card đồ họa (train deep learning nhanh hơn) / bộ nhớ tạm |
| CT | Continuous Training | Tự động train lại model (chỉ có trong ML) |
| Docker image | | "Bản mẫu" đóng gói sẵn ứng dụng; chạy image thì ra container |
| Framework | | Bộ khung / thư viện lớn để xây ứng dụng (ví dụ PyTorch, FastAPI) |
| Hard-code | | Viết cứng giá trị trong code thay vì để trong file cấu hình |
| Model generation code | | Code tạo ra model: cách chia dữ liệu, cách train, hyperparameter đã dùng |
| Notebook / Jupyter notebook | | File code chạy từng ô, xen kẽ biểu đồ và ghi chú; hợp để khám phá dữ liệu |
| Query | | Câu lệnh truy vấn lấy dữ liệu từ CSDL |
| Remote | | Nơi lưu từ xa (ví dụ DVC remote: chỗ cất dữ liệu ngoài máy mình) |
| Unit test / Integration test | | Test từng hàm nhỏ / test cả hệ thống chạy nối với nhau |
| VM | Virtual Machine | Máy ảo |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| Optuna | Tự động tune hyperparameter |
| pandas / polars | Xử lý dữ liệu dạng bảng trong Python |
| PyTorch | Thư viện Python phổ biến nhất để xây và train mạng nơ-ron (deep learning) |
| `requirements.txt` / `uv.lock` | File liệt kê thư viện Python cần cài và phiên bản cụ thể |

---

## Phần A. Bức tranh tổng thể

### A.1 MLOps là gì, nói ngắn gọn
Phát triển một hệ thống ML là **một vòng lặp không có điểm kết thúc** (tr.32). Sau khi đưa vào sử dụng, model phải được theo dõi và cập nhật liên tục vì dữ liệu thay đổi. **MLOps** là tập hợp quy trình và công cụ giúp vòng lặp đó chạy được **lặp lại, tự động, truy vết được**.

### A.2 Sáu bước của vòng đời (Chip Huyen, tr.34–35)

```
        ┌──────────────────────────────────────────────────────────────────┐
        ▼                                                                  │
 [1] Project scoping ──► [2] Data engineering ──► [3] Model development    │
   (xác định bài toán)     (dữ liệu, nhãn)          (feature, train, eval)  │
                                                          │                 │
                                                          ▼                 │
 [6] Business analysis ◄── [5] Monitoring & ◄────── [4] Deployment          │
   (có thật sự giúp ích?)    continual learning       (đưa vào sử dụng)     │
        │                                                                  │
        └──────────────────────────────────────────────────────────────────┘
```

Sách nhấn mạnh quy trình **không tuyến tính**: hay phải quay lại. Ví dụ đánh giá model xong mới phát hiện nhãn sai thì quay về bước 2; deploy rồi mới thấy metric chọn sai thì quay về bước 1 (ví dụ 13 bước ở tr.32–33).

### A.3 Ba pipeline cần xây
Khi hiện thực hóa, sáu bước trên trở thành **ba pipeline** chạy tự động:

| Pipeline | Chạy khi nào | Làm gì | Gồm các bước |
|---|---|---|---|
| **Data pipeline** | Mỗi ngày | Lấy dữ liệu mới → kiểm tra → làm sạch → tạo feature | B2, B3 |
| **Training pipeline** | Định kỳ hoặc khi có trigger | Train → đánh giá → so với model đang chạy → đăng ký model | B4, B5, B6 |
| **Inference pipeline** | Mỗi ngày (batch) | Load model đang dùng → dự báo → lưu → phục vụ dashboard | B7 |
| *(cộng thêm)* **Monitoring** | Liên tục / mỗi ngày | So dự báo với thực tế, phát hiện drift, kích hoạt retrain | B8, B9 |

### A.4 Danh sách bước chi tiết trong file này

| # | Bước | Thuộc bước Chip Huyen | Chương sách |
|---|---|---|---|
| B1 | Xác định bài toán và yêu cầu | 1. Scoping | Ch.1–2 |
| B2 | Thu thập, kiểm tra, version dữ liệu | 2. Data engineering | Ch.3–4 |
| B3 | Feature engineering | 3. Model development | Ch.5 |
| B4 | Train model và experiment tracking | 3. Model development | Ch.6 |
| B5 | Đánh giá offline và quality gate | 3. Model development | Ch.6 |
| B6 | Đóng gói model và model registry | 4. Deployment | Ch.7, Ch.10 |
| B7 | Triển khai và test in production | 4. Deployment | Ch.7, Ch.9 |
| B8 | Monitoring | 5. Monitoring | Ch.8 |
| B9 | Retraining / continual learning | 5. Continual learning | Ch.9 |
| B10 | Đánh giá hiệu quả nghiệp vụ | 6. Business analysis | Ch.2, Ch.11 |
| X | Các việc xuyên suốt: versioning, CI/CD/CT, hạ tầng, tái lập | | Ch.6, Ch.10 |

---

## Phần B. Chi tiết từng bước

### B1. Xác định bài toán và yêu cầu (Project scoping)

**Mục tiêu:** viết rõ *giải quyết vấn đề gì, cho ai, đo bằng gì, ràng buộc gì* **trước khi** đụng vào dữ liệu.

**Các việc cần làm**
1. **Xác định các bên liên quan** (stakeholders) và họ muốn gì (tr.12). Ví dụ: bác sĩ muốn không thiếu máu, ngân hàng máu muốn ít máu bị hủy, phòng CNTT muốn hệ thống không làm nặng máy chủ.
2. **Đi từ mục tiêu nghiệp vụ đến mục tiêu ML** (tr.26). Mục tiêu nghiệp vụ là thứ người dùng quan tâm; mục tiêu ML là thứ model tối ưu được. Phải viết rõ mối nối giữa hai cái.
3. **Kiểm tra có nên dùng ML không** (tr.3): có pattern để học không, có dữ liệu không, bài toán có lặp lại không, sai thì hậu quả thế nào.
4. **Đóng khung bài toán** (framing, tr.35): đầu vào là gì, đầu ra là gì, loại bài toán (regression, classification...), chọn objective function (tr.40).
5. **Liệt kê yêu cầu hệ thống** theo 4 tiêu chí (tr.29–31): reliability, scalability, maintainability, adaptability.
6. **Chọn chế độ dự báo**: batch hay online (tr.197). Quyết định này ảnh hưởng toàn bộ kiến trúc phía sau.
7. **Xác định baseline hiện tại**: bệnh viện đang ước lượng bằng cách nào? Đây là thứ model phải thắng.

**Đầu ra (artifact)**
- Tài liệu đặc tả bài toán (problem statement), gồm: mục tiêu, input/output, metric ML, metric nghiệp vụ, ràng buộc, horizon dự báo, tần suất dự báo
- Danh sách rủi ro (ví dụ: dữ liệu không có, dữ liệu bị cắt bởi tồn kho)

**Xong khi:** người khác đọc tài liệu là trả lời được: *"Model dự báo cái gì, bao lâu một lần, ai dùng kết quả, thế nào là tốt?"*

**Lỗi thường gặp:** nhảy vào chọn model ngay; chỉ có metric ML mà không có metric nghiệp vụ; không xác định baseline.

**Với đề tài máu**
| Mục | Nội dung đề xuất |
|---|---|
| Mục tiêu nghiệp vụ | Giảm số đơn vị máu hủy do hết hạn, không để xảy ra thiếu máu |
| Mục tiêu ML | Dự báo số đơn vị dùng mỗi ngày trong H ngày tới, theo chế phẩm (và nhóm máu) |
| Loại bài toán | Time-series forecasting (regression), có khoảng dự báo (quantile) |
| Horizon | Tiểu cầu 1–3 ngày, hồng cầu 1–7 ngày |
| Chế độ | Batch prediction, chạy mỗi đêm |
| Metric ML | MAE, MASE, pinball loss |
| Metric nghiệp vụ | Số ngày thiếu, số đơn vị hủy (qua mô phỏng tồn kho) |
| Baseline | Cách bệnh viện đang làm; "bằng cùng thứ tuần trước"; trung bình 7 ngày |

---

### B2. Thu thập, kiểm tra và version dữ liệu (Data engineering)

**Mục tiêu:** có một **tập dữ liệu sạch, có version, tạo lại được** từ dữ liệu gốc bằng code.

**Các việc cần làm**
1. **Xác định nguồn dữ liệu** (tr.50): CSDL nghiệp vụ (bệnh viện: HIS/LIS), log hệ thống, dữ liệu bên thứ ba, dữ liệu ngoài (lễ Tết, dịch bệnh).
2. **Ingest (extract)**: viết script lấy dữ liệu từ nguồn về `data/raw/`. Dữ liệu gốc **không bao giờ sửa tay**, mọi biến đổi đều qua code.
3. **Data validation** (kiểm tra dữ liệu): trước khi dùng, kiểm tra
   - schema: đủ cột, đúng kiểu dữ liệu
   - giá trị: không âm, trong khoảng hợp lý, danh mục hợp lệ (nhóm máu chỉ có 8 giá trị)
   - tính đầy đủ: có ngày nào bị thiếu không, tỷ lệ null
   - trùng lặp
   Nếu kiểm tra thất bại thì **dừng pipeline và cảnh báo**, không chạy tiếp với dữ liệu hỏng.
4. **Transform (ETL, tr.70)**: làm sạch, chuẩn hóa đơn vị, tổng hợp từ dạng giao dịch sang dạng chuỗi thời gian. Lưu kết quả dạng **Parquet** (dạng cột, nhanh và gọn hơn CSV; tr.54–57) vào `data/interim/`.
5. **Xác định nhãn** (tr.88–94): bài toán có **natural label** không (nhãn tự xuất hiện theo thời gian)? Bao lâu thì có nhãn (*feedback loop length*)?
6. **Kiểm tra phân bố**: mất cân bằng lớp (tr.102) nếu là classification; chuỗi thưa nhiều số 0 nếu là forecasting.
7. **Version dữ liệu**: mỗi lần dữ liệu thay đổi thì tạo một version mới (DVC), để biết model nào được train bằng dữ liệu nào.
8. **Bảo mật và quyền riêng tư** (tr.339): ẩn danh, chỉ giữ những cột cần thiết, không đưa dữ liệu lên dịch vụ công khai.

**Đầu ra (artifact)**
- Script ingest + validate + transform trong `src/data/`
- File quy tắc kiểm tra dữ liệu (data contract / schema)
- Dữ liệu đã xử lý, có version (DVC hash)
- Báo cáo EDA (notebook): phân bố, xu hướng, mùa vụ, giá trị thiếu, ngoại lai

**Xong khi:** xóa `data/interim/` rồi chạy lại một lệnh là sinh ra đúng dữ liệu đó; dữ liệu sai thì pipeline tự dừng.

**Lỗi thường gặp:** sửa dữ liệu bằng Excel rồi không ghi lại; không kiểm tra dữ liệu đầu vào (model vẫn chạy nhưng "sai im lặng"); trộn dữ liệu của nhiều giai đoạn mà không biết.

**Công cụ:** pandas/polars, **Pandera** hoặc Great Expectations (validation), **DVC** (version), Parquet.

**Với đề tài máu**
- Tổng hợp từng lần xuất máu thành bảng `ngày × chế phẩm × nhóm máu → số đơn vị`
- Ngày không có giao dịch thì điền **0**, nhưng phải phân biệt với ngày **mất dữ liệu** (hệ thống lỗi)
- Nhãn là natural label, có ngay hôm sau → chu kỳ phản hồi chỉ 1 ngày
- Ghi chú rủi ro: số đã xuất ≠ nhu cầu thật (censored demand, xem file 03)

---

### B3. Feature engineering

**Mục tiêu:** biến dữ liệu sạch thành các feature giúp model dự báo tốt, và **tính feature y hệt nhau lúc train và lúc dự báo**.

**Các việc cần làm**
1. **Chia dữ liệu trước, tính feature sau.** Mọi thống kê dùng để biến đổi (mean, median, min/max để scale, giá trị điền thiếu) **chỉ tính trên tập train** (tr.137–140).
2. **Chia theo thời gian**, không chia ngẫu nhiên, với dữ liệu có yếu tố thời gian (tr.137). Ví dụ: train trước ngày T, validation từ T đến T2, test sau T2.
3. **Xử lý giá trị thiếu** (tr.123): xác định *vì sao thiếu* trước khi chọn cách điền. Có thể thêm cột cờ "bị thiếu".
4. **Scaling, encoding** (tr.126–132): đưa biến về cùng thang (cần cho neural network, không cần cho model cây), mã hóa biến phân loại.
5. **Tạo feature theo miền bài toán**: lag, rolling, calendar, biến ngoại sinh.
6. **Kiểm tra data leakage** (tr.135–141). Câu hỏi cần tự đặt cho **mỗi feature**: *"Tại thời điểm dự báo thật, mình có giá trị này chưa?"* Nếu chưa thì đó là leakage.
7. **Đo feature importance** (tr.142), bỏ feature không có ích. Nhiều feature hơn ≠ tốt hơn (tr.144).
8. **Đóng gói code feature thành một module dùng chung** cho cả training pipeline và inference pipeline. Nếu hai bên tính khác nhau sẽ gây **train-serving skew** (tr.229). Feature store (tr.325) là phiên bản quy mô lớn của ý này.

**Đầu ra (artifact)**
- Module `src/features/` (một hàm `build_features(df)` dùng cho cả train và predict)
- Danh sách feature + ý nghĩa + cách tính (feature catalog)
- Bằng chứng kiểm tra leakage (mục trong báo cáo)

**Xong khi:** gọi cùng một hàm, với cùng dữ liệu đầu vào, cho kết quả giống nhau ở train và inference; mọi feature đều qua được câu hỏi leakage.

**Lỗi thường gặp (Chip Huyen liệt kê, tr.137–140):** chia ngẫu nhiên dữ liệu chuỗi thời gian; scale trước khi chia; điền thiếu bằng thống kê có cả tập test; dữ liệu trùng lặp giữa train và test; group leakage; dùng thông tin chỉ có *sau* thời điểm dự báo.

**Với đề tài máu**
| Nhóm feature | Ví dụ | Có được tại thời điểm dự báo? |
|---|---|---|
| Lag | Số đơn vị dùng 1, 7, 14 ngày trước | Có (với horizon h, lag phải ≥ h) |
| Rolling | TB 7 / 28 ngày, độ lệch chuẩn 7 ngày (tính đến hôm qua) | Có |
| Lịch | Thứ, tháng, lễ, Tết, ngày trước/sau lễ | Có (biết trước) |
| Ngoại sinh biết trước | Số ca mổ **đã lên lịch** | Có |
| Ngoại sinh không biết trước | Số ca cấp cứu **ngày mai** | **Không**, chỉ dùng được giá trị của hôm nay trở về trước |

---

### B4. Train model và experiment tracking

**Mục tiêu:** tìm model tốt nhất một cách **có hệ thống**, và **ghi lại mọi thí nghiệm** để tái lập được.

**Các việc cần làm**
1. **Chạy baseline trước tiên** (tr.179). Baseline đơn giản chạy được cũng chứng minh pipeline đúng từ đầu đến cuối.
2. **Đi từ đơn giản đến phức tạp** (tr.150–154): model đơn giản dễ debug; chỉ thêm độ phức tạp khi nó thật sự giúp ích.
3. **Thiết lập cách đánh giá trước khi train** (validation scheme). Với chuỗi thời gian là **backtest theo thời gian** (rolling-origin).
4. **Tune hyperparameter trên tập validation**, không bao giờ trên tập test.
5. **So sánh công bằng** (tr.151): mọi model đều được tune với công sức tương đương.
6. **Experiment tracking** (tr.162). Mỗi lần chạy ghi lại:
   - hyperparameter
   - loss curve
   - metric
   - mẫu dự báo so với thực tế
   - thời gian chạy, tài nguyên (CPU/RAM/GPU)
   - **version code (git commit) + version dữ liệu (DVC)**
7. **Phân tích lỗi** (error analysis): model sai nhiều ở đâu? Từ đó quay lại B2/B3 để sửa dữ liệu hoặc feature. Đây là chỗ vòng lặp diễn ra nhiều nhất.
8. **Cố định seed** để kết quả lặp lại được.

**Đầu ra (artifact)**
- Code train trong `src/models/`, cấu hình trong `configs/*.yaml` (không hard-code tham số)
- Các run trên **MLflow** (có thể lọc và so sánh)
- Bảng so sánh model, **sinh tự động từ MLflow**, không chép tay

**Xong khi:** mỗi con số trong bảng kết quả truy ngược được về một run ID, một git commit và một version dữ liệu.

**Lỗi thường gặp:** chạy thí nghiệm trong notebook rồi không lưu; sửa code mà không commit, sau đó không biết kết quả nào đến từ code nào; số liệu trong báo cáo lệch nhau (lỗi của luận văn mẫu).

**Công cụ:** **MLflow Tracking** (hoặc Weights & Biases), Optuna (tune), Git, DVC.

**Với đề tài máu**
Thứ tự: naive / seasonal naive / MA7 → ETS, SARIMA → LightGBM → (tùy) LSTM, N-BEATS, Chronos. Mỗi model là một run trên MLflow với tag `model_family`, `product`, `horizon`.

---

### B5. Đánh giá offline và quality gate

**Mục tiêu:** chứng minh model **đủ tốt và an toàn** để đưa vào sử dụng, không chỉ "có metric cao".

**Các việc cần làm**
1. **Đánh giá trên tập test đúng một lần**, sau khi đã chốt model bằng validation.
2. **So với các baseline** (tr.179–181): random, heuristic đơn giản, zero rule, con người, giải pháp hiện tại. Không có baseline thì con số không có ý nghĩa.
3. **Chạy các bài kiểm tra ngoài metric** (tr.181–188):
   - **Perturbation test**: thêm nhiễu nhỏ vào input, kết quả phải ổn định
   - **Invariance test**: thay đổi thứ không liên quan thì kết quả không đổi
   - **Directional expectation test**: input đổi theo hướng X thì output phải đổi theo hướng đã biết
   - **Model calibration**: khoảng dự báo / xác suất phải khớp với tần suất thực tế
   - **Confidence measurement**: biết lúc nào model không chắc chắn
   - **Slice-based evaluation**: đánh giá theo từng nhóm dữ liệu, không chỉ trung bình toàn bộ
4. **Đo chi phí vận hành**: thời gian train, thời gian dự báo, bộ nhớ, kích thước model.
5. **Đặt quality gate**: các điều kiện **bắt buộc** model phải đạt để được đăng ký vào registry. Gate này về sau chạy **tự động** trong training pipeline.

**Đầu ra (artifact)**
- Báo cáo đánh giá (sinh tự động): bảng metric, so baseline, kết quả slice, biểu đồ
- Định nghĩa quality gate (trong config)

**Xong khi:** model qua mọi điều kiện của quality gate và kết quả được ghi trên MLflow.

**Lỗi thường gặp:** chỉ báo cáo một metric trung bình; dùng tập test nhiều lần để chọn model (test không còn "sạch"); chọn ngưỡng trên tập test (lỗi của luận văn mẫu).

**Với đề tài máu: ví dụ quality gate**
```yaml
quality_gate:
  mase_vs_seasonal_naive: "< 0.9"     # phải tốt hơn baseline ít nhất 10%
  coverage_p10_p90:       "0.75–0.85" # khoảng dự báo 80% phải chứa thực tế khoảng 80% số ngày
  max_mae_any_slice:      "< 2x MAE tổng"   # không được quá tệ ở nhóm máu hiếm / dịp Tết
  stockout_days_sim:      "<= baseline"     # mô phỏng tồn kho: không thiếu nhiều hơn cách cũ
  directional_test:       "pass"      # lịch mổ tăng → dự báo không được giảm
  predict_time_all:       "< 5 phút"
```

---

### B6. Đóng gói model và model registry

**Mục tiêu:** model đã qua gate được lưu thành **một phiên bản có đầy đủ thông tin** để deploy, rollback và debug.

**Vì sao cần** (tr.321–322): khi model chạy thật cho kết quả khác lúc thử nghiệm, nguyên nhân có thể là đưa nhầm file model, sai danh sách feature, code feature cũ, hoặc pipeline dữ liệu bị lỗi. Chỉ lưu file model là **không đủ** để tìm ra nguyên nhân.

**Tám loại artifact nên lưu cùng model** (tr.322–323):
1. **Model definition**: kiến trúc, hàm loss
2. **Model parameters**: trọng số đã học
3. **Featurize and predict functions**: code biến input thành feature rồi thành dự báo
4. **Dependencies**: phiên bản Python, thư viện (thường đóng trong container)
5. **Data**: dữ liệu đã dùng để train (DVC version)
6. **Model generation code**: framework, cách train, cách chia train/val/test, số thí nghiệm, khoảng hyperparameter, hyperparameter cuối cùng
7. **Experiment artifacts**: các biểu đồ, log trong quá trình phát triển
8. **Tags**: người tạo, mục đích, nhãn trạng thái

**Các việc cần làm**
1. Log model kèm signature (input/output schema) và môi trường vào MLflow.
2. Đăng ký vào **Model Registry** với version tăng dần.
3. Gắn trạng thái/alias: `candidate` → `production`; giữ lại model cũ (`archived`) để **rollback**.
4. (Nên có) Viết **model card** (tr.351): model làm gì, dữ liệu gì, giới hạn ở đâu.

**Đầu ra:** model version N trong registry, có liên kết đến run, commit và data version.

**Xong khi:** từ một version model trong registry truy ra được nó train bằng code nào, dữ liệu nào, metric bao nhiêu; và quay về version trước chỉ bằng một thao tác.

**Công cụ:** **MLflow Model Registry**, Docker.

---

### B7. Triển khai và test in production (Deployment)

**Mục tiêu:** đưa model vào sử dụng **an toàn**, kết quả đến được người dùng, và có đường lui khi lỗi.

**Các việc cần làm**
1. **Chọn kiểu dự báo** (tr.197–203):
   - **Batch prediction**: chạy định kỳ, lưu kết quả vào DB, người dùng đọc kết quả có sẵn
   - **Online prediction**: dự báo ngay khi có request, cần độ trễ thấp
2. **Xây inference pipeline**: load model trạng thái `production` từ registry → lấy feature (dùng **cùng module** với lúc train) → dự báo → lưu kết quả **kèm version model** → phục vụ qua API / dashboard.
3. **Đóng gói bằng container** (tr.308) để môi trường chạy thật giống môi trường dev.
4. **Test in production trước khi thay model** (tr.281–291):
   - **Shadow deployment** (tr.282): model mới chạy song song, chỉ ghi log, không ai dùng kết quả của nó. Sau một thời gian, so sánh với model cũ.
   - **A/B testing** (tr.283): chia người dùng / lưu lượng cho hai model
   - **Canary release** (tr.285): cho model mới chạy trên một phần nhỏ, tăng dần
   - **Interleaving** (tr.285), **Bandits** (tr.287): dùng nhiều trong hệ thống gợi ý
5. **Chuẩn bị phương án dự phòng** (smooth failing, tr.334): khi model lỗi hoặc thiếu dữ liệu thì tự động dùng baseline đơn giản và báo cảnh báo.
6. **Rollback**: chuyển alias `production` về version trước.

**Đầu ra:** inference pipeline chạy theo lịch, bảng `forecasts` (có cột model_version), API, dashboard, tài liệu rollback.

**Xong khi:** pipeline tự chạy hằng ngày không cần người; tắt model đi thì hệ thống vẫn trả về dự báo dự phòng; đổi model không phải sửa code.

**Lỗi thường gặp (bốn "huyền thoại", tr.194–196):** nghĩ rằng deploy xong là hết việc; nghĩ rằng model không làm gì thì vẫn tốt như cũ; nghĩ rằng ít khi phải cập nhật model.

**Công cụ:** **Prefect** / Airflow / cron (lập lịch), **FastAPI** (API), **Streamlit** (dashboard), Docker Compose.

**Với đề tài máu**
- Batch prediction lúc 23:00 mỗi đêm. Sáng hôm sau ngân hàng máu xem dashboard: dự báo 1–7 ngày tới, khoảng dự báo, đề xuất lượng cần đặt.
- Thay model bằng **shadow deployment** trong 1–2 tuần (phù hợp nhất vì chỉ có một bệnh viện, không chia A/B được).
- Dự phòng: seasonal naive.

---

### B8. Monitoring

**Mục tiêu:** phát hiện **sớm** khi hệ thống hoặc model bắt đầu hỏng. Model ML thường **hỏng im lặng**: không báo lỗi nhưng dự báo sai dần.

**Hai nhóm nguyên nhân hỏng** (tr.226–237)
- **Lỗi phần mềm**: phụ thuộc thư viện, deploy sai, phần cứng, sập dịch vụ, lỗi pipeline dữ liệu
- **Lỗi đặc thù ML**: dữ liệu thật khác dữ liệu train (train-serving skew), edge cases, **degenerate feedback loop** (dự báo ảnh hưởng ngược đến dữ liệu tương lai)

**Ba loại data distribution shift** (tr.237–241)
- **Covariate shift**: phân phối input đổi
- **Label shift**: phân phối output đổi
- **Concept drift**: quan hệ input → output đổi

**Cần theo dõi gì** (tr.251–256): bốn tầng, từ dễ đến khó, càng xuống dưới càng gần nguyên nhân nhưng càng nhiều nhiễu.

| Tầng | Theo dõi | Ví dụ ngưỡng cảnh báo |
|---|---|---|
| 0. Vận hành | Pipeline có chạy không, thời gian chạy, lỗi, độ trễ API | Pipeline không chạy / chạy > 30 phút |
| 1. **Accuracy-related metrics** | Sai số thực tế khi đã có nhãn (MAE theo ngày, theo tuần) | MAE 7 ngày > 1,3 × MAE lúc test |
| 2. Predictions | Phân phối dự báo có bất thường không | Dự báo hôm nay lệch xa trung bình 30 ngày |
| 3. Features | Phân phối feature có lệch so với lúc train không (data drift) | PSI > 0,25 hoặc KS test p < 0,01 |
| (Raw input) | Dữ liệu thô có đúng schema / đầy đủ không | Validation ở B2 thất bại |

**Phát hiện shift** (tr.242–248): so sánh thống kê đơn giản (mean, median, variance); kiểm định hai mẫu (KS test, MMD); chú ý **chọn cửa sổ thời gian** để so sánh, vì cửa sổ ngắn dễ báo động giả, cửa sổ dài thì phát hiện chậm.

**Monitoring vs observability** (tr.250, 259): monitoring là *đo và cảnh báo*; observability là *đủ log để tìm ra nguyên nhân* khi có cảnh báo. Vì vậy cần log input, feature, dự báo và version model của **mỗi lần dự báo**.

**Đầu ra:** bảng log dự báo, job tính metric hằng ngày, dashboard giám sát, quy tắc cảnh báo, báo cáo drift.

**Xong khi:** cố tình làm hỏng dữ liệu (ví dụ bơm một đợt tăng đột biến giả) thì hệ thống phát hiện và gửi cảnh báo.

**Công cụ:** **Evidently AI** (drift, báo cáo HTML), Prometheus + Grafana (vận hành), log vào DB.

**Với đề tài máu:** natural label có ngay hôm sau, nên **tầng 1 theo dõi được hằng ngày**. Đây là điểm mạnh nên nhấn mạnh trong báo cáo. Tình huống drift để demo: mùa sốt xuất huyết (nhu cầu tiểu cầu tăng), Tết (nhu cầu giảm), bệnh viện mở thêm khoa.

---

### B9. Retraining / continual learning

**Mục tiêu:** giữ model **luôn cập nhật** với dữ liệu mới, bằng quy trình tự động có kiểm soát.

**Hai cách retrain** (tr.265)
- **Stateless retraining**: train lại từ đầu trên toàn bộ dữ liệu (cũ + mới). Đơn giản, phổ biến.
- **Stateful training** (fine-tuning): train tiếp từ model cũ, chỉ trên dữ liệu mới. Tiết kiệm hơn nhưng cần quản lý lineage.

**Bốn giai đoạn trưởng thành** (tr.274–279)

| Giai đoạn | Mô tả | Cần có để đạt |
|---|---|---|
| 1. Manual, stateless retraining | Chỉ retrain khi model đã tệ và có người rảnh. Làm tay: query dữ liệu, làm sạch, train, xuất file, người khác deploy. Code ở dev và prod dễ lệch nhau. | — |
| 2. **Automated retraining** | Một script tự chạy toàn bộ các bước theo lịch | **Scheduler, dữ liệu truy cập được, model store** |
| 3. Automated, stateful training | Script tự train tiếp từ checkpoint cũ | Theo dõi lineage của dữ liệu và model |
| 4. Continual learning | Tự retrain khi có trigger, không theo lịch cố định | Cơ chế trigger, monitoring tốt |

**Script tự động ở giai đoạn 2 phải làm được** (tr.276):
1. Lấy dữ liệu (pull data)
2. Lấy mẫu lại nếu cần (downsample / upsample)
3. Trích xuất feature
4. Xử lý nhãn để tạo dữ liệu train
5. Bắt đầu train
6. Đánh giá model mới
7. Deploy

**Các loại trigger** (tr.279): theo **thời gian** (mỗi tuần), theo **hiệu suất** (khi MAE tăng quá ngưỡng), theo **khối lượng** (khi có thêm N ngày dữ liệu), theo **drift** (khi phát hiện shift).

**Retrain bao lâu một lần** (tr.279–281): đừng chọn theo cảm tính. Làm thí nghiệm: train model trên dữ liệu đến tháng X, đo sai số trên tháng X+1, X+2, X+3... Nếu sai số tăng nhanh thì cần retrain thường xuyên.

**Quy trình retrain an toàn (ráp từ B4 đến B7)**
```
Trigger → lấy dữ liệu mới (B2) → validate → feature (B3) → train (B4)
       → đánh giá + quality gate (B5) ── không đạt ──► dừng, cảnh báo, giữ model cũ
                         │ đạt
                         ▼
       so với model đang chạy (champion vs challenger) ── kém hơn ──► giữ model cũ
                         │ tốt hơn
                         ▼
       đăng ký registry (B6) → shadow deployment N ngày (B7) → chuyển production
```

**Đầu ra:** training pipeline tự động, cấu hình trigger, lịch sử các version model, log các lần retrain.

**Xong khi:** kích hoạt một trigger thì hệ thống tự retrain, tự so sánh, và chỉ thay model khi model mới tốt hơn, không cần người can thiệp.

**Với đề tài máu:** mục tiêu thực tế là **giai đoạn 2** (retrain mỗi tuần), cộng thêm trigger theo hiệu suất và drift (bước đầu của giai đoạn 4). Thí nghiệm "model cũ nhanh cỡ nào" là một mục rất đáng đưa vào báo cáo.

---

### B10. Đánh giá hiệu quả nghiệp vụ (Business analysis)

**Mục tiêu:** trả lời câu hỏi *"Hệ thống có thật sự giúp ích không?"* và quyết định vòng lặp tiếp theo.

**Các việc cần làm**
1. So sánh metric nghiệp vụ trước và sau khi có hệ thống (hoặc qua mô phỏng).
2. Thu ý kiến người dùng (ngân hàng máu): dashboard có dễ dùng không, dự báo có đáng tin không.
3. Ghi nhận những gì model làm chưa tốt → quay lại **B1** (đổi mục tiêu, thêm chế phẩm, thêm feature).
4. Cẩn thận khi kết luận nhân quả: không có nhóm đối chứng thì không khẳng định được cải thiện là nhờ model (đây là hạn chế luận văn mẫu đã tự nhận).

**Với đề tài máu:** trong phạm vi khóa luận, làm bằng **mô phỏng tồn kho trên dữ liệu lịch sử**: áp chính sách đặt hàng theo dự báo của model, so với chính sách theo baseline → số ngày thiếu, số đơn vị hủy.

---

## Phần C. Các việc xuyên suốt mọi bước

### C.1 Version mọi thứ, để tái lập được
| Đối tượng | Công cụ | Vì sao |
|---|---|---|
| Code | Git | Biết kết quả đến từ code nào |
| Dữ liệu | DVC | Biết model train bằng dữ liệu nào |
| Cấu hình | YAML trong Git | Không hard-code tham số |
| Thí nghiệm | MLflow Tracking | So sánh, truy vết số liệu |
| Model | MLflow Registry | Deploy, rollback |
| Môi trường | `requirements.txt`/`uv.lock` + Docker | Máy nào chạy cũng giống nhau |

**Lineage** (chuỗi truy vết): `dự báo trên dashboard → model version → MLflow run → git commit + DVC data version`. Đi ngược được chuỗi này là đạt yêu cầu tái lập.

### C.2 CI / CD / CT
So với phần mềm thường (chỉ có CI/CD), hệ thống ML có thêm **CT (Continuous Training)**:

| | Kích hoạt bởi | Làm gì |
|---|---|---|
| **CI** (Continuous Integration) | Mỗi lần push code | Lint, unit test (code feature, validation), test pipeline trên dữ liệu mẫu nhỏ |
| **CD** (Continuous Delivery) | Merge vào nhánh chính | Build Docker image, deploy pipeline / API mới |
| **CT** (Continuous Training) | Lịch hoặc trigger từ monitoring | Chạy training pipeline (B9) |

Mức độ trưởng thành theo Google (tài liệu *MLOps: Continuous delivery and automation pipelines in machine learning*):
- **Level 0**: mọi thứ làm tay, notebook, deploy thủ công ≈ giai đoạn 1 của Chip Huyen
- **Level 1**: training pipeline tự động, có CT, có model registry, có monitoring ≈ giai đoạn 2
- **Level 2**: CI/CD tự động cho **chính các pipeline** (thay pipeline cũng qua test và deploy tự động)

→ **Mục tiêu đề tài: Level 1**, cộng thêm CI cơ bản bằng GitHub Actions.

### C.3 Hạ tầng (Ch.10, tr.293–329)
Bốn tầng cần có, ở mức tối giản cho khóa luận:
1. **Storage & compute**: máy local hoặc một VM; dữ liệu trong thư mục + DVC remote
2. **Dev environment**: môi trường Python chuẩn hóa + Docker (tr.302–311)
3. **Resource management**: scheduler / orchestrator để chạy pipeline theo lịch và theo thứ tự phụ thuộc (DAG): cron → **Prefect** / Airflow (tr.311–319)
4. **ML platform**: deployment, **model store**, feature store (tr.319–327). Feature store có thể thay bằng module feature dùng chung (B3).

Build vs buy (tr.327): dùng công cụ mã nguồn mở có sẵn, không tự viết lại.

### C.4 Kiểm thử
| Loại test | Kiểm tra gì | Bước |
|---|---|---|
| Unit test | Hàm feature tính đúng, không dùng dữ liệu tương lai | B3 |
| Data test | Dữ liệu vào đúng schema, đúng khoảng | B2 |
| Model test | Perturbation, invariance, directional | B5 |
| Integration test | Chạy cả pipeline trên dữ liệu mẫu nhỏ | CI |
| Production test | Shadow deployment | B7 |

---

## Phần D. Tổng hợp: artifact của từng bước

| Bước | Artifact chính | Lưu ở đâu |
|---|---|---|
| B1 | Đặc tả bài toán, metric, baseline | `docs/` |
| B2 | Script ingest/validate, schema, dữ liệu có version, EDA | `src/data/`, DVC, `notebooks/` |
| B3 | Module feature dùng chung, feature catalog | `src/features/` |
| B4 | Code train, config, các run | `src/models/`, `configs/`, MLflow |
| B5 | Báo cáo đánh giá, quality gate | MLflow, `configs/` |
| B6 | Model version + metadata, model card | MLflow Registry |
| B7 | Inference pipeline, API, dashboard, bảng forecasts | `src/serving/`, DB |
| B8 | Log dự báo, metric hằng ngày, báo cáo drift, alert | DB, Evidently, Grafana |
| B9 | Training pipeline tự động, trigger, lịch sử retrain | Prefect, MLflow |
| B10 | Báo cáo hiệu quả (mô phỏng tồn kho) | `report/` |

## Phần E. Hệ thống vận hành thế nào trong một tuần (kịch bản demo)

| Thời điểm | Việc hệ thống tự làm |
|---|---|
| Mỗi đêm 22:00 | **Data pipeline**: lấy dữ liệu hôm nay → validate (lỗi thì dừng + cảnh báo) → cập nhật feature |
| Mỗi đêm 22:30 | **Monitoring**: so dự báo hôm qua với thực tế hôm nay → cập nhật MAE; tính drift feature |
| Mỗi đêm 23:00 | **Inference pipeline**: model `production` dự báo 7 ngày tới → lưu DB; model `shadow` (nếu có) cũng dự báo, chỉ ghi log |
| Sáng | Ngân hàng máu xem dashboard: dự báo, khoảng dự báo, cảnh báo |
| Chủ nhật | **Training pipeline**: retrain trên dữ liệu mới → quality gate → so champion/challenger → nếu tốt hơn thì đưa vào shadow |
| Bất kỳ lúc nào | MAE vượt ngưỡng hoặc drift nặng → **trigger retrain sớm** |
| Khi model lỗi | Tự động dùng seasonal naive + gửi cảnh báo |

## Phần F. Checklist "hệ thống đạt chuẩn MLOps level 1"

- [ ] Bài toán, metric ML, metric nghiệp vụ và baseline được viết rõ (B1)
- [ ] Dữ liệu được lấy và xử lý hoàn toàn bằng code, có validation, có version (B2)
- [ ] Chia dữ liệu theo thời gian; mọi feature qua kiểm tra leakage; một module feature cho cả train và inference (B3)
- [ ] Mọi thí nghiệm được ghi trên MLflow, gắn với git commit và data version (B4)
- [ ] Có baseline; test chỉ dùng một lần; có quality gate tự động (B5)
- [ ] Model lưu trong registry kèm metadata; rollback được (B6)
- [ ] Inference pipeline chạy theo lịch; có dự phòng khi lỗi; thay model qua shadow deployment (B7)
- [ ] Theo dõi được sai số thực, drift, tình trạng pipeline; có cảnh báo (B8)
- [ ] Retrain tự động theo lịch và theo trigger, có so sánh champion/challenger (B9)
- [ ] Có đánh giá hiệu quả nghiệp vụ (B10)
- [ ] CI chạy test mỗi lần push; toàn bộ hệ thống khởi động bằng `docker compose up` (C)
