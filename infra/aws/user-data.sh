#!/bin/bash
# Chạy một lần khi máy EC2 khởi động lần đầu. Chỉ cài công cụ; không chứa secret, không khởi động ứng dụng.
set -euo pipefail

# Đệm cho lúc train và verify chạy cùng lúc trên máy 8 GB.
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-buildx docker-compose-v2 git
systemctl enable --now docker
snap install aws-cli --classic

install -d -m 0755 /opt/bloodcast
touch /opt/bloodcast/.host-ready
