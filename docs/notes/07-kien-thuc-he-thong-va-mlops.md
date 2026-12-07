# Kiến thức cốt lõi: cách hệ thống ML + MLOps hoạt động và cách giải thích

> **Cập nhật:** 06/12/2026 · **Mục đích:** tài liệu tra cứu nhanh và ôn tập trước buổi báo cáo — giải thích đơn giản từng mảnh của hệ thống hiện hành (thay thế các ghi chú cũ v1/v2/v3 và bản nhật ký mô phỏng đã rút lại).
> **Đọc kèm:** [báo cáo tổng hợp PoC Zenodo](../meetings/2026-12-06-tong-hop-poc-zenodo.md) · [báo cáo tiến độ 06/12](../meetings/2026-12-06-bao-cao-tien-do-poc.md) · [hệ thống v4 (DevOps)](16-he-thong-v4-devops.md)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–06 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Dạng chuẩn | Canonical format | Một cấu trúc dữ liệu chung (`date`, `series`, `y`) mà mọi nguồn đều được đổi về |
| Imputation | | Điền giá trị cho ô bị thiếu theo một quy tắc |
| Loader | | Đoạn code đọc một nguồn dữ liệu cụ thể và đổi nó về dạng chuẩn |
| Profile | | Một bộ cấu hình đầy đủ cho một nguồn dữ liệu (nguồn, chuỗi, model, nơi ghi kết quả) |
| Provenance | | Giấy khai sinh của một file dữ liệu: ai sinh ra, từ nguồn nào, bằng tham số gì, kèm mã sha256 |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Chính sách đặt hàng | Ordering policy | Quy tắc quyết định mỗi ngày đặt bao nhiêu đơn vị |
| Critical ratio | | Phân vị tối ưu khi đặt hàng dễ hỏng theo chi phí thiếu / dư |
| Dự báo điểm / dự báo phân vị | Point / quantile forecast | Đoán một con số trung tâm / đoán mức mà nhu cầu thấp hơn với xác suất q |
| Gradient boosting | | Họ thuật toán ghép nhiều cây quyết định, cây sau học sửa lỗi của cây trước |
| HistGradientBoostingRegressor | | Bản gradient boosting của scikit-learn, cách làm giống LightGBM |
| Newsvendor | | Bài toán đặt bao nhiêu hàng dễ hỏng mỗi ngày khi thiếu và dư đều có chi phí |
| PoC | Proof-of-Concept | Bản chạy thử tối thiểu để chứng minh hệ thống hoạt động được và cho kết quả đáng tin trước khi làm đầy đủ |
| Quantile regression | | Cách train model để dự báo trực tiếp một phân vị thay vì giá trị trung bình |
| Tiểu cầu gạn tách / tiểu cầu pool | Apheresis / pooled platelets | Tiểu cầu lấy từ một người bằng máy gạn tách / tiểu cầu gộp từ nhiều túi máu toàn phần |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Bias | | Sai số trung bình có dấu: âm là dự báo thấp hơn thực tế, dương là cao hơn |
| Expanding window | | Cách backtest mà dữ liệu train mở rộng dần theo thời gian |
| Interval score | Winkler score | Điểm cho một khoảng dự báo: độ rộng cộng tiền phạt khi thực tế rơi ra ngoài, nhỏ hơn là tốt hơn |
| Phân tích độ nhạy | Sensitivity analysis | Thay đổi một thông số để xem kết quả thay đổi thế nào |
| Pinball loss | | Sai số dành cho dự báo phân vị: phạt lệch hai phía khác nhau, càng nhỏ càng tốt |
| Scorer | | Phần code chấm điểm dự báo (pinball loss hoặc công thức chi phí) dùng chung trong vòng lặp |
| WAPE | Weighted Absolute Percentage Error | Tổng sai số tuyệt đối chia tổng nhu cầu: dự báo sai bao nhiêu % tổng lượng máu |

### Triển khai (deployment)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Endpoint | | Một địa chỉ trong API trả về một loại thông tin, ví dụ `/forecasts/latest` |
| Flow | | Một chuỗi bước được bộ lập lịch (như Prefect) chạy tự động theo lịch |
| Kho vận hành | Operational store | Cơ sở dữ liệu nơi hệ thống ghi dự báo, số thực tế, kết quả giám sát mỗi đêm (ở đây là SQLite) |
| Logic | | Cách xử lý, quy tắc tính toán bên trong chương trình |
| Promote / Reject | | Đưa model mới lên thay model đang dùng / loại model mới, giữ model cũ |
| Serialization | | Cách lưu một model đang nằm trong bộ nhớ thành file để lần sau nạp lại |

