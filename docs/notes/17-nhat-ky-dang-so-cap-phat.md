# Hệ thống trên nhật ký dạng sổ cấp phát, sẵn sàng chuyển sang sổ thật

> Đưa cả hệ thống (pipeline, vòng lặp vận hành, API, dashboard, Docker) sang chạy trên **nhật ký cấp phát từng lần** có đúng hình dạng sổ viết tay của bệnh viện, thay vì bảng tổng theo ngày của Zenodo. Mặc định dùng dữ liệu công khai; khi sổ thật được chép ra file thì chỉ cần đổi cấu hình và train lại.
> Viết ngày 06/12/2026. Chỉ dùng dữ liệu công khai (Zenodo) và dữ liệu giả. **Không có số liệu nào của bệnh viện.**
> Code: [`synthetic_hospital.py`](../../src/bloodcast/synthetic_hospital.py) (nhật ký mô phỏng), [`hospital.py`](../../src/bloodcast/hospital.py) (contract 0.3), [`ops/scoring.py`](../../src/bloodcast/ops/scoring.py) (cách chấm), [`profiles.py`](../../src/bloodcast/profiles.py) (kiểm tra chuyển đổi) · Cấu hình: [`configs/public/`](../../configs/public/), [`configs/templates/`](../../configs/templates/) · Test: `tests/test_simulated_log.py`, `tests/test_contract_v03.py`, `tests/test_daily.py`, `tests/test_profiles.py`

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–16 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Neo (dữ liệu mô phỏng) | Anchor | Lấy một phần số liệu thật làm gốc rồi mới sinh phần giả quanh nó. Ở đây: tổng mỗi ngày là thật, cách chia ra từng dòng là giả |
| Phân phối đa thức | Multinomial distribution | Cách chia ngẫu nhiên một tổng (ví dụ 70 túi) thành nhiều nhóm theo tỷ lệ cho trước, để tổng các nhóm luôn đúng bằng tổng ban đầu |
| Profile | | Một bộ cấu hình đầy đủ cho một nguồn dữ liệu (nguồn, chuỗi, model, nơi ghi kết quả). Profile công khai và profile thật phải giống nhau trừ phần dữ liệu |
| Provenance | | "Giấy khai sinh" của một file dữ liệu: ai sinh ra, từ nguồn nào, bằng tham số gì, kèm mã sha256 để biết file có bị sửa không |
| RBC_ALL / FFP_ALL / PLT_APH_ALL | | Tên chuỗi số túi mỗi ngày của một chế phẩm, gộp mọi nhóm máu (`_ALL`): hồng cầu, huyết tương tươi đông lạnh, tiểu cầu gạn tách |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Interval score | Winkler score | Điểm cho một khoảng dự báo: độ rộng cộng tiền phạt khi thực tế rơi ra ngoài. Nhỏ hơn là tốt hơn; khoảng quá hẹp hay quá rộng đều bị điểm xấu |
| Scorer | | Phần code chấm điểm một lượng đặt hàng (ở đây: pinball loss hoặc công thức chi phí của bài báo). Mọi bước so sánh model trong vòng lặp dùng chung một scorer |
| WAPE | Weighted Absolute Percentage Error | Tổng sai số tuyệt đối chia tổng nhu cầu: "dự báo sai bao nhiêu % số túi". Ví dụ WAPE 0,21 = sai khoảng 21 túi trên mỗi 100 túi |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| pyfunc | Python function model | Cách MLflow đóng gói một model bất kỳ thành dạng chung có hàm `predict`, để registry lưu và nạp lại được mà không cần biết model thuộc thư viện nào |

---

## 0. Đọc nhanh

