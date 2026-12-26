# Giao thức rà soát phương pháp, trước khi khóa năm 2019

**Khóa ngày 25/12/2026, sau khi người làm khóa luận đồng ý với các quy tắc và trước khi chạy phép thử nào.** Riêng mục III.b (nhân nhu cầu với một tỷ lệ) **không được chạy**, theo quyết định của người làm khóa luận (xem mục "Thay đổi"). Hai bản nháp trước đã được rà soát độc lập và sửa. Nếu phải đổi quy tắc sau khi đã thấy kết quả thì ghi vào mục "Thay đổi", không sửa phần đã khóa. Chỉ dùng số liệu đến 31/12/2018. Làm **một lần**; sau đó phương pháp được giữ nguyên dù kết quả thế nào, rồi mới khóa và chạy năm 2019.

## Vì sao cần vòng này

1. B khác A ở ba phần cùng lúc (kiểm tra dữ liệu, chỉnh khoảng, huấn luyện lại), nên chưa biết phần nào có ích.
2. Bản huấn luyện lại được dùng ngay, không có phép kiểm tra chất lượng nào.
3. Nhiều lựa chọn chỉ dựa trên năm 2018.
4. Chưa biết cảnh báo của C có phản ứng với thay đổi nhu cầu hay không.

## Quy ước chung

- **Thứ tự:** phần I (lựa chọn của 2018) → phần II (chặn bản kém) → phần III (thay đổi nhu cầu) → phần IV (từng phần của hệ thống). Kết quả của phần trước được giữ cố định cho phần sau. Nếu phần I đổi nhịp thì mọi chỗ ghi 90 ngày dưới đây dùng nhịp mới, trừ khoảng đo 90 ngày.
- Pinball, bootstrap theo cặp (khối 14 ngày, kèm 7 và 28; 10.000 lần; hạt giống 42) và nghĩa của "rõ ràng" (khoảng tin cậy danh nghĩa 95% nằm hẳn một phía của 0) giữ như [giao thức 2019](giao-thuc-2019-v2.md) và [giao thức ngưỡng](giao-thuc-nguong.md).
- **Hai lần chạy riêng,** 2017 và 2018, mỗi lần bắt đầu ngày 01/01 với mô hình học đến hết năm trước. Khởi động việc chỉnh khoảng bằng dự báo cuốn chiếu từ 11/09 đến 31/12 của năm trước, mỗi dự báo chỉ dùng mô hình học trước ngày đó. Với năm 2017, mô hình của đoạn khởi động chỉ có khoảng 8 tháng dữ liệu; nếu mô hình nào không chạy được thì ghi là không có, không thay bằng cách khác.
- **Cả hai năm đều là dữ liệu phát triển.** Bộ biến và thông số được chọn trên 2017, mô hình và ngưỡng được chọn trên 2018. Kết quả từng năm luôn được báo riêng cạnh kết quả gộp. Khối bootstrap không vắt qua hai năm.
- **Mốc:** mỗi tuần một mốc, 43 mốc mỗi năm, như phép thử shadow. Khi lấy mẫu lại, mọi mô hình, loại lỗi và chính sách của cùng một mốc đi cùng nhau, vì chúng dùng chung nhu cầu. Tỷ lệ được tính lại từ tử số và mẫu số trong mỗi lần lấy mẫu; mẫu số bằng 0 thì ghi "chưa đủ bằng chứng". Các mốc gần nhau dùng chung ngày, nên số giai đoạn thật sự khác nhau rất ít; báo cáo phải nêu số này.
- Không hiệu chỉnh cho việc so nhiều lần. Số phép so dùng để quyết định được ghi trong kết quả.
- **Bốn cách kết luận, không gộp làm một:** có lợi rõ; kém rõ; không có khác biệt nào xảy ra; chưa đủ bằng chứng. "Chưa đủ bằng chứng" không có nghĩa là "đã chứng minh không có lợi ích".
- Mọi phép thử được lưu trong MLflow, kể cả phép không đạt.

## I. Các lựa chọn của 2018 có đứng vững trên 2017 không?

