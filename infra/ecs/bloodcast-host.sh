#!/bin/bash
# Lệnh vận hành trên máy EC2, chạy bằng root:
#   bloodcast-host install <SHA>                    cài gói phát hành và dữ liệu Zenodo (kiểm tra SHA-256)
#   bloodcast-host flows <lệnh...>                  chạy `python -m bloodcast.flows <lệnh>` trong scheduler
#   bloodcast-host backup <kho> <image>             sao lưu lên S3; service phải đã dừng
#   bloodcast-host restore <kho> <image> <tệp.tar>  thay trạng thái bằng bản sao lưu; service phải đã dừng
set -euo pipefail

ROOT=${BLOODCAST_ROOT:-/srv/bloodcast}
fail() { echo "bloodcast-host: $*" >&2; exit 1; }
# shellcheck source=/dev/null
. "${BLOODCAST_HOST_ENV:-/etc/bloodcast-host.env}"

WORK=
trap '[ -z "$WORK" ] || rm -rf "$WORK"' EXIT

# Địa chỉ của máy trên mạng bridge mà task/main.tf ghi vào extraHosts của container.
GATEWAY=172.17.0.1
require_gateway() {
  ip -4 -o addr show docker0 | grep -qF " $GATEWAY/" || fail "docker0 không có địa chỉ $GATEWAY; sửa gateway trong task/main.tf và script này"
}

container() { docker ps -q --filter "label=com.amazonaws.ecs.container-name=$1"; }

install_release() {
  local sha=$1 dest="$ROOT/releases/$1" config store
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || fail "cần SHA đầy đủ 40 ký tự"
  [ -e "$ROOT/.host-ready" ] || fail "máy chưa chuẩn bị xong; xem /var/log/cloud-init-output.log"
  require_gateway
  mkdir -p "$ROOT/releases" "$ROOT/zenodo"
  if [ ! -d "$dest" ]; then
    WORK=$(mktemp -d "$ROOT/releases/.new.XXXXXX")
    aws s3 cp --region "$REGION" "s3://$BUCKET/releases/release-$sha.tar.gz" "$WORK/release.tar.gz"
    tar --no-same-owner -xzf "$WORK/release.tar.gz" -C "$WORK"
    rm "$WORK/release.tar.gz"
    [ "$(git --git-dir "$WORK/release.git" rev-parse HEAD)" = "$sha" ] || fail "gói không phải commit $sha"
    git --git-dir "$WORK/release.git" fsck --no-dangling
    git clone --quiet "$WORK/release.git" "$WORK/app"
    chmod -R u=rwX,go=rX "$WORK"
    mv "$WORK" "$dest"
    WORK=
  fi
  install_zenodo "$dest/app/demo"
  # Mỗi năm phát lại có trạng thái riêng. UID là người dùng trong từng image: app 1000, Grafana 472, Prometheus 65534.
  for config in "$dest"/app/configs/public/ops_zenodo_{prod2019,rehearsal2018}.yaml; do
    store=$(sed -n 's/^store_name: *\([A-Za-z0-9_-]*\).*/\1/p' "$config")
    [ -n "$store" ] || fail "không đọc được store_name trong $config"
    install -d -o 1000 -g 1000 "$ROOT/state/$store"/{ops,mlflow,prefect}
    install -d -o 472 -g 0 "$ROOT/state/$store/grafana"
    install -d -o 65534 -g 65534 "$ROOT/state/$store/prometheus"
  done
  echo "Đã cài $sha"
}

# Địa chỉ và mã băm lấy từ script demo của chính commit đó.
install_zenodo() {
  local demo=$1 name url zip_sum csv_sum csv
  value() { sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" "$demo"; }
  url=$(value URL) zip_sum=$(value ZIP_SHA256) csv_sum=$(value CSV_SHA256)
  csv=$(value CSV); name=${csv##*/}
  csv="$ROOT/zenodo/${csv#\$DATA/}"
  [[ $url == https://* && $zip_sum =~ ^[0-9a-f]{64}$ && $csv_sum =~ ^[0-9a-f]{64}$ && $name == *.csv ]] || fail "không đọc được nguồn dữ liệu trong $demo"
  if [ ! -f "$csv" ]; then
    WORK=$(mktemp -d "$ROOT/zenodo/.new.XXXXXX")
    curl -fL --retry 3 -o "$WORK/data.zip" "$url"
    echo "$zip_sum  $WORK/data.zip" | sha256sum -c --quiet -
    python3 -I -c 'import sys, zipfile
z = zipfile.ZipFile(sys.argv[1]); name = next(n for n in z.namelist() if n.endswith("/" + sys.argv[2]))
open(sys.argv[3], "wb").write(z.read(name))' "$WORK/data.zip" "$name" "$WORK/data.csv"
    echo "$csv_sum  $WORK/data.csv" | sha256sum -c --quiet -
    mkdir -p "$(dirname "$csv")"
    mv "$WORK/data.csv" "$csv"
    rm -rf "$WORK"
    WORK=
  fi
  echo "$csv_sum  $csv" | sha256sum -c --quiet -
  chmod -R u=rwX,go=rX "$ROOT/zenodo"
}

# Chép một thời điểm duy nhất chỉ đúng khi không còn ai ghi.
require_stopped() {
  local name
  for name in bootstrap scheduler mlflow prefect-server; do
    [ -z "$(container "$name")" ] || fail "$name đang chạy; dừng service trước (README, mục Sao lưu)"
  done
  [ -d "$ROOT/state/$1/ops" ] || fail "không có kho $1"
}

store_tool() {  # store_tool <kho> <image> <lệnh...>
  local state="$ROOT/state/$1" image=$2
  shift 2
  docker run --rm -i --network none -v "$state/ops:/ops" -v "$state/mlflow:/mlflow" -v "$state/prefect:/prefect" \
    "$image" python -m bloodcast.ops.store "$@"
}

pull() { aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${1%%/*}" >/dev/null && docker pull --quiet "$1"; }

PARTS=(--part ops=/ops --part mlflow=/mlflow --part prefect=/prefect)

case "${1:-}" in
  install)
    [ $# -eq 2 ] || fail "install <SHA>"
    install_release "$2" ;;
  flows)
    shift
    id=$(container scheduler)
    [ -n "$id" ] || fail "scheduler không chạy"
    exec docker exec -i "$id" python -m bloodcast.flows "$@" ;;
  backup)
    [ $# -eq 3 ] || fail "backup <kho> <image>"
    require_stopped "$2"
    pull "$3"
    mkdir -p "$ROOT/backups"
    file="$ROOT/backups/$2-$(date -u +%Y%m%dT%H%M%SZ).tar"
    store_tool "$2" "$3" backup "${PARTS[@]}" >"$file.part"
    store_tool "$2" "$3" verify <"$file.part"
    mv "$file.part" "$file"
    aws s3 cp --region "$REGION" "$file" "s3://$BUCKET/backups/"
    echo "Đã sao lưu $file" ;;
  restore)
    [ $# -eq 4 ] || fail "restore <kho> <image> <tệp.tar>"
    require_stopped "$2"
    pull "$3"
    store_tool "$2" "$3" verify <"$4"
    store_tool "$2" "$3" restore "${PARTS[@]}" <"$4" ;;
  *) fail "lệnh: install, flows, backup, restore" ;;
esac
