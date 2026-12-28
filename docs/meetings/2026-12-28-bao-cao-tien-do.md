# Ghi chép tiến độ đến ngày 28/12/2026: nhóm em đã làm gì, nhận ra điều gì và phải đánh đổi ra sao

Tài liệu này gom lại toàn bộ chặng đường của đề tài tính đến ngày 28/12/2026 — không chỉ liệt kê những gì đã làm xong, mà ghi lại cả những lần đổi hướng, những điều bất ngờ khi nhìn vào số liệu và những đánh đổi nhóm em buộc phải chọn.

Bài toán của nhóm em khá gọn: **mỗi tối, hệ thống dự báo số túi tiểu cầu cần cho ngày mai kèm một khoảng từ mức thấp đến mức cao**, với mục tiêu số thật rơi vào trong khoảng này ở 80% số ngày (tỷ lệ này gọi là *độ phủ*).

Nếu tóm gọn điều lớn nhất mà nhóm em rút ra sau toàn bộ các thí nghiệm đến giờ, thì đó là ba điểm sau:

1. **Với chuỗi tiểu cầu công khai, nhóm em khuyên giữ nguyên mô hình và chỉ thêm bước tự động kiểm tra số liệu mỗi tối.** Kiểm tra sớm — miễn là có người xử lý ngay trong tối — giảm mạnh thiệt hại khi số liệu bị nhập sai. Ngược lại, năm 2019 mô hình đứng yên chỉ đạt độ phủ 72,3%; bật hiệu chỉnh hai cận theo sai số gần đây kéo độ phủ lên 79,7%, nhưng nhóm em vẫn chưa dám khuyên thêm bước này vì điểm phạt pinball xấu đi rõ ràng trên giai đoạn chọn cấu hình (gộp 2017 và 2018).
2. **Học lại định kỳ có đáng hay không tùy vào từng chuỗi dữ liệu.** Trên chuỗi tiểu cầu công khai, chưa thấy học lại định kỳ hay tự đổi mô hình giúp dự báo sát hơn một cách rõ ràng. Nhưng trên chuỗi nhu cầu hồng cầu nội bộ của một bệnh viện khác, học lại định kỳ lại giúp giảm sai số rõ ràng (vì quy định bảo mật nên nhóm em chỉ nêu kết luận bằng lời, không đưa số liệu). Nhóm em vẫn chưa giải thích được chắc chắn vì sao hai chuỗi cư xử khác nhau như vậy.
3. **Trên đám mây AWS, nhóm em vẫn bật bản đầy đủ tất cả chức năng.** Lý do rất thẳng thắn: mục tiêu của khóa luận là trình diễn trọn vẹn một hệ thống MLOps, và chỉ cấu hình đầy đủ mới chạy qua đủ các mảnh ghép (kiểm tra mỗi tối, chỉnh khoảng, học lại định kỳ, cảnh báo, so bảy mô hình, chạy song song rồi xét thay). Nhóm em không bật nó vì tin rằng nó dự báo chính xác hơn — điều đó chưa thấy trên dữ liệu — và nếu triển khai thật cho bệnh viện trên chuỗi tương tự thì khuyến nghị vẫn là bản chỉ tự động kiểm tra mỗi tối.

### Toàn cảnh đến ngày 28/12/2026

| Hạng mục | Tình trạng | Đang ở đâu |
|---|---|---|
| Dữ liệu tiểu cầu | Xong | Đã dựng lại lịch ngày, phát hiện một ngày thiếu, kiểm tra từng dòng. |
| Mô hình và cách vận hành | Xong | Đã chọn biến và thông số cho bảy mô hình, chạy đối chiếu năm cách vận hành trên cùng dữ liệu. |
| Đánh giá và kiểm tra độ bền | Xong | Đã chấm hai năm, thử các tổ hợp phần và biến, đối chiếu với mô hình thống kê, học sâu và mô hình huấn luyện sẵn. |
| Vòng chạy đêm và các trang | Xong | Đã phát lại đủ 365 đêm năm 2019; có trang nhập liệu tại máy, trang dự báo, Grafana và MLflow. |
| Diễn tập lỗi và khôi phục | Xong | Đã thử số liệu sai, mô hình hỏng, lỗi mã nguồn, ngắt giữa đêm và sao lưu/khôi phục trên bản sao. |
| Kiểm thử và triển khai AWS | Đang làm | Ứng dụng đang chạy trên AWS, dịch vụ và bốn cảnh báo bình thường. Lượt dự phòng 20:30 chưa bật; ảnh Grafana còn cảnh báo gói phần mềm. |
| Theo dõi tự chạy trên AWS | Đang làm | Chưa có kết quả lượt chạy lúc 20:00 tối 28/12. |
| Người khác làm lại nghiên cứu | Đang làm | Hai tác nhân AI tự chạy theo hướng dẫn nhưng đều phải đọc thêm mã nguồn; chưa có lượt chạy sạch sau khi công khai nhãn phiên bản. |
| Hồ sơ bảo vệ | Đang làm | Đã có bản thảo khóa luận, 14 trang chiếu và kịch bản 15 phút; còn phần thông tin nhóm tự điền và căn cứ quy trình bệnh viện. |
| Đánh giá tại bệnh viện | Chưa làm | Chưa đo hiệu quả với nhân viên thật, trên dữ liệu mới hay trong quyết định tồn kho. |

Chữ “Xong” ở bảng trên chỉ tính trong phạm vi ghi ở cột bên phải. Bản đang chạy trên AWS phát lại dữ liệu lịch sử công khai; nhóm em chưa đưa dự báo vào cấp phát thật tại bệnh viện nào.

<!-- Nguồn tổng hợp: report/bao-cao.tex, report/slides.tex, report/kich-ban.tex, docs/so-can-cu.md, docs/ket-qua-kiem-tra-do-ben.md. BC = report/generated, NC = reports/thesis_study, T = NC/robustness, G = NC/gaps. -->

---

## Bắt đầu từ dữ liệu: những chuyện tưởng nhỏ nhưng phải chốt sớm

Toàn bộ kết quả định lượng trong đồ án dùng bộ dữ liệu công khai Zenodo 14651033: 1.460 ngày từ 2016 đến 2019, ghi nhu cầu tiểu cầu cấp cứu và thường cùng thời tiết. Nhu cầu tăng khá rõ qua các năm, trung bình từ 72,1 túi/ngày năm 2018 lên 82,6 túi/ngày năm 2019 (tệp gốc ghi “unit”, nhóm em gọi là “túi” và không quy đổi). Đọc bài báo cùng tác giả thì nhiều khả năng đây là một bệnh viện ở Nam Ninh, Trung Quốc, nhưng bản thân tệp dữ liệu không xác nhận địa điểm. Vì vậy, việc ghép lịch nghỉ lễ Trung Quốc thực ra là một giả định phải ghi nhớ khi đọc kết quả.

Cái khó đầu tiên xuất hiện ngay lúc mở tệp: **dữ liệu không có cột ngày**, mà tên cột thứ trong tuần còn bị lệch đi một ngày. Nhóm em chọn cách dựng lại lịch từ thứ tự dòng, đối chiếu ngược với thứ, tháng, năm và thà cho chương trình dừng ngay nếu lệch khớp còn hơn âm thầm đoán bừa.

Cách kiểm tra chặt đó lộ ra ngay **một ngày bị thiếu: 01/03/2019**. Lúc đó phải chọn một đánh đổi quen thuộc: bỏ qua thì các biến trễ cho những ngày sau bị gãy, còn điền số giả vào chuỗi rồi mang đi học và chấm điểm thì tự làm méo kết quả. Nhóm em tách đôi hai việc: chỉ mượn số cùng thứ tuần trước để tính đặc trưng cho các ngày kế tiếp, tuyệt đối không dùng số điền để huấn luyện, chỉnh khoảng hay chấm điểm. Ngày thiếu vẫn có dự báo, nên hai năm chạy đủ 730 đêm nhưng năm 2019 chỉ chấm được 364 ngày.

