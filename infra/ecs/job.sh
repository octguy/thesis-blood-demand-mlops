#!/usr/bin/env bash
# Chạy MỘT việc trên Fargate, đợi xong, in nhật ký và trả về đúng mã thoát của việc đó.
#   ./job.sh load s3://TEN-BUCKET/history/2019.tar     nạp lịch sử vào database trống
#   ./job.sh night                                     chạy một đêm ngay bây giờ
#   ./job.sh run rollback --reason "..." --by "..."    lệnh vận hành: rollback, pause, resume
#   ./job.sh load s3://... --replace                   thay lịch sử đang có (tự sao lưu trước), khi bản mới dùng thiết kế khác
#   ./job.sh answer add --day 2019-12-05 --unknown --by "..."   trả lời đêm đã dừng để hỏi về số liệu; add, confirm hoặc history
#   ./job.sh upgrade                                   thêm cột và bảng quyết định cho kho do bản cũ ghi, không chờ đêm sau
#   ./job.sh save                                      sao lưu ngay
# Cần: đã `terraform apply` ở thư mục này, có aws CLI và jq.
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in load | night | run | answer | save | upgrade) ;; *) sed -n '2,9p' "$0"; exit 2 ;; esac

outputs=$(terraform output -json)
value() { jq -er --arg k "$1" '.[$k].value' <<<"$outputs"; }
cluster=$(value cluster)
# jq dựng JSON nên khoảng trắng và dấu nháy trong lý do được giữ nguyên.
command=$(jq -nc '{containerOverrides: [{name: "nightly", command: (["python", "-m", "bloodcast.cloud"] + $ARGS.positional)}]}' --args -- "$@")
network="awsvpcConfiguration={subnets=[$(value subnet)],securityGroups=[$(value nightly_security_group)],assignPublicIp=ENABLED}"

reply=$(aws ecs run-task --cluster "$cluster" --task-definition "$(value nightly_task)" --launch-type FARGATE \
  --network-configuration "$network" --overrides "$command" --output json)
task=$(jq -er '.tasks[0].taskArn' <<<"$reply") || { jq '.failures' <<<"$reply" >&2; exit 1; }
echo "Task $task" >&2

for _ in $(seq 360); do # tối đa một giờ
  state=$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task" --output json)
  [ "$(jq -r '.tasks[0].lastStatus' <<<"$state")" = STOPPED ] && break
  sleep 10
done
aws logs get-log-events --log-group-name "$(value log_group)" --log-stream-name "nightly/nightly/${task##*/}" --start-from-head \
  --query 'events[].message' --output json | jq -r '.[]' || echo "Không có nhật ký." >&2
code=$(jq -r '.tasks[0].containers[0].exitCode // empty' <<<"$state")
if [ -z "$code" ]; then
  echo "Task không chạy hết: $(jq -r '.tasks[0] | .lastStatus + " " + (.stoppedReason // "")' <<<"$state")" >&2
  exit 1
fi
exit "$code"
