# Kiểm kê số liệu

> **Lưu trữ.** Hồ sơ của các lần chạy cũ, không còn đúng với hệ thống hiện tại và không được cập nhật nữa.

Lập ngày 24/12/2026. Đây là danh sách mọi con số cần kiểm tra lại, kèm kết quả kiểm tra khi đã có.

**Tiến độ:** đã kiểm nhóm dữ liệu (DL) và điểm số (DS). Nhóm DB, NN, VH **chưa kiểm**. Các giá trị tự chọn (GT) mới có vài phép so thăm dò, ở mục 3.8.

Mục đích là trả lời câu hỏi của giảng viên: các chính sách và ngưỡng có căn cứ, hay chỉ là số tự đặt?

**Nguyên tắc:** code, chú thích trong cấu hình và tài liệu cũ là điều cần kiểm tra, không phải bằng chứng. Lý do ghi trong bảng là lý do *đã được viết ra*, không có nghĩa là lý do đúng.

## 1. Cách kiểm tra từng loại

| Loại | Mã | Cách kiểm tra |
|---|---|---|
| Sự thật về dữ liệu | DL | Đếm lại từ tệp gốc |
| Điểm số | DS | Tính lại từ dự báo đã lưu và nhu cầu gốc, không dùng code của hệ thống |
| Dự báo và quyết định mô hình | DB | Dựng lại mô hình và quy tắc một cách độc lập |
| Giá trị tự chọn | GT | Không có đúng hay sai; cần lý do, và cần so với việc không có nó |
| Số từ nguồn ngoài | NN | Mở lại nguồn |
| Số đo vận hành | VH | Đối chiếu nhật ký và gói bằng chứng |

Làm theo thứ tự DL → DS → DB, vì loại sau dựa vào loại trước. Mỗi số kết thúc ở một trong ba mức: **đúng**, **sai** hoặc **không kiểm được**. Số không kiểm được thì không đưa vào khóa luận như một sự thật.

**Thế nào là có lợi** (chốt ngày 24/12/2026, trước khi xem kết quả mới):

- **Chính sách về dự báo** (huấn luyện lại, cảnh báo, hiệu chỉnh khoảng): có lợi khi khoảng tin cậy 95% của mức giảm pinball không chứa 0. Mức giảm có đủ lớn để quan trọng hay không thì chờ bệnh viện.
- **Chính sách về an toàn** (gate, shadow): có lợi khi chặn được nhiều mô hình kém hơn so với không kiểm tra. Phải báo kèm số mô hình tốt bị từ chối nhầm.
- Báo cáo mọi phép so, kể cả phép không có lợi.

**Kết luận cho mỗi chính sách:** giữ, lựa chọn thực dụng, bỏ, hoặc chưa được thử. "Bỏ" nghĩa là không dùng nữa, nhưng vẫn lưu hồ sơ.

## 2. Mâu thuẫn thấy ngay khi đọc

Tìm thấy khi so các tài liệu với nhau. Cột cuối là kết quả kiểm tra ngày 24/12/2026.

