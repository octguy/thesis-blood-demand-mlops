# Giao thức thử ngưỡng của chính sách C (năm 2018)

**Khóa ngày 24/12/2026, trước khi có kết quả chọn nhịp huấn luyện lại và trước khi chạy bất kỳ phép thử nào dưới đây.** Tài liệu này hoàn tất phần "các ngưỡng" của bước 3 trong [đề xuất đã được giảng viên duyệt](meetings/2026-12-23-de-xuat-thi-nghiem.md); [giao thức so sánh v2](giao-thuc-so-sanh.md) mới chỉ có quy tắc cho nhịp huấn luyện lại. Giá trị cụ thể nằm trong [threshold_study.yaml](../configs/public/threshold_study.yaml). Nếu phải đổi quy tắc sau khi đã thấy kết quả thì ghi vào mục "Thay đổi", không sửa phần đã khóa.

Các quy tắc chi tiết ở đây do Claude soạn khi được giao lập kế hoạch, dựa trên đề xuất đã duyệt. Bốn chỗ khác hoặc rõ hơn đề xuất được liệt kê ở mục "Khác với đề xuất".

## Nguyên tắc chung

1. **Một con số chỉ được thêm vào khi nó có lợi.** Mỗi giá trị được so với việc không có nó. Không có lợi rõ ràng thì không dùng, nhưng vẫn ghi lại kết quả.
2. **Pinball quyết định** với cảnh báo và mức thắng tối thiểu: khoảng tin cậy 95% của mức giảm nằm hoàn toàn trên 0 (bootstrap theo cặp, khối 14 ngày, 10.000 lần, kèm khối 7 và 28 ngày). Pinball ở đây tính trên khoảng người dùng thấy, tức sau khi chỉnh mỗi đêm; bản trước khi chỉnh được báo kèm.
3. **Shadow được xét theo số mô hình kém lọt qua**, vì nó được đặt ra để chặn mô hình kém. Số mô hình tốt bị từ chối nhầm được báo kèm.
4. **Chỉnh khoảng được xét theo độ phủ**, mục tiêu 80%.
5. Chỉ dùng dữ liệu đến 31/12/2018. Mọi phép thử được lưu trong MLflow (`thesis-v2-4-thresholds`), kể cả phép không được chọn.

## Chính sách C được mô phỏng như thế nào

Bảy mô hình dùng chung lịch huấn luyện lại với nhịp $N$ đã chọn ở bước 3. Vì vậy dự báo của mỗi mô hình cho mỗi ngày là cố định, và chính sách C chỉ quyết định **ngày nào dùng mô hình nào**. Mọi phép thử dưới đây phát lại các dự báo đã lưu ở bước 3, không huấn luyện thêm, trừ đoạn khởi động 11/09–31/12/2017.

Trước mỗi ngày $T$, chỉ dùng số liệu đến hết ngày $T-1$:

1. **Chỉnh khoảng:** nới hoặc thu hai cận theo 56 sai lệch gần nhất của chính mô hình đang dùng ($\gamma = 0$). Mô hình mới thay vào thì dùng 56 sai lệch của chính nó.
2. **Cảnh báo** mở khi có ít nhất $k$ trong 28 ngày gần nhất nhu cầu cao hơn cận trên đã hiện cho người dùng. Chỉ đếm từ 01/01/2018, nên sớm nhất là ngày 29/01.
3. **So sánh:** khi cảnh báo đang mở, không có shadow nào đang chạy, và lần so trước đã cách ít nhất 28 ngày, so pinball gốc 28 ngày gần nhất của cả bảy mô hình. Mọi dự báo được so đều ngoài mẫu và cùng nhịp $N$, nên không mô hình nào được huấn luyện mới hơn.
4. **Đề xuất:** mô hình tốt nhất được đề xuất nếu nó tốt hơn hẳn mô hình đang dùng. Nếu mô hình đang dùng vẫn tốt nhất thì không làm gì.
5. **Shadow** $D$ ngày: mô hình được đề xuất chạy song song. Hết $D$ ngày, thay nếu pinball gốc của nó thấp hơn mô hình đang dùng quá mức thắng tối thiểu $m$. Bằng nhau thì không thay.
6. Lịch huấn luyện lại vẫn chạy trong lúc shadow.

Chính sách B là cùng cách trên nhưng không có cảnh báo.

## Các phép thử, theo thứ tự

### 1. Mức cảnh báo $k$: không có, 4, 5, 6, 7, 8

Chạy với shadow 14 ngày và mức thắng tối thiểu 0%.

Mô hình khởi đầu của hệ thống được chọn vì có pinball thấp nhất **trên chính năm 2018**. Chỉ xuất phát từ nó thì việc đổi sang mô hình khác gần như chắc chắn trông có hại. Vì vậy mỗi mức được chạy bảy lần, mỗi lần xuất phát từ một mô hình; quyết định dựa trên trung bình của bảy lần theo từng ngày. Kết quả riêng của mô hình khởi đầu được báo kèm.

