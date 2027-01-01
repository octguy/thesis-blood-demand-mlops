# Đặc tả vòng đời mô hình và ba phép thử

> **Thử nghiệm (từ 01/01/2027).** Hệ thống chính của khóa luận là bản đang chạy trên AWS (`configs/public/ops_zenodo_prod2019.yaml`, mô tả ở Chương 5 và 6). Thiết kế trong tài liệu này được xây và đo như một thử nghiệm mở rộng, trình bày ở Mục 7.6, và không được đưa lên AWS.

Viết ngày 31/12/2026, trước khi có kết quả nào của thiết kế này. Căn cứ: `docs/kien-truc-khoa-luan.md`. Chỗ nào code khác thì sửa code.

## 1. Luật của vòng đời (mức C)

T là ngày cần dự báo, h là độ dài kỳ (1, 7, 30). Một kỳ *được chấm* khi đã kết thúc trước T, đủ số thật và dự báo đã phát hành đúng hạn; mọi "28 ngày" dưới đây đếm theo kỳ được chấm, riêng thời gian nghỉ đếm theo ngày lịch để trang nêu được ngày cụ thể. *Tuổi* của một bản là số ngày từ lần học đến T.

**Sai số cao:** trung bình 28 kỳ gần nhất cao hơn *mọi* đoạn 28 kỳ liên tiếp trong 112 ngày khởi động. Tính bằng pinball của khoảng gốc chia cho mức nền 90 ngày của ngày bắt đầu kỳ, theo số liệu biết được đến đêm nay. Dùng khoảng gốc vì chỉnh khoảng có thể che lỗi của mô hình; chia cho mức nền vì nhu cầu lớn hơn thì sai số tính bằng túi cũng lớn hơn.

### 1.1 Ba tín hiệu, đều lấy từ dự báo ngày mai

| Tín hiệu | Mở khi | Xem |
|---|---|---|
| **V**, vượt cận trên | Ít nhất 7 trong 28 ngày vượt cận trên người dùng thấy; chỉ đếm ngày do bản đang dùng dự báo | Mỗi đêm |
| **T**, sai số tăng | Sai số cao ở hai lần xem liên tiếp, cả 28 ngày do bản đang dùng dự báo | Mỗi 7 ngày |
| **K**, sai số còn phụ thuộc | Sai số 84 ngày phụ thuộc cùng một nhóm (mức chung, thứ, nhu cầu gần đây, thời tiết), p ≤ 0,02, ở hai lần xem liên tiếp | Mỗi 7 ngày |

V không cần xác nhận lần hai vì thiếu máu là phía tốn kém. Trong 28 ngày đầu vận hành, tín hiệu chỉ báo người vì chưa đủ dự báo thật để so. Nhiều tín hiệu được phép hành động cùng đêm thì hành động một lần và tính là tất cả cùng gọi. Riêng trường hợp (c) dưới đây chỉ tính là V gọi.

### 1.2 Từ tín hiệu đến hành động

1. **Cập nhật trước.** Bản thử của chính mô hình đang dùng học đến trước 28 ngày gần nhất, rồi so với bản đang dùng trên 28 ngày đó bằng khoảng gốc. Thấp hơn hẳn thì qua cổng: học đến hết T−1 và dùng ngay. Bằng điểm hoặc cho dự báo không hợp lệ là không qua.
2. **So bảy mô hình** chỉ khi:
   - (a) cập nhật do tín hiệu không qua cổng: so ngay đêm đó;
   - (b) cập nhật do tín hiệu đã dùng mà vẫn sai: V mở lại trong 28 ngày đầu của bản mới, hoặc đủ 28 ngày mà *sai số cao*. Xét một lần, không cần xác nhận;
   - (c) V mở khi cổng chưa so được: so ngay đêm đó.