| # | Mâu thuẫn | Ở đâu | Cần làm | Kết quả |
|---|---|---|---|---|
| M1 | Lý do chọn khoảng 80% đếm 1.090 ngày huấn luyện, nên mỗi đuôi 10% có 109 ngày. Nhưng Ridge lấy khoảng từ **365** phần dư, tức mỗi đuôi chỉ khoảng 36 ngày | Báo cáo (bảng quyết định), kịch bản, cấu hình | Viết lại lý do theo đúng mô hình đang dùng | **Còn mở.** Sửa khi viết lại khóa luận |
| M2 | Cùng Ridge, cùng năm 2018, cùng huấn luyện lại mỗi 30 ngày: pinball **3,976** ở bảng chọn mô hình, **3,979** ở bảng lịch huấn luyện lại | Báo cáo, chương 2018 | Tìm nguyên nhân. Chênh lệch này lớn hơn chênh lệch giữa lịch 30 và 90 ngày | **Đã rõ.** Hai nghiên cứu bắt đầu huấn luyện từ hai ngày khác nhau: 09/01/2016 (3,9757) và 30/01/2016 (3,9795). Dựng lại độc lập, chỉ đổi ngày này, ra đúng cả hai số. Hai số không được đặt cạnh nhau |
| M3 | Cấu hình ghi shadow 14 ngày "chưa so với độ dài khác". Báo cáo có so 14, 28 và 42 ngày | Cấu hình công khai; báo cáo; báo cáo tiến độ 3.7 | Sửa chú thích. Phép so đó dùng gradient boosting, chưa làm với Ridge | **Còn mở.** Sửa chú thích |
| M4 | Cấu hình ghi 4/5 quyết định thay mô hình là đúng (gradient boosting). Với Ridge là 1/4 | Cấu hình công khai; `nghien-cuu.md` | Sửa chú thích | **Còn mở.** Kiểm cùng DB4 |
| M5 | "Gate chưa loại ứng viên nào" chỉ đúng với Ridge. Lượt gradient boosting năm 2018 có một ứng viên bị loại (kém 8,3%, ngày 18/12) | Đề xuất 23/12; báo cáo tiến độ 3.7 | Ghi rõ là với Ridge | **Còn mở.** Kiểm cùng DB2 |
| M6 | Lưới hiệu chỉnh có 24 hay 25 cách | Giao thức và cấu hình (24); báo cáo và `nghien-cuu.md` (25) | Đếm lại, dùng một cách gọi | **Đã rõ.** Có 25 cách hiệu chỉnh (5 cửa sổ × 5 giá trị γ), cộng một phương án không hiệu chỉnh. Dùng số 25 |
| M7 | Cảnh báo độ phủ thấp năm 2018: 4 lần, 26 ngày; hoặc 7 đợt, 38 ngày | Nghiên cứu ngưỡng; diễn tập 2018 | Hai lượt chạy khác nhau; cần giải thích hoặc bỏ một | **Rõ một nửa.** 7 đợt là đúng với dự báo gốc của Adaptive; đếm lại được 39 ngày, bảng ghi 38 vì không tính ngày cuối năm. Không tái lập được "4 lần, 26 ngày": bỏ số này |
| M8 | Khoảng tin cậy năm 2018 lệch ở chữ số cuối: Adaptive − Scheduled từ −0,024 hoặc −0,023; Adaptive − Fixed từ −0,110 hoặc −0,109 | Giao thức, báo cáo; gói diễn tập, báo cáo tiến độ | Tính lại một lần, dùng một số | **Đã rõ.** Đây là nhiễu do lấy mẫu ngẫu nhiên: đổi hạt giống thì chữ số thứ ba thay đổi. Chỉ nên ghi hai chữ số thập phân |
| M9 | Dấu của độ lệch trung bình (bias): code tính dự báo − thực tế, bảng tính thực tế − dự báo | `evaluate.py`; `report_tables.py` | Dùng dự báo − thực tế ở mọi nơi | **Còn mở.** Quy ước dùng dự báo − thực tế |
| M10 | Số báo động giả mỗi năm ở ngưỡng 6: **2,1** trong tài liệu, **2,6** khi tính thử lại ngày 24/12 (ngưỡng 4: 6,4 và 7,9) | Báo cáo, báo cáo tiến độ | Viết rõ cách đếm rồi tính lại | **Số cũ không tái lập được.** Ba cách đếm cho 2,4–2,7 đợt mỗi năm ở mức 6 và 7,1–8,0 ở mức 4. Không cách nào ra 2,1 hay 6,4 |
| M11 | Mức cảnh báo thường của sai số (5,97) cao hơn mức nghiêm trọng (5,61) trong năm 2019, nên không bao giờ xuất hiện | Báo cáo, chương 2019 | Lỗi thiết kế của ngưỡng, đã được báo cáo nêu | **Còn mở.** Lỗi thiết kế của ngưỡng |

## 3. Giá trị tự chọn (GT)

Đây là phần trả lời câu hỏi của giảng viên. Cột "Đã so với" ghi những gì tài liệu nói đã làm.

### 3.1. Huấn luyện lại và cảnh báo

| Mã | Giá trị | Lý do đã viết | Đã so với | Còn thiếu |
|---|---|---|---|---|
| GT1 | Huấn luyện lại mỗi 90 ngày | Giữ nếu cách khác không hơn 1% | Không huấn luyện lại 4,004; 180 ngày 3,985; 90 ngày 3,978; 30 ngày 3,979; 7 ngày 3,987; 1 ngày 3,971 | Khoảng tin cậy cho không huấn luyện lại, 30 và 180 ngày. Lý do chọn 90 thay vì 180, vốn ít việc hơn |
| GT2 | Cảnh báo khi 6 trong 28 ngày vượt cận trên | Ít báo động giả hơn mức 4 | Mức 4: 3,971; mức 6: 3,976; không có cảnh báo: 3,984 | Các mức khác; tính lại báo động giả (M10) |
| GT3 | Hai lần xét cách nhau ít nhất 14 ngày | Quy ước | **Chưa so** | Lý do và phép so |
| GT4 | Xét lại khi cảnh báo còn mở | Cảnh báo bị chặn đêm đầu sẽ không được xét lại | Năm 2018 không kích hoạt; năm 2019 kích hoạt một lần, chưa có kết quả | Chưa được thử |
| GT5 | Cảnh báo khi 6 trong 28 ngày dưới cận dưới | Báo sớm khi nhu cầu giảm | **Chưa so**; lấy theo GT2 | Lý do riêng |
| GT6 | Cửa sổ giám sát 28 ngày | Bốn tuần trọn, mỗi thứ có bốn lần | **Chưa so** | 14 hoặc 56 ngày |

### 3.2. Gate và shadow