- Mức chưa mở lần so nào khi xuất phát từ mô hình khởi đầu thì kết luận là **chưa được thử** và không được chọn.
- Trong các mức còn lại, tìm mức có pinball thấp nhất, rồi chọn mức **cao nhất** (ít việc nhất) mà không kém rõ ràng so với nó.
- Nếu mức được chọn không tốt hơn rõ ràng so với không có cảnh báo thì ghi đúng như vậy. Mức đó vẫn được dùng cho chính sách C năm 2019, vì C cần một mức để trả lời câu hỏi chính.
- Nếu không mức nào mở lần so nào thì giữ mức cũ là 6 và ghi là chưa được thử.

Tỷ lệ báo động giả theo lý thuyết, khi khoảng đúng 80% và các ngày độc lập (mô phỏng 4.000 năm, không dùng dữ liệu nghiên cứu): mức 4 mở khoảng 7,9 lần mỗi năm; mức 5: 5,2; mức 6: 2,7; mức 7: 1,1; mức 8: 0,3.

### 2. Shadow $D$: không có, 14, 28, 42 ngày

Dùng 43 mốc, mỗi tuần một mốc từ 29/01 đến 19/11/2018, và lần lượt lấy cả bảy mô hình làm mô hình đang dùng. Ở mỗi mốc, ứng viên là **bản cố ý làm hỏng của chính mô hình đang dùng**, nên khác biệt duy nhất là lỗi được đưa vào:

| Nhóm | Lỗi |
|---|---|
| Hỏng cả lúc so lẫn lúc phục vụ | Lệch mức ±5, ±10, ±20%; khoảng bị thu còn một nửa |
| Tốt lúc so, hỏng khi phục vụ | Lệch mức ±5, ±10, ±20%; dữ liệu vào trễ một ngày; quên cộng mức nền |

Một bản hỏng chỉ được tính là "kém" nếu pinball cả năm 2018 của nó cao hơn bản gốc. Tỷ lệ lọt qua là số bản kém được cho thay trên tổng số bản kém.

- Nếu không độ dài nào giảm rõ ràng tỷ lệ lọt qua so với không có shadow thì bỏ shadow.
- Ngược lại, chọn độ dài **ngắn nhất** mà tỷ lệ lọt qua không cao hơn rõ ràng so với độ dài tốt nhất.
- Khoảng tin cậy lấy mẫu lại theo khối 6 mốc liên tiếp, vì các mốc gần nhau dùng chung ngày.

Báo kèm cho ứng viên tự nhiên (mô hình tốt nhất trong sáu mô hình còn lại): tỷ lệ quyết định đúng khi nhìn 90 ngày tiếp theo, chỉ với các mốc còn đủ ngày trong năm 2018.

### 3. Mức thắng tối thiểu $m$: 0, 1, 2, 5%

Chạy lại chính sách C cả năm như phép thử 1, với $k$ và $D$ đã chọn. Mặc định là 0%. Chỉ thêm một mức khác 0 nếu nó tốt hơn 0% rõ ràng; nếu nhiều mức cùng tốt hơn thì lấy mức có pinball thấp nhất.

### 4. Điều kiện vào shadow (gate): đo, không chọn

Chính sách C đã được duyệt với điều kiện "chỉ đề xuất nếu sai số thấp hơn mô hình đang dùng". Với điều kiện đó, gate "kém tối đa 5%" trên cùng 28 ngày không bao giờ chặn thêm được gì, nên **bỏ mức 5%**. Phép thử đo số mô hình kém được đưa vào shadow và số lọt qua khi: không có điều kiện, phải tốt hơn, và được kém tối đa 5%.

### 5. Chỉnh khoảng mỗi đêm: không có, 56 ngày

Trên mô hình khởi đầu với nhịp $N$. Giữ nếu độ phủ năm 2018 gần 80% hơn so với không chỉnh. Cửa sổ 28 và 112 ngày báo kèm, không dùng để chọn.

### 6. Kiểm tra lại

Chạy lại phép thử 1 với $D$ và $m$ đã chọn, và với hai lần so cách nhau 14 thay vì 28 ngày. Chỉ báo kết luận có đổi không, **không đổi lựa chọn**.

## Khác với đề xuất

1. **Bỏ mức 5% của gate**, vì điều kiện "phải tốt hơn" đã chặt hơn.
2. **Hai lần so cách nhau 28 ngày thay vì 14.** Giá trị 14 không có lý do. Với 28 ngày, hai lần so không dùng chung ngày nào.
3. **Phép thử cảnh báo xuất phát từ cả bảy mô hình,** để không thiên vị mô hình đã thắng năm 2018.
4. **"Khoảng tính từ 365 ngày sai số gần nhất" không còn áp dụng:** bản v2 đã cho mọi mô hình dùng toàn bộ lịch sử.

