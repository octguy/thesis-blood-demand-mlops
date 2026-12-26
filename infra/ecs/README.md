# Bloodcast trên AWS

**Trạng thái (26/12/2026): đang chạy trên AWS.** Lịch sử đến 30/11/2019 đã nạp; một đêm chạy tay trên Fargate và bản sao lưu của nó đã được kiểm tra. Trang công khai (`web_enabled`) và lịch mỗi đêm (`nightly_enabled`) được bật riêng.

Lần đầu triển khai: làm theo [TRIEN-KHAI.md](TRIEN-KHAI.md). Quyền của từng thành phần: [IAM.md](IAM.md). Chỉ dùng dữ liệu công khai Zenodo; chương trình từ chối dữ liệu bệnh viện.

| Thuật ngữ | Nghĩa |
|---|---|
| Task | Một nhóm container mà ECS chạy cùng nhau |
| Fargate | Kiểu chạy task không cần giữ máy: AWS cấp máy khi task bắt đầu, thu lại khi task thoát, tính tiền theo giây |
| RDS | Database do AWS vận hành: tự vá lỗi, tự sao lưu |
| EventBridge Scheduler | Đồng hồ hẹn giờ của AWS |
| SSM | AWS Systems Manager: xem trang nội bộ qua chuyển tiếp cổng, không mở cổng nào ra internet |
| CloudFront | Mạng phân phối của AWS: cấp một địa chỉ HTTPS và đứng giữa người xem với máy EC2 |
| Digest | Mã SHA-256 của image; không thể trỏ sang nội dung khác như tag |

## Kiến trúc

```mermaid
flowchart LR
  U[Người xem] -- HTTPS --> F[CloudFront<br/>bắt đăng nhập] --> B
  O[Người vận hành] -- SSM --> H
  C[EventBridge Scheduler<br/>20:00 mỗi ngày] --> N
  subgraph AWS
    subgraph H[Máy 1: EC2 t4g.small, 24/7]
      B[Cổng chung chỉ đọc]
      M[MLflow]
      A[FastAPI]
      D[Dashboard]
      P[Prometheus]
      G[Grafana]
    end
    N[Máy 2: Fargate<br/>nightly, vài phút mỗi đêm]
    R[(RDS PostgreSQL<br/>kho vận hành + MLflow)]
    S[(S3<br/>model, dữ liệu nguồn, sao lưu)]
  end
  N -- ghi run, model --> M
  N --> R
  N --> S
  M --> R
  M --> S
  B --> D & G & M
  A -- chỉ đọc --> R
  G -- chỉ đọc --> R
```

| Quyết định | Vì sao |
|---|---|
| Hai chỗ chạy | Các trang cần chạy 24/7 nhưng rất nhẹ; `nightly` nặng hơn nhưng chỉ vài phút mỗi đêm. Tách ra thì máy 24/7 nhỏ lại, và một đêm train nặng không làm treo dashboard |
| RDS PostgreSQL | Hai nơi cùng đọc và ghi, nên tệp SQLite trên một máy không dùng được nữa |
| Máy EC2 không giữ dữ liệu cần sao lưu | Hỏng thì tạo máy mới. Chỉ mất số đo Prometheus và tài khoản tạo thêm trong Grafana |
| Không có Prefect | Trên AWS chỉ có một việc mỗi ngày, EventBridge Scheduler làm đủ. Bản chạy ở máy cá nhân vẫn dùng Prefect |
| CloudFront trước cổng chung | Có sẵn địa chỉ HTTPS cố định, không cần tên miền hay chứng chỉ, gần như không tốn tiền |
| Không ALB, không NAT gateway | Hai khoản này tính tiền theo giờ dù không ai dùng |
| Lịch sử chạy sẵn đến 30/11/2019 | Dữ liệu hết ngày 31/12/2019. Chừa lại tháng 12 thì có 31 đêm chạy thật, mỗi ngày thật một đêm |

Lịch chạy mỗi đêm một ngày kế tiếp của năm 2019. Hết 31/12/2019, lượt chạy vẫn báo thành công nhưng không tạo dự báo mới.

### Một đêm diễn ra thế nào

1. 20:00, Scheduler gọi task trên Fargate. AWS không gọi được thì tự thử lại trong một giờ.
2. Task tải dữ liệu nguồn từ S3, chờ MLflow, rồi chạy đúng một đêm. Mã băm của dữ liệu phải khớp với lịch sử.
3. Task ghi một bản sao lưu lên S3 rồi thoát.