| Mã | Giá trị | Lý do đã viết | Đã so với | Còn thiếu |
|---|---|---|---|---|
| GT7 | Gate: ứng viên được kém tối đa 5% | Lọc thô, tránh chặn nhầm | Tính ngược: mức 0% sẽ chặn 6/11 ứng viên, trong đó 5 ứng viên sau đó thắng shadow. Ứng viên Ridge kém nhất chỉ kém 2,0% | Thử với mô hình cố ý làm kém |
| GT8 | Gate: so trên 28 ngày | Như GT6 | **Chưa so** | Độ dài khác |
| GT9 | Trong gate, ứng viên được huấn luyện lại mỗi 7 ngày, mô hình đang dùng thì không | Chấp nhận là hạn chế | **Chưa đo** | Mức thiên vị cho ứng viên |
| GT10 | Shadow 14 ngày | Dài hơn chỉ đúng thêm một ít mà chậm hơn | 14 ngày đúng hướng 47,4%; 28 ngày 53,8%; 42 ngày 60,8%. 728 cặp chồng lấn, gradient boosting | Làm lại với Ridge; so với không có shadow |
| GT11 | Shadow hòa thì thay mô hình, không cần thắng tối thiểu | Ứng viên học dữ liệu mới hơn; mức thắng lớn nhất chỉ 3,0% | **Chưa so** | Thử có mức thắng tối thiểu |

### 3.3. Các cảnh báo chỉ để báo cho người

| Mã | Giá trị | Lý do đã viết | Đã so với | Còn thiếu |
|---|---|---|---|---|
| GT12 | Sai số cao hơn 1,5 lần mức tham chiếu | Tự đặt | Phân vị 0,95 (1,569) và mức xấu nhất (1,686) của năm 2017. Năm 2017 vượt 47, 17 và 0 ngày | Tỷ lệ báo đúng và báo giả |
| GT13 | Độ phủ thấp hơn tham chiếu 0,15 | Tự đặt | 0,165 và 0,273. Năm 2017 vượt 33, 16 và 0 ngày | Như trên |
| GT14 | Mức nghiêm trọng là mức xấu nhất của năm kiểm định | Giống giới hạn trong kiểm soát quá trình | Có trong GT12, GT13 | Mâu thuẫn M11 |
| GT15 | PSI 0,10 và 0,25 | Quy ước; nguồn nói không xét cỡ mẫu | **Chưa so**. Năm 2019 mở 253 ngày | Có nên giữ cảnh báo này không |
| GT16 | PSI: 56 ngày gần nhất, 5 khoảng, so với 365 ngày, tính mỗi 7 ngày | Mỗi khoảng có khoảng 11 ngày | **Chưa so** | Lý do cho nhịp 7 ngày |

### 3.4. Mô hình và khoảng dự báo

| Mã | Giá trị | Lý do đã viết | Đã so với | Còn thiếu |
|---|---|---|---|---|
| GT17 | Khoảng 80% (phân vị 0,1; 0,5; 0,9) | Đủ số ngày ở mỗi đuôi | **Chưa so** | Sửa lý do (M1). Mức người dùng cần phải hỏi bệnh viện |
| GT18 | Mô hình Ridge | Pinball thấp nhất năm 2018 | Bảy mô hình và hai mô hình cơ sở | Chọn và chấm trên cùng năm. Năm 2019 gradient boosting cũ tốt hơn |
| GT19 | Hai biến: tổng 7 ngày trước, ngày lễ rơi vào ngày làm việc | Quy trình chọn biến | Danh sách biến đầy đủ; thêm nhu cầu hôm trước: 3,861 | Như GT18 |
| GT20 | Khoảng lấy từ 365 phần dư gần nhất | **Không thấy ghi** | So thăm dò ngày 24/12, mục 3.8 | Lý do và phép so |
| GT21 | Mức phạt Ridge: 31 giá trị từ 0,001 đến 100, chia 5 lần | **Không thấy ghi** | So thăm dò ngày 24/12, mục 3.8 | Giá trị được chọn có nằm sát biên không |
| GT22 | Hiệu chỉnh khoảng: 56 ngày, γ = 0 | Độ phủ gần 80% hơn | Lưới năm cửa sổ và năm giá trị γ, cùng phương án không hiệu chỉnh | Không giảm pinball (3,990 so với 3,984): theo định nghĩa ở mục 1 thì chưa có lợi |
| GT23 | Điền ngày thiếu bằng cùng thứ tuần trước | Không kém cách tốt nhất quá 1% | Trung vị bốn tuần và ngày hôm trước: pinball tăng 0,16%; 0,07%; 0,50% | Trung vị bốn tuần tốt hơn một ít |
| GT42 | Ba mô hình cây: tốc độ học 0,05; L2 bằng 5; tối đa 7 lá; 100 hoặc 300 vòng | Đặt cố định | **Chưa so** | Ridge có dò mức phạt còn mô hình cây thì không, nên phép so ở GT18 có thể chưa công bằng |
| GT24 | Cho phép thiếu tối đa 1 ngày trong cả lịch sử | Vừa đủ cho ngày 01/03/2019 | **Chưa so** | Giới hạn tính trên cả lịch sử nên một ngày trễ nữa sẽ làm hệ thống dừng |

