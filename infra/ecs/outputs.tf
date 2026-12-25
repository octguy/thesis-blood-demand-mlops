output "instance_id" { value = aws_instance.host.id }
output "bucket" { value = aws_s3_bucket.files.bucket }
output "cluster" { value = aws_ecs_cluster.main.name }
output "service" { value = aws_ecs_service.app.name }
output "store" { value = module.task.store }
output "ports" { value = module.task.ports }
output "viewer_policy_arn" { value = aws_iam_policy.viewer.arn }
