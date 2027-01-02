# Vì sao chọn các giá trị này

Tóm tắt để đọc nhanh những giá trị có ảnh hưởng đến dự báo hoặc đến quyết định của hệ thống. Sổ đầy đủ, gồm mọi con số trong cấu hình, là [`configs/public/decisions.yaml`](../configs/public/decisions.yaml); `tools/check_decisions.py` báo lỗi khi một con số bị đổi mà chưa so lại.

**Cách so.** Đo bằng pinball (sai số của ba phân vị 0,1, 0,5 và 0,9; thấp hơn là tốt hơn). "Rõ ràng" nghĩa là trung bình tốt hơn và cả khoảng tin cậy 95% nằm về phía tốt hơn. Mức đang dùng chỉ bị thay khi có mức khác tốt hơn rõ ràng. Biến và thông số mô hình được so trên 2017; nhịp huấn luyện lại và các ngưỡng được so trên 2018. Không dùng năm 2019.

**Điều phải nhớ khi đọc:** phần lớn giá trị được giữ vì *không mức nào tốt hơn rõ ràng*. Điều đó không chứng minh chúng là tốt nhất. Riêng phần bổ sung có 39 phép so có thể làm đổi một giá trị, mỗi phép ở mức 95%, nên một vài kết quả có thể do ngẫu nhiên.

**Đọc thêm.** [Mỗi lựa chọn tốt khi nào, không tốt khi nào](bang-lua-chon.md), gồm cả cách chấm điểm và cách cập nhật mô hình. [Thí nghiệm ngày 01/01/2027](ket-qua-tot-nhat-khi-nao.md) cho thấy so bảy mô hình mỗi 28 ngày tốt hơn chờ cảnh báo 7 trong 28 ngày.

## 1. Dữ liệu cho thấy rõ là có ích

| Giá trị | So với | Kết quả |
|---|---|---|
| Biến nhu cầu hôm trước | Bỏ biến này | Pinball trung bình của bảy mô hình tăng từ 3,7056 lên 3,8388 (3,6%). Cả bảy mô hình đều kém đi |
| Chạy song song (shadow) trước khi thay mô hình | Không chạy song song | Tỷ lệ mô hình hỏng lọt qua giảm 49 điểm phần trăm |
| Báo số cao bất thường khi vượt 5 lần mức thường ngày | 1,5, 2 và 3 lần | 5 là mức nhỏ nhất không báo nhầm ngày nào trong 1.068 ngày, và bắt được 1.031 trên 1.068 lần gõ thừa một số 0. Mức cũ (3) báo nhầm 2 ngày nên đã đổi |
| Chặn một lần huấn luyện lại khi dự báo của bản mới khác bản đang dùng, trung bình 28 ngày gần nhất, quá 2,5958 túi | Không chặn; hai cách chặn khác | Trên 2018 chặn 2.765 trên 3.311 bản cố ý làm hỏng và 484 trên 602 bản học số liệu hỏng, đổi lại 2 trên 301 lần huấn luyện bình thường. Mức 2,5958 là phân vị 95 của năm 2017; tỷ lệ chặn nhầm 5% do nhóm chấp nhận, không phải dữ liệu tìm ra. Nguồn: [`II/result.yaml`](../reports/thesis_study/method_review/II/result.yaml) |

