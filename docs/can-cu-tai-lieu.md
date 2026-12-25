# Tài liệu làm căn cứ cho các giá trị

**Đọc ngày 24/12/2026.** Chỉ ghi những bài đã mở và đọc đoạn được trích. Trang là số trang trong tệp PDF. Một bài báo chỉ là căn cứ cho đúng điều nó kết luận; nếu bài chỉ ủng hộ cách làm thì con số vẫn phải so trên dữ liệu của nhóm ([giao thức](giao-thuc-can-cu.md)).

## Bài báo ủng hộ trực tiếp, đi kèm phép so của nhóm

**Không bài báo nào tự nó đủ làm căn cứ cho một con số của nhóm.** Bản trước xếp bốn dòng dưới đây là "đủ"; lần kiểm tra trích dẫn ngày 24/12 cho thấy như vậy là nói quá. Căn cứ chính là phép so ở cột cuối.

| Giá trị | Bài báo, vị trí | Bài báo nói gì | Khác với nhóm ở đâu | Phép so của nhóm |
|---|---|---|---|---|
| 10.000 lần lấy mẫu | MacKinnon 2007, *Bootstrap Hypothesis Testing*, QED WP 1127, tr. 5 | "if computational cost is not a serious concern, it might be dangerous to use a value of B less than 999, and it would not be unreasonable to use B = 9999" | Bài nói về giá trị P, nhóm dùng cho khoảng tin cậy | E.2: 20 trong 22 quyết định không đổi với 1.000, 10.000, 50.000 lần; hai quyết định về shadow sát ngưỡng |
| Khối chồng nhau, độ dài cố định | MacKinnon 2007, tr. 19–20, dẫn Lahiri 1999 | "Theoretical results due to Lahiri (1999) suggest that the best approach is to use overlapping blocks of fixed length" | Trích lại, nhóm chưa đọc Lahiri. MacKinnon cũng viết (tr. 20) rằng tính chất trên mẫu hữu hạn của bootstrap theo khối nhìn chung không tốt lắm, và thường cần mẫu khá lớn mới chọn được độ dài khối | E.1: 20 trong 22 quyết định không đổi theo độ dài khối |
| Pinball trung bình ba phân vị, trọng số bằng nhau | Bracher và cộng sự 2021, *Evaluating epidemic forecasts in an interval format*, PLoS Computational Biology 17(2): e1008618, tr. 4–5, công thức (1), (2), (4) | Điểm số hợp lệ (proper) với mọi bộ trọng số không âm. Bộ trọng số "natural choice" của bài, khi áp cho một khoảng, bằng đúng hai lần pinball của nhóm | Lý do bài chọn bộ trọng số này đúng khi có nhiều khoảng, nhóm chỉ có một; bài viết trọng số khác vẫn hợp lý tùy ứng dụng | G.2: đọc lại bước 2 theo từng phân vị và MAE. Đã chạy: chỉ khi xét riêng phân vị 0,9 thì mô hình đứng đầu đổi thành Lasso (`basis/extra_weights.csv`) |
| Mức cảnh báo 6 trong 28 ngày (chỉ là mức dự phòng) | Ủy ban Basel, *MAR99 Guidance on use of the internal models approach*, tr. 7 | Vùng vàng bắt đầu tại "the point such that the probability of obtaining that number or fewer exceptions equals or exceeds 95%"; cỡ mẫu khác thì tính lại bằng nhị thức | Khung ba vùng của ngân hàng, cho độ phủ 99%. Nhóm **mượn cách tính** cho một ngưỡng và độ phủ một phía 90% ([phép tính](giao-thuc-can-cu-bo-sung.md)) | Giao thức thử ngưỡng chọn mức 7, nên mức dự phòng không được dùng |

## Bài báo chỉ ủng hộ cách làm, con số vẫn phải so

