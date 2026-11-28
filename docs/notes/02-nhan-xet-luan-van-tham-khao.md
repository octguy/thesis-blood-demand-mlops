# Nhận xét luận văn tham khảo

> File: [`docs/references/230101044_Nguyễn Thị Huệ.pdf`](../references/230101044_Nguy%E1%BB%85n%20Th%E1%BB%8B%20Hu%E1%BB%87.pdf)
> **"Phát hiện khách hàng rời bỏ trong lĩnh vực bảo hiểm nhân thọ sử dụng dữ liệu chuỗi thời gian"** — Luận văn Thạc sĩ KHMT, UIT, 2026 (104 trang). GVHD: TS. Võ Nguyễn Lê Duy.

---

> 📖 **Gặp từ viết tắt / thuật ngữ tiếng Anh chưa hiểu?** Tra trong [Bảng thuật ngữ](00-thuat-ngu.md).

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
