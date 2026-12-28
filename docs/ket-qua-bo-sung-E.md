# G15. LSTM, rừng ngẫu nhiên, Prophet và ARIMA có biến ngoài

**Năm 2019, LSTM dự báo thẳng được chọn trên 2017 có điểm phạt cao hơn C 0,375 túi (p Holm = 0,01746).** Dự báo phần lệch đưa LSTM đến gần C hơn ở cả hai năm. Rừng ngẫu nhiên dự báo phần lệch có điểm thấp hơn C 0,007 túi năm 2019, nhưng khoảng 95% chứa 0.

## 1. Câu hỏi và phạm vi

**G15.** Nếu cho thêm bốn cách dự báo cùng lịch sử, lịch nghỉ và thời tiết đã biết, điểm phạt của chúng so với B và C ra sao? Phép chính ★ so dự báo trung bình của mười mạng LSTM với C trên năm 2019. Ngoài B và C, nhóm đối chiếu với trung bình đều bảy dự báo của hệ thống và ARIMA chỉ dùng nhu cầu.

[Motamedi và cộng sự (2024), mục 3.2–3.4 và bảng 1](https://doi.org/10.1371/journal.pone.0297391) dùng dữ liệu từ bốn bệnh viện ở Hamilton, Canada, giai đoạn 2010–2018. Nhóm tác giả thử cửa sổ học hai và tám năm, dự báo từng ngày của năm 2018. Lasso, rừng ngẫu nhiên và LSTM có thêm thông tin lâm sàng, chẳng hạn số bệnh nhân có kết quả xét nghiệm tiểu cầu bất thường. ARIMA và Prophet là mô hình đơn biến trong bài báo. Khóa luận đã thử Lasso và ARIMA. Ở đây nhóm bổ sung hai họ học máy còn lại, Prophet và ARIMA có biến ngoài, dùng dữ liệu và cách chấm của khóa luận. Không so trực tiếp điểm với bài báo.

[Giao thức G15](giao-thuc-bo-sung-E.md) khóa tại `f87b5428d591e0850657f2c5017539b672b894c5` sau rà soát độc lập. Toàn bộ nhu cầu là số thật của [Zenodo 14651033](https://doi.org/10.5281/zenodo.14651033). “Túi” là cách đọc chữ “unit” của nguồn, không quy đổi. Nhóm đã dùng năm 2018 để chọn mô hình và quy tắc cũ, đã xem năm 2019. G15 không thay đổi bảy mô hình, cách vận hành hoặc khuyến nghị của hệ thống.

## 2. Cách làm

**Phát lại.** Dùng lại [chương trình G6](../tools/run_gaps_b.py) để kiểm tra cả năm cách A, S1, S2, B, C mỗi năm trước khi thử mốc mới. Mô hình và ngày khớp ở cả 10 lượt. Sai lệch tuyệt đối lớn nhất của các phân vị trước và sau chỉnh khoảng là $2{,}42 \times 10^{-13}$ túi, dưới ngưỡng $10^{-8}$. B và C khởi đầu bằng hồi quy phân vị, học lại mỗi 90 ngày. C còn có cảnh báo, so bảy mô hình và chạy thử song song 28 ngày. Như [G6](ket-qua-bo-sung-B.md), bản phát lại thống kê giả định xác nhận ngay số thật và không chặn lần học lại.

**Đầu vào.** Dự báo trước một ngày. Từ 01/01/2016 tạo lịch sử, từ 30/01/2016 dùng làm dòng học. Ngày T chỉ nhận nhu cầu đến hết T−1, nhiệt độ cao nhất, thấp nhất và cờ mưa hôm trước, cùng lịch biết trước. Các mốc mới đều dùng bốn cờ về ngày lễ và tuần lân cận. Rừng và LSTM dùng thêm thứ, sáu giá trị trễ và hai trung bình trượt, còn Prophet và ARIMA có biến ngoài dùng mùa tuần. Bảy mô hình cũ giữ các nhóm biến đã chọn trên 2017. So sánh này xét toàn bộ cách dự báo, gồm cả cách biểu diễn lịch sử.

**Chọn trên 2017.** Mỗi họ thử đúng 12 cấu hình, lấy pinball trung bình ba phân vị trước chỉnh khoảng thấp nhất trên 365 ngày. Số cấu hình bằng [bước 2](giao-thuc-so-sanh.md), nhưng không có vòng chọn nhóm biến riêng, và dùng nhịp 90 ngày ngay khi dò để khớp lúc chấm. Với rừng và LSTM, chia đều lưới cho hai đích. Dự báo thẳng dùng mức nhu cầu. Dự báo lệch trừ trung bình tối đa 90 ngày trước khỏi đích, các biến trễ và trung bình trượt, rồi cộng lại mức nền khi phát. Giữ cấu hình đứng đầu của mỗi đích và xác định luôn đích đại diện cho họ. Hai năm sau không dùng để sửa lựa chọn.

- **Rừng ngẫu nhiên** dùng 300 cây, cộng ba phân vị sai số có dấu vào dự báo điểm. Khi tính sai số của một dòng học, chỉ các cây chưa học dòng đó được dự báo cho nó.
- **LSTM** một lớp, ba đầu ra, học trực tiếp bằng pinball. Ở mỗi lần học, dành 56 nhãn thật cuối trước mốc dự báo để chọn số lượt. Các tham số chuẩn hóa chỉ lấy từ phần trước 56 nhãn đó. Dừng khi 10 lượt liền không cải thiện, tối đa 100 lượt. Khởi tạo lại và học trên toàn bộ lịch sử hợp lệ đúng số lượt đã chọn. Với mỗi cấu hình, mỗi lần học đều chạy đủ hạt 42–51. Lấy trung bình từng phân vị của mười dự báo trước khi chỉnh, dùng dự báo này để chọn và so sánh.
- **Prophet** có xu hướng tuyến tính từng đoạn, mùa tuần và các biến ngoài. Cộng ba phân vị phần dư trên tập học vào dự báo điểm.
- **ARIMA có biến ngoài** giữ bậc đã chọn trên 2017. **AutoARIMA** không có biến ngoài, chọn lại bậc khi học như [điểm 50](giao-thuc-2019-v2.md). Cả hai giữ hệ số giữa hai lần học và cập nhật lịch sử từng ngày. Cộng ba phân vị sai số một bước trên tập học, bỏ 28 ngày đầu và ngày điền. Ở G15, chỉnh khoảng cả AutoARIMA để cùng điều kiện. Vì vậy điểm sau chỉnh không dùng thay điểm gốc của nghiên cứu trước.

**Chấm.** Mỗi năm bắt đầu lại vào 01/01, học trên toàn bộ lịch sử trước mốc học. Khởi động việc chỉnh khoảng bằng 112 ngày từ 11/09 năm trước, lịch học 90 ngày tính riêng cho đoạn này. Sắp ba phân vị, chặn dưới ở 0, chỉnh hai cận theo 56 sai số thật gần nhất, giữ nguyên trung vị. Trung bình bảy mô hình là trung bình đều từng phân vị rồi mới chỉnh như T3. Chấm 365 ngày năm 2018 và 364 ngày năm 2019. Ngày 01/03/2019 thiếu số thật, dùng số tuần trước để giữ lịch sử liên tục và thời tiết gần nhất đã có. Hai ARIMA giữ số điền trong chuỗi, các mô hình khác loại nhãn này. Không lấy sai số hoặc chấm ngày đó.

**Bảng chọn trên 2017. Pinball trước chỉnh khoảng** (túi)

| Họ | Điểm khi dự báo thẳng | Điểm khi dự báo lệch | Chọn cho cả hai năm | Thông số đã chọn |
| --- | ---: | ---: | --- | --- |
| LSTM | 3,76494 | 3,77016 | Thẳng | 14 bước, 8 nút ở cả hai đích |
| Rừng ngẫu nhiên | 3,77831 | 3,76004 | Lệch | Tối thiểu 30 mẫu mỗi lá, xét 50% số biến mỗi lần chia ở cả hai đích |
| Prophet | 4,15127 | – | Thẳng | Độ linh hoạt 0,05, thang tiên nghiệm 0,1, không mùa năm |
| ARIMA có biến ngoài | 3,85807 | – | Thẳng | $(1,0,1)\times(1,0,0)_7$ |

Dấu gạch ngang là đích không có trong lưới. Lúc dò, Prophet cảnh báo chuỗi ngắn hơn hai năm có thể khiến xu hướng và mùa năm khó tách rời ở các cấu hình có mùa năm. Cấu hình được chọn theo điểm không dùng mùa năm.

*Tệp* [agreement.csv](../reports/thesis_study/gaps/E/agreement.csv), [grid.csv](../reports/thesis_study/gaps/E/grid.csv). Trong bảng dò, `retained` đánh dấu cấu hình đứng đầu từng đích, `selected` đánh dấu lựa chọn chung của họ.

## 3. Điểm trên cùng ngày

**Bảng G15a. Điểm sau chỉnh khoảng**

Pinball là trung bình điểm phạt ở ba phân vị 0,1, 0,5 và 0,9. MAE là sai số tuyệt đối trung bình của trung vị. Cả hai tính bằng túi, thấp hơn là tốt hơn. Độ phủ là tỷ lệ ngày nhu cầu nằm trong khoảng 80%. Độ rộng tính bằng túi. Dấu † chỉ phương án đại diện cho từng họ theo điểm năm 2017. Hai dòng LSTM dùng dự báo trung bình mười hạt.

| 2018 | Pinball | MAE | Độ phủ | Độ rộng |
| --- | ---: | ---: | ---: | ---: |
| B | 3,9183 | 12,15 | 80,3% | 38,42 |
| C | 3,9183 | 12,15 | 80,3% | 38,42 |
| Trung bình bảy mô hình | 3,9570 | 12,26 | 80,0% | 38,30 |
| AutoARIMA | 3,9886 | 12,28 | 80,3% | 37,43 |
| LSTM thẳng † | 4,2407 | 12,75 | 80,0% | 41,45 |
| LSTM lệch | 3,9562 | 12,31 | 80,5% | 38,80 |
| Rừng thẳng | 4,2081 | 12,77 | 79,5% | 39,97 |
| Rừng lệch † | 4,0155 | 12,45 | 79,5% | 37,98 |
| Prophet † | 4,5877 | 14,08 | 79,2% | 48,15 |
| ARIMA có biến ngoài † | 4,0236 | 12,26 | 79,2% | 37,69 |

| 2019 | Pinball | MAE | Độ phủ | Độ rộng |
| --- | ---: | ---: | ---: | ---: |
| B | 4,7605 | 14,39 | 80,8% | 46,02 |
| C | 4,7718 | 14,37 | 79,7% | 45,24 |
| Trung bình bảy mô hình | 4,7253 | 14,34 | 79,9% | 45,56 |
| AutoARIMA | 4,8530 | 14,55 | 79,9% | 45,24 |
| LSTM thẳng † | 5,1465 | 15,28 | 80,8% | 50,85 |
| LSTM lệch | 4,7964 | 14,61 | 81,0% | 46,88 |
| Rừng thẳng | 4,9075 | 14,72 | 81,6% | 45,59 |
| Rừng lệch † | 4,7650 | 14,42 | 79,1% | 44,36 |
| Prophet † | 5,3172 | 16,18 | 79,7% | 51,32 |
| ARIMA có biến ngoài † | 4,9488 | 14,91 | 79,1% | 47,09 |

**Bảng G15b. Chênh lệch pinball theo cặp và khoảng 95%**

Lấy điểm ở đầu cột trừ điểm ở đầu dòng. Số dương có lợi cho cách ở đầu dòng. Chênh lệch tính trước khi làm tròn. Năm 2018, B và C trùng từng ngày. Năm 2019, C đổi mô hình hai lần.

| 2018 | B và C | Trung bình bảy mô hình | AutoARIMA |
| --- | ---: | ---: | ---: |
| LSTM thẳng † | −0,322 [−0,722 đến −0,019] | −0,284 [−0,635 đến −0,001] | −0,252 [−0,661 đến 0,085] |
| LSTM lệch | −0,038 [−0,210 đến 0,086] | 0,001 [−0,130 đến 0,108] | 0,032 [−0,163 đến 0,193] |
| Rừng thẳng | −0,290 [−0,595 đến −0,073] | −0,251 [−0,511 đến −0,047] | −0,220 [−0,529 đến 0,014] |
| Rừng lệch † | −0,097 [−0,205 đến 0,001] | −0,059 [−0,125 đến 0,016] | −0,027 [−0,145 đến 0,099] |
| Prophet † | −0,669 [−1,072 đến −0,310] | −0,631 [−0,994 đến −0,293] | −0,599 [−1,015 đến −0,227] |
| ARIMA có biến ngoài † | −0,105 [−0,230 đến 0,031] | −0,067 [−0,185 đến 0,067] | −0,035 [−0,184 đến 0,133] |

| 2019 | B | C | Trung bình bảy mô hình | AutoARIMA |
| --- | ---: | ---: | ---: | ---: |
| LSTM thẳng † | −0,386 [−0,695 đến −0,077] | ★ −0,375 [−0,679 đến −0,065] | −0,421 [−0,729 đến −0,110] | −0,293 [−0,640 đến 0,075] |
| LSTM lệch | −0,036 [−0,204 đến 0,134] | −0,025 [−0,213 đến 0,180] | −0,071 [−0,193 đến 0,047] | 0,057 [−0,201 đến 0,327] |
| Rừng thẳng | −0,147 [−0,361 đến 0,075] | −0,136 [−0,348 đến 0,084] | −0,182 [−0,403 đến 0,059] | −0,054 [−0,306 đến 0,215] |
| Rừng lệch † | −0,004 [−0,123 đến 0,136] | 0,007 [−0,136 đến 0,192] | −0,040 [−0,122 đến 0,058] | 0,088 [−0,081 đến 0,299] |
| Prophet † | −0,557 [−0,954 đến −0,117] | −0,545 [−0,934 đến −0,110] | −0,592 [−0,979 đến −0,164] | −0,464 [−0,913 đến 0,042] |
| ARIMA có biến ngoài † | −0,188 [−0,353 đến 0,040] | −0,177 [−0,340 đến 0,046] | −0,223 [−0,422 đến 0,039] | −0,096 [−0,278 đến 0,160] |

Lấy mẫu lại theo cặp, riêng từng năm, khối liền 14 ngày không vượt ngày thiếu, hạt 42. Phép ★ dùng 50.000 lần, p hai phía quy tâm, hiệu chỉnh Holm ở mức 5% cho một phép duy nhất của G15 nên p không đổi. 47 phép còn lại dùng 10.000 lần, chỉ mô tả. Các bảng có cả khối 7 và 28 ngày.

*Tệp* [scores.csv](../reports/thesis_study/gaps/E/scores.csv), [primary.csv](../reports/thesis_study/gaps/E/primary.csv), [descriptive.csv](../reports/thesis_study/gaps/E/descriptive.csv).

## 4. Độ nhạy với khởi tạo LSTM

**Bảng G15c. Phân bố điểm của mười mạng và điểm của dự báo trung bình**

| Năm và đích | Điểm trung bình | Độ lệch chuẩn mẫu | Nhỏ nhất | Lớn nhất | Điểm dự báo trung bình |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2018 · LSTM lệch | 4,0767 | 0,0850 | 3,9768 | 4,2259 | 3,9562 |
| 2018 · LSTM thẳng | 4,3638 | 0,1346 | 4,2201 | 4,5744 | 4,2407 |
| 2019 · LSTM lệch | 4,8917 | 0,0726 | 4,7681 | 4,9902 | 4,7964 |
| 2019 · LSTM thẳng | 5,2463 | 0,1118 | 5,0712 | 5,4320 | 5,1465 |

Bốn cột số đầu mô tả điểm của 10 mạng sau khi chỉnh khoảng riêng. Cột cuối chấm một dự báo chung, lấy trung bình trước khi chỉnh. Mười hạt dùng chung dữ liệu, không phải mười năm quan sát độc lập.

*Tệp* [seeds.csv](../reports/thesis_study/gaps/E/seeds.csv), điểm từng hạt trong [scores.csv](../reports/thesis_study/gaps/E/scores.csv).

## 5. Kết luận và giới hạn

**Phép chính ★.** Lấy pinball C trừ pinball LSTM thẳng năm 2019 được −0,37470 túi, khoảng 95% [−0,67910 đến −0,06499]. Với khối 7 và 28 ngày, các khoảng lần lượt là [−0,69925 đến −0,06331] và [−0,60327 đến −0,10568]. Giá trị p hai phía và p Holm cùng bằng 0,01746, p khối vòng bằng 0,01910. Theo quy tắc đã khóa, LSTM thẳng kém C trên năm này.

**Đối chiếu mô tả.** LSTM thẳng nhỉnh hơn LSTM lệch trên năm chọn, nhưng ở cả hai năm chấm thì LSTM lệch có pinball thấp hơn LSTM thẳng. Chênh lệch giữa LSTM lệch và C có khoảng chứa 0 ở cả hai năm. Không đổi đích của phép ★ sau khi biết kết quả.

Năm 2019, rừng dự báo lệch có điểm thấp nhất trong bốn mốc mới, thấp hơn C nhưng cao hơn B và trung bình bảy mô hình. Khoảng 95% của cả ba chênh lệch đều chứa 0. Prophet có điểm cao hơn B và C ở cả hai năm. ARIMA có biến ngoài có điểm cao hơn AutoARIMA ở cả hai năm, nhưng cả hai khoảng chênh lệch đều chứa 0.

**Câu có thể dùng.** Với lựa chọn dựa trên năm 2017, C có điểm phạt thấp hơn rõ ràng so với LSTM dự báo thẳng trên năm 2019. Chưa phân biệt được C với LSTM dự báo phần lệch hay rừng ngẫu nhiên dự báo phần lệch trên cùng năm. Kết quả không đủ để xếp hạng chung các họ mô hình.

**Giới hạn của ARIMA có biến ngoài.** StatsForecast trả dự báo hữu hạn nhưng không xác nhận hội tụ ở **60/60** lượt dò và **14/14** lượt học của cấu hình giữ lại, kể cả khởi động, chưa đếm bản lặp. Khi dò, 21 lượt đạt giới hạn số vòng lặp (mã 1), 39 lượt gặp vấn đề về độ chính xác số (mã 2). Năm 2018 có bảy mã 1. Năm 2019 có sáu mã 1 và một mã 2. Giữ nguyên kết quả theo giao thức. Đây là điểm của các nghiệm nhận được. Không suy ra giới hạn của họ ARIMA hay tác dụng riêng của biến ngoài vì cách chọn bậc cũng khác.

**Kiểm tra bổ sung sau khi đã xem kết quả, ngoài giao thức G15.** Với bậc đã chọn, cả năm lần học năm 2017 đều chạm giới hạn 100 vòng. Chỉ nâng lên 1.000 vòng vẫn gặp lỗi độ chính xác số, chỉ chuẩn hóa thời tiết cũng không đủ. Ma trận có đủ hạng 8, môđun nghiệm AR và MA đều trên 1,22. Chuẩn hóa bảy biến đưa số điều kiện từ 366–418 xuống 4,97–5,41. Từ năm lần học này, nhóm [chốt cách tính](giao-thuc-bo-sung-E.md) tại `97d9e98` trước khi chấm lại, dùng SARIMAX với L-BFGS và chuẩn hóa theo từng tập học, giữ nguyên bậc, đầu vào, lịch học và cách chấm. Bản mới hội tụ **14/14** lượt kể cả khởi động. Các khoảng 95% theo cặp với khối 14 ngày đều chứa 0. Phép kiểm tra chỉ mô tả, giữ nguyên điểm và kết luận đã khóa.

| Năm | Hội tụ mới | Pinball cũ | Pinball mới | Mới trừ cũ [95%] | C trừ mới [95%] |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2018 | 7/7 | 4,023610 | 4,023559 | −0,000050 [−0,000368 đến 0,000268] | −0,10527 [−0,22997 đến 0,03123] |
| 2019 | 7/7 | 4,948761 | 4,948808 | 0,000047 [−0,000271 đến 0,000377] | −0,17701 [−0,34015 đến 0,04528] |

*Tệp* [Chẩn đoán từng lần học](../reports/thesis_study/gaps/E/arimax_fits.csv), [điểm và khoảng chênh lệch](../reports/thesis_study/gaps/E/arimax_check.csv).

**Giới hạn của LSTM.** Khi học để dự báo các ngày từ 01/01 đến 31/12, mỗi lần chỉ có 702 đến 1.426 nhãn thật (không kể các lượt khởi động), trước khi tách 56 nhãn để dừng sớm. Ít ngày học là bất lợi cho mạng. Mười hạt đo độ nhạy với khởi tạo, không bổ sung thông tin lâm sàng hoặc lịch sử dài như cửa sổ tám năm của bài báo. Kết quả chỉ áp dụng cho lưới mạng nhỏ và cách huấn luyện đã thử.

**Giới hạn suy luận.** Hai năm đã được xem. Khoảng theo ngày phụ thuộc vào số lần đổi mô hình thực tế của C, có thể quá hẹp khi ít lần đổi. Khoảng 95% là mức danh nghĩa. Các phép so mô tả không hiệu chỉnh cho việc xét nhiều cặp. Chưa phân biệt được không có nghĩa là tương đương.

**Kiểm tra tái lập.** Nhóm học lại từ đầu cả sáu cấu hình giữ lại, gồm đủ mười hạt của từng đích LSTM, cho cả hai năm trên cùng CPU. Mỗi năm đối chiếu 24 chuỗi dự báo riêng và hai chuỗi trung bình, mỗi chuỗi gồm 477 ngày dự báo gốc cả khởi động. Đối chiếu phân vị đã chỉnh trên 365 ngày phát hành và điểm trên những ngày có số thật. Sai lệch lớn nhất bằng 0 ở ba phân vị gốc, ba phân vị sau chỉnh, pinball từng ngày chấm và các chỉ số tổng hợp. Số ngày trong khoảng trùng nhau. Ngưỡng đã đặt là $10^{-5}$ và yêu cầu số ngày trùng tuyệt đối. Kết quả này không đảm bảo giống đến chữ số cuối trên máy khác. Một lượt kiểm tra độc lập từ dự báo từng ngày đã tính lại cả 48 điểm dò, 60 dòng chỉ số và 48 chênh lệch với ba độ dài khối, gồm cả p của phép chính. Các kết quả khớp.

*Tệp* [fits.csv](../reports/thesis_study/gaps/E/fits.csv) ghi số lượt học LSTM và mã tối ưu ARIMA có biến ngoài, [repeat.csv](../reports/thesis_study/gaps/E/repeat.csv) ghi sai lệch.

## 6. Tái lập

Từ bản mã có G15, chuẩn bị Python 3.12 và thư viện khóa như [hướng dẫn tái lập](tai-lap.md) trong một môi trường riêng. Dùng CPU Linux ARM64. Bản chạy này dùng PyTorch 2.9.1+cpu. Các thư viện thêm chỉ phục vụ nghiên cứu. Đặt `SOURCE` trỏ tới CSV Zenodo gốc, `REFS` chứa `R2018_paid/daily_scores.csv` và `R2019/P/daily_scores.csv` của nghiên cứu gốc, `WORK` là thư mục mới ngoài kho mã. Đối chiếu mã SHA-256 của hai bảng gốc trong [agreement.csv](../reports/thesis_study/gaps/E/agreement.csv).

```bash
set -e
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m pip install torch==2.9.1 prophet==1.6.0 cmdstanpy==1.3.2 holidays==0.111 stanio==0.5.1 sympy==1.14.0 mpmath==1.3.0 setuptools==84.2.1
nice -n 15 python tools/run_gaps_e.py --source "$SOURCE" --work "$WORK" --references "$REFS"
# Kiểm tra hội tụ bổ sung, dùng bảng từng ngày vừa tạo
nice -n 15 python tools/gaps_e_convergence.py --source "$SOURCE" --work "$WORK"
nice -n 15 python -m pytest -q tests/test_gaps_b.py tests/test_gaps_e.py
```

[Chương trình](../tools/run_gaps_e.py) chạy hai tiến trình tính toán, xử lý từng họ trong [lưới](../tools/gaps_e_models.py). Từng cấu hình, năm, hạt được lưu riêng kèm mã băm. Khi bị ngắt, chạy lại cùng lệnh và thư mục. Bản lặp dùng thư mục riêng. Dự báo gốc trong `first/` và `repeat/` dưới thư mục mang mã băm, bảng từng ngày ở `$WORK/daily.csv.gz`. Các bảng tổng hợp ở [thư mục G15](../reports/thesis_study/gaps/E/). Kiểm thử bằng chuỗi nhân tạo thay nhu cầu và thời tiết từ ngày T trở đi, kiểm tra dự báo đến hết T không đổi ở cả bốn họ và cả hai đích của rừng, LSTM.
