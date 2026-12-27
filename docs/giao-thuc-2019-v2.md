# Giao thức so sánh ba chính sách trên năm 2019 (v2)

**Viết ngày 24/12/2026, trước khi chọn được nhịp huấn luyện lại và trước khi có kết quả thử ngưỡng.** Lúc đó đã thấy điểm của mô hình khởi đầu với nhịp 1 và 3 ngày, chưa thấy nhịp 7, 30, 90 ngày và không huấn luyện lại. Đây là bước 4 của [đề xuất đã được giảng viên duyệt](meetings/2026-12-23-de-xuat-thi-nghiem.md). Các giá trị được chọn ở bước 2 và 3 không chép lại ở đây mà đọc từ `reports/thesis_study/2_selected_models.yaml`, `3_selected_cadence.yaml` và `4_selected_thresholds.yaml`. Giao thức được khóa bằng tag `prod2019-protocol-v2` sau khi diễn tập năm 2018 đạt và trước đêm 2019 đầu tiên.

Lần chạy 2019 cũ (`prod2019-protocol-v1`, `prod2019-results-v1`) được giữ nguyên. Lý do chạy lại: mô hình, bộ biến, nhịp huấn luyện lại và chính sách đều đã đổi. **Năm 2019 đã được nhóm xem nhiều lần, nên đây không phải kiểm tra trên dữ liệu chưa từng thấy.**

## 1. Ba chính sách

Cả ba bắt đầu ngày 01/01/2019 với cùng mô hình, cùng bộ biến, cùng thông số, huấn luyện trên cùng dữ liệu đến 31/12/2018, và nhận cùng số liệu vào cùng ngày.

| | A. ML truyền thống | B. MLOps theo lịch | C. MLOps đầy đủ |
|---|---|---|---|
| Huấn luyện lại | Không | Mỗi $N$ ngày, tính từ 01/01/2019 | Như B |
| Bản huấn luyện lại được dùng khi nào | – | Ngay đêm đó, nếu dự báo cho ngày kế tiếp hợp lệ (đủ ba phân vị, hữu hạn, tăng dần) | Như B |
| Chỉnh khoảng mỗi đêm | Không | Theo kết luận của phép thử 5 | Như B |
| Kiểm tra dữ liệu, lưu phiên bản DVC, chạy bù | Không | Có | Có |
| Cảnh báo, so bảy mô hình, shadow, thay mô hình | Không | Không | Theo [giao thức thử ngưỡng](giao-thuc-nguong.md) |
| Người kiểm tra | Mỗi thứ Hai, theo danh sách ở mục 4 | Chỉ khi hệ thống báo | Chỉ khi hệ thống báo |

Trung bình 7 ngày với khoảng lấy từ sai số quá khứ, huấn luyện lại theo cùng nhịp $N$, được đặt bên cạnh làm mốc.

**Ngày thiếu số liệu.** Tệp gốc thiếu ngày 01/03/2019. Ngày này được điền bằng số của 7 ngày trước để tính các biến trễ, thời tiết lấy của ngày gần nhất có số. Nó không dùng để huấn luyện, không chấm điểm và không được đếm trong các cửa sổ 28 ngày, 56 ngày hay thời gian shadow. Áp dụng như nhau cho cả ba chính sách. Số ngày được chấm là 364.

## 2. Cách chạy

> **Ghi chú sau khi công bố kết quả.** Xem [lệnh tái lập bảng 4a và 4b](tai-lap.md) cho A, B, C và hai bước trung gian S1, S2 (thay đổi 56). Quy định chạy một lần ở mục này áp dụng cho lần đo gốc của nhóm.

1. **Hai cách tính độc lập.** Vòng lặp hằng đêm thật (`run_day`) chạy từng ngày và chỉ thấy số liệu đến hôm trước. Bản phát lại (`bloodcast.policy`) tính cùng chính sách từ dự báo có sẵn. Hai bên phải khớp từng ngày: cùng mô hình được dùng, cùng ngày cảnh báo, cùng ngày thay, và dự báo lệch không quá 1e-8.
2. **Diễn tập năm 2018** với cả ba chính sách, rồi đối chiếu với kết quả bước 3. Không khớp thì sửa code, chưa được chạy 2019.
3. **Rà soát độc lập** code và giao thức trước khi gắn tag.
4. **Chạy 2019 từ commit sạch, đúng một lần.** Lỗi hạ tầng thì chạy tiếp hoặc chạy lại từ kho trống và ghi lại. Lỗi code thì dừng, ghi lý do, sửa, gắn tag mới và công bố cả hai lần.
5. Không chỉnh gì theo kết quả 2019.

## 3. Kết quả dự báo

- **Quyết định:** pinball trung bình của ba phân vị, tính trên khoảng người dùng thấy, trên 364 ngày.
- **So sánh:** C với A là kết quả chính. B với A cho biết giá trị của huấn luyện lại và các phần tự động đi kèm. C với B cho biết giá trị của cảnh báo và thay mô hình. Mỗi phép so có khoảng tin cậy 95% (bootstrap theo cặp, khối 14 ngày, 10.000 lần, kèm khối 7 và 28 ngày).
- **Kết luận cho mỗi phép so** là một trong ba: tốt hơn rõ ràng, kém hơn rõ ràng, hoặc chưa phân biệt được.
- **Báo kèm:** pinball trước khi chỉnh khoảng, MAE, bias, độ phủ, số ngày vượt cận trên, kết quả từng tháng; với C, số lần cảnh báo, so sánh, đề xuất, thay, từ chối, và mô hình mới có còn tốt hơn mô hình bị thay trong 90 ngày sau đó không.

## 4. Kết quả vận hành

Phần này đo bằng cách đưa lỗi vào bản sao của dữ liệu, không ảnh hưởng đến lần chạy ở mục 3.

**Năm lỗi dữ liệu,** mỗi lỗi đưa vào ngày 15 của từng tháng năm 2019, tức 12 lần mỗi lỗi, 60 lần mỗi chính sách: thiếu ngày; trùng ngày; số âm; gõ thừa một số 0; ghi 0 thay vì để trống. **Một sự cố:** lượt chạy đêm 15 bị hỏng giữa chừng, 12 lần.

| Chỉ số | Định nghĩa |
|---|---|
| Lỗi bị chặn | Hệ thống dừng hoặc loại giá trị hỏng **trước khi** đưa ra dự báo cho ngày kế tiếp |
| Dự báo đúng | Trùng với dự báo của lần chạy không có lỗi, lệch không quá 1e-8 |
| Thời gian khôi phục | Số ngày từ dự báo sai hoặc thiếu đầu tiên đến khi dự báo đúng trở lại |
| Thao tác thủ công | Mỗi lần kiểm tra, mỗi lần sửa số liệu, mỗi lần chạy lại bằng tay tính là một |
| Chi phí | Số lần huấn luyện và thời gian máy tính, đo trên cùng một máy, một tiến trình |

**Giả định về người.** Người phát hiện lỗi thì sửa số liệu và chạy lại trong cùng ngày, như nhau ở mọi chính sách. Khác biệt duy nhất là **khi nào họ biết**:

- Chính sách A: ở lần kiểm tra kế tiếp. Tính cho kiểm tra mỗi ngày, mỗi tuần và mỗi tháng; mỗi tuần là kết quả chính. Danh sách kiểm tra gồm: có dự báo cho ngày mai không, số ngày trong tệp có liên tục và không trùng không, có số âm không, có ngày nào bằng 0 hoặc cao hơn **5 lần** mức nền 90 ngày không (phép so F.1; bản nháp trước ghi ba lần).
- Chính sách B và C: ngay đêm đó nếu hệ thống dừng hoặc báo. Lỗi hệ thống không nhận ra thì **không được tính là đã khôi phục**, và ghi rõ là không phát hiện. Trường hợp này được báo thêm với giả định có người kiểm tra mỗi tuần theo cùng danh sách.

