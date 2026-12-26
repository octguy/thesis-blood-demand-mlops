#!/bin/sh
# Copies the settings of Prometheus and Grafana from the application image into a volume that both read (infra/ecs).
# So the stock images run, and their settings always belong to the deployed commit.
set -eu
out=${1:-/config}
rm -rf "${out:?}"/*
mkdir -p "$out/prometheus" "$out/provisioning/datasources" "$out/provisioning/dashboards" "$out/dashboards"
cp docker/prometheus/prometheus.yml docker/prometheus/alerts.yml "$out/prometheus/"
sed "s|/etc/prometheus/|$out/prometheus/|" docker/prometheus/prometheus.yml > "$out/prometheus/prometheus.yml"
cp docker/grafana/aws/datasources.yml "$out/provisioning/datasources/"
sed "s|/tmp/dashboards|$out/dashboards|" docker/grafana/provisioning/dashboards/bloodcast.yml > "$out/provisioning/dashboards/bloodcast.yml"
BLOODCAST_STORE_POSTGRES=1 BLOODCAST_RENDER_ONLY=1 BLOODCAST_DASHBOARD_SRC=docker/grafana/dashboards \
  BLOODCAST_DASHBOARD_OUT="$out/dashboards" sh docker/grafana/entrypoint.sh
