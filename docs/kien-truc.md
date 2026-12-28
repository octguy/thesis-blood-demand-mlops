# Kiến trúc hệ thống

Cho người sắp sửa code hoặc hạ tầng. Lệnh hằng ngày ở [van-hanh.md](van-hanh.md).

| Thuật ngữ | Nghĩa |
|---|---|
| `nightly` | Lượt chạy mỗi đêm: nhận số thật, chấm dự báo cũ, phát hành dự báo mới |
| Kho vận hành (ops store) | Database giữ dự báo, số thật, cảnh báo và model đang dùng |
| Champion, challenger | Model đang phục vụ, và model đang chờ thay |
| So sánh, chạy thử (shadow) | Khi có cảnh báo, bảy loại model được chấm trên cùng những ngày gần nhất; model tốt hơn bản đang dùng chạy song song 28 đêm trước khi được thay |
| Cổng chặn (gate) | Phép so một bản vừa huấn luyện lại theo lịch với bản trước nó; hai bản dự báo quá khác nhau thì giữ bản trước |
| Single-writer | Mỗi lúc chỉ một tiến trình được ghi vào kho |

## Một đêm

```mermaid
flowchart LR
  A[Nhận số thật] --> B{Thiếu số hoặc<br/>số bất thường?}
  B -- có --> X[Dừng và hỏi người]
  B -- không --> C[Chấm dự báo cũ, xét cảnh báo]
  C --> D{Chạy thử đủ<br/>28 đêm?}
  D -- có --> P[Thay nếu tốt hơn, nếu không thì giữ]
  D -- không --> E{Cảnh báo<br/>vượt mức cao mở?}
  P --> E
  E -- có --> S[So bảy model, model tốt hơn vào chạy thử]
  E -- không --> R{Đến lịch<br/>90 ngày?}
  S --> R
  R -- có --> T[Huấn luyện lại, qua cổng chặn]
  R -- không --> F[Phát hành dự báo ngày mai]
  T --> F --> G[(Kho vận hành)]
  G --> H[API, dashboard, Grafana chỉ đọc]
```

Quy tắc nằm trong `src/bloodcast/ops/policies.py` (`policy.kind: pool`), con số nằm trong [cấu hình Production](../configs/public/ops_zenodo_prod2019.yaml), căn cứ nằm ở [sổ quyết định](so-can-cu.md). Chỉ cảnh báo `upper_misses` làm hệ thống hành động; các cảnh báo về sai số, độ phủ, nhu cầu thấp và PSI chỉ báo người. Trước 27/12/2026 Production chạy một thiết kế khác, "Adaptive 6" (chỉ Ridge); cấu hình Dev 2018 vẫn giữ vòng lặp của thiết kế đó để chạy lại các nghiên cứu cũ.

Trước khi chấm điểm, đêm kiểm tra tổng mới nhất và các ngày đến trễ hoặc đã sửa. Với mức nền $m$ của các ngày trước đó và $r$ là `extreme_value_ratio` (5), hệ thống hỏi lại khi tổng bằng 0, dưới $m/r$ hoặc trên $m r$. Khi nhập tay cũng dùng quy tắc này. Việc xác nhận gắn với cả hai số cấp cứu và thường. Riêng tệp Zenodo chỉ có thứ, tháng và năm nên khi mất trọn tuần, hệ thống yêu cầu đối chiếu tệp gốc thay vì đoán ngày. Xem [cách phát lại](van-hanh.md) và [quy tắc của nghiên cứu](so-can-cu.md).

Người xem mở trang thì hệ thống chỉ đọc kho, không chạy model. Vì vậy các trang nhẹ và không làm chậm `nightly`.

## Hai nơi chạy

| | Máy cá nhân (`docker-compose.yml`, `./demo`) | AWS ([infra/ecs](../infra/ecs/README.md)) |
|---|---|---|
| Kho vận hành | SQLite | PostgreSQL (RDS) |
| Gọi `nightly` | Prefect, phát lại nhanh | EventBridge Scheduler gọi Fargate, mỗi ngày thật một đêm |
| Tệp của MLflow | Volume | S3 |
| Vào trang | `127.0.0.1` | Cloudflare Tunnel, phải đăng nhập |
| Cảnh báo | Chỉ hiện ở Prometheus | Gửi email (CloudWatch, SNS) |
| MLflow bàn làm việc, `verify` | Có | Không |
| Dữ liệu bệnh viện | Được, chỉ ở máy tại chỗ, chạy ngoài Docker | **Không** |

## Dịch vụ trong Docker Compose

Mọi cổng chỉ mở trên `127.0.0.1`. Mọi dịch vụ Python dùng chung một image.

| Dịch vụ | Cổng | Mạng | Việc |
|---|---|---|---|
| `bootstrap` | – | `prod` | Khởi tạo kho và model đầu tiên, rồi thoát |
| `scheduler` | – | `prod` | Chạy `nightly` và các thao tác bảo trì, lần lượt từng việc |
| `verifier` | – | `prod` | Tính lại độc lập toàn bộ lịch sử, chỉ đọc |
| `prefect-server` | 4200 | `prod` | Lịch và nhật ký của từng lượt chạy |
| `mlflow` | 5000 | `prod` | Hồ sơ Production |
| `mlflow-dev` | 5001 | `bench` | Bàn làm việc của kỹ sư ML |
| `api` | 8000 | `front`, `bench` | FastAPI, chỉ đọc |
| `dashboard` | 8501 | `front` | Trang dự báo |
| `prometheus` | 9090 | `front` | Số đo và luật cảnh báo |
| `grafana` (tùy chọn) | 3300 | `front` | Trang vận hành |
| `entry` (tùy chọn) | 8600 | `entry` | Nhập số liệu bằng tay, có đăng nhập |
| `maintenance` (gọi khi cần) | – | cả ba | Sao lưu, khôi phục |

`docker-compose.demo.yml` và `docker/compose.presenter.yml` chỉ dành cho lúc trình bày. `docker-compose.navbar.yml` gộp các trang vào [một địa chỉ](van-hanh.md#một-địa-chỉ-chung-tùy-chọn).

## Không được phá vỡ

### Kho vận hành
- Kho quyết định model đang dùng. **Đừng sửa alias trên MLflow**: vòng lặp đọc kho rồi tự ghi đè alias.
- Chỉ một `scheduler`, chạy từng việc một. API, Grafana và `verifier` chỉ được đọc.
- Không đặt SQLite trên NFS, EFS hay SMB: khóa tệp ở đó dễ làm hỏng database. Hai máy cùng ghi thì dùng PostgreSQL (`BLOODCAST_STORE_URL`).

### Phát hành
- Chuyển mã, **không chuyển model** từ bàn làm việc sang Production. Production tự train lại trên dữ liệu của nó.
- Image phải được build từ commit sạch, có `BLOODCAST_SOURCE_REVISION`. Đổi cấu hình vận hành hoặc dữ liệu quá khứ mà không có `BLOODCAST_RELEASE_NOTE` thì `nightly` từ chối chạy. Sửa một dòng chú thích trong tệp cấu hình đó cũng tính là đổi.
- **Hai thiết kế không bao giờ nối tiếp nhau trong một kho.** Khác chính sách, khác danh sách model hay khác tên mô hình thì `nightly` dừng trước khi ghi gì, kể cả khi có lý do (`src/bloodcast/ops/design.py`); các trang vẫn hiện lịch sử cũ. Phải [nạp một lịch sử mới](../infra/ecs/CD.md#khi-đổi-thiết-kế).
- Triển khai bằng digest, không bằng tag.

### Tái lập
- Giữ `OMP_NUM_THREADS=1` và `OPENBLAS_NUM_THREADS=1`. Bỏ đi thì kết quả lệch giữa các loại CPU.
- Thư viện khóa bằng SHA-256 trong `requirements.lock.txt`; cập nhật bằng `tools/lock_hashes.py`.
- Đổi dashboard Grafana thì sửa `docker/grafana/generate_operations.py` rồi sinh lại, không sửa trên giao diện.

### Mở trang ra ngoài
- **MLflow không có đăng nhập và nhận lệnh ghi.** Chỉ mở qua `navbar` (danh sách cho phép, chỉ đọc), phía sau một lớp đăng nhập.
- API có `/export.zip` (toàn bộ kho) và `/metrics`. Đừng mở cổng này ra ngoài.
- Dashboard cần WebSocket ở `/_stcore/stream`. MLflow từ chối tên miền không có trong `--allowed-hosts`.

### Dữ liệu bệnh viện
- Mọi nguồn không nằm trong `PUBLIC_SOURCES` được coi là riêng tư (`src/bloodcast/privacy.py`). Code khi đó chỉ ghi vào `data/private_reports/`, chỉ dùng SQLite và MLflow cục bộ.
- Vì vậy bản Docker hiện **chưa chạy được** với dữ liệu bệnh viện: nó ghi vào `/ops` và gọi MLflow qua HTTP. Muốn đổi phải quyết định về bảo mật trước.

## Biến môi trường chính

| Biến | Nghĩa |
|---|---|
| `OPS_CONFIG` | Tệp cấu hình vận hành |
| `OPS_MODE` | `replay` hoặc `live`. Dữ liệu Zenodo hết ngày 31/12/2019 nên **chỉ dùng `replay`** |
| `BLOODCAST_STORE_NAME` | Phải trùng `store_name` trong `OPS_CONFIG`, nếu không Grafana mở sai kho |
| `BLOODCAST_STORE_URL` | PostgreSQL thay cho SQLite; từ chối dữ liệu bệnh viện |
| `BLOODCAST_IMAGE` | Image cần chạy, nên ghi bằng digest |
| `BLOODCAST_RELEASE_NOTE` | Lý do, khi cố ý đổi cấu hình hoặc dữ liệu |
| `GRAFANA_ADMIN_PASSWORD` | Bắt buộc khi bật Grafana |
| `BLOODCAST_ALLOW_DIRTY`, `BLOODCAST_DEVELOPMENT_MODE` | Chỉ để thử. Không bật ở Production |

## Còn thiếu

| Việc | Vì sao cần |
|---|---|
| Vá image nền mỗi tháng | Digest đã ghim nên không tự nhận bản vá |
| Bảo vệ nhánh `main` | Merge vào `main` là đổi bản trên AWS, mà hiện chưa có gì chặn một lần merge lỗi |
| Staging trên AWS | Bản mới lên thẳng bản đang chạy; ECS chỉ quay lại được nếu bản đó không khởi động nổi |
| Chạy tại bệnh viện | Chưa chốt về pháp lý, nơi đặt máy và cách nhận dữ liệu mỗi ngày |
