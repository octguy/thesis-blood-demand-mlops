# Hướng giải quyết: Dự báo nhu cầu máu cho bệnh viện

> Tài liệu làm việc của nhóm — cập nhật khi có thông tin mới từ thầy / bệnh viện.
> Đọc kèm: [01 — Tóm tắt sách MLOps](01-tom-tat-sach-DMLS-MLOps.md), [02 — Nhận xét luận văn mẫu](02-nhan-xet-luan-van-tham-khao.md)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–02 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Khái niệm chung và quy trình
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Critical path | | Đường găng: việc mà nếu chậm thì cả dự án chậm theo |
| End-to-end | | Từ đầu đến cuối: chạy trọn cả quy trình, không bỏ khâu nào |
| Slide | | Trang trình chiếu khi báo cáo |

### Nghiệp vụ máu và y tế
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Census | | Số bệnh nhân đang nằm viện tại một thời điểm |
| Chế phẩm máu | Blood product / component | Máu sau khi tách thành các thành phần riêng |
| Cryo | Cryoprecipitate | Tủa lạnh: chế phẩm chứa yếu tố đông máu |
| EHR | Electronic Health Record | Hồ sơ bệnh án điện tử |
| FFP | Fresh Frozen Plasma | Huyết tương tươi đông lạnh |
| Hb | Hemoglobin | Chỉ số xét nghiệm; thấp thì có thể cần truyền hồng cầu |
| ICU | Intensive Care Unit | Khoa hồi sức tích cực |
| Issue | | Xuất máu ra khỏi kho để truyền |
| PLT | Platelets | Tiểu cầu: hạn dùng rất ngắn (~5–7 ngày), biến động mạnh |
| PRBC | Packed Red Blood Cells | Khối hồng cầu (cách ghi trong dữ liệu nước ngoài) |
| RBC | Red Blood Cells | Hồng cầu lắng: chế phẩm dùng nhiều nhất |
| Shortage | | Thiếu máu trong kho |
| Wastage | | Máu bị hủy do hết hạn |

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Blood issues | | Số đơn vị máu được **cấp phát** từ kho cho bệnh viện / bệnh nhân. Gần với nhu cầu hơn số lượt hiến |
| CC BY 4.0 | Creative Commons Attribution 4.0 | Giấy phép mở: được tải, dùng, sửa dữ liệu tự do, chỉ cần ghi rõ nguồn |
| Date-shifted | | Ngày tháng trong dữ liệu bị dịch đi để ẩn danh (không phải ngày thật) |
| Null / Missing values | | Giá trị rỗng / bị thiếu |
| Synthetic data | | Dữ liệu giả lập do mình tự sinh ra, cùng cấu trúc và quy luật với dữ liệu thật |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| CART | Classification And Regression Tree | Cây quyết định: chia dữ liệu bằng các câu hỏi có/không liên tiếp |
| Chronos / TimesFM | | Foundation model chuỗi thời gian của Amazon / Google, dự báo được mà không cần train |
| DNN | Deep Neural Network | Mạng nơ-ron nhiều lớp |
| ETS / Holt-Winters | Error, Trend, Seasonality | Model làm trơn hàm mũ, có xu hướng và mùa vụ |
| Foundation model | | Model rất lớn được train sẵn trên lượng dữ liệu khổng lồ, dùng được cho nhiều bài toán |
| Hierarchical forecasting | | Dự báo theo cấp: tổng toàn viện và từng nhóm máu, sao cho các phần cộng lại khớp với tổng |
| kNN | k-Nearest Neighbors | Dự đoán dựa trên k điểm dữ liệu giống nhất trong quá khứ |
| Multivariate / Univariate | | Đa biến (dùng nhiều biến đầu vào) / đơn biến (chỉ dùng lịch sử của chính chuỗi đó) |
| Prophet | | Thư viện dự báo của Facebook (Meta), dễ dùng |
| Random Forest | | Nhiều cây quyết định cùng dự đoán rồi lấy trung bình |
| TFT | Temporal Fusion Transformer | Model deep learning dự báo, có dùng biến ngoại sinh |
| Time series | | Chuỗi thời gian: dữ liệu ghi theo thứ tự thời gian |
| Zero-shot | | Dùng model có sẵn dự báo ngay, không cần train trên dữ liệu của mình |

### Đánh giá và metric — Cách chia dữ liệu và đánh giá
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Cross-validation | | Đánh giá model trên nhiều lần chia dữ liệu khác nhau để kết quả ổn định hơn |

### Đánh giá và metric — Metric cho bài toán dự báo số (đề tài máu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Coverage | | Tỷ lệ số ngày giá trị thật nằm trong khoảng dự báo |
| MAPE | Mean Absolute Percentage Error | Sai số theo %; không dùng được khi giá trị thật = 0 |

