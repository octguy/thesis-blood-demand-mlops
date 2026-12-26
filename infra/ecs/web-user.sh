#!/usr/bin/env bash
# Người được xem phần Vận hành và Mô hình của trang công khai. Chạy trong terminal của bạn: mật khẩu chỉ hiện ở đó, một lần.
#   ./web-user.sh add TÊN       tạo người dùng, hoặc cấp mật khẩu mới (phiên cũ hết hiệu lực)
#   ./web-user.sh remove TÊN
#   ./web-user.sh list
# Cần: đã apply với web_enabled = true, có aws CLI, jq, openssl.
set -euo pipefail
cd "$(dirname "$0")"
action=${1:-} name=${2:-}
case "$action" in add | remove) ;; list) name=- ;; *) sed -n '2,6p' "$0"; exit 2 ;; esac
[ "$action" = list ] || [[ "$name" =~ ^[a-z0-9-]{1,32}$ ]] || { echo "Tên chỉ gồm a-z, 0-9 và dấu -, tối đa 32 ký tự" >&2; exit 2; }

store=$(terraform output -raw web_store)
kvs() { aws cloudfront-keyvaluestore "$1" --kvs-arn "$store" "${@:2}" --output json; }
keys=$(kvs list-keys | jq -r '.Items[]?.Key')
has() { grep -qxF -- "$1" <<<"$keys"; }
# Giá trị đi qua stdin, không nằm trên dòng lệnh nơi chương trình khác đọc được.
write() { kvs update-keys --if-match "$(kvs describe-key-value-store | jq -r .ETag)" --cli-input-json file:///dev/stdin >/dev/null; }

case "$action" in
  list) sed -n 's/^user\.//p' <<<"$keys" ;;
  remove)
    has "user.$name" || { echo "Không có $name" >&2; exit 1; }
    jq -n --arg k "user.$name" '{Deletes: [{Key: $k}]}' | write
    echo "Đã xóa $name" ;;
  add)
    password=$(openssl rand -hex 12) salt=$(openssl rand -hex 16)
    hash=$(printf '%s%s' "$salt" "$password" | openssl dgst -sha256 -r | cut -d' ' -f1)
    # Khóa giữa CloudFront và máy: cùng giá trị mà ECS đưa cho nginx.
    origin=$(aws ssm get-parameter --name /bloodcast/web-key --with-decryption --query Parameter.Value --output text)
    session=""
    has session-key || session=$(openssl rand -hex 32)
    ORIGIN=$origin SESSION=$session RECORD=$salt:$hash jq -n --arg k "user.$name" \
      '{Puts: ([{Key: $k, Value: env.RECORD}, {Key: "origin-key", Value: env.ORIGIN}] + (if env.SESSION == "" then [] else [{Key: "session-key", Value: env.SESSION}] end))}' | write
    echo "Tên:      $name"
    echo "Mật khẩu: $password"
    echo "Có hiệu lực sau vài giây. Gửi qua kênh riêng; quên thì chạy lại lệnh này." ;;
esac