### 3.5. Màn hình người dùng

Các mức này từng quyết định nhãn mà người dùng thấy. Chưa tìm thấy tài liệu nào nêu lý do.

**Đã bỏ ngày 24/12/2026** (`0655fde`): không có phép so hay tài liệu nào làm căn cứ. Trang dự báo không còn nhãn; thay vào đó là ba số đo để người đọc tự xem: số ngày nằm trong khoảng dự báo, sai số trung bình và số ngày vượt cận trên. Các dòng dưới đây được giữ làm hồ sơ và vẫn nằm trong tổng 43 giá trị, 37 giá trị không thuộc phần vận hành và 14 giá trị chưa so, vì đề xuất đã duyệt dẫn các tổng này.

| Mã | Giá trị | Lý do đã viết | Đã so với |
|---|---|---|---|
| GT25 | "Độ tin cậy thấp" khi độ phủ dưới 65% hoặc có từ 6 ngày vượt cận trên. **Đã bỏ 24/12/2026.** | **Không thấy ghi** | **Chưa so** |
| GT26 | "Cần theo dõi" khi độ phủ dưới 72% hoặc có từ 4 ngày vượt cận trên. **Đã bỏ 24/12/2026.** | **Không thấy ghi** | **Chưa so** |
| GT27 | Cần ít nhất 7 ngày có số thực mới hiện nhãn; sổ đối chiếu 14 ngày. **Đã bỏ 24/12/2026.** Số đo hiện từ ngày đầu, kèm số ngày đã so; sổ đối chiếu dùng cùng 28 ngày với các số đo (GT6) | **Không thấy ghi** | **Chưa so** |

### 3.6. Mức dùng để ra quyết định và cách tính

| Mã | Giá trị | Nguồn gốc | Ghi chú |
|---|---|---|---|
| GT28 | Chỉ đổi thông số khi tốt hơn 1% | Claude đề xuất, nhóm chấp nhận | Thay bằng định nghĩa ở mục 1 |
| GT29 | Dừng nếu Ridge kém gradient boosting quá 2% | Như trên | Không bị kích hoạt |
| GT30 | Thua ít nhất 8/12 tháng mới đổi cách điền | Như trên | |
| GT31 | "Không kém hơn" là trong vòng 1% | Đề xuất 23/12 | Không còn dùng nếu theo mục 1 |
| GT32 | Mô hình kém là kém hơn 5% trong 90 ngày sau | Đề xuất 23/12, lấy theo GT7 | Cần lý do riêng trước khi thử gate |
| GT33 | Khoảng tin cậy 95%, khối 14 ngày (kèm 7 và 28), 2.000 lần lấy mẫu | Quy ước | Kết luận có đổi theo độ dài khối không |
| GT34 | Đánh giá mô hình với nhịp huấn luyện lại 30 ngày | Quy ước | Khác nhịp 90 ngày khi vận hành |
| GT43 | PELT: mức phạt chọn trên lưới 1–10, đoạn ít nhất 4 tuần, báo nhầm tối đa 5% | Người viết code đề xuất | Chỉ dùng để đọc kết quả |
| GT35 | Thủ công: kiểm tra mỗi ngày, tuần, tháng; xử lý trong 1 giờ, 4 giờ, 1 ngày | Đề xuất 23/12 | Giả định, chờ giảng viên |

### 3.7. Vận hành

Các mức này không ảnh hưởng đến dự báo. Chỉ cần ghi là quy ước, không cần thí nghiệm.

GT36: thử lại 2 lần, cách 10 giây · GT37: chạy lúc 20:00 · GT38: 20 giây mỗi đêm khi phát lại · GT39: Dev lưu 5% dấu vết trong 30 ngày · GT40: báo lỗi sau 2 phút (API), 15 phút hoặc 26 giờ (thiếu đêm) · GT41: biên so sánh khi tái lập 1e-8.

### 3.8. Phép so thăm dò, năm 2018

Tính ngày 24/12/2026 bằng Ridge viết lại từ mô tả, không dùng code của hệ thống. Bản viết lại khớp dự báo "không huấn luyện lại" đã lưu của cả hai năm đến khoảng 13 chữ số thập phân. Số trong ngoặc là khoảng tin cậy 95%, khối 14 ngày. Đây chưa phải kết luận cho từng chính sách.

