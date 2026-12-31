# Bloodcast: dự báo nhu cầu máu bằng MLOps

[![ci](https://github.com/octguy/thesis-blood-demand-mlops/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/octguy/thesis-blood-demand-mlops/actions/workflows/ci.yml)

Khóa luận tốt nghiệp: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**.

Mỗi đêm, hệ thống nhận số liệu của ngày vừa qua, kiểm tra dữ liệu, chấm lại dự báo cũ và phát hành dự báo cho ngày mai kèm khoảng thấp đến cao. Số thiếu hoặc bất thường thì hệ thống dừng lại và hỏi người. Bản đang dùng được cập nhật mỗi 90 ngày. Mặc định, cả bảy loại model học lại từ đầu. Có thể bật chế độ tinh chỉnh LightGBM (giữ các cây cũ, học thêm cây từ những ngày mới), xem [hướng dẫn](docs/van-hanh.md#bật-tinh-chỉnh-lightgbm). Khi nhu cầu vượt mức cao đã báo ít nhất 7 trong 28 ngày, bảy loại model được so với nhau, và model tốt hơn chỉ được thay vào sau 28 đêm chạy song song mà vẫn tốt hơn.

> Bản trình diễn chỉ dùng **dữ liệu công khai** Zenodo 14651033: nhu cầu tiểu cầu mỗi ngày của một bệnh viện, 2016–2019. Dữ liệu bệnh viện của đề tài không nằm trong repo này.

## Kiến trúc trên AWS

![Kiến trúc Bloodcast trên AWS](docs/figures/2026-12-27-fig-aws-architecture.png)

| Số | Việc |
|---|---|
| 1, 2 | Người xem đăng nhập ở Cloudflare, rồi đi qua Tunnel do chính máy EC2 mở ra. Máy không mở cổng nào ra internet |
| 3 | Lịch 20:00 gọi `nightly`; máy Fargate chỉ tồn tại vài phút. Bật từ 27/12/2026: mỗi đêm phát lại một ngày của tháng 12/2019 |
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

## Chạy lại các thí nghiệm

Không cần Docker hay tài khoản nào. [experiments/README.md](experiments/README.md) dẫn từng bước từ tải dữ liệu đến khi ra đúng các bảng của khóa luận, và ghi rõ thấy gì là đúng. Dữ liệu: [experiments/DATASETS.md](experiments/DATASETS.md). Lịch sử các lượt chạy: [experiments/levels/runs.csv](experiments/levels/runs.csv). Muốn hiểu các con số được tính thế nào: [notebook 17](notebooks/17_four_levels.ipynb).

## Kết quả đến nay

| Câu hỏi | Trả lời |
|---|---|
| Dự báo có hơn một phép tính đơn giản không? | Có. Năm 2019, sai số trung bình (MAE) là 14,39 túi, còn trung bình 7 ngày là 15,94 túi |
| Khoảng dự báo có đáng tin không? | Đây là điểm yếu. Mục tiêu 80% số ngày; năm 2019 chỉ đạt 72,3%, có hiệu chỉnh mỗi đêm thì 79,7% |
| MLOps có ích gì? | Giảm ảnh hưởng của dữ liệu sai, nếu có người sửa ngay trong tối. **Chưa** thấy huấn luyện lại giúp dự báo chính xác hơn rõ ràng |

Các số này thuộc những cách vận hành khác nhau. Từ 27/12/2026, bản trình diễn chạy cách đầy đủ nhất (C trong báo cáo): kiểm tra dữ liệu, chỉnh khoảng, cập nhật mô hình theo lịch, cảnh báo và so bảy model. Trên 363 ngày chung của năm 2019, một năm đã xem trước, cách này có sai số (pinball) 4,78, thiết kế trước là 5,06. **Chưa** phân biệt được nó với các cách đơn giản hơn, và báo cáo khuyên dùng một cách đơn giản hơn (S1). Định nghĩa và khoảng tin cậy ở [báo cáo tiến độ 24/12 – 26/12](docs/meetings/2026-12-26-bao-cao-tien-do.md). Xem [tổng hợp kết quả MLOps ngày 28/12](docs/meetings/2026-12-28-bao-cao-tien-do.md).

**Về năm 2019, nói thẳng:** đây không phải dữ liệu chưa từng xem. Nhóm đã chạy thử trên năm này từ ngày 06/12/2026, trước khi khóa giao thức, và chọn thiết kế đang chạy ngày 27/12/2026, sau khi đã biết kết quả của nó. Mọi con số của thiết kế đó được chọn trên 2017 và 2018. Kết quả cũng chỉ đến từ một bệnh viện.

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
- [Tự tính bảng 4a và 4b cho cả 2018 và 2019 trên dữ liệu Zenodo](docs/tai-lap.md)
- [Các nghiên cứu khác và cách kiểm tra lịch sử dự báo](docs/nghien-cuu.md)
- [CI/CD](docs/ci-cd.md) (tiếng Anh) và [tự triển khai lên AWS](infra/ecs/CD.md)

## Phát triển

```bash
# Linux (glibc), x86_64 hoặc aarch64
python3.12 -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock.txt
.venv/bin/pip install --no-deps -e .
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
