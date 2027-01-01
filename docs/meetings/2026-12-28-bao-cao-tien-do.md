# Dự báo nhu cầu tiểu cầu

*Ghi chép tiến độ của nhóm em · 28/12/2026*

Mỗi tối, hệ thống dự báo số túi tiểu cầu cần cho ngày mai. Nhóm em đã thử năm cách vận hành, từ kiểm tra thủ công hằng tuần đến tự học lại và đổi mô hình. Nếu chỉ được giữ một bước tự động, nhóm em sẽ giữ bước nào?

> **Nhóm em chọn kiểm tra số liệu mỗi tối và giữ nguyên mô hình.** Với chuỗi tiểu cầu tương tự dữ liệu công khai, nhóm em đề nghị thử cách này nếu bệnh viện có người xác nhận và sửa số liệu ngay trong tối.

## Một số 0 gõ thừa làm lệch 319 dự báo

Khi phát lại ngày 15/02/2018, nhóm em thử gõ 4 thành 40. Tổng hôm đó vẫn có vẻ hợp lý nên hệ thống cho qua. Với mô hình cố định, lỗi làm lệch **90 dự báo** rồi hết ảnh hưởng. Khi học lại, mô hình dùng luôn dòng sai đó. Ảnh hưởng kéo dài đến **319 dự báo**.

Trong thử nghiệm với năm loại lỗi, chuyển từ kiểm tra hằng tuần sang kiểm tra mỗi tối và xử lý ngay giúp giảm số dự báo bị lệch do nhập sai từ **304 xuống 90** năm 2018 và **228 xuống 0** năm 2019. Số 0 ở đây chỉ có nghĩa là kết quả trùng với lúc nhập đúng.

## Mô hình giữ nguyên, mức nền vẫn thay đổi

Nhóm em cập nhật trung bình 90 ngày mỗi tối. Mô hình chỉ cần dự báo ngày mai sẽ cao hay thấp hơn mức đó bao nhiêu. Khi đã làm vậy, **chưa thấy học lại định kỳ hay tự đổi mô hình giúp dự báo sát hơn rõ ràng**. Trên chuỗi hồng cầu nội bộ của một bệnh viện khác, huấn luyện lại giúp giảm sai số rõ ràng. Nhóm em cần đo lại trên từng chuỗi.

## Điều còn lấn cấn là khoảng dự báo quá hẹp

Nhóm em muốn số thật nằm giữa hai cận trong 80% số ngày. Năm 2019, cách nhóm em đề nghị chỉ đạt **72,3%**. Chỉnh hai cận theo sai số gần đây đưa tỷ lệ này lên **79,7%**, nhưng khoảng cũng rộng thêm gần 9 túi. Đây là phần nhóm em muốn thử lại đầu tiên trên dữ liệu mới.

## Vậy làm MLOps để làm gì?

Khi có sự cố, nhóm em có thể lần từ dự báo về đúng dữ liệu, mã nguồn và mô hình của đêm đó, rồi tính lại hoặc khôi phục. Trên AWS, nhóm em bật bản đầy đủ để trình diễn toàn bộ quy trình vận hành mô hình (MLOps). Nhóm em mới phát lại dữ liệu lịch sử, chưa đo tác động lên cấp phát hay tồn kho ở bệnh viện.

*Trang 2 giải thích cách nhóm em đi đến lựa chọn trên. Trang 3–4 là hai sơ đồ triển khai và chạy đêm. Trang 5 ghi những việc còn mở. Các bảng đối chiếu nằm ở phụ lục.*

---

## Vì sao nhóm em dừng ở bước kiểm tra mỗi tối?

Trên dữ liệu đúng, kiểm tra mỗi tuần và mỗi tối cho ra **cùng một dự báo**. Nếu chỉ nhìn bảng sai số, nhóm em sẽ bỏ qua lợi ích của việc phát hiện lỗi sớm. Vì thế nhóm em tách ba câu hỏi ra để thử.

### Nếu nhập sai, đến bao giờ mới có người sửa?

Mỗi tháng, nhóm em thử lần lượt năm lỗi trên cùng chuỗi. Nếu có người xử lý ngay, hệ thống có thể nhận số đúng trước khi phát dự báo. Khi nhóm em thử để người trực chờ đến thứ Hai mới xử lý, hai bản có học lại đều ngừng phát dự báo trong lúc chờ. Cộng 12 lần thử cho mỗi loại lỗi năm 2019, mỗi bản **thiếu 48 dự báo** cho từng loại lỗi.

Điều nhóm em cần hỏi bệnh viện trước tiên là ai có thể xác nhận số liệu buổi tối. Nếu nhân viên đã kiểm tra mỗi tối, phần lợi của tự động hóa cũng nhỏ đi.

### Nếu giữ nguyên dự báo ở giữa và chỉ chỉnh hai cận thì sao?

Nhóm em dùng 56 sai số gần nhất để chỉnh khoảng. Trên 364 ngày có số thật năm 2019, người xem nhận được cùng một con số ở giữa nhưng thấy hai khoảng khác nhau.

| Năm 2019 | Giữ hai cận gốc | Chỉnh hai cận |
|---|---:|---:|
| Tỷ lệ ngày nằm trong khoảng (độ phủ) | 72,3% | **79,7%** |
| Số ngày vượt cận trên | 54 | **39** |
| Độ rộng trung bình, túi | 36,9 | **45,7** |
| Sai số tuyệt đối trung bình của mức giữa, túi | 14,35 | 14,35 |

