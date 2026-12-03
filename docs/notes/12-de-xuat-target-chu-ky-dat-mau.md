# Đề xuất: target theo chu kỳ đặt máu và hàm chi phí

> **Đề xuất, chưa code, chưa được chốt.** Cần nhóm và thầy quyết định các điểm ở mục 7 trước khi viết code (02/12/2026, sửa 03/12/2026).
> Thay cho cách hiện tại (dự báo 1 ngày tới, chi phí newsvendor theo ngày, tách cấp cứu / thường) vốn được thiết kế cho dữ liệu Zenodo, không khớp cách đặt máu được mô tả ở bệnh viện.
> Dữ liệu đầu vào theo [tài liệu 11](11-hop-dong-du-lieu-benh-vien.md): **nhật ký cấp phát** đã ẩn danh; số xuất x_t và số trả r_t theo ngày do code tính từ nhật ký. Nhật ký chưa chắc có số nhận về, tồn kho hay số hủy. Tài liệu này không ghi lịch giao, mức tồn hay con số nào của bệnh viện.

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–11 không nhắc lại.

### Bài toán và model
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Chu kỳ đặt máu | Order cycle | Khoảng thời gian từ lúc một đợt máu được giao tới đến lúc đợt kế tiếp tới; máu của đợt này phải đủ dùng trong khoảng đó |
| Đỉnh lũy kế | Peak cumulative net outflow | Trong một chu kỳ, cộng dồn (xuất − trả về) từng ngày; giá trị lớn nhất của tổng cộng dồn đó là số túi tối thiểu phải có ở đầu chu kỳ để không thiếu |
| Lead time | | Thời gian từ lúc đặt đến lúc máu được giao tới |
| Mức bù | Order-up-to level | Mức tồn mà mỗi lần giao sẽ bù lên tới. Cách hiện tại: một mức cố định cho mỗi chế phẩm × nhóm máu |

### Đánh giá và metric
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Block bootstrap | | Lấy mẫu lại theo từng khối ngày liền nhau (ví dụ từng tuần) để ước lượng sai số của kết quả mà không phá thứ tự thời gian |
| Đường đánh đổi | Trade-off curve | Đồ thị so hai mục tiêu ngược nhau (ở đây: tồn kho trung bình và số lần lấy khẩn); cách nào nằm dưới-trái hơn thì tốt hơn ở cả hai |
| FIFO | First in, first out | Túi vào kho trước thì xuất trước, để túi cũ không bị hết hạn |
| Hạn dùng | Shelf life | Số ngày một túi còn được dùng kể từ khi điều chế |

---

## 1. Quyết định cần hỗ trợ

Theo mô tả từ phỏng vấn (chưa kiểm chứng bằng dữ liệu): máu được giao theo lịch vài lần mỗi tuần, **khoảng cách giữa các lần giao không đều** (có một khoảng dài hơn qua cuối tuần), và trước mỗi lần giao nhân viên bù tồn lên **một mức cố định** cho mỗi chế phẩm × nhóm máu, không theo công thức.

Vậy quyết định là: **trước lần giao k, chọn mức bù S_k cho từng chế phẩm × nhóm máu.** Máu bù ở lần k phải đủ đến khi lần k+1 tới. Lúc đặt chỉ được dùng thông tin đã có đến lúc đặt.

Cách hiện tại của code (dự báo từng ngày, mỗi ngày tính riêng, không mang tồn sang hôm sau) không trả lời câu này:
- Khoảng giữa hai lần giao dài ngắn khác nhau, nên cần dự báo theo chu kỳ, không theo ngày.
- **Không được cộng phân vị của từng ngày** để ra phân vị của cả chu kỳ: tổng các phân vị 95% của từng ngày thường lớn hơn phân vị 95% của tổng (đặt dư); cộng lại không cho ra phân vị của chu kỳ.
- Máu trả về trong chu kỳ được dùng lại, nên số cần có ở đầu chu kỳ không chỉ phụ thuộc tổng xuất.

## 2. Target theo chu kỳ: ba lựa chọn

Với chu kỳ k gồm các ngày t = 1…L_k (L_k thay đổi theo chu kỳ), gọi xuất là x_t, trả về là r_t:

| | Target | Công thức | Ưu | Nhược |
|---|---|---|---|---|
| A | Tổng xuất | X_k = Σ x_t | Không bao giờ âm; dễ hiểu | Bỏ qua máu trả về, nên đặt dư khi trả về nhiều |
| B | Tổng ròng | N_k = Σ (x_t − r_t) | Gần với lượng thật sự dùng | Bỏ qua **thứ tự**: xuất nhiều đầu chu kỳ rồi trả về cuối chu kỳ thì giữa chu kỳ vẫn cần nhiều túi |
| C | **Đỉnh lũy kế** | P_k = max(0, lớn nhất theo t của Σ_{s≤t} (x_s − r_s)) | Đúng bằng số túi tối thiểu cần có ở đầu chu kỳ để không thiếu ngày nào (ở mức chi tiết theo ngày) | Khó giải thích hơn; nhạy với cách ghi ngày trả về |

**Đề xuất: dùng C làm target cho quyết định đặt máu, báo cáo thêm A và B để mô tả.** Dự báo trực tiếp phân vị của P_k (không cộng từ các ngày), hoặc mô phỏng nhiều đường đi theo ngày rồi lấy phân vị của P_k.

Ghi chú:
- Nhật ký có thời điểm từng sự kiện, nên nếu cần có thể tính đỉnh theo giờ thay vì theo ngày. Giờ chốt ngày (tài liệu 11) quyết định một chu kỳ gồm những giờ nào.
- C cần dòng trả ghi **thời điểm trả** (`returns_booked_on: return_date`). Nếu dòng trả ghi theo lần cấp phát gốc (`issue_date`) thì thứ tự bị mất, khi đó chỉ còn A hoặc B.
- Ròng theo ngày có thể âm (dữ liệu giả có những ngày như vậy). Bước kiểm tra hiện tại dừng khi gặp số âm, nên dự báo theo ngày bằng `net` sẽ không chạy. Target C và A không âm nên không gặp vấn đề này.

**Feature có sẵn lúc đặt:** độ dài chu kỳ, các thứ trong tuần mà chu kỳ phủ, ngày lễ trong chu kỳ, P của các chu kỳ trước (nhất là chu kỳ cùng vị trí trong tuần trước), lượng xuất và tỷ lệ trả về gần đây.

**Model, theo thứ tự từ đơn giản:** P của chu kỳ cùng vị trí tuần trước; trung bình vài tuần + khoản dự phòng theo phân vị sai số (như `moving_average_7_q`); gradient boosting phân vị trên bảng chu kỳ. Hai năm chỉ có khoảng vài trăm chu kỳ, nên model phức tạp khó có lợi.

## 3. Hàm chi phí không cần tách cấp cứu / thường

Dữ liệu Zenodo tách nhu cầu cấp cứu / thường, nên chi phí cũ phạt hai loại thiếu khác nhau. Dữ liệu bệnh viện theo contract không có cột đó. Đề xuất đo thiếu ở **mức hệ thống**: hết hàng thì phải lấy khẩn, bất kể bệnh nhân nào cần.

**Mô phỏng tồn kho theo ngày** cho mỗi chế phẩm × nhóm máu, có mang tồn sang ngày sau:
1. Ngày giao: nhận đủ để tồn lên S_k (có thể có lead time).
2. Mỗi ngày: xuất x_t theo FIFO; túi trả về quay lại kho nếu còn dùng được; túi quá hạn dùng bị hủy.
3. Không đủ để xuất thì lấy khẩn đúng phần thiếu.

**Bốn con số đo được**, không cần biết giá tiền:

| Ký hiệu | Đo gì |
|---|---|
| E | Số lần lấy khẩn (số ngày phải lấy khẩn) |
| U | Số túi lấy khẩn |
| H | Tồn kho trung bình (túi × ngày) |
| W | Số túi hủy vì hết hạn |

Chi phí tổng nếu cần một con số: **C = c_E·E + c_U·U + c_H·H + c_W·W**. Bệnh viện chưa cho giá của từng thành phần và nhân viên nói hầu như không thiếu, không hủy, nên **không tự đặt giá**. Đề xuất báo cáo chính:

- **Đường đánh đổi H theo E:** vẽ cách bù cố định và cách theo dự báo (đổi phân vị để có nhiều điểm). Câu hỏi chính: **với số lần lấy khẩn bằng hoặc ít hơn, tồn kho trung bình giảm được bao nhiêu?** Đây đúng là giá trị có thể có mà kế hoạch đã nêu (tồn thấp hơn với cùng mức an toàn, ít lần lấy khẩn, mức cuối tuần hợp lý hơn), và không cần hứa giảm thiếu hay hủy.
- C chỉ dùng để kiểm tra độ nhạy: thử nhiều tỷ lệ c_E / c_H và xem kết luận có đổi không.

Liên hệ với cách cũ: nếu bỏ qua tồn mang sang, chi phí mỗi chu kỳ gần với newsvendor trên P_k (thiếu thì phạt, dư thì tốn giữ kho), nên phân vị đặt hàng vẫn gần tỷ lệ c_thiếu / (c_thiếu + c_giữ). Nhưng có tồn mang sang và hạn dùng, nên mô phỏng mới là căn cứ cuối cùng.

## 4. Baseline và cách đánh giá

- **Baseline chính:** mức bù cố định, giống cách hiện tại. Chưa biết mức thật (không xin con số này vào tài liệu công khai). Nhật ký cấp phát không có tồn kho nên không ước lượng được mức này từ nhật ký: cần bệnh viện cho trực tiếp (chỉ lưu ở chỗ riêng tư) hoặc một bảng tồn kho riêng; nếu không có thì báo kết quả với nhiều mức giả định.
- Baseline phụ: P của chu kỳ cùng vị trí tuần trước; trung bình vài tuần.
- Backtest theo chu kỳ (rolling-origin), chỉ dùng dữ liệu trước lúc đặt.
- **12 tuần cuối để riêng, chỉ xem một lần** ở cuối. Không chọn gì trên đoạn này (rút kinh nghiệm từ việc dùng lại năm 2019 của Zenodo).
- Báo khoảng tin cậy bằng block bootstrap theo tuần.

## 5. Tiểu cầu

Theo phỏng vấn, tiểu cầu không giữ tồn (hạn dùng ngắn) và lấy khi cần. Khi đó không có mức bù, nên target theo chu kỳ không áp dụng. Đề xuất: tách tiểu cầu ra, chỉ dự báo theo ngày để lên kế hoạch và đếm số lần phải lấy; không đưa vào mô phỏng mức bù. Cần kiểm tra bằng dữ liệu xem có đúng là không giữ tồn không.

## 6. Cần thêm ngoài nhật ký cấp phát

| Thông tin | Nguồn | Nếu không có |
|---|---|---|
| Ngày và giờ giao, giờ đặt, lead time | Hỏi bệnh viện (nhật ký cấp phát không ghi lần nhận từ trung tâm máu) | Giả định lịch giao và lead time theo phỏng vấn, ghi rõ là giả định |
| Hạn dùng từng chế phẩm | Quy định chuyên môn; hỏi bệnh viện | Dùng giá trị theo tài liệu chuyên môn, ghi rõ nguồn |
| Mức bù cố định và có đổi không | Hỏi bệnh viện, hoặc bảng tồn kho riêng nếu xuất được | Báo kết quả với nhiều mức giả định |
| Tồn đầu kỳ | Bảng tồn kho riêng nếu xuất được | Giả định bắt đầu ở mức bù; bỏ vài tuần đầu khi đánh giá |

Ảnh hưởng tới code (để làm sau khi chốt): một bước dựng **bảng chu kỳ** từ số theo ngày (tính từ nhật ký) và lịch giao; một bước **mô phỏng tồn kho**; metric E, U, H, W và đường đánh đổi; backtest theo chu kỳ. Pipeline theo ngày hiện có được giữ làm baseline.

## 7. Cần quyết định

| # | Câu hỏi | Đề xuất |
|---|---|---|
| 1 | Target cho quyết định đặt máu | C (đỉnh lũy kế), báo cáo thêm A, B |
| 2 | Báo cáo chi phí | Đường đánh đổi tồn kho theo số lần lấy khẩn; chi phí gộp chỉ để kiểm tra độ nhạy |
| 3 | Tiểu cầu | Tách riêng, không mô phỏng mức bù |
| 4 | Mức chi tiết | Chế phẩm × ABO × Rh; nhóm Rh âm rất ít túi, có thể phải gộp |
| 5 | Lấy mức bù cố định ở đâu | Hỏi bệnh viện; nếu không có thì thử nhiều mức giả định |
| 6 | Thời gian để riêng | 12 tuần cuối, chỉ xem một lần |

**Chưa kiểm chứng:** toàn bộ mô tả quy trình đặt máu đến từ phỏng vấn; chưa thử C trên dữ liệu (kể cả dữ liệu giả); chưa biết có đủ chu kỳ để model phân vị ổn định không.
