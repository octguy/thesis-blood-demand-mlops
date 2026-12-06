# Nhật ký làm việc

> Ghi lại **đã làm gì, phát hiện gì, sửa gì và vì sao**, để sau này đọc lại vẫn hiểu.
> Mới nhất ở trên cùng. Mỗi mục ghi kèm commit liên quan (xem chi tiết bằng `git show <mã commit>`).
> Claude cập nhật file này sau mỗi lần làm việc.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–05 và file báo cáo họp không nhắc lại.

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Claude Artifact | | Trang web riêng tư trên claude.ai do Claude tạo, dùng để lưu bộ slide; mở bằng link, tải về được PowerPoint/PDF |
| Commit message | | Dòng mô tả đi kèm mỗi commit, cho biết commit đó thay đổi gì |
| Conventional Commits | | Quy ước viết commit message dạng `loại(phạm vi): mô tả`, ví dụ `docs(notes): add guide` |
| Force push | | Ghi đè lịch sử commit trên GitHub bằng lịch sử ở máy mình. Nguy hiểm nếu người khác đã lấy code về |
| Private / Public repo | | Repo riêng tư (chỉ người được mời mới xem được) / công khai (ai cũng xem được) |
| Skill | | Bộ hướng dẫn + script đóng gói sẵn để Claude làm một việc lặp lại theo cùng một cách |
| Speaker notes | | Ghi chú lời nói đi kèm từng slide, chỉ người trình bày thấy |
| Timeout | | Trang web không trả lời trong thời gian chờ cho phép nên bị bỏ qua |
| Virtual environment / `.venv` | | Môi trường Python riêng của dự án, cài thư viện vào đây để không ảnh hưởng máy |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| matplotlib | Thư viện Python để vẽ biểu đồ |

---

## 06/12/2026 (Thứ 7)

### Bảng yếu tố bên ngoài toàn số cho model (branch `feat/external-factors-hcmc`)
- **Làm:** nhóm yêu cầu dữ liệu cào về phải ở dạng định lượng (0/1, chuẩn hóa, hoặc số thực tế). Thêm `src/bloodcast/external/numeric.py`, chạy cuối bước `build`, tạo `factors_hcmc_daily_numeric.csv` (3.993 ngày × 81 cột, toàn số) và data dictionary giải thích từng cột.
- **Phát hiện:** bảng chính còn 2 cột chữ; số bài báo phụ thuộc tổng số bài trong ngày (109–1.505); số ca sốt xuất huyết thiếu 54% số ngày mà không có cờ; 2 cột thời tiết trống 100%; chưa có cờ sáp nhập 2025.
- **Sửa và vì sao:**
  - Cột chữ → cờ 0/1 theo loại lễ và theo mức giãn cách.
  - Số bài → số bài trên 1.000 bài (7 ngày) và z-score so với 365 ngày trước, để so sánh được giữa các thời kỳ.
  - Chỗ thiếu vẫn để trống nhưng có missing indicator, không tự bịa số; chỉ điền 0 cho COVID trước 2020 (chắc chắn bằng 0).
  - Thêm `hcmc_merged_2025`.
  - Test kiểm tra mọi cột là số và không leakage (sửa ngày cuối không làm đổi các ngày trước). 25 test qua.
- **Chưa chắc:** z-score cửa sổ 365 ngày và tỉ lệ 7 ngày là lựa chọn hợp lý nhưng chưa thử trên model; scaling và lag để dành cho pipeline model vì phải tính trên tập train.
- **Commit:** `b6512a6`; tài liệu 11 mục 5.1.

### Thu thập dữ liệu yếu tố bên ngoài TP.HCM (branch `feat/external-factors-hcmc`)
- **Làm:** theo đề xuất "pipeline thu thập tin tức" của nhóm, viết `src/bloodcast/external/` thu thập các yếu tố bên ngoài ảnh hưởng cung – cầu máu ở TP.HCM từ 2016:
  - thời tiết (Meteostat, trạm Tân Sơn Nhất)
  - ngày lễ, Tết
  - COVID-19 (WHO toàn quốc, 6 mốc giãn cách TP.HCM đã đối chiếu nguồn)
  - danh mục 1,67 triệu bài Tuổi Trẻ + Thanh Niên phân loại 7 chủ đề
  - số ca sốt xuất huyết TP.HCM theo tuần trích từ 1.180 bài

  Kết quả gộp thành `reports/external-factors-hcmc/factors_hcmc_daily.csv`. Mô tả đầy đủ cho báo cáo: [tài liệu 11](notes/11-yeu-to-ben-ngoai-tphcm.md).