| Giá trị | Bài báo, vị trí | Bài báo nói gì | Còn thiếu gì |
|---|---|---|---|
| Các nhịp huấn luyện lại đem so (1, 7, 30, 90 ngày) | Motamedi 2024, PLOS ONE, tr. 11 | Bài đã so đúng bốn nhịp này cho nhu cầu tiểu cầu dự báo trước một ngày | Bài không chọn nhịp nào cho dữ liệu của nhóm. Mức 3 ngày là nhóm thêm |
| Huấn luyện lại thường xuyên hơn thì tốt hơn | Motamedi 2024, tr. 23–25 | "in general all the models benefit from retraining more frequently, univariate models benefit more". Lasso chỉ được lợi rõ khi huấn luyện lại **mỗi ngày**: MAE 4,88 so với 5,15, 5,12 và 5,13 ở nhịp 7, 30 và 90 ngày (bảng 3, cửa sổ hai năm). Không phải mô hình nào cũng vậy: MAE của rừng ngẫu nhiên tăng dần từ nhịp 7 đến 90 ngày (5,17, 5,42, 5,84) nhưng RMSE lại giảm (6,30, 6,13, 6,06) | Không phải kiểm định thống kê; bước 3 của nhóm tự so |
| Độ dài lịch sử dùng để học | Motamedi 2024, tr. 23 | So cửa sổ **trượt** 2 năm với 8 năm: mô hình nhiều biến "is not affected by a larger training window", mô hình một biến có thể được lợi | **Không ủng hộ riêng việc dùng toàn bộ lịch sử;** chỉ cho thấy nhiều lịch sử hơn không làm mô hình nhiều biến kém đi trong dữ liệu của họ |
| Biến thứ trong tuần và ngày lễ | Motamedi 2024, tr. 13–14 | Có khác biệt rõ giữa ngày thường và cuối tuần; gần như mọi ngày lễ có nhu cầu thấp hơn | Không nói số ngày trước và sau lễ |
| So định kỳ và chọn mô hình theo kết quả gần đây | Turkulainen 2022, Transfusion, tr. 4–6 | Chọn theo 12 tuần gần nhất tốt nhất trên dữ liệu tạo thêm (4,33%); trên dữ liệu thật phần lớn khác biệt không có ý nghĩa thống kê. Ở Phần Lan, cách chọn theo 12 tuần tốt nhất; ở Hà Lan, nó kém trung bình trượt 5 tuần và 7 tuần (hình 5, tr. 6) | Dữ liệu theo tuần, hồng cầu. 12 tuần bằng 84 ngày, dài hơn cửa sổ 28 ngày của nhóm |
| Độ dài cửa sổ chỉnh khoảng | *Rolling-Origin Conformal Prediction*, arXiv 2605.08422, tr. 4 | Khuyên chọn bằng cách so điểm Winkler trên dữ liệu kiểm chứng | Không cho con số dùng chung |
| Hệ số $\gamma$ | Gibbs và Candès 2021, arXiv 2106.00170, tr. 4 | Dùng 0,005 vì thấy đủ ổn định trên dữ liệu của họ | Là lựa chọn cho dữ liệu của họ |
| Hệ số $\gamma$ | Zaffran 2022, arXiv 2202.07282, tr. 7–8 | Kết quả tốt "with a well chosen γ"; đã thử 0,01 và 0,05 | Phải chọn theo dữ liệu |
| Mỗi thứ trong tuần phải có mặt | Li và Yu 2024, arXiv 2408.02830, mục 7 | "A common practice is to always run an experiment for at least a full week" | Bài nói về thí nghiệm A/B trực tuyến và "ít nhất một tuần", không nói bội số của 7. Dùng bội số của 7 là lập luận của nhóm: mỗi thứ xuất hiện số lần như nhau |
| Độ dài khối tự động | Công thức: Politis và White 2004, tr. 59–62 của tạp chí. Độ chính xác: Patton, Politis và White 2009, bản thảo, tr. 3 | "On average", độ dài ước lượng bằng 90–110% mức tối ưu; bảng 3 cho trung bình 0,90–1,14 và độ lệch chuẩn 0,24–0,91 | Mô phỏng AR(1) với 200 và 800 điểm. Từng chuỗi có thể lệch nhiều. Phải tính trên chuỗi của nhóm |
| Chia vai trò theo năm: 2017 chọn biến, 2018 chọn mô hình và ngưỡng, 2019 chỉ để kiểm tra | Tashman 2000, *International Journal of Forecasting* 16, tr. 2 và 6 | Tr. 6 mô tả cách chia ba phần: giai đoạn học, giai đoạn chọn phương pháp, giai đoạn kiểm tra. Tr. 2: "'peeking' at the held-out data while selecting the forecasting method pollutes the evaluation environment" | Bài không nói mỗi phần dài bao nhiêu. Nhóm đã xem số liệu 2019 từ trước, nên phải nói rõ điều này trong báo cáo |
| Mốc dự báo tiến dần, ước lượng lại hệ số khi chấm | Tashman 2000, tr. 4 | "Recalibration is the preferred procedure" | Nói về cách chấm mô hình, không nói nên huấn luyện lại bao lâu một lần khi vận hành |
| Chấm trên nhiều giai đoạn kiểm tra | Tashman 2000, tr. 5; Cerqueira và cộng sự 2020, arXiv 1905.11744, tr. 3 | "we should use multiple test periods"; ví dụ ở tr. 5 cho thấy thứ hạng các phương pháp đổi theo giai đoạn | **Nhóm chưa làm được:** mỗi quyết định chỉ dựa trên một năm. Đây là giới hạn phải ghi trong báo cáo |
| Huấn luyện lại khi có tín hiệu, so với theo lịch | Poenaru-Olaru và cộng sự 2025, bản arXiv 2510.10320, tr. 3, 6, 8–11 và bảng I | So với huấn luyện lại mỗi tháng, chỉ huấn luyện lại khi phát hiện dữ liệu đổi giảm 50–67% số lần. Sai số xấu hơn ở 8, tốt hơn ở 7 và bằng nhau ở 1 trong 16 chuỗi; xấu nhất là 19,2%. Chuỗi hay đổi đột ngột trong thời gian ngắn thì nên huấn luyện lại theo lịch | Số liệu CPU và bộ nhớ của một ngân hàng trong chín tháng. Tín hiệu là thay đổi của chuỗi, không phải sai số dự báo; bài chỉ huấn luyện lại cùng mô hình, không so nhiều mô hình. Chính sách C vẫn huấn luyện lại theo lịch và chỉ thêm cảnh báo, nên bài không chứng minh cho C. Bài nói có kiểm định Wilcoxon nhưng không nêu giá trị p. Không dùng làm căn cứ cho mức cảnh báo của nhóm |
| Giới hạn của cách đếm số ngày vượt khoảng | Lopez 1998, *Methods for Evaluating Value-at-Risk Estimates*, *FRBNY Economic Policy Review* 4(3), tr. 119–124; đoạn dẫn ở tr. 4 của tệp, bảng ở tr. 5 | Hai phép kiểm định trong bài (chỉ đếm số lần vượt; đếm và xét thêm các lần vượt có độc lập không) "can have relatively low power". Với phép chỉ đếm, khả năng phát hiện bảy mô hình sai trong mô phỏng từ 5,1% đến 81,7%. Bài cũng xét một hàm điểm có tính độ lớn của lần vượt, dùng **thêm** chứ không thay phép kiểm định | Mô phỏng tài chính, độ phủ 99%, 250 ngày; nhóm dùng một phía 90%, 28 ngày. Bài không cho mức cảnh báo nào. Suy luận **của nhóm**: cảnh báo im lặng không đủ để nói mô hình tốt, nên báo cáo xem cả pinball. Bài không nói đến pinball |
| PSI 0,10 và 0,25 | Du Pisanie và cộng sự 2023, arXiv 2303.01227, tr. 5–6; Potgieter và cộng sự, arXiv 2307.11878, tr. 3 | Hai mức này là quy ước của Lewis, khó biện minh về thống kê và không xét cỡ mẫu | **Tài liệu không ủng hộ hai con số này.** Phép so I quyết định có giữ cảnh báo PSI không |

