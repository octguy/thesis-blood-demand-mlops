# 03 — Cơ sở học thuật nền tảng về MLOps & Vòng đời Mô hình AI (Knowledge Base)

> Tổng hợp các bài báo bình duyệt chuẩn **SCImago Q1 (đúng chuyên ngành)** hoặc **CORE A\*** phục vụ Chương 1 (Đặt vấn đề), Chương 2 (Cơ sở lý thuyết), Chương 3 (Kiến trúc hệ thống DevOps/MLOps), Chương 4 (Thực nghiệm ML) và Chương 5 (Đánh giá & Hạn chế) của khóa luận.
> Tài liệu này được cập nhật cuốn chiếu theo tiến độ đọc:
> - **Đợt 1 (Ngày 1 — đã đọc & xác nhận):** 3 bài trụ cột DevOps/MLOps (`Sculley et al. 2015`, `Paleyes et al. 2022`, `Amershi et al. 2019`) + 1 bài bổ trợ quản trị dữ liệu (`Polyzotis et al. 2017`).
> - **Đợt 2 (Ngày 2 — đã đọc & xác nhận):** 5 bài Q1 về chọn đặc trưng, đa cộng tuyến và đánh giá chuỗi thời gian (`Meinshausen & Bühlmann 2010`, `Zou & Hastie 2005`, `Bergmeir et al. 2018`, `Tashman 2000`, `Künsch 1989`).
>
> **Bảo mật:** tài liệu chỉ chứa kiến thức học thuật và ánh xạ kiến trúc mã nguồn, không ghi bất kỳ số liệu nào sinh ra từ dữ liệu bệnh viện.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm các từ **mới** chưa được giải thích ở [tài liệu 01](01-thiet-ke-gitops-argocd.md).

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Abstraction debt | Nợ trừu tượng hóa | Thiếu giao diện chung rõ ràng giữa các họ mô hình (ví dụ mô hình dùng bảng feature và mô hình chuỗi thời gian `StatsModel`), làm khó thay thế linh kiện |
| CACE | Changing Anything Changes Everything | Nguyên lý "đổi một thứ kéo đổi mọi thứ": thay đổi một đặc trưng đầu vào hoặc siêu tham số làm thay đổi hành vi toàn bộ mô hình |
| Configuration debt | Nợ cấu hình | Lỗi âm thầm tích tụ khi file cấu hình phình to nhưng thiếu kiểm tra tự động và so sánh giữa các môi trường |
| CORE A\* | Computing Research and Education Association — Hạng A\* | Hạng cao nhất của hội nghị khoa học máy tính (ví dụ NeurIPS, ICSE, SIGMOD) |
| Data schema / Invariant | Lược đồ dữ liệu / Bất biến dữ liệu | Tập quy tắc bắt buộc dữ liệu đầu vào phải thỏa (kiểu dữ liệu, không âm, ngày liên tục, tỷ lệ thiếu trong ngưỡng) |
| Entanglement | Ràng buộc chéo (vướng víu) | Trong ML, các đặc trưng không tách biệt hoàn toàn như hàm phần mềm; thêm/bỏ một đặc trưng ảnh hưởng tới trọng số của mọi đặc trưng khác |
| Feedback loop | Vòng hồi tiếp | Đầu ra của mô hình hôm nay ảnh hưởng tới dữ liệu thu thập ngày mai (ví dụ đặt máu theo dự báo có thể làm thay đổi lượng cấp phát quan sát được) |
| Glue code / Pipeline jungle | Mã keo dính / Rừng đường ống | Quá nhiều đoạn script chắp vá để nối dữ liệu giữa các thư viện rời rạc, khó kiểm thử toàn trình và dễ lệch giữa train và phục vụ |
| Model lineage / Provenance | Phả hệ mô hình | Khả năng truy ngược một phiên bản mô hình đang chạy về đúng commit code, mã băm dữ liệu huấn luyện, cấu hình và bộ chỉ số đánh giá |
| SCImago Q1 | SCImago Journal Rank — Quartile 1 | Nhóm 25% tạp chí có ảnh hưởng cao nhất trong đúng chuyên ngành học thuật đó (ví dụ *Computer Science*, *Statistics and Probability*) |
| Shadow deployment | Triển khai chạy bóng | Cho mô hình ứng viên dự báo song song với mô hình đang chạy thật trên dữ liệu thực tế nhưng chưa đưa ra cho người dùng, nhằm chấm điểm công bằng trước khi thay thế |
| Technical debt | Nợ kỹ thuật | Chi phí bảo trì tăng dần về sau do các giải pháp làm nhanh, thiếu chuẩn hóa hoặc thiếu kiểm thử ở hiện tại |
| Training-serving skew | Lệch giữa lúc huấn luyện và lúc phục vụ | Khác biệt trong cách biến đổi đặc trưng hoặc phân phối dữ liệu giữa môi trường huấn luyện offline và môi trường dự báo thực tế |
| Undeclared consumer | Bên tiêu thụ không khai báo | Hệ thống khác đọc trực tiếp file/bảng nội bộ của mô hình thay vì qua API có hợp đồng, gây hỏng dây chuyền khi đổi cấu trúc |
| Autocorrelation | Tự tương quan | Giá trị chuỗi thời gian ở các ngày gần nhau phụ thuộc lẫn nhau (ví dụ nhu cầu hôm nay liên hệ với hôm qua hoặc cùng thứ tuần trước) |
| Collinearity / Multicollinearity | Cộng tuyến / Đa cộng tuyến | Nhiều biến đầu vào tương quan mạnh với nhau (ví dụ `yesterday_Usage`, `lastWeek_Usage` và các lag), khiến hồi quy tuyến tính khó tách công trạng từng biến |
| Elastic Net | Chính quy hóa tổ hợp L1 + L2 | Kết hợp phạt `L1` (Lasso, tạo thưa) và phạt `L2` (Ridge, gom nhóm biến tương quan) để giữ ổn định khi có đa cộng tuyến |
| False discovery / False positive | Chọn nhầm biến nhiễu | Quy tắc chọn đặc trưng giữ lại một biến thực chất không có quan hệ gì với mục tiêu |
| Moving-block bootstrap | Lấy mẫu lặp theo khối trượt | Lấy mẫu lại từng khối liên tiếp nhiều ngày (ví dụ 14 ngày) thay vì từng ngày đơn lẻ để bảo toàn tự tương quan khi ước lượng khoảng tin cậy |
| Rolling-origin evaluation | Đánh giá trượt gốc thời gian | Lặp lại việc huấn luyện trên quá khứ và dự báo tương lai ở nhiều mốc thời gian kế tiếp nhau (cửa sổ mở rộng hoặc cửa sổ trượt) thay vì chỉ chia 1 lần |
| Stability selection | Chọn biến dựa trên độ ổn định | Chạy thuật toán chọn biến lặp lại trên nhiều mẫu con/bootstrap và chỉ giữ những biến xuất hiện ổn định nhằm kiểm soát số biến nhiễu chọn nhầm |
| Support recovery | Khôi phục tập biến thật | Khả năng xác định đúng tập biến thực sự có hệ số khác 0 (khác với tối ưu thuần sai số dự báo) |

