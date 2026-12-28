# Báo cáo tiến độ đến ngày 28/12/2026

**Với chuỗi tiểu cầu này, nhóm khuyên giữ mô hình và kiểm tra số liệu mỗi đêm (S1).** Kiểm tra sớm giúp bớt dự báo sai nếu có người xử lý ngay. Chỉnh khoảng giúp độ phủ gần mục tiêu hơn trong năm 2019. Chưa thấy học lại theo lịch và đổi mô hình khi có cảnh báo giúp dự báo chính xác hơn một cách rõ ràng.

**Học lại có ích hay không còn tùy chuỗi.** Trên hồng cầu ở bệnh viện, học lại giúp giảm sai số rõ ràng. Nhóm chưa biết vì sao hai chuỗi khác nhau.

**Bản trình diễn trên AWS chạy cách C**, có cả học lại và đổi mô hình. Có thể xem lại số liệu, mã nguồn và mô hình đã tạo ra mỗi dự báo. Chưa có kết quả lượt chạy theo lịch tối 28/12.

| Hạng mục | Tình trạng | Kết quả chính |
|---|---|---|
| Dữ liệu tiểu cầu | Xong | Dựng lại ngày, phát hiện một ngày thiếu, kiểm tra từng dòng. |
| Mô hình và cách vận hành | Xong | Chọn biến và thông số cho bảy mô hình. Chạy năm cách trên cùng dữ liệu. |
| Đánh giá | Xong | Chấm hai năm, thử kết hợp các phần, đối chiếu với mô hình thống kê, học sâu và học sẵn. |
| Chạy đêm và các trang | Xong | Đã phát lại đủ 365 đêm năm 2019. Có trang nhập liệu tại máy, trang dự báo và hai nơi xem hồ sơ vận hành. |
| Diễn tập lỗi | Xong | Đã thử số liệu sai, mô hình hỏng, gián đoạn và khôi phục trên bản sao. |
| Kiểm thử và triển khai | Xong | Tự kiểm tra, quét và đưa ứng dụng lên AWS. Dịch vụ và bốn cảnh báo đều ở trạng thái bình thường. |
| Theo dõi trên AWS | Đang làm | Chờ kết quả các đêm theo lịch. Còn cảnh báo về gói phần mềm của Grafana. |
| Người khác làm lại nghiên cứu | Đang làm | Hai tác nhân phần mềm đều cần đọc mã nguồn ngoài hướng dẫn. |
| Báo cáo và bảo vệ | Đang làm | Đã có bản thảo khóa luận, 14 trang chiếu và kịch bản 15 phút. Còn thông tin cần nhóm xác nhận. |
| Đánh giá tại bệnh viện | Chưa làm | Chưa đo hiệu quả với người dùng thật, trên dữ liệu mới hay trong quyết định tồn kho. |

“Xong” tính trong phạm vi ghi ở từng dòng. Bản chạy trên AWS dùng dữ liệu lịch sử công khai. Chưa có bệnh viện dùng dự báo này để cấp phát.

<!-- Nguồn tổng hợp: report/bao-cao.tex, report/slides.tex, report/kich-ban.tex. Kết quả chạy và mốc vận hành ghi ở các mục dưới. BC = report/generated, NC = reports/thesis_study, T = NC/robustness, G = NC/gaps. -->

## 1. Nhóm dự báo gì và bằng cách nào?

- **Mỗi tối dự báo tổng số túi tiểu cầu cần cho hôm sau.** Trang dự báo ghi mức thấp, mức dự kiến và mức cao. Mức dự kiến là trung vị. Mục tiêu là số thật nằm giữa hai cận trong 80% số ngày, mỗi phía còn khoảng 10%.
- **Dữ liệu công khai.** Bộ Zenodo 14651033 ghi nhu cầu cấp cứu và thường, cùng thời tiết từ năm 2016 đến 2019. Nhóm gọi một “unit” là một túi, không quy đổi. Bài báo cùng tác giả cho thấy nhiều khả năng đây là một bệnh viện ở Nam Ninh, Trung Quốc. Tệp không xác nhận địa điểm. Lịch nghỉ lễ Trung Quốc cũng dựa vào giả định này.
- **Tệp không có cột ngày.** Tên cột thứ trong tuần lệch một ngày. Nhóm dựng ngày theo thứ tự dòng, đối chiếu thứ, tháng, năm và dừng nếu không khớp. Ngày 01/03/2019 bị thiếu. Chỉ khi tạo biến cho các ngày sau, nhóm mới lấy số cùng thứ tuần trước điền vào. Không dùng số điền để học, chỉnh khoảng hay chấm điểm.
- **Mức nền tự thay đổi.** Mô hình học phần lệch của nhu cầu so với trung bình 90 ngày vừa qua. Khi dự báo, nhóm cộng mức nền trở lại. Vì vậy giữ nguyên hệ số vẫn theo được một phần thay đổi của nhu cầu.

**Bảy mô hình trong hệ thống** gồm Ridge, Lasso, Elastic Net, hồi quy phân vị tuyến tính, HistGBDT, LightGBM và XGBoost. Bốn mô hình đầu là tuyến tính, ba mô hình sau dùng cây.

