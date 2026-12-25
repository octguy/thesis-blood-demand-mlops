# Giao thức tìm căn cứ cho từng giá trị

**Viết ngày 24/12/2026, trước khi chạy bất kỳ phép so nào dưới đây.** Yêu cầu của nhóm: mọi con số, ngưỡng và giá trị cấu hình đang dùng phải có căn cứ, **hoặc từ một phép so của chính nhóm, hoặc từ kết luận của một bài báo**. Lý do viết trong chú thích cấu hình không được tính. Danh sách mức được so nằm trong [basis_study.yaml](../configs/public/basis_study.yaml).

Yêu cầu này được đưa ra sau khi bước 1 và 2 đã chạy. Vì vậy một số giá trị đã được dùng trước khi có phép so, và phép so dưới đây có thể buộc phải làm lại các bước đó.

## Bốn loại căn cứ được chấp nhận

| Loại | Khi nào dùng | Cần ghi |
|---|---|---|
| So sánh | Có thể đo mức nào tốt hơn | Tệp kết quả, các mức đã so |
| Bài báo | Bài báo kết luận đúng điều đang dùng | Nguồn, trang hoặc mục, câu kết luận; đã mở và đọc |
| Hệ quả | Giá trị tính được từ giá trị khác đã có căn cứ | Phép tính |
| Không ảnh hưởng | Không có mức nào "tốt hơn" (hạt giống ngẫu nhiên, ngày đưa lỗi vào) | Kết quả cho thấy kết luận không đổi khi đổi giá trị |

Bài báo chỉ được dùng cho đúng điều nó kết luận. Bài báo ủng hộ một **cách làm** thì không phải căn cứ cho một **con số**.

Giá trị không có căn cứ nào trong bốn loại thì **bị bỏ khỏi hệ thống**, hoặc nếu buộc phải có thì ghi là giới hạn chưa giải quyết. Danh mục đầy đủ nằm trong `configs/public/decisions.yaml`; một phép kiểm tra tự động báo lỗi khi có giá trị cấu hình không có mục tương ứng.

## Quy tắc chung

- **Giữ** giá trị đang dùng nếu không mức nào tốt hơn nó rõ ràng: khoảng tin cậy 95% của mức giảm pinball nằm hoàn toàn trên 0, khối 14 ngày.
- Nếu có mức tốt hơn rõ ràng thì **đổi** sang mức có pinball thấp nhất trong số đó và chạy lại mọi bước phụ thuộc.
- Nếu giá trị đang dùng cũng không tốt hơn rõ ràng so với "không có" thì ghi là **lựa chọn thực dụng**, không viết là đã chứng minh có lợi.
- Đo trên trung bình bảy mô hình theo từng ngày, để không thiên vị mô hình nào.
- Mỗi lần chỉ đổi một giá trị. Tác động khi đổi nhiều giá trị cùng lúc không được đo.
- Nhiều phép so được làm cùng lúc, nên có thể có phép "rõ ràng" do ngẫu nhiên. Báo tổng số phép so, và ghi kèm kết luận có giữ nguyên với khối 7 và 28 ngày không.

## A. Nền tảng mô hình (chọn trên 2017, xem lại trên 2018)

Dùng bộ biến và thông số đã chọn ở bước 1 và 2, huấn luyện lại mỗi 30 ngày. Vì bộ biến và thông số đó được chọn khi mức nền là 90 ngày, phép so có lợi cho giá trị đang dùng; phải nêu điều này.

1. **Mức nền** (`level_window`): không dùng mức nền, 28, 56, 90, 180, 365 ngày.
2. **Số ngày tối thiểu để có mức nền:** 14, 28, 56.
3. **Trung bình gần đây:** không có, 7, 14, 28 ngày.
4. **Các độ trễ** trong hai nhóm ngắn và vừa.
5. **Số ngày trước và sau lễ:** 3, 7, 14.
6. **Thông số dùng ở bước 1:** lặp lại bước 1 với thông số đã dò. Báo nhóm biến có đổi không và pinball năm 2017 và 2018 khác bao nhiêu. Chỉ đổi nếu tốt hơn rõ ràng trên 2017.
7. **Khoảng 80%:** so với 50, 90, 95% theo hai số đo trên 2017 và 2018: độ phủ lệch bao nhiêu so với mức danh nghĩa, và số ngày nằm ngoài mỗi cận. Pinball không so được giữa các mức khác nhau. Giữ 80% nếu không mức nào có độ lệch nhỏ hơn rõ ràng. Mức người dùng cần vẫn phải hỏi bệnh viện.

## B. Cạnh của lưới dò

