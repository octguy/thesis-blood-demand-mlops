# Các bài báo tiền thân của dataset Zenodo và các bài dự báo máu khác

> Tiếp nối [tài liệu 13](13-tong-quan-dataset-zenodo-va-bai-bao.md) (đã tóm tắt 9 bài) và [tài liệu 14](14-phan-tich-dataset-cong-khai.md) (dataset) (03/12/2026).
> Hai nhóm bài: (1) **bài tiền thân** của bài Liang 2026, tức là những bài nó trích dẫn và code của nó dựa vào; (2) **các bài về dự báo nhu cầu và tồn kho máu** chưa có trong tài liệu 13.
> Quy ước như tài liệu 13: số không ghi chú là số bài báo công bố; *(tự tính)* là do mình tính; **Nhận xét:** là đánh giá của mình. Mỗi bài ghi rõ đọc được **toàn văn** hay **chỉ tóm tắt**.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–14 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Nghiệp vụ máu và y tế
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| HGH / JH | Hamilton General Hospital / Juravinski Hospital | Hai bệnh viện ở Hamilton (Canada) trong bài B8; HGH nhỏ hơn, dùng khoảng 5 đơn vị tiểu cầu/ngày, JH khoảng 11 |
| Substitution | | Dùng thay: khi thiếu loại này thì lấy loại khác phù hợp, ví dụ dùng tiểu cầu "trẻ" cho yêu cầu không đòi hỏi tuổi túi máu |
| TRUST | Transfusion Research Utilization, Surveillance, and Tracking | Cơ sở dữ liệu truyền máu của McMaster (Canada), ghi từng túi máu từ lúc hiến đến lúc dùng, nối được với hồ sơ bệnh nhân |
| YUPR | Youngest Unit for Predicted Returns | Chính sách xuất kho: nếu model đoán yêu cầu sẽ trả túi về thì xuất túi trẻ nhất, ngược lại xuất túi già nhất |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| (r, Q) / EIL | Expected-inventory-level | (r, Q): khi tồn kho xuống dưới r thì đặt thêm Q đơn vị; EIL là một cách tính gần đúng cổ điển để chọn r và Q |
| Argmin | | "Giá trị làm cho biểu thức nhỏ nhất", ví dụ số lượng đặt làm chi phí trung bình nhỏ nhất |
| Asymptotically optimal | | Tối ưu tiệm cận: khi dữ liệu càng nhiều thì quyết định càng gần quyết định tốt nhất có thể |
| AUTO-N / AUTO-12 / AVG | | Hai cách gộp nhiều model ở bài Phần Lan: AUTO-N mỗi tuần chọn model có sai số thấp nhất trong N tuần trước (AUTO-12: 12 tuần); AVG lấy trung bình dự báo của mọi model |
| Base-stock | | Cách đặt hàng "bù lên đủ một mức": mỗi ngày đặt thêm sao cho hàng có sẵn cộng hàng đặt bằng mức đã định; bài B8 cho mức này thay đổi theo feature |
| Cluster | | Ở bài Oroojlooyjadid: nhóm các quan sát có cùng giá trị feature, ví dụ cùng thứ và cùng ngành hàng |
| Coefficient of prescriptiveness (P) | | Giống R² nhưng cho quyết định: P = 1 là tốt như biết trước tương lai, P = 0 là không hơn gì việc bỏ qua feature |
| Contextual optimization | | Tối ưu quyết định có dùng thông tin bối cảnh (feature) đi kèm, tên chung cho nhóm phương pháp như Bertsimas & Kallus |
| Delphi / Phân tích nhân tố | | Delphi: hỏi ý kiến nhiều chuyên gia qua nhiều vòng để đi tới đồng thuận; phân tích nhân tố gom nhiều câu hỏi có liên quan thành vài nhóm yếu tố chung |
| Early stopping | | Dừng sớm khi lỗi trên tập validation không giảm nữa sau một số bước (patience) để tránh overfit |
| GBRT / HMM | Gradient boosted regression trees / Hidden Markov model | GBRT: cây tăng cường theo độ dốc (tương tự XGBoost/LightGBM); HMM: mô hình chuỗi trạng thái ẩn theo thời gian |
| GPR | Gaussian process regression | Hồi quy quá trình Gauss: mô hình phi tham số vừa dự báo trung bình vừa xuất độ bất định tự nhiên |
| Phillips–Perron | | Kiểm định tính dừng (giống ADF) nhưng hiệu chỉnh tốt hơn khi phần dư có tự tương quan |
| LR / LLR | Linear regression / Log-linear regression | Hồi quy tuyến tính / hồi quy trên log của nhu cầu; trong bài Liang là hai cách "truyền thống" để so sánh |
| Log-logistic | | Một phân phối xác suất lệch phải (giống log-normal nhưng đuôi dày hơn), dùng trong phụ lục EC bài Liang để khớp nhu cầu thường |
| MD | Model-driven | Cách "dự báo rồi tối ưu" trong bài Liang: giả định nhu cầu theo một phân phối cố định, ước lượng phân phối từ dữ liệu cũ, rồi tính lượng đặt bằng công thức |
| MDP / ADP | Markov decision process / Approximate dynamic programming | MDP mô tả bài toán ra quyết định lặp lại theo ngày, trạng thái hôm nay quyết định khả năng ngày mai; ADP là cách giải gần đúng khi MDP quá lớn để giải chính xác |
| Misspecified | | Model chọn sai dạng: ví dụ dùng đường thẳng cho một quan hệ thực ra là đường cong |
| Nadaraya–Watson / Epanechnikov / Tri-cubic | | Nadaraya–Watson là kernel regression lấy trung bình có trọng số; Epanechnikov và tri-cubic là hai hình dạng kernel cho điểm gần nặng hơn điểm xa |
| OR | Operations research | Vận trù học: ngành dùng toán để ra quyết định tốt nhất, ví dụ chọn lượng đặt hàng và chính sách tồn kho |
| SAA | Sample average approximation | Chọn quyết định có chi phí trung bình nhỏ nhất trên các nhu cầu đã xảy ra, không dùng feature nào |
| SEO / EQ / LML / KR | Separated estimation and optimization / Empirical quantile / Linear machine learning / Kernel regression | Các cách so sánh trong bài Oroojlooyjadid: SEO ước lượng phân phối rồi dùng công thức; EQ lấy phân vị của dữ liệu cũ; LML và KR là hồi quy tuyến tính và kernel train theo chi phí |
| SPO / SPO+ | Smart "Predict, then Optimize" | SPO loss đo quyết định tệ hơn bao nhiêu vì dự báo sai; SPO+ là bản thay thế dễ train hơn |
| STLF / TBATS / ARIMAX / DYNREG | | Các model chuỗi thời gian trong gói `forecast` của R: STLF dự báo sau khi tách STL; TBATS xử lý nhiều mùa vụ; ARIMAX và DYNREG là ARIMA có thêm biến ngoài |
| SVR | Support vector regression | Model hồi quy tìm một đường dự báo sao cho phần lớn điểm nằm trong một dải sai số cho phép quanh đường đó |
| Zero-inflated negative binomial | | Negative binomial (tài liệu 14) có thêm một phần riêng cho các ngày bằng 0, dùng khi có nhiều ngày không dùng máu hơn mức negative binomial thường dự đoán, ví dụ cuối tuần |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| AUROC | Area under the receiver operating characteristic curve | Thước đo model phân loại từ 0,5 (đoán ngẫu nhiên) đến 1 (hoàn hảo), ví dụ đoán yêu cầu có túi bị trả về hay không |
| Huber loss | | Hàm loss lai: sai số nhỏ thì tính như MSE (bình phương), sai số lớn thì tính như MAE (trị tuyệt đối), để vài ngày bất thường không kéo lệch model quá nhiều |
| R² | Coefficient of determination | Tỷ lệ biến động của dữ liệu mà model giải thích được: 1 là đoán đúng hết, 0 là không hơn gì đoán bằng trung bình |

### Học thuật và tài liệu tham khảo
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| BSD-3 / CC BY-NC / CC BY-NC-ND | | Các loại giấy phép: BSD-3 cho sửa và dùng lại code nhưng phải giữ dòng bản quyền; CC BY-NC cấm dùng thương mại; ND cấm cả việc sửa nội dung |
| Crossref | | Cơ quan cấp mã DOI, có API trả về danh sách tài liệu tham khảo của bài báo |
| EC | Electronic companion | Phụ lục điện tử đăng kèm bài báo, chứa chứng minh và kết quả chi tiết; bản AAM bài Liang không kèm phần này |
| JORS / IISE / POMS / IJF | J. of the Operational Research Society / IISE Transactions / Production and Operations Management / Int. J. of Forecasting | Tên viết tắt của các tạp chí trong tài liệu này |
| PRISMA | Preferred Reporting Items for Systematic Reviews and Meta-Analyses | Quy trình chuẩn để làm và báo cáo một tổng quan hệ thống: tìm bài ở đâu, loại bài theo tiêu chí nào, còn lại bao nhiêu bài |
| SSRN / SciELO | Social Science Research Network / Scientific Electronic Library Online | Kho bài báo trực tuyến: SSRN cho bản thảo kinh tế, quản trị; SciELO cho tạp chí Mỹ Latinh |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| Gurobi | Phần mềm thương mại giải bài toán tối ưu (tìm số lượng đặt làm chi phí nhỏ nhất thỏa mọi ràng buộc) |
| Cerner | Phần mềm hồ sơ bệnh án điện tử (EHR) thương mại dùng tại nhiều bệnh viện Bắc Mỹ |
| EasyFit / EViews / MATLAB | Các phần mềm phân tích thống kê, khớp phân phối (EasyFit), chuỗi thời gian (EViews) và tính toán số / mạng neural (MATLAB) |
| ProQuest / ScienceDirect / SpringerLink | Các cơ sở dữ liệu tạp chí học thuật trực tuyến (truy cập qua thư viện đại học) |
| reCAPTCHA | Trang kiểm tra "bạn có phải người thật không" của Google; chặn tải file tự động |

---

## 0. Đọc nhanh

1. **Danh sách tham khảo của bài Liang 2026** (40 mục, lấy từ Crossref) giải quyết câu hỏi "bài nào là tiền thân": có **Bertsimas & Kallus** (prescriptive analytics), **Oroojlooyjadid, Snyder & Takáč** (deep learning cho newsvendor), **Elmachtoub & Grigas** (SPO), hai bài của chính **Luo & Chen** (2020, 2021) về tiểu cầu, và **Abolghasemi et al. 2023** (ML cho chuỗi cung ứng máu).
2. **Nguồn gốc code đã xác nhận, không còn là phỏng đoán:**
   - Cách tính trọng số trong `CART.py`, `kNN.py`, `kR.py` trùng công thức (17), (12), (13) của Bertsimas & Kallus.
   - `RF.py` **không phải** random forest theo bài đó: 7 cây cố định độ sâu 1–7, không lấy mẫu ngẫu nhiên.
   - `DNN.py` sửa lại từ code công khai của Oroojlooyjadid (`github.com/oroojlooy/newsvendor`, giấy phép BSD-3): **403/1.250 dòng trùng nguyên văn**, cùng tên hàm (`get_eil_cost`, `set_rq_settings`, `knn_saa`…) *(tự tính)*. Gói Zenodo không có dòng ghi nguồn hay bản quyền, dù bài báo có trích dẫn bài của Oroojlooyjadid trong danh sách tham khảo.
