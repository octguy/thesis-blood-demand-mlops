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
ECS_RESERVED_MEMORY=512
# Ghi nhật ký bằng execution role; thiếu dòng này thì ECS dùng quyền của máy, vốn không có quyền ghi.
ECS_ENABLE_AWSLOGS_EXECUTIONROLE_OVERRIDE=true
ECS_AVAILABLE_LOGGING_DRIVERS=["json-file","awslogs"]
EOF

cat >/etc/bloodcast-host.env <<'EOF'
REGION=${region}
BUCKET=${bucket}
CLUSTER=${cluster}
TOPIC=${topic}
EOF
# Nén vì EC2 chỉ nhận tối đa 16 KB user-data.
base64 -d <<'BLOODCAST_HOST_SCRIPT' | gzip -d >/usr/local/bin/bloodcast-host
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

# Máy tự kiểm tra mỗi 5 phút, tự sao lưu mỗi ngày (lần đầu sau 3 giờ chạy; máy thường không bật cả ngày).
unit() {
  # After=docker: khi tắt máy, lượt sao lưu được dừng trước Docker nên còn kịp trả lại lịch.
  printf '[Unit]\nDescription=bloodcast %s\nAfter=docker.service\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/bloodcast-host %s\n' "$1" "$2" >"/etc/systemd/system/bloodcast-$1.service"
  printf '[Unit]\nDescription=bloodcast %s\n[Timer]\nOnBootSec=%s\nOnUnitActiveSec=%s\n[Install]\nWantedBy=timers.target\n' "$1" "$3" "$4" >"/etc/systemd/system/bloodcast-$1.timer"
}
unit watch watch 10min 5min
unit backup backup-live 3h 24h
systemctl daemon-reload
systemctl enable --now bloodcast-watch.timer bloodcast-backup.timer
