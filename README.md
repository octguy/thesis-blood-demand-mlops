# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**

## Chạy demo

Cần Docker (kèm Compose v2), Python 3 và kết nối mạng trong lần chạy đầu. Demo chỉ dùng dữ liệu công khai Zenodo đến hết năm 2018.

```bash
./demo up
```

Lệnh này tải dữ liệu, kiểm tra mã SHA-256, build, dựng lịch sử vận hành đến 30/09/2018 với các lượt train ghi vào MLflow, khởi động dịch vụ, tự kiểm tra rồi in địa chỉ các giao diện. Từ lần sau, lệnh giữ nguyên dữ liệu đã có. Demo dùng tên, image và volume riêng, và tự đổi cổng nếu cổng mặc định đang bận.

Sau đó Prod **tự chạy** qua lịch Prefect như khi triển khai thật: nạp số thực, chấm điểm, cảnh báo, train lại khi cần rồi phát hành dự báo mới. Phần dành riêng cho demo chỉ là một lớp phủ (`docker-compose.demo.yml`), gồm đồng hồ chạy nhanh, môi trường Dev và nút **Demo · Phát lại 2018** trên dashboard. Bỏ lớp phủ thì còn lại đúng giao diện sản phẩm.

| Lệnh | Tác dụng |
|---|---|
| `./demo check` | Kiểm tra lại dịch vụ, số liệu và in địa chỉ |
| `./demo key` | In khóa điều khiển dành cho người trình bày |
| `./demo down` | Dừng, giữ dữ liệu |
| `./demo reset` | Xóa dữ liệu demo để làm lại từ đầu (có hỏi lại) |

Mọi cổng chỉ mở trên `127.0.0.1`. Để xem từ máy khác, chuyển tiếp cổng dashboard và MLflow qua SSH, ví dụ `ssh -L 8501:127.0.0.1:8501 -L 5000:127.0.0.1:5000 <máy chủ>`.

## Đọc tiếp

| Bạn muốn | Xem |
|---|---|
| Trình bày demo, vận hành hằng ngày, quay về model trước, xử lý cảnh báo | [Hướng dẫn vận hành](docs/van-hanh.md) |
| Chạy lại thí nghiệm, chọn biến, so sánh chính sách | [Chạy lại nghiên cứu mô hình](docs/nghien-cuu.md) |
| Kiểm tra bằng chứng và khả năng tái lập trong MLflow | [Danh mục nghiên cứu MLflow](docs/mlflow-study-inventory.md) |
| Quyết định và kết quả đến 20/12/2026 | [Báo cáo tiến độ](docs/meetings/2026-12-20-bao-cao-tien-do.md) |

## Phạm vi dự báo

Khóa luận tập trung vào hai chuỗi dự báo cho ngày kế tiếp. Tổng nhu cầu tiểu cầu trên Zenodo là chuỗi tham chiếu công khai. Nhu cầu khối hồng cầu là chuỗi duy nhất được dự báo tại bệnh viện.

[Phân tích khám phá](notebooks/eda.ipynb) vẫn mô tả tiểu cầu, huyết tương và tủa lạnh tại bệnh viện. [Sàng lọc biến dự báo](notebooks/predictor_screening.ipynb) đánh giá từng biến độc lập trước trên hai chuỗi mục tiêu bằng các cửa sổ huấn luyện mở rộng dần theo thời gian, sau đó kiểm thử các tổ hợp gồm biến nổi bật cùng biến yếu/chưa ổn định có triển vọng và so sánh các phương án cờ ngày lễ. [Lựa chọn biến dự báo](notebooks/predictor_selection.ipynb) thực hiện kiểm tra loại ngược để chốt danh sách biến chính, kiểm tra độ nhạy ngưỡng ngày lễ, đánh giá có điều kiện mở rộng trên toàn bộ biến để lập danh sách làm giàu và đối chiếu với các đường cơ sở.

## Cấu trúc thư mục

```
thesis-blood-demand-mlops/
├── README.md                 # Tổng quan dự án và hướng dẫn chạy
├── demo                      # Chạy bản demo bằng một lệnh
├── src/bloodcast/            # Mã nguồn chính: ingest, validate, features, models, ops, API, dashboard
├── configs/                  # Cấu hình YAML công khai & mẫu (hospital*.yaml bị gitignore)
├── tests/                    # Bộ unit & integration test (chỉ dùng dữ liệu giả)
├── docker/                   # Dockerfile, cấu hình Prometheus & Grafana
├── docker-compose.yml        # Stack 8 dịch vụ chạy 1 lệnh (MLflow, Prefect, API, Dashboard, Monitoring)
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

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
git config core.hooksPath .githooks              # bật hook chặn commit dữ liệu / secret
.venv/bin/python -m pytest -q                    # chạy toàn bộ bộ test
```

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