### Giám sát và train lại
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Alert fatigue | | Báo động giả quá nhiều khiến người vận hành bỏ qua cả cảnh báo thật |
| Detection delay | | Độ trễ từ lúc dữ liệu thay đổi đến lúc hệ thống nhận ra và phản ứng |
| Sự cố | Incident | Một lần chỉ số vượt ngưỡng, tính từ lúc vượt đến lúc trở lại bình thường; mỗi sự cố chỉ báo một lần |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| CLI | Command-Line Interface | Chạy chương trình bằng một dòng lệnh trên terminal |
| Editable install | | Cài code của dự án thành thư viện (`pip install -e .`), sửa code là có hiệu lực ngay |
| ERROR / WARNING | | Hai mức kiểm tra: lỗi `ERROR` thì pipeline dừng, `WARNING` thì ghi lại để xem hoặc xử lý ngầm |
| Hash / sha256 | | Dấu vân tay của một file: file đổi dù 1 byte thì hash đổi |
| Nested run | | Run con nằm trong một run cha trên MLflow |
| Package | | Thư mục code Python có thể import và cài như một thư viện |
| pyfunc | Python function model | Cách MLflow bọc một model bất kỳ thành dạng chung có hàm `predict` |
| `pyproject.toml` | | File khai báo tên, phiên bản và thư viện cần cho package Python |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| cloudpickle / skops | Hai định dạng lưu model Python; ở đây dùng `cloudpickle` |
| tabulate | Thư viện Python in bảng ra dạng markdown |
| uvicorn | Chương trình chạy ứng dụng FastAPI thành một web server |

---

## 1. Bức tranh lớn: ML khác MLOps ở đâu và code nằm ở đâu?

- **ML** là công thức dự báo (*nhìn những ngày đã qua để đoán nhu cầu ngày mai*).
- **MLOps** là bộ máy chạy công thức đó **mỗi đêm**, tự phát hiện khi dự báo kém đi và **thay model một cách an toàn** mà không làm gián đoạn hệ thống.

| Tầng | File chính trong `src/bloodcast/` | Nhiệm vụ chính |
|---|---|---|
| **Tầng 1 — Pipeline ML offline** | `sources.py`, `validate.py`, `features.py`, `models.py`, `backtest.py`, `evaluate.py`, `pipeline.py` | Đọc và kiểm tra CSV, tạo feature quá khứ, chạy backtest trên dữ liệu lịch sử để so sánh baseline với model ML |
| **Tầng 2 — Vòng lặp MLOps mỗi đêm** | `ops/daily.py`, `scoring.py`, `monitor.py`, `calibration.py`, `registry.py`, `store.py`, `simulate.py` | `bootstrap()` chạy 1 lần lúc đầu; `run_day(T)` chạy từng đêm; `simulate.py` chỉ là vòng lặp gọi `run_day(T)` cho cả năm |
| **Tầng 3 — Lập lịch, phục vụ & giám sát** | `flows.py`, `api.py`, `dashboard.py`, Prometheus & Grafana | Prefect gọi `run_day(T)` theo lịch; FastAPI đọc SQLite chỉ đọc để phục vụ **2 giao diện riêng**: Streamlit (phía ML/người dùng) và Prometheus + Grafana (phía vận hành/DevOps) |

---

## 2. Hiểu từng mảnh của pipeline ML

### 2.1 Vì sao dự báo khoảng 80% (`q10 / q50 / q90`) thay vì 1 con số?
- Nhu cầu máu mang tính xác suất, không thể đoán chính xác tuyệt đối một con số.
- Hệ thống trả về **trung vị (`q50`)** kèm **khoảng dự báo 80% (`[q10, q90]`)** để thể hiện mức độ chắc chắn: khoảng rộng báo hiệu ngày mai biến động lớn, khoảng hẹp nghĩa là nhu cầu đang ổn định. Dự báo là gợi ý tham khảo cho nhân viên ngân hàng máu, không phải lệnh đặt hàng cứng.

