# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**

## Phạm vi dự báo

Khóa luận tập trung vào hai chuỗi dự báo cho ngày kế tiếp. Tổng nhu cầu tiểu cầu trên Zenodo là chuỗi tham chiếu công khai. Nhu cầu khối hồng cầu là chuỗi duy nhất được dự báo tại bệnh viện.

[Phân tích khám phá](notebooks/eda.ipynb) vẫn mô tả tiểu cầu, huyết tương và tủa lạnh tại bệnh viện. [Sàng lọc biến dự báo](notebooks/predictor_screening.ipynb) đánh giá từng biến độc lập trước trên hai chuỗi mục tiêu bằng các cửa sổ huấn luyện mở rộng dần theo thời gian, sau đó kiểm thử các tổ hợp gồm biến nổi bật cùng biến yếu/chưa ổn định có triển vọng và so sánh các phương án cờ ngày lễ. [Lựa chọn biến dự báo](notebooks/predictor_selection.ipynb) thực hiện kiểm tra loại ngược để chốt danh sách biến chính, kiểm tra độ nhạy ngưỡng ngày lễ, đánh giá có điều kiện mở rộng trên toàn bộ biến để lập danh sách làm giàu và đối chiếu với các đường cơ sở.

## Cấu trúc thư mục

```
thesis-blood-demand-mlops/
├── README.md                 # Tổng quan dự án và hướng dẫn chạy
├── src/bloodcast/            # Mã nguồn chính: ingest, validate, features, models, ops, API, dashboard
├── configs/                  # Cấu hình YAML công khai & mẫu (hospital*.yaml bị gitignore)
├── tests/                    # Bộ unit & integration test (108+ tests, chỉ dùng dữ liệu giả)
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

## Cài đặt & kéo dữ liệu riêng tư (DVC + Cloudflare R2)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
git config core.hooksPath .githooks              # bật hook chặn commit dữ liệu / secret
.venv/bin/python -m pytest -q                    # chạy toàn bộ bộ test
```

Để kéo bộ dữ liệu đã làm sạch (`data/hospital_demand/`, ẩn danh) từ private R2 bucket:

```bash
.venv/bin/pip install "dvc[s3]"
.venv/bin/dvc remote modify --local r2 endpointurl "<R2_ENDPOINT>"
.venv/bin/dvc remote modify --local r2 access_key_id "<AWS_ACCESS_KEY_ID>"
.venv/bin/dvc remote modify --local r2 secret_access_key "<AWS_SECRET_ACCESS_KEY>"
.venv/bin/dvc pull
```

## Chạy pipeline & hệ thống Docker

```bash
.venv/bin/python -m bloodcast.pipeline --config configs/public/zenodo_daily.yaml
.venv/bin/python -m bloodcast.ops.simulate --config configs/public/ops_zenodo_daily.yaml
```

Chạy trọn bộ 8 dịch vụ bằng Docker Compose:

```bash
cp .env.example .env            # đặt GRAFANA_ADMIN_PASSWORD (và tùy chọn R2 cho MLflow artifacts)
docker compose up -d --build
```

Mọi cổng chỉ bind trên `127.0.0.1` (dùng SSH tunnel khi xem từ xa):

| Giao diện | Địa chỉ |
|---|---|
| Dashboard ngân hàng máu (Streamlit) | http://127.0.0.1:8501 |
| API (FastAPI / OpenAPI) | http://127.0.0.1:8000/docs |
| MLflow (Tracking & Model Registry) | http://127.0.0.1:5000 |
| Prefect (Lập lịch hằng đêm) | http://127.0.0.1:4200 |
| Grafana (Giám sát vận hành) | http://127.0.0.1:3300 |
| Prometheus (Metrics & Alerting) | http://127.0.0.1:9090 |

## Bảo mật dữ liệu y tế

- Dữ liệu bệnh viện và kết quả sinh từ dữ liệu thật (`data/private_reports/`, `configs/hospital*.yaml`) **không bao giờ** được commit lên Git (được chặn bởi `.gitignore`, `.githooks`, `tools/check_privacy.py` và CI `gitleaks`).
