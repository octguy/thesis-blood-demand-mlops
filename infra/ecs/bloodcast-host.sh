#!/bin/bash
# Lệnh vận hành trên máy EC2, chạy bằng root:
#   bloodcast-host install <SHA>                    cài gói phát hành và dữ liệu Zenodo (kiểm tra SHA-256)
#   bloodcast-host flows <lệnh...>                  chạy `python -m bloodcast.flows <lệnh>` trong scheduler. Luôn tạm ngừng và
#                                                   chạy lại lịch bằng lệnh này, không qua giao diện Prefect: xem README, mục 6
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
OWED=  # khác rỗng: chính lượt này đã tạm ngừng lịch và còn phải trả lại
cleanup() {
  local status=$?
  [ -z "$WORK" ] || rm -rf "$WORK"
  [ -z "$OWED" ] || give_back || status=1
  exit "$status"
}
trap cleanup EXIT
trap 'exit 143' HUP INT TERM

# Khóa do nhân hệ điều hành giữ: tiến trình chết hay mất điện thì tự nhả, không bao giờ để lại khóa cũ.
lock() {  # lock <fd> <số giây chờ>
  python3 -I -c 'import fcntl, sys, time
fd, end = int(sys.argv[1]), time.monotonic() + float(sys.argv[2])
while True:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except BlockingIOError:
        if time.monotonic() >= end:
            sys.exit(1)
        time.sleep(0.05)' "$1" "$2"
}
# Mỗi lúc một việc cần trạng thái đứng yên hoặc làm nó thay đổi.
job_lock() {
  exec 8>>"$ROOT/.job.lock"
  lock 8 5 || fail "đang có lệnh sao lưu, khôi phục hoặc vận hành khác; đợi nó xong rồi thử lại"
  # Lệnh bị giết thì container của nó vẫn có thể còn chạy.
  [ -z "$(docker ps -q --filter label=bloodcast.store-tool)" ] || fail "container sao lưu hoặc khôi phục của lượt trước còn chạy; đợi nó xong (docker ps)"
}
# Chỉ giữ trong chốc lát, để không ai đổi lịch giữa lúc đọc và lúc ghi.
schedule_lock() { exec 9>>"$ROOT/.schedule.lock"; lock 9 60 || fail "không khóa được lịch"; }
schedule_unlock() { exec 9>&-; }

# Ép xuống đĩa: mất điện ngay sau đó thì vẫn còn.
durable() {
  python3 -I -c 'import os, sys
for path in sys.argv[1:]:
    fd = os.open(path, os.O_RDONLY)
    os.fsync(fd)
    os.close(fd)' "$@"
}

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
  # Task chạy trước khi cài gói thì Docker tự tạo sẵn các thư mục rỗng ở đây; đó không phải bản đã cài.
  if [ -d "$dest" ] && [ ! -e "$dest/app/demo" ]; then
    [ -z "$(find "$dest" ! -type d -print -quit)" ] || fail "$dest dở dang nhưng có tệp; xem lại rồi tự chuyển nó đi chỗ khác"
    rm -rf "$dest"
    echo "Task đã chạy trước khi cài gói: cài xong phải cho ECS chạy lại task (README, mục 7)."
  fi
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

# Mất điện giữa lúc khôi phục để lại các thư mục này; dữ liệu đang dùng có thể lẫn hai thời điểm.
require_whole() { ! compgen -G "$ROOT/state/$1/*/.restore-*" >/dev/null || fail "lần khôi phục kho $1 bị ngắt giữa chừng; xem README, mục 6"; }

store_tool() {  # store_tool <thư mục trạng thái> <image> <lệnh...>
  local state=$1 image=$2
  shift 2
  # Không ghi nhật ký: stdout là cả bản sao lưu, Docker sẽ chép nó vào ổ hệ thống.
  docker run --rm -i --network none --log-driver none --label bloodcast.store-tool -v "$state/ops:/ops" -v "$state/mlflow:/mlflow" -v "$state/prefect:/prefect" \
    "$image" python -m bloodcast.ops.store "$@"
}