- **Chọn biến và thông số.** Dữ liệu năm 2016 chỉ dùng để học. Mọi mô hình dùng nhu cầu hôm trước và trung bình bảy ngày, đều trừ mức nền. Trên năm 2017, mỗi lần nhóm thêm nhóm biến làm điểm phạt giảm nhiều nhất, dừng khi điểm không giảm nữa. Sau đó thử 12 bộ thông số cho mỗi mô hình, giữ bộ có điểm thấp nhất.
- **Chọn mô hình khởi đầu.** Khi học lại mỗi 30 ngày, hồi quy phân vị tuyến tính đứng cuối năm 2017 nhưng đứng đầu năm 2018. Chỉ LightGBM kém nó rõ ràng năm 2018. Mô hình được chọn dùng 18 cột, gồm nhu cầu gần đây, thứ, ngày lễ, tuần sát kỳ lễ và thời tiết hôm trước.

**Năm cách vận hành** cùng bắt đầu từ hồi quy phân vị tuyến tính.

| Cách | Việc thực hiện |
|---|---|
| A | Học một lần. Giả định có người kiểm tra số liệu mỗi thứ Hai. |
| S1 | Như A, thay việc kiểm tra hằng tuần bằng kiểm tra tự động mỗi tối. |
| S2 | Như S1, chỉnh hai cận theo 56 sai số gần nhất. |
| B | Như S2, học lại mỗi 90 ngày. Giữ bản đang dùng nếu hai bản dự báo quá khác nhau. |
| C | Như B, khi nhiều ngày vượt cận trên thì so bảy mô hình, chạy thử ứng viên song song rồi xét thay. |

<!-- report/bao-cao.tex mục 4.2, 5.1–5.8. BC/nc-bien.tex, nc-mo-hinh.tex, nc-so-lieu.tex. docs/giao-thuc-2019-v2.md -->

## 2. Trên số liệu đúng, cách nào dự báo sát hơn?

**Chưa phân biệt được C với A ở cả hai năm.** Nhóm chọn cách vận hành trên năm 2018, rà lại trên cả 2017 và 2018. Chỉ kiểm tra số liệu mỗi đêm đạt tiêu chí khuyên dùng. Nhóm giữ quyết định này khi chấm năm 2019. Nhóm đã xem dữ liệu năm đó trước khi khóa giao thức nên chưa có năm kiểm tra độc lập.

**Bảng 1. Dự báo người dùng thấy trên 365 ngày năm 2018 và 364 ngày năm 2019.** Pinball là điểm phạt trung bình của ba mức dự báo. MAE là sai số tuyệt đối trung bình của trung vị. Cả hai tính bằng túi, càng thấp càng tốt. Độ phủ là tỷ lệ ngày số thật nằm trong khoảng dự báo.

| Cách | Pinball 2018 | MAE 2018 | Độ phủ 2018 | Pinball 2019 | MAE 2019 | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| A và S1 | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| S2 | 3,932 | 12,14 | 79,7% | 4,742 | 14,35 | 79,7% |
| B | 3,918 | 12,15 | 80,3% | 4,760 | 14,39 | 80,8% |
| C | 3,918 | 12,15 | 80,3% | 4,772 | 14,37 | 79,7% |

**Cách đọc các phép so.** Nhóm lấy điểm cách sau trừ điểm cách trước trên cùng ngày, trước khi làm tròn. **Số dương có lợi cho cách nêu trước.** Nhóm lấy mẫu lại theo cặp, từng khối 14 ngày để giữ liên hệ giữa các ngày gần nhau. Ngoặc vuông ghi khoảng tin cậy 95%. Nếu khoảng nằm hẳn về một phía của 0 thì ghi “rõ ràng”, nếu chứa 0 thì “chưa phân biệt được”. “Trùng” nghĩa là cùng dự báo từng ngày.

**Bảng 2. Mức giảm pinball trong các phép so đặt trước, tính bằng túi.**

| Cách đem so | Năm 2018 | Năm 2019 |
|---|---:|---:|
| C so với A | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| B so với A | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| C so với B | Trùng | −0,011 [−0,077; 0,046] |
| S1 so với A | Trùng | Trùng |
| S2 so với S1 | −0,026 [−0,046; −0,002] | 0,035 [−0,039; 0,177] |
| B so với S2 | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

- **Có thể bỏ sót khác biệt nhỏ.** Khoảng năm 2019 cho phép C kém A đến 1,30% hoặc hơn đến 2,77%. Ước tính sau khi có kết quả, muốn có 80% khả năng phát hiện thì mức giảm cần tới 3,0%.
- **So nhiều lần có thể tình cờ thấy chênh lệch.** Nhóm đặt các câu hỏi về độ bền sau khi biết kết quả hai năm. Với các phép chính trong cùng nhóm, nhóm hiệu chỉnh bằng phương pháp Holm. Nếu chưa đạt mức 5% sau hiệu chỉnh thì ghi “chưa đủ bằng chứng”. Chỉ một trong sáu phép chính về độ bền đạt mức này, liên quan đến mức nền 90 ngày. Các đối chiếu riêng chỉ để mô tả.

<!-- BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex, nc-ra-soat-tung-phan.tex. T/t6_pairs.csv, stars/comparisons.csv. -->

## 3. Vận hành mô hình (MLOps) có ích ở phần nào?

