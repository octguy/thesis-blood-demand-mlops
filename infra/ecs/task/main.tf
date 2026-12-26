# Nội dung hai task ECS. Module này không dùng provider nào nên tính và kiểm tra được khi offline (tests/test_aws_ecs.py).
#   service: chạy 24/7 trên máy EC2: MLflow, API, dashboard, Prometheus, Grafana
#   nightly: chạy trên Fargate rồi thoát: một đêm, nạp lịch sử, hoặc một lệnh vận hành (bloodcast.cloud)

terraform {
  required_version = ">= 1.11"
}

variable "app_image" { type = string }
variable "release_note" { type = string }
variable "region" { type = string }
variable "log_group" { type = string }
variable "bucket" { type = string }
variable "db_host" { type = string }
variable "host_ip" {
  description = "Địa chỉ nội bộ cố định của máy EC2"
  type        = string
}
variable "secrets" {
  description = "ARN tham số SSM: ba mật khẩu writer, reader, grafana và khóa của Cloudflare Tunnel"
  type        = object({ writer = string, reader = string, grafana = string, tunnel = string })
}
variable "address" {
  description = "Tên miền của trang công khai; để trống thì không có"
  type        = string
}

locals {
  config = "configs/public/ops_zenodo_prod2019.yaml"
  # Tên kho và năm lấy từ chính tệp cấu hình, không gõ lại bằng tay.
  ops   = yamldecode(file("${path.module}/../../../${local.config}"))
  store = local.ops.store_name

  # Image gốc, ghim digest (danh sách manifest: chạy được cả arm64 và amd64). Cùng digest với docker-compose.yml và
  # docker/grafana/Dockerfile. Grafana ở đây không cần plugin SQLite nên không cần image tự dựng.
  prometheus_image = "prom/prometheus:v2.55.1@sha256:2659f4c2ebb718e7695cb9b25ffa7d6be64db013daba13e05c875451cf51b0d3"
  tunnel_image     = "cloudflare/cloudflared:2026.12.2@sha256:1984c699f48667554b8249e4f4953bf3d217ec20a9f6974a3770fb79712087e4"
  navbar_image     = "nginx:1.30-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce"
  grafana_image    = "grafana/grafana:12.4.18@sha256:89a5cff883122647a8e6bedd628d747264cc657c0bdedc04e9e281388bff8dcc"

  # Cổng trên máy EC2. Container gọi nhau qua địa chỉ của máy và cổng đã mở: IP của container đổi sau khi khởi động lại,
  # địa chỉ này thì không. Fargate cũng gọi MLflow ở đây.
  host_ports = { mlflow = 5000, api = 8000, prometheus = 9090, grafana = 3300, dashboard = 8501, navbar = 8500 }

  # Cổng trên máy người xem sau khi chuyển tiếp qua SSM. MLflow dùng 15000 vì macOS thường chiếm 5000.
  ports = { grafana = 3300, dashboard = 8501, mlflow = 15000 }
  links_env = {
    BLOODCAST_MLFLOW_URL  = var.address != "" ? "https://${var.address}/mlflow" : "http://127.0.0.1:${local.ports.mlflow}"
    BLOODCAST_GRAFANA_URL = var.address != "" ? "https://${var.address}/grafana" : "http://127.0.0.1:${local.ports.grafana}"
  }

  # Ở trang công khai, Grafana nằm dưới /grafana/ và không hỏi lại mật khẩu: Cloudflare đã bắt đăng nhập, và cổng chung chỉ
  # cho xem. Cổng riêng của Grafana trên máy vẫn chỉ tới được qua SSM.
  grafana_web_env = { for k, v in {
    GF_AUTH_ANONYMOUS_ENABLED     = tostring(var.address != "")
    GF_AUTH_ANONYMOUS_ORG_ROLE    = "Viewer"
    GF_SERVER_ROOT_URL            = "https://${var.address}/grafana/"
    GF_SERVER_SERVE_FROM_SUB_PATH = "true"
    GF_LIVE_MAX_CONNECTIONS       = "0"
  } : k => v if var.address != "" || k == "GF_AUTH_ANONYMOUS_ENABLED" }

  # Địa chỉ database không chứa mật khẩu: libpq đọc PGPASSWORD, do ECS đưa vào từ SSM. `require`: luôn mã hóa đường truyền.
  db_env  = { PGSSLMODE = "require" }
  app_env = { OPS_CONFIG = local.config, BLOODCAST_TRACE_PUBLIC = "1" }
  backend = "postgresql+psycopg://bloodcast@${var.db_host}:5432/bloodcast"
  read_env = merge(local.app_env, local.db_env, local.links_env, {
    BLOODCAST_STORE_URL = "postgresql://bloodcast_reader@${var.db_host}:5432/bloodcast"
  })

  probe = "import urllib.request; urllib.request.urlopen('%s')"

  # reserve: phần RAM ECS giữ chỗ. limit: mức trần, vượt là container bị dừng.
  pages = {
    # Chạy một lần rồi thoát: chép cấu hình Prometheus, Grafana và thanh điều hướng của đúng commit này sang volume dùng chung.
    config = {
      reserve = 32, limit = 128, once = true
      command = ["sh", "docker/grafana/aws/render.sh", "/config"]
      env     = merge(local.links_env, { BLOODCAST_PERIOD_START = local.ops.simulation.start, BLOODCAST_PERIOD_END = local.ops.simulation.end })
      mounts  = { config = ["/config", false] }
    }
    mlflow = {
      reserve = 512, limit = 1024
      # Một tiến trình là đủ cho vài người xem; mặc định là bốn và dùng hơn 1 GB.
      command = ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", "--workers", "1",
        "--backend-store-uri", local.backend, "--artifacts-destination", "s3://${var.bucket}/mlflow/artifacts",
      "--allowed-hosts", "localhost:5000,${var.host_ip}:5000,localhost:${local.ports.mlflow},127.0.0.1:${local.ports.mlflow}"]
      env     = merge(local.db_env, { MLFLOW_SERVER_ENABLE_JOB_EXECUTION = "false", AWS_DEFAULT_REGION = var.region })
      secrets = { PGPASSWORD = var.secrets.writer }
      port    = 5000
      health  = "http://localhost:5000/health"
    }
    api = {
      reserve = 160, limit = 512
      command = ["uvicorn", "bloodcast.api:app", "--host", "0.0.0.0", "--port", "8000"]
      env     = local.read_env
      secrets = { PGPASSWORD = var.secrets.reader }
      port    = 8000
      # Không dùng /health: database bảo trì vài phút thì /health báo lỗi, và ECS sẽ thay cả task một cách vô ích.
      health = "http://localhost:8000/openapi.json"
    }
    dashboard = {
      reserve = 160, limit = 512
      command = ["streamlit", "run", "src/bloodcast/dashboard.py", "--server.address", "0.0.0.0", "--server.port", "8501",
      "--server.headless", "true", "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal"]
      env      = merge(local.app_env, local.links_env, { BLOODCAST_API_URL = "http://api:8000" })
      port     = 8501
      after    = { api = "START" }
      calls    = ["api"]
      optional = true
    }
    prometheus = {
      reserve = 128, limit = 384
      image   = local.prometheus_image
      command = ["--config.file=/config/prometheus/prometheus.yml", "--storage.tsdb.path=/prometheus",
      "--storage.tsdb.retention.time=90d", "--storage.tsdb.retention.size=2GB"]
      env      = {}
      mounts   = { config = ["/config", true], prometheus-data = ["/prometheus", false] }
      port     = 9090
      after    = { config = "SUCCESS" }
      calls    = ["api"]
      optional = true
    }
    grafana = {
      reserve = 160, limit = 512
      image   = local.grafana_image
      env = merge(local.grafana_web_env, {
        BLOODCAST_DB_HOST                         = var.db_host
        BLOODCAST_DB_SSLMODE                      = "require"
        GF_PATHS_PROVISIONING                     = "/config/provisioning"
        GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH = "/config/dashboards/operations.json"
        GF_ANALYTICS_REPORTING_ENABLED            = "false"
        GF_ANALYTICS_CHECK_FOR_UPDATES            = "false"
        GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES     = "false"
        GF_PLUGINS_PREINSTALL_DISABLED            = "true"
        GF_DATE_FORMATS_USE_BROWSER_LOCALE        = "false"
        GF_DATE_FORMATS_FULL_DATE                 = "YYYY-MM-DD HH:mm:ss"
        GF_DATE_FORMATS_INTERVAL_DAY              = "D MMM"
        GF_DATE_FORMATS_INTERVAL_MONTH            = "MMM YYYY"
      })
      secrets  = { GF_SECURITY_ADMIN_PASSWORD = var.secrets.grafana, BLOODCAST_READER_PASSWORD = var.secrets.reader }
      mounts   = { config = ["/config", true], grafana-data = ["/var/lib/grafana", false] }
      port     = 3000
      after    = { config = "SUCCESS" }
      calls    = ["prometheus"]
      optional = true
    }
  }

  # Cổng chung chỉ đọc: thanh điều hướng, trang dự báo, Grafana, MLflow. Là thứ duy nhất Tunnel dẫn tới.
  navbar = {
    reserve = 24, limit = 128
    image   = local.navbar_image
    env = {
      NGINX_ENVSUBST_FILTER       = "^BLOODCAST_BAR_"
      NGINX_ENVSUBST_TEMPLATE_DIR = "/config/navbar/templates"
      BLOODCAST_BAR_FORECAST      = "${var.host_ip}:${local.host_ports.dashboard}"
      BLOODCAST_BAR_GRAFANA       = "${var.host_ip}:${local.host_ports.grafana}"
      BLOODCAST_BAR_MLFLOW        = "${var.host_ip}:${local.host_ports.mlflow}"
      BLOODCAST_BAR_MLFLOW_DEV    = ""
      BLOODCAST_BAR_DASHBOARD     = "bloodcast-operations"
      BLOODCAST_BAR_MODEL         = local.ops.registered_model
      BLOODCAST_BAR_DECISIONS     = "${local.ops.experiment}-production"
      BLOODCAST_BAR_CREDIT        = ""
      BLOODCAST_BAR_RUNS          = "[]"
    }
    mounts   = { config = ["/config", true] }
    port     = 8080
    after    = { config = "SUCCESS" }
    optional = true
  }

  # Tự nối ra Cloudflare rồi nhận yêu cầu qua đường đó, nên máy không mở cổng nào. Chỉ nhận người đã qua Cloudflare Access.
  # http2: một cổng TCP (7844) là đủ, không cần UDP.
  tunnel = {
    reserve  = 32, limit = 128
    image    = local.tunnel_image
    command  = ["tunnel", "run"]
    env      = { NO_AUTOUPDATE = "true", TUNNEL_TRANSPORT_PROTOCOL = "http2" }
    secrets  = { TUNNEL_TOKEN = var.secrets.tunnel }
    optional = true
  }
  service = merge(local.pages, { for k, v in { navbar = local.navbar, tunnel = local.tunnel } : k => v if var.address != "" })

  nightly = {
    limit   = 2048
    command = ["python", "-m", "bloodcast.cloud", "night"]
    env = merge(local.app_env, local.db_env, {
      BLOODCAST_STORE_URL           = "postgresql://bloodcast@${var.db_host}:5432/bloodcast"
      MLFLOW_BACKEND_STORE_URI      = local.backend
      MLFLOW_TRACKING_URI           = "http://${var.host_ip}:5000"
      BLOODCAST_FILES               = "s3://${var.bucket}"
      BLOODCAST_IMAGE_ID            = split("@", var.app_image)[1]
      BLOODCAST_RELEASE_NOTE        = var.release_note
      AWS_DEFAULT_REGION            = var.region
      PREFECT_HOME                  = "/tmp/prefect"
      PREFECT_LOGGING_EXTRA_LOGGERS = "bloodcast"
    })
    secrets = { PGPASSWORD = var.secrets.writer, BLOODCAST_READER_PASSWORD = var.secrets.reader }
  }

  containers = { for group, all in { service = local.service, nightly = { nightly = local.nightly } } : group => [for name, s in all : merge(
    {
      name              = name
      image             = try(s.image, var.app_image)
      essential         = !try(s.once, false) && !try(s.optional, false)
      memory            = s.limit
      memoryReservation = try(s.reserve, s.limit)
      environment       = [for k, v in s.env : { name = k, value = v }]
      secrets           = [for k, v in try(s.secrets, {}) : { name = k, valueFrom = v }]
      mountPoints       = [for v, m in try(s.mounts, {}) : { sourceVolume = v, containerPath = m[0], readOnly = m[1] }]
      portMappings      = [for p in try([s.port], []) : { containerPort = p, hostPort = local.host_ports[name], protocol = "tcp" }]
      dependsOn         = [for c, condition in try(s.after, {}) : { containerName = c, condition = condition }]
      stopTimeout       = 60
      # non-blocking: CloudWatch chậm hay lỗi thì mất vài dòng nhật ký chứ không treo ứng dụng.
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = var.log_group
          awslogs-region        = var.region
          awslogs-stream-prefix = group
          mode                  = "non-blocking"
          max-buffer-size       = "4m"
        }
      }
    },
    length(try(s.calls, [])) == 0 ? {} : { extraHosts = [for c in s.calls : { hostname = c, ipAddress = var.host_ip }] },
    # Container của task 24/7 lỗi thì khởi động lại tại chỗ, không thay cả task. Đêm lỗi thì KHÔNG tự chạy lại: có cảnh báo.
    group == "nightly" || try(s.once, false) ? {} : { restartPolicy = { enabled = true, restartAttemptPeriod = 60 } },
    try({ command = s.command }, {}),
    try({ healthCheck = {
      command = ["CMD", "python", "-c", format(local.probe, s.health)], interval = 15, timeout = 10, retries = 10, startPeriod = 300
    } }, {}),
  )] }
}

output "containers" { value = local.containers }
output "volumes" { value = ["config", "prometheus-data", "grafana-data"] }
output "store" { value = local.store }
output "ports" { value = local.ports }
output "host_ports" { value = local.host_ports }
