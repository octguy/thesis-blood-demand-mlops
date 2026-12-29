# BloodCast · 13 câu hỏi bảo vệ khóa luận

## Slide 1 — Hero metric

**Headline:**

MLOps giúp chặn lỗi trước khi dự báo

**On-Slide Content:**

```text
0
dự báo lệch khi nhóm
kiểm tra và sửa mỗi tối
Với cùng 60 lỗi, kiểm tra hằng tuần vẫn để 228 dự báo bị lệch.
Tiểu cầu, năm 2019
1
```

**Visual Spec:**

Nền than, số 0 màu đỏ ở bên trái. Bên phải là kết quả kiểm tra thủ công trên cùng 60 lần gây lỗi.

**Speaker Notes:**

Nhóm em đưa 60 lỗi thuộc năm loại vào dữ liệu tiểu cầu năm 2019. Khi chỉ kiểm tra thủ công mỗi tuần, một lỗi có thể ảnh hưởng nhiều ngày nên tổng cộng có 228 dự báo bị lệch. Khi hệ thống tự kiểm tra mỗi tối và có người sửa ngay, cả 60 lần thử đều không làm lệch dự báo. Trên dữ liệu đúng, hiệu chỉnh đưa độ phủ từ 72,3% lên 79,7% nhờ nới rộng khoảng, còn sai số trung vị chưa giảm rõ.

## Slide 2 — Asymmetric comparison

**Headline:**

Tác vụ đêm chạy riêng trên AWS

**On-Slide Content:**

```text
Web và API
ECS trên EC2
Dự báo đêm
Fargate
Thử tải cục bộ
Tác vụ đọc    P95    Yêu cầu/giây
1    5,55 ms    174
4    34,11 ms    172
Nhóm chưa đo sức tải trên AWS.
2
```

**Visual Spec:**

Bên trái ghi dịch vụ AWS. Bên phải là bảng thử tải cục bộ, chỉ tô đỏ độ trễ khi có bốn tác vụ đọc.

**Speaker Notes:**

Trang web chạy trên ECS dùng EC2, còn lịch EventBridge gọi Fargate lúc 20 giờ và dự phòng lúc 20 giờ 30. Hai bên dùng chung PostgreSQL trên RDS, còn nhóm em có thể tăng bộ nhớ riêng cho lúc học. Trên máy thử với SQLite và 732 ngày lịch sử, tăng từ một lên bốn tác vụ đọc khiến độ trễ P95 tăng hơn sáu lần trong khi thông lượng gần như giữ nguyên. Nhóm chưa đo được số người dùng đồng thời trên AWS.

## Slide 3 — Asymmetric product screenshot

**Headline:**

Dự báo tăng, ứng dụng nhắc kiểm tra kho

**On-Slide Content:**

```text
10 túi
là mức thiếu dự kiến nếu nhu cầu đạt 90 túi.
Mô phỏng điều phối
Xác nhận giả định có 80 túi
Cân nhắc vận động hiến tiểu cầu
Không gửi lời mời.
3
```

**Visual Spec:**

Dùng ảnh giao diện BloodCast ngày 12/10/2019, cắt lấy phần xác nhận 80 túi và gợi ý vận động hiến, chuyển sang thang xám. Đặt mức thiếu giả định bên trái.

**Speaker Notes:**

Ngày 12 tháng 10, mô hình dự báo 90 túi tiểu cầu, tăng 32,4% so với cùng thứ tuần trước. Mức tăng này vượt ngưỡng minh họa 20%, nên em nhập và xác nhận nguồn cung giả định 80 túi. Điều phối viên cần kiểm tra tồn kho, hạn dùng và lịch nhận trước khi cân nhắc vận động hiến. Nếu có 100 túi thì chỉ cần theo dõi vì cận trên là 108 túi, và ứng dụng không gửi lời mời.

## Slide 4 — Column chart

**Headline:**

Sai số dự báo thuê xe giảm một nửa

**On-Slide Content:**

