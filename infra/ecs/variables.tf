variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "name" {
  description = "Tiền tố tên tài nguyên"
  type        = string
  default     = "bloodcast-demo"
}

variable "ecr_repository" {
  description = "Repository ECR đã có sẵn, chứa image đã chép từ GHCR. Terraform chỉ đọc, không tạo, không sửa, không xóa"
  type        = string
  default     = "bloodcast"
}

variable "release" {
  description = "SHA đầy đủ (40 ký tự) của commit được triển khai"
  type        = string
  validation {
    condition     = can(regex("^[0-9a-f]{40}$", var.release))
    error_message = "Cần SHA đầy đủ 40 ký tự."
  }
}

variable "app_digest" {
  description = "Digest của image ứng dụng trên ECR"
  type        = string
  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.app_digest))
    error_message = "Cần dạng sha256:<64 ký tự hex>."
  }
}

variable "grafana_digest" {
  description = "Để trống: không chạy Grafana. CI hiện không phát hành image Grafana; chỉ điền digest của image mà CI đã quét và phát hành"
  type        = string
  default     = ""
  validation {
    condition     = can(regex("^(sha256:[0-9a-f]{64})?$", var.grafana_digest))
    error_message = "Để trống, hoặc cần dạng sha256:<64 ký tự hex>."
  }
}

variable "run" {
  description = "rehearsal2018 để diễn tập, prod2019 cho bản demo"
  type        = string
  default     = "rehearsal2018"
  validation {
    condition     = contains(["rehearsal2018", "prod2019"], var.run)
    error_message = "Chỉ nhận rehearsal2018 hoặc prod2019."
  }
}

variable "seconds_per_night" {
  description = "Số giây thực cho một đêm. Từ 900 trở lên thì cảnh báo NightlyRunMissing báo giả"
  type        = number
  default     = 60
  validation {
    condition     = var.seconds_per_night >= 5 && var.seconds_per_night < 900
    error_message = "Chọn từ 5 đến 899."
  }
}

variable "release_note" {
  description = "Lý do, khi cố ý đổi cấu hình hoặc dữ liệu của một kho đã có lịch sử"
  type        = string
  default     = ""
}

variable "service_enabled" {
  description = "false: có hạ tầng nhưng chưa chạy ứng dụng. Chỉ bật sau khi đã cài gói phát hành trên máy"
  type        = bool
  default     = false
}

variable "instance_type" {
  description = "Máy x86_64 đời Nitro, ít nhất 8 GB RAM"
  type        = string
  default     = "m7i-flex.large"
}

variable "data_gb" {
  description = "Ổ dữ liệu riêng: SQLite, MLflow, Prefect, gói phát hành, bản sao lưu tạm"
  type        = number
  default     = 20
}

variable "grafana_password_parameter" {
  description = "Tên tham số SecureString chứa mật khẩu Grafana; chỉ dùng khi bật Grafana. Tự tạo bằng tay để mật khẩu không vào state"
  type        = string
  default     = "/bloodcast-demo/grafana-admin-password"
}

variable "backup_days" {
  description = "Số ngày giữ một bản sao lưu trên S3, tính từ lúc tạo. Hết hạn thì xóa KỂ CẢ bản cuối cùng; giữ lâu hơn: README, mục 8"
  type        = number
  default     = 90
  validation {
    condition     = var.backup_days >= 90
    error_message = "Phải giữ ít nhất 90 ngày để còn bản sao lưu sau buổi báo cáo."
  }
}

variable "alert_email" {
  description = "Nơi nhận cảnh báo vận hành và chi phí. Đặt trong terraform.tfvars (git bỏ qua)"
  type        = string
  validation {
    condition     = can(regex("^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$", var.alert_email))
    error_message = "Cần một địa chỉ email thật để nhận cảnh báo."
  }
}

variable "budget_usd" {
  description = "Ngưỡng chi phí tháng của CẢ tài khoản. Chỉ cảnh báo, không tự tắt máy"
  type        = number
  default     = 30
}