---

## Chuyện chọn đặc trưng, chọn mô hình — và cú “vỡ lẽ” về mức nền 90 ngày

Nhìn lại, quyết định kỹ thuật làm thay đổi nhiều thứ nhất trong cả đồ án không nằm ở thuật toán phức tạp, mà nằm ở **cách đặt biến mục tiêu**.

Lúc đầu nhóm em thử dự báo trực tiếp số túi. Khi nhu cầu nhích dần lên qua các năm, cách làm đó để lộ hai vấn đề: chọn biến và chấm mô hình trên cùng một năm làm kết quả trông đẹp hơn thực tế, còn các mô hình cây quyết định gặp khó khi nhu cầu vượt ra ngoài khoảng giá trị đã học ở quá khứ. Sau đó nhóm em làm lại cho rành mạch hai chỗ:

- **Tách vai từng năm:** năm 2016 chỉ dùng để học; năm 2017 dùng để chọn biến (bắt đầu từ nhu cầu hôm trước và trung bình 7 ngày, thêm dần từng nhóm biến làm giảm điểm phạt pinball nhiều nhất cho tới khi không giảm nữa) rồi dò 12 bộ thông số cho từng mô hình; năm 2018 chọn mô hình khởi đầu và các thông số vận hành; năm 2019 giữ nguyên mọi quy tắc để đánh giá. Phải nói thẳng một giới hạn: vì nhóm em đã từng xem năm 2019 ở giai đoạn trước khi khóa giao thức, năm 2019 không còn là tập kiểm tra mù hoàn toàn.
- **Dự báo phần lệch so với mức nền 90 ngày:** thay vì bắt mô hình học con số tuyệt đối, mô hình chỉ học phần chênh lệch giữa nhu cầu với trung bình 90 ngày gần nhất; lúc xuất dự báo thì cộng mức nền trở lại.

### Ba điều làm nhóm em bất ngờ sau khi đổi cách làm

**Thứ nhất, mức nền 90 ngày “ăn mất” gần hết lợi ích của việc huấn luyện lại.**
Vì mức nền tự dịch theo mỗi tối, ngay cả một mô hình giữ nguyên hệ số cũng tự đuổi kịp một phần xu hướng tăng của nhu cầu. Nhóm em kiểm tra trực tiếp điều này bằng cách thử bỏ mức nền 90 ngày trên hồi quy phân vị tuyến tính và LightGBM (so học lại mỗi 90 ngày với học một lần trước khi chỉnh khoảng, lấy trung bình hai mô hình trên 2018–2019):

| Đại lượng cần dự báo | Mức giảm pinball khi học lại [95%], túi |
|---|---:|
| Nhu cầu trực tiếp | 0,092 [0,039; 0,152] |
| Phần lệch so với mức nền 90 ngày | −0,007 [−0,026; 0,005] |
| Chênh lệch giữa hai mức giảm (tính trước làm tròn) | **0,100 [0,049; 0,161]** |

Đây là phép thử **duy nhất** trong sáu phép kiểm tra độ bền chính còn vững sau hiệu chỉnh nhiều phép so Holm (p = 0,00564). Thậm chí với LightGBM đã có mức nền, học lại định kỳ năm 2019 còn kém rõ ràng (−0,032 [−0,064; −0,006]). Một bài học khá thấm: đôi khi một thay đổi nhỏ ở cách biểu diễn dữ liệu lại gánh luôn phần lớn việc mà nhóm em tưởng cần một vòng retraining phức tạp.

**Thứ hai, ranh giới giữa các mô hình và bộ biến mỏng hơn nhóm em tưởng rất nhiều.**
Hệ thống có bảy mô hình: bốn mô hình tuyến tính (Ridge, Lasso, Elastic Net, hồi quy phân vị tuyến tính) và ba mô hình cây (HistGBDT, LightGBM, XGBoost). Khi dùng mức nền 90 ngày, hồi quy phân vị tuyến tính đứng cuối năm 2017 nhưng lại có điểm thấp nhất năm 2018 (với nhịp học lại 30 ngày, dùng 18 cột gồm nhu cầu gần đây, thứ, ngày lễ, tuần sát lễ và thời tiết hôm trước). Nhưng khi so riêng từng cặp năm 2018, chỉ có LightGBM kém nó có ý nghĩa thống kê. Biến thời tiết cũng được chọn lại, đổi lại là hệ thống phải thu thập và duy trì thêm một nguồn dữ liệu dù mức cải thiện không lớn.

Khi nhóm em thử vét cạn **toàn bộ 64 tổ hợp biến** (giữ hai biến bắt buộc và ghép sáu nhóm biến còn lại) cho cả bảy mô hình, sự bấp bênh hiện ra càng rõ:
- So với bộ chọn trên 2017, có **7/7 mô hình đổi bộ biến** nếu chọn trên 2018 và **6/7** nếu chọn trên 2019. Lấy mẫu lại năm 2017, chỉ 8,5% đến 34,2% số mẫu ra đúng bộ đang dùng.
- Biết trước cả năm 2019 rồi mới chọn thì đương nhiên tìm được bộ thấp điểm hơn bộ đang dùng (giảm 0,051 [0,013; 0,112]), và cách thêm từng nhóm biến tìm đúng bộ thấp điểm nhất trong 64 tổ hợp ở cả bảy mô hình. Nhưng bộ chọn từ 2017 khi đem ra chấm năm 2019 so với chỉ hai biến bắt buộc cũng chỉ giảm 0,066 [0,008; 0,129], p sau Holm là 0,16960 — chưa đủ bằng chứng.
- Nếu chỉ dùng quá khứ để tự chọn lại biến lúc vận hành (gộp hai năm), chọn lại theo lịch còn **kém rõ** bản đầy đủ (−0,020 [−0,042; −0,003]), còn chọn lại khi cảnh báo thì chưa phân biệt được (0,004 [−0,019; 0,027]). Vì vậy nhóm em quyết định không nhét bước chọn lại biến vào hệ thống vận hành.

**Thứ ba, khi bày hết các mô hình ra so — kể cả mô hình cổ điển, học sâu và mô hình huấn luyện sẵn — cấu hình đầy đủ của nhóm em không phải là thấp điểm nhất.**
Nhóm em đặt toàn bộ các cách dự báo vào một bảng để nhìn cho trung thực. Bảy dòng “học lại 90 ngày” giữ nguyên một loại mô hình; mọi dòng đều có hiệu chỉnh khoảng trừ mốc trung bình 7 ngày cộng phân vị sai số. Cột cuối lấy pinball của bản đầy đủ trừ đi pinball từng dòng năm 2019 (số dương nghĩa là dòng đó thấp điểm hơn bản đầy đủ; dấu gạch nghĩa là nhóm em không tính khoảng tin cậy 95% cho cặp so đó với bản đầy đủ).

