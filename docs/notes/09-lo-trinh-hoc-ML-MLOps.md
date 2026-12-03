# Lộ trình học ML và MLOps theo kết quả quiz

> Kết quả quiz đầu vào 22 câu của Thịnh (13/22, làm ngày 29/11/2026) và lộ trình học rút ra từ đó.
> Lộ trình gốc của công cụ quiz (M1–M14) là lộ trình chung, có nhiều bài "tự xây". Tài liệu này điều chỉnh theo hai điều: (1) phần xây dựng do Claude làm, nhóm chỉ cần **hiểu và giải thích được**; (2) code đã có trong repo là tài liệu học chính.
> Khi bạn cùng nhóm làm quiz xong thì bổ sung kết quả vào mục 1 và chốt lại phân vai ở mục 3.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–08 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Phân rã chuỗi | Time series decomposition | Tách một chuỗi thành ba phần cộng lại: xu hướng (đi lên/xuống dài hạn), mùa vụ (lặp lại theo chu kỳ) và phần dư (nhiễu còn lại) |
| Resample | | Lệnh pandas gom dữ liệu theo khung thời gian mới, ví dụ cộng số đơn vị theo ngày thành tổng theo tháng. Chỉ chạy khi cột thời gian đã là kiểu ngày giờ và được đặt làm index |

### Khái niệm chung và quy trình
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Findings | | Tên file ghi chú từ buổi phỏng vấn ban đầu (`findings.md`); có thông tin bệnh viện nên không đưa lên repo |
| Quiz | | Bài kiểm tra ngắn, ở đây là bài kiểm tra đầu vào để biết cần học phần nào trước |

### Triển khai (deployment)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Serve / Batch serve | | Đưa model ra cho người khác dùng (xem Serving ở tài liệu 01). Batch serve là chạy dự báo theo lô định kỳ, ví dụ mỗi đêm, rồi lưu kết quả lại, thay vì trả lời từng yêu cầu ngay lập tức |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| ArgoCD | Công cụ tự động cập nhật ứng dụng trên một cụm máy chủ mỗi khi cấu hình lưu trong Git thay đổi; đề cương cũ dùng, đề tài này không dùng |
| Terraform | Công cụ tạo máy chủ và hạ tầng đám mây bằng file cấu hình thay vì bấm tay; đề cương cũ dùng, đề tài này không dùng |

---

## 1. Kết quả quiz

Mỗi module có 2 câu: đúng 2 là đã nắm (đọc lướt), đúng 1 là ôn nhanh, đúng 0 là học kỹ. Quiz không có câu cho M8 (tùy chọn) và M13–M14 (phần ghép lại).

| Module | Nội dung | Điểm | Mức |
|---|---|---|---|
| M1 | Python và pandas | 1/2 | Ôn nhanh |
| M2 | Git, GitHub, dòng lệnh | 2/2 | Đọc lướt |
| M3 | Chuỗi thời gian cơ bản | 1/2 (**trả lời sai** câu lag) | Ôn nhanh |
| M4 | Đặt bài toán ML | 2/2 | Đọc lướt |
| M5 | Baseline và đánh giá dự báo | 0/2 (**trả lời sai** câu chia train/test) | **Học kỹ** |
| M6 | ETS và ARIMA | 0/2 | **Học kỹ** |
| M7 | ML cho chuỗi thời gian | 0/2 | **Học kỹ** |
| M9 | Môi trường và đóng gói | 2/2 | Đọc lướt |
| M10 | Version dữ liệu và thí nghiệm | 1/2 | Ôn nhanh |
| M11 | Pipeline, kiểm tra dữ liệu, CI | 2/2 | Đọc lướt |
| M12 | Serve, giám sát, retrain | 2/2 | Đọc lướt |

**Tóm lại:** phần hạ tầng 9/10, phần dữ liệu và model 1/8. Có 7 câu chọn "Chưa biết", đó là cách làm đúng vì lộ trình sẽ tự đưa các phần đó vào mục cần học.

## 2. Hai câu trả lời sai: sửa trước tiên

Câu chọn "Chưa biết" thì lộ trình đã đưa vào phần cần học. Câu **trả lời sai mà tưởng là đúng** nguy hiểm hơn, vì mình sẽ không tự nghi ngờ nó.

| Câu | Đáp án đúng | Vì sao quan trọng với đề tài |
|---|---|---|
| Lag 12 của tháng 7/2025 (dữ liệu theo tháng) | Giá trị của **tháng 7/2024**: cùng tháng, năm trước. Không phải trung bình 12 tháng | Feature `lag_k` trong [`features.py`](../../src/bloodcast/features.py) dùng đúng nghĩa này (`y.shift(k)`) |
| Chia train/test cho chuỗi thời gian | **Giai đoạn đầu làm train, giai đoạn sau làm test.** Không chia ngẫu nhiên | Đây chính là lỗi đã chỉ ra ở luận văn tham khảo (tài liệu 02, mục 4). Hội đồng chắc chắn sẽ hỏi |

Đọc: FPP3 chương 5, các mục 5.8 (đánh giá độ chính xác) và 5.10 (cross-validation theo thời gian). Khoảng 30 phút.

## 3. Phân vai

