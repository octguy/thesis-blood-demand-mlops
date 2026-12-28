# Bloodcast trên AWS

**Trạng thái (28/12/2026): đang chạy.** Trang công khai có đăng nhập, và bản mới tự lên sau mỗi lần merge ([CD.md](CD.md)). Lịch mỗi đêm **bật từ 27/12/2026**, có thêm lượt dự phòng 20:30 từ 28/12/2026. Đêm đầu tiên ra dự báo theo lịch là 28/12/2026; tính từ đêm đó, dữ liệu đủ cho 30 đêm, đến hết 26/01/2027.

Lần đầu triển khai: làm theo [TRIEN-KHAI.md](TRIEN-KHAI.md). Quyền của từng thành phần: [IAM.md](IAM.md). Tự triển khai bản mới: [CD.md](CD.md). Chỉ dùng dữ liệu công khai Zenodo; chương trình từ chối dữ liệu bệnh viện.

| Thuật ngữ | Nghĩa |
|---|---|
| Task | Một nhóm container mà ECS chạy cùng nhau |
| Fargate | Kiểu chạy task không cần giữ máy: AWS cấp máy khi task bắt đầu, thu lại khi task thoát, tính tiền theo giây |
| RDS | Database do AWS vận hành: tự vá lỗi, tự sao lưu |
| EventBridge Scheduler | Đồng hồ hẹn giờ của AWS |
| SSM | AWS Systems Manager: xem trang nội bộ qua chuyển tiếp cổng, không mở cổng nào ra internet |
| Cloudflare Tunnel | Đường nối do máy EC2 tự mở ra Cloudflare; yêu cầu của người xem đi ngược vào qua đó, nên máy không mở cổng nào |
| Cloudflare Access | Lớp đăng nhập của Cloudflare: nhập email, nhận mã; chỉ email trong danh sách mới vào được |
| Digest | Mã SHA-256 của image; không thể trỏ sang nội dung khác như tag |

## Kiến trúc

![Kiến trúc Bloodcast trên AWS](../../docs/figures/2026-12-27-fig-aws-architecture.png)

