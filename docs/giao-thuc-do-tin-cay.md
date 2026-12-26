# Giao thức: hai câu hỏi của giảng viên

**Phần I khóa ngày 25/12/2026**; người làm khóa luận đã duyệt cả quy tắc lẫn cách trình bày của trang (commit `0ce5865`). **Phần II khóa ngày 26/12/2026,** trước khi chạy năm 2019, cùng giao thức 2019 (tag `prod2019-protocol-v2`). Giảng viên nhận xét hướng làm đúng nhưng còn thiếu hai thứ: người dùng chưa có cách đánh giá dự báo đáng tin đến đâu (quan trọng), và kỹ sư chưa có cách đánh giá MLOps có thật sự tốt hơn ở khía cạnh nào không. Người làm khóa luận đã đồng ý coi hai phần này là kết quả chính. Quy tắc dưới đây được khóa sau khi người làm khóa luận xem và đồng ý.

Pinball, bootstrap theo cặp (khối 14 ngày, kèm 7 và 28; 10.000 lần; hạt giống 42) và nghĩa của "rõ ràng" giữ như [giao thức 2019](giao-thuc-2019-v2.md) và [giao thức rà soát phương pháp](giao-thuc-phuong-phap.md). Chỉ dùng nhu cầu đã thật sự xảy ra.

## I. Người dùng: dự báo cho ngày mai đáng tin đến đâu?

### Trang dự báo hiển thị gì

**Sửa ngày 26/12/2026 sau khi đã thấy kết quả.** Mục "Cách đọc" giải thích trung vị, thời điểm dự báo, sai số, mục tiêu khoảng 8 trong 10 ngày và cả hai điều kiện cảnh báo. Đưa phép so dài hạn vào đây. Ghi rõ số ngày có số thật, số ngày so được và mức cao dùng để tính số túi vượt. Không đổi quy tắc hay kết quả.

**Sửa ngày 26/12/2026 sau khi đã thấy kết quả.** "Xem ngày khác" dùng lịch thay thanh trượt. Khi xem lại, ghi riêng số thực tế biết sau khi dự báo và đối chiếu với mức đã báo, hoặc ghi nguồn chưa có số. Số này không tham gia đánh giá của ngày đó.

**Sửa ngày 26/12/2026 sau khi đã thấy kết quả.** Trang dự báo vẫn chỉ đọc. Thêm liên kết đến trang nhập số đã dùng riêng, cần đăng nhập. Khi không có địa chỉ thì báo chưa bật nhập liệu.

**Sửa ngày 26/12/2026 sau khi đã thấy kết quả.** Thêm mục thu gọn "Xem theo tháng". Chỉ tính từ ngày đầu tiên trong lịch sử được tải đến hết ngày trước ngày dự báo đang xem, kể cả khi xem lại. Ghi rõ ngày đầu và cuối nếu chỉ có một phần tháng. Bảng ghi số đã dùng, dự báo, mức đã báo và sai số tuyệt đối từng ngày. Tổng, sai số trung bình và số ngày ngoài mức chỉ dùng số thật. Ghi rõ các ngày bị bỏ ra, không điền thay. Giữ nguyên quy tắc cảnh báo và kết quả đã ghi.

**Sửa ngày 26/12/2026 sau khi đã thấy kết quả.** Thêm "Hướng dẫn nhanh" bốn bước thay mục "Cách đọc", và một dòng dưới mức thấp – cao: khoảng 8 trong 10 ngày nằm trong mức này. Định nghĩa đầy đủ chuyển sang "Định nghĩa kỹ thuật", chỉ hiện ở bản trình diễn. Không đổi quy tắc hay kết quả.

