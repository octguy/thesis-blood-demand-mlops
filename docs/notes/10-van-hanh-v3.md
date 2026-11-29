# Vận hành hệ thống — phiên bản 3

> Phần **"Ops"** của MLOps: model registry, dự báo mỗi đêm, giám sát, cảnh báo, tự train lại có kiểm soát, API (bước B6–B9 trong [tài liệu 04](04-quy-trinh-mlops-chi-tiet.md)).
> Viết để đưa vào báo cáo khóa luận (chương triển khai / vận hành). Ngày 29/11/2026.
> Code: [`src/bloodcast/ops/`](../../src/bloodcast/ops/), [`src/bloodcast/api.py`](../../src/bloodcast/api.py) · Cấu hình: [`configs/ops_zenodo.yaml`](../../configs/ops_zenodo.yaml) · Kết quả: [`reports/ops-zenodo/`](../../reports/ops-zenodo/)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–09 không nhắc lại.

### Triển khai (deployment)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Endpoint | | Một địa chỉ trong API trả về một loại thông tin, ví dụ `/forecasts/latest` |
| Flow | | Một chuỗi bước được bộ lập lịch (như Prefect) chạy tự động theo lịch |
| Kho vận hành | Operational store | Cơ sở dữ liệu nơi hệ thống ghi dự báo, số thực tế, kết quả giám sát mỗi ngày (ở đây là SQLite) |
| Logic | | Cách xử lý, quy tắc tính toán bên trong chương trình |
| Promote / Reject | | Đưa model mới lên thay model đang dùng / loại model mới, giữ model cũ |
| Replay / mô phỏng vận hành | | Cho hệ thống "sống lại" từng ngày trên dữ liệu lịch sử, làm đúng những việc nó sẽ làm khi chạy thật |
| Serialization | | Cách lưu một model đang nằm trong bộ nhớ thành file để lần sau load lại |

### Giám sát và train lại
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Alert fatigue | | "Báo động giả quá nhiều": cảnh báo bật liên tục đến mức người vận hành bỏ qua, kể cả cảnh báo thật |
| Detection delay | | Độ trễ phát hiện: từ lúc dữ liệu thay đổi đến lúc hệ thống nhận ra và phản ứng |
| Sự cố | Incident | Một lần chỉ số vượt ngưỡng, tính từ lúc vượt đến lúc trở lại bình thường. Mỗi sự cố chỉ báo một lần |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| cloudpickle / skops | Hai định dạng lưu model Python; skops an toàn hơn nhưng chưa nhận loại model đang dùng |
| uvicorn | Chương trình chạy ứng dụng FastAPI thành một web server |

---

## 1. Mục tiêu

Phiên bản 1–2 trả lời câu hỏi *"model nào dự báo tốt?"*. Phiên bản 3 trả lời *"hệ thống **vận hành** thế nào mỗi ngày, và khi dữ liệu thay đổi thì sao?"*:

| Bước MLOps | Thành phần v3 |
|---|---|
| B6. Model registry | Mỗi lần train tạo một phiên bản trên MLflow Model Registry; alias `champion` (đang dùng) và `challenger` (đang thử) |
| B7. Triển khai | Dự báo **mỗi đêm** (batch), ghi vào kho vận hành; **shadow deployment** cho model mới; API chỉ đọc |
| B8. Monitoring | Chi phí và tỷ lệ đủ hàng thật mỗi ngày, PSI nhu cầu mỗi tuần, quy tắc cảnh báo |
| B9. Train lại | Theo lịch 90 ngày **hoặc** khi hiệu suất thật xấu đi; qua **quality gate** và **shadow** mới được dùng |

Vì không có hệ thống bệnh viện thật để chạy, v3 được kiểm chứng bằng **mô phỏng vận hành (replay)** suốt năm 2019 trên dữ liệu Zenodo.

## 2. Vòng lặp mỗi ngày

```
Mỗi tối ngày T−1 (hệ thống chạy tự động):
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │ 1. Nhận số thực tế ngày T−1 ──► bảng actuals                                           │
 │ 2. Monitoring: lượng đặt của champion cho T−1 so với thực tế                           │
 │      → chi phí, đủ hàng hay không; trung bình 28 ngày; PSI nhu cầu (mỗi 7 ngày)        │
 │      → quy tắc cảnh báo ──► bảng alerts (mỗi sự cố báo 1 lần)                          │
 │ 3. Có challenger chạy shadow đủ 14 ngày?                                               │
 │      → so chi phí THẬT của challenger và champion trong 14 ngày đó                     │
 │      → rẻ hơn hoặc bằng: PROMOTE (chuyển alias champion) · đắt hơn: REJECT             │
 │ 4. Cần train lại? (đủ 90 ngày, hoặc cảnh báo CRITICAL về hiệu suất và đã ≥ 14 ngày)    │
 │      → ứng viên backtest 28 ngày gần nhất so với champion = QUALITY GATE               │
 │      → qua gate: train trên toàn bộ dữ liệu đến T−1, đăng ký làm challenger            │
 │ 5. Dự báo ngày T: champion (dùng thật) + challenger (shadow, chỉ ghi lại) ──► forecasts│
 └────────────────────────────────────────────────────────────────────────────────────────┘
        │ mọi sự kiện train / gate / promote / reject ──► bảng model_events + MLflow
        ▼
   API (FastAPI) chỉ đọc kho vận hành: /forecasts/latest, /monitoring, /alerts, /models/events
```