**Ít hơn 15 ngày vượt cận trên, đổi lại khoảng rộng thêm 8,8 túi.** Mở rộng khoảng có thể làm hai cận xa số thật hơn. Nhóm em đã đặt tiêu chí chọn theo điểm phạt cho cả ba mức (pinball, càng thấp càng tốt). Trên hai năm dùng để chọn, 2017–2018, chỉnh khoảng làm điểm này xấu đi rõ ràng. Vì vậy nhóm em giữ khuyến nghị và ghi riêng điểm yếu về độ phủ.

### Nếu cho mô hình học lại thì sao?

Nhu cầu trung bình tăng từ 72,1 túi/ngày năm 2018 lên 82,6 năm 2019. Nhóm em cho hai mô hình học lại mỗi 90 ngày và đo điểm phạt trước khi chỉnh khoảng.

- **Dự báo thẳng** thì học lại giúp giảm điểm phạt rõ ràng.
- **Dự báo phần lệch so với trung bình 90 ngày** thì chưa thấy lợi ích rõ. Mức nền đã tự dịch chuyển mỗi tối dù hệ số mô hình vẫn giữ nguyên.

Chênh lệch giữa hai mức lợi này là kết quả duy nhất trong sáu phép so chính còn rõ sau khi tính đến việc thử nhiều lần.

**Nếu bật tất cả chức năng?** Năm 2019, điểm phạt của bản đầy đủ là 4,772, của bản chỉ kiểm tra mỗi tối là 4,777. Chênh lệch quá nhỏ để kết luận từ dữ liệu này. Lần chuyển sang Lasso cho điểm tốt hơn 2,0% lúc chạy thử nhưng kém 0,7% trong 90 ngày sau. Nhóm em vì thế vẫn muốn theo dõi cả những gì xảy ra sau khi đổi.

---

## Từ lúc gửi mã đến lúc AWS chạy bản mới

Ngày 27/12, một thay đổi của ứng dụng tự lên AWS sau khi gộp mã khoảng **20 phút**. Các trang gián đoạn khoảng **2 phút** vì nhóm em chỉ dùng một máy phục vụ các trang. Sơ đồ dưới đây tách phần kiểm tra và phát hành (CI) khỏi năm bước triển khai (CD).

![Từ kiểm tra mã trên GitHub Actions đến triển khai ứng dụng trên AWS](../figures/bao-cao-2026-12-28/ci-cd.svg)

**Chỗ dễ nhầm nhất là lịch chạy.** Bản ứng dụng có thể đã lên AWS trong khi lịch gọi vẫn giữ nguyên. Lịch được áp dụng riêng bằng Terraform. Từ ngày 28/12, AWS gọi dự phòng lúc 20:30 và bỏ qua nếu đã ghi dự báo. Nhóm em mới thử tình huống triển khai lỗi và quay về ảnh cũ bằng lệnh mô phỏng.

---

## Một đêm chạy trên AWS quyết định những gì?

Nhóm em chọn bản đầy đủ ngày 27/12, sau khi đã xem kết quả 2019. Trong năm cách, chỉ bản này trình diễn đủ các bước của hệ thống MLOps. Việc chọn để trình diễn không dựa trên ưu thế về độ chính xác.

![Cây quyết định khi phát lại một đêm với đầy đủ chức năng](../figures/bao-cao-2026-12-28/vong-dem.svg)

*Bước 2 kiểm tra thêm số đến muộn, số vừa sửa và tổng dưới 1/5 mức thường. Trong nghiên cứu, nhóm em chỉ xét tổng bằng 0 hoặc trên 5 lần mức thường ở ngày mới nhất.*

---

## Đến 28/12, nhóm em còn cần kiểm chứng điều gì?

**Bản trình diễn đã chạy trên AWS.** Lúc 17:50 giờ Việt Nam ngày 28/12, bản có kiểm tra tổng thấp và tuần thiếu đã lên AWS. Dịch vụ và bốn cảnh báo đều bình thường. Tối 28/12, AWS đã phát hành dự báo đầu tiên theo lịch. Chừng đó chưa đủ để kết luận về độ ổn định.

### Ba việc nhóm em muốn trao đổi với giảng viên

1. **Khoảng dự báo.** Nếu phải chọn giữa khoảng hẹp hơn và ít ngày vượt cận trên hơn, nên chốt tiêu chí nào với bệnh viện trước khi thử trên dữ liệu mới?
2. **Học lại.** Nên thử thêm các đợt tăng nhu cầu giả lập hay chỉ dựa vào những đợt tăng thật để tìm khi nào cần học lại?
3. **Người sử dụng.** Khi nhân viên nhận cảnh báo, nên đo thêm gì ngoài thời gian xác nhận, số dự báo bị thiếu và cách họ dùng hai cận?

### Những việc đã làm được và giới hạn của chúng

- **Truy vết được từng đêm.** Với bản kiểm tra mỗi tối, bản học lại và bản đầy đủ, nhóm em tìm lại được dữ liệu, mã và mô hình của cả 365 đêm mỗi năm. Nhóm em tính lại hai đêm mỗi cách mỗi năm, kết quả đều khớp. Khôi phục bản sao cũng khớp trên hai loại cơ sở dữ liệu. Chưa diễn tập khôi phục trực tiếp trên AWS.
- **Đã thử giao diện bằng tình huống đóng vai.** Năm lượt do tác nhân AI đóng vai nhân viên đều hoàn thành. Hai lượt rà toàn trang không thấy sai số liệu. Nhóm em chỉ nghe kể lại rằng một điều dưỡng thấy trang dự báo “đủ tốt”. Vẫn cần quan sát nhân viên thật dùng trang khi có số bất thường.
- **Người khác làm lại vẫn vướng.** Hai tác nhân AI đều phải đọc thêm mã nguồn mới chạy được năm 2018. Khi thiếu nhãn phiên bản của giao thức, một bên dừng ở năm 2019, bên kia tự gắn nhãn trên bản mã khác và ra số khớp. Nhãn gốc và kết quả đã công khai. Nhóm em cần một lượt độc lập từ đầu theo đúng [hướng dẫn tái lập](../tai-lap.md).