1. **Vì sao đổi.** Hệ thống v2–v4 chấm điểm bằng công thức chi phí của bài báo Zenodo (thiếu 500, dư 200 mỗi túi). Các con số này do tác giả bài báo đặt, không phải chi phí của bệnh viện mình, nên "chi phí giảm 18%" không nói được gì về bệnh viện thật. Thêm nữa, nguồn dữ liệu đầy đủ duy nhất mà bệnh viện có thể có là **sổ cấp phát viết tay** (mỗi dòng một lần xuất máu), không phải bảng tổng theo ngày.
2. **Ba tầng.** Nhật ký từng lần (tầng 1) → số túi mỗi ngày theo chế phẩm (tầng 2) → pipeline, vận hành, API, dashboard (tầng 3). Tầng 3 chỉ nhìn thấy tầng 2, nên đổi nguồn ở tầng 1 không phải sửa code tầng 3.
3. **Dữ liệu công khai mặc định:** nhật ký mô phỏng có hình dạng sổ (ngày giờ, chế phẩm, số lượng; không nhóm máu, không túi trả về). **Tổng số túi mỗi ngày là thật** (nhu cầu tiểu cầu Zenodo 2016–2019, khớp 100% cả 1.461 ngày); cách chia ra chế phẩm, giờ và cỡ mỗi lần là **giả**.
4. **Chấm bằng thước đo thật:** WAPE (sai bao nhiêu % số túi), khoảng dự báo 80% và tỷ lệ phủ, pinball loss tính bằng túi. Không cần giả định chi phí thiếu / dư. Công thức chi phí cũ vẫn chạy được cho cấu hình Zenodo cũ.
5. **Chuyển sang sổ thật** = chép sổ ra CSV theo contract 0.3 → sao chép mẫu cấu hình thành `configs/hospital_*.yaml` → `python -m bloodcast.profiles check` → chạy lại (train từ đầu). Đã chạy thử toàn bộ đường đi này trên dữ liệu giả: chạy được, và mọi kết quả chỉ nằm trong `data/private_reports/`.
6. **Việc còn thiếu duy nhất:** bước chép sổ (OCR hay gõ tay) ra file. Chưa làm cho đến khi có ảnh chụp trang đầu sổ thật và bệnh viện cho phép chụp.

---

## 1. Bối cảnh và quyết định

| Câu hỏi | Quyết định (05/12/2026) |
|---|---|
| Dữ liệu nào bệnh viện có thể đưa? | Chỉ **sổ cấp phát viết tay** có đủ dữ liệu vận hành nhiều năm. Báo cáo tổng hợp theo tháng thì ngắn và không được bổ sung thêm, giá trị thấp, nên **không** xây hệ thống dựa trên nó |
| Thiết kế cho trường hợp nào? | Trường hợp **"không có gì thêm"**: khóa luận phải đứng vững chỉ với dữ liệu công khai. Sẵn sàng cho sổ thật chỉ là một định dạng và một công tắc |
| Cột của sổ thật đặt ở đâu? | Chỉ trong `configs/hospital*.yaml` (git bỏ qua). Code và tài liệu không chứa gì về file thật |
| Phạm vi | Dữ liệu + pipeline + vòng lặp vận hành, thay chi phí của bài báo bằng thước đo thật |

---

## 2. Kiến trúc ba tầng

```
Tầng 1  Nhật ký từng lần (contract 0.3, tài liệu 11 §2.5)
        ├─ công khai (mặc định): nhật ký mô phỏng, tổng mỗi ngày = nhu cầu thật của Zenodo
        └─ sau này: sổ cấp phát chép ra CSV (cùng contract)
              │  read_log → daily_counts → to_demand   (hospital.py, không đổi)
Tầng 2  Số túi mỗi ngày (date, series, y); series = <CHẾ PHẨM>_ALL
        (thêm <CHẾ PHẨM>_<ABO>_<RH> chỉ khi sổ có nhóm máu)
              │
Tầng 3  pipeline (backtest) · vòng lặp mỗi đêm · API · dashboard · Prometheus/Grafana · Docker
```

Loader cũ (`zenodo_platelet`, `malaysia_donations`) giữ nguyên, nên các báo cáo v2/v3 đã commit vẫn chạy lại ra đúng số cũ (mục 7).

---

## 3. Nhật ký mô phỏng (tầng 1, công khai)