pull() { aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${1%%/*}" >/dev/null && docker pull --quiet "$1"; }

PARTS=(--part ops=/ops --part mlflow=/mlflow --part prefect=/prefect)

pack() {  # pack <kho> <image>: tạo bản sao lưu và kiểm tra; chưa mang tên .tar thì chưa dùng được
  local state="$ROOT/state/$1"
  mkdir -p "$ROOT/backups"
  rm -f "$ROOT/backups/$1-"*.tar.part  # của lượt bị ngắt; đang giữ khóa nên không phải của lượt khác
  FILE="$ROOT/backups/$1-$(date -u +%Y%m%dT%H%M%SZ).tar"
  store_tool "$state" "$2" backup "${PARTS[@]}" >"$FILE.part"
  store_tool "$state" "$2" verify <"$FILE.part"
}

publish() {  # publish <kho>
  durable "$FILE.part"
  mv "$FILE.part" "$FILE"
  durable "$ROOT/backups"
  aws s3 cp --region "$REGION" "$FILE" "s3://$BUCKET/backups/"
  touch "$ROOT/backups/.uploaded"
  # Trên máy chỉ giữ ba bản mới nhất; bản mới nhất vừa lên S3.
  find "$ROOT/backups" -name "$1-*.tar" | sort -r | tail -n +4 | while read -r old; do rm -f "$old"; done
  echo "Đã sao lưu $FILE"
}

flows() { docker exec -i "$SCHEDULER" python -m bloodcast.flows "$@"; }

schedule_paused() {  # True, False, hoặc bất cứ thứ gì khác khi không biết
  flows status | python3 -I -c 'import json, sys
print(json.loads(sys.stdin.read().strip().splitlines()[-1])["prefect"].get("schedule_paused"))'
}

DECIDE="xem \`bloodcast-host flows status\`, rồi chọn \`flows schedule --resume\` hoặc \`flows schedule --pause\` (README, mục 6)"

# Tìm scheduler đang chạy và kho của nó. Tệp HOLD nằm cạnh kho và nghĩa là: lịch do một lượt sao lưu tạm ngừng, chưa ai trả lại.
find_scheduler() {
  SCHEDULER=$(container scheduler)
  [ -n "$SCHEDULER" ] || fail "scheduler không chạy"
  STATE=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/ops"}}{{.Source}}{{end}}{{end}}' "$SCHEDULER")
  STATE=${STATE%/ops}
  [ "$STATE" = "$ROOT/state/${STATE##*/}" ] && [ -d "$STATE" ] || fail "không nhận ra kho đang chạy"
  HOLD="$STATE/.backup-hold"
}

# Chỉ bật lại lịch khi chắc chắn chính lượt này đã tạm ngừng nó và từ đó chưa ai quyết định khác. Còn lại thì để nguyên và báo.
give_back() {
  OWED=
  schedule_lock
  if [ ! -e "$HOLD" ]; then
    echo "Người vận hành đã tạm ngừng lịch trong lúc sao lưu; giữ nguyên."
  elif [ "$(schedule_paused)" = True ] && flows schedule --resume >/dev/null; then
    rm -f "$HOLD"
  else
    echo "bloodcast-host: không chắc trạng thái lịch nên không bật lại; $DECIDE" >&2
    schedule_unlock
    return 1
  fi
  schedule_unlock
}

# Sau `quiesce` không còn lượt chạy nào, nên ba kho được chép ở cùng một trạng thái dù dịch vụ vẫn mở.
backup_live() {
  local image store
  job_lock
  find_scheduler
  store=${STATE##*/}
  require_whole "$store"
  image=$(docker inspect -f '{{.Config.Image}}' "$SCHEDULER")
  schedule_lock
  case "$(schedule_paused)" in
    False)
      [ ! -e "$HOLD" ] || fail "lượt sao lưu trước bị ngắt nhưng lịch lại đang chạy; $DECIDE"
      # Ghi dấu xuống đĩa TRƯỚC khi tạm ngừng: mất điện lúc nào cũng còn biết ai đã tạm ngừng.
      date -u +%Y-%m-%dT%H:%M:%SZ >"$HOLD"
      durable "$HOLD" "$STATE"
      OWED=1
      flows schedule --pause >/dev/null ;;
    True) ;;  # người vận hành, hoặc một lượt bị ngắt: vẫn sao lưu, không bật lại
    *) fail "không đọc được trạng thái lịch" ;;
  esac
  schedule_unlock
  flows quiesce --timeout 900
  pack "$store" "$image"
  if [ "$(schedule_paused)" != True ]; then
    rm -f "$FILE.part"
    fail "lịch bị bật trong lúc sao lưu; bỏ bản này vì ba kho có thể lệch nhau"
  fi
  [ -z "$OWED" ] || give_back
  publish "$store"
}