### Giám sát và train lại
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Trigger / Retrain trigger | | Điều kiện kích hoạt train lại: theo thời gian, hiệu suất, khối lượng dữ liệu, drift |

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| CD | Continuous Delivery | Tự động đóng gói và triển khai bản mới |
| DOCX | | Định dạng file Word |
| KB | Kilobyte | Đơn vị dung lượng, 1 MB = 1.000 KB |
| Lint | | Kiểm tra code có đúng quy ước viết không |
| Repo | Repository | Kho chứa code của dự án (quản lý bằng Git) |
| Sheet | | Một trang tính trong file Excel |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| Darts / sktime | Thư viện Python cho chuỗi thời gian |
| SQLite / PostgreSQL | Hệ quản trị CSDL (SQLite: một file, đơn giản; PostgreSQL: đầy đủ) |
| statsforecast / mlforecast / neuralforecast | Ba thư viện Python của Nixtla: model thống kê / model ML (LightGBM) / model deep learning |

### Học thuật và tài liệu tham khảo
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| arXiv | | Trang đăng bài báo trước khi được duyệt |
| CITI | Collaborative Institutional Training Initiative | Khóa học online về đạo đức nghiên cứu, bắt buộc trước khi được cấp quyền MIMIC |
| DOI | Digital Object Identifier | Mã định danh duy nhất của một bài báo |
| FPP3 | *Forecasting: Principles and Practice*, 3rd ed. | Sách miễn phí về dự báo của Hyndman |
| Google Scholar | | Công cụ tìm bài báo khoa học |
| MIMIC-IV | Medical Information Mart for Intensive Care | Bộ dữ liệu ICU công khai (Mỹ), cần đăng ký xin quyền |
| NBA (Úc) | National Blood Authority | Cơ quan Máu quốc gia của Úc |
| PhysioNet | | Trang web cung cấp MIMIC và các bộ dữ liệu y tế khác |
| PLOS ONE | | Tạp chí khoa học truy cập mở |
| PMC | PubMed Central | Kho bài báo y sinh miễn phí |
| PNAS | Proceedings of the National Academy of Sciences | Tạp chí khoa học uy tín của Mỹ |
| Preprint | | Bản bài báo chưa qua phản biện |
| Scoping review / Systematic review | | Bài tổng quan các nghiên cứu về một chủ đề |
| Zenodo | | Kho lưu trữ dữ liệu và code nghiên cứu miễn phí của CERN; mỗi bộ dữ liệu có DOI riêng |

---

## 1. Hiểu bài toán (kiến thức nghiệp vụ tối thiểu)

### 1.1 Vì sao cần dự báo
Máu là hàng **dễ hỏng, không sản xuất được, phụ thuộc người hiến**. Ngân hàng máu bệnh viện luôn bị kẹp giữa hai rủi ro:
- **Thiếu (shortage)** → hoãn mổ, nguy hiểm tính mạng
- **Dư (wastage)** → máu hết hạn phải hủy, lãng phí tiền và công người hiến

Dự báo tốt giúp đặt hàng từ trung tâm truyền máu đúng lượng, đúng lúc.

### 1.2 Các chế phẩm máu và hạn dùng — quyết định horizon dự báo
| Chế phẩm | Hạn dùng (tham khảo) | Hệ quả cho bài toán |
|---|---|---|
| Hồng cầu lắng (RBC) | ~35–42 ngày | Dùng nhiều nhất, chuỗi ổn định → dễ dự báo nhất. Horizon 1–7 ngày |
| **Tiểu cầu (Platelets)** | **~5–7 ngày** | Biến động mạnh nhất, hủy nhiều nhất → **giá trị dự báo cao nhất** (paper Stanford tập trung vào đây). Horizon 1–3 ngày |
| Huyết tương tươi đông lạnh (FFP) | ~1 năm (đông lạnh) | Ít áp lực hạn dùng |
| Tủa lạnh (Cryo) | Đông lạnh | Dùng ít, chuỗi thưa |

Mỗi chế phẩm × **8 nhóm máu** (A/B/AB/O × Rh+/−) → có thể có tới vài chục chuỗi thời gian. Nhóm Rh− rất hiếm ở Việt Nam → chuỗi thưa, nhiều ngày = 0.

### 1.3 Yếu tố ảnh hưởng nhu cầu (gợi ý feature)
- **Lịch**: thứ trong tuần (cuối tuần ít mổ phiên → ít dùng), ngày lễ, **Tết Nguyên Đán** (giảm mổ phiên, đồng thời giảm người hiến)
- **Hoạt động bệnh viện**: số ca mổ *đã lên lịch* (biết trước → feature rất mạnh), số bệnh nhân nội trú, ICU, cấp cứu
- **Xét nghiệm**: số bệnh nhân có Hb thấp / tiểu cầu thấp (paper Stanford dùng số lượng xét nghiệm công thức máu bất thường)
- **Dịch bệnh**: **sốt xuất huyết** (mùa mưa) → nhu cầu tiểu cầu tăng mạnh — đặc thù Việt Nam, đáng khai thác
- **Bệnh lý**: khoa huyết học, ung bướu (hóa trị), sản khoa, chấn thương

