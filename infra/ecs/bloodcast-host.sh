#!/bin/bash
# Lệnh vận hành trên máy EC2, chạy bằng root:
#   bloodcast-host install <SHA>                    cài gói phát hành và dữ liệu Zenodo (kiểm tra SHA-256)
#   bloodcast-host flows <lệnh...>                  chạy `python -m bloodcast.flows <lệnh>` trong scheduler
#   bloodcast-host backup-live                      tạm ngừng lịch, sao lưu lên S3, chạy tiếp; không dừng dịch vụ
#   bloodcast-host backup <kho> <image>             sao lưu lên S3; service phải đã dừng
#   bloodcast-host restore-check <image> <tệp>      tải backups/<tệp> từ S3, khôi phục thử vào thư mục tạm, không đụng dữ liệu thật
#   bloodcast-host restore <kho> <image> <tệp.tar>  thay trạng thái bằng bản sao lưu; service phải đã dừng
#   bloodcast-host watch                            kiểm tra máy và cảnh báo của Prometheus, gửi email khi có thay đổi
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

store_tool() {  # store_tool <thư mục trạng thái> <image> <lệnh...>
  local state=$1 image=$2
  shift 2
  docker run --rm -i --network none -v "$state/ops:/ops" -v "$state/mlflow:/mlflow" -v "$state/prefect:/prefect" \
    "$image" python -m bloodcast.ops.store "$@"
}

pull() { aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${1%%/*}" >/dev/null && docker pull --quiet "$1"; }

PARTS=(--part ops=/ops --part mlflow=/mlflow --part prefect=/prefect)

save_backup() {  # save_backup <kho> <image>
  local state="$ROOT/state/$1" file
  mkdir -p "$ROOT/backups"
  file="$ROOT/backups/$1-$(date -u +%Y%m%dT%H%M%SZ).tar"
  store_tool "$state" "$2" backup "${PARTS[@]}" >"$file.part"
  store_tool "$state" "$2" verify <"$file.part"
  mv "$file.part" "$file"
  aws s3 cp --region "$REGION" "$file" "s3://$BUCKET/backups/"
  touch "$ROOT/backups/.uploaded"
  # Trên máy chỉ giữ ba bản mới nhất; các bản cũ hơn đã có trên S3.
  find "$ROOT/backups" -name "$1-*.tar" | sort -r | tail -n +4 | while read -r old; do rm -f "$old"; done
  echo "Đã sao lưu $file"
}

flows() { docker exec -i "$SCHEDULER" python -m bloodcast.flows "$@"; }

# Sau `quiesce` không còn lượt chạy nào, nên ba kho được chép ở cùng một trạng thái dù dịch vụ vẫn mở.
backup_live() {
  local image state paused
  SCHEDULER=$(container scheduler)
  [ -n "$SCHEDULER" ] || fail "scheduler không chạy; dùng lệnh backup"
  image=$(docker inspect -f '{{.Config.Image}}' "$SCHEDULER")
  state=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/ops"}}{{.Source}}{{end}}{{end}}' "$SCHEDULER")
  state=${state%/ops}
  [ "$state" = "$ROOT/state/${state##*/}" ] || fail "không nhận ra kho đang chạy"
  paused=$(flows status | python3 -I -c 'import json, sys; print(json.loads(sys.stdin.read().strip().splitlines()[-1])["prefect"]["schedule_paused"])')
  # Lịch đang chạy thì luôn được chạy lại, kể cả khi sao lưu lỗi. Người vận hành đã tạm ngừng thì giữ nguyên.
  case "$paused" in
    False) trap 'flows schedule --resume >/dev/null || echo "bloodcast-host: chưa chạy lại được lịch" >&2' EXIT ;;
    True) ;;
    *) fail "không đọc được trạng thái lịch" ;;
  esac
  flows quiesce --timeout 900
  save_backup "${state##*/}" "$image"
}

