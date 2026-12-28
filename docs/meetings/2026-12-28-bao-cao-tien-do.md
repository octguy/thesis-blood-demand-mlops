# Báo cáo tiến độ đến ngày 28/12/2026

**Mỗi tối, hệ thống dự báo số túi tiểu cầu cần cho ngày mai và khoảng từ mức thấp đến mức cao.** Nhóm đặt mục tiêu số thật nằm trong khoảng này ở 80% số ngày. Tỷ lệ ngày nằm trong khoảng gọi là độ phủ.

**Với dữ liệu tiểu cầu công khai, nhóm khuyên giữ nguyên mô hình và tự động kiểm tra số liệu mỗi tối.** Nếu có người sửa ngay, kiểm tra sớm giúp giảm số dự báo bị ảnh hưởng bởi lỗi nhập liệu. Năm 2019, độ phủ chỉ đạt 72,3%. Hiệu chỉnh hai cận theo sai số gần đây đưa độ phủ lên 79,7%. Nhóm chưa khuyên thêm bước này vì điểm phạt tăng khi gộp hai năm chọn cách vận hành (2017 và 2018).

**Lợi ích của học lại tùy chuỗi.** Trên tiểu cầu, chưa thấy học lại định kỳ giúp dự báo sát hơn một cách rõ ràng. Trên chuỗi nhu cầu hồng cầu nội bộ của một bệnh viện, học lại giúp giảm sai số rõ ràng. Nhóm chỉ nêu kết luận bằng lời. Chưa biết vì sao hai chuỗi khác nhau.

**Vì sao nhóm bật đủ chức năng trên dịch vụ đám mây AWS?** Mục tiêu của khóa luận là trình diễn một hệ thống vận hành mô hình học máy (MLOps). Chỉ một trong năm cách dùng đủ các chức năng. Chưa thấy bản này dự báo sát hơn cách chỉ kiểm tra mỗi tối mà nhóm khuyên bệnh viện dùng.

| Hạng mục | Tình trạng | Kết quả chính |
|---|---|---|
| Dữ liệu tiểu cầu | Xong | Dựng lại ngày, phát hiện một ngày thiếu, kiểm tra từng dòng. |
| Mô hình và cách vận hành | Xong | Chọn biến và thông số cho bảy mô hình. Chạy năm cách trên cùng dữ liệu. |
| Đánh giá | Xong | Chấm hai năm, thử kết hợp các phần, đối chiếu với mô hình thống kê, học sâu và mô hình huấn luyện sẵn. |
| Chạy đêm và các trang | Xong | Đã phát lại đủ 365 đêm năm 2019. Có trang nhập liệu tại máy, trang dự báo và hai nơi xem hồ sơ vận hành. |
| Diễn tập lỗi | Xong | Đã thử số liệu sai, mô hình hỏng, gián đoạn và khôi phục trên bản sao. |
| Kiểm thử và triển khai | Đang làm | Ứng dụng đang chạy trên AWS. Dịch vụ và bốn cảnh báo bình thường. Lượt dự phòng 20:30 chưa bật. Còn cảnh báo về gói phần mềm của Grafana. |
| Theo dõi trên AWS | Đang làm | Chưa có kết quả lượt chạy lúc 20:00 ngày 28/12. |
| Người khác làm lại nghiên cứu | Đang làm | Hai tác nhân trí tuệ nhân tạo (AI) tự chạy lệnh theo hướng dẫn, đều cần đọc thêm mã nguồn. |
| Báo cáo và bảo vệ | Đang làm | Đã có bản thảo khóa luận, 14 trang chiếu và kịch bản 15 phút. Còn thông tin cần nhóm xác nhận. |
| Đánh giá tại bệnh viện | Chưa làm | Chưa đo hiệu quả với người dùng thật, trên dữ liệu mới hay trong quyết định tồn kho. |

“Xong” tính trong phạm vi ghi ở từng dòng. Bản chạy trên AWS dùng dữ liệu lịch sử công khai. Nhóm chưa thử dùng dự báo này để cấp phát tại bệnh viện.

<!-- Nguồn tổng hợp: report/bao-cao.tex, report/slides.tex, report/kich-ban.tex. Kết quả chạy và mốc vận hành ghi ở các mục dưới. BC = report/generated, NC = reports/thesis_study, T = NC/robustness, G = NC/gaps. -->

## 1. Nhóm dự báo gì và bằng cách nào?

- **Ba mức dự báo.** Mức dự kiến là trung vị. Mục tiêu là có khoảng 10% số ngày dưới mức thấp và 10% trên mức cao. Nhóm dùng điểm phạt pinball để chấm cả ba mức. Dự báo càng sát thì điểm thường càng thấp.
- **Dữ liệu công khai.** Bộ Zenodo 14651033 ghi nhu cầu cấp cứu và thường, cùng thời tiết trong 1.460 ngày từ năm 2016 đến 2019. Nhu cầu trung bình là 72,1 túi/ngày năm 2018 và 82,6 túi/ngày năm 2019. Nhóm gọi một “unit” là một túi, không quy đổi. Bài báo cùng tác giả cho thấy nhiều khả năng đây là một bệnh viện ở Nam Ninh, Trung Quốc. Tệp không xác nhận địa điểm. Lịch nghỉ lễ Trung Quốc cũng dựa vào giả định này.
- **Tệp không có cột ngày.** Tên cột thứ trong tuần lệch một ngày. Nhóm dựng ngày theo thứ tự dòng, đối chiếu thứ, tháng, năm và dừng nếu không khớp. Ngày 01/03/2019 bị thiếu. Chỉ khi tạo biến cho các ngày sau, nhóm mới lấy số cùng thứ tuần trước điền vào. Không dùng số điền để học, chỉnh khoảng hay chấm điểm. Ngày thiếu vẫn có dự báo. Mỗi năm chạy 365 đêm, hai năm có 730 dự báo nhưng chỉ chấm được 364 ngày năm 2019.
- **Mức nền tự thay đổi.** Mô hình học phần lệch của nhu cầu so với trung bình 90 ngày vừa qua. Khi dự báo, nhóm cộng mức nền trở lại. Vì vậy giữ nguyên hệ số vẫn theo được một phần thay đổi của nhu cầu.

