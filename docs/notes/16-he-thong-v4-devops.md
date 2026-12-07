# Hệ thống phiên bản 4: lập lịch, đóng gói, giám sát vận hành, CI/CD

> Phần **DevOps** của khóa luận: đưa vòng lặp vận hành ([tài liệu 07](07-kien-thuc-he-thong-va-mlops.md)) lên một scheduler thật, đóng gói cả hệ thống bằng Docker Compose, thêm dashboard, giám sát vận hành (Prometheus, Grafana) và CI/CD trên GitHub Actions.
> Viết để đưa vào báo cáo khóa luận (chương triển khai). Ngày 04/12/2026. Chỉ dùng dữ liệu công khai Zenodo.
> Code: [`src/bloodcast/ops/daily.py`](../../src/bloodcast/ops/daily.py), [`src/bloodcast/flows.py`](../../src/bloodcast/flows.py), [`src/bloodcast/api.py`](../../src/bloodcast/api.py), [`src/bloodcast/dashboard.py`](../../src/bloodcast/dashboard.py) · Hạ tầng: [`docker-compose.yml`](../../docker-compose.yml), [`docker/`](../../docker/), [`.github/workflows/`](../../.github/workflows/)

---

## 📖 Thuật ngữ trong tài liệu này

> Chỉ gồm từ **mới**. Những từ đã giải thích ở tài liệu 01–15 không nhắc lại.

### Công cụ và hạ tầng — Khái niệm
| Thuật ngữ | Viết đầy đủ | Giải thích dễ hiểu |
|---|---|---|
| Admin | Administrator | Tài khoản quản trị, có toàn quyền sửa cấu hình |
| Container registry / GHCR | GitHub Container Registry | Kho lưu image trên mạng để máy khác kéo về chạy. GHCR là kho của GitHub, riêng tư như repo |
| CRLF / LF | Carriage Return Line Feed / Line Feed | Ký tự xuống dòng của Windows / của Linux. Trộn hai loại làm git tưởng cả file bị sửa |
| Docker Compose | | Một file mô tả nhiều container chạy cùng nhau (cổng, volume, thứ tự khởi động); một lệnh bật / tắt cả hệ thống |
| Dockerfile / Image | | Image là bản đóng gói sẵn code và thư viện, từ đó chạy ra container. Dockerfile là file ghi các bước tạo image |
| Firewall / IP | Internet Protocol address | IP là địa chỉ của máy trên mạng; IP công khai thì ai trên Internet cũng gọi tới được. Firewall chặn kết nối từ ngoài vào |
| GB | Gigabyte | Đơn vị dung lượng, 1 GB = 1.000 MB |
| Healthcheck | | Lệnh Docker chạy định kỳ để biết một dịch vụ đã sẵn sàng chưa; dịch vụ khác chờ dịch vụ này "khỏe" rồi mới khởi động |
| Lỗ hổng HIGH / CRITICAL | | Mức nghiêm trọng của một lỗ hổng bảo mật đã công bố; CRITICAL nặng nhất |
| Pre-commit hook | | Script git tự chạy trước mỗi lần commit; ở đây chặn commit file dữ liệu và secret |
| Privacy guard | | Script kiểm tra repo không chứa file dữ liệu, model, secret (`tools/check_privacy.py`) |
| Retry | | Tự chạy lại một bước khi bị lỗi, ví dụ mất kết nối tạm thời tới MLflow |
| Secret / Secret scan | | Thông tin bí mật (mật khẩu, khóa API, khóa SSH), không bao giờ được để trong code. Secret scan là quét code và lịch sử git để tìm secret lỡ commit |
| SSH / SSH tunnel | Secure Shell | Cách đăng nhập máy chủ từ xa có mã hóa. Tunnel: chuyển một cổng của máy chủ về máy mình qua kết nối đó, nên không cần mở cổng ra Internet |
| Task | | Một bước trong flow của Prefect; Prefect theo dõi trạng thái và retry từng task |
| Telemetry | | Thống kê sử dụng mà phần mềm tự gửi về cho nhà sản xuất |
| Volume | | Thư mục lưu dữ liệu của container, vẫn còn khi container bị xóa và tạo lại |