Bước 2 chọn cấu hình nằm ở cạnh lưới cho ElasticNet (`alpha=1`, `l1_ratio=0.2`), HistGBDT (300 vòng) và XGBoost (300 vòng), nên chưa biết giá trị tốt hơn có nằm ngoài lưới không. Thử các mức kế tiếp trên 2017, giữ nguyên các thông số khác, riêng ElasticNet thử cả tổ hợp với mức đã chọn. Chỉ thay nếu tốt hơn rõ ràng; khi đó chấm lại mô hình ấy ở bước 2 và 3. Mô hình khởi đầu không nằm ở cạnh.

## C. Nhịp 30 ngày dùng ở bước 1 và 2

Đọc từ bước 3, đã chạy mọi mô hình với mọi nhịp trên 2018: mô hình đứng đầu có đổi khi đổi nhịp không. Nếu đổi thì nêu rõ, vì lựa chọn mô hình khởi đầu phụ thuộc vào nhịp.

## D. Chính sách C (phát lại trên 2018)

Chạy cùng các phép thử của [giao thức thử ngưỡng](giao-thuc-nguong.md), sau khi đã có $k$, $D$ và $m$.

1. **Chỉnh khoảng:** cửa sổ và $\gamma$. Xét theo độ phủ trung bình bảy mô hình: giữ giá trị đang dùng nếu không mức nào gần 80% hơn rõ ràng.
2. **Cửa sổ đếm ngày vượt khoảng:** 14, 28, 56 ngày. Mỗi cửa sổ dùng mức cảnh báo có tỷ lệ báo động giả theo lý thuyết gần nhất với mức đã chọn, để so độ dài chứ không so độ nhạy.
3. **Cửa sổ so mô hình** và **khoảng cách hai lần so:** 14, 28, 56 ngày.
4. **Shadow:** thêm 7 và 21 ngày vào các mức 0, 14, 28, 42. Chỉ dùng bội số của 7 để mỗi thứ trong tuần xuất hiện số lần như nhau.
5. **Mức hỏng ±5, ±10, ±20%:** không chọn mức nào. Kết quả là đường cong cho biết shadow bắt được lỗi từ cỡ nào; thêm mức ±2,5 và ±40% để thấy hai đầu.

## E. Cách tính thống kê

1. **Khối 14 ngày:** tính độ dài khối tự động theo Politis và White (2004), bản sửa của Patton, Politis và White (2009), trên chuỗi chênh lệch của từng quyết định. Báo quyết định nào đổi khi dùng khối 1, 7, 28 ngày hoặc độ dài tự động.
2. **10.000 lần lấy mẫu và hạt giống 42:** lặp lại mọi quyết định với 1.000, 10.000, 50.000 lần và mười hạt giống. Quyết định nào đổi thì ghi là sát ngưỡng.
3. **Mốc mỗi tuần, khối 6 mốc, nhìn trước 90 ngày:** báo kết luận có đổi với các mức khác.

## F. Kiểm tra dữ liệu và phép đối chiếu

1. **"Cao gấp ba lần mức thường gặp":** với 1,5, 2, 3 và 5 lần, đếm số ngày thật năm 2016–2018 bị báo nhầm và số lần gõ thừa một số 0 bị bắt. Chọn mức nhỏ nhất không báo nhầm ngày nào; nếu mọi mức đều báo nhầm thì chọn mức có ít lần báo nhầm nhất mà vẫn bắt được mọi lần gõ thừa.
2. **Đưa lỗi vào ngày 15:** lặp lại với ngày 1, 8 và 22.
3. **Sai lệch cho phép 1e-8:** đo sai lệch thật giữa hai cách tính và so với các mức từ 1e-6 đến 1e-12. Mức dùng phải lớn hơn sai lệch do làm tròn và nhỏ hơn chênh lệch nhỏ nhất giữa hai mô hình khác nhau.

## Thứ tự

A, B, C chạy trước. Nếu có giá trị phải đổi, các bước phụ thuộc chạy lại **trước khi** thử ngưỡng. Sau đó chạy giao thức thử ngưỡng, rồi D và E. F chạy trước phần đưa lỗi của năm 2019. Năm 2019 không được dùng để chọn bất kỳ giá trị nào.

## Thay đổi

Các thay đổi dưới đây được ghi trước khi chạy bất kỳ phép so nào, sau khi đọc [tài liệu](can-cu-tai-lieu.md).

