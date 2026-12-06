# Báo cáo tiến độ: bản chạy thử hệ thống MLOps dự báo nhu cầu máu

> Tiến độ từ 28/11 đến 06/12/2026, để báo cáo với thầy. Chỉ dùng dữ liệu công khai và dữ liệu mô phỏng, không có số liệu của bệnh viện.
> [Bản chia sẻ](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX) (sửa, bình luận, tải .docx/PDF được). Chi tiết kỹ thuật: tài liệu 07, 08, 10, 16, 17 trong `docs/notes/`.

---

## 📖 Thuật ngữ trong tài liệu này

> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–17 và file báo cáo họp 02/12.

---

## Tóm tắt

- **Đã có một hệ thống MLOps chạy từ đầu đến cuối** trên dữ liệu công khai: train và đánh giá model, dự báo mỗi đêm, giám sát, tự train lại có kiểm soát, dashboard cho ngân hàng máu. Cả hệ thống bật bằng một lệnh.
- **Dữ liệu bệnh viện:** nguồn đầy đủ duy nhất là sổ cấp phát viết tay. Hệ thống đã chạy trên dữ liệu có **đúng dạng sổ**; khi sổ được chép ra file thì chỉ đổi cấu hình và train lại, không sửa code.
- **Đổi thước đo:** bỏ "chi phí" của bài báo gốc (con số tác giả tự đặt), thay bằng sai số tính bằng túi và tỷ lệ ngày đủ máu.
- **Kết quả chính:** dự báo sai khoảng 21% số túi mỗi ngày. Khi nhu cầu tăng đột ngột, hệ thống tự phát hiện, train lại và giảm sai số nửa cuối năm 43% so với giữ model cũ.

## Đã làm được

| Phần | Nội dung |
|---|---|
| Pipeline phát triển model | Kiểm tra dữ liệu, tạo feature, 10 model, backtest theo thời gian, ghi lại mọi thí nghiệm |
| Vòng lặp vận hành | Dự báo mỗi đêm, giám sát sai số và drift, cảnh báo, tự train lại qua quality gate và shadow |
| Đóng gói và giám sát hệ thống | Docker, lập lịch, API, dashboard, giám sát hệ thống còn chạy hay không, CI/CD |
| Chuẩn bị cho dữ liệu bệnh viện | Định dạng file theo sổ viết tay, dữ liệu mô phỏng cùng dạng, cách chuyển sang dữ liệu thật đã chạy thử |
| Tìm hiểu tài liệu | Phân tích dataset Zenodo và bài báo gốc, đọc 8 bài liên quan |

**Hệ thống: dữ liệu nào vào cũng đi chung một đường.** Muốn dùng sổ thật chỉ cần thay nguồn ở trên cùng; mọi phần phía dưới giữ nguyên.

```mermaid
flowchart TD
    Z["Zenodo (công khai, thật)<br/>tổng tiểu cầu mỗi ngày, 2016–2019"] --> S["Bộ mô phỏng<br/>chia tổng ngày thành từng dòng như sổ<br/>giờ, chế phẩm là giả · cài lỗi chép sổ"]
    B["Sổ cấp phát viết tay<br/>chép ra file: chưa làm"] -.->|khi có| L
    S --> L["Nhật ký dạng sổ: một định dạng chung<br/>thời điểm, chế phẩm, số túi · nhóm máu tùy chọn"]
    L --> V["Kiểm tra dữ liệu → số túi mỗi ngày theo chế phẩm<br/>lỗi nặng thì dừng"]
    V --> P["Pipeline phát triển model<br/>feature, 10 model, backtest theo thời gian, MLflow"]
    V --> O["Vòng lặp mỗi đêm<br/>dự báo, giám sát, train lại, gate, shadow"]
    P -->|model tốt nhất làm champion| O
    O --> D["API + dashboard + Grafana"]
```

## Các quyết định chính

Mỗi dòng: câu hỏi → hướng đã chọn (nét liền) và hướng đã bỏ cùng lý do (nét đứt).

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

