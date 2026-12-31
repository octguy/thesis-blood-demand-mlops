# Lời nói cho slide trả lời câu hỏi

## Slide 1: Trả lời câu hỏi của hội đồng

Em xin trả lời năm câu hỏi thầy cô đã nêu ở buổi trước. Mỗi câu em đưa câu trả lời kèm số liệu so sánh ngay trên cùng slide.

Để thầy cô dễ hình dung các con số phía sau: mỗi ngày bệnh viện dùng trung bình khoảng 77 túi tiểu cầu, tính trên năm 2018 và 2019.

## Slide 2: 1. Mỗi lần train đều dùng toàn bộ dữ liệu từ đầu năm 2016

Dữ liệu là nhu cầu tiểu cầu công khai trên Zenodo, mã 14651033. Tệp gốc bắt đầu từ 01/01/2016, nhưng 29 ngày đầu dùng để tính feature nên dữ liệu train bắt đầu từ 30/01/2016.

Cứ 90 ngày hệ thống retrain một lần, lần nào cũng lấy hết dữ liệu có đến ngày hôm trước. Lần đầu năm 2019 có 1.067 ngày, lần cuối năm có 1.426 ngày. Cách này gọi là expanding window.

Hình bên phải cho thấy nhu cầu tăng đều qua các năm, từ khoảng 58 lên gần 83 túi mỗi ngày. Dù vậy dữ liệu cũ vẫn có ích: nếu chỉ giữ 90 ngày gần nhất thì sai số tăng 11,8%. Slide tiếp theo là bảng so sánh đầy đủ.

## Slide 3: 1. Chỉ giữ 90 hay 180 ngày gần nhất thì sai số tăng rõ rệt

Đây là phần so sánh expanding window với rolling window. Pinball loss là điểm phạt khi dự báo lệch, tính bằng túi, càng thấp càng tốt.

Giữ toàn bộ được 4,355. Chỉ giữ 90 ngày thì tăng 11,8%, giữ 180 ngày tăng 7%. Cả hai có khoảng tin cậy nằm hẳn trên 0 và p rất nhỏ, nên nhóm em nói là tăng rõ rệt.

Giữ 365 ngày chỉ tăng 2,1%, p sau hiệu chỉnh là 0,069, nên chưa đủ để kết luận.

Một lý do dễ hiểu là Tết: nhu cầu dịp Tết khác hẳn ngày thường, mà cửa sổ 90 hay 180 ngày có lúc không có dịp Tết nào để học.

Kết quả này đúng khi quy luật nhu cầu ổn định. Khi nhóm em giả lập nhu cầu theo thứ đổi 20%, retrain hồi quy phân vị trên 365 ngày gần nhất giảm được 0,118 túi, còn trên toàn bộ chỉ giảm 0,062. Tám ca giả lập này trùng thời gian nên chỉ là gợi ý.

## Slide 4: 2. Giao diện đã có dự báo tổng 7 ngày và 30 ngày

Trên giao diện, ngoài số của ngày mai thì người dùng xem được tổng 7 ngày và tổng 30 ngày, kèm khoảng thấp đến cao. Bản này đang chạy ở máy nhóm em, chưa đưa lên AWS.

Ngày mai lấy từ mô hình. Từ ngày thứ hai trở đi lấy trung bình cùng thứ trong 8 tuần gần nhất.

Sai số của tổng 7 ngày khoảng 66 túi trên khoảng 515 túi, tức 13%. Tổng 30 ngày khoảng 211 túi trên khoảng 2.200 túi, tức 10%. Dự báo dài hơn nhưng tỷ lệ sai không lớn hơn, vì sai số từng ngày bù trừ cho nhau khi cộng lại.

Nếu được hỏi: khi tính sai số, nhóm em dùng trung bình cùng thứ cho cả ngày đầu tiên, nên số này gần đúng với giao diện chứ không khớp hoàn toàn.

## Slide 5: 2. Mô hình riêng cho từng kỳ chưa chắc tốt hơn cách đang dùng

