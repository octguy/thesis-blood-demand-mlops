# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài (tạm): **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**
> Hạn nộp: ~cuối tháng 12/2026 · Họp với thầy: tối thứ 4 và tối thứ 7 hằng tuần

## Cấu trúc thư mục

```
thesis/
├── README.md                 # File này — tổng quan dự án
├── docs/
│   ├── references/           # Tài liệu thầy đưa (PDF bản quyền — chỉ lưu cục bộ, git bỏ qua)
│   ├── notes/                # Ghi chú / tóm tắt nhóm tự viết
│   └── meetings/             # Biên bản + nội dung báo cáo từng buổi họp (YYYY-MM-DD-*.md)
├── data/                     # KHÔNG commit lên git (xem .gitignore)
│   ├── raw/                  # Dữ liệu gốc từ bệnh viện — chỉ đọc, không bao giờ sửa
│   ├── interim/              # Dữ liệu đã làm sạch một phần
│   ├── processed/            # Dữ liệu cuối cùng để train (đã có feature)
│   └── external/             # Dữ liệu ngoài: lịch lễ Tết, thời tiết, dịch sốt xuất huyết...
├── notebooks/                # Jupyter notebook khám phá dữ liệu (EDA), thử nghiệm nhanh
├── src/                      # Code chính: pipeline dữ liệu, feature, train, serve
├── configs/                  # File cấu hình (YAML) cho pipeline / model
├── models/                   # Model đã train (không commit, dùng MLflow registry)
├── tests/                    # Unit test cho code trong src/
├── report/                   # Báo cáo khóa luận (LaTeX/Word)
└── slides/                   # Slide báo cáo, bảo vệ
```

## Tài liệu chính

| File | Nội dung |
|---|---|
| [docs/notes/01-tom-tat-sach-DMLS-MLOps.md](docs/notes/01-tom-tat-sach-DMLS-MLOps.md) | Tóm tắt sách *Designing Machine Learning Systems* (Chip Huyen) theo từng chương |
| [docs/notes/02-nhan-xet-luan-van-tham-khao.md](docs/notes/02-nhan-xet-luan-van-tham-khao.md) | Phân tích luận văn mẫu (churn bảo hiểm) — học được gì, tránh gì |
| [docs/notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md](docs/notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md) | Khung nghiệp vụ bài toán, dữ liệu cần thu thập, tổng quan Malaysia và tài liệu tham khảo |
| [docs/notes/04-quy-trinh-mlops-chi-tiet.md](docs/notes/04-quy-trinh-mlops-chi-tiet.md) | **Quy trình MLOps chi tiết từng bước** (B1–B10): việc cần làm, artifact, checklist level 1 |
| [docs/notes/07-kien-thuc-he-thong-va-mlops.md](docs/notes/07-kien-thuc-he-thong-va-mlops.md) | **Kiến thức cốt lõi ML + MLOps**: giải thích từng mảnh của hệ thống hiện hành và cách chấm điểm MLOps |
| [docs/notes/11-hop-dong-du-lieu-benh-vien.md](docs/notes/11-hop-dong-du-lieu-benh-vien.md) | **Dữ liệu bệnh viện**: nhật ký cấp phát, danh sách trường cuối cùng, data contract 0.3, dữ liệu giả |
| [docs/notes/12-de-xuat-target-chu-ky-dat-mau.md](docs/notes/12-de-xuat-target-chu-ky-dat-mau.md) | **Đề xuất (chưa chốt)**: target theo chu kỳ đặt máu, chi phí không cần tách cấp cứu / thường |
| [docs/notes/13-tong-quan-dataset-zenodo-va-bai-bao.md](docs/notes/13-tong-quan-dataset-zenodo-va-bai-bao.md) | Tổng quan dataset Zenodo 14651033, bài báo Liang 2026 và 10 nghiên cứu liên quan |
| [docs/notes/14-phan-tich-dataset-cong-khai.md](docs/notes/14-phan-tich-dataset-cong-khai.md) | Phân tích sâu Zenodo, Malaysia, Ghana và các nguồn công khai khác |
| [docs/notes/15-bai-bao-tien-than-va-lien-quan.md](docs/notes/15-bai-bao-tien-than-va-lien-quan.md) | Các bài báo tiền thân của Zenodo và nghiên cứu dự báo / tồn kho máu liên quan |
| [docs/notes/16-he-thong-v4-devops.md](docs/notes/16-he-thong-v4-devops.md) | **Hệ thống v4 (DevOps)**: chạy từng đêm, Prefect, Docker Compose, dashboard, Prometheus/Grafana, CI/CD |
| [docs/notes/17-tai-lieu-nen-tang-mlops.md](docs/notes/17-tai-lieu-nen-tang-mlops.md) | **Tài liệu nền tảng MLOps**: 5 bài báo bình duyệt (Sculley 2015, Kreuzberger 2023, Feng 2022, CQR, ACI) ánh xạ vào hệ thống |
| [docs/meetings/2026-12-06-bao-cao-tien-do-poc.md](docs/meetings/2026-12-06-bao-cao-tien-do-poc.md) | **Báo cáo tiến độ 06/12**: kết quả chạy thử Zenodo (2018 dev / 2019 test), cải tiến vòng lặp |
| [docs/meetings/2026-12-06-tong-hop-poc-zenodo.md](docs/meetings/2026-12-06-tong-hop-poc-zenodo.md) | **Tổng hợp PoC Zenodo**: khảo sát dữ liệu, phân tích Zenodo, kiến trúc ML + MLOps và các giả định |
| [docs/nhat-ky-lam-viec.md](docs/nhat-ky-lam-viec.md) | **Nhật ký làm việc**: đã làm gì, phát hiện gì, sửa gì; bảng việc đang chờ |