### Việc tiếp theo

- Theo dõi đến 26/01/2027, ghi đêm chạy đúng giờ, thời gian chạy, đêm lỗi và đêm hết dữ liệu. Kiểm tra riêng lịch dự phòng và cảnh báo gói phần mềm của ảnh Grafana tùy chọn.
- Thử kiểm tra chéo hai cột cấp cứu và thường. Lỗi tráo cột vẫn lọt vì tổng số túi giữ nguyên.
- Chạy lại từ đầu trên phiên bản đã khóa. Nhóm em đã biên dịch khóa luận, 14 slide chính cho 15 phút, 11 slide dự phòng và bộ 15 câu hỏi riêng. Nhóm em còn phải điền thông tin trường, khoa, đề tài, thành viên, giảng viên, phân công và căn cứ về quy trình bệnh viện.

**Từ dự báo đến điều phối.** Ngoài ngày mai, [trang dự báo](../du-bao-nhieu-ky.md) còn hiện tổng 7 và 30 ngày. Với kỳ 30 ngày, sai số tổng trung bình là 264,10 túi so với 293,47 của mốc đơn giản. Trong [bản mô phỏng](../demo-su-dung-du-bao.md), cùng dự báo 90 túi, người điều phối cân nhắc vận động nếu chỉ có 80 túi dùng kịp và tiếp tục theo dõi nếu có 100 túi. Chưa có nguồn cung thực để đo hiệu quả.

**Học lại còn tùy chuỗi.** Trong sáu [lượt thử do biến thay đổi](../dich-chuyen-dac-trung.md), chỉ một bản thắng sau 28 ngày, rồi kém hơn ở 31 ngày tiếp theo. [Tinh chỉnh LSTM](../hoc-lai-va-tinh-chinh.md) tốn ít thời gian học hơn nhưng chưa giảm sai số nhất quán. Với [lượt thuê xe](../thu-tren-chuoi-khac.md), học lại giảm sai số tuyệt đối trung bình từ 1.726 còn 858 lượt, còn chỉnh khoảng riêng giữ nguyên trung vị.

**Sức tải.** Trên [máy thử](../ha-tang-va-kha-nang-mo-rong.md) với lịch sử 732 ngày, tăng từ một lên bốn tác vụ đọc làm độ trễ P95 tăng từ 5,55 lên 34,11 ms. Chưa đo sức tải AWS hoặc hiệu quả khi áp dụng tại bệnh viện.

---

## Phụ lục A · Năm cách vận hành trên cùng dữ liệu

Cả năm cách bắt đầu với hồi quy phân vị tuyến tính học đến hết năm liền trước. Ở dòng đầu, nhóm em giả định có người kiểm tra mỗi thứ Hai. Mỗi dòng tiếp theo thêm một chức năng. Ký hiệu trong ngoặc dùng để tra bảng gốc và hình vẽ.

| Cách vận hành | Tự kiểm tra mỗi tối | Hiệu chỉnh khoảng | Học lại mỗi 90 ngày | Xét thay mô hình |
|---|:---:|:---:|:---:|:---:|
| Kiểm tra mỗi tuần *(A)* | – | – | – | – |
| **Mỗi tối *(S1)*** | Có | – | – | – |
| Chỉnh khoảng *(S2)* | Có | Có | – | – |
| Học lại *(B)* | Có | Có | Có | – |
| Đầy đủ *(C)* | Có | Có | Có | Có |

### Kết quả khi không đưa lỗi vào

Pinball chấm ba mức dự báo (phân vị 10%, 50%, 90%). MAE là sai số tuyệt đối trung bình của mức giữa. Cả hai tính bằng túi, càng thấp càng tốt. Độ phủ là tỷ lệ ngày có số thật nằm trong khoảng, mục tiêu 80%.

| Cách vận hành | Pinball 2018 | MAE 2018 | Độ phủ 2018 | Pinball 2019 | MAE 2019 | Độ phủ 2019 |
|---|---:|---:|---:|---:|---:|---:|
| Kiểm tra mỗi tuần | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Kiểm tra mỗi tối | 3,906 | 12,14 | 76,7% | 4,777 | 14,35 | 72,3% |
| Chỉnh khoảng | 3,932 | 12,14 | 79,7% | 4,742 | 14,35 | 79,7% |
| Học lại | 3,918 | 12,15 | 80,3% | 4,760 | 14,39 | 80,8% |
| Đầy đủ | 3,918 | 12,15 | 80,3% | 4,772 | 14,37 | 79,7% |

### Các phép so đặt trước

Mức giảm pinball bằng điểm cách sau trừ điểm cách nêu trước, tính theo ngày trước khi làm tròn. Số dương có lợi cho cách nêu trước. Trong ngoặc là khoảng tin cậy 95% khi lấy mẫu lại theo cặp, từng khối 14 ngày. Khoảng chứa 0 nghĩa là chưa phân biệt được hai cách. “Trùng” nghĩa là hai cách cho cùng dự báo.

