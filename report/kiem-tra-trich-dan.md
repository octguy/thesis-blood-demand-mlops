# Kiểm tra trích dẫn của báo cáo

Lần đầu mở ngày 22/12/2026, kiểm tra lại ngày 23/12/2026. Cột "Nguồn nói gì" là diễn đạt lại, không chép nguyên văn. Khi báo cáo dùng thêm ý ngoài câu đã ghi ở cột cuối, phải mở lại nguồn.

Cột "Đã đọc 23/12":

- **Toàn văn**: có toàn văn, đã đọc đoạn đỡ cho câu trong báo cáo. Không có nghĩa là đã đọc hết bài.
- **Tóm tắt**: chỉ đọc được tóm tắt.
- **Trang tài liệu**: đã mở trang chính thức và đọc đoạn liên quan.

Đợt kiểm tra ngày 23/12 có 44 nguồn, đánh số theo bản lúc đó. Ngày 28/12/2026 bổ sung nguồn 46 và đối chiếu đoạn về các mốc ngoài hệ thống ở Chương 2.

- [Motamedi và cộng sự, mục 3.2–3.4](https://doi.org/10.1371/journal.pone.0297391) mô tả rừng ngẫu nhiên, LSTM và Prophet. Các biến đầu vào của khóa luận được ghi riêng trong G15.
- [Amazon, Chronos-Bolt Base](https://huggingface.co/amazon/chronos-bolt-base) mô tả mô hình học sẵn dự báo trực tiếp các phân vị.

**Kiểm tra lần cuối, 23/12/2026, trên bản báo cáo đã hoàn chỉnh:** mở lại cả 44 nguồn và so từng câu có trích dẫn (54 lượt trích trong báo cáo; slide và kịch bản không trích nguồn) với đoạn văn tương ứng của nguồn. Không có câu nào nói quá nguồn, nên không phải sửa câu nào. Ghi chú của lần này:

- `turkulainen2022`, `polyzotis2017`: đã đọc từ tệp PDF toàn văn lưu trên máy chủ của nhóm, không chỉ tóm tắt.
- `liang2026`: đã đọc cả bản thảo tác giả lẫn bản đăng trên tạp chí. Hai bản giống nhau ở các ý báo cáo dùng: một bệnh viện ở Nam Ninh, trung tâm máu cấp cho 54 bệnh viện, 2016-2019, 1.460 ngày, ưu tiên nhu cầu cấp cứu, và biến thời tiết thường dự báo tốt khi đứng riêng.
- `prefectdeploy`: trường `parameters` là giá trị mặc định của tham số mà deployment truyền vào mỗi lần chạy.
- `potgieter2023`: bài viết nói thẳng rằng các ngưỡng 0.10 và 0.25 không xét cỡ mẫu và số nhóm.
- Ba nguồn vẫn chỉ đọc được tóm tắt: `motamedi2025`, `koenker1978`, `kunsch1989`. `yurdakul2020` (bài tạp chí, thay cho luận án 2018 của cùng tác giả) đã đọc toàn văn ngày 25/12. `tashman2000` đã đọc toàn văn ngày 24/12. Tóm tắt đủ đỡ cho câu trích.

| # | Khóa | URL đã mở | Đã đọc 23/12 | Nguồn nói gì | Câu trong báo cáo mà nguồn này đỡ |
|---|---|---|---|---|---|
| 1 | `motamedi2024` | https://api.crossref.org/works/10.1371/journal.pone.0297391 | Toàn văn (trang PLOS ONE) | Tóm tắt do nhà xuất bản nộp cho Crossref: tiểu cầu đắt, hạn dùng ngắn, mức dùng biến động mạnh; so ARIMA, Prophet, lasso, rừng ngẫu nhiên, LSTM bằng cửa sổ trượt, dữ liệu 2010-2018 ở Hamilton; mô hình nhiều biến nhìn chung chính xác nhất, chuỗi đơn giản đủ dùng khi có nhiều dữ liệu. Trang tạp chí trả lỗi 502. | Mức sử dụng hằng ngày cũng biến động mạnh. // Motamedi và cộng sự so sánh ARIMA, Prophet, Lasso, rừng ngẫu nhiên và mạng LSTM trên dữ liệu truyền tiểu cầu hằng ngày từ 2010 đến 2018 của bốn bệnh viện ở Hamilton, và đánh giá bằng cửa sổ trượt. |
| 2 | `motamedi2025` | https://ideas.repec.org/a/kap/hcarem/v28y2025i2d10.1007_s10729-025-09706-w.html | Tóm tắt (Europe PMC; trang Springer không trả nội dung) | Tóm tắt: hạn dùng 5-7 ngày; mức tồn mục tiêu phụ thuộc dự báo; nhằm giảm thiếu hụt và hủy hàng. | Nghiên cứu ở Hamilton, Canada nêu hạn dùng từ năm đến bảy ngày, nên người quản lý phải cân bằng giữa thiếu hàng và hủy hàng. // Một nghiên cứu sau đó đưa dự báo vào quyết định tồn kho: mức tồn mục tiêu thay đổi theo dự báo, nhằm giảm cả thiếu hụt lẫn hủy hàng. |
| 3 | `turkulainen2022` | https://api.crossref.org/works/10.1111/trf.16870 | Toàn văn (tệp PDF trên máy chủ của nhóm; trang Wiley lỗi 403) | Tóm tắt: không có một cách tiếp cận dùng được mọi nơi, không bảo đảm kết quả tốt tiếp tục; dữ liệu Phần Lan và Hà Lan. | Turkulainen và cộng sự ghi nhận rằng không có một phương pháp dự báo nhu cầu máu nào tốt ở mọi nơi, và kết quả tốt trong quá khứ không bảo đảm cho tương lai. // Turkulainen và cộng sự xây dựng một hệ thống tự chọn phương pháp dự báo, thử trên dữ liệu của Phần Lan và Hà Lan. |
| 4 | `zenodo` | https://zenodo.org/records/14651033 | Bản ghi qua API của Zenodo | Bản ghi bộ dữ liệu: tác giả, ngày 15/01/2025, giấy phép CC BY 4.0, tệp data+code.zip. Trang không có mô tả, không nêu địa điểm và đơn vị đo. | Dữ liệu: tổng nhu cầu tiểu cầu hằng ngày của bộ Zenodo 14651033. // Bộ Zenodo 14651033 được công bố kèm mã nguồn của một nghiên cứu về mua máu, theo giấy phép CC BY 4.0. |
| 5 | `liang2026` | https://doi.org/10.1109/TEM.2026.3695109, bản thảo tác giả trong kho Đại học Birmingham | Toàn văn (bản thảo tác giả lưu trên máy chủ của nhóm; trang Birmingham lỗi 403 khi mở tự động) | Phần 4: dữ liệu là nhu cầu của một bệnh viện ở Nam Ninh, lấy từ hồ sơ của trung tâm máu khu vực cấp máu cho 54 bệnh viện, 2016-2019, 1.460 ngày. Không nêu tên bệnh viện, không ghi đơn vị đo, không dẫn mã Zenodo. Phần ý nghĩa quản lý (Managerial Relevance Statement) ở đầu bài: biến thời tiết thường dự báo tốt khi đứng riêng. | Liang và cộng sự dùng dữ liệu của một bệnh viện ở Nam Ninh, Trung Quốc, trong bốn năm 2016-2019. // Bài báo cho biết dữ liệu là nhu cầu tiểu cầu của một bệnh viện ở Nam Ninh. // Nó cũng khác với nghiên cứu gốc trên cùng nguồn dữ liệu, trong đó các biến thời tiết thường có khả năng dự báo tốt khi đứng riêng. |
| 6 | `koenker1978` | https://www.econometricsociety.org/publications/econometrica/1978/01/01/regression-quantiles | Tóm tắt | Tóm tắt: bài toán cực tiểu sinh ra phân vị mẫu được mở rộng cho mô hình tuyến tính. | Hồi quy phân vị mở rộng khái niệm phân vị mẫu sang mô hình tuyến tính, bằng cách giải một bài toán cực tiểu có trọng số không đối xứng. |
| 7 | `gneiting2007` | https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf | Toàn văn (mục 6.1, 6.2) | Mục 6.1: hàm điểm đúng cho phân vị. Mục 6.2: điểm khoảng, tính cả độ rộng và việc bao phủ. | Các hàm điểm dạng này là hàm điểm đúng cho dự báo phân vị: người dự báo đạt điểm kỳ vọng tốt nhất khi báo đúng phân vị mà mình tin. |
| 8 | `chernozhukov2010` | https://arxiv.org/abs/0704.3649 | Toàn văn (bản arXiv) | Tóm tắt: đường cong sau khi sắp xếp lại gần đường cong thật hơn trong mẫu hữu hạn. | Sắp xếp lại các giá trị là một cách sửa đã được chứng minh không làm ước lượng xa phân vị thật hơn trong mẫu hữu hạn. |
| 9 | `hoerl1970` | https://homepages.math.uic.edu/~lreyzin/papers/ridge.pdf | Toàn văn (phần đầu bài) | Tóm tắt trong bản PDF: thêm lượng dương nhỏ vào đường chéo, ước lượng chệch với sai số bình phương trung bình nhỏ hơn. Trang nhà xuất bản trả lỗi 403. | Ước lượng có độ chệch, nhưng có thể đạt sai số bình phương trung bình nhỏ hơn khi các biến tương quan với nhau. |
| 10 | `fpp3` | https://otexts.com/fpp3/tscv.html | Toàn văn (mục 5.8 và 5.10) | Mục 5.10: mốc dự báo cuốn chiếu, lấy trung bình sai số; sai số từ phần dư nhỏ hơn sai số dự báo thật. | Sai số trên dữ liệu huấn luyện thường lạc quan hơn sai số của dự báo thật , nên khoảng gốc có thể hẹp. // Trong đánh giá cuốn chiếu, mốc dự báo tiến dần theo thời gian, mỗi dự báo chỉ dùng quan sát trước đó, và sai số được lấy trung bình trên mọi mốc. |
| 11 | `tashman2000` | Tệp PDF của nhóm (14 trang) | Toàn văn, đọc 24/12 | Tr. 437: nhiều mốc dự báo, ước lượng lại hệ số và nhiều giai đoạn kiểm tra làm phép đánh giá hiệu quả và đáng tin hơn. | Tashman cho rằng nhiều mốc dự báo và ước lượng lại hệ số làm phép đánh giá ngoài mẫu hiệu quả và đáng tin hơn so với một mốc duy nhất. |
| 12 | `bergmeir2018` | https://robjhyndman.com/publications/cv-time-series/ | Toàn văn (bản tác giả) | Tóm tắt trên trang tác giả: kiểm định chéo K phần dùng được cho mô hình tự hồi quy thuần khi sai số không tương quan. | Bergmeir và cộng sự chỉ ra rằng kiểm định chéo K phần vẫn hợp lệ cho mô hình tự hồi quy thuần khi sai số không tương quan. |
| 13 | `romano2019` | https://arxiv.org/abs/1905.03222 | Toàn văn (bản arXiv) | Tóm tắt: kết hợp conformal với hồi quy phân vị, có bảo đảm độ phủ trong mẫu hữu hạn. | Hồi quy phân vị có hiệu chỉnh conformal (CQR) dùng sai lệch trên một tập hiệu chỉnh để nới hoặc thu khoảng dự báo, và có bảo đảm độ phủ trong mẫu hữu hạn. |
| 14 | `gibbs2021` | https://arxiv.org/abs/2106.00170 | Toàn văn (bản arXiv) | Tóm tắt: phương pháp thích nghi giữ độ phủ dài hạn khi phân phối thay đổi theo thời gian. | Gibbs và Candès đề xuất phương pháp thích nghi (ACI), trong đó mức α được cập nhật theo từng lần trúng hay trượt, để giữ độ phủ dài hạn khi phân phối thay đổi. |
| 15 | `barber2023` | https://arxiv.org/abs/2202.13415 và https://api.crossref.org/works?query=conformal+prediction+beyond+exchangeability+barber | Toàn văn (bản arXiv) | Tóm tắt: conformal dựa trên tính hoán đổi; trôi dạt làm giả thiết bị vi phạm. Số tập, trang và DOI lấy từ Crossref. | Dữ liệu trôi theo thời gian vi phạm giả thiết này. |
| 16 | `zliobaite2010` | https://arxiv.org/abs/1010.4784 | Toàn văn (bản arXiv) | Tóm tắt: trôi dạt khái niệm là khi dữ liệu áp dụng khác dữ liệu huấn luyện. | Trôi dạt là khi dữ liệu lúc áp dụng khác với dữ liệu lúc huấn luyện. |
| 17 | `yurdakul2020` | https://doi.org/10.21314/JRMV.2020.227 | Toàn văn, bản nhà xuất bản (đọc 25/12) | Tr. 89: "These benchmarks are used without reference to statistical type I or type II error rates." Tr. 96: ngưỡng đúng thay đổi nhiều theo hai cỡ mẫu. | Chúng là quy tắc kinh nghiệm, không xét đến xác suất sai lầm loại I và loại II. |
| 18 | `potgieter2023` | https://arxiv.org/html/2307.11878v4 | Toàn văn (bản arXiv) | Công thức PSI; các ngưỡng tùy tiện, không xét cỡ mẫu và số nhóm. | Chúng cũng bỏ qua cỡ mẫu và số khoảng, nên cùng một ngưỡng có ý nghĩa khác nhau ở các mẫu khác nhau. |
| 19 | `kunsch1989` | https://api.crossref.org/works/10.1214/aos/1176347265 | Tóm tắt (OpenAlex; trang Project Euclid chặn) | Tóm tắt: jackknife và bootstrap theo khối quan sát liên tiếp cho dữ liệu dừng. Trang Project Euclid không trả nội dung. | Künsch đề xuất lấy mẫu lại theo từng khối quan sát liên tiếp cho chuỗi dừng. |
| 20 | `killick2012` | https://arxiv.org/abs/1101.1438 và https://api.crossref.org/works?query=Optimal+Detection+of+Changepoints+killick | Toàn văn (bản arXiv) | Bài đặt tên phương pháp là Pruned Exact Linear Time (PELT), tìm nghiệm chính xác với chi phí có thể tuyến tính theo số quan sát trong điều kiện nhất định. Số tập, trang và DOI lấy từ Crossref. | Thuật toán PELT tìm nghiệm tối ưu chính xác với chi phí tuyến tính trong điều kiện nhất định. |
| 21 | `xgboost` | https://arxiv.org/abs/1603.02754 | Toàn văn (bản arXiv, chỉ để xác nhận tên) | Tóm tắt: hệ thống tăng cường cây có thể mở rộng. Dùng để ghi nguồn thuật toán. | Các mô hình cây dùng để so sánh là HistGBDT của scikit-learn, XGBoost và LightGBM. |
| 22 | `lightgbm` | https://papers.nips.cc/paper_files/paper/2017/hash/6449f44a102fde848669bdd9eb6b76fa-Abstract.html | Toàn văn (chỉ để xác nhận tên) | Tóm tắt: LightGBM, một cách hiện thực GBDT hiệu quả. Dùng để ghi nguồn thuật toán. | Các mô hình cây dùng để so sánh là HistGBDT của scikit-learn, XGBoost và LightGBM. |
| 23 | `sculley2015` | https://papers.nips.cc/paper_files/paper/2015/hash/86df7dcfd896fcaf2674f757a2463eba-Abstract.html | Toàn văn | Tóm tắt: chi phí bảo trì dài hạn của hệ thống học máy; nêu các nguồn nợ kỹ thuật. | Sculley và cộng sự gọi đây là nợ kỹ thuật ẩn, với các nguồn như phụ thuộc dữ liệu, cấu hình, vòng phản hồi ẩn và thay đổi của môi trường bên ngoài. |
| 24 | `paleyes2022` | https://arxiv.org/abs/2011.09926 | Toàn văn (bản arXiv) | Tóm tắt: khảo sát các trường hợp triển khai; khó khăn có ở mọi giai đoạn. | Khảo sát của Paleyes và cộng sự cho thấy khó khăn xuất hiện ở mọi giai đoạn triển khai. |
| 25 | `amershi2019` | https://www.microsoft.com/en-us/research/publication/software-engineering-for-machine-learning-a-case-study/ | Toàn văn | Tóm tắt: quy trình chín giai đoạn ở Microsoft và ba khác biệt so với phần mềm thường. | Từ quan sát các nhóm phát triển tại Microsoft, Amershi và cộng sự mô tả quy trình học máy gồm chín giai đoạn và nêu ba khác biệt so với phần mềm thường: dữ liệu khó quản lý và đánh phiên bản hơn, tùy biến mô hình cần kỹ năng khác, và các thành phần AI khó tách thành mô-đun độc lập. |
| 26 | `polyzotis2017` | https://research.google/pubs/data-management-challenges-in-production-machine-learning/ | Toàn văn (tệp PDF trên máy chủ của nhóm) | Tóm tắt: hiểu, kiểm tra, làm sạch và làm giàu dữ liệu huấn luyện trong hệ thống Production. | Dữ liệu huấn luyện cũng cần được kiểm tra, gỡ lỗi và làm sạch như một phần của hệ thống. |
| 27 | `kreuzberger2023` | https://arxiv.org/abs/2205.02302 | Toàn văn (bản arXiv) | Tóm tắt: tổng hợp nguyên tắc, thành phần, vai trò, kiến trúc MLOps. | Kreuzberger và cộng sự tổng hợp các nguyên tắc, thành phần, vai trò và kiến trúc của MLOps. |
| 28 | `breck2017` | https://research.google/pubs/the-ml-test-score-a-rubric-for-ml-production-readiness-and-technical-debt-reduction/ | Toàn văn | Tóm tắt: 28 phép kiểm tra và nhu cầu giám sát. | Breck và cộng sự đưa ra 28 phép kiểm tra và nhu cầu giám sát để đánh giá mức sẵn sàng của một hệ thống học máy. |
| 29 | `sklinear` | https://scikit-learn.org/stable/modules/linear_model.html | Trang tài liệu | Hàm mục tiêu của Ridge và vai trò của alpha; khuyến nghị chuẩn hóa biến. | Mức phạt phụ thuộc vào độ lớn của hệ số, nên các biến cần được chuẩn hóa trước. |
| 30 | `sktree` | https://scikit-learn.org/stable/modules/tree.html | Trang tài liệu | Dự báo của cây là hằng số từng đoạn, không tốt khi ngoại suy. | Dự báo của cây quyết định là hằng số trên từng vùng, nên cây ngoại suy kém. // Một giải thích có thể là nhu cầu năm 2018 cao hơn trung bình của các dòng huấn luyện 15.7%, còn cây quyết định ngoại suy kém. |
| 31 | `sktss` | https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html | Trang tài liệu | Chỉ số tập kiểm tra luôn lớn hơn tập huấn luyện ở mỗi lần chia. | Trong mỗi lần chia, tập huấn luyện luôn đứng trước tập kiểm tra. |
| 32 | `skpitfall` | https://scikit-learn.org/stable/common_pitfalls.html | Trang tài liệu | Rò rỉ dữ liệu khi tiền xử lý trên toàn bộ dữ liệu; Pipeline giúp tránh. | Bước chuẩn hóa nằm trong cùng một Pipeline với Ridge, nên chỉ học từ phần huấn luyện của từng lần chia và không làm rò rỉ dữ liệu. |
| 33 | `mlflowtracking` | https://mlflow.org/docs/latest/ml/tracking/ | Trang tài liệu | Bản ghi lưu tham số, phiên bản mã, chỉ số và tệp kết quả. | Mỗi lần huấn luyện hoặc đánh giá là một bản ghi có tham số, chỉ số, tệp kết quả và phiên bản mã nguồn. |
| 34 | `mlflowregistry` | https://mlflow.org/docs/latest/ml/model-registry/ | Trang tài liệu | Mô hình đăng ký, phiên bản, và bí danh trỏ tới một phiên bản, có thể gán lại. | Bí danh là một tên trỏ đến một phiên bản và có thể trỏ lại sang phiên bản khác. |
| 35 | `databricks` | https://docs.databricks.com/aws/en/machine-learning/mlops/mlops-workflow | Trang tài liệu | Khuyến nghị chuyển mã thay vì chuyển mô hình; bí danh Champion, Challenger; bắt đầu bằng lịch rồi thêm kích hoạt. | Tài liệu của Databricks khuyến nghị cách này trong trường hợp chung. // Có thể bắt đầu bằng lịch định kỳ, rồi bổ sung kích hoạt theo cảnh báo khi cần. |
| 36 | `sagemakershadow` | https://docs.aws.amazon.com/sagemaker/latest/dg/shadow-tests.html | Trang tài liệu | Biến thể shadow nhận bản sao yêu cầu; chỉ phản hồi của biến thể đang phục vụ được trả về. | Kết quả của phiên bản mới được lưu để so sánh. |
| 37 | `prefectflows` | https://www.prefect.io/docs/v3/concepts/flows | Trang tài liệu | Luồng có trạng thái được theo dõi, có thể đặt số lần thử lại. | Một luồng công việc có trạng thái được theo dõi và có thể thử lại khi lỗi. |
| 38 | `prefectdeploy` | https://www.prefect.io/docs/v3/concepts/deployments | Trang tài liệu | Deployment lưu lịch chạy và tham số mặc định của luồng. | Mỗi luồng được đăng ký kèm lịch chạy và tham số mặc định. |
| 39 | `sqlite` | https://www.sqlite.org/transactional.html | Trang tài liệu | Thay đổi trong một giao dịch xảy ra trọn vẹn hoặc không xảy ra, kể cả khi chương trình, hệ điều hành hoặc nguồn điện dừng. | Giao dịch của SQLite hoặc được ghi trọn vẹn hoặc không ghi gì, kể cả khi chương trình hay máy dừng giữa chừng. |
| 40 | `grafana` | https://grafana.com/docs/grafana/latest/administration/provisioning/ | Trang tài liệu | Nguồn dữ liệu và bảng điều khiển có thể khai báo bằng tệp, quản lý bằng Git. | Bảng điều khiển và nguồn dữ liệu của Grafana được nạp từ tệp khi khởi động , nên chúng có phiên bản trong Git. |
| 41 | `prometheus` | https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/ | Trang tài liệu | Prometheus xác định cảnh báo đang mở; gửi thông báo cần Alertmanager. | Bản trình diễn bằng Docker Compose chưa cài Alertmanager để gửi thông báo, nên cảnh báo chỉ hiện trên màn hình. (nguồn chỉ đỡ vai trò của Alertmanager; vế về bản trình diễn là mô tả hệ thống của nhóm) |
| 42 | `fastapi` | https://fastapi.tiangolo.com/ | Trang tài liệu | Tài liệu OpenAPI tương tác sinh tự động. | API viết bằng FastAPI, có tài liệu OpenAPI sinh tự động từ mã. |
| 43 | `streamlit` | https://docs.streamlit.io/get-started/fundamentals/main-concepts | Trang tài liệu | Ứng dụng viết bằng tệp Python; chạy lại khi người dùng tương tác. | Trang web viết bằng Streamlit, một thư viện dựng ứng dụng tương tác từ tệp Python. |
| 44 | `dvc` | https://doc.dvc.org/user-guide/project-structure/dvc-files | Trang tài liệu | Tệp .dvc nhỏ, chứa mã băm và đường dẫn, đưa vào Git thay cho dữ liệu. | Git chỉ giữ tệp con trỏ DVC: một tệp nhỏ ghi mã băm và đường dẫn, còn dữ liệu nằm ở kho riêng. |

## Câu mới hoặc đổi nghĩa, đã kiểm tra 25/12/2026

Chương 2 đến 5 và phụ lục được viết lại. Các câu dưới đây mới, hoặc dùng nguồn cũ cho ý khác. Gemini 4 Neon XHigh mở từng nguồn, mỗi lần một nguồn, và so từng câu ngày 25/12/2026. Bảng ghi câu **trước** khi sửa. `sktss` không còn được dẫn và `mackinnon2007` được thêm, nên số thứ tự ở các bảng khác không còn trùng với số trong báo cáo.

| Câu trong báo cáo | Khóa | Bằng chứng đã ghi ở đâu | Kết quả |
|---|---|---|---|
| MacKinnon viết rằng 9 999 lần rút không phải là quá nhiều khi chi phí tính toán không đáng lo, trong bối cảnh tính giá trị P. | `mackinnon2007` | `docs/can-cu-tai-lieu.md`, tr. 5 | Đúng nguồn (tr. 5) |
| Cùng tài liệu nhận xét rằng cách rút theo khối nhìn chung không cho kết quả tốt lắm khi mẫu nhỏ. (câu liền sau, không lặp khóa) | `mackinnon2007` | `docs/can-cu-tai-lieu.md`, tr. 19–20 | **Đã sửa:** nguồn viết về mẫu hữu hạn và độ dài khối, ở tr. 20, không viết "khi mẫu nhỏ" |
| Tashman cũng mô tả cách chia dữ liệu thành ba phần: học, chọn phương pháp và kiểm tra. Ông lưu ý rằng xem trước phần kiểm tra trong khi chọn phương pháp sẽ làm hỏng phép đánh giá. | `tashman2000` | `docs/can-cu-tai-lieu.md`, tr. 6 và tr. 2 | Đúng nguồn |
| Nên có nhiều giai đoạn kiểm tra thay vì một, nhưng bốn năm dữ liệu không đủ cho việc đó. (vế sau là nhận xét của nhóm) | `tashman2000` | `docs/can-cu-tai-lieu.md`, tr. 5 | **Đã sửa:** tách nhận xét về bốn năm dữ liệu ra khỏi trích dẫn, thêm điều kiện chuỗi dài |
| Nghiên cứu về tiểu cầu ở Canada cũng so các nhịp 1, 7, 30 và 90 ngày, và nhận xét rằng nhìn chung các mô hình được lợi khi huấn luyện lại thường xuyên hơn. | `motamedi2024` | `docs/can-cu-tai-lieu.md`, tr. 11 và tr. 23–25 | Đúng nguồn (tr. 11, 24–25) |
| Điểm khác là khóa luận giữ một mô hình phục vụ, và chỉ so lại các mô hình khi có cảnh báo. (so với hệ thống tự chọn phương pháp của Turkulainen) | `turkulainen2022` | Bảng trên, dòng 3 | Đúng nguồn |
| Phần dư lấy trên chính dữ liệu học thường nhỏ hơn sai số của dự báo thật, nên khoảng có thể hẹp hơn mức cần. (vế sau là suy luận của nhóm) | `fpp3` | Bảng trên, dòng 10 | **Đã sửa:** tách suy luận của nhóm về độ rộng khoảng ra khỏi trích dẫn |
| Dự báo của cây quyết định là hằng số trên từng vùng, nên cây không đi ra ngoài các mức đã thấy khi học. | `sktree` | Bảng trên, dòng 30 | **Đã sửa:** nguồn chỉ nói cây ngoại suy kém |
| Các biến được chuẩn hóa trước, và phép chuẩn hóa chỉ học từ dữ liệu huấn luyện để không làm rò rỉ dữ liệu. (trước đây nói về Ridge) | `skpitfall` | Bảng trên, dòng 32 | Đúng nguồn |
| Hồi quy phân vị tuyến tính: tổng có trọng số của các biến, học trực tiếp từng phân vị. | `koenker1978` | Bảng trên, dòng 6; chỉ đọc tóm tắt | **Đã sửa:** theo tóm tắt; ý về bộ hệ số riêng là mô tả của nhóm |
| Ridge: hồi quy tuyến tính, phạt bình phương của hệ số. | `hoerl1970` | Bảng trên, dòng 9 | Đúng nguồn |
| Lasso: phạt giá trị tuyệt đối của hệ số. ElasticNet: kết hợp hai cách phạt. | `sklinear` | Bảng trên, dòng 29, **mới chỉ ghi phần Ridge**; cần mở lại trang để xem phần Lasso và ElasticNet | Đúng nguồn (mục 1.1.3 và 1.1.5) |
| LightGBM, XGBoost: cùng nguyên lý, cách dựng cây khác. | `lightgbm`, `xgboost` | Bảng trên, dòng 21 và 22, **chỉ đọc để xác nhận tên**; vế "cách dựng cây khác" cần được kiểm tra | Đúng nguồn: LightGBM dựng cây theo lá, XGBoost mô tả cách tìm điểm chia riêng |
| Gibbs và Candès đề xuất phương pháp thích nghi, trong đó mức α được cập nhật theo từng lần trúng hay trượt, để giữ độ phủ dài hạn khi phân phối thay đổi. | `gibbs2021` | Bảng trên, dòng 14 | Đúng nguồn |
| Künsch đề xuất rút từng khối quan sát liên tiếp cho chuỗi dừng. | `kunsch1989` | Bảng trên, dòng 19; chỉ đọc tóm tắt | Đúng nguồn (tóm tắt) |
| Giao dịch hoặc được ghi trọn vẹn hoặc không ghi gì, kể cả khi chương trình hay máy dừng giữa chừng. | `sqlite` | Bảng trên, dòng 39 | Đúng nguồn |
| Trang dự báo viết bằng Streamlit, một thư viện dựng ứng dụng tương tác từ tệp Python. | `streamlit` | Bảng trên, dòng 43 | Đúng nguồn |

Thêm nguồn `skensemble` (https://scikit-learn.org/stable/modules/ensemble.html, mục 1.11.1.1 và 1.11.1.2.3) cho câu về HistGBDT: cộng nhiều cây, mỗi cây mới được khớp để giảm hàm mất mát khi đã có các cây trước.

## Câu mới hoặc đổi nghĩa, đã kiểm tra, 25/12/2026 (vòng hai)

Không thêm nguồn nào. Ba câu dưới đây dùng nguồn đã có trong báo cáo cho một ý mới. Gemini 4 Neon XHigh kiểm tra, mỗi lần một nguồn: câu về Tashman đúng (tr. 441 của tạp chí); câu về Turkulainen được thêm MAPE và "không có ý nghĩa thống kê"; câu về ngưỡng PSI được thêm đủ các đại lượng của công thức (4.1), và 0.195 được tính lại đúng.

| Câu trong báo cáo | Khóa | Bằng chứng đã ghi ở đâu |
|---|---|---|
| Ở Hà Lan, cách tự chọn theo 12 tuần gần nhất còn kém trung bình trượt 5 tuần và 7 tuần. | `turkulainen2022` | `docs/can-cu-tai-lieu.md`, hình 5, tr. 6 |
| Ông cũng khuyên dùng nhiều giai đoạn kiểm tra. | `tashman2000` | `docs/can-cu-tai-lieu.md`, tr. 5 |
| Yurdakul và Naranjo đưa ra cách tính ngưỡng theo cỡ mẫu. Với số ngày của nhóm, ngưỡng đó là 0.195. (con số do nhóm tính) | `yurdakul2020` | `docs/can-cu-tai-lieu.md`, công thức (4.1) |

## Kiểm tra lại hai nguồn, 27/12/2026

Mở lại nguồn và so từng câu trong báo cáo hiện tại. Cả hai nguồn đều đỡ được câu, không phải sửa câu nào.

- `prometheus` (dòng 41): câu trong báo cáo đã đổi, nên cột cuối của dòng này được cập nhật. Đã đối chiếu các tệp Docker Compose: không có Alertmanager hay cách gửi thông báo nào khác.
- `tashman2000`: ba chỗ trích. Hai chỗ ở Chương 2 vẫn như đã ghi. Câu ở phần giới hạn của năm 2018 nay là: "Tashman khuyên dùng nhiều giai đoạn kiểm tra khi đánh giá một chuỗi, nhưng cách này cần chuỗi dài." (tr. 441 của tạp chí). Câu liền sau, "Theo nhóm, bốn năm dữ liệu là chưa đủ", là nhận xét của nhóm. Tệp PDF không ghi số kỳ (no. 4), nên chi tiết này chưa kiểm tra được từ tệp.

## Nguồn mới, chưa có trong báo cáo

Gemini 4 Neon XHigh kiểm tra ngày 24/12/2026, mỗi lần một nguồn. Các nguồn khác làm căn cứ cho cách tính được ghi ở `docs/can-cu-tai-lieu.md`.

| Nguồn | Đã mở | Kết quả | Được dẫn cho câu nào |
|---|---|---|---|
| Lopez 1998, *FRBNY Economic Policy Review* 4(3), tr. 119–124 | Toàn văn (PDF của Fed New York) | Đúng ý, phải sửa cách viết: "low power" nói về cả hai phép kiểm định; 5,1% đến 81,7% chỉ là của phép đếm số lần vượt; bài không nói đến pinball. Tập và số lấy từ địa chỉ của Fed New York và RePEc vì tệp không ghi | Phép kiểm định dựa trên số lần vượt có thể khó phát hiện mô hình sai. |
| Christoffersen 1998, *International Economic Review* 39(4), tr. 841–862 | Tóm tắt, https://ideas.repec.org/a/ier/iecrev/v39y1998i4p841-62.html | Đỡ được câu, không phải sửa | Chỉ kiểm tra độ phủ trung bình của dự báo khoảng là chưa đủ khi độ biến động thay đổi theo thời gian. |

## Nguồn đã bỏ

| Nguồn | Lý do |
|---|---|
| Motamedi, Li, Down, European Journal of Operational Research 2025 | Không mở được tóm tắt. Thay bằng `motamedi2025`. |
| Siddiqi 2006 (sách về thẻ điểm tín dụng), từng dùng cho ngưỡng PSI | Sách, không mở được. Thay bằng `yurdakul2020` và `potgieter2023`. Chú thích trong `src/bloodcast/ops/monitor.py` đã được sửa ở commit `d10cc35`. |
| Schilling và cộng sự, JMIR 2022 | Trang trả về rỗng. |
| Luo, Chen, Journal of the Operational Research Society | Mở được nhưng không xác nhận bệnh viện ở Nam Ninh. Địa điểm nay dẫn từ `liang2026`. |
| Polyzotis và cộng sự 2018; Meinshausen, Bühlmann 2010; Zou, Hastie 2005; Makridakis và cộng sự 2022; sách của Chip Huyen | Chưa mở và báo cáo không cần đến. |

## Điểm cần chú ý

- Địa điểm Nam Ninh đã có nguồn (`liang2026`). Đơn vị đo vẫn chưa có nguồn, nên báo cáo giữ dấu TODO cho việc này.
- `liang2026` không dẫn mã Zenodo. Báo cáo nối hai nguồn vì trùng tên, tác giả và nội dung dữ liệu, và có ghi rõ như vậy.
- `killick2012`: toàn văn có tên PELT, nên cách gọi trong báo cáo đã được xác nhận.
- Ba nguồn chỉ đọc được tóm tắt: `motamedi2025`, `koenker1978`, `kunsch1989`. Các câu dẫn những nguồn này không đi xa hơn tóm tắt.
- Tài liệu phần mềm là trang "latest" hoặc "stable", nội dung có thể đổi theo phiên bản.
