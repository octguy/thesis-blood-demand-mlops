# Tài liệu nền tảng học thuật về MLOps, Giám sát AI Y tế & Hiệu chỉnh Trực tuyến

> Bổ sung bệ đỡ bài báo bình duyệt (tạp chí & hội nghị đầu ngành) cho Chương 2 (Cơ sở lý thuyết) và Chương 3 (Kiến trúc hệ thống MLOps), đi kèm cuốn sách *Designing Machine Learning Systems* ([tài liệu 01](01-tom-tat-sach-DMLS-MLOps.md)) và 23 bài báo dự báo nhu cầu máu ([tài liệu 13](13-tong-quan-dataset-zenodo-va-bai-bao.md), [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md)).
> Cả 5 bài đều là nguồn mở (Open Access), bản PDF lưu cục bộ trong `data/external/papers/` (git bỏ qua).

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới** chưa có ở tài liệu 01–16.

### MLOps & Kiến trúc hệ thống
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Abstraction debt | Nợ trừu tượng hóa | Thiếu giao diện chung rõ ràng giữa các lớp (ví dụ model thống kê và model dùng bảng feature), làm khó thay thế linh kiện |
| Action limits | Giới hạn hành động | Ngưỡng an toàn biên cho hành động của hệ thống (ví dụ lượng đặt không âm, không vượt quá giới hạn bất thường) |
| AI-QI | Artificial Intelligence Quality Improvement | Đơn vị đảm bảo và cải tiến chất lượng mô hình AI trong bệnh viện (đề xuất năm 2022) |
| CACE | Changing Anything Changes Everything | Nguyên lý "đổi một thứ kéo đổi mọi thứ": đổi phân phối 1 feature có thể làm đổi trọng số và hành vi toàn bộ model |
| Catastrophic forgetting | Quên thảm họa | Khi chỉ train lại model trên dữ liệu rất mới mà quên mất quy luật quan trọng đã học trước đó |
| Common-cause / Special-cause variation | Biến thiên thông thường / đặc biệt | Biến thiên thông thường là nhiễu tự nhiên không tránh khỏi; biến thiên đặc biệt là suy giảm bất thường do drift cần báo động |
| Configuration debt | Nợ cấu hình | Lỗi âm thầm tích tụ khi file cấu hình phình to, thiếu kiểm tra tự động và không kiểm soát phiên bản |
| Correction cascade | Chuỗi vá lỗi chồng lớp | Dựng thêm model B để sửa sai cho model A khiến việc cải tiến A sau này có thể làm cả hệ thống tệ đi |
| Glue code / Pipeline jungle | Mã keo dính / rừng đường ống | Quá nhiều code chắp vá để nối dữ liệu vào/ra các gói thư viện rời rạc, rất khó kiểm thử và bảo trì |
| Kubernetes | | Hệ thống điều phối container quy mô lớn trên nhiều máy chủ; thường quá cồng kềnh cho quy mô 1 bệnh viện |
| Right-sized stack | Bộ công cụ đúng cỡ | Chọn công cụ vừa đúng quy mô bài toán (dễ vận hành, ít nợ kỹ thuật) thay vì công cụ quá lớn gây thừa tải |
| Training-serving skew | Lệch giữa lúc train và lúc phục vụ | Khác biệt trong cách tính feature hoặc dữ liệu đầu vào giữa lúc huấn luyện offline và lúc dự báo thật |
| Undeclared consumer | Bên tiêu thụ không khai báo | Hệ thống khác âm thầm đọc file/bảng dự báo của model mà không qua giao diện chuẩn, gây lỗi dây chuyền khi model đổi |
| Warm start | Khởi động có sẵn lịch sử | Nạp sẵn một đoạn sai số/trạng thái ban đầu trước khi chạy thật để bộ hiệu chỉnh hoạt động ngay từ ngày đầu |