```text
Sai số tuyệt đối trung bình, lượt thuê xe/ngày
Giữ mô hình    1726
Học lại mỗi 28 ngày    858
50,3%
mức giảm sai số
UCI Bike Sharing, 2012
4
```

**Visual Spec:**

Biểu đồ cột từ mốc 0 so sánh MAE của mô hình cố định và bản học lại. Tô đỏ cột 858, đặt tỷ lệ giảm ở bên phải.

**Speaker Notes:**

Nhóm em dùng lại quy trình dự báo cho dữ liệu thuê xe đạp của UCI, học trên năm 2011 rồi chấm 366 ngày năm 2012. Nhu cầu trung bình tăng từ 3.406 lên 5.600 lượt mỗi ngày. Chỉ nới khoảng vẫn giữ nguyên sai số trung vị, còn học lại mỗi 28 ngày giúp giảm sai số tuyệt đối trung bình từ 1.726 xuống 858 lượt. Kết quả này cho thấy nhóm có thể dùng lại phần dự báo trên một chuỗi ngoài ngành.

## Slide 5 — Line chart

**Headline:**

Tập học mở rộng sau mỗi 90 ngày

**On-Slide Content:**

```text
Tiểu cầu trên Zenodo, nhãn đầu tiên ngày 30/01/2016.
Số ngày có nhãn tại từng lần học năm 2019
01/01    1067
01/04    1156
30/06    1246
28/09    1336
27/12    1426
5
```

**Visual Spec:**

Biểu đồ đường có năm điểm cách nhau 90 ngày. Nhãn mỗi điểm là số ngày có nhu cầu thực trước lần học đó.

**Speaker Notes:**

Nhóm em cộng nhu cầu tiểu cầu cấp cứu và thường trong bộ dữ liệu công khai trên Zenodo. Dữ liệu bắt đầu từ ngày 1 tháng 1 năm 2016, nhưng 29 ngày đầu chỉ dùng để tạo biến trễ nên nhãn đầu tiên là ngày 30 tháng 1. Đầu năm 2019 có 1.067 nhãn và đến lần học ngày 27 tháng 12 có 1.426 nhãn, tính đến hết ngày hôm trước. Nhóm loại ngày 1 tháng 3 năm 2019 vì thiếu số thực.

## Slide 6 — Two-column comparison

**Headline:**

Cửa sổ 337 ngày làm tăng sai số

**On-Slide Content:**

```text
Mức giảm pinball khi dùng toàn bộ lịch sử tiểu cầu
0,101
so với cửa sổ 337 ngày
KTC 95%  [0,056 đến 0,148]
0,012
so với giữ nguyên mô hình
KTC 95%  [−0,022 đến 0,043]
6
```

**Visual Spec:**

Hai mức giảm pinball cùng thang chữ. Tô đỏ 0,101, giữ 0,012 màu than và đặt khoảng tin cậy dưới từng số.

**Speaker Notes:**

Nhóm em so sánh trên 729 ngày tiểu cầu, lấy trung bình qua bảy mô hình khởi đầu. Hai bản cùng học lại mỗi 90 ngày, nhưng bản giữ toàn bộ lịch sử có điểm pinball thấp hơn bản chỉ dùng 337 ngày gần nhất. Khi so với bản giữ nguyên mô hình, khoảng tin cậy lại chứa 0. Như vậy, nếu đã học lại thì nên giữ cả lịch sử, còn lợi ích của việc học lại định kỳ vẫn chưa rõ.

## Slide 7 — Product screenshot

**Headline:**

Tổng 30 ngày đã gồm tuần đầu

**On-Slide Content:**

```text
7 ngày tới
12/10/2019 – 18/10/2019
555 túi
Khoảng tham khảo cho tổng
442 túi – 668 túi
30 ngày tới
12/10/2019 – 10/11/2019
2.372 túi
Khoảng tham khảo cho tổng
2.058 túi – 2.686 túi
7
```

**Visual Spec:**