Tính lại trên 2017, theo đúng hệ thống cuối cùng (shadow 28 ngày, mức thắng tối thiểu 0%): bảy mô hình khởi đầu; nhịp 1, 3, 7, 30, 90 ngày; mức cảnh báo 4 đến 8. "Không huấn luyện lại" và "không cảnh báo" chỉ là mốc so ở phần này; phần IV và III quyết định về chúng.

**Chọn lần lượt, mỗi lần chỉ đổi một thứ:** mô hình khởi đầu, ở nhịp 30 ngày như lúc chọn ban đầu; rồi nhịp, với mô hình đó; rồi mức cảnh báo, với nhịp đó và trung bình bảy mô hình khởi đầu. Mỗi lựa chọn được giữ cố định trước khi sang lựa chọn sau. Hai năm dùng cùng thiết lập. Mô hình và nhịp được so bằng pinball trước khi chỉnh khoảng, mức cảnh báo bằng pinball sau khi chỉnh, như các phép thử cũ.

**Quy tắc.** Một mức khác chỉ thay mức đang dùng khi đủ ba điều: tốt hơn rõ ràng trên 2017; tốt hơn rõ ràng khi gộp hai năm; và pinball trên 2018 không cao hơn mức đang dùng. Nếu nhiều mức cùng đủ thì lấy mức có pinball gộp thấp nhất **trong các mức đó**; bằng nhau thì theo thứ tự đã ghi. Mức cảnh báo phải từng mở một lần so từ mô hình khởi đầu trong ít nhất một năm, như quy tắc cũ. Không mức nào đủ thì giữ, và ghi:

- "đứng vững" nếu mức đang dùng không kém rõ mức nào trên 2017;
- "không ổn định giữa hai năm" nếu có mức tốt hơn rõ trên 2017 nhưng không đủ ba điều.

**Đã biết:** với nhịp 30 ngày, mô hình khởi đầu (hồi quy phân vị) đứng **cuối** trong bảy mô hình trên 2017 (3,733; tốt nhất 3,687) và đứng **đầu** trên 2018 (3,916). Vì vậy theo quy tắc trên, khả năng cao là nó được giữ, và báo cáo phải nói thứ hạng của bảy mô hình không ổn định. Điểm 2017 lấy từ lúc dò thông số nên lạc quan. Cảnh báo mức 7 chỉ mở 3 lần trên 2017, tính cả bảy mô hình.

## II. Có nên chặn một bản huấn luyện lại kém không?

Ở mỗi mốc $T$: **bản cũ** học trước đó 90 ngày; **bản mới** học đến $T-1$; **bản thử** học đến $T-29$. Cửa sổ xét là $T-28$ đến $T-1$, bằng cửa sổ giám sát và so mô hình đang dùng (trọn bốn tuần). Đầu vào của mỗi ngày chỉ gồm những gì biết trước ngày đó. Mọi dự báo và pinball ở phần này là **trước khi chỉnh khoảng**, để không lẫn tác dụng của bước chỉnh.

Nếu phần I chọn nhịp ngắn hơn 90 ngày thì bản cũ học trước mốc đúng một nhịp. Khi đó, để so điểm, dùng dự báo mà hệ thống **đã thật sự đưa ra** trước mỗi ngày của cửa sổ, không dùng một bản đã học chính những ngày đó.

| Cách | Giữ bản cũ và báo cho người khi | Cần thêm |
|---|---|---|
| G0 (hiện nay) | dự báo không hợp lệ | – |
| G2 | trung bình \|bản mới − bản cũ\| của cả ba phân vị trên cửa sổ xét vượt mức cho phép | không cần huấn luyện thêm |
| G1 | pinball trung bình của bản thử trừ pinball của bản cũ trên cửa sổ xét vượt mức cho phép | thêm một lần huấn luyện |
| G3 | G1 hoặc G2 báo | thêm một lần huấn luyện |

G1 dùng bản thử vì chấm một mô hình trên những ngày nó đã học là không công bằng. Cả ba cổng vẫn giữ điều kiện của G0.