### Giám sát thống kê & Hiệu chỉnh trực tuyến
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ACP | Algorithm Change Protocol | Quy trình thay đổi thuật toán do cơ quan quản lý y tế đề xuất để cập nhật mô hình y tế an toàn |
| AI-induced confounding | Nhiễu do chính can thiệp của AI | Khi bác sĩ/kho hành động theo cảnh báo của AI khiến kết quả thật đổi theo, làm sai lệch phép đo độ chính xác sau này |
| CUSUM / EWMA / Shewhart | Cumulative Sum / Exponentially Weighted Moving Average | Các biểu đồ kiểm soát thống kê (SPC) phát hiện dịch chuyển trung bình, phương sai hoặc phần dư theo thời gian |
| Distribution-free | Không phụ thuộc phân phối | Bảo chứng toán học đúng mà không cần giả định dữ liệu tuân theo phân phối chuẩn hay phân phối tham số cụ thể |
| Exchangeability | Tính hoán đổi được | Giả định dữ liệu mới và dữ liệu hiệu chỉnh có cùng phân phối bất kể thứ tự (giả định gốc của conformal prediction tĩnh) |
| GLRT | Generalized Likelihood Ratio Test | Kiểm định tỷ số hợp lý tổng quát dùng để phát hiện điểm gãy trong phân phối có điều kiện |
| Heteroscedasticity | Phương sai thay đổi | Độ ồn của chuỗi lớn ở giai đoạn này nhưng nhỏ ở giai đoạn khác (ví dụ quanh Tết vs ngày thường) |
| Nonconformity score | Điểm lệch không tương thích | Thước đo một điểm dữ liệu mới "lệch" bao xa so với khoảng dự báo của model |
| OOS | Out-of-sample | Đánh giá ngoài tập huấn luyện (trên dữ liệu model chưa từng nhìn thấy) |
| Recalibration | Hiệu chỉnh lại | Điều chỉnh đầu ra/khoảng dự báo của model sẵn có cho khớp thực tế mà không cần huấn luyện lại từ đầu |

### Học thuật & Hội nghị
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| NeurIPS | Conference on Neural Information Processing Systems | Hội nghị khoa học hàng đầu thế giới về học máy và hệ thống AI |

---

## 0. Tóm tắt nhanh: 5 bài báo nền tảng & Vai trò trong khóa luận

| # | Bài báo | Nơi công bố | Đóng góp cốt lõi | Dùng ở đâu trong khóa luận `bloodcast` |
|---|---|---|---|---|
| **M1** | Nhóm Google (2015) — `Sculley` et al. | *NeurIPS* | Nợ kỹ thuật ẩn trong hệ thống ML; code ML chỉ chiếm ~5% hệ thống thật | Chương 1–3: biện minh vì sao cần `validate.py`, `profiles check`, chống lỗi im lặng & kiến trúc gọn |
| **M2** | `Kreuzberger` et al. (2023) | *IEEE Access* 11: 31866–31879 | Định nghĩa chuẩn MLOps, 9 nguyên lý (P1–P9), 9 thành phần (C1–C9), 7 vai trò | Chương 2–3: khung tham chiếu chuẩn để ánh xạ từng thành phần của `bloodcast` và giải thích vì sao bỏ Feast/Kubernetes |
| **M3** | `Feng` et al. (2022) | *npj Digital Medicine* 5:66 | Khung AI-QI cho bệnh viện: giám sát bằng SPC, trễ nhãn, kiểm soát cập nhật an toàn | Chương 2–4: cơ sở học thuật trực tiếp cho cảnh báo SPC 2 tầng, cổng OOS, shadow, và hạn chế trễ nhãn / kiểm duyệt tồn kho |
| **M4** | Romano et al. (2019) | *NeurIPS* (`arXiv:1905.03222`) | `CQR`: đảm bảo độ phủ hữu hạn mẫu + thích nghi độ rộng khoảng | Chương 2–4: cơ sở toán học của `src/bloodcast/ops/calibration.py` |
| **M5** | Gibbs & Candès (2021) | *NeurIPS* (`arXiv:2106.00170`) | `ACI`: giữ độ phủ dài hạn ngay cả khi dữ liệu drift | Chương 2–4: cơ sở biến thể `ACI` thích nghi mức α khi chuỗi nhu cầu máu có xu hướng tăng +43% |