3. **Bài tiền thân đánh giá theo thời gian; gói code Zenodo thì không.** Bertsimas & Kallus mô phỏng 150 tuần "như chạy thật": mỗi tuần chỉ train trên dữ liệu trước đó. Các file train/test trong gói Zenodo chia ngẫu nhiên 70/30 (tài liệu 13, mục 2.6), nhưng **bài Liang (bản AAM) ghi chia theo thời gian 80/20** (mục 2.1). Bertsimas & Kallus cũng dùng **lượng bán 3 tuần trước** làm feature; cả bài lẫn code Liang đều không có feature lag nào.
4. **Bài tiền thân cũng có lỗi đánh giá:** Oroojlooyjadid chọn kiến trúc mạng theo **kết quả trên tập test**. Mạng neural của họ chỉ hơn KNN/RF chút ít trên dữ liệu thật (chi phí của KNN và RF bằng 1,15–1,16 lần mạng neural).
5. **Bài mới đáng chú ý nhất cho phần MLOps:** Turkulainen et al. 2022 (Phần Lan, Hà Lan) **tự động chọn model** theo sai số gần đây trong một thư viện 14 model, hoặc lấy trung bình tất cả. Hai cách này ngang model tốt nhất, và khác biệt giữa các cách **không có ý nghĩa thống kê**. Gần với ý tưởng champion/challenger của repo.
6. **Trả về máu:** Farrington et al. 2024 (UCLH, London) ghi nhận 8% số tiểu cầu xuất ra không được truyền. Họ dự báo yêu cầu nào sẽ có túi bị trả, rồi xuất túi "trẻ" cho yêu cầu đó, giảm hủy 14% (từ 0,91% xuống 0,78%) trong mô phỏng. Liên quan trực tiếp tới việc "khoảng một nửa máu dự trù cho mổ bị trả về" trong handoff.
7. **Tổng quan tài liệu** (Maynard et al. 2023, 93 bài ML trong truyền máu): các bài về tồn kho đa số **chỉ một trung tâm, chưa kiểm định tiến cứu, hiếm khi công bố code và dữ liệu**. Đây là khoảng trống mà một pipeline MLOps có thể nhắm tới.
8. **Bổ sung 03/12/2026:** đọc được **bài POMS 2022** của nhóm Hamilton qua luận án tiến sĩ của Mirjalili (chương 4 chính là bài này, mục 4.B8): cách làm giống ý tưởng bài Liang (học thẳng mức tồn kho cần có từ feature, hàm loss là chi phí) nhưng **train 2015–2016, test 2017** theo thời gian. Đọc được **Oliveira & Reis 2020** (mục 4.B9).
9. **Bổ sung 04/12/2026:** đọc toàn văn Luo & Chen 2020, 2021, Abolghasemi 2023 và Mirjalili et al. 2022 (Transfusion). Ba điểm mới:
   - ~~Gợi ý nguồn dữ liệu Zenodo là Trung tâm Máu Thành Đô / Bệnh viện Tây Hoa~~ (suy từ bài Luo & Chen 2021): **sai**, bản AAM bài Liang ghi dữ liệu của một bệnh viện ở Nam Ninh (mục 2.1, mục 3.P4–P5).
   - **Scoping review chép sai số liệu của Mirjalili 2022:** bài gốc ghi bệnh viện HGH giảm hủy 8,67% → 2,54% và thiếu 13,86% → 4,01%; bệnh viện JH giảm hủy 2,28% → 0,05% và thiếu 8,48% → 0,44%. Scoping review trộn số của hai bệnh viện thành "hủy 4,01% → 2,54%, thiếu 0,44% → 0,05%". Mục 4.B10.
   - **Abolghasemi 2023 không phải bài dự báo nhu cầu:** ML học bắt chước lời giải của một bài toán tối ưu (đặt và chuyển máu giữa 4 bệnh viện), trên dữ liệu mô phỏng. Mục 3.P6.
10. **Bổ sung 04/12/2026, toàn văn bài Liang (bản AAM)**, mục 2.1:
   - **Nguồn dữ liệu:** nhu cầu tiểu cầu của **một bệnh viện ở Nam Ninh** (tây nam Trung Quốc), lấy từ hồ sơ của trung tâm máu khu vực Nam Ninh (cấp máu cho 54 bệnh viện), 2016–2019, 1.460 ngày. Vậy tài liệu 03 gọi là "bệnh viện" là đúng; tài liệu 13 đính chính thành "trung tâm máu" theo tóm tắt là sai.
   - **Bài ghi chia train/test theo thời gian 80/20**, còn các file trong gói Zenodo là chia ngẫu nhiên 70/30. Bài và gói code không khớp nhau.
   - Con số "giảm chi phí tới 53,25%" là so với phương pháp yếu nhất (MD). So với SAA, một baseline không dùng feature, mức giảm trên dữ liệu 4 năm khoảng 19% *(tự tính)*.
11. **Bổ sung 04/12/2026, đọc toàn văn thêm 3 bài:**
   - **Sun 2021 (B5)** là Bệnh viện Đa khoa Quân giải phóng (Bắc Kinh), hồng cầu theo ngày 2014–2017. Đáng chú ý nhất: **77% máu dự trù cho mổ không được dùng** (bài không rõ là tính theo số đơn hay số đơn vị), và lượng dự trù gửi trước được dùng làm feature. Bài không nói cách chia train/test, không có baseline trong bài chính.
   - **Elmachtoub & Grigas (P3)** chỉ áp dụng cho bài toán có hàm mục tiêu tuyến tính, và chỉ thử trên dữ liệu giả lập. Newsvendor (bài toán của Zenodo) không thuộc dạng này.
   - **B3 (Hamilton, ADP):** ngay cả chính sách (s, S) đơn giản cũng giảm thiếu và hủy rất nhiều so với thực tế; ADP chỉ hơn (s, S) vài phần trăm chi phí, có trường hợp thua.
12. **Đã bổ sung ngày 07/12/2026:** bản in chính thức + phụ lục điện tử (EC) của Liang 2026, toàn văn Fanoodi 2019 (bắt 4 lỗi nghiêm trọng về rò rỉ/thang đo), phụ lục Sun 2021 (bảng MAE 8 model), và tóm tắt Quinn 2019 (*Transfusion* — lộ rõ bài duy nhất chạy thật chỉ là script tự động trong Cerner, chưa phải hệ thống ML/MLOps). Còn chưa có toàn văn: bản in POMS 2022 và phụ lục Mirjalili 2022 (*Transfusion*).

---

## 1. Đã đọc những gì

| # | Bài | Đọc được | Nguồn |
|---|---|---|---|
| Z | Liang, Xia, Wang, Luo, Chen (2026), *Blood Procurement With Prescriptive Analytics and Deep-Learning Method*, IEEE TEM 73: 3640–3652 | **Toàn văn bản in + phụ lục EC** (bổ sung 07/12) | PDF bản in + `liang2026_tem_ec.docx` lưu ở `data/external/papers/` (không commit) |
| P1 | Bertsimas & Kallus (2020), *From Predictive to Prescriptive Analytics*, Management Science | **Toàn văn** | arXiv 1402.5481 |
| P2 | Oroojlooyjadid, Snyder, Takáč (2020), *Applying deep learning to the newsvendor problem*, IISE Transactions | **Toàn văn** (arXiv) + code | arXiv 1607.02177; GitHub `oroojlooy/newsvendor` |
| P3 | Elmachtoub & Grigas (2022), *Smart "Predict, then Optimize"*, Management Science | **Toàn văn** (từ 04/12) | arXiv 1710.08005 (v5) |
| P4 | Luo & Chen (2020), JORS | **Toàn văn** (từ 04/12) | PDF do nhóm cung cấp, lưu ở `data/external/papers/` (không commit) |
| P5 | Luo & Chen (2021), JORS | **Toàn văn** (từ 04/12) | như trên |
| P6 | Abolghasemi, Abbasi, Hosseinifard (2023), Int. J. of Forecasting | **Toàn văn** (từ 04/12) | như trên |
| B1 | Turkulainen et al. (2022), *A robust autonomous method for blood demand forecasting*, Transfusion | **Toàn văn** | Europe PMC (PMC9325496) |
| B2 | Farrington et al. (2024), *Many happy returns…* | **Toàn văn** (arXiv) | arXiv 2411.14939 |
| B3 | Abouee-Mehrizi, Mirjalili, Sarhangian (2025), *Platelet Inventory Management with Approximate Dynamic Programming* | **Toàn văn** (từ 04/12; phần chứng minh chỉ đọc lướt) | arXiv 2307.09395 (v2) |
| B4 | Maynard et al. (2023), *Machine learning in transfusion medicine: A scoping review*, Transfusion | **Toàn văn** | Kho UCL |
| B5 | Sun et al. (2021), *RBC Inventory-Management System Based on XGBoost Model* | **Toàn văn + phụ lục** (bổ sung 07/12) | PMC7900290 + `sun2021_supp.docx` (SpringerLink) lưu ở `data/external/papers/` |
| B6 | Fanoodi, Malmir, Jahantigh (2019), Computers in Biology and Medicine 113: 103415 | **Toàn văn** (bổ sung 07/12) | `fanoodi2019_cbm.pdf` (ScienceDirect) lưu ở `data/external/papers/` |
| B7 | Xie et al. (2025), *…factors that influence clinical blood demand in the Suzhou area*, Scientific Reports | **Toàn văn** | Europe PMC (PMC12215892) |
| B8 | Abouee-Mehrizi, Mirjalili, Sarhangian (2022), POMS: đặt hàng tiểu cầu theo dữ liệu khi tuổi túi máu không chắc chắn | **Toàn văn qua luận án** (chương 3–4, đọc phần dữ liệu và kết quả) | Mirjalili, *Data-driven Modelling and Control of Hospital Blood Inventory*, luận án tiến sĩ, ĐH Toronto 2022 (kho mở utoronto.scholaris.ca) |
| B10 | Mirjalili, Abouee-Mehrizi, Barty, Heddle, Sarhangian (2022), *A data-driven approach to determine daily platelet order quantities at hospitals*, Transfusion | **Toàn văn** (chưa đọc phụ lục) | như P4 |
| B9 | Oliveira & Reis (2020), *What are the perspectives for blood donations and blood component transfusion worldwide? A systematic review of time series studies*, São Paulo Medical Journal | **Toàn văn** (CC BY) | Europe PMC (PMC9673854) |
| B11 | Li et al. (2023), *Transfusion Medicine Reviews* 37: 150768 — tổng quan 7 bài dự báo & cung máu | **Toàn văn** (bổ sung 07/12) | `li2023_tmrv_review.pdf` (ScienceDirect) lưu ở `data/external/papers/` |
| B12 | Nguyễn Lê Tường & Nguyễn Văn Hợp (2025), mô hình lai GPR–SARIMA (ĐH Quốc tế — ĐHQG-HCM) | Chỉ tóm tắt | Phiếu `NASATI` + trang `Springer` (`10.1007/978-3-031-90629-9_23`) |

Các bài B lấy từ danh sách tài liệu 03 mục 6.1 (Fanoodi, scoping review) và từ những bài **trích dẫn Guan 2017** (OpenAlex, ưu tiên bài có toàn văn mở).

---

## 2. Bài Liang 2026: toàn văn và danh sách tham khảo

### 2.1 Toàn văn (bản AAM, đọc 04/12/2026)

Bản AAM (bản thảo đã được chấp nhận, giấy phép CC BY) do nhóm tải về, lưu ở `data/external/papers/` (không commit). Bản này **không kèm phụ lục điện tử (EC)**, nơi bài để cách giải MD, chi tiết chọn tham số và kết quả SHAP đầy đủ.

**Dữ liệu**
- "Dữ liệu nhu cầu thật của **một bệnh viện ở Nam Ninh**, Trung Quốc", lấy từ hồ sơ của **trung tâm máu khu vực Nam Ninh** (thành phố lớn ở tây nam Trung Quốc, hơn 8 triệu dân; trung tâm là nơi cấp máu chính cho 54 bệnh viện trong thành phố). Bài chọn lịch sử đủ 4 năm 2016–2019 của bệnh viện này: **1.460 quan sát theo ngày**, "phản ánh trực tiếp nhu cầu tiểu cầu vận hành của bệnh viện". Có cho phép chính thức của trung tâm máu; chỉ dùng số tổng theo ngày nên không có dữ liệu bệnh nhân.
- **Bài tự mâu thuẫn về cấp độ:** phần dữ liệu ghi một bệnh viện, nhưng tóm tắt và mục 5.1 ghi "dữ liệu của một trung tâm máu khu vực", còn phần hạn chế ghi framework "hỗ trợ quyết định ở cấp cơ sở máu trung tâm". Tài liệu 13 đọc tóm tắt nên đã ghi "trung tâm máu".
- Nhu cầu cấp cứu dưới 10% tổng (Zenodo: `D1` chiếm 1,3%, tài liệu 13).

**Model**
- Newsvendor **một kỳ**: bệnh viện đặt q trước khi biết nhu cầu. Lượng nhận thật là q + θ, với θ ∈ [−q, 0] là phần cung bị hụt (cung không chắc chắn). Cấp cứu được phục vụ trước.
- Chi phí: thiếu cấp cứu s1 = 10, thiếu thường s2 = 5, dư o = 2 (nhân dân tệ/đơn vị), lấy từ **ý kiến người quản lý bệnh viện**. Cùng tỷ lệ với 1000/500/200 trong code.
- **Gói Zenodo không có cột cung và code không có θ** *(tự kiểm tra)*. Phần đã đọc của bài không nói θ trong thí nghiệm lấy từ đâu.

**Feature và đánh giá**
- Feature: năm, tháng, thứ, nhiệt độ cao nhất / thấp nhất, mưa: 26 cột (22 khi chỉ dùng năm 2019, bỏ cột năm). **Không có feature lag, không có ngày lễ.**
- Chọn feature: 8 phương pháp chọn feature trong 5-fold cross-validation, lấy hợp các feature được chọn ở mỗi fold, giữ feature xuất hiện ở ít nhất 3/5 fold. Dữ liệu 2019 còn 17 feature.
- **Chia theo thời gian: 80% đầu train, 20% cuối test**, "để mô phỏng tình huống dùng quá khứ đoán tương lai". Trong tập train dùng 5-fold cross-validation để chọn tham số và tập feature. Bài không nói các fold có xáo trộn ngày hay không.
- Đo: chi phí tương đối (chi phí thấp nhất trong bảng = 1,0000), service level cho từng loại nhu cầu, số đơn vị hủy trung bình mỗi ngày.