| Cách dự báo | Pinball 2018 | Pinball 2019 | So với bản đầy đủ năm 2019 [95%] |
|---|---:|---:|---|
| Bản đầy đủ (khởi đầu: hồi quy phân vị tuyến tính) | 3,918 | 4,772 | Mốc so |
| Học lại 90 ngày — Ridge | 3,959 | 4,818 | −0,046 [–] |
| Học lại 90 ngày — Lasso | 3,960 | 4,820 | −0,048 [–] |
| Học lại 90 ngày — Elastic Net | 3,994 | 4,889 | −0,117 [–] |
| Học lại 90 ngày — Hồi quy phân vị tuyến tính | 3,918 | 4,760 | 0,011 [−0,046; 0,077] |
| Học lại 90 ngày — HistGBDT | 3,980 | 4,685 | 0,087 [–] |
| Học lại 90 ngày — LightGBM | 4,037 | 4,706 | 0,066 [–] |
| Học lại 90 ngày — XGBoost | 4,051 | 4,819 | −0,047 [–] |
| Trung bình bảy mô hình | 3,957 | 4,725 | 0,046 [−0,045; 0,166] |
| Trung bình 7 ngày + phân vị sai số | 4,216 | 5,462 | −0,690 [–] |
| Trung bình cùng thứ | 4,896 | 5,862 | −1,090 [−1,431; −0,620] |
| San bằng mũ (ETS) | 4,083 | 5,026 | −0,254 [−0,464; −0,104] |
| AutoARIMA | 3,989 | 4,853 | −0,081 [–] |
| Chronos-Bolt Tiny | 3,963 | 4,824 | −0,052 [−0,202; 0,076] |
| Chronos-Bolt Small | 3,962 | 4,734 | 0,037 [−0,125; 0,202] |
| Chronos-Bolt Base | 3,936 | 4,696 | 0,075 [−0,073; 0,232] |
| LSTM, dự báo thẳng | 4,241 | 5,146 | −0,375 [−0,679; −0,065] |
| LSTM, dự báo phần lệch | 3,956 | 4,796 | −0,025 [−0,213; 0,180] |
| Rừng ngẫu nhiên, dự báo thẳng | 4,208 | 4,908 | −0,136 [−0,348; 0,084] |
| Rừng ngẫu nhiên, dự báo phần lệch | 4,015 | 4,765 | 0,007 [−0,136; 0,192] |
| Prophet | 4,588 | 5,317 | −0,545 [−0,934; −0,110] |
| ARIMA có biến ngoài | 4,024 | 4,949 | −0,177 [−0,340; 0,046] |

Nhìn bảng này có vài điểm rất đáng nhớ:
- Năm 2019, ba mô hình học lại đơn lẻ (HistGBDT, LightGBM, hồi quy phân vị), trung bình bảy mô hình, Chronos-Bolt Small/Base và rừng ngẫu nhiên dự báo phần lệch đều thấp điểm hơn bản đầy đủ, nhưng mọi khoảng tin cậy tính được đều chứa 0 nên chưa phân biệt được.
- **Chronos-Bolt** chỉ cần lịch sử nhu cầu, không dùng biến lịch hay thời tiết. Phép so chính với Tiny (hiệu chỉnh Holm chung với phép đổi tháng bắt đầu) cho p = 0,921, chưa phân biệt được với bản đầy đủ. Small và Base được thử thêm sau khi xem Tiny, và nhóm em chưa loại trừ khả năng các mô hình huấn luyện sẵn này từng thấy bộ Zenodo khi huấn luyện trước.
- **Chi tiết dự báo phần lệch lặp lại ở mô hình ngoài:** LSTM dự báo thẳng (phép chính chọn theo 2017) kém bản đầy đủ rõ ràng năm 2019 (p = 0,017), nhưng chuyển sang dự báo phần lệch thì lại sát nút (−0,025). Khoảng của Prophet nằm hẳn dưới 0 nhưng chỉ là đối chiếu mô tả.
- **ARIMA có biến ngoài** ban đầu gặp lỗi không hội tụ ở cả 60 lượt dò và 14 lượt học nhưng vẫn trả số. Sau khi xem kết quả, nhóm em giữ nguyên bậc, chuẩn hóa biến và chạy lại bằng SARIMAX: cả 14 lượt đều hội tụ, và điểm vẫn chưa thấy khác rõ so với cách ước lượng trong bảng hay với bản đầy đủ.

<!-- report/bao-cao.tex mục 4.2, 5.1–5.8. BC/nc-bien.tex, nc-mo-hinh.tex, nc-so-lieu.tex. T/T12, T/stars/comparisons.csv, G/B, G/E. -->

---

## Tách từng mảnh của MLOps ra thử: cái gì thật sự có ích?

Để không tự thuyết phục mình bằng cảm giác, nhóm em tách hệ thống thành năm bậc vận hành, mỗi bậc cộng thêm đúng một chức năng MLOps. Cả năm bậc cùng xuất phát từ mô hình hồi quy phân vị tuyến tính học đến hết năm liền trước (ở bậc đầu, nhóm em giả định có người kiểm tra số liệu mỗi thứ Hai).

| Cách vận hành | Tự kiểm tra mỗi tối | Hiệu chỉnh khoảng | Học lại mỗi 90 ngày | So và thay mô hình |
|---|:---:|:---:|:---:|:---:|
| Kiểm tra mỗi tuần *(A)* | – | – | – | – |
| **Kiểm tra mỗi tối *(S1)*** | Có | – | – | – |
| Chỉnh khoảng *(S2)* | Có | Có | – | – |
| Học lại *(B)* | Có | Có | Có | – |
| Đầy đủ *(C)* | Có | Có | Có | Có |

*(Các ký hiệu trong ngoặc chỉ để ai cần thì đối chiếu với tệp kết quả gốc và hình vẽ.)*

Cách hoạt động của từng lớp thêm vào: hiệu chỉnh hai cận dựa trên 56 sai số gần nhất; học lại định kỳ có cổng chặn giữ bản cũ nếu hai bản dự báo quá khác nhau; còn bản đầy đủ mở cảnh báo khi nhiều ngày vượt mức cao, so cả bảy mô hình, cho ứng viên chạy song song rồi mới xét thay.

### Trên số liệu đúng: năm bậc gần như ngang nhau về độ chính xác

Nhóm em chấm dự báo người dùng thật sự nhìn thấy bằng điểm phạt **pinball** (cả ba mức Q10, Q50, Q90) và **MAE** (sai số tuyệt đối trung bình của trung vị), tính bằng túi, càng thấp càng tốt. Khi so hai cách, nhóm em lấy điểm cách sau trừ điểm cách trước trên cùng ngày (trước khi làm tròn), nên **số dương có lợi cho cách nêu trước**. Khoảng tin cậy 95% tính bằng lấy mẫu lại theo cặp, từng khối 14 ngày để giữ tương quan các ngày gần nhau; khoảng nằm hẳn một phía của 0 thì nói “rõ ràng”, chứa 0 thì nói “chưa phân biệt được”.

| Cách vận hành | Pinball 2018 | MAE 2018 | Độ phủ 2018 | Pinball 2019 | MAE 2019 | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| Kiểm tra mỗi tuần | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Kiểm tra mỗi tối | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Chỉnh khoảng | 3,932 | 12,14 | 79,7% | 4,742 | 14,35 | 79,7% |
| Học lại | 3,918 | 12,15 | 80,3% | 4,760 | 14,39 | 80,8% |
| Đầy đủ | 3,918 | 12,15 | 80,3% | 4,772 | 14,37 | 79,7% |

Các phép so đặt trước (mức giảm pinball, tính bằng túi):

| Cách đem so | Năm 2018 | Năm 2019 |
|---|---:|---:|
| Đầy đủ so với kiểm tra mỗi tuần | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| Học lại so với kiểm tra mỗi tuần | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| Đầy đủ so với học lại | Trùng | −0,011 [−0,077; 0,046] |
| Kiểm tra mỗi tối so với mỗi tuần | Trùng | Trùng |
| Chỉnh khoảng so với kiểm tra mỗi tối | −0,026 [−0,046; −0,002] | 0,035 [−0,039; 0,177] |
| Học lại so với chỉnh khoảng | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