- Kết quả quiz cho thấy Thịnh hợp với **giai đoạn 2B (hạ tầng và MLOps)**: pipeline, MLflow, CI, batch serve, monitoring, retrain.
- Phần lớn 2B là "đọc lướt" với Thịnh, nên thời gian học thật dồn vào **M5–M7**. Dù không phụ trách model, vẫn phải hiểu M5 đủ để trả lời hội đồng về kết quả backtest.
- Chốt người phụ trách 2A (dữ liệu và model) sau khi bạn cùng nhóm làm quiz.
- **M13 (dạy chéo) là bắt buộc.** Lúc bảo vệ, hội đồng có thể hỏi bất kỳ ai về bất kỳ phần nào.

## 4. Điều kiện hoàn thành: giải thích được, không phải tự xây

Lộ trình gốc đặt điều kiện "làm được X". Nhóm không cần tự xây: phần code do Claude làm, và nhiều điều kiện **repo đã đạt rồi** (pipeline v1/v2, backtest rolling-origin, model phân vị, ghi MLflow, chạy thử trên dữ liệu Malaysia, tức M14). Rủi ro thật là **không giải thích được code mình không tự viết** khi hội đồng hỏi. Vì vậy mọi điều kiện hoàn thành dưới đây là "giải thích được":

| Module | Xong khi | Đọc ở đâu trong repo |
|---|---|---|
| M5 | Giải thích được vì sao `seasonal_naive` (MASE 1,24) **kém hơn** `naive` (MASE 0,96) trên dữ liệu tiểu cầu, và MASE < 1 nghĩa là gì. Tự tính lại MAE của `naive` cho 5 ngày bằng Excel | [`backtest.py`](../../src/bloodcast/backtest.py) (hàm `rolling_origin`), [`reports/zenodo-platelet-v2/metrics.md`](../../reports/zenodo-platelet-v2/metrics.md) |
| M7 | Giải thích được: (1) vì sao `gradient_boosting_q` nhắm phân vị 0,71 nhưng coverage chỉ 0,621; (2) pinball loss đo cái gì; (3) test chống data leakage kiểm tra điều gì | [`evaluate.py`](../../src/bloodcast/evaluate.py) (hàm `quantile_metrics`), [`features.py`](../../src/bloodcast/features.py), [`tests/test_features.py`](../../tests/test_features.py) |
| M6 | Giải thích được ETS dự báo bằng cách nào (trung bình có trọng số giảm dần, tách mức, xu hướng, mùa vụ) và chữ "I" trong ARIMA để làm gì. Khi Claude thêm ETS và SARIMA vào pipeline (hiện **chưa có**, dù findings.md mục 2.1 và 7 đã hứa), đọc được kết quả của chúng so với baseline | [`models.py`](../../src/bloodcast/models.py) (hàm `make_model`), FPP3 chương 8–9 |
| M10 | Mở `mlflow ui`, tìm được run `35a05fb1…` sinh ra báo cáo v2 và chỉ ra tham số, metric, file kết quả của nó | [`pipeline.py`](../../src/bloodcast/pipeline.py) |
| M1, M3 | Như lộ trình gốc: từ dữ liệu theo ngày tự tính tổng theo tháng (`pd.to_datetime` → `set_index` → `resample("MS")`), giải thích được biểu đồ phân rã chuỗi | [`notebooks/01_eda_malaysia_donations.py`](../../notebooks/01_eda_malaysia_donations.py) |

**Lưu ý:** model "gradient boosting" trong repo là `HistGradientBoostingRegressor` của scikit-learn, cùng họ với LightGBM nhưng không phải LightGBM. Khi viết báo cáo, gọi đúng tên.

**Về sách Chip Huyền:** sách gần như không nói về ETS hay ARIMA, nên M6 phải học từ FPP3 (chương 8–9). Với M5 và M7, đọc mục "Data Leakage" ở chương 5 và mục "Baselines" ở chương 6.

## 5. Thứ tự học đề xuất cho Thịnh

| Thứ tự | Việc | Thời lượng |
|---|---|---|
| 1 | Sửa hai câu sai ở mục 2 | 0,5 giờ |
| 2 | M5, học kỹ | 6–8 giờ |
| 3 | M7, theo điều kiện ở mục 4 | 6–8 giờ |
| 4 | M6: học FPP3 chương 8–9 (chỉ phần ý tưởng, không cần tự cài) | 6–8 giờ |
| 5 | Ôn nhanh M1, M3, M10 | 3–4 giờ |
| — | M8 (dự báo phân cấp, Chronos) | Để sau |

Tổng khoảng 20–30 giờ. Các module đã nắm (M2, M4, M9, M11, M12) chỉ đọc lướt khi cần.

**Cách tự kiểm tra:** sau mỗi module, làm lại 2 câu quiz của module đó và trả lời miệng câu hỏi ở cột "Xong khi" của mục 4 cho bạn cùng nhóm nghe. Trả lời trôi chảy là xong.

## 6. Ghi chú về đề cương cũ

File `DC KLTN0127` trong `docs/references/` là đề cương của đề tài trước (MLOps cho mạng xã hội học tập). Đề tài **đã chính thức đổi** sang dự báo nhu cầu máu, nên file này chỉ để tham khảo cách viết đề cương. Phần hạ tầng học theo hướng batch forecasting nhẹ ở findings.md mục 7, không theo K3s/ArgoCD/Terraform của đề cương cũ.