**Bài và gói code Zenodo không khớp**

| | Bài (bản AAM) | Gói Zenodo |
|---|---|---|
| Chia train/test | Theo thời gian 80/20 | Ngẫu nhiên 70/30 (đối chiếu từng dòng, tài liệu 13, mục 2.6) |
| Cung không chắc chắn θ | Có trong model | Không có cột, code không có |
| Chọn feature | 8 phương pháp, bỏ phiếu qua 5 fold | `feature selection.py`: chỉ `SelectFromModel` với random forest |
| Chi phí | 10 / 5 / 2 nhân dân tệ | 1000 / 500 / 200 (cùng tỷ lệ) |

- Các file chia train/test có ngày sửa 01–02/2023 (riêng `Year16-19` là 01/2025), code 01/2025, bài 2026 *(theo thông tin file trong zip)*. **Có thể** gói Zenodo là phiên bản thí nghiệm cũ hơn bài; không xác nhận được.
- **Nhận xét:** chê "chia ngẫu nhiên" ở tài liệu 13 chỉ đúng với **gói code**. Theo mô tả, cách đánh giá của bài là đúng hướng. Dù vậy, số trong bài vẫn **không tái lập được** từ gói Zenodo, vì cả cách chia lẫn model đều khác.

**Kết quả (chi phí tương đối, thấp nhất = 1,0000)**

| Phương pháp | 1 năm (2019) | 2 năm (2018–19) | 3 năm (2017–19) | 4 năm (2016–19) |
|---|---|---|---|---|
| MD | 1,1505 | 1,5728 | 1,9917 | 2,1390 |
| SAA | 1,0479 | 1,0620 | 1,1203 | 1,2360 |
| LR | 1,1648 | 1,1617 | 1,2953 | 1,6460 |
| LLR | 1,2291 | 1,1480 | 1,0688 | 1,8709 |
| kNN | 1,0479 | 1,0502 | 1,0078 | 1,1777 |
| CART | 1,0192 | 1,0497 | 1,0220 | 1,1891 |
| KR | 1,0479 | **1,0000** | 1,0243 | 1,0740 |
| RF | **1,0000** | 1,0449 | **1,0000** | 1,0809 |
| DNN | 1,0763 | 1,0133 | 1,0033 | **1,0000** |

- Bốn cách "truyền thống": **MD** (model-driven) là cách "dự báo rồi tối ưu" lấy từ bài Luo & Chen 2020, giả định nhu cầu theo một phân phối cố định, không dùng feature; **SAA** coi mọi ngày như nhau, chọn lượng đặt cho chi phí trung bình trên dữ liệu cũ thấp nhất, không dùng feature; **LR**, **LLR** hồi quy tuyến tính / log-tuyến tính tổng lượng cần đặt theo feature (năm, tháng, thời tiết), giả định sai số phân phối chuẩn, rồi chọn lượng đặt từ phân phối đó. Tức LR, LLR **có dùng feature**, dù mục 5.1 của bài gọi cả bốn cách là "không có feature" (bài tự mâu thuẫn). Năm cách của bài: kNN, KR, CART, RF là prescriptive analytics (trọng số theo Bertsimas & Kallus, mục 3.P1); DNN theo Oroojlooyjadid (mục 3.P2).
- Service level cho nhu cầu cấp cứu là 100% ở mọi phương pháp, mọi bảng, vì nhu cầu này nhỏ và phạt thiếu cao nên mọi cách đều đặt dư. Cho nhu cầu thường: 91–99% ở các bảng 2–4 năm.
- Bài kết luận: dữ liệu ít thì RF, KR tốt nhất; dữ liệu nhiều (4 năm) thì DNN tốt nhất.
- SHAP: **tháng 12** là feature ảnh hưởng nhất trên dữ liệu 4 năm. Câu "mưa làm tăng, ngày lễ làm giảm nhu cầu" trong bài chỉ là ví dụ giải thích SHAP, không phải kết quả (dữ liệu không có cột ngày lễ).
- Hạn chế bài tự nêu: chỉ một trung tâm máu; chưa thử khi có cú sốc lớn (dịch bệnh, thiên tai); một kỳ, hai loại nhu cầu; chưa xét nhóm máu.

**Nhận xét** *(tự tính / tự đánh giá)*:
- **"Giảm chi phí tới 53,25%"** là DNN so với MD trên dữ liệu 4 năm (1 − 1/2,1390). MD là phương pháp tệ nhất trong bảng và không dùng feature. So với SAA (đặt theo phân vị của nhu cầu cũ, không dùng feature), mức giảm là khoảng 19% (4 năm) và khoảng 5% (1 năm). Đây mới là con số cho biết feature giúp được bao nhiêu.
- Mỗi bảng chỉ dựa trên **một lần chia**, tập test khoảng 73 ngày (1 năm) đến 292 ngày (4 năm). Cả 4 tập test đều kết thúc 31/12/2019, dài khác nhau nên không cùng giai đoạn, và đều chứa tháng 12/2019, tháng có nhiều ngày rất cao (tài liệu 13, mục 2.5). Model thắng đổi qua từng bảng (RF, KR, RF, DNN) với chênh lệch nhiều chỗ dưới 1–2%, nên có thể chỉ là nhiễu.
- Ở dữ liệu 1 năm, SAA, kNN và KR có **cùng chi phí** 1,0479, có thể vì ra cùng quyết định. Bài không giải thích.
- Tháng 12 có nhu cầu trung bình cao nhất (tài liệu 13, mục 2.5), nhưng một phần là do xu hướng tăng trong năm; feature tháng 12 có thể đang thay cho xu hướng.
- **Bằng chứng ngược với lập luận cũ ở tài liệu 13:** đây là dữ liệu một bệnh viện, mà **cuối tuần không giảm**. Lý do chưa rõ. Có thể số liệu là lượng ghi ở trung tâm máu (lượng giao / lượng đặt), không phải lượng truyền ở bệnh viện; cũng có thể do cách vận hành bệnh viện ở Trung Quốc. Chưa xác nhận được.

**Bổ sung từ bản in chính thức (IEEE TEM 73: 3640–3652, 2026) và Phụ lục điện tử EC (`liang2026_tem_ec.docx`, đọc 07/12/2026):**
- **EC.5 (Lời giải MD và phân phối cung hụt θ):** Dùng phần mềm EasyFit khớp nhu cầu cấp cứu theo phân phối chuẩn, nhu cầu thường theo phân phối log-logistic, và phần cung hụt θ theo phân phối lũy thừa trên miền âm (cận dưới từ −10,312 ở 1 năm đến −22,947, cận trên ≈ 0 ở 3–4 năm). Lời giải MD đặt cố định ở mức rất cao: **110 / 114 / 115 / 119 đơn vị** (so với TB thực tế 69,6) → giải thích vì sao chi phí MD vọt lên 2,1390 và tạo ra con số nổi bật "giảm 53,25%".
- **Phát hiện lệch số liệu mới giữa EC.5.4 và gói Zenodo:** EC.5.4 ghi 1.460 ngày (2016–2019) có nhu cầu cấp cứu trung bình **0,82277**, độ lệch chuẩn **1,3948** — **khác hẳn** file `All16-19` trên Zenodo (TB **1,19**, SD **2,84**) dù cùng ghi 1.460 ngày Nam Ninh!
- **EC.6 (Chọn feature & bùng nổ đa cộng tuyến):** Bảng EC.1/EC.9/EC.17/EC.25 xác nhận 100% không có lag và không có ngày lễ. Ở bảng EC.7/EC.15/EC.23/EC.31, hồi quy tuyến tính `LR` và `LLR` nổ lên tới **10¹³–10¹⁵ và vô cùng** khi đưa các cột chỉ báo tháng/năm (nhóm 3) do đa cộng tuyến!
- **EC.8 (SHAP = 0 trên dữ liệu 1 năm — bằng chứng chốt về sự sai khác với Zenodo):** Tác giả giải thích SHAP của các tháng 1–7 bằng **0 tuyệt đối** vì mô hình train trên các tháng đầu năm và test trên tháng 10–12 → **khẳng định 100%** bài báo thật sự chia thời gian 80/20, hoàn toàn trái ngược với gói `data+code.zip` chia ngẫu nhiên 70/30 trên Zenodo.
- **EC.9–EC.11:** Thời gian chạy `kNN/KR/CART/RF` chỉ **0,27–2,15 giây** so với `DNN` **≈ 23,3 giây** (8 CPU + GPU bộ nhớ 16G, TensorFlow, Adam `lr=0.005`, batch 64, L2 `0.0009`, early stopping 20 bước). Service level nhu cầu cấp cứu = 100% ở mọi phương pháp (kể cả MD và SAA) do nhu cầu cấp cứu nhỏ hơn 10% tổng cầu.

### 2.2 Danh sách tham khảo

Lấy từ Crossref, đủ 40 mục *(tự tra ngày 03/12/2026)*; chưa đối chiếu với bản AAM. Chia nhóm:

| Nhóm | Bài (năm) |
|---|---|
| **Phương pháp: từ dự báo sang quyết định** | Bertsimas & Kallus (2020); Elmachtoub & Grigas (2022); Oroojlooyjadid et al. (2020); Lin et al. (2022, newsvendor có ràng buộc rủi ro); Sadana et al. (2024, tổng quan contextual optimization); Mandi et al. (2024, tổng quan decision-focused learning); Mišić & Perakis (2019) |
| **Tồn kho máu, tiểu cầu** | Pierskalla & Roach (1972); Prastacos (1984); Nahmias (1982); Jagannathan & Sen (1991); Kopach et al. (2008, hồng cầu với 2 loại nhu cầu); Blake (2009); de Kort et al. (2011); Belien & Forcé (2012, tổng quan); Ayer et al. (2018); Chen, Li, Zhou (2019) |
| **Của chính nhóm tác giả** | Luo & Chen (2020, 2021) |
| **ML trong chuỗi cung ứng máu** | Abolghasemi et al. (2023) |
| **Dự báo máu bằng chuỗi thời gian** | Oliveira & Reis (2020, tổng quan hệ thống) |
| Khác | Tin báo về thiếu máu ở Mỹ, Anh; sách Wooldridge, Goodfellow; một số bài IEEE TEM về chuỗi cung ứng |

**Nhận xét:** bài Liang **không trích dẫn bài dự báo nhu cầu máu nào ở tài liệu 13** (Guan, Motamedi, Li, Schilling…). Bài đứng về phía vận trù học (OR), không phải dự báo. Vì vậy so sánh của bài là với "các phương pháp truyền thống" của OR, không phải với các model dự báo máu đã công bố.

---

## 3. Bài tiền thân về phương pháp

### 3.P1 Bertsimas & Kallus (2020): prescriptive analytics

- **Trích dẫn:** Bertsimas D., Kallus N. *From Predictive to Prescriptive Analytics.* Management Science 66(3) (2020). DOI 10.1287/mnsc.2018.3253. arXiv 1402.5481.
- **Ý tưởng:** cần chọn quyết định z (ví dụ số lượng đặt) khi nhu cầu Y chưa biết, nhưng đã biết feature X = x. Thay vì dự báo Y rồi tối ưu, lấy các quan sát cũ (xᵢ, yᵢ), gán **trọng số wᵢ(x)** cho từng quan sát theo mức "giống" với x, rồi chọn z có chi phí trung bình có trọng số nhỏ nhất: z(x) = argmin Σ wᵢ(x)·c(z; yᵢ). Nếu mọi trọng số bằng nhau thì đây là **SAA** (chỉ dùng phân phối của Y, bỏ qua X).
- **Các cách tính trọng số** (bài công bố, đánh số như trong bài):

| Cách | Trọng số wᵢ(x) |
|---|---|
| kNN (12) | 1/k nếu xᵢ thuộc k điểm gần x nhất, ngược lại 0 |
| Kernel, Nadaraya–Watson (13) | K((xᵢ − x)/h) chia tổng; K là kernel "naive" (đều trong bán kính h), Epanechnikov hoặc tri-cubic |
| Local linear (15–16) | Biến thể của kernel, sửa sai lệch ở rìa dữ liệu |
| CART (17) | 1/(số điểm trong lá) nếu xᵢ cùng lá với x, ngược lại 0 |
| Random forest (18) | Trung bình trọng số CART của T cây, **mỗi cây train trên một mẫu con ngẫu nhiên và một tập con feature ngẫu nhiên** |

