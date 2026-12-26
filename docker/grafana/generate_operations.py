"""Writes dashboards/operations.json (Production), operations-dev.json and the panels of the API page (operations_page.py). Run: python docker/grafana/generate_operations.py

Each dashboard reads one store, named by its hidden `env` data source variable; a link from the forecast page sets
`from` and `to`. Dev is stepped by hand, so its dashboard leaves out what only the nightly schedule records. Everything shown comes from the stored rows and the stored
`state`; no limit, window or date is typed in here. The time axis is the forecast date, and the end of the time range is
the day viewed: the tiles and tables that can be computed for a day follow it, the others are titled "latest".
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import operations_postgres as postgres  # noqa: E402

DS = {"type": "frser-sqlite-datasource", "uid": "${env}"}
DAY = 86400


def state(key):
    return f"(SELECT value FROM state WHERE key = '{key}')"


def policy(key):
    return f"json_extract({state('policy')}, '$.{key}')"


def th(key):
    return f"json_extract({state('rule_thresholds')}, '$.{key}')"


# The window of the rolling values: stored in the policy; for older stores, the number of scored nights up to the first
# night that has a rolling value (a fact of the stored rows, not a guess).
WINDOW_DAYS = (f"COALESCE({policy('window_days')}, (SELECT COUNT(*) FROM monitoring WHERE date <= "
               "(SELECT MIN(date) FROM monitoring WHERE rolling_score IS NOT NULL)))")


def epoch(column):
    return f"CAST(strftime('%s', {column}) AS INTEGER)"


# The day viewed: the end of the time range. A range that ends after the last night shows the last night.
ASOF = "date($__to / 1000, 'unixepoch')"
ENV = "'${env}'"
PROD = f"{ENV} = 'bloodcast-prod'"


def within(column):
    return f"{epoch(column)} BETWEEN $__from / 1000 AND $__to / 1000"


# --- queries -----------------------------------------------------------------------------------------------------

# State of the last night: failed when the latest attempt failed, late as the Prometheus NightlyRunMissing rule judges
# it (15 minutes or three intervals for an interval schedule, 26 hours for a cron), finished when the configured
# period is done. Without a stored schedule nothing can be judged, so it says so.
PIPELINE = f"""
SELECT CASE
  WHEN (SELECT status FROM night_runs ORDER BY rowid DESC LIMIT 1) = 'failed' THEN 'failed'
  WHEN json_extract({state('replay_completed')}, '$') IN (1, 'true') THEN 'finished'
  WHEN {state('schedule')} IS NULL OR {state('last_run_at')} IS NULL THEN 'unknown'
  WHEN CAST(strftime('%s', 'now') AS INTEGER) - CAST(strftime('%s', json_extract({state('last_run_at')}, '$')) AS INTEGER)
       > COALESCE(MAX(900, 3 * json_extract({state('schedule')}, '$.every_seconds')), 93600) THEN 'late'
  ELSE 'on time' END AS value
"""
LAST_RUN = f"SELECT CAST(strftime('%s', json_extract({state('last_run_at')}, '$')) AS INTEGER) * 1000 AS value"
ENVIRONMENT = f"""
SELECT CASE {ENV} WHEN 'bloodcast-prod' THEN 'Prod' WHEN 'bloodcast-dev' THEN 'Dev' ELSE {ENV} END || ' · ' ||
  COALESCE((SELECT MAX(target_date) FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF}), '—') AS value
"""
CHAMPION = f"""
SELECT (SELECT 'v' || f.model_version || COALESCE(' since ' || (
  SELECT MAX(date) FROM model_events WHERE event IN ('promote', 'rollback') AND model_version = f.model_version AND date <= {ASOF}), '')
  FROM (SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF} ORDER BY target_date DESC LIMIT 1) f) AS value
"""
CHALLENGER = f"""
SELECT CASE WHEN json_extract({state('challenger')}, '$') IS NULL THEN '—' ELSE
  'v' || json_extract({state('challenger')}, '$') || ' · day ' || COUNT(s.value) || '/' || json_extract({state('shadow_days')}, '$')
  || COALESCE(' · ' || printf('%.3f', AVG(json_extract(s.value, '$[1]'))) || ' / ' || printf('%.3f', AVG(json_extract(s.value, '$[0]'))), '')
  END AS value
