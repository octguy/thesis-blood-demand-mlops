# Quyền IAM của bản ECS

**Trạng thái: chưa role hay policy nào được tạo.** Toàn văn nằm ở [iam/main.tf](iam/main.tf); tài liệu này giải thích và ghi rõ điều gì đã được kiểm tra bằng cách nào.

| Thuật ngữ | Nghĩa |
|---|---|
| Trust | Dịch vụ nào được dùng role |
| PassRole | Quyền giao một role cho dịch vụ AWS; giao được role mạnh thì cũng có luôn quyền của role đó |
| Session document | Mẫu quy định một phiên SSM được làm gì: mở shell, hay chỉ chuyển tiếp cổng |

Không dùng policy có sẵn của AWS, không có access key, không có IAM user, container không có task role.

## Role `bloodcast-demo-host` (máy EC2)

Trust: `ec2.amazonaws.com`. Một policy inline tên `host`:

| Action | Tài nguyên | Vì sao cần |
|---|---|---|
| `ecs:DiscoverPollEndpoint` | `*` (action này không nhận tài nguyên) | ECS agent tìm địa chỉ để kết nối |
| `ecs:RegisterContainerInstance`, `DeregisterContainerInstance`, `SubmitAttachmentStateChanges`, `SubmitContainerStateChange`, `SubmitTaskStateChange` | Cluster `bloodcast-demo` | Máy vào cluster và báo trạng thái task |
| `ecs:Poll`, `StartTelemetrySession` | Container instance của cluster này, kèm điều kiện `ecs:cluster` | Nhận lệnh; gửi số đo mà cảnh báo "service im lặng" dựa vào |
| `ssm:UpdateInstanceInformation`, `ssmmessages:Create/OpenControlChannel`, `Create/OpenDataChannel` | `*` | Session Manager. Đây là đúng policy tối thiểu trong tài liệu AWS |
| `ecr:GetAuthorizationToken` | `*` (bắt buộc) | Đăng nhập ECR |
| `ecr:BatchCheckLayerAvailability`, `BatchGetImage`, `GetDownloadUrlForLayer` | Repository `bloodcast` | Lệnh `backup`, `restore`, `restore-check` khi image không còn trên máy |
| `s3:GetObject` | `releases/*` | Tải gói phát hành |
| `s3:GetObject`, `PutObject`, `AbortMultipartUpload` | `backups/*` | Sao lưu, khôi phục. **Không có quyền xóa** |
| `sns:Publish` | Topic `bloodcast-demo-alerts` | Gửi cảnh báo |

So với hai policy có sẵn trước đây, máy **mất** các quyền: đọc mọi tham số Parameter Store, kéo mọi image ECR, tạo cluster, vào cluster khác, ghi mọi log group, nhận lệnh Run Command (`ec2messages`).

## Role `bloodcast-demo-execution` (ECS dùng khi khởi động task)

Trust: `ecs-tasks.amazonaws.com`, chỉ khi `aws:SourceAccount` là tài khoản này. Một policy inline tên `execution`:

| Action | Tài nguyên | Vì sao cần |
|---|---|---|
| `ecr:GetAuthorizationToken` | `*` (bắt buộc) | Đăng nhập ECR |
| Ba action kéo image như trên | Repository `bloodcast` | Kéo image của task |
| `logs:CreateLogStream`, `PutLogEvents` | Log group `/ecs/bloodcast-demo` | Nhật ký container |
| `ssm:GetParameters` (**chỉ khi bật Grafana**) | Một tham số mật khẩu Grafana | Đưa mật khẩu vào container |

Không cần `kms:Decrypt` vì tham số dùng khóa mặc định.

## Policy `bloodcast-demo-viewer` (người xem; không gắn cho ai)

| Action | Tài nguyên và điều kiện |
|---|---|
| `ssm:StartSession` | Máy có tag `Name = bloodcast-demo`, và `ssm:SessionDocumentAccessCheck = true` |
| `ssm:StartSession` | Document `bloodcast-demo-viewer`, chỉ nhận cổng 8501 (dashboard); thêm 3300 khi bật Grafana |
| `ssm:TerminateSession`, `ResumeSession`, `ssmmessages:OpenDataChannel` | Chỉ phiên do chính người đó mở |

### Rà các đường vòng

