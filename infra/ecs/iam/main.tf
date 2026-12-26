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
variable "password_parameter" {
  description = "Để trống: không cấp quyền đọc mật khẩu"
  type        = string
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
  parameter  = "arn:aws:ssm:${local.here}:parameter/${trimprefix(var.password_parameter, "/")}"
  roles      = { for r in ["host", "execution"] : r => "arn:aws:iam::${var.account}:role/${var.name}-${r}" }
  viewer     = "^(${join("|", var.viewer_ports)})$"
  pull       = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]

  trust = {
    host = {
      Version   = "2012-10-17"
      Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" } }]
    }
    execution = {
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ecs-tasks.amazonaws.com" }
        Condition = { StringEquals = { "aws:SourceAccount" = var.account } }
      }]
    }
  }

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
        # Chỉ cho lệnh backup và restore, khi image đã bị dọn khỏi máy. Task kéo image bằng execution role.
        { Sid = "EcrLogin", Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
        { Sid = "EcrPull", Effect = "Allow", Action = local.pull, Resource = local.repository },
        { Sid = "Releases", Effect = "Allow", Action = "s3:GetObject", Resource = "arn:aws:s3:::${var.bucket}/releases/*" },
        # Không có quyền xóa: bucket giữ phiên bản cũ nên máy bị chiếm cũng không hủy được bản sao lưu.
        { Sid = "Backups", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"], Resource = "arn:aws:s3:::${var.bucket}/backups/*" },
        { Sid = "Alert", Effect = "Allow", Action = "sns:Publish", Resource = local.topic },
      ]
    }
    execution = {
      Version = "2012-10-17"
      Statement = concat([
        { Sid = "EcrLogin", Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
        { Sid = "EcrPull", Effect = "Allow", Action = local.pull, Resource = local.repository },
        { Sid = "Logs", Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "arn:aws:logs:${local.here}:log-group:${var.log_group}:log-stream:*" },
        ], var.password_parameter == "" ? [] : [
        { Sid = "GrafanaPassword", Effect = "Allow", Action = "ssm:GetParameters", Resource = local.parameter },
      ])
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
        { Sid       = "ExecutionToEcs", Effect = "Allow", Action = "iam:PassRole", Resource = local.roles.execution
          Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
        },
        { Sid       = "FirstUseOfEcs", Effect = "Allow", Action = "iam:CreateServiceLinkedRole"
          Resource  = "arn:aws:iam::${var.account}:role/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS"
          Condition = { StringEquals = { "iam:AWSServiceName" = "ecs.amazonaws.com" } }
        },
      ]
    }
  }

  # Người xem chỉ tới được dashboard (và Grafana nếu bật), không tới Prefect và MLflow (không đăng nhập mà thao tác được).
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
output "password_parameter_arn" { value = local.parameter }