FROM (SELECT 1) LEFT JOIN json_each({state('shadow_scores')}) s
"""
# Next review, as ops/daily.py allows it: never a date while paused or while a shadow runs.
NEXT_REVIEW = f"""
WITH p AS (
  SELECT json_extract({state('last_train')}, '$') AS trained, json_extract({state('last_run_day')}, '$') AS day,
         {policy('schedule_days')} AS schedule_days, {policy('min_days_between')} AS gap,
         json_array_length({policy('trigger_rules')}) AS triggers, {policy('retry_while_open')} AS retry,
         (SELECT COUNT(*) FROM json_each({state('incidents')}) i, json_each({policy('trigger_rules')}) t
           WHERE json_extract(i.value, '$.rule') = t.value) AS open_triggers
), d AS (
  SELECT *, CASE WHEN schedule_days IS NOT NULL THEN MAX(date(day, '+1 day'), date(trained, '+' || schedule_days || ' days')) END AS scheduled,
            CASE WHEN triggers > 0 THEN MAX(date(day, '+1 day'), date(trained, '+' || COALESCE(gap, 0) || ' days')) END AS eligible FROM p
)
SELECT CASE
  WHEN {state('automation_paused')} IS NOT NULL AND {state('automation_paused')} != 'null' THEN 'paused'
  WHEN json_extract({state('challenger')}, '$') IS NOT NULL THEN 'shadow'
  WHEN retry AND open_triggers > 0 AND eligible IS NOT NULL THEN MIN(eligible, COALESCE(scheduled, eligible)) || ' · retry'
  WHEN scheduled IS NOT NULL THEN scheduled || COALESCE(' · alert: ' || eligible, '')
  WHEN eligible IS NOT NULL THEN 'alert: ' || eligible
  ELSE '—' END AS value FROM d
"""
AUTOMATION = f"""
SELECT CASE WHEN {state('automation_paused')} IS NULL OR {state('automation_paused')} = 'null' THEN 'on'
  ELSE 'paused · ' || json_extract({state('automation_paused')}, '$.operator') || ' · since ' || json_extract({state('automation_paused')}, '$.since') END AS value