**Cách sinh** (`python -m bloodcast.synthetic_hospital --anchor-zenodo ... --profile book`):
1. Lấy tổng nhu cầu tiểu cầu **thật** mỗi ngày của Zenodo (khoảng 70 túi/ngày, 2016–2019).
2. Chia tổng đó cho các chế phẩm theo một tỷ lệ **tự đặt** (phân phối đa thức), rồi tách mỗi chế phẩm thành các lần yêu cầu 1–3 túi, giờ ngẫu nhiên trong ngày nghiệp vụ.
3. Ghi kèm **giấy provenance** `<file>.provenance.json`: ai sinh, neo vào dữ liệu nào, seed, sha256 của file, ngày nào là ngày điền thêm (01/03/2019 bị thiếu trong Zenodo, được điền và **không chấm điểm**).

**Cái gì thật, cái gì giả:**

| | Thật | Giả (tự đặt) |
|---|---|---|
| Tổng số túi mỗi ngày | ✔ nhu cầu Zenodo, khớp 100% 1.461 ngày | |
| Biến động theo mùa, Tết, thứ trong tuần | ✔ (đi theo tổng) | |
| Tỷ lệ giữa các chế phẩm, cỡ mỗi lần, giờ cấp phát | | ✔ |
| Nhóm máu, túi trả về | | không có (giống sổ thật) |

**Rào chắn quyền riêng tư:** nguồn `simulated_log` là nguồn công khai (kết quả được ghi vào `reports/`), nhưng **từ chối** mọi file không có giấy provenance khớp sha256. Một file sổ thật không có giấy này, nên không thể vô tình đi đường công khai; nó chỉ đọc được qua nguồn `hospital_log` (kết quả bắt buộc vào `data/private_reports/`).

**Lỗi chép sổ cài sẵn** (`--noise blank=15,dup=10`), để thử phần kiểm tra dữ liệu với đúng loại lỗi mà chép sổ viết tay hay gặp:

| Loại | Hệ thống xử lý thế nào |
|---|---|
| `blank`: ô số lượng trống | Ngày đó = "không biết số" (không phải 0), được điền và không chấm điểm; tính vào giới hạn `max_missing_days` |
| `dup`: chép một dòng hai lần | **Không phát hiện chắc chắn được** (hai túi cùng phút là chuyện có thật); chỉ thấy số "dòng giống hệt nhau" tăng trong báo cáo |
| `outside`: gõ sai năm | Dừng với lỗi contract (ngày nằm ngoài khoảng đã khai báo) |
| `product`: đọc nhầm mã chế phẩm (O→0, B→8...) | Dừng với lỗi contract (mã không có trong danh mục) |

Kết quả profile có lỗi ([`reports/public-log-daily-noisy/metrics.md`](../../reports/public-log-daily-noisy/metrics.md)): 15 ô trống thành 14 ngày-chuỗi "không biết" (một ô rơi vào chế phẩm không dự báo), cảnh báo `unknown_values` bật, pipeline vẫn chạy; số dòng giống hệt tăng từ 112 lên 122.

---

## 4. Pipeline trên dữ liệu dạng sổ

Profile [`configs/public/log_daily.yaml`](../../configs/public/log_daily.yaml): 3 chuỗi `RBC_ALL`, `FFP_ALL`, `PLT_APH_ALL`; train 2016–2018, test 2019, train lại mỗi 30 ngày. Thêm hai loại metric:
- **WAPE** = tổng |sai số| / tổng nhu cầu: "dự báo sai bao nhiêu % số túi". Dễ giải thích với ngân hàng máu hơn MAE.
- **Khoảng dự báo 80%** = [phân vị 0,1; phân vị 0,9]. Báo coverage (tỷ lệ ngày thực tế nằm trong khoảng, mong muốn ≈ 0,8), độ rộng (túi) và interval score.

> Số liệu tự sinh: [`reports/public-log-daily/metrics.md`](../../reports/public-log-daily/metrics.md). Lưu ý: ba chuỗi đều là **cùng một tổng Zenodo chia theo tỷ lệ cố định**, nên kết quả nói về động lực của nhu cầu tiểu cầu Zenodo, không phải về hồng cầu hay huyết tương thật.

