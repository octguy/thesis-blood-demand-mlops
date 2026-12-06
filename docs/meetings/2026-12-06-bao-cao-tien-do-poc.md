# Báo cáo tiến độ: bản chạy thử hệ thống MLOps dự báo nhu cầu máu

> Công việc từ 28/11 đến 06/12/2026. Dữ liệu dùng cho kết quả: Zenodo (công khai). Chưa dùng dữ liệu bệnh viện.
> [Bản chia sẻ](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX) (sửa, bình luận, tải .docx/PDF được). Chi tiết kỹ thuật: tài liệu 07, 08, 10, 16, 17 trong `docs/notes/`.

---

## 📖 Thuật ngữ trong tài liệu này

> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–17 và file báo cáo họp 02/12.

---

## Hệ thống hiện có

```mermaid
flowchart TD
    Z["Zenodo<br/>tiểu cầu mỗi ngày: cấp cứu (D1), thường (D2)<br/>thời tiết: nhiệt độ cao, thấp, mưa<br/>một bệnh viện ở Nam Ninh, 2016–2019"] --> V
    B["Sổ cấp phát viết tay (nét đứt: chưa có dữ liệu)<br/>đã viết định dạng file theo cột của sổ<br/>chưa chép sổ: chờ ảnh, sẽ dùng OCR"] -.-> V
    V["Kiểm tra dữ liệu → chuỗi số túi theo ngày<br/>lỗi nặng thì dừng · tổng, cấp cứu, thường"]
    V --> P["Pipeline phát triển model<br/>feature: ngày trước, thứ, lễ, thời tiết<br/>10 model, backtest theo thời gian, MLflow"]
    V --> O["Vòng lặp mỗi đêm<br/>dự báo, giám sát, train lại, gate, shadow"]
    P --> O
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

- Kiểm bằng cách replay năm 2019 từng đêm.

## 4. Đọc tài liệu (03–04/12)

- Phân tích dataset Zenodo, Malaysia, Ghana; đọc toàn văn 8 bài liên quan.
- Xác nhận dữ liệu Zenodo là của một bệnh viện ở Nam Ninh và bài báo gốc chia train/test ngẫu nhiên.

## 5. Đóng gói (04/12)

- Docker Compose: bộ lập lịch chạy vòng lặp mỗi đêm, API, dashboard, MLflow, Prometheus và Grafana. Đang chạy trên máy chủ.
- Đã viết cấu hình CI/CD, chưa chạy lần nào.

## 6. Định dạng sổ cấp phát và dữ liệu mô phỏng (02–05/12)

- Sổ cấp phát viết tay ghi ngày giờ, chế phẩm, số lượng. Viết định dạng file theo đúng các cột đó; nhóm máu và túi trả về là cột tùy chọn.
- Viết bộ sinh dữ liệu giả cùng định dạng để kiểm tra phần đọc file. Ngày 06/12 đã chạy cả pipeline trên dữ liệu giả này rồi bỏ kết quả: các chế phẩm trong đó chỉ là chuỗi Zenodo chia theo tỷ lệ cố định, không mang thông tin gì mới.

## 7. Đổi thước đo, chạy trên dữ liệu Zenodo (06/12)

- Bỏ công thức chi phí của bài báo (con số do tác giả đặt). Đổi sang WAPE, pinball loss (tính bằng túi) và tỷ lệ ngày đủ máu.
- Chạy backtest trên ba chuỗi có sẵn trong file: tổng, cấp cứu, thường; thêm thời tiết của ngày hôm trước làm feature. Cấu hình: `configs/public/zenodo_daily.yaml`, kết quả: `reports/public-zenodo-daily/`.

**Backtest dự báo 1 ngày, năm 2019 (WAPE)**

| Model | Tổng | Thường | Cấp cứu |
|---|---|---|---|
| Hôm qua | 20,5% | 20,4% | 123% |
| Trung bình 7 ngày | 19,3% | 19,3% | 105% |
| ETS | 18,0% | 18,0% | 102% |
| Gradient boosting | 18,2% | 18,5% | 120% |

- Tổng nhu cầu khoảng 70 túi/ngày, gần như toàn bộ là nhu cầu thường.
- Cấp cứu trung bình 0,9 túi/ngày, 56% số ngày bằng 0: không model nào dự báo được theo ngày.
- Với tổng: ETS tốt nhất, gradient boosting ngang ETS, hơn trung bình 7 ngày 1,1–1,3 điểm.
- Khoảng dự báo 80% của gradient boosting chứa số thật ở 69% số ngày. Phân vị 0,9 chứa số thật ở 81% số ngày.

**Replay vận hành năm 2019, tổng nhu cầu, lượng đặt = phân vị 0,9** (`reports/ops-public-zenodo/normal/`)

| | Tự vận hành | Giữ model đầu năm |
|---|---|---|
| Pinball (túi/ngày) | 4,05 | 4,05 |
| Tỷ lệ ngày đủ máu | 0,90 | 0,90 |

- 6 lần train model mới: 4 theo lịch 90 ngày, 2 do sai số tăng. 3 model trượt quality gate; 2 qua gate nhưng kém hơn trong shadow nên bị loại; model qua gate ngày 20/12 chưa hết shadow khi hết năm. Không lần nào thay model.
- 16 cảnh báo (10 nghiêm trọng): 11 về drift (PSI), 2 sai số cao (02/02 trước Tết, 05/12), 3 tỷ lệ đủ máu thấp (tháng 12).
- Trên năm 2019, train lại không cải thiện gì so với giữ model đầu năm.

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