3. **Cổng chưa so được** khi bản đang dùng dưới 42 ngày tuổi (28 ngày để so, 14 ngày mới để học, tức mỗi thứ hai lần). Đó không phải là "không qua". K và T không làm gì, tuần sau xem lại; V theo (c).
4. **Cách so.** Trên 28 ngày gần nhất, theo khoảng người dùng thấy. Mô hình đang dùng được chấm bằng *chính dự báo đã phát hành*. Sáu mô hình kia học từ đầu mỗi 90 ngày, kể cả mô hình cây, lần cuối là trước 28 ngày ấy. Khoảng của chúng được chỉnh bằng sai số của chính chúng: 56 sai số gần nhất với ngày mai, tối đa 365 với kỳ 7 và 30 ngày. Mô hình tốt nhất trong sáu, nếu thấp hơn hẳn, được học từ đầu đến hết T−1 và chạy song song.
5. **Chạy song song** 28 ngày, hai bản đều không học thêm. Bản mới thấp hơn hẳn thì thay, không thì bỏ.

### 1.3 Nghỉ, chờ và lịch

- **Nghỉ.** V nghỉ 28 ngày sau lần so gần nhất do chính V gọi. T và K nghỉ 28 ngày sau lần cập nhật hoặc so gần nhất do bất kỳ tín hiệu nào gọi; K nghỉ 84 ngày sau lần do chính K gọi, để cửa sổ gồm toàn ngày mới.
- **Đang chạy song song hoặc theo dõi bản mới:** tín hiệu mới được ghi và báo người, chưa mở lượt khác, trừ V theo (b). Xong lượt, tín hiệu nào còn mở thì xét như thường.
- **Lịch** đến hạn mỗi 90 ngày từ ngày vận hành đầu tiên, qua cùng cổng. Không qua thì giữ bản cũ và **không bao giờ** mở lượt so. Trùng đêm với tín hiệu thì tính là do tín hiệu.
- **Lịch chưa làm được thì chờ** đến đêm đầu tiên làm được, và bỏ nếu trong lúc chờ đã có bản mới vào dùng.
- **Người** tạm dừng thì hệ thống vẫn dự báo và cảnh báo, nhưng không cập nhật, so hay thay. Quay lui thì kết thúc lượt đang mở và tạm dừng đến khi người bật lại.

### 1.4 Kỳ 7 và 30 ngày

Chỉ chung tiếng chuông: đêm mà tín hiệu của ngày mai dẫn đến hành động, mỗi tầm nhận một yêu cầu cập nhật, rồi tự qua cổng, tự so, tự chạy thử theo luật trên. V mở lại trong lúc theo dõi là chuông mới; kết luận "đủ 28 ngày mà sai số cao" thì không, vì đó vẫn là chuyện của chuông cũ. Khác ở ba điểm:

- **Mở lượt so** khi bản cập nhật do tín hiệu không qua cổng của tầm đó, hoặc 28 kỳ đầu của bản mới có sai số cao. Hai lượt so cách nhau ít nhất 28 kỳ mới kết thúc, tức 28 đêm ở mọi tầm. Sai số riêng của tầm đó tăng thì chỉ báo người.
- **Đếm kỳ đã kết thúc.** Cổng, theo dõi, so và chạy thử đều cần 28 kỳ, tức 27 + h ngày: 28, 34, 57. Không bản nào được học nhãn của kỳ chưa kết thúc trước kỳ đầu tiên đem so. Cổng so được khi bản đang dùng đủ 41 + h ngày tuổi: 42, 48, 71.
- **Yêu cầu chưa làm được thì chờ** như lịch, kể cả khi do V. Chưa làm được gồm: cổng chưa so được, đang theo dõi, đang chạy thử, hoặc chưa đủ 28 kỳ từ lượt so trước. Mỗi tầm giữ một yêu cầu, gồm ngày sớm nhất và mọi tín hiệu đã gọi; bỏ yêu cầu khi có bản mới vào dùng sau ngày đó. Chuông của chính đêm bản mới vào dùng được tính là yêu cầu mới. Bước xử lý bị lỗi thì yêu cầu vẫn còn.

28 kỳ của tầm 30 ngày chồng lên nhau, chỉ chứa khoảng hai kỳ độc lập. Khóa luận phải nói rõ đây là bằng chứng yếu.

### 1.5 Các con số

