# BloodCast · 13 câu hỏi bảo vệ khóa luận

## Slide 1 — Hero metric

**Headline:**

Kết hợp hai cách giảm số dự báo lệch

**On-Slide Content:**

```text
47
dự báo lệch khi kết hợp cả hai cách
Tiểu cầu, 2019
Chỉ đối chiếu mỗi thứ Hai
190 dự báo lệch
Chỉ sửa ngay khi có cảnh báo
88 dự báo lệch
1
```

**Visual Spec:**

Nhấn 47 trên nền than. Bên phải đối chiếu với hai cách chỉ kiểm tra thủ công hoặc chỉ kiểm tra tự động trên cùng 48 lần thử.

**Speaker Notes:**

Nhóm em thử riêng 48 lỗi trên dữ liệu tiểu cầu năm 2019 và đếm số dự báo Huber thay đổi trong bảy ngày sau mỗi lỗi. Hệ thống báo ngay 35 lỗi nhưng bỏ sót cả 12 lần nhập cao hơn 30%, nên nhóm giả định có người đối chiếu vào thứ Hai và sửa hết lỗi còn lại. Nếu chỉ dựa vào cảnh báo và chờ đến thứ Hai mới sửa, ngoài 88 dự báo bị lệch còn thiếu 143 lượt dự báo. Trong nghiên cứu chính, nhóm thử 60 lỗi thuộc năm loại và thấy số dự báo lệch giảm từ 228 xuống 0 khi có người sửa ngay.

## Slide 2 — Asymmetric comparison

**Headline:**

Trên AWS, web và dự báo chạy riêng

**On-Slide Content:**

```text
Web/API
ECS trên EC2
Dự báo đêm
Fargate
Kiểm thử tải với SQLite
Request đồng thời    P95 latency    Throughput
1    5,55 ms    174 req/s
4    34,11 ms    172 req/s
Chưa đo trên AWS.
2
```

**Visual Spec:**

Bên trái là hai dịch vụ trên AWS. Bảng bên phải chỉ trình bày kiểm thử tải trên máy cục bộ với SQLite. Nhấn mức 34,11 ms.

**Speaker Notes:**

Trên AWS, nhóm em có thể tăng tài nguyên cho Fargate khi huấn luyện mà không phải thay cấu hình máy chạy web. Khi tăng từ một lên bốn request đồng thời, P95 latency tăng hơn sáu lần nhưng throughput gần như giữ nguyên. Trong ba lần diễn tập trên bản sao, từ lúc bắt đầu đến khi có lại dự báo mất khoảng 15 phút, phần lớn để chờ hết hạn khóa. Sau khi người vận hành gọi lại, dự báo khớp sau 16,6 đến 22,1 giây, còn thời gian phục hồi trên AWS chưa được đo.

## Slide 3 — Asymmetric product screenshot

**Headline:**

Dự báo tăng, ứng dụng nhắc kiểm tra kho

**On-Slide Content:**

```text
10 túi
thiếu so với dự báo
90 túi tiểu cầu.
Nguồn cung giả định
80
Xác nhận giả định có 80 túi
Cân nhắc vận động hiến tiểu cầu
Không gửi lời mời.
3
```

**Visual Spec:**

Bên trái ghi lượng tiểu cầu dự kiến còn thiếu. Bên phải là ảnh chụp ô nhập và xác nhận của BloodCast ở độ phân giải 4×. Đặt gợi ý bên dưới ảnh.

**Speaker Notes:**

Ngày 12 tháng 10, mô hình dự báo cần 90 túi tiểu cầu, tăng 32,4% so với cùng thứ tuần trước. Mức tăng vượt ngưỡng minh họa 20%, nên em nhập nguồn cung giả định là 80 túi và xác nhận. Ứng dụng gợi ý cân nhắc vận động hiến tiểu cầu sau khi kiểm tra tồn kho, hạn dùng và lịch nhận. Nếu em đổi thành 100 túi, ứng dụng chỉ nhắc theo dõi vì khi đó đã đủ cho mức dự kiến, nhưng vẫn thấp hơn cận trên 108 túi.

## Slide 4 — Column chart

**Headline:**

MAE dự báo lượt thuê xe giảm một nửa

**On-Slide Content:**

```text
MAE theo số lượt thuê xe mỗi ngày
Giữ nguyên mô hình    1.726
Huấn luyện lại mỗi 28 ngày    858
50,3%
mức giảm MAE
UCI Bike Sharing, 2012
4
```

**Visual Spec:**