## Hai điều tài liệu cho thấy nhóm phải sửa cách nói

1. **Nhóm dùng moving-block bootstrap**, không phải circular bootstrap như bản đầu của tài liệu này viết: các khối chồng nhau, dài cố định, không nối cuối năm với đầu năm. Đây là cách code đã làm từ đầu, và cũng là cách MacKinnon dẫn ở trên. Politis và White 2004 (tr. 61 của tạp chí) nói độ dài khối tối ưu của circular bootstrap cũng dùng được cho moving-block. Bản sửa năm 2009 chỉ sửa hằng số của stationary bootstrap, nên công thức này giữ nguyên.
2. **Cửa sổ so mô hình 28 ngày ngắn hơn 12 tuần,** mức có sai số thấp nhất trong Turkulainen 2022 trên dữ liệu tạo thêm và dữ liệu Phần Lan. Với Hà Lan, mức 6 tuần tốt hơn 12 tuần, trung bình trượt đơn giản cũng tốt hơn 12 tuần, và phần lớn khác biệt trên dữ liệu thật không có ý nghĩa thống kê. Vì vậy phép so D.3 thêm mức 84 ngày; kết quả là không mức nào tốt hơn 28 ngày rõ ràng.

## Đã đọc toàn văn sau khi bảng trên được lập (25/12/2026)

Không giá trị nào của nhóm được chọn từ hai bài này.

- Christoffersen 1998, *Evaluating Interval Forecasts*, *International Economic Review* 39(4), tr. 841–862. Một khoảng dự báo tốt khi tỷ lệ phủ trung bình đúng và các lần trượt không phụ thuộc lần trượt trước (bổ đề 1, tr. 844). Phép thử tính độc lập ở tr. 845–846 chỉ xét ngày liền trước. Nhóm chỉ dùng để mô tả khoảng dự báo, không dùng để chọn.
- Yurdakul và Naranjo 2020, *Statistical properties of the population stability index*, *Journal of Risk Model Validation* 14(4), tr. 89–100. Hai ngưỡng 0,10 và 0,25 được dùng mà không xét xác suất sai lầm (tr. 89); ngưỡng đúng thay đổi nhiều theo cỡ mẫu (tr. 96). Theo công thức (4.1) của bài, với 56 ngày gần đây, 365 ngày tham chiếu và 5 khoảng thì ngưỡng là 0,195. Công thức giả định các ngày độc lập. Trên 2017 và 2018, ngưỡng 0,195 cũng không cho kết quả rõ, nên việc bỏ PSI giữ nguyên.

## Chưa đọc toàn văn

Không dùng làm căn cứ cho giá trị nào. Nếu dẫn thì phải ghi là chỉ đọc tóm tắt hoặc dẫn lại qua bài khác.

- Lahiri 1999: chỉ biết qua MacKinnon 2007.