Dùng nguyên ảnh hai kỳ dự báo của BloodCast, không dựng lại thẻ. Giữ cả ngày bắt đầu, tổng nhu cầu và khoảng tham khảo.

**Speaker Notes:**

Tối ngày 11 tháng 10, mô hình dự báo ngày mai cần 90 túi tiểu cầu. Từ ngày thứ hai, nhóm em dùng trung bình cùng thứ trong tám tuần trước. Tổng 30 ngày đã gồm cả 555 túi của tuần đầu nên người dùng không cộng hai con số này. Nhóm tính khoảng cho mỗi kỳ từ ít nhất 60 sai số tổng đã biết, vì sai số từng ngày có thể bù nhau.

## Slide 8 — Threshold comparison

**Headline:**

Chỉ mức nền 90 ngày vượt hai ngưỡng

**On-Slide Content:**

```text
Biến    KS ≥ 0,40    Độ nhạy ≥ 0,5 túi
Mức nền 90 ngày    1,000    9,390
Nhiệt độ thấp nhất    0,607    0,075
Nhiệt độ cao nhất    0,429    0,000
Độ lệch trung bình 7 ngày    0,321    1,374
8
```

**Visual Spec:**

Bảng ba cột từ phép thử ngày 28/10/2019. Ghi hai ngưỡng ngay trong tiêu đề cột và chỉ tô đỏ hàng mức nền.

**Speaker Notes:**

Nhóm em so 28 ngày gần nhất với 28 ngày cách đó 52 tuần, rồi thay riêng từng biến bằng giá trị cùng thứ năm trước. Khoảng cách KS đo mức dịch chuyển của phân phối, còn độ nhạy cho biết dự báo đổi bao nhiêu túi khi thay biến đó. Tối ngày 28 tháng 10 năm 2019, mức nền tăng từ 68,45 lên 77,84 túi và vượt cả hai ngưỡng. Nhiệt độ thay đổi khá nhiều nhưng dự báo hầu như không đổi.

## Slide 9 — Hero metric

**Headline:**

Đầu vào đổi chưa đủ để thay mô hình

**On-Slide Content:**

```text
1/6
bản thử thắng sau 28 ngày.
Học thử khi biến vượt hai ngưỡng hai tuần liền và sai số tăng trên 10%.
Bản này thua trong 31 ngày tiếp theo.
9
```

**Visual Spec:**

Số 1/6 chiếm phần trái. Bên phải nêu điều kiện học thử và kết quả sau 28 ngày. Giữ nền than như trang mở đầu.

**Speaker Notes:**

Trong chế độ thử nghiệm, cùng một biến phải vượt cả hai ngưỡng hai tuần liên tiếp và điểm pinball 28 ngày phải tăng hơn 10%. Khi đủ dữ liệu của cùng phiên bản và không vướng lịch học, hệ thống mới mở lượt thử. Chỉ một trong sáu bản học lại thắng sau 28 ngày, rồi chính bản đó có điểm pinball cao hơn bản cũ 0,054 trong 31 ngày tiếp theo. Vì vậy, nhóm em chỉ dùng tín hiệu này để đề nghị xem xét và chưa bật mặc định.

## Slide 10 — Decision comparison

**Headline:**

Đổi loại mô hình cần 28 ngày đối chiếu

**On-Slide Content:**

```text
Học lại cùng loại
Cứ 90 ngày, bản mới có thể dùng ngay nếu đạt kiểm tra.
Đổi loại mô hình
Ứng viên phải có pinball thấp hơn sau 28 ngày chạy song song.
10
```

**Visual Spec:**

Hai dòng lớn tách lịch học lại cùng loại khỏi quy tắc thay loại mô hình. Tô đỏ nhãn Đổi loại mô hình.

**Speaker Notes:**

