#!/usr/bin/env bash
# Người được xem trang công khai. Chạy trong terminal của bạn: mật khẩu chỉ hiện ở đó, một lần.
#   ./web-user.sh add TÊN       tạo người dùng, hoặc cấp mật khẩu mới (phiên cũ hết hiệu lực)
#   ./web-user.sh remove TÊN
#   ./web-user.sh list
#   ./web-user.sh cloudflare TÊN_MIỀN   đăng nhập bằng Cloudflare Access thay cho mật khẩu; chạy lại thì đổi khóa
# Cần: đã apply với web_enabled = true, có aws CLI, jq, openssl. Lệnh cuối cần thêm CLOUDFLARE_API_TOKEN và CLOUDFLARE_ACCOUNT_ID.
set -euo pipefail
cd "$(dirname "$0")"
action=${1:-} name=${2:-}
case "$action" in add | remove) ;; list) name=- ;; cloudflare) host=$name name=- ;; *) sed -n '2,7p' "$0"; exit 2 ;; esac
[[ "$name" =~ ^[a-z0-9-]{1,32}$ ]] || { echo "Tên chỉ gồm a-z, 0-9 và dấu -, tối đa 32 ký tự" >&2; exit 2; }

store=$(terraform output -raw web_store)
kvs() { aws cloudfront-keyvaluestore "$1" --kvs-arn "$store" "${@:2}" --output json; }
keys=$(kvs list-keys | jq -r '.Items[]?.Key')
has() { grep -qxF -- "$1" <<<"$keys"; }
# Giá trị đi qua stdin, không nằm trên dòng lệnh nơi chương trình khác đọc được.
write() { kvs update-keys --if-match "$(kvs describe-key-value-store | jq -r .ETag)" --cli-input-json file:///dev/stdin >/dev/null; }
# Khóa giữa CloudFront và máy: cùng giá trị mà ECS đưa cho nginx.
origin_key() { aws ssm get-parameter --name /bloodcast/web-key --with-decryption --query Parameter.Value --output text; }

# cloudflare METHOD ĐƯỜNG_DẪN, nội dung (nếu có) ở stdin. Token đi qua một ống riêng, không nằm trên dòng lệnh.
cloudflare() {
  local body=() reply
  [ "$1" = GET ] || body=(-H 'Content-Type: application/json' --data-binary @-)
  reply=$(curl -sS -m 30 -X "$1" -K <(printf 'header = "Authorization: Bearer %s"\n' "$CLOUDFLARE_API_TOKEN") ${body[@]+"${body[@]}"} "https://api.cloudflare.com/client/v4$2")
  jq -e .success >/dev/null <<<"$reply" || { echo "Cloudflare từ chối $1 $2: $(jq -c '[.errors[]?.message]' <<<"$reply")" >&2; return 1; }
  printf '%s' "$reply"
}

# rule PHASE, quy tắc ở stdin: thay đúng quy tắc có cùng description, hoặc thêm mới. Các quy tắc khác giữ nguyên.
rule() {
  local rule set old
  rule=$(cat)
  set=$(cloudflare GET "/zones/$zone/rulesets" | jq -r --arg p "$1" '.result[] | select(.kind == "zone" and .phase == $p) | .id')
  if [ -z "$set" ]; then
    jq '{rules: [.]}' <<<"$rule" | cloudflare PUT "/zones/$zone/rulesets/phases/$1/entrypoint" >/dev/null
    return
  fi
  old=$(cloudflare GET "/zones/$zone/rulesets/$set" | jq -r --arg d "$(jq -r .description <<<"$rule")" '[.result.rules[]? | select(.description == $d) | .id][0] // empty')
  if [ -n "$old" ]; then
    cloudflare PATCH "/zones/$zone/rulesets/$set/rules/$old" <<<"$rule" >/dev/null
  else
    cloudflare POST "/zones/$zone/rulesets/$set/rules" <<<"$rule" >/dev/null
  fi
}

case "$action" in
  cloudflare)
    [[ "$host" =~ ^([a-z0-9-]+\.)+[a-z]{2,}$ ]] || { echo "Tên miền không hợp lệ" >&2; exit 2; }
    : "${CLOUDFLARE_API_TOKEN:?}" "${CLOUDFLARE_ACCOUNT_ID:?}"
    zone=$(cloudflare GET "/zones?per_page=50" | jq -r --arg h "$host" '[.result[] | select(.name as $n | $h == $n or ($h | endswith("." + $n))) | .id][0] // empty')
    [ -n "$zone" ] || { echo "Tài khoản Cloudflare này không quản lý $host" >&2; exit 1; }
    # Không có Access thì dừng: khóa mà không có đăng nhập đứng trước là mở trang cho mọi người.
    aud=$(cloudflare GET "/accounts/$CLOUDFLARE_ACCOUNT_ID/access/apps?per_page=100" | jq -r --arg h "$host" '[.result[] | select(.domain == $h or ((.self_hosted_domains // []) | index($h))) | .aud][0] // empty')
    [ -n "$aud" ] || { echo "$host chưa có ứng dụng Cloudflare Access" >&2; exit 1; }
    key=$(openssl rand -hex 32) origin=$(origin_key)
    KEY=$key AUD=$aud ORIGIN=$origin jq -n '{Puts: [{Key: "access-key", Value: env.KEY}, {Key: "access-aud", Value: env.AUD}, {Key: "origin-key", Value: env.ORIGIN}]}' | write
    # Kiểm tra chứng chỉ của CloudFront, và không sửa nội dung trang.
    jq -n --arg h "$host" '{description: ("bloodcast aws " + $h), expression: ("http.host eq \"" + $h + "\""), action: "set_config", action_parameters: {ssl: "strict", email_obfuscation: false}, enabled: true}' | rule http_config_settings
    KEY=$key jq -n --arg h "$host" '{description: ("bloodcast aws " + $h), expression: ("http.host eq \"" + $h + "\""), action: "rewrite", action_parameters: {headers: {"x-bloodcast-access": {operation: "set", value: env.KEY}}}, enabled: true}' | rule http_request_late_transform
    echo "Xong: ai qua được Cloudflare Access của $host thì xem được trang." ;;
  list) sed -n 's/^user\.//p' <<<"$keys" ;;
  remove)
    has "user.$name" || { echo "Không có $name" >&2; exit 1; }
    jq -n --arg k "user.$name" '{Deletes: [{Key: $k}]}' | write
    echo "Đã xóa $name" ;;
  add)
    password=$(openssl rand -hex 12) salt=$(openssl rand -hex 16)
    hash=$(printf '%s%s' "$salt" "$password" | openssl dgst -sha256 -r | cut -d' ' -f1)
    origin=$(origin_key)
    session=""
    has session-key || session=$(openssl rand -hex 32)
    ORIGIN=$origin SESSION=$session RECORD=$salt:$hash jq -n --arg k "user.$name" \
      '{Puts: ([{Key: $k, Value: env.RECORD}, {Key: "origin-key", Value: env.ORIGIN}] + (if env.SESSION == "" then [] else [{Key: "session-key", Value: env.SESSION}] end))}' | write
    echo "Tên:      $name"
    echo "Mật khẩu: $password"
    echo "Có hiệu lực sau vài giây. Gửi qua kênh riêng; quên thì chạy lại lệnh này." ;;
esac