Vì vậy thời gian khôi phục của A phụ thuộc trực tiếp vào giả định về lịch kiểm tra. Báo cáo phải nêu điều này cạnh con số.

### Tiêu chí đạt

Viết trước khi chạy. Chỉ đặt **đạt hoặc không đạt** ở chỗ mà một lần sai có nghĩa là code hỏng. Những kết quả còn lại phụ thuộc vào dữ liệu nên chỉ được **báo**, không có mức "đạt" nào do nhóm tự đặt.

| Mục tiêu | Kịch bản | Tiêu chí | Bằng chứng |
|---|---|---|---|
| Hai cách tính cho cùng kết quả | Vòng lặp thật và bản phát lại, cả năm, ba chính sách | **Đạt** khi khớp mọi ngày: mô hình, cảnh báo, ngày thay, dự báo lệch không quá 1e-8 | Bảng đối chiếu từng ngày |
| Không dùng số liệu tương lai | Mỗi đêm | **Đạt** khi ngày cuối của dữ liệu học luôn trước ngày dự báo | Nhật ký từng đêm |
| Chặn thiếu ngày, trùng ngày, số âm (B, C) | 36 lần đưa lỗi | **Đạt** khi 36 trên 36 bị chặn trước khi có dự báo. Quy tắc kiểm tra trực tiếp ba lỗi này nên không có lý do bỏ sót | Bảng từng lần đưa lỗi |
| Chặn số 0 thay cho ô trống (B, C) | 12 lần | **Đạt** khi mọi lần đều bị chặn, trừ ngày thật có nhu cầu bằng 0 (không tạo ra lỗi) | Như trên |
| Chặn gõ thừa một số 0 (B, C) | 12 lần | **Báo** số lần bị chặn. Trên 2016–2018 quy tắc bắt được 1.031 trên 1.068 lần, nên bỏ sót một lần không phải là lỗi code | Như trên, kèm nhu cầu của ngày bị bỏ sót |
| Báo nhầm (B, C) | Mọi ngày thật của 2019 | **Báo** số đêm bị dừng nhầm. Trên 2016–2018 là 0 vì nhu cầu cao; ngày thật bằng 0 vẫn bị dừng | Nhật ký xác nhận |
| Dự báo đúng trở lại sau khi sửa | Mọi lỗi đã bị chặn hoặc được phát hiện | **Đạt** khi dự báo sau khi sửa trùng với lần chạy không lỗi | Bảng đối chiếu |
| Chịu được ngắt giữa chừng | 12 lần ngắt đêm 15 | **Đạt** khi kho dữ liệu không có bản ghi dở hay trùng. **Báo** dự báo cho ngày 16 có kịp trong buổi tối 15 không | Kiểm tra kho sau mỗi lần |
| Tái lập được | Chạy lại một đêm từ phiên bản dữ liệu đã lưu | **Đạt** khi dự báo trùng, lệch không quá 1e-8 | Mã phiên bản DVC, commit, lượt chạy MLflow |
| Thời gian khôi phục, thao tác thủ công, chi phí | Cả ba chính sách | **Báo**, kể cả khi A bằng hoặc tốt hơn B, C | Bảng A, B, C |
| Độ chính xác | Mục 3 | **Báo** theo ba kết luận ở mục 3; không có mức "đạt" | Bảng và khoảng tin cậy |

Một tiêu chí "đạt" bị trượt trong diễn tập 2018 thì sửa code trước khi gắn tag. Trượt trong lần chạy 2019 thì áp dụng điểm 4 của mục 2 và công bố.

## 5. Điều cần nói rõ khi báo cáo

- Năm 2019 đã được xem trước. Chính sách A là quy trình do nhóm mô tả, không phải quan sát tại bệnh viện.
- Mỗi năm chỉ có vài lần cảnh báo, nên phép so C với B có thể không đủ để kết luận.
- Lỗi do nhóm đặt ra. Kết quả cho biết hệ thống xử lý được loại lỗi nào, không cho biết lỗi đó xảy ra bao nhiêu lần trong thực tế.
- Dữ liệu của một bệnh viện; không suy ra được cho bệnh viện khác.
- Kết quả được báo cáo nguyên như vậy, dù tốt hay xấu cho MLOps.

## Thay đổi

**24/12/2026, trước khi chạy vòng lặp trên dữ liệu thật của năm nào và trước khi viết code đưa lỗi vào.**

1. **Kiểm tra tự động của B và C dùng đúng danh sách của người ở mục 4.** Các kiểm tra đang có bắt được thiếu ngày, trùng ngày và số âm, nhưng chỉ ghi nhận mà không chặn số 0 và số cao bất thường. Để nguyên thì phép so chỉ cho biết danh sách nào dài hơn, không cho biết tự động hóa có ích gì. Vì vậy đêm của B và C dừng khi số liệu mới nhất bằng 0 hoặc cao hơn mức nền 90 ngày một số lần, lấy từ phép so F.1 của [giao thức tìm căn cứ](giao-thuc-can-cu.md).
2. **Báo nhầm có giá.** Ngày thật bị dừng thì người xác nhận trong cùng buổi tối, dự báo không đổi, và mỗi lần xác nhận tính là một thao tác thủ công. Áp dụng cho cả lần chạy ở mục 3. Người kiểm tra ở chính sách A gặp cùng ngày đó cũng tính một thao tác xác nhận.
3. **Người sửa số liệu** nghĩa là đưa dòng của ngày đó về đúng như trong tệp gốc.
4. **Kiểm tra mỗi ngày** của A làm vào sáng hôm sau, tức sau khi dự báo đã được đưa ra. **Mỗi tuần** là thứ Hai, **mỗi tháng** là ngày 1.
5. **Sự cố đêm 15:** tiến trình bị ngắt sau khi mô hình đã dự báo nhưng trước khi kết quả được ghi. Lượt chạy theo lịch của tối hôm sau vẫn diễn ra ở cả ba chính sách. Đo: dự báo cho ngày 16 có được đưa ra trong buổi tối 15 không, các ngày sau có đúng không, và kho dữ liệu có bản ghi dở hay trùng không. Nếu ba chính sách khôi phục như nhau thì ghi đúng như vậy.
6. **Ngày thiếu thời tiết** (ngày nhập tay): lấy thời tiết của ngày gần nhất có số, như ngày thiếu số liệu ở mục 1, và ghi lại. Trước đây một ngày như vậy làm hệ thống dừng.
7. **Lần chạy ở mục 3 đưa cả ba chính sách qua cùng một vòng lặp**, nên A cũng được kiểm tra dữ liệu, lưu phiên bản và có một lần huấn luyện thêm để tính mức tham chiếu. Những việc này không đổi dự báo của A (mô hình cố định, khoảng gốc) và chi phí của lần huấn luyện thêm được báo riêng. Quy trình thật của A, không có kiểm tra tự động, chỉ được đo ở mục 4.
8. **Diễn tập 2018 đối chiếu với bước 3:** pinball của cả bảy mô hình với nhịp đã chọn, và của mô hình khởi đầu khi không huấn luyện lại, phải bằng kết quả bước 3 đến sáu chữ số thập phân. Vòng lặp và bản phát lại dùng chung cách tạo biến, cách tính pinball và cách chỉnh khoảng, nên chỉ hai bên khớp nhau thì chưa đủ.
9. **"Còn tốt hơn trong 90 ngày sau"** để trống nếu năm kết thúc trước khi đủ 90 ngày.
10. **Thêm bảng tiêu chí đạt ở mục 4,** viết sau phép so F.1 và trước khi có kết quả đưa lỗi vào của năm nào trên vòng lặp thật.