| Cách đem so | Năm 2018 | Năm 2019 |
|---|---:|---:|
| Đầy đủ so với kiểm tra mỗi tuần | −0,013 [−0,040; 0,014] | 0,005 [−0,062; 0,132] |
| Học lại so với kiểm tra mỗi tuần | −0,013 [−0,040; 0,014] | 0,016 [−0,064; 0,167] |
| Đầy đủ so với học lại | Trùng | −0,011 [−0,077; 0,046] |
| Kiểm tra mỗi tối so với mỗi tuần | Trùng | Trùng |
| Chỉnh khoảng so với kiểm tra mỗi tối | −0,026 [−0,046; −0,002] | 0,035 [−0,039; 0,177] |
| Học lại so với chỉnh khoảng | 0,013 [−0,006; 0,028] | −0,018 [−0,042; 0,008] |

Năm 2019, khoảng tin cậy cho phép bản đầy đủ kém kiểm tra hằng tuần đến 1,30% hoặc hơn đến 2,77%. Ước tính sau khi xem kết quả, mức giảm phải khoảng 3,0% mới có 80% khả năng phát hiện. **Dữ liệu chưa đủ để kết luận hai cách ngang nhau.**

Riêng bước chỉnh khoảng so với kiểm tra mỗi tối, gộp hai năm chọn 2017–2018, mức giảm là −0,019 [−0,035; −0,003]. Trước đó nhóm em chọn cửa sổ 56 ngày vì khi kết hợp với học lại 90 ngày trên mô hình khởi đầu, độ phủ năm 2018 tăng từ 76,4% lên 80,3%.

<!-- Nguồn tổng hợp: report/bao-cao.tex, report/slides.tex, report/kich-ban.tex, docs/so-can-cu.md, docs/ket-qua-kiem-tra-do-ben.md. BC = report/generated, NC = reports/thesis_study, T = NC/robustness, G = NC/gaps. -->

---

## Phụ lục B · Dữ liệu và mức nền 90 ngày

Nhóm em dùng 1.460 ngày có số liệu từ Zenodo 14651033 (2016–2019). Tổng nhu cầu gồm tiểu cầu cấp cứu và thường. Nhóm em gọi “unit” là túi, không quy đổi. Bài báo cùng tác giả gợi ý địa điểm ở Nam Ninh, Trung Quốc. Tệp không xác nhận địa điểm nên dùng lịch nghỉ lễ Trung Quốc là một giả định.

**Dựng lại lịch.** Tệp không có cột ngày, tên cột thứ trong tuần lệch một ngày. Nhóm em dựng ngày theo thứ tự dòng, đối chiếu với thứ, tháng, năm và dừng nếu lệch. Ngày 01/03/2019 thiếu số thật. Nhóm em mượn số cùng thứ tuần trước chỉ để tính biến cho ngày sau. Không dùng số điền để học, chỉnh khoảng hay chấm. Hai năm có 730 dự báo, 729 ngày có điểm.

**Tách việc học và việc chọn.** Nhóm em dùng 2016 để học, 2017 để thêm lần lượt nhóm biến giảm pinball nhiều nhất rồi dò 12 bộ thông số mỗi mô hình, 2018 để chọn mô hình khởi đầu và cách vận hành. Nhóm em giữ nguyên quy tắc khi chấm 2019, nhưng đã từng xem dữ liệu năm này trước khi khóa giao thức.

### Học lại giúp đến đâu khi thay cách dự báo?

Nhóm em so học lại mỗi 90 ngày với học một lần, trước khi chỉnh khoảng. Bảng lấy trung bình hồi quy phân vị tuyến tính và LightGBM trên 2018–2019.

| Đại lượng cần dự báo | Mức giảm pinball khi học lại [95%], túi |
|---|---:|
| Nhu cầu trực tiếp | 0,092 [0,039; 0,152] |
| Phần lệch so với mức nền 90 ngày | −0,007 [−0,026; 0,005] |
| Chênh lệch giữa hai mức giảm (tính trước làm tròn) | **0,100 [0,049; 0,161]** |

Chênh lệch 0,100 túi còn rõ sau khi hiệu chỉnh sáu phép so chính bằng phương pháp Holm (p = 0,00564). Riêng LightGBM đã có mức nền, học lại còn kém rõ trong năm 2019 (−0,032 [−0,064; −0,006]).

**Nếu để mô hình lâu hơn?** Học đến hết 2016 rồi chạy ba năm, lấy trung bình bảy mô hình khởi đầu trên 2018–2019, học lại so với chỉnh khoảng đạt 0,012 [−0,022; 0,043]. Bản đầy đủ so với học lại đạt 0,008 [−0,036; 0,052], riêng 2019 là −0,021 [−0,110; 0,048]. Chỉ học lại trên 337 ngày gần nhất thì kém rõ chỉnh khoảng (−0,090 [−0,158; −0,026]). Tuổi mô hình và biến động từng năm vẫn đi cùng nhau.

**Một giới hạn khác của các phép so.** Trong đợt rà riêng 93 phép so về mô hình, thông số và vận hành, nhóm em có đủ điểm từng ngày để tính lại 34 phép. Không phép nào trong 34 phép còn rõ sau khi hiệu chỉnh theo nhóm. 59 phép còn lại thiếu điểm từng ngày. Đợt rà này tách biệt với sáu phép chính ở trên.

---

## Phụ lục C · Thử kết hợp các phần

### 216 bộ thông số cho kết quả sát nhau nhưng đổi hạng

Nhóm em chọn từng thông số theo mục tiêu của nó. Chọn nhịp học thưa nhất chưa kém rõ nhịp thấp điểm nhất năm 2018 (90 ngày so với học một lần chỉ hơn 0,0009 [−0,0160; 0,0135]). Chọn cảnh báo 7/28 ngày để hạn chế số lượt so. Chọn chạy song song 28 ngày để chặn mô hình hỏng.