1. **Dự báo nhu cầu,** và **"Có thể thấp đến – cao đến"**, viết "56 – 98 túi" kèm ngày được dự báo. Trang không dùng chữ "khoảng dự báo", "chứa số thực" hay "cận trên". Ba con số này làm tròn đến túi nguyên khi hiển thị; mọi phép tính vẫn dùng số chưa làm tròn.
2. **Sai số trung bình,** là một trong ba con số chính, đứng cạnh dự báo và khoảng dự báo. Đây là MAE nguyên gốc, tính bằng túi: trung bình của |dự báo − thực tế| trên 28 ngày gần nhất đã có số thực. Không đổi thành phần trăm, điểm hay nhãn. Không đặt sai số của trung bình 7 ngày ở đây: người đọc sẽ hiểu nhầm đó là nhu cầu trung bình.
3. **"Lịch sử nhu cầu gần nhất",** ba con số để người dùng tự đối chiếu với dự báo: trung bình 7 ngày qua, trung bình tuần trước (từ thứ Hai đến Chủ Nhật của tuần lịch trước, ghi kèm ngày đầu và ngày cuối), và nhu cầu đúng 7 ngày trước (cùng thứ của tuần trước). Cùng thứ của tuần trước luôn nằm trong tuần đó. Khi dự báo cho thứ Hai, hai số trung bình trùng nhau vì là cùng bảy ngày. Đây là số đã xảy ra, không phải dự báo. Ngày chưa có số thật thì ghi "chưa có", không điền thay.
4. **"28 ngày có số thật gần nhất, nhu cầu thật có nằm trong mức đã báo không?"** Một dải 28 ô, mỗi ô một ngày: trong mức, cao hơn (đỏ), thấp hơn. Dưới dải là số ngày của từng loại và lần cao hơn nhiều nhất, mỗi loại có một chấm cùng màu với ô. Hai đầu dải ghi ngày đầu và ngày cuối. 28 ngày là cửa sổ giám sát đang dùng.
5. **Một câu kết luận,** và lý do của nó (bảng dưới). Câu này nằm ngay dưới con số dự báo. Khi trang cảnh báo thì **chỉ ô có con số dự báo** đổi nền và màu chữ, có biểu tượng cảnh báo cạnh con số và lý do ngay dưới; phần còn lại của trang giữ nguyên để không làm loãng sự chú ý. Khi trang ghi "Có thể tham khảo" thì riêng dòng chữ đó màu xanh lá, không tô nền; khi chưa có kết luận thì chữ màu xám. Màu xanh chỉ có nghĩa là hôm nay không có điều nào để cảnh báo, không có nghĩa là dự báo sẽ đúng. Màu không bao giờ đứng một mình: luôn có biểu tượng và chữ. Dòng cuối mục "Cách đọc" so với cách lấy trung bình 7 ngày bằng câu đầy đủ: "Trong 365 ngày so được, dự báo sai ít hơn cách lấy trung bình 7 ngày: … so với … túi" (chưa đủ 365 ngày thì ghi số ngày thật có). Câu này chỉ tính những ngày đã có số thật và nói đúng chiều của kết quả, kể cả khi dự báo sai nhiều hơn.

**Bố cục:** ô dự báo rộng hơn hai ô bên cạnh để câu cảnh báo ít xuống dòng; chữ trong ô thẳng lề trái với các tiêu đề bên dưới, kể cả khi ô có nền; nhãn của ba con số lịch sử nằm dưới con số. Trên điện thoại, ô dự báo chiếm trọn một hàng.

**Trang là bản mô phỏng đúng như khi vận hành thật,** không phải bản trình diễn: không có dòng ghi chú "dữ liệu mẫu", và mọi con số trên thẻ dự báo chỉ dùng những gì đã biết trước ngày dự báo.

Xét từ trên xuống, dòng đầu tiên đúng là câu được hiện:

| Câu kết luận | Khi nào |
|---|---|
| **Chưa có kết luận** | Thiếu số thật của hôm qua, hoặc dự báo cho ngày mai chưa có |
| **Cần kiểm tra thêm** | Có ít nhất một trong hai điều dưới đây, và trang ghi rõ điều nào |
| **Có thể tham khảo** | Còn lại |

Hai điều làm trang cảnh báo:

1. Từ **7 trên 28** ngày gần nhất có nhu cầu cao hơn mức đã báo. Trang ghi: "Gần đây nhu cầu hay cao hơn mức đã báo".
2. Đã có đủ 365 ngày chấm được, và 365 ngày gần nhất **kém hơn trung bình 7 ngày rõ ràng** (sai số tuyệt đối, bootstrap theo cặp như trên). Trang ghi: "Trong 365 ngày so được, dự báo sai nhiều hơn cách lấy trung bình 7 ngày".

**Trang không khuyên dùng một con số khác.** Bản khóa đầu tiên cùng ngày có câu "Nên dùng trung bình 7 ngày". Người làm khóa luận bỏ câu đó, 25/12/2026: phép so 2 cho thấy nghe theo lời khuyên này thì sai nhiều hơn ở 7, 28 và 90 ngày, còn ở 365 ngày thì chưa có lần nào để kiểm chứng. Trang chỉ nói điều đã xảy ra, và người dùng tự quyết định.