**24/12/2026, sau khi thử đưa lỗi vào dữ liệu tự tạo, trước khi chạy vòng lặp trên dữ liệu thật của năm nào.** Phép thử cho thấy tiêu chí "thiếu ngày, trùng ngày, số âm" chỉ đạt 22 trên 36 lần với lịch năm 2019 và 12 trên 36 với năm 2018. Tiêu chí được giữ nguyên, code phải sửa:

11. **Ngày thiếu ở chính sách B và C phải có người xác nhận.** Trước đây hệ thống cho phép tổng cộng một ngày thiếu, vì tệp gốc thiếu ngày 01/03/2019. Con số này không phân biệt được ngày nào thiếu, nên ngày thiếu đầu tiên luôn lọt qua, và mục 1 (điền số của 7 ngày trước) mâu thuẫn với tiêu chí ở mục 4 (phải dừng). Nay bỏ con số đó. Đêm dừng khi còn ngày thiếu chưa ai xác nhận, cho đến khi có người nhập số hoặc ghi "chưa biết". Chỉ ngày đã ghi "chưa biết" mới được điền như ở mục 1. Quy tắc này giống với số 0 và số cao bất thường ở điểm 1.
12. **Ngày 01/03/2019 cũng không được miễn,** vì lúc chạy thật không ai biết trước ngày nào sẽ thiếu. Đêm đó B và C dừng, người ghi "chưa biết" trong cùng buổi tối, dự báo không đổi, và tính là một thao tác thủ công. Người kiểm tra ở chính sách A gặp ngày này cũng tính một thao tác, như điểm 2.
13. **Dòng có ngày sau ngày cần nhận thì đêm dừng.** Tệp gốc không có cột ngày, chỉ có thứ, tháng và năm, nên một dòng bị ghi hai lần được đọc thành ngày cùng thứ của tuần sau. Trước đây dòng này bị bỏ qua mà không báo, và dự báo sai một hoặc hai ngày sau mới bị phát hiện.

**24/12/2026, sau lần đọc soát code đưa lỗi vào và sau kết quả của các phép so bổ sung, trước khi chạy vòng lặp trên dữ liệu thật của năm nào.**

14. **Bỏ bảy cảnh báo chỉ để báo cho người** khỏi cả ba chính sách: sai số cao (hai mức), độ phủ thấp (hai mức), dưới cận dưới, PSI (hai mức). Theo quy tắc I.2 đã khóa, không cảnh báo nào được theo sau bởi pinball cao hơn rõ ràng; PSI 0,25 mở quá ít lần để kết luận. PSI cũng không được tính nữa. Không dự báo nào đổi. Điều phép so đó **không** xét: cảnh báo sai số cao có thể giúp nhận ra một số gõ sai mà kiểm tra dữ liệu bỏ sót. Báo cáo phải nêu.
15. **"Hệ thống báo" ở mục 4** nghĩa là hệ thống dừng vì kiểm tra dữ liệu. Cảnh báo vượt cận trên của C mở việc so mô hình tự động, không gọi người đi kiểm tra số liệu, nên không được tính là đã phát hiện lỗi. Số cảnh báo khác với lần chạy không lỗi vẫn được báo.
16. **Chỉ lỗi của kiểm tra dữ liệu, đúng ngày và đúng loại lỗi đã đưa vào, được tính là phát hiện.** Lỗi khác làm nghiên cứu dừng. "Bị chặn" được ghi riêng, không suy ra từ câu mô tả.
17. **Người kiểm tra ở chính sách A chỉ nhìn tệp đang có,** không biết tệp đúng. Ngày nào có trong danh sách kiểm tra thì họ đối chiếu với nguồn, nên một số sai được phát hiện cả khi ngày đó vốn đã có nhu cầu cao. Mọi lần chạy lại sau khi sửa, ở cả ba chính sách, đều được tính thật và so với lần chạy không lỗi.
18. **Kiểm tra định kỳ của A được đếm riêng:** 52 thứ Hai trong năm 2019 với kiểm tra mỗi tuần (365 lần nếu mỗi ngày, 12 nếu mỗi tháng), cạnh số thao tác do lỗi gây ra. B và C không có kiểm tra định kỳ. Không cộng hai loại vào nhau.
19. **Theo dõi đến khi dự báo thật sự giống lại.** Một lần đưa lỗi được theo dõi cho đến khi mọi thứ hệ thống còn nhớ giống lần chạy không lỗi, hoặc đến hết năm. Trước đây dừng sau 90 ngày, nên bỏ sót những dự báo sai muộn hơn. Trường hợp hết năm mà chưa giống thì ghi "chưa khôi phục đến hết năm".
20. **Mẫu số của tiêu chí được kiểm tra trước khi kết luận:** đủ 12 tháng cho mỗi lỗi, đủ 12 lần ngắt và đủ mọi đêm của năm. Thiếu thì không kết luận. Số âm cũng có ngoại lệ như số 0: ngày thật có nhu cầu bằng 0 thì đổi dấu không tạo ra lỗi. Số lần tạo ra được lỗi phải ghi cạnh kết quả.
21. **Ngày được kiểm tra** là ngày số liệu mới nhất của mỗi đêm, tức 31/12/2018 đến 30/12/2019. Số liệu của 31/12/2019 chỉ đến vào tối hôm đó nên nằm ngoài năm được chạy.
22. **Kho dữ liệu sau khi bị ngắt** được so toàn bộ với bản chụp ngay trước khi ngắt, và sau khi chạy bù thì so với lần chạy không lỗi, không chỉ tìm vài loại bản ghi dở.

**24/12/2026, sau lần đọc soát thứ hai của code đưa lỗi vào, trước khi chạy vòng lặp hoặc đưa lỗi vào dữ liệu thật của năm nào.**

23. **Thời gian khôi phục có hai số, số chính được chọn trước.** Dự báo có thể đúng một ngày rồi lại sai, vì biến trễ 7 ngày và cửa sổ 7, 28, 90 ngày gặp lại số sai. Số chính là số ngày từ dự báo sai hoặc thiếu đầu tiên đến hết dự báo sai hoặc thiếu **cuối cùng**. Số ngày đến dự báo đúng đầu tiên được ghi bên cạnh.
24. **Người chạy lại một đêm** nghĩa là sửa số liệu rồi tính lại dự báo với mô hình và mức chỉnh khoảng đang dùng, ở mọi chính sách. Họ không dựng lại lịch sử. Vì vậy ở B và C, lỗi phát hiện muộn có thể để lại dự báo cũ, làm từ số sai, trong 56 ngày dùng để chỉnh khoảng. Dự báo sau khi sửa khi đó khác lần chạy không lỗi và tiêu chí "dự báo đúng trở lại sau khi sửa" **không đạt**. Kết quả này được giữ nguyên, kèm độ lệch lớn nhất và ngày hết lệch.
25. **So toàn bộ kho ở điểm 22** chỉ bỏ qua: giờ đồng hồ, giá trị của mã ngẫu nhiên, mã băm của tệp cấu hình, nhật ký đọc số liệu, và lượt chạy hoặc lần huấn luyện **bị ngắt**. Số lượt chạy thành công của mỗi đêm vẫn phải bằng nhau, và liên kết đến MLflow, commit, phiên bản dữ liệu phải còn đủ. Lượt bị ngắt được đếm và báo riêng.
26. **Sự cố ngắt giữa chừng chỉ được tính** khi tiến trình thật sự bị ngắt sau khi dự báo và trước khi ghi. "Phát hiện" ở đây chỉ được ghi khi có bằng chứng đọc được: nhật ký có lượt dở, hoặc lịch chạy cho thấy đêm bị thiếu. Không có bằng chứng thì ghi là không phát hiện.
27. **Chi phí gồm ba số riêng,** đo ở lần chạy không lỗi: số lần và thời gian huấn luyện trong năm; huấn luyện trước ngày đầu năm; thời gian chạy các đêm. Công việc máy do lỗi gây ra không nằm trong ba số này, và báo cáo phải nói rõ.
28. **Báo nhầm đếm theo đêm,** thao tác xác nhận đếm theo lần. Một đêm có hai ngày cần xác nhận là một đêm bị dừng và hai thao tác.
29. **Ngày cùng thứ tuần trước cũng thiếu** thì lấy số của ngày gần nhất trước đó, ở cả ba chính sách. Trường hợp này xảy ra khi thử độ nhạy với lỗi ngày 08/03/2019, vì 01/03/2019 thiếu sẵn. Lần chạy chính, lỗi ngày 15, không gặp.
30. **"Bằng đến sáu chữ số" ở điểm 8** nghĩa là lệch không quá nửa đơn vị của chữ số thứ sáu, cộng sai số tính toán 1e-8, vì bảng của bước 3 đã làm tròn.
31. **Ngày 15 là kết quả chính.** Các lần thử với ngày 1, 8 và 22 chỉ để xem độ nhạy, được ghi là phụ trong tệp kết quả và không thay kết quả chính.