Để xem có bỏ sót cách ghép nào tốt hơn, nhóm em thử sáu mức mỗi thông số. Bỏ các bộ trùng nhau khi tắt cảnh báo thì còn 186 cách. Điểm tính trung bình qua bảy mô hình khởi đầu trên dữ liệu đúng, không đo khả năng chặn mô hình hỏng.

| Kết quả | 2018 | 2019 |
|---|---:|---:|
| Hạng của bộ đang dùng (90, 7, 28) | **10/186** | **81/186** |
| Cao hơn điểm thấp nhất | 0,27% | 1,07% |
| Chênh lệch từ đầu đến cuối bảng | 3,5% | 2,2% |

Năm 2018, 129/186 cách chưa kém rõ cách đứng đầu. Tương quan hạng giữa hai năm chỉ 0,14. Bộ đứng đầu 2018 sang 2019 xếp thứ 44, chênh với bộ đang dùng 0,010 [−0,020; 0,029]. Nếu chỉ xét các bộ chạy song song ít nhất 28 ngày, bộ đứng đầu 2018 rơi xuống thứ 135 năm 2019 và kém rõ bộ đang dùng (−0,017 [−0,037; −0,002]).

### Tám cách bật, tắt ba chức năng

Với mỗi chức năng, nhóm em lấy trung bình qua bốn cách đặt hai phần kia và bảy mô hình khởi đầu.

| Phần được bật | Mức giảm pinball 2018 [95%] | Mức giảm pinball 2019 [95%] |
|---|---:|---:|
| Chỉnh khoảng | −0,012 [−0,037; 0,013] | 0,058 [−0,030; 0,217] |
| Học lại theo lịch | −0,001 [−0,018; 0,014] | −0,014 [−0,040; 0,006] |
| Cảnh báo và xét đổi mô hình | 0,031 [−0,003; 0,078] | −0,013 [−0,039; 0,009] |

Cả sáu khoảng tin cậy của mức giảm pinball đều chứa 0. Phần thấy rõ nhất vẫn là **độ phủ**: bật chỉnh khoảng kéo độ phủ trung bình từ 75,4% lên 79,4% năm 2018 và từ 72,5% lên 79,2% năm 2019.

### 64 tổ hợp biến đầu vào cho từng mô hình

Nhóm em giữ nhu cầu hôm trước và trung bình 7 ngày, thử mọi cách ghép sáu nhóm biến còn lại cho từng mô hình. So với 2017, có 7/7 mô hình đổi bộ biến nếu chọn trên 2018 và 6/7 nếu chọn trên 2019. Lấy mẫu lại năm 2017, chỉ 8,5% đến 34,2% số mẫu ra đúng bộ đang dùng.

Chọn sau khi biết cả năm 2019 giảm 0,051 [0,013; 0,112]. Cách thêm từng nhóm tìm đúng bộ thấp điểm nhất ở cả bảy mô hình. Bộ chọn từ 2017 so với hai biến bắt buộc năm 2019 giảm 0,066 [0,008; 0,129], p sau Holm = 0,16960. Chọn lại theo lịch còn kém rõ bản đầy đủ (−0,020 [−0,042; −0,003]), chọn lại khi cảnh báo chưa rõ (0,004 [−0,019; 0,027]). Nhóm em giữ bộ biến cố định.

---

## Phụ lục D · Đối chiếu với các cách dự báo khác

**Bản đầy đủ không có điểm thấp nhất năm 2019.** Bảy dòng học lại dùng một loại mô hình suốt năm. Mọi dòng đều chỉnh khoảng trừ mốc trung bình 7 ngày cộng phân vị sai số. Cột cuối lấy pinball bản đầy đủ trừ từng dòng trước làm tròn. Số dương có lợi cho dòng đó. Dấu gạch trong ngoặc nghĩa là chưa tính khoảng tin cậy cho cặp này.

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
| Random Forest, dự báo thẳng | 4,208 | 4,908 | −0,136 [−0,348; 0,084] |
| Random Forest, dự báo phần lệch | 4,015 | 4,765 | 0,007 [−0,136; 0,192] |
| Prophet | 4,588 | 5,317 | −0,545 [−0,934; −0,110] |
| ARIMA có biến ngoài | 4,024 | 4,949 | −0,177 [−0,340; 0,046] |

Trong các dòng thấp điểm hơn bản đầy đủ năm 2019, mọi khoảng tin cậy tính được đều chứa 0. Nhóm em chưa phân biệt được bản đầy đủ với Chronos-Bolt, dù Chronos-Bolt chỉ dùng lịch sử nhu cầu. Phép chính với Tiny có p sau Holm = 0,921. Nhóm em thử thêm Small và Base sau khi xem Tiny, chưa loại trừ khả năng các mô hình này từng thấy dữ liệu Zenodo.

LSTM dự báo thẳng kém rõ năm 2019 (phép chính chọn theo 2017, p = 0,017). Dự báo phần lệch thì chưa phân biệt được. Prophet chỉ là đối chiếu mô tả. ARIMA có biến ngoài không hội tụ ở 60 lượt dò và 14 lượt học. Sau khi xem kết quả, nhóm em giữ bậc, chuẩn hóa biến và chạy lại bằng SARIMAX. Cả 14 lượt hội tụ, điểm chưa khác rõ với dòng trong bảng hay với bản đầy đủ.

<!-- report/bao-cao.tex mục 4.2, 5.1–5.8. BC/nc-bien.tex, nc-mo-hinh.tex, nc-so-lieu.tex. T/T12, T/stars/comparisons.csv, G/B, G/E. -->

