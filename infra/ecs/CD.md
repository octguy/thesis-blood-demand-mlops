# Tự triển khai bản mới (CD)

**Trạng thái (27/12/2026): đang bật.** Lần đầu chạy ngày 27/12/2026 mất khoảng 4 phút, gồm cả chép image. Trường hợp lỗi và quay về bản trước mới được thử với `aws`, `gh`, `docker` giả (`tests/test_aws_deploy.py`), chưa thử trên AWS thật.

| Thuật ngữ | Nghĩa |
|---|---|
| CD | Bản đã qua CI tự lên AWS, không ai phải gõ lệnh |
| OIDC | GitHub ký một token cho từng lượt chạy; AWS đổi nó lấy quyền tạm một giờ, nên không lưu khóa AWS nào |
| Subject | Dòng trong token cho biết lượt chạy thuộc repo nào, nhánh nào |

```mermaid
flowchart LR
  A[Merge vào main] --> B[ci.yml: test, build, quét, phát hành]
  B --> C{Image có gì mới?}
  C -- không --> D[Dừng, bản cũ chạy tiếp]
  C -- có --> E[Chép image sang ECR]
  E --> F[Chờ lượt chạy đêm xong, nếu đang chạy]
  F --> G[Đổi bản cho các trang 24/7]
  G -- lỗi --> H[ECS quay về bản trước]
  G -- khỏe --> I[Đổi bản cho nightly, ghi lại digest]
```

- **Chỉ đổi phiên bản ứng dụng.** Sửa trong `infra/ecs` vẫn phải `terraform apply` bằng tay. Lượt chạy có cảnh báo khi thấy commit sửa Terraform.
- Các trang gián đoạn vài phút, vì chỉ có một máy.
- `nightly` chỉ đổi sau khi các trang chạy được với bản mới.
- `apply` sau đó không kéo ứng dụng về bản cũ: Terraform đọc digest đang chạy từ `/bloodcast/app-digest` trong SSM.

## Bật, làm một lần

Các trang phải đang chạy.

1. Lấy phần đầu của subject, rồi đặt `github_subject = "<PHẦN ĐẦU>:ref:refs/heads/main"` trong `terraform.tfvars`. `app_digest` phải là bản **đang chạy**.

   ```bash
   gh api 'repos/{owner}/{repo}/actions/oidc/customization/sub' --jq .sub_claim_prefix
   ```

2. `plan`, `apply`: thêm provider, role, policy và tham số `app-digest`.
3. Cho GitHub biết role. Để trong secret vì ARN có số tài khoản mà nhật ký của repo là công khai:

   ```bash
   terraform output -raw deploy_role | gh secret set AWS_DEPLOY_ROLE
   gh variable set AWS_DEPLOY_ENABLED --body true
   ```

## Dùng

| Việc | Cách làm |
|---|---|
| Bản mới | Merge vào `main` |
| Quay về bản cũ, hoặc chạy lại | Actions → deploy-aws → Run workflow, nhập SHA đầy đủ của commit. Commit chỉ sửa tài liệu không có bản phát hành: chọn commit có code gần nhất trước nó. Digest được giữ 90 ngày |
| Bản mới cố ý đổi cấu hình hoặc dữ liệu | Ghi hai mã băm và lý do vào `configs/public/accepted_changes.yaml` trong cùng pull request, hoặc chạy tay như trên và điền `note`. Không có cả hai thì đêm đầu tiên dừng lại và báo lỗi |
| Tạm tắt, ví dụ gần ngày bảo vệ | `gh variable set AWS_DEPLOY_ENABLED --body false` |
| Thu hồi hẳn | `github_subject = ""` rồi `apply` |

## Lịch sử do bản cũ ghi

Bản mới đọc được kho của bản cũ ngay: bảng **Flow runs** ghi `not recorded` ở những gì bản cũ không lưu, bảng **Decisions** còn trống. Trước đêm kế tiếp, `nightly` tự làm ba việc, lặp lại cũng không sao (`src/bloodcast/ops/upgrade.py`):

1. Thêm cột mới vào kho.
2. Đổi tên thí nghiệm và mô hình trên MLflow theo cấu hình mới. Mã, lượt chạy và phiên bản giữ nguyên.
3. Dựng bảng quyết định từ các sự kiện đã lưu.

Muốn có ngay, hoặc khi lịch mỗi đêm đang tắt: `./job.sh upgrade`. Sau bước này bản **cũ** không chạy tiếp được trên kho đó, vì nó tìm mô hình theo tên cũ; muốn quay về bản cũ thì nạp lại bản sao lưu trước đó ([README](README.md#sao-lưu-và-khôi-phục)).

## Khi lỗi

| Thông báo | Trạng thái | Làm gì |
|---|---|---|
| `did not become healthy` | Đã về bản trước, `nightly` chưa đổi | Đọc nhật ký `service` ở CloudWatch, sửa rồi merge |
| `not within ... minutes` | Có thể đang đổi dở | Xem ECS → service → Events, rồi chạy lại cùng SHA |
| `these containers are not running` | Bản mới đã lên, nhưng một trang phụ hỏng | Xem nhật ký của container đó |

## Rủi ro còn lại

- **Ai merge được vào `main` thì đổi được bản đang chạy**, và qua đó đọc được các mật khẩu mà ứng dụng dùng. Chỉ chứa dữ liệu công khai; dữ liệu bệnh viện thì **không** dùng cách này.
- Bản mới có thể ghi vào kho theo cách bản cũ không đọc được. ECS chỉ quay về phiên bản, không quay về dữ liệu: khi đó khôi phục theo [README, mục Sao lưu](README.md#sao-lưu-và-khôi-phục).
