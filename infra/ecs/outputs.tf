output "instance_id" { value = aws_instance.host.id }
output "web_address" { value = var.web_domain == "" ? null : "https://${var.web_domain}" }
output "bucket" { value = aws_s3_bucket.files.bucket }
output "cluster" { value = aws_ecs_cluster.main.name }
output "service" { value = aws_ecs_service.app.name }
output "nightly_task" { value = aws_ecs_task_definition.nightly.arn_without_revision }
output "deploy_role" { value = one([for name, role in aws_iam_role.all : role.arn if name == "deploy"]) }
output "schedule" { value = aws_scheduler_schedule.nightly.name }
output "subnet" { value = aws_subnet.public.id }
output "nightly_security_group" { value = aws_security_group.all["nightly"].id }
output "database" { value = aws_db_instance.main.identifier }
output "log_group" { value = aws_cloudwatch_log_group.app.name }
output "alerts_topic" { value = aws_sns_topic.alerts.arn }
output "ports" { value = module.task.ports }           # trên máy người xem
output "host_ports" { value = module.task.host_ports } # trên máy EC2
output "viewer_policy_arn" { value = aws_iam_policy.viewer.arn }
output "viewer_document" { value = aws_ssm_document.viewer.name }