restore_check() {  # restore_check <image> <tệp trên S3>
  [[ $2 != */* && $2 == *.tar ]] || fail "chỉ nhận tên tệp trong backups/"
  WORK=$(mktemp -d "$ROOT/.restore-check.XXXXXX")
  aws s3 cp --region "$REGION" "s3://$BUCKET/backups/$2" "$WORK/backup.tar"
  install -d -o 1000 -g 1000 "$WORK"/{ops,mlflow,prefect}
  chmod 755 "$WORK"
  store_tool "$WORK" "$1" verify <"$WORK/backup.tar"
  store_tool "$WORK" "$1" restore "${PARTS[@]}" <"$WORK/backup.tar"
  python3 -I - "$WORK" <<'PY'
import pathlib, sqlite3, sys
stores = sorted(p for p in pathlib.Path(sys.argv[1]).glob("*/**/*.db"))
if not {"ops", "mlflow", "prefect"} <= {p.relative_to(sys.argv[1]).parts[0] for p in stores}:
    sys.exit("thiếu kho SQLite trong bản sao lưu")
for p in stores:
    db = sqlite3.connect(p)
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        sys.exit(f"{p.name} hỏng")
    tables = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    print(p.relative_to(sys.argv[1]), tables, "bảng, integrity_check ok")
PY
  echo "Khôi phục thử đạt: $2"
}

# In mỗi vấn đề một dòng, không kèm số đo để không gửi lại email khi chỉ con số thay đổi.
problems() {
  local free path name health
  free=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' "${MEMINFO:-/proc/meminfo}")
  [ "$free" -ge 512 ] || echo "RAM trống dưới 512 MiB"
  for path in / "$ROOT"; do
    [ "$(df -Pk "$path" | awk 'END {print int($3 * 100 / ($3 + $4))}')" -lt 80 ] || echo "ổ đĩa $path đầy trên 80%"
  done
  if [ -n "$(container scheduler)" ]; then
    for name in mlflow prefect-server scheduler verifier api dashboard prometheus grafana; do
      [ -n "$(container "$name")" ] || echo "container $name không chạy"
    done
    health=$(docker ps -q --filter health=unhealthy)
    [ -z "$health" ] || echo "có container không khỏe"
    curl -fsS --max-time 10 http://127.0.0.1:9090/api/v1/alerts | python3 -I -c '
import json, sys
for name in sorted({a["labels"]["alertname"] for a in json.load(sys.stdin)["data"]["alerts"] if a["state"] == "firing"}):
    print("Prometheus:", name)' || echo "không đọc được cảnh báo của Prometheus"
    if [ -n "$(find "$ROOT/backups/.uploaded" -mmin +1560 2>/dev/null)" ]; then echo "bản sao lưu gần nhất đã quá 26 giờ"; fi
  fi
  ! systemctl is-failed --quiet bloodcast-backup.service || echo "lần sao lưu tự động gần nhất bị lỗi"
}

watch_host() {
  local now last="$ROOT/.watch"
  now=$(problems)
  [ -e "$last" ] || : >"$last"
  [ "$now" != "$(cat "$last")" ] || return 0
  aws sns publish --region "$REGION" --topic-arn "$TOPIC" --subject "bloodcast: $([ -n "$now" ] && echo "co van de" || echo "da on dinh")" \
    --message "${now:-Không còn vấn đề nào.}" >/dev/null
  printf '%s\n' "$now" >"$last"  # chỉ ghi khi đã gửi được; gửi lỗi thì lần sau thử lại
}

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
    save_backup "$2" "$3" ;;
  backup-live) backup_live ;;
  restore-check)
    [ $# -eq 3 ] || fail "restore-check <image> <tệp>"
    pull "$2"
    restore_check "$2" "$3" ;;
  watch) watch_host ;;
  restore)
    [ $# -eq 4 ] || fail "restore <kho> <image> <tệp.tar>"
    require_stopped "$2"
    pull "$3"
    store_tool "$ROOT/state/$2" "$3" verify <"$4"
    store_tool "$ROOT/state/$2" "$3" restore "${PARTS[@]}" <"$4" ;;
  *) fail "lệnh: install, flows, backup-live, backup, restore-check, restore, watch" ;;
esac
