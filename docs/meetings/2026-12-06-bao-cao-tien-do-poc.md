# Báo cáo tiến độ: bản chạy thử hệ thống MLOps dự báo nhu cầu máu

> Công việc từ 28/11 đến 06/12/2026. Dữ liệu dùng: Zenodo (công khai) và dữ liệu mô phỏng sinh từ Zenodo. Chưa dùng dữ liệu bệnh viện.
> [Bản chia sẻ](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX) (sửa, bình luận, tải .docx/PDF được). Chi tiết kỹ thuật: tài liệu 07, 08, 10, 16, 17 trong `docs/notes/`.

---

## 📖 Thuật ngữ trong tài liệu này

> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–17 và file báo cáo họp 02/12.

---

## Hệ thống hiện có

```mermaid
flowchart TD
    Z["Zenodo (công khai, thật)<br/>tổng tiểu cầu mỗi ngày, 2016–2019"] --> S["Bộ mô phỏng<br/>chia tổng ngày thành từng dòng như sổ<br/>giờ, chế phẩm là giả · cài lỗi chép sổ"]
    B["Sổ cấp phát viết tay<br/>chép ra file: chưa làm (nét đứt)"] -.->|khi có| L
    S --> L["Nhật ký dạng sổ: một định dạng chung<br/>thời điểm, chế phẩm, số túi · nhóm máu tùy chọn"]
    L --> V["Kiểm tra dữ liệu → số túi mỗi ngày theo chế phẩm<br/>lỗi nặng thì dừng"]
    V --> P["Pipeline phát triển model<br/>feature, 10 model, backtest theo thời gian, MLflow"]
    V --> O["Vòng lặp mỗi đêm<br/>dự báo, giám sát, train lại, gate, shadow"]
    P -->|model tốt nhất làm champion| O
    O --> D["API + dashboard + Grafana"]
```

## 1. Pipeline dự báo trên Zenodo (29/11)

- Dữ liệu: số túi tiểu cầu dùng mỗi ngày của một bệnh viện ở Nam Ninh (Trung Quốc), 2016–2019, khoảng 70 túi/ngày.
- Viết pipeline: đọc dữ liệu → kiểm tra dữ liệu → tạo feature (lag, trung bình 7 và 28 ngày, thứ, tháng) → train → backtest → ghi kết quả vào MLflow.
- Model: hôm qua, cùng thứ tuần trước, trung bình 7 ngày, gradient boosting.
- Backtest theo thời gian: train 2016–2018, test 2019, train lại mỗi 30 ngày. Bài báo gốc chia train/test ngẫu nhiên; không làm theo vì như vậy model được train bằng dữ liệu tương lai.
- Bước kiểm tra dữ liệu dừng pipeline vì cột thứ trong tuần của Zenodo lệch một ngày. Đã sửa ở bước đọc dữ liệu.
- Kết quả: gradient boosting tốt nhất (MASE 0,88), chỉ hơn trung bình 7 ngày một chút.

## 2. Ngày lễ, dự báo phân vị, thêm model (29/11–01/12)

- Thêm feature ngày lễ (lịch Trung Quốc): sai số giảm khoảng 2%.
- Thêm dự báo phân vị 0,1 / 0,5 / 0,9; lượng đặt = phân vị 0,9.
- Thêm ETS và SARIMA.
- Chạy cùng pipeline trên dữ liệu Malaysia bằng một file cấu hình khác, không sửa code.
- Lúc này vẫn chấm bằng công thức chi phí của bài báo gốc.

## 3. Vòng lặp vận hành mỗi đêm (29/11)

Viết vòng lặp chạy mỗi đêm trên chuỗi dữ liệu, có lưu trạng thái giữa các đêm:

```mermaid
flowchart TD
    A1["1. Dự báo ngày mai<br/>champion, lượng đặt = phân vị 0,9"] --> A2["2. Ghi số thật hôm qua, chấm điểm"]
    A2 --> A3["3. Giám sát 28 ngày<br/>sai số, tỷ lệ ngày đủ máu, drift"]
    A3 -.->|drift| W["Chỉ cảnh báo"]
    A3 --> Q1{"Đến lịch 90 ngày<br/>hoặc sai số thật xấu đi?"}
    Q1 -->|không| A1
    Q1 -->|có| T["4. Train challenger"]
    T --> Q2{"Qua quality gate?<br/>28 ngày gần nhất"}
    Q2 -->|không| K["Giữ champion cũ"]
    Q2 -->|có| SH["5. Shadow 14 ngày<br/>chạy song song, không dùng để đặt máu"]
    SH --> Q3{"Tốt hơn champion?"}
    Q3 -->|không| K
    Q3 -->|có| PR["Thay champion<br/>dùng từ đêm sau"]
```

- Kiểm bằng cách replay năm 2019 từng đêm, hai kịch bản: bình thường, và nhu cầu ×1,4 từ 01/07 (tự tạo).

## 4. Đọc tài liệu (03–04/12)

