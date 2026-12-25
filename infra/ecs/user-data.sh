#!/bin/bash
# Chạy một lần khi máy khởi động lần đầu. Không chứa secret. Terraform điền các biến $${...} viết thường.
set -euo pipefail

# ECS agent chỉ được chạy khi ổ dữ liệu đã gắn; nếu không, container sẽ ghi vào ổ hệ điều hành và mất lịch sử.
mkdir -p /etc/systemd/system/ecs.service.d /srv/bloodcast /etc/ecs
cat >/etc/systemd/system/ecs.service.d/data.conf <<'EOF'
[Unit]
RequiresMountsFor=/srv/bloodcast
ConditionPathIsMountPoint=/srv/bloodcast
EOF
systemctl daemon-reload
cat >/etc/ecs/ecs.config <<'EOF'
ECS_CLUSTER=${cluster}
ECS_RESERVED_MEMORY=256
ECS_AVAILABLE_LOGGING_DRIVERS=["json-file","awslogs"]
EOF

cat >/etc/bloodcast-host.env <<'EOF'
REGION=${region}
BUCKET=${bucket}
CLUSTER=${cluster}
EOF
cat >/usr/local/bin/bloodcast-host <<'BLOODCAST_HOST_SCRIPT'
${host_script}
BLOODCAST_HOST_SCRIPT
chmod 0755 /usr/local/bin/bloodcast-host

dnf install -y amazon-ssm-agent awscli-2 git-core
systemctl enable --now amazon-ssm-agent

# Đệm cho lúc train và verify chạy cùng lúc.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=4096 status=none
  chmod 600 /swapfile
  mkswap /swapfile
  echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi
swapon -a

# Terraform gắn ổ dữ liệu sau khi máy đã bật, nên phải chờ.
volume=${volume_id}
device=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_$(echo "$volume" | tr -d -)
for _ in $(seq 120); do [ -e "$device" ] && break; sleep 5; done
[ -e "$device" ]
# Chỉ định dạng ổ trắng. blkid trả 2 khi không thấy hệ tệp nào; mọi lỗi khác thì dừng.
status=0
blkid -p "$device" || status=$?
case "$status" in 0) ;; 2) mkfs.ext4 -q "$device" ;; *) exit 1 ;; esac
udevadm settle
echo "UUID=$(blkid -p -s UUID -o value "$device") /srv/bloodcast ext4 defaults,nofail 0 2" >>/etc/fstab
systemctl daemon-reload
mount /srv/bloodcast
touch /srv/bloodcast/.host-ready