### 2.2 Model phân vị và Pinball loss (ví dụ số cụ thể)
- `models.py` train **3 model `HistGradientBoostingRegressor` riêng** cho `0,1`, `0,5`, `0,9` bằng cách nghiêng mức phạt khi train:
  - `q50` (trung vị): đoán thừa và đoán thiếu bị phạt **như nhau** (`0,5` và `0,5`).
  - `q90` (cận trên): đoán **thiếu** bị phạt nặng gấp **9 lần** đoán thừa (`0,9` so với `0,1`), nên model học cách đoán đủ cao để số thật rơi dưới nó khoảng 90% số ngày.
  - `q10` (cận dưới): ngược lại, đoán **thừa** bị phạt nặng gấp 9 lần (`0,9` so với `0,1`).
  - Sau khi dự báo, mỗi ngày được sắp xếp lại để luôn bảo đảm `cận dưới ≤ trung vị ≤ cận trên`.
- **Pinball loss chấm điểm ra sao?** Giả sử nhu cầu thật ngày mai là **`80`** và ta chấm cận trên `q90`:
  - Đoán **`70`** (thiếu 10): phạt `0,9 × 10 = 9,0` (bị phạt nặng vì hụt trần).
  - Đoán **`90`** (thừa 10): phạt `0,1 × 10 = 1,0` (phạt nhẹ vì vẫn bao được).
  - Cố tình ăn gian bằng cách đoán **`500`** (thừa 420): phạt `0,1 × 420 = 42,0` (phạt rất nặng — không ăn gian được bằng cách nới khoảng vô tội vạ).
  - Hệ thống tính pinball cho cả 3 mức `q10`, `q50`, `q90` rồi lấy trung bình (`đơn vị/ngày`, càng nhỏ càng tốt).

### 2.3 Ngày thiếu (`01/03/2019`) và hàm feature dùng chung (`build_features`)
- **Không train hay test trên dữ liệu giả:** file Zenodo thiếu đúng ngày `01/03/2019`. Nếu để trống, các ngày `02–08/03` sẽ bị lỗi `NaN` khi tính trung bình 7 ngày và mất cả tuần dữ liệu thật. Vì vậy ta điền tạm giá trị giữ chỗ cho `01/03/2019` **chỉ để giữ mạch tính `lag`**, rồi **loại bỏ ngày này khỏi nhãn train (`y`) và điểm test**.
- **Một hàm feature duy nhất:** cả lúc train offline lẫn lúc dự báo mỗi đêm đều gọi chung [`build_features`](../../src/bloodcast/features.py). Mọi feature của ngày `t` chỉ lấy dữ liệu trước ngày `t` (`lag_1..28`, `roll_mean` / `roll_std` đã dịch 1 ngày, thời tiết ngày `t−1`) hoặc lịch biết trước (thứ, tháng, lễ) — bảo đảm khi chạy thật tính giống hệt lúc train.

### 2.4 Chia theo thời gian, năm dev / năm test và vai trò của baseline
- **Chia theo thời gian (`rolling-origin`):** chia ngẫu nhiên sẽ cho model "nhìn trộm" tương lai (`data leakage`). Tương tự, **năm dev 2018** dùng để chọn tham số vòng lặp, còn **năm test 2019** chỉ chạy một lần cuối để không tự điều chỉnh theo đáp án bài thi.
- **Baseline:** luôn so `gradient_boosting` (~18% WAPE) với "hôm qua" (`20,5%`), trung bình 7 ngày (`19,3%`) và `ets` (`18,0%`) để biết model phức tạp có thật sự đáng dùng không.
- **Giới hạn model cây:** cây quyết định chỉ dự báo trong phạm vi giá trị đã học ở các lá, nên **không ngoại suy được** khi nhu cầu tăng đều (+43% trong 4 năm → trung vị thấp hơn thực tế 2,9–5,5 đơn vị/ngày).

---

## 3. Hiểu từng mảnh của vòng lặp MLOps mỗi đêm