---

## 1. [M1] Nhóm Google (`Sculley` et al., 2015) — Nợ kỹ thuật ẩn trong hệ thống ML

- **Trích dẫn:** `Sculley D. et al. (2015), "Hidden Technical Debt in Machine Learning Systems", NeurIPS 28.`
- **Luận điểm trung tâm:** Trong một hệ thống ML vận hành thật, phần mã huấn luyện/dự báo chỉ là một hộp đen rất nhỏ (~5%); hơn 95% còn lại là hạ tầng thu thập, xác thực dữ liệu, cấu hình, giám sát và phục vụ. Xây và đưa model lên chạy thử thì nhanh, nhưng **nợ kỹ thuật ở cấp hệ thống** tích tụ âm thầm mới là thứ phá hủy hệ thống về lâu dài.
- **Các nguồn nợ kỹ thuật trực tiếp liên quan tới đề tài máu:**
  1. **Rối phụ thuộc dữ liệu & Nguyên lý CACE:** đổi một cột đầu vào kéo đổi hành vi toàn bộ model; giữ các feature gần như vô dụng làm tăng bề mặt lỗi mà lợi ích không đáng kể.
  2. **Rừng đường ống & Mã keo dính:** nối ghép nhiều script rời rạc khiến không kiểm thử được end-to-end và dễ sinh training-serving skew.
  3. **Bên tiêu thụ không khai báo:** hệ thống khác đọc thẳng file nội bộ mà không qua API có hợp đồng.
  4. **Nợ cấu hình:** file cấu hình không có kiểm tra tự động và không kiểm soát chênh lệch rất dễ gây lỗi vận hành âm thầm.
  5. **Ngưỡng cố định trong thế giới thay đổi:** ngưỡng đặt tay nhanh chóng lỗi thời khi dữ liệu trôi; cần kiểm tra **độ lệch dự báo** (prediction bias) và **giới hạn hành động** (action limits) liên tục.
  6. **Nợ kiểm thử dữ liệu & Nợ quản lý quy trình:** nếu dữ liệu thay thế một phần mã nguồn thì dữ liệu bắt buộc phải có kiểm thử tự động; khi mở rộng từ 1 model sang hàng chục model song song (đa chế phẩm × 8 nhóm máu), chi phí quản lý quy trình tăng vọt.
- **Ánh xạ thẳng vào `bloodcast`:**
  - *Đã giải quyết:* `validate.py` + 4 test bất biến (trả nợ kiểm thử dữ liệu); 1 hàm `build_features()` duy nhất (tránh rừng đường ống); `FastAPI` chỉ đọc `mode=ro` (chặn bên tiêu thụ không khai báo); `bloodcast.profiles check` (trả nợ cấu hình giữa bản công khai và bệnh viện); loại bỏ biến thời tiết nhiễu (|r| ≤ 0,09) thay vì nhồi nhét feature; chủ động báo cáo độ lệch thấp −2,9 đến −5,5 đơn vị/ngày của model cây (prediction bias).
  - *Nợ kỹ thuật tự nhận diện trung thực:* **nợ trừu tượng hóa** ở giao diện champion (`FeatureModel` chưa ôm được `ETS` dạng `StatsModel`) và **nợ quản lý quy trình** chưa kiểm thử ở quy mô đa chuỗi/đa chế phẩm.

---

## 2. [M2] `Kreuzberger` et al. (2023) — Định nghĩa & Kiến trúc chuẩn MLOps