Phải thừa nhận luôn một giới hạn thống kê: cỡ mẫu một năm là không lớn. Khoảng tin cậy năm 2019 của bản đầy đủ so với kiểm tra mỗi tuần vẫn cho phép nó kém đến 1,30% hoặc hơn đến 2,77%; ước tính sau khi có kết quả cho thấy muốn có 80% khả năng phát hiện khác biệt thì mức giảm phải tới khoảng 3,0%. Nghĩa là “chưa phân biệt được” không có nghĩa là “bằng nhau”, chỉ là dữ liệu hiện có không đủ để khẳng định bên nào thắng.

Nhóm em còn tự hỏi: **lỡ mô hình bị “già” lâu hơn một năm thì sao?** Học đến hết 2016 rồi chạy liền ba năm, tính trung bình qua cả bảy mô hình khởi đầu (gộp 2018–2019): học lại so với chỉnh khoảng chỉ đạt 0,012 [−0,022; 0,043], đầy đủ so với học lại đạt 0,008 [−0,036; 0,052] (riêng năm 2019 là −0,021 [−0,110; 0,048]). Thậm chí nếu giới hạn chỉ học lại trên 337 ngày gần nhất (bằng độ dài tập học 30/01–31/12/2016) thì học lại còn **kém rõ** chỉnh khoảng khi gộp hai năm (−0,090 [−0,158; −0,026]). Tuy vậy, phép thử này chưa tách rạch ròi được ảnh hưởng của tuổi mô hình và của biến động từng năm.

### Có bỏ sót bộ thông số hay cách ghép phần nào tốt hơn không?

Ban đầu nhóm em chọn ba thông số chính lần lượt từng cái một: nhịp học lại 90 ngày (chọn nhịp thưa nhất chưa kém rõ nhịp thấp điểm nhất năm 2018; so với học một lần lợi ích chỉ 0,0009 [−0,0160; 0,0135]), mức cảnh báo 7/28 ngày (ưu tiên ít lượt so), và thời gian chạy song song 28 ngày (ưu tiên chặn mô hình hỏng). Cách chọn tuần tự này hợp lý về mục tiêu từng phần, nhưng dễ bị nghi là bỏ sót một tổ hợp tốt hơn khi ghép chung.

Nên nhóm em chạy thử toàn bộ **216 tổ hợp** (sáu mức cho mỗi thông số; bỏ phần trùng khi tắt cảnh báo thì còn **186 cách phân biệt**), tính trung bình qua bảy mô hình khởi đầu trên dữ liệu đúng (lưu ý phép này không đo khả năng chặn mô hình hỏng):

- **Bộ đang dùng (90, 7, 28)** đứng thứ **10/186 năm 2018** nhưng rớt xuống **81/186 năm 2019**, cao hơn mức thấp nhất từng năm 0,27% và 1,07%.
- Điều đáng chú ý hơn là **cả lưới rất phẳng**: từ đầu bảng đến cuối bảng chỉ chênh 3,5% năm 2018 và 2,2% năm 2019; riêng năm 2018 có tới 129/186 cách không kém rõ ràng cách đứng đầu.
- **Thứ hạng gần như không đi tiếp sang năm sau:** tương quan hạng giữa 2018 và 2019 chỉ **0,14**. Cách đứng đầu năm 2018 sang 2019 tụt xuống thứ 44 (chênh với bộ đang dùng chỉ 0,010 [−0,020; 0,029]). Nếu lọc chỉ lấy những cách có chạy song song ít nhất 28 ngày, cách đứng đầu năm 2018 rớt xuống thứ 135 năm 2019 và kém rõ bộ đang dùng (−0,017 [−0,037; −0,002]).

Nhóm em cũng thử **tám cách bật/tắt** ba phần của bản đầy đủ (trung bình qua bốn cách đặt hai phần kia và bảy mô hình khởi đầu):

| Phần được bật | Mức giảm pinball 2018 [95%] | Mức giảm pinball 2019 [95%] |
|---|---:|---:|
| Chỉnh khoảng | −0,012 [−0,037; 0,013] | 0,058 [−0,030; 0,217] |
| Học lại theo lịch | −0,001 [−0,018; 0,014] | −0,014 [−0,040; 0,006] |
| Cảnh báo và xét đổi mô hình | 0,031 [−0,003; 0,078] | −0,013 [−0,039; 0,009] |

Cả sáu khoảng tin cậy của mức giảm pinball đều chứa 0. Phần thấy rõ nhất vẫn là **độ phủ**: bật chỉnh khoảng kéo độ phủ trung bình từ 75,4% lên 79,4% năm 2018 và từ 72,5% lên 79,2% năm 2019.

### Vậy giá trị thật sự của MLOps nằm ở đâu?

Gom tất cả các kiểm tra lại, bức tranh thực tế khác hẳn tưởng tượng ban đầu của nhóm em: **MLOps không tỏa sáng ở chỗ kéo MAE hay pinball xuống thấp hơn, mà ở chỗ ngăn lỗi lan rộng, giữ độ phủ, chặn mô hình hỏng và truy ngược được mọi quyết định.**

| Phần đã thử | Nhìn lại thấy sao? | Ghi chú / điều kiện đi kèm |
|---|---|---|
| Kiểm tra số liệu mỗi tối | **Có ích rõ** | So với kiểm tra mỗi tuần, với điều kiện có người sửa ngay trong tối |
| Hiệu chỉnh khoảng | **Có ích cho độ phủ năm 2019** | Không đạt tiêu chí khuyên dùng khi gộp 2017–2018 vì pinball kém rõ |
| Học lại theo lịch | **Chưa đủ bằng chứng** trên tiểu cầu | Mức nền 90 ngày đã gánh mất phần lớn lợi ích; trên hồng cầu nội bộ lại có ích rõ |
| Cảnh báo, so bảy mô hình rồi đổi | **Chưa đủ bằng chứng** | Phần lợi năm 2018 dồn vào đúng một đợt tháng 4 |
| Cổng chặn lệch lớn và chạy song song | **Có ích** khi đưa lỗi vào | Vẫn lọt một phần bản hỏng, nhất là khi sai lệch nhỏ |
| Quay về bản trước, chạy lại, sao lưu | **Có ích** trong diễn tập | Chưa đo thời gian khôi phục thật trên AWS |
| Lưu căn cứ từng đêm | **Có ích** cho truy vết | Bài thử truy vết hai bên đúng bằng nhau (14/15 câu) |
| Bớt việc cho người | **Có ích** khi ít lỗi | Chưa đo giờ công thật; nhiều lỗi thì ngược lại |
| Tiết kiệm thời gian máy | **Không** | Bản đầy đủ tốn máy hơn cả hai bản đầu |
| Chọn bản đầy đủ vì dự báo sát hơn | **Chưa đủ bằng chứng** | Chưa có năm mới độc lập để kiểm tra |

Ba điểm sáng rõ nhất mà nhóm em đo được:

**1. Chặn số liệu sai trước khi nó làm hỏng chuỗi dự báo.**
Mỗi tháng nhóm em cố ý đưa từng loại lỗi trong năm loại ở Hình 1 vào dữ liệu, giả định có người sửa ngay tối hôm đó. Chỉ cần thêm bước kiểm tra tự động mỗi tối, số dự báo bị lệch so với dữ liệu đúng giảm từ **304 xuống 90** năm 2018 và từ **228 xuống 0** năm 2019. Riêng 12 lần thử gõ thừa một số 0 năm 2018, tổng độ lệch tuyệt đối của trung vị giảm từ **4.328 túi** (kiểm tra mỗi tuần) xuống **36 túi** (kiểm tra mỗi tối) và **91 túi** (bản đầy đủ).