Giữ nguyên 7/28, 28, 14, 56, 84, 90, 112, p 0,02, chênh lệch 0 %. Chỉ thay một luật: tỷ lệ 1,1 (ngày mai) và 1,25 (7, 30 ngày) nhường chỗ cho *sai số cao* ở trên, vốn là mức cảnh báo đang hiện cho người, để cả hệ thống có một nghĩa duy nhất. Tỷ lệ báo nhầm được đo ở điểm 9 của mục 4, trên cả vòng đời chứ không chỉ trên tín hiệu. Tín hiệu nào cũng có thể nhầm, nên không tín hiệu nào được tự thay mô hình.

## 2. Năm mức, áp dụng cho cả ba tầm

Mọi mức dùng cùng ba mô hình khởi đầu, chọn trên 365 ngày trước ngày vận hành.

| Mức | Bật thêm | Người dùng thấy khác |
|---|---|---|
| A | Mô hình cố định, khoảng gốc, người xem số liệu mỗi tuần | Dự báo luôn ra, kể cả khi số nhập sai |
| S1 | Kiểm tra số liệu mỗi tối | Số thiếu hoặc bất thường thì dừng và hỏi |
| S2 | Chỉnh khoảng mỗi đêm | Khoảng rộng hẹp theo sai số gần đây |
| B | Cập nhật mỗi 90 ngày, qua cổng | Ngày học gần nhất; lần nào bị giữ lại và vì sao |
| C | Toàn bộ mục 1 | Tín hiệu, nguyên nhân, tiến độ chạy thử, lần thay |

Cảnh báo vượt cận trên và sai số cao hiện ở **mọi** mức. Chỉ mức C tự hành động.

## 3. Giao thức ba phép thử

Thước đo chính: pinball trên khoảng người dùng thấy, theo túi mỗi ngày của kỳ, trên cùng các kỳ cho mọi cách. Lấy mẫu lại theo khối 10.000 lần, hạt giống 42, không nối khối qua hai lượt chạy. **"Rõ"** là khoảng 95 % không chứa 0 **và** p Holm < 0,05 trong nhóm phép chính. Còn lại viết "chưa đủ bằng chứng" kèm khoảng tin cậy, không viết "như nhau". Kế hoạch, code và cấu hình được commit trước khi chạy. Mọi phép chính đều được báo cáo; sửa lỗi sau khi thấy điểm thì ghi cả kết quả trước và sau.

### 3.1 Tiểu cầu, 2018 và 2019

Phát lại từng năm từ kho trống, bốn mức S1, S2, B, C (A trùng S1 khi số liệu đúng, điểm 10), ba tầm; bỏ kỳ chưa kết thúc trong năm hoặc chứa ngày 01/03/2019. **14 phép chính**, gộp hai năm: S2–S1, B–S2, C–B, C–S1 ở mỗi tầm; và mô hình riêng ở mức S2 so với trung bình cùng thứ tám tuần (khoảng từ tối đa 365 sai số đã biết) ở kỳ 7 và 30 ngày. Khối 14, 28 và 60 ngày cho ba tầm, ít nhất gấp đôi độ dài kỳ vì các kỳ chồng nhau. S1–A lấy từ phép đưa lỗi đã có. Phụ, không dùng chữ "rõ": từng năm, MAE, độ phủ, độ rộng, tỷ lệ vượt cận trên, số lần của mỗi tín hiệu và hành động.

| Kết quả | Câu được viết |
|---|---|
| Tốt hơn rõ, cùng chiều hai năm | "Thêm [bước] làm giảm rõ sai số ở tầm [h] trên chuỗi này." |
| Tốt hơn rõ khi gộp, ngược chiều một năm | "Giảm rõ khi gộp, nhưng không lặp lại ở từng năm." |
| Không rõ | "Chưa đủ bằng chứng; số liệu còn phù hợp với mức lợi nhiều nhất là x túi." |
| Kém hơn rõ | "[Bước] làm dự báo kém đi rõ trên chuỗi này." |
| Mô hình riêng không hơn rõ cách đơn giản | "Chưa có lý do về độ chính xác để dùng mô hình riêng cho tầm này." |