---

## 0. Tóm tắt nhanh & Bảng đối chiếu xếp hạng SCImago / ICORE (Ngày 1 & Ngày 2 — Đã xác nhận)

> **Lưu ý về hệ thống xếp hạng:** SCImago (SJR) chỉ gán phân vị **Q1–Q4** cho **tạp chí** (*Journals*); với **hội nghị Khoa học Máy tính** (*Conferences and Proceedings*), chuẩn quốc tế tương đương là **ICORE / CORE** (**A\*** = hạng cao nhất, hội nghị đầu ngành), đi kèm chỉ số SJR / H-index của kỷ yếu hội nghị trên Scopus/SCImago.

### Đợt 1 — DevOps, MLOps & Vòng đời Dữ liệu
| Mã | Bài báo | Nơi công bố | Xếp hạng & Chỉ số xác thực (đúng chuyên ngành) | Liên kết đối chiếu chính thức | Dùng ở đâu trong khóa luận |
|---|---|---|---|---|---|
| **M1** | Sculley et al. (2015) | *NeurIPS 28*, pp. 2503–2511 | **CORE / ICORE A\*** (*AI / Machine Learning*) · SCImago Proceedings: **SJR ≈ 2.15**, **H-index = 479** · ISSN `1049-5258` | [ICORE Portal](https://portal.core.edu.au/conf-ranks/?search=NeurIPS&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=1049-5258) | Chương 1–3, 5: nợ kỹ thuật ẩn, CACE, kiểm thử dữ liệu, chống *pipeline jungle* và nợ cấu hình |
| **M2** | Paleyes, Urma, & Lawrence (2022) | *ACM Computing Surveys* 55(6), Art. 118, pp. 1–29 | **SCImago Q1** (*Computer Science (miscellaneous)* & *Theoretical Computer Science*) · **SJR ≈ 5.99**, **H-index ≥ 260** · ISSN `0360-0300` / `1557-7341` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0360-0300) · [DOI](https://doi.org/10.1145/3533378) | Chương 2–3: thách thức triển khai thực tế theo 4 giai đoạn vòng đời + tin cậy, giải thích & bảo mật |
| **M3** | Amershi et al. (2019) | *ICSE-SEIP 2019*, pp. 291–300 | **CORE / ICORE A\*** (*Software Engineering*) · SCImago Proceedings: **SJR ≈ 1.61** · Google Scholar h5-index ≈ 98 (*Software Systems*) | [ICORE Portal](https://portal.core.edu.au/conf-ranks/?search=ICSE&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=Proceedings+-+International+Conference+on+Software+Engineering) · [DOI](https://doi.org/10.1109/ICSE-SEIP.2019.00042) | Chương 1–2: quy trình ML 9 giai đoạn & 3 khác biệt căn bản giữa DevOps phần mềm và MLOps |
| **M4** | Polyzotis et al. (2017) *(bổ trợ)* | *ACM SIGMOD 2017*, pp. 1723–1726 *(bản mở rộng 2018 ở SIGMOD Record)* | **Bản chính (SIGMOD 2017): CORE / ICORE A\*** (*Data Management / Databases*). *(Lưu ý: bản survey mở rộng trên SIGMOD Record 2018, ISSN `0163-5808`, xếp **SCImago Q2** — SJR ≈ 0.63, H-index ≥ 151 — chỉ dùng đọc thêm, ưu tiên trích bản SIGMOD 2017 hạng A\*)* | [ICORE Portal](https://portal.core.edu.au/conf-ranks/?search=SIGMOD&by=all&source=CORE2023&sort=atitle&page=1) · [DOI SIGMOD '17](https://doi.org/10.1145/3035918.3054782) · [SCImago SIGMOD Record](https://www.scimagojr.com/journalsearch.php?q=0163-5808) | Chương 2–3: vòng đời dữ liệu sản xuất, xác thực lược đồ, chống *training-serving skew* và tiến hóa lược đồ |

### Đợt 2 — Chọn Đặc trưng, Đa cộng tuyến & Đánh giá Chuỗi thời gian
| Mã | Bài báo | Nơi công bố | Xếp hạng & Chỉ số xác thực (đúng chuyên ngành) | Liên kết đối chiếu chính thức | Dùng ở đâu trong khóa luận |
|---|---|---|---|---|---|
| **S1** | Meinshausen & Bühlmann (2010) | *JRSS-B* 72(4), pp. 417–473 | **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.73**, **H-index = 165** · ISSN `1369-7412` / `1467-9868` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=1369-7412) · [DOI](https://doi.org/10.1111/j.1467-9868.2010.00740.x) | Chương 2, 4: giải thích vì sao `LassoCV` thuần chọn nhầm nhiễu và cơ sở kiểm soát dương tính giả bằng độ ổn định lặp mẫu |
| **S2** | Zou & Hastie (2005) | *JRSS-B* 67(2), pp. 301–320 | **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.73**, **H-index = 165** · ISSN `1369-7412` / `1467-9868` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=1369-7412) · [DOI](https://doi.org/10.1111/j.1467-9868.2005.00503.x) | Chương 2, 4–5: giải thích vì sao Lasso đơn lẻ bất ổn dưới đa cộng tuyến (các lag / biến lâm sàng tương quan) và hướng chọn theo nhóm / Elastic Net |
| **S3** | Bergmeir, Hyndman, & Koo (2018) | *CSDA* 120, pp. 70–83 | **SCImago Q1** (*Statistics and Probability*, *Computational Mathematics*) · **SJR ≈ 0.93**, **H-index = 177** · ISSN `0167-9473` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0167-9473) · [DOI](https://doi.org/10.1016/j.csda.2017.11.003) | Chương 2, 4: biện minh ranh giới hợp lệ của K-fold CV trên chuỗi tự hồi quy và lý do dùng `TimeSeriesSplit` trong `Pipeline` + khối theo ngày lịch |
| **S4** | Tashman (2000) | *International Journal of Forecasting* 16(4), pp. 437–450 | **SCImago Q1** (*Decision Sciences* / *Business, Management & Accounting*) · **SJR ≈ 2.27**, **H-index = 135** · ISSN `0169-2070` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0169-2070) · [DOI](https://doi.org/10.1016/s0169-2070(00)00065-0) | Chương 2, 4: chuẩn đánh giá trượt gốc thời gian (*rolling-origin*) đa mốc thay vì chia 1 tập kiểm thử cố định |
| **S5** | Künsch (1989) | *The Annals of Statistics* 17(3), pp. 1217–1241 | **SCImago Q1** (*Statistics and Probability*; *Statistics, Probability & Uncertainty*) · **SJR ≈ 3.70**, **H-index = 213** · ISSN `0090-5364` / `2168-8966` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0090-5364) · [DOI](https://doi.org/10.1214/aos/1176347265) | Chương 2, 4: nền tảng *moving-block bootstrap* cho chuỗi phụ thuộc theo thời gian (`contiguous_block_indices`, `paired_metric_gain`) |

---

## 1. [M1] Sculley et al. (2015) — Nợ kỹ thuật ẩn trong hệ thống Học máy

- **Trích dẫn:** Sculley, D., Holt, G., Golovin, D., Davydov, E., Phillips, T., Ebner, D., Chaudhary, V., Young, M., Crespo, J.-F., & Dennison, D. (2015). *Hidden Technical Debt in Machine Learning Systems*. Advances in Neural Information Processing Systems (NeurIPS), 28, pp. 2503–2511.
- **Độ uy tín xác thực:** **CORE / ICORE A\*** (hội nghị hàng đầu về AI/ML) · SCImago Proceedings: **SJR ≈ 2.15**, **H-index = 479**, ISSN `1049-5258` ([ICORE](https://portal.core.edu.au/conf-ranks/?search=NeurIPS&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=1049-5258)).
- **Luận điểm trung tâm:** Trong một hệ thống ML chạy thực tế, phần mã huấn luyện mô hình chỉ là một hộp đen rất nhỏ; phần lớn độ phức tạp nằm ở thu thập dữ liệu, xác thực dữ liệu, tạo đặc trưng, quản lý cấu hình, giám sát và hạ tầng phục vụ. Đưa một mô hình lên chạy thử rất nhanh, nhưng **nợ kỹ thuật ở cấp hệ thống** mới là nguyên nhân gây hỏng hóc im lặng và đội chi phí bảo trì về lâu dài.

### Các nguồn nợ kỹ thuật trọng yếu & Ánh xạ thẳng vào `bloodcast`

| Nguồn nợ kỹ thuật (`Sculley et al., 2015`) | Rủi ro cụ thể trong bài toán dự báo nhu cầu máu | Cách `bloodcast` xử lý (hoặc tự nhận diện hạn chế) |
|---|---|---|
| **1. Ràng buộc ranh giới & Nguyên lý CACE** (*Entanglement*) | Nhồi thêm biến nhiễu (như thời tiết không liên quan) làm thay đổi hành vi toàn bộ mô hình và tăng bề mặt lỗi mà không cải thiện dự báo | Tách nhóm đặc trưng tường minh trong `src/bloodcast/selection.py`; kiểm chứng từng nhóm bằng ablation có khoảng tin cậy và tự động loại nguồn nhiễu qua cổng chất lượng |
| **2. Rối phụ thuộc dữ liệu** (*Unstable / Underutilized data dependencies*) | Nguồn dữ liệu ngoại sinh bên ngoài (API thời tiết, hệ thống bệnh viện) có thể ngắt quãng, đổi đơn vị hoặc thiếu cả tháng | Đóng băng phiên bản dữ liệu bằng DVC + SHA-256; không lấp ghép giả qua khoảng trống dữ liệu; tách bảng 7 ngày và 28 ngày để không lãng phí dữ liệu vì lag không sinh lợi |
| **3. Mã keo dính & Rừng đường ống** (*Glue code & Pipeline jungle*) | Viết riêng 1 bộ tạo feature trong notebook huấn luyện và 1 bộ khác ở API phục vụ dễ gây *training-serving skew* | Dùng duy nhất một bộ tạo feature chuẩn hóa (`src/bloodcast/features.py` & `src/bloodcast/selection.py`) cho cả backtest, huấn luyện và phục vụ hằng đêm |
| **4. Bên tiêu thụ không khai báo** (*Undeclared consumers*) | Ứng dụng khác đọc trực tiếp file CSV/SQLite nội bộ, gây lỗi dây chuyền khi đổi cấu trúc lưu trữ | Tách rạch ròi bằng `FastAPI` chỉ đọc (`mode=ro`, `src/bloodcast/api.py`); dashboard Streamlit chỉ đọc qua HTTP API chuẩn |
| **5. Nợ cấu hình** (*Configuration debt*) | Sửa tay YAML giữa môi trường công khai và môi trường bệnh viện làm lệch siêu tham số hoặc quy tắc chấm điểm | Kiểm tra cấu hình tự động bằng `bloodcast.profiles check` + kiểm thử đơn vị (`tests/test_profiles.py`) + GitOps Argo CD khóa trạng thái triển khai theo Git |
| **6. Ngưỡng cố định trong thế giới biến đổi & Thiếu giám sát** | Đặt ngưỡng cảnh báo cứng theo cảm tính gây báo động giả liên tục hoặc bỏ sót suy giảm mô hình | Ngưỡng `CRITICAL` hiệu chỉnh từ dao động năm validation (`validation_max`); theo dõi `pinball loss`, độ phủ 80%, PSI và xuất cảnh báo qua Prometheus/Grafana |
| **7. Nợ kiểm thử dữ liệu & Hạn chế tự nhận diện** | Nếu dữ liệu quyết định hành vi như mã nguồn thì dữ liệu bắt buộc phải có kiểm thử tự động | *Đã làm:* `validate.py` + hơn 115 test tự động (gồm chống rò rỉ tương lai và quyền riêng tư). *Hạn chế ghi rõ ở Chương 5:* **nợ trừu tượng hóa** (interface `FeatureModel` trong registry chưa ôm trực tiếp `StatsModel` như ETS/ARIMA) và **nợ quản lý quy trình** khi mở rộng đồng thời sang nhiều chế phẩm/nhóm máu |

---

## 2. [M2] Paleyes, Urma, & Lawrence (2022) — Thách thức triển khai ML từ các nghiên cứu tình huống thực tế

- **Trích dẫn:** Paleyes, A., Urma, R.-G., & Lawrence, N. D. (2022). *Challenges in Deploying Machine Learning: A Survey of Case Studies*. ACM Computing Surveys, 55(6), Article 118, pp. 1–29. DOI: [10.1145/3533378](https://doi.org/10.1145/3533378).
- **Độ uy tín xác thực:** **SCImago Q1** trong cả hai lĩnh vực *Computer Science (miscellaneous)* và *Theoretical Computer Science* · **SJR ≈ 5.99**, **H-index ≥ 260**, ISSN `0360-0300` / `1557-7341` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0360-0300)).
- **Giá trị học thuật đặc biệt:** Khác với các bài chỉ mô tả lý thuyết công cụ, bài này tổng hợp **kinh nghiệm triển khai ML thực tế** từ các tổ chức công nghiệp và y tế, phân loại các điểm thất bại theo đúng **4 giai đoạn của quy trình triển khai** cộng với **các thách thức xuyên suốt**.

### Khung 4 giai đoạn triển khai + Thách thức xuyên suốt & Ánh xạ vào `bloodcast`

| Giai đoạn (`Paleyes et al., 2022`) | Thách thức thực tế bài báo chỉ ra | Hiện thực hóa trong `bloodcast` |
|---|---|---|
| **1. Quản lý dữ liệu** (*Data Management*) | Phát hiện dữ liệu khó khăn, dữ liệu bẩn/thiếu hụt theo giai đoạn, khó tái lập bộ dữ liệu đúng thời điểm huấn luyện, yêu cầu bảo mật dữ liệu nhạy cảm | Quản lý phiên bản dữ liệu bằng DVC (remote R2 riêng tư), kiểm tra đầu vào bằng `validate.py`, bảo vệ quyền riêng tư đa lớp (`.gitignore`, `.githooks`, `tools/check_privacy.py`, CI `gitleaks`), và xử lý khoảng trống ngày tường minh trong `selection.py` |
| **2. Huấn luyện mô hình** (*Model Learning*) | Lựa chọn mô hình thường thiên về độ phức tạp thay vì tính ổn định/diễn giải; chi phí huấn luyện lại cao; siêu tham số mặc định dễ quá khớp trên dữ liệu thực tế cỡ nhỏ | So sánh minh bạch mô hình tuyến tính chuẩn hóa (`Lasso + ResQ`) với mô hình cây (`GBDT regularized` và `GBDT untuned V1`) cùng baseline đơn giản (`WeekdayAvg`, `MA7`), chứng minh mô hình đơn giản/chính quy hóa tốt vừa nhanh vừa chính xác hơn mô hình phức tạp chưa tinh chỉnh |
| **3. Xác minh mô hình** (*Model Verification*) | Điểm đánh giá offline chưa đủ đảm bảo an toàn vận hành; cần kiểm thử yêu cầu nghiệp vụ (ví dụ khoảng dự báo có phủ thực tế không, không âm, có vượt baseline không) trước khi thay thế | Quy trình xác minh 2 tầng tự động trong `daily.py` & `selection.py`: **Quality Gate** trên cửa sổ ngoài mẫu (không bao giờ chấm trên dữ liệu champion đã học) + **Shadow Deployment 14 ngày** song song trước khi promote |
| **4. Triển khai & Vận hành** (*Model Deployment*) | Tích hợp vào quy trình làm việc của người dùng cuối, giám sát liên tục sau triển khai, cập nhật không gián đoạn dịch vụ, khả năng rollback tức thì khi bản mới suy giảm | Phục vụ dự báo theo lô hằng đêm (`Prefect`), API đọc nhanh (`FastAPI`), giao diện trực quan cho ngân hàng máu (`Streamlit`), chuyển mô hình bằng alias `@champion`/`@challenger` trên `MLflow` (rollback trong 1 thao tác), và hạ tầng kéo tự động bằng `Argo CD` trên K3s |
| **Xuyên suốt: Tin cậy, Giải thích & Bảo mật** (*Trust, Explainability, Ethics & Privacy*) | Trong lĩnh vực y tế, người vận hành không tin một con số đơn lẻ kiểu hộp đen; cần thấy mức độ bất định, danh sách đặc trưng đang dùng và đảm bảo dữ liệu bệnh nhân không rò rỉ | Xuất khoảng dự báo 80% đã hiệu chỉnh (`CQR`), ghi nhật ký quyết định minh bạch (ngày retrain, nhóm đặc trưng được chọn, điểm gate/shadow), và khóa cứng dữ liệu bệnh viện chỉ xử lý cục bộ (`data/private_reports/`) |

---

## 3. [M3] Amershi et al. (2019) — Kỹ nghệ phần mềm cho Học máy (Nghiên cứu thực nghiệm tại Microsoft)

- **Trích dẫn:** Amershi, S., Begel, A., Bird, C., DeLine, R., Gall, H., Kamar, E., Nagappan, N., Nushi, B., & Zimmermann, T. (2019). *Software Engineering for Machine Learning: A Case Study*. In Proceedings of the 41st International Conference on Software Engineering: Software Engineering in Practice (ICSE-SEIP '19), pp. 291–300. DOI: [10.1109/ICSE-SEIP.2019.00042](https://doi.org/10.1109/ICSE-SEIP.2019.00042).
- **Độ uy tín xác thực:** **CORE / ICORE A\*** (hội nghị đầu ngành về Kỹ nghệ phần mềm — *Software Engineering*) · SCImago Proceedings: **SJR ≈ 1.61** · Google Scholar h5-index ≈ 98 ([ICORE](https://portal.core.edu.au/conf-ranks/?search=ICSE&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=Proceedings+-+International+Conference+on+Software+Engineering)).
- **Quy mô nghiên cứu:** Khảo sát và phỏng vấn **551 kỹ sư phần mềm và nhà khoa học dữ liệu** làm các sản phẩm AI thực tế tại Microsoft — là bài gốc chuẩn mực nhất để liên kết **DevOps (Software Engineering)** với **MLOps (AI Lifecycle Management)**.

### Hai trụ cột lý thuyết dùng trực tiếp trong khóa luận

1. **Quy trình vòng đời ML gồm 9 giai đoạn có vòng hồi tiếp** *(không tuyến tính như thác nước)*:
   `Model Requirements` → `Data Collection` → `Data Cleaning` → `Data Labeling` → `Feature Engineering` → `Model Training` → `Model Evaluation` → `Model Deployment` → `Model Monitoring` (với vòng phản hồi từ `Evaluation` và `Monitoring` quay ngược lại `Feature Engineering`, `Data Collection` và `Requirements`).
   - *Ánh xạ vào khóa luận:* Cấu trúc 2 vòng lặp của `bloodcast` phản ánh đúng sơ đồ 9 giai đoạn này:
     - **Vòng trong tự động (Inner MLOps loop):** `Data Cleaning/Validation` → `Feature Engineering` → `Training` → `Gate/Shadow Evaluation` → `Deployment (alias)` → `Monitoring` chạy tự động hằng đêm.
     - **Vòng ngoài tái thiết kế (Outer redesign loop):** Khi `Monitoring` hoặc `Discovery` phát hiện thiếu tín hiệu đầu vào (như dữ liệu lâm sàng) hay mô hình V1 yếu hơn baseline, vòng hồi tiếp đưa về cập nhật `Requirements / Feature Engineering / Model Training` để nâng cấp an toàn `V1 → V2`.

2. **Ba khác biệt căn bản giải thích vì sao DevOps thuần túy chưa đủ và phải mở rộng sang MLOps:**
   - **Khác biệt 1 — Dữ liệu khó khám phá, quản lý và đánh phiên bản hơn mã nguồn nhiều lần:** DevOps chỉ cần Git quản lý code; hệ thống AI phải quản lý song song *Code + Data + Model + Config*, xử lý dữ liệu khuyết/nhiễu và bảo mật dữ liệu y tế (`Git + DVC + MLflow + Privacy Guard`).
   - **Khác biệt 2 — Tùy biến và tái sử dụng mô hình đòi hỏi quy trình khác biệt với tái sử dụng thư viện phần mềm:** Không thể "copy-paste" một mô hình dự báo nhu cầu máu từ bệnh viện khác (ví dụ bài Motamedi et al. có 19 biến xét nghiệm/khoa phòng) sang bệnh viện của mình mà không thiết kế lại đặc trưng, sàng lọc sản phẩm phù hợp và đánh giá lại trên dữ liệu cục bộ.
   - **Khác biệt 3 — Thành phần AI rất khó cô lập hoàn toàn thành module độc lập:** Khác với microservice phần mềm có đầu vào/đầu ra tất định, đổi dữ liệu hoặc siêu tham số làm đổi hành vi thống kê toàn cục; do đó kiểm thử đơn vị (unit test kiểu DevOps) phải đi kèm **kiểm thử thống kê trên dữ liệu thật** (backtest rolling-origin, quality gate, shadow test và giám sát hậu triển khai).

---

## 4. [M4 — Bổ trợ Ngày 1] Polyzotis et al. (2017 / 2018) — Quản trị vòng đời dữ liệu trong ML vận hành

- **Trích dẫn:**
  - **Bản chính (ưu tiên trích trong khóa luận):** Polyzotis, N., Roy, S., Whang, S. E., & Zinkevich, M. (2017). *Data Management Challenges in Production Machine Learning*. In Proceedings of the 2017 ACM International Conference on Management of Data (SIGMOD '17), pp. 1723–1726. DOI: [10.1145/3035918.3054782](https://doi.org/10.1145/3035918.3054782).
  - **Bản mở rộng (đọc thêm chi tiết):** Polyzotis, N., Roy, S., Whang, S. E., & Zinkevich, M. (2018). *Data Lifecycle Challenges in Production Machine Learning: A Survey*. ACM SIGMOD Record, 47(2), pp. 17–28. DOI: [10.1145/3299887.3299891](https://doi.org/10.1145/3299887.3299891).
- **Độ uy tín xác thực:** **ACM SIGMOD 2017** đạt **CORE / ICORE A\*** (hội nghị đầu ngành về Cơ sở dữ liệu & Hệ thống dữ liệu — [ICORE](https://portal.core.edu.au/conf-ranks/?search=SIGMOD&by=all&source=CORE2023&sort=atitle&page=1)). Riêng tạp chí *ACM SIGMOD Record* (bản 2018, ISSN `0163-5808`) hiện xếp **SCImago Q2** trong *Information Systems* và *Software* (**SJR ≈ 0.63**, **H-index ≥ 151** — [SCImago](https://www.scimagojr.com/journalsearch.php?q=0163-5808)), nên chỉ dùng làm tài liệu đọc mở rộng còn khi trích dẫn chuẩn Q1/A\* trong khóa luận ưu tiên bản **SIGMOD 2017**.
- **Trọng tâm:** Dữ liệu trong ML sản xuất là một tài sản sống và thay đổi liên tục; bài báo hệ thống hóa 3 nhiệm vụ cốt lõi: **Hiểu dữ liệu** (*Data Understanding*), **Xác thực dữ liệu theo lược đồ/bất biến** (*Data Validation*), và **Làm sạch dữ liệu** (*Data Cleaning*), đặc biệt nhấn mạnh cơ chế phát hiện sớm **training-serving skew** và **schema evolution** khi thêm đặc trưng mới.
- **Ánh xạ trực tiếp vào `bloodcast`:**
  - `notebooks/motamedi_eda.ipynb` đáp ứng bước *Data Understanding* (phát hiện khoảng trống ngày, phân bố 0 dày ở tủa lạnh để không ép chạy ML).
  - `src/bloodcast/validate.py` và các bất biến trong `tests/test_features.py`, `tests/test_selection.py` đáp ứng *Data Validation* (không âm, không trùng ngày, không rò rỉ dữ liệu tương lai).
  - Việc tách bảng đặc trưng 7 ngày / 28 ngày và mở cổng `exog` trong `build_features` / `build_candidate_table` cho phép tiến hóa lược đồ (*schema evolution*) an toàn khi bệnh viện bổ sung dữ liệu lâm sàng (xét nghiệm, số bệnh nhân nội trú) trong tương lai mà không phá vỡ champion cũ đang chạy.

---

## 5. [S1] Meinshausen & Bühlmann (2010) — Stability Selection (Kiểm soát biến nhiễu trong chọn đặc trưng)

- **Trích dẫn:** Meinshausen, N., & Bühlmann, P. (2010). *Stability Selection*. Journal of the Royal Statistical Society: Series B (Statistical Methodology), 72(4), pp. 417–473. DOI: [10.1111/j.1467-9868.2010.00740.x](https://doi.org/10.1111/j.1467-9868.2010.00740.x).
- **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.73**, **H-index = 165**, ISSN `1369-7412` / `1467-9868` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=1369-7412)).
- **Luận điểm trung tâm:**
  - Việc chọn tham số phạt $\lambda$ của Lasso bằng cross-validation tối ưu hóa **sai số dự báo**, không tối ưu hóa **khôi phục tập biến thật** (*support recovery*). Hệ quả là `LassoCV` thuần thường chọn $\lambda$ quá nhỏ và giữ lại nhiều **biến nhiễu** (*false positives*).
  - **Stability selection** khắc phục bằng cách lặp lại quá trình chọn biến trên nhiều mẫu con (*subsampling / resampling*) và chỉ giữ những biến có xác suất được chọn vượt ngưỡng ổn định $\pi_{\text{thr}}$ — qua đó thiết lập **cận trên hữu hạn mẫu cho số biến nhiễu chọn nhầm kỳ vọng** (*expected number of falsely selected variables*) và giảm hẳn độ nhạy với việc chọn đúng một giá trị $\lambda$ duy nhất.
- **Ánh xạ thẳng vào `bloodcast`:**
  - Là cơ sở trực tiếp để phản biện quy tắc "hệ số `LassoCV` khác 0 là biến quan trọng" trong bài benchmark Motamedi et al. (2024): thực nghiệm hiệu chuẩn nhiễu (`run_noise_calibration` trong `src/bloodcast/selection.py`) chứng minh `LassoCV` thuần giữ tỷ lệ cao các cột nhiễu dịch thời gian, trong khi kết hợp lọc độ ổn định bằng khoảng tin cậy 95% block-bootstrap (`select_lasso_bootstrap`) triệt tiêu gần như hoàn toàn dương tính giả.

---

## 6. [S2] Zou & Hastie (2005) — Elastic Net & Giới hạn của Lasso khi có đa cộng tuyến

- **Trích dẫn:** Zou, H., & Hastie, T. (2005). *Regularization and Variable Selection via the Elastic Net*. Journal of the Royal Statistical Society: Series B (Statistical Methodology), 67(2), pp. 301–320. DOI: [10.1111/j.1467-9868.2005.00503.x](https://doi.org/10.1111/j.1467-9868.2005.00503.x).
- **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.73**, **H-index = 165**, ISSN `1369-7412` / `1467-9868` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=1369-7412)).
- **Luận điểm trung tâm:**
  - Bài báo chỉ ra điểm yếu cấu trúc của phạt $L_1$ thuần (Lasso): khi tồn tại một **nhóm biến tương quan mạnh** (*correlated predictors*), Lasso có xu hướng chọn gần như tùy ý **một biến đại diện** và triệt tiêu các biến còn lại — khiến kết quả chọn từng cột đơn lẻ trở nên bất ổn giữa các lần lấy mẫu.
  - Phạt tổ hợp **Elastic Net** ($\lambda_1 \|\beta\|_1 + \lambda_2 \|\beta\|_2^2$) tạo ra **hiệu ứng gom nhóm** (*grouping effect*), giữ các biến tương quan mạnh cùng vào hoặc cùng ra thay vì tự triệt tiêu lẫn nhau.
- **Ánh xạ thẳng vào `bloodcast`:**
  - Giải thích rõ ràng hiện tượng thực nghiệm quan sát thấy trong `notebooks/lasso_predictor_selection.ipynb` và `notebooks/automated_selection_cycle.ipynb`: khi các biến lịch sử (`yesterday_Usage`, `lastWeek_Usage`, các lag) hoặc biến thời tiết (`temp_max`, `temp_min`) tương quan với nhau, bộ lọc từng cột bằng Lasso + bootstrap có thể bị suy giảm độ nhạy (**false negatives** — được đo minh bạch qua chế độ `mode="collinear"` trong `run_planted_signal_calibration`).
  - Lý giải trực tiếp quyết định kiến trúc dùng **chọn theo nhóm đặc trưng (`select_group_tscv`)** cho mô hình cây (`GBDT regularized`), đồng thời vạch sẵn lộ trình dùng Elastic Net bên trong nhóm nếu tương lai bệnh viện bổ sung hàng chục chỉ số xét nghiệm/khoa phòng tương quan cao.

---

## 7. [S3] Bergmeir, Hyndman, & Koo (2018) — Tính hợp lệ của Cross-Validation trên chuỗi thời gian tự hồi quy

- **Trích dẫn:** Bergmeir, C., Hyndman, R. J., & Koo, B. (2018). *A Note on the Validity of Cross-Validation for Evaluating Autoregressive Time Series Prediction*. Computational Statistics & Data Analysis, 120, pp. 70–83. DOI: [10.1016/j.csda.2017.11.003](https://doi.org/10.1016/j.csda.2017.11.003).
- **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*, *Computational Mathematics*, *Computational Theory and Mathematics*) · **SJR ≈ 0.93**, **H-index = 177**, ISSN `0167-9473` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0167-9473)).
- **Luận điểm trung tâm:**
  - Bài báo chứng minh rằng với các mô hình **thuần tự hồi quy** (*purely autoregressive*) đã đặc tả đủ lag sao cho **phần dư không còn tự tương quan**, K-fold CV tiêu chuẩn có thể hợp lệ về mặt thống kê và cho phương sai thấp hơn chia một lần.
  - Tuy nhiên, giả định này **không còn tự động đúng** khi chuỗi có phần dư vẫn còn tự tương quan, có xu hướng/biến đổi phân phối, có khoảng trống thời gian hoặc khi bước tiền xử lý (như chuẩn hóa `StandardScaler`) được khớp trên toàn bộ tập dữ liệu trước khi chia fold.
- **Ánh xạ thẳng vào `bloodcast`:**
  - Cho câu trả lời cân bằng, chặt chẽ trước hội đồng: không bác bỏ cực đoan K-fold của Motamedi et al. (2024), nhưng chọn thiết kế **an toàn hơn về nhân quả thời gian** trong `src/bloodcast/selection.py` — đặt `StandardScaler` vào bên trong `Pipeline` kèm `TimeSeriesSplit(5)` cho `LassoResQModel`, và dùng **khối kiểm định theo ranh giới ngày lịch (`calendar_cv_blocks`)** cho `select_group_tscv` để không bao giờ kéo giãn một fold vượt qua tháng bị thiếu dữ liệu.

---

## 8. [S4] Tashman (2000) & [S5] Künsch (1989) — Đánh giá Rolling-Origin và Block Bootstrap cho chuỗi phụ thuộc

- **[S4] Tashman, L. J. (2000).** *Out-of-sample tests of forecasting accuracy: an analysis and review*. International Journal of Forecasting, 16(4), pp. 437–450. DOI: [10.1016/s0169-2070(00)00065-0](https://doi.org/10.1016/s0169-2070(00)00065-0).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Decision Sciences* / *Business, Management and Accounting*) · **SJR ≈ 2.27**, **H-index = 135**, ISSN `0169-2070` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0169-2070)).
  - **Đóng góp cốt lõi:** Khẳng định việc đánh giá trên một gốc chia duy nhất (*fixed-origin split*) dễ bị chi phối bởi biến cố cục bộ của đúng giai đoạn đó; chuẩn mực cho dự báo là **đánh giá trượt gốc thời gian** (*rolling-origin / recalibration evaluation*) cập nhật mốc dự báo liên tiếp theo cửa sổ mở rộng (*expanding*) hoặc cửa sổ trượt (*sliding*) để phản ánh đúng vận hành thực tế.
  - **Ánh xạ vào `bloodcast`:** Nền tảng của `src/bloodcast/backtest.py`, `expanding_origins` trong `notebooks/lasso_predictor_selection.ipynb` và chu trình `replay_selection_cycle` trong `src/bloodcast/selection.py` (cửa sổ mở rộng bảo toàn đầy đủ mùa lễ/Tết khi lịch sử còn ngắn).
- **[S5] Künsch, H. R. (1989).** *The Jackknife and the Bootstrap for General Stationary Observations*. The Annals of Statistics, 17(3), pp. 1217–1241. DOI: [10.1214/aos/1176347265](https://doi.org/10.1214/aos/1176347265).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*; *Statistics, Probability and Uncertainty*) · **SJR ≈ 3.70**, **H-index = 213**, ISSN `0090-5364` / `2168-8966` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0090-5364)).
  - **Đóng góp cốt lõi:** Đề xuất **moving-block bootstrap**: thay vì lấy mẫu lặp từng quan sát độc lập (làm vỡ cấu trúc tự tương quan và khiến khoảng tin cậy bị hẹp giả tạo), ta lấy mẫu lặp các **khối liên tiếp độ dài $l$** để bảo toàn cấu trúc phụ thuộc ngắn hạn của chuỗi thời gian.
  - **Ánh xạ vào `bloodcast`:** Nền tảng toán học trực tiếp của `contiguous_block_indices` và `paired_metric_gain` (`src/bloodcast/selection.py`) — lấy mẫu lặp theo cặp các khối 14 ngày liên tục **nằm trọn bên trong từng đoạn ngày không đứt quãng** (không vòng nối cuối-về-đầu và không bắc cầu qua tháng bị thiếu dữ liệu), thay thế cho kiểm định t-test trên phần dư trung bình vốn chỉ đo độ lệch (*bias*) chứ không đo độ chính xác.

---

## 9. Hướng dẫn sử dụng khi viết báo cáo & Trả lời hội đồng bảo vệ

### Ánh xạ theo chương khóa luận
- **Chương 1 (Đặt vấn đề):** Trích **Sculley et al. (2015)** (mã ML chỉ là phần nhỏ; hệ thống thất bại vì nợ kỹ thuật vận hành) kết hợp **Amershi et al. (2019)** (3 khác biệt giữa kỹ nghệ AI và phần mềm truyền thống) để đặt bài toán *tích hợp DevOps và MLOps quản lý trọn vòng đời mô hình AI*.
- **Chương 2 (Cơ sở lý thuyết):**
  - *Phần DevOps & MLOps:* sơ đồ **vòng đời ML 9 giai đoạn** (**Amershi et al., 2019**), **4 nhóm thách thức triển khai thực tế** (**Paleyes et al., 2022**), **3 trụ cột vòng đời dữ liệu** (**Polyzotis et al., 2017**), và khung phân loại **nợ kỹ thuật ẩn** (**Sculley et al., 2015**).
  - *Phần Chọn đặc trưng & Đánh giá chuỗi thời gian:* **Stability Selection** (**Meinshausen & Bühlmann, 2010**), giới hạn đa cộng tuyến của Lasso (**Zou & Hastie, 2005**), cross-validation chuỗi thời gian (**Bergmeir et al., 2018**), đánh giá **rolling-origin** (**Tashman, 2000**), và **moving-block bootstrap** (**Künsch, 1989**).
- **Chương 3 (Thiết kế & Triển khai hệ thống):** Đối chiếu trực tiếp từng tầng của `bloodcast` (DevOps GitOps/Argo CD + MLOps DVC/Prefect/MLflow/Gate/Shadow/Prometheus/Privacy Guard + module `bloodcast/selection.py`) với các thách thức mà **Sculley (2015)**, **Paleyes (2022)** và **Polyzotis (2017)** đã chỉ ra.
- **Chương 4 (Thực nghiệm ML & Tự động chọn đặc trưng):** Dùng **Meinshausen & Bühlmann (2010)** và **Zou & Hastie (2005)** để giải thích kết quả kiểm định nhiễu vs. tín hiệu cộng tuyến; dùng **Bergmeir et al. (2018)**, **Tashman (2000)** và **Künsch (1989)** để bảo vệ quy trình `TimeSeriesSplit`, đánh giá đa gốc mở rộng và khoảng tin cậy ghép cặp theo khối liên tục.
- **Chương 5 (Thảo luận & Hạn chế):** Trích lại **Sculley et al. (2015)** (*abstraction debt*, *process management debt*), **Paleyes et al. (2022)** (*feedback loop* khi gắn vào đặt hàng thật), và **Zou & Hastie (2005)** (định hướng Elastic Net / chọn theo nhóm khi tương lai có dữ liệu xét nghiệm lâm sàng tương quan cao).

### Câu hỏi hội đồng hay gặp & Câu trả lời nhanh
- *"Em đã có DevOps (CI/CD, Docker, GitOps Argo CD) rồi, tại sao lại cần thêm MLOps?"*
  → Trích **Amershi et al. (ICSE 2019)** và **Sculley et al. (NeurIPS 2015)**: DevOps quản lý mã nguồn và hạ tầng tất định; còn AI chịu chi phối bởi dữ liệu biến động theo thời gian, ràng buộc chéo giữa đặc trưng và mô hình (CACE), nên bắt buộc phải có quản lý phiên bản dữ liệu/mô hình, kiểm thử thống kê ngoài mẫu (gate/shadow) và giám sát suy giảm sau triển khai.
- *"Làm sao đảm bảo hệ thống vẫn chịu được khi tương lai bệnh viện bổ sung thêm dữ liệu xét nghiệm/lâm sàng mới?"*
  → Trích **Polyzotis et al. (SIGMOD 2017)** và **Paleyes et al. (ACM CSUR 2022)**: tách lớp xác thực lược đồ + bộ tạo đặc trưng dùng chung + cơ chế Champion/Challenger theo phiên bản. Mô hình V2 dùng tập đầu vào mở rộng sẽ chạy shadow song song với V1 trên cùng ngày đánh giá; nếu nguồn dữ liệu mới gây nhiễu hoặc lỗi, cổng chất lượng và shadow tự chặn và giữ nguyên V1.
- *"Tại sao không lấy luôn mọi biến có hệ số khác 0 của `LassoCV` như bài Motamedi (2024)?"*
  → Trích **Meinshausen & Bühlmann (JRSS-B 2010)**: `LassoCV` tối ưu sai số dự báo nên thường giữ nhiều biến nhiễu (kiểm chứng trực tiếp qua phép thử cột nhiễu dịch thời gian); kết hợp kiểm tra độ ổn định bằng bootstrap kiểm soát chặt dương tính giả.
- *"Tại sao khi chạy chọn tự động, Lasso + bootstrap đôi lúc bỏ sót biến lag quan trọng?"*
  → Trích **Zou & Hastie (JRSS-B 2005)**: dưới đa cộng tuyến giữa các lag gần nhau, phạt $L_1$ thuần chia trọng số bất ổn giữa các cột tương quan khiến khoảng tin cậy từng cột vắt qua 0. Vì vậy khóa luận đối chiếu song song **chọn theo nhóm đặc trưng** (`select_group_tscv`) cho mô hình cây và ghi nhận rõ đánh đổi này.
- *"Tại sao dùng khoảng tin cậy block-bootstrap 14 ngày thay vì t-test hoặc bootstrap từng ngày?"*
  → Trích **Künsch (Annals of Statistics 1989)** và **Tashman (IJF 2000)**: sai số dự báo theo ngày có tự tương quan theo tuần/đợt lễ nên bootstrap từng ngày làm hẹp giả tạo khoảng tin cậy, còn t-test trên trung bình phần dư chỉ kiểm định độ lệch (*bias*) chứ không so sánh độ chính xác (*pinball / RMSE*).

---

## 10. Trích dẫn BibTeX chuẩn (Đã đối chiếu DOI & trang)

```bibtex
% --- Ngày 1: DevOps, MLOps & Vòng đời dữ liệu ---
@inproceedings{sculley2015hidden,
  author    = {Sculley, D. and Holt, Gary and Golovin, Daniel and Davydov, Eugene and Phillips, Todd and Ebner, Dietmar and Chaudhary, Vinay and Young, Michael and Crespo, Jean-Fran{\c{c}}ois and Dennison, Dan},
  title     = {Hidden Technical Debt in Machine Learning Systems},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  volume    = {28},
  pages     = {2503--2511},
  year      = {2015}
}

@article{paleyes2022challenges,
  author    = {Paleyes, Andrei and Urma, Raoul-Gabriel and Lawrence, Neil D.},
  title     = {Challenges in Deploying Machine Learning: A Survey of Case Studies},
  journal   = {ACM Computing Surveys},
  volume    = {55},
  number    = {6},
  articleno = {118},
  pages     = {1--29},
  year      = {2022},
  doi       = {10.1145/3533378}
}

@inproceedings{amershi2019software,
  author    = {Amershi, Saleema and Begel, Andrew and Bird, Christian and DeLine, Robert and Gall, Harald and Kamar, Ece and Nagappan, Nachiappan and Nushi, Besmira and Zimmermann, Thomas},
  title     = {Software Engineering for Machine Learning: A Case Study},
  booktitle = {Proceedings of the 41st International Conference on Software Engineering: Software Engineering in Practice (ICSE-SEIP)},
  pages     = {291--300},
  year      = {2019},
  doi       = {10.1109/ICSE-SEIP.2019.00042}
}

@inproceedings{polyzotis2017data,
  author    = {Polyzotis, Neoklis and Roy, Sudip and Whang, Steven Euijong and Zinkevich, Martin},
  title     = {Data Management Challenges in Production Machine Learning},
  booktitle = {Proceedings of the 2017 ACM International Conference on Management of Data (SIGMOD)},
  pages     = {1723--1726},
  year      = {2017},
  doi       = {10.1145/3035918.3054782}
}

@article{polyzotis2018data,
  author    = {Polyzotis, Neoklis and Roy, Sudip and Whang, Steven Euijong and Zinkevich, Martin},
  title     = {Data Lifecycle Challenges in Production Machine Learning: A Survey},
  journal   = {ACM SIGMOD Record},
  volume    = {47},
  number    = {2},
  pages     = {17--28},
  year      = {2018},
  doi       = {10.1145/3299887.3299891}
}

% --- Ngày 2: Chọn đặc trưng, Đa cộng tuyến & Đánh giá chuỗi thời gian ---
@article{meinshausen2010stability,
  author    = {Meinshausen, Nicolai and B{\"u}hlmann, Peter},
  title     = {Stability Selection},
  journal   = {Journal of the Royal Statistical Society: Series B (Statistical Methodology)},
  volume    = {72},
  number    = {4},
  pages     = {417--473},
  year      = {2010},
  doi       = {10.1111/j.1467-9868.2010.00740.x}
}

@article{zou2005regularization,
  author    = {Zou, Hui and Hastie, Trevor},
  title     = {Regularization and Variable Selection via the Elastic Net},
  journal   = {Journal of the Royal Statistical Society: Series B (Statistical Methodology)},
  volume    = {67},
  number    = {2},
  pages     = {301--320},
  year      = {2005},
  doi       = {10.1111/j.1467-9868.2005.00503.x}
}

@article{bergmeir2018note,
  author    = {Bergmeir, Christoph and Hyndman, Rob J. and Koo, Bonsoo},
  title     = {A Note on the Validity of Cross-Validation for Evaluating Autoregressive Time Series Prediction},
  journal   = {Computational Statistics \& Data Analysis},
  volume    = {120},
  pages     = {70--83},
  year      = {2018},
  doi       = {10.1016/j.csda.2017.11.003}
}

@article{tashman2000out,
  author    = {Tashman, Leonard J.},
  title     = {Out-of-sample tests of forecasting accuracy: an analysis and review},
  journal   = {International Journal of Forecasting},
  volume    = {16},
  number    = {4},
  pages     = {437--450},
  year      = {2000},
  doi       = {10.1016/S0169-2070(00)00065-0}
}

@article{kunsch1989jackknife,
  author    = {K{\"u}nsch, Hans R.},
  title     = {The Jackknife and the Bootstrap for General Stationary Observations},
  journal   = {The Annals of Statistics},
  volume    = {17},
  number    = {3},
  pages     = {1217--1241},
  year      = {1989},
  doi       = {10.1214/aos/1176347265}
}
```

---

## 11. Tiến độ cập nhật Knowledge Base

- [x] **Ngày 1 — Nền tảng DevOps & MLOps (đã hoàn tất):** Sculley et al. (2015, NeurIPS A\*), Paleyes et al. (2022, ACM CSUR Q1), Amershi et al. (2019, ICSE A\*), Polyzotis et al. (2017, SIGMOD A\*).
- [x] **Ngày 2 — Chọn đặc trưng & Đánh giá chuỗi thời gian (đã hoàn tất):** Meinshausen & Bühlmann (2010, JRSS-B Q1), Zou & Hastie (2005, JRSS-B Q1), Bergmeir et al. (2018, CSDA Q1), Tashman (2000, IJF Q1), Künsch (1989, Annals of Statistics Q1).
- [ ] **Ngày 3 — Dự báo phân vị, Hiệu chỉnh trực tuyến & Miền nhu cầu máu (chờ đọc & bổ sung):** Gneiting & Raftery (2007, JASA Q1), Romano et al. (2019, NeurIPS A\*), Gibbs & Candès (2021, NeurIPS A\*), Makridakis et al. (2022, IJF Q1), Motamedi, Li, & Down (2025, EJOR Q1 / ABDC A\*).
