# Pipeline dự báo nhu cầu máu — phiên bản 1

> Mô tả **pipeline đã dựng** (29/11/2026): cấu trúc, từng bước làm gì, vì sao làm vậy, kết quả chạy đầu tiên.
> Viết để đưa vào báo cáo khóa luận (chương phương pháp / triển khai).
> Code: [`src/bloodcast/`](../../src/bloodcast/) · Cấu hình: [`configs/zenodo.yaml`](../../configs/zenodo.yaml) · Kết quả tự sinh: [`reports/zenodo-platelet/metrics.md`](../../reports/zenodo-platelet/metrics.md)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–06 không nhắc lại.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Dạng chuẩn | Canonical format | Một cấu trúc dữ liệu chung (ngày, tên chuỗi, giá trị) mà mọi nguồn đều được đổi về |
| Imputation | | Điền giá trị cho ô bị thiếu theo một quy tắc |
| Loader | | Đoạn code đọc một nguồn dữ liệu cụ thể và đổi nó về dạng chuẩn |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Gradient boosting | | Họ thuật toán ghép nhiều cây quyết định, cây sau học sửa lỗi của cây trước (LightGBM, XGBoost cùng họ) |
| HistGradientBoostingRegressor | | Bản gradient boosting của scikit-learn, cách làm giống LightGBM, cài đặt không cần thư viện hệ thống |
| Newsvendor | | Bài toán "đặt bao nhiêu hàng dễ hỏng mỗi ngày" khi thiếu và dư đều tốn tiền |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Bias | | Sai số trung bình có dấu: âm là dự báo thấp hơn thực tế (dễ thiếu), dương là cao hơn (dễ dư) |
| Expanding window | | Cách backtest mà dữ liệu train mở rộng dần: lần sau train trên mọi thứ lần trước có cộng thêm dữ liệu mới |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| CLI | Command-Line Interface | Chạy chương trình bằng một dòng lệnh trên terminal |
| Editable install | | Cài code của dự án thành thư viện (`pip install -e .`), sửa code là có hiệu lực ngay |
| ERROR / WARNING | | Hai mức của một kiểm tra dữ liệu: không đạt mức ERROR thì pipeline dừng, không đạt mức WARNING thì chỉ ghi lại để xem |
| Hash / sha256 | | "Dấu vân tay" của một file: file đổi dù 1 byte thì hash đổi; dùng để biết chính xác đã train trên dữ liệu nào |
| Nested run | | Run con nằm trong một run cha trên MLflow (mỗi cặp chuỗi × model là một run con của lần chạy pipeline) |
| Package | | Thư mục code Python có thể import và cài như một thư viện |
| `pyproject.toml` | | File khai báo tên, phiên bản và thư viện cần cho package Python |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| Homebrew / libomp | Trình cài phần mềm trên macOS / thư viện tính toán song song mà LightGBM cần |
| tabulate | Thư viện Python in bảng ra dạng markdown |

---

## 1. Mục tiêu của phiên bản 1

Dựng **khung pipeline chạy được từ đầu đến cuối bằng một lệnh**, trên dữ liệu nhu cầu tiểu cầu thật (bộ Zenodo, xem [03 — mục 3.6](03-huong-giai-quyet-du-bao-nhu-cau-mau.md)), với:
- dữ liệu được **kiểm tra tự động** trước khi dùng;
- feature **chống data leakage** và có test chứng minh;
- so sánh model với **baseline** bằng **backtest theo thời gian**;
- metric **nghiệp vụ** (chi phí thiếu / dư), không chỉ sai số;
- mọi lần chạy được **ghi lên MLflow**, kèm dấu vết dữ liệu và code để tái lập;
- bảng kết quả **sinh tự động**, không chép tay.

Tương ứng bước **B1–B5** của quy trình MLOps ([tài liệu 04](04-quy-trinh-mlops-chi-tiet.md)). Các bước B6–B10 (registry, triển khai, monitoring, train lại tự động) là việc của phiên bản sau.

## 2. Kiến trúc