Cả hai năm đã được xem khi xây dựng hệ thống, và tầm 30 ngày chỉ có khoảng 12 khối. Khóa luận phải nói cả hai điều này.

**Độ phủ** của S2 so với S1 được nêu riêng vì việc của S2 là làm khoảng đáng tin: |độ phủ S1 − 80 %| − |độ phủ S2 − 80 %| của từng năm và trung bình hai năm, kèm khoảng 95 % theo khối 14 ngày.
Con số này không qua Holm nên không viết "rõ". Với thiết kế trước, độ phủ hai năm đó đã được biết là tăng từ 76,7 % và 72,3 % lên 79,7 %.

**Không chọn mức nào là tốt nhất.** Khóa luận trình bày và đánh giá một hệ thống MLOps qua một ứng dụng. Một chuỗi tiểu cầu của một bệnh viện quá hẹp để khuyên nên vận hành ở mức nào.
Kết luận chỉ nói điều đã quan sát được, trên chuỗi nào, trong giai đoạn nào.

### 3.2 Xe buýt, tàu và điện, 2018–2022 (thăm dò)

Chạy bằng chính vòng lặp hằng đêm, liên tục năm năm, mức S1, S2, B, C, ba tầm; chuẩn hóa, ngày lễ và biến như giao thức 30/12/2026. Số thật vượt giới hạn 5 lần được một người giả định xác nhận ngay trong tối, và báo cáo số lần phải hỏi. **12 phép chính, chỉ cho ngày mai**: trên mỗi chuỗi, C so với (1) B; (2) người chọn lại mô hình mỗi năm và (3) mỗi quý, đều có khoảng chỉnh mỗi đêm; (4) trung bình bốn tuần cùng thứ. Ba đối chứng sau giữ định nghĩa cũ. Kỳ 7 và 30 ngày chỉ mô tả, so các mức với trung bình bốn tuần cùng thứ. Khối 28 ngày; muốn viết "rõ" thì khoảng với khối 90 ngày cũng không được chứa 0. Tách 2018–2019 và 2020–2022.

| Kết quả trên một chuỗi | Câu được viết |
|---|---|
| Hơn rõ cả bốn | "Trên chuỗi này, mức C có sai số thấp hơn rõ cả bốn cách được so." |
| Hơn rõ (1), không hơn rõ (2) hoặc (3) | "Có ích hơn chỉ học theo lịch, nhưng chưa có bằng chứng hơn người xem lại đều đặn." |
| Không hơn rõ (4) | Thêm "chưa có bằng chứng hơn cách tính đơn giản" |
| Không hơn rõ (1) | "Hệ thống vận hành được mức C; trên chuỗi này chưa có bằng chứng mức C giảm sai số so với chỉ cập nhật theo lịch." |
| Kém hơn rõ bất kỳ đối chứng nào | Nêu ngay trong kết luận, không để ở phần giới hạn |

Hai chuỗi giao thông cùng chịu một biến cố, nên câu hỏi 3 chỉ được trả lời "trong các chuỗi đã thử".

### 3.3 Hồng cầu, chạy nội bộ

Cùng 14 phép và cách tính, Holm riêng; giai đoạn chấm được ghi vào thư mục nội bộ trước khi chạy. Mỗi phép chỉ nêu "giảm rõ", "tăng rõ" hoặc "chưa đủ bằng chứng". Không nêu con số, ngày tháng, tên mô hình hay số lần thay, và không quy khác biệt cho loại chế phẩm.

### 3.4 Ba thước đo mô tả: thích nghi nhanh đến đâu, quyết định có giúp không, để lại bao nhiêu việc cho người

Đặt ra ngày 31/12/2026, trước khi mở điểm số nào. Cả ba chỉ mô tả, không có giá trị p và không dùng chữ "rõ".

