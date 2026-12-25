# Bản nháp EC2 + Docker Compose (không phải kế hoạch ECS)

> **Không `apply` thư mục này.** Hướng đã chọn cho AWS là **Amazon ECS**: xem [docs/ke-hoach-aws-ecs.md](../../docs/ke-hoach-aws-ecs.md). Mã Terraform ở đây tạo một máy EC2 độc lập chạy Docker Compose; không có cluster, task definition hay service ECS nào. Bản nháp ECS nằm ở [infra/ecs](../ecs/README.md). Tài liệu dưới đây mô tả đúng bản nháp EC2 và chỉ giữ lại để tham khảo. Từ 25/12/2026 Grafana là tùy chọn (`--profile grafana`): bỏ qua các bước Grafana bên dưới, vì chưa có image nào qua bước quét.

**Trạng thái: bản nháp sai hướng, chờ thay thế.** Cấu hình Terraform mới được kiểm tra định dạng, chưa qua `validate` hay `plan`.

Đây là bản **phát lại** (`replay`) năm 2019 từ dữ liệu công khai Zenodo, không phải bản live. Dữ liệu hết ngày 31/12/2019: đặt `OPS_MODE=live` thì hệ thống chạy bù cả năm rồi lỗi từ đêm 02/01/2020. `docker-compose.aws.yml` ghi cứng `replay`. Không đưa dữ liệu bệnh viện lên máy này.

| Thuật ngữ | Nghĩa |
|---|---|
| SSM Session Manager | Dịch vụ AWS mở shell hoặc chuyển tiếp cổng tới máy EC2 bằng quyền IAM, không cần SSH hay cổng mở |
| Security group | Tường lửa của máy EC2 |
| Digest | Mã SHA-256 của image; khác tag ở chỗ không thể bị trỏ sang nội dung khác |
| Gói phát hành | Kho Git rút gọn chỉ có một commit: vừa là mã cấu hình trên máy chủ, vừa để `verify` tra commit |

## Kiến trúc của bản nháp EC2

```mermaid
flowchart LR
    V["Máy người xem<br/>127.0.0.1:8501, 3300, 4200, 15000"] -->|"phiên SSM (IAM)"| S["AWS Systems Manager"]
    subgraph VPC["VPC: không có luật vào"]
        E["EC2 m7i-flex.large<br/>Docker Compose, chế độ replay"]
        D[("EBS gp3 50 GB<br/>SQLite, MLflow, Prefect")]
        E --- D
    end
    E -->|"kết nối đi ra, cổng 443"| S
    E -->|kéo image| R["ECR"]
    E <-->|"gói phát hành, bản sao lưu"| B["S3 riêng tư"]
```

Mọi dịch vụ dùng chung tệp SQLite nên nằm trên một máy. `mlflow-dev` tắt mặc định.

## Quyền và mạng được tạo

| Thứ | Nội dung |
|---|---|
| Security group | Không có luật vào. Đi ra: 443 (SSM, ECR, S3, Docker Hub, Zenodo) và 80 (gói Ubuntu) |
| IP công khai | Có, chỉ để đi ra. NAT gateway đắt hơn; chỉ có VPC endpoint thì không tới được Docker Hub, Zenodo và gói Ubuntu |
| Role của máy chủ | `AmazonSSMManagedInstanceCore`; kéo image từ đúng một repository ECR; đọc `releases/*`, đọc và ghi `backups/*` trong đúng một bucket |
| Container | Không dùng được role của máy chủ (IMDSv2, hop limit 1) |
| Policy người xem | Chỉ chuyển tiếp cổng tới máy này, không có shell. Terraform tạo nhưng không gắn cho ai |

Người có policy này chuyển tiếp được **mọi** cổng của máy, kể cả Prefect và MLflow vốn không có đăng nhập. Chỉ gắn cho thành viên nhóm.

## 1. Chuẩn bị (máy cá nhân)

Cần Terraform, AWS CLI, Session Manager plugin, Docker, và một phiên AWS đang đăng nhập.

Kiểm tra trong console: loại gói và credit còn lại, repository ECR đã có, tài khoản được phép dùng loại máy đã chọn.

Thay đổi phải được commit và merge vào `main` trước. Sau đó chạy tay workflow `docker` trên `main` (GitHub → Actions → docker → Run workflow): merge chỉ sửa tệp Compose hoặc `infra/` không tự kích hoạt workflow này, mà image và gói phát hành phải cùng một commit.

