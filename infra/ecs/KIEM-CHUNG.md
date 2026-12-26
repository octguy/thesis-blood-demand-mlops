# Kiểm chứng bản chạy thật trên ECS

**Trạng thái: chưa có bằng chứng runtime nào.** Tài liệu này định trước tiêu chí, cách đo và bằng chứng phải nộp. Ngưỡng nằm trong `LIMITS` của [verify.py](verify.py), chọn trước khi đo; chỉ sửa khi có lý do ghi lại, không sửa để cho đạt.

| Thuật ngữ | Nghĩa |
|---|---|
| Test offline | Chạy trên máy cá nhân hoặc CI với dữ liệu và lệnh giả. Chỉ chứng minh cấu hình và script đúng logic |
| Bằng chứng runtime | Số đo lấy từ chính hệ thống đang chạy trên máy EC2 |
| p95 | 95% số lượt gọi nhanh hơn mức này |

## Điều gì đã được chứng minh, điều gì chưa

| Điều cần biết | Test offline | Runtime trên AWS |
|---|---|---|
| Task giống Compose, không có hai `scheduler` cùng ghi (theo cấu hình) | đã có | chưa |
| Gói phát hành, sao lưu, khôi phục từ chối đầu vào sai | đã có, với lệnh giả | chưa |
| Bộ chấm `judge` phân loại đúng đạt, trượt, thiếu | đã có, với số liệu bịa | không áp dụng |
| Đủ RAM, kịp lịch, API đủ nhanh | **không thể** | **chưa** |
| Kéo được image, dịch vụ khỏe | **không thể** | **chưa** |
| Container chết thì tự chạy lại và nơi khác gọi được nó | **không thể** | **chưa** |
| Cảnh báo thật sự bật, nhật ký thật sự đến CloudWatch | **không thể** | **chưa** |
| Khôi phục rồi chạy tiếp được | **không thể** | **chưa** |

`judge` chỉ in `PASS` khi số đo mang mã máy EC2; số liệu giả hoặc đo ở máy cá nhân in `GIẢ LẬP` và trả mã 3.

### Chạy thử container ở máy cá nhân (26/12/2026)

Dựng 7 container ứng dụng đúng lệnh, biến, mức trần RAM và ổ gắn mà `task/main.tf` sinh ra, với dữ liệu bịa, 10 giây mỗi đêm, hết cả năm 2018. **Không phải bằng chứng runtime trên AWS:** máy arm64, image cũ (`e011294`) kèm mã nguồn mới, Prometheus giả, không có ECS agent.

| Đã thấy | Kết quả |
|---|---|
| RAM cao nhất | `mlflow` 1,0 GiB (51% mức trần), `scheduler` 846 MiB, `verifier` 256 MiB, `prefect-server` 224 MiB, `api` và `dashboard` dưới 60 MiB. Chưa đo `bootstrap` |
| MLflow để mặc định | Chạm trần 2 GiB ngay khi khởi động vì 8 tiến trình nền; đã tắt trong `task/main.tf` |
| Gọi nhau qua `172.17.0.1` | Được, kể cả sau khi IP container đổi. Các cổng của ứng dụng phải đi qua một bộ chuyển tiếp thay thế, do giới hạn của Docker Desktop |
| Giết `dashboard`, `mlflow`, `prefect-server`, `scheduler` | Chạy lại sau 2–8 giây; một vòng lặp đóng vai ECS agent |
| `backup-live`, `restore`, `restore-check` | Khôi phục đúng số dòng của bản sao lưu, rồi chạy tiếp được. Bản sao lưu cuối năm nặng 56 MB |
| `flows submit verify` | **Chưa thử được:** image cũ không có công cụ này |

## Tiêu chí

