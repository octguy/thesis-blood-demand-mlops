# Kế hoạch AWS

**Trạng thái (26/12/2026): đã chốt thiết kế "tách đôi", chưa tạo gì trên AWS.** Mã, chi phí và cách vận hành: [infra/ecs](../infra/ecs/README.md). Thứ tự triển khai: [TRIEN-KHAI.md](../infra/ecs/TRIEN-KHAI.md).

| Thuật ngữ | Nghĩa |
|---|---|
| Launch type | Nơi ECS chạy container: EC2 (máy của mình) hoặc Fargate (AWS cấp máy theo từng lượt) |
| Replay | Phát lại năm 2019 nhanh hơn thời gian thật, mỗi đêm cách nhau vài chục giây |

## Quyết định

| Việc | Chọn | Lý do |
|---|---|---|
| Dịch vụ 24/7 | MLflow, FastAPI, dashboard, Prometheus, Grafana trên một máy EC2 nhỏ trong ECS | Nhẹ, và luôn phải mở |
| `nightly` | Fargate, 20:00 mỗi ngày | Chỉ chạy vài phút mỗi đêm |
| Database | RDS PostgreSQL | Hai nơi cùng dùng; AWS tự vá lỗi và sao lưu |
| Tệp của MLflow | S3 | Máy EC2 thay được bất cứ lúc nào |
| Lịch sử | Chạy sẵn trên máy cá nhân đến 30/11/2019 rồi nạp lên | Còn 31 đêm của tháng 12 để chạy thật. Dữ liệu hết ngày 31/12/2019 và không bịa thêm |
| Đặt lịch | EventBridge Scheduler thay Prefect | Bớt một dịch vụ 24/7 |
| Người xem | Chỉ nhóm, qua SSM. Không có cổng vào từ internet | Không cần ALB, tên miền, đăng nhập |
| Triển khai | Lần đầu bằng tay | CD chỉ thêm sau khi bản trên AWS đã chạy tốt |

SQLite vẫn là mặc định ở máy cá nhân, trong test và cho dữ liệu bệnh viện. PostgreSQL chỉ dùng khi đặt `BLOODCAST_STORE_URL`, và chương trình từ chối biến này với dữ liệu bệnh viện.

## Phương án đã bỏ

| Phương án | Vì sao bỏ |
|---|---|
| Một máy 8 GB chạy mọi thứ, SQLite, phát lại cả năm (chốt ngày 25/12) | Khoảng 97 USD/tháng; máy phải đủ lớn cho lúc train dù chỉ train vài phút. Xem lại: `git show 485624d:infra/ecs/main.tf` |
| Tất cả trên Fargate | Đắt hơn cho các dịch vụ 24/7 |
| Kubernetes (EKS) | Riêng phần điều khiển đã khoảng 73 USD/tháng |

## Mở rộng sau này

| Khi cần | Đổi gì |
|---|---|
| Nhiều người xem hơn | `instance_type` lớn hơn |
| Database không được ngừng | `db_multi_az = true` |
| Người ngoài nhóm xem | Thêm ALB, HTTPS và đăng nhập; chỉ mở dashboard |
| Nhiều bệnh viện | Mỗi nơi một schema và một lịch riêng, chung RDS và MLflow |
| Dữ liệu bệnh viện thật | Chưa được phép. Phải quyết định về pháp lý và bảo mật trước, rồi mới sửa mã |

## Còn thiếu

- Duyệt `terraform apply`.
- Đo RAM trên AWS để xác nhận máy 2 GB là đủ.
- Ngày báo cáo, để tính ngày dọn. Gói Free của tài khoản hết hạn ngày 19/02/2027.