**Mức cho phép** là phân vị 95 (nội suy tuyến tính) của chính số đo đó trên các lần huấn luyện lại bình thường của **2017**, gộp bảy mô hình × 43 mốc; vượt hẳn mới chặn. Gộp vì 43 giá trị của một mô hình là quá ít để ước lượng phần đuôi. Mức này được **giữ cố định** rồi thử trên **2018**. 5% là mức chặn nhầm **do nhóm chấp nhận**, không phải do dữ liệu quyết định.

**Các bản hỏng**, ở các mốc của 2018 và cả bảy mô hình:

- *Nhóm mô hình:* đúng các lỗi của phép thử shadow (lệch mức ±2,5; ±5; ±10; ±20; ±40%; khoảng thu một nửa), áp cho cả bản thử và bản mới.
- *Nhóm dữ liệu:* 28 ngày trước mốc bị ghi ×0,5 hoặc ×2. Đây là lỗi nhân tạo, không mô phỏng một sự cố đã gặp. Chúng đi qua bước kiểm tra dữ liệu trước; ngày nào bị chặn ở đó thì được sửa và báo riêng, không tính là công của cổng. Cổng chỉ thấy số sai còn lại. Sau quyết định ở mốc $T$, cả số cũ trong tệp cũng được sửa đúng, nên biến trễ của những ngày sau là đúng và phép đo chỉ tính phần thiệt hại do mô hình **đã học** số sai.
- *Lỗi chỉ có khi phục vụ* (dữ liệu trễ một ngày, quên cộng mức nền): báo riêng, không dùng để chọn, vì cả ba cổng đều không nhìn thấy.

**Đo gì.** Sau quyết định của cổng, một bản được dùng: bản mới nếu qua, bản cũ nếu bị chặn. Đo pinball của **bản được dùng** trong 28 ngày sau mốc, hoặc đến lần huấn luyện lại kế tiếp nếu lần đó đến sớm hơn. Cách này không cần định nghĩa thế nào là bản "kém", và chặn một bản hỏng nhưng vẫn tốt hơn bản cũ thì bị tính là có hại. Dùng 28 ngày để đủ 43 mốc và ít trùng ngày; 90 ngày được báo kèm với 36 mốc còn đủ ngày. Bootstrap theo khối 8 mốc, vì mỗi mốc dùng 28 ngày trước và 28 ngày sau.

**Quy tắc.** Xét riêng từng nhóm lỗi, mọi loại lỗi trong nhóm có trọng số bằng nhau. Một cổng **đạt ở một nhóm** khi:

1. pinball của bản được dùng thấp hơn G0 rõ ràng; và
2. cổng chặn bản hỏng thường xuyên hơn bản huấn luyện đúng ở cùng mốc, rõ ràng. (Không có điều này thì một cổng chặn bừa cũng có thể đạt.)

Một cổng **được dùng** khi đạt ở ít nhất một nhóm, không kém G0 rõ ràng ở nhóm kia, và với bản huấn luyện đúng của 2018: pinball không kém G0 rõ ràng, và tỷ lệ chặn nhầm không cao hơn 5% một cách rõ ràng. Điều cuối chỉ cho biết chưa có bằng chứng là vượt 5%, không chứng minh dưới 5%.

Nếu nhiều cổng được dùng thì lấy cổng đạt ở nhiều nhóm hơn; bằng nhau thì theo thứ tự ít việc nhất: G2, G1, G3. Cổng được chọn **thay** quyết định "chỉ ghi điểm, không chặn" (thay đổi 51). Không có cổng nào thì giữ quyết định đó.

**Nếu có cổng:** mức cho phép đã dùng cả năm 2017, nên cổng chỉ được bật khi chạy lại **2018** (và 2019). Mọi lần chạy 2017 ở phần III và IV dùng G0, và báo cáo phải nói rằng số gộp hai năm khi đó gồm hai cấu hình hơi khác nhau. Cổng áp cho mọi lần huấn luyện lại theo lịch của mọi mô hình, kể cả mô hình trong shadow và bảy mô hình khi đem so. Bản bị chặn không xuất hiện lại; bản được chấp nhận gần nhất được giữ đến lần theo lịch kế tiếp. Vòng lặp và bản phát lại phải cho cùng lịch sử này. Dự báo không hợp lệ vẫn theo thay đổi 40.

