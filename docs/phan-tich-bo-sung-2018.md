# Bốn phân tích bổ sung trên dữ liệu 2018: phương pháp

Viết ngày 22/12/2026, trước khi chạy phân tích nào trong bốn phân tích này và trước đêm 2019 đầu tiên. Bốn việc lấy từ mục 4 và mục 6 của [báo cáo tiến độ](meetings/2026-12-20-bao-cao-tien-do.md), bản ngày 20/12 (commit `a2396bf`).

Giới hạn chung:

- Chỉ đọc 1096 dòng đầu của tệp Zenodo (đến hết 31/12/2018). Riêng PELT được áp dụng cho 2019 **sau khi** lần chạy 2019 đã niêm phong, với tham số đã cố định ở đây.
- Không phân tích nào đổi model, chính sách hay tham số Production. Nếu kết quả gợi ý nên đổi, chỉ báo cáo.
- Năm 2018 đã được xem nhiều lần khi viết phương pháp này (đợt tăng tháng 12 và mùa xuân đã biết). Đây là phân tích thăm dò, không phải kiểm định độc lập.
- Mọi kết quả, kể cả không có lợi, được ghi vào MLflow bàn làm việc và vào khóa luận.
- Mục nào ghi *(đề xuất)* là lựa chọn của người viết mã, báo cáo 20/12 không quy định.

Cách so sánh dùng chung: pinball trung bình ba phân vị (0,1; 0,5; 0,9) trên các ngày có số thật; chênh lệch theo cặp ngày với block bootstrap 14 ngày, kèm độ nhạy 7 và 28 ngày; báo thêm từng tháng và riêng tháng 12.

## 1. Điểm thay đổi của nhu cầu theo tuần (PELT)

Mục đích: đánh dấu lúc mức nhu cầu đổi, để đọc kết quả sau khi chạy. Thay quy tắc 3× MAD. Không tham gia dự báo, cảnh báo hay huấn luyện lại.

- **Chuỗi:** tổng tiểu cầu theo tuần thứ Hai đến Chủ nhật, chỉ lấy tuần đủ 7 ngày.
- **Tuần Tết:** mọi tuần có ít nhất một ngày thuộc kỳ nghỉ `spring_festival` trong `configs/holidays_cn.yaml` được tách khỏi chuỗi trước khi tìm điểm thay đổi, rồi báo riêng: tổng của tuần đó so với trung bình bốn tuần liền trước và bốn tuần liền sau.
- **Thuật toán:** PELT (Killick và cộng sự, 2012), chi phí là tổng bình phương sai lệch so với trung bình đoạn, chia cho phương sai nhiễu. Mỗi đoạn có ít nhất 4 tuần *(đề xuất)*. Kết quả được đối chiếu với quy hoạch động đầy đủ, vì PELT phải cho đúng nghiệm tối ưu.
- **Phương sai nhiễu:** ước lượng từ sai phân tuần liên tiếp của 2016–2017, bằng (1,4826 × MAD của sai phân / √2)² *(đề xuất)*, để một lần đổi mức không làm tăng phương sai.
- **Penalty:** β = c × ln(n), với n là số tuần. Chọn c một lần trên 2016–2017 *(đề xuất)*: giá trị nhỏ nhất trong lưới 1; 1,5; 2; …; 10 sao cho trong 2.000 chuỗi mô phỏng không có điểm thay đổi, cùng độ dài và cùng tự tương quan bậc 1 với 2016–2017, không quá 5% chuỗi bị báo có điểm thay đổi. Nếu không giá trị nào đạt, lấy 10 và ghi rõ. Hạt giống ngẫu nhiên cố định.
- **Kiểm tra trên 2018:** chạy trên 2016–2018 với c đã chọn; báo các mốc tìm được, và có mốc nào nằm giữa tuần sau Tết và 31/05/2018 *(đề xuất cho "mùa xuân")* hay không. Độ nhạy tại 0,5c và 2c. Nếu PELT bỏ sót đợt tăng mùa xuân thì báo là bỏ sót, không chọn lại c.

## 2. Tần suất huấn luyện lại 1, 7 và 90 ngày

Dùng đúng cách của `notebooks/06_retrain_schedule.py`: backtest cửa sổ mở rộng trên năm 2018, model Ridge đang dùng, huấn luyện lại mỗi 1, 7 hoặc 90 ngày. Không có quality gate và shadow, nên đây là ảnh hưởng của riêng tần suất.

- **Chỉ số:** pinball gốc (chính); pinball sau hiệu chỉnh với đúng thiết lập đang dùng; MAE; độ phủ; số ngày vượt Q90; số lần huấn luyện.
- **Cặp so sánh:** 7 với 90; 1 với 90.
- **Không tính:** "ngày đột biến" và "tốt hơn sớm hơn" (mục 5 của báo cáo 20/12). Ngày 23/12/2026 nhóm quyết định bỏ cả hai vì chưa có định nghĩa thống nhất.

## 3. Cộng trung vị sai lệch của 14 ngày gần nhất vào Q50

Với mỗi ngày T: Q50 mới = Q50 + trung vị của (số thật − Q50 gốc) trên 14 ngày có số thật gần nhất, đến hết T−1. Chưa đủ 14 ngày thì không cộng.

