# Thông tin cần bổ sung cho khóa luận

Cập nhật: 23/12/2026. Kết quả của diễn tập 2018 và lần chạy 2019 không nằm ở đây; chúng có dấu `[CHỜ KẾT QUẢ]` và được gom ở Phụ lục B của `bao-cao.pdf`.

## Phần A. Thông tin chỉ Thịnh cung cấp được

### A1. Hành chính

| # | Cần gì | Dùng ở đâu |
|---|---|---|
| 1 | Họ tên đầy đủ, MSSV, khoa, ngành, bằng (Kỹ sư hay Cử nhân) | Bìa, slide 1 |
| 2 | Học vị, họ tên giảng viên hướng dẫn | Bìa, slide 1 |
| 3 | Tên đề tài tiếng Việt và tiếng Anh đúng như đề cương đã duyệt. Hồ sơ đang có hai tên khác nhau, xem B1 | Bìa, slide 1 |
| 4 | Số và ngày quyết định lập hội đồng, danh sách thành viên, năm bảo vệ | Trang hội đồng, bìa |
| 5 | Lời cảm ơn | Trang lời cảm ơn |
| 6 | Mẫu trình bày của khoa: phông, lề, khoảng cách dòng, thứ tự chương, số trang tối thiểu và tối đa, kiểu trích dẫn | Toàn bài |
| 7 | Thời lượng trình bày và hỏi đáp. Kịch bản hiện ước tính 14 phút cho 14 slide, chưa đọc thử | `kich-ban.tex` |
| 8 | Mục tiêu và câu hỏi nghiên cứu theo đề cương đã duyệt | Mục 1.2 |

### A2. Bệnh viện

| # | Cần gì | Dùng ở đâu |
|---|---|---|
| 9 | Có được nêu tên bệnh viện không, và được nêu những gì về dữ liệu | Mục 1.1, 1.3 |
| 10 | Hiện nay bệnh viện ước lượng nhu cầu tiểu cầu thế nào, ai làm, lúc nào | Mục 1.1, 3.1 |
| 11 | Số liệu hoặc nguồn cho thấy bệnh viện cần dự báo này (thiếu, hủy, thời gian đặt) | Mục 1.1 |
| 12 | Yêu cầu đã khảo sát, nếu có: người được hỏi, ngày, nội dung | Mục 3.1 |
| 13 | Đánh giá của người dùng, nếu có. Hiện bài ghi là chưa có | Mục 7.2, slide 13 |

### A3. Phân công

| # | Cần gì | Dùng ở đâu |
|---|---|---|
| 14 | Họ tên, MSSV của thành viên làm hạ tầng. Lịch sử Git chỉ có tên tài khoản `octguy` | Mục 1.4, 4.9, slide 2 |
| 15 | Bảng phân công được cả hai xác nhận. Đặc biệt: ai làm Docker Compose, CI, Prometheus, Grafana. Bài đang viết hạ tầng và DevOps là của thành viên kia, theo yêu cầu của Thịnh; tên tác giả trong Git không khớp hoàn toàn với cách chia này | Mục 1.4, 4.9 |
| 16 | Mô tả phần hạ tầng do thành viên đó viết. Bài mới ghi những gì thấy trong Git: k3s, Argo CD, Ansible đã gỡ ngày 20/12; Terraform trên bộ giả lập AWS ở nhánh `feat/ops-replay-clock`, chưa gộp | Mục 4.9 |
| 17 | Hai người nộp chung một quyển hay hai quyển | Cấu trúc bài |

### A4. Lý do và sự kiện chưa được ghi ở đâu