---

## Phụ lục E · Lúc nào nên đổi mô hình?

Nhóm em thử bốn mô hình tuyến tính (Ridge, Lasso, Elastic Net, hồi quy phân vị tuyến tính) và ba mô hình cây (HistGBDT, LightGBM, XGBoost). Khi dùng mức nền 90 ngày, hồi quy phân vị tuyến tính đứng cuối năm 2017 nhưng có điểm thấp nhất năm 2018 (với nhịp học lại 30 ngày, dùng 18 cột gồm nhu cầu gần đây, thứ, ngày lễ, tuần sát lễ và thời tiết hôm trước). Khi so từng cặp năm 2018, chỉ LightGBM kém hồi quy phân vị rõ ràng. Giữ biến thời tiết buộc nhóm em duy trì thêm một nguồn dữ liệu dù mức cải thiện nhỏ.

### Một đợt tăng có thể làm thay đổi kết luận

Với mô hình khởi đầu đã chọn, bản đầy đủ không đổi lần nào năm 2018. Năm 2019 có 5 cảnh báo, 2 lần so và 2 lần đổi. Lần sang Lasso kém đi sau thử nghiệm, lần sang Ridge chỉ còn 13 ngày cuối năm để chấm.

**Khi thử bảy mô hình khởi đầu, lợi thế năm 2018 đến từ đúng một đợt tháng 4/2018.** Khi cho chạy song song 14 ngày, mức 7 hơn tắt cảnh báo 0,042 [0,008; 0,090], nhưng p sau Holm là **0,231**. Bỏ đợt tháng 4/2018 đi thì cả năm không có lần đổi nào. Cũng nhờ đúng đợt đó mà cửa sổ so 28 ngày hơn trung bình 14, 56 và 84 ngày là 0,052 [0,021; 0,090].

- **Lần lượt khởi đầu bằng từng mô hình**, mức giảm pinball của bản đầy đủ so với học lại năm 2019 là −0,011 [−0,045; 0,014]. Qua hai năm có 10 lần đổi, 6 lần đủ 90 ngày chấm thì 5/6 đúng hướng, nhưng gộp các lần đổi gần nhau về cùng mô hình thì chỉ còn 2/3 đợt đúng hướng.
- **Hạ ngưỡng cảnh báo.** Trong 8 đợt nhu cầu trung bình 28 ngày tăng từ 10% trở lên (cách nhau ít nhất 56 ngày) của 2018–2019, có 3 đợt không mô hình nào mở cảnh báo trong 56 ngày theo dõi. Nhưng hạ ngưỡng xuống 4/28, so 14 ngày và chạy song song 7 ngày thì năm 2019 so với bản đầy đủ cũng chỉ 0,042 [−0,025; 0,081] (chưa phân biệt được). Học lại ngay khi cảnh báo so với học lại theo lịch là −0,002 [−0,007; 0,006].
- **Thử đổi tháng bắt đầu** (chạy từ đầu từng tháng năm 2018, chấm cùng 364 ngày năm 2019), ở cả 12 lịch, pinball của bản đầy đủ đều cao hơn bản học lại từ 0,008 đến 0,055 túi, dù mọi khoảng đều chứa 0 (riêng tháng 1 so với trung bình các tháng khác ở bản đầy đủ là −0,0001 [−0,0211; 0,0162], p sau Holm = 0,991).
- **Thời gian máy.** Phát lại 365 đêm năm 2019 (chưa tính lần học đầu), kịch bản đơn giản của cách kiểm tra mỗi tuần chỉ mất **20,2 giây**. Đi qua cùng vòng lặp hằng đêm thì kiểm tra mỗi tuần mất 291 giây, kiểm tra mỗi tối mất 316 giây và bản đầy đủ mất **347 giây** (mới đo một lần).

![Ba thông số vận hành](../figures/bao-cao-2026-12-26/ba-nguong.png)

*Ba thông số thử năm 2018. Bên phải chỉ xét bước chạy song song. Trục pinball không bắt đầu từ 0.*

---

## Phụ lục F · Những lỗi hệ thống vẫn để lọt

Nhóm em thử thiếu ngày, trùng ngày, số âm, số 0 thay ô trống và gõ thừa số 0. Riêng 12 lần gõ thừa số 0 năm 2018, tổng độ lệch tuyệt đối của mức giữa so với khi nhập đúng là 4.328 túi nếu kiểm tra mỗi tuần, 36 túi nếu kiểm tra mỗi tối và 91 túi với bản đầy đủ.

![Ảnh hưởng của năm loại lỗi đến dự báo](../figures/bao-cao-2026-12-26/du-lieu-sai.png)

*Hình so kiểm tra mỗi tuần (A), học lại (B), đầy đủ (C) khi có người xử lý trong tối. Tổng độ lệch của A qua cả năm loại lỗi năm 2018 là 6.125 túi. Hình không có dòng chỉ kiểm tra mỗi tối.*

### Khi tổng vẫn hợp lý, sai từng cột có thể lọt qua

Khi [chạy lại 20 tình huống](../tai-lap.md) với bộ đọc hiện hành, hệ thống đọc đúng hai tệp hợp lệ đổi định dạng và chặn 17/18 tệp lỗi. Khi thiếu trọn tuần, nhóm em yêu cầu đối chiếu với sổ có ngày.