Không có thông tin tương lai nào được dùng: feature của ngày T chỉ chứa dữ liệu đến T−1 (đã có test), và model chỉ train trên dữ liệu trước ngày quyết định.

## 3. Chi tiết các thành phần

### 3.1 Kho vận hành (`ops/store.py`)
SQLite gồm 5 bảng: `forecasts` (dự báo theo vai trò champion / challenger và phiên bản model), `actuals`, `monitoring`, `alerts`, `model_events`. Trong dự án thật, chỉ cần thay bằng PostgreSQL của bệnh viện mà không đổi logic.

### 3.2 Model registry (`ops/registry.py`)
- Mỗi lần train: log model lên MLflow, kèm chữ ký input/output, khoảng thời gian dữ liệu train, lý do train. Model được đăng ký thành **phiên bản mới**.
- **Đổi model đang dùng = chuyển alias `champion`**, không sửa code. **Rollback** = chuyển alias về phiên bản cũ.
- Lưu bằng `cloudpickle` vì định dạng `skops` mặc định của MLflow 3 không nhận các kiểu bên trong model gradient boosting. Chỉ load model do chính hệ thống tạo ra.

### 3.3 Trước khi vận hành
Thử 6 mức phân vị trên năm validation 2018 → chọn **0,80** (giống v2). Đồng thời ghi lại hai mức tham chiếu cho cảnh báo: **chi phí 4.115/ngày** và **tỷ lệ đủ hàng 0,70**. Sau đó train champion đầu tiên trên dữ liệu đến hết 2018.

### 3.4 Monitoring và cảnh báo (`ops/monitor.py`)

| Quy tắc | Đo gì | Ngưỡng | Kích hoạt train lại? |
|---|---|---|---|
| `cost_too_high` | Chi phí trung bình 28 ngày | > 1,5 × 4.115 = 6.172 | **Có** |
| `coverage_too_low` | Tỷ lệ ngày đủ hàng 28 ngày | < 0,70 − 0,15 = 0,55 | **Có** |
| `demand_drift` | PSI nhu cầu: 56 ngày gần nhất so với 365 ngày cuối lúc train | > 0,10 WARNING; > 0,25 CRITICAL | Không, chỉ cảnh báo |

### 3.5 Train lại có kiểm soát
1. **Khi nào:** đủ 90 ngày, hoặc có cảnh báo CRITICAL về hiệu suất và đã cách lần train trước ít nhất 14 ngày.
2. **Quality gate:** backtest ứng viên trên 28 ngày gần nhất (train lại mỗi 7 ngày, chỉ dùng dữ liệu trước mỗi ngày dự báo), so với champion trên cùng các ngày. Ứng viên đắt hơn quá 5% thì loại.
3. **Shadow 14 ngày:** ứng viên qua gate chạy song song, chỉ ghi lại lượng đặt, không ai dùng.
4. **Quyết định:** chi phí thật của challenger trong 14 ngày ≤ của champion thì **promote**, ngược lại **reject**.

### 3.6 API (`api.py`)
FastAPI, **chỉ đọc**, không chạy model, nên trả kết quả ngay và mọi người thấy cùng một con số. Có tài liệu API tự sinh ở `/docs`. Chạy:
```bash
BLOODCAST_DB=data/ops/zenodo_normal.db .venv/bin/uvicorn bloodcast.api:app --reload
```

## 4. Kết quả mô phỏng năm 2019

Hai kịch bản:
- **`normal`**: dữ liệu thật.
- **`demand_shift`**: từ 01/07/2019 nhu cầu tăng 40%. **Đây là giả lập**, dùng để kiểm tra hệ thống phản ứng khi dữ liệu thay đổi.

> Số liệu tự sinh: [`reports/ops-zenodo/normal/summary.json`](../../reports/ops-zenodo/normal/summary.json), [`reports/ops-zenodo/demand_shift/summary.json`](../../reports/ops-zenodo/demand_shift/summary.json) (commit code `9c14b38`).

| | Bình thường | Nhu cầu tăng 40% |
|---|---|---|
| Chi phí/ngày — **hệ thống tự vận hành** | 4.791 | **6.168** |
| Chi phí/ngày — giữ nguyên model đầu tiên, không bao giờ train lại | 4.789 | 7.516 |
| → Lợi ích của việc tự train lại | ~0% | **−18%** cả năm; **−26%** nửa cuối năm (7.544 so với 10.202) |
| Tỷ lệ ngày đủ hàng (tự vận hành / giữ nguyên) | 0,80 / 0,80 | 0,68 / 0,58 |
| Sự cố CRITICAL / WARNING | 9 / 6 | 13 / 4 |
| Quality gate: qua / trượt | 4 / 1 | 5 / 3 |
| Shadow: promote / reject | **0** / 4 | **3** / 2 |

