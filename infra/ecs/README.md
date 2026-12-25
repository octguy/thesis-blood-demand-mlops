# Bản demo phát lại trên Amazon ECS

**Trạng thái: bản nháp, chưa `plan`, chưa `apply`.** Mới kiểm tra offline: định dạng Terraform, nội dung task so với `docker-compose.yml`, và các script chạy với lệnh giả (`tests/test_aws_ecs.py`), và `terraform validate` với provider `hashicorp/aws` 6.75.0. `validate` chỉ kiểm tra cú pháp và kiểu dữ liệu, không hỏi AWS.

Hệ thống **phát lại** (`replay`) năm 2019 từ dữ liệu công khai Zenodo. Không đưa dữ liệu bệnh viện lên đây.

**Lần đầu triển khai: làm theo [TRIEN-KHAI.md](TRIEN-KHAI.md)**, có thứ tự, điểm duyệt và chỗ phải dừng.

| Thuật ngữ | Nghĩa |
|---|---|
| Task | Một nhóm container chạy cùng nhau trên một máy |
| Execution role | Quyền để ECS kéo image, đọc secret và ghi nhật ký; ứng dụng không dùng được |
| Digest | Mã SHA-256 của image; khác tag ở chỗ không thể trỏ sang nội dung khác |
| Gói phát hành | Kho Git rút gọn chỉ có một commit: chứa cấu hình, và để `verify` tra commit |
| SSM | AWS Systems Manager: vào máy và chuyển tiếp cổng mà không mở cổng nào ra internet |

## Kiến trúc

```mermaid
flowchart LR
  U[Người xem] -- chuyển tiếp cổng qua SSM --> H
  subgraph H[Một máy EC2 trong cluster ECS, không có luật vào]
    T[Một task, 8 container] --> D[(Ổ EBS riêng: SQLite, MLflow, Prefect)]
  end
  E[ECR có sẵn] -- image theo digest --> T
  S[S3 riêng tư] -- gói phát hành --> H
  H -- bản sao lưu --> S
  T --> L[CloudWatch Logs, giữ 7 ngày]
```

Vì sao như vậy:

- **Một máy, một task:** năm container dùng chung tệp SQLite, và chỉ được có một `scheduler`. Không có dự phòng: máy hỏng thì ngừng cho đến khi thay máy.
- **Không dùng Fargate:** ổ EBS do ECS gắn bị xóa mỗi lần thay task, và container chỉ được chờ nhau tối đa 120 giây.
- **Không có ALB và NAT:** hai khoản này tính tiền theo giờ dù không ai dùng.
- **Container lỗi** được khởi động lại tại chỗ. Khi cập nhật, task cũ dừng hẳn rồi task mới mới chạy, nên có gián đoạn, ít nhất khoảng một phút: `scheduler` và `verifier` không tự thoát khi được yêu cầu dừng, ECS chờ 60 giây rồi mới tắt hẳn.
- **Địa chỉ:** container vẫn gọi nhau bằng tên như trong Compose (`mlflow:5000`, `api:8000`). Tên trỏ về địa chỉ cố định của máy trên mạng bridge (`172.17.0.1`), nên không phụ thuộc IP của container, vốn đổi được sau khi khởi động lại. Không dùng `links` vì Docker sẽ gỡ ở bản 30.
- **Mạng:** các container nằm chung một mạng bridge. Lớp tách `prod`/`front` của Compose không còn, nên `dashboard` về mặt kỹ thuật với tới được MLflow và Prefect.

## Mạng

**Không mở cổng vào, không có URL công khai cho dashboard. Nhưng máy bắt buộc phải có đường ra.** Đây là hai việc khác nhau:

| Chiều | Thiết kế hiện tại |
|---|---|
| Vào | Security group không có luật vào nào. Không ALB, không khóa SSH |
| Ra | Chỉ TCP 443, qua IP công khai của máy và internet gateway. IP này không nhận được kết nối nào từ internet |

**Bỏ IP công khai không làm SSM "an toàn hơn", mà làm SSM ngừng chạy** nếu không thay bằng đường ra khác. SSM Agent luôn tự gọi ra AWS ở cổng 443 [1]; SSM lại là đường vào duy nhất.