- **Lý thuyết:** chứng minh các cách trên tối ưu tiệm cận (asymptotically optimal) khi dữ liệu nhiều lên, kể cả khi dữ liệu không độc lập và bị censored.
- **Thước đo mới, coefficient of prescriptiveness P** (giống R² nhưng cho quyết định):

  P = 1 − (chi phí của cách đề xuất − chi phí khi biết trước tương lai) / (chi phí của SAA − chi phí khi biết trước tương lai).

  P = 1 là hoàn hảo; P = 0 là không hơn gì việc bỏ qua feature.
- **Ứng dụng:** phân phối DVD/Blu-ray cho gần 20.000 cửa hàng ở châu Âu của một tập đoàn truyền thông. 91 feature gồm **lượng bán 3 tuần trước của sản phẩm và của cửa hàng**, tuần thứ mấy kể từ khi phát hành, độ quan tâm trên công cụ tìm kiếm, dữ liệu IMDb và Rotten Tomatoes. Random forest 500 cây.
- **Đánh giá:** mô phỏng **150 tuần (19/12/2011 → 09/11/2014)**: "mỗi tuần chỉ dùng dữ liệu trước tuần đó, train lại rồi áp dụng cho tuần hiện tại". Kết quả **P = 0,88**, tức đi được 88% quãng đường từ cách tốt nhất không dùng feature đến cách biết trước tương lai. Bài cũng xử lý nhu cầu bị censored khi chấm điểm (giảm sức chứa còn 1/4 để hiếm khi hết hàng).
- **So với code Liang** *(tự tính, đối chiếu code trong gói Zenodo)*:

| | Bertsimas & Kallus | Code Liang |
|---|---|---|
| kNN | Công thức (12) | `kNN.py`: K = 20, đúng (12) |
| Kernel | Naive / Epanechnikov / tri-cubic | `kR.py`: kernel naive, h = 2,017 |
| CART | Công thức (17) | `CART.py`: đúng (17), cây `DecisionTreeClassifier` gini độ sâu 5 |
| Random forest | T cây, mỗi cây trên mẫu con và tập feature ngẫu nhiên | `RF.py`: **7 cây CART đầy đủ dữ liệu, độ sâu 1, 2, …, 7**, lấy trung bình. Không phải random forest |
| Feature | Có lượng bán gần đây | Không có feature lag |
| Đánh giá | Theo thời gian, chỉ dùng quá khứ | Chia ngẫu nhiên 70/30 |
| Chi phí báo cáo | Ngoài mẫu (out-of-sample), theo thời gian | Code in ra chi phí có trọng số **trên tập train** (`optimal_cost`); phần chấm trên tập test bị tắt |

- **Nhận xét:** code Liang làm đúng phần "tính trọng số" của bài gốc, nhưng bỏ hai điều làm nên kết quả của bài gốc: feature lịch sử nhu cầu và cách đánh giá theo thời gian. Một cách làm sát bài gốc hơn cho dataset này là: thêm lag (hôm qua, tuần trước), đánh giá rolling-origin, báo cáo P so với SAA.

### 3.P2 Oroojlooyjadid, Snyder, Takáč (2020): deep learning cho newsvendor

- **Trích dẫn:** Oroojlooyjadid A., Snyder L.V., Takáč M. *Applying deep learning to the newsvendor problem.* IISE Transactions 52(4) (2020). DOI 10.1080/24725854.2019.1632502. arXiv 1607.02177. Code: `github.com/oroojlooy/newsvendor` (BSD-3, 2020).
- **Ý tưởng:** cho mạng neural **xuất thẳng số lượng đặt**, train với loss là chính chi phí newsvendor cp·(thiếu) + ch·(dư) ("DNN-ℓ1"). Có thêm bản bình phương chi phí ("DNN-ℓ2") cho dễ train vì loss trơn hơn.
- **Các cách so sánh** (bài đặt tên):
  - **SEO**: ước lượng trung bình và độ lệch chuẩn theo từng nhóm (cluster) rồi dùng công thức newsvendor với phân phối chuẩn.
  - **EQ**: phân vị thực nghiệm trong từng nhóm (Bertsimas & Thiele 2005).
  - **LML** và **KR**: hồi quy tuyến tính và kernel (Rudin & Vahn).
  - **KNN** và **RF**: theo Bertsimas & Kallus.
  - "Cluster" ở đây là tập các quan sát có cùng giá trị feature, ví dụ cùng thứ và cùng sản phẩm.
- **Dữ liệu thật:** dữ liệu giỏ hàng của một nhà bán lẻ năm 1997–1998 (bộ dữ liệu mẫu của Pentaho), **13.170 dòng, 24 ngành hàng**, feature chỉ là thứ, tháng, ngành hàng (43 cột 0/1). 75% train và validation, 25% test. Bài **không nói** chia ngẫu nhiên hay theo thời gian.
- **Kết quả trên dữ liệu thật** (100 tỷ lệ cp/ch, chi phí chia cho chi phí DNN-ℓ1): DNN-ℓ2 1,13, KNN 1,15, RF 1,16. Các cách còn lại (EQ, LML, KR, SEO) 1,16–1,53. Đoạn văn liệt kê 5 con số cho 4 tên, nên không ghép chính xác được từng số.
- **Mở rộng (r, Q):** cùng mạng neural dự đoán cả điểm đặt hàng r và lượng đặt Q, so với **EIL** (expected-inventory-level, cách xấp xỉ cổ điển): chi phí 117.538 so với 121.772, tốt hơn 3,5%.
- **Chọn mô hình:** sinh 100 mạng ngẫu nhiên (2–3 lớp ẩn), loại dần 10% mạng tệ nhất **dựa trên kết quả trên tập test** sau mỗi epoch. **Nhận xét:** đây là dùng tập test để chọn model, nên kết quả lạc quan.
- **Code Liang so với code này** *(tự tính)*:
  - `DNN.py` của Liang dùng lại các tên hàm `get_eil_cost`, `set_dnn_settings`, `set_rq_settings`, `set_network`, `knn_saa`, `run_simulator`, các biến `clusters`, `larry_test` (Larry = Lawrence Snyder, đồng tác giả), `l2lambda`, `decay_rate`.
  - **403 trong 1.250 dòng** (dài trên 25 ký tự) trùng nguyên văn một dòng trong `rQ_dnn.py`.
  - Phần do Liang thêm: hàm chi phí 2 loại nhu cầu (`compare`) và benchmark `run_normal` (đặt cố định). Không file nào trong gói Zenodo ghi nguồn hay dòng bản quyền.
  - Giấy phép BSD-3 cho phép sửa và phân phối lại nhưng yêu cầu giữ thông báo bản quyền.
- **Nhận xét:** điều này giải thích các tên biến lạ (`eil`, `rQ`, `larry_test`) mà tài liệu 13 nhắc tới, và vì sao `DNN.py` dài 2.020 dòng: phần lớn là code (r, Q) và mô phỏng không dùng cho bài toán máu.

### 3.P3 Elmachtoub & Grigas (2022): Smart "Predict, then Optimize"

- **Trích dẫn:** Elmachtoub A.N., Grigas P. *Smart "Predict, then Optimize".* Management Science 68(1) (2022). arXiv 1710.08005 (v5, 46 trang). **Đọc toàn văn từ 04/12/2026** (phần chứng minh chỉ đọc lướt).
- **Ý tưởng:** model dự báo thường được train để giảm sai số dự báo, không quan tâm dự báo sẽ dùng vào quyết định nào. Bài đề xuất **SPO loss**, đo "quyết định tệ hơn bao nhiêu vì dự báo sai". Vì SPO loss khó train, bài dùng **SPO+**, một loss lồi thay thế, và chứng minh nó nhất quán thống kê với SPO loss.
- **Phạm vi:** chỉ cho bài toán tối ưu có **hàm mục tiêu tuyến tính** theo đại lượng cần dự báo, ví dụ đường đi ngắn nhất, danh mục đầu tư, một số bài lập kế hoạch tồn kho nhiều kỳ mà nhu cầu nằm tuyến tính trong hàm mục tiêu. Hàm mục tiêu phi tuyến là hướng nghiên cứu tiếp. Với newsvendor, bài dẫn sang Ban & Rudin 2019.
- **Lý thuyết:** SPO+ nhất quán với SPO khi phân phối của đại lượng cần dự báo (biết feature) liên tục và đối xứng quanh trung bình. Bài cũng chỉ ra **least squares cũng nhất quán** theo nghĩa này, nên khi quan hệ thật gần tuyến tính thì least squares vẫn tốt.
- **Thí nghiệm:** **chỉ dữ liệu giả lập**, không có dữ liệu thật hay chuỗi thời gian.
  - Đường đi ngắn nhất trên lưới 5×5 (40 cạnh), 5 feature, n = 100 / 1.000 / 5.000 mẫu train, độ phi tuyến (bậc đa thức) 1–8, mỗi cấu hình 50 lần, tập test 10.000 mẫu.
  - So 4 cách: SPO+, least squares, absolute loss (3 cách này cùng là model tuyến tính) và random forest.
  - Bậc 1–2: ba model tuyến tính ngang nhau, least squares nhỉnh hơn khi có nhiễu. Bậc cao: SPO+ tốt nhất. Random forest kém nhất khi n ≤ 1.000, ngang SPO+ khi n = 5.000.
  - Danh mục đầu tư: kết quả tương tự nhưng cần phi tuyến mạnh hơn SPO+ mới thắng rõ. Train SPO+ mất vài phút, các cách khác dưới 1 giây.
- **Nhận xét:**
  - Đây là cơ sở lý thuyết cho câu "model dự báo chính xác hơn chưa chắc cho quyết định tốt hơn" mà bài Aachen (tài liệu 13, mục 3.D) thấy trong thực tế.
  - Nhưng **không dùng thẳng được cho bài toán Zenodo**: newsvendor có chi phí gấp khúc theo nhu cầu, không tuyến tính. Cách tương ứng cho newsvendor là train theo chính chi phí thiếu / dư, tức dự báo phân vị (tài liệu 13, mục 2.7.3).
  - Lợi ích chỉ rõ khi model sai dạng; khi quan hệ gần tuyến tính thì least squares là đủ.

### 3.P4–P5 Luo & Chen (2020, 2021): hai bài trước của nhóm tác giả

Đọc toàn văn từ 04/12/2026. Hai tác giả cùng ĐH Khoa học và Công nghệ Điện tử Trung Quốc (UESTC, Thành Đô), cũng là đồng tác giả bài Liang.

- **2020**, *Blood order and collection problems with two demand classes and emergency replenishment*, JORS 72(3): 501–518 (đăng trên mạng 2020, bản in 2021):
  - Bệnh viện đặt máu, trung tâm máu thu gom. Nhu cầu chia hai loại: **cấp cứu** (ngẫu nhiên, ưu tiên cao) và **thường** (xác định, ưu tiên thấp, "dùng trong mổ và truyền máu khi xuất huyết tiêu hóa"). So 3 cách xử lý thiếu máu: không bổ sung khẩn cấp, chỉ bổ sung cho cấp cứu, bổ sung cho cả hai.
  - Ví dụ thực tế nêu trong bài: Bệnh viện Tây Hoa (West China Hospital, lớn nhất Tây Nam Trung Quốc) hợp tác với Trung tâm Máu Thành Đô; mỗi ngày nhận máu thường lệ, khi thiếu thì được ưu tiên đặt khẩn cấp.
  - **Không dùng dữ liệu thật:** ví dụ số giả định cấp cứu ~ N(50, σ²), thường = 20.
  - Kết luận: bổ sung khẩn cấp cho cả hai loại nhu cầu luôn tốt nhất cho cả chuỗi cung ứng.
- **2021**, *Ordering policies for heterogeneous platelets demand with unreliable supply and substitution*, JORS 73(4): 919–935 (đăng trên mạng 2021, bản in 2022):
  - Bệnh viện có hai loại nhu cầu tiểu cầu theo **tuổi túi máu**: một loại cần tiểu cầu "trẻ", một loại không đòi hỏi tuổi. Tiểu cầu trẻ dùng thay được cho loại kia (substitution). Nguồn cung tiểu cầu trẻ có thể không chắc chắn.
  - **Có dữ liệu thật:** năm 2018 nhóm phỏng vấn người quản lý kho máu và thu **khoảng 150.000 lượt giao tiểu cầu hằng ngày từ Trung tâm Máu Thành Đô cho Bệnh viện Tây Hoa, 08/2010–10/2017**. Lấy 2014–2016: lượng giao **30–60 đơn vị/ngày**, xấp xỉ phân phối chuẩn. Tác giả coi lượng giao "phần nào phản ánh nhu cầu truyền".
  - Nhưng ví dụ số lại **giả định** hai loại nhu cầu ~ N(80, 50²) và N(40, 20²), tổng 120/ngày, gấp 2–4 lần mức 30–60 vừa nêu. Bài không giải thích.
  - Kết quả: cho phép dùng thay giảm chi phí kỳ vọng hơn 5% khi nhu cầu tiểu cầu trẻ dao động vừa phải.