**25/12/2026, sau diễn tập năm 2018 (commit `6b83894`) và sau lần rà soát độc lập, trước khi chạy năm 2019.** Các điểm này được viết khi **đã biết** kết quả 2018. Không điểm nào đổi mô hình, nhịp huấn luyện lại hay ngưỡng.

32. **Thời gian khôi phục trung bình không được đứng một mình.** Số này chỉ tính trên những lần đã khôi phục. Trong diễn tập, lỗi gõ 4 thành 40 ngày 15/02/2018 không chính sách nào phát hiện, nên không nằm trong trung bình, dù B và C đã học từ số sai đó và dự báo lệch đến hết năm (319 ngày), còn A chỉ lệch đến tháng 5 (90 ngày). Vì vậy với mỗi chính sách và mỗi loại lỗi, bảng chính phải có đủ:
    - số lần khôi phục trên số lần đưa lỗi, và số lần chưa khôi phục đến hết năm;
    - tổng số dự báo sai và tổng số dự báo thiếu, tính trên **mọi** lần đưa lỗi;
    - **tổng độ lệch**: cộng giá trị tuyệt đối của chênh lệch trung vị so với lần chạy không lỗi, vì ngưỡng "sai" là 1e-8 nên một ngày lệch 0,1 đơn vị và một ngày lệch 300 đơn vị đều được đếm là một;
    - ngày dự báo sai cuối cùng, và số sai có còn trong dữ liệu hoặc mô hình không;
    - thời gian khôi phục trung bình, ghi rõ "trong những lần đã khôi phục".
33. **Cách đọc kết quả vận hành, chọn trước.** Kết luận cho **từng loại lỗi**, giữa B hoặc C và A (kiểm tra mỗi tuần). Chỉ viết "ít thiệt hại hơn" khi số lần khôi phục không ít hơn, số dự báo sai cộng thiếu không nhiều hơn, tổng độ lệch không lớn hơn, và ít nhất một trong ba tốt hơn hẳn. Ngược lại hoàn toàn thì viết "nhiều thiệt hại hơn". Bằng nhau cả ba thì viết "như nhau". Còn lại thì viết "mỗi chỉ số một hướng" và nêu cả ba số. Tổng của mọi loại lỗi chỉ được báo, không dùng để kết luận, vì tỷ lệ giữa các loại lỗi do nhóm đặt.
34. **"Còn tốt hơn trong 90 ngày sau khi thay"** tính trên khoảng người dùng thấy, như kết quả chính ở mục 3; pinball trước khi chỉnh khoảng được ghi bên cạnh. Hai cách có thể cho kết luận ngược nhau. Ngày thay là ngày thứ nhất, ngày không có số liệu không được đếm, chưa đủ 90 ngày thì để trống. Cả hai mô hình tiếp tục huấn luyện lại theo cùng lịch và chỉnh khoảng bằng sai số của chính mình, kể cả khi sau đó C thay mô hình lần nữa.
35. **Khi nào được chạy lại năm 2019.** Điểm 4 của mục 2 và câu cuối của mục 4 được hiểu như sau. Chỉ chạy lại khi chỉ ra được code làm khác giao thức, hoặc khi hạ tầng hỏng (máy tắt, hết bộ nhớ hoặc đĩa, tiến trình bị dừng từ bên ngoài). Tiêu chí bị trượt vì chính sách hoạt động đúng như mô tả, ví dụ trường hợp sửa muộn ở điểm 24, là **kết quả**: giữ nguyên, báo cáo, không chạy lại. Mọi lần chạy lại phải giữ kết quả cũ và ghi lý do. Tiêu chí "dự báo đúng trở lại sau khi sửa" báo riêng lần sửa trước khi đưa ra dự báo và lần sửa muộn.
36. **Lịch của năm được ghi trước và được kiểm tra độc lập với tệp dữ liệu.** 2019: 365 dự báo, thiếu đúng một ngày 01/03/2019, 364 ngày được chấm, 1.460 dòng thật trong tệp. 2018: 365 dự báo, không thiếu ngày nào, 365 ngày được chấm. `source_rows` (1.461 và 1.096) là số ngày theo lịch, dùng làm giới hạn trên khi đọc tệp. Khác các số này thì nghiên cứu dừng. Hệ thống hằng đêm không được biết trước ngày nào thiếu (điểm 12).
37. **Kết luận chung chỉ được đưa ra khi đủ bằng chứng.** Thiếu một phần thì không tiêu chí nào của phần đó được ghi là đạt và cả bảng ghi "chưa đủ". Việc kiểm tra ngày của dữ liệu học gồm cả mô hình trong shadow và các lần huấn luyện dùng để so bảy mô hình, không chỉ mô hình đang dùng.
38. **Chi phí** gồm: huấn luyện trong năm; lần huấn luyện đầu tiên; lần huấn luyện thêm của bước khởi động (điểm 7), ghi thành dòng riêng; và thời gian trọn mỗi buổi tối, từ lúc bắt đầu nhận số liệu đến khi xong, gồm cả lượt bị dừng và lượt chạy lại. Thời gian buổi tối đã gồm huấn luyện nên không cộng hai số. Quy trình thật của A được đo riêng bằng thời gian chạy của tập lệnh ở mục 4. Đây là thời gian máy tính, không phải chi phí vận hành của bệnh viện.
39. **Ngày thật bị dừng** cần một thao tác xác nhận cho mỗi ngày và một lần chạy lại cho mỗi đêm. Hai số được báo riêng. Trước đây lần chạy lại không được đếm.
40. **Mô hình bằng điểm nhau** (chênh lệch không vượt sai số làm tròn) thì lấy mô hình đứng trước theo thứ tự ghi trong `2_selected_models.yaml`, ở cả vòng lặp lẫn bản phát lại. **Lần huấn luyện lại cho dự báo không hợp lệ:** hệ thống thật giữ mô hình cũ, nhưng trong nghiên cứu này thì dừng, ghi lại và công bố, vì bản phát lại không mô phỏng trường hợp đó. Chưa gặp lần nào trên 2018.
41. **Lỗi ngày 1, 8 và 22** được chạy đủ cả ba sau lần chạy chính, với đủ năm lỗi và sự cố ngắt, cùng commit, cùng cài đặt. Báo từng ngày riêng, kèm số lần đưa lỗi được và lý do không đưa được (01/03/2019 không có dòng nào để làm sai). Không gộp với ngày 15. Nếu kết quả ngược với ngày 15 thì ngày 15 vẫn là kết quả chính và sự khác nhau phải được nêu.
42. **Một nghiên cứu, một thư mục.** Lần bắt đầu của năm 2019 được ghi vào một sổ nằm ngoài thư mục kết quả, kèm commit, mã dữ liệu và phiên bản thư viện. Bắt đầu lại ở thư mục khác bị từ chối, trừ khi ghi lý do theo điểm 35. Tệp dự báo đã lưu được kiểm tra lại trước khi dùng tiếp. Tiến độ và mã băm của các bảng kết quả cũng được ghi vào sổ; thư mục mất một phần kết quả thì không được chạy tiếp như bình thường.
43. **Hai chỗ code chưa đúng với mô tả, đã tìm thấy khi rà soát:** dự báo làm lại của A được ghi thành dòng thứ hai cho cùng một ngày; và lần kiểm tra buổi sáng của ngày cuối năm bị bỏ qua dù đã được đếm. Cả hai phải sửa và diễn tập lại trước khi khóa.