## Chưa được thử

Các cảnh báo chỉ để báo cho người (sai số gấp 1,5 lần, độ phủ giảm 0,15, nhu cầu thấp hơn khoảng, PSI) không mở việc so mô hình trong chính sách C, nên không ảnh hưởng đến kết quả. Cửa sổ giám sát 28 ngày được giữ vì gồm trọn bốn tuần; độ dài khác chưa được thử.

## Điều cần nói rõ khi báo cáo

- Nhóm đã xem năm 2018 nhiều lần, và bộ biến, thông số cũng được chấm trên năm này.
- Thông số của mô hình được dò trên cả năm 2017, nên sai lệch của đoạn khởi động hơi lạc quan. Đoạn này chỉ dùng để khởi động việc chỉnh khoảng.
- Một năm chỉ có vài lần cảnh báo. Không thấy lợi ích không có nghĩa là đã chứng minh không có lợi ích.
- Các mức hỏng được đưa vào là do nhóm đặt. Tỷ lệ lọt qua phụ thuộc vào chúng, nên phải báo theo từng loại lỗi, không chỉ báo số gộp.

## Thay đổi

**24/12/2026, làm rõ sau khi viết code, trước khi chạy và trước khi chọn được nhịp huấn luyện lại.** Lúc đó đã thấy điểm của mô hình khởi đầu với nhịp 1 và 3 ngày, chưa thấy nhịp 7, 30, 90 ngày và không huấn luyện lại. Không đổi giá trị hay quy tắc chọn nào.

1. **Lỗi chỉ hỏng khi phục vụ** (phép thử 2): lúc so, bản hỏng giống hệt bản gốc nên hòa điểm, và điều kiện "phải tốt hơn" sẽ không bao giờ đề xuất nó. Phép thử vì vậy coi như bản này đã qua bước so. Hệ quả: khi không có shadow, nhóm này luôn lọt qua 100%, theo đúng cách đặt bài toán. Shadow là bước duy nhất chạy mô hình thật trên dữ liệu thật trước khi thay, nên phép thử đo shadow **bắt được bao nhiêu và cần bao lâu**, không chứng minh lỗi loại này hay xảy ra.
2. **"Dữ liệu vào trễ một ngày"** được mô phỏng bằng cách phục vụ dự báo của ngày hôm trước.
3. **Không có shadow** thì cũng không có lúc để xét mức thắng tối thiểu; khi đó phép thử 3 kết luận "chưa được thử".
4. **Shadow:** "ngắn nhất" xét trong 14, 28 và 42 ngày, một khi đã có độ dài tốt hơn rõ ràng so với không có shadow.
5. **Ứng viên tự nhiên:** 90 ngày tính từ mốc bắt đầu so, nên gồm cả những ngày shadow. Còn 36 mốc đủ 90 ngày.
6. **Sau khi thay mô hình,** các ngày vượt khoảng do mô hình cũ hiện ra vẫn được đếm, vì đó là điều người dùng đã thấy.
7. Shadow còn dở vào ngày 31/12 thì không có quyết định.
8. Nếu phép thử 5 cho thấy nên bỏ chỉnh khoảng, các phép thử 1, 3 và 6 vẫn đã chạy với chỉnh khoảng, và báo cáo phải ghi rõ.

**24/12/2026, sửa sau lần rà soát độc lập và sau yêu cầu mọi giá trị phải có căn cứ. Chưa có kết quả thử ngưỡng nào.**

9. **Shadow** được thử thêm 7 và 21 ngày; **lỗi lệch mức** thêm ±2,5 và ±40%. Lý do ở [giao thức tìm căn cứ](giao-thuc-can-cu.md), mục D.
10. **Phép thử 4 (điều kiện vào shadow)** không dùng quy ước ở điểm 1: lỗi chỉ hỏng khi phục vụ hòa điểm lúc so nên bị điều kiện "phải tốt hơn" giữ lại. Báo riêng hai nhóm lỗi.
11. **Bằng nhau** nghĩa là lệch không quá sai số làm tròn của máy tính, không phải trùng từng bit.
12. **"Dữ liệu vào trễ một ngày"** cho ngày 01/01/2018 cần dự báo của ngày 31/12/2017. Đoạn khởi động được dùng cho đúng một giá trị này; việc xét bản hỏng là "kém" tính từ 02/01/2018.
13. **Lỗi "quên cộng mức nền"** làm dự báo gần bằng 0 và luôn lọt qua khi không có shadow, nên có thể thổi phồng tỷ lệ gộp. Quyết định về shadow phải được báo cả khi bỏ lỗi này; nếu lựa chọn đổi thì ghi rõ.
14. Điểm 12 áp dụng cho **mọi** bản hỏng, để tất cả được xét trên cùng những ngày.
