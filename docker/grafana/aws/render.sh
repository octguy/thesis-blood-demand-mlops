#!/bin/sh
# Copies the settings of Prometheus, Grafana and the navigation bar from the application image into a volume that all three read (infra/ecs).
# So the stock images run, and their settings always belong to the deployed commit.
set -eu
out=${1:-/config}
rm -rf "${out:?}"/*
mkdir -p "$out/prometheus" "$out/provisioning/datasources" "$out/provisioning/dashboards" "$out/dashboards" "$out/navbar/templates"
cp docker/prometheus/prometheus.yml docker/prometheus/alerts.yml "$out/prometheus/"
sed "s|/etc/prometheus/|$out/prometheus/|" docker/prometheus/prometheus.yml > "$out/prometheus/prometheus.yml"
cp docker/grafana/aws/datasources.yml "$out/provisioning/datasources/"
cp -R docker/navbar/shell docker/navbar/bar-headers.conf "$out/navbar/"
# The bar names the commit this image was built from, so that everybody sees which version runs after a deployment.
commit=$(printf %s "${BLOODCAST_SOURCE_REVISION:-}" | grep -E '^[0-9a-f]{40}$' | cut -c1-7) || commit=
[ -z "$commit" ] || sed "s|<span class=\"version\" hidden></span>|<span class=\"version\" title=\"Phiên bản đang chạy (mã commit)\">bản $commit</span>|" \
  docker/navbar/shell/index.html > "$out/navbar/shell/index.html"
sed -e "s|/usr/share/bloodcast-bar|$out/navbar/shell|" -e "s|/etc/nginx/bar-headers.conf|$out/navbar/bar-headers.conf|" \
  docker/navbar/default.conf.template > "$out/navbar/templates/default.conf.template"
sed "s|/tmp/dashboards|$out/dashboards|" docker/grafana/provisioning/dashboards/bloodcast.yml > "$out/provisioning/dashboards/bloodcast.yml"
BLOODCAST_STORE_POSTGRES=1 BLOODCAST_RUN_LOGS=1 BLOODCAST_DASHBOARD_REFRESH=5m BLOODCAST_RENDER_ONLY=1 BLOODCAST_DASHBOARD_SRC=docker/grafana/dashboards \
  BLOODCAST_DASHBOARD_OUT="$out/dashboards" sh docker/grafana/entrypoint.sh
