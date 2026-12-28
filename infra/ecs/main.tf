# Hai chỗ chạy trên Amazon ECS: một máy EC2 nhỏ cho các dịch vụ 24/7, và Fargate cho lượt chạy mỗi đêm. Dữ liệu nằm ở RDS
# PostgreSQL và S3, không nằm trên máy. Đọc README.md trước khi chạy. Trạng thái Terraform lưu cục bộ (git bỏ qua).

terraform {
  required_version = ">= 1.11" # password_wo: mật khẩu database không vào state
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = var.name }
  }
}

data "aws_caller_identity" "current" {}

locals {
  bucket    = "${var.name}-${data.aws_caller_identity.current.account_id}"
  log_group = "/ecs/${var.name}"
  host_ip   = "10.40.0.10" # cố định, để container và Fargate gọi được MLflow kể cả sau khi thay máy
  arm       = contains(data.aws_ec2_instance_type.host.supported_architectures, "arm64")
}

# --- Image: repository có sẵn, chỉ đọc. Digest chưa có trên ECR thì plan dừng ở đây. ------------------------------

data "aws_ecr_repository" "images" {
  name = var.ecr_repository
}

data "aws_ecr_image" "app" {
  repository_name = data.aws_ecr_repository.images.name
  image_digest    = aws_ssm_parameter.app_digest.insecure_value
}

# Bản đang chạy. `app_digest` chỉ là giá trị đầu tiên; sau đó deploy.py ghi vào đây, nên `apply` không kéo ứng dụng về bản cũ.
resource "aws_ssm_parameter" "app_digest" {
  name           = "/${trim(var.secrets_prefix, "/")}/app-digest"
  type           = "String"
  insecure_value = var.app_digest # không phải bí mật
  lifecycle {
    ignore_changes = [insecure_value]
  }
}

# --- Mạng: VPC riêng. Subnet công khai chỉ để đi RA (rẻ hơn NAT gateway); database ở subnet không có đường ra internet.

data "aws_ec2_instance_type" "host" {
  instance_type = var.instance_type
}

# Không phải zone nào cũng có loại máy này.
data "aws_ec2_instance_type_offerings" "zones" {
  location_type = "availability-zone"
  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

data "aws_availability_zones" "all" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.40.0.0/24"
  enable_dns_hostnames = true
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.40.0.0/26"
  availability_zone = sort(data.aws_ec2_instance_type_offerings.zones.locations)[0]
  lifecycle {
    ignore_changes = [availability_zone]
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# RDS đòi ít nhất hai zone, kể cả khi database chỉ chạy ở một zone.
resource "aws_subnet" "database" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 3, 2 + count.index)
  availability_zone = sort(data.aws_availability_zones.all.names)[count.index]
  lifecycle {
    ignore_changes = [availability_zone]
  }
}

resource "aws_db_subnet_group" "main" {
  name       = var.name
  subnet_ids = aws_subnet.database[*].id
}

resource "aws_security_group" "all" {
  for_each = {
    host     = "The 24/7 services. Only the nightly task may connect, and only to MLflow. People use SSM."
    nightly  = "The nightly task. No inbound."
    database = "PostgreSQL, only for the two groups above."
  }
  name        = "${var.name}-${each.key}"
  description = each.value
  vpc_id      = aws_vpc.main.id
}

locals {
  # from -> to: cổng. Mỗi dòng sinh một luật ra ở bên gọi và một luật vào ở bên nhận.
  flows = {
    nightly-mlflow = { from = "nightly", to = "host", port = module.task.host_ports.mlflow }
    host-db        = { from = "host", to = "database", port = 5432 }
    nightly-db     = { from = "nightly", to = "database", port = 5432 }
  }
}

resource "aws_vpc_security_group_ingress_rule" "inside" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.all[each.value.to].id
  referenced_security_group_id = aws_security_group.all[each.value.from].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

resource "aws_vpc_security_group_egress_rule" "inside" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.all[each.value.from].id
  referenced_security_group_id = aws_security_group.all[each.value.to].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