| Đường vòng | Kết quả | Cách biết |
|---|---|---|
| Bỏ trống tên document để mở shell mặc định | Bị từ chối | Mô phỏng |
| `SSM-SessionManagerRunShell`, `AWS-StartSSHSession`, `AWS-StartInteractiveCommand`, `AWS-StartNonInteractiveCommand` | Bị từ chối | Mô phỏng |
| Chuyển tiếp cổng tùy ý (`AWS-StartPortForwardingSession`) | Bị từ chối | Mô phỏng |
| Nhảy sang máy khác (`AWS-StartPortForwardingSessionToRemoteHost`) | Bị từ chối. Document riêng cũng không có tham số `host` | Mô phỏng, test offline |
| Cổng khác trong document riêng (4200, 5000, 8000, 9090, 22...) | Mẫu `^(8501)$` chỉ khớp 1 trong 65.536 giá trị (2 khi bật Grafana). Theo tài liệu, AWS kiểm tra mẫu ở API rồi SSM Agent kiểm tra lại | Test offline bằng `re` của Python, **chưa thử thật** với Java và Go |
| Run Command, ECS Exec, sửa hoặc tạo document, gắn tag cho máy khác | Bị từ chối | Mô phỏng |
| **Quyền khác đang có trên cùng tài khoản người xem** | **Không chặn được.** IAM cộng dồn: gắn thêm `AdministratorAccess` hay `AmazonSSMFullAccess` thì giới hạn mất tác dụng | Giả định phải giữ |
| **Trang `/operations` của API (cổng 8000)** | Người xem **không** tới được. Mở 8000 cho họ là mở cả `/export.zip` và `/metrics`; muốn họ xem thì nên hiện nội dung đó trong web ở 8501 | Đọc mã API, test offline |
| **Đưa mật khẩu `admin` của Grafana cho người xem** (khi bật Grafana) | **Vòng được một phần.** Admin tạo được nguồn dữ liệu trỏ tới `prefect-server:4200` hay `mlflow:5000` rồi gọi qua Grafana. Hãy tạo cho họ tài khoản Grafana vai trò Viewer; vai trò này không thêm được nguồn dữ liệu | Tài liệu Grafana, **chưa thử thật** |
| Dashboard chạy mã lạ nếu Streamlit bị khai thác | Container `dashboard` với tới MLflow và Prefect trong mạng bridge | Đọc cấu hình |
| Máy khác được đặt cùng tag `Name` | Người xem tới được cổng 8501 (và 3300) của máy đó | Đọc policy |

Phiên chuyển tiếp cổng **không ghi được nội dung** (giới hạn của Session Manager); chỉ CloudTrail cho biết ai mở phiên lúc nào.

## Người chạy `apply`

Terraform không tạo policy cho người này. Phần liên quan tới role, có sẵn trong `local.policies.pass_role`:

| Action | Tài nguyên | Điều kiện |
|---|---|---|
| `iam:PassRole` | Role `bloodcast-demo-host` | Chỉ giao cho `ec2.amazonaws.com` |
| `iam:PassRole` | Role `bloodcast-demo-execution` | Chỉ giao cho `ecs-tasks.amazonaws.com` |
| `iam:CreateServiceLinkedRole` | `AWSServiceRoleForECS` | Chỉ cho `ecs.amazonaws.com` |

Còn cần quyền tạo, đọc, sửa, xóa các tài nguyên trong [README](README.md). Role `thesis-admin` hiện có `AdministratorAccess`, tức **rộng hơn nhiều** so với mức này, nên giới hạn trên chỉ có tác dụng khi apply bằng một role riêng. Người tạo được role và policy vẫn có thể tự nâng quyền; muốn chặn thì cần permissions boundary, bản này chưa có.

## Quyền rộng còn lại

- **`*` của Session Manager trên máy:** thu hẹp sai thì mất đường vào máy duy nhất, nên giữ theo tài liệu AWS và chỉ siết sau khi đã thử thật.
- **Ai có root trên máy thì đọc được mật khẩu Grafana** (nếu bật) qua `docker inspect`, và ghi đè được bản sao lưu. Bucket giữ phiên bản bị ghi đè thêm 30 ngày.
- **Máy vẫn đăng ký được tên giả vào cluster này**, vì đó là việc ECS agent cần làm.

## Đã kiểm tra bằng gì

| Cách | Chứng minh được | Không chứng minh được |
|---|---|---|
| Test offline (`tests/test_aws_ecs.py`) | Nội dung policy đúng như bảng trên; Terraform không gắn policy nào khác | AWS hiểu policy ra sao |
| `iam simulate-custom-policy`, chỉ đọc, số tài khoản bịa | 42 trường hợp cho phép hoặc từ chối đúng như mong đợi | Giá trị khóa điều kiện do tôi nhập, không phải do SSM hay ECS gửi thật |
| `accessanalyzer validate-policy`, chỉ đọc | Bốn policy không có cảnh báo cú pháp hay bảo mật | Đủ quyền để chạy thật |
| Thử thật trên máy EC2 | **Chưa làm.** Các bước ở [KIEM-CHUNG](KIEM-CHUNG.md) | |