- Chỉ Q50 đổi, theo đúng báo cáo. Hai cận phục vụ giữ nguyên; Q50 mới được chặn trong khoảng phục vụ *(đề xuất)* để ba phân vị không cắt nhau. Báo số ngày bị chặn.
- **Đầu vào:** dự báo đã phát hành của hai chính sách `fixed` và `adaptive_6_retry` trong lần chạy lại 2018 với Ridge.
- **Chỉ số:** MAE và pinball của Q50 (chính); pinball ba phân vị; sai lệch trung bình; từng tháng và tháng 12.
- Giám sát, gate và shadow vẫn dùng dự báo gốc, nên phép cộng không đổi quyết định nào.

## 4. Cảnh báo có xét độ lớn mức vượt Q90

Quy tắc đang dùng đếm số ngày vượt cận trên đã phục vụ trong 28 ngày có điểm gần nhất, ngưỡng 6. Quy tắc thử nghiệm cộng độ lớn: S = tổng của max(0, số thật − cận trên) trong cùng 28 ngày, chia cho trung bình nhu cầu của năm tham chiếu 2017.

- **Ngưỡng** *(đề xuất)*: giá trị lớn nhất của S trong năm tham chiếu 2017, tức là mức không báo động lần nào trong năm được coi là bình thường. Báo kèm quy tắc đếm báo mấy lần trong cùng năm đó. Không chọn ngưỡng theo 2018.
- **So sánh trên 2018**, dùng dự báo của `fixed` và `scheduled` (hai chính sách không bị quy tắc cảnh báo làm đổi dự báo): ngày mở của từng đợt, số đợt, số ngày mở, và 28 ngày sau khi mở có pinball cao hơn trung bình năm tham chiếu bao nhiêu.
- **Giới hạn:** chỉ so lúc cảnh báo mở. Chưa đo được huấn luyện lại theo quy tắc mới có làm dự báo tốt hơn không, vì việc đó cần đổi vòng lặp hằng đêm.

## Kết quả trên dữ liệu đến hết 2018

Chạy ngày 22/12/2026, sau khi phần phương pháp ở trên đã commit (`f75413f`). Số liệu nằm trong `reports/zenodo_change_points/`, `reports/zenodo_extra_2018/` và MLflow bàn làm việc. Khoảng trong ngoặc vuông là khoảng tin cậy 95%, khối 14 ngày; độ dài khối 7 và 28 ngày cho cùng kết luận.

**1. Điểm thay đổi.** Penalty được chọn là c = 8 (báo nhầm 4,2% số chuỗi mô phỏng). PELT tìm thấy một mốc: tuần 09/01/2017, mức trung bình tăng từ 409 lên 489 đơn vị mỗi tuần. Với nửa penalty, mốc này vẫn còn; với gấp đôi penalty, không còn mốc nào. Không có mốc nào trong năm 2018, nên PELT bỏ sót đợt tăng mùa xuân 2018 và không báo gì cho tháng 12.

**2. Tần suất huấn luyện lại.** Không phân biệt được ba tần suất trên năm 2018, trong khi mỗi ngày một lần tốn 365 lần huấn luyện thay vì 5.

| Huấn luyện lại mỗi | Số lần | Pinball gốc | Pinball sau hiệu chỉnh | MAE | Độ phủ | Số ngày vượt Q90 |
|---|---|---|---|---|---|---|
| 1 ngày | 365 | 3,971 | 3,975 | 12,37 | 79,5% | 42 |
| 7 ngày | 53 | 3,987 | 3,989 | 12,41 | 80,0% | 41 |
| 90 ngày | 5 | 3,978 | 3,983 | 12,36 | 78,9% | 47 |

Chênh lệch pinball gốc so với 90 ngày: 7 ngày +0,008 [−0,018; 0,030]; 1 ngày −0,008 [−0,036; 0,015].

**3. Cộng trung vị 14 ngày vào Q50: làm dự báo kém đi.** Sai lệch trung bình giảm từ 2,8 xuống 0,3–0,4 đơn vị, nhưng sai số tăng ở cả hai chính sách, nhiều nhất trong tháng 12.

| Chính sách | MAE trước → sau | MAE tháng 12 | Chênh pinball Q50 | Chênh pinball ba phân vị |
|---|---|---|---|---|
| `fixed` | 12,34 → 13,18 | 15,7 → 18,6 | +0,42 [0,10; 0,58] | +0,14 [0,03; 0,19] |
| `adaptive_6_retry` | 12,36 → 13,24 | 15,6 → 19,1 | +0,44 [0,10; 0,60] | +0,15 [0,03; 0,20] |

**4. Cảnh báo có xét độ lớn: không mở lần nào trong năm 2018**, vì tổng mức vượt không lần nào cao hơn mức lớn nhất của năm 2017. Quy tắc đếm đang dùng mở 7 đợt (72 ngày) trên `fixed` và 4 đợt (60 ngày) trên `scheduled`; trong năm tham chiếu 2017 nó cũng mở 3 đợt. Trong 28 ngày sau khi quy tắc đếm mở, pinball cao hơn mức tham chiếu trung bình 0,38 (`fixed`) và 0,72 (`scheduled`). Với ngưỡng này, quy tắc độ lớn bỏ qua cả đợt tháng 12.

Không kết quả nào cho lý do đổi model, chính sách hay tham số của lần chạy 2019. "Ngày đột biến" và "tốt hơn sớm hơn" đã bỏ, nên không đo.