- **Phát hiện:**
  - Không có nguồn mở nào có số ca sốt xuất huyết TP.HCM theo tuần cho 2016–2026 (OpenDengue chỉ đến 2010) → phải trích từ báo. Dù vậy vẫn **thiếu 59% số tuần**, vì báo chỉ đưa tin khi dịch tăng.
  - Cách HCDC đánh số tuần không cố định giữa các năm.
  - TP.HCM sáp nhập từ 01/07/2025 → điểm gãy trong số liệu.
  - Số bài về sốt xuất huyết và COVID đạt đỉnh đúng các đợt dịch → chỉ số tin tức có ý nghĩa.
- **Sửa:**
  - Open-Meteo bị loại vì robots.txt của API cấm chương trình tự động. Định coi là API công khai để bỏ qua kiểm tra nhưng hệ thống không cho phép → hoàn tác, chuyển sang Meteostat.
  - Mốc thời gian sitemap thiếu một phần múi giờ → đổi về giờ Việt Nam.
  - Bộ trích số sốt xuất huyết qua 3 vòng chấm tay: **57% → 77% → 97%** (mẫu mới mỗi vòng).
  - Lọc bài sốt xuất huyết theo từng câu thay vì theo tiêu đề.
- **Chưa chắc chắn:** độ chính xác 97% chỉ trên 30 số; phân loại chủ đề chưa đo precision; số liệu tai nạn giao thông trích ra chưa dùng được (khoảng 50% sai); thời tiết thiếu 64% số ngày có lượng mưa.

## 29/11/2026 (Chủ nhật)

### Phiên bản 3: vận hành hệ thống (registry, dự báo mỗi đêm, giám sát, tự train lại, API)
- **Làm:** thư mục `src/bloodcast/ops/`: kho vận hành SQLite, model registry trên MLflow (alias champion/challenger), giám sát (chi phí, tỷ lệ đủ hàng, PSI), cảnh báo, train lại theo lịch hoặc khi hiệu suất xấu, quality gate, shadow 14 ngày, promote/reject. API FastAPI chỉ đọc. Mô phỏng vận hành cả năm 2019 cho 2 kịch bản: dữ liệu thật và nhu cầu tăng 40% từ tháng 7 (giả lập). Thêm 4 test (tổng 18). Mô tả cho báo cáo: [tài liệu 10](notes/10-van-hanh-v3.md).
- **Kết quả:** năm bình thường, hệ thống không thay model (4 challenger đều bị reject) → đúng, vì không có lợi. Kịch bản nhu cầu tăng 40%: tự phát hiện sau 3 tuần, đổi model ngày 30/08, chi phí nửa cuối năm thấp hơn **26%** so với giữ model cũ.
- **Phát hiện và sửa:**
  - Lần chạy đầu bị **báo động giả quá nhiều**: 104 cảnh báo CRITICAL, train lại mỗi 2 tuần. Nguyên nhân: PSI 28 ngày quá nhiễu, cảnh báo lặp lại mỗi ngày, drift được phép kích hoạt train lại. Đã sửa: PSI 56 ngày; mỗi sự cố báo 1 lần; chỉ hiệu suất thật kích hoạt train lại. Còn 9 cảnh báo.
  - MLflow 3 không lưu được model gradient boosting bằng định dạng mặc định `skops` → chuyển sang `cloudpickle`.
  - Thiếu tên model trong cấu hình làm lỗi lần chạy đầu → đã thêm.
  - Hàm tạo feature giờ giữ lại dòng chưa có nhu cầu (ngày cần dự báo); kết quả v1, v2 không đổi.
  - Khi push thì gặp commit mới của bạn cùng nhóm (tài liệu 09 lộ trình học) → đặt commit của mình lên sau, đổi tài liệu v3 thành số **10** để không trùng, gộp nhật ký giữ cả hai mục.
  - Sau khi gộp, mã commit ghi trong báo cáo không còn tồn tại trên GitHub → sửa cách ghi vết: lấy **commit gần nhất có thay đổi code** thay vì commit hiện tại, chạy lại 2 kịch bản (kết quả giống hệt).
