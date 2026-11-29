# Nhận xét luận văn tham khảo

> File: [`docs/references/230101044_Nguyễn Thị Huệ.pdf`](../references/230101044_Nguy%E1%BB%85n%20Th%E1%BB%8B%20Hu%E1%BB%87.pdf)
> **"Phát hiện khách hàng rời bỏ trong lĩnh vực bảo hiểm nhân thọ sử dụng dữ liệu chuỗi thời gian"** — Luận văn Thạc sĩ KHMT, UIT, 2026 (104 trang). GVHD: TS. Võ Nguyễn Lê Duy.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Khái niệm chung và quy trình
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Demo | Demonstration | Trình diễn hệ thống chạy thật cho người xem |

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Chuỗi thưa | Sparse / intermittent series | Chuỗi có nhiều ngày bằng 0 (ví dụ nhóm máu AB−) |
| Dataset | | Bộ dữ liệu |
| EDA | Exploratory Data Analysis | Khám phá dữ liệu bằng thống kê, biểu đồ trước khi làm model |
| SMOTE | Synthetic Minority Over-sampling Technique | Tạo thêm mẫu giả cho lớp hiếm |

### Feature engineering
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Clipping | | Cắt ngưỡng: giá trị vượt giới hạn thì gán bằng giới hạn |
| Delta | | Chênh lệch giữa hai thời điểm liên tiếp |
| log1p | log(1 + x) | Lấy logarit để giảm ảnh hưởng của giá trị quá lớn, dùng được cả khi x = 0 |
| Missing flag | | Cột 0/1 đánh dấu ô bị thiếu dữ liệu |
| Sliding window | | Cửa sổ trượt: lấy N bước liên tiếp làm input, bước kế tiếp làm nhãn, rồi dịch cửa sổ lên |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Batch size | | Số mẫu model xử lý trong một bước học |
| Churn | Customer churn | Khách hàng rời bỏ (đề tài của luận văn mẫu) |
| Classifier | | Model phân loại |
| CNN1D | 1-D Convolutional Neural Network | Mạng tích chập một chiều, tìm các mẫu ngắn trong chuỗi |
| Deep learning | | Học sâu: ML dùng mạng nơ-ron nhiều lớp, cần nhiều dữ liệu |
| DLinear | | Model tuyến tính đơn giản cho chuỗi thời gian, tách xu hướng và phần dư |
| Epoch | | Một lần model học qua toàn bộ dữ liệu train |
| Forecasting / Time-series forecasting | | Dự báo chuỗi thời gian: đoán giá trị các ngày tới dựa trên lịch sử |
| GRU | Gated Recurrent Unit | Phiên bản gọn hơn của LSTM |
| Hyperparameter | | Tham số người đặt trước khi train (số cây, tốc độ học...) |
| Learning rate | | Tốc độ học: mỗi bước model điều chỉnh nhiều hay ít |
| Logistic Regression | | Model phân loại tuyến tính đơn giản, hay dùng làm baseline |
| MA / MA7 | Moving Average | Trung bình trượt (MA7 = trung bình 7 ngày gần nhất) |
| MLP | Multi-Layer Perceptron | Mạng nơ-ron cơ bản gồm nhiều lớp nối thẳng |
| N-BEATS / N-HiTS | Neural Basis Expansion Analysis for Time Series | Các model deep learning chuyên cho dự báo chuỗi thời gian |
| Phân loại nhị phân | Binary classification | Phân loại chỉ có 2 đáp án (churn = 1 / 0) |
| RNN | Recurrent Neural Network | Mạng nơ-ron xử lý chuỗi, đọc lần lượt từng bước thời gian |
| Threshold | | Ngưỡng: xác suất ≥ ngưỡng thì kết luận "có" |
| Transformer | | Kiến trúc mạng nơ-ron hiện đại: mỗi bước trong chuỗi "nhìn" được mọi bước khác (cơ chế *attention*). Nền tảng của ChatGPT |
| TSMixer | Time-Series Mixer | Model chuỗi thời gian của Google, chỉ dùng MLP |