```
configs/zenodo.yaml ──────────────────────────────────────────────────────────┐ (mọi thông số)
                                                                               ▼
 file CSV gốc ─► [1. Ingest]  ─► [2. Validate] ─► [3. Features] ─► [4. Backtest] ─► [5. Đánh giá] ─► [6. Báo cáo]
                 sources.py      validate.py      features.py      backtest.py      evaluate.py      pipeline.py
                 đổi về dạng     dừng nếu         lag, rolling,    train lại mỗi    MAE, RMSE,       metrics.md
                 chuẩn           dữ liệu lỗi      lịch, thời tiết  30 ngày, dự báo  MASE, bias,      metrics.csv
                                                                   từng ngày        chi phí          predictions.csv
                                                                        │
                                                                        ▼
                                                         MLflow: mỗi (chuỗi × model) là một run,
                                                         kèm hash dữ liệu, commit code, cấu hình
```

Chạy:
```bash
.venv/bin/python -m bloodcast.pipeline --config configs/zenodo.yaml
```

**Nguyên tắc thiết kế:**
1. **Một pipeline cho mọi nguồn dữ liệu.** Mỗi nguồn chỉ cần một loader đổi về dạng chuẩn `(date, series, y)`. Đổi nguồn = đổi file cấu hình. Đã có sẵn loader cho dữ liệu Malaysia.
2. **Mọi thông số nằm trong file cấu hình**, không viết cứng trong code: danh sách lag, ngày bắt đầu test, tham số model, mức phạt chi phí...
3. **Baseline và model dùng chung một bảng feature**, đánh giá trên đúng cùng các ngày, nên so sánh công bằng.

## 3. Chi tiết từng bước

### Bước 1 — Ingest (`sources.py`)
- Đọc CSV gốc, đổi về dạng chuẩn gồm 3 chuỗi: `platelet_emergency` (D1, cấp cứu), `platelet_regular` (D2, thường), `platelet_total` (tổng).
- Biến ngoại sinh: nhiệt độ cao nhất, thấp nhất, có mưa.
- **File không có cột ngày** nên phải dựng lại. Khi dựng, phát hiện 2 vấn đề của dữ liệu gốc (chi tiết ở mục 5): cột thứ trong tuần bị đặt tên lệch một ngày, và thiếu ngày 01/03/2019. Loader đối chiếu ngày dựng được với các cột tháng, năm trong file; lệch dù một dòng thì dừng.

### Bước 2 — Data validation (`validate.py`)
Kiểm tra 2 mức. Mức **ERROR** không đạt thì pipeline **dừng ngay**, tránh "sai im lặng":

| Kiểm tra | Mức |
|---|---|
| Đủ cột `date, series, y`; có đủ các chuỗi cần dự báo | ERROR |
| Không có giá trị rỗng, không âm, không trùng (chuỗi, ngày) | ERROR |
| Ngày liên tục; số ngày thiếu không vượt `max_missing_days` (đang để 1) | ERROR |
| Biến ngoại sinh không rỗng | ERROR |
| Tỷ lệ ngày bằng 0 (chuỗi thưa) | WARNING |
| Giá trị cực đoan (lớn hơn 3 lần phân vị 99%) | WARNING |

Kết quả lần chạy đầu: 14/15 đạt. Cảnh báo duy nhất: chuỗi cấp cứu có 55,9% số ngày bằng 0, nên không dùng MAPE cho chuỗi này.

**Ngày thiếu** (01/03/2019) được điền bằng giá trị cùng thứ tuần trước để lag của các ngày sau không bị đứt. Ngày này **không được tính vào metric**.

### Bước 3 — Features (`features.py`)
Dự báo **1 ngày tới**. Feature của ngày *t*:

| Nhóm | Feature | Có dùng thông tin ngày *t* không? |
|---|---|---|
| Lag | Giá trị của 1, 2, 3, 7, 14, 28 ngày trước | Không |
| Rolling | Trung bình, độ lệch chuẩn 7 và 28 ngày, **tính đến hôm qua** | Không |
| Lịch | Thứ, cuối tuần, tháng, ngày trong năm (dạng sin/cos), xu hướng theo thời gian | Có, vì lịch biết trước |
| Thời tiết | Nhiệt độ cao, thấp, có mưa **của hôm qua** | Không (tùy chọn `same_day_exogenous`) |