**Đã biết:** số nhập nhầm nhỏ (4 thành 40) lọt qua bước kiểm tra và được học, nhưng ảnh hưởng rất nhỏ: tổng độ lệch 91 túi trên 319 dự báo. **Dự đoán:** cổng không bắt được lỗi này, và cũng không cần.

## III. Hệ thống có phản ứng với thay đổi nhu cầu không?

### III.a. Các đợt tăng thật, xem trước

Dùng nhu cầu đúng như đã xảy ra. Với mọi ranh giới giữa hai cửa sổ 28 ngày liền nhau từ 01/01/2017 đến 31/12/2018 (được vắt qua năm), lấy trung bình sau chia trung bình trước; bỏ ranh giới có ngày không có số thật hoặc trung bình trước bằng 0. Lấy lần lượt đợt tăng lớn nhất, rồi đợt lớn nhất kế tiếp cách các đợt đã lấy ít nhất 56 ngày, cho đến khi không còn đợt nào từ 10% trở lên. Mức 10% do nhóm đặt chỉ để giới hạn độ dài bảng, không dùng để kết luận. Việc chọn đợt chỉ dùng nhu cầu, không dùng dự báo hay cảnh báo.

| Đợt tăng | 24/02/2017 | 05/07/2017 | 08/11/2017 | 05/01/2018 | 15/03/2018 | 16/05/2018 | 30/11/2018 |
|---|---|---|---|---|---|---|---|
| Tăng | 38,9% | 13,1% | 18,5% | 25,5% | 53,8% | 12,3% | 28,5% |

Với từng đợt, báo: cảnh báo có mở trong 56 ngày sau đó không và sau bao nhiêu ngày, có đổi mô hình không, và pinball của B và C. Đợt cuối chỉ còn 32 ngày trước khi hết năm 2018 nên được ghi là chưa đủ ngày.

**Phần này không đủ để kết luận "rõ ràng" một mình,** vì hai lý do biết trước: chỉ có bảy đợt; và khi xáo trộn ngẫu nhiên thứ tự các tuần (2.000 lần), đợt tăng lớn nhất do ngẫu nhiên cũng thường khoảng 31%, và 5% số lần đạt trên 43%. Chỉ đợt 53,8% vượt mức đó. Hai đợt lớn nhất đến ngay sau Tết Nguyên đán, tức là phần lớn là nhu cầu trở lại bình thường sau kỳ nghỉ.

### III.b. Đưa vào một thay đổi có độ lớn của đợt thật

Để có đủ mốc so sánh, lấy nhu cầu thật và nhân mọi ngày từ mốc $T$ trở đi với cùng một tỷ lệ. Tỷ lệ **lấy từ các đợt thật**, không do nhóm đặt. Đây là **số liệu thật đã được nhóm sửa, không phải diễn biến đã xảy ra**, và báo cáo phải gọi đúng như vậy.

- **Độ lớn dùng để quyết định:** mức tăng lớn nhất (+53,8%, ranh giới 15/03/2018) và mức giảm lớn nhất (−28,2%, ranh giới 02/02/2018) theo cách tính ở III.a, dùng giá trị không làm tròn. Đây là mức **dễ nhất** cho cảnh báo: nếu cảnh báo không phản ứng ở mức này thì cũng khó phản ứng ở mức nhỏ hơn.
- Sáu mức tăng thật còn lại được báo kèm, để thấy cảnh báo bắt đầu phản ứng từ mức nào. Nếu chỉ phản ứng ở mức lớn nhất thì phải nói đúng như vậy.
- 36 mốc mỗi năm còn đủ 90 ngày trong năm. Bảy mô hình khởi đầu, lấy trung bình; kết quả của mô hình khởi đầu thật luôn được báo cạnh số trung bình. Trước mốc, mọi chính sách giữ đúng trạng thái của nó; sau mốc, biến trễ, huấn luyện lại, chỉnh khoảng và cổng (nếu có) chạy trên chuỗi đã sửa. Bootstrap theo khối 13 mốc, vì mỗi mốc đo 90 ngày.