![Ảnh hưởng của năm loại lỗi đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình 1. So sánh kiểm tra mỗi tuần (A), học lại (B) và đầy đủ (C) khi có người sửa ngay trong tối. Tổng của A qua cả năm loại lỗi năm 2018 là 6.125 túi. Hình không vẽ riêng bậc kiểm tra mỗi tối (S1).*

Khi thử nạp cả tệp (20 tệp thử), hệ thống đọc đúng 2/2 tệp hợp lệ đã đổi định dạng, chặn 16/18 tệp cố ý làm sai (trong đó có một lần báo nhầm tuần; khi thiếu trọn tuần, ứng dụng yêu cầu đối chiếu với sổ có ngày) và để lọt 2 tệp — phần này dẫn thẳng sang một đánh đổi lớn ở phần sau.

**2. Giữ độ phủ gần 80% mà không cần học lại.**
Năm 2019, khi nhu cầu tăng, hai bản không chỉnh khoảng tụt độ phủ xuống **72,3%** [67,0; 77,7], riêng quý 1 chỉ còn **61,8%**. Thêm bước hiệu chỉnh theo 56 sai số gần nhất kéo độ phủ lên **79,7%** [74,2; 83,8] (quý 1 lên 79,8%), số ngày nhu cầu vượt mức cao giảm từ **54 xuống 39** ngày — trong khi trung vị giữ nguyên và không cần học lại một lần nào. Tuy vậy, độ phủ cả năm vẫn che bớt sự chênh lệch theo ngày trong tuần: bản đầy đủ năm 2019 đạt 90,4% vào thứ Hai nhưng chỉ 73,1% vào Chủ nhật.

![Độ phủ theo cách vận hành](../figures/bao-cao-2026-12-26/do-phu.png)

*Hình 2. Độ phủ mục tiêu 80% qua hai năm. Kiểm tra mỗi tuần (A) và mỗi tối (S1) có cùng độ phủ; hiệu chỉnh khoảng (S2) tự nó đã kéo độ phủ lên gần 80% mà không cần học lại.*

**3. Chặn mô hình hỏng, phát hiện lỗi mã nguồn, khôi phục và truy vết.**
- *Cổng chặn khi học lại:* hai bản cũ và mới cùng dự báo lại 28 ngày; nếu lệch nhau trung bình quá **2,596 túi** (phân vị 95% của độ lệch giữa các bản bình thường năm 2017) thì giữ bản cũ. Năm 2018, cổng chặn được **2.765/3.311** bản cố ý làm hỏng và **484/602** bản học từ số liệu sai, đổi lại chặn nhầm **2/301** bản bình thường.
- *Chạy song song (shadow) trước khi đổi mô hình:* xét riêng bước chạy song song trên 6.923 bản hỏng (giả định 3.612 bản chỉ hỏng khi chạy thật đã qua bước so), tỷ lệ lọt giảm từ **60,4%** khi không chạy song song xuống **12,0%** ở 21 ngày và **11,2%** ở 28 ngày (776/6.923). Nếu xét cả điều kiện điểm phải thấp hơn ngay từ bước so (không cho phép kém 5%), trên 3.311 bản hỏng sẵn có 571 bản được đề xuất và 172 bản lọt qua cả 28 ngày (so với 1.143 và 369 nếu cho phép kém 5%); trên 3.612 bản chỉ hỏng lúc chạy thật thì hòa lúc so nên bị loại sạch (0 bản lọt, so với 604 khi cho phép kém 5%). Tính chung, bản đầy đủ để lọt **172/6.923** bản.

![Ba thông số vận hành](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Hình 3. Ba thông số thử năm 2018 (in đậm là mức đang dùng). Cột bên phải xét riêng thời gian chạy song song; xét cả điều kiện bước so thì số bản lọt còn thấp hơn. Lưu ý trục pinball không bắt đầu từ 0.*

- *Cài 24 lỗi vào mã nguồn:* bộ kiểm thử bắt trước tiên 19 lỗi, đối chiếu cấu hình bắt thêm 4 lỗi. Lỗi duy nhất lọt qua cả hai là ghi nhiệt độ cao nhất vào cột thấp nhất — và nó bị chặn ngay đêm đầu vì hệ thống phát hiện dữ liệu quá khứ bị thay đổi.
- *Quay về bản trước và khôi phục:* lệnh quay về mô hình cũ có hiệu lực từ dự báo kế tiếp nếu còn đủ hồ sơ và tệp mô hình (đã thử trực tiếp trên bản đầy đủ sau khi học lại; với bản học lại định kỳ thì suy ra từ mã dùng chung). Khi cố ý ngắt trước lúc ghi, cả năm cách đều thiếu dự báo tối đó nếu không chạy bù; trong diễn tập trên bản sao, không thể chạy lại ngay mà phải đợi đủ **15 phút** hết khóa và chắc chắn tiến trình cũ đã dừng, sau đó chạy lại thủ công cả 3 lần đều ra dự báo khớp trong **17–22 giây** (chưa tính thời gian phát hiện và chờ). Sao lưu lúc dừng ghi rồi khôi phục sang nơi trống khớp từng dòng và từng tệp trên cả SQLite lẫn PostgreSQL kèm kho tệp mô phỏng (mỗi bản 372 mã tra cứu, 136 mã có tệp riêng; cần nạp lại cấu hình ngoài bản sao lưu; chưa thử sao lưu khi đang ghi hay khôi phục trực tiếp trên AWS).
- *Truy vết và chống rò rỉ tương lai:* ở kiểm tra mỗi tối, học lại và đầy đủ, cả 365 đêm mỗi năm truy ngược được dữ liệu, mã nguồn và mô hình; tính lại hai đêm mỗi cách mỗi năm đều khớp (chương trình đơn giản của cách kiểm tra mỗi tuần không lưu đủ). Thay đổi dữ liệu từ ngày dự báo trở đi ở 17 mốc thử không làm đổi kết quả của bảy mô hình, năm cách vận hành và lượt chạy đêm của bản đầy đủ (mốc chọn sau khi biết lịch học và đổi mô hình; phép này chưa kiểm tra bước chọn biến và thông số). Tuy nhiên, một chi tiết thú vị khi cho tác nhân AI làm bài thử truy vết: dùng hồ sơ hệ thống hay dùng tệp của cách đơn giản đều trả lời đúng **14/15 câu**, và đọc tệp đơn giản còn nhanh hơn — vì câu trả lời “không đủ căn cứ để biết” cũng được tính điểm đúng.

<!-- BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex, nc-ra-soat-tung-phan.tex, nc-canh-bao.tex, nc-song-song.tex. T/T1, T/T2, T/T3, T/T4, T/T5, T/t6_pairs.csv, T/t8_faults.csv, T/t9_calibration.csv, T/o2_drill2_fixed.csv, T/o3_tracing.csv. G/C/G8_files.csv, G/C/G9_*.csv, G/D/g14_*.csv. -->

---

## Những đánh đổi khó chịu nhất mà nhóm em phải chọn

Làm đến giai đoạn này, nhóm em nhận ra hầu như mọi quyết định quan trọng trong MLOps đều không có phương án “được hết mọi bề”. Dưới đây là năm đánh đổi làm nhóm em suy nghĩ nhiều nhất.

### Chặn dữ liệu sai vs. Trống dự báo, thêm thao tác — và lỗ hổng của việc chỉ kiểm tra tổng

Lợi thế chặn lỗi ở phần trên đi kèm hai điều kiện rất thực tế:
- **Phụ thuộc vào người trực:** nếu không ai xử lý trong tối mà chờ đến thứ Hai, hệ thống dừng phát dự báo để tránh đưa số sai — đổi lại năm 2019 mỗi loại lỗi làm **thiếu 48 dự báo**. Ngược lại, nếu ở quy trình thủ công cũng có người soi số liệu mỗi tối thì lợi thế tự động gần như không còn.
- **Công việc của người dùng đảo chiều khi dữ liệu hay lỗi:** năm 2019 khi không đưa lỗi vào, kiểm tra mỗi tuần cần 53 thao tác còn bản đầy đủ chỉ cần 2. Nhưng nếu mỗi ngày thiếu đều phải hỏi và chạy lại thì hai bên hòa vốn ở mức **51 lỗi/năm**; khi đưa 60 lỗi vào, bản đầy đủ tốn thêm 180 thao tác so với 120 của cách kiểm tra mỗi tuần. Nhóm em chưa đo tần suất lỗi thật hay số giờ làm việc ngoài bệnh viện.

Ngoài ra, có hai “vết nứt” rất đáng nhớ lộ ra khi thử lỗi:
- **Gõ 4 thành 40 ngày 15/02/2018 lọt qua ngưỡng 5 lần mức thường.** Vì 40 vẫn trông bình thường, hệ thống cho qua. Điều bất ngờ là bản chỉ kiểm tra mỗi tối chỉ bị lệch **90 dự báo** rồi tự hết khi con số sai trôi khỏi mức nền 90 ngày, còn hai bản có học lại lại **học luôn con số sai đó** nên lệch kéo dài tới **319 dự báo**! Tự động học lại không phải lúc nào cũng an toàn hơn đứng yên.
- **Hai tệp lỗi lọt qua trong bài thử 20 tệp:** một là *mất chữ số cuối* (từ 60 thành 6, tổng giảm từ 66 xuống 12 túi), hai là *tráo hai cột cấp cứu và thường* (cả 902 ngày sai thành phần nhưng tổng vẫn đúng). Lý do: nghiên cứu chỉ dừng khi tổng bằng 0 hoặc vượt **5 lần** trung bình tối đa 90 ngày gần nhất (cần tối thiểu 28 ngày; mức 5 không báo nhầm ngày nào trong 1.068 ngày thật và bắt 1.031 lần gõ thừa số 0). Sau khi thấy lỗi mất chữ số cuối, nhóm em thêm vào mã nguồn quy tắc hỏi lại khi tổng **dưới 1/5 mức thường** (lấy nghịch đảo của 5, chưa thử nghiệm chọn ngưỡng). Cần lưu ý sự khác biệt này khi đọc các bảng lỗi: quy tắc mới chưa nằm trong các lượt chạy nghiên cứu, sẽ hỏi xác nhận ở 9 ngày thấp nhưng đúng trong 2016–2019 (5 ngày thuộc 2018–2019), và xác nhận xong thì cả 730 dự báo của bản đầy đủ khớp trong sai số cho phép. Còn lỗi tráo hai cột cấp cứu/thường thì hiện tại vẫn lọt hoàn toàn.

### Độ phủ 79,7% vs. Kỷ luật chọn cấu hình theo quy tắc đã khóa

Đây là quyết định làm nhóm em lấn cấn nhất. Năm 2019, nhìn độ phủ của cách khuyên dùng tụt xuống **72,3%** trong khi bật hiệu chỉnh khoảng đưa ngay về **79,7%**, rất khó để không muốn bật nó lên.

Nhưng nhóm em đã khóa quy tắc chọn khuyến nghị từ trước khi chấm 2019: một bước thêm vào chỉ được khuyên dùng nếu đạt tiêu chí ngay trên dữ liệu chọn (gộp 2017 và 2018). Hiệu chỉnh 56 ngày ban đầu được chọn vì trên mô hình khởi đầu có học lại 90 ngày năm 2018 nó kéo độ phủ từ 76,4% lên 80,3%. Thế nhưng khi tách riêng hiệu chỉnh khỏi học lại và gộp 2017–2018, nó làm **pinball kém rõ ràng (−0,019 [−0,035; −0,003])** — và để kéo độ phủ lên năm 2019, nó phải nới bề rộng khoảng từ **36,9 lên 45,7 túi**. Giữ đúng kỷ luật khoa học nghĩa là chưa khuyên dùng bước này, đồng thời ghi rõ đây là thứ đầu tiên cần cân nhắc lại khi có dữ liệu mới hoặc khi hỏi bệnh viện họ coi trọng độ phủ hay bề rộng khoảng hơn.

### Cảnh báo và tự đổi mô hình: phản ứng nhanh vs. nhiễu và “bẫy một sự kiện”

Trong bản đầy đủ, khi có ít nhất 7/28 ngày có số thật gần nhất vượt mức cao (và cách lần so trước ít nhất 28 ngày), hệ thống so cả bảy mô hình trên 28 ngày gần nhất; ứng viên phải thấp điểm hơn cả lúc so lẫn sau 28 ngày chạy song song (hòa thì giữ bản cũ).

Khi bóc tách kỹ kết quả, nhóm em nhận ra căn cứ của phần đổi mô hình mỏng hơn kỳ vọng:
- **Toàn bộ lợi thế năm 2018 đến từ đúng một đợt tháng 4/2018.** Khi chọn mức cảnh báo (trên bảy mô hình khởi đầu, chạy song song 14 ngày), mức 7 hơn tắt cảnh báo 0,042 [0,008; 0,090], nhưng p sau Holm là **0,231**. Bỏ đợt tháng 4/2018 đi thì cả năm không có lần đổi nào. Cũng nhờ đúng đợt đó mà cửa sổ so 28 ngày hơn trung bình 14, 56 và 84 ngày là 0,052 [0,021; 0,090].
- **Trên mô hình khởi đầu đã chọn**, bản đầy đủ không đổi mô hình lần nào năm 2018. Năm 2019 nó mở cảnh báo 5 lần, so 2 lần và đổi 2 lần: lần sang Lasso hơn 2,0% lúc chạy thử nhưng lại kém 0,7% trong 90 ngày sau; lần sang Ridge chỉ còn 13 ngày cuối năm để chấm.
- **Lần lượt khởi đầu bằng từng mô hình**, bản đầy đủ so với học lại năm 2019 là −0,011 [−0,045; 0,014]; qua hai năm có 10 lần đổi, 6 lần đủ 90 ngày chấm thì 5/6 đúng hướng, nhưng gộp các lần đổi gần nhau về cùng mô hình thì chỉ còn 2/3 đợt đúng hướng.
- **Thử làm cho nhạy hơn cũng chưa rõ hơn:** trong 8 đợt nhu cầu trung bình 28 ngày tăng từ 10% trở lên (cách nhau ít nhất 56 ngày) của 2018–2019, có 3 đợt không mô hình nào mở cảnh báo trong 56 ngày theo dõi. Nhưng hạ ngưỡng xuống 4/28, so 14 ngày và chạy song song 7 ngày thì năm 2019 so với bản đầy đủ cũng chỉ 0,042 [−0,025; 0,081] (chưa phân biệt được); học lại ngay khi cảnh báo so với học lại theo lịch là −0,002 [−0,007; 0,006].
- **Thử đổi tháng bắt đầu** (chạy từ đầu từng tháng năm 2018, chấm cùng 364 ngày năm 2019): ở cả 12 lịch, pinball của bản đầy đủ đều cao hơn bản học lại từ 0,008 đến 0,055 túi, dù mọi khoảng đều chứa 0 (riêng tháng 1 so với trung bình các tháng khác ở bản đầy đủ là −0,0001 [−0,0211; 0,0162], p sau Holm = 0,991).
- **Cái giá về thời gian máy:** phát lại 365 đêm năm 2019 (chưa tính lần học đầu), kịch bản đơn giản của cách kiểm tra mỗi tuần chỉ mất **20,2 giây**. Đi qua cùng vòng lặp hằng đêm thì kiểm tra mỗi tuần mất 291 giây, kiểm tra mỗi tối mất 316 giây và bản đầy đủ mất **347 giây** (mới đo một lần).

### Thành thật trên trang dự báo thay vì tạo “điểm tin cậy” giả

Ban đầu nhóm em muốn trang dự báo báo được cho nhân viên biết *ngày mai có đáng tin không*. Nhưng khi đo thử năm 2019 trên cấu hình khuyến nghị, tỷ lệ ngày thực tế vượt mức cao là **14,8%** vào những ngày trang ghi “Cần kiểm tra thêm” và **14,9%** vào những ngày không báo — hầu như không phân biệt được.

Vì vậy nhóm em chấp nhận một đánh đổi về trải nghiệm: **không tô vẽ chỉ số tin cậy cho ngày mai**. Trang dự báo chỉ đặt sai số thường gặp, sai số 28 ngày và tuần vừa qua cạnh nhau, kèm lịch sử theo tháng, những ngày vượt cận trên và lý do cảnh báo. Dòng “Chưa có cảnh báo sai số” được giải thích rõ là chỉ mô tả quá khứ. Tương tự, các cảnh báo khác ngoài vượt cận trên chỉ báo cho người trực xem chứ không tự động kích hoạt so hay đổi mô hình.

### Khuyên bệnh viện dùng bản đơn giản, nhưng trên AWS vẫn chạy bản đầy đủ

Lúc đầu chính nhóm em cũng thấy điều này hơi ngược nếu không giải thích rõ. Sau khi cân nhắc lại mục tiêu đề tài, nhóm em chọn tách bạch hai câu chuyện:
- **Khuyến nghị sử dụng trên chuỗi tiểu cầu tương tự:** chỉ cần mô hình cố định cộng kiểm tra số liệu tự động mỗi tối, vì đó là bậc cao nhất vượt qua tiêu chí đã khóa mà ít rủi ro và dễ vận hành.
- **Bản trình diễn trên AWS:** bật bản đầy đủ, bởi khóa luận là một bài trình diễn hệ thống MLOps hoàn chỉnh — nếu tắt hết học lại, cảnh báo, so mô hình và chạy song song thì phần lớn kiến trúc đã xây không bao giờ chạy trên môi trường thật.

---

## Hệ thống thực tế và trạng thái trên AWS

![Kiến trúc hệ thống Bloodcast](../figures/2026-12-28-fig-mlops-architecture.png)

*Hình 4. Kiến trúc hệ thống tại máy và trên AWS. Trang nhập số liệu chỉ có ở bản tại máy. Nhu cầu và thời tiết lấy từ Zenodo, ngày lễ lấy từ lịch riêng.*

### Vài lựa chọn kiến trúc và lý do đằng sau

- **Đẩy mã nguồn và khai báo mô hình, không đẩy tệp mô hình đã học:** dữ liệu bệnh viện không được phép đi vào Git hay ảnh Docker, nên môi trường chạy tự huấn luyện trên dữ liệu của chính nó.
- **Tách gọn môi trường phát triển và môi trường đám mây:** ở máy cá nhân nhóm em dùng Docker Compose, SQLite và Prefect cho gọn; khi lên AWS thì bỏ Prefect, tách thành một máy nhỏ chạy 24/7 phục vụ các trang cùng một tác vụ Fargate chạy mỗi đêm theo lịch EventBridge lúc 20:00 giờ Việt Nam (mỗi lượt tiến một ngày lịch sử), lưu trạng thái vào PostgreSQL trên RDS, sao lưu lên S3 sau mỗi đêm và báo lỗi qua CloudWatch + SNS. Đánh đổi là phải duy trì hai cách chạy, và trang nhập liệu (có đăng nhập, hỗ trợ nhập/sửa từng ngày hoặc nạp tệp, nhắc ngày thiếu và chỉ rõ dự báo nào dùng số đó) hiện mới chạy ở máy cá nhân (mặc định tắt), chưa đưa lên AWS.
- **Mọi thứ nối nhau để soi ngược được:** từ trang dự báo có thể sang Grafana xem từng đêm chạy, sai số, cảnh báo và trọn đợt chạy song song; từ mỗi quyết định có thể sang MLflow xem hồ sơ lượt chạy và tệp mô hình, kể cả khi ứng viên bị từ chối.

![Cây quyết định trong một đêm của bản đầy đủ](../figures/2026-12-28-fig-daily-decision-tree.png)

*Hình 5. Một đêm vận hành của bản đầy đủ. Hệ thống hỏi khi tổng bằng 0, trên 5 lần hoặc dưới 1/5 mức thường. Lượt gọi dự phòng lúc 20:30 chưa bật trên AWS.*

Trong Hình 5, *champion* là mô hình đang dùng còn *shadow* là ứng viên chạy song song để so với nó. Con số 2,6 túi trên hình là làm tròn từ ngưỡng 2,596 túi ở phần trên. Một chi tiết vận hành cần nhớ: hệ thống đăng ký bản học lại lên MLflow trước khi quyết định có dùng bản đó hay không.

### Những lỗi bắt được và vá kịp trước khi đưa lên AWS

Thay vì chỉ đếm số bài kiểm thử đạt, nhìn lại nhóm em thấy đáng giá nhất là những lỗi thật bị lộ ra trong lúc chạy thử kiểm thử, diễn tập sự cố và dựng thử trên ECS/AWS:

- **Nguy cơ xóa sạch kho PostgreSQL đang triển khai:** khi biến môi trường trỏ vào PostgreSQL của hệ thống, chạy nhầm một kịch bản nghiên cứu hoặc khởi tạo lại sẽ xóa trắng lịch sử và mô hình đã đăng ký. Nhóm em khóa lại để các kịch bản độc lập từ chối hoặc bỏ qua địa chỉ này.
- **MLflow chạm trần 2 GiB RAM ngay khi vừa bật trên ECS:** lúc chạy thử tác vụ ở máy, MLflow mặc định mở tám tiến trình nền không dùng tới nên ăn kín ngay mức 2 GiB; tắt phần này đi thì mức dùng giảm còn khoảng 1 GiB.
- **Kẹt khóa ghi và che mất lỗi gốc:** khi MLflow gặp lỗi giữa đêm, hệ thống không nhả khóa ghi khiến đêm sau bị treo chờ và mất dòng ghi nhận khởi động, còn lỗi đóng kết nối lại đè mất lỗi thật. Đã sửa để luôn nhả khóa và giữ nguyên nguyên nhân gốc.
- **Lên PostgreSQL và S3 mới lộ lỗi:** đường dẫn `/monitoring` ban đầu tưởng địa chỉ cơ sở dữ liệu là tệp cục bộ nên trả lỗi 500 (đã sửa và ép kiểm thử hỏi mọi trang API trên cả SQLite lẫn PostgreSQL). Vì ổ đĩa Fargate mất sạch sau mỗi đêm, nhóm em phải lưu cả phiên bản dữ liệu DVC và hồ sơ lên S3; ngay lần nạp đầu lên AWS đã bị chặn vì quyền IAM thiếu thư mục `versions/` (bài kiểm thử cũ cũng chép thiếu danh sách thư mục; đã mở quyền đọc/ghi nhưng vẫn cấm xóa và kiểm tra lại bằng trình mô phỏng quyền của AWS).
- **Ngắt giữa đêm trước khi lưu dự báo thì khóa chết 12 tiếng:** trong cả ba lần diễn tập ngắt đột ngột ban đầu, hệ thống giữ dấu nhận lượt suốt 12 tiếng nên chạy lại vẫn báo thành công mà không tạo dự báo — phải vào SQL xóa tay. Sau khi sửa để lưu kèm ngày dự báo cuối, hệ thống cho phép tự chạy bù sau 15 phút mà không đụng SQL (vẫn bỏ qua nếu dự báo đã kịp lưu), đồng thời viết thêm lịch gọi dự phòng 20:30.
- **Lỗi lộ ra lúc thử trang và thử tệp xấu:** thanh điều hướng chỉ đọc trả mã 403 thay vì 501 khiến MLflow không mở được tệp lưu ở thư mục cục bộ; biểu đồ chạy song song dễ làm người xem tưởng bộ lọc ngày bị bỏ qua (chú thích rõ và đổi trục sang ngày thật); và quy tắc kiểm tra dữ liệu ban đầu để lọt lỗi mất chữ số cuối (60 thành 6) cũng như đoán nhầm ngày khi thiếu trọn tuần (thêm mức hỏi dưới 1/5 và yêu cầu đối chiếu sổ ngày).

### Tự động hóa và tình hình lúc chốt 28/12

- **CI/CD và an toàn ảnh Docker:** GitHub Actions chạy kiểm thử tự động; quy trình dựng ảnh ứng dụng và Grafana có quét lỗ hổng bằng Trivy kèm lịch quét hằng tuần. Khi phát hành từ nhánh chính, hệ thống tự đẩy ảnh lên AWS, cập nhật các trang, cập nhật tác vụ đêm và tự kiểm tra lại (đổi hạ tầng hoặc nạp lại lịch sử làm riêng).
- **Trạng thái thực tế trên AWS:**
  - Lịch tự chạy bật từ ngày 27/12 (lịch sử dựng đến 30/11/2019, đã chạy thử ngày 01/12/2019).
  - Bản có quy tắc hỏi tổng dưới 1/5 và xử lý tuần thiếu đã chạy trên AWS từ **17:50 giờ Việt Nam ngày 28/12**. Dịch vụ và bốn cảnh báo CloudWatch (quá 26 giờ chưa xong đêm nào, cơ sở dữ liệu dưới 2 GB trống, mất tín hiệu dịch vụ 10 phút, lỗi máy chủ EC2) đều bình thường.
  - **Ba việc chưa chốt trên AWS:** chưa có kết quả lượt tự chạy lúc **20:00 tối 28/12**; lượt gọi dự phòng lúc **20:30** (tự bỏ qua nếu đêm đang chạy hoặc đã ghi dự báo) đã có trong mã nhưng **chưa áp dụng Terraform**; và đợt quét Trivy hằng tuần phát hiện cảnh báo mức cao trong ảnh Grafana — nhánh cập nhật các gói vẫn đang mở, chưa gộp.

<!-- O1: infra/ecs/README.md, TRIEN-KHAI.md, CD.md, .github/workflows. Commits 9833747, 34d65e2, a731175, f3d6b13, df53b4c. Mốc triển khai PR #46 lúc 10:50 UTC và PR #47 ngày 28/12. BC/vh2019-nhan-trang.tex. -->

---

## Thử nghiệm giao diện, tái lập và những chỗ nhóm em tự thấy còn thiếu

Nhóm em muốn ghi thật rõ chỗ nào mới là giả lập, chỗ nào chưa làm thật, để không tự tạo cảm giác mọi thứ đã tròn trịa:

- **Thử các trang mới dừng ở tác nhân AI và một lời kể lại:** trong năm lượt thử độc lập, tác nhân AI đóng vai nhân viên tự thao tác đều hoàn thành không đọc nhầm; hai lượt rà toàn trang không thấy sai số liệu (các lỗi giao diện lộ ra đã nêu ở phần trên). Ngoài ra có một điều dưỡng xem trang dự báo và nhận xét là “đủ tốt” — nhưng đây chỉ là lời kể lại từ một người, hoàn toàn không phải đánh giá người dùng tại bệnh viện.
- **Tái lập nghiên cứu vẫn còn vướng:** khi cho hai tác nhân AI tự làm lại theo hướng dẫn, cả hai đều phải đọc thêm mã nguồn mới tìm ra lệnh chạy. Cả hai làm lại được năm 2018; sang năm 2019 thì lúc đó kho công khai thiếu nhãn phiên bản (`git tag`) của giao thức nên một tác nhân dừng lại, tác nhân kia tự gắn nhãn trên bản mã khác bản khóa và ra số khớp. Nay nhãn gốc và gói kết quả đã công khai, nhưng **chưa có lượt chạy độc lập nào kiểm lại từ đầu theo đúng [hướng dẫn tái lập](../tai-lap.md)** hiện hành.
- **Giới hạn thống kê khi nhìn lại toàn bộ các phép so:** rà lại 93 phép so về mô hình, thông số và cách vận hành từ trước tới nay, nhóm em tính lại được 34 phép và **không phép nào còn rõ sau khi hiệu chỉnh nhiều phép so theo từng nhóm** (59 phép còn lại thiếu điểm từng ngày để tính lại). Các đợt đưa lỗi và diễn tập cũng chỉ nói được hệ thống phản ứng thế nào khi lỗi xảy ra, không cho biết ngoài thực tế lỗi đó hay gặp đến đâu.
- **Giới hạn phạm vi:** hệ thống mới dự báo cho ngày kế tiếp; chưa đánh giá đầy đủ dữ liệu đến muộn, khả năng mở rộng sang chuỗi khác hay các lỗi khó phát hiện; chưa đo năng lực bắt lỗi tổng quát của bộ kiểm thử; chưa có đánh giá về tồn kho, chịu tải hay an toàn truy cập.
- **Hồ sơ bảo vệ:** đã biên dịch khóa luận, 14 trang chiếu và kịch bản 15 phút (kèm phần hỏi đáp hội đồng), nhưng nhóm em vẫn phải tự điền thông tin trường, khoa, tên đề tài chính thức, thành viên, giảng viên, bảng phân công đóng góp và thêm căn cứ về quy trình thực tế tại bệnh viện.

<!-- O3a: T/o3_reproduction.csv, o3_verification.csv. T6: T/t6_previous.csv. G1–G4, G7, G10–G13: docs/ket-qua-kiem-tra-do-ben.md mục 5. -->

---

## Muốn xin ý kiến giảng viên và mấy việc sắp làm

**Ba câu hỏi nhóm em đang muốn trao đổi:**

1. Có nên tạo thêm các đợt nhu cầu tăng giả lập để đo xem khi nào học lại mới thật sự phát huy, hay chỉ nên giữ kết luận trên các đợt biến động có thật trong dữ liệu?
2. Khi độ phủ của cách khuyên dùng tụt xuống 72,3% năm 2019 nhưng bước chỉnh khoảng lại làm pinball kém đi trên năm chọn, lúc thử trên dữ liệu mới nên ưu tiên tiêu chí nào hơn?
3. Nếu muốn kiểm chứng thực tế với người nhập số liệu và người xem dự báo ở bệnh viện, cần đo thêm những gì để thuyết phục?

**Mấy việc nhóm em sẽ làm tiếp:**

1. Theo dõi bản đang chạy trên AWS đến hết ngày 26/01/2027 — ghi nhận số đêm chạy đúng giờ, số đêm lỗi, thời gian chạy và tách rõ đêm hết dữ liệu với đêm lỗi thật (kèm việc bật lượt dự phòng 20:30 nếu cần).
2. Xử lý nhánh cập nhật gói Grafana cho cảnh báo Trivy và nghĩ cách kiểm tra chéo hai cột cấp cứu và thường để không bị lọt lỗi tráo cột.
3. Thử chạy lại sạch từ đầu theo hướng dẫn tái lập trên bản mã đã khóa, rồi hoàn tất các phần thông tin nhóm em cần xác nhận trong bộ hồ sơ bảo vệ.