```bash
export REGION=ap-southeast-1
export SHA=$(git rev-parse origin/main)
export ECR=<ACCOUNT_ID>.dkr.ecr.$REGION.amazonaws.com/<REPOSITORY>
export GHCR=ghcr.io/<OWNER>/<REPO>

# Chép image đã được CI quét từ GHCR sang ECR (đăng nhập cả hai registry trước), rồi ghi lại digest.
docker buildx imagetools create -t "$ECR:$SHA" "$GHCR:$SHA"
docker buildx imagetools inspect "$ECR:$SHA" --format '{{.Manifest.Digest}}'

# Gói phát hành: đúng một commit, không kèm lịch sử. Chỉ có tệp git theo dõi.
work=$(mktemp -d)
git clone --quiet --bare --depth 1 --branch main "file://$(git rev-parse --show-toplevel)" "$work/release.git"
test "$(git -C "$work/release.git" rev-parse HEAD)" = "$SHA"   # sai: cập nhật nhánh main ở máy rồi làm lại
tar -C "$work" -czf "$work/release-$SHA.tar.gz" release.git
```

## 2. Tạo hạ tầng

Tạo `infra/aws/terraform.tfvars` (git bỏ qua) với `ecr_repository` và `alert_email`.

```bash
cd infra/aws
terraform init
terraform validate
terraform plan -out demo.tfplan     # đọc kỹ trước khi đi tiếp
terraform apply demo.tfplan         # từ đây bắt đầu tính tiền
aws s3 cp "$work/release-$SHA.tar.gz" "s3://$(terraform output -raw bucket)/releases/"
aws ssm start-session --region "$REGION" --target "$(terraform output -raw instance_id)"
```

## 3. Cài đặt (trên máy EC2)

```bash
sudo -i
set -u
cloud-init status --wait && test -f /opt/bloodcast/.host-ready
REGION=ap-southeast-1
SHA=<COMMIT>  BUCKET=<BUCKET>  IMAGE=<ECR>@sha256:<DIGEST>

cd /opt/bloodcast
aws s3 cp "s3://$BUCKET/releases/release-$SHA.tar.gz" .
tar -xzf "release-$SHA.tar.gz"
git clone --quiet release.git app
cd app && test "$(git rev-parse HEAD)" = "$SHA"

# Dữ liệu công khai Zenodo, kiểm tra SHA-256 cả zip lẫn CSV. Địa chỉ và mã băm lấy từ script demo.
eval "$(grep -E '^(DATA|CSV|URL|ZIP_SHA256|CSV_SHA256)=' demo)"
mkdir -p "$(dirname "$CSV")"
curl -fL --retry 3 -o "$DATA/data+code.zip" "$URL"
echo "$ZIP_SHA256  $DATA/data+code.zip" | sha256sum -c -
python3 -I -c 'import sys, zipfile
z = zipfile.ZipFile(sys.argv[1]); name = next(n for n in z.namelist() if n.endswith("/" + sys.argv[2].rsplit("/", 1)[1]))
open(sys.argv[2], "wb").write(z.read(name))' "$DATA/data+code.zip" "$CSV"
echo "$CSV_SHA256  $CSV" | sha256sum -c -

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}"
docker pull "$IMAGE"
docker image inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$IMAGE" | grep -x "BLOODCAST_SOURCE_REVISION=$SHA"

S=/opt/bloodcast/replay.settings
install -m 0600 infra/aws/replay.settings.example "$S"
sed -i "s|^BLOODCAST_IMAGE=.*|BLOODCAST_IMAGE=$IMAGE|
s|^BLOODCAST_IMAGE_ID=.*|BLOODCAST_IMAGE_ID=$(docker image inspect --format '{{.Id}}' "$IMAGE")|
s|^GRAFANA_ADMIN_PASSWORD=.*|GRAFANA_ADMIN_PASSWORD=$(openssl rand -hex 16)|" "$S"
```

Dừng lại nếu bất kỳ lệnh kiểm tra nào báo lỗi. Lấy mật khẩu Grafana (tài khoản `admin`) bằng cách mở `replay.settings` trên máy chủ; đừng chụp màn hình lúc này.

Trong mỗi phiên shell mới, khai báo lại hàm sau rồi mới dùng các lệnh bên dưới:

```bash
cd /opt/bloodcast/app
dc() { docker compose -p "${PROJECT:-bloodcast}" --env-file "${SETTINGS:-/opt/bloodcast/replay.settings}" -f docker-compose.yml -f docker-compose.aws.yml "$@"; }
```

## 4. Diễn tập 2018, rồi chạy 2019