**25/12/2026, sau lần diễn tập cuối của năm 2018 (commit `71fea0e`) và hai lần rà soát độc lập về cách tiếp cận và kiến trúc, trước khi chạy năm 2019.** Viết khi đã biết kết quả 2018 của A, B và C, nhưng **chưa tính** các con số của điểm 44 đến 46. Không điểm nào đổi mô hình, nhịp huấn luyện lại, ngưỡng hay dự báo. Kết quả chính ở mục 3 và 4 vẫn giữ nguyên định nghĩa.

44. **Hai kịch bản phụ về lúc con người có mặt.** Giả định ở mục 4 có lợi cho B và C: người vận hành xử lý ngay trong buổi tối, trong khi người của A chỉ kiểm tra sau khi dự báo đã đưa ra, và hệ thống chưa gửi thông báo cho ai. Vì vậy báo thêm, cho cả năm lỗi dữ liệu và sự cố ngắt:
    - **A, kiểm tra mỗi tối trước khi đưa dự báo.** Cùng danh sách, cùng cách sửa, áp dụng cho tệp vừa nhận trong tối đó. Lỗi được thấy thì sửa trước khi tính dự báo. Mỗi ngày một lần kiểm tra, tính vào thao tác thủ công như các lịch khác. Danh sách không thấy số 4 gõ thành 40 thì kịch bản này cũng không thấy. Sự cố ngắt xảy ra sau lúc kiểm tra, nên được thấy ở tối hôm sau.
    - **B và C, không ai xử lý ngay trong tối.** Hệ thống vẫn dừng và không đưa ra dự báo. Tính hai trường hợp: có người xử lý vào **sáng hôm sau**, và vào **sáng thứ Hai kế tiếp**, tức đúng lịch kiểm tra chính của A. Mỗi ngày mà dự báo chưa có khi buổi tối hôm trước kết thúc được đếm là **một dự báo thiếu**, kể cả khi được tính bù sau đó. Sau khi sửa, hệ thống chạy bù. Lỗi hệ thống không nhận ra thì không khác lần chạy chính.
    - Các dòng này ghi là phụ, không vào `verdicts.csv` và không thay kết luận ở điểm 33. Dự báo thiếu và dự báo sai được nêu riêng: thiếu thì người dùng biết là không có số, sai thì không biết. Nhóm không gán bên nào nặng hơn.
45. **A có chỉnh khoảng.** B khác A ở nhiều điểm cùng lúc. Để biết độ phủ tốt hơn có cần huấn luyện lại hay không, lấy dự báo gốc của A và áp dụng đúng bước chỉnh khoảng của B: cùng số ngày, cùng cách khởi động, chỉ dùng sai số đã biết đến hôm trước. Không huấn luyện thêm mô hình nào. Báo pinball, MAE, độ phủ, độ rộng, số ngày vượt cận trên, và hai phép so có khoảng tin cậy như ở mục 3: với A và với B. Kiểm tra trước khi dùng: cùng hàm đó áp vào dự báo gốc của B phải cho đúng khoảng B đã đưa ra, lệch không quá 1e-8. Đây là phân tích giải thích, không phải chính sách thứ tư. Nhắc lại rằng chênh lệch giữa A và B **trước** khi chỉnh khoảng cho biết phần của riêng việc huấn luyện lại.
46. **Khi nào mới khuyên dùng cách phức tạp hơn.** Viết trước để kết quả xấu cũng dẫn đến một kết luận. "Tốt hơn" và "kém hơn" là tốt hơn hoặc kém hơn **rõ ràng** theo mục 3. Về **dự báo**, áp dụng dòng đầu tiên đúng:

    | Kết quả | Khuyến nghị |
    |---|---|
    | C tốt hơn A, và C tốt hơn B | C |
    | B tốt hơn A | B, vì phần thêm của C chưa cho thấy giá trị |
    | C tốt hơn A | C tốt hơn A nhưng chưa rõ nhờ phần nào; không khuyên riêng B hay C, cần thêm dữ liệu |
    | Còn lại | Giữ dự báo của A. Không có lý do về độ chính xác để dùng B hay C |

    Về **vận hành**, chỉ khuyên dùng những phần kiểm soát có kết luận "ít thiệt hại hơn" ở điểm 33, nêu tên từng loại lỗi, và nói rõ kết luận đó còn đúng hay không trong hai kịch bản ở điểm 44. Những phần này dùng được mà không cần huấn luyện lại hay thay mô hình. Nếu B hoặc C **kém hơn** A thì viết thẳng như vậy. Độ phủ gần 80% hơn mà khoảng rộng hơn được báo là một sự đánh đổi, không phải thắng về độ chính xác. Không có điểm tổng hợp có trọng số. Không kết luận về chi phí hay lợi ích của bệnh viện.
47. **Hồ sơ của mọi mô hình trong MLflow.** Trước đây chỉ mô hình đầu tiên của mỗi chính sách lưu tệp số liệu học, cấu hình và môi trường; các mô hình huấn luyện lại hoặc chạy shadow chỉ có liên kết đến phiên bản dữ liệu, và phần `policy` bị bỏ khỏi tệp cấu hình. Từ nay mọi mô hình được đăng ký đều lưu đủ. Việc này chỉ thêm tệp. Dự báo, sự kiện và điểm số của năm 2018 phải trùng với lần diễn tập `71fea0e`, trừ thời gian chạy.
48. **Phạm vi của phép thử.** Nghiên cứu gọi đúng các hàm chạy đêm của hệ thống, nhưng không đi qua Prefect, máy chủ MLflow riêng, API, trang nhập liệu, Grafana hay Docker. Báo cáo không được viết rằng cả hệ thống đã cài đặt được thử qua 365 đêm.

**25/12/2026, sau khi đọc các bài báo và kiểm tra cách nhóm dùng chúng, trước khi chạy năm 2019.** Người dùng đã duyệt điểm 49 đến 53. Các con số 2018 nêu dưới đây **đã biết** lúc viết. Không điểm nào đổi mô hình, nhịp huấn luyện lại, ngưỡng hay dự báo của A, B, C. Kết quả của điểm 49 đến 52 là kết quả phụ, không thay kết quả chính ở mục 3 và 4.