resource "aws_vpc_security_group_egress_rule" "https" {
  for_each          = toset(["host", "nightly"])
  description       = "ECS, ECR, SSM, S3, CloudWatch Logs, Docker Hub"
  security_group_id = aws_security_group.all[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# Đường ra của Cloudflare Tunnel, tới đúng hai dải địa chỉ mà Cloudflare công bố. Không có luật vào: máy tự nối ra.
resource "aws_vpc_security_group_egress_rule" "tunnel" {
  for_each          = toset(var.web_domain == "" ? [] : ["198.41.192.0/24", "198.41.200.0/24"])
  description       = "Cloudflare Tunnel"
  security_group_id = aws_security_group.all["host"].id
  cidr_ipv4         = each.key
  ip_protocol       = "tcp"
  from_port         = 7844
  to_port           = 7844
}

# --- Database: một RDS PostgreSQL cho cả kho vận hành (schema riêng) và MLflow (schema public) ----------------------

# Ba mật khẩu do người vận hành tự tạo trong SSM. Đọc kiểu ephemeral nên không vào state và plan.
ephemeral "aws_ssm_parameter" "database" {
  arn = module.iam.parameters.writer
}

resource "aws_db_instance" "main" {
  identifier     = var.name
  engine         = "postgres"
  engine_version = "18" # cùng bản chính với CI; bản phụ do AWS tự nâng trong giờ bảo trì
  instance_class = var.db_class

  allocated_storage = 20 # mức nhỏ nhất của gp3
  storage_type      = "gp3"
  storage_encrypted = true

  db_name             = "bloodcast"
  username            = "bloodcast"
  password_wo         = ephemeral.aws_ssm_parameter.database.value
  password_wo_version = var.db_password_version

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.all["database"].id]
  publicly_accessible    = false
  multi_az               = var.db_multi_az

  # Giờ UTC. Cả hai đều cách xa lượt chạy đêm (20:00 giờ Việt Nam = 13:00 UTC).
  backup_window              = "19:00-19:30"
  maintenance_window         = "sat:20:00-sat:20:30"
  backup_retention_period    = var.db_backup_days
  auto_minor_version_upgrade = true
  copy_tags_to_snapshot      = true

  deletion_protection       = var.db_protected
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-final"
}

# --- S3: tệp của MLflow, dữ liệu nguồn công khai, lịch sử để nạp, bản sao lưu mỗi đêm -------------------------------

# Tên cố định để mọi quyền IAM hiện đầy đủ ngay trong plan. Có mã tài khoản vì tên bucket là duy nhất toàn cầu.
resource "aws_s3_bucket" "files" {
  bucket = local.bucket
}

# Ghi đè hay xóa nhầm một bản sao lưu vẫn lấy lại được trong 30 ngày. Hết `backup_days` thì xóa cả bản cuối cùng.
resource "aws_s3_bucket_versioning" "files" {
  bucket = aws_s3_bucket.files.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "files" {
  bucket = aws_s3_bucket.files.id
  rule {
    id     = "expire"
    status = "Enabled"
    filter { prefix = "backups/" }
    expiration { days = var.backup_days }
    noncurrent_version_expiration { noncurrent_days = 30 }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  depends_on = [aws_s3_bucket_versioning.files]
}

resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# --- Quyền: toàn văn từng policy nằm trong module iam; giải thích ở IAM.md. ----------------------------------------

module "iam" {
  source         = "./iam"
  account        = data.aws_caller_identity.current.account_id
  region         = var.region
  name           = var.name
  repository     = var.ecr_repository
  bucket         = local.bucket
  log_group      = local.log_group
  secrets_prefix = var.secrets_prefix
  viewer_ports   = [module.task.ports.dashboard, module.task.ports.grafana]
  github_subject = var.github_subject
}

# Cho GitHub Actions vào role `deploy` mà không lưu khóa nào: GitHub ký một token cho từng lượt chạy, AWS kiểm tra chữ ký.
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.github_subject == "" ? 0 : 1
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "all" {
  for_each           = module.iam.trust
  name               = "${var.name}-${each.key}"
  assume_role_policy = each.value
  depends_on         = [aws_iam_openid_connect_provider.github]
}

resource "aws_iam_role_policy" "all" {
  for_each = module.iam.trust
  name     = each.key
  role     = aws_iam_role.all[each.key].id
  policy   = module.iam.policies[each.key]
}

resource "aws_iam_instance_profile" "host" {
  name = "${var.name}-host"
  role = aws_iam_role.all["host"].name
}

# Policy được tạo nhưng chưa gắn cho ai.
resource "aws_iam_policy" "viewer" {
  name   = "${var.name}-viewer"
  policy = module.iam.policies["viewer"]
}

resource "aws_ssm_document" "viewer" {
  name            = "${var.name}-viewer"
  document_type   = "Session"
  document_format = "JSON"
  content         = module.iam.viewer_document
}

# --- Máy 24/7 -----------------------------------------------------------------------------------------------------

data "aws_ssm_parameter" "ecs_ami" {
  name = "/aws/service/ecs/optimized-ami/amazon-linux-2023/${local.arm ? "arm64/" : ""}recommended/image_id"
}

# Máy không giữ dữ liệu cần sao lưu: hỏng thì thay máy khác, ECS tự chạy lại dịch vụ. Chỉ mất số đo Prometheus và phiên
# đăng nhập Grafana.
resource "aws_instance" "host" {
  ami                         = data.aws_ssm_parameter.ecs_ami.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  private_ip                  = local.host_ip
  associate_public_ip_address = true # chỉ để đi ra; không có luật vào từ internet
  vpc_security_group_ids      = [aws_security_group.all["host"].id]
  iam_instance_profile        = aws_iam_instance_profile.host.name
  user_data                   = templatefile("${path.module}/user-data.sh", { cluster = aws_ecs_cluster.main.name })

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1 # container không lấy được quyền của máy
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 30
    encrypted   = true
  }

  tags = { Name = var.name }

  # AMI mới hoặc sửa user-data không được tự thay máy đang chạy. Muốn thay: xem README.
  lifecycle {
    ignore_changes = [ami, user_data]
  }

  depends_on = [
    aws_route_table_association.public,
    aws_iam_role_policy.all,
    aws_vpc_security_group_egress_rule.https,
  ]
}

# --- ECS ----------------------------------------------------------------------------------------------------------

resource "aws_ecs_cluster" "main" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "disabled" # tính tiền theo metric; đã có Prometheus
  }
}

