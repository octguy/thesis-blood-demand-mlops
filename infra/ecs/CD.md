# Tự triển khai bản mới (CD)

**Trạng thái (27/12/2026): đang bật.** Ngày 27/12/2026, một thay đổi của ứng dụng (`750cc55`) tự lên AWS 20 phút sau khi merge, không ai bấm gì; các trang gián đoạn khoảng 2 phút. Trường hợp lỗi và quay về bản trước mới được thử với `aws`, `gh`, `docker` giả (`tests/test_aws_deploy.py`), chưa thử trên AWS thật.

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

Trong Actions → deploy-aws, mỗi bước là một job:

| Job | Làm gì | Nếu lỗi |
|---|---|---|
| 1. is there a new image? | So bản CI phát hành với bản đang chạy. Không có gì mới thì các job sau hiện "skipped" | AWS chưa đổi gì |
| 2. copy the image to AWS | Chép image từ GHCR sang ECR, thử tối đa 3 lần | Bản cũ vẫn chạy |
| 3. switch the pages | Chờ đêm đang chạy xong, đổi bản, chờ tới khi khỏe | ECS quay về bản trước |
| 4. switch the nightly job | Đổi `nightly` sang cùng image, ghi digest cho Terraform | Trang đã mới, `nightly` còn cũ: chọn "Re-run failed jobs" |
| 5. are all containers running? | Xem từng container | Bản mới đã lên, nhưng một trang phụ hỏng |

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
| Bản mới cố ý đổi một con số trong cấu hình, hoặc đổi dữ liệu | Ghi hai mã băm và lý do vào `configs/public/accepted_changes.yaml` trong cùng pull request, hoặc chạy tay như trên và điền `note`. Không có cả hai thì đêm đầu tiên dừng lại và báo lỗi. Đổi chính sách, danh sách mô hình hay cách cập nhật thì phải [nạp lịch sử mới](#khi-đổi-thiết-kế) |
| Tạm tắt, ví dụ gần ngày bảo vệ | `gh variable set AWS_DEPLOY_ENABLED --body false` |
| Thu hồi hẳn | `github_subject = ""` rồi `apply` |

## Khi đổi thiết kế

**Thiết kế** là chính sách (`policy.kind`), danh sách loại mô hình, mô hình nào được tinh chỉnh (`policy.finetune`), và tên mô hình đã đăng ký. Hai thiết kế không bao giờ nối tiếp nhau trong một lịch sử: không ai còn nói được một quyết định theo quy tắc nào. Bản mới gặp kho của thiết kế khác thì (`src/bloodcast/ops/design.py`):

| Phần | Chuyện gì xảy ra |
|---|---|
| Các trang 24/7 | Vẫn chạy, hiện lịch sử cũ |
| `./job.sh night`, `./job.sh run ...`, lịch mỗi đêm | Dừng **trước khi ghi gì** vào kho hay MLflow, in một câu cho biết khác ở đâu và phải làm gì. Ghi lý do (`note`) hay sửa `accepted_changes.yaml` cũng không cho qua |
| `./job.sh load TỆP` với lịch sử của thiết kế cũ | Từ chối |

Ngày 27/12/2026 thiết kế đổi từ "Adaptive 6" (chỉ Ridge) sang bảy mô hình, nên lịch sử trên AWS phải được thay **một lần**. 

**Chuyển sang thiết kế có một vòng đời (`ops_zenodo_auto2019.yaml`, viết ngày 31/12/2026, chưa thực hiện).** Lần này đổi cả tên tệp cấu hình, mà tên này nằm trong Terraform, nên CD không tự chuyển được:

1. Merge và để CD đưa image mới lên. AWS vẫn chạy cấu hình cũ, lịch sử cũ và mọi đêm như trước.
2. Làm tệp lịch sử mới bằng `make-history.sh` với đúng image đó. Script đọc tên cấu hình từ `infra/ecs/task/main.tf`.
3. Người có quyền Terraform chạy `terraform apply` để đổi `OPS_CONFIG`, rồi nạp lịch sử với `--replace` ngay sau đó. Giữa hai việc này các đêm từ chối chạy, các trang vẫn hiện lịch sử cũ.
4. Quay về: `terraform apply` với tên cấu hình cũ, rồi nạp bản sao lưu mà lệnh `load` đã in ra.

### Các bước

Làm ở `infra/ecs`, trong [phiên đăng nhập](TRIEN-KHAI.md#mở-phiên-đăng-nhập). Các trang hiện lịch sử cũ cho đến hết bước 4.

1. Ghi lại bản đang chạy, để quay về được:

   ```bash
   aws ssm get-parameter --name /bloodcast/app-digest --query Parameter.Value --output text   # digest cũ
   ./job.sh save                                                                             # dòng BACKUP OK s3://... là bản sao lưu cũ
   ```

2. Đưa bản mới lên (merge vào `main`, hoặc chạy tay). Kiểm tra các trang vẫn mở được.
3. Có tệp lịch sử của thiết kế mới, làm từ **đúng cấu hình** của bản mới: `./make-history.sh "<BLOODCAST_IMAGE>" 2019-11-30 ~/bloodcast-history.tar` ([TRIEN-KHAI.md, bước 2](TRIEN-KHAI.md#2-lịch-sử-2019-máy-cá-nhân-chạy-một-lần)). Muốn hiện sẵn cả năm thì dùng ngày cuối 2019-12-31.
4. Nạp. Lệnh tự sao lưu hiện trạng, rồi thay cả kho lẫn MLflow:

   ```bash
   aws s3 cp ~/bloodcast-history.tar "s3://$(terraform output -raw bucket)/history/2019-pool.tar"
   ./job.sh load "s3://$(terraform output -raw bucket)/history/2019-pool.tar" --replace
   ```

   Phải thấy `BACKUP OK s3://...` rồi `LOADED, last night 2019-11-30`.
5. Mở lại các trang. Bảng **Decisions** phải có các dòng "7 models compared". Chạy thử một đêm: `./job.sh night` phải in `NIGHT OK, last forecast 2019-12-01`.

### Quay về thiết kế cũ

Phải quay về **cả hai**, bản ứng dụng trước, lịch sử sau:

1. Actions → deploy-aws → Run workflow, nhập SHA đầy đủ của commit đang chạy trước đó. Các trang của bản cũ có thể thiếu vài ô cho đến khi xong bước 2.
2. `./job.sh load "s3://.../backups/<NGÀY>/<TỆP>.tar" --replace` với bản sao lưu ở bước 1 hoặc bước 4 ở trên.

## Kho do bản cũ hơn ghi, cùng thiết kế

Bản mới đọc được kho đó ngay: bảng **Flow runs** ghi `not recorded` ở những gì bản cũ không lưu, bảng **Decisions** có thể còn trống. Đêm kế tiếp tự thêm cột và dựng bảng quyết định. Muốn có ngay, hoặc khi lịch đang tắt, hoặc để xem đủ một lịch sử của **thiết kế cũ** trước khi thay: `./job.sh upgrade`. Lệnh chỉ thêm cột và dựng bảng quyết định trong kho, không đụng tới MLflow, rồi sao lưu. Nó từ chối khi kho trống hoặc khi một đêm đang chạy.

## Khi lỗi

| Thông báo | Trạng thái | Làm gì |
|---|---|---|
| `did not become healthy` | Đã về bản trước, `nightly` chưa đổi | Đọc nhật ký `service` ở CloudWatch, sửa rồi merge |
| `gave up after ... minutes` | Có thể đang đổi dở | Xem ECS → service → Events, rồi chạy lại cùng SHA |
| `these containers are not running` | Bản mới đã lên, nhưng một trang phụ hỏng | Xem nhật ký của container đó |

## Rủi ro còn lại

- **Ai merge được vào `main` thì đổi được bản đang chạy**, và qua đó đọc được các mật khẩu mà ứng dụng dùng. Chỉ chứa dữ liệu công khai; dữ liệu bệnh viện thì **không** dùng cách này.
- Bản mới có thể ghi vào kho theo cách bản cũ không đọc được. ECS chỉ quay về phiên bản, không quay về dữ liệu: khi đó khôi phục theo [README, mục Sao lưu](README.md#sao-lưu-và-khôi-phục).