- **Chưa chắc chắn:** độ trễ phản ứng khoảng 2 tháng, phụ thuộc ngưỡng và độ dài shadow (chọn theo kinh nghiệm); kịch bản drift là giả lập.

### Lộ trình học theo kết quả quiz — [tài liệu 09](notes/09-lo-trinh-hoc-ML-MLOps.md)
- **Làm:** Thịnh làm quiz đầu vào 22 câu, được 13/22 (hạ tầng 9/10, dữ liệu và model 1/8). Viết tài liệu 09: kết quả từng module, phân vai, thứ tự học, và điều kiện hoàn thành gắn với code trong repo.
- **Phát hiện:**
  - Hai câu trả lời sai (lag 12, cách chia train/test cho chuỗi thời gian) nguy hiểm hơn các câu "Chưa biết", vì mình tưởng là đúng. Câu chia train/test chính là lỗi đã chỉ ra ở luận văn tham khảo.
  - Pipeline **chưa có ETS và SARIMA**, dù findings.md hứa dùng làm baseline.
  - Đề cương `DC KLTN0127` là đề tài cũ (mạng xã hội học tập). Người dùng xác nhận đề tài đã chính thức đổi sang dự báo nhu cầu máu.
- **Điều chỉnh so với lộ trình gốc:** nhóm chỉ cần **hiểu**, phần xây dựng do Claude làm. Vì vậy mọi điều kiện "Xong khi" đổi từ "tự làm được X" thành "giải thích được X trong repo".
- **Chưa chắc chắn:** chưa có kết quả quiz của bạn cùng nhóm nên chưa chốt ai phụ trách dữ liệu và model. Không có Python trong môi trường lần này nên không chạy được script `check_glossary.py`; phần thuật ngữ được kiểm tra thủ công bằng grep.

### Pipeline phiên bản 2: ngày lễ, đặt hàng theo phân vị, chạy thêm dữ liệu Malaysia
- **Làm:** thêm feature ngày lễ (lịch nghỉ Trung Quốc trong `configs/holidays_cn.yaml`), model dự báo phân vị để đặt hàng, chọn phân vị trên năm validation 2018, chạy cùng pipeline trên dữ liệu Malaysia bằng `configs/malaysia.yaml`. Thêm 6 test (tổng 14). Mô tả cho báo cáo: [tài liệu 08](notes/08-pipeline-v2.md).
- **Kết quả (năm 2019):** chi phí đặt hàng giảm **18,3%** so với phương án tốt nhất của v1 (5.612 → 4.583/ngày), số ngày thiếu giảm từ 172 xuống 113. Feature ngày lễ chỉ cải thiện sai số khoảng 2%. → Đổi chính sách đặt hàng quan trọng hơn đổi model.
- **Phát hiện:** model phân vị bị "đặt hụt": nhắm 0,71 nhưng chỉ đủ hàng 62% số ngày; phân vị rẻ nhất trên năm 2018 là 0,80. Trên dữ liệu Malaysia, "cùng thứ tuần trước" mạnh hơn "hôm qua" (ngược với tiểu cầu), gradient boosting tốt nhất (MASE ~0,65).
- **Kiểm tra:** chạy lại cấu hình v1 bằng code v2 cho kết quả giống hệt (lệch 0), nên giữ nguyên báo cáo v1. Báo cáo v2 nằm riêng ở `reports/zenodo-platelet-v2/`.
- **Chưa chắc chắn:** lịch nghỉ lễ Trung Quốc là giả định, vì chưa xác nhận dữ liệu đến từ Trung Quốc; chi phí tính theo ngày, không mang tồn kho sang hôm sau.

