# Kế hoạch AWS: chạy trên Amazon ECS

**Trạng thái (25/12/2026): đã chọn ECS, chưa triển khai.** Bản nháp Terraform cho phương án A nằm ở [infra/ecs](../infra/ecs/README.md): mới kiểm tra offline, chưa `plan`, chưa `apply`. Mã Terraform ở [infra/aws](../infra/aws/README.md) là bản nháp cho **một máy EC2 chạy Docker Compose**: không đúng hướng này, không `apply`.

Mới chốt một điều: dùng ECS. Launch type, nơi lưu trạng thái, cách truy cập, registry và đường ra internet **còn mở** (mục [Quyết định còn mở](#quyết-định-còn-mở)); phần nào ghi "đề xuất" là chưa được duyệt.

| Thuật ngữ | Nghĩa |
|---|---|
| Cluster | Nhóm logic chứa các task và service của ECS |
| Task definition | Bản khai báo container: image, CPU/RAM, biến, volume, thứ tự khởi động |
| Task / Service | Một lần chạy của task definition / bộ giữ cho đủ số task luôn chạy |
| Launch type | Nơi task chạy: Fargate (AWS lo máy chủ) hoặc EC2 (mình có máy trong cluster) |
| Task role / Execution role | Quyền của ứng dụng trong container / quyền để ECS kéo image, đọc secret, ghi log |

"ECS trên EC2" vẫn là ECS: ECS điều phối container trên máy EC2 thuộc cluster. Bản nháp hiện có không dùng ECS ở bất kỳ phần nào.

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

**Phụ thuộc lựa chọn, chưa chốt**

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

## Quyết định còn mở

### 1. Launch type và nơi lưu trạng thái (phải chọn cùng nhau)

| Phương án | Được | Mất |
|---|---|---|
| **A. ECS trên EC2**, một máy, SQLite trên EBS của máy | Giữ nguyên SQLite; thay task không mất dữ liệu; ít sửa mã nhất | Phải quản lý một máy; task bị ghim vào máy đó; không có HA |
| **B. Fargate**, mọi container trong một task, EBS của task | Không quản lý máy chủ; giữ nguyên SQLite | Mỗi lần thay task phải khôi phục từ bản sao lưu; cả hệ thống dừng và chạy cùng nhau |
| **C. Fargate**, nhiều service, MLflow và Prefect trên RDS, artifact trên kho dùng chung như S3 | Tách được service, đúng kiểu cloud nhất | Kho vận hành vẫn là SQLite: phải viết lại `ops/store.py`, API và nguồn dữ liệu Grafana mới tách được; tốn RDS |

Bản nháp trong `infra/ecs` theo phương án A, truy cập qua Systems Manager, image trên ECR, subnet công khai có IP công khai. Đây là **giả định của bản nháp**, chưa phải quyết định cuối.

Đề xuất, **chưa duyệt**: A cho demo, vì không phải sửa kho dữ liệu sát hạn. C là hướng dài hạn.

### 2. Truy cập

- **Chỉ nhóm:** chuyển tiếp cổng qua Systems Manager. Trang web và MLflow vẫn dùng địa chỉ `127.0.0.1` như hiện nay.
- **Hội đồng có đường link:** ALB, HTTPS, tên miền và đăng nhập; chỉ mở dashboard. Prefect và MLflow không có đăng nhập nên không đưa ra ngoài. Cần sửa thêm các địa chỉ liên kết đang trỏ về `127.0.0.1`.

### 3. Đường ra internet

| Cách | Tới được đâu |
|---|---|
| Subnet công khai, task hoặc máy có IP công khai | Mọi nơi; security group vẫn có thể chặn hết chiều vào |
| Subnet riêng tư với NAT gateway | Mọi nơi [4] |
| Subnet riêng tư chỉ với VPC endpoint | **Chỉ các dịch vụ AWS có endpoint đã tạo.** Không tới được GHCR, Docker Hub hay Zenodo |

VPC endpoint vì vậy không thay được NAT nói chung. Muốn bỏ NAT ở subnet riêng tư thì phải đủ cả ba điều:

1. Mọi image, kể cả Prometheus (Docker Hub) và Grafana, đã nằm trên ECR.
2. Dữ liệu Zenodo được nạp bằng đường khác, ví dụ đóng sẵn vào image hoặc đặt trên S3.
3. Có endpoint cho từng dịch vụ AWS được dùng: ECR kèm S3 (ECR lưu các lớp image trên S3) [3], CloudWatch Logs nếu dùng `awslogs`, Secrets Manager hoặc SSM nếu dùng.

Như vậy, giữ GHCR đồng nghĩa với cần IP công khai hoặc NAT.

### 4. Các điểm khác

- Registry: giữ GHCR hay chuyển sang ECR (kéo theo quyết định 3).
- Nơi giữ log và bản sao lưu.
- Loại gói, credit của tài khoản, ngày demo và ngày xóa.
- Có đưa Prometheus và `mlflow-dev` lên không.
- Triển khai bằng tay hay qua GitHub Actions với OIDC.

## Việc phải làm trước khi triển khai được

| Hiện trạng | Việc cần làm cho ECS |
|---|---|
| Terraform tạo `aws_instance` chạy Compose | Viết mới phần ECS theo phương án đã chọn |
| CI chỉ đẩy image `bloodcast` lên GHCR; Grafana build tại chỗ | Chọn registry; thêm bước build và đẩy image Grafana; ghim cả hai theo digest |
| Cấu hình Prometheus, Grafana mount từ thư mục repo | Đóng vào image, hoặc nạp lúc khởi động |
| Dữ liệu Zenodo và `/release.git` mount từ máy chủ | Chọn cách nạp, vẫn kiểm tra SHA-256 |
| Container gọi nhau bằng tên Compose (`mlflow`, `api`, `prefect-server`) | Dùng `localhost` nếu chung task (chế độ `awsvpc`), hoặc service discovery nếu tách |
| `bootstrap` chạy xong thì `scheduler` mới chạy | `dependsOn` với điều kiện `SUCCESS`, hoặc task chạy một lần |
| Mật khẩu Grafana trong tệp cấu hình | `secrets` của task definition, lấy từ kho secret đã chọn |
| Sao lưu bằng cách dừng từng service Compose | Viết lại quy trình cho ECS và thử khôi phục |
| Chưa đo CPU/RAM | Đo khi diễn tập 2018, rồi đặt CPU/RAM cho task |

Nếu gom mọi container vào một task, kiểm tra hạn mức số container trong một task definition trước khi viết.

**Chi phí:** ước tính cho phương án A, kèm phần Free Tier, nằm ở [infra/ecs/README.md](../infra/ecs/README.md#chi-phí). Phương án B và C chưa ước tính. Con số trong `infra/aws/README.md` chỉ đúng cho bản nháp EC2.

## Phần dùng lại được từ bản nháp EC2

- Dùng lại ý tưởng: VPC không mở cổng vào, bucket S3 riêng tư, AWS Budgets; quyền kéo theo đúng một repository nếu chọn ECR.
- Dùng lại giá trị cấu hình trong `replay.settings.example`: năm phát lại, tên kho, tốc độ.
- Không dùng: `aws_instance`, `user-data.sh`, các bước cài đặt qua shell và `docker-compose.aws.yml`.