49. **Chỉ số cho hai loại người dùng.** Tính cho cả A, B, C, trên khoảng người dùng thấy và cùng các ngày. Mỗi phép so có khoảng tin cậy như ở mục 3.
    - **Người dùng ở bệnh viện** thấy hai kết quả đặt cạnh nhau, không gộp thành một điểm:
        1. *Sai số thường ngày:* MAE của số dự báo giữa so với **trung bình 7 ngày thuần túy**, tức trung bình cộng của 7 ngày liền trước, không cộng thêm sai số quá khứ. Với các ngày 02–08/03/2019, giá trị được điền của ngày 01/03 được tính vào trung bình này, như ở mốc của mục 1 và ở lịch sử của ARIMA (điểm 50). Báo chênh lệch theo túi và theo phần trăm.
        2. *Cận trên bao được những ngày nhu cầu cao đến đâu:* pinball ở mức 0,9 so với cận trên của mốc trung bình 7 ngày ở mục 1, kèm số ngày vượt cận trên, mức vượt trung bình và lớn nhất, và độ rộng khoảng. Pinball 0,9 phạt mỗi túi cận trên bị thấp nặng gấp chín lần mỗi túi cận trên bị cao. Đây là hệ quả của mức 0,9, không phải chi phí của bệnh viện. Không gọi kết quả này là "chống thiếu máu", vì không có dữ liệu tồn kho.
        3. *Câu kết luận* lấy theo kết quả 1: tốt hơn rõ ràng thì "dùng được làm điểm bắt đầu"; kém hơn rõ ràng thì "nên dùng trung bình 7 ngày"; còn lại thì "chưa đủ bằng chứng". Kết quả 2 luôn đứng cạnh. Cách viết này chưa được thử với nhân viên bệnh viện.
    - **Kỹ sư ML** thấy pinball trung bình của ba phân vị như ở mục 3, và phần kiểm tra khoảng: tỷ lệ ngày nằm trong, trên và dưới khoảng, mỗi tỷ lệ kèm khoảng tin cậy; độ rộng; mức vượt. Cách chỉnh khoảng chỉ nhắm tới **tổng** 80% nằm trong, không nhắm tới 10% mỗi phía, nên tỷ lệ mỗi phía là quan sát. Báo cho cả khoảng trước và sau khi chỉnh.
    - **Các ngày vượt có dồn vào nhau không** (Christoffersen 1998, tr. 845–846, mục 3.2): tính LR về tính độc lập, riêng cho phía trên và phía dưới, kèm tỷ lệ vượt sau một ngày vượt và sau một ngày không vượt. Trị số p lấy bằng cách xáo trộn thứ tự các ngày 10.000 lần, hạt giống 42. Công thức là p = (1 + số lần xáo trộn cho LR lớn hơn hoặc bằng LR thật) / (1 + 10.000), nên p không bao giờ bằng 0. Đây là cách của nhóm, vì số cặp quá ít để dùng phân phối giới hạn. Chỉ đếm cặp hai ngày liền nhau đều được chấm; 28/02 và 02/03/2019 không phải một cặp. Đúng bằng cận thì tính là nằm trong.
    - Phần kiểm tra khoảng chỉ để chẩn đoán: không có mức đạt, không đổi kết luận ở mục 3, không làm hệ thống thay mô hình.
50. **Thêm ARIMA làm mốc thứ hai.** Trung bình 7 ngày là mốc dễ; ARIMA là mốc của Motamedi và cộng sự 2024. Dùng `AutoARIMA` đã có trong `bloodcast.models` với mùa vụ 7 ngày, dự báo trước một ngày, chọn dạng và ước lượng lại theo cùng nhịp $N$ của B; giữa hai lần thì giữ nguyên hệ số và chỉ cập nhật số liệu đến hôm trước. Ba phân vị lấy từ phân vị 0,1, 0,5 và 0,9 của chính sai số một bước trên tập học, bỏ 28 ngày đầu và bỏ ngày được điền. Không chỉnh khoảng mỗi đêm. So với A, B và C bằng pinball và MAE; với B và C báo cả trước và sau khi chỉnh khoảng. Năm 2018, khi thử thêm sau, ARIMA được 3,959 và mô hình của nhóm 3,905, chênh 1,4%, chưa phân biệt được. **Cách kết luận, chọn trước:** chỉ viết rằng mô hình học máy tốt hơn phương pháp cổ điển khi tốt hơn ARIMA **rõ ràng**. Tốt hơn trung bình 7 ngày mà chưa phân biệt được với ARIMA thì viết đúng như vậy. ARIMA không tham gia chọn mô hình và không thay cho mô hình nào.
51. **Ghi điểm của bản cũ và bản mới ở mỗi lần huấn luyện lại, không chặn.** B và C dùng bản mới ngay khi dự báo hợp lệ; không có phép so chất lượng nào trước đó, và báo cáo phải nói vậy. Không chấm bản mới trên những ngày nó đã học. Thay vào đó, sau mỗi lần huấn luyện lại theo lịch, bản cũ được giữ nguyên và cùng dự báo với bản mới trên những ngày sau đó, cho đến lần huấn luyện lại kế tiếp hoặc hết năm. Báo pinball trước khi chỉnh khoảng của hai bản, chênh lệch và khoảng tin cậy cho từng đoạn; đoạn ngắn hơn 28 ngày chỉ báo số, không có khoảng tin cậy. Phần này tính sau, không đưa vào vòng lặp và không ảnh hưởng dự báo nào.
52. **Ngày 01/03/2019 trong kịch bản trả lời muộn của điểm 44.** Kết quả chính giữ nguyên điểm 12: có người xác nhận ngay trong tối. Trong kịch bản phụ, ngày này là một lần dừng như mọi lần dừng khác và có dòng riêng "ngày thật bị thiếu", không cộng vào các lỗi được đưa vào. Đêm 01/03 (thứ Sáu) không có dự báo cho ngày 02/03. Trả lời sáng hôm sau thì thiếu một dự báo (02/03); trả lời sáng thứ Hai 04/03 thì thiếu ba (02, 03 và 04/03). Trong các trường hợp đưa lỗi khác, ngày 01/03 vẫn xử lý như kết quả chính. Năm 2018 không có ngày này nên dòng đó bằng 0.
53. **Đơn vị hiển thị là "túi"** cho cả dữ liệu công khai lẫn dữ liệu bệnh viện, để người dùng dễ hiểu. Bài báo và tệp gốc chỉ ghi "unit" và không định nghĩa, nên báo cáo phải nói một lần rằng "túi" là cách nhóm đọc chữ này. Không con số nào được quy đổi.
54. **Sửa cách tính và cách viết, tìm thấy trong cùng lần kiểm tra.**
    - *"Độ phủ gần 80% hơn"* (`nearer` trong `tools/run_basis_study.py`) lấy khoảng tin cậy của một trị tuyệt đối, sai khi một lựa chọn nằm sát mức 80%. Thay bằng chênh lệch **có dấu** giữa hai độ lệch so với mức danh nghĩa. Dấu của mỗi độ lệch lấy theo số quan sát được; nếu khoảng tin cậy của chính độ lệch đó chứa 0 thì xét cả hai dấu, và chỉ kết luận rõ ràng khi mọi trường hợp cùng kết luận. Tính lại ba phép so dùng hàm này (số ngày chỉnh khoảng, $\gamma$, mức khoảng dự báo). Nếu giá trị được chọn đổi thì dừng và ghi lại, không tự đổi cài đặt.
    - Khi hai chính sách giống nhau ở mọi ngày thì ghi **"không có khác biệt nào xảy ra"** thay cho "chưa phân biệt được". C và B năm 2018 là trường hợp này, nên năm 2018 không nói gì về giá trị của C.
    - "Khoảng tin cậy 95%" là mức danh nghĩa. Trong mô phỏng với 365 ngày và khối 14 ngày, tỷ lệ thật khoảng 92–94%. Giữ khối 14 ngày vì đã chọn trước, không vì nó thận trọng hơn.
    - Cảnh báo đếm số ngày **vượt cận trên**, không phải số ngày nằm ngoài khoảng.
    - Bảng ở điểm 46 là quy tắc về **bằng chứng**. Nó không cân lợi ích với chi phí; chi phí được báo bên cạnh.
    - Mốc trung bình 7 ngày ở mục 1 có cộng trung vị sai số quá khứ. Bảng phải gọi tên khác với trung bình 7 ngày thuần túy ở điểm 49.