**Cảnh báo phản ứng** nếu, ở mức tăng, tỷ lệ mốc có cảnh báo **chuyển từ đóng sang mở** trong 56 ngày sau mốc (hai cửa sổ 28 ngày) cao hơn rõ ràng so với cùng mốc khi không sửa. Mốc đang có cảnh báo hoặc shadow được báo riêng.

**C có ích** nếu đủ hai điều, trong 90 ngày sau mốc: (1) khi có thay đổi, pinball của C thấp hơn B rõ ràng; (2) phần C hơn B đó, trừ đi phần C hơn B ở cùng mốc khi không sửa, lớn hơn 0 rõ ràng. Chỉ có (1) thì C có thể hơn nhờ một lần đổi mô hình từ trước. Chỉ có (2) thì C có thể vẫn kém B. Báo kèm số mốc có đổi mô hình **sau** thay đổi; nếu không có mốc nào thì không được nói việc đổi mô hình có ích.

| Phản ứng | Có ích | Kết luận về C |
|---|---|---|
| có | có | đạt |
| có | chưa đủ bằng chứng, hoặc không có khác biệt | cảnh báo phát hiện được thay đổi, chưa thấy lợi ích của việc tự đổi mô hình |
| có | C kém B rõ ràng khi có thay đổi | cảnh báo phát hiện được thay đổi, nhưng việc tự đổi mô hình **có hại** |
| không | bất kỳ | chưa thấy cảnh báo phản ứng với thay đổi nhu cầu; kết quả so C với B vẫn được báo |

**Huấn luyện lại có ích khi nhu cầu thay đổi** nếu S3 so với S2 (phần IV) đạt cùng hai điều (1) và (2), tính trên trung bình của mức tăng và mức giảm. Hai mức có trọng số bằng nhau vì không có căn cứ để coi hướng nào hay xảy ra hơn. Với C, nhu cầu giảm chỉ được báo kèm, vì cảnh báo chỉ đếm ngày vượt cận trên.

Báo kèm: số ngày đến lần huấn luyện lại đầu tiên có dữ liệu sau thay đổi, số ngày dùng mô hình mới, và số mốc **không có cơ hội** phản ứng trong 90 ngày. Không thấy lợi ích ở những mốc này không phải là lỗi của việc cập nhật.

Kết luận về C phải nêu cả III.a. Nếu III.b cho kết luận "đạt" nhưng trong III.a, tính chung các đợt còn đủ 56 ngày, pinball của C cao hơn B thì viết "chưa đủ bằng chứng" thay cho "đạt".

**Nếu III.b không được chạy:** C được ghi "chưa đủ bằng chứng" và không được khuyên dùng; huấn luyện lại chỉ được xét bằng số gộp hai năm.

**Dự đoán:** các mô hình dùng nhu cầu vài ngày gần nhất nên có thể tự theo kịp. Khi đó cảnh báo ít mở, và huấn luyện lại hay đổi mô hình cũng ít có ích.

## IV. Từng phần của hệ thống có ích gì?

Thêm từng phần một, mỗi bậc chỉ khác bậc trước đúng một phần:

| Bậc | Thêm vào | Phần này đạt khi |
|---|---|---|
| S0 = A | – | |
| S1 | Vận hành có kiểm tra dữ liệu mỗi đêm, không huấn luyện lại, không chỉnh khoảng | so với S0 theo thay đổi 33, trên năm lỗi dữ liệu: ít nhất một loại "ít thiệt hại hơn", không loại nào "nhiều thiệt hại hơn" |
| S2 | Chỉnh khoảng mỗi đêm | gộp hai năm: độ phủ gần 80% hơn S1 rõ ràng (cách tính có dấu của thay đổi 54), cùng hướng ở cả hai năm, và pinball không kém rõ ràng |
| S3 = B | Huấn luyện lại mỗi 90 ngày (có cổng nếu phần II chọn) | pinball thấp hơn S2 rõ ràng khi gộp và cùng hướng ở cả hai năm; **hoặc** có ích khi nhu cầu thay đổi (phần III) và không kém rõ ràng khi gộp |
| S4 = C | Cảnh báo, so sánh, shadow, đổi mô hình | đạt ở phần III |