### Dựng pipeline phiên bản 1 trên dữ liệu Zenodo
- **Làm:** package `src/bloodcast/` gồm 6 bước: ingest → kiểm tra dữ liệu → feature → backtest → đánh giá → báo cáo. Cấu hình ở `configs/zenodo.yaml`, kết quả tự sinh ở `reports/zenodo-platelet/`, mọi lần chạy ghi lên MLflow (`mlflow.db`, không commit). 8 test tự động, trong đó 4 test chứng minh feature không dùng thông tin tương lai. Mô tả chi tiết cho báo cáo: [tài liệu 07](notes/07-pipeline-v1.md).
- **Phát hiện về dữ liệu:** lần chạy đầu, pipeline **tự dừng** vì ngày dựng lại không khớp cột tháng. Nguyên nhân: cột thứ trong tuần trong file bị đặt tên lệch một ngày, và thiếu ngày 01/03/2019. Đã sửa cách dựng ngày (bắt đầu 01/01/2016), điền ngày thiếu và loại ngày đó khỏi đánh giá. Biểu đồ còn cho thấy nhu cầu tụt mạnh đúng dịp Tết Nguyên Đán 2019 → càng chắc dữ liệu từ Trung Quốc.
- **Kết quả (năm 2019):** gradient boosting chính xác nhất (MAE 15,4, tốt hơn naive khoảng 9%), nhưng hay dự báo thấp nên chi phí đặt hàng lại cao hơn trung bình 7 ngày. Chuỗi cấp cứu (hơn nửa số ngày bằng 0) khó dự báo.
- **Sửa:**
  - Dùng gradient boosting của scikit-learn thay LightGBM, vì LightGBM trên macOS cần cài `libomp` vào hệ thống.
  - Thời tiết của ngày thiếu làm mất thêm một ngày test → điền bằng thời tiết hôm trước.
  - Sửa câu sai về ngày bắt đầu dữ liệu trong tài liệu 03.
- **Việc tiếp theo đề xuất:** đặt hàng theo phân vị ~71% thay vì trung bình, thêm feature Tết, thêm ETS/SARIMA, chạy thử trên dữ liệu Malaysia.

### Xác định ý nghĩa cột D1, D2 của bộ dữ liệu Zenodo
- **Làm:** đọc metadata Zenodo (không có mô tả hay link bài báo), tìm tóm tắt bài báo trên mạng, đọc code đi kèm (chỉ đọc, không chạy).
- **Phát hiện:** bài báo về đặt mua **tiểu cầu** với 2 loại nhu cầu: cấp cứu (ưu tiên) và thường. Code xác nhận `D1` được đáp ứng trước và bị phạt nặng hơn khi thiếu (1000 so với 500; dư bị phạt 200) → **`D1` = tiểu cầu cấp cứu, `D2` = tiểu cầu thường**.
- **Ý nghĩa:** bộ Zenodo trở thành ứng viên **dữ liệu chính** trong lúc chờ dữ liệu bệnh viện: thật, theo ngày, 4 năm, đúng chế phẩm khó nhất, có sẵn chi phí để mô phỏng tồn kho.
- **Chưa chắc chắn:** tên bệnh viện (nhiều khả năng ở Trung Quốc vì code chú thích tiếng Trung), tạp chí đăng bài; chưa đọc được bản đầy đủ của bài báo.
- **Quyết định của người dùng:** giữ file Madhya Pradesh trên máy (đã nằm trong `data/`, không bị commit), không xóa.