**Tốc độ thích nghi.** Chỉ đo nơi biết ngày thay đổi từ bên ngoài: thứ Hai của tuần có lệnh ở nhà năm 2020, tức 16/03/2020 với xe buýt và tàu Chicago, 23/03/2020 với điện nước Anh.
Đếm số ngày từ đó đến: cảnh báo đầu tiên người thấy; hành động đầu tiên của hệ thống (thử cập nhật hoặc so mô hình); bản mới đầu tiên vào dùng; và khi sai số hết cao, tức trung bình 28 ngày,
sau khi đã vượt mức *sai số cao* ở mục 1, xuống lại bằng hoặc dưới mức đó. Đo cho S2, B và C. Chưa xảy ra đến hết 2022 thì ghi "chưa". Vì sai số tính trên 28 ngày, con số cuối luôn trễ hơn thực tế vài tuần.

**Quyết định có giúp không.** Với mỗi quyết định tự động của dự báo ngày mai ở mức B và C: lấy phương án được chọn và phương án bị bỏ, để nguyên cả hai, cùng dự báo 28 ngày được chấm tiếp theo.
Bốn loại: bản cập nhật được dùng, bản cập nhật bị giữ lại (dựng lại đúng bản đó), mô hình được thay, mô hình không được thay sau khi chạy thử. So bằng pinball của khoảng gốc. Báo cáo số quyết định, số lần
phương án được chọn tốt hơn, và mức chênh trung bình theo phần trăm. Quyết định có dưới 14 ngày theo sau thì không tính. Đây là thông tin chỉ có sau này; hệ thống không dùng nó.

**Việc để lại cho người.** Mỗi năm: số lần hệ thống dừng để hỏi; số cảnh báo mới theo loại; tỷ lệ đêm có ít nhất một cảnh báo đang mở; số lần hệ thống tự cập nhật hoặc đổi mô hình mà người nên xem lại.
Trên các năm giả lập không có thay đổi (điểm 9), mọi hành động đều là báo nhầm. Không đo được nhân viên phản ứng nhanh hay đúng đến đâu, vì chưa thử với người dùng thật.

### 3.5 Kiểm tra thêm: nhớ 365 ngày thay vì toàn bộ lịch sử

**Đặt ra ngày 31/12/2026, sau khi đã thấy điểm của mọi phép ở trên**, trước khi có điểm của chính phép này. Lý do là một chỗ chưa hợp lý trong lập luận: tín hiệu báo rằng quy luật đã đổi, nhưng bản
cập nhật lại học từ toàn bộ lịch sử, phần lớn là quy luật cũ. Một mô hình nhỏ không dùng mã của hệ thống (`notebooks/18_from_data_to_conclusions.ipynb`, bước 4) cho thấy sau cú sốc 2020, nhớ 180 đến 365 ngày
sai khoảng một nửa so với nhớ tất cả, còn khi yên ổn thì ngược lại.

Chạy lại mức B và C trên xe buýt, tàu, điện và mức C trên tiểu cầu với `policy.training_window: 365`, mọi thứ khác giữ nguyên. Giá trị 365 lấy vì đủ một vòng năm; không thử giá trị khác để chọn cái đẹp nhất.
Báo cáo cho cả bốn chuỗi, kể cả khi bất lợi: pinball ngày mai trong 2018–2019 và 2020–2022, số ngày đến khi tốt lại như trước, và C nhớ 365 ngày so với C nhớ tất cả kèm khoảng 95 %. Đây là thăm dò: không vào nhóm phép
chính, không dùng chữ "rõ", và không đổi cấu hình của hệ thống.

### 3.6 Lựa chọn có căn cứ ở mỗi bước

**Yêu cầu của người dùng, 31/12/2026:** ở mỗi bước có huấn luyện, hệ thống thử các cách, đo, rồi dùng cách tốt hơn cho bước đó. Không chọn sẵn, không đoán. Luật dưới đây viết trước khi có điểm nào của nó,
nhưng **sau khi** đã thấy kết quả ở 3.1–3.4 và kết quả của mô hình nhỏ, nên là thăm dò.