| Phần đã thử | Kết luận | Điều kiện hoặc giới hạn |
|---|---|---|
| Kiểm tra số liệu mỗi đêm | **Có ích** | So với người kiểm tra hằng tuần, nếu có người sửa ngay trong tối |
| Hiệu chỉnh khoảng | **Có ích** cho độ phủ năm 2019 | **Không** đạt tiêu chí khuyên dùng khi gộp 2017 và 2018 |
| Huấn luyện lại theo lịch | **Chưa đủ bằng chứng** trên tiểu cầu | Lợi ích giảm khi đã có mức nền cập nhật mỗi đêm |
| Cảnh báo, so bảy mô hình rồi đổi | **Chưa đủ bằng chứng** | Phần lợi năm 2018 tập trung vào một đợt |
| Cổng chặn và chạy song song (shadow) | **Có ích** trong phép thử đưa lỗi vào | Vẫn lọt bản hỏng, nhất là khi sai lệch nhỏ |
| Quay về bản trước, chạy lại, khôi phục | **Có ích** trong diễn tập | Chưa đo thời gian khôi phục trên AWS |
| Lưu căn cứ từng đêm | **Có ích** cho truy vết | Chưa thấy giúp trả lời đúng nhiều câu hơn |
| Bớt việc cho người | **Có ích** khi ít lỗi | Chưa đo số giờ làm việc thực tế |
| Tiết kiệm thời gian máy | **Không** | C tốn hơn cả A và S1 |
| Chọn C thay S1 vì dự báo chính xác hơn | **Chưa đủ bằng chứng** | Chưa có năm mới để kiểm tra |

### 3.1. Kiểm tra sớm giúp được gì khi số liệu sai?

- **Có người sửa ngay trong tối.** Mỗi tháng nhóm thử một lần từng loại lỗi ở Hình 1. Từ A sang S1, số dự báo bị lệch so với khi nhập đúng giảm từ 304 xuống 90 năm 2018 và từ 228 xuống 0 năm 2019.
- **Nếu A cũng kiểm tra mỗi tối**, S1 mất lợi thế. Nếu chờ đến thứ Hai mới sửa, B và C mỗi cách thiếu 48 dự báo cho mỗi loại lỗi năm 2019.
- **Một số sai có thể ảnh hưởng cả năm.** Gõ 4 thành 40 ngày 15/02/2018 vẫn lọt. C học từ số sai nên lệch 319 dự báo. Cộng độ lệch tuyệt đối của trung vị, C lệch 91 túi, A lệch 6.125 túi.