**Bảy mô hình trong hệ thống** gồm Ridge, Lasso, Elastic Net, hồi quy phân vị tuyến tính, HistGBDT, LightGBM và XGBoost. Bốn mô hình đầu là tuyến tính, ba mô hình sau dùng cây.

- **Chọn biến và thông số.** Dữ liệu năm 2016 chỉ dùng để học. Mọi mô hình dùng nhu cầu hôm trước và trung bình bảy ngày, đều trừ mức nền. Trên năm 2017, mỗi lần nhóm thêm nhóm biến làm điểm phạt giảm nhiều nhất, dừng khi điểm không giảm nữa. Sau đó thử 12 bộ thông số cho mỗi mô hình, giữ bộ có điểm thấp nhất.
- **Chọn theo điểm năm 2018.** Với nhịp học lại 30 ngày, hồi quy phân vị tuyến tính đứng cuối năm 2017 nhưng có điểm thấp nhất năm 2018. Chỉ LightGBM kém nó có ý nghĩa thống kê khi so riêng từng cặp. Mô hình được chọn dùng 18 cột, gồm nhu cầu gần đây, thứ, ngày lễ, tuần sát kỳ lễ và thời tiết hôm trước.

**Năm cách vận hành** cùng bắt đầu từ hồi quy phân vị tuyến tính. Trong phép so chính, mỗi năm 2018 và 2019 bắt đầu bằng mô hình học đến hết năm liền trước.

**Các chức năng MLOps.** Mỗi dòng thêm một chức năng. Ở dòng đầu, nhóm giả định có người kiểm tra mỗi thứ Hai.

| Cách vận hành | Tự kiểm tra mỗi tối | Hiệu chỉnh khoảng | Học lại mỗi 90 ngày | So và thay mô hình |
|---|:---:|:---:|:---:|:---:|
| Kiểm tra mỗi tuần | – | – | – | – |
| **Kiểm tra mỗi tối** | Có | – | – | – |
| Chỉnh khoảng | Có | Có | – | – |
| Học lại | Có | Có | Có | – |
| Đầy đủ | Có | Có | Có | Có |

Hệ thống chỉnh hai cận theo 56 sai số gần nhất. Khi học lại, hệ thống giữ bản cũ nếu hai bản dự báo quá khác nhau. Bản đầy đủ còn so bảy mô hình khi có cảnh báo và chạy thử ứng viên song song trước khi xét thay.

Để đối chiếu với tệp kết quả, các phần sau dùng mã A (kiểm tra mỗi tuần), S1 (kiểm tra mỗi tối), S2 (chỉnh khoảng), B (học lại) và C (đầy đủ).

<!-- report/bao-cao.tex mục 4.2, 5.1–5.8. BC/nc-bien.tex, nc-mo-hinh.tex, nc-so-lieu.tex. docs/giao-thuc-2019-v2.md -->

## 2. Trên số liệu đúng, cách nào dự báo sát hơn?

**Cả hai năm đều chưa cho thấy bản đầy đủ dự báo sát hơn cách kiểm tra mỗi tuần.** Nhóm chọn trên năm 2018, rà lại trên 2017 và 2018 rồi giữ quyết định khi chấm năm 2019. Do nhóm đã xem năm 2019 trước khi khóa giao thức, năm này chưa phải phép thử độc lập.

**Cách đọc các phép so.** Nhóm lấy điểm cách sau trừ điểm cách trước trên cùng ngày, trước khi làm tròn. **Số dương có lợi cho cách nêu trước.** Nhóm lấy mẫu lại theo cặp, từng khối 14 ngày để giữ liên hệ giữa các ngày gần nhau. Ngoặc vuông ghi khoảng tin cậy 95%. Nếu khoảng nằm hẳn về một phía của 0 thì ghi “rõ ràng”, nếu chứa 0 thì “chưa phân biệt được”. “Trùng” nghĩa là cùng dự báo từng ngày.

**Bảng 1. Dự báo người dùng thấy trên 365 ngày năm 2018 và 364 ngày năm 2019.** Pinball là điểm phạt trung bình của ba mức dự báo. MAE là sai số tuyệt đối trung bình của trung vị. Cả hai tính bằng túi, càng thấp càng tốt.

| Cách | Pinball 2018 | MAE 2018 | Độ phủ 2018 | Pinball 2019 | MAE 2019 | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| Mỗi tuần | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Mỗi tối | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Chỉnh khoảng | 3,932 | 12,14 | 79,7% | 4,742 | 14,35 | 79,7% |
| Học lại | 3,918 | 12,15 | 80,3% | 4,760 | 14,39 | 80,8% |
| Đầy đủ | 3,918 | 12,15 | 80,3% | 4,772 | 14,37 | 79,7% |

**Bảng 2. Mức giảm pinball trong các phép so đặt trước, tính bằng túi.**

