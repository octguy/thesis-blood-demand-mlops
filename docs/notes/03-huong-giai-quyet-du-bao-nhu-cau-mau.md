# Hướng giải quyết: Dự báo nhu cầu máu cho bệnh viện

> Khung nghiệp vụ bài toán dự báo nhu cầu máu, dữ liệu cần thu thập, tổng quan dữ liệu hiến máu Malaysia và tài liệu học nền tảng.
> Phân tích Zenodo hiện hành, kiến trúc ML + MLOps và kết quả chạy thử xem tại [tài liệu 07](07-kien-thuc-he-thong-va-mlops.md), [13](13-tong-quan-dataset-zenodo-va-bai-bao.md), [14](14-phan-tich-dataset-cong-khai.md), [16](16-he-thong-v4-devops.md) và [báo cáo tổng hợp chạy thử Zenodo](../meetings/2026-12-06-tong-hop-poc-zenodo.md).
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

### 1.4 Bẫy quan trọng: "đã dùng" ≠ "nhu cầu" và vì sao không lấy phiếu dự trù làm target
- Dữ liệu sổ kho chỉ ghi số đơn vị *đã xuất/truyền*. Ngày thiếu máu, bác sĩ phải hạn chế truyền → số liệu thấp hơn nhu cầu thật (**censored demand**), kèm nguy cơ **feedback loop** (sách Ch.8). Cần nêu rõ đây là hạn chế của dữ liệu.
- Tuy nhiên **không lấy phiếu dự trù làm target**: các nghiên cứu thực tế (Sun 2021: 77% máu dự trù mổ không được dùng; Farrington 2024: 8% tiểu cầu xuất ra không truyền — xem [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md)) cho thấy lượng dự trù cao hơn nhiều lượng dùng thật. Target chuẩn là **lượng xuất trừ lượng trả** (giữ riêng cả hai cột trong [tài liệu 11](11-hop-dong-du-lieu-benh-vien.md)); phiếu dự trù gửi trước chỉ nên dùng làm **feature**.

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

### 3.5 Dữ liệu công khai hiện đang dùng

Khảo sát đầy đủ 7 nguồn công khai xem tại [báo cáo tổng hợp chạy thử Zenodo](../meetings/2026-12-06-tong-hop-poc-zenodo.md) và [tài liệu 14](14-phan-tich-dataset-cong-khai.md). Hai nguồn thật có giấy phép mở (`CC BY 4.0`) mà repo đang đọc:
- **Zenodo 14651033** (dữ liệu chạy thử chính): nhu cầu tiểu cầu theo ngày của một bệnh viện ở Nam Ninh, 2016–2019 (`1.460` ngày). Chi tiết ở [tài liệu 13](13-tong-quan-dataset-zenodo-va-bai-bao.md) và [14](14-phan-tich-dataset-cong-khai.md).
- **Bộ Y tế Malaysia** (`data.moh.gov.my`, chỉ dùng kiểm tra độ tổng quát vì là nguồn cung — số lượt hiến máu, không phải nhu cầu):

File lưu cục bộ tại `data/external/malaysia/` (không commit). Script: [`notebooks/01_eda_malaysia_donations.py`](../../notebooks/01_eda_malaysia_donations.py).

| File | Cột | Phạm vi |
|---|---|---|
| `blood_donations.csv` (0,7 MB) | `date`, `blood_type` (`all`, `a`, `b`, `ab`, `o`), `donations` | Toàn quốc, **01/01/2006 → 28/11/2026**, 7.637 ngày liên tục, không thiếu ngày nào |
| `blood_donations_state.csv` (12,7 MB) | thêm cột `state` | 13 bang/lãnh thổ, cùng khoảng thời gian |

![Tổng quan dữ liệu hiến máu Malaysia](../figures/malaysia_donations_overview.png)

Nhận xét:
- **Đủ dài để học mùa vụ:** gần 21 năm theo ngày, trung bình khoảng 1.300 lượt/ngày, tăng dần từ khoảng 600 (2006) lên khoảng 1.650 (2026).
- **Mùa vụ trong tuần rất rõ:** Chủ nhật cao nhất (~2.100), thứ Hai và thứ Sáu thấp nhất (~870–900).
- **Ngày lễ gần như bằng 0:** 6 ngày có 0 lượt hiến đều rơi vào Tết Nguyên Đán, ngày bầu cử hoặc lễ Hari Raya (đổi theo âm lịch mỗi năm).
- **Có cú sốc bên ngoài:** COVID-19 (3–5/2020) làm số lượt giảm mạnh → ví dụ thực tế để kiểm tra drift.
- Tỷ lệ nhóm máu: O 42%, B 27%, A 25%, AB 6%. Tổng các nhóm khớp cột `all` (lệch tối đa 9 lượt).
- **Hạn chế:** đây là **nguồn cung** (lượt hiến), không phải nhu cầu sử dụng; không có Rh, không tách theo chế phẩm.

---

## 4. Phương pháp và kiến trúc hiện hành

Pipeline, tập model (`naive`, `seasonal_naive`, `moving_average_7`, `ets`, `HistGradientBoostingRegressor` phân vị 0,1/0,5/0,9), backtest cuốn chiếu, vòng lặp vận hành mỗi đêm (SQLite, MLflow, hiệu chỉnh khoảng 56 ngày, PSI 56 ngày, cổng chất lượng, shadow) và hạ tầng Docker/Prefect/FastAPI/Streamlit/Prometheus/Grafana đã được hiện thực hóa và ghi chi tiết tại:
- [07 — Kiến thức cốt lõi ML & MLOps](07-kien-thuc-he-thong-va-mlops.md)
- [16 — Hệ thống v4 (DevOps & CI/CD)](16-he-thong-v4-devops.md)
- [Báo cáo tổng hợp chạy thử Zenodo](../meetings/2026-12-06-tong-hop-poc-zenodo.md)

---

## 5. Nguồn tham khảo

### 5.1 Bài báo về dự báo nhu cầu và tồn kho máu
Danh sách đầy đủ và phân tích phê bình từng bài báo (Liang 2026, Guan 2017 / Stanford, Motamedi 2024 / Hamilton, Twumasi 2022 / Ghana, Shih & Rajendran 2019 / Đài Loan, NHS Anh, Sun 2021, Farrington 2024, Abolghasemi…) được tổng hợp tập trung tại:
- [13 — Tổng quan dataset Zenodo và 10 bài báo liên quan](13-tong-quan-dataset-zenodo-va-bai-bao.md)
- [15 — Các bài báo tiền thân và nghiên cứu dự báo / tồn kho máu khác](15-bai-bao-tien-than-va-lien-quan.md)

### 5.2 Sách / khóa học
- **Chip Huyen — Designing Machine Learning Systems** (đã có, xem [tóm tắt](01-tom-tat-sach-DMLS-MLOps.md))
- **Hyndman & Athanasopoulos — *Forecasting: Principles and Practice*** (miễn phí: otexts.com/fpp3, bản Python: otexts.com/fpppy)
- **Made With ML** (madewithml.com)
- **DataTalksClub MLOps Zoomcamp** (GitHub)
- Google Cloud — *MLOps: Continuous delivery and automation pipelines in machine learning* (định nghĩa MLOps level 0/1/2)