Khi chưa đủ 365 ngày, câu "có thể tham khảo" dựa trên kết quả lúc chọn mô hình: tốt hơn trung bình 7 ngày rõ ràng trên từng năm 2017 và 2018. Trang luôn hiện số ngày đã chấm, để người đọc biết kết quả dựa trên bao nhiêu ngày.

Câu kết luận nói về **dự báo nhu cầu**, không phải số túi cần đặt.

**Cách đọc các trường hợp chưa nói rõ,** chốt khi làm trang (nhánh `forecast-page`, `b7c01b5`):

- 28 và 365 ngày là những ngày gần nhất **có số thật**, nên có thể trải dài hơn chừng đó ngày trên lịch. Chưa đủ 28 ngày thì trang ghi số ngày thật có; từ 7 ngày cao hơn trở lên vẫn cảnh báo.
- Một ngày chỉ được so với trung bình 7 ngày khi cả 7 ngày trước nó có số thật. Thiếu một ngày thì mất tối đa 8 ngày so sánh.
- Dự báo của một ngày được dùng cho đến hết ngày đó. Dự báo thiếu con số giữa, mức thấp hoặc mức cao thì coi như chưa có dự báo.
- Ngày vận hành đầu tiên chưa có số thật nào trong hệ thống, nên trang ghi "Chưa có kết luận".
- Khi chạy theo lịch thật mà chưa có dự báo mới, trang giữ con số cũ, ghi rõ nó là của ngày nào, và ghi "Chưa có kết luận".

**Nguồn dữ liệu và liên kết vận hành** không hiện trên trang và cũng không hiện trong bảng "Xem ngày khác" của bản mô phỏng (theo ý người làm khóa luận, 26/12/2026).

### Hai phép so trên 2017 và 2018

**Trang không dùng số liệu 2017–2018.** Mỗi ngày, trang chỉ đếm trên những ngày vừa qua. Hai năm đó chỉ dùng một lần, trước khi vận hành, để chọn đếm trên bao nhiêu ngày thay vì tự đặt ra một con số.

Bản trước có năm dấu hiệu D1–D5 và chỉ hiện dấu hiệu nào qua phép thử. Theo ý người làm khóa luận, 25/12/2026, chỉ còn một: nhiều ngày nhu cầu cao hơn mức đã báo. Đây là một **điều đã xảy ra**, nên trang luôn được nói; không cần phép thử nào cho phép. Bốn dấu hiệu kia bỏ khi chưa chạy.

**Số liệu:** dự báo mà người dùng thấy, từng ngày của 2017 và 2018; mỗi ngày chỉ dùng số đã biết đến hôm trước. Chạy lần đầu trên cấu hình đang dùng (B). Nếu vòng rà soát phương pháp đổi cấu hình thì chạy lại đúng các quy tắc này, và kết quả sau được dùng.

**Phép so 1: đếm ngày cao hơn trên 7, 28 hay 90 ngày?** Nếu khoảng dự báo đúng thì mỗi ngày có 10% khả năng cao hơn cận trên. "Nhiều" là số ngày nhỏ nhất mà khả năng gặp do may rủi dưới 5% (nhị thức, coi các ngày độc lập): **3 trên 7, 7 trên 28, 15 trên 90**. Mức 7 trên 28 trùng với mức cảnh báo đã chọn của hệ thống. Đo tỷ lệ ngày kế tiếp lại cao hơn mức đã báo, khi có và không có cảnh báo. Chọn khoảng có chênh lệch lớn nhất trong số các khoảng có chênh lệch rõ ràng khi gộp hai năm và cùng hướng ở từng năm. Không khoảng nào đạt thì giữ 7 trên 28 của hệ thống, và báo cáo ghi rằng câu này chỉ tả điều đã xảy ra, không báo trước được ngày mai.

**Phép so 2: xét 7, 28, 90 hay 365 ngày để khuyên dùng trung bình 7 ngày?** Quy tắc thử: sai số trung bình của dự báo trong khoảng đó lớn hơn của trung bình 7 ngày thì khuyên dùng trung bình 7 ngày cho ngày mai. Đo trên những ngày có lời khuyên: trung bình 7 ngày có thật sự sai ít hơn không. Một khoảng đạt khi trung bình 7 ngày tốt hơn rõ ràng khi gộp hai năm và cùng hướng ở từng năm; nếu nhiều khoảng đạt thì chọn khoảng cho sai số cả giai đoạn thấp nhất khi làm theo lời khuyên. Không khoảng nào đạt thì chỉ khuyên khi 365 ngày gần nhất **kém hơn rõ ràng**: đủ dài để có đủ số ngày, và thắng thua do may rủi không làm đổi lời khuyên. Khoảng 365 ngày chỉ thử được trên 2018, vì dữ liệu bắt đầu từ 2016; mọi khoảng đều được báo thêm riêng cho 2018 để so ngang nhau.