![Mô phỏng vận hành, kịch bản nhu cầu tăng 40%](../figures/ops_demand_shift_2019.png)

**Diễn biến kịch bản nhu cầu tăng 40%** (từ [`model_events.csv`](../../reports/ops-zenodo/demand_shift/model_events.csv), [`alerts.csv`](../../reports/ops-zenodo/demand_shift/alerts.csv)):

| Ngày | Sự kiện |
|---|---|
| 01/07 | Nhu cầu bắt đầu tăng 40% (giả lập) |
| 22/07 | PSI nhu cầu 0,42 → cảnh báo drift CRITICAL (sau 3 tuần) |
| 23/07 | Tỷ lệ đủ hàng 28 ngày tụt còn 0,54 → CRITICAL → kích hoạt train lại |
| 24/07 | Ứng viên **trượt** quality gate: mới chỉ có 3 tuần dữ liệu mới, chưa đủ để học |
| 16/08 | Chi phí vượt ngưỡng → train lại, ứng viên **qua** gate → chạy shadow |
| 30/08 | Shadow: challenger 5.089/ngày, champion 7.943/ngày → **promote**, model mới thay model cũ |
| 28/10, 15/12 | Thêm 2 lần promote khi nhu cầu tiếp tục cao |

## 5. Phát hiện và bài học (nên đưa vào báo cáo)

1. **Báo động giả quá nhiều ở lần chạy đầu (alert fatigue).** Lần đầu, PSI tính trên 28 ngày và cảnh báo lặp lại mỗi ngày: năm bình thường sinh ra **104 cảnh báo CRITICAL**, và hệ thống train lại gần như mỗi 2 tuần. Sửa 3 điểm:
   - PSI tính trên 56 ngày, 5 thùng (28 ngày quá ít mẫu nên PSI rất nhiễu)
   - mỗi sự cố chỉ báo một lần
   - **chỉ hiệu suất thật mới kích hoạt train lại**, drift chỉ cảnh báo

   Sau khi sửa còn 9. Đúng như sách Chip Huyen (Ch.8): khi có nhãn thật nhanh (ở đây là hôm sau), nên giám sát hiệu suất thật thay vì chỉ dựa vào drift của dữ liệu.
2. **Trong năm bình thường, hệ thống không thay model** (cả 4 challenger bị reject ở shadow) và chi phí gần như bằng việc giữ nguyên model. Đây là hành vi đúng: **không thay model khi không có lợi**. Quality gate và shadow chính là cơ chế bảo vệ này.
3. **Khi dữ liệu thay đổi, tự train lại có giá trị rõ rệt:** chi phí nửa cuối năm thấp hơn 26% so với giữ model cũ.
4. **Độ trễ phản ứng khoảng 2 tháng** (thay đổi 01/07 → model mới dùng thật 30/08): khoảng 3 tuần để phát hiện, rồi chờ đủ dữ liệu mới để ứng viên qua gate, cộng 14 ngày shadow. Muốn nhanh hơn thì phải đánh đổi an toàn (shadow ngắn hơn, gate lỏng hơn). Đây là quyết định của người vận hành.
5. **Quality gate (backtest 28 ngày) và shadow có lúc kết luận ngược nhau**, ví dụ ngày 04/05: gate cho ứng viên rẻ hơn, nhưng shadow 14 ngày sau lại đắt hơn. 28 ngày là mẫu nhỏ, nên cần cả hai lớp kiểm tra.

## 6. Kiểm tra tính đúng

- **18 test tự động** đạt. 4 test mới: PSI (ổn định gần 0, dịch chuyển > 0,25), quy tắc cảnh báo, kho vận hành, API (đọc đúng dữ liệu, báo lỗi 503 khi chưa có kho).
- Chạy lại 2 kịch bản sau khi commit code cho **kết quả giống hệt** lần trước (tái lập được).
- Mỗi lần mô phỏng ghi lên MLflow (experiment `ops-zenodo-<kịch bản>`): các run train, phiên bản model trong registry, tóm tắt kết quả.

## 7. Hạn chế và việc tiếp theo

| Hạn chế | Hướng xử lý (v4) |
|---|---|
| Vòng lặp chạy bằng một chương trình mô phỏng, chưa có bộ lập lịch thật | Đóng gói các bước thành flow **Prefect**, lập lịch mỗi đêm |
| Chưa đóng gói để chạy trên máy khác | **Docker Compose**: MLflow, API, dashboard, scheduler |
| Chưa có giao diện cho ngân hàng máu | **Dashboard Streamlit** đọc API: dự báo ngày mai, lượng đặt, cảnh báo, lịch sử model |
| Ngưỡng cảnh báo cố định, chọn theo kinh nghiệm | Chọn ngưỡng dựa trên phân phối chi phí năm validation |
| Kịch bản drift là giả lập | Khi có dữ liệu bệnh viện, kiểm tra lại với các thay đổi thật (Tết, mùa sốt xuất huyết) |
| Chưa có CI | **GitHub Actions** chạy test mỗi lần push |
