# Một image cho mọi dịch vụ (MLflow, Prefect, scheduler, API, dashboard): cùng phiên bản thư viện ở mọi nơi.
# Image gốc ghim theo digest của danh sách manifest (dùng được cho cả amd64 và arm64) và thư viện cài bằng
# requirements.lock.txt kèm hash, nên cùng commit dựng ra cùng nội dung Python và hệ điều hành.
# Đánh đổi: không còn `apt-get upgrade`, nên bản vá bảo mật Debian chỉ vào khi đổi digest (kiểm tra mỗi tháng,
# lấy digest mới bằng `docker buildx imagetools inspect python:3.12-slim-bookworm`).
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS deps

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN python -m venv /opt/venv

WORKDIR /app
# Khóa có hash cho mọi gói, kể cả prefect và streamlit: pip từ chối tệp không khớp hash hoặc gói không có trong khóa.
COPY requirements.lock.txt ./
RUN pip install --require-hashes --no-deps -r requirements.lock.txt && pip check

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS runtime

# Chỉ thêm libgomp1 (LightGBM và XGBoost cần) và git (bộ kiểm tra độc lập tra commit của bản phát hành). Không nâng cấp các gói hệ điều hành khác.
RUN apt-get -o APT::Update::Error-Mode=any update \
    && apt-get install -y --no-install-recommends libgomp1 git \
    && rm -rf /var/lib/apt/lists/*

# Tắt mọi gửi thống kê sử dụng ra ngoài (MLflow, Prefect; Streamlit tắt bằng tham số lúc chạy).
ENV VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    MLFLOW_DISABLE_TELEMETRY=true \
    DO_NOT_TRACK=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    PREFECT_SERVER_ANALYTICS_ENABLED=false \
    PREFECT_SERVER_EPHEMERAL_STARTUP_TIMEOUT_SECONDS=120 \
    PREFECT_UI_STATIC_DIRECTORY=/tmp/prefect-ui

COPY --from=deps /opt/venv /opt/venv

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY configs ./configs
COPY reports/thesis_study/basis/verdicts.yaml ./reports/thesis_study/basis/
COPY reports/thesis_study/4_selected_thresholds.yaml ./reports/thesis_study/
COPY tools/init_demo_env.py tools/check_demo.py tools/track_zenodo.py tools/run_development_studies.py \
     tools/verify_production.py tools/reproduce_run.py tools/evaluate_production.py tools/make_bundle.py \
     tools/compare_servers.py tools/restore_night.py ./tools/
# Cấu hình Prometheus, Grafana và thanh điều hướng: trên AWS (infra/ecs) một container chép chúng từ đây sang ba image gốc.
COPY docker/prometheus/prometheus.yml docker/prometheus/alerts.yml ./docker/prometheus/
COPY docker/grafana ./docker/grafana
COPY docker/navbar ./docker/navbar
# Nghiên cứu 2018 (tools/run_development_studies.py) cần các script chọn biến; không đưa notebook .ipynb vào image.
COPY notebooks/freeze_predictors.py notebooks/_fit_tracking.py notebooks/_selection_core.py \
     notebooks/_selection_study.py notebooks/_study_sources.py notebooks/_recovered.py \
     notebooks/06_retrain_schedule.py notebooks/07_calibration.py notebooks/08_alert_thresholds.py \
     notebooks/09_threshold_variants.py notebooks/10_decision_hindsight.py ./notebooks/
# Giữ lại đúng tệp wheel đã cài: ./demo seal đưa nó vào gói bằng chứng.
RUN pip wheel --no-deps -w dist . \
    && pip install --no-deps dist/bloodcast-*.whl \
    && pip check \
    && python -c "import lightgbm, xgboost" \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /ops /mlflow /config /app/data/external \
    && chown -R app:app /ops /mlflow /config /app

ARG BLOODCAST_SOURCE_REVISION
ENV BLOODCAST_SOURCE_REVISION=$BLOODCAST_SOURCE_REVISION

USER app
