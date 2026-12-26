# Danh sách kiểm cho lần triển khai đầu

**Trạng thái: chưa chạy bước nào trên AWS.** Lệnh chi tiết nằm ở [README](README.md); ở đây là thứ tự, kết quả phải thấy và chỗ phải dừng. Bốn điểm **DUYỆT** cần một người đồng ý rõ ràng trước khi đi tiếp.

## Đầu vào còn thiếu

| Cần | Dùng ở đâu | Ai cung cấp |
|---|---|---|
| Email nhận cảnh báo | `alert_email`; thiếu thì `plan` dừng | Nhóm |
| Người duyệt `apply` | Điểm duyệt 2, 3, 4 | Nhóm |
| Loại gói AWS và credit còn lại | Billing → Free Tier, Credits. Gói Free hết hạn thì mất cả dữ liệu | Chủ tài khoản |
| Ngày báo cáo | Tính ngày rà dọn ([README, mục 8](README.md#8-giữ-bản-cuối-trước-khi-dọn)). Không chặn triển khai | Nhóm |

## Trên máy cá nhân, làm một lần

1. Cài `session-manager-plugin` theo trang tài liệu AWS Systems Manager. **Không có nó thì không vào được máy.**
2. Cho `gh` đọc package rồi đăng nhập GHCR. Lệnh đầu mở trình duyệt để bạn xác nhận:

   ```bash
   gh auth refresh -h github.com -s read:packages
   gh auth token | docker login ghcr.io -u "$(gh api user --jq .login)" --password-stdin
   ```

3. Mở Docker Desktop (cần cho bước chép image).
4. Chọn **một** thư mục repo và luôn chạy Terraform ở đó. `terraform.tfstate` chỉ nằm trong `infra/ecs` của thư mục này và git bỏ qua nó: xóa thư mục hay worktree là mất, và Terraform không còn biết mình đã tạo gì. Sau mỗi `apply`, chép tệp đó sang một chỗ riêng ngoài repo.

## Trước khi tạo gì (chỉ đọc)

```bash
export AWS_PROFILE=<PROFILE> AWS_REGION=ap-southeast-1
aws sts get-caller-identity --query Account --output text     # đúng tài khoản của nhóm
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A --query Quota.Value --output text   # ít nhất 2 (vCPU)
aws ec2 describe-instance-type-offerings --filters Name=instance-type,Values=m7i-flex.large --query 'length(InstanceTypeOfferings)'   # khác 0
aws ecr describe-repositories --repository-names bloodcast --query 'repositories[0].imageTagMutability' --output text   # IMMUTABLE
session-manager-plugin --version && docker info --format '{{.ServerVersion}}'
```

Hạn mức là 0 hoặc 1 thì dừng: phải xin tăng ở Service Quotas và chờ AWS trả lời.

## Trình tự

| # | Việc | Phải thấy | Không thấy thì |
|---|---|---|---|
| 1 | **DUYỆT 1:** merge PR bằng **merge commit** | CI trên `main` xanh, có artifact `release-app-<sha>`. Mất khoảng 25–30 phút | Đọc lượt CI đỏ, sửa bằng PR mới. Chưa có gì trên AWS |
| 2 | README bước 1: lấy digest, chép sang ECR | In ra dòng `app_digest = "sha256:…"` | `KHÁC DIGEST` thì dừng. `denied` là chưa đăng nhập GHCR hoặc ECR |
| 3 | Điền `terraform.tfvars`, `plan` | `29 to add, 0 to change, 0 to destroy`; `service_enabled = false` | Có `change` hay `destroy`: dừng, đang dùng nhầm state |
| 4 | **DUYỆT 2:** `apply`. Từ đây tính tiền, khoảng 3 USD/ngày khi máy bật | Xong không lỗi; có thư của AWS, **bấm xác nhận** | Lỗi giữa chừng: đọc lỗi, `plan` lại. Bỏ hẳn: `terraform destroy` |
| 5 | Chờ máy, vào bằng SSM, kiểm tra đường ra | `Online`; `cloud-init` ghi `done`; vòng `curl` không có `000` | [README, bước 3](README.md#3-tạo-hạ-tầng-chưa-chạy-ứng-dụng) |
| 6 | Kiểm tra máy đã vào cluster | `aws ecs list-container-instances --cluster bloodcast-demo` có một dòng | Trên máy: `sudo systemctl status ecs`; dừng thì `sudo systemctl start ecs` |
| 7 | Đưa gói lên S3, `bloodcast-host install <SHA>` | `Đã cài <SHA>` | Xem dòng lỗi; chạy lại được nhiều lần |
| 8 | **DUYỆT 3:** `service_enabled = true`, diễn tập 2018. Bật `verify.py sample` **trước** | `bootstrap` thoát mã 0, 7 container chạy | `service_enabled = false`, `apply`, đọc nhật ký rồi sửa |
| 9 | Làm đủ [KIEM-CHUNG.md](KIEM-CHUNG.md) | `verify.py judge` trả mã 0, xong phần kiểm tra tay | Mã 1 hoặc 2 thì không sang 2019 |
| 10 | **DUYỆT 4:** sao lưu, `run = "prod2019"`, `apply` | `flows status` cho thấy năm 2019 | Trạng thái 2018 vẫn còn riêng: đổi lại `run` |
| 11 | Khoảng 6 giờ sau: `flows submit verify`, `restore-check` | Mã 0 ở cả hai | Giữ nguyên máy, đọc báo cáo của `verify` |

Bước 1–7 làm được trong một buổi sáng. Bước 8–9 cần khoảng 6 giờ, bước 10–11 thêm 6 giờ nữa: **đừng tính có bản 2019 đã kiểm chứng ngay trong ngày đầu**.

`apply` lần đầu có thể báo lỗi vì role hoặc service-linked role vừa tạo chưa kịp có hiệu lực. Chờ một phút, `plan` lại, thấy chỉ còn phần chưa tạo thì `apply` tiếp.

## Quay lại

| Đang ở | Cách quay lại | Còn tính tiền |
|---|---|---|
| Sau bước 4, chưa có dữ liệu cần giữ | `terraform destroy`. Bucket đã có tệp thì phải tự xóa nội dung trước, gồm cả phiên bản cũ | ECR; snapshot cuối của ổ dữ liệu, tự xóa trong EC2 → Snapshots |
| Ứng dụng lỗi | `service_enabled = false`, `apply` | Máy và ổ đĩa |
| Hỏng dữ liệu | [README, mục 6](README.md#6-sao-lưu-và-khôi-phục): `backup` trước, rồi `restore` | Máy và ổ đĩa |
| Bản mới lỗi | [README, mục 7](README.md#7-tắt-cập-nhật-xóa) với `release` và `app_digest` cũ | Máy và ổ đĩa |
| Nghỉ qua đêm | `flows quiesce`, `backup-live`, `aws ec2 stop-instances` | Ổ đĩa, khoảng 0,2 USD/ngày |

ECS không tự quay về bản cũ, vì bản mới có thể đã ghi vào kho.