| # | Cần gì |
|---|---|
| 18 | Vì sao dùng Prefect, MLflow, Streamlit, Grafana, FastAPI mà không dùng công cụ khác. Bài chỉ mô tả, không nêu lý do |
| 19 | Vì sao phần dư lấy đúng 365 ngày, và lưới mức phạt của Ridge là 0.001 đến 100 |
| 20 | Vì sao chọn dung sai cổng 5% và khoảng cách 14 ngày. Tệp cấu hình ghi là chưa có căn cứ; bài viết đúng như vậy |
| 21 | Vì sao chọn bộ Zenodo mà không chọn bộ khác |
| 22 | Vì sao không thử học sâu. Hội đồng có thể hỏi |
| 23 | Đơn vị đo của bộ Zenodo. Trang Zenodo và bài báo gốc (Liang và cộng sự 2026) đều không nêu. Địa điểm Nam Ninh đã có nguồn là bài báo này. Có thể hỏi tác giả |
| 24 | Nguyên nhân nhu cầu tăng tháng 12/2018, nếu biết. Bài ghi là chưa biết |
| 25 | Nguyên nhân ba lượt đêm lỗi trong lần chạy staging cũ ngày 22/12/2026, nếu muốn nhắc đến. Đọc lại từ bản sao lưu: một lượt (13:00:54 UTC) trùng lúc bộ lập lịch được tạo lại khi triển khai bản mới; hai lượt còn lại (11:44:22, đêm 04/04/2018, và 12:44:21 UTC) không còn nhật ký container nên chưa rõ nguyên nhân. Bài hiện không nhắc |
| 26 | Đóng góp và điểm mới, bằng lời của Thịnh và được giảng viên duyệt. Mục 1.6 chỉ liệt kê những phần kiểm tra được trong mã nguồn |

## Phần B. Lựa chọn đang chờ Thịnh

| # | Lựa chọn | Đề xuất | Lý do của đề xuất |
|---|---|---|---|
| B1 | Tên đề tài. `thesis-decisions.md`: "Research and Application of DevOps and MLOps for Managing the AI Model Lifecycle, with a Demonstration Application". README: "Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện" | Dùng tên trong đề cương đã duyệt. Nếu còn đổi được, chọn tên gần README và ghi rõ "tiểu cầu" | Bài chỉ có tiểu cầu và chưa triển khai tại bệnh viện |
| B2 | Có đưa kết quả trên dữ liệu bệnh viện vào bài không | Không, trừ khi bệnh viện cho phép bằng văn bản | Quy tắc của dự án cấm đưa số liệu này vào Git; `report/` nằm trong Git |
| B3 | Ảnh giao diện đều từ lần chạy cũ | Chụp lại toàn bộ sau lần chạy 2019. Không nộp bài với ảnh cũ | Ảnh có số của mô hình không còn dùng |
| B4 | Câu hỏi nghiên cứu ở Mục 1.2 | Giữ câu hiện tại, xin giảng viên duyệt trước khi xem kết quả 2019 | Tránh việc chỉnh câu hỏi theo kết quả |
| B5 | Cổng chất lượng nghiêng về ứng viên (báo cáo 20/12, mục 5, câu hỏi cho giảng viên) | Giữ và nêu là hạn chế, như đã quyết định ở Q5 | Đổi lúc này phải chạy lại mọi nghiên cứu |
| B6 | Ai giữ mã băm của gói 2019 | Gửi `SHA256SUMS` cho giảng viên qua thư ngay sau khi đóng gói | Có một mốc thời gian nằm ngoài máy của nhóm |
| B7 | Trình diễn trực tiếp hay dùng ảnh | Dùng ảnh trong slide, mở sẵn hệ thống để trả lời câu hỏi | Ít phụ thuộc mạng và máy; vẫn chứng minh được khi hội đồng yêu cầu |
| B8 | Có nêu kết quả 2019 cũ (commit `7d37a41`) cạnh kết quả mới ở Mục 6.4.4 không | Có, một bảng nhỏ | Cho người đọc thấy những gì đã được xem trước |
| B9 | Giấy phép mã nguồn (đang tạm hoãn, Q7) | Chọn trước khi công khai mã hoặc phát gói cho người khác | Không có giấy phép thì người nhận không rõ được dùng thế nào |
| B10 | Dấu thập phân: báo cáo dùng dấu chấm, kịch bản đọc dùng dấu phẩy | Giữ dấu chấm trong báo cáo nếu mẫu của khoa cho phép | Khớp với giao diện và tệp kết quả |
