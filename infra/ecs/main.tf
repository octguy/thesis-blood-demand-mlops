# Bản demo phát lại trên Amazon ECS: một máy EC2, một task, không mở cổng vào. Chưa từng được plan hay apply.
# Đọc README.md trước khi chạy. Trạng thái Terraform lưu cục bộ (git bỏ qua).

terraform {
  required_version = ">= 1.9"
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
  grafana   = var.grafana_digest != ""
}

# --- Image: repository có sẵn, chỉ đọc. Digest chưa có trên ECR thì plan dừng ở đây. ------------------------------

data "aws_ecr_repository" "images" {
  name = var.ecr_repository
}

data "aws_ecr_image" "app" {
  repository_name = data.aws_ecr_repository.images.name
  image_digest    = var.app_digest
}

data "aws_ecr_image" "grafana" {
  count           = local.grafana ? 1 : 0
  repository_name = data.aws_ecr_repository.images.name
  image_digest    = var.grafana_digest
}

# --- Mạng: VPC riêng, một subnet công khai, không nhận kết nối vào. Không đụng VPC mặc định. -----------------------
# IP công khai và internet gateway là đường RA duy nhất của máy: SSM, ECS, ECR, S3... Bỏ chúng mà không thay bằng NAT hay đủ
# VPC endpoint thì máy không vào được cluster và SSM cũng không mở được (README, mục Mạng).

# Không phải zone nào cũng có loại máy này.
data "aws_ec2_instance_type_offerings" "zones" {
  location_type = "availability-zone"
  filter {
    name   = "instance-type"
    values = [var.instance_type]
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

resource "aws_security_group" "host" {
  name        = "${var.name}-host"
  description = "No inbound. Access is through SSM Session Manager."
  vpc_id      = aws_vpc.main.id

  egress {
    description = "ECS, ECR, SSM, S3, CloudWatch Logs, Docker Hub, Zenodo"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# --- S3: gói phát hành đưa lên, bản sao lưu đưa về ----------------------------------------------------------------

# Tên cố định để mọi quyền IAM hiện đầy đủ ngay trong plan. Có mã tài khoản vì tên bucket là duy nhất toàn cầu.
resource "aws_s3_bucket" "files" {
  bucket = local.bucket
}

# Ghi đè hay xóa nhầm một bản sao lưu vẫn lấy lại được trong 30 ngày. Hết `backup_days` thì xóa cả bản cuối cùng: README, mục 8.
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

# --- Quyền: toàn văn từng policy nằm trong module iam; giải thích ở IAM.md. Ứng dụng không gọi API của AWS nên không có task role.

module "iam" {
  source             = "./iam"
  account            = data.aws_caller_identity.current.account_id
  region             = var.region
  name               = var.name
  repository         = var.ecr_repository
  bucket             = local.bucket
  log_group          = local.log_group
  password_parameter = local.grafana ? var.grafana_password_parameter : ""
  viewer_ports       = concat([module.task.ports.dashboard], local.grafana ? [module.task.ports.grafana] : [])
}

resource "aws_iam_role" "host" {
  name               = "${var.name}-host"
  assume_role_policy = module.iam.trust["host"]
}

resource "aws_iam_role_policy" "host" {
  name   = "host"
  role   = aws_iam_role.host.id
  policy = module.iam.policies["host"]
}

resource "aws_iam_instance_profile" "host" {
  name = "${var.name}-host"
  role = aws_iam_role.host.name
}

resource "aws_iam_role" "execution" {
  name               = "${var.name}-execution"
  assume_role_policy = module.iam.trust["execution"]
}

resource "aws_iam_role_policy" "execution" {
  name   = "execution"
  role   = aws_iam_role.execution.id
  policy = module.iam.policies["execution"]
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

# --- Máy trong cluster --------------------------------------------------------------------------------------------

data "aws_ssm_parameter" "ecs_ami" {
  name = "/aws/service/ecs/optimized-ami/amazon-linux-2023/recommended/image_id"
}

# Ổ dữ liệu tách khỏi máy: thay máy không mất lịch sử. Xóa ổ thì AWS giữ lại một snapshot cuối.
resource "aws_ebs_volume" "data" {
  availability_zone = aws_subnet.public.availability_zone
  size              = var.data_gb
  type              = "gp3"
  encrypted         = true
  final_snapshot    = true
  tags              = { Name = "${var.name}-data" }
}

resource "aws_instance" "host" {
  ami                         = data.aws_ssm_parameter.ecs_ami.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  associate_public_ip_address = true # chỉ để đi ra (security group không có luật vào); rẻ hơn NAT gateway
  vpc_security_group_ids      = [aws_security_group.host.id]
  iam_instance_profile        = aws_iam_instance_profile.host.name
  user_data = templatefile("${path.module}/user-data.sh", {
    cluster     = aws_ecs_cluster.main.name
    volume_id   = aws_ebs_volume.data.id
    region      = var.region
    bucket      = aws_s3_bucket.files.bucket
    topic       = aws_sns_topic.alerts.arn
    host_script = base64gzip(file("${path.module}/bloodcast-host.sh"))
  })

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
    aws_iam_role_policy.host,
  ]
}

resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.host.id
  stop_instance_before_detaching = true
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
  retention_in_days = 7
}

module "task" {
  source               = "./task"
  run                  = var.run
  release              = var.release
  app_image            = "${data.aws_ecr_repository.images.repository_url}@${data.aws_ecr_image.app.image_digest}"
  grafana_image        = local.grafana ? "${data.aws_ecr_repository.images.repository_url}@${data.aws_ecr_image.grafana[0].image_digest}" : ""
  seconds_per_night    = var.seconds_per_night
  release_note         = var.release_note
  region               = var.region
  log_group            = aws_cloudwatch_log_group.app.name
  grafana_password_arn = module.iam.password_parameter_arn
}

resource "aws_ecs_task_definition" "app" {
  family                   = var.name
  requires_compatibilities = ["EC2"]
  network_mode             = "bridge" # giữ tên dịch vụ như Compose; awsvpc trên EC2 phải thêm NAT gateway
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions    = jsonencode(module.task.containers)

  dynamic "volume" {
    for_each = module.task.volumes
    content {
      name      = volume.key
      host_path = volume.value
    }
  }
}

resource "aws_ecs_service" "app" {
  name            = var.name
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app.arn
  launch_type     = "EC2"
  desired_count   = var.service_enabled ? 1 : 0

  # Dừng task cũ rồi mới chạy task mới: hai scheduler cùng ghi một kho SQLite là hỏng dữ liệu.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  availability_zone_rebalancing      = "DISABLED"

  # Bản mới lỗi liên tục thì dừng thử. Không tự quay lại bản cũ: kho có thể đã được bản mới ghi.
  deployment_circuit_breaker {
    enable   = true
    rollback = false
  }

  depends_on = [aws_volume_attachment.data, aws_iam_role_policy.execution]
}

# --- Cảnh báo vận hành: máy tự báo khi còn sống (bloodcast-host watch); CloudWatch báo khi máy hay task đã chết. -----

resource "aws_sns_topic" "alerts" {
  name = "${var.name}-alerts"
}

# AWS gửi thư xác nhận; chưa bấm xác nhận thì không nhận được cảnh báo nào.
resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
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