**Sửa ngày 31/12/2026, trước khi hệ thống đầy đủ có điểm nào của phần này.** Bản đầu cho đổi trí nhớ chỉ dựa trên 28 kỳ. Người dùng hỏi: đo một lần rồi dùng mãi, hay đổi qua lại được? Đo bằng mô hình nhỏ
(dữ liệu công khai, không dùng mã của hệ thống), học lại mỗi 28 ngày: chọn một lần thì lần nào cũng ra "tất cả", và sau tháng 3/2020 xe buýt mất 537 ngày, tàu 629 ngày để tốt lại, so với 96 và 180 ngày khi được chọn lại.
Nhưng 28 ngày thì dễ chọn do may: trên tiểu cầu chỉ 7 trong 14 lần đổi là đúng. Xét 84 ngày thì đổi 22 lần thay vì 50, sai số gần như nhau, thời gian tốt lại như nhau. Vì vậy: **đổi được, nhưng cần bằng chứng dài hơn.**
Mức 84 ngày được nghĩ ra sau khi đã thấy các chuỗi này, và lợi ích lớn đều đến từ một cú sốc chung.

`policy.training_window: {any_of: [all, 365], changes_after: 84}`. Ghi một giá trị (`all` hoặc `365`) thì hệ thống chỉ dùng giá trị đó, như trước.

| Bước | Các cách được thử | Đo trên | Dùng cách nào |
|---|---|---|---|
| Chọn mô hình khởi đầu | Mỗi mô hình với mỗi trí nhớ | 365 ngày trước ngày vận hành, đi từng đêm | Pinball thấp nhất |
| Cập nhật, việc 1: chọn trí nhớ | Mô hình đang dùng, học lại từ đầu với mỗi trí nhớ | 84 kỳ gần nhất, chia ba đoạn 28 kỳ; mỗi đoạn dùng mô hình học trước đoạn đó | Giữ trí nhớ đang dùng, trừ khi trí nhớ kia thấp hơn hẳn trên cả 84 kỳ gộp lại |
| Cập nhật, việc 2: chọn cách | Tuyến tính: học lại với trí nhớ của việc 1. Cây: như vậy, và tinh chỉnh bản đang dùng | 28 kỳ gần nhất, không cách nào đã học | Thấp nhất, và phải thấp hơn hẳn bản đang dùng; không thì giữ bản đang dùng |
| So bảy mô hình | Sáu mô hình kia, mỗi mô hình với mỗi trí nhớ | 28 kỳ gần nhất, khoảng người dùng thấy | Thấp nhất, và phải thấp hơn hẳn bản đang dùng; rồi chạy song song 28 kỳ như cũ |

- Bằng điểm thì giữ trí nhớ đang dùng. Ở hai bước không có trí nhớ đang dùng thì theo thứ tự trong cấu hình. Tinh chỉnh đứng trước học lại. Tinh chỉnh giữ trí nhớ của bản cũ.
- Chưa đủ 84 kỳ, hoặc trước đó chưa đủ 180 kỳ để học, thì giữ trí nhớ đang dùng.
- Áp dụng cho cả ba tầm. Mọi luật khác của mục 1 giữ nguyên. Mỗi lần chọn ghi lại điểm của **mọi** cách đã thử.
- Mỗi trí nhớ ngắn phải có ít nhất 180 ngày cộng độ dài kỳ. `changes_after` là một số nguyên lần `periods`, hoặc `never`: chọn một lần trước ngày vận hành rồi giữ mãi, kể cả khi so bảy mô hình.
- **Cái giá đã biết trước:** nhiều cách hơn thì dễ có một cách thắng do may. Vì vậy phải chạy lại 24 năm giả lập không có thay đổi và báo cáo số lần hành động thừa, số lần đổi trí nhớ, bên cạnh số cũ.

**Đối chứng "chọn một lần rồi dùng mãi"** (`changes_after: never`). Nếu lựa chọn đầu của cả ba tầm đều là "tất cả" với đúng mô hình mà C nhớ tất cả đã chọn thì hai hệ thống là một, không cần chạy lại.

**So sánh, báo cáo đủ kể cả khi bất lợi:** C thử cả hai so với C nhớ tất cả và với C chọn một lần, pinball ngày mai trên tiểu cầu (gộp hai năm), xe buýt, tàu, điện, kèm khoảng 95 %, tách 2018–2019 và 2020–2022; hai tầm dài chỉ mô tả;
số ngày đến khi tốt lại như trước; mỗi trí nhớ được chọn bao nhiêu lần. Không dùng chữ "rõ". Kết quả chính ở 3.1–3.4 không đổi.