Lỗi được đưa vào ngày 15 mỗi tháng của 2018, như bản chạy thử. Sự cố ngắt được báo riêng, không tính cho phần kiểm tra dữ liệu. Thiếu một phần kết quả thì phần đó không được ghi là đạt.

**Cấu hình khuyên dùng** là bậc **cao nhất** mà phần thêm vào của chính nó đạt. Các bậc dưới nó được giữ, kể cả phần chưa thấy lợi ích, vì bậc đó chỉ được thử cùng chúng; báo cáo phải nêu rõ phần nào chưa thấy lợi ích. Không phần nào đạt thì khuyên dùng S0, tức A. Như vậy cấu hình khuyên dùng luôn là một cấu hình đã chạy thật. A, B, C giữ nguyên định nghĩa để trả lời câu hỏi của khóa luận.

**Đã biết:**

- Phần kiểm tra dữ liệu có lợi **phần lớn do giả định**: hệ thống kiểm tra trước khi đưa dự báo và người vận hành sửa ngay, còn người của A chỉ xem mỗi tuần. Kết luận phải kèm việc nó có còn đúng trong hai kịch bản trả lời muộn của thay đổi 44 hay không.
- Trên 2018 không có đêm nào bị dừng nhầm, nên S1 cho dự báo y hệt A khi dữ liệu đúng. Độ phủ của A là 76,7%, thêm chỉnh khoảng là 79,7%, B là 80,3%.
- Trên 2018, huấn luyện lại mỗi 90 ngày gần như bằng không huấn luyện lại (chênh 0,0009; từ −0,0160 đến 0,0135), và C giống B cả năm.

## Sau vòng này

1. Ghi kết quả và các thay đổi vào [giao thức 2019](giao-thuc-2019-v2.md), rồi giữ nguyên phương pháp. Ý tưởng mới được ghi vào hướng phát triển.
2. Chạy lại bản thử 2018: với thiết lập cũ, kết quả phải trùng bản đã lưu; với thiết lập mới, vòng lặp phải trùng bản phát lại. Sau đó khóa giao thức và chạy 2019 một lần, gồm A, B, C và thêm S1, S2.
3. Năm 2019 báo từng cặp bậc liền nhau với cùng chỉ số và cùng nghĩa của "rõ ràng", chỉ trên nhu cầu đã xảy ra và chỉ trên một năm đó. Không lặp lại điều kiện hai năm và phép nhân nhu cầu. Cấu hình đã khuyên không đổi và không được chọn lại. Nếu 2019 cho kết quả ngược thì báo đúng như vậy.

## Thay đổi

1. **25/12/2026, trước khi chạy phép thử nào: III.b không được chạy.** Người làm khóa luận chỉ dùng nhu cầu đã thật sự xảy ra, không nhân nhu cầu với tỷ lệ nào. Áp dụng câu đã khóa ở cuối III.b:
    - C được ghi "chưa đủ bằng chứng" và không được khuyên dùng, dù III.a cho kết quả thế nào. III.a vẫn được chạy và báo.
    - Huấn luyện lại (S3) chỉ đạt theo điều kiện thứ nhất ở phần IV: pinball thấp hơn S2 rõ ràng khi gộp và cùng hướng ở cả hai năm. Điều kiện "có ích khi nhu cầu thay đổi" không dùng nữa.
    - Vì vậy cấu hình khuyên dùng cao nhất có thể là S3 (B). Báo cáo phải nêu rằng C không được khuyên dùng vì **thiếu dữ liệu để thử**, không phải vì đã chứng minh là không có ích.
