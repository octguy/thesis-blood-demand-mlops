# Bloodcast: dự báo nhu cầu máu bằng MLOps

[![ci](https://github.com/octguy/thesis-blood-demand-mlops/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/octguy/thesis-blood-demand-mlops/actions/workflows/ci.yml)

Khóa luận tốt nghiệp: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**.

Mỗi đêm, hệ thống nhận số liệu của ngày vừa qua, kiểm tra dữ liệu, chấm lại dự báo cũ và phát hành dự báo cho ngày mai kèm khoảng thấp đến cao. Khi cần, nó huấn luyện lại và chỉ thay model sau khi model mới qua được các bước kiểm tra.

> Bản trình diễn chỉ dùng **dữ liệu công khai** Zenodo 14651033: nhu cầu tiểu cầu mỗi ngày của một bệnh viện, 2016–2019. Dữ liệu bệnh viện của đề tài không nằm trong repo này.

## Kiến trúc trên AWS

![Kiến trúc Bloodcast trên AWS](docs/figures/2026-12-27-fig-aws-architecture.png)

| Số | Việc |
|---|---|
| 1, 2 | Người xem đăng nhập ở Cloudflare, rồi đi qua Tunnel do chính máy EC2 mở ra. Máy không mở cổng nào ra internet |
| 3 | Lịch 20:00 gọi `nightly`; máy Fargate chỉ tồn tại vài phút. Lịch này hiện **chưa bật** |
| 4, 5, 6 | `nightly` ghi model vào MLflow, dự báo vào PostgreSQL, bản sao lưu lên S3 |
| 7 | Một đêm lỗi, hoặc không có đêm nào xong, thì gửi email |
| 8 | Merge vào `main` và CI xanh thì bản mới tự lên AWS |

Chi tiết, chi phí và cách vận hành: [infra/ecs](infra/ecs/README.md).

## Chạy thử trên máy của bạn

Cần Docker (kèm Compose v2), Python 3 và mạng trong lần đầu.

```bash
./demo up        # tải dữ liệu, build, khởi động, tự kiểm tra, in địa chỉ các trang
./demo status    # đã tới đêm nào, model nào, có cảnh báo không
./demo down      # dừng, giữ dữ liệu
./demo           # danh sách mọi lệnh
```

Bản demo phát lại năm 2019 từ kho trống, mặc định 60 giây một đêm, nên cả năm mất khoảng 6 giờ. Muốn nhanh hơn: `./demo speed GIÂY`. Demo dùng project, volume và cổng riêng, chỉ mở trên `127.0.0.1`.

| Trang | Xem gì |
|---|---|
| Dự báo | Dự báo ngày mai, và gần đây đã sai bao nhiêu |
| Vận hành | Từng đêm chạy ra sao, sai số, độ phủ, cảnh báo |
| MLflow | Mỗi lần huấn luyện, và vì sao thay hoặc giữ model |
| Prefect | Nhật ký của từng lượt chạy |

Hướng dẫn đầy đủ: [docs/van-hanh.md](docs/van-hanh.md).

## Kết quả đến nay

| Câu hỏi | Trả lời |
|---|---|
| Dự báo có hơn một phép tính đơn giản không? | Có. Năm 2019, sai số trung bình (MAE) là 14,39 túi, còn trung bình 7 ngày là 15,94 túi |
| Khoảng dự báo có đáng tin không? | Đây là điểm yếu. Mục tiêu 80% số ngày; năm 2019 chỉ đạt 72,3%, có hiệu chỉnh mỗi đêm thì 79,7% |
| MLOps có ích gì? | Giảm ảnh hưởng của dữ liệu sai, nếu có người sửa ngay trong tối. **Chưa** thấy huấn luyện lại giúp dự báo chính xác hơn rõ ràng |

Các số này thuộc những cách vận hành khác nhau; định nghĩa và khoảng tin cậy ở [báo cáo tiến độ 24/12 – 26/12](docs/meetings/2026-12-26-bao-cao-tien-do.md).

**Về năm 2019, nói thẳng:** đây không phải dữ liệu chưa từng xem. Nhóm đã chạy thử trên năm này từ ngày 06/12/2026, trước khi khóa giao thức. Ngày 27/12/2026, sau khi đã biết kết quả, tên các thí nghiệm và mô hình trong cấu hình Production 2019 cùng cách ghi bản ghi đã được đổi; chạy lại cả năm từ kho trống cho đúng 447 dự báo, 22 cảnh báo và 19 sự kiện mô hình như cũ (chênh lệch lớn nhất 1,4 × 10⁻¹³ túi). Kết quả cũng chỉ đến từ một bệnh viện.

## Công nghệ

| Phần | Dùng |
|---|---|
| Model | scikit-learn, LightGBM, XGBoost |
| Theo dõi thí nghiệm, quản lý model | MLflow |
| Điều phối | Prefect (máy cá nhân), EventBridge Scheduler (AWS) |
| Phục vụ | FastAPI, Streamlit |
| Giám sát | Prometheus, Grafana, CloudWatch |
| Dữ liệu | SQLite hoặc PostgreSQL, DVC |
| Hạ tầng, CI/CD | Docker, Terraform, GitHub Actions |

## Cấu trúc thư mục

```
├── demo                  # Lệnh chạy và vận hành bản demo
├── src/bloodcast/        # Mã nguồn: nhận dữ liệu, feature, model, vận hành, API, dashboard
├── configs/              # Cấu hình công khai và mẫu
├── tests/                # Test, chỉ dùng dữ liệu công khai hoặc dữ liệu giả
├── tools/, notebooks/    # Script và notebook của các nghiên cứu
├── reports/              # Kết quả nghiên cứu trên dữ liệu công khai
├── docker/, docker-compose*.yml
├── infra/ecs/            # Hạ tầng AWS và script triển khai
├── docs/                 # Tài liệu
├── report/               # Khóa luận, slide
└── data/                 # Chỉ ở máy cá nhân; Git chỉ giữ con trỏ DVC
```

## Tài liệu

Mở [bản đồ tài liệu](docs/README.md) để tìm theo việc bạn cần làm. Hay dùng nhất:

- [Kiến trúc và những điều không được phá vỡ](docs/kien-truc.md)
- [Hướng dẫn vận hành](docs/van-hanh.md)
- [Chạy lại các nghiên cứu](docs/nghien-cuu.md)
- [CI/CD](docs/ci-cd.md) (tiếng Anh) và [tự triển khai lên AWS](infra/ecs/CD.md)

## Phát triển

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
git config core.hooksPath .githooks    # chặn commit dữ liệu và secret
.venv/bin/python -m pytest -q
```

Quy ước commit và pull request: [CLAUDE.md](CLAUDE.md). Merge vào `main` là đổi luôn bản trên AWS, nên chỉ merge khi CI xanh.

<details>
<summary>Lấy dữ liệu bệnh viện đã ẩn danh (chỉ người có quyền)</summary>

```bash
.venv/bin/pip install "dvc[s3]"
.venv/bin/dvc remote modify --local r2 endpointurl "<R2_ENDPOINT>"
.venv/bin/dvc remote modify --local r2 access_key_id "<AWS_ACCESS_KEY_ID>"
.venv/bin/dvc remote modify --local r2 secret_access_key "<AWS_SECRET_ACCESS_KEY>"
.venv/bin/dvc pull
```

</details>

## Bảo mật dữ liệu y tế

Dữ liệu bệnh viện và mọi kết quả sinh ra từ nó **không bao giờ** được đưa lên Git hay AWS. `.gitignore`, hook trước khi commit và CI cùng chặn việc này; chương trình cũng từ chối ghi kết quả đó ra ngoài `data/private_reports/`.
