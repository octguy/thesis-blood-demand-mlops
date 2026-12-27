#!/bin/sh
# Renders the dashboards into /tmp/dashboards from the deployed configuration; Grafana cannot read the environment
# from a dashboard file. Placeholders:
#   __MLFLOW_URL__           BLOODCAST_MLFLOW_URL (Production MLflow, http(s) only; unset: versions are plain text)
#   __PREFECT_URL__         BLOODCAST_PREFECT_URL (Prefect, http(s) only; unset: no run is linked)
#   __MLFLOW_DEV_URL__      BLOODCAST_MLFLOW_DEV_URL (the engineers' MLflow, http(s) only; unset: no link)
#   __TIME_FROM__/__TIME_TO__  BLOODCAST_PERIOD_START / BLOODCAST_PERIOD_END (YYYY-MM-DD, the configured Production
#                            period); unset: the last year up to now
# Nothing is downloaded and nothing is written to the store volume.
src=${BLOODCAST_DASHBOARD_SRC:-/etc/bloodcast/dashboards}
out=${BLOODCAST_DASHBOARD_OUT:-/tmp/dashboards}
mkdir -p "$out"
escape() { printf '%s' "$1" | sed 's/[\\&|]/\\&/g'; }
case "${BLOODCAST_MLFLOW_URL:-}" in http://*|https://*) mlflow=$(escape "${BLOODCAST_MLFLOW_URL%/}") ;; *) mlflow= ;; esac
case "${BLOODCAST_PREFECT_URL:-}" in http://*|https://*) prefect=$(escape "${BLOODCAST_PREFECT_URL%/}") ;; *) prefect= ;; esac
case "${BLOODCAST_MLFLOW_DEV_URL:-}" in http://*|https://*) bench=$(escape "${BLOODCAST_MLFLOW_DEV_URL%/}") ;; *) bench= ;; esac
# How often an open dashboard asks again. `off` for a period that is finished: nothing new can come.
refresh=${BLOODCAST_DASHBOARD_REFRESH:-10s}
case "$refresh" in off) refresh= ;; *[!0-9smh]*) refresh=10s ;; esac
date_ok() { printf '%s' "$1" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'; }
# Grafana accepts absolute UTC quick ranges. Compute them here for both the stock and SQLite images.
if date_ok "${BLOODCAST_PERIOD_START:-}" && date_ok "${BLOODCAST_PERIOD_END:-}" &&
   start=$(date -u -d "$BLOODCAST_PERIOD_START" +%s) && end=$(date -u -d "$BLOODCAST_PERIOD_END" +%s) && [ "$start" -le "$end" ]; then
  range_start() {
    t=$((end - ($1 - 1) * 86400))
    [ "$t" -ge "$start" ] || t=$start
    date -u -d "@$t" +%Y-%m-%dT00:00:00.000Z
  }
  days90=$(range_start 90); days28=$(range_start 28); days7=$(range_start 7); day=$(range_start 1)
  from="${BLOODCAST_PERIOD_START}T00:00:00.000Z"; to="${BLOODCAST_PERIOD_END}T23:59:59.000Z"
else
  from="now-1y"; to="now"; days90=now-90d; days28=now-28d; days7=now-7d; day=now-1d
fi
# Without an address the links (each one line, marked "title": "MLflow", "Log", "Maintenance" and "Workbench") are dropped;
# "Workbench" is the last link, so dropping it also removes the comma after "Maintenance".
drop='/^$/d'
[ -n "$mlflow" ] || drop="$drop; "'/"title": "MLflow"/d'
[ -n "$prefect" ] || drop="$drop; "'/"title": "Maintenance"/d'
# Logs: of Prefect, or where the nights store their own address (BLOODCAST_RUN_LOGS, on AWS). Without either the status is plain text.
[ -n "$prefect${BLOODCAST_RUN_LOGS:-}" ] || drop="$drop; "'/"title": "Log"/d'
[ -n "$bench" ] || drop="$drop; "'/"title": "Workbench"/d; /"title": "Maintenance"/s/,$//'
for file in "$src"/*.json; do
  name=$(basename "$file")
  # The operations dashboard exists once per database. Only the one for this store is shown, under one name.
  if [ -n "${BLOODCAST_STORE_POSTGRES:-}" ]; then
    case "$name" in operations-postgres.json) name=operations.json ;; operations*.json) continue ;; esac
  else
    case "$name" in *-postgres.json) continue ;; *-dev.json) [ -n "${BLOODCAST_DEV_DASHBOARD:-}" ] || continue ;; esac  # Dev: only where its store is mounted
  fi
  sed "$drop; s|__MLFLOW_URL__|$mlflow|g; s|__PREFECT_URL__|$prefect|g; s|__MLFLOW_DEV_URL__|$bench|g; s|__REFRESH__|$refresh|g; s|__TIME_FROM__|$from|g; s|__TIME_TO__|$to|g; s|__LAST_90__|$days90|g; s|__LAST_28__|$days28|g; s|__LAST_7__|$days7|g; s|__LAST_1__|$day|g" "$file" > "$out/$name"
done
[ -n "${BLOODCAST_RENDER_ONLY:-}" ] && exit 0
# Grafana would otherwise start with the well-known password admin.
[ -n "${GF_SECURITY_ADMIN_PASSWORD:-}" ] || { echo 'Set GRAFANA_ADMIN_PASSWORD in .env (see .env.example).' >&2; exit 1; }
exec /run.sh "$@"