| # | Tiêu chí | Đạt khi | Bằng chứng |
|---|---|---|---|
| 1 | Image | Đúng digest đã duyệt, không có container ngoài danh sách; kéo trong 15 phút | `task.json` |
| 2 | Sức khỏe | 7 dịch vụ chạy và khỏe, `bootstrap` thoát mã 0, Prometheus đọc được API, các container gọi được nhau bằng tên | `snapshot-start.json` |
| 3 | RAM container | Đo ít nhất 60 phút, có cả `bootstrap`; không container nào vượt 80% mức trần | `samples-*.jsonl` |
| 4 | Hết RAM | Không container nào bị dừng vì hết RAM | `samples-*.jsonl` |
| 5 | Máy | Luôn trống ít nhất 512 MiB RAM; swap dưới 1 GiB; ổ đĩa dưới 80% | `samples-*.jsonl` |
| 6 | API | 5 người xem giả gọi mỗi giây: p95 dưới 1 giây, lỗi dưới 1% | `samples-*.jsonl` |
| 7 | Kịp lịch | Ít nhất 90% số đêm theo lịch, ở tốc độ 60 giây mỗi đêm | `samples-*.jsonl` |
| 8 | Tự phục hồi | Giết lần lượt 7 container: mỗi cái chạy lại trong 3 phút, task không bị thay, nơi dùng nó gọi lại được | `restart-*.json` |
| 9 | Tắt, bật máy | Máy khởi động lại, lịch sử và bản phát hành còn nguyên | `snapshot-before-stop`, `snapshot-after-stop` |
| 10 | Nhật ký | Cả 8 container có dòng nhật ký trên CloudWatch | `logs.json` |
| 11 | Cảnh báo | Ngừng lịch quá 15 phút thì `NightlyRunMissing` bật; chạy lại thì tắt | `snapshot-alert`, `snapshot-alert-cleared` |
| 12 | Khôi phục | Kho đã chạy khác đi, khôi phục về đúng lúc sao lưu, rồi chạy tiếp được | `snapshot-backup`, `-drift`, `-restored`, `-resumed` |

Kiểm tra tay, ghi lại người làm và giờ:

- Ba người mở dashboard cùng lúc qua SSM bằng tài khoản người xem. API nhanh không có nghĩa là Streamlit nhanh.
- **Người xem.** Dùng một tài khoản chỉ gắn policy `bloodcast-demo-viewer`. Phải mở được cổng 8501. Phải bị từ chối: `start-session` không kèm document; document `AWS-StartSSHSession`, `AWS-StartPortForwardingSession`, `AWS-StartPortForwardingSessionToRemoteHost`; document riêng với cổng 3300, 4200, 5000, 8000, 9090, 22; bỏ trống `portNumber`; `ssm send-command`.
- **Email cảnh báo.** Đã bấm xác nhận SNS. `docker stop` container `dashboard`: có email trong 10 phút. `systemctl stop ecs` khi service đang chạy: có email "service-silent" trong 20 phút. Chạy lại: có email báo ổn định.
- **Mạng.** `aws ec2 describe-security-groups --filters Name=group-name,Values=bloodcast-demo-host --query 'SecurityGroups[0].IpPermissions'` trả về `[]`. Từ mạng ngoài, `nc -vz -w 5 <IP công khai> <cổng>` với 22, 3300, 4200, 5000, 8000, 8501, 9090 đều không kết nối được, trong khi SSM vẫn mở được dashboard. Vòng `curl` ở README bước 3 không có dòng `000`.
- **Quyền của máy.** Máy hiện trong cluster, có số đo `MemoryUtilization`, có nhật ký trên CloudWatch, SSM mở được. Trên máy, `aws ssm get-parameter` và `aws s3 rm` phải bị từ chối.
- **Sao lưu tự động.** `backup-live` chạy xong khi web vẫn mở, lịch chạy tiếp; `restore-check` với tệp đó đạt.
- **Mất điện giữa lúc sao lưu.** Chạy `backup-live`, khi có tệp `*.tar.part` thì `aws ec2 stop-instances --force`. Bật lại: lịch vẫn dừng, có email "bị ngắt", không có tệp mới trên S3, `backup-live` không bật lịch, `schedule --resume` chạy tiếp được. Làm lại một lần nữa khi đã `schedule --pause` từ trước: lịch phải vẫn dừng và **không** có email "bị ngắt".
- `sudo bloodcast-host flows submit verify` trả mã 0 khi năm đã chạy hết.