**Đã chạy xong ngày 31/12/2026**, kết quả ở [ket-qua-bon-muc.md](ket-qua-bon-muc.md). Hai điều khác với dự đoán ở trên: hệ thống đầy đủ *không* luôn chọn "tất cả" ở lần đầu (nó chọn 365 ngày cho ngày mai của xe buýt và tàu), và 84 ngày
bằng chứng không ngăn được việc đổi thừa. Luật được giữ nguyên sau khi thấy điểm.

## 4. Danh sách nghiệm thu

1. Mỗi lượt so ghi đúng một lý do (a), (b) hoặc (c). Không lượt nào do lịch.
2. Nhu cầu tăng đột ngột, kéo dài: có hành động ngay đêm V mở, hoặc chậm nhất 28 ngày được chấm sau đó.
3. Vấn đề không sửa được: không quá hai lần so ngày mai trong 28 ngày bất kỳ. Thay đổi thật thứ hai ngay sau lần đầu vẫn có hành động riêng.
4. Bản 41 ngày tuổi: K, T không làm gì, V mở lượt so. Bản 42 ngày tuổi: cổng so được.
5. Tín hiệu và lịch đến giữa lượt chạy thử: không bản nào học thêm; lịch được làm bù khi bản cũ ở lại, bỏ khi bản mới thắng.
6. Bản cập nhật vẫn sai và bản cập nhật đã hết sai cho hai kết cục đúng luật (b).
7. Kỳ 7 và 30 ngày đếm đúng số ngày ở 1.4. Đổi số của ngày chưa đến không đổi quyết định nào.
8. Bằng điểm thì giữ bản cũ ở cả cổng, lượt so và chạy thử.
9. Ít nhất 20 năm giả lập không có thay đổi: có số lần báo nhầm, so và thay nhầm mỗi năm để ghi vào khóa luận.
10. Năm mức chạy ba tầm chỉ bằng đổi cấu hình. Trên số đúng: A trùng S1, S1 và S2 trùng ba phân vị gốc ở cả ba tầm, B trùng C đến hành động đầu tiên do tín hiệu.
11. Mô hình khởi đầu giống nhau ở mọi mức, không đổi khi xóa mọi số từ ngày vận hành.
12. Thiếu số hoặc số bất thường: không có dự báo mới; trang nói ngày nào, cần làm gì; trả lời xong thì cả ba tầm chạy tiếp.
13. Quá giờ chưa có dự báo: trang báo rõ, dự báo cũ không trông như của ngày mai.
14. Mô hình 7 hoặc 30 ngày lỗi: dự báo ngày mai vẫn ra, tổng thay thế ghi là tạm tính.
15. Cập nhật, so hoặc chạy thử lỗi: bản đang dùng vẫn dự báo đêm đó, lỗi được ghi.
16. Nhiều ngày vượt cận trên: người trực thấy cảnh báo dễ hiểu ở mọi mức, kể cả lúc hệ thống đang nghỉ hoặc chạy thử.
17. Đã so mà không có mô hình tốt hơn: trang nói vấn đề vẫn còn và ngày sớm nhất mà một tín hiệu đang mở được phép hành động lại. Không hiện ngày đã qua. Kỳ 7 và 30 ngày nói thêm là còn chờ tín hiệu của ngày mai.
18. Mỗi lần thay xem được tín hiệu, nguyên nhân, điểm hai bản và ngày trên một màn hình.
19. Tạm dừng và quay lui dùng được cho từng tầm; sau quay lui hệ thống không tự đổi lại.
20. Sửa số của ngày cũ: dự báo đã phát hành giữ nguyên, tín hiệu tính theo số mới, mô hình cây từng học số sai thì học lại từ đầu.
21. Ngắt giữa một lần thay rồi chạy lại: kết quả giống hệt, không hành động lặp.
22. Chương trình kiểm chứng độc lập tính lại được mọi tín hiệu, quyết định và dự báo của mức C ở ba tầm, từ số liệu gốc.
23. Dựng lại được dự báo của mỗi tầm, gồm một đêm ngay sau lần thay, lệch không quá 10⁻⁸.
24. Kế hoạch có trước điểm đầu tiên; đủ 14, 12 và 14 phép chính. Trên ba chuỗi ngoài y tế, S2 trong vòng lặp trùng bản tính riêng của cùng mô hình.
25. Không có gì sinh từ dữ liệu bệnh viện nằm ngoài thư mục nội bộ.

