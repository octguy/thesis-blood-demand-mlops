# 03 — Cơ sở học thuật nền tảng về MLOps & Vòng đời Mô hình AI (Knowledge Base)

> Tổng hợp các bài báo bình duyệt chuẩn **SCImago Q1 (đúng chuyên ngành)** hoặc **CORE A\*** phục vụ Chương 1 (Đặt vấn đề), Chương 2 (Cơ sở lý thuyết), Chương 3 (Kiến trúc hệ thống DevOps/MLOps), Chương 4 (Thực nghiệm ML) và Chương 5 (Đánh giá & Hạn chế) của khóa luận.
> Tài liệu này tổng hợp trọn bộ 3 đợt tài liệu đã đọc & xác nhận (15 bài báo chuẩn **SCImago Q1 đúng chuyên ngành** hoặc **CORE / ICORE A\***):
> - **Đợt 1 (Ngày 1 — đã hoàn tất):** 3 bài trụ cột DevOps/MLOps (`Sculley et al. 2015`, `Paleyes et al. 2022`, `Amershi et al. 2019`) + 1 bài bổ trợ quản trị dữ liệu (`Polyzotis et al. 2017`).
> - **Đợt 2 (Ngày 2 — đã hoàn tất):** 5 bài Q1 về chọn đặc trưng, đa cộng tuyến và đánh giá chuỗi thời gian (`Meinshausen & Bühlmann 2010`, `Zou & Hastie 2005`, `Bergmeir et al. 2018`, `Tashman 2000`, `Künsch 1989`).
> - **Đợt 3 (Ngày 3 — đã hoàn tất):** 6 bài Q1/A\* về chấm điểm xác suất, hiệu chỉnh trực tuyến, benchmark dự báo bất định và miền nhu cầu máu (`Gneiting & Raftery 2007`, `Romano et al. 2019`, `Gibbs & Candès 2021`, `Chernozhukov et al. 2010`, `Makridakis et al. 2022`, `Motamedi et al. 2025`).
>
> **Bảo mật:** tài liệu chỉ chứa kiến thức học thuật và ánh xạ kiến trúc mã nguồn, không ghi bất kỳ số liệu nào sinh ra từ dữ liệu bệnh viện.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm các từ **mới** chưa được giải thích ở các tài liệu trước.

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
| ACI | Adaptive Conformal Inference | Hiệu chỉnh conformal thích nghi trực tuyến: tự điều chỉnh mức lỗi mục tiêu $\alpha_t$ hằng ngày khi chuỗi dữ liệu bị drift |
| Base-stock policy | Chính sách tồn kho chuẩn (đặt bù lên mức trần) | Mỗi kỳ đặt hàng đủ để đưa tồn kho hiện có lên một ngưỡng mục tiêu $S$; khi kết hợp dự báo, ngưỡng này thay đổi động theo trạng thái |
| Calibration vs. Sharpness | Độ chuẩn xác (hiệu chỉnh) vs. Độ sắc nét | Calibration: khoảng 80% thực sự chứa ~80% số ngày thật. Sharpness: khoảng dự báo đủ hẹp để hữu ích ra quyết định |
| CQR | Conformalized Quantile Regression | Kết hợp hồi quy phân vị (độ rộng thích nghi) với hiệu chỉnh conformal trên điểm lệch khoảng (đảm bảo độ phủ hữu hạn mẫu) |
| Distribution-free | Không phụ thuộc phân phối | Bảo chứng toán học đúng mà không cần giả định dữ liệu tuân theo phân phối chuẩn hay bất kỳ họ phân phối tham số nào |
| Exchangeability | Tính hoán đổi được | Giả định các điểm dữ liệu hiệu chỉnh và điểm mới có cùng phân phối bất kể thứ tự (bị vi phạm khi chuỗi thời gian drift) |
| Interval score / Pinball loss | Điểm khoảng / Hàm mất mát phân vị | Quy tắc chấm điểm đúng (*strictly proper*): phạt cả độ rộng khoảng lẫn khoảng cách trượt ra ngoài biên theo hệ số $2/\alpha$ |
| Quantile crossing / Rearrangement | Giao cắt phân vị / Sắp xếp lại | Khi huấn luyện riêng $q_{0.1}, q_{0.5}, q_{0.9}$, đôi khi $q_{0.1} > q_{0.5}$; sắp xếp tăng dần từng dòng loại giao cắt mà không làm tăng sai số |
| Strictly proper scoring rule | Quy tắc chấm điểm đúng nghiêm ngặt | Thước đo mà dự báo chỉ đạt điểm kỳ vọng tốt nhất khi báo đúng phân phối/phân vị thật, không thể "lách luật" |

