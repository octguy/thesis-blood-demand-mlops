# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài (tạm): **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**
> Hạn nộp: ~cuối tháng 12/2026 · Họp với thầy: tối thứ 4 và tối thứ 7 hằng tuần

## Cấu trúc thư mục

```
thesis/
├── README.md                 # File này — tổng quan dự án
├── docs/
│   ├── references/           # Tài liệu thầy đưa (PDF sách, luận văn mẫu, paper)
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
| [docs/notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md](docs/notes/03-huong-giai-quyet-du-bao-nhu-cau-mau.md) | Hướng giải quyết bài toán, yêu cầu dữ liệu, nguồn tham khảo, kế hoạch 4 tuần |
| [docs/notes/04-quy-trinh-mlops-chi-tiet.md](docs/notes/04-quy-trinh-mlops-chi-tiet.md) | **Quy trình MLOps chi tiết từng bước** (B1–B10): việc cần làm, artifact, khi nào xong, lỗi thường gặp, áp dụng cho đề tài máu |
| [docs/notes/05-huong-dan-xin-quyen-mimic-iv.md](docs/notes/05-huong-dan-xin-quyen-mimic-iv.md) | Hướng dẫn từng bước xin quyền dùng dữ liệu MIMIC-IV (CITI, credentialing, tải dữ liệu) |
| [docs/notes/06-danh-sach-du-lieu-can-xin.md](docs/notes/06-danh-sach-du-lieu-can-xin.md) | Danh sách trường dữ liệu cần xin bệnh viện, chia 3 mức ưu tiên |
| [docs/notes/07-pipeline-v1.md](docs/notes/07-pipeline-v1.md) | **Pipeline phiên bản 1**: kiến trúc, từng bước, kết quả chạy đầu tiên (dùng cho báo cáo) |
| [docs/notes/08-pipeline-v2.md](docs/notes/08-pipeline-v2.md) | **Pipeline phiên bản 2**: ngày lễ, đặt hàng theo phân vị (giảm 18% chi phí), chạy thêm dữ liệu Malaysia |
| [docs/notes/09-lo-trinh-hoc-ML-MLOps.md](docs/notes/09-lo-trinh-hoc-ML-MLOps.md) | Lộ trình học ML và MLOps theo kết quả quiz đầu vào, phân vai trong nhóm |
| [docs/notes/10-van-hanh-v3.md](docs/notes/10-van-hanh-v3.md) | **Vận hành v3**: registry, dự báo mỗi đêm, giám sát, tự train lại, API, mô phỏng năm 2019 |
| [docs/notes/11-hop-dong-du-lieu-benh-vien.md](docs/notes/11-hop-dong-du-lieu-benh-vien.md) | **Dữ liệu bệnh viện**: nhật ký cấp phát, danh sách trường cuối cùng, data contract, dữ liệu giả |
| [docs/notes/12-de-xuat-target-chu-ky-dat-mau.md](docs/notes/12-de-xuat-target-chu-ky-dat-mau.md) | **Đề xuất (chưa chốt)**: target theo chu kỳ đặt máu, chi phí không cần tách cấp cứu / thường |
| [docs/notes/16-he-thong-v4-devops.md](docs/notes/16-he-thong-v4-devops.md) | **Hệ thống v4 (DevOps)**: chạy từng đêm, Prefect, Docker Compose, dashboard, Prometheus/Grafana, CI/CD |
| [docs/nhat-ky-lam-viec.md](docs/nhat-ky-lam-viec.md) | **Nhật ký làm việc**: đã làm gì, phát hiện gì, sửa gì; bảng việc đang chờ |
| [docs/meetings/2026-12-02-bao-cao-thu-4.md](docs/meetings/2026-12-02-bao-cao-thu-4.md) | Dàn ý báo cáo buổi họp thứ 4 (02/12) + câu hỏi cần hỏi thầy |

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