**Chống data leakage:** có 4 test tự động ([`tests/test_features.py`](../../tests/test_features.py)), trong đó có test *"đổi giá trị của ngày t thì feature của ngày t không đổi"*. Cùng một hàm tạo feature dùng cho cả train và dự báo.

### Bước 4 — Model và backtest (`models.py`, `backtest.py`)

| Model | Dự báo ngày mai bằng |
|---|---|
| `naive` | Giá trị hôm nay |
| `seasonal_naive` | Giá trị cùng thứ tuần trước |
| `moving_average_7` | Trung bình 7 ngày gần nhất |
| `gradient_boosting` | Cây gradient boosting trên toàn bộ feature (scikit-learn) |

Dùng gradient boosting của scikit-learn thay vì LightGBM vì LightGBM trên macOS cần cài thêm thư viện hệ thống (`libomp`). Hai thuật toán cùng họ, có thể đổi sang LightGBM sau.

**Backtest rolling-origin, expanding window:**
- Dữ liệu 2016–2018 chỉ dùng để train. **Năm 2019 là tập test.**
- Từ 01/01/2019, cứ mỗi 30 ngày train lại model trên **toàn bộ dữ liệu trước đó**, rồi dự báo từng ngày trong 30 ngày kế tiếp. Có tất cả 13 lần train.
- Cách này giả lập đúng việc vận hành thật: mỗi tối dự báo ngày mai, định kỳ train lại.

### Bước 5 — Đánh giá (`evaluate.py`)
- **Độ chính xác:** MAE, RMSE, bias, **MASE** (so với seasonal naive tính trên tập train; nhỏ hơn 1 là tốt hơn baseline này).
- **Nghiệp vụ, chi phí đặt hàng:** mỗi ngày đặt số đơn vị bằng dự báo của chuỗi tổng (làm tròn), tính chi phí theo đúng công thức trong code của bài báo gốc:
  - thiếu so với nhu cầu cấp cứu: phạt **1000**/đơn vị
  - thiếu so với nhu cầu thường: phạt **500**/đơn vị
  - dư: phạt **200**/đơn vị

  Có test xác nhận công thức này ([`tests/test_validate_and_cost.py`](../../tests/test_validate_and_cost.py)).

### Bước 6 — Ghi vết và báo cáo (`pipeline.py`)
- **MLflow** (lưu trong file `mlflow.db`, không commit): một run cha cho mỗi lần chạy pipeline, các run con cho từng (chuỗi × model) và từng phép tính chi phí. Mỗi run ghi tham số, metric, **sha256 của file dữ liệu**, **commit code**, file cấu hình.
- **Thư mục `reports/zenodo-platelet/`** (có commit): `metrics.md`, `metrics.csv`, `predictions.csv`, `validation.csv`, `run_info.json`.
- Mọi bảng số trong báo cáo khóa luận nên lấy từ các file này, để không xảy ra chuyện số liệu lệch giữa các chương như ở luận văn mẫu.

## 4. Kết quả lần chạy đầu

> Số liệu đầy đủ, sinh tự động: [`reports/zenodo-platelet/metrics.md`](../../reports/zenodo-platelet/metrics.md). Ghi lại ở đây để đọc nhanh; nếu chạy lại pipeline thì lấy số mới nhất trong file đó.

**Chuỗi tổng (dự báo 1 ngày tới, năm 2019, 364 ngày):**

| Model | MAE | MASE | Bias | Chi phí / ngày | Số ngày thiếu |
|---|---|---|---|---|---|
| Naive | 16,9 | 0,96 | −0,1 | 5.936 | 177 |
| Seasonal naive | 21,7 | 1,24 | −0,2 | 7.635 | 172 |
| Trung bình 7 ngày | 15,9 | 0,91 | −0,1 | **5.612** | 172 |
| Gradient boosting | **15,4** | **0,88** | −2,2 | 5.713 | 180 |

![Thực tế và dự báo năm 2019](../figures/zenodo_backtest_2019.png)