"""

# The open alerts of the last night up to the day viewed (the history row of that night). What the system will do about
# them is known only for the last night, so an earlier day shows a dash.
ALERTS = f"""
WITH h AS (
  SELECT incidents, forecast_date = (SELECT MAX(forecast_date) FROM incident_history) AS newest FROM incident_history
  WHERE forecast_date = (SELECT MAX(forecast_date) FROM incident_history WHERE forecast_date <= {ASOF})), active AS (
SELECT json_extract(i.value, '$.rule') AS rule,
  CASE json_extract(i.value, '$.rule')
    WHEN 'coverage_too_low' THEN printf('%.1f%% < %.1f%%', json_extract(i.value, '$.value') * 100, json_extract(i.value, '$.threshold') * 100)
    WHEN 'upper_misses' THEN printf('%d >= %d', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    WHEN 'lower_misses' THEN printf('%d >= %d', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    WHEN 'demand_drift' THEN printf('%.3f > %.3f', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    ELSE printf('%.3f > %.3f', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold')) END AS "value / limit",
  CASE
    WHEN NOT h.newest THEN '—'
    WHEN NOT EXISTS (SELECT 1 FROM json_each({policy('trigger_rules')}) t WHERE t.value = json_extract(i.value, '$.rule')) THEN 'Monitor only'
    WHEN {state('automation_paused')} IS NOT NULL AND {state('automation_paused')} != 'null' THEN 'Blocked: paused'
    WHEN json_extract({state('challenger')}, '$') IS NOT NULL THEN 'Blocked: shadow'
    WHEN {policy('retry_while_open')} AND json_extract({state('last_train')}, '$') IS NOT NULL THEN 'Retrain ' || MAX(date(json_extract({state('last_run_day')}, '$'), '+1 day'),
         date(json_extract({state('last_train')}, '$'), '+' || COALESCE({policy('min_days_between')}, 0) || ' days'))
    WHEN {policy('schedule_days')} IS NOT NULL THEN 'Retrain ' || MAX(date(json_extract({state('last_run_day')}, '$'), '+1 day'),
         date(json_extract({state('last_train')}, '$'), '+' || {policy('schedule_days')} || ' days'))
    ELSE 'Monitor only' END AS action,
  CASE json_extract(i.value, '$.level') WHEN 'CRITICAL' THEN 'critical' ELSE 'warning' END AS severity,
  json_extract(i.value, '$.first_seen') AS since,
  json_extract(i.value, '$.last_checked') AS measured
FROM h, json_each(h.incidents) i
)
SELECT * FROM active
UNION ALL
SELECT CASE WHEN EXISTS (SELECT 1 FROM h) THEN 'None open' ELSE 'Nothing recorded' END,
       NULL, NULL, NULL, NULL, NULL
WHERE NOT EXISTS (SELECT 1 FROM active)
ORDER BY severity, since
"""

# Mean absolute error of the middle forecast over the last `window_days` scored nights; a partial window shows nothing.
MAE = f"""
WITH r AS (SELECT date, abs_error, ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time, CASE WHEN COUNT(*) = n.n THEN AVG(b.abs_error) END AS rolling, a.abs_error AS daily
FROM r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn, n
WHERE {within('a.date')} GROUP BY a.rn ORDER BY a.date
"""
PINBALL = f"""
SELECT {epoch('date')} AS time, rolling_score AS rolling, score AS daily,
  json_extract({state('reference_score')}, '$') AS reference,
  json_extract({state('reference_score')}, '$') * CASE WHEN {th('score_ratio_warning')} < {th('score_ratio_critical')}
    THEN {th('score_ratio_warning')} END AS warning,
  json_extract({state('reference_score')}, '$') * COALESCE({th('score_ratio_critical')}, {th('score_ratio_warning')}) AS critical
FROM monitoring WHERE {within('date')} ORDER BY date
"""
COVERAGE = f"""
SELECT {epoch('date')} AS time, served_rolling_coverage AS served, rolling_coverage AS raw,
  json_extract({state('nominal_coverage')}, '$') AS target,
  json_extract({state('reference_coverage')}, '$') - {th('coverage_drop')} AS "warning (raw)",
  json_extract({state('reference_coverage')}, '$') - {th('coverage_drop_critical')} AS "critical (raw)"
FROM monitoring WHERE {within('date')} ORDER BY date
"""
# Misses over the last `window_days` scored nights (rows, not calendar days); a partial window shows nothing.
MISSES = f"""
WITH r AS (
  SELECT date, actual > COALESCE(served_upper, upper) AS above, actual < COALESCE(served_lower, lower) AS below,
         ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring
), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.above) END AS above,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.below) END AS below,
  {policy('upper_misses')} AS "limit above", {policy('lower_misses')} AS "limit below"
FROM r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn, n
WHERE {within('a.date')} GROUP BY a.rn ORDER BY a.date
"""
PSI = f"""
SELECT {epoch('psi_checked_date')} AS time, psi_demand AS psi,
  {policy('psi_warning')} AS warning, {policy('psi_critical')} AS critical
FROM incident_history WHERE psi_demand IS NOT NULL AND psi_checked_date IS NOT NULL AND {within('psi_checked_date')}
GROUP BY psi_checked_date ORDER BY psi_checked_date
"""
NIGHTS = f"""
WITH n AS (
  SELECT forecast_date, seconds, rowid AS id,
         CASE WHEN status = 'started' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.rowid > night_runs.rowid) THEN 'interrupted' ELSE status END AS status
  FROM night_runs)
SELECT {epoch('forecast_date')} AS time,
  CASE WHEN status = 'ok' THEN seconds END AS ok,
  CASE WHEN status = 'failed' THEN COALESCE(seconds, 0) END AS failed,
  CASE WHEN status = 'interrupted' THEN 0 END AS interrupted
FROM n WHERE status != 'started' AND {within('forecast_date')} ORDER BY forecast_date, id
"""
# Flow runs, failed first, then interrupted, then newest. `link` opens the Prefect run (its logs) and is empty unless a
# Prefect address is configured, the store is Production, and the attempt has a flow run id: `prefect` is then empty
# too, so no row offers a link that leads nowhere. (No SQL comments in a query: the dashboard stores it on one line.)
# commit and config are the ones written with the forecast this attempt made; data is the source file of the release
# that was running when it was issued. An attempt that made no forecast shows none of the three.
FLOW_RUNS = f"""
SELECT date, status, seconds, error, CASE WHEN link != '' THEN 'logs' END AS prefect, substr(n.flow_run_id, 1, 8) AS run,
  substr(f.git_head, 1, 7) AS "commit", substr(f.config_sha256, 1, 8) AS config,
  (SELECT substr(json_extract(r.value, '$.data_sha256'), 1, 8) FROM json_each({state('releases')}) r
    WHERE json_extract(r.value, '$.at') <= f.issued_at ORDER BY json_extract(r.value, '$.at') DESC LIMIT 1) AS data, link FROM (
  SELECT forecast_date AS date, status_now AS status, seconds, COALESCE(error_class || ': ' || error_message, error_class, '') AS error,
    CASE WHEN '__PREFECT_URL__' = '' OR NOT {PROD} OR flow_run_id IS NULL OR flow_run_id = '' THEN ''
         ELSE '__PREFECT_URL__/runs/flow-run/' || flow_run_id || '?tab=Logs' END AS link, id, forecast_date, flow_run_id
  FROM (SELECT *, rowid AS id,
          CASE WHEN status = 'started' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.rowid > night_runs.rowid) THEN 'interrupted'
               WHEN status = 'started' THEN 'running' ELSE status END AS status_now FROM night_runs)
  WHERE {within('forecast_date')}) n
LEFT JOIN (SELECT DISTINCT target_date, git_head, config_sha256, issued_at, flow_run_id FROM forecasts WHERE role = 'champion') f
  ON f.target_date = n.forecast_date AND n.status = 'ok' AND f.flow_run_id IS n.flow_run_id
ORDER BY CASE status WHEN 'failed' THEN 0 WHEN 'interrupted' THEN 1 ELSE 2 END, forecast_date DESC, id DESC
"""
# One row per decision up to the day viewed. A passed gate carries the version trained the same night; that training, and
# the first one, are not rows of their own. A promotion or rejection ends a shadow, which started from a trigger recorded
# on the training of that version: the reason shown is that trigger.
# `link` is empty unless a Production MLflow address is configured and the store is Production (a Dev model is not in
# it): `mlflow` is then empty too, so the version text is never a link that leads nowhere.
# (No SQL comments in a query: the dashboard stores it on one line.)
LINK = (f"CASE WHEN v.version IS NULL OR '__MLFLOW_URL__' = '' OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || json_extract({state('registered_model')}, '$') "
        "|| '/versions/' || v.version || '?workflowType=machine_learning' END")
DECISIONS = f"""
SELECT date, event, version, CASE WHEN link != '' THEN 'open' END AS mlflow, delta, candidate, champion, days, operator, trigger, link FROM (
SELECT e.date AS date, e.rowid AS id,
  CASE e.event WHEN 'gate_pass' THEN 'Gate pass' WHEN 'gate_fail' THEN 'Gate fail' WHEN 'promote' THEN 'Promote' WHEN 'reject' THEN 'Reject'
    WHEN 'rollback' THEN 'Rollback' WHEN 'pause' THEN 'Pause' WHEN 'resume' THEN 'Resume' WHEN 'shadow_abort' THEN 'Shadow abort' ELSE e.event END AS event,
  CASE WHEN v.version IS NULL THEN '—' ELSE 'v' || v.version || COALESCE(' ← v' || json_extract(e.details, '$.replaced'), '') END AS version,
  CASE WHEN json_extract(e.details, '$.champion_pinball') > 0
       THEN COALESCE(json_extract(e.details, '$.candidate_pinball'), json_extract(e.details, '$.challenger_pinball')) / json_extract(e.details, '$.champion_pinball') - 1 END AS delta,
  COALESCE(json_extract(e.details, '$.candidate_pinball'), json_extract(e.details, '$.challenger_pinball')) AS candidate,
  json_extract(e.details, '$.champion_pinball') AS champion,
  COALESCE(json_extract(e.details, '$.gate_days'), json_extract(e.details, '$.shadow_days')) AS days,
  COALESCE(json_extract(e.details, '$.operator'), '') AS operator,
  CASE WHEN e.event IN ('rollback', 'pause', 'resume') THEN 'manual' || COALESCE(' · ' || json_extract(e.details, '$.reason'), '')
       WHEN r.reason LIKE 'alert:%' THEN CASE WHEN json_extract(e.details, '$.retry') THEN 'retry · ' ELSE '' END || substr(r.reason, 7)
       WHEN r.reason LIKE 'initial%' THEN 'initial'
       ELSE COALESCE(r.reason, '') END AS trigger,
  {LINK} AS link
FROM model_events e
LEFT JOIN (SELECT g.rowid AS id,
    CASE WHEN g.event = 'gate_pass' THEN (SELECT t.model_version FROM model_events t WHERE t.event = 'train' AND t.date = g.date AND t.rowid > g.rowid ORDER BY t.rowid LIMIT 1)
         WHEN g.event IN ('gate_fail') THEN NULL
         WHEN g.model_version GLOB '[0-9]*' THEN g.model_version END AS version FROM model_events g) v ON v.id = e.rowid
LEFT JOIN (SELECT p.rowid AS id, COALESCE(json_extract(p.details, '$.reason'),
    (SELECT json_extract(t.details, '$.reason') FROM model_events t WHERE t.event = 'train' AND t.model_version = p.model_version AND t.rowid < p.rowid ORDER BY t.rowid DESC LIMIT 1)) AS reason
  FROM model_events p) r ON r.id = e.rowid
WHERE e.event NOT IN ('train', 'value_confirmed') AND e.date <= {ASOF})
ORDER BY date DESC, id DESC
"""


WINDOW = f"SELECT COALESCE(', ' || {WINDOW_DAYS} || 'd', '') AS value"
PSI_WINDOW = f"SELECT COALESCE(', ' || {policy('psi_window_days')} || 'd', '') || CASE WHEN {policy('psi_warning')} IS NULL THEN ' (limits not recorded)' ELSE '' END AS value"


def spans(rules):
    names = ", ".join(f"'{r}'" for r in rules)
    return f"""
SELECT {epoch('first_seen')} AS time, {epoch('last_seen')} + {DAY} AS timeEnd, rule AS text, rule AS tags FROM (
  SELECT json_extract(j.value, '$.rule') AS rule, json_extract(j.value, '$.first_seen') AS first_seen, MAX(forecast_date) AS last_seen
  FROM incident_history, json_each(incidents) j GROUP BY rule, first_seen) WHERE rule IN ({names})
"""


MARKS = f"""
SELECT {epoch('date')} AS time, CASE event WHEN 'promote' THEN 'Promote v' || model_version || ' ← v' || json_extract(details, '$.replaced')
  WHEN 'reject' THEN 'Reject v' || model_version WHEN 'gate_fail' THEN 'Gate fail' ELSE 'Rollback to v' || model_version END AS text,
  'decision' AS tags FROM model_events
WHERE event IN ('promote', 'reject', 'gate_fail', 'rollback') AND NOT (event = 'promote' AND json_extract(details, '$.replaced') IS NULL)
"""

# --- panels ------------------------------------------------------------------------------------------------------

_id = iter(range(1, 100))


def target(sql, kind="table", columns=("time",)):
    sql = " ".join(sql.split())
    return {"refId": "A", "datasource": DS, "queryType": kind, "rawQueryText": sql, "queryText": sql, "timeColumns": list(columns)}


def row(title, y):
    return {"id": next(_id), "type": "row", "title": title, "collapsed": False, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


def stat(title, description, sql, x, w, y=0, unit=None, mappings=None, size=16):
    config = {"noValue": "—", "color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": [{"color": "text", "value": None}]}, "mappings": mappings or []}
    if unit:
        config["unit"] = unit
    return {"id": next(_id), "type": "stat", "title": title, "description": description, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": 3}, "targets": [target(sql, columns=())],
            "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "/^value$/"}, "textMode": "value", "colorMode": "value", "graphMode": "none", "wideLayout": True, "text": {"valueSize": size}},
            "fieldConfig": {"defaults": config, "overrides": []}}


def colors(**by):
    return [{"type": "value", "options": {k: {"text": k, "color": c} for k, c in by.items()}}]


def timeseries(title, description, sql, x, y, w, h, unit=None, overrides=(), span=129600000, minimum=None, symlog=False):
    """spanNulls is a time threshold: a gap longer than 36 hours (a day with no scored night) breaks the line."""
    custom = {"lineWidth": 2, "showPoints": "never", "spanNulls": span, "fillOpacity": 0, "axisSoftMin": minimum, "axisPlacement": "left"}
    if symlog:  # one extreme day must not flatten the rolling line against its limits
        custom["scaleDistribution"] = {"type": "symlog", "log": 2, "linearThreshold": 1}
    defaults = {"custom": custom, **({"unit": unit} if unit else {})}
    return {"id": next(_id), "type": "timeseries", "title": title, "description": description, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": [target(sql, "time series")],
            "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True}, "tooltip": {"mode": "multi", "sort": "none"}},
            "fieldConfig": {"defaults": defaults, "overrides": list(overrides)}}


def line(name, color, dash=False, points=False, width=2, hidden_line=False):
    props = [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}, {"id": "custom.lineWidth", "value": 0 if hidden_line else width}]
    if dash:
        props.append({"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [8, 6]}})
    if points:
        props += [{"id": "custom.showPoints", "value": "always"}, {"id": "custom.pointSize", "value": 4 if hidden_line else 7}]
    return {"matcher": {"id": "byName", "options": name}, "properties": props}


def table(title, description, sql, y, w, h, overrides=(), x=0):
    return {"id": next(_id), "type": "table", "title": title, "description": description, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": [target(sql)],
            "options": {"showHeader": True, "cellHeight": "sm"},
            "fieldConfig": {"defaults": {"noValue": "—", "custom": {"align": "auto", "cellOptions": {"type": "auto"}}}, "overrides": list(overrides)}}


def hide(name):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": "custom.hidden", "value": True}]}


def annotation(name, sql, color, ids, columns=("time", "timeEnd"), enable=True):
    return {"name": name, "enable": enable, "iconColor": color, "datasource": DS,
            "target": {"refId": "Anno", "queryType": "table", "rawQueryText": " ".join(sql.split()), "queryText": " ".join(sql.split()), "timeColumns": list(columns)},
            "filter": {"exclude": False, "ids": ids}}


LATEST = " · latest"
RED, ORANGE, BLUE, GRAY, GREEN, PURPLE, TEAL = "red", "orange", "blue", "gray", "green", "purple", "dark-green"
W = "${window}"
P_PIN, P_COV, P_MIS, P_PSI, P_NIGHT = 8, 9, 10, 11, 12
_id = iter(range(1, 100))  # ids: stats 1-7, alerts 8.. are assigned in order below

panels = [
    row("Now", 0),
    row("Days in the time range", 4),
    stat("Environment", "Store shown and the last forecast day in the time range. The tiles, tables and charts below follow that day.", ENVIRONMENT, 0, 12, y=5, size=22),
    stat("Champion", "Version serving the forecast on the day shown, and the date it started serving.", CHAMPION, 12, 12, y=5),
    stat("Pipeline" + LATEST, "State of the nightly run, now. late: no night for 15 minutes or 3 intervals (26 h for a cron schedule), the NightlyRunMissing rule; failed: the last attempt failed; finished: the configured period is done.", PIPELINE, 0, 4, y=1,
         mappings=colors(**{"on time": GREEN, "late": ORANGE, "failed": RED, "finished": BLUE, "unknown": GRAY})),
    stat("Last run" + LATEST, "When the last night finished (real clock).", LAST_RUN, 4, 5, y=1, unit="dateTimeAsIso"),
    stat("Challenger" + LATEST, "Shadow progress now: version, days scored / shadow days, running mean pinball of challenger / champion.", CHALLENGER, 9, 5, y=1),
    stat("Next review" + LATEST, "Next scheduled quality-gate review, and the first day a new alert may start one (alert:); not a date while automation is paused or a shadow runs.", NEXT_REVIEW, 14, 6, y=1),
    stat("Auto" + LATEST, "Whether the system may change models by itself, now.", AUTOMATION, 20, 4, y=1,
         mappings=colors(on=GREEN)),
]
panels += [
    table("Open alerts", "Forecast quality alerts at the last night up to the day shown. Since is when the alert first opened, possibly before it became critical. Value, limit and severity are from the night shown. Action is known only for the latest night. Monitor only means this rule does not trigger retraining, even with Auto on.", ALERTS, 8, 24, 6, overrides=[
        {"matcher": {"id": "byName", "options": "severity"}, "properties": [
            {"id": "custom.cellOptions", "value": {"type": "color-text"}},
            {"id": "mappings", "value": colors(critical=RED, warning=ORANGE)}]}]),
    table("Flow runs", "Nightly flow runs in the time range, failed first, then interrupted, then newest. logs opens the Prefect run with its log (Production only, when the run has an id). commit, config and data are the code, configuration and source file (SHA-256) behind the forecast of that run.",
          FLOW_RUNS, 14, 24, 8, overrides=[
              hide("link"),
              *({"matcher": {"id": "byName", "options": name}, "properties": [{"id": "custom.width", "value": width}]}
                for name, width in (("date", 105), ("status", 100), ("seconds", 80), ("prefect", 70), ("run", 90), ("commit", 85), ("config", 90), ("data", 90))),
              {"matcher": {"id": "byName", "options": "prefect"}, "properties": ["@@PREFECT@@"]},
              {"matcher": {"id": "byName", "options": "seconds"}, "properties": [{"id": "decimals", "value": 1}]},
              {"matcher": {"id": "byName", "options": "status"}, "properties": [
                  {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                  {"id": "mappings", "value": colors(failed=RED, interrupted=ORANGE)}]}]),
    timeseries(f"MAE{W}", "Mean absolute error of the middle forecast, in the unit of demand, over the last window of scored nights (line) and each day (points). It explains the pinball loss and has no limit of its own: no alert uses it. A window not yet full has no value.",
               MAE, 0, 22, 8, 8, minimum=0, overrides=[line("daily", GRAY, points=True, hidden_line=True), line("rolling", BLUE)]),
    timeseries(f"Pinball loss{W}", "Pinball loss weights underestimates by the forecast quantile and overestimates by its complement. Lower is better. Points average the quantiles each day. The line averages a full window. Reference comes from validation. An absent limit is unset in this store or, for warning, unreachable because critical applies first. Symmetric log scale.",
               PINBALL, 8, 22, 8, 8, symlog=True, overrides=[
                   line("daily", GRAY, points=True, hidden_line=True), line("rolling", BLUE), line("reference", GRAY, dash=True, width=1),
                   line("warning", ORANGE, dash=True, width=1), line("critical", RED, dash=True, width=1)]),
    timeseries(f"Coverage{W}", "Coverage is the share of scored days inside the interval. Raw uses the model output. Served uses what users saw after any adjustment. Limits apply to raw coverage. A missing limit line means the store has no such limit.",
               COVERAGE, 16, 22, 8, 8, unit="percentunit", overrides=[
                   line("served", BLUE), line("raw", GRAY), line("target", GRAY, dash=True, width=1),
                   line("warning (raw)", ORANGE, dash=True, width=1), line("critical (raw)", RED, dash=True, width=1)]),
    timeseries(f"Miss above / below{W}", "Days in the last window of scored nights with the actual above the served upper bound or below the lower bound, and the alert limits. A missing limit line means the store has no such limit. A window not yet full has no value.",
               MISSES, 0, 30, 12, 7, unit="none", minimum=0, overrides=[
                   line("above", PURPLE, points=True), line("below", TEAL, dash=True, points=True),
                   line("limit above", ORANGE, dash=True, width=1), line("limit below", ORANGE, dash=True, width=1)]),
    timeseries("PSI demand${psi_window}", "Population stability index (PSI) compares the shares of demand in each band of the training reference with the recent window, which can include days before the first forecast. Larger values mean a bigger shift. A missing limit line means the store has no such limit.",
               PSI, 12, 30, 12, 7, span=None, overrides=[
                   line("psi", BLUE, points=True), line("warning", ORANGE, dash=True, width=1), line("critical", RED, dash=True, width=1)]),
    timeseries("Night duration (s)", "Seconds each nightly run took, by forecast date. Crosses are failed attempts (at the time they ran) and interrupted attempts (at 0).",
               NIGHTS, 0, 37, 24, 6, unit="suffix: s", minimum=0, span=None, overrides=[
                   line("ok", BLUE, points=True, hidden_line=True), line("failed", RED, points=True, hidden_line=True), line("interrupted", ORANGE, points=True, hidden_line=True)]),
    table("Decisions", "Model decisions, newest first. Delta compares candidate mean pinball with the champion on the same days. Negative is better. A slightly worse candidate can pass within the configured tolerance and enter shadow evaluation. A pass alone does not promote it. Markers show promotions, rejections, failed gates and rollbacks.",
          DECISIONS, 43, 24, 10, overrides=[
              hide("link"),
              *({"matcher": {"id": "byName", "options": name}, "properties": [{"id": "custom.width", "value": width}]}
                for name, width in (("date", 105), ("event", 130), ("version", 90), ("mlflow", 70), ("delta", 75), ("candidate", 90), ("champion", 90), ("days", 60), ("operator", 90))),
              {"matcher": {"id": "byName", "options": "mlflow"}, "properties": ["@@LINKS@@"]},
              {"matcher": {"id": "byName", "options": "delta"}, "properties": [{"id": "unit", "value": "percentunit"}, {"id": "decimals", "value": 1}]},
              {"matcher": {"id": "byName", "options": "candidate"}, "properties": [{"id": "decimals", "value": 3}]},
              {"matcher": {"id": "byName", "options": "champion"}, "properties": [{"id": "decimals", "value": 3}]}]),
]
for p, (i, _) in zip(panels, enumerate(panels)):
    p["id"] = i + 1
ids = {p["title"]: p["id"] for p in panels}
charts = [ids[t] for t in ids if "MAE" in t or "Pinball" in t or "Coverage" in t or "Miss" in t or "PSI" in t or "Night" in t]

ENV_VAR = {"name": "env", "label": "Store", "type": "datasource", "query": "frser-sqlite-datasource", "hide": 2, "includeAll": False, "multi": False,
           "refresh": 1, "regex": "/^Production store$/", "current": {"text": "Production store", "value": "bloodcast-prod"}, "options": []}
QUERY_VAR = lambda name, sql: {"name": name, "type": "query", "hide": 2, "datasource": DS, "refresh": 2, "query": " ".join(sql.split()),
                               "current": {}, "options": [], "definition": " ".join(sql.split())}
dashboard = {
    "uid": "bloodcast-operations", "title": "Operations · Prod", "tags": ["bloodcast"], "timezone": "utc", "schemaVersion": 39, "version": 1,
    "refresh": "10s", "time": {"from": "__TIME_FROM__", "to": "__TIME_TO__"},
    "graphTooltip": 1, "editable": False, "links": ["@@MAINTENANCE@@", "@@WORKBENCH@@"],
    "templating": {"list": [
        ENV_VAR,
        QUERY_VAR("window", WINDOW), QUERY_VAR("psi_window", PSI_WINDOW)]},
    "annotations": {"list": [
        annotation("Alert: pinball", spans(["error_too_high"]), "rgba(160,160,160,0.28)", [ids[t] for t in ids if "Pinball" in t]),
        annotation("Alert: coverage", spans(["coverage_too_low"]), "rgba(160,160,160,0.28)", [ids[t] for t in ids if "Coverage" in t]),
        annotation("Alert: misses", spans(["upper_misses", "lower_misses"]), "rgba(160,160,160,0.28)", [ids[t] for t in ids if "Miss" in t]),
        annotation("Alert: PSI", spans(["demand_drift"]), "rgba(160,160,160,0.28)", [ids[t] for t in ids if "PSI" in t]),
        annotation("Model decisions", MARKS, "rgba(120,120,255,0.8)", charts, columns=("time",)),
    ]},
    "panels": panels,
}
# Recorded only by the nightly schedule, which Dev does not have.
SCHEDULE_ONLY = ("Pipeline" + LATEST, "Last run" + LATEST, "Night duration (s)", "Flow runs")


def dev_board():
    board = copy.deepcopy(dashboard)
    board.update(uid="bloodcast-operations-dev", title="Operations · Dev", links=[])  # Prefect runs Production only
    board["time"] = {"from": "2018-01-01T00:00:00.000Z", "to": "2018-12-31T23:59:59.000Z"}  # ops_zenodo_dev2018.yaml, not the Production period
    env = board["templating"]["list"][0]
    env.update(regex="/^Development store$/", current={"text": "Development store", "value": "bloodcast-dev"})
    gaps = [p["gridPos"] for p in board["panels"] if p["title"] in ("Night duration (s)", "Flow runs")]
    board["panels"] = [p for p in board["panels"] if p["title"] not in SCHEDULE_ONLY]
    for n, tile in enumerate(p for p in board["panels"] if p["title"].endswith(LATEST)):
        tile["gridPos"].update(x=8 * n, w=8)
    for panel in board["panels"]:
        grid = panel["gridPos"]
        grid["y"] -= sum(g["h"] for g in gaps if g["y"] < grid["y"])
        if panel["title"] == "Decisions":  # Dev models are not in the Production MLflow
            panel["fieldConfig"]["overrides"] = [o for o in panel["fieldConfig"]["overrides"] if o["matcher"]["options"] != "mlflow"] + [hide("mlflow")]
    kept = {p["id"] for p in board["panels"]}
    for note in board["annotations"]["list"]:
        note["filter"]["ids"] = [i for i in note["filter"]["ids"] if i in kept]
    return board


def one_line(sql):
    return " ".join(sql.split())


NAMES = ("PIPELINE", "LAST_RUN", "ENVIRONMENT", "CHAMPION", "CHALLENGER", "NEXT_REVIEW", "AUTOMATION", "ALERTS", "MAE", "PINBALL", "COVERAGE",
         "MISSES", "PSI", "NIGHTS", "FLOW_RUNS", "DECISIONS", "MARKS", "WINDOW", "PSI_WINDOW")
RULES = (["error_too_high"], ["coverage_too_low"], ["upper_misses", "lower_misses"], ["demand_drift"])
TO_POSTGRES = {one_line(globals()[n]): one_line(getattr(postgres, n)) for n in NAMES}
TO_POSTGRES.update({one_line(spans(r)): one_line(postgres.spans(r)) for r in RULES})
POSTGRES = "grafana-postgresql-datasource"


def postgres_board(board):
    """The same dashboard for a store in PostgreSQL. A query without a translation is a KeyError here."""
    board = copy.deepcopy(board)

    def convert(node):
        if isinstance(node, list):
            for item in node:
                convert(item)
        elif isinstance(node, dict):
            if node.get("type") == DS["type"] and "uid" in node:
                node["type"] = POSTGRES
            if "queryText" in node:
                series = node.pop("queryType") == "time series"
                sql = TO_POSTGRES[node.pop("queryText")]
                for name in ("rawQueryText", "timeColumns"):
                    node.pop(name)
                node.update(rawSql=sql, rawQuery=True, editorMode="code", format="time_series" if series else "table")
            for item in list(node.values()):
                convert(item)

    convert(board)
    for variable in board["templating"]["list"]:
        if variable["type"] == "query":
            variable["query"] = variable["definition"] = TO_POSTGRES[variable["query"]]
        elif variable["query"] == DS["type"]:
            variable["query"] = POSTGRES
    return board


def page_board(board):
    """What src/bloodcast/operations_page.py needs of a dashboard: the same SQL and looks, without Grafana's format."""
    def look(override):
        p = {q["id"]: q["value"] for q in override["properties"] if isinstance(q, dict)}
        return {"color": p["color"]["fixedColor"], "width": p.get("custom.lineWidth", 2), "line": p.get("custom.lineWidth", 2) > 0,
                "dash": "custom.lineStyle" in p, "points": "custom.showPoints" in p}

    panels = []
    for p in board["panels"]:
        if p["type"] == "row":
            continue
        base, over = p["fieldConfig"]["defaults"], p["fieldConfig"]["overrides"]
        values = {o["matcher"]["options"]: q["value"] for o in over for q in o["properties"] if isinstance(q, dict) and q["id"] == "mappings"}
        values.update({"value": base["mappings"]} if base.get("mappings") else {})
        custom = base.get("custom", {})
        panels.append({
            "type": p["type"], "title": p["title"], "description": p["description"], "sql": p["targets"][0]["queryText"], "postgres": TO_POSTGRES[p["targets"][0]["queryText"]], "unit": base.get("unit"),
            "colors": {n: {k: v["color"] for m in ms for k, v in m["options"].items()} for n, ms in values.items()},
            "hidden": [o["matcher"]["options"] for o in over if {"id": "custom.hidden", "value": True} in o["properties"]],
            "series": {o["matcher"]["options"]: look(o) for o in over} if p["type"] == "timeseries" else {},
            "gap": (custom.get("spanNulls") or 0) // 1000, "minimum": custom.get("axisSoftMin"), "symlog": "scaleDistribution" in custom})
    names = {p["id"]: p["title"] for p in board["panels"]}
    return {"panels": panels, "variables": {v["name"]: {"sql": v["query"], "postgres": TO_POSTGRES[v["query"]]} for v in board["templating"]["list"] if v["type"] == "query"},
            "annotations": [{"sql": a["target"]["queryText"], "postgres": TO_POSTGRES[a["target"]["queryText"]], "span": "timeEnd" in a["target"]["timeColumns"],
                             "panels": [names[i] for i in a["filter"]["ids"]]} for a in board["annotations"]["list"]]}


if __name__ == "__main__":
    page = Path(__file__).parents[2] / "src/bloodcast/operations_panels.json"
    page.write_text(json.dumps({"prod": page_board(dashboard), "dev": page_board(dev_board())}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    # Each links property sits alone on one line, so the image's entrypoint can drop it when its address is not
    # configured (Production MLflow: `"title": "MLflow"`; Prefect: `"title": "Prefect"`).
    links = json.dumps({"id": "links", "value": [{"title": "MLflow", "url": "${__data.fields.link}", "targetBlank": True}]})
    prefect = json.dumps({"id": "links", "value": [{"title": "Prefect", "url": "${__data.fields.link}", "targetBlank": True}]})
    maintenance = json.dumps({"title": "Maintenance", "type": "link", "icon": "external link", "url": "__PREFECT_URL__/deployments",
                              "tooltip": "Open Prefect Deployments", "targetBlank": True})
    workbench = json.dumps({"title": "Workbench", "type": "link", "icon": "external link", "url": "__MLFLOW_DEV_URL__/#/experiments?workflowType=machine_learning",
                            "tooltip": "Open the MLflow workbench", "targetBlank": True})
    for name, board in (("operations.json", dashboard), ("operations-dev.json", dev_board()), ("operations-postgres.json", postgres_board(dashboard))):
        out = Path(__file__).parent / "dashboards" / name
        text = json.dumps(board, indent=1, ensure_ascii=False).replace('"@@LINKS@@"', links).replace('"@@PREFECT@@"', prefect).replace('"@@MAINTENANCE@@"', maintenance).replace('"@@WORKBENCH@@"', workbench)
        out.write_text(text + "\n", encoding="utf-8")
        print(out, len(board["panels"]), "panels")