| Đường ra | Tới được | Vì sao chọn hoặc không |
|---|---|---|
| **IP công khai + internet gateway** | Mọi nơi | Đang dùng. Đủ cho mọi dòng ở bảng dưới, chỉ trả tiền IPv4 |
| NAT gateway, máy ở subnet riêng tư | Mọi nơi | Đã quyết định không dùng: tính tiền theo giờ |
| Chỉ VPC endpoint | Chỉ dịch vụ AWS có endpoint | Chưa hợp: không tới được Docker Hub và Zenodo. Cần khoảng 9 interface endpoint (`ssm`, `ssmmessages`, `ec2messages`, `ecs`, `ecs-agent`, `ecs-telemetry`, `ecr.api`, `ecr.dkr`, `logs`), thêm `sns` cho email cảnh báo và gateway endpoint `s3` [1][2][3]; interface endpoint tính tiền theo giờ |

Máy cần tới những nơi sau:

| Nơi | Để làm gì | Thiếu thì |
|---|---|---|
| Kho gói của Amazon Linux | Cài SSM Agent, AWS CLI, Git ở lần bật đầu | Máy dừng chuẩn bị, có thể không có SSM |
| SSM | Vào máy, chuyển tiếp cổng | Không ai vào được |
| ECS, ECR, S3 | Vào cluster, kéo image, lấy gói phát hành, sao lưu | Ứng dụng không chạy, không có bản sao lưu |
| CloudWatch Logs, SNS | Nhật ký, email cảnh báo | Mất nhật ký, mất email |
| Docker Hub, Zenodo | Image Prometheus; dữ liệu, tải một lần khi `install` | Không có Prometheus; `install` lỗi |

Giả định và cách kiểm lại:

| Giả định | Cơ sở | Kiểm lại trên AWS |
|---|---|---|
| Máy ra được internet | Có route `0.0.0.0/0` và IPv4 công khai; thiếu một trong hai là không ra được [4]. Test offline giữ cả hai | Bước 3: SSM báo `Online` |
| Luật ra chỉ cần 443 | DNS của AWS, giờ hệ thống và metadata không bị security group lọc [5] | Bước 3: mọi địa chỉ trả về mã HTTP |
| Network ACL cho qua | Dùng ACL mặc định của VPC mới, vốn cho phép hết; Terraform không sửa | Như trên |
| Tài khoản không bị chính sách tổ chức chặn IP công khai | **Chưa biết** | `plan` không phát hiện được, chỉ thấy khi `apply` |