| Mã | So sánh | Chênh lệch pinball | Nhận xét |
|---|---|---|---|
| GT1 | 90 ngày trừ không huấn luyện lại, dự báo gốc | −0,025 (−0,086 đến 0,011) | Chưa thấy lợi ích rõ. Với khoảng đã hiệu chỉnh: −0,039 (−0,104 đến −0,001), sát 0. Phương án "lịch" thật, có gate và shadow: −0,038 (−0,102 đến 0,005) |
| GT1 | 1, 7, 30, 180 ngày trừ 90 ngày, dự báo gốc | −0,008; +0,008; +0,001; +0,007 | Mọi khoảng đều chứa 0: không phân biệt được |
| GT20 | Dùng mọi phần dư trừ dùng 365 phần dư | +0,046 (0,013 đến 0,090) | **365 tốt hơn dùng tất cả.** 182 và 540 ngày thì không phân biệt được với 365 |
| GT21 | Không phạt; phạt cố định 0,001 đến 10 | 3,979 đến 3,982, so với 3,978 khi dò | Việc dò mức phạt gần như không có tác dụng. Mức được chọn thường nằm sát biên dưới (0,001) |
| GT22 | Có trừ không hiệu chỉnh, Adaptive | 2018: −0,002 (−0,056 đến 0,038). 2019: −0,030 (−0,161 đến 0,048) | Không giảm pinball rõ rệt. Độ phủ tăng từ 75,9 lên 80,0% (2018) và từ 76,1 lên 78,8% (2019) |

GT22 cho thấy định nghĩa ở mục 1 có chỗ thiếu: hiệu chỉnh được đặt ra để độ phủ gần 80%, không phải để giảm pinball. Cần quyết định có xét nó theo độ phủ hay không. Năm 2019 chỉ được đọc từ kết quả đã lưu, không chạy lại.

## 4. Dữ liệu (DL)

| Mã | Số | Ở đâu | Kết quả |
|---|---|---|---|
| DL1 | Dữ liệu từ 01/01/2016 đến 31/12/2019; 1.096 dòng đến hết 2018; thiếu đúng một ngày (01/03/2019) | Báo cáo, giao thức | **Đúng** |
| DL2 | Tệp không có cột ngày, cột thứ trong tuần lệch một ngày; ngày được suy ra | Báo cáo, mục Dữ liệu | **Đúng**. Lệch đúng một ngày ở cả 1.460 dòng |
| DL3 | Nhu cầu trung bình 72,1 (2018) và 82,6 (2019); độ lệch chuẩn 18,3 và 23,9 | Báo cáo; báo cáo tiến độ 3.5 | **Đúng** |
| DL4 | Tháng 12 so với 11 tháng trước: 87,8 và 70,6 (2018); 105,6 và 80,4 (2019); 95,4 nếu bỏ ba ngày cao nhất | Báo cáo; báo cáo tiến độ 3.6 | **Đúng** |
| DL5 | Tỷ lệ tháng 12 so với phần còn lại: 1,04; 0,91; 1,24; 1,31 (2016–2019) | Báo cáo, kịch bản | **Đúng** |
| DL6 | Ngày bất thường năm 2019: 142 và 188 (01–02/02), 9 và 5 (04–05/02), 208, 186 và 207 (05, 13, 15/12) | Báo cáo, kịch bản | **Đúng** |
| DL7 | Chuỗi cấp cứu năm 2019 có 47% số ngày bằng 0 | Báo cáo, cấu hình | **Đúng** (47,3%) |
| DL8 | Nhu cầu 2018 cao hơn trung bình các dòng huấn luyện 15,7% | Báo cáo, `nghien-cuu.md` | **Đúng** |
| DL9 | Chưa biết đơn vị đo | Báo cáo | **Không kiểm được** từ tệp |

Tệp gốc trùng mã kiểm tra MD5 với bản công bố trên Zenodo.

## 5. Điểm số (DS)

Mỗi dòng là một bảng hoặc một nhóm số được tính lại cùng lúc.

