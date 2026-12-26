# Trang công khai: CloudFront cấp địa chỉ HTTPS cố định, bắt đăng nhập, rồi chuyển tới cổng chung chỉ đọc (navbar) trên máy.
# Chỉ tồn tại khi web_enabled = true. Người dùng và khóa do web-user.sh ghi, không nằm trong state.

locals {
  web = var.web_enabled ? 1 : 0
}

# Địa chỉ cố định, để thay hay khởi động lại máy thì CloudFront vẫn tìm thấy. Giá bằng địa chỉ tự cấp mà nó thay chỗ.
resource "aws_eip" "host" {
  count      = local.web
  domain     = "vpc"
  instance   = aws_instance.host.id
  depends_on = [aws_internet_gateway.main]
}

# Danh sách địa chỉ của CloudFront do AWS giữ. CloudFront của người khác cũng nằm trong đó: nginx đòi thêm khóa riêng.
data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  count             = local.web
  description       = "CloudFront to the read-only navigation bar"
  security_group_id = aws_security_group.all["host"].id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = module.task.host_ports.navbar
  to_port           = module.task.host_ports.navbar
}

resource "aws_cloudfront_key_value_store" "web" {
  count = local.web
  name  = "${var.name}-web"
}

resource "aws_cloudfront_function" "login" {
  count                        = local.web
  name                         = "${var.name}-login"
  runtime                      = "cloudfront-js-2.0"
  code                         = file("${path.module}/web/login.js")
  key_value_store_associations = [aws_cloudfront_key_value_store.web[0].arn]
}

data "aws_cloudfront_cache_policy" "none" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all" {
  name = "Managed-AllViewer" # cả Host và các header của websocket: trang dự báo cần
}

resource "aws_cloudfront_distribution" "web" {
  count           = local.web
  comment         = var.name
  enabled         = true
  http_version    = "http2and3"
  is_ipv6_enabled = true
  price_class     = "PriceClass_200" # có châu Á

  origin {
    origin_id   = "host"
    domain_name = aws_eip.host[0].public_dns
    custom_origin_config {
      http_port              = module.task.host_ports.navbar
      https_port             = 443
      origin_protocol_policy = "http-only" # máy không có chứng chỉ riêng; mật khẩu và cookie đã bị bỏ trước đoạn này
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  default_cache_behavior {
    target_origin_id         = "host"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"] # CloudFront chỉ có bộ này khi cần POST; nginx chặn phần ghi
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = data.aws_cloudfront_cache_policy.none.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.login[0].arn
    }
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