**Báo kèm, không dùng để quyết định:** số ngày và số đợt của mỗi quy tắc, sai số khi làm theo và khi luôn dùng dự báo.

**Kết quả lần chạy đầu, 25/12/2026** (cấu hình B đang dùng; quy tắc đã ghi ở commit `f3af5f9` trước khi chạy; dự báo 2018 trùng khớp với nghiên cứu 2018).

Phép so 2. "Lợi" là số túi sai ít hơn nếu nghe lời khuyên, trên những ngày có lời khuyên; số âm nghĩa là nghe theo thì sai nhiều hơn:

| Xét | Số ngày khuyên (số đợt) | Lợi khi nghe theo, gộp hai năm | 2017 | 2018 | Đạt? |
|---|---|---|---|---|---|
| 7 ngày | 273 (52) | −0,96 [−1,73; −0,21] | −0,89 | −1,03 | không |
| 28 ngày | 146 (22) | −0,99 [−2,13; −0,06] | −0,42 | −1,87 | không |
| 90 ngày | 65 (7) | −2,03 [−3,91; −0,76] | −1,38 | −2,74 | không |
| 365 ngày | 0 trong 2018 | chưa lần nào khuyên | không thử được | – | không |

Ngay cả khi dự báo vừa thua trong một tuần, một tháng hay ba tháng, hôm sau nó vẫn tốt hơn trung bình 7 ngày. Theo quy tắc, chỉ còn khoảng 365 ngày với điều kiện **kém hơn rõ ràng**. Điều này chưa từng xảy ra, nên cũng không có bằng chứng rằng lời khuyên đó đúng khi nó xuất hiện. Vì vậy trang dùng nó làm cảnh báo, không làm lời khuyên.

Phép so 1. Không khoảng nào báo trước được ngày mai, nên giữ **7 trên 28**:

| Mức | Số ngày cảnh báo (số đợt) | Hôm sau lại cao hơn: có / không có cảnh báo | Chênh lệch |
|---|---|---|---|
| 3 trên 7 | 26 (9) | 15,4% / 10,9% | +4,4 điểm [−12,3; 23,7] |
| 7 trên 28 | 11 (1) | 18,2% / 11,0% | +7,2 điểm [−12,2; 22,3] |
| 15 trên 90 | 13 (1) | 0% / 11,3% | −11,3 điểm [−13,9; −9,0] |

Mức 7 trên 28 chỉ có một đợt, 21–31/12/2018; gần một nửa số lần lấy mẫu không có ngày cảnh báo nào nên khoảng của nó chỉ để tham khảo. Câu cảnh báo vì vậy chỉ tả điều đã xảy ra, không nói rằng ngày mai sẽ cao hơn.

**Kết quả lần chạy lại, 25/12/2026.** Vòng rà soát phương pháp khuyên dùng S1 (chỉ kiểm tra dữ liệu mỗi đêm, không chỉnh khoảng, không huấn luyện lại), khác với B. Vì vậy hai phép so được chạy lại một lần, đúng các quy tắc trên, trên dự báo của S1; dự báo 2018 trùng khớp với nghiên cứu 2018. **Kết luận không đổi: giữ 7 trên 28, và không khoảng nào đủ để khuyên dùng trung bình 7 ngày.**

| Phép so 2: xét | Số ngày khuyên (số đợt) | Lợi khi nghe theo, gộp hai năm | 2017 | 2018 | Đạt? |
|---|---|---|---|---|---|
| 7 ngày | 269 (56) | −1,20 [−1,96; −0,48] | −1,30 | −1,11 | không |
| 28 ngày | 143 (26) | −1,21 [−2,34; −0,26] | −0,76 | −1,94 | không |
| 90 ngày | 55 (7) | −1,36 [−3,01; −0,24] | −1,35 | −1,38 | không |
| 365 ngày | 0 trong 2018 | chưa lần nào khuyên | không thử được | – | không |