- **Trích dẫn:** `Kreuzberger D., Kühl N., Hirschl S. (2023), "Machine Learning Operations (MLOps): Overview, Definition, and Architecture", IEEE Access 11: 31866–31879, DOI 10.1109/ACCESS.2023.3262138 (arXiv:2205.02302).`
- **Phương pháp:** Nghiên cứu hỗn hợp gồm tổng quan hệ thống **27 bài báo bình duyệt** (sàng lọc từ 1.864 bài), rà soát **11 nhóm công cụ MLOps** và phỏng vấn bán cấu trúc **8 chuyên gia thực chiến**.
- **Định nghĩa chuẩn hóa (dùng cho Chương 2):** MLOps là một thực hành kỹ nghệ kết hợp **Học máy (ML)**, **Kỹ nghệ phần mềm / DevOps** và **Kỹ nghệ dữ liệu (Data Engineering)** nhằm tự động hóa và vận hành trọn vòng đời sản phẩm ML, thu hẹp khoảng cách giữa phát triển (Dev) và vận hành (Ops).
- **9 nguyên lý (P1–P9) & 9 thành phần kỹ thuật (C1–C9) ánh xạ trực tiếp sang `bloodcast`:**

| Thành phần chuẩn (`Kreuzberger` 2023) | Nguyên lý gắn kèm | Hiện thực hóa Đúng cỡ trong `bloodcast` |
|---|---|---|
| **C1. CI/CD** | P1, P6, P9 | GitHub Actions: 107 test tự động, kiểm tra quyền riêng tư, quét bí mật, lint, build Docker + quét lỗ hổng Trivy |
| **C2. Kho mã nguồn** | P4, P5 | Git + pre-commit hook `.githooks/` chặn commit dữ liệu nhạy cảm |
| **C3. Điều phối luồng (Orchestration)** | P2, P3, P6 | Prefect (`flows.py`), lịch chạy hằng đêm với `limit=1` bảo toàn nhân quả thời gian |
| **C4. Kho feature (Feature Store)** | P3, P4 | Gọn nhẹ bằng 1 hàm `build_features()` dùng chung khi train và phục vụ *(không dựng Feast vì quy mô 1 bệnh viện chỉ vài nghìn dòng/năm)* |
| **C5. Hạ tầng huấn luyện** | P6 | Container CPU chạy tại chỗ (`docker-compose.yml`, cố định 1 luồng) đáp ứng bảo mật y tế, không cần Kubernetes |
| **C6. Model Registry** | P3, P4 | MLflow Model Registry với alias `@champion` / `@challenger`, rollback trong 1 thao tác |
| **C7. Kho metadata & lineage** | P4, P7 | MLflow (SHA-256 dữ liệu gốc, `git_commit`, metric) + 6 bảng trạng thái SQLite nguyên tử |
| **C8. Phục vụ mô hình (Serving)** | P1 | Phục vụ theo lô hằng đêm qua FastAPI chỉ đọc (`mode=ro`) + giao diện Streamlit |
| **C9. Giám sát (Monitoring)** | P8, P9 | 2 lớp độc lập: giám sát nội bộ (SPC 2 tầng + PSI) & giám sát hạ tầng bên ngoài (Prometheus + Grafana bắt `NightlyRunMissing`) |

- **3 nhóm thách thức mở bài chỉ ra:** thách thức tổ chức (tư duy rời rạc giữa nghiên cứu và vận hành), thách thức hệ thống ML (ước lượng tài nguyên khi dữ liệu biến động), và thách thức vận hành (quản trị nhiều phiên bản artifact và truy vết lỗi khi hỏng giao nhau giữa ML và hạ tầng).

---

## 3. [M3] `Feng` et al. (2022) — Giám sát & Cập nhật liên tục AI trong Bệnh viện (AI-QI)