Các số trong hình được giải thích ở [README chính](../../README.md#kiến-trúc-trên-aws). Bản sửa được: [SVG](../../docs/figures/2026-12-27-fig-aws-architecture.svg).

| Quyết định | Vì sao |
|---|---|
| Hai chỗ chạy | Các trang cần chạy 24/7 nhưng rất nhẹ; `nightly` nặng hơn nhưng chỉ vài phút mỗi đêm. Tách ra thì máy 24/7 nhỏ lại, và một đêm train nặng không làm treo dashboard |
| RDS PostgreSQL | Hai nơi cùng đọc và ghi, nên tệp SQLite trên một máy không dùng được nữa |
| Máy EC2 không giữ dữ liệu cần sao lưu | Hỏng thì tạo máy mới. Chỉ mất số đo Prometheus và tài khoản tạo thêm trong Grafana |
| Không có Prefect | Trên AWS chỉ có một việc mỗi ngày, EventBridge Scheduler làm đủ. Bản chạy ở máy cá nhân vẫn dùng Prefect |
| Cloudflare Tunnel cho trang công khai | Máy không mở cổng nào ra internet, đường truyền được mã hóa tới tận máy, có sẵn đăng nhập bằng email, không tốn thêm tiền. CloudFront đòi AWS xác minh tài khoản mới trước |
| Không ALB, không NAT gateway | Hai khoản này tính tiền theo giờ dù không ai dùng |
| Lịch sử chạy sẵn đến 30/11/2019 | Dữ liệu hết ngày 31/12/2019. Chừa lại tháng 12 thì có 31 đêm chạy thật, mỗi ngày thật một đêm |

`bloodcast.cloud` đặt `BLOODCAST_DIRECT=1` cho tiến trình chạy `bloodcast.flows`. `make-history.sh` cũng đặt biến này. Cả hai chạy trực tiếp, không nạp Prefect hay khởi động máy chủ tạm. Khi mất kết nối, đêm thử lại tối đa hai lần, mỗi lần cách 10 giây. Khi cần người kiểm tra dữ liệu, đêm dừng ngay. Mỗi lần thử vẫn ghi một dòng vào `night_runs`. Trên AWS, xem nhật ký trong CloudWatch (`NIGHT OK` hoặc `NIGHT FAILED`).

Image dùng chung vẫn có Prefect để Docker Compose và `./demo` chạy như cũ. Có thể triển khai image mới trước khi chạy `terraform apply`. Hai biến cũ `PREFECT_HOME` và `PREFECT_LOGGING_EXTRA_LOGGERS` trong task không ảnh hưởng đến tiến trình chạy trực tiếp.

### Phương án đã bỏ

| Phương án | Vì sao bỏ |
|---|---|
| Một máy 8 GB chạy mọi thứ, SQLite | Khoảng 97 USD/tháng; máy phải đủ lớn cho lúc train dù chỉ train vài phút |
| Tất cả trên Fargate | Đắt hơn cho các trang 24/7 |
| Kubernetes (EKS) | Riêng phần điều khiển đã khoảng 73 USD/tháng |
| ALB và Cognito để đăng nhập | Khoảng 26 USD/tháng, trong khi Cloudflare không tốn thêm |

### Mở rộng sau này

| Khi cần | Đổi gì |
|---|---|
| Nhiều người xem hơn | `instance_type` lớn hơn |
| Database không được ngừng | `db_multi_az = true`, giá RDS gấp đôi |
| Nhiều bệnh viện | Mỗi nơi một schema và một lịch riêng, chung RDS và MLflow |
| Dữ liệu bệnh viện | Chưa được phép. Quyết định về pháp lý và bảo mật trước, rồi mới sửa code |

Lịch chạy mỗi đêm một ngày kế tiếp của năm 2019. Hết 31/12/2019, lượt chạy vẫn báo thành công nhưng không tạo dự báo mới.

### Một đêm diễn ra thế nào

1. 20:00, Scheduler gọi task trên Fargate. AWS không gọi được thì tự thử lại trong một giờ.
2. Task tải dữ liệu nguồn từ S3, chờ MLflow, rồi chạy đúng một đêm. Mã băm của dữ liệu phải khớp với lịch sử.
3. Task ghi một bản sao lưu lên S3 rồi thoát.

Nếu đã lưu dự báo thì lần gọi trùng trong 12 giờ sẽ tự bỏ qua để không nhảy ngày.
Nếu task bị dừng đột ngột trước khi lưu dự báo, có thể gọi lại sau 15 phút tính từ lúc nhận lượt chạy, khi không còn tiến trình giữ khóa đêm.
Lịch gọi thêm một lần lúc 20:30 để làm việc này mà không cần người. Đêm bình thường thì lượt 20:30 chỉ bỏ qua rồi thoát. Đêm lỗi vì nguyên nhân chưa sửa thì lượt 20:30 lỗi lại và có thêm một thư.

## Mạng

| Từ | Tới | Cổng |
|---|---|---|
| Internet | bất cứ đâu | **không có** |
| `nightly` | MLflow trên máy EC2 | 5000 |
| `nightly`, máy EC2 | RDS | 5432, bắt buộc mã hóa |
| `nightly`, máy EC2 | AWS, Docker Hub | 443, chỉ chiều đi |
| Máy EC2 | Cloudflare Tunnel | 7844, chỉ chiều đi, khi có `web_domain` |

Máy EC2 và Fargate có IP công khai, nhưng chỉ để đi ra. Database nằm ở subnet không có đường ra internet.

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

### Bộ nhớ

Trên AWS, ngày 27/12/2026, sáu giờ đầu gần như chưa có người xem: các trang 24/7 dùng trung bình 72%, cao nhất 75% phần bộ nhớ được cấp. Đo trên máy cá nhân, để biết thành phần nào nặng:

| Thành phần | Đỉnh hoặc mức dùng | Trần |
|---|---|---|
| MLflow, một tiến trình | 425 MB | 1024 MB |
| API | 49 MB | 512 MB |
| Dashboard | 47 MB (chưa có người xem) | 512 MB |
| `nightly`, đêm không train | 614 MB | 2048 MB |
| `nightly`, đêm có train (đo ở thiết kế cũ) | 846 MB | 2048 MB |
| Prometheus, Grafana | CI in ra ở job `test`, bước "The pages of the AWS deployment" | 384 MB, 512 MB |

Chưa đo khi nhiều người mở trang cùng lúc. Nếu máy 2 GB thiếu RAM, đổi `instance_type = "c7i-flex.large"` (4 GB, đắt hơn khoảng 56 USD/tháng); không phải sửa gì khác.

## Vận hành

Mọi lệnh chạy ở `infra/ecs`, sau khi [mở phiên đăng nhập](TRIEN-KHAI.md#mở-phiên-đăng-nhập). `job.sh` chạy một việc trên Fargate, đợi xong và in nhật ký.

| Việc | Lệnh |
|---|---|
| Chạy một đêm ngay | `./job.sh night` |
| Quay lại model trước | `./job.sh run rollback --reason "..." --by "..."` |
| Tạm dừng, chạy lại việc tự train | `./job.sh run pause --reason "..." --by "..."`, `./job.sh run resume --by "..."` |
| Sao lưu ngay | `./job.sh save` |
| Thêm cột và bảng quyết định cho kho do bản cũ ghi, không chờ đêm sau ([CD.md](CD.md#kho-do-bản-cũ-hơn-ghi-cùng-thiết-kế)) | `./job.sh upgrade` |
| Thay lịch sử khi bản mới dùng thiết kế khác ([CD.md](CD.md#khi-đổi-thiết-kế)) | `./job.sh load s3://... --replace` |
| Dừng hẳn lịch mỗi đêm | `nightly_enabled = false`, rồi `apply` |

### Trang công khai

Địa chỉ là `web_domain`. Trang nào cũng cần đăng nhập, kể cả Dự báo: nhập email, nhận mã. Grafana và MLflow ở đây chỉ để xem.

| Lớp | Chặn gì |
|---|---|
| Cloudflare Access | Ai không có email trong danh sách |
| `cloudflared` trên máy, tự kiểm tra chữ ký của phiên đăng nhập | Yêu cầu không qua Access. Lỡ Access bị tắt thì trang đóng lại, không mở ra |
| Luật mạng | Mọi kết nối từ internet vào máy |
| Danh sách cho phép của nginx (`docker/navbar`) | Mọi yêu cầu ghi vào Grafana hoặc MLflow |

- Thêm hoặc bớt người xem: Cloudflare Zero Trust → Access → Applications → ứng dụng của tên miền → Policies.
- Mở lần đầu: [TRIEN-KHAI.md](TRIEN-KHAI.md#9-mở-trang-công-khai).
- Tắt: `web_domain = ""`, rồi `apply`.
- Cloudflare giải mã yêu cầu ở giữa đường nên đọc được nội dung trang. Chấp nhận được với dữ liệu công khai; dữ liệu bệnh viện thì **không** dùng cách này.

### Xem các trang qua SSM

Mở một cửa sổ terminal cho mỗi trang và giữ nó mở:

```bash
aws ssm start-session --target "$(terraform output -raw instance_id)" \
  --document-name "$(terraform output -raw viewer_document)" \
  --parameters portNumber=8501,localPortNumber=8501
```

Dashboard ở http://127.0.0.1:8501. Grafana: thay cả hai số bằng `3300`, tài khoản `admin`; khi có trang công khai thì Grafana nằm ở http://127.0.0.1:3300/grafana/login. MLflow không có đăng nhập nên chỉ dành cho người vận hành:

```bash
aws ssm start-session --target "$(terraform output -raw instance_id)" \
  --document-name AWS-StartPortForwardingSession --parameters portNumber=5000,localPortNumber=15000
```

### Một đêm trên Grafana

Bảng **Flow runs** của **Operations · Prod** có mỗi đêm một dòng: phiên bản mô hình, phiên bản dữ liệu và ngày cuối trong đó, cấu hình, commit. Cột `run` mở lượt MLflow của đêm đó, ô trạng thái mở đúng luồng nhật ký CloudWatch (cần đăng nhập AWS). Đêm nạp từ lịch sử không có địa chỉ nhật ký nên chỉ hiện trạng thái. Task đọc tên của mình từ địa chỉ nội bộ của ECS, không gọi dịch vụ AWS nào; không đọc được thì đêm vẫn chạy.

### Khi có thư cảnh báo

| Thư | Nghĩa | Làm gì |
|---|---|---|
| "một lượt chạy trên Fargate đã lỗi" | Đêm đó lỗi. Kho vận hành không bị ghi dở | Đọc nhật ký ở CloudWatch, nhóm `/ecs/bloodcast`, tiền tố `nightly`. Dòng `NIGHT FAILED, exit code ...`: sửa rồi `./job.sh night`. Dòng `NIGHT FAILED after the forecast of ... was saved`: dự báo đã lưu, chỉ bước sau đó lỗi, nên **không** chạy lại trong ngày |
| "một lượt chạy đã lỗi", nhật ký ghi `was made by another design` | Kho thuộc thiết kế khác với bản đang chạy. Không có gì bị ghi | [Nạp lịch sử của thiết kế mới](CD.md#khi-đổi-thiết-kế) |
| Nhật ký ghi `Tệp Zenodo thiếu` | Không xác định được tuần thiếu từ cột thứ | Đối chiếu từng tháng với bản gốc có ngày, sửa tệp rồi chạy lại. Đừng đoán ngày để trả lời |
| "một lượt chạy đã lỗi", nhật ký ghi `Chưa có số liệu và chưa ai xác nhận` hoặc `là bất thường` | Đêm hỏi khi thiếu số hoặc tổng bằng 0, dưới 1/5 hay trên 5 lần mức nền. Không có ngày như vậy trong tháng 12/2019. Khi dựng lại lịch sử, [các câu trả lời khi phát lại](../../docs/van-hanh.md) chỉ xác nhận số thấp nếu đúng tệp công khai | Không có số: `./job.sh answer add --day NGÀY --unknown --by TÊN`. Số đúng: `./job.sh answer confirm --day NGÀY --by TÊN` in ra số và một mã, chạy lại với `--confirm MÃ`. Rồi `./job.sh night` |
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

GitHub Actions tự làm sau mỗi lần merge vào `main`: xem [CD.md](CD.md). Các trang gián đoạn vài phút; bản mới lỗi thì ECS tự quay về bản trước. Khi CD đang tắt, chạy cùng script đó từ máy cá nhân (cần Docker, đã đăng nhập GHCR và AWS):

```bash
git fetch origin && python3 deploy.py --repo octguy/thesis-blood-demand-mlops --commit <SHA>
```

## Dọn dẹp

1. Tải bản sao lưu cuối về và kiểm tra như trên.
2. Đặt `db_protected = false`, `service_enabled = false`, `nightly_enabled = false`, rồi `apply`.
3. Xóa nội dung bucket, gồm cả phiên bản cũ, rồi `terraform destroy`.
4. Còn tính tiền: bản cuối của RDS (`bloodcast-final`), image trên ECR, các mật khẩu trong SSM (miễn phí). Ở Cloudflare: xóa Tunnel `bloodcast-aws`, bản ghi DNS và ứng dụng Access.

## Giới hạn

- Trang công khai cần cả Cloudflare lẫn máy EC2; máy hỏng thì địa chỉ vẫn còn nhưng báo lỗi.
- Tên miền, danh sách email và Tunnel nằm ở Cloudflare, ngoài Terraform.
- Một máy, một database, một zone: máy hay zone hỏng thì các trang ngừng cho đến khi thay. `db_multi_az = true` thêm database dự phòng, giá RDS gấp đôi.
- Phiên bản DVC và công thức của từng đêm nằm trong thư mục `versions/` trên S3 và trong mỗi bản sao lưu. Muốn dựng lại một đêm thì mở bản sao lưu trên máy cá nhân rồi chạy `tools/restore_night.py` với `--data-folder <THƯ MỤC>/ops/prod_zenodo_2019-data`.
- Nhật ký nhập số liệu bằng tay dùng được với PostgreSQL và nằm trong mỗi bản sao lưu, nhưng trang nhập chưa được triển khai trên AWS.
- Trace MLflow cũ hơn 30 ngày không được tự xóa trên AWS như ở bản chạy bằng Prefect.
- `terraform.tfstate` chỉ nằm trên máy của người chạy `apply`. Mất tệp này thì Terraform không còn biết mình đã tạo gì.
- Bộ kiểm tra độc lập (`verify`) chưa chạy trên AWS; muốn dùng thì tải bản sao lưu về máy cá nhân.