- Phân tích dataset Zenodo, Malaysia, Ghana; đọc toàn văn 8 bài liên quan.
- Xác nhận dữ liệu Zenodo là của một bệnh viện ở Nam Ninh và bài báo gốc chia train/test ngẫu nhiên.

## 5. Đóng gói (04/12)

- Docker Compose: bộ lập lịch chạy vòng lặp mỗi đêm, API, dashboard, MLflow, Prometheus và Grafana. Đang chạy trên máy chủ.
- Đã viết cấu hình CI/CD, chưa chạy lần nào.

## 6. Định dạng sổ cấp phát và dữ liệu mô phỏng (02–05/12)

- Sổ cấp phát viết tay ghi ngày giờ, chế phẩm, số lượng. Viết định dạng file theo đúng các cột đó; nhóm máu và túi trả về là cột tùy chọn.
- Viết bộ sinh dữ liệu mô phỏng: lấy tổng mỗi ngày thật của Zenodo, chia thành từng dòng như sổ. Chế phẩm, giờ, số túi mỗi dòng là ngẫu nhiên theo tỷ lệ cố định; có tùy chọn cài lỗi chép sổ (ô trống, dòng trùng, đọc nhầm mã).
- Vì chia theo tỷ lệ cố định, chuỗi "hồng cầu", "huyết tương" chỉ là chuỗi tiểu cầu Zenodo nhân hệ số cộng nhiễu. Kết quả theo chế phẩm không nói gì về chế phẩm thật.

## 7. Chạy lại toàn bộ trên dữ liệu dạng sổ, đổi thước đo (06/12)

- Bỏ công thức chi phí của bài báo (con số do tác giả đặt). Đổi sang WAPE, pinball loss (tính bằng túi) và tỷ lệ ngày đủ máu.
- Viết cấu hình mẫu cho dữ liệu thật và một lệnh kiểm tra cấu hình thật trùng bản công khai. Chạy thử bằng dữ liệu giả đặt ở chỗ của dữ liệu thật.

**Backtest dự báo 1 ngày, chuỗi RBC_ALL (mô phỏng), năm 2019**

| Model | WAPE |
|---|---|
| Hôm qua | 24% |
| Trung bình 7 ngày | 22% |
| ETS | 21% |
| Gradient boosting | 21% |

- Gradient boosting không hơn ETS; hơn trung bình 7 ngày 1,3 điểm.
- Khoảng dự báo 80% chỉ chứa số thật ở 66–73% số ngày.
- Phân vị 0,9 chứa số thật ở 80–84% số ngày, dưới mức 90%.

**Replay vận hành năm 2019**

| | Bình thường | Nhu cầu ×1,4 từ 01/07 (giả lập) |
|---|---|---|
| Pinball (túi/ngày): tự vận hành / giữ model cũ | 2,67 / 2,66 | 3,81 / 5,74 |
| Tỷ lệ ngày đủ máu: tự vận hành / giữ model cũ | 0,93 / 0,93 | 0,82 / 0,72 |
| Số lần thay model | 1 | 2 |

```mermaid
gantt
    title Kịch bản giả lập: nhu cầu ×1,4 từ 01/07 (replay 2019)
    dateFormat YYYY-MM-DD
    axisFormat %d/%m
    section Sự kiện
    Nhu cầu ×1,4 (giả lập)            :milestone, m1, 2019-07-01, 0d
    Drift được phát hiện (PSI)        :milestone, m2, 2019-07-22, 0d
    Sai số, ngày đủ máu vượt ngưỡng   :milestone, m3, 2019-07-30, 0d
    Challenger qua quality gate       :milestone, m4, 2019-07-31, 0d
    Shadow chạy song song             :s1, 2019-07-31, 2019-08-14
    Thay champion                     :crit, milestone, m5, 2019-08-14, 0d
    Thay champion lần 2               :milestone, m6, 2019-10-27, 0d
```

- Năm bình thường: tự vận hành không tốt hơn giữ model cũ. Tỷ lệ đủ máu 0,93 là do đặt dư (tháng 6: đặt 66 túi, dùng 46).
- Kịch bản ×1,4: model mới được dùng sau 6 tuần. Kịch bản do mình tự tạo nên chỉ cho thấy cơ chế chạy, không nói gì về nhu cầu thật.

## Chưa làm

- Chép sổ viết tay ra file: chưa có ảnh sổ; sẽ dùng OCR.
- Chạy trên dữ liệu bệnh viện.
- Lịch nghỉ lễ Việt Nam.
- Dự báo theo chu kỳ đặt máu.

---

## Ghi chú buổi họp

- Dùng dữ liệu công khai + dữ liệu mô phỏng làm kết quả chính là được.
- Ảnh sổ có thể xin được nhưng có thể không kịp; chép sổ bằng OCR.
- Dự báo theo ngày hay theo chu kỳ đặt máu: chưa quyết, chờ có đủ dữ liệu.
- Bệnh viện hiện chỉ mua máu để giữ tồn kho ở mức ngưỡng. Chưa thêm điều kiện về đặt dư vào quality gate; cần hỏi mức ngưỡng của từng chế phẩm.