| Cách đem so | Năm 2018 | Năm 2019 |
|---|---:|---:|
| Đầy đủ so với mỗi tuần | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| Học lại so với mỗi tuần | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| Đầy đủ so với học lại | Trùng | −0,011 [−0,077; 0,046] |
| Mỗi tối so với mỗi tuần | Trùng | Trùng |
| Chỉnh khoảng so với mỗi tối | −0,026 [−0,046; −0,002] | 0,035 [−0,039; 0,177] |
| Học lại so với chỉnh khoảng | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

- **Có thể bỏ sót khác biệt nhỏ.** Khoảng năm 2019 cho phép C kém A đến 1,30% hoặc hơn đến 2,77%. Ước tính sau khi có kết quả, muốn có 80% khả năng phát hiện thì mức giảm cần tới 3,0%.
- **So nhiều lần có thể tình cờ thấy chênh lệch.** Nhóm đặt các câu hỏi về độ bền sau khi biết kết quả hai năm. Với các phép chính trong cùng nhóm, nhóm hiệu chỉnh bằng phương pháp Holm. Nếu chưa đạt mức 5% sau hiệu chỉnh thì ghi “chưa đủ bằng chứng”. Sáu phép chính xét B so với S2 và C so với B khi chạy liền ba năm, vai trò của mức nền (mục 3.3), C so với B từ bảy mô hình khởi đầu (3.4), tổ hợp đứng đầu năm 2018 và bộ biến chọn năm 2017 (3.5). Các đối chiếu riêng chỉ để mô tả.

<!-- BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex, nc-ra-soat-tung-phan.tex. T/t6_pairs.csv, stars/comparisons.csv. -->

## 3. Vận hành mô hình (MLOps) có ích ở phần nào?

| Phần đã thử | Kết luận | Điều kiện hoặc giới hạn |
|---|---|---|
| Kiểm tra số liệu mỗi đêm | **Có ích** | So với người kiểm tra hằng tuần, nếu có người sửa ngay trong tối |
| Hiệu chỉnh khoảng | **Có ích** cho độ phủ năm 2019 | **Không** đạt tiêu chí khuyên dùng khi gộp 2017 và 2018 |
| Huấn luyện lại theo lịch | **Chưa đủ bằng chứng** trên tiểu cầu | Lợi ích giảm khi đã có mức nền cập nhật mỗi đêm |
| Cảnh báo, so bảy mô hình rồi đổi | **Chưa đủ bằng chứng** | Phần lợi năm 2018 tập trung vào một đợt |
| Chặn mô hình lệch lớn và chạy song song | **Có ích** trong phép thử đưa lỗi vào | Vẫn lọt bản hỏng, nhất là khi sai lệch nhỏ |
| Quay về bản trước, chạy lại, khôi phục | **Có ích** trong diễn tập | Chưa đo thời gian khôi phục trên AWS |
| Lưu căn cứ từng đêm | **Có ích** cho truy vết | Bài thử truy vết có cùng số câu đúng ở hai bên (mục 3.7) |
| Bớt việc cho người | **Có ích** khi ít lỗi | Chưa đo số giờ làm việc thực tế |
| Tiết kiệm thời gian máy | **Không** | C tốn hơn cả A và S1 |
| Chọn C thay S1 vì dự báo chính xác hơn | **Chưa đủ bằng chứng** | Chưa có năm mới để kiểm tra |

**Cách ra khuyến nghị.** Nhóm chọn bậc cao nhất đạt tiêu chí của bước vừa thêm. S1 phải giảm thiệt hại ở ít nhất một loại lỗi và không tăng ở loại nào. S2 phải đưa độ phủ gần 80% hơn rõ ràng khi gộp hai năm, cùng hướng từng năm và không làm pinball kém đi rõ ràng. B cần giảm pinball rõ ràng, cùng hướng ở cả hai năm, hoặc có ích khi nhu cầu thay đổi mà không kém rõ khi gộp. C cần có ích khi nhu cầu thay đổi. Chỉ S1 đạt. Dữ liệu chưa đủ để kết luận về C.

### 3.1. Kiểm tra sớm giúp được gì khi số liệu sai?

- **Có người sửa ngay trong tối.** Mỗi tháng nhóm thử một lần từng loại lỗi ở Hình 1. Từ A sang S1, số dự báo bị lệch so với khi nhập đúng giảm từ 304 xuống 90 năm 2018 và từ 228 xuống 0 năm 2019.
- **Nếu A cũng kiểm tra mỗi tối**, S1 mất lợi thế. Nếu chờ đến thứ Hai mới sửa, hệ thống dừng phát dự báo trong lúc chờ. B và C mỗi cách thiếu 48 dự báo cho mỗi loại lỗi năm 2019.
- **Riêng 12 lần thử gõ thừa số 0 năm 2018**, tổng độ lệch tuyệt đối của trung vị là 4.328 túi ở A, 36 túi ở S1 và 91 túi ở C. Gõ 4 thành 40 ngày 15/02/2018 vẫn lọt. S1 lệch 90 dự báo trong thời gian số sai còn nằm trong mức nền. B và C học lại từ số sai nên mỗi cách lệch 319 dự báo.