| Phép so 1: mức | Số ngày cảnh báo (số đợt) | Hôm sau lại cao hơn: có / không có cảnh báo | Chênh lệch |
|---|---|---|---|
| 3 trên 7 | 30 (10) | 16,7% / 11,9% | +4,8 điểm [−12,2; 16,2] |
| 7 trên 28 | 8 (4) | 0% / 12,2% | −12,2 điểm [−14,5; −9,9] |
| 15 trên 90 | 50 (4) | 12,0% / 12,1% | −0,1 điểm [−9,8; 7,5] |

Với S1, tám ngày có cảnh báo 7 trên 28 đều không có nhu cầu cao hơn mức đã báo vào hôm sau. Tám ngày là quá ít để kết luận, nhưng điều này càng cho thấy câu cảnh báo chỉ tả điều đã xảy ra, không báo trước ngày mai. Sai số trung bình của S1 thấp hơn trung bình 7 ngày rõ ràng ở cả hai năm: 11,37 so với 12,45 túi (2017) và 12,14 so với 13,15 túi (2018).

**Một thay đổi sau khi đã thấy kết quả.** Bản trước đòi 365 ngày phải *tốt hơn* rõ ràng thì mới ghi "có thể tham khảo". Vào đầu mỗi tháng của 2018, dự báo luôn sai ít hơn, nhưng ở 4 trên 12 tháng (tháng 4, 5, 7, 8) khoảng tin cậy chạm 0, và trang sẽ ghi "Chưa có kết luận". Người làm khóa luận chọn, 25/12/2026: ghi "có thể tham khảo" trừ khi 365 ngày *kém hơn* rõ ràng. Báo cáo nêu rõ thay đổi này có sau khi thấy số liệu, và nó làm trang dễ nói "có thể tham khảo" hơn.

**Kiểm tra trên 2019:** hai khoảng thời gian đã chọn được giữ nguyên. Năm 2019 báo sai số của những ngày có và không có nhãn "kiểm tra thêm". Bảng do `tools/page_label_check.py` tạo từ kết quả lần chạy chính sách. Công cụ hỏi lại chính trang dự báo xem mỗi sáng trang sẽ ghi gì, và coi như hệ thống mới được cài ngày 01/01/2019: trang không biết gì về các năm trước, nên phép so 365 ngày gần như không thể cảnh báo trong năm này. Chênh lệch có khoảng tin cậy theo khối 14 ngày; số lần lấy mẫu không có đủ hai loại ngày được ghi kèm. Ngày không có số thật vẫn có nhãn nhưng không vào sai số. Bảng này chỉ mô tả các ngày đã qua: nó không chứng minh được cảnh báo báo trước ngày xấu, hay nghe theo cảnh báo thì tốt hơn, nhất là khi các ngày có nhãn chỉ nằm trong một đợt. Không chọn lại, kể cả khi 2019 cho kết quả ngược.

**Giới hạn phải ghi:** 7 phép so, không hiệu chỉnh cho việc so nhiều lần. Các ngày có cảnh báo thường liền nhau nên số đợt riêng biệt ít hơn nhiều so với số ngày. Từ kết quả 2018 đã có, nhóm đã biết trước một điều: hệ thống thua trung bình 7 ngày trong 14% số đêm khi xét 28 ngày, và ở 92% số đêm đó nó lại tốt hơn trong 28 ngày tiếp theo. "Dữ liệu trễ" là điều kiện có sẵn, không thử được trên 2017–2018.

**Người dùng có hiểu trang không?** Một điều dưỡng đã xem trang và cho là đủ tốt (người làm khóa luận kể lại, 25/12/2026). Đây là nhận xét của một người, không theo bộ câu hỏi, nên báo cáo chỉ ghi đúng như vậy và **không** gọi là đã thử với người dùng.

## II. Kỹ sư: MLOps có tốt hơn không, ở khía cạnh nào?

Một bảng duy nhất, mỗi hàng một khía cạnh, **các hàng và quy tắc được chốt trước khi chạy 2019**. Bảng do mã tạo ra từ các tệp kết quả đã khóa, không gõ tay. Không có điểm tổng hợp và không có trọng số.

Bảng so B với A và C với A. A là cách làm đơn giản: huấn luyện một lần, người kiểm tra hằng tuần. Mỗi ô nhận đúng một trong năm kết luận, trừ khi chính sách không có phần đang xét: ô đó ghi "–" và không vào câu tổng kết.

