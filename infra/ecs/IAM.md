# Quyền IAM

**Trạng thái (27/12/2026): năm role đầu đã được tạo và đang dùng; `bloodcast-deploy` chỉ có khi đặt `github_subject`.** Toàn văn nằm ở [iam/main.tf](iam/main.tf); trang này giải thích và ghi rõ điều gì đã kiểm tra bằng cách nào.

| Thuật ngữ | Nghĩa |
|---|---|
| Trust | Dịch vụ nào được dùng role |
| PassRole | Quyền giao một role cho dịch vụ AWS; giao được role mạnh thì cũng có luôn quyền của role đó |
| Execution role | Quyền để ECS kéo image, đọc mật khẩu và ghi nhật ký; ứng dụng không dùng được |
| Task role | Quyền của chính ứng dụng trong container |
| Session document | Mẫu quy định một phiên SSM được làm gì: mở shell, hay chỉ chuyển tiếp cổng |

Không dùng policy có sẵn của AWS, không có access key, không có IAM user. **Không role nào xóa được tệp trên S3.**

## Sáu role

| Role | Ai dùng | Được làm gì |
|---|---|---|
| `bloodcast-host` | Máy EC2 | Vào cluster này, báo trạng thái task, mở phiên SSM. **Không** đọc S3, không đọc mật khẩu |
| `bloodcast-execution` | ECS, lúc khởi động task | Kéo image từ repository `bloodcast`, ghi một log group, đọc đúng ba mật khẩu và khóa `tunnel-token` trong SSM |
| `bloodcast-service` | Container của task 24/7 | Đọc và ghi `mlflow/*` trên S3 |
| `bloodcast-nightly` | Container `nightly` | Đọc `mlflow`, `source`, `versions`, `history`, `backups`; ghi `mlflow`, `source`, `versions`, `backups` |
| `bloodcast-scheduler` | EventBridge Scheduler | Chạy đúng task `bloodcast-nightly` trong cluster này, và giao hai role mà task đó cần |
| `bloodcast-deploy` | GitHub Actions, chỉ lượt chạy trên `main` của repo này | Chép image vào ECR, đăng ký bản mới cho hai task, đổi bản của service, ghi `app-digest`. Không đụng mạng, quyền hay database; không xóa được gì. Vì chọn được image nên gián tiếp có quyền của ứng dụng: xem [CD.md](CD.md#rủi-ro-còn-lại) |

Ba role của container và role của Scheduler chỉ dùng được từ chính tài khoản này (`aws:SourceAccount`).

`bloodcast-service` gắn cho cả task, nên API, dashboard, Prometheus và Grafana về mặt kỹ thuật cũng dùng được quyền S3 của MLflow. Tách riêng thì phải chia thành nhiều task.

## Quyền trong database

| Tài khoản | Ai dùng | Quyền |
|---|---|---|
| `bloodcast` | MLflow, `nightly` | Chủ database |
| `bloodcast_reader` | API, Grafana | Chỉ đọc kho vận hành; không đọc được bảng của MLflow. Do `job.sh load` tạo |

Mật khẩu nằm ở SSM Parameter Store (`/bloodcast/...`), do người vận hành tự tạo. Terraform đọc mật khẩu database kiểu `ephemeral` và ghi kiểu `write-only`, nên không có trong state hay plan.

`tunnel-token` là khóa để máy EC2 nối vào Cloudflare Tunnel. `tunnel.sh setup` lấy nó từ Cloudflare và ghi thẳng vào SSM.

Đổi mật khẩu: ghi giá trị mới vào SSM, tăng `db_password_version`, `apply`, rồi cho service chạy lại. Mật khẩu của `bloodcast_reader` chỉ được đặt lại khi chạy `job.sh load`.

## Policy `bloodcast-viewer` (người xem; không gắn cho ai)

| Action | Tài nguyên và điều kiện |
|---|---|
| `ssm:StartSession` | Máy có tag `Name = bloodcast`, và `ssm:SessionDocumentAccessCheck = true` |
| `ssm:StartSession` | Document `bloodcast-viewer`, chỉ nhận cổng 8501 (dashboard) và 3300 (Grafana) |
| `ssm:TerminateSession`, `ResumeSession`, `ssmmessages:OpenDataChannel` | Chỉ phiên do chính người đó mở |

### Rà các đường vòng

| Đường vòng | Kết quả | Cách biết |
|---|---|---|
| Bỏ trống tên document để mở shell mặc định | Bị từ chối | Mô phỏng |
| `SSM-SessionManagerRunShell`, `AWS-StartSSHSession`, `AWS-StartInteractiveCommand`, `AWS-StartNonInteractiveCommand` | Bị từ chối | Mô phỏng |
| Chuyển tiếp cổng tùy ý (`AWS-StartPortForwardingSession`) | Bị từ chối | Mô phỏng |
| Nhảy sang máy khác (`AWS-StartPortForwardingSessionToRemoteHost`) | Bị từ chối. Document riêng cũng không có tham số `host` | Mô phỏng, test offline |
| Cổng khác trong document riêng (5000, 8000, 9090, 22...) | Mẫu `^(8501|3300)$` chỉ khớp 2 trong 65.536 giá trị. Theo tài liệu, AWS kiểm tra mẫu ở API rồi SSM Agent kiểm tra lại | Test offline bằng `re` của Python, **chưa thử thật** với Java và Go |
| Run Command, ECS Exec, sửa hoặc tạo document, gắn tag cho máy khác | Bị từ chối | Mô phỏng |
| **Quyền khác đang có trên cùng tài khoản người xem** | **Không chặn được.** IAM cộng dồn: gắn thêm `AdministratorAccess` hay `AmazonSSMFullAccess` thì giới hạn mất tác dụng | Giả định phải giữ |
| **Trang `/operations` của API (cổng 8000)** | Người xem **không** tới được. Mở 8000 cho họ là mở cả `/export.zip` và `/metrics`; muốn họ xem thì nên hiện nội dung đó trong web ở 8501 | Đọc mã API, test offline |
| **Đưa mật khẩu `admin` của Grafana cho người xem** | **Vòng được một phần.** Admin tạo được nguồn dữ liệu trỏ tới MLflow (`10.40.0.10:5000`) rồi gọi qua Grafana. Hãy tạo cho họ tài khoản Grafana vai trò Viewer; vai trò này không thêm được nguồn dữ liệu | Tài liệu Grafana, **chưa thử thật** |
| Dashboard chạy mã lạ nếu Streamlit bị khai thác | Container `dashboard` với tới MLflow qua địa chỉ của máy | Đọc cấu hình |
| Máy khác được đặt cùng tag `Name` | Người xem tới được cổng 8501 và 3300 của máy đó | Đọc policy |

Phiên chuyển tiếp cổng **không ghi được nội dung** (giới hạn của Session Manager); chỉ CloudTrail cho biết ai mở phiên lúc nào.

## Người chạy `apply`

Terraform không tạo policy cho người này. Phần liên quan tới role có sẵn trong `local.policies.pass_role`: chỉ giao năm role trên, mỗi role cho đúng dịch vụ của nó, và tạo service-linked role của ECS.

Role `thesis-admin` hiện có `AdministratorAccess`, tức **rộng hơn nhiều** so với mức này, nên giới hạn trên chỉ có tác dụng khi `apply` bằng một role riêng.

## Quyền rộng còn lại

- **`*` của Session Manager trên máy:** đúng theo tài liệu AWS. Thu hẹp sai thì mất đường vào máy duy nhất.
- **Ai có root trên máy** thì đọc được các mật khẩu qua `docker inspect`.
- **EventBridge gửi thư qua SNS** không kèm điều kiện nguồn, theo đúng mẫu của AWS.

## Đã kiểm tra bằng gì

| Cách | Chứng minh được | Không chứng minh được |
|---|---|---|
| Test offline (`tests/test_aws_ecs.py`) | Nội dung policy đúng như trên; Terraform không gắn policy nào khác | AWS hiểu policy ra sao |
| Test với PostgreSQL thật (`tests/test_postgres_store.py`) | `bloodcast_reader` không ghi được, không đọc được bảng MLflow | |
| Mô phỏng IAM (đợt trước, ngày 25/12) | Policy của người xem, vốn chỉ thêm cổng 3300 từ đó | Các role mới **chưa** mô phỏng |
| Thử thật trên AWS | **Chưa làm** | |