### Đánh giá và metric — Cách chia dữ liệu và đánh giá
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Control group | | Nhóm đối chứng: nhóm không được can thiệp, để biết hiệu quả thật |
| Rolling-origin backtest | | Backtest lặp nhiều lần: train đến ngày T, dự báo vài ngày sau, rồi dịch T lên và lặp lại |
| Stratify | | Chia dữ liệu sao cho tỷ lệ các lớp ở train và test giống nhau |
| Time-based split | | Chia theo thời gian: dữ liệu cũ để train, dữ liệu mới để test. **Bắt buộc** với chuỗi thời gian |
| `train_test_split` | | Hàm của scikit-learn chia dữ liệu **ngẫu nhiên** — không dùng cho chuỗi thời gian |

### Đánh giá và metric — Kiểm tra model ngoài metric
| Thuật ngữ | Giải thích dễ hiểu |
|---|---|
| Platt scaling / Isotonic | Hai phương pháp hiệu chỉnh xác suất sau khi train |

### Đánh giá và metric — Metric cho bài toán dự báo số (đề tài máu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| RMSE | Root Mean Squared Error | Căn bậc hai của MSE, cùng đơn vị với dữ liệu |
| sMAPE | symmetric MAPE | Sai số theo % dạng đối xứng |

### Đánh giá và metric — Metric cho bài toán phân loại (luận văn mẫu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| AUC-ROC | Area Under the ROC Curve | Khả năng phân biệt 2 lớp (0,5 = đoán bừa, 1 = hoàn hảo) |
| F1 | F1-score | Trung bình điều hòa của precision và recall |
| Lift / Decile | | Tỷ lệ churn của một nhóm so với trung bình / nhóm 10% (chia thành 10 phần) |
| Precision | | Trong số khách model bảo sẽ churn, bao nhiêu % churn thật |
| Recall | | Trong số khách churn thật, model bắt được bao nhiêu % |
| Recall@Top-K | | Chọn K% khách có điểm rủi ro cao nhất thì bắt được bao nhiêu % số churn |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Commit | | Một lần lưu thay đổi code vào Git |
| MB | Megabyte | Đơn vị dung lượng (1 MB ≈ 1 triệu byte) |
| Run / Run ID | | Một lần chạy thí nghiệm / mã định danh của lần chạy đó |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| scikit-learn | Thư viện Python cơ bản cho ML: chia dữ liệu, model cổ điển, metric |

### Học thuật và tài liệu tham khảo
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Customer 360 | | Màn hình xem toàn bộ thông tin một khách hàng (trong luận văn mẫu) |
| GVHD | Giảng viên hướng dẫn | |
| KHMT | Khoa học Máy tính | |

---

## 1. Tóm tắt nhanh

| Mục | Nội dung |
|---|---|
| Bài toán | Dự đoán hợp đồng bảo hiểm sẽ churn (ngừng đóng phí/hủy) ở tháng kế tiếp — **phân loại nhị phân** |
| Dữ liệu | Thật, từ 1 công ty bảo hiểm: 314.555 dòng, 60.718 hợp đồng, 22 thuộc tính, theo tháng 2022–2024; churn ≈ 4,5% |
| Cách biểu diễn | Cửa sổ trượt 6 tháng → dự đoán tháng thứ 7 |
| Feature | lag 1–3, rolling mean/std 3 tháng (có `shift(1)` chống leakage), delta, cờ suy giảm, log1p, clipping, missing flag, frequency encoding |
| Mất cân bằng | Class weight + Focal Loss (thử SMOTE thấy tệ hơn → bỏ) |
| Model | 6 model deep learning: LSTM, GRU, CNN1D, TSMixer, N-BEATS, DLinear |
| Đánh giá | AUC-ROC, AUC-PR, F1, KS, Recall@Top-K, Lift, SHAP, calibration, thời gian train/suy luận, kích thước model |
| Kết quả | TSMixer tốt nhất: AUC-ROC 0,865; AUC-PR 0,233; Recall@10% = 0,53 |
| Triển khai (Ch.5) | Batch prediction hằng ngày → bảng DB → API nội bộ → giao diện Customer 360 + dashboard; giám sát drift bằng PSI; retrain 6 tháng/lần; bảng ngưỡng cảnh báo; chạy thử 3 tháng thực tế |

## 2. Cấu trúc luận văn — nên học theo