- **Trích dẫn:** `Feng J. et al. (2022), "Clinical artificial intelligence quality improvement: towards continual monitoring and updating of AI algorithms in healthcare", npj Digital Medicine 5:66, DOI 10.1038/s41746-022-00611-y.`
- **Ý tưởng cốt lõi:** Môi trường bệnh viện luôn biến động (cơ cấu bệnh nhân, phác đồ, dịch bệnh như COVID-19) nên mọi mô hình "khóa cứng" sau phê duyệt đều sẽ suy giảm theo thời gian. Tác giả đề xuất mô hình đơn vị **AI-QI** (Cải tiến Chất lượng AI lâm sàng) kế thừa trực tiếp công cụ **Kiểm soát Quy trình Thống kê (SPC)** vốn quen thuộc trong quản lý chất lượng bệnh viện.
- **Ba trục giám sát bằng biểu đồ kiểm soát (Bảng 1 của bài):**
  1. **Phân phối biên của nhãn Y:** biểu đồ Shewhart, CUSUM, EWMA theo dõi trung bình, phương sai, tỷ lệ thiếu (nếu có mùa vụ thì giám sát phần dư sau khi trừ yếu tố đã biết).
  2. **Phân phối biên của đầu vào X:** cực hữu ích khi **nhãn thật bị trễ** (giống vai trò cảnh báo sớm của PSI trong `bloodcast`). Bài cũng lưu ý không diễn giải quá tay sự dịch chuyển của độ quan trọng biến (như SHAP) thành drift của quan hệ Y | X.
  3. **Quan hệ có điều kiện Y | X:** giám sát trực tiếp sai số dự báo và kiểm định điểm gãy (GLRT, biến động phần dư) để phân biệt **biến thiên thông thường** (common-cause) với **biến thiên đặc biệt** (special-cause).
- **Hai thách thức đặc thù y tế khớp trực diện với bài toán kho máu:**
  - **Độ trễ nhãn thật (label latency):** trong kho máu, túi xuất có thể trả về sau 1–3 ngày hoặc sổ giấy số hóa trễ theo tuần; khi đó cần chỉ số đại diện ngắn hạn hoặc giám sát X.
  - **Nhiễu do chính can thiệp của AI (AI-induced confounding):** khi kho đặt máu theo dự báo, những ngày thiếu máu làm **kiểm duyệt nhu cầu** (censored demand) khiến sai số quan sát bị méo.
- **Kiểm soát cập nhật mô hình an toàn (Bảng 2 của bài):**
  - Cảnh báo mạnh: cập nhật liên tục thiếu kiểm định có thể làm **tệ hơn** mô hình cũ hoặc gây **quên thảm họa** (chỉ học đoạn mới quá ngắn).
  - Trong môi trường y tế nơi tốc độ sinh dữ liệu chậm (vài trăm–vài nghìn quan sát/năm), **cập nhật gọn nhẹ như hiệu chỉnh lại (recalibration)** thường ổn định và hiệu quả hơn liên tục huấn luyện lại mô hình quá phức tạp — và mọi bản cập nhật cần qua **quy trình kiểm duyệt trước khi thay thế** (theo nguyên tắc ACP: thử nghiệm giả thuyết trực tuyến / kiểm định ngoài mẫu).
- **Ánh xạ thẳng vào `bloodcast`:**
  - Tách **biến thiên thông thường vs đặc biệt** bằng cảnh báo SPC 2 tầng (`WARNING` kích train rẻ có cổng chặn vs `CRITICAL` vượt ngưỡng bootstrap mới gọi người) → giảm từ 104 báo động giả xuống còn 1 `CRITICAL`/năm.
  - Kết hợp **hiệu chỉnh nhẹ hằng đêm (`CQR`)** với **retrain chu kỳ dài (90 ngày) có cổng OOS + chạy shadow 14 ngày** khớp hoàn toàn khuyến nghị của `Feng` et al. (2022).

---

## 4. [M4] Romano et al. (2019) & [M5] Gibbs & Candès (2021) — Nền tảng toán học cho Tầng Hiệu chỉnh Khoảng Dự báo

- **`CQR` — `Romano Y., Patterson E., Candès E.J. (2019), "Conformalized Quantile Regression", NeurIPS (arXiv:1905.03222)`:**
  - *Vấn đề giải quyết:* Hồi quy phân vị bằng cây hoặc mạng neural thường cho khoảng dự báo quá hẹp ngoài mẫu (như trên Zenodo năm 2018 khoảng 80% gốc chỉ phủ 67,0%), còn conformal prediction cổ điển lại cho khoảng độ rộng cố định không thích nghi với phương sai thay đổi (heteroscedasticity).
  - *Cơ chế:* Tính **điểm lệch không tương thích** hai phía trên tập hiệu chỉnh độc lập: `s = max(lower − y, y − upper)`, lấy phân vị hữu hạn mẫu mức `(1 − α)(1 + 1/n)` làm lượng nới `Q`, rồi xuất khoảng `[lower − Q, upper + Q]`.
  - *Đảm bảo lý thuyết:* Đạt độ phủ biên ≥ 1 − α **không phụ thuộc phân phối** (distribution-free) trong hữu hạn mẫu dưới giả định dữ liệu hoán đổi được (exchangeability).
