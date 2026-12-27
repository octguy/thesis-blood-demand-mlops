variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "name" {
  description = "Tiền tố tên tài nguyên"
  type        = string
  default     = "bloodcast"
}

variable "ecr_repository" {
  description = "Repository ECR đã có sẵn, chứa image đã chép từ GHCR. Terraform chỉ đọc, không tạo, không sửa, không xóa"
  type        = string
  default     = "bloodcast"
}

variable "app_digest" {
  description = "Digest của image ứng dụng trên ECR ở lần triển khai đầu; về sau deploy.py đổi bản"
  type        = string
  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.app_digest))
    error_message = "Cần dạng sha256:<64 ký tự hex>."
  }
}

variable "release_note" {
  description = "Lý do, khi cố ý đổi cấu hình hoặc dữ liệu của một kho đã có lịch sử"
  type        = string
  default     = ""
}

variable "backup_days" {
  description = "Số ngày giữ một bản sao lưu trên S3, tính từ lúc tạo. Hết hạn thì xóa KỂ CẢ bản cuối cùng"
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
  default     = 60
}

variable "service_enabled" {
  description = "true: chạy các dịch vụ 24/7. Bật sau khi đã nạp lịch sử (job.sh load)"
  type        = bool
  default     = false
}

variable "nightly_enabled" {
  description = "true: mỗi ngày 20:00 giờ Việt Nam chạy một đêm. Mỗi đêm dùng mất một ngày của dữ liệu 2019"
  type        = bool
  default     = false
}

variable "github_subject" {
  description = "Lượt chạy GitHub Actions được triển khai bản mới (CD.md). Để trống: không có"
  type        = string
  default     = ""
  validation {
    condition     = var.github_subject == "" || can(regex("^repo:[^*?]+:ref:refs/heads/main$", var.github_subject))
    error_message = "Cần dạng repo:...:ref:refs/heads/main, không có ký tự đại diện."
  }
}

variable "web_domain" {
  description = "Tên miền của trang công khai, ví dụ bloodcast.example.com, đi qua Cloudflare Tunnel (tunnel.sh). Để trống: không có trang công khai"
  type        = string
  default     = ""
  validation {
    condition     = var.web_domain == "" || can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?[.])+[a-z]{2,}$", var.web_domain))
    error_message = "Chỉ ghi tên miền, không có https:// hay dấu / (hoặc để trống)."
  }
}

variable "instance_type" {
  description = "Máy 24/7. Cả CPU ARM (t4g) và x86 đều được: image có đủ hai loại"
  type        = string
  default     = "t4g.small"
}

variable "db_class" {
  description = "Cỡ máy của RDS"
  type        = string
  default     = "db.t4g.micro"
}

variable "db_multi_az" {
  description = "true: thêm một database dự phòng ở zone khác, giá gấp đôi"
  type        = bool
  default     = false
}

variable "db_backup_days" {
  description = "Số ngày RDS tự giữ bản sao lưu (khôi phục về một thời điểm). Bản sao lưu dài ngày nằm ở S3, xem backup_days"
  type        = number
  default     = 1
  validation {
    condition     = var.db_backup_days >= 1 && var.db_backup_days <= 35
    error_message = "Chọn từ 1 đến 35."
  }
}

variable "db_protected" {
  description = "true: AWS từ chối mọi lệnh xóa database. Chỉ đặt false khi dọn dẹp"
  type        = bool
  default     = true
}

variable "db_password_version" {
  description = "Tăng thêm 1 sau khi đổi mật khẩu database trong SSM, để lần apply sau đặt lại mật khẩu trên RDS"
  type        = number
  default     = 1
}

variable "secrets_prefix" {
  description = "Thư mục SSM chứa các tham số SecureString db-password, db-reader-password, grafana-password và web-key cho CloudFront"
  type        = string
  default     = "/bloodcast"
}
