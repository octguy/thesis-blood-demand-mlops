# Mọi quyền IAM của bản triển khai, viết thành văn bản JSON. Module không dùng provider nên đọc, kiểm tra và mô phỏng được
# khi offline (tests/test_aws_ecs.py). Giải thích từng quyền: ../IAM.md

terraform {
  required_version = ">= 1.9"
}

variable "account" { type = string }
variable "region" { type = string }
variable "name" { type = string }
variable "repository" { type = string }
variable "bucket" { type = string }
variable "log_group" { type = string }
variable "secrets_prefix" { type = string }
variable "github_subject" {
  description = "Để trống: không có role nào cho GitHub Actions"
  type        = string
  default     = ""
}
variable "viewer_ports" {
  description = "Các cổng trên máy mà người xem được chuyển tiếp tới"
  type        = list(number)
}

locals {
  here       = "${var.region}:${var.account}"
  cluster    = "arn:aws:ecs:${local.here}:cluster/${var.name}"
  repository = "arn:aws:ecr:${local.here}:repository/${var.repository}"
  topic      = "arn:aws:sns:${local.here}:${var.name}-alerts"
  bucket     = "arn:aws:s3:::${var.bucket}"
  nightly    = "arn:aws:ecs:${local.here}:task-definition/${var.name}-nightly"
  pages      = "arn:aws:ecs:${local.here}:task-definition/${var.name}-service"
  digest     = "arn:aws:ssm:${local.here}:parameter/${trim(var.secrets_prefix, "/")}/app-digest"
  parameters = { for k, v in { writer = "db-password", reader = "db-reader-password", grafana = "grafana-password", tunnel = "tunnel-token" } :
  k => "arn:aws:ssm:${local.here}:parameter/${trim(var.secrets_prefix, "/")}/${v}" }
  roles  = { for r in ["host", "execution", "service", "nightly", "scheduler"] : r => "arn:aws:iam::${var.account}:role/${var.name}-${r}" }
  viewer = "^(${join("|", var.viewer_ports)})$"
  pull   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]

  # host: máy EC2. execution: ECS dùng để kéo image, đọc mật khẩu, mở nhật ký. service và nightly: quyền của chính ứng dụng.
  trusted = { host = "ec2", execution = "ecs-tasks", service = "ecs-tasks", nightly = "ecs-tasks", scheduler = "scheduler" }
  trust   = merge(local.service_trust, var.github_subject == "" ? {} : { deploy = local.github_trust })
  # Chỉ lượt chạy trên đúng nhánh của đúng repo. Không có ký tự đại diện, nên pull request và nhánh khác bị từ chối.
  github_trust = {
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = "arn:aws:iam::${var.account}:oidc-provider/token.actions.githubusercontent.com" }
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = var.github_subject
      } }
    }]
  }
  service_trust = { for role, service in local.trusted : role => {
    Version = "2012-10-17"
    Statement = [merge(
      { Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "${service}.amazonaws.com" } },
      role == "host" ? {} : { Condition = { StringEquals = { "aws:SourceAccount" = var.account } } },
    )]
  } }

  policies = {
    # Thay cho AmazonEC2ContainerServiceforEC2Role và AmazonSSMManagedInstanceCore, vốn cho phép trên mọi tài nguyên.
    host = {
      Version = "2012-10-17"
      Statement = [
        # DiscoverPollEndpoint không nhận tài nguyên. Nhóm SessionManager theo đúng policy tối thiểu trong tài liệu AWS, vốn dùng "*".
        { Sid = "EcsFindEndpoint", Effect = "Allow", Action = "ecs:DiscoverPollEndpoint", Resource = "*" },
        { Sid = "SessionManager", Effect = "Allow", Resource = "*", Action = [
          "ssm:UpdateInstanceInformation",
          "ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel", "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel",
        ] },
        { Sid = "EcsJoinThisCluster", Effect = "Allow", Resource = local.cluster, Action = [
          "ecs:RegisterContainerInstance", "ecs:DeregisterContainerInstance",
          "ecs:SubmitAttachmentStateChanges", "ecs:SubmitContainerStateChange", "ecs:SubmitTaskStateChange",
        ] },
        { Sid       = "EcsWorkInThisCluster", Effect = "Allow", Action = ["ecs:Poll", "ecs:StartTelemetrySession"]
          Resource  = "arn:aws:ecs:${local.here}:container-instance/${var.name}/*"
          Condition = { ArnEquals = { "ecs:cluster" = local.cluster } }
        },
      ]
    }
    execution = {
      Version = "2012-10-17"
      Statement = [
        { Sid = "EcrLogin", Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
        { Sid = "EcrPull", Effect = "Allow", Action = local.pull, Resource = local.repository },
        { Sid = "Logs", Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "arn:aws:logs:${local.here}:log-group:${var.log_group}:log-stream:*" },
        { Sid = "Passwords", Effect = "Allow", Action = "ssm:GetParameters", Resource = values(local.parameters) },
      ]
    }
    # MLflow giữ tệp model và báo cáo trên S3. Không có quyền xóa.
    service = {
      Version = "2012-10-17"
      Statement = [
        { Sid = "Artifacts", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"], Resource = "${local.bucket}/mlflow/*" },
        { Sid = "ListArtifacts", Effect = "Allow", Action = "s3:ListBucket", Resource = local.bucket, Condition = { StringLike = { "s3:prefix" = "mlflow/*" } } },
      ]
    }
    # Không có quyền xóa: bucket giữ phiên bản cũ nên một lượt chạy hỏng cũng không hủy được bản sao lưu.
    nightly = {
      Version = "2012-10-17"
      Statement = [
        { Sid = "Read", Effect = "Allow", Action = "s3:GetObject", Resource = [for p in ["mlflow", "source", "versions", "history", "backups"] : "${local.bucket}/${p}/*"] },
        { Sid = "Write", Effect = "Allow", Action = ["s3:PutObject", "s3:AbortMultipartUpload"], Resource = [for p in ["mlflow", "source", "versions", "backups"] : "${local.bucket}/${p}/*"] },
        { Sid = "List", Effect = "Allow", Action = "s3:ListBucket", Resource = local.bucket, Condition = { StringLike = { "s3:prefix" = ["mlflow/*", "source/*", "versions/*"] } } },
      ]
    }
    scheduler = {
      Version = "2012-10-17"
      Statement = [
        { Sid       = "RunTheNight", Effect = "Allow", Action = "ecs:RunTask", Resource = "${local.nightly}:*"
          Condition = { ArnEquals = { "ecs:cluster" = local.cluster } }
        },
        { Sid       = "WithItsRoles", Effect = "Allow", Action = "iam:PassRole", Resource = [local.roles.execution, local.roles.nightly]
          Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
        },
      ]
    }
    # GitHub Actions (deploy.py): đổi phiên bản ứng dụng, không đụng hạ tầng. Không xóa được gì.
    deploy = {
      Version = "2012-10-17"
      Statement = [
        # Hai action này không nhận tài nguyên.
        { Sid = "NoResourceLevel", Effect = "Allow", Action = ["ecr:GetAuthorizationToken", "ecs:DescribeTaskDefinition"], Resource = "*" },
        { Sid = "CopyImage", Effect = "Allow", Resource = local.repository, Action = concat(local.pull, [
          "ecr:DescribeImages", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage",
        ]) },
        { Sid = "NewRevision", Effect = "Allow", Action = "ecs:RegisterTaskDefinition", Resource = ["${local.pages}:*", "${local.nightly}:*"] },
        { Sid = "SwitchService", Effect = "Allow", Action = ["ecs:DescribeServices", "ecs:UpdateService"], Resource = "arn:aws:ecs:${local.here}:service/${var.name}/${var.name}" },
        { Sid = "FindTasks", Effect = "Allow", Action = "ecs:ListTasks", Resource = "*", Condition = { ArnEquals = { "ecs:cluster" = local.cluster } } },
        { Sid = "WatchTasks", Effect = "Allow", Action = "ecs:DescribeTasks", Resource = "arn:aws:ecs:${local.here}:task/${var.name}/*" },
        { Sid       = "RolesOfTheTasks", Effect = "Allow", Action = "iam:PassRole", Resource = [local.roles.execution, local.roles.service, local.roles.nightly]
          Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
        },
        { Sid = "RecordTheVersion", Effect = "Allow", Action = "ssm:PutParameter", Resource = local.digest },
      ]
    }
    # Policy của chủ đề SNS, không phải của role. Câu cho EventBridge theo đúng mẫu của AWS, vốn không kèm điều kiện.
    topic = {
      Version = "2012-10-17"
      Statement = [
        { Sid       = "Alarms", Effect = "Allow", Action = "sns:Publish", Resource = local.topic
          Principal = { Service = "cloudwatch.amazonaws.com" }
          Condition = { StringEquals = { "aws:SourceAccount" = var.account } }
        },
        { Sid = "FailedTasks", Effect = "Allow", Action = "sns:Publish", Resource = local.topic, Principal = { Service = "events.amazonaws.com" } },
      ]
    }
    # Không gắn cho ai. Máy được nhận ra qua tag vì mã máy chỉ có sau khi tạo.
    viewer = {
      Version = "2012-10-17"
      Statement = [
        { Sid = "OpenToThisMachine", Effect = "Allow", Action = "ssm:StartSession", Resource = "arn:aws:ec2:${local.here}:instance/*"
          Condition = {
            StringEquals = { "ssm:resourceTag/Name" = var.name }
            # Không có điều kiện này, bỏ trống tên document có thể mở shell. Dùng Bool chứ không BoolIfExists: AWS không gửi khóa thì từ chối.
            Bool = { "ssm:SessionDocumentAccessCheck" = "true" }
          }
        },
        { Sid = "OnlyTheViewerPorts", Effect = "Allow", Action = "ssm:StartSession", Resource = "arn:aws:ssm:${local.here}:document/${var.name}-viewer" },
        { Sid       = "OwnSessions", Effect = "Allow", Action = ["ssm:TerminateSession", "ssm:ResumeSession", "ssmmessages:OpenDataChannel"]
          Resource  = "arn:aws:ssm:${local.here}:session/*"
          Condition = { StringEquals = { "ssm:resourceTag/aws:ssmmessages:session-id" = "$${aws:userid}" } } # đúng cho cả user và role
        },
      ]
    }
    # KHÔNG được Terraform tạo hay gắn. Là phần tối thiểu về role mà người chạy apply cần có; xem IAM.md.
    pass_role = {
      Version = "2012-10-17"
      Statement = [
        { Sid       = "HostToEc2", Effect = "Allow", Action = "iam:PassRole", Resource = local.roles.host
          Condition = { StringEquals = { "iam:PassedToService" = "ec2.amazonaws.com" } }
        },
        { Sid       = "TaskRolesToEcs", Effect = "Allow", Action = "iam:PassRole", Resource = [local.roles.execution, local.roles.service, local.roles.nightly]
          Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
        },
        { Sid       = "SchedulerRole", Effect = "Allow", Action = "iam:PassRole", Resource = local.roles.scheduler
          Condition = { StringEquals = { "iam:PassedToService" = "scheduler.amazonaws.com" } }
        },
        { Sid       = "FirstUseOfEcs", Effect = "Allow", Action = "iam:CreateServiceLinkedRole"
          Resource  = "arn:aws:iam::${var.account}:role/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS"
          Condition = { StringEquals = { "iam:AWSServiceName" = "ecs.amazonaws.com" } }
        },
      ]
    }
  }

  # Người xem chỉ tới được dashboard và Grafana, không tới MLflow (không đăng nhập mà thao tác được).
  viewer_document = {
    schemaVersion = "1.0"
    description   = "Port forwarding to the viewer pages only"
    sessionType   = "Port"
    parameters = {
      portNumber      = { type = "String", description = "Port on the machine", allowedPattern = local.viewer }
      localPortNumber = { type = "String", description = "Port on the viewer's computer", allowedPattern = local.viewer }
    }
    properties = { portNumber = "{{ portNumber }}", type = "LocalPortForwarding", localPortNumber = "{{ localPortNumber }}" }
  }
}

output "trust" { value = { for k, v in local.trust : k => jsonencode(v) } }
output "policies" { value = { for k, v in local.policies : k => jsonencode(v) } }
output "viewer_document" { value = jsonencode(local.viewer_document) }
output "parameters" { value = local.parameters }