Nhóm em có thử train riêng một mô hình cho mỗi kỳ. Nếu chỉ nhìn năm 2019 thì mô hình riêng tốt hơn, 221 so với 267 túi. Nhưng năm 2017 và 2018 thì sai số của mô hình riêng lại cao hơn cách đang dùng.

Gộp ba năm, ở kỳ 30 ngày mô hình riêng chỉ thấp hơn 1,8 túi trên tổng khoảng 2.200 túi. Ở kỳ 7 ngày thấp hơn 5,2 túi, khoảng tin cậy sát 0, và sau khi hiệu chỉnh cho 18 phép so sánh thì p là 0,56, nên cũng chưa kết luận được.

So với cách đơn giản nhất là lấy trung bình 7 ngày qua, thì cách đang dùng tốt hơn rõ rệt ở kỳ 30 ngày.

Mỗi năm chỉ có khoảng 12 kỳ 30 ngày không trùng nhau, nên phải gộp cả ba năm mới so sánh được.

## Slide 6: 3. Trung bình 90 ngày đổi nhiều nhất, nhưng drift thôi thì chưa đủ

Câu này có hai phần, slide này là phần một: feature nào thay đổi mạnh nhất. Mỗi tuần nhóm em so phân phối của từng feature với cùng kỳ năm trước. Trung bình 90 ngày báo drift ở 92 trên 98 tuần, tiếp theo là trung bình 7 ngày ở 57 tuần. Thời tiết và nhu cầu từng ngày thì ít hơn nhiều.

Nhưng tuần nào cũng có ít nhất một feature báo drift, nên nếu cứ thấy drift là retrain thì tuần nào cũng phải retrain.

Nhóm em thử đặt thêm điều kiện, trong đó có sai số phải tăng. Khi đó hệ thống mở 6 lượt thử, và chỉ 1 lượt bản mới có sai số thấp hơn bản cũ. Vì vậy nhóm em không dùng drift làm tín hiệu chính.

## Slide 7: 3. Tìm nhóm feature trigger retrain bằng sai số của mô hình

Phần hai: nhóm em xem sai số của mô hình có còn phụ thuộc vào feature nào không. Nếu còn, nghĩa là mô hình chưa học được phần đó. Nhóm em xét ba nhóm: thứ trong tuần, nhu cầu gần đây và thời tiết. Nếu một nhóm bị báo hai tuần liên tiếp thì hệ thống báo tên nhóm đó và gợi ý so sánh bản cũ với bản retrain.

Để biết cách này có bắt được thay đổi không, nhóm em tạo 400 năm giả lập cho mỗi mức. Đổi 10% nghĩa là cuối tuần giảm 10%, thứ Ba và thứ Tư tăng 10% so với mức trung bình, bắt đầu từ khoảng giữa năm. Mức này bắt được 90% số năm, nhưng thường mất khoảng 91 ngày, nên nhóm em không nói là nó nhanh hơn lịch 90 ngày. Nếu thay đổi bắt đầu vào ngày bất kỳ thì chỉ kịp báo trong năm ở 57% số trường hợp.

Trên dữ liệu tiểu cầu thật, 82 lần kiểm tra không có lần nào báo, nên chưa có lý do để retrain sớm hơn lịch.

Điểm yếu là báo nhầm: không có gì đổi mà vẫn có 13,5% số năm báo về thứ, tính cả ba nhóm là 41%. Vì vậy cảnh báo chỉ gợi ý so sánh, không tự thay mô hình. Phần này đang ở mức nghiên cứu, chưa chạy hằng đêm.

## Slide 8: 4. Tiểu cầu: baseline tự cập nhật nên chưa thấy retrain giúp thêm

Mô hình không dự báo thẳng số túi, mà dự báo phần chênh so với baseline là trung bình 90 ngày gần nhất, tức đường đỏ trong hình. Baseline được tính lại mỗi đêm, nên khi nhu cầu tăng dần thì mô hình cũ vẫn theo kịp.

Nhóm em kiểm tra bằng cách chạy bảy mô hình theo hai cách, chỉ khác nhau ở chỗ có hay không có baseline. Không có baseline thì retrain giúp giảm 0,063 pinball loss, rõ rệt. Có baseline thì không còn thấy lợi ích, con số là âm 0,010. Chênh lệch giữa hai cách là 0,073, cũng rõ rệt.