### Mở 2 file dữ liệu cấp phát máu
- **Làm:** tải về `data/external/` (không commit) và kiểm tra file Excel Madhya Pradesh (GitHub) và file zip trên Zenodo. Kết quả chi tiết ở [tài liệu 03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Phát hiện — file Madhya Pradesh:** dữ liệu thật, gộp được theo ngày (211 ngày, ~17 túi/ngày, gần hết là hồng cầu), **nhưng có họ tên và mã bệnh nhân thật** bị công khai trái phép → **không dùng**. Khi kiểm tra chỉ in số liệu tổng hợp, không ghi thông tin bệnh nhân vào tài liệu nào.
- **Phát hiện — file Zenodo:** nhu cầu máu thật theo ngày, 1.460 ngày (2016–2019), có thời tiết và lịch, không có thông tin bệnh nhân, giấy phép CC BY 4.0 → **dùng được**. Chưa biết bệnh viện nào và 2 cột nhu cầu `D1`, `D2` là gì; không tìm thấy bài báo gốc.
- **Thêm:** cài `openpyxl` vào `.venv` để đọc file Excel.

### Lập danh sách dữ liệu cần xin bệnh viện
- **Làm:** tài liệu [06](notes/06-danh-sach-du-lieu-can-xin.md): các trường dữ liệu cần xin, chia 3 mức ưu tiên (mức 1: ngày, chế phẩm, nhóm máu, số đơn vị xuất là đủ làm đề tài), kèm câu hỏi nên hỏi thêm và lưu ý pháp lý.
- **Lý do:** nhóm có người quen làm ở khoa Máu của một bệnh viện, cần danh sách rõ ràng để hỏi.
- **Lưu ý:** chỉ xin số liệu tổng hợp theo ngày, không xin thông tin bệnh nhân; vẫn cần bệnh viện đồng ý trước khi dùng cho khóa luận.

### Tìm dữ liệu máu cấp phát (blood issues)
- **Làm:** tìm riêng dữ liệu số đơn vị máu **cấp phát** cho bệnh viện (gần với nhu cầu hơn số lượt hiến): web, GitHub, Zenodo, cơ quan máu của Anh, Úc, Hồng Kông, Việt Nam. Kết quả ghi ở [tài liệu 03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Phát hiện:**
  - Gần bài toán nhất: file Excel trên GitHub về yêu cầu và cấp phát máu ở các bệnh viện bang Madhya Pradesh (Ấn Độ), 12/2025–7/2026. README nói là dữ liệu thật, nhưng là project sinh viên, không ghi nguồn gốc, không có giấy phép, chỉ khoảng 8 tháng.
  - Một file zip trên Zenodo đi kèm nghiên cứu về đặt mua máu (CC BY 4.0), trang không mô tả nội dung.
  - Úc chỉ công bố số liệu theo năm; Anh, Hồng Kông, Việt Nam không có bảng dữ liệu công khai.
- **Chưa làm:** chưa tải và mở 2 file trên để kiểm tra, chờ người dùng đồng ý tải. Trang của Cơ quan Máu quốc gia Úc bị timeout khi đọc.

### Viết hướng dẫn xin quyền MIMIC-IV — `80adcc3`
- **Làm:** tài liệu [05](notes/05-huong-dan-xin-quyen-mimic-iv.md): 4 bước (tài khoản PhysioNet → khóa CITI → nộp đơn credentialing → ký DUA, tải dữ liệu), cách tính nhu cầu máu theo ngày từ bảng `inputevents`.
- **Kiểm tra:** đọc trực tiếp trang PhysioNet: bản mới nhất là **MIMIC-IV v3.1** (10/2024), yêu cầu khóa CITI *Data or Specimens Only Research*, nộp completion report chứ không phải certificate.
- **Chưa chắc chắn:** trang không ghi các trường của đơn credentialing và thời gian duyệt → trong tài liệu ghi là ước tính. Các `itemid` của chế phẩm máu lấy theo các nghiên cứu trước, phải đối chiếu lại với `d_items` khi có dữ liệu.
- **Lưu ý quan trọng:** DUA cấm chia sẻ dữ liệu, nên không đưa dữ liệu MIMIC dạng từng dòng cho công cụ AI (kể cả Claude).

### Tải và xem thử dữ liệu hiến máu Malaysia — `e0d0e45`
- **Làm:** tải 2 file CSV từ data.gov.my về `data/external/malaysia/` (không commit), viết script [`notebooks/01_eda_malaysia_donations.py`](../notebooks/01_eda_malaysia_donations.py), vẽ [biểu đồ tổng quan](figures/malaysia_donations_overview.png). Tạo `.venv` và `requirements.txt` (pandas, matplotlib).
- **Phát hiện:**
  - Dữ liệu theo ngày từ 01/01/2006 đến 28/11/2026, không thiếu ngày nào; có bản theo 13 bang.
  - Chủ nhật đông nhất (~2.100 lượt), thứ Hai và thứ Sáu thấp nhất (~870–900).
  - 6 ngày bằng 0 đều là ngày lễ (Tết Nguyên Đán, bầu cử, Hari Raya) → giống hiệu ứng Tết ở Việt Nam.
  - COVID-19 (3–5/2020) làm số lượt giảm mạnh → dùng thử phát hiện drift được.
- **Hạn chế:** đây là số lượt **hiến** (nguồn cung), không phải số máu bệnh viện **dùng** (nhu cầu). Chỉ dùng để dựng và thử pipeline.

### Tìm dataset nhu cầu máu công khai — `b417f16`
- **Làm:** tìm trên web, Kaggle, GitHub, trang các bộ y tế; đọc phần công bố dữ liệu của các paper.
- **Phát hiện:** **không có** bộ dữ liệu thật nào về nhu cầu máu của bệnh viện được công khai. Các nghiên cứu dùng dữ liệu thật (Stanford, Canada, Aachen) không công bố vì có thông tin bệnh nhân. Dùng được: dữ liệu hiến máu Malaysia (thật, mở), MIMIC-IV (thật, phải xin quyền), vài bộ trên Kaggle/GitHub (giả lập hoặc không rõ nguồn gốc).
- **Quyết định:** dựng pipeline trên dữ liệu Malaysia + dữ liệu giả lập; đăng ký MIMIC-IV làm phương án dự phòng. Ghi vào tài liệu [03, mục 3.6](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md).
- **Không đọc được:** bài báo Ghana (Twumasi 2022), trang JMIR và MDPI chặn truy cập tự động → chưa kiểm tra được phần dữ liệu của các bài này.

### Làm slide cho buổi báo cáo 02/12 — `e24da8c`
- **Làm:** bộ 12 slide trên Claude Artifact: [MLOps dự báo nhu cầu máu — Báo cáo 02/12](https://claude.ai/artifact/SQHfx269Mqp8aFVz4EY5gn). Mỗi slide có speaker notes để đọc theo khi trình bày. Link được ghi trong [file báo cáo họp](meetings/2026-12-02-bao-cao-thu-4.md).
- **Theo yêu cầu:** chỉ trình bày những gì đã tìm hiểu (bài toán + quy trình MLOps + hướng giải quyết + kế hoạch), không chuẩn bị phần đối đáp.
- **Còn thiếu:** tên 2 sinh viên và tên thầy ở slide bìa đang để trống. Claude chưa xem được slide hiển thị thật (trình duyệt chưa đăng nhập claude.ai), nên cần mở xem lại một lượt.

### Thêm CLAUDE.md và quy ước commit — `66e605c`
- **Làm:** file [CLAUDE.md](../CLAUDE.md) ở gốc repo, Claude Code tự đọc mỗi lần mở dự án. Quy định: tự commit và push sau mỗi thay đổi, không hỏi lại; commit message tiếng Anh theo Conventional Commits; không force push hay xóa branch khi chưa hỏi; không commit dữ liệu.

### Đổi cách giải thích thuật ngữ (lần cuối) — `f4fc336`, `4f3d539`
- **Diễn biến:** cách trình bày thuật ngữ đã đổi 3 lần theo góp ý:
  1. Mỗi tài liệu có bảng đầy đủ ở đầu → lặp lại nhiều.
  2. Gom vào một file chung `00-thuat-ngu.md` → phải chuyển qua lại giữa các file, mất công.
  3. **Hiện tại:** mỗi tài liệu có bảng ở đầu nhưng **chỉ gồm từ mới**, từ đã giải thích ở tài liệu trước không nhắc lại. Đã xóa file chung.
- **Cách chia:** script tìm tài liệu đầu tiên có nhắc đến mỗi từ, đặt từ đó vào tài liệu ấy. Kết quả: 01 có 203 từ, 02 có 51, 03 có 49, 04 có 41, báo cáo họp có 2.
- **Công cụ:** skill `glossary-sync` (trong `.claude/skills/`) với 2 script: `check_glossary.py` báo từ còn thiếu hoặc bị lặp, `sort_glossary.py` xếp bảng theo A–Z. Claude tự chạy, người dùng không cần làm gì.

---

## 28/11/2026 (Thứ 7)

### Khởi tạo repo — `dc3e351`
- **Làm:** tạo cấu trúc thư mục (xem [README](../README.md)), `.gitignore` chặn `data/` và `models/`, tạo repo **private** `octguy/thesis-blood-demand-mlops` trên GitHub.
- **Sửa:** commit đầu tiên ban đầu viết bằng tiếng Việt → viết lại bằng tiếng Anh và force push (repo còn mới, chưa ai lấy code nên an toàn).
- **Lưu ý:** repo có PDF sách O'Reilly và luận văn của người khác (có bản quyền) → **không được chuyển repo sang public**.

### Kiểm tra lại bảng thuật ngữ
- **Phát hiện và sửa:**
  - 109 dòng sai thứ tự A–Z do lỗi chèn của script lần trước → viết script sắp xếp, xếp lại toàn bộ.
  - Một số giải thích dùng từ chưa được giải thích (CSDL, server, attention, PyTorch, scikit-learn, HTML) → viết lại hoặc bổ sung từ đó.
  - Script kiểm tra ban đầu cắt nhầm từ tiếng Việt có dấu ("thuyết" thành "thuy") và báo nhầm từ tiếng Việt không dấu ("giai", "doanh") → sửa cách tách từ, thêm danh sách bỏ qua.

### Viết tài liệu quy trình MLOps chi tiết — tài liệu [04](notes/04-quy-trinh-mlops-chi-tiet.md)
- **Lý do:** tài liệu 01 tóm tắt cả cuốn sách, nhưng yêu cầu là **quy trình** MLOps → viết riêng 10 bước (B1–B10), mỗi bước có việc cần làm, đầu ra, điều kiện hoàn thành, lỗi thường gặp, áp dụng cho đề tài máu.
- **Kiểm tra:** đối chiếu số trang và nội dung với sách (6 bước vòng đời tr.34, 4 giai đoạn học liên tục tr.274–279, 8 loại thông tin cần lưu cùng model tr.322, các loại trigger tr.279).

### Đọc tài liệu thầy đưa, viết tài liệu 01–03 và dàn ý báo cáo
- **Làm:** đọc hết sách *Designing Machine Learning Systems* (Chip Huyen) và luận văn mẫu; viết [01](notes/01-tom-tat-sach-DMLS-MLOps.md) (tóm tắt sách), [02](notes/02-nhan-xet-luan-van-tham-khao.md) (nhận xét luận văn), [03](notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md) (hướng giải quyết, dữ liệu, kế hoạch 4 tuần), [dàn ý báo cáo 02/12](meetings/2026-12-02-bao-cao-thu-4.md).
- **Phát hiện ở luận văn mẫu** (chi tiết ở tài liệu 02, mục 4):
  - Mâu thuẫn về cách chia dữ liệu: nói chia theo thời gian nhưng code dùng `train_test_split` ngẫu nhiên → có thể bị data leakage.
  - Chọn ngưỡng ngay trên tập test.
  - Không có baseline đơn giản hoặc model dạng cây.
  - Số liệu lệch giữa các chương (ngưỡng 0,70 và 0,79; kích thước model; Lift 1,1 không khớp Recall@10% = 0,53).
- **Kiểm tra nguồn:** xác nhận trên mạng 5 paper chính về dự báo nhu cầu máu (Guan 2017, Motamedi 2024, Twumasi 2022, Shih & Rajendran 2019, Fanoodi 2019) có thật và đúng thông tin.

---

## Việc đang chờ

| Việc | Ai làm | Ghi chú |
|---|---|---|
| Điền tên vào slide bìa, mở xem lại slide | Nhóm | Trước 02/12 |
| Hỏi người quen ở khoa Máu theo danh sách tài liệu 06 | Nhóm | Hỏi cả phần mềm đang dùng và thủ tục xin phép |
| Báo cáo thầy, hỏi về dữ liệu bệnh viện | Nhóm | Tối thứ 4, 02/12. Ghi câu trả lời vào cuối file báo cáo họp |
| Đăng ký MIMIC-IV (mỗi người tự làm) | Nhóm | Theo tài liệu 05. Báo trước cho thầy về email xác nhận |
| Mời bạn cùng nhóm vào repo GitHub | Nhóm | Settings → Collaborators |
| Hỏi tác giả bộ dữ liệu Zenodo: bệnh viện nào, xin bản đầy đủ bài báo | Nhóm | Yusen Xia, Georgia State University |
| Thêm ETS và SARIMA (statsforecast) vào pipeline làm baseline | Claude | findings.md hứa nhưng chưa có. Xem tài liệu 09, mục 4 |
| Bạn cùng nhóm làm quiz đầu vào, chốt phân vai 2A/2B | Nhóm | Ghi kết quả vào tài liệu 09, mục 1 |
| Học M5 → M7 → M6 theo tài liệu 09 | Thịnh | Khoảng 20–30 giờ |
| v4: Prefect lập lịch, Docker Compose, dashboard Streamlit, CI GitHub Actions | Claude | Xem tài liệu 10, mục 7 |
| Review và merge branch `feat/external-factors-hcmc` | Nhóm | Tài liệu 11 |
| Thu báo cáo tuần chính thức của HCDC, đo precision phân loại chủ đề | Claude | Xem tài liệu 11, mục 7 |