1. **D.3, cửa sổ so mô hình:** thêm mức 84 ngày. Turkulainen 2022 thấy 12 tuần có sai số thấp nhất trên dữ liệu tạo thêm và dữ liệu Phần Lan (ở Hà Lan là 6 tuần; khác biệt trên dữ liệu thật phần lớn không có ý nghĩa thống kê), nên không thử mức này là thiếu.
2. **E.1:** nhóm dùng moving-block bootstrap (khối chồng nhau, không nối cuối với đầu). Công thức độ dài khối của Politis và White (2004) cho circular bootstrap cũng dùng cho moving-block; bản sửa 2009 không đổi nó. Code được kiểm tra với Bảng 1 và 3 của bản sửa. Độ trễ dùng để ước lượng theo cách của hai gói đã công bố (`np` trong R, `arch` trong Python); hiểu sát chữ của bài 2004 thì nhỏ hơn một ngày trễ.
3. **A.2, số ngày tối thiểu:** giá trị này chỉ quyết định ngày bắt đầu huấn luyện. Vì vậy mỗi mức được huấn luyện từ ngày sớm nhất nó cho phép; mọi phép so khác dùng chung một ngày bắt đầu.
4. **E.3, khoảng cách các mốc:** khi đổi khoảng cách, khối vẫn trải 42 ngày (6 mốc cách nhau 7 ngày), vì các mốc gần nhau dùng chung những ngày sau đó.
5. **D.2, mức cảnh báo tương đương:** dùng công thức chính xác cho 28 ngày độc lập thay cho mô phỏng 4.000 năm.
6. **D.3, cửa sổ 84 ngày:** 84 ngày đầu năm 2018 chưa đủ cửa sổ nên chưa được so, nhiều hơn cửa sổ 28 ngày là 56 ngày. Đoạn khởi động năm 2017 chỉ dành cho chỉnh khoảng. Mọi mức vẫn chấm trên đủ 365 ngày.
7. **F.1, "mức thường gặp"** là mức nền 90 ngày, tính từ các ngày trước đó.

**24/12/2026, sau lần rà soát độc lập, vẫn trước khi chạy phép so nào.**

8. **D.2:** chỉ xét những mức cảnh báo cao hơn số ngày vượt cận trên theo lý thuyết (10% số ngày của cửa sổ). Dưới mức đó cảnh báo mở gần như thường trực.
9. **E.1 và E.2** lặp lại cả quyết định về shadow khi bỏ lỗi "quên cộng mức nền" và kết luận độ nhạy của cảnh báo với khoảng cách 14 ngày.
10. **"Bằng nhau"** nghĩa là lệch không quá khoảng 3,55e-12 lần giá trị: khoảng 400 ngày cộng dồn, sai số mỗi ngày tối đa 40 bước làm tròn của máy, nhân 2,2e-16. Mức cũ 1,5e-8 không có phép tính nào đứng sau.
11. **F.1:** xét mọi ngày đã có mức nền, kể cả những ngày chưa đủ biến cho mô hình.
12. **F.2:** ngày thật có nhu cầu bằng 0 thì đổi dấu, thêm số 0 hay ghi 0 không tạo ra lỗi nào, nên không tính là lỗi đã đưa vào.
13. **F.3:** nếu thiếu ngày ở một trong hai cách tính, hoặc không mức nào nằm giữa hai giới hạn, thì phép kiểm tra **không đạt**; không giữ mức cũ.
14. **E, mức tin cậy 95%:** lặp lại mọi quyết định với 90% và 99%. Quyết định nào đổi thì ghi là sát ngưỡng, như các phép so khác ở mục E.

**24/12/2026, sau khi đã chạy xong. Đây là ghi chú khi đọc kết quả, không đổi quy tắc nào.**

- **F.1 chọn 5 lần, thay cho 3 lần.** Mức 3 báo nhầm 2 trong 1.068 ngày thật; mức 5 không báo nhầm ngày nào và bắt 1.031 trong 1.068 lần gõ thừa số 0. Xem thêm sau khi có kết quả: mức 4 cũng không báo nhầm và bắt 1.051 lần. Mức 4 không có trong danh sách định trước nên không được chọn. Cảnh báo cũ trong code (3 lần phân vị 99%) bắt 948 lần.
- **Shadow 28 ngày là lựa chọn thực tế, không phải kết luận chắc chắn.** Với 10.000 lần lấy mẫu, 8 trong 10 hạt giống chọn 21 ngày; với 50.000 lần thì cả 10 đều chọn 21. Tỷ lệ mô hình kém lọt qua gần như nhau: 12,0% với 21 ngày, 11,2% với 28 ngày. Nhóm giữ 28 theo đúng quy tắc đã định; mức này chặt hơn một chút và chờ thêm 7 ngày.
- **Mức cảnh báo 7 trong 28 ngày** giữ nguyên với mọi độ dài khối, số lần lấy mẫu và hạt giống đã thử, kể cả với khoảng tin cậy 99%. Nhưng ở 99%, mức này không còn tốt hơn rõ ràng so với không cảnh báo. (Sửa 25/12/2026: bản trước viết nhầm là mức được chọn thay đổi.)