| Kết luận trong bảng | Lấy từ |
|---|---|
| **tốt hơn** | "tốt hơn rõ ràng" (mục 3), hoặc không số nào kém đi và ít nhất một số tốt lên (hàng 3, 4a, 4b, 5, 8), hoặc ít thời gian hơn |
| **kém hơn** (hàng 8 và 9: **tốn hơn**) | "kém hơn rõ ràng", hoặc ngược lại với dòng trên |
| **mỗi chỉ số một hướng** | có số tốt lên và có số kém đi (hàng 3, 4a, 4b, 5, 8), và hàng 2 dưới đây |
| **không khác** | "không có khác biệt nào xảy ra" (thay đổi 54), "như nhau", hoặc mọi số bằng nhau |
| **chưa đủ bằng chứng** | "chưa phân biệt được", hoặc thiếu lần thử, hoặc thiếu một số mà quy tắc cần |

| Khía cạnh | Số và tệp | Quy tắc |
|---|---|---|
| 1. Độ chính xác | pinball, `comparisons.csv`; MAE đứng cạnh, không quyết định | mục 3 của giao thức 2019 |
| 2. Khoảng dự báo | độ phủ so với 80% và pinball trên khoảng người dùng thấy | Dự báo người dùng thấy trùng nhau ở mọi ngày được chấm: không khác, chênh lệch 0, không có khoảng tin cậy. Nếu không: gần 80% hơn rõ ràng (có dấu, thay đổi 54) **và** pinball không kém rõ ràng: tốt hơn. Độ phủ và pinball ngược hướng nhau, cả hai đều rõ ràng: mỗi chỉ số một hướng. Xa hơn rõ ràng và pinball không tốt hơn rõ ràng: kém hơn. Còn lại: chưa đủ bằng chứng |
| 3. Dữ liệu sai | `summary.csv`, **năm loại lỗi, mỗi loại một hàng**; bốn số riêng: số lần khôi phục, số dự báo sai, số dự báo thiếu, tổng độ lệch | tốt hơn khi số lần khôi phục không giảm, ba số còn lại không tăng, và ít nhất một số tốt lên; ngược lại hoàn toàn là kém hơn; có tốt có kém là mỗi chỉ số một hướng. Lỗi không đưa vào được lần nào, hoặc thay đổi 33 không có kết luận (`verdicts.csv`): chưa đủ bằng chứng |
| 4a. Dữ liệu sai, khi người của B và C trả lời muộn | `controls.csv`, năm loại, bốn số như hàng 3 | quy tắc của hàng 3, với kịch bản có người xử lý vào **sáng thứ Hai kế tiếp**, tức cùng lịch với người của A. Kịch bản sáng hôm sau đứng cạnh, không quyết định |
| 4b. Dữ liệu sai, khi người của A kiểm tra mỗi tối | `controls.csv`, năm loại, bốn số như hàng 3 | quy tắc của hàng 3, với kịch bản kiểm tra mỗi tối của thay đổi 44 |
| 5. Hệ thống ngừng giữa đêm | `summary.csv`, hàng sự cố, bốn số như hàng 3 | quy tắc của hàng 3 |
| 6. Huấn luyện lại, B so với S2 | pinball; S2 là B bỏ phần huấn luyện lại | mục 3. `refits.csv` đứng cạnh, không quyết định. Ô của C ghi "dùng chung bằng chứng của B" |
| 7. Cảnh báo và đổi mô hình, C so với B | pinball; số lần cảnh báo và số lần đổi | mục 3. Không lần đổi nào thì so thẳng dự báo của hai chính sách; trùng nhau thì ghi "không khác" và thêm: năm này không cho biết giá trị của phần này. Ô của B là "–", vì B không có phần này |
| 8. Công của người | số thao tác trong năm, **hai số không cộng vào nhau** (thay đổi 18): khi dữ liệu đúng (kiểm tra định kỳ, xác nhận, chạy lại), và riêng phần do 60 lỗi gây ra | không số nào nhiều hơn và ít nhất một số ít hơn: tốt hơn; ngược lại: tốn hơn; bằng nhau cả hai: không khác; một ít hơn, một nhiều hơn: mỗi chỉ số một hướng. Hai chính sách phải nhận cùng số lần đưa vào ở từng loại lỗi, và loại nào cũng có ít nhất một lần; nếu không: chưa đủ bằng chứng. Số lỗi không ai nhận ra đứng cạnh, vì lỗi bị bỏ qua thì không tốn thao tác nào |
| 9. Thời gian máy | giây cho cả năm, gồm huấn luyện; A lấy từ `script_time.csv`, B và C từ `metrics.csv` | ít hơn hay nhiều hơn. Thiếu thời gian của đêm hay lượt chạy nào thì số giây ghi là "ít nhất", kèm số đêm và số lượt không có thời gian. Khi đó chỉ được ghi "tốn hơn", nếu riêng phần đo được đã nhiều hơn toàn bộ thời gian của A; ngoài ra là chưa đủ bằng chứng |

