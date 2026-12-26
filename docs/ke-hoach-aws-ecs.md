# Kế hoạch AWS: chạy trên Amazon ECS

**Trạng thái (25/12/2026): đã chọn ECS, chưa triển khai.** Mã Terraform nằm ở [infra/ecs](../infra/ecs/README.md): mới kiểm tra offline, chưa `plan`, chưa `apply`.

Những gì đã chốt và còn thiếu: [Quyết định](#quyết-định). Thứ tự làm: [Lộ trình](#lộ-trình).

| Thuật ngữ | Nghĩa |
|---|---|
| Cluster | Nhóm logic chứa các task và service của ECS |
| Task definition | Bản khai báo container: image, CPU/RAM, biến, volume, thứ tự khởi động |
| Task / Service | Một lần chạy của task definition / bộ giữ cho đủ số task luôn chạy |
| Launch type | Nơi task chạy: Fargate (AWS lo máy chủ) hoặc EC2 (mình có máy trong cluster) |
| Task role / Execution role | Quyền của ứng dụng trong container / quyền để ECS kéo image, đọc secret, ghi log |

"ECS trên EC2" vẫn là ECS: ECS điều phối container trên máy EC2 thuộc cluster.

## Phạm vi

Bản demo **phát lại** (`OPS_MODE=replay`) năm 2019 từ dữ liệu công khai Zenodo. Không phải bản live, và không có dữ liệu bệnh viện.

## Giả định

Sai một giả định thì xem lại các bảng bên dưới.

- Image `bloodcast` lấy từ GHCR, nơi CI đang đẩy lên ([docker.yml](../.github/workflows/docker.yml)), và GHCR ở chế độ riêng tư như repo.
- Grafana là tùy chọn, mặc định tắt (cập nhật 25/12/2026: chưa có image nào qua bước quét lỗ hổng). Khi bật mới cần secret mật khẩu quản trị.
- Lúc chạy, ứng dụng không cần gọi internet; đường ra internet chỉ để kéo image và nạp dữ liệu Zenodo. Chưa kiểm chứng trên ECS.

## Dịch vụ AWS

**Nền tảng, phương án nào cũng dùng**

| Dịch vụ | Dùng để |
|---|---|
| ECS | Cluster, task definition, service |
| VPC, subnet, security group | Mạng cho task hoặc cho máy trong cluster |
| IAM | Quyền triển khai và các role mà phương án cần: execution role (kéo image riêng tư, đọc secret, ghi `awslogs`), role của máy nếu dùng EC2, task role nếu container gọi API của AWS |

**Phụ thuộc lựa chọn** (đã chốt cái nào: xem [Quyết định](#quyết-định))

| Nhu cầu | Các lựa chọn | Điều kiện và phụ thuộc |
|---|---|---|
| Registry cho image | **GHCR** (CI đang dùng) hoặc **ECR** | GHCR riêng tư: ECS cần thông tin đăng nhập; trên Fargate phải đặt trong Secrets Manager qua `repositoryCredentials` [1]. ECR: cấp quyền bằng IAM, nhưng phải thêm bước đẩy image |
| Image Grafana | GHCR hoặc ECR | Chưa có trên registry nào; ECS không build image khi triển khai |
| Log container | **CloudWatch Logs** (`awslogs`, khuyến nghị), hoặc driver khác | Không phải điều kiện của ECS: `logConfiguration` là tùy chọn. Fargate hỗ trợ `awslogs`, `splunk`, `awsfirelens`; EC2 có thêm `json-file` và các driver khác [2] |
| Secret | Secrets Manager hoặc SSM Parameter Store | Chỉ cần khi có secret: mật khẩu Grafana, mật khẩu RDS. Riêng đăng nhập registry qua `repositoryCredentials` phải dùng Secrets Manager |
| Nơi giữ bản sao lưu | S3, EBS snapshot, hoặc tải về máy | Bắt buộc có một cách khi trạng thái nằm trên ổ của task (phương án B) |
| Trạng thái | EC2 và EBS, hoặc RDS PostgreSQL | Theo [quyết định 1](#1-launch-type-và-nơi-lưu-trạng-thái-phải-chọn-cùng-nhau) |
| Truy cập | Systems Manager, hoặc ALB, ACM, tên miền và đăng nhập | Theo [quyết định 2](#2-truy-cập) |
| Đường ra | IP công khai, NAT gateway, VPC endpoint | Theo [quyết định 3](#3-đường-ra-internet) |
| Cảnh báo chi phí | AWS Budgets | Nên có, không bắt buộc |

Nguồn AWS: [1] [image từ registry ngoài AWS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/private-auth.html), [2] [LogConfiguration](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_LogConfiguration.html), [3] [VPC endpoint của ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html), [4] [đường ra internet của ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/networking-outbound.html).

## Ràng buộc quyết định thiết kế

1. **SQLite dùng chung.** `bootstrap`, `scheduler`, `verifier`, `api` và `grafana` cùng mở volume `ops-data` ([docker-compose.yml](../docker-compose.yml)). Chỉ được có một `scheduler`, và không đặt SQLite trên EFS/NFS ([tài liệu bàn giao, mục 3](ban-giao-devops.md)).
2. **EBS do ECS gắn không giữ dữ liệu cho service.** Mỗi task gắn được tối đa một volume, phải là volume mới, và volume của task thuộc service luôn bị xóa khi task dừng ([tài liệu AWS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/ebs-volumes.html)). Thay task là mất lịch sử nếu không khôi phục từ bản sao lưu.
3. **Không chạy hai bản cùng lúc.** Khi cập nhật phải dừng task cũ rồi mới chạy task mới, nếu không sẽ có hai `scheduler` cùng ghi.

## Quyết định

**Đã chốt ngày 25/12/2026:**

| Việc | Chọn |
|---|---|
| Nơi chạy và trạng thái | Phương án A: ECS trên một máy EC2, SQLite trên EBS |
| Người xem | Chỉ nhóm, chuyển tiếp cổng qua SSM. Không có cổng vào và không có URL công khai cho dashboard; không ALB |
| Đường ra | IP công khai của máy và internet gateway, **chỉ để đi ra** (cổng 443). Không NAT. Không có đường ra thì SSM, ECS, ECR, S3 đều ngừng: [mục Mạng](../infra/ecs/README.md#mạng) |
| Registry, nhật ký | Theo cấu hình đã viết: ECR; CloudWatch Logs giữ 7 ngày |
| Bản sao lưu | S3 giữ mỗi bản 90 ngày, **không phải mãi mãi**. Trước khi dọn phải có một bản ngoài AWS đã khôi phục thử: [cách làm](../infra/ecs/README.md#8-giữ-bản-cuối-trước-khi-dọn) |
| Triển khai | Lần đầu bằng tay; CD chỉ tích hợp sau khi bản trên AWS đã chạy và đạt kiểm chứng |
| Bản nháp EC2/Compose cũ | Đã bỏ khỏi cây mã để không `apply` nhầm. Xem lại: `git show 9cf1361:infra/aws/main.tf` |

**Còn thiếu, phải có trước khi `apply`:**

- Email nhận cảnh báo. Để trống thì `plan` dừng.
- Ngày báo cáo, để tính ngày dọn (đề xuất: rà lại 14 ngày sau báo cáo; không tự động xóa).
- Loại gói và credit còn lại của tài khoản. Gói Free hết hạn thì mất cả dữ liệu trên S3, dù chưa tới 90 ngày.
- Ai duyệt `apply`, ai giữ quyền vận hành.

Các mục dưới ghi lại những phương án đã cân nhắc.

### 1. Launch type và nơi lưu trạng thái (phải chọn cùng nhau)

| Phương án | Được | Mất |
|---|---|---|
| **A. ECS trên EC2**, một máy, SQLite trên EBS của máy | Giữ nguyên SQLite; thay task không mất dữ liệu; ít sửa mã nhất | Phải quản lý một máy; task bị ghim vào máy đó; không có HA |
| **B. Fargate**, mọi container trong một task, EBS của task | Không quản lý máy chủ; giữ nguyên SQLite | Mỗi lần thay task phải khôi phục từ bản sao lưu; cả hệ thống dừng và chạy cùng nhau |
| **C. Fargate**, nhiều service, MLflow và Prefect trên RDS, artifact trên kho dùng chung như S3 | Tách được service, đúng kiểu cloud nhất | Kho vận hành vẫn là SQLite: phải viết lại `ops/store.py`, API và nguồn dữ liệu Grafana mới tách được; tốn RDS |

Đã chọn A cho demo, vì không phải sửa kho dữ liệu sát hạn. C là hướng dài hạn.

### 2. Truy cập

- **Chỉ nhóm (đã chọn):** chuyển tiếp cổng qua Systems Manager. Trang web và MLflow vẫn dùng địa chỉ `127.0.0.1` như hiện nay.
- **Hội đồng có đường link:** ALB, HTTPS, tên miền và đăng nhập; chỉ mở dashboard. Prefect và MLflow không có đăng nhập nên không đưa ra ngoài. Cần sửa thêm các địa chỉ liên kết đang trỏ về `127.0.0.1`.

### 3. Đường ra internet

| Cách | Tới được đâu |
|---|---|
| Subnet công khai, máy có IP công khai (đã chọn) | Mọi nơi; security group chặn hết chiều vào |
| Subnet riêng tư với NAT gateway | Mọi nơi [4] |
| Subnet riêng tư chỉ với VPC endpoint | **Chỉ các dịch vụ AWS có endpoint đã tạo.** Không tới được GHCR, Docker Hub hay Zenodo |

VPC endpoint vì vậy không thay được NAT nói chung. Muốn bỏ NAT ở subnet riêng tư thì phải đủ cả ba điều:

1. Mọi image, kể cả Prometheus (Docker Hub) và Grafana, đã nằm trên ECR.
2. Dữ liệu Zenodo được nạp bằng đường khác, ví dụ đóng sẵn vào image hoặc đặt trên S3.
3. Có endpoint cho từng dịch vụ AWS được dùng: ECR kèm S3 (ECR lưu các lớp image trên S3) [3], CloudWatch Logs nếu dùng `awslogs`, Secrets Manager hoặc SSM nếu dùng.

Như vậy, giữ GHCR đồng nghĩa với cần IP công khai hoặc NAT.

## Lộ trình

Lộ trình theo phương án A. Mỗi giai đoạn chỉ bắt đầu khi điều kiện vào đã đủ. Lệnh cụ thể nằm ở [infra/ecs/README.md](../infra/ecs/README.md); danh sách kiểm cho lần đầu ở [TRIEN-KHAI.md](../infra/ecs/TRIEN-KHAI.md).

| # | Giai đoạn | Điều kiện vào | Làm gì | Xong khi |
|---|---|---|---|---|
| 0 | Chốt quyết định | | Bổ sung phần còn thiếu ở [Quyết định](#quyết-định); xem gói và credit trong Billing | Có email, người duyệt, ngày báo cáo |
| 1 | Đưa mã ECS lên `main` | CI của `main` xanh | Mở PR cho phần ECS (không kèm CD), merge bằng **merge commit**; PR #12 khi đó tự được ghi là đã merge; bật bảo vệ `main` nếu gói GitHub cho phép | PR được merge, CI trên `main` xanh |
| 2 | Image | Giai đoạn 1; đăng nhập được GHCR và ECR | Lấy digest trong `release-app-<sha>`, chép sang ECR, so digest | Digest trên ECR trùng digest CI đã duyệt |
| 3 | Hạ tầng, **chưa chạy ứng dụng** | Giai đoạn 0 và 2; có `session-manager-plugin`; `service_enabled = false` | `terraform plan`, duyệt, `apply`; bấm xác nhận email SNS; đưa gói phát hành lên S3; `bloodcast-host install` | Plan đúng 29 tạo mới, 0 sửa, 0 xóa; SSM báo `Online`; máy ra được mọi địa chỉ cần thiết; máy vào cluster |
| 4 | Diễn tập 2018 | Giai đoạn 3 | Bật service, làm đủ [KIEM-CHUNG.md](../infra/ecs/KIEM-CHUNG.md) | `verify.py judge` trả mã 0 và xong phần kiểm tra tay |
| 5 | Chạy 2019 | Giai đoạn 4; đã sao lưu | `run = "prod2019"`, `apply`, chờ khoảng 6 giờ | `flows submit verify` trả mã 0; `restore-check` đạt |
| 6 | Demo, rồi tắt hoặc xóa | Giai đoạn 5 | Chuyển tiếp cổng cho người xem. Sau báo cáo: giữ và khôi phục thử một bản ngoài AWS, tắt máy; rà sau 14 ngày rồi mới tự tay dọn | Bản ngoài AWS đã khôi phục thử; không còn khoản tính tiền ngoài dự định |
| 7 | CD | Giai đoạn 5 đã ổn định | Tích hợp pipeline triển khai từ nhánh riêng, thử trước khi dùng | Một lượt xem trước và một lượt triển khai thành công |

CD đứng cuối có chủ ý: pipeline chỉ cập nhật một service **đã chạy tốt**, nên không che được lỗi của lần dựng đầu tiên.

### Quay lại khi có lỗi

| Lỗi ở | Làm gì | Mất gì |
|---|---|---|
| 1–2 | Chưa có gì trên AWS ngoài image. Sửa bằng PR mới | Không |
| 3 | `terraform destroy` rồi làm lại. Kho chưa có dữ liệu | Vài chục cent |
| 4 | Đặt `service_enabled = false`, sửa, làm lại phần bị ảnh hưởng. Kho 2018 tách khỏi kho 2019 | Khoảng 0,8 USD mỗi lần diễn tập lại |
| 5, bản mới lỗi | `quiesce`, sao lưu, đổi `release` và `app_digest` về bản cũ rồi `apply`. Nếu bản mới đã đổi cấu trúc kho MLflow hoặc Prefect: `restore` bản sao lưu trước khi đổi | Vài phút gián đoạn; phần dữ liệu sau bản sao lưu nếu phải khôi phục |
| 5, máy hỏng | `terraform apply -replace=aws_instance.host`; ổ dữ liệu được gắn sang máy mới. Ổ cũng hỏng: tạo lại rồi `restore` từ S3 | Tối đa 24 giờ dữ liệu nếu mất ổ |
| 6 | Chuyển sang bản demo chạy ở máy cá nhân (`./demo`) | Không |

ECS **không** tự quay về bản cũ (`rollback = false`): bản mới có thể đã ghi vào kho.

### Thời gian

Phần đo được hoặc tính được; chưa gồm thời gian người thao tác và sửa lỗi.

| Khoản | Thời gian |
|---|---|
| CI cho một PR hoặc một lần push vào `main` | khoảng 10–20 phút từ khi tách nhóm test, chưa gồm phát hành image |
| Chuẩn bị máy, diễn tập 2018, chạy 2019 | khoảng 14 giờ máy chạy (2 + 6 + 6) |

Nên chạy xong giai đoạn 5 ít nhất một ngày trước demo. Không kịp thì demo bằng bản ở máy cá nhân và trình bày kết quả diễn tập.

**Chi phí:** ước tính cho phương án A, kèm phần Free Tier, nằm ở [infra/ecs/README.md](../infra/ecs/README.md#chi-phí). Phương án B và C chưa ước tính.

| Kịch bản (phương án A, Singapore, chưa thuế) | USD |
|---|---:|
| Kiểm chứng 14 giờ rồi xóa trong một tuần | khoảng 3–4 |
| 40 giờ chạy trong một tháng | khoảng 10,6 |
| Chạy liên tục cả tháng | khoảng 97 |
| Tắt máy, giữ ổ đĩa, cả tháng | khoảng 5,6 |

Giả định: một máy `m7i-flex.large`, 50 GB ổ đĩa, 3 GB trên ECR, 10 GB bản sao lưu, 1 GB nhật ký, lưu lượng ra internet bằng 0, không trừ credit. ALB, NAT, RDS không có trong các con số này.