**Nhận xét:**
1. **Gradient boosting chính xác nhất** (MAE thấp nhất, MASE 0,88), nhưng chỉ hơn trung bình 7 ngày một chút. Đúng như các nghiên cứu trước: baseline đơn giản rất khó bị vượt xa.
2. **Chính xác nhất nhưng không rẻ nhất.** Gradient boosting dự báo **thấp hơn thực tế** trung bình 2,2 đơn vị/ngày (bias âm), nên thiếu hàng nhiều ngày hơn. Mà thiếu bị phạt 500, nặng hơn dư (200). Vì vậy tính theo chi phí, trung bình 7 ngày lại tốt nhất.
3. **Chuỗi cấp cứu khó dự báo:** hơn một nửa số ngày bằng 0. MASE của mọi model đều lớn hơn 1, tức sai số năm 2019 cao hơn mức sai số mà seasonal naive đạt được trên dữ liệu train. Trên năm 2019, trung bình 7 ngày là tốt nhất (MAE 1,28).
4. **Seasonal naive kém nhất** (MASE 1,24): nhu cầu tiểu cầu trong dữ liệu này biến động theo thứ trong tuần không đều.
5. **Hiệu ứng Tết thấy rõ trên biểu đồ:** đầu tháng 2/2019 nhu cầu tụt gần về 0, ngay trước đó có đỉnh 188 đơn vị. Thời điểm này trùng Tết Nguyên Đán 2019 (05/02). Model chưa có feature ngày lễ nên không bắt được.

## 5. Phát hiện về dữ liệu gốc (nên ghi vào báo cáo)

1. **Cột thứ trong tuần bị đặt tên lệch một ngày:** cột "Monday" thật ra là Chủ nhật. Phát hiện được nhờ bước kiểm tra tự động: lần chạy đầu, pipeline **dừng** vì ngày dựng lại không khớp cột tháng ở dòng 30. Sau khi sửa, ngày bắt đầu là thứ Sáu 01/01/2016, khớp 100% với cột tháng và năm.
2. **Thiếu ngày 01/03/2019** (tháng 3/2019 chỉ có 30 dòng).
3. **Nhiều khả năng là bệnh viện ở Trung Quốc:** code đi kèm có chú thích tiếng Trung, và nhu cầu sụt mạnh đúng dịp Tết Nguyên Đán.

Đây là ví dụ thực tế cho thấy vì sao cần **data validation**: nếu không kiểm tra, model vẫn train bình thường trên dữ liệu bị lệch ngày, và mọi feature theo thứ trong tuần sẽ sai mà không ai biết.

## 6. Hạn chế của phiên bản 1

- Chưa tune hyperparameter: gradient boosting dùng tham số cố định. Muốn tune phải tách thêm tập validation (ví dụ năm 2018), không được tune trên năm 2019.
- Đặt hàng bằng đúng **dự báo trung bình**, trong khi thiếu bị phạt nặng hơn dư. Lời giải tối ưu của bài toán newsvendor là đặt ở **phân vị** 500 / (500 + 200) ≈ **71%** của phân phối nhu cầu, tức đặt cao hơn trung bình.
- Chưa có feature ngày lễ, Tết.
- Chỉ dự báo 1 ngày tới.
- Chưa có model thống kê (ETS, SARIMA).

## 7. Việc tiếp theo

| Ưu tiên | Việc | Bước MLOps |
|---|---|---|
| 1 | Dự báo phân vị (quantile) và đặt hàng theo phân vị ~71% → kỳ vọng giảm chi phí rõ rệt | B4–B5 |
| 2 | Feature ngày lễ, Tết âm lịch | B3 |
| 3 | Thêm ETS / SARIMA; tune trên tập validation 2018 | B4 |
| 4 | Chạy cùng pipeline trên dữ liệu Malaysia (chỉ cần file cấu hình mới) | Chứng minh tái sử dụng |
| 5 | Model registry, dự báo mỗi đêm, API, dashboard | B6–B7 |
| 6 | Monitoring drift, train lại tự động (Prefect), Docker, CI | B8–B9 |
