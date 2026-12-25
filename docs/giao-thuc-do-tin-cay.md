# Giao thức: hai câu hỏi của giảng viên

**BẢN NHÁP, 25/12/2026. Chưa chạy phép thử nào.** Giảng viên nhận xét hướng làm đúng nhưng còn thiếu hai thứ: người dùng chưa có cách đánh giá dự báo đáng tin đến đâu (quan trọng), và kỹ sư chưa có cách đánh giá MLOps có thật sự tốt hơn ở khía cạnh nào không. Người làm khóa luận đã đồng ý coi hai phần này là kết quả chính. Quy tắc dưới đây được khóa sau khi người làm khóa luận xem và đồng ý.

Pinball, bootstrap theo cặp (khối 14 ngày, kèm 7 và 28; 10.000 lần; hạt giống 42) và nghĩa của "rõ ràng" giữ như [giao thức 2019](giao-thuc-2019-v2.md) và [giao thức rà soát phương pháp](giao-thuc-phuong-phap.md). Chỉ dùng nhu cầu đã thật sự xảy ra.

## I. Người dùng: dự báo cho ngày mai đáng tin đến đâu?

### Trang dự báo hiển thị gì

1. **Dự báo nhu cầu,** và **"Có thể thấp đến – cao đến"**, viết "56 – 98 túi" kèm ngày được dự báo. Trang không dùng chữ "khoảng dự báo", "chứa số thực" hay "cận trên". Ba con số này làm tròn đến túi nguyên khi hiển thị; mọi phép tính vẫn dùng số chưa làm tròn. Trang không ghi mục tiêu "8 trên 10 ngày", theo ý người làm khóa luận: dải 28 ngày cho thấy điều thật sự đã xảy ra. Mục tiêu 80% vẫn được nêu trong báo cáo và phần của kỹ sư.
2. **Sai số trung bình,** là một trong ba con số chính, đứng cạnh dự báo và khoảng dự báo. Đây là MAE nguyên gốc, tính bằng túi: trung bình của |dự báo − thực tế| trên 28 ngày gần nhất đã có số thực. Không đổi thành phần trăm, điểm hay nhãn. Không đặt sai số của trung bình 7 ngày ở đây: người đọc sẽ hiểu nhầm đó là nhu cầu trung bình.
3. **"Lịch sử nhu cầu gần nhất",** ba con số để người dùng tự đối chiếu với dự báo: trung bình 7 ngày qua, trung bình 7 ngày trước đó, và nhu cầu đúng 7 ngày trước (cùng thứ của tuần trước). Đây là số đã xảy ra, không phải dự báo. Ngày chưa có số thật thì ghi "chưa có", không điền thay.
4. **"28 ngày qua, nhu cầu thật có nằm trong mức đã báo không?"** Một dải 28 ô, mỗi ô một ngày: trong mức, cao hơn (đỏ), thấp hơn. Dưới dải là số ngày của từng loại và lần cao hơn nhiều nhất, mỗi loại có một chấm cùng màu với ô. Hai đầu dải ghi ngày đầu và ngày cuối. 28 ngày là cửa sổ giám sát đang dùng.
5. **Một câu kết luận,** và lý do của nó (bảng dưới). Câu này nằm ngay dưới con số dự báo. Khi trang cảnh báo thì **chỉ ô có con số dự báo** đổi nền và màu chữ, có biểu tượng cảnh báo cạnh con số và lý do ngay dưới; phần còn lại của trang giữ nguyên để không làm loãng sự chú ý. Màu không bao giờ đứng một mình: luôn có biểu tượng và chữ. Dòng cuối so với cách lấy trung bình 7 ngày bằng câu đầy đủ: "Từ đầu năm đến nay, dự báo sai ít hơn cách lấy trung bình 7 ngày: … so với … túi". Câu này chỉ tính những ngày đã có số thật và nói đúng chiều của kết quả, kể cả khi dự báo sai nhiều hơn.

**Bố cục:** ô dự báo rộng hơn hai ô bên cạnh để câu cảnh báo ít xuống dòng; chữ trong ô thẳng lề trái với các tiêu đề bên dưới, kể cả khi ô có nền; nhãn của ba con số lịch sử nằm dưới con số. Trên điện thoại, ô dự báo chiếm trọn một hàng.

**Trang là bản mô phỏng đúng như khi vận hành thật,** không phải bản trình diễn: không có dòng ghi chú "dữ liệu mẫu", và mọi con số chỉ dùng những gì đã biết trước ngày dự báo. "Kết quả cả năm" trong bảng dưới là kết quả của **năm gần nhất đã kết thúc**, không phải của năm đang chạy.