## Chạy pipeline

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
.venv/bin/python -m pytest                                          # chạy test
git config core.hooksPath .githooks                                 # bật hook chặn commit dữ liệu / secret (mỗi bản clone một lần)
.venv/bin/python -m bloodcast.pipeline --config configs/public/zenodo_daily.yaml       # backtest trên dữ liệu thật Zenodo
.venv/bin/python -m bloodcast.ops.simulate --config configs/public/ops_zenodo_daily.yaml  # replay vận hành năm 2019
BLOODCAST_DB=data/ops/public_zenodo.db .venv/bin/uvicorn bloodcast.api:app             # API: http://127.0.0.1:8000/docs
.venv/bin/mlflow ui --backend-store-uri sqlite:///mlflow.db         # xem các lần chạy và model registry trên MLflow
```
Dữ liệu Zenodo phải được tải trước vào `data/external/zenodo_procurement/` (xem tài liệu 03, mục 3.6).

## Chạy toàn bộ hệ thống bằng Docker (v4)

```bash
cp .env.example .env            # đặt GRAFANA_ADMIN_PASSWORD
docker compose up -d --build    # MLflow, Prefect, scheduler, API, dashboard, Prometheus, Grafana
```

Chế độ demo: scheduler chạy lại năm 2019 của Zenodo, mỗi 20 giây một "đêm" (đổi bằng `DEMO_SECONDS_PER_DAY`).
Mọi cổng chỉ mở trên `127.0.0.1`; từ máy khác dùng SSH tunnel.

| Giao diện | Địa chỉ |
|---|---|
| Dashboard ngân hàng máu | http://127.0.0.1:8501 |
| API (tài liệu tự sinh) | http://127.0.0.1:8000/docs |
| MLflow (thí nghiệm, model registry) | http://127.0.0.1:5000 |
| Prefect (lịch chạy, từng đêm) | http://127.0.0.1:4200 |
| Grafana (giám sát vận hành) | http://127.0.0.1:3300 |
| Prometheus (chỉ số, cảnh báo vận hành) | http://127.0.0.1:9090 |

Chạy không cần Docker: `.venv/bin/pip install -e ".[ops]"`, rồi `.venv/bin/python -m bloodcast.flows bootstrap` và `.venv/bin/python -m bloodcast.flows night`.

## Quy ước

- Mỗi tài liệu có phần **📖 Thuật ngữ trong tài liệu này** ở đầu, chỉ giải thích từ **mới** (chưa có ở các tài liệu trước). Nên đọc theo thứ tự 01 → 02 → … → 10.
- Tên file ghi chú: `NN-ten-khong-dau.md`; biên bản họp: `YYYY-MM-DD-noi-dung.md`.
- Dữ liệu bệnh viện là dữ liệu y tế nhạy cảm: **không commit, không gửi lên dịch vụ ngoài**, chỉ dùng bản đã ẩn danh.