Gọi trùng hai lần trong 12 giờ thì lần sau tự bỏ qua, nên không bị nhảy ngày.

## Mạng

| Từ | Tới | Cổng |
|---|---|---|
| Internet | bất cứ đâu | **không có** |
| CloudFront | cổng chung trên máy EC2 | 8500, chỉ khi `web_enabled = true` |
| `nightly` | MLflow trên máy EC2 | 5000 |
| `nightly`, máy EC2 | RDS | 5432, bắt buộc mã hóa |
| `nightly`, máy EC2 | AWS, Docker Hub | 443, chỉ chiều đi |

Máy EC2 và Fargate có IP công khai. Fargate chỉ dùng để đi ra; máy EC2 chỉ nhận kết nối từ CloudFront. Database nằm ở subnet không có đường ra internet.

Kết nối tới RDS được mã hóa (`sslmode=require`) nhưng chưa kiểm tra chứng chỉ của máy chủ. Chấp nhận được vì cả hai đầu ở trong cùng VPC; muốn chặt hơn thì đưa chứng chỉ gốc của RDS vào image và đổi sang `verify-full`.

## Chi phí

Giá Singapore tra ngày 26/12/2026, chưa thuế, 730 giờ mỗi tháng:

| Khoản | USD/tháng |
|---|---|
| EC2 `t4g.small` | 15,5 |
| IP công khai của máy EC2 | 3,7 |
| Ổ hệ thống 30 GB | 2,9 |
| RDS `db.t4g.micro` | 18,3 |
| Ổ RDS 20 GB | 2,8 |
| Fargate (1 vCPU, 2 GB, 5 phút mỗi đêm) | 0,2 |
| S3, ECR, nhật ký | khoảng 1 |
| **Tổng** | **khoảng 44** |

`t4g.small` có thể tính thêm tiền CPU nếu chạy nặng liên tục nhiều giờ. AWS Budgets gửi thư ở 50%, 80% và 100% của `budget_usd`, nhưng **không tự tắt gì**. Gói Free hết hạn hay hết credit thì AWS đóng tài khoản, nên phải tải bản sao lưu về trước đó.

### Bộ nhớ, đo trên máy cá nhân

| Thành phần | Đỉnh hoặc mức dùng | Trần |
|---|---|---|
| MLflow, một tiến trình | 425 MB | 1024 MB |
| API | 49 MB | 512 MB |
| Dashboard | 47 MB (chưa có người xem) | 512 MB |
| `nightly`, đêm không train | 614 MB | 2048 MB |
| `nightly`, đêm có train (đo ở thiết kế cũ) | 846 MB | 2048 MB |
| Prometheus, Grafana | CI in ra ở job `test`, bước "The pages of the AWS deployment" | 384 MB, 512 MB |

Số liệu trên là ước lượng, **chưa đo trên AWS**. Nếu máy 2 GB thiếu RAM, đổi `instance_type = "c7i-flex.large"` (4 GB, đắt hơn khoảng 56 USD/tháng); không phải sửa gì khác.

## Vận hành