**Dự báo điểm, chuỗi `RBC_ALL` (năm 2019, 364 ngày):**

| Model | MAE (túi) | MASE | WAPE |
|---|---|---|---|
| Naive | 12,1 | 1,04 | 0,239 |
| Seasonal naive | 14,8 | 1,27 | 0,291 |
| Trung bình 7 ngày | 11,2 | 0,96 | 0,221 |
| ETS | 10,6 | 0,91 | **0,208** |
| Gradient boosting | 10,6 | 0,91 | **0,208** |

**Khoảng dự báo 80%:**

| Chuỗi | Gradient boosting: coverage / độ rộng | Trung bình 7 ngày + phần dư: coverage / độ rộng |
|---|---|---|
| RBC_ALL | 0,66 / 23,8 túi | 0,75 / 30,0 túi |
| FFP_ALL | 0,73 / 12,2 túi | 0,81 / 14,9 túi |
| PLT_APH_ALL | 0,72 / 5,2 túi | 0,76 / 6,2 túi |

**Nhận xét:**
1. ETS và gradient boosting tốt nhất, sai khoảng **21% số túi** mỗi ngày; trung bình 7 ngày chỉ kém hơn chút (22%). Giống kết luận v1: baseline đơn giản rất khó bị vượt xa.
2. **Khoảng của gradient boosting quá hẹp** (phủ 66–73% thay vì 80%). Nguyên nhân thấy rõ ở từng đầu: phân vị 0,9 chỉ phủ 0,80 và phân vị 0,1 phủ 0,15 trên `RBC_ALL`. Đây là cùng hiện tượng "đặt hụt" đã thấy ở v2 (tài liệu 08): model phân vị tự tin hơn thực tế. Khoảng của trung bình 7 ngày + phần dư rộng hơn nhưng phủ gần đúng hơn. **Phải đo coverage thật, không tin con số danh nghĩa.**
3. Phân vị 0,9 của gradient boosting phủ 0,80–0,84 ở cả ba chuỗi, nên vòng lặp vận hành dùng nó làm lượng đặt "đủ dùng ở khoảng 8–9 trên 10 ngày".

---

## 5. Vòng lặp vận hành trên dữ liệu dạng sổ

### 5.1 Thay đổi
- **Chuỗi đặt hàng lấy từ cấu hình** (`target_series: RBC_ALL`), đọc qua cùng nguồn dữ liệu với pipeline.
- **Scorer** (`ops/scoring.py`): mọi chỗ cần so sánh trong vòng lặp (giám sát mỗi ngày, quality gate, shadow, mức tham chiếu) gọi chung một scorer. Đổi cách chấm = đổi một dòng `scorer:` trong cấu hình.
  - `pinball` (mặc định): pinball loss ở phân vị 0,9, đơn vị túi. Quy tắc cảnh báo `error_too_high`.
  - `liang_cost`: công thức chi phí của bài báo, chỉ cho cấu hình Zenodo cũ (`configs/ops_zenodo.yaml`), để kết quả v3 chạy lại vẫn y hệt.
- **Registry nhận mọi model dựa trên feature**: model được bọc thành MLflow pyfunc, nên baseline và model "trung bình + phần dư" cũng làm champion được, không riêng gradient boosting. Riêng ETS/ARIMA chưa làm champion được vì cần cả lịch sử chuỗi khi dự báo (registry chỉ đưa vào bảng feature).
- **Tên chỉ số chung:** cột `score` / `rolling_score` trong kho vận hành; `bloodcast_rolling_score`, `bloodcast_reference_score`, `bloodcast_target_coverage` trên `/metrics`; dashboard và Grafana tự lấy nhãn (tên chuỗi, cách chấm, đơn vị) từ trạng thái. Quy tắc Prometheus `OrderCostTooHigh` đổi thành `ForecastScoreTooHigh`.
- **Docker Compose mặc định chạy cấu hình mới** (`configs/public/ops_log_daily.yaml`); bootstrap tự sinh nhật ký mô phỏng nếu chưa có. Chạy lại bản Zenodo cũ: đặt `OPS_CONFIG` và `BLOODCAST_DB` trong `.env` (xem `.env.example`).