- **Đính chính 04/12/2026 về nguồn dữ liệu Zenodo:** bản trước của mục này suy luận rằng Zenodo có thể là lượng tiểu cầu Trung tâm Máu Thành Đô giao cho Bệnh viện Tây Hoa, dựa vào (1) cùng nhóm tác giả, (2) cùng cách chia "cấp cứu / thường", (3) mức 57,9/ngày năm 2016 cùng cỡ với 30–60/ngày của Luo & Chen 2021. **Suy luận này sai:** bản AAM bài Liang ghi dữ liệu là của một bệnh viện ở **Nam Ninh**, lấy từ hồ sơ trung tâm máu khu vực Nam Ninh (mục 2.1). Bài học: trùng tác giả và cùng cỡ số chỉ là gợi ý yếu, không thay được nguồn gốc.
- Dữ liệu Thành Đô / Tây Hoa ở trên vẫn đúng là dữ liệu của **bài Luo & Chen 2021**.
- Cách chia `D1`/`D2` (cấp cứu / thường) của bài Liang vẫn đúng là lấy từ bài 2020; phương pháp MD trong bài Liang cũng lấy từ bài này.

### 3.P6 Abolghasemi, Abbasi, Hosseinifard (2023)

- *Machine learning for satisficing operational decision making: A case study in blood supply chain.* International Journal of Forecasting 41(1): 3–19 (bản in 2025; có trên mạng từ 06/2023). DOI 10.1016/j.ijforecast.2023.05.004. Đọc toàn văn từ 04/12/2026.
- **Bài toán:** 4 bệnh viện và một ngân hàng máu trung tâm (bài không nêu nước vì giữ bí mật; các tác giả ở Úc). Mỗi ngày, mỗi bệnh viện quyết định đặt bao nhiêu và chuyển bao nhiêu túi máu (theo 11 mức tuổi) sang bệnh viện khác. Lời giải tối ưu lấy từ một model tối ưu ngẫu nhiên hai giai đoạn, giải bằng Gurobi mất khoảng **1.200 giây mỗi ngày**.
- **Cách làm:** cho ML (LightGBM, MLP, Ridge, SVR) **học bắt chước lời giải tối ưu**: đầu vào là tồn kho theo tuổi (44 biến), đầu ra là 136 quyết định. So 3 hàm loss: MSE, MAE, Huber.
- **Dữ liệu:** bệnh viện **không cho dùng dữ liệu thật**, nên tác giả khớp phân phối **zero-inflated negative binomial** trên dữ liệu thật rồi mô phỏng. Dùng 1.850 ngày (khoảng 5 năm); train 90% đầu, test 10% cuối theo kiểu rolling origin (dự báo từng ngày kế tiếp).
- **Kết quả:** LightGBM với loss MAE cho tổng chi phí chỉ cao hơn lời giải tối ưu **2%**, trong khoảng 0,14 giây thay vì 1.200 giây. So với cách làm thực tế (đặt khi tồn kho dưới 4 lần nhu cầu trung bình ngày), giảm chi phí chuyển máu 23% và chi phí thiếu 6%. Lời giải ML đôi khi **vi phạm ràng buộc** tồn kho (9–89 lần tùy model).
- **Nhận xét:**
  - **Không phải bài dự báo nhu cầu**, nên ít liên quan trực tiếp đến khóa luận. Bài Liang trích dẫn có lẽ vì cùng ý "ML thay cho tối ưu".
  - Hai điểm dùng được: (1) tác giả chọn zero-inflated negative binomial vì nhu cầu ở bệnh viện **có ngày bằng 0, ví dụ cuối tuần**, khớp với nhận xét negative binomial ở tài liệu 14; (2) **đổi hàm loss làm đổi kết quả quyết định** (MAE tốt hơn MSE ở đây), củng cố ý "đánh giá bằng chi phí, không chỉ bằng sai số".

---

## 4. Các bài dự báo và tồn kho máu khác

### 4.B1 Turkulainen et al. (2022): tự động chọn model

- **Trích dẫn:** Turkulainen E.V., Wemelsfelder M.L., Janssen M.P., Arvas M. *A robust autonomous method for blood demand forecasting.* Transfusion 62(6): 1261–1268 (2022). DOI 10.1111/trf.16870. CC BY-NC.
- **Bối cảnh:** Finnish Red Cross Blood Service (Phần Lan) và Sanquin (Hà Lan). Nhu cầu = số đơn vị hồng cầu **giao cho bệnh viện mỗi tuần**: Phần Lan 2014–2021, Hà Lan 2009–2020. Không dùng biến lâm sàng, vì "đa số đơn vị cấp máu không có".
- **Vấn đề:** chuỗi Phần Lan đổi hành vi khoảng 2018–2019. Một model tốt trước đó có thể tệ sau khi chuỗi đổi, và không ai ngồi theo dõi để đổi model.
- **Cách làm:**
  - Thư viện **14 model**: seasonal naive, trung bình trượt 5/7/9/12 tuần, ETS, STL, STLF, TBATS, ARIMAX, hồi quy động, 3 loại mạng neural (ANN, MLP, ELM), và **AVG** (trung bình tất cả).
  - Mỗi model train trên **3 năm gần nhất**, dự báo tuần tới, rồi dịch cửa sổ thêm một tuần.
  - **AUTO-N:** mỗi tuần chọn model có MAPE thấp nhất trong N tuần trước (N = 1, 3, 6, 12, 18, 24).
  - Để thử tình huống "chuỗi đổi hẳn", họ kéo dài đoạn bất thường 2017–2019 thành **dữ liệu nửa giả lập** từ 07/2019.
- **Kết quả (MAPE trên dữ liệu nửa giả lập):**
  - Model đơn lẻ tốt nhất là DYNREG 4,46% và STLF 4,61%; seasonal naive 5,06%; MLP tệ nhất 7,06%.
  - **AUTO-12 = 4,33%**, tốt nhất trong mọi cách.
  - Trên dữ liệu thật không sửa: AUTO-12 và AVG tốt nhất ở Phần Lan; AVG tốt nhất ở Hà Lan (sai số nhỏ hơn nhiều vì quy mô lớn).
  - **Khác biệt giữa các cách đều không có ý nghĩa thống kê ở mức 95%**, trừ MLP kém hơn có ý nghĩa.
- **Nhận xét:**
  - Đây là bài gần nhất với phần MLOps của khóa luận: tự động chọn model theo sai số gần đây chính là champion/challenger với cổng chất lượng ([tài liệu 07](07-kien-thuc-he-thong-va-mlops.md)).
  - Kết quả cho thấy lợi ích của tự động chọn model **chỉ rõ khi chuỗi đổi hành vi kéo dài**; bình thường thì ngang chọn một model cố định. Kết luận này khớp với v3 của repo (train lại gần như không đổi chi phí trong năm bình thường, handoff mục 4.3).
  - Bài dùng MAPE để chọn model; tác giả tự nhận nên dùng thước đo phạt nặng dự báo thấp, vì thiếu máu nguy hiểm hơn dư.

### 4.B2 Farrington et al. (2024): dự báo túi tiểu cầu bị trả về

- **Trích dẫn:** Farrington J., Alimam S., Utley M., Li K., Wong W.K. *Many happy returns: machine learning to support platelet issuing and waste reduction in hospital blood banks.* arXiv 2411.14939 (2024).
- **Bối cảnh:** University College London Hospitals (UCLH, Anh). **8% số túi tiểu cầu xuất năm 2015–2016 không được truyền** và quay về kho. Túi đã ra khỏi kho thì tuổi tăng và dễ hết hạn hơn.
- **Model:** XGBoost dự đoán một yêu cầu tiểu cầu **có ít nhất một túi không dùng tới** hay không. 23 feature như số lượng tiểu cầu gần nhất của bệnh nhân, yêu cầu đặt trước bao lâu, khoa, lịch sử truyền 30 ngày.
- **Chia dữ liệu theo thời gian:** train 17.297 yêu cầu (02/2015–12/2016), test 9.353 yêu cầu (năm 2017). **AUROC 0,74.**
- **Cách dùng:** chính sách **YUPR**: nếu model đoán yêu cầu này sẽ trả về thì xuất túi trẻ nhất (để khi quay về còn dùng được), ngược lại xuất túi già nhất. So với chính sách gốc xuất túi già nhất trước.
- **Kết quả mô phỏng:** tỷ lệ hủy **giảm 14% (0,91% → 0,78%)**, không làm giảm mức đáp ứng. Nếu model đoán đúng hoàn toàn thì giảm tới 80%.
- **Hạn chế** (bài nói): chỉ một loại tiểu cầu, giả định túi nào cũng dùng được cho bệnh nhân nào.
- **Nhận xét:** handoff ghi "khoảng một nửa số máu dự trù cho mổ quay về chưa dùng". Bài này cho thấy lượng trả về **dự đoán được** và có giá trị để quyết định xuất kho. Đó cũng là lý do target nên là xuất trừ trả, giữ cả hai cột (tài liệu 11).

### 4.B3 Abouee-Mehrizi, Mirjalili, Sarhangian (2025): tồn kho tiểu cầu với hạn dùng không chắc chắn

- **Trích dẫn:** *Platelet Inventory Management with Approximate Dynamic Programming.* arXiv 2307.09395 (v2, 02/2025, 50 trang). **Đọc toàn văn từ 04/12/2026** (phần chứng minh chỉ đọc lướt).
- **Bối cảnh:** mạng lưới bệnh viện ở **Hamilton (Canada)**, cùng nơi với bài Motamedi và Li ở tài liệu 13. Tiểu cầu chỉ còn 3–5 ngày sau xét nghiệm, và **hạn dùng còn lại khi nhận hàng không cố định**, có thể phụ thuộc vào số lượng đặt.
- **Mô hình:** quyết định đặt hàng mỗi ngày được viết thành MDP với 4 loại chi phí: hết hạn, thiếu, tồn kho, phí đặt hàng. Vì không giải chính xác được, bài dùng **ADP** (xấp xỉ quy hoạch động).
- **Thí nghiệm số** (dữ liệu giả lập, mục 6 của bài): khoảng cách tới lời giải tối ưu trung bình dưới 2%. Bỏ qua việc hạn dùng phụ thuộc lượng đặt có thể làm chi phí tệ hơn tới 32% khi sự phụ thuộc này mạnh và phí đặt hàng lớn.
- **Dữ liệu (nghiên cứu tình huống, mục 7 của bài):**
  - Bệnh viện HGH, cơ sở dữ liệu TRUST. Dùng 3.965 lượt truyền tiểu cầu 2015–2016 để ước lượng tham số; **đánh giá ngoài mẫu trên năm 2017**.
  - Nhu cầu = số lượt truyền mỗi ngày, giả định không bị cắt (bệnh viện đáp ứng hết, có khi bằng đặt khẩn). Trung bình 5,4/ngày, phương sai 12,3, nên khớp negative binomial **riêng cho từng thứ**. Feature duy nhất là thứ trong tuần.
  - Hạn dùng khi nhận: hồi quy theo lượng đặt. Khi đánh giá năm 2017, hạn dùng được **mô phỏng** từ model này, không phải hạn dùng thật.
  - Dữ liệu không ghi đơn thường hay đơn khẩn, nên coi túi nhận ngoài 8h–16h là đơn khẩn (như B10), và lấy tỷ lệ đơn khẩn làm tỷ lệ thiếu.
- **Kết quả:**
  - Thực tế 2017: 82,7% số ngày có đặt hàng thường lệ, 2.099 đơn vị, tồn trung bình 9,9, **thiếu khoảng 13,9%, hủy 8,7%**.
  - Chính sách ADP (phí đặt 10, phạt hủy 5, phạt thiếu 20): ngày có đặt hàng −34,8%, lượng đặt −4,7%, tồn kho −33,1%, **thiếu −66,3%, hủy −57,1%**.
  - So với lời giải chính xác giả định hạn dùng cố định 5 ngày: khi phạt hủy bằng phạt thiếu và phí đặt 20, ADP hủy ít hơn 45,3% và chi phí thấp hơn 5,5%.