### 3.1 Hiệu chỉnh khoảng 80% theo sai số trượt 56 ngày (`calibration.py`) — ví dụ số
Khoảng 80% gốc của model cây thường quá hẹp (chỉ phủ ~64–68%). Lớp hiệu chỉnh (`CQR`, xem tài liệu báo cáo tiến độ 06/12) sửa độ rộng ở **lớp hiển thị ngoài model** qua 3 bước:
1. **Đo độ lệch `s` của từng ngày đã biết số thật:** giả sử khoảng gốc là `[60, 90]`. Nếu thật là **`95`** (lọt ngoài 5 đơn vị) → `s = +5`. Nếu thật là **`75`** (nằm gọn trong, cách mép gần nhất 15 đơn vị) → `s = −15`.
2. **Tìm phần bù `Q` từ 56 ngày gần nhất:** xếp 56 giá trị `s` vừa qua từ nhỏ đến lớn và lấy giá trị ở mốc 80% làm `Q`. Nếu gần đây hay hụt, `Q` dương (ví dụ `+6`); nếu rộng quá, `Q` âm.
3. **Dịch hai cận hiển thị:** khoảng phục vụ = `[q10 − Q, q90 + Q]` (ví dụ `[60, 90]` với `Q = +6` thành `[54, 96]`, chặn cận dưới ≥ `0`, giữ nguyên trung vị `q50`).
- **Vì sao tháng 1–2/2019 bị nới quá rộng (khởi động bằng lỗi validation)?** Khi `bootstrap()` chạy trước ngày `01/01/2019`, hệ thống chạy backtest trên năm validation (`2018`) và lấy 56 điểm `s` cuối năm 2018 nạp sẵn vào bộ đệm. Các model backtest 2018 có khoảng hẹp hơn champion đầu 2019 nên `Q` khởi đầu lớn, làm tháng 1–2/2019 phủ tới 92% cho đến khi 56 đêm thật của năm 2019 thay hết bộ đệm.
- **Vì sao đặt ngoài gate và shadow?** Để quality gate và shadow so sánh **model gốc** công bằng, không bị lớp hiệu chỉnh che lấp.

### 3.2 Giám sát 28 ngày & cảnh báo hai mức (`monitor.py`)
- Dùng cửa sổ **28 ngày** vì bằng đúng 4 tuần trọn (mỗi thứ xuất hiện đúng 4 lần).
- **`WARNING` (chỉ kích hoạt train lại ngầm):** điểm pinball 28 ngày > `1,5×` mức tham chiếu năm validation, hoặc độ phủ giảm hơn `0,15`. Thử nghiệm lại khi `WARNING` rất rẻ và an toàn vì gate + shadow sẽ chặn nếu model mới không tốt hơn.
- **`CRITICAL` (báo cho người vận hành):** điểm 28 ngày vượt **đỉnh dao động xấu nhất** từng gặp ở năm validation (ví dụ `1,94×` tham chiếu cho 2019). Cách tách này giảm cảnh báo nghiêm trọng xuống còn **1 lần/năm** (tránh `alert fatigue`). Mỗi sự cố chỉ báo một lần.

### 3.3 Drift nhu cầu (`PSI` 56 ngày, mỗi 7 ngày — chỉ cảnh báo)
- Lấy 365 ngày tham chiếu chia thành **5 thùng bằng nhau** (mỗi thùng 20% số ngày), rồi đếm tỷ lệ 56 ngày gần nhất rơi vào từng thùng: nếu phân bố giữ nguyên (~20% mỗi thùng) thì `PSI ≈ 0`; lệch nhiều thì `PSI` tăng (`> 0,10` WARNING, `> 0,25` CRITICAL).
- **Vì sao `PSI` không tự kích hoạt train lại?** Phân bố nhu cầu đổi (ví dụ theo mùa hay dịp lễ) chưa chắc làm model dự báo sai đi, và ngay tối hôm sau ta đã có số thật để đo trực tiếp sai số của model.

### 3.4 Quality gate (28 ngày) & Shadow deployment (14 ngày)
- Không thay model ngay mỗi khi có dữ liệu mới vì model mới dễ bám nhiễu ngắn hạn (trên 2019, train lại mù mỗi 30 ngày cho pinball `4,92`, kém hơn giữ nguyên model đầu năm `4,81`).
- **Quality gate (28 ngày):** chấm ứng viên với `champion` trên 28 ngày gần nhất **sau ngày kết thúc train của champion** (tránh chấm champion trên dữ liệu nó đã học), cho phép sai lệch tối đa 5% để đưa vào thử thách thực tế.
- **Shadow (14 ngày):** `challenger` chạy dự báo song song im lặng trong 14 đêm (người dùng chỉ thấy `champion`). Sau 14 đêm, nếu `challenger` có pinball thấp hơn thì **promote** (chuyển alias `champion` trên MLflow sang phiên bản mới; rollback chỉ là trỏ alias về bản cũ), ngược lại thì **reject**.