```
Ch.1 Tổng quan        — bối cảnh, lý do, mục tiêu, phạm vi, đóng góp
Ch.2 Cơ sở lý thuyết  — bài toán, quy trình, các model, nghiên cứu liên quan + BẢNG KHOẢNG TRỐNG
Ch.3 Phương pháp      — pipeline đề xuất (tiền xử lý → feature → model → đánh giá)
Ch.4 Thực nghiệm      — dataset, EDA, thiết lập, kết quả, SHAP, calibration
Ch.5 Triển khai       — kiến trúc hệ thống, batch/API, dashboard, monitoring, retrain   ← phần MLOps
Ch.6 Kết luận         — kết quả, hạn chế, hướng phát triển
```

Đề tài của mình là **MLOps** nên Ch.5 (triển khai) phải **dày hơn** luận văn mẫu nhiều, và có thể tách thành 2 chương: *Thiết kế hệ thống MLOps* và *Triển khai & đánh giá vận hành*.

## 3. Điểm mạnh nên học

1. **Bảng "khoảng trống nghiên cứu"** (Bảng 2.1): liệt kê từng nghiên cứu — lĩnh vực — có dùng chuỗi thời gian không — hạn chế. Rất thuyết phục hội đồng về *tại sao đề tài cần làm*. → Làm một bảng tương tự cho các paper dự báo nhu cầu máu.
2. **Chú ý chống data leakage một cách tường minh**: giải thích `shift(1).rolling(3)` kèm công thức (mục 3.2.1.4). Hội đồng thích thấy sinh viên *hiểu* leakage.
3. **Đánh giá đa chiều**: không chỉ độ chính xác mà còn **metric nghiệp vụ** (Recall@Top-K: "gọi 10% khách thì bắt được 53% churn"), **hiệu năng** (thời gian, bộ nhớ), **giải thích** (SHAP), **calibration**. → Với mình: MAE/MASE + **metric nghiệp vụ** (số ngày thiếu máu, số đơn vị hủy trong mô phỏng tồn kho) + thời gian chạy pipeline.
4. **Ch.5 có cấu trúc MLOps khá đầy đủ**: batch vs real-time có lập luận, PSI có bảng ngưỡng, bảng điều kiện cảnh báo (Bảng 5.2), version model, giữ model cũ để kiểm toán. → Dùng làm khung.
5. **Thừa nhận hạn chế trung thực** ở 6.2 (chỉ 1 nguồn dữ liệu, không có nhóm đối chứng...).

## 4. Điểm yếu — cần tránh (hội đồng có thể hỏi những điểm tương tự)

> Mục đích không phải chê luận văn, mà là **học từ những chỗ dễ bị bắt lỗi**.

1. **Mâu thuẫn về cách chia dữ liệu.** Mục 2.2 và 4.2 nói "time-based split", nhưng mục 3.3.1.3 ghi rõ dùng `train_test_split` 80-20 **stratify theo nhãn** — đây là chia *ngẫu nhiên*. Với cửa sổ trượt, chia ngẫu nhiên làm các cửa sổ chồng lấn nhau của *cùng một hợp đồng* rơi vào cả train và test → **leakage** (đúng lỗi số 1 và "group leakage" trong sách Chip Huyen, Ch.5). Ngoài ra "time-based split để giữ tỷ lệ churn" là hai việc không đi cùng nhau.
   → **Với mình:** chia theo thời gian tuyệt đối + dùng **rolling-origin backtest**, mô tả rõ ngày cắt.
2. **Chọn ngưỡng trên tập test** (mục 3.3.1.3 bước 8 và 4.3.1: "ngưỡng tối ưu xác định dựa trên F1 trên tập kiểm tra"). Như vậy test không còn "sạch" → kết quả bị lạc quan. → Phải có tập **validation** riêng để tune, test chỉ dùng **một lần**.
3. **Không có baseline đơn giản / model cây.** Chỉ so 6 model deep learning, không có Logistic Regression, XGBoost/LightGBM — vốn thường rất mạnh với dữ liệu bảng. Sách Chip Huyen (Ch.6) nhấn mạnh "start simple" và "baseline". → **Với mình:** bắt buộc có naive / seasonal naive / moving average / SARIMA / LightGBM trước khi đến LSTM.
4. **Số liệu không nhất quán giữa các chương:**
   - Ngưỡng tối ưu: 0,70 (Bảng 4.6) vs 0,79 (Ch.5)
   - Kích thước model TSMixer: ≈0,03 MB (4.3.6) vs 0,17 MB (Bảng 5.3); suy luận ≈0,07 ms vs 8,2 ms
   - Thời gian train: Bảng 4.7 (TSMixer 126 s, CNN1D 107 s) vs Bảng 5.4 (142 s, 198 s)
   - **Lift decile 1 ≈ 1,1** nhưng Recall@10% = 0,53 → về toán học Lift ở top 10% phải ≈ 0,53/0,10 ≈ 5,3. Hai số này không thể cùng đúng.
   - Text nói AUC-PR các model khác "chỉ khoảng 0,04–0,05" trong khi bảng ghi 0,07–0,15.
   → **Với mình:** mọi bảng số phải **sinh tự động từ MLflow/script**, không chép tay. Đây chính là lợi ích của experiment tracking.