**25/12/2026, theo góp ý của giảng viên và quyết định của người làm khóa luận, trước khi chạy năm 2019.**

55. **Câu kết luận của điểm 49 chỉ nêu kết quả, không khuyên dùng một con số khác.** Tốt hơn rõ ràng thì "có thể tham khảo"; kém hơn rõ ràng thì "kém hơn trung bình 7 ngày"; còn lại vẫn là "chưa đủ bằng chứng". Các câu cũ trong điểm 49 bị thay. Lý do: phép so trên 2017 và 2018 cho thấy chuyển sang trung bình 7 ngày sau một tuần, một tháng hay ba tháng kém thì sai nhiều hơn ([giao thức độ tin cậy](giao-thuc-do-tin-cay.md), phần I). Cách tính không đổi.
56. **Lần chạy 2019 có thêm hai bậc ở giữa, S1 và S2, và lưu thêm ba thứ.** Bảng cho kỹ sư ([giao thức độ tin cậy](giao-thuc-do-tin-cay.md), phần II) cần chúng, và sau khi chạy xong thì không lấy lại được.
    - **S1** là A thêm kiểm tra dữ liệu mỗi tối. **S2** là S1 thêm chỉnh khoảng dự báo. B là S2 thêm huấn luyện lại. Cả hai đi qua cùng vòng lặp hằng đêm và cùng các lỗi như B và C.
    - **Phần chính vẫn là A, B và C,** với ba phép so và quy tắc khuyến nghị ở điểm 46. S1 và S2 chỉ giải thích phần nào tạo ra khác biệt; kết quả của chúng không đổi khuyến nghị về dự báo ở điểm 46. Dự báo và điểm số của A, B, C không đổi.
    - **Số phép so tăng:** thêm S1 với A, S2 với S1 và B với S2, tức từ ba lên sáu; bảng lỗi cũng có thêm hai chính sách so với A. So nhiều hơn thì dễ gặp một khác biệt "rõ ràng" do ngẫu nhiên hơn, và nhóm không hiệu chỉnh cho việc này. Vì vậy các phép so thêm chỉ dùng để giải thích, và báo cáo phải nêu đủ cả sáu.
    - **Làm lại hai đêm thay vì một:** đêm sau ngày có lỗi đầu tiên, trước lần huấn luyện lại đầu tiên trong năm, và đêm cuối năm, sau mọi lần huấn luyện lại. Tiêu chí "Tái lập được" chỉ đạt khi cả hai đêm cho cùng con số.
    - **Đếm cả lần chạy lại sau khi xác nhận.** Khi lỗi làm một ngày thật trông bất thường, hệ thống dừng, người trực xác nhận rồi chạy lại. Trước đây chỉ lần xác nhận được đếm. Nay lần chạy lại có cột riêng và nằm trong số thao tác do lỗi gây ra. Trên 2018 không có lần xác nhận nào như vậy, nên các số cũ không đổi.
    - **Ghi máy đã đo thời gian:** tên bộ xử lý, số nhân và kiến trúc, cạnh phiên bản thư viện; không ghi tên máy hay tên người dùng. Chạy tiếp trên máy khác không bị từ chối, nhưng bảng thời gian nói rõ nếu hai nghiên cứu được đo trên hai máy khác nhau.
57. **MLflow ghi lại rõ hơn; dự báo và quy tắc không đổi.** Chỉ những gì được *ghi* vào MLflow thay đổi. Không mô hình, ngưỡng, dự báo, quyết định, phép so hay con số nào trong các bảng đổi theo.
    - Mỗi lần huấn luyện, mỗi lần kiểm tra, mỗi đêm và mỗi quyết định ghi tên phiên bản dữ liệu và những ngày đã dùng. Mỗi bản mô hình ghi vì sao được huấn luyện, học từ những ngày nào, thay bản nào, đang ở đâu và kết quả đến nay.
    - Khi cảnh báo mở một lần so mô hình, mỗi mô hình được so có một lượt riêng và có biểu đồ. Phần mô tả nói rõ rằng ít ngày và kết quả sát nhau không chứng minh mô hình nào thắng.
    - Kết quả của bản đang dùng được ghi theo từng ngày, nên vẽ được theo thời gian.
    - Chỉ áp dụng cho dữ liệu công khai. Với dữ liệu bệnh viện, không thứ nào ở trên được ghi.
    - Phần này được ghi sau khi đêm đã lưu xong. MLflow hỏng thì đêm vẫn chạy như trước và phần còn thiếu được ghi vào đêm sau.
    - **Đã kiểm tra** bằng cách chạy A, S1, S2, B và C qua vòng lặp thật từ 28/09 đến 31/12/2018, trước và sau khi sửa, rồi so từng dòng đã lưu và từng bảng kết quả. Chỉ thời gian chạy khác nhau. Năm 2019 không được chạy.
58. **Ba ngày lỗi phụ (1, 8 và 22) chỉ chạy A, B và C.** Ngày chính 15 vẫn chạy đủ năm chính sách, và thay đổi 41 giữ nguyên ở mọi điểm khác.
    - **Lý do:** ba ngày phụ chỉ kiểm tra một điều: kết luận về B và C so với A có phụ thuộc vào ngày trong tháng hay không. S1 và S2 dùng để giải thích phần nào tạo ra khác biệt, và phần giải thích đó chỉ lấy từ ngày 15 (thay đổi 56). Bỏ hai chính sách này ở ngày phụ thì không mất kết luận nào, chỉ bớt thời gian chạy. Điều chưa biết: S1 và S2 có phụ thuộc vào ngày trong tháng hay không; báo cáo không được nói gì về điều đó.
    - **Chạy cùng lúc:** các chính sách của một ngày có thể chạy song song, và ba ngày phụ có thể chạy song song với nhau sau khi ngày 15 đã xong. Cách chạy chỉ đổi thời gian chờ, không đổi kết quả: mỗi chính sách và mỗi ngày có tệp riêng, còn sổ ghi chung chỉ cho một nơi ghi tại một thời điểm.
    - **Thời gian máy của A** được đo trước khi các chính sách khác của cùng nghiên cứu bắt đầu. Báo cáo chỉ dùng số đo của ngày 15; số đo của ngày phụ có thể bị các ngày khác đang chạy làm chậm, nên không dùng.

**Sau một lượt rà soát độc lập bảng cho kỹ sư, trước khi có kết quả lỗi nào của năm chính sách và trước khi chạy năm 2019.**

