# Báo cáo tiến độ: bản chạy thử hệ thống MLOps dự báo nhu cầu máu

> Phạm vi: 28/11–06/12/2026. Chỉ dùng dữ liệu công khai (Zenodo) và dữ liệu mô phỏng; chưa có dữ liệu bệnh viện.
> [Bản chia sẻ](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX) (sửa, bình luận, tải .docx/PDF được). Chi tiết kỹ thuật: tài liệu 07, 08, 10, 16, 17 trong `docs/notes/`.

---

## 📖 Thuật ngữ trong tài liệu này

> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–17 và file báo cáo họp 02/12.

---

## 1. Trạng thái

| Thành phần | Trạng thái |
|---|---|
| Pipeline train và đánh giá: 10 model (baseline, ETS, SARIMA, gradient boosting), backtest theo thời gian | Chạy được |
| Vòng lặp vận hành mỗi đêm: dự báo, giám sát, train lại, quality gate, shadow | Chạy được; mới kiểm bằng replay năm 2019 |
| Đóng gói: Docker, dashboard, Grafana | Chạy được trên máy chủ |
| Định dạng file cho sổ cấp phát, dữ liệu giả cùng định dạng | Có; đường chuyển sang dữ liệu thật mới chạy thử bằng dữ liệu giả |
| Chép sổ viết tay ra file | Chưa làm (chưa có ảnh sổ, chưa có phép) |
| Chạy trên dữ liệu bệnh viện | Chưa |

Bài toán: dự báo số túi cấp phát ngày mai, theo chế phẩm. Lượng đặt = phân vị 0,9 (mức đủ ở 9/10 ngày).

Luồng dữ liệu và thành phần:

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

## 2. Dữ liệu

- **Thật:** Zenodo, số túi tiểu cầu dùng mỗi ngày của một bệnh viện ở Nam Ninh (Trung Quốc), 2016–2019, khoảng 70 túi/ngày.
- **Giả:** nhật ký dạng sổ sinh từ tổng ngày của Zenodo. Chế phẩm, giờ và số túi mỗi dòng là ngẫu nhiên, chia theo tỷ lệ cố định; có cài lỗi chép sổ (ô trống, dòng trùng, đọc nhầm mã).
- Hệ quả: chuỗi "hồng cầu", "huyết tương" bên dưới thực chất là chuỗi tiểu cầu Zenodo nhân một hệ số cộng nhiễu. Kết quả theo chế phẩm không nói gì về chế phẩm thật.

## 3. Lựa chọn thiết kế

Nét liền: đã chọn. Nét đứt: đã bỏ, kèm lý do.

```mermaid
flowchart LR
    Q1["Dữ liệu để xây hệ thống?"] --> C1["Zenodo chia thành nhật ký dạng sổ<br/>nhu cầu thật, đúng định dạng sổ"]
    Q1 -.-> X1["Bỏ: báo cáo tháng của bệnh viện<br/>quá ngắn, không được bổ sung"]
    Q2["Đo tốt / xấu bằng gì?"] --> C2["Sai số bằng túi + tỷ lệ ngày đủ máu<br/>WAPE, pinball, coverage"]
    Q2 -.-> X2["Bỏ: chi phí theo bài báo gốc<br/>con số tác giả tự đặt"]
    Q3["Chia train / test thế nào?"] --> C3["Theo thời gian<br/>train 2016–2018, test 2019"]
    Q3 -.-> X3["Bỏ: ngẫu nhiên 70/30 như bài báo<br/>lộ tương lai, kết quả lạc quan giả"]
    Q4["Khi nào train lại?"] --> C4["Lịch 90 ngày hoặc sai số thật xấu đi<br/>drift chỉ cảnh báo"]
    Q4 -.-> X4["Bỏ: mỗi khi có drift<br/>hơn 100 cảnh báo nặng mỗi năm"]
    Q5["Dự báo bao xa?"] --> C5["Ngày mai, chạy mỗi đêm<br/>có số thật ngay hôm sau để chấm"]
    Q5 -.-> X5["Để sau: cộng thành chu kỳ đặt máu<br/>khoảng dự báo bị sai"]
    Q6["Khi có dữ liệu bệnh viện?"] --> C6["Train lại từ đầu, cùng cấu hình<br/>một lệnh kiểm tra cấu hình"]
    Q6 -.-> X6["Bỏ: mang model Zenodo sang<br/>quy mô khác, train lại chỉ vài phút"]
```