### 1.4 Bẫy quan trọng: "đã dùng" ≠ "nhu cầu"
Dữ liệu chỉ ghi số đơn vị *đã xuất/truyền*. Ngày thiếu máu, bác sĩ phải hạn chế truyền → số liệu thấp hơn nhu cầu thật (**censored demand**). Đồng thời có thể có **feedback loop** (sách Ch.8). → Nêu rõ trong phần hạn chế; nếu có dữ liệu *yêu cầu dự trù* (request) thì nên dùng làm target thay vì *số đã xuất*.

---

## 2. Đóng khung bài toán ML (đề xuất)

> **Dự báo chuỗi thời gian đa biến (multivariate time-series forecasting)**: với mỗi chế phẩm (và nhóm máu), dự báo **số đơn vị sẽ dùng mỗi ngày trong H ngày tới** (H = 1…7), kèm **khoảng dự báo** (ví dụ phân vị 10%–90%).

- **Đầu vào**: lịch sử dùng máu + feature lịch + feature bệnh viện (nếu có)
- **Đầu ra**: điểm dự báo + khoảng dự báo
- **Cấp độ tổng hợp**: bắt đầu từ *tổng theo chế phẩm* (dễ nhất), sau đó mới tách theo nhóm máu (có thể dùng *hierarchical forecasting* để tổng các nhóm khớp với tổng)
- **Phạm vi khả thi trong 1 tháng**: **hồng cầu + tiểu cầu**, tổng theo ngày, có thể thêm 4 nhóm ABO chính

---

## 3. Dữ liệu — cần gì, hỏi ai

### 3.1 Dữ liệu tối thiểu (bắt buộc)
Một bảng giao dịch xuất máu, mỗi dòng = 1 đơn vị máu được xuất:

| Cột | Ví dụ | Ghi chú |
|---|---|---|
| `issue_datetime` | 2024-03-15 09:12 | Ngày giờ xuất kho |
| `product_type` | RBC / PLT / FFP / CRYO | Loại chế phẩm |
| `abo_rh` | O+ | Nhóm máu |
| `volume_ml` / `units` | 250 ml / 1 | Đơn vị đo phải thống nhất |
| `department` | Ngoại tổng quát | Khoa yêu cầu (rất có ích) |
| `status` | Truyền / trả lại / hủy | Để tách dùng thật vs trả về |

**Độ dài**: tối thiểu **2 năm**, lý tưởng **3–5 năm** theo ngày (để học được mùa vụ năm, Tết, mùa sốt xuất huyết). Paper Canada cho thấy có 8 năm dữ liệu thì ngay cả ARIMA cũng gần bằng model phức tạp.

### 3.2 Dữ liệu bổ sung (nếu xin được — càng nhiều càng tốt)
- **Tồn kho hằng ngày** + số đơn vị **hủy do hết hạn** + ngày hết hạn từng đơn vị → để mô phỏng tồn kho và tính metric nghiệp vụ
- **Phiếu dự trù máu** (request) — gần với "nhu cầu thật" hơn
- **Lịch phẫu thuật** (số ca mổ đã lên lịch theo ngày, theo loại mổ)
- **Số bệnh nhân nội trú / ICU / cấp cứu** theo ngày
- **Số xét nghiệm Hb / tiểu cầu thấp** theo ngày
- Số đơn vị máu **nhận về** từ trung tâm truyền máu

### 3.3 Dữ liệu ngoài (tự thu thập, để vào `data/external/`)
- Lịch ngày lễ Việt Nam, Tết âm lịch (thư viện `holidays` của Python có Việt Nam)
- Số ca sốt xuất huyết theo tuần (báo cáo của Sở Y tế / Bộ Y tế, Viện Pasteur TP.HCM)
- (Tùy) thời tiết

### 3.4 Pháp lý & đạo đức — PHẢI hỏi thầy sớm
- Dữ liệu y tế: cần **phê duyệt của bệnh viện / hội đồng đạo đức**, thỏa thuận sử dụng dữ liệu
- Chỉ nhận dữ liệu **đã ẩn danh** (không mã bệnh nhân, không họ tên). Với bài toán này, **dữ liệu tổng hợp theo ngày là đủ** — dễ xin hơn nhiều
- Không commit dữ liệu lên GitHub (đã cấu hình `.gitignore`)

### 3.5 Phương án dự phòng nếu chưa có dữ liệu bệnh viện
Dữ liệu là **đường găng (critical path)** của cả đề tài. Nếu đến ~09/12 vẫn chưa có:

| Phương án | Ưu | Nhược |
|---|---|---|
| **A. Dữ liệu tổng hợp giả lập (synthetic)** dựa trên thống kê từ paper (mức TB, mùa vụ theo thứ, Tết, sốt xuất huyết) | Làm được ngay, xây trọn pipeline MLOps | Kết quả model không có ý nghĩa thực tế |
| **B. MIMIC-IV** (PhysioNet) — CSDL ICU công khai có ghi nhận truyền máu → tổng hợp thành chuỗi nhu cầu theo ngày | Dữ liệu thật, có trích dẫn | Phải hoàn thành khóa CITI + xin cấp quyền (có thể mất 1–2 tuần); thời gian bị dịch chuyển ngày (date-shifted); chỉ ICU |
| **C. Dữ liệu công bố kèm paper** (một số paper có số liệu theo tháng/tuần trong phụ lục) | Thật | Thường quá ngắn / theo tháng |