## Thiếu sót đã biết

- **Với `scheduler` và `verifier`, tiêu chí 8 chỉ đo việc container chạy lại**, vì chúng không có địa chỉ để gọi. Việc `scheduler` chạy đêm tiếp theo được chứng minh ở bước C và E; `verifier` được chứng minh khi `submit verify` chạy xong.
- **Cảnh báo chưa được thử thật.** Email và CloudWatch alarm đã có trong cấu hình, mới test với lệnh giả. Tiêu chí 11 chỉ chứng minh luật Prometheus bật; việc email tới nơi nằm ở phần kiểm tra tay.
- **Máy chết lâu hơn thời gian sao lưu gần nhất thì mất phần dữ liệu ở giữa** (tối đa 24 giờ) nếu ổ dữ liệu cũng hỏng. Ổ còn thì không mất.
- **Mức trần RAM cộng lại vượt RAM thật.** Không tính `bootstrap`, tổng trần vừa với RAM cộng 4 GB swap; máy sẽ chậm chứ chưa chắc đứng. Tiêu chí 3–5 mới trả lời được.
- **Mất điện giữa lúc sao lưu mới thử với bản mô phỏng.** Test giết tiến trình bằng `kill -9` thật và dùng khóa thật của hệ điều hành, nhưng Docker, Prefect và việc khởi động lại là giả. Giết tiến trình không làm mất dữ liệu chưa ghi xuống đĩa như mất điện thật.
- **Địa chỉ giữa các container chưa được thử thật.** Bản nháp trỏ tên dịch vụ về `172.17.0.1` thay cho `links`. Test offline chỉ chứng minh mọi nơi gọi đều đi qua địa chỉ và cổng này; việc Docker trên AMI của ECS có chuyển tiếp đúng hay không thì phải xem runtime. Tiêu chí 2 cho biết ngay khi vừa khởi động, tiêu chí 8 cho biết sau khi container chết. `restart-*.json` ghi IP trước và sau; nếu không container nào đổi IP thì tình huống khó nhất chưa xảy ra, và báo cáo phải nói rõ điều đó. Nếu trượt: bỏ `restartPolicy` để ECS thay cả task, đổi lại mỗi lần lỗi gián đoạn lâu hơn.

## Trình tự (diễn tập 2018)

Nếu bật Grafana: thêm `grafana` vào vòng lặp ở bước B và `--grafana-digest` ở bước F. Hạ tầng đã `apply` với `service_enabled = false` và đã `bloodcast-host install` ([README](README.md), bước 1–3). Diễn tập dùng `seconds_per_night = 60` như bản demo. Trên máy EC2, bằng root:

```bash
V="python3 /srv/bloodcast/releases/<SHA>/app/infra/ecs/verify.py"; E=/srv/bloodcast/evidence
$V sample $E --minutes 90 &             # chạy TRƯỚC khi bật service để đo cả bootstrap
```

**A. Khởi động (tiêu chí 1–7).** `apply` với `service_enabled = true`. Khi `docker ps` cho thấy mọi thứ đã chạy: `$V snapshot $E start`. Không làm bước B trước khi `sample` xong, nếu không số đo tải bị lẫn với sự cố cố ý.

**B. Giết container (8).** Mỗi container đã chạy ít nhất một phút:

```bash
for c in dashboard prometheus verifier api mlflow prefect-server scheduler; do $V restart $E $c; sleep 90; done
```

**C. Cảnh báo (11).**

```bash
bloodcast-host flows quiesce --timeout 900 && sleep 1020 && $V snapshot $E alert
bloodcast-host flows schedule --resume && sleep 180 && $V snapshot $E alert-cleared
```

**D. Tắt, bật máy (9).** `quiesce`, `$V snapshot $E before-stop`, `aws ec2 stop-instances`, `start-instances`, đợi dịch vụ khỏe, `$V snapshot $E after-stop`, `schedule --resume`.