![Ảnh hưởng của năm loại lỗi đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình 1. A, B và C khi có người sửa ngay trong tối. Tổng của A qua cả năm loại lỗi năm 2018 là 6.125 túi. Hình không vẽ S1.*

**Thử nhập cả tệp.** Trong 20 tệp thử, hệ thống đọc đúng cả hai tệp hợp lệ đã đổi định dạng, chặn 16 trong 18 tệp cố ý làm sai và nhận nhầm hai tệp. Trong 16 lần từ chối có một lần báo sai tuần. Khi thiếu trọn tuần, ứng dụng yêu cầu đối chiếu với sổ có ngày. Hai lỗi được nhận nhầm cho thấy giới hạn của việc chỉ kiểm tra tổng.

- **Mất chữ số cuối.** Từ 60 thành 6, tổng giảm từ 66 xuống 12 túi. Nghiên cứu chỉ hỏi khi tổng bằng 0 hoặc trên 5 lần trung bình của tối đa 90 ngày gần nhất. Để tính mức trung bình cần ít nhất 28 ngày. Mức 5 không hỏi nhầm trong 1.068 ngày thật và bắt được 1.031 lần gõ thừa số 0.
- **Tráo hai cột cấp cứu và thường.** Cả 902 ngày đều sai thành phần nhưng đúng tổng. Lỗi này vẫn lọt.
- **Khác biệt cần lưu ý khi dùng các bảng lỗi và số thao tác.** Ứng dụng còn hỏi khi tổng dưới 1/5 mức thường. Nhóm lấy nghịch đảo của 5 sau khi thấy lỗi mất chữ số, chưa thử chọn giới hạn dưới. Có 9 ngày thấp mà đúng trong 2016–2019, trong đó 5 ngày thuộc 2018–2019. Xác nhận xong, cả 730 dự báo của C khớp trong sai số cho phép.

<!-- G8: G/C/G8_files.csv, commit df53b4c, BC/nc-so-khac-thuong.tex. BC/vh2018-chot-loi-bang.tex, vh2019-loi-bang.tex, vh2019-ky-su-bang.tex. -->

### 3.2. Khoảng dự báo có sát mức 80% không?

- **Năm 2019, từ S1 sang S2**, độ phủ tăng từ 72,3% [67,0; 77,7] lên 79,7% [74,2; 83,8]. Số ngày vượt mức cao giảm từ 54 xuống 39. Đổi lại, khoảng rộng từ 36,9 lên 45,7 túi, cùng một trung vị.
- **Vì sao chưa khuyên dùng S2?** Nhóm chọn 56 sai số vì khi thử trên mô hình khởi đầu có học lại mỗi 90 ngày năm 2018, độ phủ tăng từ 76,4% lên 80,3%. Nhưng gộp năm 2017 và 2018, S2 kém S1 rõ ràng về pinball, −0,019 [−0,035; −0,003].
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
- **Học đến hết 2016 rồi chạy liền ba năm.** Lấy trung bình qua bảy mô hình khởi đầu, gộp 2018 và 2019, B so với S2 là 0,012 [−0,022; 0,043], C so với B là 0,008 [−0,036; 0,052]. Riêng năm 2019, C so với B là −0,021 [−0,110; 0,048]. Nếu B chỉ học từ 337 ngày gần nhất (bằng số ngày học từ 30/01 đến 31/12/2016) thì kém S2 khi gộp hai năm, −0,090 [−0,158; −0,026]. Chưa tách được ảnh hưởng của tuổi mô hình và của năm quan sát.

<!-- T4, T5, T10: T/stars/comparisons.csv, T/T4/comparisons.csv, T/T5/comparisons.csv. BC/nc-nhip.tex, nc-ket-qua-huan-luyen-lai.tex. Hồng cầu chỉ nêu kết luận chung ở trang đầu. -->

### 3.4. Cảnh báo có giúp đổi đúng mô hình?

- **Quyết định mỗi đêm.** Khi ít nhất 7 trong 28 ngày có số thật gần nhất vượt mức cao, C mở cảnh báo. Giữa hai lần so phải có ít nhất 28 ngày có số thật. C so bảy mô hình trên 28 ngày gần nhất. Ứng viên phải có điểm thấp hơn cả lúc so và sau 28 ngày chạy song song. Hòa thì giữ bản đang dùng.
- **Chỉ một đợt quyết định kết quả năm 2018.** Khi chọn mức cảnh báo, nhóm thử bảy mô hình khởi đầu và chạy song song 14 ngày. Mức 7 hơn tắt cảnh báo 0,042 [0,008; 0,090], nhưng p sau Holm là 0,231. Bỏ đợt cảnh báo tháng 4/2018 thì không còn lần đổi nào trong năm. Cũng nhờ đợt này, so trên 28 ngày hơn trung bình các cửa sổ 14, 56 và 84 ngày là 0,052 [0,021; 0,090].
- **Chạy song song để chặn mô hình cố ý làm hỏng.** Trong 6.923 bản hỏng, nhóm giả định 3.612 bản chỉ hỏng khi chạy thật đã qua bước so. Tỷ lệ lọt giảm từ 60,4% khi không chạy xuống 12,0% khi chạy 21 ngày và 11,2% khi chạy 28 ngày (776/6.923). Nhóm lấy thời gian ngắn nhất có tỷ lệ lọt chưa cao hơn rõ ràng so với mức thấp nhất.

![Ba thông số vận hành](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Hình 3. Các mức thử năm 2018. Cột bên phải xét riêng thời gian chạy song song. Mục 3.6 xét cả điều kiện để qua bước so. Chữ đậm là mức đang dùng. Trục pinball không bắt đầu từ 0.*

- **Với mô hình khởi đầu đã chọn**, C giữ cùng mô hình suốt năm 2018. Năm 2019, C mở cảnh báo 5 lần, so 2 lần và đổi 2 lần. Lasso hơn 2,0% khi chạy thử nhưng kém 0,7% trong 90 ngày sau. Với Ridge chỉ còn 13 ngày để chấm.
- **Nếu lần lượt bắt đầu bằng từng mô hình**, C so với B năm 2019 là −0,011 [−0,045; 0,014]. Qua hai năm có 10 lần đổi, chỉ 6 lần đủ 90 ngày để chấm. Có 5/6 lần đi đúng hướng. Gộp các lần đổi gần nhau về cùng mô hình thì chỉ 2/3 đợt đủ ngày đi đúng hướng.
- **Có đợt tăng mà không cảnh báo.** Nhóm chọn các đợt có nhu cầu trung bình 28 ngày tăng ít nhất 10% so với 28 ngày liền trước, cách nhau ít nhất 56 ngày. Trong 3/8 đợt năm 2018–2019, không mô hình nào mở cảnh báo mới trong 56 ngày theo dõi. Hạ mức xuống 4/28, so trên 14 ngày và chạy song song 7 ngày, so với C năm 2019 là 0,042 [−0,025; 0,081]. Học lại ngay khi cảnh báo so với B là −0,002 [−0,007; 0,006].
- **Đổi tháng bắt đầu.** Chạy liên tục từ đầu từng tháng năm 2018, chấm cùng 364 ngày năm 2019. Pinball của C cao hơn B từ 0,008 đến 0,055 túi ở cả 12 lịch. Tuy vậy, mọi khoảng chênh lệch đều chứa 0. Với C, tháng 1 so với trung bình các tháng khác là −0,0001 [−0,0211; 0,0162], p sau Holm là 0,991. Các lịch dùng chung dữ liệu.

<!-- T3, T6, T11, G5: T/T3/events.csv, T/T3/comparisons.csv, T/t6_previous.csv, T/T11/comparisons.csv, G/B/primary.csv, G/B/descriptive.csv. NC/basis/compare_days.csv, BC/nc-canh-bao.tex, nc-song-song.tex, nc-ket-qua-doi-mo-hinh.tex. -->

### 3.5. Thử kết hợp các phần

**216 tổ hợp thông số.** Nhóm chọn lần lượt, giữ mức đã chọn khi chuyển sang phần tiếp theo. Mục tiêu từng phần khác nhau. Nhịp thưa để bớt học lại, mức cảnh báo cao để bớt lượt so, thời gian chạy song song để chặn bản hỏng. Nhóm thử chung để xem cách chọn riêng có bỏ sót tổ hợp đáng dùng hay không.

- **Sáu mức cho mỗi thông số.** Khi tắt cảnh báo thì thời gian chạy song song không còn tác dụng. Còn 186 cách khác nhau. Mỗi cách lấy trung bình điểm qua bảy mô hình khởi đầu trên dữ liệu đúng nên không đo được việc chặn bản hỏng.
- **Bộ đang dùng (90, 7, 28)** gồm nhịp học lại 90 ngày, mức cảnh báo 7/28 ngày và chạy song song 28 ngày. Bộ này xếp thứ 10/186 năm 2018 và 81/186 năm 2019. Điểm cao hơn mức thấp nhất từng năm 0,27% và 1,07%. Cả lưới chỉ chênh 3,5% và 2,2%. Năm 2018, có 129/186 cách không kém rõ ràng cách đứng đầu.
- **Trong phạm vi đã thử, điểm ít chênh nhưng thứ hạng không giữ được qua năm.** Tương quan hạng chỉ 0,14. Cách đứng đầu năm 2018 xuống thứ 44 năm 2019, hơn cách đang dùng 0,010 [−0,020; 0,029]. Nếu chỉ chọn trong các cách chạy song song ít nhất 28 ngày, cách đứng đầu xuống thứ 135, kém cách đang dùng, −0,017 [−0,037; −0,002].

**Tám cách bật, tắt ba phần của C.** Bảng dưới ghi mức giảm pinball khi bật từng phần, trung bình qua bốn cách đặt hai phần còn lại và bảy mô hình khởi đầu. Bảng 2 chỉ dùng một mô hình khởi đầu nên kết quả khác.

| Phần được bật | Năm 2018 | Năm 2019 |
|---|---:|---:|
| Chỉnh khoảng | −0,012 [−0,037; 0,013] | 0,058 [−0,030; 0,217] |
| Học lại theo lịch | −0,001 [−0,018; 0,014] | −0,014 [−0,040; 0,006] |
| Cảnh báo và xét đổi mô hình | 0,031 [−0,003; 0,078] | −0,013 [−0,039; 0,009] |

Cả sáu khoảng tin cậy của mức giảm pinball đều chứa 0. Khi bật chỉnh khoảng, độ phủ trung bình tăng từ 75,4% lên 79,4% năm 2018 và từ 72,5% lên 79,2% năm 2019.

**64 tổ hợp biến cho mỗi mô hình.** Với cả bảy mô hình, nhóm giữ hai biến bắt buộc và thử mọi cách ghép sáu nhóm biến về thứ, ngày lễ, tuần sát lễ, nhu cầu cách 2–3 ngày, nhu cầu theo tuần và thời tiết.

- **Bộ biến phụ thuộc vào năm chọn.** So với năm 2017, có 7/7 mô hình đổi bộ nếu chọn trên 2018 và 6/7 nếu chọn trên 2019. Lấy mẫu lại năm 2017, chỉ 8,5% đến 34,2% số mẫu cho đúng bộ đang dùng, tùy mô hình.
- **Biết trước kết quả thì chọn được bộ có điểm thấp hơn.** Nếu chọn và chấm cùng trên năm 2019, thêm từng nhóm tìm đúng bộ có điểm thấp nhất trong 64 tổ hợp ở cả bảy mô hình. Nhóm chỉ đạt mức giảm 0,051 [0,013; 0,112] so với bộ đang dùng khi đã biết kết quả cả năm. Khi dùng bộ chọn trên 2017 so với hai biến bắt buộc, mức giảm năm 2019 là 0,066 [0,008; 0,129], p sau Holm là 0,16960. Chưa đủ bằng chứng.
- **Khi vận hành chỉ dùng quá khứ.** Gộp hai năm, chọn lại biến theo lịch kém C, −0,020 [−0,042; −0,003]. Chọn lại khi có cảnh báo cho 0,004 [−0,019; 0,027]. Nhóm không đưa bước chọn lại vào hệ thống.

<!-- T1, T2, T12: T/T1/grid.csv, result.yaml, transfer.csv. T/T2/effects.csv, scores.csv. T/T12/selection.csv, stability.csv, comparisons.csv, operational_gains.csv. T/stars/comparisons.csv. -->

### 3.6. Chặn bản hỏng và khôi phục

- **Khi học lại theo lịch**, hai bản cùng dự báo lại 28 ngày. Nếu lệch nhau trung bình quá 2,596 túi thì giữ bản đang dùng. Mức này lấy theo phân vị 95% của độ lệch giữa các bản bình thường năm 2017. Năm 2018, cổng chặn 2.765/3.311 bản cố ý làm hỏng, 484/602 bản học số liệu sai và chặn nhầm 2/301 bản bình thường.
- **Khi xét cả điều kiện đổi mô hình**, với 3.311 bản đã hỏng ngay từ lúc so, cho phép kém 5% thì có 1.143 bản được đề xuất và 369 bản lọt qua cả 28 ngày chạy song song. Đòi hỏi điểm thấp hơn thì hai số này là 571 và 172. Trong 3.612 bản chỉ hỏng khi chạy thật, số lọt lần lượt là 604 và 0. Ở nhóm này, hai bản hòa lúc so nên C loại hết ứng viên dù chưa phát hiện lỗi. Tính chung, C để lọt 172/6.923 bản.
- **Khi cài 24 lỗi vào mã nguồn**, kiểm thử phát hiện trước tiên 19 lỗi, đối chiếu cấu hình phát hiện thêm 4. Lỗi ghi nhiệt độ cao nhất vào cột thấp nhất lọt qua cả hai bước. Đêm đầu dừng vì phát hiện số liệu quá khứ bị thay đổi.
- **Quay về mô hình trước** có hiệu lực từ dự báo kế tiếp nếu còn đủ hồ sơ và tệp mô hình. Đã thử với C sau khi học lại. Với B, nhóm suy ra từ mã dùng chung.
- **Ngắt trước khi ghi**, cả năm cách đều thiếu dự báo tối đó nếu không gọi lại. Trong diễn tập trên bản sao của hệ thống, không thể chạy lại ngay. Phải đợi đủ 15 phút từ lúc bắt đầu và bảo đảm tiến trình bị ngắt không còn giữ khóa. Người vận hành chạy lại thủ công, cả ba lần đều cho dự báo khớp sau 17–22 giây, chưa kể thời gian phát hiện và chờ.
- **Sao lưu khi dừng ghi.** Khôi phục vào nơi trống, cả bản dùng cơ sở dữ liệu SQLite và bản dùng PostgreSQL với kho lưu tệp mô phỏng đều khớp từng dòng và từng tệp. Mỗi bản có 372 mã để tra lại hồ sơ, trong đó 136 mã có tệp riêng ngay từ đầu. Người vận hành phải nạp lại cấu hình ngoài bản sao lưu. Chưa thử vừa ghi vừa sao lưu hay khôi phục trên AWS.

<!-- BC/nc-ra-soat-phan.tex, NC/method_review/II/result.yaml, NC/4_gate.csv. T8, O2, G14: T/t8_faults.csv, T/o2_drill2_fixed.csv, G/D/g14_demo_*.csv, G/D/g14_postgres_*.csv. tests/test_design.py. -->

### 3.7. Truy vết và công vận hành

- **Tìm lại căn cứ của dự báo.** Ở S1, B và C, cả 365 đêm mỗi năm đều truy được số liệu, mã nguồn và mô hình. Tính lại hai đêm mỗi cách mỗi năm đều khớp. Chương trình đơn giản của A không lưu đủ các phiên bản này.
- **Chưa thấy dùng thông tin tương lai ở 17 mốc thử.** Thay nhu cầu và thời tiết từ ngày dự báo trở đi không làm đổi kết quả của bảy mô hình, năm cách vận hành và lượt chạy đêm riêng của C. Nhóm chọn mốc sau khi biết lịch học và đổi mô hình. Phép này chưa kiểm tra bước chọn biến và thông số.
- **Dùng hồ sơ hệ thống hay tệp của A**, tác nhân AI đều trả lời đúng 14/15 câu truy vết. Dùng tệp của A cần ít bước và ít thời gian hơn. Nêu đúng rằng thiếu căn cứ cũng được tính điểm.
- **Công của người.** Khi không đưa lỗi vào năm 2019, A cần 53 thao tác, C cần 2. Nếu mỗi lần thiếu ngày đều phải hỏi và chạy lại, hai bên bằng nhau ở 51 lỗi một năm. Thử 60 lần đưa lỗi vào thì C tốn thêm 180 thao tác, A thêm 120. Chưa đo thời gian làm việc thật hay tần suất lỗi thật.
- **Thời gian máy.** Phát lại 365 đêm năm 2019, chưa tính lần học đầu, chương trình đơn giản của A mất 20,2 giây. Qua cùng vòng lặp hằng đêm, A mất 291 giây, S1 mất 316 và C mất 347 giây. Chỉ đo một lần.

<!-- G9, O3b, T7: G/C/G9_replay_2018.csv, G9_replay_2019.csv, G9_nights.csv. T/o3_tracing.csv, t7_scenarios.csv. BC/vh2018-ky-su-truy-vet.tex, vh2019-ky-su-truy-vet.tex, vh2019-ky-su-tom-tat.tex, vh2019-loi-so-lieu.tex, vh2019-hoat-dong.tex. -->

## 4. Đối chiếu các mô hình

**Bảng 3. Pinball của từng cách dự báo, tính bằng túi.** Bảy dòng ký hiệu B dùng cùng nhịp học lại 90 ngày, giữ nguyên loại mô hình. Các cách đều chỉnh khoảng trừ mốc trung bình bảy ngày cộng phân vị sai số. Cột cuối lấy điểm của C trừ điểm từng dòng năm 2019. Dấu gạch nghĩa là nhóm không có khoảng tin cậy 95% cho cặp so đó với C khởi đầu bằng hồi quy phân vị.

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
- **Chronos-Bolt được huấn luyện sẵn.** Khi dự báo, mô hình chỉ nhận lịch sử nhu cầu. So Tiny với C và đổi tháng bắt đầu là hai phép chính cùng đợt nên nhóm hiệu chỉnh Holm chung. Chưa phân biệt được Tiny với C (p = 0,921). Nhóm thử Small và Base sau khi xem Tiny. Chưa loại trừ việc mô hình đã gặp chuỗi này khi học trước.
- **Dự báo thẳng hay dự báo phần lệch.** Với các mô hình dùng cả lịch và thời tiết, phép chính riêng là LSTM dự báo thẳng, chọn theo điểm năm 2017. Bản này kém C rõ năm 2019 (p = 0,017). Dự báo phần lệch thì chưa phân biệt được với C. Khoảng của Prophet nằm dưới 0 nhưng phép so này chỉ để mô tả.
- **ARIMA có biến ngoài** trả dự báo dù không hội tụ ở cả 60 lượt dò và 14 lượt học. Sau khi xem kết quả, nhóm giữ bậc, chuẩn hóa biến và dùng SARIMAX. Cả 14 lượt đều hội tụ. Chưa thấy điểm khác rõ với cách ước lượng trong bảng hay với C.

<!-- T3, G6, G15: T/T3/scores.csv, comparisons.csv. G/B và G/E: scores.csv, primary.csv, descriptive.csv. G/E/fits.csv, arimax_fits.csv, arimax_check.csv. BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex. -->

## 5. Hệ thống đang chạy ra sao?

![Kiến trúc hệ thống Bloodcast](../figures/2026-12-28-fig-mlops-architecture.png)

*Hình 4. Kiến trúc hệ thống tại máy và trên AWS. Trang nhập số liệu chỉ có ở bản tại máy. Nhu cầu và thời tiết lấy từ Zenodo, ngày lễ lấy từ lịch riêng.*

![Cây quyết định trong một đêm của cách C](../figures/2026-12-28-fig-daily-decision-tree.png)

*Hình 5. Một đêm của cách C. Hệ thống hỏi khi tổng bằng 0, trên 5 lần hoặc dưới 1/5 mức thường. Lượt gọi dự phòng lúc 20:30 chưa bật trên AWS.*

**Mỗi đêm**, hệ thống nhận số thật, kiểm tra, chấm dự báo đã phát, cập nhật cảnh báo, xét việc học và đổi mô hình, rồi ghi dự báo hôm sau cùng căn cứ. Chỉ cảnh báo vượt cận trên dẫn tới so mô hình. Các cảnh báo khác chỉ báo người trực.

Trong Hình 5, *champion* là mô hình đang dùng, *shadow* là mô hình chạy song song để so với nó. Mức 2,6 túi trong hình được làm tròn từ ngưỡng nêu ở mục 3.6. Hệ thống đăng ký bản học lại trên MLflow trước khi xét có dùng bản đó hay không.

- **Trang nhập liệu** cho nhập, sửa từng ngày hoặc nạp tệp, nhắc ngày thiếu và chỉ dự báo nào dùng con số đó. Trang cần đăng nhập, mặc định tắt khi chạy tại máy và chưa triển khai trên AWS.
- **Trang dự báo** đặt sai số thường gặp, sai số 28 ngày và tuần qua cạnh nhau. Người xem có thể xem lịch sử theo tháng, ngày vượt cận trên và lý do cần kiểm tra. Với S1 năm 2019, tỷ lệ ngày vượt mức cao là 14,8% khi trang báo cần kiểm tra và 14,9% khi không báo. “Chưa có cảnh báo sai số” chỉ mô tả quá khứ. Chưa biết khi nào nên tin dự báo ngày mai.
- **Bảng theo dõi Grafana và kho hồ sơ mô hình MLflow.** Grafana cho xem từng đêm chạy, điểm dự báo, cảnh báo và cả đợt chạy song song. Từ một quyết định có thể sang MLflow xem hồ sơ tương ứng, kể cả khi ứng viên bị từ chối.

**Thử các trang.** Trong năm lượt thử độc lập, tác nhân AI đóng vai nhân viên, tự làm từng việc và đều hoàn thành mà không đọc nhầm. Hai lượt rà toàn trang không thấy sai số liệu. Đổi khoảng ngày dễ khiến người xem tưởng biểu đồ chạy song song bỏ qua lựa chọn của mình. Trang ghi rõ luôn hiển thị trọn đợt và dùng ngày thật trên biểu đồ. Khi thử lại tình huống không mở được tệp MLflow lưu trong thư mục tại máy, trình duyệt mở được cả tệp của lượt chạy và tệp mô hình. Một điều dưỡng xem trang dự báo và cho là đủ tốt. Đây là lời kể lại, chưa có bài thử với nhân viên bệnh viện.

**Kiểm thử và đưa lên AWS.**

- **Kiểm thử ngày 28/12.** Có 2.485 kiểm thử đạt qua các nhóm và lượt chạy lại, gồm 113 kiểm thử PostgreSQL và thao tác vận hành.
- **Đợt kiểm chứng riêng cho thiết kế bảy mô hình.** Cả 114 kiểm thử giao diện trên máy tính và điện thoại đạt. Khi phát lại năm 2019, C chạy đủ 365/365 đêm và đạt 19/19 tiêu chí đối chiếu độc lập.
- **Tự động hóa.** GitHub Actions chạy kiểm thử. Quy trình dựng và chạy thử ảnh Docker của ứng dụng và Grafana dùng Trivy để quét lỗ hổng. Có lịch quét hằng tuần. Khi phát hành ứng dụng từ nhánh chính, quy trình tự chép ảnh lên AWS, cập nhật các trang, cập nhật tác vụ đêm rồi kiểm tra. Đổi hạ tầng hoặc nạp lại lịch sử là việc riêng.
- **Trạng thái lúc chốt.** Bản hỏi tổng thấp và xử lý tuần thiếu chạy trên AWS từ 17:50 giờ Việt Nam ngày 28/12. Dịch vụ và bốn cảnh báo CloudWatch đều bình thường. Bốn cảnh báo theo dõi quá 26 giờ chưa có đêm nào xong, cơ sở dữ liệu còn dưới 2 GB trống, dịch vụ mất tín hiệu 10 phút và lỗi máy chủ EC2. Đợt quét hằng tuần phát hiện cảnh báo mức cao trong ảnh Grafana. Đề nghị cập nhật các gói còn mở, chưa gộp.

**Nhóm chọn C để trình diễn đầy đủ hệ thống MLOps trên AWS.** C kiểm tra số liệu mỗi đêm, chỉnh khoảng dự báo và học lại theo lịch. Khi có cảnh báo vượt cận trên và đủ điều kiện, C so bảy mô hình, cho ứng viên chạy song song rồi chỉ thay khi ứng viên vẫn có điểm thấp hơn.

**AWS chạy trên dữ liệu lịch sử.** EventBridge gọi tác vụ Fargate lúc 20:00 giờ Việt Nam, mỗi lượt đi một ngày dữ liệu. AWS dùng PostgreSQL trên RDS, sao lưu lên S3 sau mỗi đêm và báo lỗi qua CloudWatch và SNS. Tại máy, Docker Compose dùng SQLite và Prefect. Trên AWS không chạy Prefect.

- **Đã bật lịch ngày 27/12.** Lịch sử dựng đến 30/11/2019, chạy thử ngày 01/12/2019. Chưa có kết quả lượt tự chạy 20:00 ngày 28/12. Lần gọi thứ hai lúc 20:30 có trong mã nhưng chưa bật trên AWS, cần áp dụng cấu hình Terraform. Lượt này bỏ qua khi đêm đang chạy hoặc đã ghi dự báo.

<!-- O1: infra/ecs/README.md, TRIEN-KHAI.md, CD.md, .github/workflows. Commits 9833747, 34d65e2, a731175, f3d6b13, df53b4c. Mốc triển khai PR #46 lúc 10:50 UTC và PR #47 theo nhóm ngày 28/12. BC/vh2019-nhan-trang.tex. report/bao-cao.tex chương 4 và mục 6.6. -->

## 6. Người khác có làm lại được không?

**Hai tác nhân AI đều phải đọc thêm mã nguồn** để tìm lệnh chạy. Cả hai làm lại được năm 2018. Khi thử năm 2019, kho công khai thiếu nhãn phiên bản (git tag) của giao thức. Một tác nhân dừng, một tác nhân tự gắn nhãn trên bản mã khác bản khóa và tính được số khớp. Nhãn gốc và gói kết quả đã công khai. Chưa có lượt thử độc lập theo đúng [hướng dẫn tái lập](../tai-lap.md) đang phát hành.

**Tài liệu bảo vệ.** Đã biên dịch báo cáo, trang chiếu và kịch bản, có câu hỏi dự kiến của hội đồng. Nhóm cần điền thông tin trường, khoa, tên đề tài chính thức, thành viên, giảng viên, phân công và đóng góp. Còn thiếu căn cứ về quy trình thực tế tại bệnh viện.

<!-- O3a: T/o3_reproduction.csv, o3_verification.csv. report/bao-cao.tex phụ lục A, report/slides.tex, report/kich-ban.tex. -->

## 7. Giới hạn, câu hỏi và kế hoạch

- **Giới hạn của kết luận.** Khi rà 93 phép so về mô hình, thông số và cách vận hành, nhóm tính lại được 34 phép. Không phép nào trong số này còn rõ sau hiệu chỉnh theo từng nhóm. Có 59 phép còn lại thiếu điểm từng ngày. Các đợt lỗi và diễn tập không cho biết xác suất gặp lỗi ngoài thực tế.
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