Diễn tập dùng project và volume riêng nên không đụng lịch sử 2019. Hai bản dùng cùng cổng, vì vậy không chạy cùng lúc.

```bash
sed -e 's|ops_zenodo_prod2019|ops_zenodo_rehearsal2018|' -e 's|^\(BLOODCAST_PERIOD_[A-Z]*=\)2019|\12018|' \
    -e "s|^BLOODCAST_STORE_NAME=.*|BLOODCAST_STORE_NAME=$(sed -n 's/^store_name: *\([A-Za-z0-9_-]*\).*/\1/p' configs/public/ops_zenodo_rehearsal2018.yaml)|" \
    -e 's|^DEMO_SECONDS_PER_DAY=.*|DEMO_SECONDS_PER_DAY=20|' /opt/bloodcast/replay.settings > /opt/bloodcast/rehearsal.settings
chmod 600 /opt/bloodcast/rehearsal.settings

PROJECT=bloodcast-2018 SETTINGS=/opt/bloodcast/rehearsal.settings
dc build grafana          # image gốc ghim digest, plugin kiểm tra SHA-256
dc up -d --no-build
dc ps -a                  # bootstrap phải là Exited (0)
docker stats --no-stream  # ghi lại RAM lúc train; chỉnh mem_limit hoặc loại máy nếu thiếu
dc down                   # giữ volume
unset PROJECT SETTINGS

dc up -d --no-build       # bản 2019, từ kho trống, khoảng 6 giờ
dc exec -T scheduler python -m bloodcast.flows status
```

Sau khi chạy xong năm: `dc exec -T scheduler python -m bloodcast.flows submit verify`. Mã thoát 0 là đủ và đúng; 3 là đúng nhưng năm chưa chạy hết.

## 5. Người xem truy cập

Mỗi cổng một cửa sổ terminal. Cổng máy cá nhân phải trùng cổng máy chủ, vì các liên kết và giao diện Prefect gọi đúng địa chỉ đó.

```bash
aws ssm start-session --region ap-southeast-1 --target <INSTANCE_ID> \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8501"],"localPortNumber":["8501"]}'
```

| Cổng | Giao diện | Đăng nhập |
|---|---|---|
| 8501 | Dự báo (web) | không |
| 3300 | Grafana | `admin` |
| 4200 | Prefect | không, **thao tác được** |
| 15000 | MLflow | không, **thao tác được** |

## 6. Sao lưu, tắt máy, xóa

```bash
BUCKET=<BUCKET>
dc exec -T scheduler python -m bloodcast.flows quiesce --timeout 900   # lỗi thì dừng ở đây
dc stop scheduler verifier api dashboard mlflow prefect-server
F=/opt/bloodcast/backup-$(date -u +%Y%m%dT%H%M%SZ).tar
dc run --rm --no-deps -T maintenance python -m bloodcast.ops.store backup \
  --part ops=/ops --part mlflow=/mlflow --part prefect=/prefect > "$F"
dc run --rm --no-deps -T maintenance python -m bloodcast.ops.store verify < "$F" && aws s3 cp "$F" "s3://$BUCKET/backups/"
dc up -d --no-build
dc exec -T scheduler python -m bloodcast.flows schedule --resume       # bỏ qua nếu năm đã chạy xong
```

- **Tạm nghỉ:** `aws ec2 stop-instances`. Máy tắt không tính tiền EC2 và IP, vẫn tính ổ đĩa. Bật lại thì dịch vụ tự chạy tiếp.
- **Xóa hẳn:** tải bản sao lưu về, tự xóa nội dung bucket, rồi `terraform destroy`. Lệnh này **xóa cả ổ đĩa và lịch sử demo**. Repository ECR không do Terraform quản lý nên còn lại.

## Chi phí của bản nháp EC2

Không áp dụng cho ECS.

Đơn giá Singapore theo bảng giá công khai của AWS ngày 25/12/2026, 730 giờ/tháng, chưa thuế.

| Khoản | Đơn giá | USD/tháng |
|---|---|---:|
| EC2 `m7i-flex.large` | 0,1197 USD/giờ | 87,4 |
| EBS gp3 50 GB | 0,096 USD/GB-tháng | 4,8 |
| IPv4 công khai | 0,005 USD/giờ | 3,7 |
| ECR, S3 (ước lượng) | | 1–2 |
| **Bật liên tục** | | **khoảng 97** |
| **Tắt máy, giữ ổ đĩa** | | **khoảng 6** |

Budget chỉ gửi email, không tự tắt máy, và tính chi phí của cả tài khoản.