Mọi lệnh chạy ở `infra/ecs`, sau khi [mở phiên đăng nhập](TRIEN-KHAI.md#mở-phiên-đăng-nhập). `job.sh` chạy một việc trên Fargate, đợi xong và in nhật ký.

| Việc | Lệnh |
|---|---|
| Chạy một đêm ngay | `./job.sh night` |
| Quay lại model trước | `./job.sh run rollback --reason "..." --by "..."` |
| Tạm dừng, chạy lại việc tự train | `./job.sh run pause --reason "..." --by "..."`, `./job.sh run resume --by "..."` |
| Sao lưu ngay | `./job.sh save` |
| Dừng hẳn lịch mỗi đêm | `nightly_enabled = false`, rồi `apply` |

### Trang công khai

`terraform output web_address` cho địa chỉ. Trang nào cũng cần đăng nhập, kể cả Dự báo; người chưa đăng nhập chỉ thấy trang đăng nhập. Grafana và MLflow ở đây chỉ để xem.

```bash
./web-user.sh add an       # tạo, hoặc cấp mật khẩu mới; mật khẩu hiện một lần
./web-user.sh remove an
./web-user.sh list
```

| Lớp | Chặn gì |
|---|---|
| [`web/login.js`](web/login.js), chạy tại CloudFront | Ai chưa đăng nhập. Mật khẩu và cookie bị bỏ khỏi yêu cầu trước khi đi tiếp. Phiên hết hạn sau 12 giờ, khi đóng trình duyệt, hoặc khi người dùng bị xóa hay đổi mật khẩu |
| Luật mạng | Mọi địa chỉ không phải của CloudFront |
| Khóa `web-key` mà nginx đòi | CloudFront của người khác |
| Danh sách cho phép của nginx (`docker/navbar`) | Mọi yêu cầu ghi vào Grafana hoặc MLflow |

- Đoạn từ CloudFront tới máy đi bằng HTTP, chưa mã hóa. Chấp nhận được vì trang chỉ để xem, dữ liệu công khai, và không có mật khẩu trong đó. Dữ liệu bệnh viện thì **không** dùng cách này.
- CloudFront không giới hạn số lần thử mật khẩu. Vì vậy mật khẩu do script tạo (96 bit ngẫu nhiên), không tự đặt.
- Tắt: `web_enabled = false`, rồi `apply`. Bật lại thì địa chỉ và người dùng đều mới.

### Tên miền riêng

Không bắt buộc. Tên miền có thể nằm ở bất kỳ nhà cung cấp DNS nào, ví dụ Cloudflare.

1. Đặt `web_domain = "bloodcast.example.com"` rồi `apply`. Lệnh sẽ chờ ở `aws_acm_certificate_validation`.
2. Trong lúc nó chờ, mở terminal khác, lấy bản ghi xác nhận và thêm vào DNS dưới dạng CNAME. **Giữ bản ghi này mãi**, AWS cần nó để tự gia hạn chứng chỉ:

   ```bash
   arn=$(aws acm list-certificates --region us-east-1 --query "CertificateSummaryList[?DomainName=='<TÊN MIỀN>'].CertificateArn" --output text)
   aws acm describe-certificate --region us-east-1 --certificate-arn "$arn" --query 'Certificate.DomainValidationOptions[0].ResourceRecord'
   ```

3. `apply` xong thì thêm CNAME từ tên miền tới `terraform output -raw web_target`.

Bản ghi xác nhận luôn để **DNS only** (đám mây xám). CNAME ở bước 3 cũng vậy, trừ khi dùng Cloudflare Access dưới đây.

### Đăng nhập bằng mã gửi qua email (Cloudflare Access)

Dùng khi tên miền ở Cloudflare. Người xem nhập email, nhận mã; danh sách email được vào nằm ở Cloudflare, không phải tạo mật khẩu.

1. Trong Cloudflare Zero Trust, tạo ứng dụng Access cho tên miền, với các email được vào.
2. `set -a; . ../../.env; set +a; ./web-user.sh cloudflare <TÊN MIỀN>`. Lệnh này tạo khóa để CloudFront nhận ra Cloudflare, và bắt Cloudflare kiểm tra chứng chỉ của CloudFront.
3. Đổi CNAME của tên miền sang **Proxied** (đám mây cam).

- Ai gọi thẳng địa chỉ `*.cloudfront.net` thì không có khóa, nên vẫn gặp trang đăng nhập bằng mật khẩu. Không tạo người dùng nào thì không ai vào được lối đó.
- Tắt hay xóa ứng dụng Access thì trang đóng lại, không mở ra cho mọi người.

### Xem các trang qua SSM

Mở một cửa sổ terminal cho mỗi trang và giữ nó mở:

```bash
aws ssm start-session --target "$(terraform output -raw instance_id)" \
  --document-name "$(terraform output -raw viewer_document)" \
  --parameters portNumber=8501,localPortNumber=8501
```

Dashboard ở http://127.0.0.1:8501. Grafana: thay cả hai số bằng `3300`, tài khoản `admin`; khi có trang công khai thì mở http://127.0.0.1:3300/grafana/login. MLflow không có đăng nhập nên chỉ dành cho người vận hành:

```bash
aws ssm start-session --target "$(terraform output -raw instance_id)" \
  --document-name AWS-StartPortForwardingSession --parameters portNumber=5000,localPortNumber=15000
```

### Khi có thư cảnh báo

| Thư | Nghĩa | Làm gì |
|---|---|---|
| "một lượt chạy trên Fargate đã lỗi" | Đêm đó lỗi. Kho vận hành không bị ghi dở | Đọc nhật ký ở CloudWatch, nhóm `/ecs/bloodcast`, tiền tố `nightly`. Dòng `NIGHT FAILED, exit code ...`: sửa rồi `./job.sh night`. Dòng `NIGHT FAILED after the forecast of ... was saved`: dự báo đã lưu, chỉ bước sau đó lỗi, nên **không** chạy lại trong ngày |
| `night-missing` | Hơn 26 giờ không có đêm nào xong | Xem lịch có đang bật không, rồi `./job.sh night` |
| `service-silent` | Các trang 24/7 đã ngừng | Xem ECS → cluster `bloodcast` → service → Events |
| `host-failed` | Máy EC2 hỏng | `terraform apply -replace=aws_instance.host` |
| `database-full` | Database còn dưới 2 GB | Tăng `allocated_storage` trong `main.tf` |

Đêm lỗi **không** tự chạy lại. Một đêm bị lỡ không được chạy bù, nên lịch sử chỉ dài ra chậm hơn một ngày.

## Sao lưu và khôi phục

| Lớp | Giữ bao lâu | Dùng khi |
|---|---|---|
| S3, một tệp mỗi đêm, có checksum từng tệp bên trong | `backup_days`, ít nhất 90 ngày | Quay về một đêm bất kỳ, hoặc mở trên máy cá nhân |
| RDS tự sao lưu | `db_backup_days`, mặc định 1 ngày | Quay về một thời điểm trong ngày |
| Bản cuối khi xóa database | Đến khi tự xóa | Lỡ tay `destroy` |

Quay về một bản trên S3. Lệnh này tự sao lưu hiện trạng trước khi thay:

```bash
aws s3 ls --recursive "s3://$(terraform output -raw bucket)/backups/"
./job.sh load "s3://$(terraform output -raw bucket)/backups/<NGÀY>/<TỆP>.tar" --replace
```

Kiểm tra một bản sao lưu ngoài AWS, trước khi dọn dẹp:

```bash
aws s3 cp "s3://$(terraform output -raw bucket)/backups/<NGÀY>/<TỆP>.tar" .
docker run --rm -i <IMAGE> python -m bloodcast.ops.store verify < <TỆP>.tar
```

## Cập nhật bản mới

1. Chép image mới sang ECR, đổi `app_digest`, `plan`, `apply`. Các trang gián đoạn vài phút; bản mới lỗi thì ECS tự quay về bản trước.
2. Nếu bản mới cố ý đổi cấu hình hoặc dữ liệu, điền `release_note`. Không điền thì đêm đầu tiên dừng lại và báo lỗi.

## Dọn dẹp

1. Tải bản sao lưu cuối về và kiểm tra như trên.
2. Đặt `db_protected = false`, `service_enabled = false`, `nightly_enabled = false`, rồi `apply`.
3. Xóa nội dung bucket, gồm cả phiên bản cũ, rồi `terraform destroy`.
4. Còn tính tiền: bản cuối của RDS (`bloodcast-final`), image trên ECR, bốn tham số SSM (miễn phí).

## Giới hạn

- Trang công khai cần cả CloudFront lẫn máy EC2; máy hỏng thì địa chỉ vẫn còn nhưng báo lỗi.
- Một máy, một database, một zone: máy hay zone hỏng thì các trang ngừng cho đến khi thay. `db_multi_az = true` thêm database dự phòng, giá RDS gấp đôi.
- Phiên bản DVC và công thức của từng đêm nằm trong thư mục `versions/` trên S3 và trong mỗi bản sao lưu. Muốn dựng lại một đêm thì mở bản sao lưu trên máy cá nhân rồi chạy `tools/restore_night.py` với `--data-folder <THƯ MỤC>/ops/prod_zenodo_2019-data`.
- Nhật ký nhập số liệu bằng tay dùng được với PostgreSQL và nằm trong mỗi bản sao lưu, nhưng trang nhập chưa được triển khai trên AWS.
- Trace MLflow cũ hơn 30 ngày không được tự xóa trên AWS như ở bản chạy bằng Prefect.
- `terraform.tfstate` chỉ nằm trên máy của người chạy `apply`. Mất tệp này thì Terraform không còn biết mình đã tạo gì.
- Bộ kiểm tra độc lập (`verify`) chưa chạy trên AWS; muốn dùng thì tải bản sao lưu về máy cá nhân.