- **`ACI` — `Gibbs I., Candès E.J. (2021), "Adaptive Conformal Inference Under Distribution Shift", NeurIPS (arXiv:2106.00170)`:**
  - *Vấn đề giải quyết:* Dữ liệu chuỗi thời gian thực tế có drift (như nhu cầu tiểu cầu Zenodo tăng +43% trong 4 năm) **vi phạm giả định hoán đổi được** của `CQR` tĩnh.
  - *Cơ chế:* Cập nhật trực tuyến mức lỗi mục tiêu theo bước học γ: `α_mới = α_cũ + γ · (α_mục_tiêu − err)`, trong đó `err = 1` nếu nhãn thật rơi ngoài khoảng phục vụ.
  - *Đảm bảo lý thuyết:* Trong dài hạn trên chuỗi phân phối dịch chuyển tùy ý, tỷ lệ phủ trung bình hội tụ về đúng 1 − α mục tiêu.
- **Ánh xạ vào `src/bloodcast/ops/calibration.py`:**
  - Hiện thực hóa `CQR` cửa sổ trượt 56 ngày (chọn trên lưới 25 cấu hình ở năm Dev 2018, kéo độ phủ từ 67,0% lên 79,7% và giảm pinball từ 4,21 xuống 4,11) kèm tùy chọn `ACI` (γ > 0) và nguyên tắc **tách lớp** (hiệu chỉnh chỉ chạm khoảng phục vụ, không làm xáo trộn cổng chọn model).
  - *Giới hạn đã kiểm chứng thực nghiệm:* `CQR`/`ACI` nới đối xứng hai biên nên **không sửa được độ lệch trung vị** (−2,9 đến −5,5 đơn vị/ngày) của mô hình cây trên xu hướng tăng; bước khởi động (warm start) cần chọn trên tập độc lập để tránh nới quá tay đầu giai đoạn phục vụ.

---

## 5. Gợi ý cách trích dẫn 5 bài này trong báo cáo khóa luận

- **Chương 1 (Đặt vấn đề):** Dùng **`Sculley` 2015** (code ML chỉ là phần nhỏ; nợ kỹ thuật làm hỏng hệ thống) + **Maynard 2023 & Quinn 2019** (92/93 bài máu dừng ở offline, 1 bài chạy thật chỉ là script Cerner) để chứng minh lý do làm khóa luận MLOps.
- **Chương 2 (Cơ sở lý thuyết):** Dùng **`Kreuzberger` 2023** cho định nghĩa chuẩn, 9 nguyên lý và kiến trúc tham chiếu MLOps; dùng **`Feng` 2022** cho khung giám sát SPC và cập nhật an toàn trong bệnh viện; dùng **Romano 2019** và **Gibbs & Candès 2021** cho công thức hiệu chỉnh khoảng dự báo.
- **Chương 3 (Thiết kế hệ thống):** Dùng bảng ánh xạ C1–C9 của **`Kreuzberger` 2023** để biện minh *right-sized stack* (tại sao `Prefect + SQLite + MLflow + Docker Compose` đáp ứng đủ 9 thành phần mà không thừa tải như Kubernetes/Feast).
- **Chương 4 & 5 (Đánh giá & Hạn chế):** Dùng phân loại nợ kỹ thuật của **`Sculley` 2015** (abstraction debt, nợ quản lý quy trình) và hai thách thức y tế của **`Feng` 2022** (label latency, AI-induced confounding) để phân tích trung thực các điểm nghẽn khi mở rộng từ demo tiểu cầu Zenodo sang bệnh viện đa chế phẩm.
