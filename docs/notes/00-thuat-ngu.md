# Bảng thuật ngữ và viết tắt

> Dùng chung cho mọi tài liệu trong `docs/`. Gặp từ lạ ở file nào thì mở file này ra tra (Ctrl/Cmd + F).
> Thuật ngữ được chia theo chủ đề, trong mỗi chủ đề xếp theo thứ tự A–Z.
> Trong các tài liệu, thuật ngữ tiếng Anh được giữ nguyên vì báo cáo và tài liệu ngành đều dùng như vậy.
> Thấy thiếu từ nào thì bổ sung vào đúng nhóm.

## Mục lục

1. [Khái niệm chung và quy trình](#1-khái-niệm-chung-và-quy-trình)
2. [Nghiệp vụ máu và y tế](#2-nghiệp-vụ-máu-và-y-tế)
3. [Dữ liệu](#3-dữ-liệu)
4. [Feature engineering](#4-feature-engineering)
5. [Bài toán và model](#5-bài-toán-và-model)
6. [Đánh giá và metric](#6-đánh-giá-và-metric)
7. [Triển khai (deployment)](#7-triển-khai-deployment)
8. [Giám sát và train lại](#8-giám-sát-và-train-lại)
9. [Công cụ và hạ tầng](#9-công-cụ-và-hạ-tầng)
10. [Học thuật và tài liệu tham khảo](#10-học-thuật-và-tài-liệu-tham-khảo)

---

## 1. Khái niệm chung và quy trình

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| AI | Artificial Intelligence | Trí tuệ nhân tạo, khái niệm rộng nhất. ML là một nhánh của AI |
| Artifact | | "Sản phẩm" tạo ra ở mỗi bước: file dữ liệu, file model, báo cáo, cấu hình... |
| Automated / Automation / Manual | | Tự động / sự tự động hóa / làm bằng tay |
| Benchmark | | Bộ dữ liệu chuẩn dùng để so điểm các model với nhau |
| Build vs Buy | | Tự xây công cụ hay dùng công cụ có sẵn |
| Business analysis | | Đánh giá hệ thống có thật sự giúp ích cho công việc không |
| Checklist | | Danh sách các việc cần kiểm tra, đánh dấu khi xong |
| Critical path | | Đường găng: việc mà nếu chậm thì cả dự án chậm theo |
| Data / Training / Inference pipeline | | Pipeline xử lý dữ liệu / pipeline train model / pipeline dùng model để dự báo |
| Demo | Demonstration | Trình diễn hệ thống chạy thật cho người xem |
| DevOps | Development + Operations | Cách làm phần mềm mà việc viết code và vận hành được tự động hóa, gắn liền nhau |
| End-to-end | | Từ đầu đến cuối: chạy trọn cả quy trình, không bỏ khâu nào |
| Framing | | Đóng khung bài toán: chọn input, output, loại bài toán |
| Iterative process | | Quy trình lặp: làm xong một vòng lại quay lại cải thiện |
| Mind vs Data | | Tranh luận: kiến trúc model thông minh hay nhiều dữ liệu tốt quan trọng hơn |
| ML | Machine Learning | Học máy: máy tự học quy luật từ dữ liệu thay vì người viết luật |
| ML system | | Toàn bộ hệ thống quanh model: dữ liệu, code, hạ tầng, giám sát. Model chỉ là một phần |
| MLOps | Machine Learning Operations | DevOps áp dụng cho ML: thêm việc quản lý **dữ liệu** và **model** vì cả hai thay đổi theo thời gian. Mục tiêu: vận hành ML tự động, lặp lại được, truy vết được |
| MLOps Level 0 / 1 / 2 | | Ba mức trưởng thành theo Google: làm tay / training pipeline tự động, có registry và monitoring / tự động cả CI/CD cho pipeline. Đề tài nhắm **Level 1** |
| Model | | "Công thức" máy học được từ dữ liệu: đưa input vào, nhận dự đoán ra |
| Paper | | Bài báo khoa học |
| Pipeline | | Chuỗi bước xử lý chạy nối tiếp nhau một cách tự động |
| Problem statement | | Bản mô tả bài toán: giải quyết gì, cho ai, đo bằng gì |
| Production | | Môi trường chạy thật, có người dùng thật (khác môi trường thử nghiệm trên máy mình) |
| Project | | Dự án |
| Reliability / Scalability / Maintainability / Adaptability | | Tin cậy / mở rộng được / dễ bảo trì / thích nghi với thay đổi — bốn yêu cầu của hệ thống ML |
| Reproducibility / Reproducible | | Tái lập được: người khác chạy lại ra đúng kết quả đó |
| Research | | Môi trường nghiên cứu: làm thí nghiệm, viết bài báo |
| Responsible AI | | AI có trách nhiệm: công bằng, minh bạch, bảo vệ quyền riêng tư |
| Scoping | | Xác định phạm vi dự án: làm gì, không làm gì, mục tiêu, ràng buộc |
| Slide | | Trang trình chiếu khi báo cáo |
| SOTA | State-of-the-art | Model tốt nhất hiện tại trên các bài báo |
| Stakeholder | | Các bên liên quan: người dùng, người quản lý, phòng CNTT... |
| UX | User Experience | Trải nghiệm người dùng |

## 2. Nghiệp vụ máu và y tế

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ABO / Rh | | Hệ nhóm máu: A, B, AB, O và Rh dương (+) / âm (−). Kết hợp lại có 8 nhóm |
| Ẩn danh hóa | Anonymization | Bỏ các thông tin nhận diện bệnh nhân (tên, mã, ngày sinh) |
| Censored demand | | Nhu cầu bị "cắt": khi kho thiếu, số liệu chỉ ghi được số đã dùng, thấp hơn nhu cầu thật |
| Census | | Số bệnh nhân đang nằm viện tại một thời điểm |
| Chế phẩm máu | Blood product / component | Máu sau khi tách thành các thành phần riêng |
| Cryo | Cryoprecipitate | Tủa lạnh: chế phẩm chứa yếu tố đông máu |
| EHR | Electronic Health Record | Hồ sơ bệnh án điện tử |
| Ethics approval | | Phê duyệt của hội đồng đạo đức khi dùng dữ liệu y tế |
| FFP | Fresh Frozen Plasma | Huyết tương tươi đông lạnh |
| Hb | Hemoglobin | Chỉ số xét nghiệm; thấp thì có thể cần truyền hồng cầu |
| HIS / LIS | Hospital / Laboratory Information System | Phần mềm quản lý bệnh viện / phòng xét nghiệm. Đây là nơi có dữ liệu |
| ICU | Intensive Care Unit | Khoa hồi sức tích cực |
| Issue | | Xuất máu ra khỏi kho để truyền |
| Mô phỏng tồn kho | Inventory simulation | Giả lập đặt máu theo dự báo trên dữ liệu cũ, đếm số ngày thiếu và số đơn vị bị hủy |
| Patient Blood Management | | Chương trình quản lý máu cho bệnh nhân nhằm giảm truyền máu không cần thiết |
| PLT | Platelets | Tiểu cầu: hạn dùng rất ngắn (~5–7 ngày), biến động mạnh |
| RBC | Red Blood Cells | Hồng cầu lắng: chế phẩm dùng nhiều nhất |
| Request / Phiếu dự trù | | Yêu cầu máu từ khoa lâm sàng, gần với "nhu cầu thật" hơn số đã xuất |
| Shortage | | Thiếu máu trong kho |
| Wastage | | Máu bị hủy do hết hạn |

## 3. Dữ liệu

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Batch processing | | Xử lý dữ liệu theo lô, định kỳ (ví dụ mỗi đêm) |
| Chuỗi thưa | Sparse / intermittent series | Chuỗi có nhiều ngày bằng 0 (ví dụ nhóm máu AB−) |
| Class imbalance / Mất cân bằng | | Một lớp chiếm tuyệt đại đa số (ví dụ 95% "không", 5% "có") |
| Class weight | | Gán trọng số lớn hơn cho lớp hiếm để model chú ý đến nó |
| CSV / JSON | Comma-Separated Values / JavaScript Object Notation | Hai định dạng file văn bản phổ biến, dễ đọc nhưng nặng |
| Data augmentation | | Tạo thêm dữ liệu bằng cách biến đổi dữ liệu có sẵn (hay dùng cho ảnh) |
| Data contract | | Bản "cam kết" dữ liệu phải có dạng thế nào, viết thành code để kiểm tra tự động |
| Data engineering | | Các việc thu thập, làm sạch, lưu trữ dữ liệu |
| Data validation / Validate | | Kiểm tra dữ liệu: đủ cột, đúng kiểu, đúng khoảng giá trị, không trùng |
| Dataset | | Bộ dữ liệu |
| Date-shifted | | Ngày tháng trong dữ liệu bị dịch đi để ẩn danh (không phải ngày thật) |
| Downsample / Upsample | | Bớt mẫu ở lớp nhiều / thêm mẫu ở lớp ít |
| EDA | Exploratory Data Analysis | Khám phá dữ liệu bằng thống kê, biểu đồ trước khi làm model |
| ETL | Extract – Transform – Load | Rút dữ liệu ra → biến đổi → nạp vào nơi lưu mới |
| Feedback loop length | | Thời gian từ lúc dự đoán đến lúc biết kết quả thật |
| Hand label | | Nhãn do người gán thủ công (tốn công, tốn tiền) |
| Ingest / Extract | | Lấy dữ liệu từ nguồn về hệ thống |
| Label / Target | | Thứ cần dự đoán (ví dụ: số đơn vị máu dùng ngày mai) |
| Natural label | | Nhãn tự xuất hiện theo thời gian: hôm sau biết thực tế dùng bao nhiêu máu |
| Null / Missing values | | Giá trị rỗng / bị thiếu |
| OLAP | Online Analytical Processing | CSDL phục vụ phân tích, tổng hợp (tổng số túi máu theo ngày) |
| OLTP | Online Transaction Processing | CSDL ghi từng giao dịch (mỗi lần xuất một túi máu) |
| Parquet | | Định dạng file lưu theo cột, nén tốt, đọc nhanh khi phân tích |
| Random / Stratified / Weighted / Reservoir sampling | | Lấy ngẫu nhiên / lấy theo tỷ lệ từng nhóm / lấy có trọng số / lấy mẫu từ luồng dữ liệu không biết trước kích thước |
| Resampling | | Lấy mẫu lại để cân bằng các lớp |
| Row-major / Column-major | | Lưu dữ liệu theo hàng / theo cột |
| Sampling | | Lấy mẫu: chọn một phần dữ liệu để dùng |
| Schema | | Cấu trúc bảng dữ liệu: có những cột nào, kiểu gì |
| SMOTE | Synthetic Minority Over-sampling Technique | Tạo thêm mẫu giả cho lớp hiếm |
| Stream processing | | Xử lý liên tục từng sự kiện ngay khi xảy ra |
| Synthetic data | | Dữ liệu giả lập do mình tự sinh ra, cùng cấu trúc và quy luật với dữ liệu thật |
| Transform | | Biến đổi dữ liệu: làm sạch, đổi định dạng, tổng hợp |

## 4. Feature engineering

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Biến ngoại sinh | Exogenous variable | Biến từ bên ngoài chuỗi chính: số ca mổ, dịch bệnh, ngày lễ |
| Calendar feature | | Feature về lịch: thứ, tháng, ngày lễ, Tết |
| Categorical feature | | Biến dạng nhóm (nhóm máu, khoa) |
| Clipping | | Cắt ngưỡng: giá trị vượt giới hạn thì gán bằng giới hạn |
| **Data leakage** | | **Rò rỉ dữ liệu**: thông tin tương lai lọt vào lúc train → kết quả thử nghiệm đẹp giả tạo, chạy thật thì hỏng |
| Delta | | Chênh lệch giữa hai thời điểm liên tiếp |
| Discretization | | Chia biến liên tục thành các khoảng (tuổi → nhóm tuổi) |
| Encoding | | Đổi biến dạng chữ sang số để model hiểu |
| Feature | | Biến đầu vào của model (ví dụ: thứ trong tuần, số ca mổ ngày mai) |
| Feature catalog | | Danh sách mô tả tất cả feature: tên, ý nghĩa, cách tính |
| Feature crossing | | Ghép 2 feature thành 1 (thứ trong tuần × khoa) |
| Feature engineering | | Tạo và chọn feature từ dữ liệu thô |
| Feature generalization | | Feature còn có ích với dữ liệu mới, không chỉ với dữ liệu cũ |
| Feature importance | | Mức độ quan trọng của từng feature với dự đoán |
| Group leakage | | Các mẫu liên quan chặt với nhau (cùng một hợp đồng) bị chia vào cả train và test |
| Lag feature | | Giá trị ở quá khứ. Lag 7 = giá trị của 7 ngày trước |
| log1p | log(1 + x) | Lấy logarit để giảm ảnh hưởng của giá trị quá lớn, dùng được cả khi x = 0 |
| Median | | Trung vị: giá trị ở giữa khi sắp xếp, ít bị ảnh hưởng bởi ngoại lai |
| Min-max / z-score / log scaling | | Đưa về [0,1] / trừ trung bình rồi chia độ lệch chuẩn / lấy logarit |
| Missing flag | | Cột 0/1 đánh dấu ô bị thiếu dữ liệu |
| One-hot / Label / Hashing / Frequency encoding | | Mỗi giá trị thành một cột 0/1 / mỗi giá trị thành một số / băm thành số / thay bằng tần suất xuất hiện |
| Positional embedding | | Cách mã hóa vị trí / thời điểm thành số |
| Rolling feature / Rolling mean, std | | Thống kê trên cửa sổ trượt. Rolling mean 7 = trung bình 7 ngày gần nhất |
| Scaling | | Đưa các biến về cùng thang đo |
| `shift(1)` | | Lệnh pandas dịch dữ liệu lùi 1 bước, để khi tính rolling không dùng giá trị của chính thời điểm đang dự đoán |
| Sliding window | | Cửa sổ trượt: lấy N bước liên tiếp làm input, bước kế tiếp làm nhãn, rồi dịch cửa sổ lên |
| Train-serving skew | | Feature lúc train và lúc dự báo thật được tính khác nhau → model chạy thật bị sai |

## 5. Bài toán và model

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| ARIMA / SARIMA / SARIMAX | (Seasonal) AutoRegressive Integrated Moving Average (+ eXogenous) | Model thống kê cổ điển cho chuỗi thời gian; S = có mùa vụ, X = có biến ngoại sinh |
| Bagging / Boosting / Stacking | | Ba cách kết hợp model: train song song rồi lấy trung bình / train nối tiếp, model sau sửa lỗi model trước / dùng một model gộp kết quả các model khác |
| Baseline | | Phương pháp đơn giản dùng làm mốc so sánh. Không có baseline thì con số không có ý nghĩa |
| Batch size | | Số mẫu model xử lý trong một bước học |
| Checkpoint | | Bản lưu trạng thái model giữa chừng để train tiếp |
| Chronos / TimesFM | | Foundation model chuỗi thời gian của Amazon / Google, dự báo được mà không cần train |
| Churn | Customer churn | Khách hàng rời bỏ (đề tài của luận văn mẫu) |
| Classification | | Phân loại: dự đoán **một nhóm** (có/không, A/B/C) |
| Classifier | | Model phân loại |
| CNN1D | 1-D Convolutional Neural Network | Mạng tích chập một chiều, tìm các mẫu ngắn trong chuỗi |
| Deep learning | | Học sâu: ML dùng mạng nơ-ron nhiều lớp, cần nhiều dữ liệu |
| DLinear | | Model tuyến tính đơn giản cho chuỗi thời gian, tách xu hướng và phần dư |
| Ensemble | | Kết hợp nhiều model để ra kết quả tốt hơn |
| Epoch | | Một lần model học qua toàn bộ dữ liệu train |
| ETS / Holt-Winters | Error, Trend, Seasonality | Model làm trơn hàm mũ, có xu hướng và mùa vụ |
| Fine-tuning | | Train tiếp một model đã có trên dữ liệu mới |
| Focal loss | | Hàm loss giúp model tập trung vào các mẫu khó |
| Forecasting / Time-series forecasting | | Dự báo chuỗi thời gian: đoán giá trị các ngày tới dựa trên lịch sử |
| Foundation model | | Model rất lớn được train sẵn trên lượng dữ liệu khổng lồ, dùng được cho nhiều bài toán |
| GRU | Gated Recurrent Unit | Phiên bản gọn hơn của LSTM |
| Heuristic | | Quy tắc kinh nghiệm đơn giản, không cần ML |
| Hierarchical forecasting | | Dự báo theo cấp: tổng toàn viện và từng nhóm máu, sao cho các phần cộng lại khớp với tổng |
| Horizon (H) | | Dự báo trước bao nhiêu ngày. H = 3 nghĩa là dự báo 3 ngày tới |
| Hyperparameter | | Tham số người đặt trước khi train (số cây, tốc độ học...) |
| Inference | | Dùng model đã train để dự đoán trên dữ liệu mới |
| Khoảng dự báo | Prediction interval | Một khoảng giá trị thay vì một con số ("10–16 đơn vị, chắc 80%") |
| Learning rate | | Tốc độ học: mỗi bước model điều chỉnh nhiều hay ít |
| LightGBM / XGBoost | | Hai thư viện model dạng cây (boosting), rất mạnh với dữ liệu dạng bảng |
| Logistic Regression | | Model phân loại tuyến tính đơn giản, hay dùng làm baseline |
| Loss function / Objective function | | Hàm đo model sai bao nhiêu; train là làm cho nó nhỏ nhất |
| LSTM | Long Short-Term Memory | Một loại RNN nhớ được thông tin xa hơn, hay dùng cho chuỗi |
| MA / MA7 | Moving Average | Trung bình trượt (MA7 = trung bình 7 ngày gần nhất) |
| MLP | Multi-Layer Perceptron | Mạng nơ-ron cơ bản gồm nhiều lớp nối thẳng |
| Multi-output | | Model dự đoán nhiều đầu ra cùng lúc |
| Multivariate / Univariate | | Đa biến (dùng nhiều biến đầu vào) / đơn biến (chỉ dùng lịch sử của chính chuỗi đó) |
| N-BEATS / N-HiTS | Neural Basis Expansion Analysis for Time Series | Các model deep learning chuyên cho dự báo chuỗi thời gian |
| Naive | | Dự báo "ngày mai = hôm nay" |
| Overfit | | Xem *Overfitting* |
| Overfitting | | Model "học thuộc lòng" dữ liệu train, dự đoán dữ liệu mới kém |
| Pattern | | Quy luật / mẫu lặp lại trong dữ liệu (ví dụ cuối tuần dùng ít máu hơn) |
| Phân loại nhị phân | Binary classification | Phân loại chỉ có 2 đáp án (churn = 1 / 0) |
| Prophet | | Thư viện dự báo của Facebook (Meta), dễ dùng |
| Quantile | | Phân vị. Dự báo phân vị 90% nghĩa là 90% khả năng thực tế thấp hơn số này |
| Regression | | Hồi quy: dự đoán **một con số** |
| RNN | Recurrent Neural Network | Mạng nơ-ron xử lý chuỗi, đọc lần lượt từng bước thời gian |
| Seasonal naive | | Dự báo "ngày mai = cùng thứ tuần trước" |
| Seed | | Số khởi tạo cho phần ngẫu nhiên; cố định để chạy lại ra đúng kết quả cũ |
| Stationary | | Chuỗi dừng: trung bình và độ biến động không đổi theo thời gian |
| TFT | Temporal Fusion Transformer | Model deep learning dự báo, có dùng biến ngoại sinh |
| Threshold | | Ngưỡng: xác suất ≥ ngưỡng thì kết luận "có" |
| Time series | | Chuỗi thời gian: dữ liệu ghi theo thứ tự thời gian |
| Train / Training | | Cho model học từ dữ liệu |
| Transformer | | Kiến trúc mạng nơ-ron hiện đại: mỗi bước trong chuỗi "nhìn" được mọi bước khác (cơ chế *attention*). Nền tảng của ChatGPT |
| TSMixer | Time-Series Mixer | Model chuỗi thời gian của Google, chỉ dùng MLP |
| Tune | | Thử nhiều bộ hyperparameter để tìm bộ tốt nhất |
| Variance | | Phương sai: mức độ dao động của dữ liệu quanh giá trị trung bình |
| Zero rule | | Luôn dự đoán giá trị phổ biến nhất |
| Zero-shot | | Dùng model có sẵn dự báo ngay, không cần train trên dữ liệu của mình |

## 6. Đánh giá và metric

### 6.1 Cách chia dữ liệu và đánh giá
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Accuracy-related metrics | | Các metric đo độ chính xác thật, tính được khi đã có nhãn thật |
| Backtesting | | Giả lập: đứng ở một ngày trong quá khứ, dự báo, rồi so với thực tế đã biết |
| Champion / Challenger | | Model đang dùng / model mới đang thách đấu |
| Control group | | Nhóm đối chứng: nhóm không được can thiệp, để biết hiệu quả thật |
| Cross-validation | | Đánh giá model trên nhiều lần chia dữ liệu khác nhau để kết quả ổn định hơn |
| Error analysis | | Phân tích model sai ở đâu, vì sao |
| Existing solution | | Cách đang làm hiện tại (Excel, kinh nghiệm), cũng là một baseline |
| Human baseline | | Kết quả khi con người tự ước lượng, dùng làm mốc so sánh |
| Quality gate | | Bộ điều kiện bắt buộc model phải đạt mới được đưa vào sử dụng |
| Rolling-origin backtest | | Backtest lặp nhiều lần: train đến ngày T, dự báo vài ngày sau, rồi dịch T lên và lặp lại |
| Slice / Slice-based evaluation | | Một nhóm con của dữ liệu (một nhóm máu, các ngày Tết) / đánh giá riêng từng nhóm |
| Stratify | | Chia dữ liệu sao cho tỷ lệ các lớp ở train và test giống nhau |
| Time-based split | | Chia theo thời gian: dữ liệu cũ để train, dữ liệu mới để test. **Bắt buộc** với chuỗi thời gian |
| Train / Validation / Test | | Dữ liệu để học / để chỉnh tham số, chọn model / để chấm điểm cuối cùng (chỉ dùng **1 lần**) |
| `train_test_split` | | Hàm của scikit-learn chia dữ liệu **ngẫu nhiên** — không dùng cho chuỗi thời gian |
| Validation scheme | | Cách chia dữ liệu để đánh giá model |

### 6.2 Kiểm tra model ngoài metric
| Thuật ngữ | Giải thích dễ hiểu |
|---|---|
| Calibration | Xác suất / khoảng dự báo của model khớp với thực tế đến đâu |
| Confidence / Confidence measurement | Mức độ chắc chắn của model với một dự đoán / cách đo nó |
| Directional expectation test | Đổi input theo hướng đã biết thì output phải đổi đúng hướng (lịch mổ tăng → dự báo không được giảm) |
| Invariance test | Đổi thứ không liên quan thì kết quả phải giữ nguyên |
| Perturbation test | Thêm nhiễu nhỏ vào input, kết quả phải ổn định |
| Platt scaling / Isotonic | Hai phương pháp hiệu chỉnh xác suất sau khi train |
| SHAP (SHapley Additive exPlanations) | Phương pháp giải thích: mỗi feature đóng góp bao nhiêu vào một dự đoán |

### 6.3 Metric cho bài toán dự báo số (đề tài máu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Coverage | | Tỷ lệ số ngày giá trị thật nằm trong khoảng dự báo |
| MAE | Mean Absolute Error | Trung bình sai số tuyệt đối. MAE = 3 nghĩa là trung bình lệch 3 đơn vị |
| MAPE | Mean Absolute Percentage Error | Sai số theo %; không dùng được khi giá trị thật = 0 |
| MASE | Mean Absolute Scaled Error | Sai số chia cho sai số của baseline naive. < 1 nghĩa là tốt hơn baseline |
| Metric | | Chỉ số đo chất lượng |
| MSE | Mean Squared Error | Trung bình bình phương sai số, phạt nặng lỗi lớn |
| Pinball loss / Quantile loss | | Đo chất lượng dự báo phân vị (ví dụ mức 90%) |
| RMSE | Root Mean Squared Error | Căn bậc hai của MSE, cùng đơn vị với dữ liệu |
| sMAPE | symmetric MAPE | Sai số theo % dạng đối xứng |

### 6.4 Metric cho bài toán phân loại (luận văn mẫu)
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Accuracy | | Tỷ lệ dự đoán đúng. Dễ gây hiểu lầm: luôn đoán "không churn" cũng đạt 95% |
| AUC-PR / PR-AUC | Area Under the Precision-Recall Curve | Giống AUC-ROC nhưng phù hợp hơn khi lớp cần tìm rất hiếm |
| AUC-ROC | Area Under the ROC Curve | Khả năng phân biệt 2 lớp (0,5 = đoán bừa, 1 = hoàn hảo) |
| F1 | F1-score | Trung bình điều hòa của precision và recall |
| KS | Kolmogorov–Smirnov statistic | Độ tách biệt lớn nhất giữa điểm số của 2 nhóm |
| Lift / Decile | | Tỷ lệ churn của một nhóm so với trung bình / nhóm 10% (chia thành 10 phần) |
| Precision | | Trong số khách model bảo sẽ churn, bao nhiêu % churn thật |
| Recall | | Trong số khách churn thật, model bắt được bao nhiêu % |
| Recall@Top-K | | Chọn K% khách có điểm rủi ro cao nhất thì bắt được bao nhiêu % số churn |

## 7. Triển khai (deployment)

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| A/B testing | | Chia người dùng thành 2 nhóm, mỗi nhóm dùng một model, so sánh kết quả |
| API | Application Programming Interface | "Cổng" để phần mềm khác gọi tới lấy kết quả |
| Bandits | | Thuật toán tự dồn nhiều yêu cầu dự đoán hơn cho model đang tốt hơn |
| Batch prediction | | Dự đoán theo lô, định kỳ (mỗi đêm), lưu sẵn kết quả vào DB |
| Canary release | | Cho model mới chạy với một phần nhỏ trước, rồi tăng dần |
| Candidate / Production / Archived | | Model đang chờ duyệt / đang dùng / đã ngừng dùng nhưng còn lưu |
| Dashboard | | Màn hình hiển thị số liệu, biểu đồ |
| Dependencies | | Các thư viện và phiên bản mà code cần để chạy |
| Deployment / Deploy | | Triển khai: đưa model vào sử dụng thật |
| Edge / Edge device | | Chạy model ngay trên thiết bị (điện thoại, camera) thay vì server |
| Fallback / Smooth failing | | Khi model lỗi thì dùng phương án dự phòng (ví dụ seasonal naive), hệ thống không chết |
| Featurize / Predict function | | Hàm biến input thành feature / hàm dùng model ra dự đoán |
| Interleaving | | Trộn kết quả hai model trong cùng một lần hiển thị để so sánh |
| Latency | | Độ trễ: thời gian từ lúc gửi yêu cầu đến lúc có kết quả |
| ML in browser | | Chạy model ngay trong trình duyệt web |
| Model card | | Tài liệu mô tả model: làm gì, dữ liệu gì, giới hạn ở đâu |
| Model compression | | Thu nhỏ model để chạy nhanh hơn |
| Model definition / Model parameters | | Kiến trúc model / các trọng số model đã học |
| Model registry / Model store | | "Kho" lưu các phiên bản model kèm thông tin đi kèm |
| Offline | | Ngoài hệ thống chạy thật: thử nghiệm trên dữ liệu cũ. Ngược lại là online |
| Online / Real-time prediction | | Dự đoán ngay khi có yêu cầu |
| Prod | Production | Cách gọi tắt của môi trường chạy thật |
| `@Production` / Alias | | Nhãn gắn với một phiên bản model, ví dụ đánh dấu phiên bản đang được dùng thật |
| Quantization / Pruning / Distillation / Low-rank factorization | | Giảm độ chính xác số / cắt bớt phần thừa / dùng model lớn dạy model nhỏ / phân rã ma trận cho gọn |
| Rollback | | Quay lại phiên bản model trước |
| Serving | | Phục vụ dự đoán cho người dùng / hệ thống khác |
| Shadow deployment | | Model mới chạy song song, chỉ ghi lại kết quả, chưa ai dùng |
| Signature | | Mô tả input/output của model (cột gì, kiểu gì) |
| Test in production | | Thử model mới trong môi trường thật một cách an toàn |
| Version / Tag | | Phiên bản / nhãn ghi chú |

## 8. Giám sát và train lại

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Alert | | Cảnh báo tự động (email, tin nhắn) |
| Chi-square | | Kiểm định thống kê cho dữ liệu dạng nhóm |
| Concept drift | | **Quan hệ** giữa input và output thay đổi |
| Continual learning | | Học liên tục: model được cập nhật thường xuyên với dữ liệu mới |
| Covariate shift | | Phân phối **input** thay đổi |
| Data drift / Distribution shift / Drift | | Dữ liệu mới khác dữ liệu lúc train → model kém dần |
| Degenerate feedback loop / Feedback loop | | Vòng lặp xấu: dự đoán của model ảnh hưởng ngược lại dữ liệu tương lai |
| Edge case | | Trường hợp cực đoan, hiếm gặp, dễ làm model sai nặng |
| KS test | Kolmogorov–Smirnov test | Kiểm định xem hai phân phối có khác nhau không |
| Label shift | | Phân phối **output** thay đổi |
| Lineage | | Chuỗi truy vết: dự báo ← model ← run ← code + dữ liệu |
| Log | | Bản ghi những gì hệ thống đã làm |
| MMD | Maximum Mean Discrepancy | Một cách đo khác biệt giữa hai phân phối |
| Monitoring | | Giám sát: đo và cảnh báo khi có vấn đề |
| Observability | | Đủ log và thông tin để tìm ra **nguyên nhân** khi có vấn đề |
| PSI | Population Stability Index | Chỉ số đo phân phối dữ liệu thay đổi bao nhiêu (hay dùng trong ngân hàng) |
| Retrain / Retraining | | Train lại model với dữ liệu mới |
| Stateful training | | Train tiếp từ model cũ, chỉ với dữ liệu mới |
| Stateless retraining | | Train lại từ đầu trên toàn bộ dữ liệu |
| Trigger / Retrain trigger | | Điều kiện kích hoạt train lại: theo thời gian, hiệu suất, khối lượng dữ liệu, drift |

## 9. Công cụ và hạ tầng

### 9.1 Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Branch / Merge / Push / Pull | | Nhánh (bản sao riêng để sửa code mà không ảnh hưởng code chính) / gộp nhánh vào code chính / đẩy code lên GitHub / kéo code mới về — các thao tác Git |
| Built-in | | Có sẵn bên trong, không cần cài thêm |
| CD | Continuous Delivery | Tự động đóng gói và triển khai bản mới |
| CI | Continuous Integration | Tự động chạy test mỗi lần đẩy code lên |
| Cloud | | Máy chủ thuê qua internet (AWS, Google Cloud...) |
| Commit | | Một lần lưu thay đổi code vào Git |
| Config / YAML | | File cấu hình / một định dạng file cấu hình dễ đọc |
| Container | | Gói code + môi trường thành một khối chạy được ở mọi máy |
| CPU / GPU / RAM | Central Processing Unit / Graphics Processing Unit / Random Access Memory | Bộ xử lý chính / card đồ họa (train deep learning nhanh hơn) / bộ nhớ tạm |
| Crash | | Chương trình bị sập, dừng đột ngột |
| CT | Continuous Training | Tự động train lại model (chỉ có trong ML) |
| DAG | Directed Acyclic Graph | Sơ đồ tác vụ nào chạy trước, tác vụ nào chạy sau |
| DB / CSDL | Database / Cơ sở dữ liệu | Nơi lưu dữ liệu có cấu trúc, lấy ra được bằng query (ví dụ bảng các lần xuất máu) |
| Debug | | Tìm và sửa lỗi trong code |
| Dev environment / Environment | Development environment | Môi trường lập trình: máy, phiên bản Python, thư viện |
| Docker image | | "Bản mẫu" đóng gói sẵn ứng dụng; chạy image thì ra container |
| Experiment tracking | | Ghi lại mọi lần chạy thí nghiệm: tham số, kết quả, thời gian, version code và dữ liệu |
| Feature store | | Kho lưu feature dùng chung cho train và dự báo |
| Framework | | Bộ khung / thư viện lớn để xây ứng dụng (ví dụ PyTorch, FastAPI) |
| Hard-code | | Viết cứng giá trị trong code thay vì để trong file cấu hình |
| Laptop / Local | | Chạy trên máy của mình, không phải server |
| Lint | | Kiểm tra code có đúng quy ước viết không |
| Loss curve | | Biểu đồ loss qua các bước train |
| MB | Megabyte | Đơn vị dung lượng (1 MB ≈ 1 triệu byte) |
| Metadata | | Dữ liệu mô tả dữ liệu: ai tạo, lúc nào, bằng gì, metric bao nhiêu |
| ML platform | | Nền tảng dùng chung để deploy, lưu model, lưu feature cho nhiều model |
| Model generation code | | Code tạo ra model: cách chia dữ liệu, cách train, hyperparameter đã dùng |
| Module | | Một file / nhóm file code gom các hàm liên quan, import để dùng lại |
| Notebook / Jupyter notebook | | File code chạy từng ô, xen kẽ biểu đồ và ghi chú; hợp để khám phá dữ liệu |
| Orchestrator | | Công cụ điều phối nhiều tác vụ phụ thuộc nhau |
| Query | | Câu lệnh truy vấn lấy dữ liệu từ CSDL |
| Remote | | Nơi lưu từ xa (ví dụ DVC remote: chỗ cất dữ liệu ngoài máy mình) |
| Repo | Repository | Kho chứa code của dự án (quản lý bằng Git) |
| Resource management | | Quản lý tài nguyên tính toán: lập lịch, chia máy chạy các tác vụ |
| Run / Run ID | | Một lần chạy thí nghiệm / mã định danh của lần chạy đó |
| Scale | | Mở rộng quy mô (nhiều dữ liệu, nhiều model hơn) — khác với *Scaling* trong feature |
| Scheduler | | Công cụ lập lịch chạy tác vụ |
| Script | | File code chạy một việc cụ thể từ đầu đến cuối (ví dụ `train.py`) |
| Server / Máy chủ | | Máy tính chạy liên tục để phục vụ các phần mềm khác (khác với laptop cá nhân) |
| Storage / Compute | | Nơi lưu dữ liệu / nơi chạy tính toán |
| Unit test / Integration test | | Test từng hàm nhỏ / test cả hệ thống chạy nối với nhau |
| Versioning | | Quản lý phiên bản (code, dữ liệu, model) |
| VM | Virtual Machine | Máy ảo |

### 9.2 Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| Airflow / Dagster / Kubeflow / Metaflow | Các công cụ orchestration chạy pipeline (khó hơn Prefect) |
| Cron | Công cụ có sẵn trên Linux/macOS chạy lệnh theo giờ |
| Darts / sktime | Thư viện Python cho chuỗi thời gian |
| Docker / Docker Compose | Đóng gói ứng dụng thành container / chạy nhiều container cùng lúc bằng một lệnh |
| DVC (Data Version Control) | "Git cho dữ liệu": quản lý phiên bản dữ liệu lớn. *DVC hash* = mã định danh một phiên bản dữ liệu |
| Evidently AI | Phát hiện data drift, sinh báo cáo dạng trang web |
| FastAPI | Thư viện Python viết API |
| Feast | Một feature store mã nguồn mở |
| Git / GitHub | Quản lý phiên bản code / nơi lưu code trên mạng |
| GitHub Actions | Dịch vụ chạy CI/CD của GitHub |
| Grafana / Prometheus | Vẽ dashboard giám sát / thu thập số liệu vận hành |
| Great Expectations / Pandera | Kiểm tra chất lượng dữ liệu |
| Kaggle | Trang web tổ chức cuộc thi ML |
| Kubernetes | Hệ thống quản lý nhiều container trên nhiều máy |
| LaTeX | Công cụ soạn thảo tài liệu khoa học |
| MLflow (Tracking / Model Registry) | Ghi lại thí nghiệm / kho lưu các phiên bản model |
| Optuna | Tự động tune hyperparameter |
| pandas / polars | Xử lý dữ liệu dạng bảng trong Python |
| Prefect | Lập lịch và chạy pipeline tự động (dễ học nhất trong nhóm orchestration) |
| PyTorch | Thư viện Python phổ biến nhất để xây và train mạng nơ-ron (deep learning) |
| `requirements.txt` / `uv.lock` | File liệt kê thư viện Python cần cài và phiên bản cụ thể |
| scikit-learn | Thư viện Python cơ bản cho ML: chia dữ liệu, model cổ điển, metric |
| SQLite / PostgreSQL | Hệ quản trị CSDL (SQLite: một file, đơn giản; PostgreSQL: đầy đủ) |
| statsforecast / mlforecast / neuralforecast | Ba thư viện Python của Nixtla: model thống kê / model ML (LightGBM) / model deep learning |
| Streamlit | Thư viện Python làm dashboard nhanh |
| W&B (Weights & Biases) | Công cụ theo dõi thí nghiệm (có bản miễn phí) |

## 10. Học thuật và tài liệu tham khảo

| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| arXiv | | Trang đăng bài báo trước khi được duyệt |
| CITI | Collaborative Institutional Training Initiative | Khóa học online về đạo đức nghiên cứu, bắt buộc trước khi được cấp quyền MIMIC |
| Customer 360 | | Màn hình xem toàn bộ thông tin một khách hàng (trong luận văn mẫu) |
| DOI | Digital Object Identifier | Mã định danh duy nhất của một bài báo |
| FPP3 | *Forecasting: Principles and Practice*, 3rd ed. | Sách miễn phí về dự báo của Hyndman |
| Google Scholar | | Công cụ tìm bài báo khoa học |
| GVHD | Giảng viên hướng dẫn | |
| KHMT | Khoa học Máy tính | |
| MIMIC-IV | Medical Information Mart for Intensive Care | Bộ dữ liệu ICU công khai (Mỹ), cần đăng ký xin quyền |
| PhysioNet | | Trang web cung cấp MIMIC và các bộ dữ liệu y tế khác |
| PLOS ONE | | Tạp chí khoa học truy cập mở |
| PMC | PubMed Central | Kho bài báo y sinh miễn phí |
| PNAS | Proceedings of the National Academy of Sciences | Tạp chí khoa học uy tín của Mỹ |
| Preprint | | Bản bài báo chưa qua phản biện |
| Scoping review / Systematic review | | Bài tổng quan các nghiên cứu về một chủ đề |