**Giới hạn dưới khi vận hành.** Ngày 28/12/2026, phép thử G8 làm mất chữ số cuối của 60, khiến tổng 66 còn 12 mà hệ thống vẫn nhận. Từ đó hệ thống hỏi thêm khi tổng dưới 1/5 mức thường ngày. Nhóm dùng lại hệ số 5 theo chiều ngược lại. Ngày 01/01/2027, [phép so riêng cho giới hạn dưới](ket-qua-tot-nhat-khi-nao.md#hai-lựa-chọn-chưa-từng-được-so) cho thấy 1/5 có căn cứ: trong 1.068 ngày, mức này hỏi thừa 6 ngày và bắt được 1.064 lần gõ thiếu chữ số cuối. Không mức nào từ 1/2 đến 1/10 tốt hơn ở cả hai mặt. Kết quả không báo nhầm ở bảng trên vẫn chỉ áp dụng cho phía cao.

**Quy tắc khi tái lập.** Các kết quả đã lưu của S1, S2, B, C, các bảng lỗi và số thao tác của người ở [T7](ket-qua-kiem-tra-do-ben.md) dùng quy tắc cũ cho tổng mới nhất (bằng 0 hoặc trên 5 lần mức nền). `run_policy_study.py` giữ quy tắc đó cho cả `run_fault_study.py`, và `run_method_review.py` cũng dùng quy tắc cũ khi tạo lỗi. A giữ danh sách kiểm tra cũ. Các bảng này không tính những lần xác nhận số thấp theo quy tắc vận hành mới.

**Đối chiếu sau khi sửa.** Chạy lại `daily.run_day` với cấu hình diễn tập 2018 và Production 2019, xác nhận đúng các số thấp của Zenodo và ghi “chưa biết” cho 01/03/2019. So với `daily_scores.csv` của C, cả 730 dự báo dùng cùng mô hình theo từng ngày. Sai lệch tuyệt đối lớn nhất của ba phân vị trước và sau chỉnh khoảng là $7{,}11 \times 10^{-14}$ túi năm 2018 và $2{,}13 \times 10^{-13}$ túi năm 2019, trong biên $10^{-8}$.

## 2. Giữ vì không mức nào tốt hơn rõ ràng

| Giá trị | Đã so với | Kết quả thay đổi bao nhiêu |
|---|---|---|
| Biến trễ 2 và 3 ngày | Chỉ 2; từ 2 đến 6 | Kém hơn 0,0017 và 0,0084 |
| 7 ngày trước và sau ngày lễ | Các độ dài khác | Mức tốt nhất trong số đó (14 ngày) chỉ hơn 0,0009 |
| Thông số của ba mô hình cây | 29 phép so | Không mức nào thắng rõ ràng |
| Khoảng dự báo 80% | 50%, 90%, 95% | Không mức nào có độ phủ sát mục tiêu hơn rõ ràng. Bệnh viện cần mức nào thì phải hỏi |
| Điền ngày thiếu bằng số của 7 ngày trước | Số hôm trước; trung vị bốn ngày cùng thứ | Số hôm trước hơn 0,0059 (0,15%), không rõ ràng. Thử thêm tám cách đo khác, lựa chọn không đổi |

## 3. Lựa chọn thực dụng

Ở nhóm này, dữ liệu không cho thấy giá trị đang dùng tốt hơn rõ ràng so với cách đơn giản hơn, hoặc kết luận thay đổi khi đổi cách đo.

| Giá trị | Vì sao chỉ là lựa chọn thực dụng |
|---|---|
| Huấn luyện lại mỗi 90 ngày | Không tốt hơn không huấn luyện lại một cách rõ ràng: chỉ hơn 0,0009 trên 2018, khoảng tin cậy từ −0,0160 đến 0,0135. Giữ vì đây là nhịp thưa nhất trong các nhịp không kém rõ ràng, và tốn ít nhất |
| Cảnh báo khi 7 trong 28 ngày vượt cận trên | Theo quy tắc đã khóa, mức 7 thắng: tính trung bình khi lần lượt bắt đầu từ từng mô hình, giảm 0,0421 so với không cảnh báo (khoảng tin cậy 0,0079 đến 0,0899). **Nhưng toàn bộ phần lợi đến từ một sự kiện.** Xem mục 4 |
| So các mô hình trên 28 ngày gần nhất | 14, 56 và 84 ngày đều kém hơn 0,0524, và cũng do đúng sự kiện đó |
| Mức nền trung bình 90 ngày | Tốt hơn không dùng mức nền 0,0415, chưa rõ ràng |
| Trung bình 7 ngày gần nhất | Bỏ đi thì kết quả gần như không đổi (0,0024) |
| Chỉnh khoảng dự báo theo 56 ngày | Độ phủ gần 80% hơn trung bình 3,6 điểm phần trăm, chưa rõ ràng |
| Shadow đúng 28 ngày | Không phân biệt được với 21 ngày: 8 trong 10 hạt giống ngẫu nhiên khác chọn 21 |
| Mức ý nghĩa 95%, khối 14 ngày, 10.000 lần lấy mẫu | Quy ước. Với 99%, mức cảnh báo vẫn là 7 nhưng không còn tốt hơn rõ ràng so với không cảnh báo; độ dài shadow đổi khi đổi số lần lấy mẫu hoặc hạt giống |
| Ba phân vị có trọng số bằng nhau | Nếu chỉ xét phân vị 0,9 thì Lasso đứng đầu, không phải mô hình khởi đầu |

## 4. Một sự kiện đứng sau kết quả của cảnh báo

Trong phép thử năm 2018, mức 7 dẫn đến bốn lần thay mô hình: bốn trong bảy mô hình (Ridge, ElasticNet, LightGBM, XGBoost) cùng được thay bằng hồi quy phân vị vào ngày 25 và 26/04/2018 (với shadow 14 ngày; với shadow 28 ngày thì vào ngày 09 và 10/05). Bốn lần thay này có chung nguyên nhân và chung kết quả, nên chỉ đáng tin như **một** lần quan sát, không phải bốn. Khoảng tin cậy không cho thấy điều đó: nó lấy mẫu lại các ngày, không lấy mẫu lại các sự kiện.

- Mô hình được thay vào chính là mô hình khởi đầu của hệ thống. Vì vậy kết quả chỉ nói: nếu bắt đầu bằng một mô hình kém hơn thì cảnh báo có thể đưa về mô hình tốt. Với mô hình khởi đầu thật, cảnh báo không dẫn đến lần thay nào trong 2018 và không có lợi gì đo được.
- Với shadow 14 ngày, là cách mức 7 được chọn, các mức bên cạnh không cho kết quả tương tự: pinball là 3,9942 ở mức 4, 4,0049 ở mức 5, 3,9880 ở mức 6, 3,9436 ở mức 7, 3,9797 ở mức 8 và 3,9857 khi không có cảnh báo. Một mức thật sự tốt thường có các mức lân cận cũng khá tốt. Với shadow 28 ngày, mức 4 và mức 6 cũng giảm khoảng 0,025 so với không cảnh báo, chưa rõ ràng (khoảng tin cậy từ −0,010 đến 0,071); mức 7 giảm 0,0401. Mức 5 và mức 8 gần như không khác (−0,006 và 0,005).
- Với cửa sổ so 14, 56 hoặc 84 ngày, cảnh báo cùng thời điểm lại chọn HistGBDT thay vì hồi quy phân vị. Đó là toàn bộ khác biệt giữa các cửa sổ.

Mức 7 và cửa sổ 28 ngày vẫn được dùng vì quy tắc chọn đã khóa trước khi chạy. Báo cáo không được viết rằng phép thử *chứng minh* cảnh báo có ích.

## 5. Không ảnh hưởng đến kết quả

- **Hạt giống của ba mô hình cây:** mười hạt giống cho dự báo giống hệt nhau, vì với thông số đang dùng các mô hình không lấy mẫu ngẫu nhiên theo dòng hay cột.
- **Khoảng cách 28 ngày giữa hai lần so mô hình:** với mức cảnh báo 7 đang dùng, 14, 28 và 56 ngày cho cùng kết quả trên 2018. Ở mức 4 và 5 thì kết quả có khác.
- **Nhịp huấn luyện lại khi chọn mô hình khởi đầu (30 ngày):** nhịp nào từ 1 đến 90 ngày cũng cho cùng mô hình khởi đầu.
- **Biến trễ 7, 14 và 28 ngày:** không mô hình nào đang dùng nhóm này. Với thông số đã dò, mô hình khởi đầu có chọn chúng, nên không được viết là biến trễ dài vô ích.

## 6. Đã bỏ

| Đã bỏ | Vì sao |
|---|---|
| Mức thắng tối thiểu 1%, 2%, 5% khi thay mô hình | Không mức nào tốt hơn 0% rõ ràng |
| Cho phép mô hình mới kém hơn tối đa 5% | Mô hình mới phải tốt hơn, nên mức này không còn tác dụng |
| Cho phép sẵn một ngày thiếu | Không phân biệt được ngày nào thiếu. Nay người dùng phải xác nhận từng ngày |
| Hỏi lại khi số nằm ngoài khoảng của 365 ngày trước | Không có căn cứ và khác với quy tắc của lượt chạy đêm |

## 7. Chỉ để báo người, không thuộc chính sách

Bảy cảnh báo khác: sai số cao (hai mức), độ phủ thấp (hai mức), nhu cầu dưới cận dưới, PSI (hai mức). Nghiên cứu **không giữ** chúng làm quy tắc: sau khi sáu loại mở, 28 ngày tiếp theo không kém hơn rõ ràng; PSI 0,25 mở quá ít lần để kết luận. Chưa thử khả năng phát hiện số liệu gõ sai của chúng.

Production vẫn đo và hiện chúng, vì người xem cần biết những tuần vừa qua ra sao. Chúng tả điều đã xảy ra, **không** báo trước điều sắp xảy ra, và không bao giờ mở, chặn hay đổi một lần so sánh, huấn luyện lại, chạy thử hay thay mô hình (`tests/test_policies.py` kiểm tra điều này). Sai số và độ phủ mỗi thứ chỉ có **một** mức: vượt mọi cửa sổ 28 ngày của giai đoạn khởi động (112 ngày) của chính hệ thống. Mức đặt tay trước đây (1,5 lần và 15 điểm phần trăm) đã bỏ, vì mức đo được luôn chạm trước nên chúng không bao giờ hiện ra. Mức đo từ 112 ngày thấp hơn mức đo từ cả một năm, nên cảnh báo mở nhiều hơn; đó là lý do nó chỉ để báo người.

## 8. Dữ liệu này không trả lời được

- Bệnh viện chấp nhận sai số bao nhiêu, và cần khoảng 80% hay mức khác.
- Người của quy trình truyền thống kiểm tra số liệu bao lâu một lần. Nhóm giả định mỗi tuần, và báo kèm mỗi ngày và mỗi tháng.
- Kết quả có đúng với bệnh viện khác không.
- Cảnh báo vượt cận trên có thật sự báo trước dự báo xấu đi không: trong hai năm, tính trên cả bảy mô hình, nó chỉ mở 16 lần vào 8 ngày khác nhau.

## Nguồn

Quy tắc viết trước khi chạy: [phần chính](giao-thuc-can-cu.md), [phần bổ sung](giao-thuc-can-cu-bo-sung.md), [thử ngưỡng](giao-thuc-nguong.md). Kết quả: `reports/thesis_study/`. Bài báo đã đọc: [tài liệu làm căn cứ](can-cu-tai-lieu.md); chưa bài nào tự nó đủ để chọn một con số của hệ thống.