### Công cụ và hạ tầng — Tên công cụ
| Công cụ | Dùng để làm gì |
|---|---|
| gitleaks | Quét lịch sử git để tìm secret (mật khẩu, khóa) lỡ commit |
| PAM / zlib / zstd | Thư viện của hệ điều hành Linux (đăng nhập; nén dữ liệu), nơi lần quét đầu tìm thấy lỗ hổng |
| pytest | Thư viện chạy test tự động cho Python |
| ruff | Công cụ lint cho Python, rất nhanh |
| Trivy | Quét image tìm thư viện có lỗ hổng bảo mật đã công bố |

---

## 0. Đọc nhanh

1. **Một lệnh chạy cả hệ thống:** `docker compose up -d --build` khởi động 8 dịch vụ: MLflow, Prefect server, bootstrap (chạy một lần), scheduler, API, dashboard, Prometheus, Grafana.
2. **Vòng lặp mỗi đêm giờ chạy được từng ngày một** (`run_day`), trạng thái lưu trong kho vận hành chứ không nằm trong bộ nhớ. Tắt máy, khởi động lại container thì hệ thống chạy tiếp đúng đêm kế tiếp.
3. **Kết quả lặp lại được:** chạy lại từng đêm năm 2019 (`run_day`) cho kết quả trùng khớp giữa chạy liền một mạch, chạy lại sau khi dừng giữa chừng và chạy trong container.
4. **Chế độ demo:** scheduler chạy lại năm 2019, mỗi 20 giây một "đêm", để trong buổi bảo vệ thấy cảnh báo, train lại, shadow, promote xảy ra trực tiếp trên dashboard.
5. **Hai loại giám sát tách riêng:** cảnh báo **mô hình** (pinball, độ phủ, PSI; nằm trong kho vận hành) và cảnh báo **vận hành** (API sập, lỡ một đêm, kho không đọc được; nằm ở Prometheus).
6. **CI/CD:** mỗi lần push chạy test, lint, kiểm tra quyền riêng tư, quét secret. Push lên `main` thì build image, quét lỗ hổng, đẩy lên GHCR. **Không tự deploy** lên máy chủ.
7. **An toàn:** image không thể chứa dữ liệu (danh sách cho phép), mọi cổng chỉ mở trên `127.0.0.1`, tắt gửi thống kê sử dụng của mọi công cụ.

---

## 1. Mục tiêu

Checklist ở tài liệu 04 (phần F) cần đủ các thành phần vận hành sau (bổ sung trên nền vòng lặp ở [tài liệu 07](07-kien-thuc-he-thong-va-mlops.md)):

| Trước khi đóng gói | Hệ thống v4 |
|---|---|
| Vòng lặp chỉ chạy bên trong chương trình mô phỏng cả năm | `run_day(T)` chạy một đêm; flow Prefect gọi theo lịch |
| Chưa đóng gói để chạy trên máy khác | Một Dockerfile, một `docker-compose.yml` |
| Chưa có giao diện cho ngân hàng máu | Dashboard Streamlit, chỉ đọc API |
| Chưa giám sát chính hệ thống (đang chạy hay đã dừng) | `/metrics`, Prometheus, quy tắc cảnh báo, Grafana |
| Chưa có CI | GitHub Actions: test, lint, quyền riêng tư, secret |
| Chưa có CD | Build, quét lỗ hổng, đẩy image lên GHCR |

---

## 2. Kiến trúc

```
                         ┌──────────────┐      ┌──────────────┐
                         │ Prefect      │◄─────│ scheduler    │  mỗi N giây (demo) / 20:00 mỗi tối (thật)
                         │ server :4200 │      │ nightly_flow │──┐ run_day(T): giám sát, shadow, train lại, dự báo
                         └──────────────┘      └──────┬───────┘  │
 data/external/zenodo (chỉ đọc) ─────────────────────►│          │ train / load model
                                                      ▼          ▼
                                    ┌───────────────────┐   ┌──────────────┐
                                    │ kho vận hành      │   │ MLflow :5000 │ registry: champion / challenger
                                    │ SQLite (volume)   │   └──────────────┘
                                    └─────────┬─────────┘
                                   chỉ đọc    ▼
 ┌──────────────┐  HTTP   ┌────────────────────┐  /metrics  ┌──────────────┐     ┌──────────────┐
 │ dashboard    │────────►│ API :8000          │◄───────────│ Prometheus   │◄────│ Grafana      │
 │ :8501        │         │ /forecasts /state  │            │ :9090 + rules│     │ :3300        │
 └──────────────┘         └────────────────────┘            └──────────────┘     └──────────────┘
```

Mọi cổng chỉ mở trên `127.0.0.1` của máy chủ. Xem từ máy khác bằng SSH tunnel (lệnh mẫu ở đầu `docker-compose.yml`).

---

## 3. Chi tiết các thành phần

### 3.1 Một đêm là một lần chạy độc lập (`ops/daily.py`)
- `bootstrap`: chạy **một lần** trước khi vận hành: đo mức tham chiếu (pinball, độ phủ, giới hạn cửa sổ 28 ngày) trên năm validation, khởi động lớp hiệu chỉnh khoảng và train champion đầu tiên.
- `run_day(T)`: tối ngày T−1 thực hiện đủ 5 bước của vòng lặp mỗi đêm ([tài liệu 07](07-kien-thuc-he-thong-va-mlops.md), mục 3).
- **Trạng thái giữa các đêm** (champion, challenger, ngày bắt đầu shadow, điểm trong shadow, trạng thái lớp hiệu chỉnh, cảnh báo đang mở, lần train cuối...) lưu trong bảng `state` của kho vận hành. Mỗi đêm đọc trạng thái, xử lý, ghi lại.
- **Một đêm là một transaction:** chỉ khi xong cả 5 bước mới ghi vào kho. Lỗi giữa chừng thì như chưa chạy, chạy lại an toàn.
- **Không bỏ đêm, không chạy trùng:** `run_day` từ chối nếu ngày không phải đêm kế tiếp. Máy tắt vài ngày thì `catch_up` chạy bù lần lượt từng đêm.
- Chương trình chạy lại từng đêm (`simulate.py`) chỉ là: bootstrap rồi gọi `run_day` cho từng ngày của năm cần phát lại.

### 3.2 Lập lịch bằng Prefect (`flows.py`)
- `bootstrap_flow`: tham số `--if-empty` giữ nguyên kho đã có trạng thái, nên `docker compose up` lại không xóa gì.
- `nightly_flow`: mỗi đêm còn thiếu là một **task** có retry (2 lần, cách 10 giây). Sau mỗi lần chạy ghi một bảng tóm tắt (dự báo trung vị + khoảng 80%, shadow, cảnh báo, sự kiện model) lên giao diện Prefect.
- Hai chế độ:
  - `live`: tối ngày D (đã có số thực tế ngày D) dự báo cho ngày D+1, lịch cron 20:00. Dùng khi có dữ liệu bệnh viện.
  - `demo`: mỗi lần chạy tiến một ngày của năm 2019, lịch mỗi `DEMO_SECONDS_PER_DAY` giây (mặc định 20, cả năm ít nhất 2 giờ).
- Scheduler chỉ chạy **một đêm tại một thời điểm** (`limit=1`), vì hai đêm cùng ghi một kho sẽ hỏng trạng thái.

### 3.3 Đóng gói (`docker/Dockerfile`, `docker-compose.yml`)
- **Một image cho mọi dịch vụ** (dựa trên `python:3.12-slim`), cài đúng các phiên bản trong `requirements.lock.txt`, cộng Prefect và Streamlit (`docker/requirements.services.txt`). Chạy bằng user thường, không phải root.
- **`.dockerignore` là danh sách cho phép:** chỉ `src/`, `configs/` (trừ `configs/hospital*`), `pyproject.toml` và file thư viện được đưa vào image. `data/`, `mlruns/`, `mlflow.db` không bao giờ vào được image. CD kiểm tra lại điều này mỗi lần build.
- **Volume riêng** cho MLflow, Prefect, kho vận hành, Prometheus, Grafana. Container không thấy `mlruns/` hay `mlflow.db` của repo. Thư mục dữ liệu Zenodo được gắn **chỉ đọc**.
- **Cổng chỉ mở trên `127.0.0.1`:** Docker tự mở cổng qua firewall của máy, nên nếu ghi `8501:8501` thì ai trên Internet cũng vào được dashboard. Xem phần 5.
- **Tắt thống kê sử dụng:** MLflow (mặc định gửi telemetry), Prefect, Streamlit, Grafana.
- **Thứ tự khởi động:** MLflow và Prefect phải qua healthcheck → bootstrap chạy xong → scheduler và API mới chạy.
- Mật khẩu admin của Grafana đặt trong file `.env` (git bỏ qua, CI chặn). Không có mật khẩu thì `docker compose` từ chối chạy.

### 3.4 API và chỉ số (`api.py`)
- Mỗi request mở kho ở chế độ **chỉ đọc** rồi đóng ngay. Trước đây API mở kết nối ghi và không đóng: chạy lâu sẽ rò kết nối, và không chạy được trên volume chỉ đọc.
- Endpoint mới `/state`: champion, challenger đang shadow, đêm gần nhất.
- Endpoint mới `/metrics` (định dạng Prometheus):

| Chỉ số | Ý nghĩa |
|---|---|
| `bloodcast_http_requests_total`, `bloodcast_http_request_seconds` | Số request và thời gian xử lý, theo endpoint |
| `bloodcast_store_up` | Kho vận hành đọc được hay không |
| `bloodcast_last_run_timestamp_seconds` | Lúc đêm gần nhất ghi vào kho |
| `bloodcast_forecast`, `bloodcast_forecast_lower`, `bloodcast_forecast_upper`, `bloodcast_served_lower`, `bloodcast_served_upper`, `bloodcast_rolling_score`, `bloodcast_rolling_coverage`, `bloodcast_served_rolling_coverage`, `bloodcast_reference_score`, `bloodcast_reference_coverage`, `bloodcast_info` | Chỉ số dự báo, khoảng gốc/phục vụ và đánh giá, đọc từ kho mỗi lần Prometheus hỏi |
| `bloodcast_champion_version`, `bloodcast_challenger_in_shadow`, `bloodcast_alerts{level}` | Trạng thái model và số cảnh báo mô hình |

### 3.5 Dashboard (`dashboard.py`)
Streamlit, **chỉ đọc API** (không đọc kho, không chạy model), tự làm mới mỗi 10 giây:
- Dự báo trung vị và khoảng 80% (khoảng phục vụ) cho ngày mai, điểm pinball 28 ngày so với tham chiếu, độ phủ khoảng dự báo, số cảnh báo.
- Biểu đồ khoảng dự báo kết hợp nhu cầu thực tế và biểu đồ điểm pinball 28 ngày với mức tham chiếu và ngưỡng cảnh báo.
- Bảng cảnh báo và lịch sử model (train, gate, promote, reject).
- Bảng màu hai chuỗi đã kiểm tra cho người mù màu; mỗi đường có nhãn trực tiếp và có bảng số liệu, nên không phụ thuộc vào màu.

### 3.6 Giám sát vận hành (`docker/prometheus/`, `docker/grafana/`)

| Quy tắc (Prometheus) | Khi nào |
|---|---|
| `ApiDown` | API không trả lời `/metrics` trong 2 phút |
| `OpsStoreUnreadable` | API không đọc được kho vận hành trong 2 phút |
| `NightlyRunMissing` | Quá 15 phút không có đêm mới (demo). Vận hành thật: đổi thành 26 giờ |
| `ForecastScoreTooHigh` | Điểm pinball 28 ngày vượt 1,5 lần mức tham chiếu (lặp lại quy tắc mô hình, để thấy trên cùng một chỗ) |

Grafana có sẵn một dashboard: chỉ số nghiệp vụ, thời gian từ đêm gần nhất, số request/giây và độ trễ p95 theo endpoint.

### 3.7 CI (`.github/workflows/ci.yml`)
Mỗi lần push và mỗi pull request, 4 job:
1. **privacy guard** (`tools/check_privacy.py`): fail nếu git đang theo dõi file trong `data/`, `models/`, `mlruns/`, cấu hình `configs/hospital*`, file `.env`, cơ sở dữ liệu `.db`, bảng tính `.xlsx`, hay ảnh nằm ngoài thư mục hình của tài liệu. Cùng kiểm tra này chạy ở máy mỗi lần commit (pre-commit hook trong `.githooks/`, bật bằng `git config core.hooksPath .githooks`). Đây là lớp thứ hai sau `.gitignore`, vì `git add -f` bỏ qua được `.gitignore`.
2. **secret scan** (gitleaks): quét toàn bộ lịch sử commit.
3. **lint** (ruff): chỉ bắt lỗi thật (cú pháp, tên chưa định nghĩa, import thừa).
4. **test** (pytest): cài đúng phiên bản trong file khóa, chạy toàn bộ bộ test tự động trên **dữ liệu giả** (107 test). CI không tải dữ liệu nào.

### 3.8 CD (`.github/workflows/docker.yml`)
- Pull request: build image và quét lỗ hổng. Push lên `main`: thêm bước đẩy image lên GHCR (riêng tư như repo), gắn tên theo commit và `main`.
- **Quét lỗ hổng** bằng Trivy: fail nếu còn lỗ hổng mức HIGH/CRITICAL **đã có bản vá**. Lần quét đầu tìm 6 lỗ hổng HIGH trong gói hệ điều hành (PAM, zstd, zlib); thêm bước cập nhật gói hệ điều hành vào Dockerfile thì còn 0.
- **Không tự deploy:** máy chủ tự kéo image mới khi người vận hành muốn (`docker compose pull && docker compose up -d`). Tự deploy cần lưu khóa SSH của máy chủ trên GitHub, chưa làm khi nhóm chưa đồng ý.

---

## 4. Kiểm tra tính đúng

| Kiểm tra | Kết quả |
|---|---|
| Chạy lại năm 2019 bằng `run_day`, cả hai kịch bản | Mọi file kết quả và mọi số trong `summary.json` **trùng khớp** v3, chỉ khác mã commit |
| Dừng giữa chừng rồi chạy tiếp bằng tiến trình mới (test tự động, dữ liệu giả) | Kết quả giống hệt chạy liền một mạch, kể cả khi đang có challenger chạy shadow |
| `run_day` khi chưa bootstrap, bỏ đêm, chạy trùng đêm, bootstrap hai lần | Đều bị từ chối (test tự động) |
| Dự báo do container sinh ra so với v3 | Trùng khớp ở cả 31 đêm đầu đã so |
| `docker compose restart` scheduler, rồi `docker compose up` lại | Bootstrap bỏ qua vì kho đã có trạng thái; scheduler chạy tiếp đúng đêm kế tiếp |
| Toàn bộ test | 107 test đạt |
| Image | Không có dữ liệu, không có cấu hình bệnh viện, chạy bằng user thường; Trivy: 0 lỗ hổng HIGH/CRITICAL có bản vá |
| Lịch sử git | gitleaks: không có secret; privacy guard: không có file bị cấm |

---

## 5. Phát hiện và bài học (nên đưa vào báo cáo)

1. **Docker mở cổng xuyên firewall.** Máy chủ có IP công khai. Một lần thử Streamlit ở máy (ngoài Docker) đã nghe trên mọi địa chỉ, tức là ai trên Internet cũng mở được (chỉ có dữ liệu công khai và dữ liệu giả, đã tắt ngay). Bài học: luôn ghi rõ `127.0.0.1` khi mở cổng, xem từ xa bằng SSH tunnel.
2. **Công cụ ML mặc định gửi thống kê sử dụng ra ngoài** (MLflow có một luồng telemetry chạy nền). Với dữ liệu y tế, phải tắt rõ ràng ở mọi công cụ.
3. **Hai mô phỏng chạy song song chậm hơn nhiều so với chạy lần lượt.** Gradient boosting mặc định dùng mọi nhân CPU; hai tiến trình cùng lúc trên máy 4 nhân (đang có việc khác) tranh nhau và chậm hẳn. Chạy lần lượt mỗi kịch bản khoảng 8 phút.
4. **Code sửa trên Windows đổi ký tự xuống dòng (CRLF)**, làm mỗi lần sửa một dòng hiện thành sửa cả file. Đã thêm `.gitattributes` để repo luôn lưu LF.
5. **Giám sát mô hình khác giám sát hệ thống.** v3 chỉ biết "model dự báo tệ đi". Nếu scheduler dừng thì không có đêm nào chạy, nên cũng **không có cảnh báo mô hình nào**: im lặng trông như bình thường. Prometheus bắt được trường hợp này (`NightlyRunMissing`).
6. Cổng 3000 trên máy chủ đã có dịch vụ khác dùng, nên Grafana chạy ở 3300 (đổi được bằng `GRAFANA_PORT`).

---

## 6. Checklist MLOps level 1 (tài liệu 04, phần F)

| Mục | Trạng thái |
|---|---|
| Bài toán, metric, baseline (B1) | Có (tài liệu 03, 07) |
| Dữ liệu xử lý bằng code, có validation, có version (B2) | Có validation và mã SHA-256 của file dữ liệu; **chưa dùng DVC** |
| Chia theo thời gian, kiểm tra leakage, một module feature (B3) | Có |
| Thí nghiệm ghi trên MLflow kèm commit và data version (B4) | Có |
| Baseline, quality gate tự động (B5) | Có |
| Registry, rollback (B6) | Có |
| Chạy theo lịch, chạy lại khi lỗi, shadow deployment (B7) | **Có từ v4** (Prefect, retry, chạy bù) |
| Theo dõi sai số, drift, **tình trạng pipeline**, cảnh báo (B8) | **Đủ từ v4** (thêm Prometheus) |
| Train lại theo lịch và theo trigger, champion/challenger (B9) | Có |
| Hiệu quả nghiệp vụ (B10) | Chuyển sang WAPE, pinball và độ phủ khoảng 80% (bỏ công thức chi phí đặt tay) |
| CI mỗi lần push; cả hệ thống chạy bằng `docker compose up` | **Có từ v4.** CI chỉ chạy khi code được push lên GitHub |

---

## 7. Hạn chế và việc tiếp theo

| Hạn chế | Hướng xử lý |
|---|---|
| CI/CD chưa chạy lần nào: các commit chưa push | Push (cần nhóm đồng ý), xem kết quả trên tab Actions |
| Kho vận hành là SQLite: chỉ một tiến trình ghi | Đủ cho một bệnh viện. Nhiều bệnh viện thì đổi sang PostgreSQL |
| Đăng ký model lên MLflow nằm ngoài transaction của một đêm: lỗi đúng lúc đó có thể để lại một phiên bản model thừa | Không ảnh hưởng kết quả (champion/challenger đọc từ kho); ghi nhận |
| Image khoảng 1,9 GB (MLflow, Prefect, statsforecast) | Tách image theo dịch vụ nếu cần |
| Chưa tự deploy | Quyết định của nhóm (cần khóa SSH trên GitHub) |
| Chưa có nguồn dữ liệu bệnh viện thật trong chế độ `live` | Cần dữ liệu theo data contract (tài liệu 11) |
| Ngưỡng `NightlyRunMissing` đặt cho demo | Đổi thành 26 giờ khi chạy thật |
| Demo chạy hết 31/12/2019 thì scheduler vẫn tạo lần chạy rỗng mỗi 20 giây, và `NightlyRunMissing` bắt đầu báo | Đúng như thiết kế (không còn đêm nào). Dừng bằng `docker compose stop scheduler` hoặc `docker compose down` |
| Lần chạy `bootstrap` trên giao diện Prefect mặc định không xóa gì (`if_empty=true`); đặt `false` sẽ **xóa** kho vận hành và registry của kịch bản | Chỉ dùng khi muốn demo lại từ đầu |

---

## 8. Kịch bản demo khi bảo vệ (khoảng 10 phút)

1. `docker compose up -d` (đã build sẵn). Mở dashboard, Prefect, MLflow, Grafana.
2. Trên Prefect: mỗi 20 giây một flow `nightly` chạy; mở một lần chạy xem bảng tóm tắt đêm đó.
3. Trên dashboard: dự báo trung vị, khoảng 80% và nhu cầu thực tế tăng dần theo từng đêm.
4. Tua nhanh bằng `DEMO_SECONDS_PER_DAY=3 docker compose up -d scheduler` (tạo lại container scheduler, trạng thái vẫn giữ): thấy quality gate, challenger chạy shadow, reject hoặc promote (bảng "Lịch sử model"), và phiên bản mới trên MLflow.
5. `docker compose stop scheduler`: sau 15 phút Prometheus báo `NightlyRunMissing` (giám sát hệ thống), trong khi kho vận hành không có cảnh báo nào (giám sát mô hình im lặng).
6. `docker compose start scheduler`: hệ thống chạy tiếp đúng đêm kế tiếp, không mất trạng thái.