- **Gõ 60 thành 6** làm tổng giảm từ 66 xuống 12 túi. Nghiên cứu chỉ hỏi khi tổng bằng 0 hoặc trên 5 lần trung bình tối đa 90 ngày trước (ít nhất 28 ngày). Ngưỡng này không báo nhầm trong 1.068 ngày thật và bắt 1.031 lần gõ thừa số 0. Khi vận hành, ngưỡng dưới 1/5 chặn trường hợp này. Nhóm em lấy nghịch đảo của 5, chưa dò ngưỡng. Quy tắc này hỏi lại 9 ngày thấp nhưng đúng trong 2016–2019, trong đó 5 ngày thuộc 2018–2019. Xác nhận xong, cả 730 dự báo của bản đầy đủ đều khớp trong sai số cho phép.
- **Tráo hai cột cấp cứu và thường** làm sai thành phần cả 902 ngày nhưng tổng vẫn đúng. Kiểm tra tổng vẫn để lọt lỗi này.

**Công việc của người trực.** Năm 2019 khi không đưa lỗi vào, kiểm tra mỗi tuần cần 53 thao tác, bản đầy đủ cần 2. Nếu mỗi ngày thiếu đều phải hỏi và chạy lại thì hai bên hòa vốn ở 51 lỗi/năm. Với 60 lỗi, bản đầy đủ phát sinh 180 thao tác so với 120 của kiểm tra mỗi tuần. Nhóm em chưa đo số giờ làm hay tần suất lỗi thực tế.

---

## Phụ lục G · Đọc cảnh báo và kiểm tra mô hình

### Độ phủ cả năm che khuất những ngày khó dự báo

Năm 2019, độ phủ khi chỉ kiểm tra mỗi tối là 72,3% [67,0; 77,7], riêng quý I là 61,8%. Sau chỉnh khoảng, các tỷ lệ này lên 79,7% [74,2; 83,8] và 79,8%. Ngay cả bản đầy đủ cũng đạt 90,4% vào thứ Hai nhưng chỉ 73,1% vào Chủ nhật.

![Độ phủ theo cách vận hành](../figures/bao-cao-2026-12-26/do-phu.png)

*Hai cách kiểm tra cho cùng độ phủ. Chỉ cần chỉnh hai cận đã đưa độ phủ gần 80% trong năm 2019.*

**Cảnh báo trên trang nói được gì?** Khi [phát lại bản đầy đủ](../demo-su-dung-du-bao.md), trong 363 ngày có số để chấm, sai số tuyệt đối trung bình là 19,15 túi khi trang nhắc kiểm tra, so với 12,38 khi chưa có cảnh báo. Tỷ lệ vượt cận trên lại là 8,2% so với 11,0%. Cảnh báo mô tả sai số gần đây, chưa cho biết ngày mai có thiếu hàng hay không.

### Hai lớp kiểm tra trước khi dùng một phiên bản mới

**Học lại cùng loại mô hình.** Ngưỡng lệch 2,596 túi là phân vị 95% của độ lệch giữa các bản bình thường năm 2017. Năm 2018, bước này chặn 2.765/3.311 bản cố ý làm hỏng và 484/602 bản học từ số sai, đồng thời chặn nhầm 2/301 bản bình thường.

**Đổi sang mô hình khác.** Khi đo riêng tác dụng của chạy song song, nhóm em giả định 3.612 bản chỉ hỏng khi chạy thật đã qua bước so. Trên 6.923 bản hỏng, tỷ lệ lọt từ 60,4% khi bỏ chạy song song xuống 12,0% ở 21 ngày và 11,2% ở 28 ngày (776 bản).

Khi áp dụng cả điều kiện phải thấp điểm hơn từ bước so, chỉ **172/6.923** bản lọt qua cả hai bước. Trong 3.311 bản hỏng sẵn, 571 bản được đề xuất và 172 bản lọt. Trong 3.612 bản chỉ hỏng lúc chạy thật, tất cả hòa ngay bước so nên bị loại. Nếu cho phép kém 5%, hai nhóm có lần lượt 1.143 đề xuất với 369 bản lọt và 604 bản lọt ở nhóm chỉ hỏng khi chạy thật.

---

## Phụ lục H · Hệ thống lưu những gì sau mỗi đêm?

![Kiến trúc hệ thống Bloodcast](../figures/bao-cao-2026-12-28/kien-truc.svg)

*Trang nhập liệu chỉ ở máy cá nhân. Nhu cầu và thời tiết lấy từ Zenodo, ngày lễ từ lịch riêng. Trên AWS, nhóm em dùng lịch EventBridge và PostgreSQL. Sơ đồ triển khai chi tiết ở trang 3.*

**Tại máy**, Docker Compose chạy cùng SQLite và Prefect. Trang nhập liệu mặc định tắt, có đăng nhập, cho nhập hoặc sửa theo ngày, nạp tệp, nhắc ngày thiếu và chỉ rõ dự báo nào dùng số đó. Nhóm em đưa mã và cấu hình vào ảnh ứng dụng. Môi trường chạy tự học mô hình trên dữ liệu của nó.

**Trên AWS**, một máy EC2 phục vụ các trang liên tục. Mỗi tối Fargate lấy nguồn từ S3, chạy một ngày lịch sử rồi lưu bản sao. PostgreSQL trên RDS giữ trạng thái. Từ trang dự báo, nhóm em sang Grafana xem từng đêm, sai số, cảnh báo và trọn đợt chạy song song. Trên MLflow có hồ sơ và tệp mô hình, kể cả ứng viên bị từ chối.

### Nhóm em đã thử lần ngược và khôi phục thế nào?

