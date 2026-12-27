# Lần triển khai đầu tiên

**Trạng thái (27/12/2026): đã chạy hết các bước.** Lịch mỗi đêm bật từ 27/12/2026. Dùng lại tài liệu này khi dựng từ đầu. Làm theo đúng thứ tự. Chỗ ghi **DUYỆT** cần một người đồng ý rõ ràng trước khi đi tiếp. Thuật ngữ nằm ở đầu [README](README.md).

| Thuật ngữ mới | Nghĩa |
|---|---|
| MFA | Mã sáu số trên điện thoại, cần thêm khi đăng nhập |
| State | Tệp Terraform dùng để nhớ mình đã tạo những gì |

Chọn **một** thư mục repo và luôn chạy Terraform ở đó, vì `terraform.tfstate` chỉ nằm trong thư mục này.

## Mở phiên đăng nhập

Làm lại mỗi khi phiên hết hạn. Lệnh đầu hỏi mã MFA; gõ mã trong terminal của bạn, không gửi cho ai.

```bash
cd infra/ecs
export AWS_REGION=ap-southeast-1
aws sts get-caller-identity --profile thesis --query Arn --output text
eval "$(aws configure export-credentials --profile thesis --format env)"
unset AWS_PROFILE
```

Dòng `eval` cần thiết vì Terraform không dùng được phiên MFA mà AWS CLI đã lưu. Nó chỉ có tác dụng trong terminal đang mở. Đừng in các biến đó ra màn hình.

## Trình tự

### 1. Image

Merge PR vào `main` và chờ CI xanh, rồi chép image sang ECR. `<SHA>` là commit trên `main`:

```bash
gh run download --name "release-app-<SHA>" --dir /tmp/release   # có dòng BLOODCAST_IMAGE=ghcr.io/...@sha256:...
docker buildx imagetools create --tag "<ECR>/bloodcast:<SHA>" "<BLOODCAST_IMAGE>"
```

Digest trên ECR phải trùng digest của GHCR. Image hơn 1 GB cho cả hai loại CPU, nên mạng chậm dễ bị đứt giữa chừng; chạy lại lệnh đó thì phần đã gửi không phải gửi lại.

### 2. Lịch sử 2019 (máy cá nhân, chạy một lần)

```bash
./make-history.sh "<BLOODCAST_IMAGE>" 2019-11-30 ~/bloodcast-history.tar
```

Phải thấy dòng `Xong`. Ở máy phát triển, 20 đêm mất khoảng một phút, nên 334 đêm mất khoảng 20 phút, chưa tính các đêm có train.

### 3. Ba mật khẩu

Tạo ngẫu nhiên, đi thẳng vào SSM, không hiện ra màn hình:

```bash
for name in db-password db-reader-password grafana-password; do
  aws ssm put-parameter --name "/bloodcast/$name" --type SecureString --value "$(openssl rand -hex 24)" --query Version
done
```

### 4. Tạo hạ tầng

```bash
cp terraform.tfvars.example terraform.tfvars   # điền app_digest và alert_email
terraform init
terraform plan -out=demo.tfplan
```

Phải thấy `0 to change, 0 to destroy`. **DUYỆT:** từ lệnh sau trở đi bắt đầu tính tiền, khoảng 1,5 USD mỗi ngày.

```bash
terraform apply demo.tfplan
```

Mất khoảng 10–15 phút, chủ yếu chờ RDS. AWS gửi một thư, **bấm xác nhận trong thư**, nếu không sẽ không nhận được cảnh báo. Chép `terraform.tfstate` sang một chỗ riêng ngoài repo.

| Lỗi có thể gặp | Cách xử lý |
|---|---|
| Role vừa tạo chưa có hiệu lực | Chờ một phút, `plan` và `apply` lại |
| `FreeTierRestrictionError` | Gói Free không cho cấu hình đó. Đọc tên thiết lập trong thông báo rồi giảm xuống |
| Bỏ hẳn | README, mục Dọn dẹp |