### 3.5 Trọng số model và trạng thái được lưu ở đâu?
- **Trọng số model** (bộ 3 cây `HistGradientBoostingRegressor` bọc trong `FeatureModel`, lưu bằng `cloudpickle`): lưu trong **MLflow artifact store** — khi chạy máy cục bộ nằm ở thư mục `mlruns/` (metadata và alias nằm ở `mlflow.db`); khi chạy Docker nằm trong vùng lưu trữ riêng của Docker (`/mlflow/artifacts` và `/mlflow/mlflow.db`). Không bao giờ commit lên Git.
- **Lịch sử & trạng thái vòng lặp:** lưu trong **SQLite** (`data/ops/*.db` hoặc vùng lưu trữ của Docker) — chỉ lưu **số phiên bản** champion/challenger (không lưu trọng số) kèm bảng `state` (bộ đệm 56 ngày, trạng thái shadow, cảnh báo đang mở). Mỗi `run_day(T)` ghi vào SQLite trong **1 transaction duy nhất**: tắt máy giữa chừng không hỏng dữ liệu và khởi động lại tự chạy bù đúng đêm kế tiếp.

---

## 4. Cách chấm điểm bản thân phần MLOps (3 câu hỏi đơn giản)

1. **Cập nhật model tự động có giúp (hoặc ít nhất không làm hại) không?**
   So cả năm khi chạy vòng lặp (`live`) với khi đóng băng model từ `01/01` (`static`) bằng mean pinball loss: năm 2018 thắng **4,7%** (`4,21` so với `4,42`); năm 2019 ngang bằng (`4,81` so với `4,81`) trong khi train lại mỗi tháng không có chốt chặn kém hơn (`4,92`).
2. **Các chốt an toàn có hoạt động đúng không?**
   - Không báo động dồn dập cho người vận hành: cảnh báo `CRITICAL` về sai số giảm từ `10 → 1` (2018) và `2 → 1` (2019).
   - Không thay nhầm model kém: đối chiếu 90 ngày sau khi kết thúc shadow, quyết định của shadow khớp **7/9 lần** (`4/5` năm 2018, `3/4` năm 2019; năm 2019 loại đúng `2/3` ứng viên lọt qua gate).
3. **Hệ thống có bền, tái lập được và an toàn dữ liệu không? (Đạt / Không đạt)**
   - Dừng giữa chừng rồi chạy tiếp cho kết quả giống hệt chạy liền; bỏ đêm hoặc chạy trùng bị từ chối.
   - Giám sát hạ tầng (Prometheus `NightlyRunMissing`) bắt được lỗi khi tác vụ chạy đêm bị dừng im lặng.
   - Hàng rào quyền riêng tư chặn ghi dữ liệu bệnh viện ra ngoài `data/private_reports/` và chặn commit dữ liệu nhạy cảm lên Git; `107/107` test tự động đạt.

---

## 5. Hỏi đáp nhanh khi trình bày với giảng viên

- **Vì sao trả ra khoảng 80% thay vì một con số?** Vì nhu cầu máu bất định; khoảng giúp người dùng thấy mức độ chắc chắn và xem dự báo là công cụ hỗ trợ quyết định, không phải lệnh đặt hàng.
- **Vì sao thấy năm 2019 kém 0,7% mà không quay lại tắt hiệu chỉnh cho đẹp số?** Vì 2019 là tập test cuối — chỉnh tham số sau khi đã nhìn kết quả 2019 là làm rò rỉ tập test.
- **Vì sao vẫn giữ các baseline đơn giản?** Để biết ML có thật sự mang lại giá trị hay không: trên Zenodo, `gradient_boosting` (~18% WAPE) chỉ ngang `ets` và hơn trung bình 7 ngày khoảng 1,2–1,5 điểm phần trăm.
- **Vì sao tách 2 dashboard (Streamlit và Grafana)?** Streamlit phục vụ phía ML / nhân viên ngân hàng máu (xem dự báo và lịch sử model); Prometheus + Grafana phục vụ phía DevOps (giám sát API và phát hiện khi job chạy đêm bị dừng).
- **Vì sao không thay model ngay khi có dữ liệu mới?** Vì dữ liệu gần đây có thể chỉ là nhiễu ngắn hạn; quality gate và shadow 14 ngày ngăn model mới gây hại cho dự báo thật.
- **Chấm điểm phần MLOps bằng cách nào?** Bằng 3 tiêu chí: vòng lặp có thắng/giữ an toàn so với đóng băng model (`live` vs `static`), tỷ lệ quyết định đúng của shadow + số báo động giả, và độ bền/tính tái lập/an toàn dữ liệu.