### 5.2 Kết quả replay năm 2019

> Số liệu tự sinh: [`reports/ops-public-log/normal/summary.json`](../../reports/ops-public-log/normal/summary.json), [`reports/ops-public-log/demand_shift/summary.json`](../../reports/ops-public-log/demand_shift/summary.json) (commit code `207d128`). Chuỗi `RBC_ALL`, lượng đặt = phân vị 0,9 của gradient boosting, champion đầu tiên train trên 2016–2018. Mức tham chiếu đo trên năm 2018: pinball 2,57 túi/ngày, tỷ lệ đủ hàng 0,78.

| | Bình thường | Nhu cầu tăng 40% (giả lập từ 01/07) |
|---|---|---|
| Pinball/ngày: hệ thống tự vận hành | 2,67 | **3,81** |
| Pinball/ngày: giữ nguyên model đầu, không train lại | 2,66 | 5,74 |
| Lợi ích của tự train lại | ~0% | **−34%** cả năm; **−43%** nửa cuối năm (5,03 so với 8,85) |
| Tỷ lệ ngày đủ hàng (tự vận hành / giữ nguyên) | 0,93 / 0,93 | 0,82 / 0,72 |
| Cảnh báo CRITICAL / WARNING | 9 / 8 | 12 / 4 |
| Quality gate: qua / trượt | 1 / 4 | 2 / 4 |
| Shadow: promote / reject | 1 / 0 | 2 / 0 |

**Diễn biến kịch bản nhu cầu tăng 40%** (từ [`model_events.csv`](../../reports/ops-public-log/demand_shift/model_events.csv), [`alerts.csv`](../../reports/ops-public-log/demand_shift/alerts.csv)):

| Ngày | Sự kiện |
|---|---|
| 01/07 | Nhu cầu bắt đầu tăng 40% (giả lập) |
| 22/07 | PSI nhu cầu 0,39 → cảnh báo drift CRITICAL (chỉ cảnh báo, không tự train lại) |
| 30/07 | Pinball 28 ngày vượt 1,5× tham chiếu, tỷ lệ đủ hàng tụt còn 0,61 → CRITICAL → kích hoạt train lại |
| 31/07 | Ứng viên **qua** quality gate (pinball 3,84 so với champion 3,96) → chạy shadow |
| 14/08 | Shadow: challenger 4,11, champion 5,58 → **promote** |
| 13/10 → 27/10 | Pinball lại vượt ngưỡng → ứng viên thứ hai qua gate, shadow, promote |

**Nhận xét:**
1. **Khi nhu cầu thay đổi, tự train lại có giá trị rõ:** sai số nửa cuối năm thấp hơn 43% so với giữ model cũ, và tỷ lệ đủ hàng giữ được 0,82 thay vì 0,72. Model mới được dùng thật sau **6 tuần** (01/07 → 14/08), nhanh hơn bản v3 (khoảng 2 tháng), vì lần này ứng viên đầu tiên đã qua gate.
2. **Năm bình thường hệ thống gần như không thay model:** 4/5 ứng viên trượt gate; lần promote duy nhất là 20/12, khi nhu cầu cuối năm tăng. Sai số gần bằng việc giữ nguyên model. Đúng hành vi mong muốn.
3. **Phát hiện: pinball ở phân vị 0,9 "dễ dãi" với đặt dư.** Năm bình thường, champion đặt nhiều hơn hẳn nhu cầu (tháng 6: đặt trung bình 66 túi, dùng 46 túi), nên đủ hàng 93% số ngày (mục tiêu 90%). Pinball chỉ phạt 0,1 cho mỗi túi dư nhưng 0,9 cho mỗi túi thiếu, nên ứng viên mới bám sát nhu cầu hơn lại không thắng được ở gate. Cùng model trong backtest (train lại đều đặn mỗi 30 ngày) đủ hàng 80%. Với máu (hồng cầu hạn dùng 35–42 ngày), đặt dư không phải là mất ngay, nên đây có thể chấp nhận được, nhưng cần nói rõ: **cách chấm quyết định model nào được giữ.** Nếu bệnh viện quan tâm đến lượng tồn, nên thêm điều kiện về độ dư (ví dụ dư trung bình không quá N túi) vào gate.
4. **Cảnh báo drift nhiều trong năm bình thường** (7 lần CRITICAL): nhu cầu 2019 thấp hơn mức của 2018. Vì drift chỉ cảnh báo, không kích hoạt train lại (bài học từ v3), các cảnh báo này không làm hệ thống thay model vô ích.

