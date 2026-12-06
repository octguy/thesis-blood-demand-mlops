# Báo cáo tiến độ: bản chạy thử hệ thống MLOps dự báo nhu cầu máu

> Tổng hợp những gì đã làm từ 28/11 đến 06/12/2026, để báo cáo với thầy và nhóm. Chỉ dùng **dữ liệu công khai** (Zenodo, Malaysia) và dữ liệu giả; **không có số liệu nào của bệnh viện**.
> Bản chia sẻ (sửa, bình luận, tải .docx/PDF được): [Báo cáo tiến độ PoC MLOps dự báo nhu cầu máu](https://claude.ai/artifact/RHcy18HxAZheSRYaH4s5WX).
> Chi tiết kỹ thuật từng phần ở tài liệu 07, 08, 10, 11, 16, 17 trong `docs/notes/`. Nhật ký từng ngày: [`docs/nhat-ky-lam-viec.md`](../nhat-ky-lam-viec.md).

---

## 📖 Thuật ngữ trong tài liệu này

> 📖 Không có thuật ngữ mới. Các từ đã giải thích ở tài liệu 01–17 và file báo cáo họp 02/12.

---

## 1. Tóm tắt

1. **Đã có một hệ thống MLOps chạy được từ đầu đến cuối** trên dữ liệu công khai: đọc và kiểm tra dữ liệu → tạo feature → train và backtest nhiều model → registry → dự báo mỗi đêm → giám sát → tự train lại có quality gate và shadow → API, dashboard → đóng gói Docker, giám sát vận hành (Prometheus, Grafana), CI/CD.
2. **Đạt checklist MLOps level 1** (tài liệu 04, phần F), trừ DVC. CI/CD đã viết xong nhưng chưa chạy lần nào vì code chưa push lên GitHub.
3. **Đổi hướng quan trọng (05/12):** bỏ thước đo "chi phí" của bài báo Zenodo (con số giả định của tác giả, không phải của bệnh viện mình). Nay chấm bằng thước đo thật: sai bao nhiêu % số túi, khoảng dự báo có phủ đúng không, pinball loss tính bằng túi.
4. **Dữ liệu bệnh viện:** nguồn đầy đủ duy nhất là **sổ cấp phát viết tay**. Hệ thống đã chạy trên nhật ký có **đúng hình dạng sổ** (tổng mỗi ngày là dữ liệu thật của Zenodo). Khi sổ được chép ra file, chỉ cần đổi cấu hình và train lại; đường đi này đã chạy thử trên dữ liệu giả.
5. **Trường hợp không có thêm dữ liệu**, khóa luận vẫn đứng vững: hệ thống hoàn chỉnh, đánh giá trên nhu cầu thật của một bệnh viện (Zenodo), cộng một công tắc chuyển sang dữ liệu thật đã được kiểm chứng.

---

## 2. Cách tiếp cận

Nguyên tắc xuyên suốt (theo sách Chip Huyen, tài liệu 01, 04): **model chỉ là một phần nhỏ**, đề tài tập trung vào một hệ thống **chạy được, lặp lại được, tự giám sát được**. Vì chưa có dữ liệu bệnh viện, mọi thứ được xây trên dữ liệu công khai nhưng theo đúng định dạng mà dữ liệu bệnh viện sẽ có.

### 2.1 Đóng khung bài toán
| Câu hỏi | Lựa chọn | Lý do |
|---|---|---|
| Dự báo cái gì? | Số túi máu **được cấp phát mỗi ngày**, theo chế phẩm | Đây là thứ sổ cấp phát ghi lại; nhu cầu thật không quan sát được, số cấp phát là đại diện gần nhất |
| Bao xa? | **1 ngày tới**, chạy mỗi đêm | Có kết quả thật ngay hôm sau → giám sát được sai số thật mỗi ngày, không phải chỉ dựa vào drift |
| Dự báo dạng gì? | Dự báo điểm (trung bình) **và** dự báo phân vị (0,1 / 0,5 / 0,9) | Ngân hàng máu cần "đặt bao nhiêu thì đủ dùng ở 9/10 ngày", không chỉ một con số trung bình |
| Quyết định đặt hàng | Lượng đặt = dự báo phân vị 0,9 | Thiếu máu nguy hiểm hơn dư; phân vị cho phép chọn mức an toàn rõ ràng |
| Thước đo | v1–v4: MAE, MASE + chi phí theo công thức bài báo Zenodo. **Từ 06/12:** WAPE, coverage của khoảng 80%, pinball loss (đơn vị túi) | Công thức chi phí dùng con số do tác giả bài báo đặt, không phải của bệnh viện mình (mục 2.8) |

### 2.2 Chiến lược dữ liệu
1. **Dữ liệu công khai làm nền:**
   - **Zenodo** (Liang 2026): nhu cầu tiểu cầu **thật** mỗi ngày của một bệnh viện ở Nam Ninh, 2016–2019, khoảng 70 túi/ngày. Dùng để train, backtest và replay vận hành.
   - **Malaysia** (lượt hiến máu mỗi ngày, 2006–2026): chỉ để chứng minh pipeline dùng lại được cho dữ liệu khác bằng một file cấu hình, không sửa code.
2. **Data contract làm trước khi có dữ liệu** (tài liệu 11): file bệnh viện phải có dạng gì, kiểm tra gì, khai báo gì. Code, test và dữ liệu giả cùng theo một định nghĩa. Đầu vào là **nhật ký cấp phát từng lần**, không phải bảng tổng theo ngày (số theo ngày do code tự tính, theo giờ chốt ngày nghiệp vụ).
3. **Điều chỉnh theo thực tế (05/12):** nguồn đầy đủ duy nhất là **sổ viết tay**, chỉ cho được ngày giờ, chế phẩm, số lượng. Contract 0.3 cho phép thiếu nhóm máu và túi trả về (phải khai báo), từ chối ô còn dấu ditto.
4. **Nhật ký mô phỏng neo vào dữ liệu thật:** lấy tổng số túi mỗi ngày của Zenodo (thật), chia ra từng dòng như sổ: chế phẩm, giờ, 1–3 túi mỗi lần (giả). Tổng mỗi ngày khớp Zenodo 100% (1.461 ngày). Nhờ vậy cả hệ thống chạy trên **đúng định dạng sổ** nhưng vẫn học được động lực nhu cầu thật (mùa vụ, Tết, thứ trong tuần).
5. **Lỗi chép sổ cài sẵn** (ô trống, chép trùng, sai năm, đọc nhầm mã) để thử phần kiểm tra dữ liệu với đúng loại lỗi mà sổ viết tay sẽ có.

### 2.3 Phát triển model (pipeline)
Một lệnh `python -m bloodcast.pipeline --config <file>` chạy 6 bước; mọi thông số nằm trong file cấu hình:

| Bước | Làm gì | Điểm chính |
|---|---|---|
| 1. Ingest | Đọc nguồn qua loader đăng ký sẵn (Zenodo, Malaysia, nhật ký mô phỏng, nhật ký bệnh viện) | Thêm nguồn mới = thêm một loader, phần sau không đổi |
| 2. Validation | Kiểm tra schema, đủ chuỗi, không âm, không trùng ngày, ngày liên tục, giá trị "không biết", tỷ lệ ngày bằng 0, giá trị cực đoan | Lỗi nặng thì **dừng**. Đã bắt được cột thứ trong tuần của Zenodo bị lệch 1 ngày |
| 3. Feature | Lag 1, 2, 3, 7, 14, 28 ngày; trung bình / độ lệch 7 và 28 ngày; thứ, tháng, cuối tuần, mùa trong năm, xu hướng; ngày lễ (đang nghỉ, còn bao nhiêu ngày đến lễ, đã qua bao nhiêu ngày) | Feature của ngày t **chỉ dùng dữ liệu trước t** (có test kiểm tra). Cùng một hàm cho train và dự báo, tránh lệch giữa hai lúc |
| 4. Model | Baseline: hôm qua, cùng thứ tuần trước, trung bình 7 ngày. Thống kê: ETS, SARIMA. Học máy: gradient boosting (điểm và phân vị). Khoảng: trung bình 7 ngày + phân vị của phần dư | **Luôn có baseline**; model phức tạp phải thắng baseline mới có giá trị |
| 5. Backtest | Train 2016–2018, test cả năm 2019, **train lại mỗi 30 ngày** khi đi qua năm test | Chia theo thời gian, **không bao giờ chia ngẫu nhiên** (bài báo gốc chia ngẫu nhiên 70/30 nên kết quả lạc quan) |
| 6. Ghi vết | MLflow: mỗi model một lần chạy, kèm commit code, sha256 dữ liệu, cấu hình. Báo cáo tự sinh trong `reports/` | Ngày bị thiếu được điền để không đứt lag, nhưng **không chấm điểm** |

Phân vị đặt hàng được chọn trên **năm validation 2018**, không chạm vào năm test 2019.

### 2.4 Vận hành (vòng lặp mỗi đêm)
Mỗi đêm `run_day(T)` là một lần chạy độc lập; trạng thái nằm trong kho vận hành (SQLite), nên tắt máy, khởi động lại vẫn chạy tiếp đúng đêm kế tiếp.

1. **Dự báo** lượng đặt cho ngày mai bằng model champion (lấy từ MLflow registry).
2. **Ghi kết quả thật** của hôm qua, chấm điểm (pinball loss, đủ hàng hay không).
3. **Giám sát ba tầng:** sai số thật trung bình 28 ngày so với mức tham chiếu đo trên năm validation; tỷ lệ ngày đủ hàng 28 ngày; PSI của phân phối nhu cầu (56 ngày so với 365 ngày lúc train, 5 thùng).
4. **Cảnh báo:** sai số > 1,5× tham chiếu, đủ hàng thấp hơn mục tiêu quá 0,15, PSI > 0,1 (cảnh báo) / > 0,25 (nghiêm trọng). Mỗi sự cố chỉ báo một lần.
5. **Train lại** theo lịch (90 ngày) hoặc khi **hiệu suất thật** xấu đi (drift chỉ cảnh báo, không tự train lại), cách nhau ít nhất 14 ngày.
6. **Quality gate:** model mới phải không tệ hơn champion quá 5% trên 28 ngày gần nhất (backtest, train lại mỗi 7 ngày).
7. **Shadow 14 ngày:** model mới chạy song song nhưng không dùng thật; tốt hơn thì **promote**, không thì **reject**. Mọi sự kiện ghi vào lịch sử model.
8. **Cách chấm thay được** bằng một dòng cấu hình (`scorer`): pinball loss (mặc định) hoặc công thức chi phí của bài báo (cấu hình cũ). Gate, shadow, giám sát đều dùng chung một cách chấm.

Kiểm chứng bằng **replay** cả năm 2019 hai kịch bản: bình thường, và nhu cầu tăng 40% từ 01/07 (giả lập drift).

### 2.5 Hạ tầng và DevOps
- **Prefect** gọi `run_day` theo lịch (chế độ demo: 20 giây một đêm), tự chạy lại khi lỗi, chạy bù đêm bị lỡ.
- **Docker Compose** 8 dịch vụ: MLflow, Prefect server, bootstrap, scheduler, API (FastAPI, chỉ đọc), dashboard (Streamlit, chỉ đọc API), Prometheus, Grafana. Một lệnh `docker compose up -d`.
- **Giám sát hệ thống** tách khỏi giám sát model: Prometheus báo khi API sập, lỡ một đêm, kho không đọc được.
- **CI** (GitHub Actions): test, lint, kiểm tra quyền riêng tư, quét secret. **CD:** build image, quét lỗ hổng (Trivy), đẩy lên GHCR. Không tự deploy.
- **An toàn:** mọi cổng chỉ mở trên `127.0.0.1`, tắt telemetry ở mọi công cụ, image không thể chứa dữ liệu.

### 2.6 Quyền riêng tư ngay từ thiết kế
- Dữ liệu bệnh viện, model, `.env` không bao giờ vào git (`.gitignore` + kiểm tra trước mỗi commit + CI).
- Mặc định **riêng tư**: chỉ nguồn trong danh sách công khai được ghi kết quả ra `reports/`; nguồn khác (kể cả loader mới) bị code **từ chối** ghi ra ngoài `data/private_reports/`.
- Nhật ký mô phỏng có giấy provenance (sha256); file thật không có giấy này nên không thể đi nhầm đường công khai.
- Cấu hình cho dữ liệu thật phải tên `configs/hospital*.yaml` (git bỏ qua).

### 2.7 Chuyển sang dữ liệu thật: train lại, không mang model sang
- Tầng xử lý chỉ thấy **số túi mỗi ngày theo chế phẩm**; đổi nguồn ở đầu vào không phải sửa code phía sau.
- Mẫu cấu hình `configs/templates/real_*.example.yaml`; lệnh `python -m bloodcast.profiles check` bảo đảm cấu hình thật **giống hệt** profile công khai (model, feature, cách chấm, giám sát), chỉ khác nguồn dữ liệu, khoảng thời gian và nơi ghi kết quả (bắt buộc trong `data/private_reports/`).
- Model được **train lại từ đầu** trên dữ liệu thật, không chuyển trọng số từ Zenodo: quy mô và hành vi của bệnh viện khác nhau, còn train lại chỉ mất vài phút. Profile công khai đóng vai **thước đo so sánh**: cùng hệ thống, cùng cách chấm, nên kết quả hai bên so được trực tiếp.
- Đã chạy thử toàn bộ đường đi này trên dữ liệu giả có lỗi chép sổ: chạy hết, không có file nào ra ngoài thư mục riêng.

### 2.8 Những hướng đã cân nhắc và bỏ
| Hướng | Vì sao bỏ |
|---|---|
| Chấm bằng công thức chi phí của bài báo (thiếu 500, dư 200 mỗi túi) | Con số do tác giả đặt, không phải chi phí của bệnh viện mình; "giảm 18% chi phí" không nói gì về bệnh viện. Giữ lại chỉ để tái lập kết quả cũ |
| Xây hệ thống trên báo cáo tổng hợp theo tháng của bệnh viện | Ngắn, không được bổ sung thêm; dự báo theo tháng không cần vòng lặp mỗi đêm |
| Chia train/test ngẫu nhiên như bài báo gốc | Lộ thông tin tương lai vào lúc train, kết quả lạc quan giả |
| Tự train lại mỗi khi có drift | Lần chạy đầu sinh 104 cảnh báo / năm và train lại gần như mỗi 2 tuần; chỉ cho **hiệu suất thật** kích hoạt train lại |
| Cộng dự báo từng ngày thành dự báo cả chu kỳ đặt máu | Cho khoảng dự báo sai (các ngày không độc lập); để lại, cần model dự báo nhiều ngày thật sự |

---

## 3. Các mốc đã làm

| Ngày | Phiên bản / việc | Kết quả chính | Tài liệu |
|---|---|---|---|
| 28/11 | Khởi tạo repo, đọc sách Chip Huyen, quy trình MLOps chi tiết | Khung quy trình 6 bước, dàn ý báo cáo | 01–04 |
| 29/11 | **Pipeline v1** (Zenodo) | Ingest, validation, feature, 4 model, backtest theo thời gian, MLflow. Validation tự phát hiện cột thứ trong tuần bị lệch 1 ngày | 07 |
| 29/11 | **Pipeline v2** | Feature ngày lễ, dự báo phân vị để đặt hàng, chọn phân vị trên năm validation; chạy lại trên dữ liệu Malaysia chỉ bằng một file cấu hình | 08 |
| 29/11 | **Vận hành v3** | Kho vận hành, registry champion/challenger, giám sát (sai số, đủ hàng, PSI), cảnh báo, train lại theo lịch / khi tệ đi, quality gate, shadow, API; replay năm 2019 | 10 |
| 01/12 | ETS / SARIMA, khóa phiên bản thư viện, **chặn ghi kết quả từ dữ liệu bệnh viện** ra ngoài thư mục riêng | | 08 |
| 02–03/12 | **Data contract** cho dữ liệu bệnh viện (nhật ký cấp phát), bộ sinh dữ liệu giả, đề xuất target theo chu kỳ đặt máu | | 11, 12 |
| 03–04/12 | Phân tích sâu dataset Zenodo, Malaysia, Ghana; tổng quan 9 bài báo liên quan, đọc toàn văn 8 bài | Xác nhận nguồn Zenodo là một bệnh viện ở Nam Ninh; tác giả chia train/test ngẫu nhiên | 13–15 |
| 04/12 | **Hệ thống v4 (DevOps)** | Chạy từng đêm (`run_day`), Prefect, Docker Compose 8 dịch vụ, dashboard Streamlit, Prometheus/Grafana, CI (test, lint, quyền riêng tư, quét secret), CD (build, quét lỗ hổng, GHCR) | 16 |
| 05/12 | **Contract 0.3 theo sổ viết tay**, nhật ký mô phỏng neo vào Zenodo | Nhóm máu, túi trả về thành tùy chọn; giấy provenance chặn dữ liệu thật đi nhầm đường công khai | 11, 17 |
| 06/12 | **Cả hệ thống trên nhật ký dạng sổ**, thước đo thật, công tắc chuyển sang sổ thật | WAPE, khoảng 80%, scorer thay được, registry nhận mọi model, `profiles check`, chạy thử chuyển đổi | 17 |

Quy mô: 89 commit, khoảng 2.800 dòng code Python trong `src/`, 104 test tự động (đều đạt), 17 tài liệu kỹ thuật.

---

## 4. Hệ thống hiện tại

```
 Dữ liệu                               Phát triển model                   Vận hành (mỗi đêm)
 ───────                               ────────────────                   ──────────────────
 Nhật ký cấp phát (contract 0.3)       pipeline.py                        Prefect → run_day(T)
  ├ công khai: mô phỏng, neo Zenodo     validate → features →               dự báo ngày mai (phân vị 0,9)
  └ sau này: sổ thật chép ra CSV        10 model → backtest 2019            ghi kết quả thật hôm qua
        │                               → MLflow + reports/                 giám sát + cảnh báo
        ▼                                                                   train lại → gate → shadow → promote
 Số túi mỗi ngày theo chế phẩm  ─────────────────────────────────────────▶ kho vận hành (SQLite)
                                                                                 │
                                                  API (FastAPI) ◀────────────────┘
                                                   ├ dashboard (Streamlit) cho ngân hàng máu
                                                   └ /metrics → Prometheus → Grafana (giám sát hệ thống)

 Hạ tầng: Docker Compose (8 dịch vụ, chỉ mở 127.0.0.1) · GitHub Actions: CI + build image → GHCR
 Quyền riêng tư: dữ liệu bệnh viện chỉ đi đường riêng → data/private_reports/ (git bỏ qua, code từ chối ghi ra chỗ khác)
```

---

## 5. Kết quả chính

### 5.1 Dự báo (dữ liệu Zenodo, test năm 2019)
- **v1:** gradient boosting chính xác nhất (MASE 0,88) nhưng chỉ hơn trung bình 7 ngày một chút. Baseline đơn giản rất khó bị vượt xa.
- **v2:** đặt hàng theo phân vị thay vì theo dự báo trung bình giảm chi phí 16–18% (theo công thức của bài báo), trong khi feature ngày lễ chỉ cải thiện sai số khoảng 2%. **Chính sách ra quyết định quan trọng hơn model.**
- **Nhật ký dạng sổ (06/12):** ETS và gradient boosting sai khoảng **21% số túi** mỗi ngày; trung bình 7 ngày 22%. Khoảng dự báo 80% của gradient boosting **quá hẹp** (chỉ phủ 66–73% số ngày); khoảng của trung bình 7 ngày rộng hơn nhưng phủ gần đúng hơn (75–81%).
- **Malaysia (tái sử dụng):** cùng pipeline, chỉ thêm một file cấu hình; gradient boosting tốt nhất (MASE 0,64–0,67), và ở đây "cùng thứ tuần trước" mạnh hơn "hôm qua". Cùng pipeline nhưng kết luận khác theo dữ liệu.

### 5.2 Vận hành (replay năm 2019)

**Bản v3/v4 (tiểu cầu Zenodo, chấm bằng chi phí của bài báo)**, số liệu từ [tài liệu 10](../notes/10-van-hanh-v3.md):

| | Bình thường | Nhu cầu tăng 40% (giả lập từ 01/07) |
|---|---|---|
| Chi phí/ngày: hệ thống tự vận hành | 4.791 | **6.168** |
| Chi phí/ngày: giữ nguyên model đầu, không train lại | 4.789 | 7.516 |
| Lợi ích của tự train lại | ~0% | **−18%** cả năm, **−26%** nửa cuối năm |
| Tỷ lệ ngày đủ hàng (tự vận hành / giữ nguyên) | 0,80 / 0,80 | 0,68 / 0,58 |
| Quality gate qua / trượt · shadow promote / reject | 4 / 1 · **0** / 4 | 5 / 3 · **3** / 2 |

- **Năm bình thường hệ thống không thay model** (cả 4 ứng viên bị reject ở shadow): đúng hành vi mong muốn, không thay khi không có lợi.
- **Khi nhu cầu thay đổi:** PSI báo drift sau 3 tuần (22/07), tỷ lệ đủ hàng tụt kích hoạt train lại (23/07), ứng viên đầu trượt gate vì chưa đủ dữ liệu mới, ứng viên sau qua gate và shadow rồi được promote 30/08. Độ trễ phản ứng khoảng 2 tháng, đánh đổi lấy an toàn.

**Bản mới (nhật ký dạng sổ, chuỗi hồng cầu, phân vị 0,9, chấm bằng pinball loss tính bằng túi)**, chi tiết ở [tài liệu 17](../notes/17-nhat-ky-dang-so-cap-phat.md), mục 5.2:

| | Bình thường | Nhu cầu tăng 40% (giả lập từ 01/07) |
|---|---|---|
| Pinball/ngày: hệ thống tự vận hành | 2,67 | **3,81** |
| Pinball/ngày: giữ nguyên model đầu | 2,66 | 5,74 |
| Lợi ích của tự train lại | ~0% | **−34%** cả năm, **−43%** nửa cuối năm |
| Tỷ lệ ngày đủ hàng (tự vận hành / giữ nguyên) | 0,93 / 0,93 | 0,82 / 0,72 |
| Quality gate qua / trượt · shadow promote / reject | 1 / 4 · 1 / 0 | 2 / 4 · 2 / 0 |

- Nhu cầu tăng từ 01/07: PSI báo drift 22/07, sai số và tỷ lệ đủ hàng vượt ngưỡng 30/07 → ứng viên qua gate 31/07 → **promote 14/08** (6 tuần, nhanh hơn bản cũ khoảng 2 tháng).
- Năm bình thường: 4/5 ứng viên trượt gate, sai số gần bằng giữ nguyên model.

### 5.3 Những phát hiện nên đưa vào báo cáo khóa luận
1. **Data validation có giá trị thật:** pipeline tự dừng vì cột thứ trong tuần của Zenodo bị đặt tên lệch một ngày; không có kiểm tra thì model vẫn train bình thường trên dữ liệu sai.
2. **Báo động giả (alert fatigue):** lần đầu năm bình thường sinh 104 cảnh báo nghiêm trọng; sửa cách tính PSI và chỉ cho hiệu suất thật kích hoạt train lại thì còn 9.
3. **Model phân vị luôn "đặt hụt":** nhắm phân vị 0,9 nhưng thực tế chỉ đủ dùng khoảng 80% số ngày (thấy ở cả v2 và nhật ký dạng sổ). Phải đo coverage thật.
4. **Giám sát model khác giám sát hệ thống:** nếu scheduler dừng thì không có cảnh báo model nào (im lặng trông như bình thường); Prometheus bắt được trường hợp này.
5. **Bảo mật hạ tầng:** Docker mở cổng xuyên firewall; công cụ ML mặc định gửi telemetry ra ngoài. Đã khóa cổng về `127.0.0.1` và tắt telemetry ở mọi công cụ.
6. **Cách chấm quyết định model nào được giữ:** pinball ở phân vị 0,9 phạt mỗi túi dư 0,1 nhưng mỗi túi thiếu 0,9. Năm bình thường champion đặt dư nhiều (tháng 6: đặt 66 túi, dùng 46) mà ứng viên bám sát hơn vẫn không thắng ở gate. Nếu bệnh viện quan tâm lượng tồn thì phải thêm điều kiện về độ dư vào gate.
7. **Thước đo phải là của bệnh viện:** "chi phí giảm 18%" theo công thức bài báo không nói gì về bệnh viện mình; đã đổi sang thước đo bằng số túi.

---

## 6. Kiểm tra tính đúng

- **104 test tự động** đều đạt (đọc dữ liệu, contract, feature không rò rỉ tương lai, model, giám sát, vòng lặp chạy từng đêm cho kết quả giống chạy liền một mạch, quyền riêng tư, kiểm tra chuyển đổi); lint sạch.
- **Tái lập:** mỗi kết quả ghi kèm commit code và sha256 dữ liệu. v4 chạy lại năm 2019 cho kết quả **trùng khớp hoàn toàn** với v3; dự báo do container sinh ra cũng trùng.
- **Nhật ký mô phỏng:** tổng mỗi ngày khớp Zenodo cả 1.461 ngày; file bị sửa (sha256 khác) bị từ chối.
- **Chạy thử chuyển đổi sang dữ liệu thật** (dữ liệu giả, đúng đường đi của dữ liệu thật): `profiles check` đạt, pipeline và replay một năm chạy hết, mọi kết quả chỉ nằm trong `data/private_reports/`.
- **Kết quả cũ không đổi:** chạy lại pipeline v2 và vận hành v3 trên Zenodo bằng code mới: mọi con số đã commit **trùng khớp** (chỉ thêm cột WAPE, đổi tên cột và chữ trong cảnh báo).

---

## 7. Chưa làm và rủi ro

| Việc | Tình trạng / rủi ro |
|---|---|
| Push code lên GitHub (để CI/CD chạy lần đầu) | 62 commit đang ở máy. Khóa truy cập GitHub trên máy chủ thiếu quyền sửa file cấu hình GitHub Actions; cần cấp lại quyền hoặc push từ máy cá nhân |
| Chép sổ viết tay ra file | **Rủi ro lớn nhất.** Chưa có ảnh trang đầu sổ thật và chưa được phép chụp; chưa biết sổ có cột nhóm máu không |
| Lịch lễ Việt Nam | Chưa có; phải tạo trước khi chạy dữ liệu thật |
| Dự báo nhiều ngày tới (theo chu kỳ đặt máu, tài liệu 12) | Lùi lại; cần model dự báo nhiều ngày thật sự |
| Model huấn luyện sẵn (Chronos) | Cần cài PyTorch (1–2 GB), chờ nhóm đồng ý |
| DVC | Chưa dùng; hiện quản lý phiên bản dữ liệu bằng mã sha256 |
| Tự deploy lên máy chủ | Chưa làm (cần khóa SSH trên GitHub, nhóm quyết) |

---

## 8. Cần thầy / nhóm quyết định

1. **Phạm vi khóa luận khi không có dữ liệu bệnh viện:** chấp nhận "hệ thống hoàn chỉnh trên dữ liệu công khai + công tắc chuyển sang sổ thật đã kiểm chứng" làm kết quả chính?
2. **Sổ viết tay:** có xin được ảnh trang đầu và phép chụp sổ không? Ai chép (OCR hay gõ tay), trong bao lâu?
3. **Dự báo theo ngày hay theo chu kỳ đặt máu** (tài liệu 12): có cần làm dự báo nhiều ngày tới không?
4. **Push và CI/CD:** đồng ý push 62 commit; có muốn tự deploy lên máy chủ không?
5. **Thí nghiệm thêm model:** có cài PyTorch để thử Chronos không?

---

## 9. Demo (khoảng 10 phút)

Kịch bản ở [tài liệu 16, mục 8](../notes/16-he-thong-v4-devops.md): `docker compose up -d` → dashboard hiện dự báo và nhu cầu thật từng đêm (chế độ demo: 20 giây một đêm của năm 2019) → thấy cảnh báo, train lại, shadow, promote trên dashboard và MLflow → dừng scheduler để Prometheus báo "lỡ một đêm" trong khi giám sát model im lặng → bật lại, hệ thống chạy tiếp đúng đêm kế tiếp. Từ 06/12, demo mặc định chạy trên nhật ký dạng sổ (chuỗi hồng cầu, pinball loss).

---

## Ghi chú buổi họp (điền sau buổi họp)
- Thầy trả lời:
- Quyết định:
- Việc cần làm tiếp:
