# MLOps cải thiện được gì so với quy trình ML truyền thống?

**Đề xuất ngày 23/12/2026 · Viết lại ngày 24/12/2026 · Xin ý kiến giảng viên hướng dẫn**

**Câu hỏi nghiên cứu:** Hệ thống MLOps mang lại những cải thiện có thể đo lường nào so với quy trình ML truyền thống?

Nhóm đề xuất so ba quy trình trên cùng dữ liệu, cùng mô hình ban đầu và cùng các ngày. Kết quả được báo cáo riêng theo bốn mặt: độ chính xác, an toàn khi thay mô hình, xử lý sự cố và công vận hành.

Số liệu đã có không cho thấy MLOps dự báo chính xác hơn rõ rệt. Vì vậy, thí nghiệm chính là **khả năng chặn mô hình kém trước khi đưa vào sử dụng**. Thí nghiệm này chưa chạy.

## Năm điểm xin ý kiến

| Cần quyết định | Đề xuất của nhóm |
|---|---|
| 1. ML truyền thống huấn luyện lại khi nào? | Thử hai mức: không huấn luyện lại và huấn luyện lại thủ công mỗi 90 ngày. |
| 2. Có thêm một nhánh phụ để tách nguyên nhân? | Có. Nhánh này theo lịch 90 ngày và có kiểm tra trước khi thay mô hình, nhưng không huấn luyện lại theo cảnh báo. |
| 3. Kết luận về độ chính xác thế nào? | Chỉ kiểm tra MLOps có kém hơn quá 1% hay không. |
| 4. Thế nào là mô hình kém? | Sai số cao hơn mô hình đang dùng trên 5% trong 90 ngày sau ngày quyết định. |
| 5. Nếu độ chính xác không tăng thì MLOps có được coi là có ích? | Có, nếu ba mặt còn lại cho thấy lợi ích. Chỉ kết luận đúng phần đã đo. |

## Ba quy trình được so sánh

| | ML truyền thống | Scheduled | Adaptive MLOps |
|---|---|---|---|
| Huấn luyện lại | Người làm, theo một trong hai mức ở điểm 1 | Tự động mỗi 90 ngày | Tự động mỗi 90 ngày hoặc khi có cảnh báo |
| Đánh giá mô hình mới | Người so sai số trên 28 ngày gần nhất | Không | Quality gate 28 ngày, rồi chạy song song (shadow) 14 ngày |
| Đưa vào sử dụng | Người thay nếu mô hình mới có sai số thấp hơn | Thay ngay | Tự động thay hoặc từ chối |
| Giám sát | Người kiểm tra định kỳ | Người kiểm tra định kỳ | Tự động mỗi đêm |
| Xử lý sự cố | Thủ công | Thủ công | Tự động ở những bước hệ thống hỗ trợ, còn lại do người xử lý |

Quy tắc của người vận hành được viết thành văn bản và khóa trước khi chạy. Nhờ đó, phần huấn luyện và thay mô hình của cả ba quy trình đều phát lại được trên dữ liệu cũ.

**Nhánh phụ.** Bản `scheduled` nhóm đã chạy có sẵn quality gate và shadow, nên không phải Scheduled trong bảng trên. Nhóm giữ bản này làm nhánh phụ:

- Adaptive so với nhánh phụ cho biết tác dụng của **huấn luyện lại theo cảnh báo**.
- Nhánh phụ so với Scheduled cho biết tác dụng của **kiểm tra trước khi thay mô hình**.

## Kết quả đã có

| Phương án | Served pinball 2018 | MAE 2018 | Served pinball 2019 | MAE 2019 |
|---|---:|---:|---:|---:|
| Không huấn luyện lại | 4,022 | **12,34** | 5,087 | 15,54 |
| Nhánh phụ (lịch 90 ngày, có gate và shadow) | 3,984 | 12,36 | **5,054** | 15,35 |
| Adaptive MLOps | **3,976** | 12,36 | 5,057 | **15,32** |

*Served pinball là điểm sai số của cả khoảng dự báo và dự báo chính mà người dùng nhận được. MAE là mức lệch trung bình của dự báo chính, tính bằng đơn vị tiểu cầu/ngày. Cả hai càng thấp càng tốt. Năm 2018 chấm 365 ngày, năm 2019 chấm 364 ngày.*

- **Huấn luyện lại theo cảnh báo chưa cho thấy lợi ích.** Năm 2019, Adaptive chênh với nhánh phụ +0,003 served pinball (khoảng tin cậy 95%: −0,027 đến 0,029).
- **So với không huấn luyện lại, lợi ích nhỏ và không ổn định.** Served pinball chênh −0,046 năm 2018 (−0,109 đến −0,003) và −0,030 năm 2019 (−0,087 đến 0,019). Theo MAE, không huấn luyện lại còn nhỉnh hơn trong năm 2018.
- **Quality gate chưa loại ứng viên nào.** Cả 11 ứng viên của hai năm đều qua gate. Shadow 14 ngày cũng [còn nhiễu](2026-12-20-bao-cao-tien-do.md).

ML truyền thống với lịch 90 ngày và Scheduled chưa được chạy. Các số trên cũng [cần được đo lại](../bang-chung-can-lam-lai.md) vì hệ thống đã chuyển sang nhận dữ liệu từng ngày.

## Bốn phép đo

### 1. Độ chính xác: MLOps có kém hơn không?

Chỉ số chính là served pinball trên cả năm, giữ như [giao thức 2019](../giao-thuc-2019.md). MAE được báo cáo kèm để dễ hiểu.

Lấy sai số của Adaptive trừ sai số của từng quy trình còn lại, kèm khoảng tin cậy 95% (paired block bootstrap, khối 14 ngày). Adaptive được coi là **không kém hơn** nếu cận trên của khoảng thấp hơn 1% sai số của quy trình được so, tức khoảng 0,05 với số liệu năm 2019.

Mức 1% lấy từ quy tắc nhóm từng dùng để chọn chính sách, chưa có căn cứ từ bệnh viện. Nhóm đã biết kết quả cũ, trong đó Adaptive đạt mức này so với hai phương án ở bảng trên. Vì vậy, lần đo lại không phải là kiểm chứng độc lập.

### 2. An toàn khi thay mô hình: có chặn được mô hình kém không?

**Đây là thí nghiệm chính.** Tại nhiều ngày bắt đầu trong năm, đưa cùng một mô hình mới cho cả ba quy trình và ghi lại quyết định thay hay giữ.

- **Mô hình đưa vào thử:** Ridge vừa huấn luyện, Ridge huấn luyện trên dữ liệu cũ và ba mô hình cây đã có. Ưu tiên mô hình thật. Mô hình bị cố ý làm hỏng, nếu dùng, được báo cáo riêng.
- **Cách xác định tốt hay kém:** so raw pinball (sai số trước khi hiệu chỉnh khoảng) với mô hình đang dùng trong 90 ngày sau ngày quyết định. Kém hơn trên 5% là mô hình kém. Bằng hoặc tốt hơn là mô hình tốt. Phần ở giữa được báo cáo riêng. Mức 5% bằng dung sai của quality gate hiện tại và chưa có căn cứ từ dữ liệu. Các quy trình không được thấy 90 ngày này khi quyết định.

| Chỉ số | Ý nghĩa |
|---|---|
| Tỷ lệ nhận nhầm | Số mô hình kém được đưa vào sử dụng / tổng số mô hình kém |
| Tỷ lệ từ chối nhầm | Số mô hình tốt bị từ chối / tổng số mô hình tốt |
| Sai số tăng thêm | Sai số người dùng phải chịu do nhận nhầm, từ chối nhầm hoặc thay chậm |

Scheduled không kiểm tra nên chắc chắn nhận mọi mô hình. Phép so có ý nghĩa nhất là Adaptive với ML truyền thống, nơi người vận hành cũng có đánh giá trước khi thay.

Các khoảng 90 ngày chồng lên nhau, nên nhiều ngày bắt đầu không có nghĩa là nhiều quan sát độc lập. Mỗi năm có nhiều nhất bốn khoảng không chồng lấn. Khoảng tin cậy phải tính theo khối thời gian và có thể vẫn rộng. Lượt chạy thử năm 2018 sẽ cho biết có bao nhiêu mô hình thật sự kém. Nếu quá ít, nhóm chỉ mô tả từng trường hợp, không kết luận về tỷ lệ.

### 3. Xử lý sự cố: khi nào MLOps phục hồi nhanh hơn?

Thời gian phục hồi của cách làm thủ công phụ thuộc vào việc bao lâu có người kiểm tra và xử lý mất bao lâu. Nhóm chưa có số liệu này từ bệnh viện. Thay vì chọn một giá trị, nhóm tính cho nhiều mức:

- Kiểm tra mỗi ngày, mỗi tuần hoặc mỗi tháng.
- Xử lý trong 1 giờ, 4 giờ hoặc 1 ngày.

Kết quả là **điểm hòa vốn**: MLOps phục hồi nhanh hơn khi người vận hành cần nhiều hơn bao nhiêu thời gian. Báo cáo kèm số ngày không có dự báo mới.

| Sự cố | Hệ thống hiện tại làm gì | Còn cần người? |
|---|---|---|
| Lần chạy bị lỗi | Thử lại hai lần, cách nhau 10 giây. Lượt chạy sau bù những ngày còn thiếu. | Có, nếu lỗi kéo dài |
| Số liệu đến muộn | Điền tạm, vẫn dự báo trong giới hạn số ngày thiếu cho phép | Không, trong giới hạn |
| Gõ sai nhưng đúng định dạng | **Chưa chặn được.** Trang nhập tay có hỏi lại khi số khác thường, nhưng trang này mặc định tắt. | Có |
| Số liệu cũ được sửa | Dừng và chờ duyệt | Có |
| Mô hình đang dùng kém đi | Cảnh báo trên màn hình. Huấn luyện lại nếu nhu cầu thực tế nhiều lần vượt cận trên. | Có, nếu cần quay về mô hình trước |

Cảnh báo hiện chỉ hiển thị trên màn hình, chưa gửi email hay tin nhắn. Khi cần người xử lý, thời gian của MLOps cũng phải tính cả lúc chờ có người mở màn hình.

### 4. Công vận hành: bớt được bao nhiêu thao tác?

Đếm số thao tác thủ công mỗi năm theo hướng dẫn vận hành của từng quy trình, gồm kiểm tra định kỳ, huấn luyện, đánh giá, thay mô hình và xử lý sự cố. Tính cả thao tác mà MLOps vẫn cần người làm.

Chỉ báo cáo số phút nếu có người ngoài nhóm làm thử và được bấm giờ. Công xây dựng và bảo trì hệ thống MLOps được nêu riêng vì đây là chi phí mà hai quy trình kia không có hoặc có ít hơn.

**Khả năng truy vết** được trình bày bằng bảng có hoặc không: tìm được phiên bản dữ liệu của một đêm cũ, tạo lại được dự báo đã phát hành, biết ai đã thay mô hình và vì sao.

## Cách chạy

1. Viết quy tắc cho ML truyền thống và Scheduled, xin giảng viên duyệt.
2. Chạy thử trên năm 2018 và sửa quy trình nếu cần.
3. Khóa quy tắc, ngày bắt đầu, danh sách mô hình và cách chấm điểm.
4. Chạy trên bản sao dữ liệu công khai năm 2019. Giữ nguyên kết quả cũ đã niêm phong.
5. Báo cáo cả bốn mặt, kể cả những mặt MLOps kém hơn. Không gộp thành một điểm chung.

## Kết luận có thể rút ra

| Nếu kết quả là | Được kết luận |
|---|---|
| Sai số không kém hơn quá 1% | MLOps giữ được độ chính xác trong mức đã chọn. Không được nói là chính xác hơn. |
| Nhận nhầm ít hơn ML truyền thống | MLOps an toàn hơn khi thay mô hình, kèm tỷ lệ từ chối nhầm |
| Nhận nhầm tương đương hoặc nhiều hơn | Chưa chứng minh được lợi ích của quality gate và shadow |
| Có điểm hòa vốn | MLOps phục hồi nhanh hơn trong điều kiện đã nêu, không phải trong mọi trường hợp |
| Số thao tác giảm | MLOps giảm công vận hành, kèm chi phí xây dựng và bảo trì |

## Giới hạn

- Dữ liệu là của một bệnh viện ở Nam Ninh, Trung Quốc. Kết quả không suy ra được cho bệnh viện khác.
- Hệ thống được điều chỉnh trên năm 2018, còn năm 2019 đã được xem. Cả hai năm đều không phải dữ liệu kiểm tra độc lập.
- ML truyền thống là quy tắc do nhóm viết và giảng viên duyệt, không phải quy trình quan sát được tại bệnh viện.
- Đây là phát lại dữ liệu cũ, chưa có nhân viên bệnh viện sử dụng.

## Thay đổi so với bản trước

- **Thêm ML truyền thống.** Bản trước chỉ có hai bên, và bên đối chứng đã tự chạy mỗi tối nên gần với Scheduled hơn.
- **Bỏ so sánh MAE trong 7 ngày sau sự cố.** Shadow cần 14 ngày có số thực tế, nên việc thay mô hình do sự cố không thể hoàn tất trong 7 ngày. Khác biệt đo được chủ yếu đến từ việc chạy lại và điền số thiếu.
- **Không dùng độ chính xác để đánh giá sự cố.** Trên năm 2019, thay dự báo của một ngày bằng trung bình 7 ngày chỉ làm sai số tăng trung bình 0,63 đơn vị, trong khi độ lệch chuẩn là 6,4. Theo ước tính sơ bộ, cần khoảng 800 sự cố như vậy mới đủ để phát hiện khác biệt.
- **Giữ served pinball làm chỉ số chính.** Bản trước chuyển sang MAE sau khi đã có kết quả 2019.

## Nghiên cứu tham khảo

- [Motamedi và cộng sự (2024)](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0297391) ghi nhận MAE của Lasso lần lượt là 5,15, 5,12 và 5,13 khi huấn luyện lại mỗi 7, 30 và 90 ngày với hai năm dữ liệu tiểu cầu.
- [Poenaru-Olaru và cộng sự (2025)](https://doi.org/10.1109/ISSRE66568.2025.00047) ghi nhận số lần huấn luyện lại giảm 50–67% khi dựa vào thay đổi phân phối dữ liệu. Tác động lên độ chính xác tùy chuỗi.
- [Critchfield và cộng sự (1985)](https://pubmed.ncbi.nlm.nih.gov/4061386/) đánh giá cả độ chính xác của dự báo tiểu cầu tự động, công của nhân viên và tỷ lệ tiểu cầu hết hạn.
