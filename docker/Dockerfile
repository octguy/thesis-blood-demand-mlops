# Một image cho mọi dịch vụ (MLflow, Prefect, scheduler, API, dashboard): cùng phiên bản thư viện ở mọi nơi.
# Tách cài thư viện Python (deps) khỏi runtime để CI giữ cache pip install mà vẫn luôn lấy bản vá OS mới nhất.
FROM python:3.12-slim-bookworm AS deps

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN python -m venv /opt/venv

WORKDIR /app
COPY requirements.lock.txt docker/requirements.services.txt ./
RUN pip install -r requirements.lock.txt -r requirements.services.txt && pip check

FROM python:3.12-slim-bookworm AS runtime

# CI chạy lại toàn bộ stage cuối này (--no-cache-filter runtime) để luôn lấy bản vá mới nhất từ Debian
# mà không bị cache của stage sau khôi phục lớp OS cũ.
RUN apt-get -o APT::Update::Error-Mode=any update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends libgomp1 \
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
    PREFECT_UI_STATIC_DIRECTORY=/tmp/prefect-ui

COPY --from=deps /opt/venv /opt/venv

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY configs ./configs
COPY reports/zenodo_selection.csv reports/zenodo_policy_comparison.csv ./reports/
COPY tools/init_demo_env.py ./tools/init_demo_env.py
RUN pip install --no-deps . \
    && pip check \
    && python -c "import lightgbm, xgboost" \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /ops /mlflow /app/data/external \
    && chown -R app:app /ops /mlflow /app

ARG BLOODCAST_SOURCE_REVISION
ENV BLOODCAST_SOURCE_REVISION=$BLOODCAST_SOURCE_REVISION

USER app