---

## 6. Chuyển sang sổ thật

### 6.1 Các bước (khi sổ đã được chép ra CSV)
1. Đặt file vào `data/raw/` (git bỏ qua). File phải đúng contract 0.3 (tài liệu 11 §2.5): tối thiểu `event_time`, `product`, `quantity`; dấu ditto đã thay bằng giá trị thật; ô không đọc được để trống (không điền 0).
2. `cp configs/templates/real_log.example.yaml configs/hospital_log.yaml` và `cp configs/templates/real_ops.example.yaml configs/hospital_ops.yaml`; sửa các chỗ đánh dấu ĐIỀN (đường dẫn, khoảng thời gian, chế phẩm có trong sổ, lịch lễ Việt Nam).
3. Kiểm tra:
   ```bash
   .venv/bin/python -m bloodcast.profiles check configs/public/log_daily.yaml configs/hospital_log.yaml
   .venv/bin/python -m bloodcast.profiles check configs/public/ops_log_daily.yaml configs/hospital_ops.yaml
   ```
4. Chạy pipeline và vòng lặp với cấu hình mới. Model được **train lại từ đầu** trên dữ liệu thật; không mang model công khai sang.

### 6.2 `profiles check` kiểm tra gì
- **Cùng một hệ thống:** ngoài các khối được phép khác (nguồn dữ liệu, khoảng thời gian, chuỗi, lịch lễ, nơi ghi kết quả), mọi thứ (model, feature, khoảng dự báo, cách chấm, phân vị, quy tắc giám sát, train lại) phải **giống hệt** profile công khai. Nhờ vậy kết quả trên sổ thật so được trực tiếp với kết quả công khai.
- **Riêng tư:** tên file `hospital*`, nguồn không công khai, báo cáo + kho vận hành + MLflow đều trong `data/private_reports/`.
- Chỉ đọc hai file cấu hình, không đọc dữ liệu. File dữ liệu hay lịch lễ chưa có thì chỉ báo "chú ý".

### 6.3 Chạy thử chuyển đổi (dữ liệu giả)
Sinh một nhật ký giả dạng sổ có lỗi chép (`--profile book --noise blank=15,dup=10`, số liệu tự đặt, không neo vào gì) trong `data/private_reports/tmp/`, rồi chạy **đúng đường đi của dữ liệu thật**: cấu hình chép từ mẫu, nguồn `hospital_log`, pipeline rồi replay vận hành một năm.

| Kiểm tra | Kết quả |
|---|---|
| `profiles check` cả hai cặp cấu hình | Đạt |
| Pipeline (đủ 10 model, 3 chuỗi) | Chạy hết; ngày có ô trống được điền và không chấm điểm |
| Replay vận hành một năm (bootstrap, giám sát, gate, shadow, promote) | Chạy hết |
| Nơi ghi kết quả | Chỉ trong `data/private_reports/` (báo cáo, kho vận hành, MLflow); `git status` không có file mới |

---

## 7. Kiểm tra tính đúng