### 5. Nạp lịch sử

```bash
aws s3 cp ~/bloodcast-history.tar "s3://$(terraform output -raw bucket)/history/2019.tar"
./job.sh load "s3://$(terraform output -raw bucket)/history/2019.tar"
```

Phải thấy `LOADED, last night 2019-11-30`. Đã có lịch sử thì lệnh này từ chối, không ghi đè.

### 6. Bật các trang 24/7

Đặt `service_enabled = true` rồi `plan`, `apply`. Chờ khoảng 5 phút:

```bash
aws ecs describe-services --cluster bloodcast --services bloodcast --query 'services[0].[runningCount,events[0].message]'
aws ecs describe-tasks --cluster bloodcast --tasks $(aws ecs list-tasks --cluster bloodcast --service-name bloodcast --query 'taskArns[]' --output text) \
  --query 'tasks[0].containers[].[name,lastStatus,healthStatus]' --output table
```

Phải thấy `1`, và năm container `RUNNING` (`config` đã `STOPPED` là đúng). Mở dashboard và Grafana theo [README](README.md#xem-các-trang-qua-ssm).

### 7. Chạy thử một đêm

```bash
./job.sh night
```

Phải thấy `NIGHT OK, last forecast 2019-12-01` rồi `BACKUP OK`. Dashboard phải đổi sang ngày mới.

### 8. Bật lịch

**DUYỆT:** từ đây mỗi ngày dùng mất một ngày của tháng 12/2019. Đặt `nightly_enabled = true` rồi `plan`, `apply`.

### 9. Mở trang công khai

Cần một tên miền ở Cloudflare, và một token có quyền sửa Tunnel, DNS và đọc Access. Image phải có thư mục `docker/navbar`.

1. Trong Cloudflare Zero Trust, tạo ứng dụng Access cho tên miền, với danh sách email được vào.
2. Tạo Tunnel và cất khóa của nó vào SSM. Phải chạy trước khi `apply`, nếu không các trang không khởi động được:

   ```bash
   set -a; . ../../.env; set +a       # CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID
   ./tunnel.sh setup <TÊN MIỀN>
   ```

3. Đặt `web_domain = "<TÊN MIỀN>"` rồi `plan`, `apply`. Các trang gián đoạn vài phút.
4. **DUYỆT:** từ đây tên miền dẫn vào AWS. Lệnh in ra bản ghi cũ để quay về được:

   ```bash
   ./tunnel.sh point <TÊN MIỀN>
   ```

Phải thấy: chưa đăng nhập thì địa chỉ nào cũng dẫn tới trang của Cloudflare; đăng nhập rồi thì cả ba tab mở được.

### 10. Bật CD

Làm theo [CD.md](CD.md#bật-làm-một-lần). Từ đây không cần chép image bằng tay nữa.

## Kiểm tra sau khi bật

| Việc | Cách làm | Đạt khi |
|---|---|---|
| Lịch tự chạy | Chờ qua 20:00, xem nhật ký tiền tố `nightly` | Có `NIGHT OK` mà không ai gọi |
| Cảnh báo tới nơi | `./job.sh run rollback --by thử` (thiếu `--reason` nên lỗi, không đổi gì) | Nhận thư trong vài phút |
| Đủ bộ nhớ | `aws cloudwatch get-metric-statistics` cho `AWS/ECS` `MemoryUtilization`, hoặc xem trong console | Dưới 85% khi đang mở mọi trang |
| Tự hồi phục | Trong console EC2, khởi động lại máy | Các trang tự trở lại, dữ liệu còn nguyên |
| Sao lưu dùng được | README, mục Sao lưu | `verify` báo `OK` |
| Không có cổng vào | `aws ec2 describe-security-groups --filters Name=group-name,Values='bloodcast-*' --query 'SecurityGroups[].IpPermissions[].IpRanges'` | Rỗng |