| Câu kết luận | Khi nào |
|---|---|
| **Dùng được làm điểm bắt đầu** | Kết quả cả năm là "tốt hơn trung bình 7 ngày rõ ràng" (thay đổi 49), dữ liệu đủ đến hôm nay, không có dấu hiệu nào dưới đây |
| **Cần kiểm tra thêm** | Như trên, nhưng có ít nhất một dấu hiệu **đã qua phép thử** |
| **Nên dùng trung bình 7 ngày** | Kết quả cả năm là kém hơn rõ ràng; hoặc đang có một dấu hiệu mà phép thử cho thấy lúc đó trung bình 7 ngày tốt hơn rõ ràng |
| **Chưa có kết luận** | Dữ liệu chưa đủ đến hôm nay, hoặc kết quả cả năm là "chưa đủ bằng chứng" |

Câu kết luận nói về **dự báo nhu cầu**, không phải số túi cần đặt. Kết quả 28 ngày gần nhất chỉ là số liệu để xem, **không** tự đổi câu kết luận: năm 2018, hệ thống thua trung bình 7 ngày trong 14% số đêm, và ở 92% số đêm đó nó lại tốt hơn trong 28 ngày tiếp theo.

### Phép thử: khi trang nói "kiểm tra thêm", sai số có thật sự lớn hơn không?

Trước đây trang có nhãn "độ tin cậy thấp" và nhóm đã bỏ vì các mức không có căn cứ. Lần này một dấu hiệu chỉ được hiện khi số liệu cho thấy nó có ý nghĩa.

**Số liệu:** dự báo mà người dùng thấy, của cấu hình được khuyên dùng sau vòng rà soát phương pháp, trên từng ngày của 2017 và 2018. Mọi dấu hiệu chỉ dùng thông tin có trước khi dự báo được đưa ra.

**Các dấu hiệu được thử.** Không mức nào được dò tìm: mức lấy từ hệ thống đang chạy, hoặc từ định nghĩa.

| Dấu hiệu | Định nghĩa | Mức lấy từ đâu |
|---|---|---|
| D1. Nhiều ngày vượt cận trên | từ 7 ngày trở lên trong 28 ngày gần nhất | mức cảnh báo của hệ thống (mức mới, nếu vòng rà soát đổi) |
| D2. Khoảng dự báo chứa quá ít ngày | dưới 18 trên 28 ngày | phần giữa 95% của phân phối nhị thức với xác suất 0,8; giả định các ngày độc lập |
| D3. Hôm qua số thực nằm ngoài khoảng | có / không | định nghĩa |
| D4. Gần đợt nghỉ dài | ngày dự báo, hoặc một trong 7 ngày trước nó, nằm trong lịch nghỉ | 7 ngày là cửa sổ của biến trung bình mà mô hình dùng |
| D5. Đang thua trung bình 7 ngày | sai số 28 ngày gần nhất lớn hơn của trung bình 7 ngày thuần túy | định nghĩa |

**Một dấu hiệu được hiện là "kiểm tra thêm"** khi đủ hai điều: sai số tuyệt đối trung bình (túi) của những ngày có dấu hiệu lớn hơn những ngày không có dấu hiệu **rõ ràng** khi gộp hai năm; và cùng hướng ở cả hai năm. Trong mỗi lần lấy mẫu, hai trung bình được tính lại từ tổng và số ngày. Năm nào không có ngày nào có dấu hiệu thì điều thứ hai không đạt.

**Một dấu hiệu dẫn đến "nên dùng trung bình 7 ngày"** khi, trên riêng những ngày có dấu hiệu, sai số của trung bình 7 ngày thấp hơn của hệ thống rõ ràng khi gộp hai năm, và cùng hướng ở cả hai năm.

Dấu hiệu không đạt thì không hiện, và báo cáo ghi lại là đã thử. Không dấu hiệu nào đạt thì trang chỉ có ba câu kết luận còn lại, và báo cáo viết rằng nhóm **không tìm được** cách báo trước ngày dễ sai. Khi đó khoảng dự báo và số liệu 28 ngày là cách đánh giá duy nhất.

**Báo kèm, không dùng để quyết định:** số ngày và số đợt riêng biệt có mỗi dấu hiệu; tỷ lệ ngày nằm ngoài khoảng, có và không có dấu hiệu; và cùng phép so cho riêng độ rộng của khoảng (rộng hơn hay hẹp hơn mức giữa của năm trước), để biết có nên ghi "khoảng rộng hơn thường lệ" hay không.

**Kiểm tra trên 2019:** các dấu hiệu đã chọn được giữ nguyên. Năm 2019 báo sai số của những ngày có và không có nhãn "kiểm tra thêm". Không chọn lại, kể cả khi 2019 cho kết quả ngược.

