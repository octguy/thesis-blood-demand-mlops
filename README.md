# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**

[Cài đặt để phát triển và lấy dữ liệu không cần Docker](#cài-đặt-để-phát-triển) · [Báo cáo ngày 26/12/2026](docs/meetings/2026-12-26-bao-cao-tien-do.md)

[Bản AWS trên ECS](infra/ecs/README.md) dùng dữ liệu Zenodo. Khi bật CloudFront, ai cũng xem được **Dự báo**. **Vận hành** và **Mô hình** cần đăng nhập và chỉ cho xem. AWS không có trang nhập số liệu.

## Chạy demo

Trên máy cá nhân cần Docker (kèm Compose v2), Python 3 và kết nối mạng trong lần chạy đầu. Chỉ dùng dữ liệu công khai Zenodo.

```bash
./demo up        # lần đầu mất vài phút: tải dữ liệu, kiểm tra SHA-256, build, khởi tạo, kiểm tra
./demo           # không đối số: in danh sách lệnh
```

`./demo up` in địa chỉ các giao diện, **dashboard đầu tiên**. Demo dùng tên project, image, volume và cổng riêng (tự đổi cổng nếu cổng mặc định đang bận), nên không đụng tới bản triển khai khác trên máy.

### Bạn sẽ thấy gì

- **Development là năm 2018.** Môi trường Dev (đã phát lại đến 25/04/2018) để thử, đề xuất model và quay về mà không đụng Production.
- **Production là cả năm 2019, bắt đầu từ kho trống.** Bootstrap đo mức tham chiếu trên 2018 rồi mỗi đêm của 2019 là **một lượt `nightly` của Prefect**: nạp số thực, chấm điểm, cảnh báo, train lại khi cần, phát hành dự báo mới. Mặc định 20 giây thực là một đêm, nên cả năm cần khoảng 2 giờ nếu chạy kịp lịch. Không có lịch sử dựng sẵn.
- Cấu hình Production là một tệp đọc được: [`configs/public/ops_zenodo_prod2019.yaml`](configs/public/ops_zenodo_prod2019.yaml).

### Về năm 2019, nói thẳng

Mọi thông số được chọn trên 2018. Năm 2019 **không phải tập kiểm tra chưa từng thấy**: ngày 06/12/2026 đã chạy một backtest và một lượt replay 2019 với chính sách cũ hơn (commit `bebdd04`, `bb19072`, `7d37a41`). Lần chạy này là một lượt chạy Production theo giao thức đã đóng băng trước khi chạy, không chỉnh gì theo kết quả 2019.

### Muốn làm gì → làm ở đâu

| Muốn làm gì | Làm ở đâu |
|---|---|
| Khởi động, dừng, xóa làm lại | `./demo up`, `./demo down`, `./demo reset` (reset hỏi xác nhận, `--yes` cho script) |
| Biết ngay hệ thống có đúng giờ không: đêm gần nhất, đêm tới, model, shadow, cảnh báo | Trang **Vận hành** (`/operations` của API), hoặc `./demo status` |
| Xem dự báo, số thực và tổng đã dùng | Dự báo (web) → Xem ngày khác hoặc Xem theo tháng |
| Nhập số túi đã dùng hôm nay | Mở liên kết trang riêng trên trang dự báo và đăng nhập. Nếu chưa bật, người vận hành dùng [`./demo entry on TÊN`](docs/van-hanh.md#nhập-số-liệu-bằng-tay). |
| Lấy địa chỉ các giao diện | `./demo open` |
| Xem từng lượt chạy, lỗi, nhật ký | Prefect (`./demo open`), hoặc `./demo logs scheduler` |
| Xem lần train, quyết định gate, phiên bản model của Production | MLflow Production (`ops-public-zenodo-prod`, Model Registry) |
| Làm việc ML (thí nghiệm, nghiên cứu, Dev 2018) | MLflow bàn làm việc, cổng riêng; không đăng nhập, chỉ `127.0.0.1` |
| Biết Production chạy bản phát hành nào | `./demo status` |
| Xem sai số, độ phủ, thời gian chạy từng đêm, lỗi theo thời gian | Trang **Vận hành** (`/operations` của API) |
| Lấy toàn bộ dữ liệu thô của Production | `./demo export` |
| Tính lại độc lập toàn bộ lịch sử từ dữ liệu gốc | Prefect: việc `verify`, hoặc `./demo verify` |
| Chạy lại các nghiên cứu Dev 2018 | `./demo study` |
| Điều khiển Dev khi trình bày | `./demo key`, rồi nhập khóa ở dashboard |
| Sao lưu, khôi phục | `./demo backup`, `./demo restore TỆP` (hỏi xác nhận) |
| Đổi tốc độ đêm | `./demo speed GIÂY` (không build lại) |
| Diễn tập năm 2018 mà không đụng Production | `./demo staging up` ([hướng dẫn](docs/van-hanh.md#chạy-thử-không-đụng-2019)) |
| Sự cố: tạm dừng, quay về model trước, đề xuất model | Mục Bảo trì trong [docs/van-hanh.md](docs/van-hanh.md#bảo-trì-chỉ-kỹ-sư-khi-có-sự-cố) |

Production chỉ tiến lên theo lịch của Prefect; người giám sát chỉ quan sát. Thao tác bảo trì (chỉ kỹ sư) đi qua Prefect, nên xếp hàng sau đêm đang chạy. Mọi cổng chỉ mở trên `127.0.0.1`; để xem từ máy khác, chuyển tiếp cổng qua SSH, ví dụ `ssh -L 8501:127.0.0.1:8501 -L 4200:127.0.0.1:4200 <máy chủ>`.

## Đọc tiếp

| Bạn muốn | Xem |
|---|---|
| Trình bày demo, vận hành hằng ngày, quay về model trước, xử lý cảnh báo | [Hướng dẫn vận hành](docs/van-hanh.md) |
| Chạy lại thí nghiệm, chọn biến, so sánh chính sách | [Chạy lại nghiên cứu mô hình](docs/nghien-cuu.md) |
| Kiểm tra bằng chứng và khả năng tái lập trong MLflow | [Danh mục nghiên cứu MLflow](docs/mlflow-study-inventory.md) |
| CI/CD, image releases, path to AWS | [CI/CD guide](docs/ci-cd.md) |
| Quyết định và kết quả đến 26/12/2026 | [Báo cáo tiến độ](docs/meetings/2026-12-26-bao-cao-tien-do.md) |

## Phạm vi dự báo

Khóa luận tập trung vào hai chuỗi dự báo cho ngày kế tiếp. Tổng nhu cầu tiểu cầu trên Zenodo là chuỗi tham chiếu công khai. Nhu cầu khối hồng cầu là chuỗi duy nhất được dự báo tại bệnh viện.

[Phân tích khám phá](notebooks/eda.ipynb) vẫn mô tả tiểu cầu, huyết tương và tủa lạnh tại bệnh viện. [Sàng lọc biến dự báo](notebooks/predictor_screening.ipynb) đánh giá từng biến độc lập trước trên hai chuỗi mục tiêu bằng các cửa sổ huấn luyện mở rộng dần theo thời gian, sau đó kiểm thử các tổ hợp gồm biến nổi bật cùng biến yếu/chưa ổn định có triển vọng và so sánh các phương án cờ ngày lễ. [Lựa chọn biến dự báo](notebooks/predictor_selection.ipynb) thực hiện kiểm tra loại ngược để chốt danh sách biến chính, kiểm tra độ nhạy ngưỡng ngày lễ, đánh giá có điều kiện mở rộng trên toàn bộ biến để lập danh sách làm giàu và đối chiếu với các đường cơ sở.

## Cấu trúc thư mục

```
thesis-blood-demand-mlops/
├── README.md                 # Tổng quan dự án và hướng dẫn chạy
├── demo                      # Chạy và vận hành bản demo (./demo không đối số: danh sách lệnh)
├── src/bloodcast/            # Mã nguồn chính: ingest, validate, features, models, ops, API, dashboard
├── configs/                  # Cấu hình YAML công khai & mẫu (hospital*.yaml bị gitignore)
├── tests/                    # Bộ unit & integration test (chỉ dùng dữ liệu giả)
├── docker/                   # Dockerfile, cấu hình Prometheus & Grafana
├── docker-compose.yml        # Hệ thống đầy đủ (MLflow, Prefect, scheduler, API, Dashboard, Prometheus, Grafana)
├── tools/check_privacy.py    # Chặn commit dữ liệu bệnh viện, model, secret
├── .dvc/                     # Cấu hình DVC trỏ tới private Cloudflare R2 (key lưu cục bộ trong config.local)
├── data/                     # Dữ liệu cục bộ (git bỏ qua, chỉ giữ con trỏ *.dvc)
│   ├── hospital_demand.dvc   # Con trỏ DVC cho bộ dữ liệu phát máu 22 tháng (ẩn danh, đối chiếu tổng 100%)
│   ├── external/             # Bài báo gốc (papers/) và bộ dữ liệu công khai (Zenodo, Malaysia, Ghana)
│   └── raw/ & demand/        # Dữ liệu bệnh viện gốc (chỉ lưu cục bộ, không đẩy lên cloud/Git)
├── docs/references/          # Sách & tài liệu tham khảo gốc (PDF bản quyền, lưu cục bộ)
└── report/                   # Báo cáo khóa luận cuối cùng
```

## Cài đặt để phát triển

Dùng Python 3.12. Trên Debian/Ubuntu, LightGBM cần thư viện hệ thống `libgomp1` (`sudo apt install libgomp1`). Chạy từ thư mục gốc của dự án.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e ".[ops]"
git config core.hooksPath .githooks              # bật hook chặn commit dữ liệu / secret
.venv/bin/python -m pytest -q tests/test_reliability.py  # một tệp
.venv/bin/python -m pytest -q                            # toàn bộ
```

### Dữ liệu tiểu cầu công khai, không cần Docker

Các lệnh sau lấy đúng tệp của [Zenodo 14651033](https://zenodo.org/records/14651033) mà `./demo` dùng, kiểm tra SHA-256 của cả ZIP và CSV, rồi đặt CSV vào đường dẫn trong `configs/public/zenodo_daily.yaml`. Dùng Bash trên Linux, cần `curl`, `unzip` và `sha256sum`.

```bash
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  csv='data+code/All16-19_feature+demand.csv'
  dest="data/external/zenodo_procurement/extracted/$csv"
  curl -fL 'https://zenodo.org/records/14651033/files/data%2Bcode.zip?download=1' -o "$tmp/data.zip"
  echo "020019181ef072f9e0b2547f6c2fefa1bc4ebfa9c3489a7c3ae92916e87b9d97  $tmp/data.zip" | sha256sum -c -
  unzip -p "$tmp/data.zip" "$csv" > "$tmp/data.csv"
  echo "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4  $tmp/data.csv" | sha256sum -c -
  mkdir -p "$(dirname "$dest")"
  cp -n "$tmp/data.csv" "$dest"
  cmp "$tmp/data.csv" "$dest"
)
```

Nếu tệp đã có và khác nội dung, `cmp` báo lỗi và tệp cũ được giữ nguyên. Riêng `tools/run_thesis_study.py` đọc cùng CSV tại `data/external/All16-19_feature+demand.csv`. Để chạy nghiên cứu này, dùng `cp -n 'data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv' data/external/`.

### Dữ liệu bệnh viện

Chỉ người có quyền mới cần bước này. Để kéo bộ dữ liệu đã làm sạch (`data/hospital_demand/`, ẩn danh) từ private R2 bucket:

```bash
.venv/bin/pip install "dvc[s3]"
.venv/bin/dvc remote modify --local r2 endpointurl "<R2_ENDPOINT>"
.venv/bin/dvc remote modify --local r2 access_key_id "<AWS_ACCESS_KEY_ID>"
.venv/bin/dvc remote modify --local r2 secret_access_key "<AWS_SECRET_ACCESS_KEY>"
.venv/bin/dvc pull
```

## Bảo mật dữ liệu y tế

- Dữ liệu bệnh viện và kết quả sinh từ dữ liệu thật (`data/private_reports/`, `configs/hospital*.yaml`) **không bao giờ** được commit lên Git (được chặn bởi `.gitignore`, `.githooks`, `tools/check_privacy.py` và CI `gitleaks`).
