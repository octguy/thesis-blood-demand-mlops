#!/usr/bin/env bash
# Cloudflare Tunnel của trang công khai. Chạy trong terminal của bạn; khóa không hiện ra màn hình.
#   ./tunnel.sh setup TÊN_MIỀN   tạo Tunnel, đường đi của nó, và cất khóa vào SSM. Chạy lại được
#   ./tunnel.sh point TÊN_MIỀN   trỏ tên miền vào Tunnel, khi Tunnel đã nối
# Cần: curl, jq, CLOUDFLARE_API_TOKEN và CLOUDFLARE_ACCOUNT_ID; setup cần thêm aws CLI.
set -euo pipefail
action=${1:-} host=${2:-}
case "$action" in setup | point) ;; *) sed -n '2,5p' "$0"; exit 2 ;; esac
[[ "$host" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] || { echo "Tên miền không hợp lệ" >&2; exit 2; }
: "${CLOUDFLARE_API_TOKEN:?}" "${CLOUDFLARE_ACCOUNT_ID:?}"
account=/accounts/$CLOUDFLARE_ACCOUNT_ID
name=bloodcast-aws
bar=http://10.40.0.10:8500 # cổng chung trên máy EC2 (main.tf, task/main.tf)

# cloudflare METHOD ĐƯỜNG_DẪN, nội dung (nếu có) ở stdin. Token đi qua một ống riêng, không nằm trên dòng lệnh.
cloudflare() {
  local body=() reply
  [ "$1" = GET ] || body=(-H 'Content-Type: application/json' --data-binary @-)
  reply=$(curl -sS -m 30 -X "$1" -K <(printf 'header = "Authorization: Bearer %s"\n' "$CLOUDFLARE_API_TOKEN") ${body[@]+"${body[@]}"} "https://api.cloudflare.com/client/v4$2")
  jq -e .success >/dev/null 2>&1 <<<"$reply" || { echo "Cloudflare từ chối $1 ${2/$CLOUDFLARE_ACCOUNT_ID/…}: $(jq -c '[.errors[]?.message]' <<<"$reply")" >&2; return 1; }
  printf '%s' "$reply"
}

tunnel=$(cloudflare GET "$account/cfd_tunnel?is_deleted=false&name=$name" | jq -c --arg n "$name" '[.result[] | select(.name == $n)][0] // empty')
id=$(jq -r .id <<<"$tunnel")

case "$action" in
  setup)
    # Không có ứng dụng Access thì dừng: Tunnel mà không có đăng nhập đứng trước là mở trang cho mọi người.
    aud=$(cloudflare GET "$account/access/apps?per_page=100" | jq -r --arg h "$host" '[.result[] | select(.domain == $h or ((.self_hosted_domains // []) | index($h))) | .aud][0] // empty')
    [ -n "$aud" ] || { echo "$host chưa có ứng dụng Cloudflare Access" >&2; exit 1; }
    team=$(cloudflare GET "$account/access/organizations" | jq -r '.result.auth_domain | split(".")[0]')
    [ -n "$id" ] || id=$(jq -n --arg n "$name" '{name: $n, config_src: "cloudflare"}' | cloudflare POST "$account/cfd_tunnel" | jq -r .result.id)
    # access.required: cloudflared tự kiểm tra chữ ký của phiên đăng nhập. Lỡ Access bị tắt thì trang đóng lại, không mở ra.
    jq -n --arg h "$host" --arg s "$bar" --arg t "$team" --arg a "$aud" '{config: {ingress: [
      {hostname: $h, service: $s, originRequest: {access: {required: true, teamName: $t, audTag: [$a]}}}, {service: "http_status:404"}]}}' |
      cloudflare PUT "$account/cfd_tunnel/$id/configurations" >/dev/null
    token=$(cloudflare GET "$account/cfd_tunnel/$id/token" | jq -r .result)
    [[ "$token" =~ ^[A-Za-z0-9+/=_-]{20,}$ ]] || { echo "Cloudflare không trả về khóa của Tunnel" >&2; exit 1; }
    # Khóa đi qua một ống riêng, không nằm trên dòng lệnh. (--cli-input-json không đọc được từ ống.)
    aws ssm put-parameter --name /bloodcast/tunnel-token --type SecureString --overwrite --value file://<(printf %s "$token") --query Version --output text >/dev/null
    echo "Xong: Tunnel $name đã sẵn sàng, khóa đã nằm trong SSM." ;;
  point)
    [ "$(jq -r .status <<<"$tunnel")" = healthy ] || { echo "Tunnel $name chưa nối, nên chưa trỏ tên miền" >&2; exit 1; }
    zone=$(cloudflare GET "/zones?per_page=50" | jq -r --arg h "$host" '[.result[] | select(.name as $n | $h == $n or ($h | endswith("." + $n))) | .id][0] // empty')
    [ -n "$zone" ] || { echo "Tài khoản Cloudflare này không quản lý $host" >&2; exit 1; }
    old=$(cloudflare GET "/zones/$zone/dns_records?name=$host" | jq -c '[.result[] | select(.type | IN("A", "AAAA", "CNAME"))]')
    [ "$(jq length <<<"$old")" -le 1 ] || { echo "$host đang có nhiều bản ghi, hãy tự dọn trước:" >&2; jq -r '.[] | "  \(.type) \(.content)"' <<<"$old" >&2; exit 1; }
    jq -r '.[] | "Bản ghi cũ, để quay về: \(.type) \(.content) proxied=\(.proxied)"' <<<"$old"
    new=$(jq -n --arg h "$host" --arg c "$id.cfargotunnel.com" '{type: "CNAME", name: $h, content: $c, proxied: true, ttl: 1}')
    record=$(jq -r '.[0].id // empty' <<<"$old")
    if [ -n "$record" ]; then cloudflare PUT "/zones/$zone/dns_records/$record" <<<"$new" >/dev/null; else cloudflare POST "/zones/$zone/dns_records" <<<"$new" >/dev/null; fi
    echo "Xong: https://$host đi vào Tunnel $name." ;;
esac
