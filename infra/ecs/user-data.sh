#!/bin/bash
# Chạy một lần khi máy khởi động lần đầu. Không chứa secret. Terraform điền $${...} viết thường.
set -euo pipefail

cat >/etc/ecs/ecs.config <<'CONFIG'
ECS_CLUSTER=${cluster}
ECS_RESERVED_MEMORY=384
# Ghi nhật ký bằng execution role; thiếu dòng này thì ECS dùng quyền của máy, vốn không có quyền ghi.
ECS_ENABLE_AWSLOGS_EXECUTIONROLE_OVERRIDE=true
ECS_AVAILABLE_LOGGING_DRIVERS=["json-file","awslogs"]
CONFIG

# Máy nhỏ: đệm cho lúc nhiều dịch vụ khởi động cùng lúc.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 600 /swapfile
  mkswap /swapfile
  echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi
swapon -a

dnf install -y amazon-ssm-agent
systemctl enable --now amazon-ssm-agent
