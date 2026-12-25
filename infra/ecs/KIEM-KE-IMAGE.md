# Kiểm kê image và phần mềm cho plan thật

**Đọc ngày 25/12/2026, chỉ xem metadata; chưa tải hay build gì.** ECR `bloodcast` đang có **0 image**, nên `terraform plan` thật còn dừng ở bước đọc image.

| Thuật ngữ | Nghĩa |
|---|---|
| Index | Danh sách gộp bản amd64 và arm64 của một image; digest của nó dùng được cho cả hai |
| Metadata | Thông tin mô tả (digest, kích thước, phiên bản), không phải nội dung image |

## Plan thật cần đúng một image trên ECR

| Biến Terraform | Tag trên ECR | Dùng cho | Nguồn |
|---|---|---|---|
| `app_digest` | `<SHA>` | 7 container: bootstrap, mlflow, prefect-server, scheduler, verifier, api, dashboard | Artifact `release-app-<SHA>` của CI trên `main` |
| `grafana_digest` (để trống) | | Grafana, mặc định tắt | **Không có:** CI hiện không phát hành image Grafana |

- Máy là x86-64: digest phải có bản `linux/amd64`.
- `release` phải trùng `BLOODCAST_SOURCE_REVISION` trong image ứng dụng. Terraform **không** kiểm tra được điều này.
- Container thứ 8, `prometheus`, lấy thẳng từ Docker Hub theo digest, không qua ECR và plan không kiểm tra nó.

## Thành phần khi build

Digest dưới đây đều còn trên Docker Hub và tag vẫn trỏ đúng digest đó. Dung lượng là bản nén amd64.

| Thành phần | Phiên bản | Ghim | Tải | Nguồn chính thức |
|---|---|---|---:|---|
| `python` | `3.12-slim-bookworm`, `sha256:632b142d…` | digest | 45 MB | Docker Hub, image chính thức |
| 186 gói Python | `requirements.lock.txt` (mlflow 3.18.0, prefect 3.9.6, streamlit 1.68.0, lightgbm 4.7.0, statsforecast 2.0.3) | hash; cả 257 hash khớp PyPI, không gói nào bị rút, không gói nào phải biên dịch | 340 MB | pypi.org |
| `libgomp1`, `git` | hiện là `12.2.0-14+deb12u1`, `1:2.39.5-0+deb12u3` | **không ghim** | chưa đo | deb.debian.org (bookworm) |
| `setuptools` để đóng gói mã nguồn | `>=68`; hiện là 84.2.1 | **không ghim** | dưới 2 MB (ước lượng) | pypi.org |
| *Chỉ cho Grafana:* `alpine` | `3.20`, `sha256:d9e853e8…` | digest | 4 MB | Docker Hub, image chính thức |
| *Chỉ cho Grafana:* `grafana/grafana` | `12.4.18` (digest: xem `docker/grafana/Dockerfile`) | digest | chưa đo | Docker Hub, Grafana Labs |
| *Chỉ cho Grafana:* plugin `frser-sqlite-datasource` | 4.1.3, `sha256:bab71b79…` | hash | chưa đo | grafana.com |

Hai mục không ghim có nghĩa: build lại cùng commit vào ngày khác có thể ra digest khác. Vì vậy hãy **chép** image CI đã kiểm tra, đừng build lại.

## Phần mềm trên từng máy

| Ở đâu | Có sẵn | Còn thiếu |
|---|---|---|
| Máy cá nhân | Terraform 1.17.3, provider `hashicorp/aws` 6.75.0, AWS CLI 2.44.0, Docker 29.10.1, buildx 0.39.0, git, gh, jq | **`session-manager-plugin`** (bắt buộc cho `aws ssm start-session` và chuyển tiếp cổng; tải từ trang tài liệu AWS Systems Manager). Docker daemon đang tắt; chưa thử `imagetools` khi daemon tắt. Quyền đọc package GHCR: `gh` hiện không có `read:packages` |
| Máy EC2, lần khởi động đầu | AMI ECS `2023.0.20261221`: ECS agent 1.108.4, Docker 25.0.18 | `amazon-ssm-agent`, `awscli-2`, `git-core` từ kho Amazon Linux 2023 (không ghim). `prom/prometheus` v2.55.1, `sha256:2659f4c2…`, 114 MB, Docker Hub. Dữ liệu Zenodo, kiểm tra SHA-256 |
| CI trên GitHub | Tự tải mọi thứ ở bảng trên, trừ phần Grafana; và Terraform 1.17.3 (37 MB, `releases.hashicorp.com`, ghim SHA-256) để chạy test hạ tầng | Không cần cài gì ở máy cá nhân để build |

Không cần build ở máy cá nhân. Máy này là arm64 nên bản amd64 phải chạy giả lập, chậm và không qua các bước kiểm tra của CI.