## Bài toán

| | Lựa chọn | Vì sao |
|---|---|---|
| Dự báo gì | Số túi máu cấp phát mỗi ngày, theo chế phẩm | Sổ cấp phát ghi đúng thứ này |
| Bao xa | Ngày mai, chạy mỗi đêm | Có số thật ngay hôm sau nên đo được sai số thật mỗi ngày |
| Lượng đặt | Mức "đủ dùng ở 9/10 ngày" (phân vị 0,9) | Thiếu máu nguy hiểm hơn dư |
| Thước đo | Sai bao nhiêu % số túi; tỷ lệ ngày đủ máu; pinball loss (sai số cho dự báo phân vị, tính bằng túi) | Không cần giả định chi phí mà bệnh viện không có |

## Dữ liệu

- **Zenodo:** nhu cầu tiểu cầu **thật** mỗi ngày của một bệnh viện ở Nam Ninh (Trung Quốc), 2016–2019, khoảng 70 túi/ngày. Dùng để train và đánh giá.
- **Dữ liệu dạng sổ (mô phỏng):** sổ viết tay chỉ có ngày giờ, chế phẩm, số lượng. Từ tổng mỗi ngày **thật** của Zenodo, chương trình chia ra từng dòng như sổ (chế phẩm, giờ, số túi mỗi lần là **giả**), có cài cả lỗi chép sổ thường gặp (ô trống, chép trùng, đọc nhầm mã). Nhờ vậy hệ thống chạy trên đúng định dạng sổ mà vẫn học được nhu cầu thật (mùa vụ, Tết, thứ trong tuần).
- **Giới hạn:** các chế phẩm được chia theo tỷ lệ cố định, nên kết quả từng chế phẩm không nói gì về hồng cầu hay huyết tương thật.

## Cách làm

**Phát triển model**
- Kiểm tra dữ liệu tự động trước khi train; lỗi nặng thì dừng.
- Feature: số túi các ngày trước, trung bình 7 và 28 ngày, thứ, tháng, ngày lễ.
- Model: baseline đơn giản (hôm qua, cùng thứ tuần trước, trung bình 7 ngày), ETS, SARIMA, gradient boosting.
- Đánh giá: train 2016–2018, test cả năm 2019, train lại mỗi 30 ngày. Luôn chia theo thời gian, không chia ngẫu nhiên như bài báo gốc (chia ngẫu nhiên cho kết quả lạc quan giả).

**Vận hành mỗi đêm:** model mới chỉ được dùng khi đã chứng minh tốt hơn model đang dùng (champion).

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

**Chuyển sang dữ liệu thật:** chép sổ ra file đúng định dạng → sao chép cấu hình mẫu → một lệnh kiểm tra cấu hình thật giống hệt bản công khai (cùng model, cùng thước đo) → train lại từ đầu. Toàn bộ đường đi này đã chạy thử trên dữ liệu giả.

## Kết quả

**Dự báo ngày mai, chuỗi hồng cầu trên dữ liệu dạng sổ, năm 2019**

| Model | Sai số (% số túi) |
|---|---|
| Hôm qua | 24% |
| Trung bình 7 ngày | 22% |
| ETS | 21% |
| Gradient boosting | 21% |

Khoảng dự báo 80% của gradient boosting chỉ chứa số thật ở 66–73% số ngày: model tự tin hơn thực tế.

**Vận hành, mô phỏng cả năm 2019**

| | Năm bình thường | Nhu cầu tăng 40% từ 01/07 (giả lập) |
|---|---|---|
| Sai số (pinball, túi/ngày): tự vận hành / giữ model cũ | 2,67 / 2,66 | **3,81** / 5,74 |
| Tỷ lệ ngày đủ máu: tự vận hành / giữ model cũ | 0,93 / 0,93 | **0,82** / 0,72 |
| Số lần thay model | 1 | 2 |

Hệ thống phản ứng thế nào khi nhu cầu tăng từ 01/07:

```mermaid
gantt
    title Nhu cầu tăng 40% từ 01/07, replay năm 2019
    dateFormat YYYY-MM-DD
    axisFormat %d/%m
    section Sự kiện
    Nhu cầu tăng 40% (giả lập)        :milestone, m1, 2019-07-01, 0d
    Drift được phát hiện (PSI)        :milestone, m2, 2019-07-22, 0d
    Sai số và ngày đủ máu vượt ngưỡng :milestone, m3, 2019-07-30, 0d
    Challenger qua quality gate       :milestone, m4, 2019-07-31, 0d
    Shadow chạy song song             :s1, 2019-07-31, 2019-08-14
    Thay champion                     :crit, milestone, m5, 2019-08-14, 0d
    Thay champion lần 2               :milestone, m6, 2019-10-27, 0d
```

Model mới được dùng sau 6 tuần. Nửa cuối năm sai số thấp hơn 43% so với giữ model cũ. Năm bình thường hệ thống gần như không thay model: đúng mong muốn.

## Phát hiện đáng chú ý

1. **Kiểm tra dữ liệu có giá trị thật:** pipeline tự dừng vì cột thứ trong tuần của dữ liệu Zenodo bị lệch một ngày. Không kiểm tra thì model vẫn train bình thường trên dữ liệu sai.
2. **Baseline đơn giản rất khó vượt:** trung bình 7 ngày chỉ kém model tốt nhất khoảng 1 điểm phần trăm.
3. **Model phân vị "đặt hụt":** nhắm mức đủ dùng 90% số ngày nhưng thực tế chỉ khoảng 80%. Phải đo trên dữ liệu thật, không tin con số danh nghĩa.
4. **Báo động giả:** bản đầu sinh hơn 100 cảnh báo nghiêm trọng một năm và train lại liên tục. Sau khi chỉ cho sai số thật kích hoạt train lại, còn 9.
5. **Thước đo quyết định model nào được giữ:** pinball ở mức 90% phạt túi thiếu nặng gấp 9 lần túi dư. Năm bình thường, model đang dùng đặt dư nhiều (tháng 6: đặt 66 túi, dùng 46) mà model mới bám sát hơn vẫn không được thay. Nếu bệnh viện quan tâm lượng tồn kho, phải thêm điều kiện về lượng dư.

## Hạn chế

- Chưa có dữ liệu bệnh viện. Bước chép sổ ra file chưa làm: cần ảnh trang sổ thật và sự cho phép của bệnh viện.
- Chỉ có một chuỗi nhu cầu thật làm gốc; các chế phẩm chia theo tỷ lệ cố định.
- Mới dự báo 1 ngày tới, chưa dự báo cả chu kỳ đặt máu (vài ngày một lần).
- Chưa có lịch nghỉ lễ Việt Nam (đang dùng lịch Trung Quốc cho dữ liệu Zenodo).

## Cần hỏi thầy

1. Nếu không có dữ liệu bệnh viện: chấp nhận "hệ thống hoàn chỉnh trên dữ liệu công khai + cách chuyển sang sổ thật đã chạy thử" làm kết quả chính của khóa luận?
2. Sổ cấp phát: có xin được ảnh trang sổ và phép chụp không? Ai chép (OCR hay gõ tay)?
3. Dự báo theo ngày là đủ, hay cần dự báo cả chu kỳ đặt máu?
4. Ngoài sai số và tỷ lệ ngày đủ máu, bệnh viện có quan tâm lượng tồn kho (đặt dư) không?

## Demo (khoảng 10 phút)

Bật hệ thống bằng một lệnh. Dashboard chạy lại năm 2019, mỗi 20 giây một "đêm": thấy dự báo và nhu cầu thật từng ngày, cảnh báo, train lại, shadow và thay model. Tắt bộ lập lịch thì giám sát hệ thống báo "lỡ một đêm"; bật lại, hệ thống chạy tiếp đúng đêm kế tiếp.

---

## Ghi chú buổi họp (điền sau buổi họp)
- Thầy trả lời:
- Quyết định:
- Việc cần làm tiếp:
