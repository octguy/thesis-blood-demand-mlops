# Tài liệu Bàn giao Hệ thống cho Kỹ sư DevOps (Bloodcast MLOps)

> **Dự án:** Hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện (**Bloodcast** — `thesis-blood-demand-mlops`)  
> **Ngày lập:** 23/12/2026  
> **Đối tượng nhận bàn giao:** Kỹ sư DevOps / SRE phụ trách hoàn thiện hạ tầng, CI/CD, bảo mật và vận hành production  
> **Mục tiêu:** Cung cấp toàn bộ bức tranh kiến trúc hiện tại, các ràng buộc kỹ thuật **không được phá vỡ**, danh sách khoảng trống (gap analysis) và lộ trình cụ thể để hoàn thiện hệ thống DevOps chuẩn production.

---

## 1. Tóm tắt hiện trạng & Phạm vi bàn giao

### 1.1. Hệ thống hiện tại làm gì?
**Bloodcast** là hệ thống MLOps dự báo nhu cầu chế phẩm máu theo ngày cho ngày kế tiếp (dự báo điểm trung vị `Q50` và khoảng dự báo 80% `[Q10, Q90]` có hiệu chỉnh CQR cửa sổ trượt). Hệ thống vận hành theo vòng lặp **batch hằng đêm (nightly loop)**:

1. **Ingest & Validate:** Nhận số thực tế ngày `T-1`, kiểm tra dữ liệu thiếu/lỗi theo contract.
2. **Scoring & Monitoring:** Chấm điểm dự báo đã phát hành (`pinball loss`, độ phủ khoảng `coverage`, số lần vượt cận `upper_misses` / `lower_misses`, độ trôi phân phối `PSI`).
3. **Lifecycle tự động (Champion / Challenger):** Khi đến lịch (90 ngày) hoặc kích hoạt cảnh báo (`upper_misses`), hệ thống train ứng viên mới → kiểm tra qua **Quality Gate** (28 ngày, sai số không tệ hơn champion quá 5%) → chạy song song **Shadow** (14 ngày) → tự động **Promote** hoặc **Reject**.
4. **Phát hành dự báo & Phục vụ chỉ đọc:** Dự báo ngày `T` được ghi vào kho vận hành **SQLite** trên Compose hoặc **PostgreSQL** trên AWS; API FastAPI và Dashboard Streamlit chỉ đọc từ kho này (không chạy suy luận theo từng HTTP request).

### 1.2. Những gì đã có sẵn vs. Những gì DevOps cần hoàn thiện
- **Đã hoàn thiện ở mức ứng dụng & single-host:**
  - Đối chiếu ngày 26/12/2026, `docker-compose.yml` khai báo 12 dịch vụ trên 4 mạng, gồm 9 dịch vụ mặc định (kể cả `bootstrap` chạy một lần) và 3 dịch vụ theo profile (`grafana`, `entry`, `maintenance`). Lớp phủ `docker-compose.navbar.yml` thêm `navbar`. Khi bật cả Grafana, trang nhập và thanh điều hướng, có 9 cổng trên máy chủ.
  - Tách biệt hoàn toàn sản phẩm lõi (`docker-compose.yml`) với lớp phủ demo/diễn tập (`docker-compose.demo.yml`, `docker/compose.presenter.yml`, script `./demo`).
  - CI trên GitHub Actions (`.github/workflows/ci.yml`): kiểm tra bảo mật dữ liệu y tế, quét secret (`gitleaks`), lint (`ruff`), unit test luật cảnh báo (`promtool`), và các tệp pytest.
  - Build & Scan image đa kiến trúc (`linux/amd64`, `linux/arm64`) lên GHCR (`.github/workflows/docker.yml`) với base image ghim digest, lockfile kiểm tra SHA-256 (`--require-hashes`), và quét Trivy.
  - Backup/Restore nhất quán một thời điểm (atomic swap + kiểm tra SHA-256) và bộ công cụ kiểm chứng tái lập độc lập (`tools/verify_production.py`, `tools/make_bundle.py`).
- **Phần DevOps cần hoàn thiện để lên Production chuẩn:**
  - Reverse proxy + TLS/HTTPS + Xác thực/Phân quyền (AuthN/AuthZ) cho các giao diện web/API.
  - Kênh gửi cảnh báo thực tế (Alertmanager + Slack/Telegram/Email/PagerDuty) & giám sát tài nguyên host/container.
  - Pipeline CD triển khai tự động (Staging → duyệt tay → Production), bổ sung build/push image `bloodcast-grafana` vào CI.
  - Quản lý Secret tập trung (thay file `.env` thủ công), tách môi trường Dev / Staging / Production độc lập.
  - Lịch backup tự động + lưu trữ off-site (3-2-1) + diễn tập restore định kỳ.
  - Log tập trung (Loki/Promtail hoặc tương đương), giới hạn tài nguyên container, hardening hệ điều hành/container, IaC (Terraform/Ansible).
  - Chuẩn bị đường dẫn dữ liệu & quy tắc bảo mật cho kịch bản triển khai thực tế với **dữ liệu bệnh viện (on-prem / private)**.

---

## 2. Kiến trúc hệ thống hiện tại

### 2.1. Sơ đồ kiến trúc & phân vùng mạng Docker

Hệ thống tách thành **4 mạng Docker** trong `docker-compose.yml` để thực thi nguyên tắc đặc quyền tối thiểu:
- **`prod`:** Đường chạy Production (`mlflow`, `prefect-server`, `bootstrap`, `scheduler`, `verifier`).
- **`bench`:** Bàn làm việc ML (`mlflow-dev` và `api`).
- **`front`:** Lớp hiển thị & giám sát (`api`, `dashboard`, `prometheus`, `grafana`).
- **`entry`** chỉ có trang nhập số đã dùng, cần đăng nhập. Trang này ghi vào nhật ký nhập liệu trên `ops-data`.
- `maintenance` nối với `prod`, `bench`, `front` và gắn 4 volume để sao lưu và khôi phục. `navbar` tùy chọn nối cùng ba mạng đó. Cả hai không nối mạng `entry`.

```mermaid
flowchart TB
    subgraph Users["Người dùng & Vận hành (hiện bind 127.0.0.1)"]
        U1["Bác sĩ / Ngân hàng máu"]
        U2["Người giám sát / Kỹ sư ML"]
        U3["Kỹ sư vận hành (Admin)"]
    end

    subgraph FrontNet["Mạng front"]
        DASH["dashboard (Streamlit :8501)"]
        API["api (FastAPI :8000, read-only)"]
        PROM["prometheus (:9090, scrape 15s)"]
        GRAF["grafana (:3300 -> 3000, SQLite plugin)"]
    end

    subgraph EntryNet["Mạng entry"]
        FORM["entry (:8600, cần đăng nhập)"]
    end
    U1 --> FORM
    FORM -->|Nhật ký nhập liệu| VOPS
    FORM -->|Đọc nguồn| SRC

    subgraph BenchNet["Mạng bench"]
        MLDEV["mlflow-dev (:5001, Workbench)"]
    end

    subgraph ProdNet["Mạng prod"]
        PREF["prefect-server (:4200)"]
        BOOT["bootstrap (init one-shot)"]
        SCHED["scheduler (Prefect serve, limit=1)"]
        VERIF["verifier (Prefect serve-verify)"]
        MLPROD["mlflow (:5000, Production)"]
    end

    subgraph Storage["Volumes & Bind Mounts"]
        VOPS[("ops-data (/ops/*.db)")]
        VML[("mlflow-data (/mlflow)")]
        VMLD[("mlflow-dev-data (/mlflow)")]
        VPREF[("prefect-data (/ops/prefect)")]
        VPROM[("prometheus-data")]
        VGRAF[("grafana-data")]
        SRC["Source CSV (:ro)"]
        GIT[".git -> /release.git (:ro)"]
    end

    U1 --> DASH
    U2 --> GRAF
    U2 --> MLDEV
    U3 --> PREF
    U3 --> MLPROD

    DASH -->|HTTP internal| API
    PROM -->|GET /metrics| API
    GRAF -->|PromQL| PROM
    GRAF -->|SQLite mode=ro| VOPS

    API -->|SQLite mode=ro| VOPS
    API -.->|Chỉ bật ở lớp phủ demo| MLDEV

    BOOT -->|RW khởi tạo| VOPS
    BOOT -->|Log champion v1| MLPROD
    SCHED -->|RW single-writer| VOPS
    SCHED -->|Train/Gate/Trace/Registry| MLPROD
    SCHED <-->|API| PREF
    SCHED -->|Đọc nguồn| SRC
    VERIF -->|RO kiểm chứng| VOPS
    VERIF -->|RO đối chiếu| MLPROD
    VERIF -->|RO tra commit| GIT
    VERIF <-->|API| PREF

    MLPROD --- VML
    MLDEV --- VMLD
    PREF --- VPREF
    PROM --- VPROM
    GRAF --- VGRAF
```

### 2.2. Danh mục toàn bộ Services (`docker-compose.yml`)

| Service | Image / Build | Port mặc định (`127.0.0.1`) | Mạng | Volume / Mount chính | Vai trò & Ghi chú vận hành |
|---|---|---|---|---|---|
| `mlflow` | `bloodcast` (`docker/Dockerfile`) | `5000:5000` | `prod` | `mlflow-data:/mlflow` | MLflow Production (backend SQLite `/mlflow/mlflow.db`, artifacts `/mlflow/artifacts` hoặc S3/R2). Có healthcheck `/health`. |
| `mlflow-dev` | `bloodcast` | `5001:5000` | `bench` | `mlflow-dev-data:/mlflow` | MLflow bàn làm việc kỹ sư ML (nghiên cứu, thí nghiệm, Dev). Tách biệt hoàn toàn với `mlflow`. Có healthcheck `/health`. |
| `prefect-server` | `bloodcast` | `4200:4200` | `prod` | `prefect-data:/ops` | Prefect 3.9.6 API + UI (`PREFECT_HOME=/ops/prefect`). Có healthcheck `/api/health`. |
| `bootstrap` | `bloodcast` | — | `prod` | `ops-data:/ops` (RW), source CSV (`:ro`) | Init container (`restart: "no"`): chạy `bootstrap --if-empty`, đo mức tham chiếu validation và train champion v1. Chạy lại an toàn khi đã có state. |
| `scheduler` | `bloodcast` | — | `prod` | `ops-data:/ops` (RW), source CSV (`:ro`) | Prefect runner (`limit=1`): chạy 6 deployment (`nightly-{mode}`, `challenger`, `rollback`, `pause`, `resume`, `trace-retention`). **Single-writer duy nhất của Production.** |
| `verifier` | `bloodcast` | — | `prod` | `ops-data:/ops:ro`, source CSV (`:ro`), `.git:/release.git:ro` (demo overlay) | Runner riêng cho deployment `verify`, tính lại độc lập toàn bộ lịch sử từ dữ liệu gốc mà không chặn lịch `nightly`. |
| `api` | `bloodcast` | `8000:8000` | `front`, `bench` | `ops-data:/ops:ro`, `./configs:/app/configs:ro` | FastAPI + Uvicorn chỉ đọc (không chạy model, không thấy `mlflow` Prod). Cung cấp REST API, `/metrics`, `/export.zip`. Có healthcheck `/health`. |
| `dashboard` | `bloodcast` | `8501:8501` | `front` | — | Streamlit 1.68.0 chỉ đọc, gọi `http://api:8000`. Tự poll `/snapshot` mỗi `DASHBOARD_REFRESH` (`10s`). |
| `prometheus` | `prom/prometheus:v2.55.1@sha256:2659f4c2...` | `9090:9090` | `front` | `prometheus-data:/prometheus`, `prometheus.yml`, `alerts.yml` (`:ro`) | Scrape `api:8000/metrics` mỗi 15s, giữ dữ liệu 15 ngày (`--storage.tsdb.retention.time=15d`). |
| `grafana` | `bloodcast-grafana` (`docker/grafana/Dockerfile`) | `3300:3000` | `front` | `grafana-data:/var/lib/grafana`, `ops-data:/ops:ro`, provisioning & dashboards (`:ro`) | Grafana 12.4.18 (ghim digest) + plugin `frser-sqlite-datasource` 4.1.3 tích hợp sẵn. Đọc Prometheus và đọc trực tiếp SQLite `mode=ro`. |
| `entry` | `bloodcast` | `8600:8600` | `entry` | `ops-data:/ops` (RW), CSV (`:ro`) | Profile `entry`, tắt mặc định. Cần `BLOODCAST_ENTRY_USERS` và đăng nhập. |
| `maintenance` | `bloodcast` | — | `prod`, `bench`, `front` | `ops-data`, `mlflow-data`, `mlflow-dev-data`, `prefect-data` (RW) | Thuộc `profiles: ["maintenance"]`, không chạy cùng `up`. Dùng cho `store backup/verify/restore` và `tools/check_demo.py`. |

Lớp phủ [thanh điều hướng](../docker-compose.navbar.yml) thêm `navbar` (Nginx, `8500:8080`). Mở Grafana qua lớp phủ tại `http://127.0.0.1:8500/van-hanh`. Không có lớp phủ thì địa chỉ mặc định khi bật Grafana là `http://127.0.0.1:3300`.

### 2.3. Phân biệt Sản phẩm lõi vs. Lớp phủ Demo
- **Sản phẩm lõi (`docker-compose.yml`):** Đủ chạy production thực tế mà không cần file overlay nào khác. Mặc định tắt toàn bộ đường dẫn demo (`/demo/*`, `/replay/bundle`), tắt nút điều khiển presenter, và tắt liên kết trỏ tới Prefect (`BLOODCAST_PREFECT_URL` trống).
- **Lớp phủ Demo (`docker-compose.demo.yml` + `docker/compose.presenter.yml` + `./demo`):** Chỉ dùng để thuyết trình/diễn tập trên máy đơn:
  - Bật chế độ phát lại nhanh (`OPS_MODE=replay`, `DEMO_SECONDS_PER_DAY`), mount `ops-data` RW cho `api` để `DemoController` ghi vào kho riêng `/ops/dev_replay_2018.db`.
  - Bật biến `BLOODCAST_DEMO_OVERLAY=1`, `BLOODCAST_DEMO_CONTROLS=1`, `BLOODCAST_PRESENTER_KEY`, `BLOODCAST_DEV_DASHBOARD=1`, và mount nguồn dữ liệu `bloodcast-dev.yml` cho Grafana.
  - Script `./demo` quản lý 2 project Compose tách biệt trên cùng máy: `bloodcast-demo` (cổng gốc hoặc `+10000`) và `bloodcast-staging` (cổng `+20000` hoặc `+30000`, chạy `configs/public/ops_zenodo_rehearsal2018.yaml`).
- **Yêu cầu cho DevOps:** Môi trường Production thực tế **CHỈ** triển khai từ `docker-compose.yml` (hoặc manifest tương đương) với `OPS_MODE=live`, tuyệt đối **không** gắn `docker-compose.demo.yml` hay `compose.presenter.yml`.
- **Ngoại lệ, dữ liệu Zenodo:** không dùng `OPS_MODE=live` với các cấu hình `ops_zenodo_*`. Dữ liệu hết ngày 31/12/2019 nên bản live chạy bù cả năm rồi lỗi từ đêm 02/01/2020. Bản trên AWS cũng chạy `replay`, mỗi ngày thật một đêm.
- **Bản AWS đang chạy trên Amazon ECS.** Kế hoạch và các quyết định: [ke-hoach-aws-ecs.md](ke-hoach-aws-ecs.md). Mã ECS ở [infra/ecs](../infra/ecs/README.md).

---

## 3. Các bất biến kỹ thuật BẮT BUỘC phải giữ khi hoàn thiện DevOps

Đây là các nguyên tắc thiết kế lõi trong mã nguồn. Nếu cấu hình hạ tầng vi phạm các điểm này, hệ thống sẽ lỗi runtime hoặc phá vỡ tính toàn vẹn dữ liệu/tái lập:

1. **SQLite là nguồn chân lý duy nhất (Single Source of Truth) & Cơ chế Single-Writer:**
   - Mọi trạng thái vận hành (`champion`, `challenger`, `shadow_scores`, `automation_paused`, `release`, `releases`, `schedule`, `incidents`...) nằm trong `/ops/<store_name>.db` (10 bảng trong `src/bloodcast/ops/store.py`).
   - **Không bao giờ sửa alias `champion`/`challenger` trực tiếp trên MLflow UI.** Vòng lặp đọc phiên bản từ SQLite và tự đồng bộ alias ngược lại MLflow (`publish_aliases`).
   - `scheduler` phải chạy **1 replica duy nhất** với `limit=1` trong `prefect.serve(...)` để mọi lệnh ghi (`nightly`, `rollback`, `pause`, `resume`, `challenger`) xếp hàng tuần tự, tránh xung đột lock SQLite.
   - `api`, `grafana`, `verifier` bắt buộc đọc `ops-data` ở chế độ `:ro` và mở SQLite bằng `mode=ro`. Kho SQLite sử dụng **rollback journal mặc định** (không chuyển sang chế độ WAL khi volume đang mount `:ro` cho container khác, vì SQLite WAL cần tạo file `-shm`).
   - **Cảnh báo nếu đưa lên ECS / Kubernetes / Multi-node:** Không bao giờ đặt SQLite lên NFS / EFS / SMB (dễ hỏng DB do file locking). Nếu chạy K8s, các pod dùng chung `ops-data` (`bootstrap`, `scheduler`, `verifier`, `api`, `grafana`) phải chia sẻ block volume cùng node (hoặc lên kế hoạch phối hợp team backend nâng cấp Ops Store sang PostgreSQL).

2. **Tách biệt tuyệt đối 2 MLflow & Nguyên tắc "Chuyển mã, không chuyển model" (Quyết định D20):**
   - `mlflow` (Prod) và `mlflow-dev` (Workbench) phải có backend DB, artifact storage và mạng hoàn toàn tách biệt.
   - Không có pipeline CI/CD nào copy artifact model từ Dev sang Prod. Quy trình chuẩn: phát triển trên Workbench → đưa đặc tả ứng viên vào `configs/public/zenodo_candidates.yaml` (đặt `status: approved`) → commit Git → CI build image mới → triển khai image → gọi `propose` để Production tự train lại trên dữ liệu của chính nó qua Quality Gate và Shadow.

3. **Release Gate chống drift cấu hình/mã nguồn (`src/bloodcast/flows.py`):**
   - Khi build image `bloodcast`, **bắt buộc** truyền `--build-arg BLOODCAST_SOURCE_REVISION=<full-git-sha-40-ký-tự>`.
   - Khi chạy `bootstrap` hoặc `nightly`, hàm `_release_gate()` sẽ **từ chối chạy** (raise `RuntimeError`) nếu:
     - `BLOODCAST_SOURCE_REVISION` rỗng/`unknown` hoặc kết thúc bằng `-dirty` (trừ khi cố ý đặt `BLOODCAST_ALLOW_DIRTY=1` để diễn tập).
     - SHA-256 của bộ file cấu hình (`config_bundle_sha256`) hoặc dữ liệu nguồn (`data_sha256`) khác với bản lưu trong SQLite `state.release` mà không có `BLOODCAST_RELEASE_NOTE` giải thích lý do phát hành.
   - Nên truyền thêm `BLOODCAST_IMAGE_ID` (digest/ID image thực tế) và `BLOODCAST_DOCKER_SERVER` để ghi đầy đủ siêu dữ liệu môi trường vào SQLite và MLflow.

4. **Khóa chuỗi cung ứng & Tính quyết định (Reproducibility):**
   - Toàn bộ service Python dùng chung **1 image duy nhất** (`docker/Dockerfile`) để bảo đảm phiên bản `scikit-learn`, `lightgbm`, `xgboost`, `pandas`, `numpy`, `mlflow`, `prefect` khớp nhau 100% giữa lúc train và lúc load pickle (`cloudpickle`).
   - `requirements.lock.txt` chứa SHA-256 wheel cho cả `x86_64` và `aarch64` (CPython 3.12, Debian bookworm glibc 2.36); cài bằng `pip install --require-hashes --no-deps`. Cập nhật hash qua `tools/lock_hashes.py --write`.
   - Phải giữ nguyên `OMP_NUM_THREADS=1` và `OPENBLAS_NUM_THREADS=1` trong runtime (ổn định sai số dấu phẩy động `< 1e-13` giữa ARM64 và x86_64 và tránh chậm do thread contention trên tập dữ liệu nhỏ).
   - Phải giữ `EntrypointType.MODULE_PATH` khi chạy Prefect `serve` (đã cấu hình trong `flows.py`, không chạy trực tiếp file script kiểu `python src/bloodcast/flows.py` nếu sửa entrypoint, vì sẽ làm sai module path khi pickle model).
   - Mọi cờ tắt telemetry (`MLFLOW_DISABLE_TELEMETRY=true`, `DO_NOT_TRACK=1`, `PREFECT_SERVER_ANALYTICS_ENABLED=false`, `--browser.gatherUsageStats false`, `GF_ANALYTICS_REPORTING_ENABLED=false`) phải được giữ nguyên.

5. **Các điểm kỹ thuật nhạy cảm khi đặt sau Reverse Proxy (Gotchas bắt buộc xử lý):**
   - **MLflow 3.x Host header check:** Lệnh khởi động `mlflow` dùng `--allowed-hosts mlflow:5000,localhost:5000,...`. Khi gắn domain ngoài (ví dụ `https://mlflow.domain.vn`), **phải bổ sung domain đó vào `--allowed-hosts`**, nếu không MLflow trả lỗi `403 Invalid Host header`.
   - **Prefect UI API URL:** Biến `PREFECT_UI_API_URL` là URL **trình duyệt người dùng gọi trực tiếp**, không phải URL nội bộ container. Khi đưa qua reverse proxy HTTPS, phải đổi `PREFECT_UI_API_URL=https://prefect.domain.vn/api` (mặc định đang là `http://127.0.0.1:4200/api`).
   - **Grafana dynamic links (`docker/grafana/entrypoint.sh`):** Container Grafana tự thay thế các placeholder `__MLFLOW_URL__`, `__PREFECT_URL__`, `__MLFLOW_DEV_URL__`, `__TIME_FROM__`, `__TIME_TO__` từ `/etc/bloodcast/dashboards` sang `/tmp/dashboards` lúc khởi động. Chỉ URL bắt đầu bằng `http://` hoặc `https://` mới hợp lệ; nếu để trống, link tương ứng tự động bị ẩn. Khi gắn domain/subpath cần bổ sung `GF_SERVER_ROOT_URL` (và `GF_SERVER_SERVE_FROM_SUB_PATH=true` nếu dùng subpath).
   - **Streamlit WebSocket:** Reverse proxy trỏ tới `dashboard:8501` phải bật WebSocket upgrade (`Upgrade` / `Connection: upgrade` cho `/_stcore/stream`) và cấu hình timeout đủ lớn.

6. **Ràng buộc cứng về Bảo mật Dữ liệu Bệnh viện (`src/bloodcast/privacy.py`):**
   - Hệ thống mặc định coi mọi nguồn dữ liệu ngoài `PUBLIC_SOURCES` (`zenodo_platelet`, `malaysia_donations`), file trong `data/raw/`, hoặc file config `configs/hospital*` là **dữ liệu riêng tư**.
   - **Lưu ý cực kỳ quan trọng khi chuyển sang dữ liệu bệnh viện thật trong Docker:**
     - `privacy.check_output_dir()` hiện ép kho đầu ra phải nằm trong `<repo>/data/private_reports/`, trong khi `docker-compose.yml` đặt `BLOODCAST_STORE_DIR=/ops`.
     - `privacy.check_tracking_uri()` hiện chặn mọi `MLFLOW_TRACKING_URI` không phải scheme `sqlite://` hoặc `file://`, trong khi `docker-compose.yml` đặt `MLFLOW_TRACKING_URI=http://mlflow:5000`.
     - `flows.py` đang gán cứng `CANDIDATE_CATALOG = "configs/public/zenodo_candidates.yaml"` và `verify_flow` chỉ chấp nhận nguồn công khai `zenodo_platelet`.
     - **Hành động:** Trước khi triển khai Production cho bệnh viện thật bằng Docker, DevOps cần phối hợp cùng team ML/Backend rà soát lại 3 chốt chặn này (ví dụ: bổ sung cờ allowlist cho mạng nội bộ bệnh viện hoặc cấu hình đường dẫn mount tương ứng) mà vẫn bảo toàn nguyên tắc không rò rỉ dữ liệu ra ngoài.

---

## 4. Đặc tả kỹ thuật chi tiết các thành phần hiện có

### 4.1. Build Container & Supply Chain
| Thành phần | Đường dẫn | Chi tiết hiện tại |
|---|---|---|
| App Dockerfile | `docker/Dockerfile` | Multi-stage (`deps` → `runtime`), base `python:3.12-slim-bookworm@sha256:632b142d...`. Cài thêm `libgomp1` (LightGBM/XGBoost) và `git` (cho `verifier`). Chạy non-root `USER app` (uid 1000). Đóng gói wheel vào `/app/dist/bloodcast-*.whl`. |
| Grafana Dockerfile | `docker/grafana/Dockerfile` | Multi-stage (`alpine:3.20@sha256:d9e853e8...` tải `frser-sqlite-datasource` v4.1.3 kiểm SHA-256 → `grafana/grafana:12.4.18@sha256:89a5cff8...`). Plugin để tại `/opt/grafana-plugins` (ngoài volume `/var/lib/grafana`). Chạy `USER 472`. |
| Build Context Allowlist | `.dockerignore` | Dùng cơ chế allowlist (`*` trước, sau đó mở `!src/`, `!configs/`, chặn `configs/hospital*`, chặn toàn bộ `data/`, `.env*`, `*.db`, `mlruns/`, `*.ipynb`). |
| Dependency Lock | `requirements.lock.txt`, `docker/requirements.services.txt`, `pyproject.toml` | Khóa toàn bộ package kèm SHA-256 cho `x86_64` & `aarch64`. `prefect==3.9.6`, `streamlit==1.68.0`. Cập nhật/kiểm tra hash bằng `tools/lock_hashes.py`. |

### 4.2. CI/CD hiện tại & Git Hooks
> **Update 25/12/2026:** the two workflow entries below describe the setup of 23/12. For the current one, see [ci-cd.md](ci-cd.md).

- **`.github/workflows/ci.yml`** (chạy trên `push`, `pull_request`, `workflow_dispatch`):
  1. `privacy`: chạy `python3 tools/check_privacy.py --tracked` (chặn commit `data/*`, `models/*`, `mlruns/*`, `*private_reports*`, `configs/hospital*`, `*.env`, `*.db`, `*.sqlite*`, `*.xlsx`, `*.heic`, ảnh ngoài thư mục báo cáo).
  2. `secrets`: chạy `zricethezav/gitleaks:v8.18.4` quét toàn bộ lịch sử commit (`fetch-depth: 0`).
  3. `lint`: chạy `ruff==0.17.6` (`--select E9,F`) trên `src tests tools notebooks` + chạy `promtool test rules` (`prom/prometheus:v2.55.1`) kiểm thử `docker/prometheus/tests/alerts_test.yml`.
  4. `test` (phụ thuộc `privacy`): Python 3.12, cài đúng `requirements.lock.txt` + `docker/requirements.services.txt`, chạy `pytest -q` theo từng tệp.
- **`.github/workflows/docker.yml`** (chạy khi sửa `src/**`, `configs/**`, `docker/**`, `.dockerignore`, `pyproject.toml`, `requirements.lock.txt`, `docker.yml`):
  - Build native không giả lập trên máy của GitHub: `ubuntu-24.04` (`amd64`) và `ubuntu-24.04-arm` (`arm64`), dùng GHA buildx cache. Chi tiết: `docs/ci-cd.md`, mục Runners.
  - Tự kiểm tra `/app/data/external` rỗng và không có file `hospital` trong `/app/configs`.
  - Quét lỗ hổng bằng `aquasecurity/trivy-action@v0.36.0` (`severity: CRITICAL,HIGH`, `ignore-unfixed: true`, fail build nếu có lỗ hổng có bản vá).
  - Trên PR: chỉ build + scan. Trên `push` nhánh `main`: khi cả hai loại CPU đều đạt, job `release` push tag `:<sha>-amd64`, `:<sha>-arm64` rồi gộp thành multi-arch manifest `ghcr.io/octguy/thesis-blood-demand-mlops:<sha>` và `:main`, xuất `digest` bất biến.
  - **Thiếu sót hiện tại:** Chưa có job build/scan/push cho `docker/grafana/Dockerfile` và chưa có job CD triển khai sang Staging/Production.
- **`.githooks/pre-commit`:** Chạy `tools/check_privacy.py --staged` (mỗi máy dev cần chạy `git config core.hooksPath .githooks`).

### 4.3. Danh mục Biến môi trường & Secret

| Nhóm | Biến môi trường | Giá trị mặc định / Mẫu | Ghi chú bảo mật & vận hành |
|---|---|---|---|
| **Bắt buộc / Secret** | `GRAFANA_ADMIN_PASSWORD` | *(bắt buộc, không có mặc định)* | Chỉ cần khi bật Grafana. Nếu thiếu, Grafana từ chối khởi động. Cần quản lý qua Secrets Manager. |
| **Bắt buộc / Secret (tùy chọn R2/S3)** | `MLFLOW_ARTIFACTS_DEST`, `MLFLOW_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` | Local `/mlflow/artifacts`; S3 mẫu `s3://thesis-blood-demand-private/mlflow`, region `auto` | Bật khi đẩy artifact MLflow (dữ liệu công khai) lên Cloudflare R2 / MinIO. Cũng có thể cấu hình riêng `MLFLOW_DEV_ARTIFACTS_DEST` cho Workbench. |
| **Vận hành Production** | `OPS_CONFIG` | `configs/public/ops_zenodo_dev2018.yaml` (nên đặt tường minh `ops_zenodo_prod2019.yaml` hoặc config live) | Đường dẫn file YAML cấu hình vòng lặp vận hành. |
| | `OPS_MODE` | `replay` (Production thật đặt **`live`**; dữ liệu Zenodo chỉ dùng `replay`) | `live`: chạy cron hằng đêm (`0 20 * * *`, có thể chỉnh `--cron`). `replay`: phát lại từng ngày theo `DEMO_SECONDS_PER_DAY`. |
| | `BLOODCAST_STORE_DIR`, `BLOODCAST_DB` | `/ops`, *(rỗng = tự suy ra `<store_name>.db` từ `OPS_CONFIG`)* | Thư mục chứa file SQLite vận hành. Bỏ qua khi có `BLOODCAST_STORE_URL` (`postgresql://máy/database`, chỉ dùng trên AWS; từ chối dữ liệu bệnh viện). |
| | `BLOODCAST_STORE_NAME` | `public_zenodo_dev2018` | Phải khớp khóa `store_name` trong `OPS_CONFIG` để Grafana datasource `bloodcast-prod.yml` mở đúng file `/ops/$BLOODCAST_STORE_NAME.db`. |
| | `BLOODCAST_IMAGE`, `BLOODCAST_GRAFANA_IMAGE` | `bloodcast:local`, `bloodcast-grafana:local` | Trên Production nên ghim bằng immutable digest từ GHCR (`...@sha256:...`). |
| | `BLOODCAST_TRACE_PUBLIC` | `1` | Bật MLflow tracing cho nguồn công khai (nguồn riêng tư tự động tắt trong code). |
| **Release Gate** | `BLOODCAST_SOURCE_REVISION` | Build arg (`git rev-parse HEAD`) | Bắt buộc là commit sạch (không `-dirty`) ở Production. |
| | `BLOODCAST_IMAGE_ID`, `BLOODCAST_DOCKER_SERVER` | *(trống nếu không truyền)* | Ghi nhận danh tính image & Docker engine vào metadata. |
| | `BLOODCAST_RELEASE_NOTE` | *(trống)* | Bắt buộc truyền lý do khi cố ý đổi `OPS_CONFIG`, `pipeline_config` hoặc file dữ liệu nguồn. |
| | `BLOODCAST_ALLOW_DIRTY` | *(trống)* | **KHÔNG bật trên Production.** Chỉ đặt `1` khi diễn tập từ working tree chưa commit. |
| **URL & Cổng** | `DASHBOARD_PORT`, `API_PORT`, `MLFLOW_PORT`, `MLFLOW_DEV_PORT`, `PREFECT_PORT`, `GRAFANA_PORT`, `PROMETHEUS_PORT` | `8501`, `8000`, `5000`, `5001`, `4200`, `3300`, `9090` | Sáu cổng mặc định và cổng Grafana tùy chọn, chỉ trên `127.0.0.1`. |
| | `ENTRY_PORT`, `BAR_PORT` | `8600`, `8500` | Hai cổng tùy chọn cho trang nhập và thanh điều hướng. |
| | `BLOODCAST_ENTRY_URL` | Trống | Địa chỉ trang nhập mà nhân viên mở được từ trình duyệt. Chỉ cung cấp liên kết, không bật dịch vụ. |
| | `BLOODCAST_GRAFANA_URL`, `BLOODCAST_MLFLOW_URL`, `BLOODCAST_MLFLOW_DEV_URL`, `BLOODCAST_PREFECT_URL` | Grafana và Prefect trống ở bản gốc. Demo dùng `http://127.0.0.1:<port>` | URL trình duyệt mở được để render liên kết trên Dashboard & Grafana. Đổi sang URL HTTPS public khi có reverse proxy. |
| | `BLOODCAST_PERIOD_START`, `BLOODCAST_PERIOD_END` | *(trống = 1 năm gần nhất)* | Khoảng thời gian mặc định trên Grafana (`YYYY-MM-DD`). Với Production `live`, để trống để luôn hiển thị `now-1y` → `now`. |
| | `DASHBOARD_REFRESH` | `10s` | Chu kỳ Streamlit poll `/snapshot` (Production `live` có thể tăng lên `60s`–`300s`). |
| **Chỉ dùng Demo (TẮT ở Prod)** | `BLOODCAST_DEMO_OVERLAY`, `BLOODCAST_DEMO_CONTROLS`, `BLOODCAST_PRESENTER_KEY` (hoặc `BLOODCAST_PRESENTER_KEY_FILE`), `BLOODCAST_DEV_DB`, `BLOODCAST_DEV_SEED_DB`, `BLOODCAST_DEV_CONFIG`, `BLOODCAST_DEV_DASHBOARD` | Tắt hết ở `docker-compose.yml` | Tuyệt đối không bật trên Production thật. |

### 4.4. Bề mặt API (`src/bloodcast/api.py`)

| Endpoint | Method | Phân loại truy cập | Mô tả & Lưu ý bảo mật |
|---|---|---|---|
| `/health` | `GET` | Internal / Probe | Kiểm tra kết nối SQLite & ngày dự báo gần nhất. |
| `/envs`, `/forecasts/latest`, `/forecasts`, `/monitoring`, `/alerts`, `/models/events`, `/state`, `/snapshot` | `GET` | Internal (Dashboard gọi) hoặc Read-only có xác thực | Trả JSON đọc từ SQLite (endpoint `/snapshot` có cache in-memory tự invalidate theo mtime/size DB). |
| `/metrics` | `GET` | **Internal only (Prometheus)** | Ẩn khỏi OpenAPI. Xuất metrics HTTP + metrics nghiệp vụ từ `_OpsCollector`. Không mở ra internet. |
| `/export.zip` | `GET` | **RẤT NHẠY CẢM (Admin only)** | Xuất toàn bộ 8 bảng SQLite + `state.json` + `manifest.json` trong 1 transaction. **Bắt buộc chặn public** khi vận hành dữ liệu thật. |
| `/replay/bundle`, `/demo/*` | `GET`/`POST` | **Demo only (Tắt trên Prod)** | Trả `404`/`403` khi không bật lớp phủ demo. Các route `/demo/*` yêu cầu `Authorization: Bearer <BLOODCAST_PRESENTER_KEY>`. |

### 4.5. Lưu trữ, DVC & Quy trình Backup / Restore
- **Dữ liệu nguồn & DVC:**
  - Bộ dữ liệu công khai Zenodo 14651033 được tải và kiểm tra 2 lớp SHA-256 (cả `.zip` lẫn `.csv`) trong `./demo` (đường dẫn `data/external/zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv`).
  - DVC (`.dvc/config`) cấu hình remote `r2` trỏ tới private Cloudflare R2 bucket `s3://thesis-blood-demand-private/dvc`, quản lý `data/hospital_demand.dvc` (bộ dữ liệu bệnh viện đã ẩn danh) và `data/external.dvc`. Credential R2 lưu cục bộ ở `.dvc/config.local` (bị gitignore).
- **6 Docker Volumes cần quản lý vòng đời:**
  - **Bắt buộc backup đồng bộ cùng thời điểm (4 volume):** `ops-data`, `mlflow-data`, `prefect-data`, `mlflow-dev-data`.
  - **Không bắt buộc backup dữ liệu thời gian thực (2 volume, có thể tái tạo từ provisioning/scrape):** `prometheus-data`, `grafana-data` (trừ khi kỹ sư tạo thêm dashboard/alert thủ công trên UI thay vì sửa code provisioning).
- **Quy trình Backup/Restore nhất quán có sẵn (`bloodcast.ops.store` + `./demo`):**
  1. `quiesce`: gọi `python -m bloodcast.flows quiesce --timeout 900` để tạm dừng lịch `nightly` (ghi cờ Prefect variable `nightly_hold`), hủy các tick quá hạn, và chờ đêm đang chạy hoàn tất.
  2. Dừng các container có khả năng ghi (`prefect-server`, `mlflow`, `mlflow-dev`, `scheduler`, `verifier`, `api`, `dashboard`).
  3. Chạy `maintenance` container: `python -m bloodcast.ops.store backup --part ops=/ops --part mlflow=/mlflow --part mlflow-dev=/mlflow-dev --part prefect=/prefect` — mọi file `.db`/`.sqlite*` được snapshot qua **SQLite Backup API** và kiểm `PRAGMA integrity_check`, đóng gói thành `.tar` kèm `MANIFEST.json` (SHA-256 từng file) + file `.sha256` bên ngoài.
  4. Khởi động lại đúng các container đã dừng và bật lại lịch (`schedule --resume`).
  5. Khi Restore: kiểm tra SHA-256 tệp `.tar` và mọi file trong `MANIFEST.json` trước khi dừng dịch vụ → copy sang thư mục tạm `.restore-new` → đổi tên atomic sang `.restore-old` và hoán đổi toàn bộ (nếu lỗi giữa chừng sẽ hoàn nguyên tự động, đảm bảo all-or-nothing).

### 4.6. Giám sát & Cảnh báo hiện có
- **Prometheus (`docker/prometheus/prometheus.yml` & `alerts.yml`):**
  - 5 luật cảnh báo hiện tại (đã có unit test `promtool` trong CI):
    - `ApiDown` (`critical`, `for: 2m`): `up{job="bloodcast-api"} == 0`.
    - `OpsStoreUnreadable` (`critical`, `for: 2m`): `bloodcast_store_up == 0`.
    - `NightlyRunMissing` (`warning`): quá `15 phút` không có đêm mới ở chế độ `replay`/`demo` hoặc quá `26 giờ` ở chế độ `live` hoặc `replay-daily` (AWS). Replay đã kết thúc không báo trễ.
    - `ForecastScoreTooHigh` (`warning`): pinball vượt ngưỡng cảnh báo nhưng chưa vượt ngưỡng nghiêm trọng.
    - `ForecastScoreCritical` (`critical`) khi pinball vượt ngưỡng nghiêm trọng. Nếu ngưỡng này bằng hoặc thấp hơn ngưỡng cảnh báo thì chỉ có mức nghiêm trọng.
  - **Hạn chế:** Chưa có `Alertmanager` nên Prometheus chỉ hiện alert trên UI, chưa gửi thông báo tới người trực.
- **Grafana (`docker/grafana/`):**
  - Trên Compose, cấu hình nguồn dữ liệu và tối đa 3 dashboard bằng tệp:
    - `Operations · Prod` (`operations.json`, nguồn SQLite `bloodcast-prod` — màn hình mặc định): trạng thái pipeline, đêm gần nhất, có mô hình đang chạy thử hay không, `Forecast quality alerts`, `Flow runs`, phần `Shadow model` (gập lại), sai số, pinball, tỷ lệ trong khoảng, số ngày ngoài khoảng, PSI và bảng `Decisions` (mỗi quyết định một dòng, cùng bản ghi với thí nghiệm `decisions` của MLflow). Mỗi điểm của đường trung bình tính trên số đêm ghi trong tiêu đề, kết thúc ở ngày đó. `BLOODCAST_DASHBOARD_REFRESH=off` khi kỳ chạy đã xong.
    - `Operations · Dev` (`operations-dev.json`, nguồn SQLite `bloodcast-dev` — chỉ render khi `BLOODCAST_DEV_DASHBOARD=1`): tương tự `Operations · Prod` nhưng bỏ trạng thái lịch chạy và bảng `Flow runs`.
    - `Service` (`bloodcast.json`, 5 panels, nguồn Prometheus): chỉ những gì là thời gian thật: API có trả lời không, có đọc được kho không, tỷ lệ yêu cầu lỗi, số yêu cầu và độ trễ theo trang. Chất lượng dự báo nằm ở `Operations`, theo ngày dự báo.
  - Trên ECS, `docker/grafana/aws/render.sh` tạo hai dashboard từ image ứng dụng. `Service` đọc Prometheus. `Operations · Prod` dùng `operations-postgres.json` và tài khoản chỉ đọc trên RDS. Bảng `Flow runs` nằm ngay dưới `Forecast quality alerts`. Xem log trong CloudWatch vì AWS không chạy Prefect.
  - Sửa bố cục dashboard Operations phải sửa `docker/grafana/generate_operations.py` rồi sinh lại JSON (không sửa tay trên Grafana UI vì sẽ mất khi rebuild).

### 4.7. Lịch chạy Prefect (`src/bloodcast/flows.py`)
| Deployment | Lịch mặc định | Runner | Mục đích |
|---|---|---|---|
| `nightly-live` / `nightly-replay` | Live: cron `0 20 * * *` (20:00 mỗi tối); Replay: mỗi `DEMO_SECONDS_PER_DAY` giây (mặc định 20) | `scheduler` (`limit=1`) | Chạy đêm vận hành, tự động bù (`catch_up`) các ngày bị lỡ nếu downtime; mỗi ngày là 1 task có `retries=2, retry_delay_seconds=10`. |
| `trace-retention` | Cron `30 3 * * *` (03:30 hằng ngày) | `scheduler` | Xóa inference trace quá 30 ngày (tự bỏ qua nếu config đặt `tracing.retention_days: null`). |
| `rollback` / `pause` / `resume` | Chạy tay khi có sự cố | `scheduler` | Can thiệp vận hành có ghi nhận lý do & tên người trực vào `model_events`. |
| `challenger` | Chạy tay khi đề xuất model mới | `scheduler` | Gửi ứng viên đã `approved` trong image qua Quality Gate → Shadow. |
| `verify` | Chạy tay / kiểm toán | `verifier` (`limit=1`) | Chạy `tools/verify_production.py` kiểm chứng độc lập toàn bộ lịch sử (19 mục kiểm tra) và xuất báo cáo Markdown artifact trên Prefect. |

### 4.8. Môi trường máy chủ tham khảo hiện tại
- **Host hiện đang chạy demo/nghiên cứu:** Linux ARM64 (`aarch64`, Oracle Cloud Ubuntu 24.04), Docker 29.10.2, Docker Compose v5.8.1.
- **Lưu ý tài nguyên đo được trên máy chủ thử nghiệm:** Ổ đĩa hiện đang sử dụng ~76% (`145G/193G`) và swap sử dụng cao (`6.8Gi/8.0Gi` do chạy nhiều stack dịch vụ cùng lúc trên 1 VM). Do đó, khi thiết kế máy chủ Production riêng cho Bloodcast, DevOps nên tách VM/node độc lập và đặt giới hạn bộ nhớ rõ ràng cho từng container.

---

## 5. Phân tích khoảng trống (Gap Analysis) & Danh sách việc DevOps cần hoàn thiện

Phần này chia thành **3 mức độ ưu tiên** để kỹ sư DevOps lập kế hoạch thực thi tuần tự.

### 5.1. Ưu tiên P0 — Bắt buộc trước khi vận hành Production thật

#### [P0-1] Reverse Proxy, TLS/HTTPS & Phân quyền truy cập (AuthN/AuthZ)
- **Trên Compose:** Trang `entry` cần tài khoản và mật khẩu. Các trang xem không yêu cầu đăng nhập mặc định (Grafana cho xem ẩn danh). Thao tác điều khiển Dev yêu cầu khóa riêng. Các cổng chỉ mở trên `127.0.0.1`.
- **Trên [ECS](../infra/ecs/README.md#trang-công-khai):** Khi bật `web_enabled`, CloudFront cho xem Dự báo công khai, yêu cầu đăng nhập vào Vận hành và Mô hình. ECS không có trang nhập nên để trống `BLOODCAST_ENTRY_URL`.
- **Cần hoàn thiện:**
  - Triển khai Reverse Proxy (Nginx / Caddy / Traefik hoặc Cloudflare Zero Trust / VPN nội bộ WireGuard/Tailscale) kết thúc TLS 1.3 (Let's Encrypt / Internal CA bệnh viện).
  - Tắt `GF_AUTH_ANONYMOUS_ENABLED` trên Production (`false`) và tích hợp SSO/OIDC hoặc tài khoản phân quyền (`Viewer` cho người giám sát, `Admin` cho SRE).
  - Phân tách bề mặt truy cập rõ ràng:
    - **Chỉ expose ra người dùng cuối:** `dashboard` (`:8501`, bật WebSocket proxy) — bảo vệ bằng đăng nhập nội bộ / SSO.
    - **Không expose cổng `api` (`:8000`) ra ngoài** (vì `dashboard` gọi `http://api:8000` qua mạng `front` nội bộ). Nếu có hệ thống bên ngoài (HIS/LIS bệnh viện) cần gọi API dự báo, chỉ mở allowlist các route đọc cụ thể (`/forecasts/latest`, `/forecasts`, `/health`) kèm API Key/JWT/mTLS và **chặn tuyệt đối `/export.zip`, `/metrics`, `/demo/*`**.
    - **Nhóm vận hành & giám sát (chỉ qua VPN / SSO Admin):** `grafana`, `mlflow` (chỉ đọc cho giám sát), `mlflow-dev`, `prefect-server` (chỉ kỹ sư vận hành — vì Prefect UI có thể pause/trigger flow), `prometheus` (chỉ SRE).
  - Cập nhật đồng bộ:
    - `--allowed-hosts` của `mlflow` và `mlflow-dev` khớp domain ngoài.
    - `PREFECT_UI_API_URL` trỏ về URL HTTPS công khai của Prefect API.
    - `BLOODCAST_GRAFANA_URL`, `BLOODCAST_MLFLOW_URL`, `BLOODCAST_MLFLOW_DEV_URL`, `BLOODCAST_PREFECT_URL` khớp domain ngoài.

#### [P0-2] Hoàn thiện Hệ thống Cảnh báo (Alertmanager + Host/Container Monitoring)
- **Hiện trạng:** Prometheus có 5 rule nhưng không có Alertmanager; chưa giám sát tài nguyên host (CPU, RAM, Disk, OOM) và chưa báo lỗi tức thời khi một lượt `nightly` thất bại.
- **Cần hoàn thiện:**
  - Thêm `prom/alertmanager` (ghim digest) vào stack và khai báo `alerting.alertmanagers` trong `docker/prometheus/prometheus.yml`.
  - Cấu hình routing thông báo (Slack / Telegram / Email / PagerDuty):
    - `severity: critical` (`ApiDown`, `OpsStoreUnreadable`, `ForecastScoreCritical`, Host Disk > 85%, Container OOM/Restart loop) → báo ngay lập tức kèm chính sách repeat/escalation.
    - `severity: warning` (`NightlyRunMissing`, `ForecastScoreTooHigh`) → gửi kênh vận hành theo dõi.
  - Bổ sung `node-exporter` và `cAdvisor` vào Prometheus scrape config để giám sát đĩa, RAM/swap, CPU, restart count của từng container.
  - Bổ sung cảnh báo sớm khi lượt chạy đêm thất bại (ví dụ: Prefect webhook/automation khi flow `nightly` rơi vào trạng thái `Failed`/`Crashed`, hoặc xuất thêm metric Prometheus từ bảng `night_runs` khi trạng thái gần nhất là `failed` — hiện `NightlyRunMissing` ở chế độ `live` phải đợi 26 giờ mới kêu).

#### [P0-3] Bổ sung Build/Scan/Push cho `bloodcast-grafana` trong CI
> **Update 25/12/2026:** implemented in the workflows. A fixable CRITICAL or HIGH finding in the Grafana image blocks the release. See [ci-cd.md](ci-cd.md).

- **Hiện trạng:** `.github/workflows/docker.yml` chỉ build/scan/push `bloodcast`, chưa xử lý `docker/grafana/Dockerfile`. Compose cần build Grafana với plugin SQLite. ECS dùng image Grafana gốc.
- **Cần hoàn thiện:**
  - Thêm job build multi-arch (`amd64`, `arm64`) + Trivy scan (`CRITICAL,HIGH`) + push lên GHCR (`ghcr.io/<owner>/<repo>-grafana:<sha>` và `:main`) kèm manifest digest trong `.github/workflows/docker.yml`.
  - Đảm bảo Production triển khai 100% bằng `docker compose pull && docker compose up -d --no-build` với cả hai image đều ghim `@sha256:...`.

#### [P0-4] Tự động hóa Backup 3-2-1 & Diễn tập Restore
- **Hiện trạng:** Backup chạy tay qua `./demo backup`, lưu cùng ổ đĩa host (`data/backups/`).
- **Cần hoàn thiện:**
  - Tạo script/systemd timer chạy backup tự động hằng ngày (chọn khung giờ trống giữa `nightly` 20:00 và `trace-retention` 03:30, ví dụ `02:00` giờ địa phương) gọi đúng trình tự `quiesce → stop → bloodcast.ops.store backup → start → resume`.
  - Mã hóa bản backup (ví dụ `age` / `GPG` hoặc SSE-KMS) và đẩy tự động ra bộ lưu trữ off-site (Cloudflare R2 / S3 / NAS riêng biệt với máy chủ chính).
  - Thiết lập chính sách lưu giữ (ví dụ: 7 ngày gần nhất, 4 bản tuần, 12 bản tháng) và dọn bản cũ tự động.
  - Cảnh báo nếu job backup thất bại hoặc quá 26 giờ chưa có bản backup mới.
  - Lên lịch diễn tập kiểm tra khôi phục tự động (hàng tháng) trên môi trường staging bằng `bloodcast.ops.store verify` và `restore`.

#### [P0-5] Quản lý Secret & Tách biệt 3 môi trường (Dev / Staging / Production)
- **Hiện trạng:** File `.env`, `.env.demo`, `.env.staging` nằm dạng plain-text trên cùng một máy chủ.
- **Cần hoàn thiện:**
  - Tách tối thiểu **Production** ra máy chủ/VM (hoặc cluster/namespace) riêng biệt hoàn toàn với Staging và Dev.
  - Chuẩn hóa quản lý secret: dùng SOPS + `age`, HashiCorp Vault, hoặc Docker Secrets (`_FILE` pattern) thay vì chép `.env` thủ công; phân quyền `0600` cho mọi tệp cấu hình bí mật.
  - Đưa `docker-compose.prod.yml` (hoặc Helm chart / Compose override production riêng, tách hẳn khỏi `docker-compose.demo.yml`) vào repo để định nghĩa rõ cấu hình Production (`OPS_MODE=live`, tắt anonymous Grafana, bật TLS/proxy, bật resource limits, không có service `mlflow-dev` trên node Production nếu tách bàn làm việc ML ra server riêng).

---

### 5.2. Ưu tiên P1 — Tự động hóa CD, Hardening & Vận hành bền vững

#### [P1-1] Thiết kế Pipeline CD chuẩn (Staging → Approval → Production)
- **Mục tiêu:** Tự động hóa triển khai mà vẫn tuân thủ tuyệt đối **Release Gate** và không gây gián đoạn nửa chừng một đêm chạy `nightly`.
- **Luồng khuyến nghị:**
  1. **Build & Push (CI):** Merge vào `main` → `ci.yml` pass → `docker.yml` build + Trivy scan + push `bloodcast` và `bloodcast-grafana` lên GHCR, sinh 2 immutable digest.
  2. **Deploy Staging tự động:** Kéo 2 digest mới lên Staging → chạy smoke check (`tools/check_demo.py`) và kiểm thử `verify`.
  3. **Promote lên Production (Manual Approval trên GitHub Environments):**
     - Bước 1: Tự động chạy backup trước khi nâng cấp (pre-deploy snapshot).
     - Bước 2: Gọi `quiesce` chờ đêm đang chạy (nếu có) kết thúc sạch.
     - Bước 3: Cập nhật digest image + truyền `BLOODCAST_IMAGE_ID`, `BLOODCAST_DOCKER_SERVER` (và `BLOODCAST_RELEASE_NOTE` nếu PR có thay đổi YAML cấu hình/dữ liệu).
     - Bước 4: `docker compose pull && docker compose up -d --no-build`.
     - Bước 5: Kiểm tra healthcheck toàn bộ dịch vụ + chạy smoke check API/Grafana/MLflow split.
     - Bước 6: Bật lại lịch `schedule --resume`.
     - **Rollback tự động khi lỗi:** Nếu bước 4 hoặc 5 thất bại, kéo lại digest phiên bản trước + khôi phục backup nếu schema/state đã đổi.

#### [P1-2] Bổ sung Healthcheck, Resource Limits, Timezone & Container Hardening
- **Healthchecks còn thiếu:**
  - `dashboard`: `GET http://localhost:8501/_stcore/health`
  - `prometheus`: `GET http://localhost:9090/-/healthy`
  - `grafana`: `GET http://localhost:3000/api/health`
  - `scheduler` / `verifier`: kiểm tra tiến trình Python `bloodcast.flows` còn sống và kết nối được Prefect API.
- **Resource Limits (đề xuất khởi điểm cho 1 bệnh viện, tinh chỉnh sau khi đo thực tế):**
  - `scheduler` / `bootstrap`: `1–2 CPU`, `1.5–2 GiB RAM` (đủ cho train LightGBM/XGBoost/Ridge + cross-validation 5-fold với `OMP_NUM_THREADS=1`).
  - `verifier`: `1–2 CPU`, `1.5 GiB RAM` (chỉ tải cao khi kích hoạt `verify`).
  - `mlflow`, `mlflow-dev`, `prefect-server`: mỗi service `0.5–1 CPU`, `512 MiB–1 GiB RAM`.
  - `api`, `dashboard`: mỗi service `0.5–1 CPU`, `512 MiB RAM`.
  - `prometheus`, `grafana`: mỗi service `0.5 CPU`, `512 MiB RAM`.
  - Tổng khuyến nghị cho 1 VM Production gọn nhẹ: **4 vCPU, 8 GiB RAM, 80–100 GiB SSD** (có phân vùng riêng cho `/var/lib/docker` và backup).
- **Timezone (`TZ`):**
  - Đặt tường minh `TZ=Asia/Ho_Chi_Minh` (cho bệnh viện Việt Nam) hoặc `TZ=UTC` thống nhất cho `scheduler` và `prefect-server`, đồng bộ với `day_cutoff_local` (ví dụ `07:00`) và giờ cron `nightly` (`--cron "0 20 * * *"`).
- **Container & Host Hardening:**
  - Thêm `security_opt: ["no-new-privileges:true"]`, `cap_drop: ["ALL"]` cho tất cả container.
  - Bật `read_only: true` kèm `tmpfs: ["/tmp"]` cho các service stateless (`api`, `dashboard`, `grafana`).
  - Firewall host (UFW/nftables) mặc định chặn toàn bộ inbound trừ cổng Reverse Proxy (`443`) và SSH/VPN quản trị; lưu ý Docker tự chèn luật `iptables`, nên **luôn giữ bind `127.0.0.1`** cho mọi container port không phải reverse proxy.

#### [P1-3] Log tập trung (Centralized Logging)
- **Hiện trạng:** Docker `json-file` (`max-size: 50m`, `max-file: 10`), dễ mất khi recreate container.
- **Cần hoàn thiện:**
  - Triển khai **Promtail + Loki** (tích hợp thẳng làm datasource trong Grafana sẵn có) hoặc Vector/Fluent Bit.
  - Lưu ý mã nguồn `bloodcast.night` (`StepTimer` trong `src/bloodcast/ops/daily.py`) đã ghi sẵn log JSON có cấu trúc cho từng bước của mỗi đêm (`{"night": "...", "step": "ingest|score|alerts|gate_train|forecast|write", "seconds": ...}`) — DevOps có thể parse trực tiếp trên Loki để theo dõi độ trễ từng công đoạn.

#### [P1-4] Infrastructure as Code (IaC) & Bảo trì bản vá định kỳ
- Đóng gói cấu hình hạ tầng máy chủ (VM, firewall, disk mount, Docker daemon, systemd backup timer, reverse proxy) bằng **Terraform/OpenTofu + Ansible** để có thể dựng lại toàn bộ môi trường sạch trong < 30 phút.
- **Lịch vá lỗ hổng bảo mật hằng tháng (bắt buộc):** Do `docker/Dockerfile` cố ý **không** chạy `apt-get upgrade` nhằm bảo đảm tái lập byte-level, các bản vá Debian chỉ vào image khi cập nhật digest base image:
  - Hằng tháng chạy workflow kiểm tra digest mới của `python:3.12-slim-bookworm`, `grafana/grafana`, `prom/prometheus`, `alpine`, cập nhật `requirements.lock.txt` (khi cần nâng thư viện), chạy `tools/lock_hashes.py`, qua full CI + Trivy scan + staging rehearsal rồi mới phát hành.

#### [P1-5] Cân nhắc nâng cấp Storage Backend (khi có nhu cầu scale/HA)
- Với quy mô 1 bệnh viện (1 đêm chạy/ngày, vài chục người xem dashboard), SQLite cho Ops Store và local/R2 artifacts cho MLflow là đơn giản và đủ tin cậy.
- Nếu cần nhiều kỹ sư ML truy cập đồng thời hoặc yêu cầu HA cho tầng điều phối:
  - **MLflow & Prefect** đã hỗ trợ gốc **PostgreSQL** (`--backend-store-uri postgresql+psycopg2://...` và `PREFECT_API_DATABASE_CONNECTION_URL=postgresql+asyncpg://...`, lưu ý `asyncpg` đã có sẵn trong `requirements.lock.txt`). Nên tách 3 database riêng (`mlflow_prod`, `mlflow_dev`, `prefect`) và dùng MinIO/R2 cho MLflow artifacts.
  - **Ops Store (`/ops/*.db`)** hiện viết trực tiếp bằng `sqlite3` và Grafana truy vấn trực tiếp qua `frser-sqlite-datasource` — giữ nguyên SQLite trên block storage cục bộ trừ khi team backend/ML quyết định refactor sang PostgreSQL.

---

### 5.3. Ưu tiên P2 — Chuẩn bị triển khai thực tế tại Bệnh viện (Hospital On-Prem / Private)

Khi đưa hệ thống từ dữ liệu công khai Zenodo sang dữ liệu thật của bệnh viện (`configs/templates/real_log.example.yaml`, `configs/templates/real_ops.example.yaml`), DevOps cần hoàn thiện thêm:

1. **Đường ống thu nạp dữ liệu hằng ngày (Daily Data Drop / ETL):**
   - Dữ liệu bệnh viện phải tuân thủ **Data Contract v0.3** (`src/bloodcast/hospital.py`): nhật ký cấp phát theo dòng đã **ẩn danh tại nguồn** (không chứa họ tên, mã bệnh nhân, số hồ sơ bệnh án), có khai báo `day_cutoff_local` (ví dụ `07:00`), `coverage_start`, `coverage_end`, `row_unit`, `has_abo`, `has_returns`.
   - Nếu bệnh viện chỉ có **bảng tổng theo ngày**, dùng contract 0.4 trong cùng tệp (`read_daily`): mỗi dòng một ngày, khai báo số xuất hay số ròng, giờ chốt ngày (được ghi `unknown` khi chưa xác nhận), khoảng ngày và mọi cột. Ngày không có dòng là không biết, không phải 0.
   - Thiết kế cơ chế tự động xuất file CSV từ hệ thống HIS/ngân hàng máu sau giờ chốt ngày nghiệp vụ → truyền qua kênh mã hóa nội bộ (SFTP/internal MinIO/mount chỉ đọc) → xác thực checksum & chạy kiểm tra contract trước giờ `nightly` (`20:00`).
2. **Triển khai On-Premise / Air-gapped:**
   - Toàn bộ `ops-data`, `mlflow-data`, `backups`, dữ liệu nguồn bệnh viện và bản xuất `/export.zip` **tuyệt đối nằm trong mạng nội bộ bệnh viện**, không đồng bộ lên Cloudflare R2 công cộng hay cloud bên ngoài.
   - Sử dụng Container Registry nội bộ (Harbor / GitLab Registry / mirror nội bộ) để lưu image `bloodcast`, `bloodcast-grafana`, `prometheus`, `alertmanager`. Mọi container đã tắt telemetry và không cần kết nối internet lúc runtime (Grafana đã nhúng sẵn plugin SQLite vào image).
3. **Phối hợp tháo gỡ ràng buộc `privacy.py` cho Docker nội bộ:**
   - Như đã lưu ý ở Mục 3.6, `src/bloodcast/privacy.py` hiện từ chối `BLOODCAST_STORE_DIR=/ops` và `MLFLOW_TRACKING_URI=http://mlflow:5000` khi chạy nguồn riêng tư. Cần chốt phương án kỹ thuật với team ML/Backend trước khi dựng stack Docker bệnh viện.

---

## 6. Sổ tay tiếp nhận nhanh cho DevOps

### 6.1. Dựng nhanh môi trường để khảo sát hệ thống
Yêu cầu: Linux (amd64 hoặc arm64), Docker + Compose v2, Python 3.12, kết nối mạng lần đầu (để tải Zenodo 83 KB và build image).

```bash
# 1. Kích hoạt git hook chống lộ dữ liệu/secret ngay sau khi clone
git config core.hooksPath .githooks

# 2. Chạy bộ kiểm thử tự động (chỉ dùng dữ liệu giả)
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
.venv/bin/python -m pytest -q

# 3. Dựng bản diễn tập 2018 (staging) riêng biệt, không ảnh hưởng Production
./demo staging up
./demo staging status
./demo staging open       # xem địa chỉ các giao diện trên 127.0.0.1

# 4. Thử các thao tác vận hành SRE chuẩn trên staging
./demo staging backup
./demo staging verify
./demo staging pause "dien tap bao tri" "devops"
./demo staging resume "devops"
./demo staging down
```

### 6.2. Triển khai bằng `docker-compose.yml` gốc (không dùng lớp phủ demo)
```bash
cp .env.example .env
# Chỉnh .env: đặt GRAFANA_ADMIN_PASSWORD, OPS_CONFIG, BLOODCAST_STORE_NAME, BLOODCAST_IMAGE, OPS_MODE (live chỉ khi nguồn có số mới mỗi ngày; Zenodo: replay)

docker compose --project-name bloodcast-prod up -d --no-build
docker compose --project-name bloodcast-prod exec scheduler python -m bloodcast.flows status
```

### 6.3. Bản đồ tệp nguồn quan trọng cần đọc trước

| Chủ đề | Tệp trong repository |
|---|---|
| Kiến trúc Compose gốc & Demo overlay | `docker-compose.yml`, `docker-compose.demo.yml`, `docker/compose.presenter.yml`, `.env.example` |
| Build Image & Dependency Lock | `docker/Dockerfile`, `docker/grafana/Dockerfile`, `docker/grafana/entrypoint.sh`, `.dockerignore`, `requirements.lock.txt`, `tools/lock_hashes.py` |
| CI/CD & Bảo mật Git | `.github/workflows/ci.yml`, `.github/workflows/docker.yml`, `.githooks/pre-commit`, `tools/check_privacy.py`, `src/bloodcast/privacy.py` |
| Giám sát & Cảnh báo | `docker/prometheus/prometheus.yml`, `docker/prometheus/alerts.yml`, `docker/prometheus/tests/alerts_test.yml`, `docker/grafana/provisioning/`, `docker/grafana/generate_operations.py` |
| Điều phối, Lưu trữ, Backup, API | `src/bloodcast/flows.py`, `src/bloodcast/ops/store.py`, `src/bloodcast/api.py`, `src/bloodcast/dashboard.py`, `demo` |
| Cấu hình mẫu & Bệnh viện | `configs/public/ops_zenodo_prod2019.yaml`, `configs/public/ops_zenodo_rehearsal2018.yaml`, `configs/templates/real_ops.example.yaml`, `configs/templates/real_log.example.yaml`, `.dvc/config` |
| Kiểm thử vận hành & Tái lập | `tools/check_demo.py`, `tools/verify_production.py`, `tools/make_bundle.py`, `docs/van-hanh.md`, `docs/tai-lap.md`, `docs/kiem-tra-man-hinh.md` |

---

## 7. Danh sách quyết định cần chốt giữa DevOps & Team Dự án trước khi triển khai

Để tránh làm lại, kỹ sư DevOps và chủ dự án/team ML nên thống nhất 7 câu hỏi sau ngay trong buổi kick-off bàn giao:

1. **Hạ tầng đích:** Bản trên AWS đã chốt: Amazon ECS, một máy EC2 cho dịch vụ 24/7, Fargate cho `nightly`, RDS PostgreSQL ([ke-hoach-aws-ecs.md](ke-hoach-aws-ecs.md)). Bản chạy tại bệnh viện (on-premise) chưa chốt: VM Docker Compose hay Kubernetes?
2. **Phạm vi dữ liệu giai đoạn 1:** Triển khai hệ thống chạy live cho dữ liệu công khai/cloud trước, hay triển khai trực tiếp on-premise trong mạng bệnh viện?
3. **Phương thức truy cập & Xác thực:** Dùng SSO của đơn vị (OIDC/SAML/LDAP), Cloudflare Access, hay VPN nội bộ + Basic Auth? Nhóm người dùng nào được vào Dashboard, Grafana, MLflow, Prefect?
4. **Kênh nhận cảnh báo trực (On-call):** Alertmanager gửi về kênh nào (Telegram / Slack / Microsoft Teams / Email / PagerDuty) và SLA phản hồi cho `critical` vs `warning`?
5. **Mục tiêu RPO / RTO & Lưu trữ Backup:** Giữ backup bao nhiêu ngày, đích off-site là đâu (Cloudflare R2, S3 hay NAS nội bộ bệnh viện), khóa mã hóa backup do ai giữ?
6. **Backend Database cho MLflow & Prefect:** Giữ SQLite (đơn giản, backup đồng nhất qua `bloodcast.ops.store`) hay chuyển MLflow/Prefect sang PostgreSQL ngay ở bước hoàn thiện này?
7. **Kịch bản dữ liệu bệnh viện trong Docker:** Thống nhất phương án điều chỉnh `src/bloodcast/privacy.py` (cho phép MLflow HTTP nội bộ và đường dẫn `/ops` khi chạy on-prem) và cấu hình `CANDIDATE_CATALOG` động theo `OPS_CONFIG`.