**E. Sao lưu, khôi phục (12).** Dừng và bật service theo mục 6 của README.

1. `quiesce`, `$V snapshot $E backup`, dừng service, `bloodcast-host backup rehearsal_zenodo_2018 <image>`.
2. Bật service, `schedule --resume`, chờ ít nhất 3 đêm, `quiesce`, `$V snapshot $E drift`, dừng service.
3. Tải **bản trên S3** về máy (không dùng bản còn trên ổ), rồi `bloodcast-host restore rehearsal_zenodo_2018 <image> <tệp>`.
4. Bật service, `$V snapshot $E restored`, `schedule --resume`, chờ 3 đêm, `$V snapshot $E resumed`.

**F. Chấm.** Trên máy cá nhân, trong một thư mục **ngoài repo** (có mã tài khoản AWS):

```bash
aws ecs describe-tasks --cluster bloodcast-demo --tasks $(aws ecs list-tasks --cluster bloodcast-demo --query 'taskArns[0]' --output text) > task.json
aws logs describe-log-streams --log-group-name /ecs/bloodcast-demo > logs.json
```

Lấy `task.json` ngay sau bước A, vì bước D và E thay task. Chép `$E` lên `s3://<BUCKET>/backups/evidence/` (tự xóa sau 90 ngày) rồi tải về cùng thư mục:

```bash
python3 infra/ecs/verify.py judge <THƯ_MỤC> --app-digest sha256:...
```

| Mã thoát | Nghĩa |
|---|---|
| 0 | Đạt cả 12, đo trên EC2 |
| 1 | Có tiêu chí trượt: sửa rồi làm lại **cả** phần bị ảnh hưởng |
| 2 | Thiếu bằng chứng: không được coi là đạt |
| 3 | Không phải số đo từ EC2 |

**Chỉ chuyển sang `prod2019` khi mã thoát là 0** và đã xong phần kiểm tra tay.

## Chi phí của đợt kiểm chứng

| Khoản | Cách tính | USD |
|---|---|---:|
| Máy và IP | khoảng 14 giờ × 0,1247 (chuẩn bị 2, diễn tập 6, bản demo 6) | 1,8 |
| Ổ đĩa 50 GB | một tuần | 1,1 |
| ECR, S3, nhật ký, snapshot | ước lượng | dưới 1 |
| **Tổng một tuần, có tắt máy** | | **khoảng 3–4** |
| Nếu quên tắt máy cả tuần | 168 giờ | khoảng 23 |

Chưa thuế. Mỗi lần phải làm lại diễn tập thêm khoảng 0,8 USD. Phần Free Tier xem [README](README.md#chi-phí).

## Quyền của người thao tác

| Lúc | Quyền AWS |
|---|---|
| Xem `plan` | Chỉ đọc: `ecr:Describe*`, `ecr:ListTagsForResource`, `ec2:Describe*`, `ssm:GetParameter` cho AMI công khai, `sts:GetCallerIdentity` |
| Chép image | `ecr:GetAuthorizationToken` và quyền đẩy, chỉ trên repository `bloodcast` |
| `apply`, `destroy` | Tạo, đọc, sửa, xóa các tài nguyên trong README: EC2/VPC, ECS, S3, CloudWatch Logs và alarm, SNS, SSM document, Budgets, IAM role và policy tên `bloodcast-demo-*`; `iam:PassRole` cho hai role đó; `iam:CreateServiceLinkedRole` cho ECS |
| Kiểm chứng | `ssm:StartSession` tới máy, `ecs:UpdateService`, `ecs:DescribeServices`, `ecs:ListTasks`, `ecs:DescribeTasks`, `ec2:StopInstances`, `ec2:StartInstances`, `logs:DescribeLogStreams`, đọc bucket |
| Người xem | Chỉ policy `bloodcast-demo-viewer`, do bạn tự gắn |

Từng action: [IAM.md](IAM.md). Đợt kiểm chứng không cần thêm quyền nào cho máy EC2 hay container so với README.