Nghĩa là phần việc của retrain trên tiểu cầu đã được baseline làm rồi.

Lưu ý là chưa thấy lợi ích, chứ nhóm em không nói là retrain vô ích.

## Slide 9: 4. Hồng cầu: có baseline rồi vẫn còn sai theo thứ, retrain sửa được

Slide này đặt hai loại cạnh nhau, cùng một chương trình chạy trên hai bộ dữ liệu. Số liệu hồng cầu bệnh viện chưa cho công bố nên cột đó em chỉ nêu kết luận, nhưng tiêu chuẩn kết luận giống hệt cột tiểu cầu.

Dòng đầu giống nhau: baseline đều làm giảm bớt lợi ích của retrain. Khác nhau từ dòng thứ hai: có baseline rồi mà retrain vẫn giúp hồng cầu rõ rệt. Phần được sửa là thứ trong tuần: chỉ cập nhật riêng phần này thôi đã có lợi ích rõ với hồng cầu, còn tiểu cầu thì không thấy.

Khi kiểm tra sai số theo nhóm feature thì kết quả cũng khớp: hồng cầu có báo về thứ trong tuần khi không retrain và hết báo sau khi retrain, còn tiểu cầu thì không báo lần nào.

Hai điều nhóm em chưa kết luận: nhịp trong tuần của hồng cầu đã đổi, hay là bản đầu học phần này chưa tốt. Và hai bộ dữ liệu đến từ hai bệnh viện khác nhau, nên không thể nói khác biệt là do loại chế phẩm máu.

## Slide 10: 5. Không phải cứ sai số tăng là retrain, phải xem sai ở đâu

Trước hết là phân biệt ba việc. Chỉnh khoảng thì giữ nguyên mô hình, chỉ sửa cận thấp và cận cao. Fine-tune giữ mô hình cũ rồi học thêm từ dữ liệu mới. Retrain là học lại từ đầu trên toàn bộ dữ liệu.

Cột cuối là khi nào dùng. Hiện tại hệ thống tự chỉnh khoảng mỗi đêm và retrain cả bảy mô hình theo lịch 90 ngày. Fine-tune là tùy chọn, chỉ cho LightGBM.

Cập nhật sớm khi quy luật nhu cầu thay đổi là đề xuất của nhóm em, chưa đưa vào hệ thống.

Nếu số liệu nhập sai thì phải sửa số liệu trước, vì retrain trên số sai chỉ làm mô hình tệ hơn.

Nếu được hỏi về thời gian: retrain LightGBM mất 0,09 giây, fine-tune 0,03 giây, nên thời gian không phải lý do để chọn.

## Slide 11: 5. Fine-tune chưa cho thấy tốt hơn retrain, nên mặc định vẫn là retrain

Bên trái là dữ liệu giả lập, nhu cầu theo thứ đổi 20%, tám ca. Hồi quy phân vị thì retrain giúp ở cả 8 ca. LightGBM thì retrain gần như không giúp, còn fine-tune giảm được 0,052, tốt hơn retrain ở 6 trên 8 ca. Nên khi quy luật thay đổi, mỗi loại mô hình hợp với một cách. Hồi quy phân vị không fine-tune được vì mỗi lần đều giải lại từ đầu. Tám ca này trùng nhau về thời gian nên nhóm em không làm kiểm định, chỉ xem là gợi ý.

Bên phải là dữ liệu thật. So riêng LightGBM thì fine-tune và retrain chênh 0,005. Chạy lại cả hệ thống năm 2019 thì pinball loss là 4,772 khi retrain và 4,784 khi bật fine-tune, chênh 0,3%. Cả hai khoảng tin cậy đều chứa 0 nên chưa thể nói cách nào hơn. Năm 2018 thì kết quả không đổi vì LightGBM không được chọn.

Vì vậy nhóm em để retrain làm mặc định, và giữ fine-tune là tùy chọn để hệ thống chạy được cả hai cách.

Nhóm em chưa thử việc fine-tune nhiều lần liên tiếp có làm mô hình quên quy luật cũ hay không.
