output "instance_id" {
  value = aws_instance.host.id
}

output "bucket" {
  value = aws_s3_bucket.files.bucket
}

output "viewer_policy_arn" {
  value = aws_iam_policy.viewer.arn
}