resource "aws_cloudwatch_log_group" "app" {
  name              = local.log_group
  retention_in_days = 30
}

module "task" {
  source       = "./task"
  app_image    = "${data.aws_ecr_repository.images.repository_url}@${data.aws_ecr_image.app.image_digest}"
  release_note = var.release_note
  region       = var.region
  log_group    = aws_cloudwatch_log_group.app.name
  bucket       = aws_s3_bucket.files.bucket
  db_host      = aws_db_instance.main.address
  host_ip      = local.host_ip
  secrets      = module.iam.parameters
  address      = var.web_domain
}

resource "aws_ecs_task_definition" "service" {
  family                   = "${var.name}-service"
  requires_compatibilities = ["EC2"]
  network_mode             = "bridge" # awsvpc trên EC2 phải thêm NAT gateway để đi ra
  execution_role_arn       = aws_iam_role.all["execution"].arn
  task_role_arn            = aws_iam_role.all["service"].arn
  container_definitions    = jsonencode(module.task.containers.service)
  track_latest             = true # deploy.py cũng đăng ký bản mới

  dynamic "volume" {
    for_each = module.task.volumes
    content {
      name = volume.value
      # Volume Docker trên ổ của máy: còn nguyên khi thay task, mất khi thay máy.
      docker_volume_configuration {
        scope         = "shared"
        autoprovision = true
        driver        = "local"
      }
    }
  }
}

resource "aws_ecs_task_definition" "nightly" {
  family                   = "${var.name}-nightly"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048
  execution_role_arn       = aws_iam_role.all["execution"].arn
  task_role_arn            = aws_iam_role.all["nightly"].arn
  container_definitions    = jsonencode(module.task.containers.nightly)
  track_latest             = true

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = local.arm ? "ARM64" : "X86_64" # cùng loại CPU với máy 24/7
  }
}

resource "aws_ecs_service" "app" {
  name            = var.name
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.service.arn
  launch_type     = "EC2"
  desired_count   = var.service_enabled ? 1 : 0

  # Dừng task cũ rồi mới chạy task mới: cả hai cần cùng cổng trên máy.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  availability_zone_rebalancing      = "DISABLED"

  # Bản mới lỗi liên tục thì quay lại bản trước. An toàn vì các dịch vụ này không ghi kho vận hành.
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  depends_on = [aws_iam_role_policy.all, aws_vpc_security_group_ingress_rule.inside, aws_vpc_security_group_egress_rule.inside]
}

# --- Mỗi đêm một lượt ---------------------------------------------------------------------------------------------

