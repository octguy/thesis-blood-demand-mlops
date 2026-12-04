# Tổng quan dataset Zenodo và các bài báo về dự báo nhu cầu máu

> Tài liệu tham khảo cho phần "Dữ liệu" và "Nghiên cứu liên quan" của khóa luận (03/12/2026).
> Nguồn: dataset Zenodo [10.5281/zenodo.14651033](https://zenodo.org/records/14651033) (đọc file và code, **không chạy code của tác giả**) và 10 bài báo (danh sách ở mục 1).
> Số liệu dataset do script [`notebooks/05_eda_zenodo.py`](../../notebooks/05_eda_zenodo.py) tính, đọc thẳng từ file zip gốc. Chỉ mô tả dữ liệu, không train model, không chọn gì trên năm 2019.
> Quy ước: số không ghi chú là **số do bài báo công bố**. Số có ghi *(tự tính)* là do mình tính lại. Câu bắt đầu bằng **Nhận xét:** là đánh giá của mình, bài báo không nói vậy.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–12 không nhắc lại, xem lại phần đầu các tài liệu đó.

### Nghiệp vụ máu và y tế
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ELISA | Enzyme-Linked Immunosorbent Assay | Xét nghiệm sàng lọc bệnh lây qua máu trước khi cho dùng túi máu |
| Outdating | | Đơn vị máu hết hạn phải hủy; với tiểu cầu là nguồn hao hụt chính |

### Dữ liệu
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ACF | Autocorrelation function | Mức giống nhau giữa chuỗi và chính nó lùi k ngày; ACF lag 1 = 0,55 nghĩa là hôm qua cao thì hôm nay cũng hay cao |
| ADF | Augmented Dickey–Fuller | Kiểm định xem chuỗi có dừng không (trung bình và dao động không trôi theo thời gian) |
| Backcasting | | Đoán ngược giá trị quá khứ bị thiếu: đảo chuỗi theo thời gian rồi "dự báo" về phía trước |
| Box-Cox | | Phép biến đổi (giống lấy log) giúp chuỗi bớt lệch và dao động đều hơn trước khi đưa vào model |
| Granularity | | Độ chi tiết theo thời gian của dữ liệu: theo ngày, tuần hay tháng |
| Kalman smoothing | | Cách điền giá trị thiếu bằng một mô hình của chuỗi, dùng cả điểm trước và sau chỗ thiếu |
| Outlier / Additive outlier | | Ngoại lai: giá trị bất thường; additive outlier là một điểm lệch đơn lẻ, sau đó chuỗi trở lại bình thường |
| Poisson / Overdispersed | | Poisson là phân phối của số đếm, có phương sai bằng trung bình; overdispersed là phương sai lớn hơn trung bình nhiều, tức nhu cầu dao động mạnh hơn Poisson |
| SD / CV | Standard deviation / Coefficient of variation | SD là mức dao động quanh trung bình; CV = SD chia trung bình, để so độ dao động giữa các chuỗi có quy mô khác nhau |

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ANN / MLP | Artificial Neural Network / Multi-layer perceptron | Mạng neural gồm nhiều lớp nút nối với nhau; MLP là dạng cơ bản nhất |
| ARMA / AUTOREG | Autoregressive moving average / Autoregression | Họ ARIMA nhưng không lấy sai phân; AUTOREG là hồi quy trên chính các giá trị quá khứ |
| Gini | | Thước đo độ "lẫn lộn" của một nhóm, cây quyết định dùng để chọn cách chia nhánh |
| Hybrid model | | Ghép 2 model, thường model thống kê lo phần chính rồi model ML dự báo phần dư |
| Kernel / Kernel regression / Kernel Ridge | | Dự báo bằng trung bình có trọng số của các điểm quá khứ, điểm càng gần càng nặng ký; kernel đều: mọi điểm trong một bán kính nặng như nhau |
| LASSO | Least Absolute Shrinkage and Selection Operator | Hồi quy tuyến tính có phạt đẩy nhiều hệ số về 0, nên vừa dự báo vừa tự chọn biến |
| MMSE | Minimum mean squared error | Chọn hệ số sao cho sai số bình phương trung bình nhỏ nhất |
| NNAR / GRNN / ELM | Neural network autoregression / General regression neural network / Extreme learning machine | Ba loại mạng neural nhỏ cho chuỗi thời gian: NNAR lấy các lag làm đầu vào; GRNN gần như trung bình có trọng số theo khoảng cách; ELM chọn ngẫu nhiên lớp ẩn và chỉ học lớp ra |
| Optimizer / Adam | | Thuật toán cập nhật trọng số khi train; Adam là optimizer phổ biến nhất |
| Predict-then-optimize / Decision-focused learning | | Hai cách ra quyết định: dự báo nhu cầu trước rồi mới tính số đặt, hoặc train model thẳng theo chi phí của quyết định |
| Prescriptive analytics | | Phân tích "nên làm gì": đưa thẳng ra quyết định (đặt bao nhiêu) thay vì chỉ dự báo nhu cầu |
| Random Forest / RF | | Nhiều cây quyết định, mỗi cây học trên một mẫu ngẫu nhiên, rồi lấy trung bình |
| Seasonal ESM | Seasonal exponential smoothing | Làm mượt hàm mũ có thành phần mùa vụ, cùng họ với ETS |
| Sigmoid / ReLU | | Hàm kích hoạt: biến đổi đầu ra của mỗi nút trong mạng neural |
| SLSQP | Sequential least squares programming | Một thuật toán tối ưu số có sẵn trong thư viện scipy |
| STL | Seasonal-Trend decomposition using Loess | Tách chuỗi thành 3 phần: mùa vụ + xu hướng + phần dư |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| AIC / BIC | Akaike / Bayesian information criterion | Điểm để chọn model: thưởng model khớp dữ liệu, phạt model nhiều tham số |
| Grid search | | Thử mọi tổ hợp tham số trong một lưới cho trước và chọn tổ hợp tốt nhất |
| K-fold / Blocked cross-validation | | K-fold chia dữ liệu thành K phần, lần lượt lấy 1 phần làm validation; blocked giữ mỗi phần là một đoạn thời gian liền nhau |
| Kruskal–Wallis / Dunn | | Kiểm định so sánh sai số của nhiều model mà không cần giả định phân phối chuẩn; Dunn so từng cặp model |
| Out-of-sample | | Đánh giá trên dữ liệu model chưa thấy lúc train |
| P-value | | Xác suất thấy kết quả như vậy nếu thật ra không có khác biệt; dưới 0,05 thường coi là khác biệt có ý nghĩa thống kê |

### Công cụ và hạ tầng — Tên công cụ
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Keras | | Thư viện deep learning viết bằng Python, chạy trên TensorFlow |
| SAS | | Phần mềm thống kê thương mại |

### Học thuật và tài liệu tham khảo
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| AAM | Author accepted manuscript | Bản thảo đã được tạp chí chấp nhận, tác giả được phép đăng công khai |
| IEEE / TEM | Institute of Electrical and Electronics Engineers / Transactions on Engineering Management | IEEE là hiệp hội kỹ thuật lớn; TEM là một tạp chí của IEEE về quản lý kỹ thuật |
| OpenAlex / Semantic Scholar | | Cơ sở dữ liệu bài báo học thuật miễn phí, có API tra tác giả, tạp chí và tóm tắt |
| ORA | Oxford Research Archive | Kho lưu bài báo của ĐH Oxford |
| PMID / Europe PMC | PubMed ID | PMID là mã bài trên PubMed; Europe PMC là kho bài báo y sinh châu Âu, có API lấy toàn văn |
| TL;DR | Too long; didn't read | Phần tóm tắt cho người không có thời gian đọc hết |

---

## 0. Đọc nhanh (TL;DR)

1. **Dataset Zenodo** là dữ liệu kèm bài báo *Blood Procurement With Prescriptive Analytics and Deep-Learning Method* (IEEE Transactions on Engineering Management, 2026). *Sửa 04/12/2026 sau khi đọc toàn văn (bản AAM):* dữ liệu là nhu cầu tiểu cầu thật của **một bệnh viện ở Nam Ninh** (tây nam Trung Quốc), lấy từ hồ sơ của trung tâm máu khu vực Nam Ninh. Bản trước của mục này dựa vào tóm tắt bài báo nên ghi "một trung tâm máu khu vực, không phải một bệnh viện như doc 03 từng ghi"; doc 03 gọi là bệnh viện mới đúng. Tên bệnh viện không được công bố. Chi tiết toàn văn ở [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1.
2. **Hình dạng:** 1.460 ngày (01/01/2016 → 31/12/2019, thiếu đúng ngày 01/03/2019), 28 cột: 7 cột thứ, 3 cột thời tiết, 12 cột tháng, 4 cột năm (đều 0/1 trừ nhiệt độ), và 2 cột nhu cầu `D1` (cấp cứu) và `D2` (thường). Không có giá trị rỗng.
3. **Cột thứ bị đặt tên lệch 1 ngày** (cột "Monday" thật ra là Chủ nhật). Đã xác nhận trực tiếp bằng cột ngày `日期` có sẵn trong 2 file phụ.
4. **Nhu cầu:** tổng trung bình 69,6 đơn vị/ngày (SD 21,9). `D1` rất nhỏ (0,92/ngày, **56% số ngày bằng 0**, chỉ chiếm 1,3% tổng). **Tăng mạnh theo năm:** 57,9 (2016) → 82,6 (2019), tức +43%.
5. **Gần như không có mùa vụ theo thứ** (65,8 đến 74,3/ngày; cuối tuần không thấp). Khác hẳn dữ liệu bệnh viện ở các bài khác, nơi cuối tuần giảm 28–42%, dù đây cũng là một bệnh viện (lý do chưa rõ, xem 2.5). **Tết Nguyên Đán làm nhu cầu giảm khoảng một nửa.** Thời tiết gần như không liên quan (tương quan −0,09; ngày mưa và ngày khô như nhau).
6. **Các file train/test trong gói Zenodo chia ngẫu nhiên 70/30, không theo thời gian:** ngày test rải khắp mọi tháng của mọi năm, xen giữa các ngày train (xem 2.6). *Sửa 04/12/2026:* **bài báo lại ghi chia theo thời gian 80/20** (20% cuối làm test); gói code và bài không khớp nhau. Code cũng **không có feature lag** và dùng thời tiết **của chính ngày cần dự báo**. Bài báo cũng không có feature lag; bài không nói thời tiết là số thực tế hay số dự báo.
7. **Hàm chi phí** trong code: thiếu `D1` phạt 1.000/đơn vị, thiếu `D2` phạt 500, dư phạt 200. Đây là bài toán **newsvendor một kỳ**: không mang tồn kho sang hôm sau, không có hạn dùng.
8. **Code đi kèm không tái lập được:** thiếu file đầu vào, chỉ số cột không khớp file, và có ít nhất 2 chỗ trông như lỗi (2.7.5).
9. **Các bài báo khác:** những bài mạnh nhất (Stanford, Aachen, McMaster RBC) đều **đánh giá bằng mô phỏng tồn kho**, không chỉ bằng MAE. Kết quả: tỷ lệ hủy giảm từ khoảng 10–11% xuống 3–5%, thiếu giảm từ 7% xuống 2%. Ở Stanford và Aachen, **lượng dùng tuần trước** nằm trong nhóm feature mạnh nhất (Stanford: ngang với số bệnh nhân một khoa), cùng với **thứ trong tuần**; Motamedi (Canada) cũng giữ lại cả hai.
10. **Model phức tạp không thắng chắc:** LSTM chỉ ngang LASSO (Aachen), ngang STL + XGBoost (McMaster), và có lúc thua Prophet (Motamedi). ARIMA thắng ANN ở 6/8 nhóm máu (Shiraz). KNN thắng trên chuỗi tháng ngắn (Ghana). **Model dự báo chính xác hơn chưa chắc cho chi phí tồn kho thấp hơn** (Aachen: RNN sai số lớn hơn LASSO nhưng chi phí thấp hơn).
11. **Lỗi phương pháp hay gặp:** dùng tập test để chọn biến (McMaster RBC), không có tập test riêng (Taiwan, NHS Anh), chia ngẫu nhiên (gói code Zenodo), bảng số tự mâu thuẫn (Motamedi, Shiraz). Khóa luận nên tránh và có thể chỉ ra các lỗi này.
12. **Granularity:** 6 bài dùng dữ liệu ngày, 2 bài dùng tháng (Shiraz, Ghana), 1 bài dùng khối 4 tuần (NHS Anh). Xem bảng tổng hợp ở mục 4.

---

## 1. Đã đọc những gì

| # | Bài | Đọc được | Nguồn đã đọc |
|---|---|---|---|
| Z | Liang, Xia, Wang, Luo, Chen (2026), IEEE TEM: bài gốc của dataset Zenodo | **Toàn văn bản AAM** (từ 04/12/2026, xem [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1). Trước đó chỉ có tóm tắt và metadata | AAM do nhóm tải từ kho Birmingham; OpenAlex, Semantic Scholar; file zip Zenodo |
| A | Guan et al. (2017), PNAS: Stanford, tiểu cầu | Toàn văn | Europe PMC (PMC5664553) |
| B | Motamedi et al. (2024), PLOS ONE: Canada, tiểu cầu | Toàn văn (arXiv v2 + bảng của bản PLOS) | arXiv 2101.02305, Europe PMC (PMC11037532) |
| C | Li, Chiang, Down, Heddle (2021), Operations Research for Health Care: Canada, hồng cầu + đặt hàng | Toàn văn (arXiv) | arXiv 2008.07486 |
| D | Schilling et al. (2022), JMIR Medical Informatics: Aachen (Đức), tiểu cầu | Toàn văn | Europe PMC (PMC8848235) |
| E | Shih & Rajendran (2019), J. Healthcare Engineering: Đài Loan | Toàn văn | Europe PMC (PMC6766103). **PubMed 31636879 chính là bài này** |
| F | Sarvestani et al. (2022), Scientific Reports: Shiraz (Iran), theo nhóm máu | Toàn văn | Europe PMC (PMC9767396) |
| G | Twumasi & Twumasi (2022), Int. J. of Forecasting: Ghana | Toàn văn (PDF) | Kho ORA của Oxford |
| H | Nandi, Roberts, Nandi (2020), Transfusion: NHS Anh | Toàn văn | Europe PMC (PMC7079144) |
| I | Luo & Chen (2020), J. Operational Research Society: 2 loại nhu cầu | Ở đây chỉ tóm tắt; **toàn văn đọc ở [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md)**, mục 3.P4–P5 | OpenAlex, Semantic Scholar |

Bài I được đưa vào vì là bài trước đó của 2 trong 5 tác giả bài Z, và bài Z có trích dẫn nó.

---

## 2. Dataset Zenodo 14651033

### 2.1 Nguồn gốc

| Mục | Nội dung |
|---|---|
| Bản ghi Zenodo | *Blood Procurement with Prescriptive Analytics and Deep Learning Method*, đăng 15/01/2025, CC BY 4.0, 1 file `data+code.zip` (82.823 byte). Trang Zenodo không có mô tả, từ khóa hay liên kết tới bài báo |
| Bài báo gốc | Liang X., Xia Y., Wang X., Luo Z., Chen X. (2026). *Blood Procurement With Prescriptive Analytics and Deep-Learning Method.* **IEEE Transactions on Engineering Management** 73: 3640–3653. DOI [10.1109/TEM.2026.3695109](https://doi.org/10.1109/TEM.2026.3695109). Có trên mạng từ 20/05/2026 |
| Tác giả | Liang, Luo, Chen: ĐH Khoa học và Công nghệ Điện tử Trung Quốc (UESTC, Thành Đô). Xia: Georgia State University (Mỹ). Wang: University of Birmingham (Anh). Kinh phí: Quỹ Khoa học Xã hội Quốc gia Trung Quốc |
| Dữ liệu từ đâu | **Một bệnh viện ở Nam Ninh** (tây nam Trung Quốc), 2016–2019, 1.460 ngày, số liệu lấy từ hồ sơ của trung tâm máu khu vực Nam Ninh (trung tâm cấp máu cho 54 bệnh viện); có cho phép của trung tâm; chỉ dùng số tổng theo ngày. Tên bệnh viện không công bố. Nguồn: toàn văn bản AAM, đọc 04/12/2026 ([tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1). *Lịch sử:* tóm tắt bài chỉ ghi "một trung tâm máu khu vực" nên bản đầu của tài liệu này ghi vậy; ngày 04/12 có gợi ý Thành Đô / Bệnh viện Tây Hoa từ bài Luo & Chen 2021, nay đã biết là **sai**. Code có chú thích và tên cột gốc tiếng Trung (`星期一`, `最高温`, `是否有雨`...), nhiệt độ từ −1 đến 37°C |

**Bài báo nói gì (tóm tắt, diễn đạt lại; toàn văn xem [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1):**
- Tiểu cầu là ví dụ điển hình cho tồn kho máu: nguồn cung thất thường, nhu cầu gồm 2 loại, **cấp cứu được ưu tiên hơn thường**.
- Cách 1, **prescriptive analytics**: một model "học cục bộ" (local learning) kết hợp tối ưu hóa, **dự báo thẳng số lượng cần đặt** từ nhu cầu cũ và các feature, không qua bước dự báo nhu cầu.
- Cách 2, **deep learning**: một mạng neural học từ nhu cầu cũ và feature, **xuất ra luôn số lượng đặt**.
- Cả hai được so với "các phương pháp truyền thống" trên dữ liệu thật, đánh giá ngoài mẫu (out-of-sample) nhiều năm.
- Kết luận (chỉ định tính, không có số): cả hai tốt hơn cách truyền thống. Prescriptive analytics bền hơn khi ít dữ liệu. Mạng neural tiết kiệm chi phí hơn khi lịch sử dài ra. Kết quả giữ nguyên khi đổi tham số chi phí. Chọn feature ảnh hưởng nhiều đến kết quả.
- ~~Không đọc được: giai đoạn dữ liệu trong bài, hạn dùng, lead time, bảng kết quả, tên các benchmark.~~ Đã có trong toàn văn ([tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1): một kỳ, không hạn dùng; 4 benchmark "truyền thống"; bảng chi phí cho dữ liệu 1, 2, 3, 4 năm.

**Bài trước đó (I) của Luo & Chen (2020):** mô hình toán (không dùng dữ liệu thật) cho bệnh viện đặt máu và trung tâm máu thu gom, với nhu cầu chia **cấp cứu (ngẫu nhiên, ưu tiên cao)** và **thường (xác định, ưu tiên thấp)**, có bổ sung khẩn giữa kỳ. Kết luận: khi nhu cầu cấp cứu ít biến động, bệnh viện nên đặt đủ từ trước; khi biến động mạnh, bổ sung khẩn cho cả hai loại có lợi cho bệnh viện. Phối hợp giữa hai bên giúp cả chuỗi cùng có lợi. Đây là nguồn gốc của cách chia `D1` / `D2` trong dataset.

### 2.2 Nội dung file zip

| File | Dòng × cột | Là gì |
|---|---|---|
| `All16-19_feature+demand.csv` | 1.460 × 28 | **File chính**: toàn bộ 2016–2019, không có cột ngày |
| `All17-19_…`, `All18-19_…`, `All2019_…` | 1.094 × 28, 729 × 26, 364 × 25 | Các đoạn con của file chính. **Giống hệt file chính ở 100% dòng** (tự tính). `All17-19` và `All2019` có thêm cột ngày `日期` |
| `Year16-19Train/Test_…` | 1.022 / 438 × 33 | Chia train/test cho cửa sổ 2016–2019; có 5 cột thêm (2.6) |
| `Year17-19Train/Test_…` | 766 / 328 × 27 | Cửa sổ 2017–2019 |
| `Year18-19Train/Test_…` | 511 / 218 × 26 | Cửa sổ 2018–2019 |
| `Year2019Train/Test_…` | 255 / 109 × 24 | Cửa sổ chỉ năm 2019 |
| `CART.py`, `kNN.py`, `kR.py`, `RF.py` | | Prescriptive analytics với 4 cách tính trọng số (2.7) |
| `DNN.py` (2.020 dòng) | | Mạng neural xuất thẳng số lượng đặt, kèm các benchmark |
| `feature selection.py` | | Chọn feature bằng random forest |

Các file `Year*` không có dòng tiêu đề. Đếm bằng `wc -l` sẽ lệch 1 dòng vì file không kết thúc bằng dấu xuống dòng, nên số trên được đếm bằng pandas.

### 2.3 Các cột

| Nhóm | Cột | Kiểu | Ghi chú |
|---|---|---|---|
| Thứ trong tuần | `Monday` … `Sunday` | 0/1 | **Tên lệch 1 ngày**: cột `Monday` là Chủ nhật, `Tuesday` là thứ Hai… (2.4) |
| Thời tiết | `MaxTemp`, `MinTemp` | số nguyên, °C | Cao nhất 5 → 37 (TB 26,6), thấp nhất −1 → 28 (TB 18,9). Là thời tiết **thực tế của chính ngày đó** |
| | `rainy` | 0/1 | 45,5% số ngày có mưa |
| Tháng | `January` … `December` | 0/1 | |
| Năm | `Y2016` … `Y2019` | 0/1 | |
| Nhu cầu | `D1` | số nguyên | Nhu cầu **cấp cứu** (ưu tiên). Xác định bằng hàm chi phí trong code (doc 03, mục 3.6) |
| | `D2` | số nguyên | Nhu cầu **thường** |

Đơn vị của `D1`/`D2` không được ghi (túi, đơn vị điều trị hay đơn vị người lớn). Code cộng thẳng `D1 + D2` thành tổng nhu cầu.

### 2.4 Ngày tháng

- Hai file `All17-19` và `All2019` có cột ngày thật. So với cột thứ ghi trong file, **mọi dòng đều lệch đúng +1 ngày** (tự tính): ngày 01/01/2017 là Chủ nhật nhưng file ghi `Monday = 1`. Doc 07 đã phát hiện lỗi này bằng suy luận; giờ đã có bằng chứng trực tiếp.
- **Thiếu đúng 1 ngày: 01/03/2019**, xác nhận ở cả 2 file có cột ngày.
- Dựng lại ngày cho file chính (01/01/2016 → 31/12/2019, bỏ 01/03/2019): khớp thứ (đã sửa lệch), tháng và năm ở **1.460/1.460 dòng**.
- Hệ quả: model nào học theo tên cột (ví dụ "thứ Hai") sẽ hiểu sai ngày, nhưng con số vẫn đúng vì chỉ là đổi tên. **Nhận xét:** lỗi này không ảnh hưởng kết quả của tác giả, nhưng mọi phân tích "theo thứ" phải sửa tên trước.

### 2.5 Đặc điểm nhu cầu (tự tính trên 1.460 ngày)

**Thống kê chung** (đơn vị/ngày):

| Chuỗi | TB | SD | Min | P5 | Trung vị | P95 | Max | var/mean | CV | Ngày = 0 |
|---|---|---|---|---|---|---|---|---|---|---|
| `D1` cấp cứu | 0,92 | 1,48 | 0 | 0 | 0 | 4 | 12 | 2,37 | 1,60 | 55,9% |
| `D2` thường | 68,70 | 21,64 | 2 | 38 | 67 | 104 | 207 | 6,81 | 0,31 | 0% |
| Tổng | 69,63 | 21,85 | 2 | 38 | 68 | 105 | 208 | 6,86 | 0,31 | 0% |

- `D1` chiếm **1,33%** tổng nhu cầu. Số ngày theo giá trị `D1`: 0 → 816 ngày, 1 → 316, 2 → 166, 3 → 70, 4 và 5 → 32 mỗi loại, ≥ 6 → 28 ngày.
- Cả hai chuỗi đều **overdispersed** (phương sai lớn hơn trung bình: 2,4 lần với `D1`, 6,8 lần với `D2`), nên phân phối Poisson không mô tả đúng.

**Xu hướng theo năm** (mạnh nhất trong dữ liệu):

| Năm | `D1` TB | `D2` TB | Tổng TB | Tổng SD |
|---|---|---|---|---|
| 2016 | 0,63 | 57,23 | 57,86 | 19,97 |
| 2017 | 0,68 | 65,40 | 66,08 | 16,91 |
| 2018 | 1,16 | 70,90 | 72,06 | 18,26 |
| 2019 | 1,22 | 81,35 | 82,57 | 23,88 |

Tổng tăng khoảng 13%/năm. `D1` gần gấp đôi từ 2016 đến 2019. **Nhận xét:** một model không bắt được xu hướng sẽ dự báo thấp có hệ thống ở năm cuối.

**Theo thứ thật trong tuần** (đã sửa lệch): T2 65,8 · T3 67,4 · T4 69,6 · **T5 74,3** · T6 72,6 · T7 69,6 · CN 68,1. Chênh lệch giữa thứ cao nhất và thấp nhất chỉ khoảng 13%; **cuối tuần không thấp hơn ngày thường**. So với Stanford (ngày thường 38,4 vs cuối tuần 27,8) hay Hamilton (21,2 vs 12,4), mẫu hình này khác hẳn. Bản đầu tài liệu này cho rằng vì vậy dữ liệu hợp với một trung tâm máu hơn là một bệnh viện. *Sửa 04/12/2026:* toàn văn bài ghi đây là **một bệnh viện**, nên lập luận đó sai. Vì sao bệnh viện này cuối tuần không giảm thì **chưa rõ**: có thể số liệu là lượng ghi ở trung tâm máu (lượng giao / lượng đặt), không phải lượng truyền; cũng có thể do cách vận hành bệnh viện ở Trung Quốc.

**Theo tháng** (tổng TB): T1 69,4 · **T2 58,7** (thấp nhất, Tết) · T3 77,6 · T4 74,6 · T5 68,3 · T6 66,7 · **T7 62,8** · T8 69,2 · T9 67,5 · T10 67,4 · T11 74,1 · **T12 78,5** (cao nhất). Một phần chênh lệch giữa các tháng là do xu hướng tăng trong năm.

**Ngày lễ** (dùng lịch nghỉ trong [`configs/holidays_cn.yaml`](../../configs/holidays_cn.yaml), so với các ngày không lễ cùng thứ, cùng năm):

| Đợt nghỉ | 2016 | 2017 | 2018 | 2019 |
|---|---|---|---|---|
| Tết Nguyên Đán (7 ngày) | 26,7 vs 58,5 | 35,4 vs 66,7 | 37,6 vs 72,7 | 44,9 vs 83,3 |
| Quốc khánh (7–8 ngày) | 52,1 vs 58,0 | 54,4 vs 66,3 | 55,0 vs 72,4 | 63,6 vs 82,9 |
| Lao động (3–4 ngày) | 73,7 vs 55,8 | 64,7 vs 64,0 | 81,7 vs 71,0 | 74,0 vs 85,5 |

Tết làm nhu cầu **giảm 46–54%**, Quốc khánh giảm 10–24%, còn nghỉ Lao động không có hướng rõ ràng. Dataset **không có cột ngày lễ**, nên model của tác giả không biết Tết (chỉ có cột tháng 2).

**Ngay trước Tết** (7 ngày trước kỳ nghỉ, so với trung bình cả năm theo cùng thứ): 2016 là 79,4 vs 57,8, có ngày 175 (04/02); 2019 là 98,9 vs 82,6, có ngày 188 (02/02); nhưng 2017 (70,9 vs 66,1) và 2018 (69,4 vs 72,1) không tăng rõ. Hai trong 8 ngày cao nhất cả 4 năm nằm ngay trước Tết. Có dấu hiệu dự trữ trước kỳ nghỉ dài, nhưng không đều giữa các năm.

**Tự tương quan (ACF) của tổng:** lag 1 = 0,55; lag 2 = 0,45; lag 7 = 0,32; lag 14 = 0,25; lag 28 = 0,15; lag 364 = 0,17. Sau khi trừ trung bình từng năm (bỏ ảnh hưởng của xu hướng tăng): lag 1 = 0,46, lag 7 = 0,18, lag 364 = 0,08. Tức là con số 0,17 ở lag 364 chủ yếu do xu hướng, **không phải mùa vụ theo năm**; còn hôm qua vẫn là thông tin mạnh nhất để đoán hôm nay. **Nhận xét:** code của tác giả không dùng feature lag nào (2.7), tức là bỏ qua tín hiệu mạnh nhất có trong dữ liệu.

**Thời tiết:** tương quan với tổng nhu cầu −0,09 (nhiệt độ cao nhất), −0,08 (thấp nhất), +0,03 (mưa). Trung bình ngày mưa 70,3, ngày khô 69,1. **Thời tiết gần như không có giá trị dự báo** trong dữ liệu này.

**Ngày bất thường:**
- Thấp nhất: 23/06/2017 = **2** và 09/03/2019 = **4**. Cả hai không phải ngày lễ, có thể là lỗi ghi chép hoặc sự cố. Ngày 09/03/2019 cách ngày bị thiếu (01/03/2019) đúng 8 ngày. Các ngày 3–6 còn lại đều rơi vào Tết.
- Cao nhất: 05/12/2019 = 208, 15/12/2019 = 207, 06/07/2017 = 205, gấp khoảng 3 lần trung bình. Tháng 12/2019 có nhiều ngày rất cao.
- Tác giả không nói có làm sạch ngoại lai hay không.

### 2.6 Tác giả chia train/test thế nào

> *Sửa 04/12/2026:* mục này nói về **các file train/test trong gói Zenodo**. Toàn văn bài báo ghi cách khác: **chia theo thời gian, 80% đầu train, 20% cuối test**, và 5-fold cross-validation trong tập train ([tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1). Không rõ vì sao gói code khác bài.

Ghép từng dòng của các file `Year*Train/Test` về ngày thật bằng (thứ, tháng, năm, thời tiết, `D1`, `D2`). Ghép được 100% dòng, train và test không trùng nhau, và gộp lại đúng bằng toàn bộ cửa sổ.

| Cửa sổ | Train | Test | Ngày test thuộc các năm | Số tháng có ngày test |
|---|---|---|---|---|
| 2016–2019 | 1.022 | 438 (30,0%) | 2016: 121 · 2017: 100 · 2018: 116 · 2019: 101 | 48/48 |
| 2017–2019 | 766 | 328 (30,0%) | 2017: 117 · 2018: 100 · 2019: 111 | 36/36 |
| 2018–2019 | 511 | 218 (29,9%) | 2018: 116 · 2019: 102 | 24/24 |
| 2019 | 255 | 109 (29,9%) | 2019: 109 | 12/12 |

- Đây là **chia ngẫu nhiên 70/30**, không phải chia theo thời gian. Bằng chứng: nếu chọn ngẫu nhiên 30% số ngày làm test thì khoảng 0,7² ≈ 49% ngày test sẽ có cả hôm trước và hôm sau thuộc train; dữ liệu cho đúng 214/438 = 48,9%. (Số dòng test là phần nguyên của 0,3·n, ví dụ 109 của 364, nên không phải đúng hàm `train_test_split` của scikit-learn, vốn làm tròn lên thành 110. Không rõ tác giả dùng công cụ gì.)
- Khoảng một nửa số ngày test (214/438 ở cửa sổ 2016–2019) có **cả hôm trước lẫn hôm sau nằm trong tập train**.
- **Nhận xét:** model được học trên những ngày ngay trước và ngay sau ngày cần đoán, và biết mức nhu cầu của từng năm qua cột năm. Trong thực tế, lúc đặt hàng không ai có những thông tin đó. Kết quả "ngoài mẫu" của bài vì vậy **lạc quan hơn** một dự báo thật. Đây chính là lỗi "chia ngẫu nhiên chuỗi thời gian" mà doc 03 (mục 4.1) dặn tránh.
- "4 cửa sổ" (2016–19, 2017–19, 2018–19, 2019) dùng để trả lời câu "lịch sử dài hơn thì tốt hơn không": **đã xác nhận** bằng toàn văn (bảng 4–7 của bài là dữ liệu 1, 2, 3, 4 năm).

**5 cột thêm** trong `Year16-19` (tự tính):
- 4 cột 0/1 là **quý**: tháng 1–3, 4–6, 7–9, 10–12. Đây là quý theo lịch, không phải mùa khí hậu.
- 1 cột số = **(MaxTemp + MinTemp)/2**, đúng ở 1.022/1.022 dòng.

### 2.7 Code của tác giả làm gì

Chỉ đọc code, không chạy.

#### 2.7.1 Hàm chi phí (giống nhau ở mọi file)

```python
def compare(a, b, c, c1, c2, c3):      # a = D1, b = D2, c = số đặt Q
    if c < a:          cost = c1 * (a - c)          # thiếu cả cấp cứu: 1000 / đơn vị
    elif c <= a + b:   cost = c2 * (a + b - c)      # đủ cấp cứu, thiếu thường: 500 / đơn vị
    else:              cost = c3 * (c - a - b)      # dư: 200 / đơn vị
```

- Mỗi ngày được tính **độc lập**: đặt `Q` sáng nay, cuối ngày hết hàng thì phạt thiếu, còn thừa thì phạt dư rồi coi như bỏ. **Không có tồn kho mang sang hôm sau, không có hạn dùng, không có lead time.** Đây là newsvendor một kỳ.
- Vì cấp cứu được đáp ứng trước, thiếu chỉ rơi vào `D2`, trừ khi `Q < D1`.
- **Chỗ lạ:** khi `Q < D1`, code chỉ phạt phần thiếu cấp cứu, còn toàn bộ `D2` bị thiếu thì **không bị phạt**. Vì `D1` thường bằng 0–1, trường hợp này gần như không xảy ra, nhưng về mặt công thức là sai.
- Với chi phí này, nếu chỉ xét `D2` thì mức đặt tối ưu là **phân vị 500/(500+200) ≈ 0,714** của phân phối nhu cầu (critical ratio, xem doc 08). Đặt bằng trung bình dự báo là chưa tối ưu.

#### 2.7.2 Prescriptive analytics: `CART.py`, `kNN.py`, `kR.py`, `RF.py`

Ý tưởng chung (giống phương pháp của Bertsimas & Kallus, "From predictive to prescriptive analytics"; code không ghi nguồn, nhưng bài Liang có trích dẫn bài này và công thức trọng số trùng khớp, xem [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 3.P1):
1. Với mỗi ngày cần quyết định, tìm các **ngày trong quá khứ "giống" nó** theo feature (cùng thứ, cùng tháng, thời tiết gần giống…).
2. Gán trọng số cho các ngày giống đó.
3. Chọn `Q` sao cho **chi phí trung bình có trọng số** trên các ngày đó là nhỏ nhất (giải bằng `scipy.optimize.minimize`, phương pháp SLSQP, bắt đầu từ `Q = 1`).

Các cách định nghĩa "giống":

| File | Cách chọn ngày giống | Tham số |
|---|---|---|
| `CART.py` | Cùng **lá** của một cây quyết định (`DecisionTreeClassifier`, gini, độ sâu 5, nhãn là tổng nhu cầu) | Dùng một tập con feature cố định |
| `kNN.py` | **K = 20** ngày gần nhất theo khoảng cách | Khoảng cách đọc từ file `16-19featureSelectionDistance_Category.xlsx` **không có trong zip** |
| `kR.py` | Mọi ngày có khoảng cách ≤ **hN = 2,017** (kernel đều) | Cùng file khoảng cách bị thiếu |
| `RF.py` | Trung bình trọng số của **7 cây với độ sâu 1 đến 7** | Chỉ dùng 3 feature thời tiết (cột 7–9); lặp chi phí thiếu `D2` từ 360 đến 500 (bước 10) để **phân tích độ nhạy** |

Ví dụ dễ hiểu: hôm nay là thứ Năm tháng 12, trời khô, 20°C. Lấy 20 ngày quá khứ giống nhất. Thử từng mức đặt `Q`: với mỗi ngày giống, tính chi phí nếu đã đặt `Q` vào hôm đó. Chọn `Q` có chi phí trung bình thấp nhất. Không có bước "dự báo nhu cầu là bao nhiêu".

#### 2.7.3 Deep learning: `DNN.py`

- Mạng nhiều lớp ẩn, kích hoạt sigmoid (lớp đầu có thể dùng ReLU), **đầu ra là số lượng đặt `Q`**. Một số cấu hình kích thước có trong code: `[input, 5, 8, 3, 1]`, `[input, 10, 30, 10, 1]`, `[input, 25, 50, 15, 1]`.
- **Loss = chính hàm chi phí ở 2.7.1** (trung bình trên batch) + L2 với hệ số 0,01. Optimizer Adam, learning rate 0,01 giảm 0,98 sau mỗi 10.000 bước, batch 128.
- Kiểu "học thẳng ra quyết định" (end-to-end) này được gọi là **decision-focused learning**. Tên tham số trong code (`eil`, `rQ`, `clusters`, `larry_test`, `cp`/`ch`) giống code của Oroojlooyjadid, Snyder & Takáč, *Applying deep learning to the newsvendor problem*. Gói code Zenodo không ghi nguồn (bài Liang có trích dẫn bài này trong danh sách tham khảo), nhưng đã **xác nhận**: `DNN.py` sửa lại từ code công khai `oroojlooy/newsvendor`, xem [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 3.P2.
- Benchmark có trong file:
  - **`run_normal`: luôn đặt `Q = 78`** mỗi ngày. Nhiều khả năng mô phỏng "cách làm hiện tại", nhưng code không nói rõ.
  - **Predict-then-optimize:** RandomForest (200 cây), CART tăng cường (3 cây nối tiếp), KNN, Kernel Ridge dự báo `D1` và `D2` riêng, rồi **đặt đúng bằng tổng dự báo** (tức đặt bằng trung bình).
- **Nhận xét:** đặt bằng trung bình dự báo bỏ qua chênh lệch giữa phạt thiếu (500) và phạt dư (200), nên các benchmark này bị thiệt sẵn. Một benchmark công bằng phải đặt ở phân vị 0,714, ví dụ quantile regression hoặc dự báo phân vị như repo đang làm ở doc 08.

#### 2.7.4 Chọn feature: `feature selection.py`

- `SelectFromModel(RandomForestClassifier(), max_features=22)` trên file **chỉ năm 2019**, nhãn là tổng nhu cầu, chia ngẫu nhiên 70/30 (`random_state=1`).
- 22 feature ứng viên: 7 thứ, 3 thời tiết, 12 tháng. **Không có feature lag, không có ngày lễ.**
- Có import LightGBM và SHAP nhưng không dùng.

#### 2.7.5 Vì sao không tái lập được

1. `kNN.py`, `kR.py` đọc file `16-19featureSelectionDistance_Category.xlsx`, không có trong zip.
2. `DNN.py` đọc `C:\Users\lenovo\Desktop\DNN_DATA\0909Train.csv` / `0909Test.csv`, không có trong zip.
3. Chỉ số cột của nhãn không thống nhất: `CART.py` lấy cột 25, 26; `kNN.py` cột 24, 25; `RF.py` và `DNN.py` cột 31, 32. Với file `Year16-19` (33 cột), chỉ 31, 32 mới đúng là `D1`, `D2`. Cột 25, 26 là `Y2019` và cột quý đầu tiên.
4. `RF.py`: danh sách `w_final` khai báo ngoài vòng lặp các ngày test và cứ thế cộng dồn. Trọng số của ngày test thứ n là trung bình **trọng số của mọi ngày test trước đó**, trông như lỗi.
5. `DNN.py`: tập validation = `train[1000:]`, tức **một phần của chính tập train**, nên không phải validation độc lập.
6. Code chỉ tính chi phí trên **tập train có trọng số**. Phần tính chi phí trên tập test cho CART/kNN/kR/RF bị tắt (để trong chú thích) hoặc không có.

**Nhận xét:** các con số trong bài báo không thể tái tạo chỉ từ gói Zenodo. Khi trích dẫn, chỉ nên dùng dữ liệu, không nên so trực tiếp với số trong bài.

### 2.8 Assumptions (giả định) của dataset và bài

| Giả định | Nói rõ hay ngầm | Có hợp lý không |
|---|---|---|
| Nhu cầu = số đã cấp (không có nhu cầu bị từ chối do hết hàng) | Ngầm | Nếu có ngày hết hàng thì số ghi được thấp hơn nhu cầu thật (censored demand, doc 08) |
| Hai loại nhu cầu, cấp cứu được phục vụ trước | Nói rõ (tóm tắt + code) | Hợp lý về nghiệp vụ |
| Mỗi ngày độc lập, không tồn kho, không hạn dùng | Nói rõ trong bài (newsvendor một kỳ; bài tự nêu là hạn chế) | Không thực tế với tiểu cầu (hạn 5–7 ngày); các bài A, C, D đều mô phỏng tồn kho nhiều ngày |
| Thời tiết của ngày cần dự báo đã biết khi đặt hàng | Ngầm (feature dùng thời tiết thực tế cùng ngày) | Lúc đặt hàng chỉ có dự báo thời tiết; dù vậy thời tiết gần như không ảnh hưởng (2.5) |
| Các ngày có thể xáo trộn (chia ngẫu nhiên) | Ngầm, chỉ ở gói code (bài ghi chia theo thời gian) | Sai với chuỗi thời gian có xu hướng và tự tương quan 0,55 |
| Chi phí 1000 / 500 / 200 | Nói rõ (code); bài dùng 10 / 5 / 2 nhân dân tệ, cùng tỷ lệ, và thử thêm nhiều bộ tham số | Bài ghi lấy từ ý kiến người quản lý bệnh viện; `RF.py` thử chi phí thiếu thường từ 360 đến 500 |
| `D1 + D2` cộng được với nhau (cùng đơn vị) | Ngầm | Chưa kiểm chứng được |

### 2.9 Ý nghĩa cho khóa luận

- Đây vẫn là **dữ liệu nhu cầu tiểu cầu thật, theo ngày, 4 năm, công khai, có giấy phép**: hiếm có. Phù hợp làm dữ liệu công khai để xây và kiểm thử pipeline.
- Khi viết báo cáo nên ghi: (1) nguồn là một bệnh viện ở Nam Ninh (Trung Quốc), số liệu từ hồ sơ trung tâm máu khu vực (tài liệu 15, mục 2.1); (2) đã sửa tên cột thứ; (3) đã chia theo thời gian (gói code của tác giả chia ngẫu nhiên, dù bài ghi chia theo thời gian); (4) có xu hướng tăng mạnh và tác động lớn của Tết; (5) không so được trực tiếp với số trong bài gốc.
- Vì `D1` có 56% số ngày bằng 0 và chỉ chiếm 1,3% tổng, dự báo riêng `D1` khó và có thể không đáng công.
- Dù là dữ liệu một bệnh viện, nó **khác dữ liệu bệnh viện ở các bài khác**: cuối tuần không giảm. Kết luận rút ra từ nó (ví dụ "thứ trong tuần không quan trọng") chưa chắc đúng ở bệnh viện khác. *(Sửa 04/12/2026: bản đầu ghi khác biệt này là do "quy mô trung tâm máu"; toàn văn bài cho thấy đây là một bệnh viện, xem 2.5.)*

---

## 3. Các bài báo khác

### 3.A Guan et al. (2017), PNAS: Stanford, tiểu cầu

- **Trích dẫn:** Guan L., Tian X., Gombar S., Zemek A.J., Krishnan G., Scott R., Narasimhan B., Tibshirani R.J., Pham T.D. *Big data modeling to predict platelet usage and minimize wastage in a tertiary care system.* PNAS 114(43): 11368–11373. DOI 10.1073/pnas.1714097114.
- **Bối cảnh:** Stanford Blood Center cấp toàn bộ tiểu cầu cho 2 bệnh viện Stanford. Tiểu cầu gạn tách mất 2 ngày xét nghiệm, nên **chỉ còn dùng được 3 ngày**. Quyết định mỗi ngày i là **thu gom bao nhiêu** để dùng cho ngày i+3. Cách làm hiện tại: đặt theo **trung vị lượng dùng mỗi ngày**, tỷ lệ hủy lịch sử 10,3%.
- **Dữ liệu:** EHR của bệnh viện, 01/01/2013 → 01/06/2015 (29 tháng, 880 ngày), khoảng 30.000 lượt truyền tiểu cầu, khoảng 3.200 đơn vị bị hủy. Trung bình **35,4 đơn vị/ngày (SD 9,2)**; ngày thường 38,4, cuối tuần 27,8.
- **Feature (43):**
  - 9 xét nghiệm công thức máu, mỗi cái là số bệnh nhân có giá trị bất thường, trung bình 7 ngày trước (ví dụ PLT < 150 K/μL, HGB < 9,0 g/dL).
  - Census của 26 khoa/phòng trong ngày.
  - **Lượng dùng tuần trước**.
  - Thứ trong tuần.
- **Phương pháp:** hồi quy tuyến tính có phạt L1 (giống LASSO), nhưng **không tối thiểu sai số dự báo mà tối thiểu số đơn vị bị hủy** khi đem dự báo đi đặt hàng. Ràng buộc: cuối ngày luôn còn **ít nhất c₀ = 30 đơn vị tươi**. Bài toán lồi, giải bằng `lpSolve` trong R.
- **Đánh giá:** train 200 ngày đầu, **refit mỗi 7 ngày** (expanding window), mô phỏng tồn kho cho ngày 201–880.
- **Kết quả:**

| Chỉ số | Thực tế (giai đoạn kiểm định) | Model (mô phỏng) |
|---|---|---|
| Tỷ lệ hủy | 10,5% | **3,2%** |
| Đơn vị hủy/năm | ~1.400 | ~430 |
| Ngày thiếu hàng | không báo cáo | **0** |
| Tồn cuối ngày thấp nhất | | 10 đơn vị |

  Tiết kiệm khoảng 950 đơn vị/năm. Ngoại suy cho toàn nước Mỹ: khoảng 80 triệu USD/năm. 35/43 hệ số khác 0; mạnh nhất là lượng dùng tuần trước (4,51) và census khoa H1 (4,75); thứ Sáu −3,14.
- **Hạn chế** (bài nói): không có dữ liệu của bệnh viện nhi (khoảng 30% số truyền). **Nhận xét:**
  - **Không báo cáo bất kỳ sai số dự báo nào** (MAE, RMSE…), chỉ báo cáo kết quả tồn kho.
  - Mô phỏng hồi cứu, chưa chạy thật.
  - Không mô hình hóa nhu cầu bị từ chối.
  - Không có cách đặt hàng nào khác (ví dụ trung vị) được mô phỏng để so sánh.
  - Bài có nhiều chỗ số không khớp nhau: hệ số 4,21 hay 4,51; ~950 hay 1.400 − 430 = 970 đơn vị; SD 9,2 hay 4,53.
- **Bài học:** đánh giá bằng **tỷ lệ hủy và số ngày thiếu trong mô phỏng tồn kho** thuyết phục hơn MAE. Có thể **huấn luyện thẳng theo chi phí** thay vì theo sai số. Lượng dùng tuần trước là feature số 1.

### 3.B Motamedi et al. (2024), PLOS ONE: Hamilton (Canada), tiểu cầu

- **Trích dẫn:** Motamedi M., Dawson J., Li N., Down D.G., Heddle N.M. *Demand forecasting for platelet usage: From univariate time series to multivariable models.* PLOS ONE 19(4): e0297391 (2024). arXiv 2101.02305.
- **Bối cảnh:** Canadian Blood Services cấp tiểu cầu cho 4 bệnh viện ở Hamilton, gộp thành 1 chuỗi. Đặt hôm trước, nhận hôm sau; thiếu thì đặt khẩn trong ngày với giá cao hơn. Hạn dùng 5 ngày, sau 09/2017 là 7 ngày. Bệnh viện hủy khoảng 9%/năm (~400.000 USD); đơn khẩn chiếm 14%.
- **Dữ liệu:** 2010–2018, 61.377 lượt truyền cho 47.496 bệnh nhân. **Theo ngày**, trung bình **17,90 (SD 7,05)**; ngày thường 21,20, cuối tuần 12,37. Hơn 100 biến gốc, LASSO chọn ra **29 biến** (bảng dưới).
- **Phương pháp:** ARIMA (auto_arima, p=5, q=2), Prophet (đơn biến); LASSO, Random Forest, LSTM (đa biến). Dự báo **1 ngày tới**.
- **Đánh giá:** **rolling-origin**, test năm 2018. Cửa sổ train 2 năm hoặc 8 năm; train lại mỗi 1, 7, 30 hoặc 90 ngày. Metric: RMSE, MAE, MAPE, SMAPE.
- **29 biến LASSO chọn:**
  - 14 biến "số bệnh nhân có xét nghiệm bất thường" (ALP, MPV, hematocrit, PO2, creatinine, INR, MCH, MCHC, Hb, MCV, **PLT**, RDW, WBC, ALC).
  - 5 biến census (Nội tổng quát, Huyết học, ICU, Phẫu thuật tim mạch, Nhi).
  - 7 biến thứ.
  - Lượng dùng tuần trước, hôm qua, số nhận hôm qua.

  Hệ số lớn nhất: thứ Sáu −0,39, thứ Bảy −0,31, `abnormal_plt` 0,23, tuần trước 0,12.
- **Kết quả chính (Bảng 3, train lại mỗi ngày, cửa sổ 2 năm):**

| Model | RMSE | MAE | MAPE % | SMAPE % |
|---|---|---|---|---|
| ARIMA | 6,7 | 7,37 | 19,46 | 21,37 |
| **Prophet** | **4,20** | **4,20** | **18,52** | 19,05 |
| LASSO | 4,88 | 4,88 | 19,66 | **18,92** |
| Random Forest | 4,59 | 4,59 | 19,49 | 20,23 |
| LSTM | 4,31 | 4,54 | 19,4 | 19,23 |

  - Train lại thưa hơn thì sai số tăng mạnh: MAPE khoảng 26–37% khi train lại mỗi 7–90 ngày.
  - Có 8 năm dữ liệu thì ARIMA cải thiện nhiều nhất. Kết luận của bài: **đủ dữ liệu thì model đơn biến đơn giản là đủ**; ít dữ liệu thì model đa biến tốt hơn.
- **Hạn chế:** không bắt được đỉnh nhu cầu, có thể dự báo thấp nghiêm trọng; LSTM khó giải thích; chưa có chính sách đặt hàng. **Nhận xét:**
  - Bảng 3 có nhiều ô **RMSE < MAE**, điều không thể xảy ra (ví dụ ARIMA 6,7 < 7,37). Đã kiểm tra **bản PLOS ONE vẫn giữ nguyên các ô này**.
  - Khi train lại mỗi ngày, mỗi lần chỉ dự báo 1 điểm, nên RMSE = MAE là đúng về toán; nhưng LSTM và ARIMA vẫn có RMSE ≠ MAE.
  - Bảng cho thấy Prophet tốt nhất ở dòng 1 ngày, trái với kết luận "đa biến tốt hơn khi ít dữ liệu".
  - Không rõ LASSO chọn biến có dùng dữ liệu 2018 hay không, nếu có là leakage.
- **Bài học:** so sánh với nhiều tần suất train lại là một thí nghiệm MLOps hay (gần với câu hỏi "khi nào train lại" của khóa luận). Kiểm tra số trong bảng trước khi trích dẫn.

### 3.C Li, Chiang, Down, Heddle (2021), Operations Research for Health Care: Hamilton, hồng cầu + đặt hàng

- **Trích dẫn:** Li N., Chiang F., Down D.G., Heddle N.M. *A decision integration strategy for short-term demand forecasting and ordering for red blood cell components.* Oper. Res. Health Care 29: 100290 (2021). arXiv 2008.07486.
- **Bối cảnh:** 4 bệnh viện ở Hamilton.
  - Nhân viên đếm kho thứ Hai–thứ Bảy lúc 16 giờ, so với **mức tồn cố định đặt theo kinh nghiệm**, rồi fax đơn tới CBS; hàng tới sáng hôm sau. Đơn khẩn (STAT) mất 2–3 giờ.
  - Ở bệnh viện lớn nhất (MUMC), tổng mức tồn mục tiêu gấp **8 lần** nhu cầu trung bình ngày của bệnh viện đó.
  - 31,8% ngày giao có đơn STAT (2012–2015); số ngày tồn năm 2018 là 12,33.
- **Dữ liệu:** CSDL TRUST, 2008–2018, 369.481 lượt truyền hồng cầu cho 60.141 bệnh nhân. Gộp theo ngày, hơn 200 biến (xét nghiệm bất thường, nhóm máu, tuổi máu, tỷ lệ hết hạn…). Trung bình **93 đơn vị/ngày** (SD 27). Train 2008–2017, test 2018.
  - Bỏ biến thiếu > 70%; xét nghiệm bị thiếu coi như bình thường.
- **Phương pháp dự báo:** **STL + XGBoost**: tách chuỗi thành mùa vụ + xu hướng + phần dư bằng STL, rồi dùng XGBoost với biến lâm sàng (lag 1 và lag 7) để dự báo phần dư. Cuối cùng dùng 22 biến.
- **Phương pháp đặt hàng:** chính sách **(s, S) cải tiến**: tồn kho dưới `s` thì đặt `max(min(dự báo, S − tồn), s − tồn)`.
  - `S` và `s` học từ dữ liệu train: S* = 1.040, s* = 830 (đặt hằng ngày) hoặc 770 (2 lần/tuần).
  - Chi phí: 100 mỗi lần giao, 1 mỗi đơn vị tồn/ngày, 300 mỗi đơn vị giao khẩn, 50 mỗi đơn vị hủy.
- **Kết quả dự báo (test 2018):**

| Model | RMSE | MAPE |
|---|---|---|
| **STL + XGBoost** | **20,3** | 16,94% |
| STL | 30,28 | 25,06% |
| STL + hồi quy tuyến tính | 21,67 | 18,56% |
| LSTM | 21,18 | **16,50%** |

- **Kết quả đặt hàng (mô phỏng 365 ngày của 2018):**

| | Cách hiện tại | Đặt hằng ngày | Đặt 2 lần/tuần |
|---|---|---|---|
| Tồn kho TB | 1.317 | 781 (−41%) | 801 (−39%) |
| Số ngày có đặt hàng | 362 | 347 | 141 |
| Đơn vị hủy/ngày | 0,75 | 0 | 0 |
| Tổng chi phí (% so với hiện tại) | 100% | **60,2%** | **57,7%** |

  Số ngày tồn kho giảm từ 12,47 xuống 8,6.
- **Hạn chế** (bài nói): giả định cố định 10 ngày từ lúc lấy máu đến lúc bệnh viện nhận (còn 32 ngày hạn dùng); chi phí gốc thấp hơn thực tế vì năm 2018 không ghi đơn khẩn; không đảm bảo luôn đủ hàng trong tương lai. **Nhận xét:**
  - **Dùng chính tập test 2018 để chọn biến** (bài tự ghi), nên sai số test lạc quan.
  - LSTM có MAPE thấp hơn model đề xuất.
  - Chỉ 1 năm test, không có khoảng tin cậy, không phân tích độ nhạy theo bộ chi phí.
- **Bài học:** gắn dự báo với **chính sách tồn kho (s, S)**, và lấy chính cách làm hiện tại (mức tồn cố định đặt theo kinh nghiệm) làm baseline trong mô phỏng. Chi phí được tách thành các khoản dễ giải thích.

### 3.D Schilling et al. (2022), JMIR Medical Informatics: Aachen (Đức), tiểu cầu

- **Trích dẫn:** Schilling M., Rickmann L., Hutschenreuter G., Spreckelsen C. *Reduction of Platelet Outdating and Shortage by Forecasting Demand With Statistical Learning and Deep Neural Networks: Modeling Study.* JMIR Med Inform 10(2): e29978 (2022). DOI 10.2196/29978.
- **Bối cảnh:** Bệnh viện ĐH Aachen tự sản xuất tiểu cầu gạn tách.
  - Chuỗi sản xuất mất 2 ngày; sau kiểm tra chất lượng còn **4 ngày** hạn dùng.
  - Chỉ gọi người hiến thứ Hai–thứ Sáu: không có hàng mới vào Chủ nhật và thứ Hai; đơn thứ Năm phải đủ cho 4 ngày.
  - Thiếu thì **mua khẩn** từ nơi khác (sau khoảng 2 giờ, giá gần gấp đôi ~350 USD).
  - Lịch sử: hủy **10,1%**, mua khẩn **6,47%**.
- **Dữ liệu:** EHR 01/01/2008 → 31/12/2018 (khoảng 4.018 ngày), 46.205 đơn vị truyền, trung bình **11,50/ngày (SD 6,02)**.
  - **81 biến**: census nội trú, ngoại trú, ca mổ và **ca mổ đã lên lịch cho ngày mai** theo khoa; xét nghiệm công thức máu (số kết quả bất thường; tiểu cầu chia theo khoảng < 5, 5–10, 10–20, 20–50, 50–70, 70–100, 100–150/nL); trung bình 7 ngày trước; thứ trong tuần.
  - Làm sạch: ngày không có truyền (bị ghi thiếu trong EHR) đặt bằng 0; bỏ khoa không tồn tại suốt 10 năm; loại 305 bản ghi gán nhầm (0,66%).
- **Phương pháp:**
  - **LASSO** (scikit-learn) và **LSTM** (Keras), dự báo tổng 2 ngày và 4 ngày tới.
  - Mô phỏng tồn kho FIFO với mức tồn mục tiêu α; mua khẩn khi thiếu.
  - Các tham số α, β, γ tìm bằng grid search 0–30 để chi phí nhỏ nhất.
- **Đánh giá:** rolling-origin: train 500 ngày đầu, dự báo 28 ngày, **train lại (cả hyperparameter) mỗi 28 ngày**. Cross-validation 5-fold theo khối liên tiếp (blocked).
- **Kết quả dự báo:**

| Horizon | Model | RMSE | MAPE |
|---|---|---|---|
| 2 ngày | **LASSO** | **6,77** | **25,51%** |
| 2 ngày | LSTM | 6,94 | 26,32% |
| 4 ngày | **LASSO** | **10,78** | **18,11%** |
| 4 ngày | LSTM | 11,52 | 19,22% |

- **Kết quả mô phỏng:**

| | Lịch sử | LASSO | LSTM |
|---|---|---|---|
| Tỷ lệ hủy | 11% | 4,93% | 5% |
| Tỷ lệ thiếu (mua khẩn) | 7,05% | 2,11% | **1,68%** |
| Tổng chi phí | | 1,33 triệu USD | **1,241 triệu USD** |

  Tiết kiệm khoảng **250.000 USD/năm**. Mức tồn mục tiêu tối ưu α = 13 (LASSO) / 14 (LSTM). Feature mạnh nhất: trung bình 7 ngày trước, rồi thứ Sáu, thứ Năm, số bệnh nhân khoa ung bướu.
- **Phát hiện đáng chú ý:** LSTM **dự báo kém hơn** LASSO nhưng cho **chi phí tồn kho thấp hơn**. Tác giả kết luận metric dự báo thông thường chưa phản ánh kết quả tồn kho, nên đề xuất dùng loss gắn với chi phí.
- **Hạn chế** (bài nói): không xét nhóm máu ABO/Rh; quy tắc đặt hàng không xét hạn còn lại của hàng trong kho; chỉ một bệnh viện. **Nhận xét:**
  - Tham số α, β, γ được tối ưu trên chính giai đoạn đánh giá, nên kết quả có thể lạc quan.
  - Ngưỡng chọn biến (r² ≥ 0,2) có thể đã dùng toàn bộ chuỗi.
  - MAPE không xác định khi nhu cầu bằng 0.
  - Tóm tắt và bảng ghi khác nhau 1 p-value (0,01 vs 0,10).
- **Bài học:** quy trình gần nhất với một pipeline MLOps: rolling-origin, train lại định kỳ, mô phỏng tồn kho, và ghi rõ lịch giao hàng trong tuần. Một tập dữ liệu ngày dài 11 năm.

### 3.E Shih & Rajendran (2019), Journal of Healthcare Engineering: Đài Loan

- **Trích dẫn:** Shih H., Rajendran S. *Comparison of Time Series Methods and Machine Learning Algorithms for Forecasting Taiwan Blood Services Foundation's Blood Supply.* J Healthc Eng 2019: 6123745. DOI 10.1155/2019/6123745. PMID 31636879 = PMC6766103 (cùng một bài).
- **Bối cảnh:** dự báo **nguồn cung** hồng cầu (lượng máu thu được) của một trung tâm máu thuộc Taiwan Blood Services Foundation (nhiều khả năng là trung tâm Tân Trúc, suy ra từ lời cảm ơn trong bài). **Không phải nhu cầu.**
- **Dữ liệu:** theo ngày, 2013–2017 (5 năm). Mẫu hình theo thứ rất mạnh: thứ Hai khoảng 1.500, thứ Năm khoảng 1.300, thứ Bảy và Chủ nhật chỉ khoảng 150–200. Không có biến ngoại sinh, không nói về thiếu hay ngoại lai.
- **Phương pháp:** AUTOREG, ARMA, ARIMA, Seasonal ARIMA, Seasonal ESM, Holt-Winters (cộng và nhân); ANN, hồi quy bội. Không báo cáo bậc hay tham số nào. Nhiều khả năng dùng SAS.
- **Kết quả:**

| Model | MAE | MAPE |
|---|---|---|
| **Seasonal ESM** | **158** | 81 |
| Holt-Winters nhân / cộng | 159 / 159 | 81 / 80 |
| Seasonal ARIMA | 160 | 80 |
| AUTOREG | 215 | 94,5 |
| ARMA | 449 | 227 |
| ARIMA (không mùa vụ) | 600 | 224 |
| ANN | chỉ có R² = 58,59% | |
| Hồi quy | chỉ có R² = 63,71% | |

  Dự báo 7 ngày (01–07/01/2018) được so với thực tế. Bài khuyên lấy trung bình 4 model tốt nhất, nhưng không đánh giá cách đó.
- **Nhận xét:**
  - **Không mô tả cách chia train/test**, nên sai số có thể là trong mẫu.
  - ML chỉ được đánh giá bằng R², time series bằng MAE/MAPE: **không cùng thước đo**, nên câu "time series tốt hơn ML" trong tóm tắt **không kiểm chứng được từ số liệu**.
  - MAPE khoảng 80% là rất lớn (do ngày cuối tuần có giá trị nhỏ).
  - Nhãn bảng ghi "weekly" trong khi dữ liệu theo ngày.
- **Đính chính doc 03 (mục 4.2 và 6.1):** doc 03 ghi "paper Taiwan cho thấy ETS mùa vụ và ARIMA thắng ANN". **Nói vậy là quá mức:** (1) bài dự báo nguồn cung, không phải nhu cầu; (2) ANN chỉ được đo bằng R²; (3) không có tập test riêng. Điều bài này cho thấy chắc chắn hơn: **model không có thành phần mùa vụ thua rất xa model có mùa vụ** (MAE 600 vs 158) khi chuỗi có mẫu hình theo thứ mạnh. Chưa sửa doc 03, chỉ ghi chú ở đây.
- **Bài học:** luôn có baseline mùa vụ (seasonal naive, ETS mùa vụ).

### 3.F Sarvestani et al. (2022), Scientific Reports: Shiraz (Iran), theo nhóm máu

- **Trích dẫn:** Edalat Sarvestani S., Hatam N., Seif M., Kasraian L., Sharifi Lari F., Bayati M. *Forecasting blood demand for different blood groups in Shiraz using ARIMA and ANN and a hybrid approaches.* Sci Rep 12: 22031 (2022). DOI 10.1038/s41598-022-26461-y.
- **Bối cảnh:** nhu cầu máu của các bệnh viện ở Shiraz, lấy qua chi nhánh Tổ chức Truyền máu Iran. Bài không định nghĩa "nhu cầu" là yêu cầu, xuất kho hay truyền, cũng không nói chế phẩm nào.
- **Dữ liệu:** **theo tháng**, 2012–2019, **96 tháng** cho mỗi chuỗi, **8 nhóm máu** (A±, B±, AB±, O±) và tổng. Không có thống kê mô tả. Biến đổi Box-Cox hoặc log.
- **Phương pháp:**
  - ARIMA có mùa vụ (chọn theo AIC/BIC).
  - ANN (MLP, 12–24 lag, trung bình 100 lần train).
  - Hybrid kiểu Zhang (2003): ARIMA rồi dùng ANN dự báo phần dư.
  - Dùng R (`forecast`, `nnfor`).
- **Đánh giá:** train 84 tháng, **test 12 tháng cuối**, dự báo 12 tháng tới. Metric MAE, MSE.
- **Kết quả:**
  - **ARIMA có MAE thấp nhất ở 6/8 nhóm.** ANN tốt hơn ở O+ và O−.
  - Hybrid **không thắng ARIMA ở nhóm nào** theo MAE (tỷ số 1,01–1,39).
  - Tổng nhu cầu có xu hướng giảm nhẹ (tác giả cho là do tiến bộ phẫu thuật, sàng lọc thai nhi…).
- **Nhận xét:**
  - Bảng 5 có MAE khoảng 0,09 nhưng MSE khoảng 50.000 cho cùng một model; với 12 điểm test thì không thể (MSE ≤ n·MAE²). Hai cột không cùng thang đo.
  - ANN 24 lag với 84 tháng chỉ còn khoảng 60 mẫu train (tự tính), dễ overfit (tác giả cũng nói vậy).
  - Không có khoảng tin cậy, chỉ 12 điểm test mỗi nhóm.
- **Bài học:** với chuỗi tháng ngắn, model thống kê cổ điển khó bị đánh bại. Dự báo theo nhóm máu là một hướng mở rộng.

### 3.G Twumasi & Twumasi (2022), International Journal of Forecasting: Ghana

- **Trích dẫn:** Twumasi C., Twumasi J. *Machine learning algorithms for forecasting and backcasting blood demand data with missing values and outliers: A study of Tema General Hospital of Ghana.* Int J Forecast 38(3): 1258–1277 (2022). DOI 10.1016/j.ijforecast.2021.10.008. **Dữ liệu và code R công khai trên GitHub** (`twumasiclement/TimeSeries-Forecasting`).
- **Bối cảnh:** bệnh viện công ở Ghana. Dữ liệu trước khi có máy ELISA bị rời rạc; từ 2014 mới ghi tổng lượng máu cần mỗi tháng.
- **Dữ liệu:** **theo tháng**, 01/2013 → 09/2020 (**93 tháng**).
  - **14% bị thiếu** (13 tháng, 11 khoảng trống, mỗi khoảng trung bình 1,18 tháng).
  - Điền thiếu bằng **Kalman smoothing** trên mô hình cấu trúc (gói `imputeTS`), rồi sửa **3 ngoại lai cộng** (additive outlier) bằng `tsoutliers`.
  - Sau khi làm sạch, chuỗi dừng (ADF −4,305, p ≤ 0,01), có phân phối chuẩn và tuyến tính.
- **Phương pháp:** baseline ARIMA không mùa vụ; 6 model ML: **KNN, GRNN, NNAR, MLP, ELM, LSTM**.
  - Rolling-origin với horizon tối đa 18 tháng (17 bộ dự báo).
  - Ngoài dự báo tương lai (forecasting) còn **đoán ngược quá khứ** (backcasting): đảo chuỗi theo thời gian rồi dự báo, dùng được vì chuỗi "khả nghịch thời gian".
- **Kết quả (trung vị MAPE, %):**

| Model | Forecasting | Backcasting |
|---|---|---|
| ARIMA | 18,40 | 29,22 |
| **KNN** | **12,55** | 25,94 |
| NNAR | 17,63 | 33,96 |
| GRNN | 19,13 | 29,68 |
| MLP | 22,18 | 29,32 |
| **ELM** | 18,56 | **19,36** |
| LSTM | 18,94 | 28,21 |

  **Chỉ KNN tốt hơn ARIMA có ý nghĩa thống kê** khi dự báo (Kruskal–Wallis + Dunn). Các ML khác không khác ARIMA. Sai số rất biến động giữa các origin, nên tác giả khuyên luôn dùng rolling-origin thay vì 1 lần chia.
- **Khuyến nghị của bài:** bệnh viện cần hệ thống quản lý dữ liệu tốt để tránh mất dữ liệu; cần nghiên cứu ảnh hưởng của cách làm sạch đến kết quả.
- **Nhận xét:** điền thiếu và sửa ngoại lai được làm trên **toàn bộ chuỗi trước** khi chia rolling-origin, nên thông tin tương lai lọt nhẹ vào train. Chỉ 93 điểm. Không có ý nghĩa nghiệp vụ (tồn kho, chi phí).
- **Bài học:** tình huống dữ liệu thiếu và bẩn ở bệnh viện nước đang phát triển; cách điền thiếu có trích dẫn được. Dữ liệu công khai, có thể dùng làm bộ thử thứ hai cho dữ liệu tháng.

### 3.H Nandi, Roberts, Nandi (2020), Transfusion: NHS Anh

- **Trích dẫn:** Nandi A.K., Roberts D.J., Nandi A.K. *Prediction paradigm involving time series applied to total blood issues data from England.* Transfusion 60(3): 535–543 (2020). DOI 10.1111/trf.15705.
- **Bối cảnh:** NHS Blood and Transplant cần dự báo **4–24 tuần** để lên lịch gọi người hiến và sản xuất. Toàn nước Anh xuất khoảng 27.000 đơn vị hồng cầu/tuần; tồn 8–10 ngày.
- **Dữ liệu:** số hồng cầu xuất kho theo ngày, 01/02/2005 → 31/07/2011. Cộng thành tuần (338 điểm), rồi trung bình **khối 4 tuần (84 điểm)**. Gộp lên tuần để khử mẫu hình cuối tuần.
- **Phương pháp:** 3 bước: làm mượt (gộp) → khử xu hướng bằng đa thức bậc 2 trên 26 khối gần nhất (2 năm) → dự báo tuyến tính bậc 5. Bốn cách tính trọng số (MMSE, đều nhau, nghịch đảo |phần dư|, nghịch đảo |phần dư|²).
- **Kết quả (Bảng 2, phương pháp MMSE):** SD sai số % = **2,97%** ở 4 tuần, **4,02%** ở 24 tuần; **95%** dự báo nằm trong ±5% ở 4 tuần, 85% ở 24 tuần. Bốn phương pháp gần như như nhau. Ở 4 tuần, dư nhiều nhất 3.331 đơn vị, thiếu nhiều nhất 1.736.
- **Nhận xét:**
  - **Không có tập test riêng**: chọn tham số và báo cáo kết quả trên cùng 84 điểm.
  - Không so với naive, ETS hay ARIMA.
  - Dữ liệu cũ (đến 2011), không xét ngày lễ.
- **Bài học:** ở cấp quốc gia, gộp theo tuần/tháng cho sai số rất nhỏ (~3%), vì luật số lớn làm chuỗi mượt. Cùng một bài toán, granularity khác nhau cho sai số khác hẳn nhau.

---

## 4. Bảng tổng hợp

| Bài | Nơi | Chế phẩm | Granularity | Độ dài | Horizon | Model tốt nhất | Có mô phỏng tồn kho? | Hủy / thiếu |
|---|---|---|---|---|---|---|---|---|
| Z Liang 2026 | Một bệnh viện ở Nam Ninh (TQ) | Tiểu cầu, 2 loại nhu cầu | Ngày | 4 năm | Trong ngày (1 kỳ) | Đổi theo độ dài dữ liệu; với 4 năm là mạng neural | Không (newsvendor 1 kỳ) | Không thiếu cấp cứu; nhu cầu thường được đáp ứng 91–99% |
| A Guan 2017 | Stanford (Mỹ) | Tiểu cầu | Ngày | 29 tháng | 3 ngày | Hồi quy L1 tối thiểu số hủy | **Có** | Hủy 10,5% → 3,2%; 0 ngày thiếu |
| B Motamedi 2024 | Hamilton (Canada) | Tiểu cầu | Ngày | 9 năm | 1 ngày | Prophet / LASSO (tùy metric) | Không | – |
| C Li 2021 | Hamilton (Canada) | Hồng cầu | Ngày (+2 lần/tuần) | 11 năm | 1 ngày | STL + XGBoost ≈ LSTM | **Có**, chính sách (s, S) | Tồn −41%, chi phí còn 60% |
| D Schilling 2022 | Aachen (Đức) | Tiểu cầu | Ngày | 11 năm | 2 và 4 ngày | LASSO (sai số), LSTM (chi phí) | **Có** | Hủy 11% → 5%; thiếu 7% → 1,7–2,1% |
| E Shih 2019 | Đài Loan | Hồng cầu (**nguồn cung**) | Ngày | 5 năm | 7 ngày | Seasonal ESM / Holt-Winters | Không | – |
| F Sarvestani 2022 | Shiraz (Iran) | Máu theo 8 nhóm | **Tháng** | 96 tháng | 12 tháng | ARIMA (6/8 nhóm) | Không | – |
| G Twumasi 2022 | Tema (Ghana) | Máu (tổng) | **Tháng** | 93 tháng (14% thiếu) | tới 18 tháng | KNN | Không | – |
| H Nandi 2020 | Toàn nước Anh | Hồng cầu | **Khối 4 tuần** | 84 khối | 4–24 tuần | 4 cách gần như ngang nhau | Không | SD sai số 3–4% |

---

## 5. Những điều rút ra

**Về dữ liệu và feature**
- **Lượng dùng gần đây** (hôm qua, tuần trước) là feature mạnh nhất ở A và D; ở B, LASSO cũng giữ lại (hệ số nhỏ hơn thứ trong tuần). Dataset Zenodo không có feature này sẵn, phải tự tạo từ chuỗi (repo đã làm ở doc 07–08).
- **Thứ trong tuần** quan trọng ở bệnh viện A, B (cuối tuần giảm 28–42%), nhưng gần như không có ở bệnh viện Nam Ninh của Zenodo. *(Sửa 04/12/2026: bản đầu gọi Zenodo là "trung tâm máu"; chưa rõ vì sao bệnh viện này khác, xem 2.5.)*
- Biến lâm sàng (xét nghiệm bất thường, census, ca mổ lên lịch) giúp ở A, B, C, D, nhưng cần EHR. Dữ liệu chỉ có lịch và thời tiết (Zenodo) thì yếu hơn nhiều.
- Ngày lễ dài (Tết) là sự kiện lớn nhất trong năm ở dữ liệu châu Á, nhưng hầu hết các bài không mô hình hóa ngày lễ.

**Về model**
- Không bài nào cho thấy deep learning thắng rõ ràng. Model tuyến tính có phạt (LASSO), STL + boosting, ETS/ARIMA mùa vụ và KNN đều ngang hoặc tốt hơn.
- Model có mùa vụ thắng xa model không mùa vụ khi chuỗi có mẫu hình theo thứ (E).
- Chuỗi càng ngắn (tháng, < 100 điểm) càng nên dùng model đơn giản (F, G).

**Về đánh giá**
- Các bài có ảnh hưởng thực tế (A, C, D) đều **đánh giá bằng mô phỏng tồn kho**: tỷ lệ hủy, tỷ lệ thiếu, tồn kho trung bình, chi phí. Sai số dự báo chỉ là phụ.
- Model dự báo chính xác hơn **chưa chắc** cho kết quả tồn kho tốt hơn (D). Vì vậy có xu hướng **học thẳng theo chi phí** (A tối thiểu số hủy; Z học thẳng số lượng đặt).
- **Rolling-origin** với train lại định kỳ là cách chuẩn (B, D, G). Các bài chia 1 lần (C, F) hoặc không chia (E, H) yếu hơn; chia ngẫu nhiên (gói code Z; bài Z ghi chia theo thời gian) là sai.
- Lỗi rò rỉ thông tin hay gặp: dùng tập test để chọn biến (C), tối ưu tham số chính sách trên chính giai đoạn đánh giá (D), làm sạch dữ liệu trên toàn chuỗi (G).

**Về granularity (để tham khảo, chưa phải đề xuất)**
- Dữ liệu ngày (A–E, Z): bài toán vận hành (đặt hàng hôm nay, hạn dùng vài ngày), MAPE khoảng 16–26%.
- Dữ liệu tháng / 4 tuần (F, G, H): bài toán kế hoạch (nhóm máu, gọi người hiến), chuỗi ngắn (84–96 điểm), MAPE khoảng 12–18% (G) hoặc SD 3–4% (H, cấp quốc gia).
- Không bài nào trong danh sách vừa dự báo theo tháng vừa đánh giá bằng mô phỏng tồn kho.

---

## 6. Chưa chắc chắn / chưa đọc được

- ~~Toàn văn bài Liang 2026 chưa đọc được.~~ Đã đọc bản AAM ngày 04/12/2026 ([tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 2.1). Còn chưa rõ: đơn vị của `D1`/`D2` (túi hay đơn vị điều chế), số liệu là lượng truyền hay lượng giao / đặt ghi ở trung tâm máu, vì sao gói code chia ngẫu nhiên trong khi bài ghi chia theo thời gian. Chưa có phụ lục điện tử của bài.
- ~~Bài Luo & Chen 2020: chỉ có tóm tắt.~~ Đã đọc toàn văn ([tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 3.P4–P5).
- ~~Cách hiểu "4 cửa sổ dữ liệu" của Zenodo (2.6) là phỏng đoán.~~ Đã xác nhận bằng toàn văn.
- ~~Việc `DNN.py` dựa trên code của Oroojlooyjadid et al. và các script prescriptive dựa trên Bertsimas & Kallus là phỏng đoán từ cấu trúc code.~~ Đã xác nhận ở [tài liệu 15](15-bai-bao-tien-than-va-lien-quan.md), mục 3.
- Các bài khác trong danh sách tham khảo của doc 03 (Fanoodi 2019, scoping review UCL) chưa được tóm tắt ở đây.
