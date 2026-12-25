variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "name" {
  description = "Tiền tố tên tài nguyên"
  type        = string
  default     = "bloodcast-demo"
}

variable "instance_type" {
  description = "Máy x86_64, ít nhất 8 GB RAM (AMI là bản amd64)"
  type        = string
  default     = "m7i-flex.large"
}

variable "disk_gb" {
  type    = number
  default = 50
}

variable "ecr_repository" {
  description = "Tên repository ECR đã có sẵn; Terraform không tạo và không xóa nó"
  type        = string
}

variable "alert_email" {
  description = "Nơi nhận cảnh báo chi phí. Đặt trong terraform.tfvars (git bỏ qua)"
  type        = string
}

variable "budget_usd" {
  description = "Ngưỡng chi phí tháng của cả tài khoản. Chỉ cảnh báo, không tự tắt máy"
  type        = number
  default     = 100
}
