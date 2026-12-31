# Lời nói cho slide trả lời câu hỏi

## Slide 1: Trả lời câu hỏi của hội đồng

Em xin trả lời năm câu hỏi thầy cô đã nêu ở buổi trước. Cuối bộ slide có thêm các bảng số liệu nếu thầy cô muốn xem kỹ hơn.

## Slide 2: 1. Mỗi lần train đều dùng toàn bộ dữ liệu từ đầu năm 2016

Dữ liệu là nhu cầu tiểu cầu công khai trên Zenodo, mã 14651033. Tệp gốc bắt đầu từ 01/01/2016, nhưng 29 ngày đầu dùng để tính feature nên dữ liệu train bắt đầu từ 30/01/2016. Cứ 90 ngày hệ thống retrain một lần, và lần nào cũng lấy hết dữ liệu có đến ngày hôm trước. Cách này gọi là expanding window.

Nhóm em có thử rolling window, tức là chỉ giữ 90, 180 hoặc 365 ngày gần nhất. Giữ 90 và 180 ngày thì sai số tăng rõ rệt. Giữ 365 ngày thì chỉ kém một chút, chưa đủ để kết luận.

Nhóm em chọn giữ toàn bộ vì dữ liệu chỉ có bốn năm, bỏ bớt thì những dịp hiếm như Tết chỉ còn rất ít hoặc không còn. Nếu sau này nhu cầu thay đổi hẳn thì nên thử lại mốc 365 ngày.

Nếu được hỏi về con số: đây là trung bình của hồi quy phân vị và LightGBM trên 729 ngày của 2018 và 2019.

## Slide 3: 2. Giao diện đã có dự báo tổng 7 ngày và 30 ngày

Trên giao diện, ngoài số của ngày mai thì người dùng xem được tổng 7 ngày và tổng 30 ngày, kèm khoảng thấp đến cao. Bản này đang chạy ở máy nhóm em, chưa đưa lên AWS.

Ngày mai lấy từ mô hình. Từ ngày thứ hai trở đi lấy trung bình cùng thứ trong 8 tuần gần nhất.

Nhóm em có thử train riêng một mô hình cho mỗi kỳ. Tính ba năm 2017 đến 2019 thì ở kỳ 30 ngày hai cách chỉ chênh nhau 2 túi, 209 so với 211. Ở kỳ 7 ngày, sai số của mô hình riêng có thấp hơn, nhưng chưa đủ bằng chứng để kết luận. Nên nhóm em giữ cách đơn giản, đỡ phải vận hành thêm mô hình.

Nếu được hỏi: khi tính sai số cho cách đang dùng, nhóm em dùng trung bình cùng thứ cho cả ngày đầu tiên, nên số này gần đúng với giao diện chứ không khớp hoàn toàn.

## Slide 4: 3. Feature trigger retrain: nhìn vào sai số, không chỉ nhìn drift

Câu này có hai phần. Phần một, feature nào thay đổi nhiều nhất: đó là trung bình 90 ngày, báo drift ở 92 trên 98 tuần kiểm tra. Nhưng tuần nào cũng có ít nhất một feature báo drift, nên nếu cứ thấy drift là retrain thì tuần nào cũng phải retrain.

Phần hai, nhóm em đổi cách hỏi: sai số của mô hình có còn phụ thuộc vào feature nào không. Nếu còn, nghĩa là mô hình chưa học được phần đó. Nhóm em xét ba nhóm: thứ trong tuần, nhu cầu gần đây và thời tiết.

Trên dữ liệu tiểu cầu thật, 82 lần kiểm tra không có lần nào báo. Khi giả lập nhu cầu theo thứ đổi 10% từ khoảng giữa năm thì bắt được 90% số năm, nhưng thường mất khoảng 91 ngày, nên nhóm em không nói là nó nhanh hơn lịch 90 ngày.

Điểm yếu là vẫn báo nhầm: 41% số năm không có gì đổi mà vẫn báo ít nhất một lần. Vì vậy cảnh báo chỉ gợi ý chạy so sánh bản cũ với bản retrain, không tự thay mô hình. Phần này đang ở mức nghiên cứu, chưa chạy hằng đêm.

## Slide 5: 4. Tiểu cầu đã có baseline tự cập nhật, hồng cầu vẫn sai theo thứ