Cứ 90 ngày, hệ thống học lại từ đầu và có thể dùng ngay nếu dự báo hợp lệ và chênh lệch trung bình không vượt khoảng 2,6 túi. Nếu nhu cầu vượt cận trên ít nhất 7 lần trong 28 ngày có số thực, hệ thống kiểm tra điều kiện để so bảy mô hình. Nhóm chỉ đổi mô hình nếu ứng viên có điểm pinball trước hiệu chỉnh thấp hơn trên 28 ngày chạy song song đã có số thực. Nếu hai bản hòa, hệ thống giữ nguyên bản cũ.

## Slide 11 — Evidence and interpretation

**Headline:**

Học lại giảm rõ sai số dự báo hồng cầu

**On-Slide Content:**

```text
Mức giảm pinball trên tiểu cầu
Dự báo trực tiếp    0,068
Dự báo phần lệch    −0,008
Mức nền 90 ngày giúp dự báo tiểu cầu tự cập nhật.
Chưa rõ nguyên nhân khác biệt.
11
```

**Visual Spec:**

Bên trái ghi mức giảm pinball trên tiểu cầu sau hiệu chỉnh. Bên phải dành cho kết quả định tính về hồng cầu.

**Speaker Notes:**

Trên tiểu cầu, nhóm em cộng phần lệch dự báo vào trung bình 90 ngày mới nhất nên dự báo vẫn theo được một phần biến động dù hệ số giữ nguyên. Khi dự báo trực tiếp, học lại giảm điểm pinball 0,068, còn khi dự báo phần lệch thì mức giảm không rõ vì khoảng tin cậy chứa 0. Trên hồng cầu, học lại vẫn giảm rõ pinball sau hiệu chỉnh, còn lợi ích thêm về độ phủ chưa rõ. Nhóm cần lặp lại phép thử trên hồng cầu trước khi kết luận mức nền giải thích được bao nhiêu khác biệt.

## Slide 12 — Two-column comparison

**Headline:**

Tinh chỉnh giữ lại trọng số đã học

**On-Slide Content:**

```text
Huấn luyện lại
Học từ đầu
Dùng toàn bộ lịch sử hoặc
337 ngày gần nhất.
Tinh chỉnh LSTM
Học tiếp
Cập nhật trọng số trên
89 hoặc 90 nhãn mới.
12
```

**Visual Spec:**

Đặt hai cách khởi tạo cạnh nhau, nhấn vào cụm Học tiếp. Không dùng hình minh họa.

**Speaker Notes:**

Khi học lại, nhóm em khởi tạo mô hình mới dù giữ nguyên loại mô hình và siêu tham số. Bảy mô hình đang vận hành đều làm như vậy. Riêng với LSTM, nhóm thử giữ trọng số và thang chuẩn hóa, rồi học tiếp 10 vòng trên 89 hoặc 90 nhãn mới thay vì học lại từ đầu 19 vòng. Cập nhật mức nền và hiệu chỉnh khoảng dự báo đều giữ nguyên trọng số.

## Slide 13 — Closing decision

**Headline:**

Sai số tăng kéo dài, nhóm thử học lại

**On-Slide Content:**

```text
Nếu khoảng dự báo quá hẹp,
hãy chỉnh hai cận trước.
Khi chi phí học cao, thử tinh chỉnh nếu mô hình hỗ trợ học tiếp.
13
```

**Visual Spec:**

Kết thúc bằng quyết định đối với sai số kéo dài. Dùng nền than, nhấn bước chỉnh khoảng và để trống phần giữa.

**Speaker Notes:**

Nếu chỉ độ phủ giảm do khoảng quá hẹp, nhóm em thử chỉnh hai cận rồi kiểm tra lại độ rộng. Nếu dữ liệu đúng mà sai số vẫn tăng kéo dài, nhóm so bản học lại với bản đang dùng trên cùng các ngày mới. Khi chi phí học cao và mô hình hỗ trợ học tiếp, nhóm thử thêm tinh chỉnh rồi kiểm tra cả giai đoạn cũ. Với LSTM, thời gian học trung vị giảm từ 1,216 xuống 0,062 giây, nhưng năm 2019 lại có thêm bốn ngày vượt cận trên.