| Mã | Nhóm số | Số chính | Ở đâu | Kết quả |
|---|---|---|---|---|
| DS1 | Chọn mô hình 2018: pinball, MAE, RMSE, độ phủ, tỷ lệ vượt, độ rộng của bảy mô hình và hai mô hình cơ sở | Ridge 3,976; tuyến tính khác 3,987–3,991; cây 4,256–4,273; MA7 4,228; trung bình theo thứ 4,648 | `reports/zenodo_selection.csv`; báo cáo; báo cáo tiến độ, phụ lục A; slide (gõ tay) | **Đúng** cả chín mô hình. Nhưng khoảng tin cậy của Ridge so với ba mô hình tuyến tính khác đều chứa 0: chưa thể nói Ridge tốt hơn chúng |
| DS2 | Bốn chính sách 2018, Ridge | Pinball phục vụ 4,022; 3,984; 3,971; 3,976. Độ phủ 79,7; 79,2; 79,2; 80,0% | `reports/zenodo_policy_comparison.csv`; giao thức; báo cáo; slide | **Đúng** |
| DS3 | Bốn chính sách 2018, gradient boosting | Phục vụ 4,256; 4,216; 4,220; 4,095. Gốc 4,412; 4,373; 4,384; 4,184. Khoảng cách tốt nhất – kém nhất 0,161, với Ridge là 0,051. Adaptive hơn lịch 2,87% (−0,02 đến 5,47%), 92% đến từ hai giai đoạn | Báo cáo; báo cáo tiến độ 3.3 | **Không kiểm được.** Chỉ còn bảng tóm tắt trong Git (`70831ea`), không tìm thấy dự báo từng ngày. Các phép chia phần trăm thì khớp với bảng |
| DS4 | Bốn phương án 2019 | Pinball phục vụ 5,057 (Adaptive); 5,054 (lịch); 5,087 (không huấn luyện lại); 5,423 (MA7). MAE 15,32; 15,35; 15,54; 15,95 | `report/generated/so-lieu.tex`; báo cáo; đề xuất 23/12; slide | **Đúng** |
| DS5 | MAE 2018 | 12,36; 12,36; 12,34; 13,17 | Như DS4 | **Đúng** |
| DS6 | Khoảng tin cậy của bốn cặp so sánh, hai năm, ba độ dài khối | Adaptive − lịch: −0,008 (2018) và +0,003 (2019). Lịch − không huấn luyện lại: −0,038 và −0,033. Adaptive − không huấn luyện lại: −0,046 và −0,030. Adaptive − MA7: −0,252 và −0,366 (khoảng của MA7 không được hiệu chỉnh; 52% mức hơn năm 2019 đến từ tháng 2) | Như DS4; mâu thuẫn M8 | **Đúng**. Chữ số thứ ba của khoảng tin cậy thay đổi theo lần lấy mẫu (M8) |
| DS7 | Phần trăm suy ra từ DS1–DS6 | 0,1; 0,2; 0,4; 0,6; 0,95; 1,1; 1,3; 5,6–6,0; 6,8; 6,95%; và mức giảm khi đổi sang Ridge 2,9–5,9% | Báo cáo, kịch bản, `nghien-cuu.md` | **Đúng** về phép tính. Các mức giảm 2,9–5,9% dựa vào DS3 nên chưa có dự báo gốc để kiểm |
| DS8 | Độ lệch trung bình (bias) | 2018: −2,85 và −2,80. 2019: −5,37; −4,64; −3,90; MA7 −0,50 | Mới chỉ có trong trao đổi; một phần ở `cuoi-nam.tex` (dấu ngược, M9) | **Đúng** |
| DS9 | Từng giai đoạn: tháng 1, tháng 2, tháng 12, 28 ngày cuối năm | Tháng 12: pinball 5,07 (2018) và 9,17 (2019), độ phủ 71,0% cả hai năm. 28 ngày cuối: 19/28 (Ridge), 16/28 (gradient boosting), 20/28 (không huấn luyện lại). Năm 2019: tháng 2 là 8,55; tháng 12 là 5,51 nếu bỏ ba ngày cao nhất; hai tháng này chiếm 28% tổng sai số; độ phủ theo tháng từ 68% đến 90%. MA7 tháng 12/2018: 4,98. Gradient boosting dự báo thiếu 15–22 đơn vị/ngày | `report/generated/cuoi-nam.tex`; báo cáo; báo cáo tiến độ 3.6; slide | **Đúng** với Ridge và MA7; 16/28 của gradient boosting cũng đúng. Riêng "dự báo thiếu 15–22 đơn vị": các lượt còn lưu chỉ cho 16–19, **chưa thấy** nguồn của số 22 |
| DS10 | Lượt 2019 cũ (gradient boosting) và mới, 363 ngày | 4,840 và 5,064; chênh +0,224 (−0,026 đến 0,439); pinball gốc +0,288 (0,013 đến 0,564); 4,4% | `report/generated/2019-cu-moi.tex`; báo cáo tiến độ 3.5; kịch bản | **Đúng** về mức chênh. **Kết luận về pinball gốc không chắc:** cận dưới nằm sát 0 (từ −0,007 đến 0,012 tùy lần lấy mẫu), nên không được viết là "kém hơn rõ ràng" |
| DS11 | Hiệu chỉnh khoảng 2018 | Không hiệu chỉnh 3,984, phủ 76,4%; 56 ngày 3,990, 79,7%; 182 ngày 3,979, 77,2%; γ > 0 từ 3,988 đến 4,062 | Báo cáo; giao thức; `nghien-cuu.md` | **Khớp một phần.** Tính độc lập cũng thấy hiệu chỉnh không giảm pinball, nhưng không ra đúng 3,984 và 3,990 vì đường dự báo gốc của phép so không được lưu |
| DS12 | Tần suất huấn luyện lại 1, 7, 90 ngày | 3,971; 3,987; 3,978; chênh −0,008 và +0,008 | `reports/zenodo_extra_2018/`; `phan-tich-bo-sung-2018.md` | **Đúng**. Dựng lại mô hình từ đầu ra đúng cả ba số |
| DS13 | Cộng sai lệch trung vị 14 ngày | MAE 12,36 → 13,24; tháng 12: 15,6 → 19,1 | Như DS12 | **Đúng** |
| DS14 | Thêm biến | Hôm trước: giảm 2,89% (−0,34 đến 6,32%). Thời tiết: 0/7 mô hình chọn, 4/21 trường hợp xấu đi, nặng nhất 3,05%. Đóng góp của nhóm ngày: 36,6; 76,8; 82,6% | `reports/zenodo_enrichment.csv`, `reports/zenodo_conditional.csv`; báo cáo; `nghien-cuu.md` | **Đúng** về điểm số: chấm lại 400/401 lượt thử biến, khớp hết. Phần thời tiết chỉ đối chiếu với bảng tóm tắt. **Chưa kiểm** đóng góp 36,6; 76,8; 82,6% |
| DS15 | Bốn cách đặt ngưỡng kích hoạt | Ridge 3,984; 3,983; 3,988; 3,988. Gradient boosting 4,212; 4,266; 4,382; 4,382 | `nghien-cuu.md`; cấu hình | Gradient boosting: **Đúng** cả bốn số. Ridge: **chưa kiểm**, chỉ mới thấy số tổng hợp |
| DS16 | Lịch huấn luyện lại và hiệu chỉnh với gradient boosting | 4,412; 4,369; 4,366; 4,351 · 4,110 | `nghien-cuu.md` | 4,110: **Đúng**. Bốn số còn lại: **không kiểm được**, chỉ còn bảng tóm tắt |
| DS17 | Ước tính trong đề xuất 23/12 | Một ngày thay bằng MA7 lệch thêm 0,63; độ lệch chuẩn 6,4; cần khoảng 800 sự cố | Đề xuất 23/12 | **Đúng** |
| DS18 | Lần vượt cận trên lớn nhất | 64,6 và 63,6 (2018); 80 (2019) | Báo cáo; trao đổi | **Đúng** |