5. **Dùng model dự báo cho bài toán phân loại.** N-BEATS, DLinear, TSMixer vốn là model *forecasting*; bị chỉnh thành classifier mà chưa giải thích kỹ việc chuyển đổi. (Đề tài của mình là forecasting thật → dùng các model này đúng mục đích.)
6. **Đánh giá hiệu quả kinh doanh thiếu nhóm đối chứng**: "khách rủi ro cao mà không churn = được giữ chân nhờ can thiệp" là giả định quá mạnh. Tác giả có tự nhận ở mục 6.2 — tốt, nhưng con số 63,2% vẫn được đưa vào kết luận.
7. **Calibration kém nhưng không xử lý** (không thử Platt scaling / isotonic).
8. **Hyperparameter cố định cho mọi model** (30 epoch, lr 0,001) — "công bằng" về cấu hình nhưng không công bằng về hiệu năng (mẹo #3 của Chip Huyen: tránh thiên kiến khi so sánh model).

## 5. Bài học rút ra cho nhóm

| # | Bài học | Hành động cụ thể |
|---|---|---|
| 1 | Cấu trúc 6 chương rõ ràng | Dùng khung chương ở mục 2, tách phần MLOps thành chương riêng |
| 2 | Leakage là điểm bị hỏi nhiều nhất | Chia theo thời gian, viết một mục riêng "Chống rò rỉ dữ liệu" |
| 3 | Luôn có baseline | Naive, seasonal naive, MA7 là dòng đầu tiên trong bảng kết quả |
| 4 | Nhất quán số liệu | Mọi bảng/hình sinh từ script + MLflow; ghi rõ commit/run ID |
| 5 | Metric nghiệp vụ | Mô phỏng tồn kho → số ngày thiếu, số đơn vị hủy |
| 6 | Tách validation và test | Tune trên validation, test 1 lần duy nhất |
| 7 | Phần MLOps phải *chạy được* | Demo pipeline chạy thật (Prefect + MLflow + FastAPI + dashboard), không chỉ vẽ sơ đồ |
| 8 | Trung thực về hạn chế | Nêu rõ: 1 bệnh viện, nhu cầu bị cắt bởi tồn kho, thời gian dữ liệu ngắn... |

## 6. Khác biệt giữa luận văn mẫu và đề tài của mình

| | Luận văn mẫu | Đề tài máu |
|---|---|---|
| Loại bài toán | Phân loại (churn 0/1) | **Hồi quy / dự báo chuỗi thời gian** (số đơn vị) |
| Đơn vị dữ liệu | Mỗi hợp đồng là 1 chuỗi (60k chuỗi ngắn) | Vài chục chuỗi dài (nhóm máu × chế phẩm), theo **ngày** |
| Mất cân bằng | Vấn đề chính | Không phải vấn đề chính; thay vào đó là **chuỗi thưa** (nhóm máu hiếm như AB-, nhiều ngày = 0) |
| Metric | AUC, F1, KS | MAE, RMSE, MASE, sMAPE, pinball loss (khoảng dự báo) |
| Rủi ro | Gọi nhầm khách | **Thiếu máu cho bệnh nhân** → cần dự báo khoảng (quantile), ưu tiên không dự báo thiếu |
| Nhãn thật | Có sau 3–6 tháng | Có ngay **ngày hôm sau** → giám sát hiệu suất thực rất dễ (điểm cộng cho MLOps) |