**Lần ngược.** Thay dữ liệu từ ngày dự báo trở đi ở 17 mốc thử không làm đổi kết quả của bảy mô hình, năm cách vận hành và lượt chạy đêm đầy đủ. Các mốc chọn sau khi biết lịch học và đổi, chưa kiểm tra khâu chọn biến và thông số. Tác nhân AI dùng hồ sơ hệ thống hay tệp đơn giản đều trả lời đúng 14/15 câu. Đọc tệp đơn giản nhanh hơn, vì trả lời “không đủ căn cứ” cũng có thể đúng.

**Khôi phục.** Lệnh quay về mô hình cũ có hiệu lực từ dự báo kế tiếp nếu còn hồ sơ và tệp. Nhóm em thử trên bản đầy đủ sau học lại, còn bản chỉ học lại dùng chung mã. Khi dừng ghi rồi khôi phục sang nơi trống, SQLite và PostgreSQL kèm kho tệp mô phỏng đều khớp từng dòng, từng tệp (mỗi bản 372 mã tra cứu, 136 mã có tệp riêng). Phải nạp cấu hình riêng. Chưa thử sao lưu trong lúc ghi.

---

## Phụ lục I · Các lỗi tìm được khi chuẩn bị triển khai

### Một đêm bị ngắt có thể trông như đã chạy xong

Khi nhận lượt, hệ thống ghi lại ngày dự báo cuối để phân biệt đã ghi với chưa ghi. Nếu gọi lại ngay sau khi ngắt, khóa vẫn còn nên không tạo dự báo.

Sau khi đợi đủ 15 phút và kiểm tra tiến trình cũ đã dừng, cả ba lần chạy bù thủ công trên bản sao đều cho dự báo khớp trong 17–22 giây, chưa tính thời gian phát hiện và chờ. Không chạy bù thì cả năm cách đều thiếu dự báo khi bị ngắt trước lúc ghi.

### Những lỗi khác lộ ra lúc chạy thử

- **PostgreSQL.** Khi môi trường trỏ vào kho đang triển khai, chạy nhầm kịch bản nghiên cứu hay khởi tạo lại có thể xóa lịch sử và mô hình. Nhóm em buộc các kịch bản độc lập từ chối hoặc bỏ qua địa chỉ đó. Đường dẫn `/monitoring` cũng từng trả lỗi 500 vì coi địa chỉ PostgreSQL là tệp. Nhóm em sửa và thử các trang API trên cả hai hệ cơ sở dữ liệu.
- **MLflow.** Tám tiến trình nền không dùng tới đẩy tác vụ thử ở máy chạm giới hạn 2 GiB của ECS. Tắt chúng đi còn khoảng 1 GiB. Khi MLflow lỗi giữa đêm, khóa ghi từng bị giữ lại và lỗi đóng kết nối che mất nguyên nhân. Nhóm em bảo đảm nhả khóa, giữ lại lỗi gốc.
- **S3.** Lần nạp đầu bị chặn do thiếu quyền cho thư mục `versions/` lưu phiên bản dữ liệu. Nhóm em cấp quyền đọc và ghi, tiếp tục cấm xóa và kiểm lại bằng trình mô phỏng quyền của AWS.
- **Giao diện.** Nhóm em sửa mã phản hồi 403 thành 501 để MLflow mở được tệp cục bộ. Biểu đồ chạy song song nay ghi rõ luôn hiện cả đợt và dùng ngày thật trên trục thời gian.
- **Thử cài 24 lỗi vào mã.** Kiểm thử bắt trước 19 lỗi, đối chiếu cấu hình bắt thêm 4. Lỗi ghi nhiệt độ cao nhất vào cột thấp nhất lọt qua cả hai, đến đêm đầu mới bị chặn vì lịch sử thay đổi. Nhóm em chưa đo khả năng bắt lỗi tổng quát.

### Trạng thái triển khai tại mốc ghi nhận

Lịch tự chạy bật từ 27/12. Nhóm em dựng lịch sử đến 30/11/2019 và chạy thử ngày 01/12/2019. Bốn cảnh báo CloudWatch theo dõi quá 26 giờ chưa xong đêm nào, cơ sở dữ liệu còn dưới 2 GB, dịch vụ mất tín hiệu 10 phút và lỗi máy EC2. SNS gửi thư báo lỗi.

Quét hằng tuần phát hiện cảnh báo mức cao ở ảnh Grafana tùy chọn. Nhánh cập nhật gói còn mở tại mốc báo cáo. Theo lần kiểm tra 27/12, GitHub đã có kết quả tổng hợp cho yêu cầu gộp mã nhưng chưa bắt buộc nhánh main phải đạt kết quả đó mới được gộp.

<!-- BC/vh2018-chot-chinh-sach.tex, vh2019-chinh-sach.tex, nc-ra-soat-tung-phan.tex, nc-canh-bao.tex, nc-song-song.tex. T/T1, T/T2, T/T3, T/T4, T/T5, T/t6_pairs.csv, T/t8_faults.csv, T/t9_calibration.csv, T/o2_drill2_fixed.csv, T/o3_tracing.csv. G/C/G8_files.csv, G/C/G9_*.csv, G/D/g14_*.csv. -->

<!-- O1: infra/ecs/README.md, TRIEN-KHAI.md, CD.md, .github/workflows. Commits 9833747, 34d65e2, a731175, f3d6b13, df53b4c. Mốc triển khai PR #46 lúc 10:50 UTC và PR #47 ngày 28/12. BC/vh2019-nhan-trang.tex. -->

<!-- O3a: T/o3_reproduction.csv, o3_verification.csv. T6: T/t6_previous.csv. G1–G4, G7, G10–G13: docs/ket-qua-kiem-tra-do-ben.md mục 5. -->