![Ảnh hưởng của năm loại lỗi đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình 1. So với khi nhập đúng, nếu có người sửa ngay trong tối. Các số này dùng quy tắc nghiên cứu.*

**Thử nhập cả tệp.** Trong 20 tệp, hệ thống đọc đúng 2 tệp, từ chối 16 tệp và nhận nhầm 2 tệp. Trong 16 lần từ chối có một lần báo sai tuần. Khi thiếu trọn tuần, ứng dụng yêu cầu đối chiếu với sổ có ngày. Hai lỗi được nhận nhầm cho thấy giới hạn của việc chỉ kiểm tra tổng.

- **Mất chữ số cuối.** Từ 60 thành 6, tổng giảm từ 66 xuống 12 túi. Nghiên cứu chỉ hỏi khi tổng bằng 0 hoặc trên 5 lần trung bình tối đa 90 ngày qua, khi có ít nhất 28 ngày. Mức 5 không hỏi nhầm trong 1.068 ngày thật và bắt được 1.031 lần gõ thừa số 0.
- **Tráo hai cột cấp cứu và thường.** Cả 902 ngày đều sai thành phần nhưng đúng tổng. Lỗi này vẫn lọt.
- **Khác biệt cần lưu ý khi dùng các bảng lỗi và số thao tác.** Ứng dụng còn hỏi khi tổng dưới 1/5 mức thường. Nhóm lấy nghịch đảo của 5 sau khi thấy lỗi mất chữ số, chưa thử chọn giới hạn dưới. Có 9 ngày thấp mà đúng trong 2016–2019, trong đó 5 ngày thuộc 2018–2019. Xác nhận xong, cả 730 dự báo của C khớp trong sai số cho phép.

<!-- G8: G/C/G8_files.csv, commit df53b4c, BC/nc-so-khac-thuong.tex. BC/vh2018-chot-loi-bang.tex, vh2019-loi-bang.tex, vh2019-ky-su-bang.tex. -->

### 3.2. Khoảng dự báo có sát mức 80% không?

- **Năm 2019, từ S1 sang S2**, độ phủ tăng từ 72,3% [67,0; 77,7] lên 79,7% [74,2; 83,8]. Số ngày vượt mức cao giảm từ 54 xuống 39. Đổi lại, khoảng rộng từ 36,9 lên 45,7 túi, cùng một trung vị.
- **Vì sao chưa khuyên dùng S2?** Nhóm chọn 56 sai số vì khi thử trên mô hình khởi đầu năm 2018, độ phủ tăng từ 76,4% lên 80,3%. Nhưng gộp năm 2017 và 2018, S2 kém S1 rõ ràng về pinball, −0,019 [−0,035; −0,003].
- **Độ phủ cả năm che mất những lúc khoảng quá hẹp.** Quý đầu năm 2019, A chỉ đạt 61,8%, C đạt 79,8%. Tính riêng từng thứ của cả năm, C đạt 90,4% vào thứ Hai nhưng chỉ 73,1% vào Chủ nhật.

![Độ phủ theo cách vận hành](../figures/bao-cao-2026-12-26/do-phu.png)

*Hình 2. A và S1 cùng độ phủ. Không cần học lại để chỉnh khoảng.*

<!-- T9: T/t9_calibration.csv. BC/nc-ket-qua-do-phu.tex, nc-chinh-khoang.tex, nc-ra-soat-tung-phan.tex, vh2019-chinh-sach.tex. -->

### 3.3. Vì sao huấn luyện lại giúp ít trên tiểu cầu?

**Nhóm thử bỏ mức nền 90 ngày.** Với hồi quy phân vị và LightGBM, nhóm so học lại mỗi 90 ngày với học một lần, trước khi chỉnh khoảng. Bảng dưới lấy trung bình hai mô hình, gộp năm 2018 và 2019.

| Đại lượng cần dự báo | Mức giảm pinball [95%], túi |
|---|---:|
| Nhu cầu | 0,092 [0,039; 0,152] |
| Phần lệch so với mức nền | −0,007 [−0,026; 0,005] |
| Chênh lệch giữa hai mức giảm, tính trước khi làm tròn | **0,100 [0,049; 0,161]** |

- **Mức nền làm giảm lợi ích của học lại.** Đây là phép duy nhất trong sáu phép chính về độ bền còn rõ sau hiệu chỉnh Holm (p = 0,00564). Riêng LightGBM có mức nền, học lại còn kém rõ năm 2019, −0,032 [−0,064; −0,006].
- **Nhịp 90 ngày** là nhịp thưa nhất chưa kém rõ nhịp cho điểm thấp nhất năm 2018. So với học một lần, lợi ích chỉ 0,0009 [−0,0160; 0,0135]. Trong sáu lần học lại của B đủ 90 ngày để so, một lần kém rõ, năm lần chưa phân biệt được.
- **Học đến hết 2016 rồi chạy liền ba năm.** Lấy trung bình qua bảy mô hình khởi đầu, gộp 2018 và 2019, B so với S2 là 0,012 [−0,022; 0,043], C so với B là 0,008 [−0,036; 0,052]. Riêng năm 2019, C so với B là −0,021 [−0,110; 0,048]. Nếu B chỉ học từ 337 ngày gần nhất thì kém S2 khi gộp hai năm, −0,090 [−0,158; −0,026]. Chưa tách được ảnh hưởng của tuổi mô hình và của năm quan sát.

<!-- T4, T5, T10: T/stars/comparisons.csv, T/T4/comparisons.csv, T/T5/comparisons.csv. BC/nc-nhip.tex, nc-ket-qua-huan-luyen-lai.tex. Hồng cầu chỉ nêu kết luận chung ở trang đầu. -->

### 3.4. Cảnh báo có giúp đổi đúng mô hình?

- **Quyết định mỗi đêm.** Khi ít nhất 7 trong 28 ngày có số thật gần nhất vượt mức cao, C mở cảnh báo. Giữa hai lần so phải có ít nhất 28 ngày có số thật. C so bảy mô hình trên 28 ngày gần nhất. Ứng viên phải có điểm thấp hơn cả lúc so và sau 28 ngày chạy song song. Hòa thì giữ bản đang dùng.
- **Chỉ một đợt quyết định kết quả năm 2018.** Khi chọn mức cảnh báo, nhóm thử bảy mô hình khởi đầu và chạy song song 14 ngày. Mức 7 hơn tắt cảnh báo 0,042 [0,008; 0,090], nhưng p sau Holm là 0,231. Bỏ tháng 4 thì không còn lần đổi nào. Cũng nhờ đợt này, so trên 28 ngày hơn trung bình các cửa sổ 14, 56 và 84 ngày là 0,052 [0,021; 0,090].
- **Chạy song song để chặn bản hỏng.** Tỷ lệ lọt từ 60,4% khi không chạy giảm còn 12,0% khi chạy 21 ngày và 11,2% khi chạy 28 ngày. Nhóm lấy thời gian ngắn nhất có tỷ lệ lọt chưa cao hơn rõ ràng so với mức thấp nhất.

![Ba thông số vận hành](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Hình 3. Các mức đã thử năm 2018. Chữ đậm là mức đang dùng. Trục pinball không bắt đầu từ 0.*

- **Với mô hình khởi đầu đã chọn**, C không đổi lần nào năm 2018. Năm 2019, C mở cảnh báo 5 lần, so 2 lần và đổi 2 lần. Lasso hơn 2,0% khi chạy thử nhưng kém 0,7% trong 90 ngày sau. Với Ridge chỉ còn 13 ngày để chấm.
- **Nếu lần lượt bắt đầu bằng từng mô hình**, C so với B năm 2019 là −0,011 [−0,045; 0,014]. Qua hai năm có 10 lần đổi, chỉ 6 lần đủ 90 ngày để chấm. Có 5/6 lần đi đúng hướng. Gộp các lần đổi gần nhau về cùng mô hình thì chỉ 2/3 đợt đủ ngày đi đúng hướng.
- **Có đợt tăng mà không cảnh báo.** Ở 3/8 đợt tăng, không mô hình nào mở cảnh báo mới. Hạ mức xuống 4/28, so trên 14 ngày và chạy song song 7 ngày, so với C năm 2019 là 0,042 [−0,025; 0,081]. Học lại ngay khi cảnh báo so với B là −0,002 [−0,007; 0,006].
- **Đổi tháng bắt đầu.** Chạy liên tục từ đầu từng tháng năm 2018, chấm cùng 364 ngày năm 2019. Điểm C cao hơn B từ 0,008 đến 0,055 ở cả 12 lịch, từng khoảng đều chứa 0. Với C, tháng 1 so với trung bình các tháng khác là −0,0001 [−0,0211; 0,0162], p sau Holm là 0,991. Các lịch dùng chung dữ liệu.

<!-- T3, T6, T11, G5: T/T3/events.csv, T/T3/comparisons.csv, T/t6_previous.csv, T/T11/comparisons.csv, G/B/primary.csv, G/B/descriptive.csv. NC/basis/compare_days.csv, BC/nc-canh-bao.tex, nc-song-song.tex, nc-ket-qua-doi-mo-hinh.tex. -->

### 3.5. Thử kết hợp các phần

**216 tổ hợp thông số.** Nhóm chọn lần lượt, giữ mức đã chọn khi chuyển sang phần tiếp theo. Mục tiêu từng phần khác nhau. Nhịp thưa để bớt học lại, mức cảnh báo cao để bớt lượt so, thời gian chạy song song để chặn bản hỏng. Nhóm thử chung để xem cách chọn riêng có bỏ sót tổ hợp đáng dùng hay không.

- **Sáu mức cho mỗi thông số.** Khi tắt cảnh báo thì thời gian chạy song song không còn tác dụng. Còn 186 cách khác nhau. Mỗi cách lấy trung bình điểm qua bảy mô hình khởi đầu trên dữ liệu đúng nên không đo được việc chặn bản hỏng.
- **Bộ đang dùng (90, 7, 28)** xếp thứ 10/186 năm 2018 và 81/186 năm 2019. Điểm cao hơn mức thấp nhất từng năm 0,27% và 1,07%. Cả lưới chỉ chênh 3,5% và 2,2%. Năm 2018, có 129/186 cách không kém rõ ràng cách đứng đầu.
- **Trong phạm vi đã thử, điểm ít chênh nhưng thứ hạng không giữ được qua năm.** Tương quan hạng chỉ 0,14. Cách đứng đầu năm 2018 xuống thứ 44 năm 2019, hơn cách đang dùng 0,010 [−0,020; 0,029]. Nếu chỉ chọn trong các cách chạy song song ít nhất 28 ngày, cách đứng đầu xuống thứ 135, kém cách đang dùng, −0,017 [−0,037; −0,002].

**Tám cách bật, tắt ba phần của C.** Bảng dưới ghi mức giảm pinball khi bật từng phần, trung bình qua bốn cách đặt hai phần còn lại và bảy mô hình khởi đầu. Bảng 2 chỉ dùng một mô hình khởi đầu nên kết quả khác.

| Phần được bật | Năm 2018 | Năm 2019 |
|---|---:|---:|
| Chỉnh khoảng | −0,012 [−0,037; 0,013] | 0,058 [−0,030; 0,217] |
| Học lại theo lịch | −0,001 [−0,018; 0,014] | −0,014 [−0,040; 0,006] |
| Cảnh báo và xét đổi mô hình | 0,031 [−0,003; 0,078] | −0,013 [−0,039; 0,009] |

Cả sáu khoảng tin cậy của mức giảm pinball đều chứa 0. Khi bật chỉnh khoảng, độ phủ trung bình tăng từ 75,4% lên 79,4% năm 2018 và từ 72,5% lên 79,2% năm 2019.

**64 tổ hợp biến cho từng mô hình trong cả bảy mô hình.** Giữ hai biến bắt buộc, nhóm thử mọi cách ghép sáu nhóm biến về thứ, ngày lễ, tuần sát lễ, nhu cầu cách 2–3 ngày, nhu cầu theo tuần và thời tiết.

- **Bộ biến phụ thuộc vào năm chọn.** So với năm 2017, có 7/7 mô hình đổi bộ nếu chọn trên 2018 và 6/7 nếu chọn trên 2019. Lấy mẫu lại năm 2017, chỉ 8,5% đến 34,2% số mẫu cho đúng bộ đang dùng, tùy mô hình.
- **Biết trước kết quả thì chọn được bộ có điểm thấp hơn.** Nếu chọn và chấm cùng trên năm 2019, thêm từng nhóm tìm đúng bộ có điểm thấp nhất trong 64 tổ hợp ở cả bảy mô hình. Mức giảm 0,051 [0,013; 0,112] so với bộ đang dùng cần biết tương lai. Khi dùng bộ chọn trên 2017 so với hai biến bắt buộc, mức giảm năm 2019 là 0,066 [0,008; 0,129], p sau Holm là 0,16960. Chưa đủ bằng chứng.
- **Khi vận hành chỉ dùng quá khứ.** Gộp hai năm, chọn lại biến theo lịch kém C, −0,020 [−0,042; −0,003]. Chọn lại khi có cảnh báo cho 0,004 [−0,019; 0,027]. Nhóm không đưa bước chọn lại vào hệ thống.

<!-- T1, T2, T12: T/T1/grid.csv, result.yaml, transfer.csv. T/T2/effects.csv, scores.csv. T/T12/selection.csv, stability.csv, comparisons.csv, operational_gains.csv. T/stars/comparisons.csv. -->

### 3.6. Chặn bản hỏng và khôi phục

- **Khi học lại theo lịch**, hai bản cùng dự báo lại 28 ngày. Nếu lệch nhau trung bình quá 2,596 túi thì giữ bản đang dùng. Mức này lấy theo phân vị 95% của độ lệch giữa các bản bình thường năm 2017. Năm 2018, cổng chặn 2.765/3.311 bản cố ý làm hỏng, 484/602 bản học số liệu sai và cả 2/301 bản bình thường.
- **Khi đổi loại mô hình**, nếu cho phép ứng viên kém 5% thì lọt 369/3.311 bản hỏng từ lúc so. Đòi hỏi điểm thấp hơn thì vẫn lọt 172 bản. Giữ bản đang dùng khi hòa chưa có nghĩa là phát hiện được lỗi.
- **Khi cài 24 lỗi vào mã nguồn**, kiểm thử phát hiện trước tiên 19 lỗi, đối chiếu cấu hình phát hiện thêm 4. Lỗi ghi nhiệt độ cao nhất vào cột thấp nhất lọt qua cả hai bước. Đêm đầu dừng vì phát hiện số liệu quá khứ bị thay đổi.
- **Quay về mô hình trước** có hiệu lực từ dự báo kế tiếp nếu còn đủ hồ sơ và tệp mô hình. Đã thử với C sau khi học lại. Với B, nhóm suy ra từ mã dùng chung.
- **Ngắt trước khi ghi**, cả năm cách đều thiếu dự báo tối đó nếu không gọi lại. Trên bản sao, gọi ngay chưa được. Khi đủ 15 phút từ lúc nhận lượt và tiến trình bị ngắt đã nhả khóa, người vận hành gọi lại. Cả 3 lần đều khớp sau 16,609–22,108 giây kể từ lúc gọi lại, chưa kể phát hiện lỗi và chờ.
- **Sao lưu khi dừng ghi.** Khôi phục vào nơi trống, bản trình diễn và bản PostgreSQL với kho tệp mô phỏng đều khớp từng dòng và từng tệp. Mỗi bản có 372 mã truy vết trong cơ sở dữ liệu, chỉ 136 mã có tệp riêng. Phải cấp lại cấu hình bên ngoài. Chưa thử vừa ghi vừa sao lưu hay khôi phục trên AWS.

<!-- BC/nc-ra-soat-phan.tex, NC/method_review/II/result.yaml, NC/4_gate.csv. T8, O2, G14: T/t8_faults.csv, T/o2_drill2_fixed.csv, G/D/g14_demo_*.csv, G/D/g14_postgres_*.csv. tests/test_design.py. -->

### 3.7. Truy vết và công vận hành

- **Tìm lại căn cứ của dự báo.** Ở S1, B và C, cả 365 đêm mỗi năm đều truy được số liệu, mã nguồn và mô hình. Tính lại hai đêm mỗi cách mỗi năm đều khớp. Chương trình đơn giản của A không lưu đủ các phiên bản này.
- **Chưa thấy dùng thông tin tương lai ở 17 mốc thử.** Thay nhu cầu và thời tiết từ ngày dự báo trở đi không làm đổi kết quả của bảy mô hình, năm cách vận hành và lượt chạy đêm riêng của C. Nhóm chọn mốc sau khi biết lịch học và đổi mô hình. Phép này chưa kiểm tra bước chọn biến và thông số.
- **Dùng hồ sơ hệ thống hay tệp của A**, tác nhân phần mềm đều trả lời đúng 14/15 câu truy vết. Dùng tệp của A cần ít bước và ít thời gian hơn. Nêu đúng rằng thiếu căn cứ cũng được tính điểm.
- **Công của người.** Khi không đưa lỗi vào năm 2019, A cần 53 thao tác, C cần 2. Nếu mỗi lần thiếu ngày đều phải hỏi và chạy lại, hai bên bằng nhau ở 51 lỗi một năm. Thử 60 lần đưa lỗi vào thì C tốn thêm 180 thao tác, A thêm 120. Chưa đo thời gian làm việc thật hay tần suất lỗi thật.
- **Thời gian máy.** Phát lại 365 đêm năm 2019, chưa tính lần học đầu, chương trình đơn giản của A mất 20,2 giây. Qua cùng vòng lặp hằng đêm, A mất 291 giây, S1 mất 316 và C mất 347 giây. Chỉ đo một lần.

<!-- G9, O3b, T7: G/C/G9_replay_2018.csv, G9_replay_2019.csv, G9_nights.csv. T/o3_tracing.csv, t7_scenarios.csv. BC/vh2018-ky-su-truy-vet.tex, vh2019-ky-su-truy-vet.tex, vh2019-ky-su-tom-tat.tex, vh2019-loi-so-lieu.tex, vh2019-hoat-dong.tex. -->

## 4. Đối chiếu các mô hình

**Bảng 3. Pinball của từng cách dự báo, tính bằng túi.** Bảy dòng ký hiệu B dùng cùng nhịp học lại 90 ngày, không đổi mô hình. Các cách đều chỉnh khoảng trừ mốc trung bình bảy ngày cộng phân vị sai số. Cột cuối lấy điểm của C trừ điểm từng dòng năm 2019. Dấu gạch ở phần khoảng nghĩa là bảng công khai không có khoảng so cặp đó với C khởi đầu bằng hồi quy phân vị.

| Cách dự báo | 2018 | 2019 | So với C năm 2019 [95%] |
|---|---:|---:|---|
| C | 3,918 | 4,772 | Mốc so |
| B, Ridge | 3,959 | 4,818 | −0,046 [–] |
| B, Lasso | 3,960 | 4,820 | −0,048 [–] |
| B, Elastic Net | 3,994 | 4,889 | −0,117 [–] |
| B, Hồi quy phân vị tuyến tính | 3,918 | 4,760 | 0,011 [−0,046; 0,077] |
| B, HistGBDT | 3,980 | 4,685 | 0,087 [–] |
| B, LightGBM | 4,037 | 4,706 | 0,066 [–] |
| B, XGBoost | 4,051 | 4,819 | −0,047 [–] |
| Trung bình bảy mô hình | 3,957 | 4,725 | 0,046 [−0,045; 0,166] |
| Trung bình 7 ngày + phân vị sai số | 4,216 | 5,462 | −0,690 [–] |
| Trung bình cùng thứ | 4,896 | 5,862 | −1,090 [−1,431; −0,620] |
| San bằng mũ (ETS) | 4,083 | 5,026 | −0,254 [−0,464; −0,104] |
| AutoARIMA | 3,989 | 4,853 | −0,081 [–] |
| Chronos-Bolt Tiny | 3,963 | 4,824 | −0,052 [−0,202; 0,076] |
| Chronos-Bolt Small | 3,962 | 4,734 | 0,037 [−0,125; 0,202] |
| Chronos-Bolt Base | 3,936 | 4,696 | 0,075 [−0,073; 0,232] |
| LSTM, dự báo thẳng | 4,241 | 5,146 | −0,375 [−0,679; −0,065] |
| LSTM, phần lệch | 3,956 | 4,796 | −0,025 [−0,213; 0,180] |
| Rừng ngẫu nhiên, thẳng | 4,208 | 4,908 | −0,136 [−0,348; 0,084] |
| Rừng ngẫu nhiên, lệch | 4,015 | 4,765 | 0,007 [−0,136; 0,192] |
| Prophet | 4,588 | 5,317 | −0,545 [−0,934; −0,110] |
| ARIMA có biến ngoài | 4,024 | 4,949 | −0,177 [−0,340; 0,046] |

- **C không có điểm thấp nhất.** Năm 2019, ba dòng B có điểm thấp hơn C. Lấy trung bình dự báo của cả bảy mô hình, dùng Chronos-Bolt Small, Base hay rừng dự báo lệch cũng cho điểm thấp hơn C, nhưng từng khoảng của bốn cách này đều chứa 0.
- **Mô hình học sẵn chỉ nhận lịch sử nhu cầu.** Chưa phân biệt được Tiny với C sau hiệu chỉnh chung với phép đổi tháng bắt đầu (p = 0,921). Nhóm thử Small và Base sau khi xem Tiny. Chưa loại trừ việc mô hình đã gặp chuỗi này khi học trước.
- **Dự báo thẳng hay dự báo phần lệch.** Với các mô hình dùng cả lịch và thời tiết, phép chính riêng là LSTM dự báo thẳng, chọn theo điểm năm 2017. Bản này kém C rõ năm 2019 (p = 0,017). Dự báo phần lệch thì chưa phân biệt được với C. Khoảng của Prophet nằm dưới 0 nhưng phép so này chỉ để mô tả.
- **ARIMA có biến ngoài** trả dự báo dù không hội tụ ở cả 60 lượt dò và 14 lượt học. Sau khi xem kết quả, nhóm giữ bậc, chuẩn hóa biến và dùng SARIMAX. Cả 14 lượt đều hội tụ. Chưa thấy điểm khác rõ với cách ước lượng trong bảng hay với C.

<!-- T3, G6, G15: T/T3/scores.csv, comparisons.csv. G/B và G/E: scores.csv, primary.csv, descriptive.csv. G/E/fits.csv, arimax_fits.csv, arimax_check.csv. BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex. -->

## 5. Hệ thống đang chạy ra sao?

**Mỗi đêm**, hệ thống nhận số thật, kiểm tra, chấm dự báo đã phát, cập nhật cảnh báo, xét việc học và đổi mô hình, rồi ghi dự báo hôm sau cùng căn cứ. Chỉ cảnh báo vượt cận trên dẫn tới so mô hình. Các cảnh báo khác chỉ báo người trực.

- **Trang nhập liệu** cho nhập, sửa từng ngày hoặc nạp tệp, nhắc ngày thiếu và chỉ dự báo nào dùng con số đó. Trang cần đăng nhập, mặc định tắt khi chạy tại máy và chưa triển khai trên AWS.
- **Trang dự báo** đặt sai số thường gặp, sai số 28 ngày và tuần qua cạnh nhau. Người xem có thể xem lịch sử theo tháng, ngày vượt cận trên và lý do cần kiểm tra. Với S1 năm 2019, tỷ lệ vượt là 14,8% khi trang báo cần kiểm tra và 14,9% khi không báo. “Chưa có cảnh báo sai số” chỉ mô tả quá khứ. Chưa biết khi nào nên tin dự báo ngày mai.
- **Grafana và MLflow.** Grafana cho xem từng đêm chạy, điểm dự báo, cảnh báo và cả đợt chạy song song. Từ một quyết định có thể sang MLflow xem hồ sơ tương ứng, kể cả khi ứng viên bị từ chối.

**Thử các trang.** Tác nhân phần mềm đóng vai nhân viên, mỗi tác nhân tự làm một việc. Năm lượt cuối đều hoàn thành mà không đọc nhầm. Hai lượt rà toàn trang không thấy sai số liệu. Để tránh hiểu nhầm khi chọn ngày, trang ghi rõ luôn hiển thị trọn đợt chạy song song và ghi ngày thật trên biểu đồ. Trên máy dùng thư mục lưu tệp, nhóm cũng xử lý lỗi không mở được tệp từ MLflow. Một điều dưỡng xem trang dự báo và cho là đủ tốt. Đây là lời kể lại, chưa có bài thử với nhân viên bệnh viện.

**Kiểm thử và đưa lên AWS.**

- **Kiểm tra trước khi phát hành.** Trong các nhóm kiểm thử và lượt chạy lại của đợt phát hành ngày 28/12, 2.485 kiểm thử đạt, gồm 113 kiểm thử PostgreSQL và thao tác vận hành. Đợt thử giao diện có 114 kiểm thử trên máy tính và điện thoại đạt. Khi phát lại riêng năm 2019, C chạy đủ 365/365 đêm, đạt 19/19 đối chiếu độc lập.
- **Tự động hóa.** GitHub Actions chạy kiểm thử. Quy trình dựng và chạy thử ảnh Docker của ứng dụng và Grafana dùng Trivy để quét lỗ hổng. Có lịch quét hằng tuần. Khi phát hành ứng dụng từ nhánh chính, quy trình tự chép ảnh lên AWS, cập nhật các trang, cập nhật tác vụ đêm rồi kiểm tra. Đổi hạ tầng hoặc nạp lại lịch sử là việc riêng.
- **Trạng thái lúc chốt.** Bản hỏi tổng thấp và xử lý tuần thiếu (PR #46) đã chạy trên AWS từ 10:50 UTC ngày 28/12. Dịch vụ và bốn cảnh báo đều bình thường. Lần quét hằng tuần phát hiện cảnh báo mức cao trong ảnh Grafana. Đề nghị cập nhật các gói (PR #47) còn mở, chưa gộp.

**AWS chạy C trên dữ liệu lịch sử.** EventBridge gọi tác vụ Fargate lúc 20:00 giờ Việt Nam, mỗi lượt đi một ngày dữ liệu. AWS dùng PostgreSQL trên RDS, sao lưu lên S3 sau mỗi đêm và báo lỗi qua CloudWatch và SNS. Tại máy, Docker Compose dùng SQLite và Prefect. Trên AWS không chạy Prefect.

- **Đã bật lịch ngày 27/12.** Lịch sử dựng đến 30/11/2019, chạy thử ngày 01/12/2019. Chưa có kết quả lượt tự chạy 20:00 ngày 28/12. Lần gọi thứ hai lúc 20:30 có trong mã nhưng chưa bật trên AWS, cần áp dụng cấu hình Terraform. Lượt này bỏ qua khi đêm đang chạy hoặc đã ghi dự báo.

<!-- O1: infra/ecs/README.md, TRIEN-KHAI.md, CD.md, .github/workflows. Commits 9833747, 34d65e2, a731175, f3d6b13, df53b4c. Mốc triển khai và PR #47 theo nhóm ngày 28/12. BC/vh2019-nhan-trang.tex. report/bao-cao.tex chương 4 và mục 6.6. -->

## 6. Người khác có làm lại được không?

**Chưa đủ nếu chỉ đọc hướng dẫn.** Hai tác nhân phần mềm đều phải đọc thêm mã nguồn. Cả hai làm lại được năm 2018. Chỉ một làm lại được năm 2019 sau khi tự tạo nhãn trên bản mã khác bản khóa. Chưa ai thử độc lập theo đúng [hướng dẫn tái lập](../tai-lap.md) đang phát hành.

**Tài liệu bảo vệ.** Đã biên dịch báo cáo, trang chiếu và kịch bản, có câu hỏi dự kiến của hội đồng. Nhóm cần điền thông tin trường, khoa, tên đề tài chính thức, thành viên, giảng viên, phân công và đóng góp. Còn thiếu căn cứ về quy trình thực tế tại bệnh viện. Nhóm cũng cần xác nhận lý do chọn C cho bản trình diễn khi nghiên cứu khuyên dùng S1.

<!-- O3a: T/o3_reproduction.csv, o3_verification.csv. report/bao-cao.tex phụ lục A, report/slides.tex, report/kich-ban.tex. -->

## 7. Giới hạn, câu hỏi và kế hoạch

- **Giới hạn của kết luận.** Trong 34 phép so có đủ số liệu để tính lại, không phép nào còn rõ sau hiệu chỉnh theo từng nhóm. Có 59 phép khác thiếu điểm từng ngày. Các đợt lỗi và diễn tập không cho biết xác suất gặp lỗi ngoài thực tế.
- **Phạm vi.** Chỉ dự báo ngày kế tiếp. Chưa đánh giá đầy đủ số liệu đến muộn, việc mở rộng sang chuỗi khác và các lỗi khó nhận ra. Chưa đo khả năng bắt lỗi nói chung của bộ kiểm thử. Chưa có kết luận về tồn kho, chịu tải hay an toàn truy cập.

<!-- T6: T/t6_previous.csv. G1–G4, G7, G10–G13: docs/ket-qua-kiem-tra-do-ben.md mục 5. -->

**Xin ý kiến giảng viên**

1. Có nên tạo đợt nhu cầu tăng giả để đo khi nào cần học lại hay chỉ kết luận trên các đợt có thật?
2. Khi khoảng của S1 quá hẹp nhưng chỉnh khoảng lại làm pinball kém đi trên năm chọn, nên ưu tiên tiêu chí nào khi thử trên dữ liệu mới?
3. Cần đo thêm gì với người nhập số và người dùng dự báo ở bệnh viện?

**Kế hoạch**

1. Theo dõi đến hết 26/01/2027, ghi số đêm đúng giờ, số đêm lỗi và thời gian chạy. Phân biệt đêm hết dữ liệu với đêm lỗi.
2. Kiểm tra lại các gói Grafana, xem cách đối chiếu riêng hai cột cấp cứu và thường.
3. Thử lại hướng dẫn trên bản mã đã khóa. Hoàn tất các mục nhóm cần xác nhận trong hồ sơ bảo vệ.