---

## 0. Tóm tắt nhanh & Bảng đối chiếu xếp hạng SCImago / ICORE (Trọn bộ Ngày 1–3)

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

### Đợt 3 — Chấm điểm Xác suất, Hiệu chỉnh Trực tuyến & Miền Nhu cầu Máu
| Mã | Bài báo | Nơi công bố | Xếp hạng & Chỉ số xác thực (đúng chuyên ngành) | Liên kết đối chiếu chính thức | Dùng ở đâu trong khóa luận |
|---|---|---|---|---|---|
| **P1** | Gneiting & Raftery (2007) | *JASA* 102(477), pp. 359–378 | **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.79–4.10**, **H-index ≥ 241** · ISSN `0162-1459` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0162-1459) · [DOI](https://doi.org/10.1198/016214506000001437) | Chương 2–4: cơ sở toán học của `pinball loss` & `Interval Score` (`src/bloodcast/ops/scoring.py`) |
| **P2** | Romano, Patterson, & Candès (2019) | *NeurIPS 32* | **CORE / ICORE A\*** (*AI / Machine Learning*) · SCImago Proceedings: **SJR ≈ 2.15**, **H-index = 479** · ISSN `1049-5258` | [ICORE Portal](https://portal.core.edu.au/conf-ranks/?search=NeurIPS&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=1049-5258) · [arXiv](https://arxiv.org/abs/1905.03222) | Chương 2–4: cơ sở **CQR** khắc phục khoảng phân vị quá hẹp nhưng giữ độ rộng thích nghi (`calibration.py`) |
| **P3** | Gibbs & Candès (2021) | *NeurIPS 34*, pp. 1660–1672 | **CORE / ICORE A\*** (*AI / Machine Learning*) · SCImago Proceedings: **SJR ≈ 2.15**, **H-index = 479** · ISSN `1049-5258` | [ICORE Portal](https://portal.core.edu.au/conf-ranks/?search=NeurIPS&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=1049-5258) · [arXiv](https://arxiv.org/abs/2106.00170) | Chương 2–4: cơ sở **ACI** thích nghi mức lỗi $\alpha_t$ trực tuyến khi chuỗi nhu cầu drift (`calibration.py`) |
| **P4** | Chernozhukov, Fernández-Val, & Galichon (2010) *(bổ trợ)* | *Econometrica* 78(3), pp. 1093–1125 | **SCImago Q1** (*Economics and Econometrics*) · **SJR ≈ 19.94**, **H-index ≈ 242** · ISSN `0012-9682` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0012-9682) · [DOI](https://doi.org/10.3982/ECTA7880) | Chương 3–4: biện minh sắp xếp lại phân vị chống giao cắt (`QuantileSetModel`, `clean_quantiles`) |
| **P5** | Makridakis et al. (2022) | *International Journal of Forecasting* 38(4), pp. 1365–1385 | **SCImago Q1** (*Decision Sciences* / *Business, Management & Accounting*) · **SJR ≈ 2.27**, **H-index = 135** · ISSN `0169-2070` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0169-2070) · [DOI](https://doi.org/10.1016/j.ijforecast.2021.10.009) | Chương 2, 4: benchmark M5 Uncertainty — chuẩn pinball loss, vai trò chính quy hóa, hiệu chỉnh hậu kỳ và độ khó chuỗi thưa |
| **P6** | Motamedi, Li, & Down (2025) | *European Journal of Operational Research* 329(1), pp. 124–137 | **SCImago Q1** (*Management Science and Operations Research*) · **ABDC A\*** · **SJR ≈ 2.37**, **H-index ≈ 333** · ISSN `0377-2217` | [SCImago](https://www.scimagojr.com/journalsearch.php?q=0377-2217) · [DOI](https://doi.org/10.1016/j.ejor.2025.07.009) | Chương 1, 3, 5: neo miền ứng dụng máu chuẩn Q1 OR — liên kết dự báo ML với tồn kho hạn dùng ngắn và giải thích ranh giới phạm vi khóa luận |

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
| **4. Triển khai & Vận hành** (*Model Deployment*) | Tích hợp vào quy trình làm việc của người dùng cuối, giám sát liên tục sau triển khai, cập nhật không gián đoạn dịch vụ, khả năng rollback tức thì khi bản mới suy giảm | Phục vụ dự báo theo lô hằng đêm (`Prefect`), API đọc nhanh (`FastAPI`), giao diện trực quan cho ngân hàng máu (`Streamlit`), lưu model đang chạy trong SQLite rồi đồng bộ alias `@champion`/`@challenger` lên `MLflow`, rollback bằng một lệnh hoặc một nút trong bản demo, và hạ tầng kéo tự động bằng `Argo CD` trên K3s |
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
  - `notebooks/eda.ipynb` đáp ứng bước *Data Understanding* (phát hiện khoảng trống ngày, phân bố 0 dày ở tủa lạnh để không ép chạy ML).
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
  - Giải thích rõ ràng hiện tượng thực nghiệm quan sát thấy trong `notebooks/predictor_selection.ipynb`: khi các biến lịch sử (`yesterday_Usage`, `lastWeek_Usage`, các lag) hoặc biến thời tiết (`temp_max`, `temp_min`) tương quan với nhau, bộ lọc từng cột bằng Lasso + bootstrap có thể bị suy giảm độ nhạy (**false negatives** — được đo minh bạch qua chế độ `mode="collinear"` trong `run_planted_signal_calibration`).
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
  - **Ánh xạ vào `bloodcast`:** Nền tảng của `src/bloodcast/backtest.py`, `expanding_origins` trong `notebooks/predictor_selection.ipynb` và chu trình `replay_selection_cycle` trong `src/bloodcast/selection.py` (cửa sổ mở rộng bảo toàn đầy đủ mùa lễ/Tết khi lịch sử còn ngắn).
- **[S5] Künsch, H. R. (1989).** *The Jackknife and the Bootstrap for General Stationary Observations*. The Annals of Statistics, 17(3), pp. 1217–1241. DOI: [10.1214/aos/1176347265](https://doi.org/10.1214/aos/1176347265).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*; *Statistics, Probability and Uncertainty*) · **SJR ≈ 3.70**, **H-index = 213**, ISSN `0090-5364` / `2168-8966` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0090-5364)).
  - **Đóng góp cốt lõi:** Đề xuất **moving-block bootstrap**: thay vì lấy mẫu lặp từng quan sát độc lập (làm vỡ cấu trúc tự tương quan và khiến khoảng tin cậy bị hẹp giả tạo), ta lấy mẫu lặp các **khối liên tiếp độ dài $l$** để bảo toàn cấu trúc phụ thuộc ngắn hạn của chuỗi thời gian.
  - **Ánh xạ vào `bloodcast`:** Nền tảng toán học trực tiếp của `contiguous_block_indices` và `paired_metric_gain` (`src/bloodcast/selection.py`) — lấy mẫu lặp theo cặp các khối 7 ngày liên tục (trọn 1 tuần) **nằm trọn bên trong từng đoạn ngày không đứt quãng** (không vòng nối cuối-về-đầu và không bắc cầu qua tháng bị thiếu dữ liệu), thay thế cho kiểm định t-test trên phần dư trung bình vốn chỉ đo độ lệch (*bias*) chứ không đo độ chính xác.

---

## 9. [P1] Gneiting & Raftery (2007) — Quy tắc chấm điểm đúng cho dự báo xác suất & khoảng dự báo

- **Trích dẫn:** Gneiting, T., & Raftery, A. E. (2007). *Strictly Proper Scoring Rules, Prediction, and Estimation*. Journal of the American Statistical Association (JASA), 102(477), pp. 359–378. DOI: [10.1198/016214506000001437](https://doi.org/10.1198/016214506000001437).
- **Độ uy tín xác thực:** **SCImago Q1** (*Statistics and Probability*) · **SJR ≈ 3.79–4.10**, **H-index ≥ 241**, ISSN `0162-1459` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0162-1459)).
- **Luận điểm trung tâm:**
  - Dự báo xác suất phải tối đa hóa **độ sắc nét** (*sharpness* — khoảng đủ hẹp) dưới ràng buộc **độ chuẩn xác** (*calibration* — tần suất thực tế khớp mức danh nghĩa).
  - Một **quy tắc chấm điểm đúng nghiêm ngặt** (*strictly proper scoring rule*) đảm bảo mô hình chỉ đạt điểm kỳ vọng tối ưu khi báo trung thực phân phối/phân vị thật — khác với **độ phủ đơn thuần** (*coverage*), vốn có thể bị gian lận bằng cách dự báo khoảng thật rộng.
  - **Interval Score (§6.2):** với khoảng dự báo mức $(1 - \alpha)$ là $[l, u]$ (tại 80% thì $\alpha = 0{,}2$, $[l, u] = [q_{0{,}1}, q_{0{,}9}]$):
    $$S_{\alpha}^{\text{int}}(l, u; y) = (u - l) + \frac{2}{\alpha}(l - y)\,\mathbb{I}\{y < l\} + \frac{2}{\alpha}(y - u)\,\mathbb{I}\{y > u\}$$
    Trong khoảng vẫn bị phạt theo **độ rộng** $(u - l)$; rơi ra ngoài bị phạt **nặng hơn** theo tuyến tính của khoảng cách trượt ($2/\alpha = 10\times$ ở mức 80%), nhờ đó trượt nhẹ 1 túi không bị coi tệ ngang trượt 15 túi.
- **Cầu nối đại số trực tiếp vào `bloodcast` (`src/bloodcast/ops/scoring.py` & `src/bloodcast/selection.py`):**
  - Tổng hai hàm pinball tại $q_{0{,}1}$ và $q_{0{,}9}$ bằng đúng $\frac{\alpha}{2} S_{\alpha}^{\text{int}} = 0{,}1 \cdot S_{0{,}2}^{\text{int}}$, nên **Pinball trung bình trên `[0.1, 0.5, 0.9]`** bằng chính xác:
    $$\text{Mean Pinball}(q_{0{,}1}, q_{0{,}5}, q_{0{,}9}; y) = \frac{1}{3}\Big(0{,}1 \cdot S_{0{,}2}^{\text{int}}(q_{0{,}1}, q_{0{,}9}; y) + 0{,}5\,|y - q_{0{,}5}|\Big)$$
  - Nhờ đó, một thước đo duy nhất (đọc được trực tiếp theo đơn vị túi máu) đánh giá đồng thời **Interval Score chuẩn 80%** và **sai số tuyệt đối của trung vị $q_{0{,}5}$**.

---

## 10. [P2] Romano et al. (2019), [P3] Gibbs & Candès (2021) & [P4] Chernozhukov et al. (2010) — Hiệu chỉnh khoảng dự báo trực tuyến

- **[P2] Romano, Y., Patterson, E., & Candès, E. J. (2019).** *Conformalized Quantile Regression*. Advances in Neural Information Processing Systems (NeurIPS), 32. ([arXiv:1905.03222](https://arxiv.org/abs/1905.03222)).
  - **Độ uy tín xác thực:** **CORE / ICORE A\*** (*AI / ML*) · SCImago Proceedings **SJR ≈ 2.15**, **H-index = 479**, ISSN `1049-5258` ([ICORE](https://portal.core.edu.au/conf-ranks/?search=NeurIPS&by=all&source=CORE2023&sort=atitle&page=1) · [SCImago](https://www.scimagojr.com/journalsearch.php?q=1049-5258)).
  - **Vấn đề giải quyết:** Hồi quy phân vị (`QR`) có độ rộng thích nghi theo từng ngày nhưng thường phủ thiếu ngoài mẫu; ngược lại, *split conformal regression* truyền thống đảm bảo độ phủ 80% nhờ lấy phân vị 80% của sai số tuyệt đối $|y - \hat{\mu}|$ trên tập hiệu chỉnh, nhưng lại cho **độ rộng cố định** mọi ngày.
  - **Cơ chế CQR:** trên các ngày hiệu chỉnh chưa thấy nhãn, tính điểm lệch có dấu so với hai vách dự báo thô $[\hat{q}_{0{,}1}, \hat{q}_{0{,}9}]$:
    $$E_i = \max(\hat{q}_{0{,}1}(x_i) - y_i,\;\; y_i - \hat{q}_{0{,}9}(x_i))$$
    ($E_i > 0$: khoảng trượt bao nhiêu túi cần nới ra; $E_i \le 0$: lọt bên trong và còn dư bao nhiêu tới vách gần nhất). Lấy $Q$ ở vị trí $\lceil (n + 1)(1 - \alpha) \rceil$ rồi xuất $[\hat{q}_{0{,}1} - Q,\; \hat{q}_{0{,}9} + Q]$. Đạt bảo chứng độ phủ $\ge 1 - \alpha$ **không phụ thuộc phân phối** trong hữu hạn mẫu dưới giả định *exchangeability* mà vẫn giữ được độ rộng thích nghi.
- **[P3] Gibbs, I., & Candès, E. J. (2021).** *Adaptive Conformal Inference Under Distribution Shift*. Advances in Neural Information Processing Systems (NeurIPS), 34, pp. 1660–1672. ([arXiv:2106.00170](https://arxiv.org/abs/2106.00170)).
  - **Độ uy tín xác thực:** **CORE / ICORE A\*** (*AI / ML*) · SCImago Proceedings **SJR ≈ 2.15**, **H-index = 479**, ISSN `1049-5258`.
  - **Cơ chế ACI:** vì dữ liệu nhu cầu máu theo thời gian có thể drift (vi phạm *exchangeability* của CQR tĩnh), ACI cập nhật trực tuyến mức lỗi mục tiêu theo sai sót vừa quan sát: $\alpha_{t+1} = \alpha_t + \gamma(\alpha_{\text{mục tiêu}} - \text{err}_t)$ (trượt liên tiếp thì $\alpha_t$ giảm → $Q$ nới rộng tự động; trúng liên tiếp thì thu gọn lại), đảm bảo tỷ lệ phủ dài hạn hội tụ đúng về $1 - \alpha_{\text{mục tiêu}}$ dưới phân phối dịch chuyển tùy ý. Bảo đảm này là của thuật toán trong bài với $\gamma > 0$. Hệ thống đang đặt $\gamma = 0$ và chỉ dùng cửa sổ trượt 56 ngày, nên **không** có bảo đảm đó; độ phủ được đo trên dữ liệu.
- **[P4 — Bổ trợ] Chernozhukov, V., Fernández-Val, I., & Galichon, A. (2010).** *Quantile and Probability Curves Without Crossing*. Econometrica, 78(3), pp. 1093–1125. DOI: [10.3982/ECTA7880](https://doi.org/10.3982/ECTA7880).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Economics and Econometrics*) · **SJR ≈ 19.94**, **H-index ≈ 242**, ISSN `0012-9682` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0012-9682)).
  - **Đóng góp & ánh xạ:** chứng minh việc sắp xếp tăng dần các ước lượng phân vị riêng lẻ (*monotonic rearrangement*) loại bỏ giao cắt phân vị ($q_{0{,}1} > q_{0{,}5}$) đồng thời không làm tăng sai số — hiện thực trực tiếp trong `QuantileSetModel` (`models.py`) và `clean_quantiles` (`selection.py`).
- **Ánh xạ tổng thể vào `src/bloodcast/ops/calibration.py`:** hiện thực CQR cửa sổ trượt 56 ngày (`gamma = 0` mặc định, có sẵn tùy chọn `gamma > 0` của ACI), **tách lớp hoàn toàn** với cổng chọn model (chỉ điều chỉnh khoảng hiển thị cho người dùng, không làm lệch việc so sánh mô hình ở gate/shadow).

---

## 11. [P5] Makridakis et al. (2022) & [P6] Motamedi, Li, & Down (2025) — Benchmark dự báo bất định & Miền ứng dụng ngân hàng máu

- **[P5] Makridakis, S., Spiliotis, E., Assimakopoulos, V., Chen, Z., Gaba, A., Tsetlin, I., & Winkler, R. L. (2022).** *The M5 uncertainty competition: Results, findings and conclusions*. International Journal of Forecasting, 38(4), pp. 1365–1385. DOI: [10.1016/j.ijforecast.2021.10.009](https://doi.org/10.1016/j.ijforecast.2021.10.009).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Decision Sciences* / *Business, Management and Accounting*) · **SJR ≈ 2.27**, **H-index = 135**, ISSN `0169-2070` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0169-2070)).
  - **Bốn bài học thực nghiệm khớp trực diện với `bloodcast`:**
    1. Chuẩn hóa đánh giá dự báo bất định theo **Scaled Pinball Loss (SPL / WSPL)** trên 42.840 chuỗi nhu cầu ngày.
    2. Cây gradient boosting (`LightGBM`) thống trị khi có **dữ liệu lớn xuyên chuỗi + kỹ nghệ đặc trưng + tinh chỉnh kỹ**; ngược lại, thiếu tinh chỉnh trên chuỗi đơn cỡ nhỏ dễ quá khớp — giải thích trực tiếp vì sao trong thực nghiệm của khóa luận, mô hình tuyến tính chính quy hóa (`Lasso + ResQ`) và `GBDT regularized` đều vượt xa `GBDT untuned V1`.
    3. Hồi quy phân vị ML thô thường **lệch hiệu chỉnh ở đuôi** và cần tầng **hiệu chỉnh thống kê / phân phối phần dư hậu kỳ** (khớp cả `Lasso + ResQ` lẫn `CQR/ACI`).
    4. Các chuỗi thưa, nhiều ngày bằng 0 (*intermittent demand*) vẫn rất khó với ML — củng cố quyết định sàng lọc sản phẩm (không ép chạy ML ngày cho chế phẩm thưa).
- **[P6] Motamedi, M., Li, N., & Down, D. G. (2025).** *Optimal ordering policy for perishable products by incorporating demand forecasts*. European Journal of Operational Research (EJOR), 329(1), pp. 124–137. DOI: [10.1016/j.ejor.2025.07.009](https://doi.org/10.1016/j.ejor.2025.07.009).
  - **Độ uy tín xác thực:** **SCImago Q1** (*Management Science and Operations Research*) · **ABDC A\*** · **SJR ≈ 2.37**, **H-index ≈ 333**, ISSN `0377-2217` ([SCImago](https://www.scimagojr.com/journalsearch.php?q=0377-2217)).
  - **Đóng góp cốt lõi:** Cùng nhóm tác giả với bài benchmark Motamedi et al. (2024, *PLOS ONE* — Q1 *Multidisciplinary*), nghiên cứu này chứng minh trong bài toán tồn kho sản phẩm hạn dùng ngắn (đặc biệt là **tiểu cầu**), khi tích hợp dự báo nhu cầu ML trượt gốc vào tối ưu tồn kho, chính sách tối ưu là **base-stock phụ thuộc trạng thái** (có thể xấp xỉ thực tế bằng *affine heuristic*), giúp đồng thời giảm cả **thiếu máu** (*shortage*) lẫn **hết hạn hủy bỏ** (*wastage*).
  - **Ánh xạ & ranh giới phạm vi khóa luận:** khẳng định giá trị nghiệp vụ thực tế của hệ thống MLOps giữ dự báo nhu cầu máu luôn chính xác và hiệu chỉnh tốt; đồng thời giải thích vì sao `bloodcast` xuất **dự báo nhu cầu phân vị `[q10, q50, q90]`** qua API chuẩn thay vì áp đặt công thức đặt hàng cố định (vốn cần chi phí thiếu/hủy, tồn kho theo tuổi túi và thời gian giao hàng riêng từng bệnh viện).

---

## 12. Hướng dẫn sử dụng khi viết báo cáo & Trả lời hội đồng bảo vệ

### Ánh xạ theo chương khóa luận
- **Chương 1 (Đặt vấn đề):** Trích **Sculley et al. (2015)** (mã ML chỉ là phần nhỏ; nợ kỹ thuật tích tụ chi phí bảo trì), **Amershi et al. (2019)** (3 khác biệt giữa DevOps và MLOps), và **Motamedi et al. (2025, EJOR)** (giá trị thực tế của dự báo nhu cầu trong giảm thiếu/hủy chế phẩm máu).
- **Chương 2 (Cơ sở lý thuyết):**
  - *DevOps & MLOps:* **Amershi et al. (2019)** (9 giai đoạn), **Paleyes et al. (2022)** (4 giai đoạn triển khai + yếu tố tin cậy/bảo mật), **Polyzotis et al. (2017)** (vòng đời dữ liệu), **Sculley et al. (2015)** (nợ kỹ thuật).
  - *Chọn đặc trưng & Đánh giá chuỗi thời gian:* **Meinshausen & Bühlmann (2010)**, **Zou & Hastie (2005)**, **Bergmeir et al. (2018)**, **Tashman (2000)**, **Künsch (1989)**.
  - *Dự báo xác suất & Hiệu chỉnh:* **Gneiting & Raftery (2007)** (Proper Scoring / Interval Score), **Romano et al. (2019)** (CQR), **Gibbs & Candès (2021)** (ACI), **Chernozhukov et al. (2010)** (chống giao cắt phân vị), **Makridakis et al. (2022)** (M5 Uncertainty).
- **Chương 3 (Thiết kế & Triển khai hệ thống):** Ánh xạ từng thành phần `bloodcast` vào khung của **Sculley (2015)**, **Paleyes (2022)**, **Polyzotis (2017)**, **Gneiting & Raftery (2007)** (`scoring.py`), **Romano (2019) / Gibbs (2021)** (`calibration.py`), **Chernozhukov (2010)** (`models.py`), và giải thích ranh giới tách rời *dự báo* với *chính sách đặt hàng* theo **Motamedi et al. (2025)**.
- **Chương 4 (Thực nghiệm ML & Tự động chọn đặc trưng):** Dùng **Meinshausen & Bühlmann (2010)**, **Zou & Hastie (2005)**, **Bergmeir et al. (2018)**, **Tashman (2000)**, **Künsch (1989)** và **Makridakis et al. (2022)** để giải thích kết quả chọn đặc trưng, sự vượt trội của `Lasso + ResQ` / `GBDT regularized` so với `GBDT untuned V1`, và quyết định sàng lọc sản phẩm thưa.
- **Chương 5 (Thảo luận & Hạn chế):** Trích **Sculley et al. (2015)** (*abstraction debt*, *process management debt*), **Paleyes et al. (2022)** (*feedback loop*, ngoại lệ không dùng *data augmentation* nhân tạo để tránh méo phân phối lâm sàng), **Zou & Hastie (2005)** (hướng mở rộng Elastic Net khi có biến lâm sàng tương quan), và **Motamedi et al. (2025)** (hướng ghép tầng tối ưu tồn kho ở bước phát triển tiếp theo).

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
  → Trích **Künsch (Annals of Statistics 1989)** (không trích Tashman 2000 ở đây: bài đó không nói về bootstrap hay khoảng tin cậy): sai số dự báo theo ngày có tự tương quan theo tuần/đợt lễ nên bootstrap từng ngày làm hẹp giả tạo khoảng tin cậy, còn t-test trên trung bình phần dư chỉ kiểm định độ lệch (*bias*) chứ không so sánh độ chính xác (*pinball / RMSE*).
- *"Tại sao chấm điểm chính bằng mean pinball loss thay vì RMSE hay độ phủ (coverage)?"*
  → Trích **Gneiting & Raftery (JASA 2007)** và **Makridakis et al. (IJF 2022)**: RMSE chỉ đo điểm trung bình, còn coverage đơn thuần có thể gian lận bằng khoảng cực rộng. Mean pinball trên `[0.1, 0.5, 0.9]` tương đương đại số với tổ hợp **Interval Score 80%** (phạt độ rộng + $10\times$ khoảng cách trượt ngoài biên) cộng **MAE trung vị** — là quy tắc chấm điểm đúng nghiêm ngặt.
- *"Vì sao phải thêm tầng CQR/ACI ở lúc phục vụ thay vì tin luôn khoảng phân vị của GBDT?"*
  → Trích **Romano et al. (NeurIPS 2019)**, **Gibbs & Candès (NeurIPS 2021)** và **Makridakis et al. (IJF 2022)**: hồi quy phân vị cây trên dữ liệu cỡ nhỏ thường quá khớp và phủ thiếu ngoài mẫu; CQR dùng phân vị 80% của điểm lệch có dấu $E_i = \max(\hat{q}_{0{,}1} - y_i,\; y_i - \hat{q}_{0{,}9})$ để đưa độ phủ lại gần 80% mà vẫn giữ độ rộng thích nghi. Bảo đảm của CQR cần các ngày trao đổi được cho nhau, điều chuỗi thời gian không có; bảo đảm của ACI cần $\gamma > 0$, còn hệ thống dùng $\gamma = 0$. Vì vậy căn cứ của nhóm là độ phủ đo được, không phải định lý.
- *"Tại sao hệ thống chỉ dự báo nhu cầu mà không tính luôn số túi máu cần đặt?"*
  → Trích **Motamedi, Li, & Down (EJOR 2025)**: chính sách đặt máu tối ưu cho sản phẩm hạn dùng ngắn phụ thuộc thêm vào tồn kho hiện tại theo tuổi túi, thời gian giao hàng và tỷ lệ chi phí thiếu/hủy riêng từng bệnh viện. Khóa luận tách bạch lớp MLOps dự báo phân vị chuẩn hóa để có thể ghép vào bất kỳ chính sách đặt hàng nào ở tầng nghiệp vụ.

---

## 13. Trích dẫn BibTeX chuẩn (Đã đối chiếu DOI & trang)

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

% --- Ngày 3: Chấm điểm xác suất, Hiệu chỉnh trực tuyến & Miền nhu cầu máu ---
@article{gneiting2007strictly,
  author    = {Gneiting, Tilmann and Raftery, Adrian E.},
  title     = {Strictly Proper Scoring Rules, Prediction, and Estimation},
  journal   = {Journal of the American Statistical Association},
  volume    = {102},
  number    = {477},
  pages     = {359--378},
  year      = {2007},
  doi       = {10.1198/016214506000001437}
}

@inproceedings{romano2019conformalized,
  author    = {Romano, Yaniv and Patterson, Evan and Cand{\`e}s, Emmanuel J.},
  title     = {Conformalized Quantile Regression},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  volume    = {32},
  year      = {2019},
  url       = {https://arxiv.org/abs/1905.03222}
}

@inproceedings{gibbs2021adaptive,
  author    = {Gibbs, Isaac and Cand{\`e}s, Emmanuel J.},
  title     = {Adaptive Conformal Inference Under Distribution Shift},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  volume    = {34},
  pages     = {1660--1672},
  year      = {2021},
  url       = {https://arxiv.org/abs/2106.00170}
}

@article{chernozhukov2010quantile,
  author    = {Chernozhukov, Victor and Fern{\'a}ndez-Val, Iv{\'a}n and Galichon, Alfred},
  title     = {Quantile and Probability Curves Without Crossing},
  journal   = {Econometrica},
  volume    = {78},
  number    = {3},
  pages     = {1093--1125},
  year      = {2010},
  doi       = {10.3982/ECTA7880}
}

@article{makridakis2022m5,
  author    = {Makridakis, Spyros and Spiliotis, Evangelos and Assimakopoulos, Vassilios and Chen, Zhi and Gaba, Anil and Tsetlin, Ilia and Winkler, Robert L.},
  title     = {The M5 uncertainty competition: Results, findings and conclusions},
  journal   = {International Journal of Forecasting},
  volume    = {38},
  number    = {4},
  pages     = {1365--1385},
  year      = {2022},
  doi       = {10.1016/j.ijforecast.2021.10.009}
}

@article{motamedi2025optimal,
  author    = {Motamedi, Maryam and Li, Na and Down, Douglas G.},
  title     = {Optimal ordering policy for perishable products by incorporating demand forecasts},
  journal   = {European Journal of Operational Research},
  volume    = {329},
  number    = {1},
  pages     = {124--137},
  year      = {2025},
  doi       = {10.1016/j.ejor.2025.07.009}
}
```

---

## 14. Tiến độ cập nhật Knowledge Base

- [x] **Ngày 1 — Nền tảng DevOps & MLOps (đã hoàn tất):** Sculley et al. (2015, NeurIPS A\*), Paleyes et al. (2022, ACM CSUR Q1), Amershi et al. (2019, ICSE A\*), Polyzotis et al. (2017, SIGMOD A\*).
- [x] **Ngày 2 — Chọn đặc trưng & Đánh giá chuỗi thời gian (đã hoàn tất):** Meinshausen & Bühlmann (2010, JRSS-B Q1), Zou & Hastie (2005, JRSS-B Q1), Bergmeir et al. (2018, CSDA Q1), Tashman (2000, IJF Q1), Künsch (1989, Annals of Statistics Q1).
- [x] **Ngày 3 — Dự báo phân vị, Hiệu chỉnh trực tuyến & Miền nhu cầu máu (đã hoàn tất):** Gneiting & Raftery (2007, JASA Q1), Romano et al. (2019, NeurIPS A\*), Gibbs & Candès (2021, NeurIPS A\*), Chernozhukov et al. (2010, Econometrica Q1), Makridakis et al. (2022, IJF Q1), Motamedi, Li, & Down (2025, EJOR Q1 / ABDC A\*).
