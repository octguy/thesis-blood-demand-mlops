# Một image cho mọi dịch vụ (MLflow, Prefect, scheduler, API, dashboard): cùng phiên bản thư viện ở mọi nơi.
FROM python:3.12-slim-bookworm AS os-patches

# CI chạy lại stage này mỗi lần build để lấy bản vá mới nhất từ Debian.
RUN apt-get -o APT::Update::Error-Mode=any update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

FROM os-patches

# Tắt mọi gửi thống kê sử dụng ra ngoài (MLflow, Prefect; Streamlit tắt bằng tham số lúc chạy).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    MLFLOW_DISABLE_TELEMETRY=true \
    DO_NOT_TRACK=1 \
    PREFECT_SERVER_ANALYTICS_ENABLED=false

WORKDIR /app
COPY requirements.lock.txt docker/requirements.services.txt ./
RUN pip install -r requirements.lock.txt -r requirements.services.txt && pip check

COPY pyproject.toml ./
COPY src ./src
COPY configs ./configs
RUN pip install --no-deps . \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /ops /mlflow /app/data/external \
    && chown -R app:app /ops /mlflow /app

USER app