Hai cột cùng gốc 0 thể hiện MAE trên dữ liệu thuê xe đạp. Tô đỏ cột 858 và đặt tỷ lệ giảm bên phải.

**Speaker Notes:**

Nhóm em huấn luyện Gradient Boosting trên dữ liệu thuê xe năm 2011 rồi dự báo từng ngày trong năm 2012, khi mức trung bình tăng từ 3.406 lên 5.600 lượt mỗi ngày. Chỉ hiệu chỉnh khoảng dự báo thì MAE vẫn là 1.726 lượt, còn huấn luyện lại mỗi 28 ngày đưa con số này xuống 858. Trong thử nghiệm riêng với Huber, nhóm dùng cùng bốn loại lỗi như với tiểu cầu và hệ thống phát hiện 36 trên 48 lỗi của dữ liệu thuê xe. Với kiểm tra thủ công mỗi tuần, có 164 dự báo bị lệch, chỉ sửa ngay theo cảnh báo còn 84, kết hợp hai cách còn 41.

## Slide 5 — Line chart

**Headline:**

Tập huấn luyện mở rộng sau mỗi 90 ngày

**On-Slide Content:**

```text
Tiểu cầu trên Zenodo, từ 30/01/2016 đến trước ngày huấn luyện.
Số ngày có dữ liệu thực tế trong từng lần huấn luyện năm 2019
01/01    1.067
01/04    1.156
30/06    1.246
28/09    1.336
27/12    1.426
5
```

**Visual Spec:**

Đường biểu diễn số ngày có dữ liệu thực tế trong tập huấn luyện tại năm mốc năm 2019, cách nhau 90 ngày. Trục đứng bắt đầu từ 0.

**Speaker Notes:**

Nhóm em dùng dữ liệu công khai trên Zenodo, cộng số túi tiểu cầu dùng cho cấp cứu và điều trị thường mỗi ngày. Dữ liệu bắt đầu từ ngày 1 tháng 1 năm 2016, nhưng nhóm cần 29 ngày đầu để tạo đặc trưng nên nhãn đầu tiên là ngày 30 tháng 1. Cứ 90 ngày, nhóm giữ lại toàn bộ lịch sử và thêm dữ liệu thực tế đến hết hôm trước, cách này gọi là Expanding window. Từ đầu đến cuối năm 2019, tập huấn luyện tăng từ 1.067 lên 1.426 ngày sau khi loại ngày 1 tháng 3 vì thiếu dữ liệu thực tế.

## Slide 6 — Two-column comparison

**Headline:**

Chỉ giữ 337 ngày làm tăng sai số

**On-Slide Content:**

```text
Tiểu cầu · Mức giảm Pinball loss khi giữ cả lịch sử
0,101
so với 337 ngày gần nhất
Khoảng tin cậy 95%  [0,056–0,148]
0,012
so với giữ nguyên mô hình
Khoảng tin cậy 95%  [−0,022–0,043]
6
```

**Visual Spec:**

So sánh cùng một phương án với hai mốc. Nhấn mức giảm 0,101 bên trái. Khoảng tin cậy bên phải chứa 0.

**Speaker Notes:**

Với dự báo một ngày, nhóm em so sánh Pinball loss trên 729 ngày có dữ liệu thực tế, lấy trung bình qua bảy mô hình khởi đầu. Khi cùng huấn luyện lại mỗi 90 ngày, giữ cả lịch sử giúp giảm 0,101 túi so với Rolling window chỉ giữ 337 ngày gần nhất. So với giữ nguyên mô hình, khoảng tin cậy lại chứa 0, nên chưa đủ bằng chứng để khuyên huấn luyện lại định kỳ. Riêng dự báo 7 ngày, cùng bộ đặc trưng và cùng lịch huấn luyện lại Huber mỗi 90 ngày, MAE là 70,28 túi khi dùng cả lịch sử, còn với 90, 180, 337 và 365 ngày gần nhất thì lần lượt là 74,57, 72,32, 70,57 và 71,24 túi.

## Slide 7 — Product screenshot

**Headline:**

Tổng 30 ngày đã tính cả tuần đầu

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

Ảnh giao diện hai tầm dự báo bắt đầu cùng ngày 12/10/2019. Giữ nguyên tổng số túi, ngày kết thúc và khoảng dự báo của mỗi tầm.

**Speaker Notes:**