**Giới hạn phải ghi:** 10 phép so để quyết định, không hiệu chỉnh cho việc so nhiều lần. Các dấu hiệu chồng lên nhau, nhất là D1 và D2. Ngày có nhu cầu lớn thường cũng có sai số lớn tính bằng túi. "Dữ liệu trễ" là một điều kiện có sẵn, không phải dấu hiệu được thử, vì số liệu 2017–2018 không có ngày nào như vậy.

**Người dùng có hiểu trang không?** Nếu gặp được nhân viên bệnh viện thì cho xem trang và hỏi bốn câu: số nào là dự báo; khoảng này nghĩa là gì; hôm nay anh/chị có dùng con số này không, vì sao; nếu trang ghi "kiểm tra thêm" thì anh/chị làm gì. Ghi lại câu trả lời, không tính điểm. Nếu không gặp được thì báo cáo ghi là **chưa được thử với người dùng**.

## II. Kỹ sư: MLOps có tốt hơn không, ở khía cạnh nào?

Một bảng duy nhất, mỗi hàng một khía cạnh, **các hàng được chốt trước khi chạy 2019**. Bảng do mã tạo ra từ các kết quả đã khóa, không gõ tay. Không có điểm tổng hợp và không có trọng số.

| Khía cạnh | Đo bằng | Quy tắc kết luận | Phần nào của MLOps |
|---|---|---|---|
| 1. Độ chính xác | pinball, B so với A, C so với A; MAE đứng cạnh | mục 3 của giao thức 2019 | mọi phần |
| 2. Khoảng dự báo | độ phủ so với 80%, có dấu; độ rộng đứng cạnh | "gần 80% hơn rõ ràng", thay đổi 54 | chỉnh khoảng mỗi đêm (S2 so với S1) |
| 3. Dữ liệu sai | năm loại lỗi, **mỗi loại một hàng** | thay đổi 33 | kiểm tra dữ liệu (S1 so với S0) |
| 4. Dữ liệu sai, khi người trả lời muộn | như hàng 3, hai kịch bản của thay đổi 44 | còn đúng / không còn đúng | kiểm tra dữ liệu |
| 5. Hệ thống ngừng | số ngày đến khi khôi phục, số dự báo thiếu | thay đổi 33 | chạy lại tự động |
| 6. Huấn luyện lại | pinball S3 so với S2; bản mới so với bản cũ sau mỗi lần (thay đổi 51) | mục 3 | huấn luyện theo lịch |
| 7. Cảnh báo và đổi mô hình | pinball C so với B, số lần đổi | mục 3 | C |
| 8. Công của người | số lần kiểm tra định kỳ, xác nhận, sửa, chạy lại | chỉ báo số: ít hơn / nhiều hơn | mọi phần |
| 9. Thời gian máy | giây mỗi năm và mỗi đêm | chỉ báo số | mọi phần |
| 10. Truy vết | với một dự báo bất kỳ: tìm được đúng dữ liệu, mã nguồn và mô hình; làm lại được; quay về bản trước được | có / không, kèm tên phép kiểm thử | hạ tầng, **không phải kết quả so sánh** |

Mỗi hàng ghi: số của A, B và C; chênh lệch và khoảng tin cậy nếu có; kết luận bằng đúng từ của quy tắc; và **điều kiện** để kết luận đó đúng. Ví dụ hàng 3 luôn kèm "khi có người sửa ngay trong tối".

**Câu tổng kết do quy tắc tạo ra:** "MLOps tốt hơn ở: …; kém hơn hoặc tốn hơn ở: …; không khác ở: …; chưa đủ bằng chứng ở: …". Không khía cạnh nào được bỏ khỏi câu này, kể cả khi bất lợi.

**Đã biết trên 2018:** độ chính xác chưa phân biệt được; độ phủ 80,3% so với 76,7%; bốn trong năm loại lỗi "ít thiệt hại hơn", lỗi thừa một số 0 "mỗi chỉ số một hướng"; hệ thống ngừng "như nhau"; huấn luyện lại không có lợi rõ; C giống hệt B; quay về bản trước **chưa làm được** dưới B và C.

Bảng xuất hiện ở ba nơi, cùng một nguồn: chương kết quả của báo cáo, trang quyết định trong MLflow, và phần kết luận.

## Thứ tự

1. Vòng rà soát phương pháp chạy trước và chọn cấu hình được khuyên dùng.
2. Phép thử ở phần I chạy **một lần** trên cấu hình đó, rồi giữ nguyên.
3. Quy tắc phần I và II được chép vào giao thức 2019 trước khi khóa.
4. Trang dự báo và bảng được làm song song. Không đưa lên bản đang chạy khi chưa hỏi.