Nguồn: [1] [SSM và VPC endpoint](https://docs.aws.amazon.com/systems-manager/latest/userguide/setup-create-vpc.html), [2] [ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/vpc-endpoints.html), [3] [ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html), [4] [internet gateway](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_Internet_Gateway.html), [5] [security group](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-security-groups.html).

## Tài nguyên Terraform sẽ tạo (29)

| Nhóm | Tài nguyên |
|---|---|
| Mạng (6) | VPC, internet gateway, subnet, route table và liên kết, security group không có luật vào |
| Máy (3) | EC2 `m7i-flex.large`, ổ hệ thống 30 GB đi kèm; ổ dữ liệu EBS 20 GB và phép gắn ổ |
| ECS (4) | Cluster, task definition, service, log group |
| Lưu trữ (4) | Bucket S3, chặn công khai, giữ phiên bản cũ, tự xóa bản sao lưu sau 90 ngày |
| IAM (6) | Role máy, policy, instance profile; execution role và policy; policy người xem |
| SSM (1) | Session document chỉ cho cổng 8501 (thêm 3300 nếu bật Grafana) |
| Cảnh báo (4) | Topic SNS, đăng ký email, 2 CloudWatch alarm |
| Chi phí (1) | Budget cảnh báo qua email |

Không do Terraform quản lý:

- **Repository ECR `bloodcast`** đã có sẵn: cấu hình chỉ đọc nó (`data`), nên `apply` không tạo trùng và `destroy` không xóa. Image ứng dụng có tag `<sha>`.
- **VPC mặc định:** không đụng tới.
- **Mật khẩu Grafana:** chỉ khi bật Grafana, tự tạo bằng tay (bước 2).
- **Role `AWSServiceRoleForECS`:** AWS tự tạo khi tài khoản dùng ECS lần đầu.

Nếu sau này muốn Terraform quản lý ECR, thay `data "aws_ecr_repository"` bằng khối dưới đây và chỉ `apply` khi `plan` ghi `1 to import`, `0 to destroy`. Chưa cần cho bản demo.

```hcl
import {
  to = aws_ecr_repository.images
  id = "bloodcast"
}
resource "aws_ecr_repository" "images" {
  name                 = "bloodcast"
  image_tag_mutability = "IMMUTABLE"
  encryption_configuration { encryption_type = "AES256" }
  lifecycle { prevent_destroy = true }
}
```

## Quyền IAM

| Ai | Được làm gì |
|---|---|
| Máy EC2 | Vào đúng cluster này, Session Manager, kéo image `bloodcast`, đọc `releases/*`, đọc và ghi `backups/*`, gửi cảnh báo |
| Execution role | Kéo image `bloodcast`, ghi một log group; thêm quyền đọc một tham số mật khẩu nếu bật Grafana |
| Container | Không có quyền AWS nào; không lấy được quyền của máy (IMDSv2, hop limit 1) |
| Người xem | Chỉ chuyển tiếp tới cổng 8501 (và 3300 nếu bật Grafana), không có shell. Policy được tạo nhưng **không gắn cho ai** |

Từng action, lý do, PassRole, quyền rộng còn lại và các đường vòng: [IAM.md](IAM.md).

## Cảnh báo

| Tình huống | Ai phát hiện | Sau bao lâu |
|---|---|---|
| Task, ECS agent hoặc cả máy ngừng | CloudWatch: ECS không còn gửi số đo | 10 phút trở lên |
| Phần cứng hoặc hệ điều hành lỗi | CloudWatch: `StatusCheckFailed` | khoảng 3 phút |
| Một container chết hoặc không khỏe, `scheduler` không còn chạy, RAM trống dưới 512 MiB, ổ đĩa trên 80%, sao lưu lỗi, quá 26 giờ không có bản sao lưu mới, luật Prometheus đang bật | `bloodcast-host watch` trên máy, mỗi 5 phút | 5 phút |

Tất cả gửi email qua SNS. **Phải bấm xác nhận trong thư đầu tiên của AWS**, nếu không sẽ không nhận được gì. Dừng có chủ ý cũng gây email: tắt máy khi `service_enabled = true` ("service im lặng"), hoặc dừng ứng dụng khi máy còn chạy ("scheduler không chạy").

## Chi phí

Giá Singapore, chưa thuế, 730 giờ/tháng. Đọc ngày 25/12/2026 từ bảng giá công khai (`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<dịch vụ>/current/ap-southeast-1/index.json`), không cần đăng nhập.

| Khoản | Đơn giá (USD) |
|---|---|
| EC2 `m7i-flex.large`, Linux, On-Demand | 0,1197/giờ |
| IPv4 công khai | 0,005/giờ |
| EBS gp3 / snapshot | 0,096 / 0,05 mỗi GB-tháng |
| S3 Standard | 0,025/GB-tháng; 0,005 mỗi 1.000 lần ghi |
| ECR | 0,10/GB-tháng |
| CloudWatch Logs | 0,70/GB ghi vào; 0,03/GB-tháng lưu |
| CloudWatch alarm | 0,10/alarm-tháng; bảng giá ghi 10 alarm đầu là 0 |
| SNS email | 1.000 thư đầu mỗi tháng là 0 |
| Lưu lượng ra internet | 0,12/GB sau phần miễn phí chung |

**Chi phí khi chạy** (tính theo giờ, mất khi tắt máy):

| | 14 giờ thử | 40 giờ | 730 giờ |
|---|---:|---:|---:|
| EC2 | 1,68 | 4,79 | 87,38 |
| IPv4 | 0,07 | 0,20 | 3,65 |
| Nhật ký (giả định 1 GB cho 730 giờ) | 0,01 | 0,04 | 0,73 |
| **Cộng** | **1,76** | **5,03** | **91,76** |

**Chi phí lưu** (trả cả khi tắt máy, cho đến khi xóa):

| | Mỗi tháng | Mỗi tuần |
|---|---:|---:|
| EBS 50 GB (30 hệ thống + 20 dữ liệu) | 4,80 | 1,10 |
| ECR (giả định 3 GB) | 0,30 | 0,07 |
| S3 (giả định 10 GB bản sao lưu) | 0,25 | 0,06 |
| 2 alarm (nếu không được miễn phí) | 0,20 | 0,05 |
| **Cộng** | **5,55** | **1,28** |

**Tổng:** thử 14 giờ rồi xóa trong một tuần khoảng **3**; 40 giờ trong tháng khoảng **10,6**; chạy liên tục khoảng **97,3**; tắt máy cả tháng khoảng **5,6**.

**S3 phụ thuộc số bản được giữ:** mỗi bản sao lưu là một bản đầy đủ và giữ 90 ngày, nên tiền S3 mỗi tháng = số bản × dung lượng mỗi bản (GB) × 0,025. 10 GB chỉ là giả định; ví dụ chạy liên tục 90 ngày với bản 0,5 GB thì là 45 GB, khoảng 1,1 USD/tháng. Đo dung lượng bản đầu tiên rồi tính lại.

Ba con số giả định (nhật ký, ECR, S3) chưa đo được vì chưa có image và bản sao lưu thật. Lưu lượng ra internet coi là 0. ECS trên EC2, SSM cho EC2, tham số loại standard: AWS ghi là không tính thêm tiền. Giá AWS Budgets không có trong bảng giá công khai đã đọc.

### Free Tier: đừng cho rằng miễn phí

Chưa xác minh loại tài khoản. Xem Billing → Free Tier và Credits trước khi `apply`.

| Loại tài khoản | Điều cần biết |
|---|---|
| Mở từ 15/07/2025 | Nhận 100 USD credit, có thể thêm tối đa 100. `m7i-flex.large` nằm trong danh sách được dùng, nhưng **trừ vào credit**: chạy liên tục thì 100 USD hết trong khoảng một tháng |
| — gói Free | Hết credit hoặc hết 6 tháng thì tài khoản **bị đóng băng, mất truy cập dữ liệu**. Tải bản sao lưu về trước lúc đó |
| — gói Paid | Hết credit thì tính tiền thẻ |
| Mở trước đó (Legacy) | Không tìm thấy ưu đãi nào cho máy 8 GB. Coi mọi khoản trong bảng trên là phải trả |

Các khoản dễ phát sinh ngoài dự tính: quên tắt máy (khoảng 3 USD/ngày); ổ đĩa và snapshot vẫn tính tiền khi máy tắt; Budget chỉ gửi email, **không tự tắt máy**.

Cách giữ rẻ nhất: chỉ bật khi diễn tập và khi demo. Cả năm 2019 chạy hết khoảng 6 giờ ở tốc độ 60 giây mỗi đêm.

Giảm tiếp: chỉ khi `docker stats` cho thấy đủ RAM thì mới thử `c7i-flex.large` (4 GB, 0,0978 USD/giờ). Phải giảm `reserve` trong `task/main.tf` trước, nếu không ECS không xếp được task.

## 1. Chuẩn bị

- Danh sách image, phiên bản và phần mềm còn thiếu: [KIEM-KE-IMAGE.md](KIEM-KE-IMAGE.md).
- Commit cần triển khai đã nằm trên `main` và lượt CI của lần push đó có artifact **`release-app-<sha>`**. Nó chỉ được tạo sau khi image qua test và quét, và giữ 90 ngày. Lượt CI chưa xong hoặc đỏ thì chưa có artifact: đợi hoặc sửa, đừng tự build thay.
- Lấy đúng commit đó về máy: Terraform đọc cấu hình trong `configs/public/` của thư mục đang đứng.

```bash
export AWS_PROFILE=<PROFILE> AWS_REGION=ap-southeast-1
git switch --detach origin/main
export SHA=$(git rev-parse HEAD)
export ECR=$(aws ecr describe-repositories --repository-names bloodcast --query 'repositories[0].repositoryUri' --output text)
```

Lấy digest mà CI đã duyệt. `gh` cần quyền đọc Actions; máy phải đăng nhập GHCR (quyền `read:packages`) và ECR.

```bash
RUN=$(gh run list --workflow ci.yml --branch main --event push --commit "$SHA" --json databaseId --jq '.[0].databaseId')
OUT=$(mktemp -d)
gh run download "$RUN" --name "release-app-$SHA" --dir "$OUT"
grep -qx "# Commit $SHA, app only" "$OUT/release.env" && export BLOODCAST_IMAGE=$(sed -n 's/^BLOODCAST_IMAGE=//p' "$OUT/release.env")
```

Chép sang ECR, rồi so digest. **Khác nhau thì dừng:** ECR đang giữ thứ CI chưa kiểm tra.

```bash
docker buildx imagetools create -t "$ECR:$SHA" "${BLOODCAST_IMAGE:?chưa có digest}"
APP_DIGEST=$(aws ecr describe-images --repository-name bloodcast --image-ids imageTag="$SHA" --query 'imageDetails[0].imageDigest' --output text)
if [ "$APP_DIGEST" = "${BLOODCAST_IMAGE#*@}" ]; then echo "app_digest = \"$APP_DIGEST\""; else echo "KHÁC DIGEST, DỪNG LẠI"; fi
```

Repository đặt tag IMMUTABLE: đẩy lại cùng một tag sẽ bị từ chối, đó là chủ ý.

## 2. Grafana: tùy chọn, mặc định tắt

Bỏ qua bước này nếu không dùng Grafana: không cần image, digest, mật khẩu hay cổng nào cho nó. Prometheus vẫn chạy và vẫn gửi cảnh báo.

**Hiện chưa bật được:** CI không phát hành image Grafana, nên không có digest nào đã duyệt để điền. `docker-check.yml` chỉ quét thử hằng tuần, không đẩy image; plugin SQLite 4.1.3 còn lỗ hổng mức HIGH. Không dùng image Grafana lấy từ chỗ khác.

Muốn bật sau này: chờ bản plugin đã sửa, thêm job phát hành Grafana vào `ci.yml` ([cách làm](../../docs/ci-cd.md#grafana-is-outside-this-flow)), rồi chép và so digest như bước 1, điền `grafana_digest`, rồi tạo mật khẩu. Email cảnh báo của máy không theo dõi riêng Grafana: nó chết thì tự khởi động lại nhưng không có email báo.

Tạo trong console: Systems Manager → Parameter Store → Create parameter, loại **Standard**, **SecureString**, khóa mặc định `alias/aws/ssm`, tên `/bloodcast-demo/grafana-admin-password`. Làm ở console để mật khẩu không nằm trong lịch sử shell.

## 3. Tạo hạ tầng, chưa chạy ứng dụng

Chép `terraform.tfvars.example` thành `terraform.tfvars` và điền; để `service_enabled = false`.

```bash
cd infra/ecs
terraform init                      # tải provider hashicorp/aws từ registry.terraform.io
terraform validate
terraform plan -out demo.tfplan     # phải là 29 to add, 0 to change, 0 to destroy
terraform apply demo.tfplan         # từ đây bắt đầu tính tiền
./make-release.sh "$SHA" /tmp
aws s3 cp "/tmp/release-$SHA.tar.gz" "s3://$(terraform output -raw bucket)/releases/"
ID=$(terraform output -raw instance_id)
aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$ID" --query 'InstanceInformationList[0].PingStatus' --output text   # chờ tới khi là Online
aws ssm start-session --target "$ID"
```

Sau 10 phút vẫn không `Online`: đừng mở cổng SSH. Đọc `aws ec2 get-console-output --instance-id "$ID" --latest --output text`; thường là máy không ra được internet nên không cài được SSM Agent (mục [Mạng](#mạng)).

Trên máy EC2:

```bash
sudo cloud-init status --wait       # lỗi: xem /var/log/cloud-init-output.log
# Mã HTTP nào cũng là tới được, kể cả 4xx. Chỉ 000 là không ra được.
R=ap-southeast-1; for h in ssm.$R.amazonaws.com ssmmessages.$R.amazonaws.com ecs.$R.amazonaws.com api.ecr.$R.amazonaws.com \
  s3.$R.amazonaws.com logs.$R.amazonaws.com sns.$R.amazonaws.com registry-1.docker.io zenodo.org; do
  echo "$(curl -s -o /dev/null -m 10 -w '%{http_code}' https://$h/) $h"; done
sudo bloodcast-host install <SHA>
```

## 4. Diễn tập 2018, rồi chạy 2019

Đặt `service_enabled = true`, giữ `run = "rehearsal2018"`, rồi `plan` và `apply`. Trên máy EC2:

```bash
sudo docker ps -a                   # bootstrap: Exited (0)
sudo docker stats --no-stream       # ghi lại RAM lúc train, chỉnh reserve và limit
sudo bloodcast-host flows status
```

Làm đủ [kế hoạch kiểm chứng](KIEM-CHUNG.md): 12 tiêu chí về RAM, tải, tự phục hồi, nhật ký, cảnh báo và khôi phục. Test offline không thay được bước này.

`verify.py judge` trả mã 0 rồi thì đổi `run = "prod2019"` và `apply`. Trạng thái hai năm nằm ở hai thư mục riêng.

Khi năm đã chạy hết: `sudo bloodcast-host flows submit verify`. Mã thoát 0 là đủ và đúng; 3 là đúng nhưng năm chưa chạy hết.

## 5. Xem

Mỗi cổng một cửa sổ terminal. Cổng trên máy người xem phải đúng như bảng, vì các liên kết mở theo số đó. Riêng MLflow dùng hai số khác nhau.

```bash
aws ssm start-session --target <INSTANCE_ID> --document-name bloodcast-demo-viewer \
  --parameters '{"portNumber":["8501"],"localPortNumber":["8501"]}'
```

| `portNumber` (EC2) | `localPortNumber` (máy người xem) | Giao diện | Đăng nhập |
|---|---|---|---|
| 8501 | 8501 | Dự báo (web) | không |
| 3300 | 3300 | Grafana, nếu bật | tài khoản Grafana |
| 8000 | 8000 | API, và trang `/operations` (chỉ người vận hành) | không, chỉ đọc |
| 9090 | 9090 | Prometheus (chỉ người vận hành) | không |
| 4200 | 4200 | Prefect (chỉ người vận hành) | không, **thao tác được** |
| 5000 | 15000 | MLflow (chỉ người vận hành) | không, **thao tác được** |

Các cổng "chỉ người vận hành" dùng document `AWS-StartPortForwardingSession`; người xem bị từ chối. Ví dụ trang vận hành:

```bash
aws ssm start-session --target <INSTANCE_ID> --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8000"],"localPortNumber":["8000"]}'
# rồi mở http://127.0.0.1:8000/operations
```

Không mở 8000 cho người xem: cổng này có cả `/export.zip` (toàn bộ kho vận hành) và `/metrics`, không riêng một trang. Web ở 8501 vì vậy không hiện liên kết tới trang vận hành. Nếu bật Grafana, cấp cho người xem tài khoản vai trò Viewer, không dùng chung `admin` ([vì sao](IAM.md#rà-các-đường-vòng)).

Security group không có luật vào, nên từ internet không tới được cổng nào.

## 6. Sao lưu và khôi phục

**Tự động:** sau 3 giờ chạy và rồi mỗi 24 giờ (mỗi lần bật máy tính lại từ đầu, nên phiên dưới 3 giờ **không** tự sao lưu: chạy tay trước khi tắt), máy tự tạm ngừng lịch, sao lưu lên S3 và chạy tiếp; web vẫn mở. Làm ngay: `sudo bloodcast-host backup-live`. Đang sao lưu thì mọi lệnh làm đổi trạng thái bị từ chối, trừ tạm ngừng lịch. Ngược lại, khi một lệnh `flows submit` đang chạy thì lượt sao lưu tự động báo lỗi và chờ ngày sau; cần thì chạy tay.

### Mất điện hoặc bị ngắt giữa lúc sao lưu

Lịch **vẫn tạm ngừng** sau khi máy bật lại, và máy **không tự bật lại lịch**: nó không phân biệt chắc chắn được lịch dừng vì sao lưu hay vì có người muốn dừng. Trong khoảng 10 phút sau khi bật, bạn nhận email "sao lưu kho … bị ngắt". Dữ liệu đang chạy không hỏng; bản sao lưu dở không bao giờ được dùng.

```bash
sudo bloodcast-host flows status             # xem last_run_day, schedule_paused
sudo bloodcast-host flows schedule --resume  # chạy tiếp
sudo bloodcast-host flows schedule --pause   # hoặc: cố ý để dừng; email sẽ báo ổn định
sudo bloodcast-host backup-live              # rồi làm lại bản sao lưu
```

| Trạng thái sau khi bật lại | Máy làm gì | Bạn làm gì |
|---|---|---|
| Lịch dừng, có tệp `.backup-hold` trong thư mục kho | Báo email; vẫn sao lưu hằng ngày, không bật lịch | Chọn một trong hai lệnh trên |
| Lịch chạy, còn `.backup-hold` (bị ngắt đúng lúc đổi lịch) | Báo email; từ chối sao lưu | `schedule --resume` để xác nhận |
| Lịch dừng, không có `.backup-hold` | Giữ nguyên: người vận hành đã dừng, hoặc vừa khôi phục | Không cần, hoặc `--resume` |
| Prefect không trả lời | Từ chối sao lưu, không đổi lịch | Xem nhật ký `prefect-server` |
| "container của lượt trước còn chạy" | Từ chối lệnh mới | Đợi `docker ps` hết container đó |
| Có thư mục `.restore-old` hoặc `.restore-new` | Báo email; từ chối sao lưu và khôi phục | **Không bật service.** Làm theo dưới đây |

**Luôn tạm ngừng và chạy lại lịch bằng `bloodcast-host flows schedule`, không bằng nút trong Prefect.** Bấm trong Prefect khi đang sao lưu có thể làm hỏng bản sao lưu; bấm tắt rồi bật lại đúng khoảng đó thì script không phát hiện được.

**Khôi phục bị ngắt giữa chừng:** dữ liệu cũ nằm trong `.restore-old` của từng phần (`ops`, `mlflow`, `prefect`), và ba phần có thể đang ở hai thời điểm khác nhau. Giữ `desired-count 0`, tạo snapshot của ổ dữ liệu, chuyển cả thư mục kho ra ngoài `/srv/bloodcast/state/` (đừng xóa), chạy lại `bloodcast-host install <SHA>` để tạo thư mục trống, rồi `restore` lại cùng tệp.

**Khôi phục thử:** tải bản trên S3 về thư mục tạm, khôi phục và kiểm tra từng tệp SQLite, không đụng dữ liệu đang chạy:

```bash
sudo bloodcast-host restore-check <ECR>@<DIGEST ứng dụng> <tệp.tar>
```

**Sao lưu khi đã dừng dịch vụ** (trước khi cập nhật hoặc thay máy):

```bash
sudo bloodcast-host flows quiesce --timeout 900        # trên EC2; lỗi thì dừng ở đây
aws ecs update-service --cluster bloodcast-demo --service bloodcast-demo --desired-count 0    # máy cá nhân
aws ecs wait services-stable --cluster bloodcast-demo --services bloodcast-demo
sudo bloodcast-host backup prod_zenodo_2019 <ECR>@<DIGEST ứng dụng>                            # trên EC2
aws ecs update-service --cluster bloodcast-demo --service bloodcast-demo --desired-count 1    # máy cá nhân
sudo bloodcast-host flows schedule --resume            # trên EC2, khi scheduler đã chạy; bỏ qua nếu năm đã xong
```

Trong lúc dừng, **đừng chạy `terraform apply`**: nó đặt lại số task theo `service_enabled` và có thể bật ứng dụng giữa lúc khôi phục.

**Khôi phục:** làm như trên, và chạy thêm hai lệnh dưới **sau** lệnh `backup`. Đừng bỏ `backup`: khôi phục thay hẳn trạng thái hiện tại, không giữ lại bản nào.

```bash
sudo bash -c '. /etc/bloodcast-host.env; aws s3 cp --region "$REGION" "s3://$BUCKET/backups/<tệp.tar>" /srv/bloodcast/'
sudo bloodcast-host restore prod_zenodo_2019 <ECR>@<DIGEST ứng dụng> /srv/bloodcast/<tệp.tar>
```

Script từ chối khi còn container đang ghi, khi tệp là của kho khác (nhận theo tên tệp, nên đừng đổi tên), và kiểm tra mã băm trước khi thay dữ liệu. Bản sao lưu nào cũng được chụp lúc lịch đang dừng, nên sau khi khôi phục phải `schedule --resume`.

## 7. Tắt, cập nhật, xóa

- **Tạm nghỉ:** `quiesce`, rồi `aws ec2 stop-instances`. Bật lại thì ECS tự chạy lại task, sau đó `schedule --resume`.
- **Cập nhật phiên bản:** chép image, đưa gói mới lên S3, `bloodcast-host install <SHA mới>`. Rồi `flows quiesce --timeout 900`, `backup-live`, đổi `release` và `app_digest`, `apply`; khi `scheduler` mới đã chạy thì `flows schedule --resume`. Lỡ `apply` trước khi `install`: cài xong, chạy `aws ecs update-service --cluster bloodcast-demo --service bloodcast-demo --force-new-deployment`.
- **Thay máy (AMI mới):** sao lưu, `desired-count 0`, `terraform apply -replace=aws_instance.host`, rồi bật lại. Ổ dữ liệu được gắn sang máy mới.
- **Xóa hẳn:** chỉ sau khi xong [mục 8](#8-giữ-bản-cuối-trước-khi-dọn). Tự xóa nội dung bucket (cả các phiên bản cũ), rồi `terraform destroy`. Còn lại và vẫn tính tiền: repository ECR, snapshot cuối của ổ dữ liệu. Tham số mật khẩu cũng còn lại.

## 8. Giữ bản cuối trước khi dọn

**S3 không giữ bản sao lưu mãi.** Mỗi bản bị xóa 90 ngày sau khi **nó** được tạo, kể cả khi đó là bản cuối cùng và máy đã tắt từ lâu. Sau đó phiên bản cũ còn thêm 30 ngày, chỉ người có quyền quản trị bucket lấy lại được. Xóa bucket, hoặc tài khoản bị đóng, là mất ngay.

Vì vậy trước khi dọn phải có một bản **ngoài AWS** và đã khôi phục thử:

1. Trên EC2: `flows quiesce --timeout 900`, `backup-live`, rồi `restore-check` với đúng tệp vừa tạo. Ghi mã băm: `sha256sum /srv/bloodcast/backups/<tệp.tar>`.
2. Trên máy cá nhân, trong một thư mục **ngoài repo**:

   ```bash
   aws s3 cp "s3://<BUCKET>/backups/<tệp.tar>" .
   aws s3 cp "s3://<BUCKET>/releases/release-<SHA>.tar.gz" .
   shasum -a 256 *.tar *.tar.gz | tee SHA256SUMS      # dòng .tar phải trùng mã băm ở bước 1
   ```

3. Khôi phục thử tại chỗ, không cần AWS hay Docker. Đứng ở thư mục đó, `REPO` là repo ở đúng commit `<SHA>`, Python 3.12 trở lên:

   ```bash
   export PYTHONPATH="$REPO/src"; mkdir -p thu/ops thu/mlflow thu/prefect
   python3 -m bloodcast.ops.store verify < <tệp.tar>
   python3 -m bloodcast.ops.store restore --part ops=thu/ops --part mlflow=thu/mlflow --part prefect=thu/prefect < <tệp.tar>
   find thu -name '*.db' -exec sqlite3 {} 'PRAGMA integrity_check' \;   # mọi dòng là ok
   ```

4. Chép cả thư mục sang một nơi thứ hai (ổ cứng ngoài hoặc kho lưu trữ của nhóm). Ghi kèm SHA, digest image, ngày và người kiểm tra.

Bản này cũng chỉ còn chừng nào hai nơi giữ nó còn; nên mở lại và chạy `verify` mỗi khi đổi nơi giữ. Nó chứng minh dữ liệu đọc được, chưa chứng minh cả hệ thống dựng lại được: muốn vậy cần image đúng digest trên GHCR hoặc ECR.

**Mốc đề xuất, không có gì tự động xóa tài nguyên.** Gọi T là ngày báo cáo (chưa biết):

| Mốc | Việc |
|---|---|
| Ngay sau báo cáo | Làm bước 1–4, rồi tắt máy EC2 |
| T + 14 ngày | Nhóm rà: còn ai cần bản chạy trên AWS không, bản ngoài AWS đã đạt bước 3 chưa. Đủ cả hai thì mới tự tay dọn theo mục 7 |
| Chậm nhất 60 ngày sau bản sao lưu cuối | Nếu vẫn chưa dọn: kiểm tra lại bản ngoài AWS, vì bản trên S3 sắp hết hạn |

Trong lúc chờ, máy đã tắt vẫn tốn khoảng 5,6 USD/tháng.