Đây là giao diện mặc định, nơi điều phối viên xem dự báo ngày mai, 7 ngày và 30 ngày. Ngày mai dự kiến cần 90 túi, còn từ ngày thứ hai nhóm em dùng trung bình cùng thứ trong tám tuần gần nhất. Cả hai mốc đều bắt đầu ngày 12 tháng 10, nên 2.372 túi đã bao gồm 555 túi của tuần đầu. Nhóm tính khoảng dự báo riêng cho từng tầm từ ít nhất 60 sai số của tổng nhu cầu, vì sai số giữa các ngày có thể bù nhau.

## Slide 8 — Threshold comparison

**Headline:**

Mức nền vượt hai ngưỡng

**On-Slide Content:**

```text
Đặc trưng    Thống kê KS ≥0,40    Độ nhạy theo đặc trưng ≥0,5 túi
Trung bình trượt 90 ngày    1,000    9,390
Nhiệt độ thấp nhất    0,607    0,075
Nhiệt độ cao nhất    0,429    0,000
Phần dư (TB 7 ngày)    0,321    1,374
8
```

**Visual Spec:**

Bảng so sánh ngày 28/10/2019. Chỉ tô đỏ hàng vượt cả ngưỡng thay đổi phân phối và ngưỡng độ nhạy theo đặc trưng.

**Speaker Notes:**

Để phát hiện Feature drift, tức sự thay đổi phân phối của đặc trưng, nhóm em so 28 ngày gần nhất với 28 ngày cách đó 52 tuần. Thống kê KS đo khoảng cách lớn nhất giữa hai phân phối tích lũy, còn độ nhạy theo đặc trưng cho biết dự báo thay đổi bao nhiêu túi khi thay riêng đầu vào đó. Ngày 28 tháng 10 năm 2019, trung bình trượt 90 ngày tăng từ 68,45 lên 77,84 túi và vượt cả hai ngưỡng. Nhiệt độ cũng thay đổi nhiều, nhưng hầu như không làm thay đổi dự báo.

## Slide 9 — Hero metric

**Headline:**

Feature drift chưa đủ để đổi mô hình

**On-Slide Content:**

```text
1/6
Challenger vượt Champion
sau 28 ngày.
31 ngày tiếp theo, chính Challenger đó lại dự báo kém hơn.
Thử nghiệm khi cùng đặc trưng vượt ngưỡng hai tuần liền và Pinball loss tăng trên 10%.
9
```

**Visual Spec:**

Số 1/6 bên trái là kết quả 28 ngày đầu. Nhấn kết quả đảo chiều trong 31 ngày tiếp theo. Điều kiện mở thử nghiệm đặt dưới kết quả.

**Speaker Notes:**

Trong thử nghiệm Feature drift, cùng một đặc trưng phải vượt cả hai ngưỡng hai tuần liên tiếp và Pinball loss trong 28 ngày phải tăng hơn 10% so với lúc khởi động. Trong sáu thử nghiệm, chỉ một Challenger dự báo tốt hơn Champion sau 28 ngày, nhưng 31 ngày sau đó Pinball loss của Challenger lại cao hơn 0,054 túi. Trong thử nghiệm riêng với Huber, khi nhóm thay đổi nhu cầu, sai số khiến hệ thống xét lại mô hình ở 5 trong 9 lượt trên tiểu cầu và 8 trong 9 lượt trên dữ liệu thuê xe. Ngay cả khi không can thiệp, hệ thống vẫn xét lại ở 2 trong 3 lượt trên mỗi chuỗi, nên chỉ dựa vào sai số thì chưa biết nhu cầu đã đổi hay chưa.

## Slide 10 — Paired MAE comparison

**Headline:**

Sau 57 kỳ, Challenger không còn dẫn đầu

**On-Slide Content:**

```text
MAE (túi/tuần)    Sau 36 kỳ    Sau 57 kỳ
Champion    37,25    49,11
Huber định kỳ    36,92    47,98
Challenger    36,72    48,12
Quyết định    Theo dõi thêm    Loại
Cả 1.022 dự báo trùng với phương án một Challenger.
10
```

**Visual Spec:**

So sánh MAE của cùng một Challenger với hai đối chứng ở hai lần đánh giá. Tô đỏ kết quả của Challenger để thấy thứ hạng thay đổi.

**Speaker Notes:**

Ngày 17 tháng 8, nhóm em thử song song năm Challenger cho tầm 7 ngày, trong đó có một bản Huber xếp thứ 12 khi kiểm tra trên dữ liệu quá khứ. Sau 36 kỳ, bản này có MAE thấp hơn cả hai đối chứng, nhưng chỉ hơn Huber định kỳ 0,53%, chưa đạt ngưỡng giảm trên 1%. Nhóm theo dõi thêm 21 kỳ và tính lại trên cả 57 kỳ thì bản này đã kém Huber định kỳ. Trên 352 kỳ cả năm, MAE là 77,04 túi nếu chỉ so với Champion, 71,74 túi khi dùng hai đối chứng dù thử một hay tối đa năm Challenger, còn riêng Huber định kỳ là 70,28 túi.