**Phần nào tạo ra khác biệt:** cạnh hàng 2 và 3 ghi thêm phép so từng bậc, S2 so với S1 cho chỉnh khoảng và S1 so với A cho kiểm tra dữ liệu, cùng quy tắc. Vì vậy lần chạy 2019 gồm năm chính sách: A, S1, S2, B, C. Một bảng nhỏ thứ hai ghi kết luận của cả S1, S2, B và C so với A cho mọi hàng, để thấy mỗi khía cạnh bắt đầu tốt lên hay kém đi từ bậc nào. Nếu vòng rà soát phương pháp khuyên dùng S1 hoặc S2 thì bậc đó cũng có câu tổng kết riêng.

**Truy vết là bảng riêng, có hoặc không,** vì đây là khả năng của hệ thống chứ không phải kết quả so sánh. Ba câu hỏi, mỗi câu kèm tên phép kiểm thử: từ một dự báo bất kỳ, có tìm được đúng dữ liệu, mã nguồn và mô hình không; làm lại đêm đó có ra cùng con số không (`restored.csv`, hai đêm: một đêm trước lần huấn luyện lại đầu tiên và đêm cuối năm, sau mọi lần huấn luyện lại; lệch không quá 1e-8); quay về mô hình trước có làm được không.

Mỗi hàng ghi số của A, B và C, chênh lệch và khoảng tin cậy nếu có, kết luận, và **điều kiện** để kết luận đó đúng. Hàng 3 luôn kèm "khi có người sửa ngay trong tối". Hàng 2 luôn kèm: quy tắc khó kết luận khi chính A đã gần 80%. Hàng 8 luôn kèm "khi người của A kiểm tra mỗi tuần một lần".

**Từng lần huấn luyện lại có đáng không** cũng là phần mô tả riêng, hiện trong MLflow. Tại mỗi lần huấn luyện lại của C, mô hình cũ và mô hình mới cùng dự báo những ngày sau đó, cho đến lần huấn luyện lại kế tiếp hoặc hết năm. Cả hai dùng dự báo trước khi chỉnh khoảng, vì mức chỉnh phụ thuộc vào lịch sử của mô hình đang chạy. Ghi chênh lệch MAE và pinball, khoảng tin cậy 95% theo khối 14 ngày, và số ngày so. Mô hình được tải lại từ bản đã lưu, không học thêm. Phần này không đổi kết luận nào trong bảng, không dùng để chọn cấu hình, và không gộp thành một câu "huấn luyện lại có lợi": mỗi lần chỉ có tối đa khoảng 90 ngày, và câu hỏi chung đã có phép so B với S2. Các lần không phân biệt được cũng phải hiện đủ. Phần này do `tools/organize_mlflow.py` tạo ra sau khi chạy, không phải do nghiên cứu; `refits.csv` của nghiên cứu là một bảng khác, có được bằng cách huấn luyện lại mô hình cũ và mới, chỉ có pinball, và chỉ có khoảng tin cậy khi đoạn so dài từ 28 ngày.

**Câu tổng kết do quy tắc tạo ra,** một câu cho B và một câu cho C, liệt kê theo thứ tự: tốt hơn ở …; kém hơn hoặc tốn hơn ở …; mỗi chỉ số một hướng ở …; không khác ở …; chưa đủ bằng chứng ở …. Hàng 6 và 7 luôn nêu cặp được so: "huấn luyện lại, B so với S2" và "cảnh báo và đổi mô hình, C so với B". Mọi hàng đều có mặt trong câu, kể cả khi bất lợi. Không viết "MLOps tốt hơn" mà không nêu khía cạnh.

**Đã biết trên 2018, trước khi khóa:** độ chính xác chưa phân biệt được. Độ phủ của B là 80,3%, của A là 76,7%, nhưng khi chỉ thêm bước chỉnh khoảng vào A thì pinball **kém hơn rõ ràng** (−0,026 [−0,046; −0,002]; khối 7 ngày thì khoảng chạm 0). Bốn trong năm loại lỗi "ít thiệt hại hơn", lỗi thừa một số 0 "mỗi chỉ số một hướng". Hệ thống ngừng "như nhau". Huấn luyện lại không có lợi rõ. C giống hệt B. Quay về mô hình trước **chưa làm được** dưới B và C.