- **Nhận xét** *(tự đọc bảng 4 của bài)*:
  - Chính sách **(s, S) đơn giản** (khi tồn kho dưới s thì đặt lên đủ S, chọn s và S tốt nhất trên 2015–2016) cũng có thiếu 3,3–6,1% và hủy 2,8–8,1%, đều thấp hơn nhiều so với thực tế (13,9% / 8,7%). Tức **phần lớn lợi ích so với thực tế đến từ việc có một chính sách được tối ưu**, chưa cần tới ADP. Lưu ý: mọi chính sách được so với thực tế trong một mô phỏng (hạn dùng mô phỏng, thiếu ước theo giờ nhận túi), nên một phần chênh lệch có thể do chính mô phỏng.
  - Bài ghi cả hai chính sách ADP tốt hơn (s, S), nhưng trong bảng 4 có trường hợp (s, S) chi phí thấp hơn (phí đặt 10, phạt hủy 20: 329 so với 345), và trường hợp chính sách hạn dùng cố định thấp nhất (phí đặt 10, phạt hủy 2: 300 so với 304). Bảng đọc từ PDF đã chuyển thành văn bản; các con số bài nêu trong phần chữ (thiếu −66,3%, hủy −57,1%, chi phí −5,5%) tính lại được từ bảng đã đọc, nên cách ghép cột nhiều khả năng đúng.
  - Cùng nhóm này còn bài POMS 2022 (mục 4.B8). Hai bài cho thấy phần "tồn kho" có thể quan trọng ngang phần "dự báo". Mô phỏng tồn kho của khóa luận nên ghi rõ giả định về tuổi túi máu khi nhận, và **nên có (s, S) làm baseline**.
  - *(Đính chính 03/12/2026: bản trước ghi con số "hủy 4,01% → 2,54%, thiếu 0,44% → 0,05%" là của bài POMS. Sai: scoping review lấy số này từ một bài khác, Mirjalili et al. 2022 trên tạp chí Transfusion, và còn chép sai, xem mục 4.B10.)*

### 4.B4 Maynard et al. (2023): scoping review ML trong truyền máu

- **Trích dẫn:** Maynard S., Farrington J., Alimam S., Evans H., Li K., Wong W.K., Stanworth S.J. *Machine learning in transfusion medicine: A scoping review.* Transfusion (2023). DOI 10.1111/trf.17582.
- **Phạm vi:** 93 bài. Phần lớn dự đoán cho **từng bệnh nhân** (có cần truyền không, có phản ứng không). Bài **loại các nghiên cứu chỉ dự báo từ lịch sử nhu cầu**, chỉ giữ bài dùng dữ liệu bệnh án điện tử.
- **Nhóm tồn kho bệnh viện** (bảng 1 của bài, số do các bài gốc công bố):

| Bài | Nội dung | Kết quả |
|---|---|---|
| Guan 2017 | Dự báo tiểu cầu | Hủy 10,5% → 3,2% (mô phỏng) |
| Li 2022 | STL + XGBoost, hồng cầu | Chi phí −43%, không thiếu (mô phỏng) |
| Mirjalili 2022 (Transfusion, khác bài POMS) | Tiểu cầu ngày tới | Hủy 4,01% → 2,54%, thiếu 0,44% → 0,05% (mô phỏng). **Scoping review chép sai**, số đúng ở mục 4.B10 |
| **Quinn 2019** *(đọc tóm tắt ProQuest 07/12)* | Thuật toán tự động viết bằng ngôn ngữ truy vấn của hệ thống hồ sơ bệnh án Cerner (tồn kho + lịch sử dùng RBC + nhóm ABO + chỉ số thiếu máu toàn viện) | **Đã đưa vào dùng thật:** tồn kho RBC ngày giảm **401,7 → 309,0** (−23%), hết hạn tháng giảm **19,1 → 8,1** (−58%; Maynard ghi tỷ lệ hủy 1,72% → 0,72%), giảm tuổi túi lúc truyền |
| Schilling 2022 | Tiểu cầu (Aachen) | Thiếu 6,5% → 2%, hủy 10% → 5% (mô phỏng) |
| Sun 2021 | Hồng cầu theo nhóm ABO | XGBoost MAE 5,91–11,19 |
| Fischer 2010 | Nhu cầu theo hoạt động y tế | Dự báo theo từng loại hoạt động tốt hơn dự báo tổng |

- **Kết luận chung của bài:** đa số nghiên cứu **chỉ ở một trung tâm, chưa kiểm định tiến cứu hay đưa vào dùng**; code và dữ liệu hiếm khi công bố, nên khó kiểm định ngoài.
- **Nhận xét:** trong nhóm tồn kho, chỉ Quinn 2019 có số liệu sau khi đưa vào dùng thật — và qua tóm tắt gốc (*Transfusion* 59(7):2203–2206, 2019, Canada), thực chất hệ thống này là **báo cáo/quy tắc tự động nhúng trong phần mềm bệnh án Cerner**, không phải hệ thống ML có giám sát drift hay retrain. Điều này càng khẳng định khoảng trống MLOps: gần như chưa có bài toán dự báo nhu cầu máu bằng ML nào có đầy đủ vòng lặp vận hành (giám sát, train lại, gate, shadow). Bài Li 2022 trong bảng chính là bài Li 2021 ở tài liệu 13 (bản tạp chí). Tài liệu 13 ghi chi phí còn 57,7–60,2%, tức giảm 40–42%; scoping review ghi 43%.

### 4.B5 Sun et al. (2021): XGBoost cho hồng cầu

- *RBC Inventory-Management System Based on XGBoost Model.* Indian J Hematol Blood Transfus 37(1): 126–133 (2021). PMID 33707845, PMC7900290. **Đọc toàn văn từ 04/12/2026** (trang HTML trên PMC). Phụ lục, nơi để bảng so với các model khác, chưa đọc được vì bị chặn bằng reCAPTCHA.
- **Nơi:** khoa Truyền máu, **Bệnh viện Đa khoa Quân giải phóng Trung Quốc** (Bắc Kinh), cùng một công ty phần mềm y tế. Có phê duyệt của hội đồng đạo đức.
- **Dữ liệu:** lượng truyền và tồn kho hồng cầu mỗi ngày, 01/05/2014–25/09/2017, **1.243 ngày**, lấy từ hệ thống quản lý truyền máu nối với HIS và LIS của bệnh viện. Một đơn vị khoảng 150 ml (từ 200 ml máu toàn phần).
- **Mô tả dữ liệu:**
  - Truyền để **điều trị** ổn định khoảng 100 đơn vị/ngày, **kể cả cuối tuần**; truyền cho **mổ** dao động mạnh. Bài làm model riêng cho hai loại.
  - Tách bằng Prophet: xu hướng giảm qua các năm, **cuối tuần thấp hơn rõ**, ngày lễ thấp hơn, xuân và thu cao hơn.
  - **Dự trù cho mổ: 77% không được dùng**; dự trù cho điều trị: 34,3% không dùng. Bài chỉ ghi "dùng / không dùng", không rõ là tính theo số đơn hay số đơn vị. 92,6% đơn mổ và 69,4% đơn điều trị được gửi trước (đơn mổ thường gửi trước 1–3 ngày).
- **Feature:** thứ, tháng, năm; ngày lễ (số ngày nghỉ, 1–3 ngày trước và sau lễ); lượng dùng trung bình theo khoa và theo thứ; mục đích (mổ / điều trị); ngày gửi đơn và **lượng dự trù trong đơn**; các thành phần Prophet.
- **Kết quả:**
  - MAE: A 10,69, B 11,19, O 10,93, AB 5,91 (đơn vị/ngày). Bài không nói MAE này ứng với dự báo trước mấy ngày.
  - **Bảng so sánh trong phụ lục (`sun2021_supp.docx`, đọc 07/12/2026) — MAE (đơn vị/ngày) cho 4 nhóm máu A / B / O / AB:**
    - **XGBoost (bài đề xuất):** **10,69 / 11,19 / 10,93 / 5,91**
    - **LSTM:** 11,44 / 12,07 / 11,39 / 7,18
    - **Trung bình lịch sử:** **13,15 / 13,75 / 13,79 / 7,31**
    - **RF:** 13,75 / 15,94 / 15,14 / 7,71 · **ARIMA:** 13,94 / 16,16 / 15,58 / 7,44 · **Prophet:** 14,15 / 14,62 / 15,21 / 7,26 · **GBRT:** 14,23 / 15,13 / 14,72 / 7,45 · **HMM:** 15,29 / 18,23 / 16,86 / 7,91.
  - **Nhận xét bổ sung từ phụ lục:** **Trung bình lịch sử đơn giản thắng cả ARIMA, Prophet, RF, GBRT và HMM** trên cả 4 nhóm máu! Điều này gợi ý mạnh rằng các baseline (kể cả GBRT/RF) có thể không được đưa bộ feature phiếu dự trù HIS hoặc chưa được chỉnh tham số công bằng. Phụ lục cũng không ghi rõ cách chia train/test hay horizon.
  - **"Khoảng cảnh báo"**: cộng thêm một lượng cố định vào dự báo. Cộng 5 / 10 / 15 / 20 đơn vị thì đủ máu ở 72–83% / 83–93% / 90–98% / 94–99% số ngày, tùy nhóm máu. Phép tính "365 × 77,53%" trong bài gợi ý tập test dài 1 năm *(tự suy)*.
- **Nhận xét:**
  - **Lượng dự trù gửi trước** là feature có thật vào lúc dự báo, nếu dự báo không xa hơn thời gian gửi trước (1–3 ngày). Nếu dữ liệu bệnh viện có đơn dự trù thì nên thử.
  - Con số 77% dự trù cho mổ không dùng cùng hướng với bài Farrington (mục 4.B2): **lượng dự trù không phải lượng dùng**.
  - "Khoảng cảnh báo" cộng một số cố định chính là một cách thô để đặt theo phân vị; dự báo phân vị làm việc này có căn cứ hơn.
  - Đánh giá yếu: không rõ cách chia, không có baseline trong bài chính, không có horizon.

### 4.B6 Fanoodi, Malmir, Jahantigh (2019): ANN và ARIMA cho 8 nhóm tiểu cầu *(đọc toàn văn 07/12/2026)*

- *Reducing demand uncertainty in the platelet supply chain through artificial neural networks and ARIMA models.* Computers in Biology and Medicine 113: 103415. DOI `10.1016/j.compbiomed.2019.103415`.
- **Dữ liệu:** nhu cầu **theo ngày** trong **1.826 ngày** (2013–2018) của **8 nhóm tiểu cầu** (O+, O−, A+, A−, B+, B−, AB+, AB−) tại Trung tâm Truyền máu Zahedan (Iran). Dùng EViews cho ARIMA và MATLAB (bản 2016b) cho ANN.
- **Phương pháp:**
  - **ARMA (d = 0):** kiểm định ADF và Phillips–Perron bác bỏ nghiệm đơn vị cho cả 8 nhóm → chọn ARMA(1,1) cho 5 nhóm (O+, A−, B−, AB+, AB−), ARMA(4,4) cho O−, ARMA(5,3) cho A+, ARMA(2,2) cho B+.
  - **ANN (MLP 3 lớp, kích hoạt sigmoid / tuyến tính):** **13 biến đầu vào** gồm ngày hiện tại, 1–6 ngày trước, 1 tuần trước, 15, 30, 90, 120 và 365 ngày trước; số nơ-ron lớp ẩn tìm trong khoảng 2–15 (`(13:5..9:1)`).
- **Kết quả công bố (Bảng 5–7, so RMSE với trung bình truyền thống của trung tâm):**
  - ANN giảm RMSE từ **−38% (A+)** đến **−66% (O+)** (`RMSE 0,054–0,132` so với baseline `0,136–0,287`).
  - ARMA giảm RMSE từ **−27% (A+)** đến **−55% (O+)** (`RMSE 0,062–0,168`); chỉ ở B− thì ARMA (−50%) gần bằng ANN (−58%).
- **Phản biện nghiêm trọng (4 lỗi lớn phát hiện khi đọc toàn văn):**
  1. **Chọn tỷ lệ chia train/test theo kết quả (rò rỉ thông tin):** bài ghi thẳng tác giả đã thử nhiều tỷ lệ chia khác nhau và chọn tỷ lệ 70/30 vì mạng cho kết quả tốt hơn (chia 70/15/15 trong MATLAB — mặc định chia **ngẫu nhiên**, bài không hề nói chia theo thời gian!).
  2. **Rò rỉ / mơ hồ biến đầu vào #1:** liệt kê rõ "ngày hiện tại" trong 13 biến đầu vào để dự báo nhu cầu ngày mà không giải thích nhãn là ngày mai hay chính ngày hôm nay.
  3. **Thang đo chuẩn hóa mập mờ & ARMA không có tập test:** toàn bộ RMSE nằm ở mức `0,054–0,287` (chuẩn hóa về [0, 1] nhưng không công bố TB/SD gốc hay đơn vị thật); Bảng 5 thậm chí cộng thẳng giá trị RMSE (`+ 0.129`) vào cuối phương trình ARMA và không mô tả tách tập test cho ARMA.
  4. **Mức MLOps = Level 0:** làm thủ công trên EViews + MATLAB, không có mô phỏng tồn kho, không giám sát drift; chính tác giả thừa nhận kết quả chỉ khớp trung tâm Zahedan và không tổng quát được.