## Slide 11 — Evidence and interpretation

**Headline:**

Hiệu quả huấn luyện lại tùy từng chuỗi

**On-Slide Content:**

```text
Tiểu cầu
Mức giảm Pinball loss
Dự báo trực tiếp    0,068
Dự báo phần dư    −0,008
Hồng cầu
Pinball loss vẫn giảm rõ sau hiệu chỉnh.
Chưa rõ nguyên nhân khác biệt giữa hai chuỗi.
11
```

**Visual Spec:**

Bên trái so sánh hai cách dự báo tiểu cầu. Bên phải ghi kết quả định tính trên hồng cầu. Câu cuối nêu giới hạn khi giải thích khác biệt.

**Speaker Notes:**

Với tiểu cầu, nhóm em dự báo phần dư, tức phần chênh lệch so với baseline là trung bình trượt 90 ngày. Mỗi tối, nhóm cộng lại mức trung bình mới nên dự báo đã theo được một phần biến động dù trọng số mô hình vẫn giữ nguyên. Khi dự báo trực tiếp, huấn luyện lại giúp giảm Pinball loss 0,068 túi, còn khi dự báo phần dư thì khoảng tin cậy chứa 0. Với hồng cầu, huấn luyện lại vẫn giúp giảm rõ Pinball loss sau hiệu chỉnh khoảng dự báo, nhưng cần lặp lại cùng thử nghiệm để biết mức nền giải thích được bao nhiêu khác biệt.

## Slide 12 — Two-column comparison

**Headline:**

Fine-tuning giữ lại trọng số mô hình

**On-Slide Content:**

```text
Huấn luyện lại
Từ đầu
LSTM chạy 19 vòng với toàn bộ
lịch sử hoặc 337 ngày gần nhất.
Fine-tuning
Học tiếp
LSTM chạy 10 vòng với
89 hoặc 90 nhãn mới.
12
```

**Visual Spec:**

Hai cột so sánh cách khởi tạo và dữ liệu dùng trong thử nghiệm LSTM. Nhấn phần trọng số mô hình được giữ lại khi Fine-tuning.

**Speaker Notes:**

Điểm khác nhau nằm ở lúc bắt đầu huấn luyện, kể cả khi nhóm em dùng cùng loại mô hình và cùng siêu tham số. Cả bảy mô hình trong nghiên cứu một ngày đều huấn luyện lại từ đầu. Trong thử nghiệm riêng với LSTM, nhóm huấn luyện lại 19 vòng hoặc giữ trọng số mô hình và thang chuẩn hóa rồi Fine-tuning 10 vòng với 89 hoặc 90 nhãn mới. Trong ba pipeline, chỉ Huber hỗ trợ Fine-tuning bằng cách cập nhật trọng số mô hình theo dữ liệu mới, nhưng chưa bản Fine-tuning nào đủ điều kiện chạy song song.

## Slide 13 — Closing decision

**Headline:**

Nhóm chọn cách cập nhật theo từng dấu hiệu

**On-Slide Content:**

```text
Khoảng dự báo quá hẹp
Hiệu chỉnh hai cận
Sai số tăng kéo dài
Thử huấn luyện lại
Chi phí huấn luyện cao
Thử Fine-tuning nếu mô hình
hỗ trợ học tiếp
13
```

**Visual Spec:**

Ba hàng thẳng cột trên nền than. Mỗi dấu hiệu đi cùng một hành động. Nhấn huấn luyện lại khi sai số kéo dài.

**Speaker Notes:**

Khi dữ liệu đã đúng mà độ phủ thấp vì khoảng dự báo quá hẹp, nhóm em hiệu chỉnh hai cận rồi kiểm tra lại độ rộng. Nếu sai số của dự báo trung vị vẫn tăng kéo dài, nhóm so sánh mô hình huấn luyện lại với Champion trên cùng những ngày mới. Khi huấn luyện lại tốn kém và mô hình hỗ trợ học tiếp, nhóm thử thêm Fine-tuning rồi kiểm tra cả dữ liệu cũ lẫn mới. Với LSTM, thời gian huấn luyện trung vị giảm từ 1,216 xuống 0,062 giây mỗi mạng, nhưng năm 2019 lại có thêm bốn ngày vượt cận trên.