- **104 test tự động** đều đạt, lint sạch. Test mới: tổng mỗi ngày của nhật ký mô phỏng khớp nguồn, giấy provenance bắt buộc và phát hiện file bị sửa (`test_simulated_log.py`, 6 test); contract 0.3: cột tùy chọn, dấu ditto, file 0.2 vẫn đọc được, từng loại lỗi chép sổ bị bắt đúng chỗ (`test_contract_v03.py`, 14 test); WAPE và khoảng dự báo; vòng lặp trên nhật ký dạng sổ với pinball **chạy từng đêm cho kết quả giống chạy liền một mạch** (`test_daily.py`); mẫu cấu hình thay vào được và `profiles check` bắt đúng lỗi (`test_profiles.py`).
- **Kết quả cũ không đổi** (chạy lại tại commit `207d128`):
  - Pipeline v2 (`configs/zenodo_v2.yaml`): cả 21 dòng metric đã commit **trùng khớp**. Khác biệt duy nhất: thêm cột `wape`, thêm 6 dòng ETS/SARIMA (đã có từ 01/12 nhưng chưa đưa vào báo cáo), và kiểm tra `no_missing_values` đổi tên thành `unknown_values`.
  - Vận hành v3 (`configs/ops_zenodo.yaml`, kịch bản bình thường, `scorer` mặc định `liang_cost`): mọi con số trong `summary.json`, ngày và ngưỡng của mọi cảnh báo, và toàn bộ lịch sử model **trùng khớp**. Chỉ đổi chữ trong mô tả cảnh báo và tên cột (`cost` → `score`).
  - Báo cáo đã commit của v2, v3 giữ nguyên (không ghi đè), để tài liệu 08, 10 vẫn khớp với dấu vết commit cũ.
- **Nhật ký mô phỏng:** tổng ISSUE mỗi ngày bằng Zenodo cả 1.461 ngày; file bị sửa sau khi sinh (sha256 không khớp) thì nguồn `simulated_log` từ chối.
- **Chạy thử chuyển đổi** (mục 6.3): đạt.

---

## 8. Khóa luận khẳng định được gì (trường hợp "không có gì thêm")

1. **Một hệ thống MLOps hoàn chỉnh chạy trên động lực nhu cầu thật:** tổng số túi mỗi ngày là dữ liệu thật của một bệnh viện (Zenodo), đi qua đúng định dạng mà sổ của bệnh viện mình sẽ có.
2. **Đánh giá bằng thước đo có nghĩa với ngân hàng máu** (sai bao nhiêu % số túi, khoảng dự báo có phủ đúng không), không dựa trên chi phí giả định.
3. **Một công tắc đã được kiểm chứng:** đường đi của dữ liệu thật (định dạng, kiểm tra, quyền riêng tư, train lại) đã chạy hết trên dữ liệu giả có lỗi chép sổ, và có test tự động giữ cho nó luôn đúng.

Khóa luận **không** khẳng định được: độ chính xác trên dữ liệu của bệnh viện mình, hay sự khác nhau giữa các chế phẩm (vì tỷ lệ giữa chế phẩm là tự đặt).

---

## 9. Hạn chế và chỗ lệch so với kế hoạch

| Hạn chế / thay đổi | Ghi chú |
|---|---|
| Chỉ có **một** chuỗi thật làm gốc; tỷ lệ chế phẩm cố định nên ba chuỗi biến động cùng nhau | Kết quả theo chế phẩm chỉ minh họa cách hệ thống chạy, không nói gì về hồng cầu hay huyết tương thật |
| Không có nhóm máu, không có túi trả về | Giống sổ thật; contract 0.3 cho phép thiếu hai thứ này |
| **Chưa làm góc nhìn theo chu kỳ đặt hàng** (tài liệu 12) | Lùi lại: cộng các dự báo 1 ngày thành dự báo cả chu kỳ sẽ cho khoảng dự báo sai. Cần dự báo nhiều ngày tới thật sự |
| Vòng lặp chỉ lưu lượng đặt (phân vị 0,9), chưa lưu đường trung vị | Dashboard chưa vẽ được khoảng dự báo; thêm sau nếu cần |
| ETS chưa làm champion được | Cần lịch sử chuỗi khi dự báo; registry hiện chỉ đưa bảng feature |
| Chưa có lịch lễ Việt Nam (`configs/holidays_vn.yaml`) | Phải tạo trước khi chạy sổ thật; mẫu cấu hình đã trỏ tới file này |
| Bước chép sổ (OCR / gõ tay) chưa làm | Chờ ảnh trang đầu sổ thật và sự cho phép của bệnh viện |