### 4.B7 Xie et al. (2025): các yếu tố ảnh hưởng nhu cầu máu ở Tô Châu

- *A quantitative analysis of the factors that influence clinical blood demand in the Suzhou area.* Scientific Reports (2025). Suzhou Blood Center, Trung Quốc. CC BY-NC-ND.
- **Không có số liệu nhu cầu.** Bài khảo sát **422 chuyên gia** truyền máu bằng phương pháp Delphi (03–04/2023), rồi dùng phân tích nhân tố để xếp 18 yếu tố thành 6 nhóm: môi trường, dân số, nguồn lực y tế, giường bệnh, truyền máu, thảm họa.
- Kết luận: nhóm "truyền máu" (gắn với số ca mổ) và "giường bệnh" là quan trọng nhất trong ngắn và trung hạn; nhóm thảm họa ít ảnh hưởng.
- **Nhận xét:** đây là ý kiến chuyên gia, không phải đo từ dữ liệu, và không nói gì về Tết hay ngày lễ. Chỉ dùng được để biện minh việc hỏi bệnh viện về số ca mổ và số giường.

### 4.B8 Abouee-Mehrizi, Mirjalili, Sarhangian (2022, POMS): đặt tiểu cầu thẳng từ feature

Đọc qua luận án tiến sĩ của Mirjalili (ĐH Toronto, 2022). Luận án ghi rõ chương 4 dựa trên bài POMS này. Các số dưới đây lấy từ luận án; bản in trên tạp chí có thể khác chút ít.

- **Dữ liệu:** 2 bệnh viện ở Hamilton (Canada), 2015–2017, đặt tiểu cầu từ Canadian Blood Services mỗi ngày. Bệnh viện nhỏ (HGH) dùng trung bình **5,4 đơn vị/ngày (SD 3,6)**, bệnh viện lớn (JH) **11,5 (SD 4,7)**. Cả hai đều **dao động mạnh hơn Poisson**, giống Zenodo (tài liệu 14, mục 1.1).
- **Dự báo khó:** hồi quy tuyến tính với **52 feature** (thứ, tháng, ngày lễ, lượng dùng tuần trước, số bệnh nhân có tiểu cầu thấp, số ca nhập viện…) chỉ giải thích được **tối đa 17% (HGH) và 32% (JH)** biến động trên dữ liệu ngoài mẫu (R²). Tác giả kết luận: dự báo rồi mới đặt hàng thì kết quả kém, nên phải **tính chi phí đặt hàng ngay khi học**.
- **Tuổi túi máu khi nhận không cố định:** túi đến bệnh viện còn 1–5 ngày dùng. Tuổi này phụ thuộc thứ trong tuần, tháng, và **cả số lượng đặt** (đặt nhiều thì dễ nhận túi cũ hơn).
- **Cách làm:** mức tồn kho cần có mỗi ngày (base-stock) = một hàm tuyến tính của feature. Hệ số được chọn để **chi phí hủy + chi phí đặt khẩn cấp** trên dữ liệu train nhỏ nhất. Có thêm bản "robust" chống trường hợp tuổi túi máu xấu nhất. Đây là cùng ý tưởng "học thẳng ra quyết định" với bài Liang (tài liệu 13), nhưng mô hình tuyến tính, dễ giải thích.
- **Đánh giá:** **train 2015–2016, test 2017**, theo thời gian. Dùng 25 feature. Mô phỏng lại cả tuổi túi máu khi đổi số lượng đặt.
- **Kết quả** (so với thực tế năm 2017 của bệnh viện):
  - HGH, tỷ lệ chi phí c = 2: số lượng đặt giảm 5%, **tỷ lệ đặt khẩn cấp 13,9% → 2,54%** (−82%), **tỷ lệ hủy 8,7% → 4,05%** (−53%).
  - JH: đặt khẩn cấp giảm 99%, hủy giảm 93% (từ 8,48% và 2,28%).
  - So với các cách khác ở HGH, c = 1: chi phí thấp hơn 20% so với base-stock cố định, 6% so với **dự báo bằng Lasso rồi mới đặt**, 9% so với quy hoạch động tốt nhất. Khi c = 6, hai cách sau lại tốt hơn (10% và 5%).
  - **Thêm feature (52 thay vì 25) không chắc giúp** trên dữ liệu test. Chỉ dùng feature thứ trong tuần thì cách "dự báo rồi đặt" ngang cách của tác giả.
  - Chi phí ngoài mẫu cao hơn trong mẫu rất nhiều (tới 87% khi c = 6): học trên quá khứ dễ "quá khớp".
- **Nhận xét cho khóa luận:**
  - Đây là bằng chứng gần nhất cho câu hỏi "dự báo rồi đặt" hay "học thẳng ra quyết định": thắng khi chi phí thiếu không quá cao, nhưng **không thắng chắc**, và khác biệt nhỏ khi ít feature.
  - Bệnh viện nhỏ dùng khoảng 5 đơn vị/ngày mà R² chỉ 17%: dự báo tiểu cầu theo ngày ở quy mô một bệnh viện **khó về bản chất**, không phải do model kém.
  - Tỷ lệ đặt khẩn cấp là một metric nên ghi lại nếu bệnh viện có dữ liệu.

### 4.B9 Oliveira & Reis (2020): tổng quan hệ thống các chuỗi thời gian hiến và truyền máu

- São Paulo Medical Journal 138(1). Tổng quan hệ thống theo PRISMA, bài đăng 2005–2018: từ 1.814 bài còn **13 bài**, phần lớn ở châu Âu và Bắc Mỹ, chuỗi dài 1–61 năm.
- **Không phải bài về model dự báo:** các bài trong tổng quan chủ yếu mô tả xu hướng và đặc điểm người hiến/người nhận.
- Kết quả chính:
  - Xu hướng chung: **nhu cầu truyền tăng, lượng hiến giảm**, chủ yếu do dân số già. Người từ 65 tuổi trở lên nhận khoảng 43–59% số lần truyền (tùy nước).
  - **Mùa vụ:** lượng hiến giảm vào tuần có ngày lễ (giống Malaysia, tài liệu 14). Các chuỗi truyền máu trong tổng quan **không thấy mùa vụ**.
  - Nguyên nhân tăng nhu cầu hay được nêu: thêm ca mổ, bệnh tim mạch, ung thư.
- **Nhận xét:** ít giá trị cho phần phương pháp. Dùng được ở phần mở đầu khóa luận (vì sao nhu cầu máu cần dự báo) và để nói rằng ngày lễ ảnh hưởng **phía cung** rõ hơn phía cầu, trong khi Zenodo cho thấy Tết ảnh hưởng cả phía cầu.

### 4.B10 Mirjalili et al. (2022, Transfusion): bản cho người làm truyền máu của bài POMS

- *A data-driven approach to determine daily platelet order quantities at hospitals.* Transfusion 62(10): 2048–2056. DOI 10.1111/trf.17080. Đọc toàn văn từ 04/12/2026 (chưa đọc phụ lục).
- Cùng nhóm, cùng dữ liệu, cùng cách làm với bài POMS (mục 4.B8), viết cho người đọc ngành truyền máu. Dữ liệu từ cơ sở dữ liệu TRUST của McMaster: mỗi dòng là **một túi**, có thời điểm hiến, giao, xử lý cuối cùng, và mã bệnh nhân nối sang dữ liệu lâm sàng.
- **Định nghĩa đáng chú ý:** dữ liệu không ghi đơn nào là đặt khẩn cấp, nên tác giả **coi túi giao ngoài khung 8h–16h là khẩn cấp**. Tác giả cho rằng cách này đánh giá thấp số đơn khẩn cấp thật.
- **Feature:** 52 feature thuộc 6 nhóm, trong đó 23 cờ ngày trong tuần, tháng và **ngày lễ (tính cả 1 ngày trước và 2 ngày sau lễ)**. Ở HGH, **thứ trong tuần và ngày lễ / trước ngày lễ** là feature mạnh nhất; ở JH là lượng dùng trung bình tuần trước. Feature từng bệnh nhân và số bệnh nhân đang nằm viện có sức dự báo thấp.
- **Kết quả** (train 2015–2016, test 2017; chi phí khẩn cấp = chi phí hủy, c = 1):

| Bệnh viện | Hủy: thực tế → model | Thiếu (đặt khẩn cấp): thực tế → model |
|---|---|---|
| HGH (TB 5,2 đơn vị/ngày năm 2017) | 8,67% → **2,54%** | 13,86% → **4,01%** |
| JH (TB 11,8 đơn vị/ngày) | 2,28% → **0,05%** | 8,48% → **0,44%** |

- So với cách "đặt bù lên một mức cố định" không dùng feature, model dùng feature tốt hơn rõ. Chi phí khẩn cấp càng cao thì model càng kém trên dữ liệu test; dùng ít feature thì ổn định hơn.
- **Code mẫu công khai** (Python, dữ liệu mô phỏng): `github.com/mhdmjli/Data-driven_Platelet_Inventory_Management`.
- **Đối chiếu với luận án:** con số khác chút ít giữa hai bản (ví dụ HGH, c = 1: luận án ghi khẩn cấp 4,21% và hủy 2,44%; bài này ghi 4,01% và 2,54%). Có thể do khác lần chạy mô phỏng; chưa rõ.
- **Scoping review (mục 4.B4) chép sai:** ghi "hủy 4,01% → 2,54%, thiếu 0,44% → 0,05%". Thật ra 4,01% là mức thiếu của model ở HGH, 2,54% là mức hủy của model ở HGH, còn 0,44% và 0,05% là của JH. → Khi trích số liệu, phải đọc bài gốc, không chép từ bài tổng quan.
- **Nhận xét cho khóa luận:** cách định nghĩa "đơn khẩn cấp" theo giờ giao, và cờ "trước/sau ngày lễ", có thể dùng lại nếu dữ liệu bệnh viện có giờ giao từng túi.

### 4.B11 Li et al. (2023, Transfusion Medicine Reviews): tổng quan phân tích 7 nghiên cứu dự báo & cung máu *(đọc toàn văn 07/12/2026)*

- `Li N., Pham T., Cheng C., …, Goel R. (2023), "Blood Demand Forecasting and Supply Management: An Analytical Assessment of Key Studies Utilizing Novel Computational Techniques", Transfusion Medicine Reviews 37: 150768, DOI 10.1016/j.tmrv.2023.150768.` Đồng tác giả gồm nhóm Hamilton (`Li 2021`), Stanford, và nhóm `Dalhousie` (`Quinn 2019`), `McGill`, `Harvard`, `Johns Hopkins`, `Mayo Clinic`.
- **Phạm vi:** Rà soát các bài 2016–03/2023 về dự báo nhu cầu và quản lý tồn kho đa chế phẩm (hồng cầu, tiểu cầu, huyết tương), tuyển chọn **7 công trình tiêu biểu**: Guan 2017 (tiểu cầu), `Li/Arnold 2022` (hồng cầu), Mirjalili 2022 (tiểu cầu), Turkulainen 2022 (hồng cầu tự động chọn model), Schilling 2022 (tiểu cầu), `Elmir 2023` (chuỗi cung ứng ở `Algeria`, tăng thu máu 11%, giảm hủy 20%), và `Li/Zeller 2022` (huyết tương dưỡng bệnh COVID-19 đa trung tâm Canada dùng `REDCap` + quy hoạch nguyên hỗn hợp).
- **So sánh kiến trúc 1 giai đoạn vs 2 giai đoạn:**
  - **1 giai đoạn** (Guan, Mirjalili — học thẳng lượng đặt): chỉ phù hợp khi nhu cầu ổn định, sai số thấp, thời gian giao ngắn.
  - **2 giai đoạn** (dự báo nhu cầu tách riêng khỏi tối ưu tồn kho): dễ mở rộng hơn, tái sử dụng được kết quả dự báo cho quy hoạch nguồn lực, giường bệnh và nhiều chế phẩm khác nhau (khớp kiến trúc tách tầng của `bloodcast`).
- **Năm khoảng trống toàn ngành mà bài chỉ ra (khớp trực tiếp với khóa luận MLOps):**
  1. **Thiếu độ bền chuẩn lâm sàng để triển khai thật:** rào cản nằm ở chất lượng dữ liệu, tích hợp hệ thống sẵn có, kháng cự tổ chức và nguồn lực CNTT — hầu hết chỉ thử trên 1 chế phẩm tại 1 bệnh viện.
  2. **Bài toán chi phí–lợi ích so với chuỗi thời gian đơn giản:** tác giả cảnh báo chi phí hạ tầng dữ liệu/CNTT và nhân sự ML lớn có thể không vượt trội so với model chuỗi thời gian gọn nhẹ → **củng cố trực tiếp triết lý chọn bộ công cụ gọn đúng cỡ và luôn chạy baseline thống kê (ETS, MA7)**.
  3. **Thiếu thước đo bất đối xứng đặc thù ngân hàng máu:** phê phán RMSE/MAPE và kêu gọi hàm phạt có trọng số theo hạn dùng, thiếu hụt và quá tồn → khớp Pinball loss + đường đánh đổi tồn kho của khóa luận.
  4. **Cần mô hình hóa bất định trước cú sốc đột biến** (dịch bệnh, thảm họa) thay vì chỉ tin dữ liệu lịch sử tĩnh.
  5. **Bỏ sót nhóm máu ABO/Rh, tương thích truyền chéo và bảo mật dữ liệu bệnh nhân.**