operator_flows() {
  find_scheduler
  case "$*" in
    status* | ready* | schedule) flows "$@" ;;
    "schedule --pause" | quiesce*)
      # Người vận hành muốn dừng: xóa dấu trước, để lượt sao lưu đang chạy không bật lại.
      schedule_lock
      rm -f "$HOLD"
      flows schedule --pause
      schedule_unlock
      [ "$1" != quiesce ] || flows "$@" ;;
    "schedule --resume")
      job_lock  # đang sao lưu thì không được bật
      schedule_lock
      flows schedule --resume
      rm -f "$HOLD"
      schedule_unlock ;;
    "" | -* | schedule*) fail "tên lệnh phải đứng đầu; schedule chỉ nhận đúng một trong --pause, --resume" ;;
    *) job_lock; flows "$@" ;;
  esac
}

restore_check() {  # restore_check <image> <tệp trên S3>
  [[ $2 != */* && $2 == *.tar ]] || fail "chỉ nhận tên tệp trong backups/"
  rm -rf "$ROOT"/.restore-check.*  # của lượt bị ngắt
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
  # Khi khóa còn bận thì dấu là của lượt đang chạy, không phải sự cố.
  (
    exec 8>>"$ROOT/.job.lock"
    lock 8 0 || exit 0
    for path in "$ROOT"/state/*; do
      [ ! -e "$path/.backup-hold" ] || echo "sao lưu kho ${path##*/} bị ngắt; lịch chưa được bật lại: $DECIDE"
      ! compgen -G "$path/*/.restore-*" >/dev/null || echo "khôi phục kho ${path##*/} bị ngắt giữa chừng; đừng bật service (README, mục 6)"
    done
  )
  free=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' "${MEMINFO:-/proc/meminfo}")
  [ "$free" -ge 512 ] || echo "RAM trống dưới 512 MiB"
  for path in / "$ROOT"; do
    [ "$(df -Pk "$path" | awk 'END {print int($3 * 100 / ($3 + $4))}')" -lt 80 ] || echo "ổ đĩa $path đầy trên 80%"
  done
  if [ -n "$(container scheduler)" ]; then
    for name in mlflow prefect-server scheduler verifier api dashboard prometheus; do
      [ -n "$(container "$name")" ] || echo "container $name không chạy"
    done
    health=$(docker ps -q --filter health=unhealthy)
    [ -z "$health" ] || echo "có container không khỏe"
    curl -fsS --max-time 10 http://127.0.0.1:9090/api/v1/alerts | python3 -I -c '
import json, sys
for name in sorted({a["labels"]["alertname"] for a in json.load(sys.stdin)["data"]["alerts"] if a["state"] == "firing"}):
    print("Prometheus:", name)' || echo "không đọc được cảnh báo của Prometheus"
    # Chưa có bản nào thì tính từ lúc máy chuẩn bị xong.
    path="$ROOT/backups/.uploaded"
    [ -e "$path" ] || path="$ROOT/.host-ready"
    [ -z "$(find "$path" -mmin +1560)" ] || echo "đã quá 26 giờ không có bản sao lưu mới"
  elif [ -z "$(container bootstrap)" ] && compgen -G "$ROOT/state/*/ops/*.db" >/dev/null; then
    # Từng chạy mà giờ không còn. Phải nói ra, nếu không mọi vấn đề phía trên biến mất và máy gửi nhầm email "đã ổn định".
    echo "scheduler không chạy: ứng dụng đã dừng hoặc task đang được thay"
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
    operator_flows "$@" ;;
  backup)
    [ $# -eq 3 ] || fail "backup <kho> <image>"
    job_lock
    require_stopped "$2"
    require_whole "$2"
    pull "$3"
    pack "$2" "$3"
    publish "$2" ;;
  backup-live) backup_live ;;
  restore-check)
    [ $# -eq 3 ] || fail "restore-check <image> <tệp>"
    job_lock
    pull "$2"
    restore_check "$2" "$3" ;;
  watch) watch_host ;;
  restore)
    [ $# -eq 4 ] || fail "restore <kho> <image> <tệp.tar>"
    job_lock
    require_stopped "$2"
    require_whole "$2"
    # Bản của năm khác vẫn đúng mã băm; khôi phục nó là mất kho đang có.
    [[ ${4##*/} == "$2"-*.tar ]] || fail "${4##*/} không phải bản sao lưu của kho $2 (tên phải là $2-<giờ>.tar)"
    pull "$3"
    store_tool "$ROOT/state/$2" "$3" verify <"$4"
    store_tool "$ROOT/state/$2" "$3" restore "${PARTS[@]}" <"$4" ;;
  *) fail "lệnh: install, flows, backup-live, backup, restore-check, restore, watch" ;;
esac