Mô hình không dự báo thẳng số túi, mà dự báo phần chênh so với trung bình 90 ngày gần nhất. Đường đỏ là trung bình đó. Nó được tính lại mỗi đêm, nên khi nhu cầu tăng dần từ khoảng 60 lên hơn 90 túi mỗi ngày thì mô hình cũ vẫn theo kịp.

Nhóm em kiểm tra bằng cách bỏ baseline đi. Khi đó retrain giúp giảm 0,063 pinball loss. Có baseline thì không còn thấy lợi ích nữa.

Hồng cầu thì khác: có baseline rồi mà mô hình vẫn sai theo thứ trong tuần, và retrain sửa được đúng phần này. Có thể nhịp trong tuần đã đổi, cũng có thể bản đầu học chưa tốt, nhóm em chưa tách được hai khả năng này.

Hai chuỗi lấy từ hai bệnh viện khác nhau, nên nhóm em không kết luận là do loại chế phẩm máu. Số liệu hồng cầu thì bệnh viện chưa cho công bố nên em chỉ nêu kết quả bằng lời.

## Slide 6: 5. Mặc định là retrain, còn fine-tune là tùy chọn cho LightGBM

Retrain là học lại từ đầu trên toàn bộ dữ liệu. Fine-tune là giữ mô hình cũ rồi học thêm từ dữ liệu mới. Với LightGBM, hệ thống giữ các cây cũ và thêm 10 cây.

Bảng bên trái là cách nhóm em xử lý từng tình huống. Không phải cứ sai số tăng là retrain: số liệu sai thì sửa số liệu trước, khoảng dự báo lệch thì chỉnh khoảng.

Bên phải là thử nghiệm giả lập nhu cầu theo thứ đổi 20%, tám ca. Hồi quy phân vị nên retrain, tốt hơn giữ nguyên ở cả 8 ca. LightGBM thì retrain gần như không giúp, fine-tune tốt hơn retrain ở 6 trên 8 ca. Tám ca này trùng nhau về thời gian nên nhóm em không làm kiểm định, chỉ xem là gợi ý.

Khi chạy lại cả năm 2019 thì hai cách ra 4,772 và 4,784, chênh quá ít để nói cách nào hơn. Năm 2018 thì kết quả không đổi vì LightGBM không được chọn. Vì vậy nhóm em để retrain làm mặc định, và giữ fine-tune để hệ thống chạy được cả hai cách.

Nếu được hỏi về thời gian: retrain LightGBM mất 0,09 giây, fine-tune 0,03 giây, nên thời gian không phải lý do để chọn.

## Slide 7: Số liệu thêm: kiểm định cho câu 1, 4 và 5

Slide dự phòng. Khi nhóm em nói rõ rệt thì khoảng tin cậy không chứa 0 và p đã hiệu chỉnh nhỏ hơn 0,05. Các dòng còn lại là chưa đủ bằng chứng, không có nghĩa là hai cách bằng nhau.

Đây là phân tích thăm dò vì nhóm em đã xem dữ liệu các năm này từ trước.

Bảng đầy đủ nằm trong báo cáo năm câu hỏi.

## Slide 8: Số liệu thêm: sai số kỳ 30 ngày thay đổi nhiều theo năm

Slide dự phòng cho câu 2. Nếu chỉ nhìn năm 2019 thì mô hình riêng tốt nhất, nhưng năm 2017 và 2018 thì cách đang dùng lại tốt hơn mô hình riêng. Mỗi năm chỉ có khoảng 12 kỳ 30 ngày không trùng nhau, nên phải gộp cả ba năm mới so sánh được.

## Slide 9: Số liệu thêm: hai thử nghiệm giả lập cho câu 3 và câu 5

Slide dự phòng. Bảng trái: 400 năm giả lập cho mỗi mức, thay đổi bắt đầu trong khoảng giữa năm. Nếu thay đổi bắt đầu vào ngày bất kỳ thì với mức 10% chỉ kịp báo trong năm ở 57% số trường hợp.

Bảng phải: tám ca, so với việc giữ nguyên mô hình. Chưa thử việc fine-tune nhiều lần liên tiếp có làm mô hình quên quy luật cũ hay không.