- **Phản biện phương pháp của bài tổng quan:** Tóm tắt ghi tìm trên `PubMed` và `Web of Science`, nhưng mục Phương pháp lại ghi `PubMed` (78 bài) và `MDPI` (3 bài) dùng toán tử `OR`; 7 bài chọn cuối mang tính tường thuật theo đồng thuận 2 tác giả (trong đó có 2 bài của chính tác giả đầu).

### 4.B12 Nguyễn Lê Tường & Nguyễn Văn Hợp (2025, `Springer` — Việt Nam): mô hình lai GPR–SARIMA *(chỉ đọc tóm tắt)*

- `Nguyen L.-T., Nguyen V.-H. (2025), "Gaussian Process Regression and Seasonal Autoregressive Integrated Moving Average Approach for Dynamic Hybrid Blood Prediction Model", ICRESM 2024, EAI/Springer Innovations in Communication and Computing, pp. 375–392, DOI 10.1007/978-3-031-90629-9_23.` Tác giả tại ĐH Sư phạm Kỹ thuật TP.HCM và **ĐH Quốc tế — ĐHQG-HCM**.
- **Tóm tắt:** Kết hợp GPR (xử lý phi tuyến) và SARIMA (xử lý mùa vụ) dự báo nhu cầu đặt chế phẩm máu từ bệnh viện, xuất kèm khoảng bất định; báo cáo **MAPE = 2,72%**. Tài liệu tham khảo dẫn thẳng Thông tư `26/2013/TT-BYT` và tình trạng thiếu hụt ngân hàng máu tại Việt Nam.
- **Nhận xét:** Chỉ tiếp cận được tóm tắt (sách hội nghị ngoài gói thư viện), chưa rõ quy mô, độ hạt dữ liệu (ngày hay tháng/tổng vùng mà MAPE thấp tới 2,72%) và chưa thấy phần vận hành MLOps; dùng làm dẫn chứng bối cảnh nghiên cứu trong nước tại Chương 1–2.

---

## 5. Bảng tổng hợp

| Bài | Nơi | Dữ liệu | Model / phương pháp | Đánh giá | Kết quả chính |
|---|---|---|---|---|---|
| P1 Bertsimas & Kallus | Châu Âu (bán lẻ DVD) | Tuần, ~20.000 cửa hàng | Trọng số kNN / kernel / CART / RF | **150 tuần theo thời gian** | P = 0,88 |
| P2 Oroojlooyjadid | Bán lẻ (Pentaho) | 13.170 dòng, 24 ngành | DNN loss = chi phí | 75/25, chọn mạng trên test | KNN, RF tệ hơn DNN 15–16% |
| P3 Elmachtoub & Grigas | Giả lập | Đường đi ngắn nhất, danh mục đầu tư | SPO+ (model tuyến tính) | Tập test giả lập 10.000 mẫu | Có lợi khi model sai dạng; chỉ cho hàm mục tiêu tuyến tính |
| Z Liang 2026 | Nam Ninh (Trung Quốc) | Ngày, tiểu cầu một bệnh viện, 2016–2019 | kNN / KR / CART / RF theo trọng số; DNN loss = chi phí | Bài: 80/20 theo thời gian (gói code: ngẫu nhiên 70/30) | Chi phí thấp hơn SAA khoảng 5–19%, thấp hơn MD tới 53% |
| P4–P5 Luo & Chen | Thành Đô (Trung Quốc) | 2020: giả định; 2021: lượng giao tiểu cầu cho Bệnh viện Tây Hoa 2010–2017 (chỉ để chọn phân phối) | Model tồn kho giải tích | Ví dụ số | Bổ sung khẩn cấp và dùng thay có lợi |
| P6 Abolghasemi | 4 bệnh viện (không nêu nước) | Mô phỏng từ phân phối khớp dữ liệu thật | LightGBM / MLP học bắt chước lời giải tối ưu | 90/10 theo thời gian, rolling origin | Chi phí chỉ hơn tối ưu 2%, nhanh hơn khoảng 8.500 lần |
| B1 Turkulainen | Phần Lan, Hà Lan | Tuần, hồng cầu | 14 model + tự động chọn | Cửa sổ trượt 3 năm | AUTO-12 MAPE 4,33%; khác biệt không có ý nghĩa thống kê |
| B2 Farrington | London | Yêu cầu tiểu cầu | XGBoost + chính sách xuất | Theo thời gian (test 2017) | AUROC 0,74; hủy −14% |
| B3 Abouee-Mehrizi | Hamilton | Ngày, tiểu cầu, 1 bệnh viện | MDP + ADP, feature chỉ có thứ | Train 2015–16, test 2017 (hạn dùng mô phỏng) | So với thực tế: hủy −57%, thiếu −66%; (s, S) đơn giản cũng giảm phần lớn |
| B4 Maynard | Tổng quan | 93 bài | | | Hiếm bài dùng thật, hiếm công bố code |
| B5 Sun | Bắc Kinh | Ngày, hồng cầu theo nhóm máu, 2014–2017 | XGBoost + Prophet, có lượng dự trù | Không rõ | MAE 5,9–11,2; 77% dự trù cho mổ không dùng |
| B6 Fanoodi | Zahedan (Iran) | Ngày, 8 loại tiểu cầu | ANN, ARIMA | Không rõ | Tốt hơn cách đang dùng (không có số) |
| B7 Xie | Tô Châu | Khảo sát 422 chuyên gia | Delphi + phân tích nhân tố | | 6 nhóm yếu tố |
| B8 Abouee-Mehrizi (POMS) | Hamilton | Ngày, tiểu cầu, 2 bệnh viện | Base-stock tuyến tính học theo chi phí | **Train 2015–16, test 2017** | Hủy −53%, đặt khẩn cấp −82% (HGH); hơn Lasso-rồi-đặt 6% khi c = 1, thua khi c = 6 |
| B9 Oliveira & Reis | Tổng quan | 13 bài | | | Nhu cầu tăng, hiến giảm; hiến giảm dịp lễ |
| B10 Mirjalili (Transfusion) | Hamilton | Như B8 | Như B8 | Train 2015–16, test 2017 | HGH: hủy 8,67% → 2,54%, thiếu 13,86% → 4,01% |

---

## 6. Những điều rút ra (thêm vào tài liệu 13, mục 5)

**Về bài Liang và dataset Zenodo**
- Phương pháp của bài Liang là **ghép hai phương pháp có sẵn** (Bertsimas & Kallus; Oroojlooyjadid et al.) với hàm chi phí 2 loại nhu cầu của chính nhóm tác giả. Phần đóng góp mới nằm ở hàm chi phí và ở việc áp dụng cho máu.
- Hai bài gốc làm tốt hơn bài Liang ở chỗ có feature lịch sử nhu cầu. Bài Liang ghi đánh giá theo thời gian (80/20), nhưng gói code Zenodo lại chia ngẫu nhiên, nên số trong bài không tái lập được. Khi dùng dataset Zenodo, khóa luận có thể **làm lại đúng cách**: thêm lag, rolling-origin, so với SAA và với "dự báo rồi đặt" có dùng feature.
- Các cách "dự báo rồi đặt" mà bài Liang so chỉ có MD (không feature) và hồi quy tuyến tính LR, LLR; không có cách dự báo phi tuyến (ví dụ random forest dự báo phân vị rồi đặt). Con số "giảm tới 53,25%" là so với MD, nên nói quá lợi ích của cách làm mới (mục 2.1).

**Về dự báo và quyết định**
- Lý thuyết (Elmachtoub & Grigas) và thực tế (Aachen, tài liệu 13) cùng cho thấy: model chính xác hơn chưa chắc ra quyết định tốt hơn. Khóa luận nên báo cáo **cả** sai số dự báo **lẫn** chi phí hoặc tỷ lệ hủy/thiếu trong mô phỏng.
- Bài POMS 2022 (B8) là phép so trực tiếp "dự báo rồi đặt" với "học thẳng ra quyết định" trên dữ liệu tiểu cầu theo ngày, đánh giá theo thời gian: học thẳng thắng ít (6%) khi chi phí thiếu thấp, thua khi chi phí thiếu cao, và ngang nhau khi chỉ dùng feature thứ trong tuần. Nếu khóa luận làm phần quyết định thì nên dùng "dự báo rồi đặt" làm baseline bắt buộc.
- Phía tồn kho có những yếu tố quan trọng ngang dự báo: tuổi túi máu khi nhận (B3), túi bị trả về (B2), dùng thay giữa các loại (P5).

**Về MLOps**
- Tự động chọn model theo sai số gần đây (B1) cho kết quả ngang model tốt nhất, và chỉ thắng rõ khi chuỗi đổi hành vi kéo dài. Đây là bằng chứng độc lập cho kết quả v3 của repo.
- Scoping review (B4) xác nhận khoảng trống: rất ít hệ thống dự báo máu được đưa vào dùng, được giám sát, hay công bố code.

---

## 7. Chưa đọc được / chưa chắc chắn

- ~~Toàn văn Liang 2026 và phụ lục EC chưa có~~: đã đọc cả bản in chính thức IEEE TEM 73 (2026) và phụ lục EC (`liang2026_tem_ec.docx`, 07/12/2026). Đã giải mã MD (đặt cố định 110–119 đơn vị), phần cung hụt θ ∈ [−22,95; 0], SHAP = 0 ở 1 năm (chứng minh bài chia thời gian tháng 10–12 khác hẳn Zenodo chia ngẫu nhiên 70/30), và phát hiện thêm nhu cầu cấp cứu trong EC.5.4 (TB 0,82) lệch với Zenodo `All16-19` (TB 1,19).
- ~~Nguồn dữ liệu Zenodo là Thành Đô / Tây Hoa~~: sai, bài ghi một bệnh viện ở Nam Ninh (mục 3.P4–P5).
- **Bài Liang (còn bỏ ngỏ):** vẫn chưa rõ dữ liệu cung hụt θ gốc lấy từ đâu (không có trong zip), vì sao nhu cầu cấp cứu trong EC.5.4 lệch với Zenodo `All16-19`, và vì sao cuối tuần ở bệnh viện này không giảm.
- **Bài Quinn 2019 (*Transfusion*, DOI `10.1111/trf.15272`):** đã đọc tóm tắt trên ProQuest (07/12/2026; thư viện không có toàn văn *Transfusion*). Tóm tắt đã đủ xác nhận cơ chế cốt lõi (thuật toán nhúng Cerner dùng tồn kho + lịch sử + nhóm ABO + chỉ số thiếu máu; giảm tồn kho 401,7 → 309,0 và hết hạn 19,1 → 8,1 túi/tháng).
- **Bài Mirjalili 2022 (Transfusion):** chưa đọc phụ lục (danh sách 52 feature, cách chỉnh tham số).
- **Bài POMS 2022:** đọc qua luận án, chưa đối chiếu với bản in trên tạp chí. Chưa đọc chương 5–6 của luận án (hồng cầu, quy hoạch động).
- **Kopach et al. 2008**, **Blake 2009** và các bài tồn kho cổ điển trong danh sách tham khảo của Liang: chưa đọc.
- **Bài B3:** bảng 4 đọc từ PDF chuyển thành văn bản (các số trong phần chữ của bài tính lại được từ bảng); chưa xem bảng gốc dạng ảnh.
- ~~Bài B5 (Sun) chưa đọc phụ lục~~: đã đọc `sun2021_supp.docx` (07/12/2026) — đã có bảng MAE 8 model; vẫn không rõ cách chia và horizon.
- ~~Bài B6 (Fanoodi) chưa có toàn văn~~: đã đọc toàn văn `fanoodi2019_cbm.pdf` (07/12/2026) — phát hiện 4 lỗi nghiêm trọng về chọn tỷ lệ chia 70/30 theo kết quả, đầu vào "ngày hiện tại", thang chuẩn hóa ẩn và ARMA không có tập test.
- **Bài P2:** con số chi phí của từng phương pháp trên dữ liệu thật không ghép chắc chắn được (đoạn văn có 5 số cho 4 tên).
- Danh sách tham khảo của Liang lấy từ Crossref; chưa đối chiếu với bản in.
