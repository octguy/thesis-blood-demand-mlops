#!/usr/bin/env bash
# Chạy sẵn lịch sử trên máy cá nhân bằng đúng image đã phát hành, rồi đóng thành một tệp để nạp lên AWS.
#   ./make-history.sh IMAGE [NGÀY_CUỐI] [TỆP_RA]
#   ./make-history.sh ghcr.io/.../bloodcast@sha256:... 2019-11-30 ~/bloodcast-history.tar
# Dừng ở 30/11/2019 để còn 31 đêm của tháng 12 chạy thật trên AWS. Chỉ dùng dữ liệu công khai Zenodo trong data/external.
# Đêm 02/03/2019 dừng vì ngày 01/03 không có trong tệp nguồn; câu trả lời viết sẵn trong cấu hình (simulation.answers) được ghi rồi đêm chạy lại.
# Không đụng tới bản ./demo đang chạy: container này có MLflow và kho riêng, xong là xóa.
set -euo pipefail
image=${1:?Cần image}; until=${2:-2019-11-30}; out=${3:-$HOME/bloodcast-history.tar}
cd "$(dirname "$0")/../.."
config=$(sed -n 's/^  config = "\(.*\)"$/\1/p' infra/ecs/task/main.tf)   # đúng cấu hình mà AWS sẽ chạy
[ -f "$config" ] || { echo "Không đọc được cấu hình trong infra/ecs/task/main.tf" >&2; exit 1; }
data="$PWD/${BLOODCAST_SOURCE_DIR:-data/external/zenodo_procurement/extracted/data+code}"
[ -f "$data/All16-19_feature+demand.csv" ] || { echo "Chưa có dữ liệu ở $data" >&2; exit 1; }
[ ! -e "$out" ] || { echo "$out đã có; đổi tên hoặc chọn tệp khác" >&2; exit 1; }

# Mã trong container: một dịch vụ MLflow, bootstrap, chạy lần lượt mọi đêm, rồi sao lưu ra stdout (kèm checksum từng tệp).
docker run --rm -i --network none -v "$data:/source:ro" -e UNTIL="$until" -e BLOODCAST_IMAGE_ID="${image##*@}" \
  -e OPS_CONFIG="$config" -e BLOODCAST_STORE_DIR=/ops -e BLOODCAST_TRACE_PUBLIC=1 -e BLOODCAST_DIRECT=1 \
  -e BLOODCAST_ALLOW_DIRTY="${BLOODCAST_ALLOW_DIRTY:-}" -e MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false \
  -e MLFLOW_TRACKING_URI=http://127.0.0.1:5000 "$image" bash -s >"$out.part" <<'JOB'
set -euo pipefail
exec 3>&1 1>&2
input=data/external/zenodo_procurement/extracted/data+code
mkdir -p "$input"
cp "/source/All16-19_feature+demand.csv" "$input/"
mlflow server --host 127.0.0.1 --port 5000 --workers 1 --backend-store-uri sqlite:////mlflow/mlflow.db \
  --artifacts-destination /mlflow/artifacts >/tmp/mlflow.log 2>&1 &
for _ in $(seq 120); do python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:5000/health')" 2>/dev/null && break; sleep 1; done
for step in "bootstrap" "night --mode replay --until $UNTIL"; do
  echo "== $step"
  # shellcheck disable=SC2086
  python -m bloodcast.flows $step >/tmp/step.log 2>&1 || { tail -40 /tmp/step.log; exit 1; }
done
python -m bloodcast.ops.store backup --part ops=/ops --part mlflow=/mlflow --part source="$input" >&3
JOB
mv "$out.part" "$out"
echo "Xong: $out"
