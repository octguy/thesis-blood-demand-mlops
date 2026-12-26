# Các container của một task ECS, dựng theo docker-compose.yml. Module này không dùng provider nào nên tính và kiểm tra
# được khi offline (tests/test_aws_ecs.py so từng container với Compose). Tài nguyên AWS nằm ở thư mục cha.

terraform {
  required_version = ">= 1.9"
}

variable "run" {
  description = "Tên cấu hình: prod2019 (bản demo) hoặc rehearsal2018 (diễn tập)"
  type        = string
}
variable "release" {
  description = "SHA đầy đủ của commit đã đóng gói"
  type        = string
}
variable "app_image" { type = string }
variable "grafana_image" {
  description = "Để trống: không chạy Grafana"
  type        = string
  default     = ""
}
variable "seconds_per_night" { type = number }
variable "release_note" { type = string }
variable "region" { type = string }
variable "log_group" { type = string }
variable "grafana_password_arn" {
  type    = string
  default = ""
}

locals {
  grafana = var.grafana_image != ""

  config = "configs/public/ops_zenodo_${var.run}.yaml"
  # Tên kho và năm phát lại lấy từ chính tệp cấu hình, không gõ lại bằng tay.
  ops   = yamldecode(file("${path.module}/../../../${local.config}"))
  store = local.ops.store_name

  root    = "/srv/bloodcast"
  state   = "${local.root}/state/${local.store}"
  release = "${local.root}/releases/${var.release}"
  # Cùng digest với docker-compose.yml.
  prometheus_image = "prom/prometheus:v2.55.1@sha256:2659f4c2ebb718e7695cb9b25ffa7d6be64db013daba13e05c875451cf51b0d3"

  # Đường dẫn trên máy EC2. Mỗi năm phát lại có thư mục trạng thái riêng nên diễn tập không đụng bản demo.
  volumes = { for name, path in local.all_volumes : name => path if local.grafana || !contains(["grafana-data", "provisioning", "dashboards"], name) }
  all_volumes = {
    ops             = "${local.state}/ops"
    mlflow          = "${local.state}/mlflow"
    prefect         = "${local.state}/prefect"
    prometheus-data = "${local.state}/prometheus"
    grafana-data    = "${local.state}/grafana"
    zenodo          = "${local.root}/zenodo"
    release-git     = "${local.release}/release.git"
    prometheus-conf = "${local.release}/app/docker/prometheus"
    provisioning    = "${local.release}/app/docker/grafana/provisioning"
    dashboards      = "${local.release}/app/docker/grafana/dashboards"
  }

  # Container gọi nhau bằng tên như trong Compose, nhưng tên trỏ về địa chỉ cố định của máy trên mạng bridge, rồi qua cổng
  # đã mở trên máy. IP của container đổi sau khi khởi động lại; địa chỉ này thì không. Không dùng `links` của Docker: đã lỗi
  # thời và sẽ bị gỡ ở Docker 30. `bloodcast-host install` kiểm tra địa chỉ này trước khi chạy ứng dụng.
  gateway = "172.17.0.1"
  # Cổng trên máy EC2. Dịch vụ được container khác gọi phải giữ đúng số cổng trong địa chỉ mà chúng gọi.
  host_ports = merge(local.grafana ? { grafana = 3300 } : {}, { mlflow = 5000, prefect-server = 4200, api = 8000, prometheus = 9090, dashboard = 8501 })

  # Cổng trên máy người xem sau khi chuyển tiếp qua SSM, dùng cho các liên kết mà trình duyệt mở.
  # MLflow dùng 15000 vì macOS thường chiếm 5000.
  ports = merge(local.grafana ? { grafana = 3300 } : {}, { mlflow = 15000, prefect = 4200, dashboard = 8501 })
  links_env = {
    BLOODCAST_MLFLOW_URL     = "http://127.0.0.1:${local.ports.mlflow}"
    BLOODCAST_PREFECT_URL    = "http://127.0.0.1:${local.ports.prefect}"
    BLOODCAST_GRAFANA_URL    = local.grafana ? "http://127.0.0.1:${local.ports.grafana}" : "" # rỗng thì web ẩn liên kết
    BLOODCAST_MLFLOW_DEV_URL = ""                                                             # không chạy bàn làm việc ML
  }

  app_env = {
    BLOODCAST_STORE_DIR    = "/ops"
    OPS_CONFIG             = local.config
    BLOODCAST_TRACE_PUBLIC = "1"
  }
  flow_env = merge(local.app_env, {
    MLFLOW_TRACKING_URI = "http://mlflow:5000"
    PREFECT_API_URL     = "http://prefect-server:4200/api"
  })
  write_env = merge(local.flow_env, {
    BLOODCAST_IMAGE_ID            = split("@", var.app_image)[1]
    BLOODCAST_RELEASE_NOTE        = var.release_note
    PREFECT_LOGGING_EXTRA_LOGGERS = "bloodcast"
  })

  probe = "import urllib.request; urllib.request.urlopen('%s')"

  # reserve: phần RAM ECS giữ chỗ (tổng phải vừa máy 8 GB). limit: mức trần, vượt là container bị dừng.
  # Mới đo ở máy cá nhân với dữ liệu bịa (KIEM-CHUNG.md), CHƯA ĐO trên AWS; chỉnh khi diễn tập 2018.
  services = {
    mlflow = {
      reserve = 1024, limit = 2048
      command = ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000",
        "--backend-store-uri", "sqlite:////mlflow/mlflow.db", "--artifacts-destination", "/mlflow/artifacts",
      "--allowed-hosts", "mlflow:5000,localhost:5000,localhost:${local.ports.mlflow},127.0.0.1:${local.ports.mlflow}"]
      # MLflow tự bật 8 tiến trình chạy việc nền cho GenAI, hệ thống không dùng. Để nguyên thì vừa bật đã chạm trần 2 GiB.
      env    = { MLFLOW_SERVER_ENABLE_JOB_EXECUTION = "false" }
      mounts = { mlflow = ["/mlflow", false] }
      port   = 5000
      health = "http://localhost:5000/health"
    }
    prefect-server = {
      reserve = 512, limit = 1024
      command = ["prefect", "server", "start", "--host", "0.0.0.0", "--port", "4200"]
      env = {
        PREFECT_HOME                               = "/ops/prefect"
        PREFECT_UI_API_URL                         = "http://127.0.0.1:${local.ports.prefect}/api"
        PREFECT_SERVER_UI_SHOW_PROMOTIONAL_CONTENT = "false"
      }
      mounts = { prefect = ["/ops", false] }
      port   = 4200
      health = "http://localhost:4200/api/health"
    }
    # Chạy một lần rồi thoát. Đã có trạng thái thì thoát ngay, nên an toàn mỗi khi task được thay.
    bootstrap = {
      reserve = 256, limit = 2048, once = true
      command = ["python", "-m", "bloodcast.flows", "bootstrap", "--config", local.config, "--if-empty"]
      env     = local.write_env
      mounts  = { ops = ["/ops", false], zenodo = ["/app/data/external/zenodo_procurement", true] }
      after   = { mlflow = "HEALTHY", prefect-server = "HEALTHY" }
      calls   = ["mlflow", "prefect-server"]
    }
    scheduler = {
      reserve = 1024, limit = 2048
      command = ["python", "-m", "bloodcast.flows", "serve", "--config", local.config, "--mode", "replay",
      "--every-seconds", tostring(var.seconds_per_night)]
      # Ghi cứng replay: dữ liệu Zenodo hết ngày 31/12/2019 nên chế độ live sẽ lỗi.
      env    = merge(local.write_env, { OPS_MODE = "replay", DEMO_SECONDS_PER_DAY = tostring(var.seconds_per_night) })
      mounts = { ops = ["/ops", false], zenodo = ["/app/data/external/zenodo_procurement", true] }
      after  = { bootstrap = "SUCCESS" }
      calls  = ["mlflow", "prefect-server"]
    }
    verifier = {
      reserve = 512, limit = 1536
      command = ["python", "-m", "bloodcast.flows", "serve-verify"]
      env     = local.flow_env
      mounts = {
        ops         = ["/ops", true]
        zenodo      = ["/app/data/external/zenodo_procurement", true]
        release-git = ["/release.git", true]
      }
      after    = { mlflow = "HEALTHY", prefect-server = "HEALTHY" }
      calls    = ["mlflow", "prefect-server"]
      optional = true
    }
    api = {
      reserve = 384, limit = 512
      command = ["uvicorn", "bloodcast.api:app", "--host", "0.0.0.0", "--port", "8000"]
      env     = merge(local.app_env, local.links_env)
      mounts  = { ops = ["/ops", true] }
      after   = { bootstrap = "SUCCESS" }
      port    = 8000
      health  = "http://localhost:8000/health"
    }
    dashboard = {
      reserve = 384, limit = 512
      command = ["streamlit", "run", "src/bloodcast/dashboard.py", "--server.address", "0.0.0.0", "--server.port", "8501",
      "--server.headless", "true", "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal"]
      env      = merge(local.app_env, local.links_env, { BLOODCAST_API_URL = "http://api:8000" })
      port     = 8501
      after    = { api = "START" }
      calls    = ["api"]
      optional = true
    }
    prometheus = {
      reserve  = 256, limit = 512
      image    = local.prometheus_image
      command  = ["--config.file=/etc/prometheus/prometheus.yml", "--storage.tsdb.retention.time=15d"]
      env      = {}
      mounts   = { prometheus-conf = ["/etc/prometheus", true], prometheus-data = ["/prometheus", false] }
      port     = 9090
      after    = { api = "START" }
      calls    = ["api"]
      optional = true
    }
    # Tùy chọn, mặc định tắt.
    grafana = {
      reserve = 256, limit = 512
      image   = var.grafana_image
      env = merge(local.links_env, {
        GF_AUTH_ANONYMOUS_ENABLED                 = "false" # Grafana truy vấn được toàn bộ kho vận hành: phải đăng nhập
        GF_ANALYTICS_REPORTING_ENABLED            = "false"
        GF_ANALYTICS_CHECK_FOR_UPDATES            = "false"
        GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH = "/tmp/dashboards/operations.json"
        BLOODCAST_STORE_NAME                      = local.store
        BLOODCAST_PERIOD_START                    = local.ops.simulation.start
        BLOODCAST_PERIOD_END                      = local.ops.simulation.end
      })
      secrets = { GF_SECURITY_ADMIN_PASSWORD = var.grafana_password_arn }
      mounts = {
        provisioning = ["/etc/grafana/provisioning", true]
        dashboards   = ["/etc/bloodcast/dashboards", true]
        grafana-data = ["/var/lib/grafana", false]
        ops          = ["/ops", true]
      }
      port     = 3000
      after    = { prometheus = "START" }
      calls    = ["prometheus"]
      optional = true
    }
  }

  containers = [for name, s in local.services : merge(
    {
      name              = name
      image             = try(s.image, var.app_image)
      essential         = !try(s.once, false) && !try(s.optional, false)
      memory            = s.limit
      memoryReservation = s.reserve
      environment       = [for k, v in s.env : { name = k, value = v }]
      secrets           = [for k, v in try(s.secrets, {}) : { name = k, valueFrom = v }]
      mountPoints       = [for v, m in try(s.mounts, {}) : { sourceVolume = v, containerPath = m[0], readOnly = m[1] }]
      portMappings      = [for p in try([s.port], []) : { containerPort = p, hostPort = local.host_ports[name], protocol = "tcp" }]
      dependsOn         = [for c, condition in try(s.after, {}) : { containerName = c, condition = condition }]
      extraHosts        = [for c in try(s.calls, []) : { hostname = c, ipAddress = local.gateway }]
      stopTimeout       = 60
      # non-blocking: CloudWatch chậm hay lỗi thì mất vài dòng nhật ký chứ không treo ứng dụng.
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = var.log_group
          awslogs-region        = var.region
          awslogs-stream-prefix = local.store
          mode                  = "non-blocking"
          max-buffer-size       = "4m"
        }
      }
    },
    # Container lỗi thì khởi động lại tại chỗ, không thay cả task.
    try(s.once, false) ? {} : { restartPolicy = { enabled = true, restartAttemptPeriod = 60 } },
    try({ command = s.command }, {}),
    try({ healthCheck = {
      command = ["CMD", "python", "-c", format(local.probe, s.health)], interval = 10, timeout = 10, retries = 10, startPeriod = 120
    } }, {}),
    # Thời gian các container khác chờ dịch vụ này. Bootstrap train model nên cần lâu hơn.
    contains(["mlflow", "prefect-server"], name) ? { startTimeout = 600 } : {},
    name == "bootstrap" ? { startTimeout = 3600 } : {},
  ) if name != "grafana" || local.grafana]
}

output "containers" { value = local.containers }
output "volumes" { value = local.volumes }
output "store" { value = local.store }
output "ports" { value = local.ports }
output "host_ports" { value = local.host_ports }
output "gateway" { value = local.gateway }