2. **25/12/2026, trước khi chạy phép thử nào: làm rõ các chỗ có thể hiểu hai cách,** sau khi mã được rà soát độc lập. Không quy tắc nào đổi.
    - *"Rõ ràng"* cần cả hai: khoảng tin cậy nằm hẳn một phía của 0, và chênh lệch quan sát được cùng phía đó, như các giao thức trước. Nếu hai điều trái nhau thì ghi "chưa đủ bằng chứng".
    - *Mức cảnh báo chưa từng mở lần so nào* không được chọn. Nếu nó tốt hơn rõ mức đang dùng trên 2017 thì vẫn ghi "không ổn định giữa hai năm", đúng theo câu chữ, kèm ghi chú rằng mức đó chưa từng mở, tức là giống như không có cảnh báo.
    - *Bản cũ trong nhóm lỗi dữ liệu:* nếu nhịp ngắn hơn 28 ngày thì bản cũ cũng đã học một phần số sai. Bản bị giữ lại đó mới là bản được chấm điểm, không phải một bản cũ học số đúng.
    - *Khoảng đo 90 ngày* (chỉ báo kèm) luôn là 90 ngày, dùng một bản cố định, kể cả khi nhịp ngắn hơn.
    - *Đợt tăng 08/11/2017:* lần chạy 2017 kéo dài thêm hai ngày để đủ 56 ngày. Hai ngày này chỉ dùng ở III.a, không vào phép so theo năm nào.
    - *Phần IV* chỉ dùng mô hình khởi đầu đang dùng, như phép thử chính sách. Hai kịch bản trả lời muộn được báo cạnh kết luận về S1, không đổi kết luận đó.
    - *Số 0:* mẫu số bằng 0 ở bất kỳ lần lấy mẫu nào thì ghi "chưa đủ bằng chứng". Hai tỷ lệ bằng nhau ở mọi mốc thì ghi "không có khác biệt nào xảy ra".
    - *"Chỉ dùng số liệu đến 31/12/2018"* nói về số liệu đưa vào đặc trưng, mô hình, điểm số và mức cho phép. Mã nhận dạng (hash) của tệp nguồn vẫn tính trên cả tệp.
    - *Cổng, nếu được chọn,* lúc này mới có trong bản phát lại. Kết quả ở phần III và IV khi đó là tạm, cho đến khi cổng được đưa vào vòng lặp và bản chạy thử 2018 cho thấy vòng lặp trùng bản phát lại.
    - *Làm một lần:* mỗi lần bắt đầu được ghi vào một sổ nằm ngoài thư mục kết quả. Bắt đầu lại ở thư mục khác phải nêu lý do, và lý do được ghi trong báo cáo.
3. **25/12/2026, trước khi chạy phép thử nào: mức cảnh báo đang dùng nhưng chưa từng mở lần so nào.** Phần I yêu cầu mức **thay thế** phải từng mở một lần so từ mô hình khởi đầu trong ít nhất một năm, nhưng chưa nói gì khi chính mức **đang dùng** không đạt điều đó.
    - Nếu mức đang dùng chưa từng mở lần so nào ở cả hai năm (tính từ mô hình khởi đầu, như điều kiện trên) và không mức nào đủ ba điều, thì mức đó được giữ, vì không có gì đủ điều kiện thay. Kết luận khi đó là **"chưa đủ bằng chứng"**, không bao giờ là "đứng vững": một mức không mở lần nào thì giống như không có cảnh báo, nên chưa được thử. Điều này cũng áp dụng khi có mức khác tốt hơn rõ trên 2017 nhưng không đủ ba điều.
    - Nếu có mức khác đủ ba điều thì mức đó thay mức đang dùng, như quy tắc đã khóa.
    - **Đã biết:** với các lựa chọn đang dùng, trường hợp này không xảy ra trong số liệu đã ghi. Mức 7 đã mở ở cả hai năm khi tính cả bảy mô hình khởi đầu (3 lần trên 2017). Riêng mô hình khởi đầu đang dùng (hồi quy phân vị) thì không mở lần nào trên 2017 và mở 1 lần trên 2018, nên vẫn đạt điều kiện "ít nhất một năm". Vì vậy thay đổi này không đổi kết quả nào đã biết.