## 6. Dự báo và quyết định mô hình (DB)

| Mã | Số | Ở đâu |
|---|---|---|
| DB1 | Từng dự báo của ba phương án, năm 2018 và 2019 | Hai gói bằng chứng |
| DB2 | Lần xét, thay, loại, chưa xong: 5, 4, 0, 1 (2018); 6, 3, 2, 1 (2019). Adaptive 4: 6, 3, 3, 0. Lịch: 4, 3, 0, 1 | Báo cáo tiến độ 3.3, 3.5 |
| DB3 | Điểm của từng ứng viên tại gate và shadow; raw và served ngược hướng ở 5/9 lần | Báo cáo tiến độ, phụ lục B; `2018-quyet-dinh.tex`, `2019-quyet-dinh.tex` |
| DB4 | Nhìn lại quyết định: 4/5 đúng (gradient boosting), 1/4 (Ridge), chênh tối đa 0,02 | `nghien-cuu.md`; báo cáo |
| DB5 | Số đợt và số ngày của từng cảnh báo, hai năm | `2018-canh-bao.tex`, `2019-canh-bao.tex`; mâu thuẫn M7 |
| DB6 | Cảnh báo theo độ lớn: 0 lần. Quy tắc đếm: 7 đợt, 72 ngày; 4 đợt, 60 ngày; 3 đợt năm 2017. Pinball sau khi mở cao hơn 0,38 và 0,72 | `phan-tich-bo-sung-2018.md` |
| DB7 | Điểm thay đổi nhu cầu (PELT): 409 → 489; 440 → 539; 539 → 736 đơn vị/tuần; mức phạt c = 8, báo nhầm 4,2% | `reports/zenodo_change_points*/`; báo cáo |
| DB8 | Dự báo ngày 31/12/2019: 85,9, khoảng 56,9–120,3 | Báo cáo tiến độ; `kiem-tra-man-hinh.md` |

## 7. Nguồn ngoài (NN)

`report/kiem-tra-trich-dan.md` ghi đã mở 44 nguồn ngày 23/12, trong đó năm nguồn chỉ đọc được tóm tắt. Các con số cần mở lại:

| Mã | Số | Nguồn |
|---|---|---|
| NN1 | Tiểu cầu dùng được 5–7 ngày | Motamedi 2025 (chỉ có tóm tắt) |
| NN2 | MAE của Lasso 4,88; 5,15; 5,12; 5,13 khi huấn luyện lại mỗi 1, 7, 30, 90 ngày | Motamedi 2024, bảng 3 |
| NN3 | Giảm 50–67% số lần huấn luyện lại, so với mỗi tháng | Poenaru-Olaru 2025, bảng I (đã đọc toàn văn 24/12); chưa có trong danh sách 44 nguồn |
| NN4 | Một bệnh viện ở Nam Ninh; trung tâm máu cấp cho 54 bệnh viện; 1.460 ngày | Liang 2026 |
| NN5 | PSI 0,10 và 0,25 không xét cỡ mẫu | Yurdakul 2018 (chỉ có tóm tắt), Potgieter 2023 |
| NN6 | 28 phép kiểm tra; chín giai đoạn | Breck 2017; Amershi 2019 |

## 8. Số đo vận hành (VH)