**Khuyến nghị:** làm song song — xây pipeline trên **dữ liệu synthetic có cùng schema** với dữ liệu bệnh viện dự kiến, khi có dữ liệu thật chỉ cần đổi nguồn. Đây cũng chính là điểm mạnh của MLOps để trình bày.

### 3.6 Kết quả tìm dataset công khai trên mạng (29/11/2026)

**Kết luận:** không tìm thấy bộ dữ liệu **thật** nào về **nhu cầu / sử dụng máu theo ngày của bệnh viện** được công khai để tải về. Các nghiên cứu dùng dữ liệu thật (Stanford, Canada, Aachen) đều không công bố dữ liệu vì có thông tin bệnh nhân. Những gì dùng được:

| Nguồn | Nội dung | Thật / giả | Tải được? | Dùng vào việc gì |
|---|---|---|---|---|
| **Bộ Y tế Malaysia** — [data.moh.gov.my](https://data.moh.gov.my/data-catalogue/blood_donations), [GitHub MoH-Malaysia/data-darah-public](https://github.com/MoH-Malaysia/data-darah-public) | Số lượt **hiến máu** theo ngày, theo nhóm máu A/B/AB/O; có bản theo bang và theo cơ sở. Cập nhật hằng ngày | Thật | Có: [CSV](https://storage.data.gov.my/healthcare/blood_donations.csv), [Parquet](https://storage.data.gov.my/healthcare/blood_donations.parquet); giấy phép CC BY 4.0 | Chuỗi thời gian thật, dài, theo ngày để xây và thử pipeline. **Nhưng là nguồn cung (hiến), không phải nhu cầu (dùng)** |
| **MIMIC-IV** (PhysioNet) | Từng lần truyền hồng cầu, tiểu cầu, huyết tương của bệnh nhân ICU (bảng `inputevents`) → tổng hợp được thành nhu cầu theo ngày | Thật | Phải xin quyền: học khóa CITI + đăng ký, mất khoảng 1–2 tuần | Gần với nhu cầu thật nhất. Hạn chế: chỉ ICU, ngày tháng bị dịch đi để ẩn danh |
| Kaggle [Blood Demand Dataset](https://www.kaggle.com/datasets/rishi2003das/blood-demand-dataset) | Dữ liệu nhu cầu máu theo thời gian (chưa xem được chi tiết cột) | Giả lập | Có, cần tài khoản Kaggle | Tham khảo / thử nhanh |
| GitHub [BloodBank-AI](https://github.com/JeeniaBasu/BloodBank-AI) | README mô tả CSV theo ngày, 5 ngân hàng máu ở Ấn Độ, 2024–2026, có tồn kho, nhu cầu, số xuất, số hết hạn | Không rõ nguồn gốc, tác giả ghi rõ "không phải dữ liệu thật đã kiểm chứng" | Có thể chưa có file CSV trong repo | Tham khảo cấu trúc cột |
| Dữ liệu trong các paper (Stanford, McMaster/Canada, Aachen, Ghana) | Nhu cầu máu thật theo ngày | Thật | Không công khai; chỉ cấp cho nhà nghiên cứu qua hội đồng đạo đức | Không dùng được trong 1 tháng |

**Đề xuất cách dùng:**
1. **Ngay bây giờ:** dùng **dữ liệu Malaysia** (thật, tải được ngay) để xây và chạy thử toàn bộ pipeline MLOps, song song với **dữ liệu giả lập** có đúng cấu trúc dữ liệu bệnh viện dự kiến (theo chế phẩm, nhóm máu).
2. **Đăng ký MIMIC-IV ngay tuần này** để có dữ liệu truyền máu thật làm phương án dự phòng nếu bệnh viện không kịp cấp dữ liệu.
3. Khi có dữ liệu bệnh viện thật thì chỉ thay nguồn dữ liệu, pipeline giữ nguyên.

#### Tìm thêm dữ liệu máu cấp phát (blood issues), 29/11/2026

Số đơn vị máu **cấp phát** cho bệnh viện gần với nhu cầu hơn số lượt hiến, nên tìm riêng loại này:

| Nguồn | Nội dung | Tải được? | Đánh giá |
|---|---|---|---|
| GitHub [Blood-Transfusion-Analysis](https://github.com/Radhika-BhaleDA/Blood-Transfusion-Analysis) (file `MP_BOTS_Data_14072026.xlsx`) | Theo README: dữ liệu yêu cầu và cấp phát máu **thật** của nhiều bệnh viện ở bang Madhya Pradesh (Ấn Độ), 12/2025–7/2026; có nhóm máu, chế phẩm được cấp, bệnh viện, thời gian từ lúc yêu cầu đến lúc cấp | Có, file Excel trong repo | **Gần bài toán nhất trong các nguồn công khai.** Nhưng chỉ khoảng 8 tháng, là dự án của sinh viên, không ghi nguồn gốc, không có giấy phép. Chưa mở file để kiểm tra |
| Zenodo [Blood Procurement with Prescriptive Analytics and Deep Learning](https://zenodo.org/records/14651033) | File `data+code.zip` (83 KB) kèm một bài nghiên cứu về đặt mua máu; trang không mô tả dữ liệu | Có, CC BY 4.0 | Chưa rõ là dữ liệu thật hay giả lập, cần mở file để biết |
| Zenodo [Southampton Blood Storage](https://zenodo.org/records/12549281) | Vận chuyển máu giữa kho Southampton và các bệnh viện ở Anh, có 1 tuần hành trình xe | Có, CC BY 4.0 | Dữ liệu thật nhưng về vận chuyển, không dùng để dự báo được |
| Cơ quan Máu quốc gia Úc (NBA) — [báo cáo chế phẩm máu hằng năm](https://www.blood.gov.au/report-fresh-blood-products) | Số hồng cầu, tiểu cầu cấp phát toàn quốc từ 2015–16 đến 2024–25 | PDF/DOCX; số liệu chi tiết hơn phải gửi đơn qua email `Data@blood.gov.au` | Chỉ theo năm, quá thô |
| Paper NHS Anh ([PMC7079144](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7079144/)) | Hồng cầu cấp phát theo ngày toàn nước Anh 2005–2011 | Không công khai | Không dùng được |
| Hồng Kông, Viện Huyết học – Truyền máu Trung ương (Việt Nam) | Chỉ có số liệu rời rạc trên báo và trả lời chất vấn (theo năm, theo đợt Tết) | Không có bảng dữ liệu | Dùng để trích dẫn bối cảnh trong báo cáo |

**Kết luận:** vẫn không có bộ dữ liệu cấp phát máu thật, đủ dài, theo ngày và có giấy phép rõ ràng. Hai file đáng mở ra kiểm tra là file Excel Madhya Pradesh và file zip trên Zenodo.

#### Kết quả mở 2 file (29/11/2026)

**1. File Excel Madhya Pradesh — ⛔ không dùng**
- 2 sheet: `BOTS Master Data` (3.792 dòng, mỗi dòng là một túi máu được cấp) và `BOTS Details Data` (9.625 dòng, mỗi túi lặp lại theo các bước truyền máu).
- 3 trung tâm máu, nhưng gần hết dữ liệu là của Ujjain (3.648/3.792 túi). Từ 09/12/2025 đến 14/07/2026: **211 ngày**, trung bình khoảng 17 túi/ngày. Gần như chỉ có hồng cầu (PRBC chiếm khoảng 98%), rất ít tiểu cầu và huyết tương.
- Gộp thành số túi cấp phát theo ngày được, và trông là dữ liệu thật (giờ giấc lẻ, có sai lệch nhóm máu, có dữ liệu thiếu).
- **Lý do không dùng:** file chứa **họ tên, mã bệnh nhân, tuổi, giới tính** của bệnh nhân thật, bị đưa công khai lên GitHub mà không có giấy phép hay xác nhận được phép. Dùng trong khóa luận là vi phạm đạo đức nghiên cứu và quyền riêng tư. Ngoài ra chỉ có 7 tháng, quá ngắn để học mùa vụ theo năm.

**2. File zip Zenodo — ✅ dùng được, nhưng chưa rõ ý nghĩa cột**
- Gồm các file CSV dữ liệu và code Python (CART, Random Forest, kNN, DNN) của bài nghiên cứu.
- File chính `All16-19_feature+demand.csv`: **1.460 dòng, 01/01/2016 → 31/12/2019, thiếu đúng ngày 01/03/2019**. File không có cột ngày. *Sửa ngày 29/11/2026:* ban đầu tưởng dữ liệu bắt đầu từ 02/01/2016 và không thiếu ngày nào. Khi dựng pipeline, bước kiểm tra tự động phát hiện cột thứ trong tuần bị đặt tên lệch một ngày, chi tiết ở [tài liệu 07, mục 5](07-pipeline-v1.md).
- 28 cột: thứ trong tuần, tháng, năm (dạng 0/1), nhiệt độ cao nhất / thấp nhất, có mưa hay không, và **2 cột nhu cầu `D1` (trung bình 0,9/ngày, tối đa 12) và `D2` (trung bình 69/ngày, tối đa 207)**.
- Không có thông tin bệnh nhân, giấy phép CC BY 4.0.
- **`D1`, `D2` là gì (đã xác định, 29/11/2026):**
  - Theo tóm tắt bài báo (tác giả Liang, Xia, Wang, Luo, Chen; Yusen Xia ở Georgia State University): nghiên cứu về **đặt mua tiểu cầu** cho bệnh viện, nhu cầu chia **2 loại: cấp cứu (ưu tiên) và thường**.
  - Kiểm chứng bằng code đi kèm: hàm chi phí luôn đáp ứng `D1` trước; thiếu `D1` bị phạt **1000**/đơn vị, thiếu `D2` bị phạt **500**/đơn vị, đặt dư bị phạt **200**/đơn vị.
  - → **`D1` = nhu cầu tiểu cầu cấp cứu** (ít, trung bình ~0,9/ngày), **`D2` = nhu cầu tiểu cầu thường** (~69/ngày).
- **Vẫn chưa biết:** bệnh viện nào. Code có chú thích tiếng Trung và nhiệt độ −1 đến 37°C, nên nhiều khả năng là một bệnh viện ở Trung Quốc, nhưng chưa xác nhận. Chưa tìm được bản đầy đủ của bài báo (chỉ có tóm tắt), cũng chưa biết bài đăng ở tạp chí nào.
- **Ý nghĩa:** đây là **dữ liệu nhu cầu tiểu cầu thật theo ngày, 4 năm, tách cấp cứu / thường, có thời tiết và lịch, tải được, có giấy phép**. Rất sát bài toán (tiểu cầu là chế phẩm khó dự báo nhất), lại có sẵn cách tính chi phí thiếu / dư để mô phỏng tồn kho. Dùng được làm **dữ liệu chính trong lúc chờ dữ liệu bệnh viện**; báo cáo phải ghi rõ chưa biết tên bệnh viện.

#### Xem thử dữ liệu Malaysia (tải ngày 29/11/2026)

File đã tải về `data/external/malaysia/` (không commit). Script: [`notebooks/01_eda_malaysia_donations.py`](../../notebooks/01_eda_malaysia_donations.py).

| File | Cột | Phạm vi |
|---|---|---|
| `blood_donations.csv` (0,7 MB) | `date`, `blood_type` (`all`, `a`, `b`, `ab`, `o`), `donations` | Toàn quốc, **01/01/2006 → 28/11/2026**, 7.637 ngày liên tục, không thiếu ngày nào |
| `blood_donations_state.csv` (12,7 MB) | thêm cột `state` | 13 bang/lãnh thổ, cùng khoảng thời gian |

![Tổng quan dữ liệu hiến máu Malaysia](../figures/malaysia_donations_overview.png)

Nhận xét:
- **Đủ dài để học mùa vụ:** gần 21 năm theo ngày, trung bình khoảng 1.300 lượt/ngày, tăng dần từ khoảng 600 (2006) lên khoảng 1.650 (2026).
- **Mùa vụ trong tuần rất rõ:** Chủ nhật cao nhất (~2.100), thứ Hai và thứ Sáu thấp nhất (~870–900). Đây chính là loại pattern mà feature "thứ trong tuần" cần bắt được.
- **Ngày lễ gần như bằng 0:** 6 ngày có 0 lượt hiến đều rơi vào Tết Nguyên Đán, ngày bầu cử hoặc lễ Hari Raya (lễ lớn của người Hồi giáo, ngày đổi theo âm lịch mỗi năm). Giống Tết ở Việt Nam, nên đây là dữ liệu tốt để thử feature ngày lễ.
- **Có cú sốc bên ngoài:** COVID-19 (3–5/2020) làm số lượt giảm mạnh → dùng được để thử phát hiện drift.
- Tỷ lệ nhóm máu: O 42%, B 27%, A 25%, AB 6%. Tổng các nhóm khớp cột `all` (lệch tối đa 9 lượt).
- **Hạn chế:** đây là **nguồn cung** (lượt hiến), không phải nhu cầu sử dụng; không có Rh, không tách theo chế phẩm (hồng cầu, tiểu cầu...).

---

## 4. Phương pháp đề xuất

### 4.1 Chia dữ liệu & đánh giá — làm đúng từ đầu
- **Chia theo thời gian**: ví dụ train đến 30/06/2024, validation 07–12/2024, test 2025 (tùy độ dài dữ liệu)
- **Rolling-origin backtest** (cross-validation chuỗi thời gian): lặp lại "train đến ngày T → dự báo T+1…T+H → dịch T lên" nhiều lần → kết quả ổn định hơn 1 lần chia
- Tham số scale / điền thiếu **chỉ tính trên train**; feature lag/rolling luôn `shift` để không dùng dữ liệu tương lai

### 4.2 Lộ trình model — từ đơn giản đến phức tạp
| Bậc | Model | Thư viện | Vai trò |
|---|---|---|---|
| 0 | Naive (= hôm qua), Seasonal naive (= cùng thứ tuần trước), Moving average 7/28 ngày | tự code / `statsforecast` | **Baseline bắt buộc** |
| 1 | ETS (Holt-Winters), SARIMA/SARIMAX, Prophet | `statsforecast`, `prophet` | Thống kê cổ điển — paper Taiwan cho thấy thường rất mạnh |
| 2 | **LightGBM / XGBoost** với feature lag, rolling, lịch, ngoại sinh | `mlforecast`, `lightgbm` | **Ứng viên chính** — thường tốt nhất với dữ liệu bảng, có SHAP, nhanh |
| 3 | LSTM, N-BEATS/N-HiTS, TFT, TSMixer | `neuralforecast`, `darts` | Deep learning — chỉ làm nếu còn thời gian; cần nhiều dữ liệu |
| 4 (tùy) | Foundation model zero-shot: Chronos, TimesFM | `chronos-forecasting`, `timesfm` | Điểm mới lạ: dự báo không cần train, so sánh với model tự train |

> Mục tiêu khóa luận **không phải** tìm model mới nhất, mà là **so sánh công bằng + hệ thống MLOps chạy được**.

### 4.3 Metric
- **Độ chính xác**: MAE, RMSE, **MASE** (so với seasonal naive — dễ diễn giải: <1 là tốt hơn baseline), sMAPE (cẩn thận MAPE khi có ngày = 0)
- **Khoảng dự báo**: pinball (quantile) loss, coverage (khoảng 80% có chứa thực tế ~80% số ngày không)
- **Nghiệp vụ** (điểm cộng lớn): mô phỏng chính sách đặt hàng "đặt = dự báo phân vị q − tồn kho" trên dữ liệu test → **số ngày thiếu**, **số đơn vị hủy do hết hạn**, so với cách làm hiện tại / baseline (paper Stanford làm đúng kiểu này)
- **Slice**: theo chế phẩm, nhóm máu, ngày thường vs lễ Tết, mùa sốt xuất huyết vs không

### 4.4 Giải thích
SHAP cho LightGBM → feature nào quan trọng (ví dụ: số ca mổ lên lịch, thứ trong tuần). Dùng để thuyết phục bác sĩ / ngân hàng máu và phát hiện leakage.

---

## 5. Kiến trúc MLOps đề xuất (vừa sức 1 tháng)

```
                 ┌──────────── Git (code) + DVC (data) + GitHub Actions (CI: lint, test) ─────────────┐
                 │                                                                                    │
 data/raw ──► [1. Ingest + Validate] ──► [2. Aggregate daily + Features] ──► data/processed (Parquet)
                 (Pandera: schema,           (cùng 1 module dùng cho                │
                  thiếu, ngoại lai)            train và predict)                     │
                                                       ┌─────────────────────────────┴───────────┐
                                                       ▼                                         ▼
                                        [3. Train + Backtest]                       [4. Batch predict mỗi đêm]
                                         log → MLflow Tracking                       load model @Production
                                         best → MLflow Registry ─────────────────►   ghi bảng forecasts (SQLite/Postgres)
                                                       ▲                                         │
                                                       │                                         ▼
                                        [6. Retrain trigger] ◄── [5. Monitor] ◄──── FastAPI ──► Streamlit dashboard
                                         (định kỳ / drift /       MAE thực tế hôm qua,
                                          MAE vượt ngưỡng)        drift (Evidently), pipeline health

 Orchestration: Prefect (flow ingest→features→predict→monitor hằng ngày; flow train hằng tuần/khi trigger)
 Đóng gói: Docker Compose (mlflow, api, dashboard, prefect)
```

Điểm "đáng giá" để nhấn mạnh với thầy:
- **Natural label mỗi ngày** → có thể giám sát **hiệu suất thật** (không chỉ drift) — điều mà luận văn churn phải chờ 3–6 tháng
- **Shadow deployment**: model mới chạy song song model cũ, so MAE trên dữ liệu thật trước khi chuyển
- **Fallback**: pipeline lỗi / dữ liệu thiếu → tự động dùng seasonal naive và cảnh báo (smooth failing)
- **Thí nghiệm "model cũ nhanh cỡ nào"** để chọn tần suất retrain có căn cứ (sách Ch.9)

---

## 6. Nguồn tham khảo

### 6.1 Paper về dự báo nhu cầu máu (đã kiểm tra tồn tại)
| Paper | Vì sao nên đọc |
|---|---|
| Guan L. et al. (2017). *Big data modeling to predict platelet usage and minimize wastage in a tertiary care system.* **PNAS** 114(43). [PMC5664553](https://pmc.ncbi.nlm.nih.gov/articles/PMC5664553) | Stanford, dữ liệu bệnh viện thật, dùng feature từ EHR (xét nghiệm, census theo khoa), dự báo trước 3 ngày, **đánh giá bằng mô phỏng tồn kho** (giảm ~950 đơn vị hủy/năm). **Paper mẫu nhất cho đề tài.** |
| Motamedi M. et al. (2024). *Demand forecasting for platelet usage: From univariate time series to multivariable models.* **PLOS ONE** 19(4). [PMC11037532](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11037532/) · [arXiv 2101.02305](https://arxiv.org/abs/2101.02305) | So sánh ARIMA, Prophet, Lasso, Random Forest, LSTM bằng rolling window trên 4 bệnh viện Canada 2010–2018. Có phần tổng quan tài liệu tốt. |
| Twumasi C., Twumasi J. (2022). *Machine learning algorithms for forecasting and backcasting blood demand data with missing values and outliers: A study of Tema General Hospital of Ghana.* **Int. J. of Forecasting** 38(3). [PDF mở](https://orca.cardiff.ac.uk/146317/8/1-s2.0-S0169207021001710-main.pdf) | Bệnh viện ở nước đang phát triển, **dữ liệu thiếu và ngoại lai** (rất giống tình huống thực tế VN), rolling-origin |
| Shih H., Rajendran S. (2019). *Comparison of Time Series Methods and Machine Learning Algorithms for Forecasting Taiwan Blood Services Foundation's Blood Supply.* **J. Healthcare Engineering**. [PMC6766103](https://pmc.ncbi.nlm.nih.gov/articles/PMC6766103) | Châu Á; kết quả: **ETS mùa vụ và ARIMA thắng ANN** → lý do bắt buộc có baseline thống kê |
| Fanoodi B., Malmir B., Jahantigh F.F. (2019). *Reducing demand uncertainty in the platelet supply chain through artificial neural networks and ARIMA models.* **Computers in Biology and Medicine** 113 | ANN vs ARIMA cho 8 loại tiểu cầu theo ngày |
| *Prediction paradigm involving time series applied to total blood issues data from England* — [PMC7079144](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7079144/) | Dữ liệu cấp quốc gia (NHS Anh) |
| Scoping review: *Machine learning in transfusion medicine* — [UCL PDF](https://discovery.ucl.ac.uk/10182002/1/Machine%20learning%20in%20transfusion%20medicine%20%20A%20scoping%20review.pdf) | Tổng quan để viết phần nghiên cứu liên quan |

> Gợi ý tìm thêm: Google Scholar với từ khóa `blood demand forecasting`, `platelet demand forecasting`, `blood inventory management machine learning`, `transfusion demand prediction`; xem mục "Cited by" của paper Guan 2017.

### 6.2 Sách / khóa học
- **Chip Huyen — Designing Machine Learning Systems** (đã có, xem [tóm tắt](01-tom-tat-sach-DMLS-MLOps.md))
- **Hyndman & Athanasopoulos — *Forecasting: Principles and Practice*** (miễn phí: otexts.com/fpp3, bản Python: otexts.com/fpppy) — **đọc chương 1, 2, 3, 5, 9 (ARIMA)** là đủ nền tảng dự báo. Cực kỳ phù hợp cho người mới.
- **Made With ML** (madewithml.com) — khóa MLOps miễn phí, thực hành
- **DataTalksClub MLOps Zoomcamp** (GitHub) — MLflow, Prefect, Evidently: đúng bộ công cụ đề xuất
- Google Cloud — *MLOps: Continuous delivery and automation pipelines in machine learning* (định nghĩa MLOps level 0/1/2 — nên trích dẫn)

### 6.3 Tài liệu thư viện
- Nixtla: `statsforecast`, `mlforecast`, `neuralforecast` (cùng một API, có sẵn backtest `cross_validation`)
- MLflow docs (Tracking + Model Registry), Prefect docs, Evidently docs, FastAPI docs

---

## 7. Kế hoạch 4 tuần (dự kiến nộp ~28/12/2026)

| Tuần | Thời gian | Việc chính | Đầu ra | Họp |
|---|---|---|---|---|
| 1 | 29/11 – 05/12 | Chốt đề tài + phạm vi với thầy; **xin dữ liệu**; đọc FPP3 ch.1–3; dựng repo, môi trường, MLflow; sinh dữ liệu synthetic cùng schema | Đề cương, repo chạy được, dữ liệu synthetic | T4 02/12: báo cáo quy trình MLOps (file meeting) · T7 05/12 |
| 2 | 06/12 – 12/12 | EDA dữ liệu thật (hoặc synthetic/MIMIC); pipeline ingest → validate → feature; baseline + SARIMA + LightGBM với backtest | Bảng kết quả v1 trên MLflow | T4 09/12 · T7 12/12 |
| 3 | 13/12 – 19/12 | Batch predict + FastAPI + dashboard; monitoring (Evidently); Prefect lịch chạy; retrain trigger; Docker Compose; (tùy) LSTM/Chronos | Hệ thống demo end-to-end | T4 16/12 · T7 19/12 |
| 4 | 20/12 – 28/12 | Mô phỏng tồn kho, SHAP, slice; **viết báo cáo**; slide; quay video demo phòng sự cố | Báo cáo hoàn chỉnh + slide | T4 23/12 · T7 26/12 |

> ⚠️ Rủi ro lớn nhất: **không có dữ liệu đúng hạn** và **viết báo cáo dồn cuối**. Nên viết song song: tuần 1 viết Ch.1–2, tuần 2 viết Ch.3, tuần 3 viết Ch.4–5.

### Phân công gợi ý cho 2 người
- **Người A — Data & Model**: EDA, feature, backtest, các model, SHAP, mô phỏng tồn kho
- **Người B — MLOps & Hệ thống**: repo, MLflow, Prefect, FastAPI, dashboard, monitoring, Docker, CI
- Cả hai: viết báo cáo (mỗi người viết phần mình làm), họp nội bộ trước mỗi buổi với thầy