**Sửa sau khi thấy bản thử 2018,** 25/12/2026, trước khi khóa:

- *Hàng 4 tách làm hai.* Quy tắc cũ đòi đúng ở mọi kịch bản, nếu không thì ghi "chưa đủ bằng chứng". Như vậy một kết quả rõ ràng, chẳng hạn lợi thế mất đi khi người của A kiểm tra mỗi tối, lại bị ghi thành thiếu bằng chứng. Khi sửa, nhóm chưa có số của hàng này cho 2018.
- *Hàng 2* xử lý hai chiều như nhau. Quy tắc cũ chỉ ghi "mỗi chỉ số một hướng" khi độ phủ tốt lên mà pinball kém đi, không ghi cho chiều ngược lại. Kết luận 2018 không đổi.
- *Hàng 7* của B đổi từ "không khác" thành "–": không có gì được thử thì không phải là một kết quả.
- *Hàng 8* không cộng kiểm tra định kỳ vào thao tác do lỗi, đúng thay đổi 18. Trên 2018: A 53 và 118, B 0 và 177. Kết luận không đổi: mỗi chỉ số một hướng.

**Sửa lần hai, sau một lượt rà soát độc lập có dùng các lần thử của 2018,** trước khi khóa và trước khi có kết quả lỗi nào của năm chính sách hay kết quả nào của 2019 (thay đổi 59 của giao thức 2019):

- *Hàng 3, 4a và 4b: thiếu dự báo cũng là thiệt hại.* Thay đổi 33 cộng dự báo sai với dự báo thiếu thành một số. Trong một lần thử 2018, B thiếu 46 dự báo còn A có 46 dự báo sai: tổng bằng nhau, và B được ghi "tốt hơn". Nay bốn số được so riêng. **Sửa đổi này làm bảng ít có lợi cho MLOps hơn:** một kết luận "tốt hơn" chỉ có thể giữ nguyên hoặc thành "mỗi chỉ số một hướng", và không kết luận nào khác trở thành "tốt hơn". Kết luận theo thay đổi 33 trong các tệp của nghiên cứu lỗi giữ nguyên.
- *Hàng 8* dùng cùng cách so: một số bằng nhau thì không phải là một hướng khác. Hai chính sách phải nhận cùng số lỗi ở từng loại. Sửa đổi này có thể lợi hoặc hại cho MLOps như nhau; kết luận 2018 không đổi.
- *Hàng 2 và 7:* dự báo trùng nhau được xét trước tiên, bằng chính các dự báo của những ngày được chấm. Ngày không có nhu cầu thật (01/03/2019) không có điểm, nên không làm chính sách nào tốt hơn hay kém hơn.
- *Hàng 5* dùng quy tắc của hàng 3, vì sự cố làm thiếu dự báo. Kết luận 2018 không đổi: không khác.
- *Hàng 9:* thiếu thời gian thì chỉ còn kết luận được "tốn hơn", khi phần đo được đã nhiều hơn toàn bộ của A. Các giây còn thiếu chỉ có thể làm con số lớn thêm, nên không kết luận sẽ là giấu một chi phí của MLOps.
- *Hàng 6 và 7* nêu cặp được so, để không bị đọc thành "C so với A".
- *Thiếu số thì không kết luận:* ô trống không bao giờ đứng cạnh một kết luận có hướng. Thiếu kịch bản sáng hôm sau thì hàng 4a vẫn giữ kết luận của sáng thứ Hai.

Bảng xuất hiện ở ba nơi, cùng một nguồn: chương kết quả của báo cáo, trang quyết định trong MLflow, và phần kết luận.

## Thứ tự

1. Vòng rà soát phương pháp chạy trước và chọn cấu hình được khuyên dùng.
2. Hai phép so ở phần I chạy trên cấu hình đang dùng; chạy lại một lần nếu cấu hình được khuyên dùng khác đi, rồi giữ nguyên.
3. Quy tắc phần I và II được chép vào giao thức 2019 trước khi khóa.
4. Trang dự báo và bảng được làm song song. Không đưa lên bản đang chạy khi chưa hỏi.

## Quy tắc dừng

Người làm khóa luận đồng ý, 25/12/2026. Sau vòng này, phương pháp chỉ đổi vì một trong ba lý do: lỗi làm đổi một con số đã báo; một khẳng định sai; yêu cầu của giảng viên.