59. **(25/12/2026) Bảng cho kỹ sư dùng quy tắc chặt hơn khi so các số đếm** ([giao thức độ tin cậy](giao-thuc-do-tin-cay.md), phần II). Người rà soát có dùng các lần thử của 2018, nên điểm này được sửa sau khi đã thấy số 2018.
    - **Dữ liệu sai và sự cố (hàng 3, 4a, 4b, 5):** số lần khôi phục, số dự báo sai, số dự báo thiếu và tổng độ lệch được so riêng. "Tốt hơn" chỉ khi không số nào kém đi và ít nhất một số tốt lên; có tốt có kém là "mỗi chỉ số một hướng". Điểm 33 cộng dự báo sai với dự báo thiếu, nên một chính sách không đưa ra dự báo nào có thể được ghi là ít thiệt hại hơn. **Quy tắc mới làm bảng ít có lợi cho MLOps hơn.** Điểm 33, `verdicts.csv`, `controls.csv` và khuyến nghị ở điểm 46 giữ nguyên; bảng áp dụng thêm quy tắc này lên các số đã lưu.
    - **Công của người (hàng 8):** cùng cách so, trên cùng số lỗi ở từng loại. Sửa đổi này có thể lợi hoặc hại cho MLOps như nhau; kết luận 2018 không đổi. Loại lỗi không đưa vào được lần nào thì chưa đủ bằng chứng.
    - **Dự báo trùng nhau (hàng 2 và 7)**, nghĩa là trùng ở mọi ngày được chấm, được xét trước tiên, kể cả khi C đã đổi mô hình: không khác, chênh lệch 0, không có khoảng tin cậy.
    - **Thiếu số thì chưa đủ bằng chứng.** Thời gian máy có một ngoại lệ: số giây đo được là mức thấp nhất, nên nếu riêng nó đã nhiều hơn toàn bộ của A thì vẫn ghi "tốn hơn".
    - **Hàng 6 và 7** luôn nêu cặp được so: B so với S2, và C so với B.
60. **(25/12/2026) Cổng chặn G2 được bật cho B và C, ở cả 2018 và 2019, trong vòng lặp hằng đêm lẫn bản phát lại.** Điểm này thay phần "không chặn" của điểm 51; điểm của bản cũ và bản mới vẫn được báo như cũ. Đây là kết quả phần II của [giao thức phương pháp](giao-thuc-phuong-phap.md).
    - **Cách làm:** mỗi lần huấn luyện lại theo lịch, bản mới và bản được chấp nhận gần nhất cùng dự báo 28 ngày vừa qua, trước khi chỉnh khoảng. Nếu ba phân vị của hai bản khác nhau trung bình quá 2,5958 túi (phần lệch do làm tròn không tính) thì giữ bản cũ đến lần huấn luyện lại sau. Bản bị chặn không bao giờ được dùng lại. Hệ thống ghi lại và báo cho người; người không phải làm gì, nên không tính là thao tác thủ công. Số lần chặn có trong các bảng.
    - **Phạm vi:** mọi lần huấn luyện lại theo lịch, kể cả mô hình đang chạy song song và bảy mô hình được so khi có cảnh báo. Với phép so này, mỗi mô hình đi qua cổng lần lượt từ ngày đầu vận hành, như thể nó đã được dùng cả năm. Các bản của giai đoạn khởi động không qua cổng, vì mức cho phép lấy từ 2017. Dự báo không hợp lệ vẫn dừng nghiên cứu (điểm 40).
    - **Vì sao:** 2,5958 là phân vị 95 của phép đo này trên các lần huấn luyện bình thường của 2017 (7 mô hình, 43 mốc). Trên 2018, cổng chặn 2 trên 301 lần bình thường, 2.765 trên 3.311 bản bị làm hỏng, và 484 trên 602 bản học số liệu hỏng.
    - **Ảnh hưởng đến 2018:** với lịch thật 90 ngày, cổng không chặn lần nào trong 28 lần của bảy mô hình (lớn nhất 2,519, XGBoost ngày 27/12; hồi quy phân vị từ 0,32 đến 0,69). Vì vậy không dự báo, quyết định hay điểm nào của 2018 đổi. So mô hình khi có cảnh báo cần huấn luyện thêm để đi qua cổng; số lần và số giây này ghi ở cột riêng (`gate_fits`, `gate_fit_seconds`).
    - **Giới hạn:** tỷ lệ chặn nhầm 5% là mức nhóm chấp nhận, không phải do dữ liệu tìm ra. Cổng chỉ được thử với lỗi nhân tạo. Nó không thấy lỗi chỉ có lúc phục vụ, và nó cũng có thể giữ lại một bản mới đúng khi nhu cầu thật sự đổi nhanh. Nó cũng có thể chọn nhầm: trong một phép thử nhỏ trên số liệu tạo ra, bản học phải số sai được nhận, còn bản đúng của lần chạy không có lỗi lại bị chặn (`tests/test_refit_gate.py`).
    - **Chín lỗi của công cụ đã được sửa cùng ngày**, sau hai lần rà soát. Chỉ hai lỗi có thể đổi một kết luận: "rõ ràng" nay đòi chênh lệch quan sát được nằm cùng phía với khoảng tin cậy, và loại lỗi chưa đưa vào được lần nào thì không có kết luận. Cả hai không đổi kết quả nào của 2018.
61. **(25/12/2026) Kết quả vòng rà soát phương pháp, chạy một lần từ commit `ef8ede4`, trước khi khóa giao thức này.** Kết quả ở `reports/thesis_study/method_review/`.
    - **Phần I:** mô hình khởi đầu, nhịp 90 ngày và mức cảnh báo 7 được giữ. Không mức nào khác tốt hơn rõ ràng trên 2017. Thứ hạng bảy mô hình không ổn định: hồi quy phân vị đứng cuối trên 2017 và đứng đầu trên 2018.
    - **Phần II:** chọn cổng G2 (điểm 60).
    - **Phần III.a:** với mô hình đang dùng, cảnh báo không mở sau đợt tăng nào trong sáu đợt đủ 56 ngày. Không đủ để kết luận.
    - **Phần IV:** chỉ phần kiểm tra dữ liệu mỗi đêm (S1) đạt. Chỉnh khoảng làm pinball kém rõ ràng khi gộp hai năm (−0,019 [−0,035; −0,003]). Huấn luyện lại và cảnh báo chưa đủ bằng chứng. **Cấu hình khuyên dùng là S1.** Lợi ích của S1 không còn khi người của A cũng kiểm tra mỗi tối.
    - **Đối với 2019:** cấu hình khuyên dùng không được chọn lại theo kết quả 2019. A, B, C, S1 và S2 giữ nguyên định nghĩa, và sáu phép so vẫn chạy đủ. Nếu 2019 cho kết quả ngược thì báo đúng như vậy.
62. **(26/12/2026) Khóa giao thức. Lần rà soát cuối và diễn tập 2018.**
    - **Rà soát:** người rà soát thứ nhất (GPT-6.3 Astra) hết hạn mức sử dụng khi mới làm được một phần. Người thứ hai (Gemini 4 Neon) nhận đủ câu hỏi và làm xong. Không ai tìm thấy lỗi có thể đổi một dự báo, điểm hay quyết định của 2019 trong một lần chạy không bị ngắt.
    - **Một chỗ hở về thời gian máy, không sửa trong mã:** nếu tiến trình bị tắt đột ngột đúng lúc một đêm vừa dừng để hỏi người, lần chạy dở đó mất khỏi số giây và số lần đo. Dự báo không bị ảnh hưởng. Nhóm giữ nguyên mã đã diễn tập và đặt quy tắc: nếu sổ ghi các lần chạy cho thấy nghiên cứu chính sách của 2019 có hơn một lần bắt đầu, mọi số giây của các chính sách được báo là "ít nhất", và hàng 9 không có kết luận nào khác "tốn hơn".
    - **Diễn tập 2018** ở commit `0ae8f9f`. Sau commit đó, `src`, `configs` và công cụ chạy nghiên cứu không đổi. Phần chính sách được chạy trên hai máy: cả 2.190 điểm từng ngày trùng với lần chạy trước khi có cổng G2 (lệch lớn nhất dưới 1e-13). Phần lỗi, ngày 15 và ba ngày phụ, đã chạy xong trên máy sẽ chạy 2019, và mọi tiêu chí có xét đạt hay không đều đạt.
    - **Áp dụng cho 2019:** phần I và II của [giao thức độ tin cậy](giao-thuc-do-tin-cay.md) là một phần của giao thức này, theo đúng bản trong commit mang tag `prod2019-protocol-v2`.