## 4. Cách làm

- Kiểm tra dữ liệu trước khi train; lỗi nặng thì dừng.
- Feature: lag, trung bình 7 và 28 ngày, thứ, tháng, ngày lễ (lịch Trung Quốc).
- Backtest: train 2016–2018, test 2019, train lại mỗi 30 ngày.
- Vận hành mỗi đêm:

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

- Chuyển sang dữ liệu thật: sao chép cấu hình mẫu, một lệnh kiểm tra cấu hình thật trùng bản công khai (cùng model, cùng thước đo), train lại từ đầu. Đã chạy thử bằng dữ liệu giả; chưa chạy với dữ liệu thật.

## 5. Kết quả

**Backtest dự báo 1 ngày, chuỗi RBC_ALL (mô phỏng), năm 2019**

| Model | WAPE |
|---|---|
| Hôm qua | 24% |
| Trung bình 7 ngày | 22% |
| ETS | 21% |
| Gradient boosting | 21% |

- Gradient boosting không hơn ETS; hơn trung bình 7 ngày 1,3 điểm.
- Khoảng dự báo 80% chỉ chứa số thật ở 66–73% số ngày (quá hẹp).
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

- Năm bình thường: tự vận hành không tốt hơn giữ model cũ.
- Kịch bản ×1,4 do mình tự tạo: chỉ cho thấy cơ chế phát hiện và thay model hoạt động, mất 6 tuần (01/07 → 14/08). Không nói gì về nhu cầu thật.
- Tỷ lệ đủ máu 0,93 ở năm bình thường là do đặt dư (tháng 6: đặt 66 túi, dùng 46), không phải do dự báo tốt.

## 6. Vấn đề phát hiện

- Zenodo: cột thứ trong tuần lệch một ngày; validation bắt được.
- Bài báo gốc chia train/test ngẫu nhiên nên kết quả của họ lạc quan; không so trực tiếp được với số ở đây.
- Cấu hình giám sát đầu tiên: 104 cảnh báo nặng/năm ở năm bình thường. Sau khi sửa cách tính PSI và chỉ cho sai số thật kích hoạt train lại: 9.
- Pinball ở phân vị 0,9 phạt thiếu nặng gấp 9 lần dư, nên quality gate giữ lại model đặt dư.

## 7. Hạn chế

- Chưa có dữ liệu bệnh viện; chưa chép sổ.
- Một chuỗi thật duy nhất; các chế phẩm không độc lập với nhau.
- Chỉ dự báo 1 ngày; chưa dự báo theo chu kỳ đặt máu.
- Chưa có lịch lễ Việt Nam.

## 8. Câu hỏi cho thầy

1. Không có dữ liệu bệnh viện thì kết quả chính là hệ thống trên dữ liệu công khai + đường chuyển đổi đã chạy thử bằng dữ liệu giả: có được không?
   **Trả lời:** dùng dữ liệu giả là được.
2. Có xin được ảnh sổ và phép chụp không? Chép bằng OCR hay gõ tay?
   **Trả lời:** có thể xin được nhưng có thể không kịp. Chép bằng OCR.
3. Dự báo theo ngày có đủ, hay cần theo chu kỳ đặt máu?
   **Trả lời:** chưa quyết, chờ có đủ dữ liệu.
4. Bệnh viện có quan tâm lượng đặt dư không? Nếu có, cần thêm điều kiện vào quality gate.
   **Trả lời:** hiện bệnh viện chỉ mua máu để giữ tồn kho ở mức ngưỡng.

Demo: dashboard replay năm 2019, khoảng 10 phút.

---

## Ghi chú buổi họp
- Trả lời: ghi dưới từng câu ở mục 8.
- Quyết định: kết quả chính của khóa luận dùng dữ liệu công khai + dữ liệu giả. Giữ dự báo theo ngày cho đến khi có đủ dữ liệu để chọn ngày hay chu kỳ. Chưa thêm điều kiện về đặt dư vào quality gate.
- Việc cần làm tiếp:
  - Xin ảnh trang sổ; song song chuẩn bị bước OCR để không phụ thuộc vào thời điểm có ảnh.
  - Hỏi bệnh viện mức ngưỡng tồn kho của từng chế phẩm và cách đặt ra mức đó.
  - Tạo lịch nghỉ lễ Việt Nam.
