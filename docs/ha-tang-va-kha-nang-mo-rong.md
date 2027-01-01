# Nhiều người cùng mở trang dự báo thì sao?

Trang đọc kết quả đã lưu qua `GET /snapshot`, không huấn luyện khi người dùng mở trang. [Cấu hình AWS](../infra/ecs/main.tf) tách dịch vụ ECS trên EC2 khỏi tác vụ đêm Fargate. Hai bên cùng cần PostgreSQL trên RDS. Cấu hình giữ một bản dịch vụ khi bật. Chưa có bằng chứng hệ thống tự tăng số bản khi đông người. Xem [cách triển khai và quay lại](../infra/ecs/CD.md).

**Phép đo cục bộ.** Chạy `PYTHONPATH=src python tools/benchmark_snapshot.py`. Mỗi lượt tạo SQLite tạm với số liệu giả, gọi API FastAPI trong tiến trình, kiểm tra dự báo mới nhất, số ngày và từng dòng lịch sử. Mỗi tổ hợp chạy ba lượt, đổi thứ tự giữa các lượt. Sau lần đọc đầu, mỗi lượt gửi tổng cộng 32 yêu cầu liên tiếp chia đều cho một hoặc bốn tác vụ. Bảng ghi trung vị qua ba lượt của từng chỉ số. P95 là thời gian mà ít nhất 95% yêu cầu trong một lượt hoàn tất.

| Ngày đã chấm | Tác vụ đọc | Lần đầu (ms) | P95 sau lần đầu (ms) | Yêu cầu đúng/giây |
|---:|---:|---:|---:|---:|
| 30 | 1 | 3,32 | 1,84 | 650 |
| 30 | 4 | 3,19 | 7,44 | 693 |
| 732 | 1 | 13,14 | 5,55 | 174 |
| 732 | 4 | 12,96 | 34,11 | 172 |
| 3.650 | 1 | 35,46 | 6,03 | 165 |
| 3.650 | 4 | 34,92 | 35,42 | 164 |

[Nhật ký đo](../reports/thesis_study/exploratory/snapshot.jsonl) ghi đủ 18 lần đọc đầu và 576 lần sau, không có lỗi. Máy Linux aarch64 bốn CPU dùng chung. Độ trễ gồm giải mã JSON, không gồm mạng, trình duyệt hoặc thời gian vẽ trang.

**Giới hạn thấy được.** API trả tối đa 732 ngày và dùng lại kết quả nếu kho chưa đổi. Do đó kho lớn hơn làm lần đầu chậm hơn, các lần sau trả cùng số dòng. Với 732 ngày, bốn tác vụ chờ lâu hơn và số yêu cầu đúng mỗi giây gần như giữ nguyên. Không thể suy ra số người dùng AWS từ phép đo này. Cần đo qua mạng với RDS khi vừa đọc vừa ghi, kiểm tra độ mới của dữ liệu sau một lần ghi rồi mới quyết định nhân bản dịch vụ đọc. Trong cùng một chuỗi, mỗi đêm phụ thuộc vào sai số và phiên bản của đêm trước. Muốn xử lý song song nhiều đơn vị cần tách lịch sử và kiểm soát quyền riêng cho từng nơi.