| Mã | Số | Ở đâu |
|---|---|---|
| VH1 | 365/365 đêm; 19/19 phép kiểm chứng; 1 lần ngắt năm 2018 | Báo cáo; `nhat-ky-2019.md` |
| VH2 | Thời gian mỗi đêm: trung vị 4,1 giây; lâu nhất 14,5 và 14,4 giây. Bản đo ngày 22/12: 3,2 và 16,6 giây | Báo cáo tiến độ; giao thức |
| VH3 | Số dự báo lưu vết: 435/435 (2018) và 447/447 (2019) | Báo cáo tiến độ 1.3 |
| VH4 | Tái lập trên máy khác: lệch tối đa 7,11e-14 và 8,53e-14 | `tai-lap.md` |
| VH5 | 622 phép kiểm thử | Báo cáo; bản nghiệm thu |
| VH6 | Nhịp phát lại: trung vị 20,0; bách phân vị 95 là 24,1; lớn nhất 29,7 giây | Giao thức |
| VH7 | 367 lượt chạy Prefect; 2 lần bấm để xem một trang, 5 lần để chạy kiểm chứng | `kiem-tra-man-hinh.md`; báo cáo tiến độ 1.3 |
| VH8 | Thời gian chạy lại các nghiên cứu: 6,3; 15,2; 14,0; 39,0 phút | `nghien-cuu.md` |

**Lưu ý:** VH1, VH3 và VH4 chỉ cho biết lịch sử được ghi đúng và chạy lại được. Chúng không cho biết dự báo tốt hay ngưỡng hợp lý.

## 9. Những gì đã thử, cần lập hồ sơ

Kể cả khi bị bỏ. Mỗi mục sẽ có một hồ sơ gồm: đã thử gì, vì sao, so với gì, kết quả, kết luận, và điều gì có thể làm đổi kết luận.

| Đã thử | Kết quả hiện ghi trong tài liệu | Số liên quan |
|---|---|---|
| Gradient boosting làm mô hình khởi đầu | Kém Ridge năm 2018, tốt hơn năm 2019 | DS1, DS3, DS10 |
| Dùng thời tiết | Không mô hình nào chọn | DS14 |
| Thêm nhu cầu hôm trước | Khoảng tin cậy chứa 0 | DS14 |
| Huấn luyện lại mỗi 1, 7, 30, 180 ngày hoặc không bao giờ | Chênh rất nhỏ | GT1, DS12 |
| Cảnh báo ở mức 4 ngày | Gần bằng mức 6 | GT2 |
| Cảnh báo ở mức 6 ngày | Chưa cho thấy lợi ích so với lịch | GT2, DS6 |
| Cảnh báo theo độ lớn | Không mở lần nào năm 2018 | DB6 |
| Cộng sai lệch trung vị 14 ngày | Dự báo kém đi | DS13 |
| Tìm điểm thay đổi (MAD, rồi PELT) | Bỏ sót đợt tăng mùa xuân 2018 | DB7 |
| Hiệu chỉnh khoảng thích nghi (γ > 0) | Không tốt hơn | DS11 |
| Shadow 28 và 42 ngày | Đúng hướng nhiều hơn một ít, chậm hơn | GT10 |
| Xét lại khi cảnh báo còn mở | Chưa đủ dữ liệu để biết | GT4 |
| Đổi loại mô hình khi có cảnh báo | Thử nhanh 2018, chưa có gate và shadow. Bắt đầu từ Ridge: 3,981 so với 3,976 khi không đổi. Từ LightGBM: 4,041 so với 4,273, khoảng tin cậy vẫn chứa 0 | Thăm dò 24/12 |
| Đổi loại mô hình theo lịch | Cùng phép thử. Mỗi 90 ngày: gần bằng cách theo cảnh báo. Mỗi 7 ngày, bắt đầu từ Ridge: đổi 5–18 lần, pinball cao hơn 0,12–0,26, chưa rõ về thống kê | Thăm dò 24/12 |
| Vừa theo cảnh báo vừa theo lịch 90 ngày | Cùng phép thử: không tốt hơn chỉ theo cảnh báo | Thăm dò 24/12 |

## 10. Phạm vi

- **Đã đọc:** khóa luận, slide, kịch bản, giao thức 2019, hai tài liệu họp, các tài liệu nghiên cứu và vận hành, cấu hình công khai.
- **Không gồm:** mọi dữ liệu và kết quả của bệnh viện; số trang, phiên bản phần mềm, cổng mạng, mã băm, ngày họp.
- **Cách rà:** một chương trình lấy 991 số thập phân trong tài liệu và so với danh sách này cùng các bảng được dẫn ở đây. Có 67 số không khớp trực tiếp; đã xem từng số, thêm vào danh sách hoặc xác nhận chúng thuộc một nhóm đã có. Số nguyên chỉ được rà bằng mắt, nên vẫn có thể sót.
- **Ảnh chụp màn hình** chưa được đọc từng số.
- **"Đề xuất 23/12"** trong các bảng trên là bản ở commit `91e6a29`. Bản viết lại sau đó không còn dùng GT31, GT32 và số ở DS17.