## 5. Quyết định đã cân nhắc

| Điều chưa chắc | Chọn | Đổi khi |
|---|---|---|
| V chỉ báo người hay là tín hiệu | Tín hiệu, vẫn cập nhật trước | Điểm 9 cho thấy phần lớn lần thay nhầm do V |
| Vấn đề không sửa được có tự thành "bình thường" | Không, chỉ người đặt lại được mức so sánh | Người trực phàn nàn cảnh báo mở quá lâu |
| Tầm dài có tín hiệu riêng | Không | Có chuỗi sai nhiều ở tầm dài mà ngày mai vẫn đúng |
| 28 kỳ cho tầm 30 ngày | Giữ; 28 kỳ độc lập cần hơn hai năm | Có nhiều năm số liệu hơn |
| B có qua cổng | Có, để C–B chỉ đo phần tự phát hiện và đổi mô hình | Không đổi |
| Báo nhầm có thể gây thay thừa | Chấp nhận vì phải thắng thêm 28 ngày mới; nêu số lần | Hơn một lần mỗi năm thì nêu là nhược điểm, không chỉnh ngưỡng theo 2018, 2019 |

## 6. Làm rõ trước khi chạy

Ghi ngày 31/12/2026, sau khi đọc code và chạy kiểm thử trên dữ liệu giả lập. Lúc này chưa có kết quả nào của các luật trên với dữ liệu thật ở mục 3. Không ngưỡng nào thay đổi.

| Làm rõ | Lý do |
|---|---|
| Sáu mô hình được so và bản chạy thử học từ đầu, kể cả mô hình cây (1.2) | Mô hình không được dùng thì không có cây cũ để giữ |
| Sai số của tín hiệu tính theo nhu cầu và mức nền biết được đến đêm nay (1) | Sửa một số sai thì cũng sửa mức nền mà nó làm lệch. Dự báo đã phát hành và mức so sánh lúc khởi động giữ nguyên |
| Khoảng của sáu mô hình dùng 56 hoặc tối đa 365 sai số (1.2) | Cùng cách với bản đang dùng của tầm đó |
| Mức A không chạy riêng; S1 vẫn chạy thật (3.1) | A và S1 cho cùng dự báo khi số liệu đúng. Tổng 7 và 30 ngày trên trang được làm tròn và ràng buộc với dự báo ngày mai sau khi chỉnh khoảng, nên không suy S1 từ S2 |
| Bỏ hai con số về tỷ lệ báo nhầm ở 1.5 | Chúng đến từ một mô phỏng nhanh không được lưu. Số trong khóa luận chỉ lấy từ chương trình của điểm 9 |
| Nghỉ đếm theo ngày lịch (1) | Trang phải nêu được một ngày cụ thể |
| Trường hợp (c) chỉ tính là V gọi (1.1) | K và T chưa được làm gì đêm đó, nên K không phải nghỉ 84 ngày |
| Yêu cầu của kỳ 7 và 30 ngày: gộp, chờ, bỏ và giữ khi lỗi (1.4) | Bản đầu chưa nói rõ, và một yêu cầu bị mất có thể để mô hình 30 ngày sai đến kỳ lịch sau |
| Không khuyến nghị mức nào (3.1) | Quy tắc chọn mức được thêm rồi bỏ trong ngày, trước khi mở bất kỳ điểm số nào: bài toán quá hẹp để rút ra cách vận hành tốt nhất. Các phép so và thống kê giữ nguyên |
| Thêm ba thước đo mô tả (3.4) | Khóa luận trả lời hệ thống thích nghi được gì, không được gì, và phần nào vẫn cần người. Các phép so ở 3.1–3.3 không đo tốc độ, chất lượng từng quyết định hay công sức của người |