resource "aws_scheduler_schedule" "nightly" {
  # 20:30 là lượt dự phòng: đêm đã lưu dự báo hoặc còn đang chạy thì chương trình bỏ qua (cloud.py, _claim).
  name                         = "${var.name}-nightly"
  schedule_expression          = "cron(0,30 20 * * ? *)"
  schedule_expression_timezone = "Asia/Ho_Chi_Minh"
  state                        = var.nightly_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window { mode = "OFF" }

  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.all["scheduler"].arn

    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.nightly.arn_without_revision # luôn chạy bản mới nhất
      launch_type         = "FARGATE"
      network_configuration {
        subnets          = [aws_subnet.public.id]
        security_groups  = [aws_security_group.all["nightly"].id]
        assign_public_ip = true # chỉ để đi ra
      }
    }

    # Chỉ thử lại việc GỌI task (AWS bận, thiếu chỗ). Đêm lỗi trước khi lưu dự báo thì lượt 20:30 chạy lại; gọi trùng thì chương trình bỏ qua.
    retry_policy {
      maximum_retry_attempts       = 5
      maximum_event_age_in_seconds = 3600
    }
  }

  depends_on = [aws_iam_role_policy.all]
}

# --- Cảnh báo vận hành qua email ----------------------------------------------------------------------------------

resource "aws_sns_topic" "alerts" {
  name = "${var.name}-alerts"
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = module.iam.policies["topic"]
}

# AWS gửi thư xác nhận; chưa bấm xác nhận thì không nhận được cảnh báo nào.
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Lượt chạy đêm (hoặc một lệnh vận hành) dừng mà không báo thành công: lỗi, hết RAM, hoặc không khởi động được.
resource "aws_cloudwatch_event_rule" "nightly_failed" {
  name = "${var.name}-nightly-failed"
  event_pattern = jsonencode({
    source      = ["aws.ecs"]
    detail-type = ["ECS Task State Change"]
    detail = {
      clusterArn = [aws_ecs_cluster.main.arn]
      lastStatus = ["STOPPED"]
      group      = [{ prefix = "family:${var.name}-nightly" }]
      containers = { exitCode = [{ anything-but = [0] }, { exists = false }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "nightly_failed" {
  rule = aws_cloudwatch_event_rule.nightly_failed.name
  arn  = aws_sns_topic.alerts.arn
  input_transformer {
    input_paths    = { reason = "$.detail.stoppedReason", task = "$.detail.taskArn" }
    input_template = "\"Bloodcast: một lượt chạy trên Fargate đã lỗi (<reason>). Nhật ký: CloudWatch, nhóm ${local.log_group}, tiền tố nightly. Task: <task>\""
  }
}

# Dòng "NIGHT OK" chỉ được in khi một đêm đã ghi xong (src/bloodcast/cloud.py).
resource "aws_cloudwatch_log_metric_filter" "night_ok" {
  name           = "${var.name}-night-ok"
  log_group_name = aws_cloudwatch_log_group.app.name
  pattern        = "\"NIGHT OK\""
  metric_transformation {
    namespace = var.name
    name      = "NightsDone"
    value     = "1"
  }
}

# Bắt cả trường hợp lịch không hề gọi, khi đó không có task nào để báo lỗi.
resource "aws_cloudwatch_metric_alarm" "night_missing" {
  alarm_name          = "${var.name}-night-missing"
  alarm_description   = "Hơn 26 giờ không có đêm nào chạy xong."
  namespace           = var.name
  metric_name         = "NightsDone"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 26
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  actions_enabled     = var.nightly_enabled
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "database_full" {
  alarm_name          = "${var.name}-database-full"
  alarm_description   = "Database còn dưới 2 GB trống."
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 2 * 1024 * 1024 * 1024
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# ECS gửi số đo này mỗi phút khi task đang chạy. Mất số đo nghĩa là task, ECS agent hoặc cả máy đã ngừng.
resource "aws_cloudwatch_metric_alarm" "service_silent" {
  alarm_name          = "${var.name}-service-silent"
  alarm_description   = "Không còn số đo từ ECS trong 10 phút: task, ECS agent hoặc máy đã ngừng."
  namespace           = "AWS/ECS"
  metric_name         = "MemoryUtilization"
  dimensions          = { ClusterName = aws_ecs_cluster.main.name, ServiceName = aws_ecs_service.app.name }
  statistic           = "SampleCount"
  period              = 300
  evaluation_periods  = 2
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  actions_enabled     = var.service_enabled # chưa bật ứng dụng thì không báo
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "host_failed" {
  alarm_name          = "${var.name}-host-failed"
  alarm_description   = "EC2 không qua kiểm tra trạng thái của AWS."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed"
  dimensions          = { InstanceId = aws_instance.host.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching" # tắt máy có chủ ý thì không có số đo
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# --- Cảnh báo chi phí ---------------------------------------------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  name         = "${var.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Tính cả phần được credit trả, nếu không số tiền luôn là 0 cho đến khi hết credit.
  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
