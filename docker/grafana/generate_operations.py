"""Writes dashboards/operations.json (Production), operations-dev.json and the panels of the API page (operations_page.py). Run: python docker/grafana/generate_operations.py

Each dashboard reads one store, named by its hidden `env` data source variable; a link from the forecast page sets
`from` and `to`. Dev is stepped by hand, so its dashboard leaves out what only the nightly schedule records. Everything shown comes from the stored rows and the stored
`state`; no limit, window or date is typed in here. The time axis is the forecast date, and the end of the time range is
the day viewed: the tiles and tables that can be computed for a day follow it, the others are grouped under Now.
"""
import copy
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import operations_postgres as postgres  # noqa: E402
from operations_postgres import SHOWN, daily_chart, decision_rows, performance, rule_names  # noqa: E402

DS = {"type": "frser-sqlite-datasource", "uid": "${env}"}
DAY = 86400


def fields(names):
    """The named values of one item of a JSON list, each as a column of the same name."""
    return ", ".join('json_extract(r.value, \'$."{0}"\') AS "{0}"'.format(n) for n in names)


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

LIVE = f"COALESCE(json_extract({state('run_mode')}, '$'), 'replay') = 'live'"
LAST_DAY = f"json_extract({state('last_run_day')}, '$')"
FIRST_DAY = f"json_extract({state('ops_start')}, '$')"
RAN_AT = f"json_extract({state('last_run_at')}, '$')"
PIPELINE = f"""
SELECT COALESCE((SELECT CASE WHEN status = 'started' THEN 'running' ELSE status END FROM night_runs ORDER BY rowid DESC LIMIT 1),
                CASE WHEN {LAST_DAY} IS NULL THEN 'no night yet' ELSE 'ok' END) AS value
"""
LAST_RUN = f"""
SELECT COALESCE((SELECT 'night of ' || forecast_date || CASE WHEN seconds IS NULL THEN ' · ' || CASE WHEN status = 'started' THEN 'running' ELSE status END
       ELSE ' · ' || printf('%.1f', seconds) || ' s' END FROM night_runs ORDER BY rowid DESC LIMIT 1),
       'night of ' || {LAST_DAY}, 'no night yet') AS value
"""
REAL_CLOCK = f"SELECT COALESCE(strftime('%Y-%m-%d %H:%M', {RAN_AT}) || ' UTC', 'not recorded') AS value"
ENVIRONMENT = f"""
SELECT CASE {ENV} WHEN 'bloodcast-prod' THEN 'Prod' WHEN 'bloodcast-dev' THEN 'Dev' ELSE {ENV} END || ' · ' ||
  COALESCE((SELECT MAX(target_date) FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF}), '—') AS value
"""
CHAMPION = f"""
SELECT 'v' || f.model_version || ' since ' || COALESCE(
  (SELECT MAX(date) FROM model_events WHERE event IN ('promote', 'rollback') AND model_version = f.model_version AND date <= {ASOF}),
  (SELECT MIN(target_date) FROM forecasts WHERE role = 'champion' AND model_version = f.model_version))
  || COALESCE((SELECT CASE WHEN json_extract(details, '$.reason') = 'calendar' THEN ' · scheduled refit, needs no trial' ELSE '' END
    FROM model_events WHERE event = 'train' AND model_version = f.model_version ORDER BY rowid DESC LIMIT 1), '')
  AS value, CASE WHEN '__MLFLOW_URL__' = '' OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || json_extract({state('registered_model')}, '$')
  || '/versions/' || f.model_version || '?workflowType=machine_learning' END AS value_link
FROM (SELECT (SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF} ORDER BY target_date DESC LIMIT 1) AS model_version) f
"""
# Written after every night by ops/decisions.py from the stored rows (ops/lineage.py, ops/shadow.py).
CHALLENGER = f"SELECT COALESCE(json_extract({state('shadow_flag')}, '$.text'), 'not recorded') AS value"
# When the models are looked at next. The usual loop counts from its last training (ops/daily.py, step 4). The policies have
# clocks of their own (ops/policies.py): refits lie on a calendar that starts on the first day of operation (refit_day), and an
# alert starts a comparison once enough real numbers came in since the last comparison and since operation began (_compare).
# Night D knows the numbers up to D-1, so night D+n knows n more: the dates below hold while every day brings its number.
KIND = policy("kind")
TRIGGER_RULES = f"COALESCE({policy('trigger_rules')}, CASE WHEN {KIND} = 'pool' THEN '[\"upper_misses\"]' ELSE '[]' END)"
LAST_COMPARISON = f"json_extract({state('last_comparison')}, '$')"


def numbers_since(day):
    return f"(SELECT COUNT(*) FROM actuals WHERE series = json_extract({state('target_series')}, '$') AND date >= {day})"


NEXT_REFIT = (f"date({LAST_DAY}, '+' || (1 + ({policy('cadence_days')} - CAST(julianday({LAST_DAY}) - julianday({FIRST_DAY}) + 1 AS INTEGER) % {policy('cadence_days')}) "
              f"% {policy('cadence_days')}) || ' days')")
NEXT_COMPARISON = (f"date({LAST_DAY}, '+' || MAX(1, {policy('comparison_days')} - {numbers_since(FIRST_DAY)}, "
                   f"CASE WHEN {LAST_COMPARISON} IS NULL THEN 1 ELSE {policy('recheck_days')} - {numbers_since(LAST_COMPARISON)} END) || ' days')")
# A night scores the day before it, so a trial of 14 nights that starts on the 2nd is decided on the 16th, whether that night has run or not.
TRIAL_BASE = f"MAX({LAST_DAY}, COALESCE(json_extract({state('shadow_start')}, '$'), {LAST_DAY}))"
TRIAL_ENDS = f"COALESCE(date({TRIAL_BASE}, '+' || MAX(1, json_extract({state('shadow_days')}, '$') - COALESCE(json_array_length({state('shadow_scores')}), 0)) || ' days') || ' · ', '') || 'trial of v' || json_extract({state('challenger')}, '$') || ' ends'"
NEXT_REVIEW = f"""
WITH p AS (
  SELECT json_extract({state('last_train')}, '$') AS trained, {LAST_DAY} AS day,
         {policy('schedule_days')} AS schedule_days, {policy('min_days_between')} AS gap,
         json_array_length({TRIGGER_RULES}) AS triggers, {policy('retry_while_open')} AS retry,
         (SELECT COUNT(*) FROM json_each({state('incidents')}) i, json_each({TRIGGER_RULES}) t
           WHERE json_extract(i.value, '$.rule') = t.value) AS open_triggers
), d AS (
  SELECT *, CASE WHEN schedule_days IS NOT NULL THEN MAX(date(day, '+1 day'), date(trained, '+' || schedule_days || ' days')) END AS scheduled,
            CASE WHEN triggers > 0 THEN MAX(date(day, '+1 day'), date(trained, '+' || COALESCE(gap, 0) || ' days')) END AS eligible FROM p
)
SELECT CASE
  WHEN {state('automation_paused')} IS NOT NULL AND {state('automation_paused')} != 'null' THEN 'paused'
  WHEN {KIND} IN ('once', 'checked', 'adjusted') THEN 'none: this setup keeps its first model'
  WHEN {KIND} IN ('scheduled', 'pool') THEN COALESCE('refit ' || {NEXT_REFIT}, 'not known before the first night') || CASE
    WHEN {KIND} = 'scheduled' OR day IS NULL THEN ''
    WHEN json_extract({state('challenger')}, '$') IS NOT NULL THEN ' · ' || {TRIAL_ENDS}
    WHEN open_triggers > 0 THEN ' · comparison ' || {NEXT_COMPARISON}
    ELSE ' · models are compared only after ' || {policy('upper_misses')} || ' of ' || {policy('window_days')} || ' nights above the range, from ' || {NEXT_COMPARISON} || ' on' END
  WHEN json_extract({state('challenger')}, '$') IS NOT NULL THEN {TRIAL_ENDS}
  WHEN retry AND open_triggers > 0 AND eligible IS NOT NULL THEN MIN(eligible, COALESCE(scheduled, eligible)) || ' · retry'
  WHEN scheduled IS NOT NULL THEN scheduled || COALESCE(' · alert: ' || eligible, '')
  WHEN eligible IS NOT NULL THEN 'alert: ' || eligible
  ELSE '—' END AS value FROM d
"""
AUTOMATION = f"""
SELECT CASE WHEN {state('automation_paused')} IS NULL OR {state('automation_paused')} = 'null' THEN CASE WHEN {KIND} IN ('once', 'checked', 'adjusted') THEN 'not used here' ELSE 'automatic' END
  ELSE 'paused · ' || json_extract({state('automation_paused')}, '$.operator') || ' · since ' || json_extract({state('automation_paused')}, '$.since') END AS value
"""

# Each night reviews the preceding demand day, also used by the charts and shaded regions.
ALERTS = f"""
WITH h AS (
  SELECT incidents, forecast_date, forecast_date = (SELECT MAX(forecast_date) FROM incident_history) AS newest FROM incident_history
  WHERE forecast_date = (SELECT MAX(forecast_date) FROM incident_history WHERE forecast_date <= date({ASOF}, '+1 day'))), active AS (
SELECT {rule_names("json_extract(i.value, '$.rule')")} AS alert,
  CASE json_extract(i.value, '$.rule')
    WHEN 'coverage_too_low' THEN printf('%.1f%% < %.1f%%', json_extract(i.value, '$.value') * 100, json_extract(i.value, '$.threshold') * 100)
    WHEN 'upper_misses' THEN printf('%d >= %d', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    WHEN 'lower_misses' THEN printf('%d >= %d', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    WHEN 'demand_drift' THEN printf('%.3f > %.3f', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold'))
    ELSE printf('%.3f > %.3f', json_extract(i.value, '$.value'), json_extract(i.value, '$.threshold')) END AS "value / limit",
  CASE
    WHEN NOT EXISTS (SELECT 1 FROM json_each({TRIGGER_RULES}) t WHERE t.value = json_extract(i.value, '$.rule')) THEN 'Monitor only'
    WHEN NOT h.newest THEN COALESCE((SELECT CASE event WHEN 'comparison' THEN 'Compared models' WHEN 'gate_pass' THEN 'Check passed'
         WHEN 'gate_fail' THEN 'Check failed' END FROM model_events WHERE date = h.forecast_date AND
         (event = 'comparison' OR (event IN ('gate_pass', 'gate_fail') AND json_extract(details, '$.reason') LIKE 'alert:%' || json_extract(i.value, '$.rule') || '%')) ORDER BY rowid LIMIT 1), 'No new check')
    WHEN {state('automation_paused')} IS NOT NULL AND {state('automation_paused')} != 'null' THEN 'Blocked: paused'
    WHEN json_extract({state('challenger')}, '$') IS NOT NULL THEN 'Blocked: shadow'
    WHEN {KIND} = 'pool' THEN 'Compare models ' || {NEXT_COMPARISON}
    WHEN {policy('retry_while_open')} AND json_extract({state('last_train')}, '$') IS NOT NULL THEN 'Retrain ' || MAX(date(json_extract({state('last_run_day')}, '$'), '+1 day'),
         date(json_extract({state('last_train')}, '$'), '+' || COALESCE({policy('min_days_between')}, 0) || ' days'))
    WHEN {policy('schedule_days')} IS NOT NULL THEN 'Retrain ' || MAX(date(json_extract({state('last_run_day')}, '$'), '+1 day'),
         date(json_extract({state('last_train')}, '$'), '+' || {policy('schedule_days')} || ' days'))
    ELSE 'Monitor only' END AS action,
  CASE json_extract(i.value, '$.level') WHEN 'CRITICAL' THEN 'critical' ELSE 'warning' END AS severity,
  json_extract(i.value, '$.first_seen') AS "open since",
  json_extract(i.value, '$.last_checked') AS measured,
  COALESCE(json_extract({state('notes')}, '$.rules.' || json_extract(i.value, '$.rule')), 'Details unavailable') AS "what it measures"
FROM h, json_each(h.incidents) i
)
SELECT * FROM active
UNION ALL
SELECT CASE WHEN EXISTS (SELECT 1 FROM h) THEN 'No alert is open' ELSE 'Nothing recorded' END,
       NULL, NULL, NULL, NULL, NULL, NULL
WHERE NOT EXISTS (SELECT 1 FROM active)
ORDER BY severity, "open since"
"""

# Mean absolute error of the middle forecast over the last `window_days` scored nights; a partial window shows nothing.
MAE = f"""
WITH r AS (SELECT date, abs_error, ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time, CASE WHEN COUNT(*) = n.n THEN AVG(b.abs_error) END AS rolling, a.abs_error AS daily
FROM r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn, n
WHERE {within('a.date')} GROUP BY a.rn ORDER BY a.date
"""
PINBALL = f"""
SELECT {epoch('date')} AS time, rolling_score AS rolling, score AS daily
FROM monitoring WHERE {within('date')} ORDER BY date
"""
COVERAGE = f"""
SELECT {epoch('date')} AS time, COALESCE(served_rolling_coverage, rolling_coverage) AS served, rolling_coverage AS raw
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
  CASE WHEN COUNT(*) = n.n THEN SUM(b.below) END AS below
FROM r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn, n
WHERE {within('a.date')} GROUP BY a.rn ORDER BY a.date
"""
PSI = f"""
SELECT {epoch('psi_checked_date')} AS time, psi_demand AS psi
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
MAE = daily_chart(MAE, ("rolling", "daily"))
PINBALL = daily_chart(PINBALL, ("rolling", "daily"), f"""
  json_extract({state('reference_score')}, '$') AS reference,
  json_extract({state('reference_score')}, '$') * CASE WHEN {th('score_ratio_warning')} < {th('score_ratio_critical')}
    THEN {th('score_ratio_warning')} END AS warning,
  json_extract({state('reference_score')}, '$') * COALESCE({th('score_ratio_critical')}, {th('score_ratio_warning')}) AS critical""")
COVERAGE = daily_chart(COVERAGE, ("served", "raw"), f"""
  json_extract({state('nominal_coverage')}, '$') AS target,
  json_extract({state('reference_coverage')}, '$') - CASE WHEN {th('coverage_drop')} < {th('coverage_drop_critical')}
    THEN {th('coverage_drop')} END AS "warning (raw)",
  json_extract({state('reference_coverage')}, '$') - COALESCE({th('coverage_drop_critical')}, {th('coverage_drop')}) AS "critical (raw)" """)
MISSES = daily_chart(MISSES, ("above", "below"), f"""
  {policy('upper_misses')} AS "limit above", NULLIF({policy('lower_misses')}, {policy('upper_misses')}) AS "limit below" """)
PSI = daily_chart(PSI, ("psi",), f"""
  {policy('psi_warning')} AS warning, {policy('psi_critical')} AS critical""")
NIGHTS = daily_chart(NIGHTS, ("ok", "failed", "interrupted"))

# Flow runs, failed first, then interrupted, then newest. An attempt that made no forecast has no model, dataset,
# configuration or commit. `dataset`: the version this night used and the last day in it; days typed in or corrected give
# another version. `run`: what started the attempt and the end of its id there, because the beginning is a time and equal for
# neighbours. Each *_link is empty where the deployment has no such address. (No SQL comments in a query: it is one line.)
NIGHTS_EXPERIMENT = f"json_extract({state('nights_experiment')}, '$')"


def later_column(name):
    """A column of night_runs that a store of an older version does not have yet: the name then means the NULL outside."""
    return f"(SELECT (SELECT {name} FROM night_runs x WHERE x.rowid = night_runs.rowid) FROM (SELECT NULL AS {name}) absent)"


LOG_URL, RUNNER = later_column("log_url"), later_column("runner")
FLOW_RUNS = f"""
SELECT n.forecast_date AS day, CASE WHEN n.repaired THEN 'repaired later · ' ELSE '' END || n.status_now || COALESCE(' · ' || n.error_class || COALESCE(': ' || n.error_message, ''), '') AS status, COALESCE('v' || f.model_version, 'none') AS model,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(substr(COALESCE(v.dvc_md5, d.data_seen_sha256), 1, 8) || COALESCE(' · to ' || CASE WHEN v.last_data_date IS NOT NULL
    THEN MIN(v.last_data_date, date(n.forecast_date, '-1 day')) ELSE (SELECT MAX(o.observed_date) FROM night_details o WHERE o.forecast_date <= n.forecast_date AND o.observed_value IS NOT NULL) END, ''), 'not recorded') END AS dataset,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(COALESCE((SELECT json_extract(c.value, '$.name') || ' · ' FROM json_each({state('configurations')}) c
    WHERE json_extract(c.value, '$.sha256') = f.config_sha256 LIMIT 1), '') || substr(f.config_sha256, 1, 8), 'not recorded') END AS configuration,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(substr(f.git_head, 1, 7), 'not recorded') END AS "commit", n.seconds,
  CASE WHEN v.mlflow_run_id IS NOT NULL THEN 'night …' || substr(v.mlflow_run_id, -8) ELSE 'attempt …' || substr(n.attempt_id, -8) END
    AS run, CASE WHEN {LIVE} THEN strftime('%Y-%m-%d ', n.started_at) ELSE '' END || strftime('%H:%M:%S', n.started_at) || COALESCE(' – ' || strftime('%H:%M:%S', n.finished_at), ', end not recorded') AS "started – ended (UTC)",
  CASE WHEN '__MLFLOW_URL__' = '' OR f.model_version IS NULL OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || json_extract({state('registered_model')}, '$') || '/versions/' || f.model_version || '?workflowType=machine_learning' END AS model_link,
  CASE WHEN '__MLFLOW_URL__' = '' OR f.config_sha256 IS NULL OR NOT {PROD} THEN ''
    WHEN v.mlflow_run_id IS NOT NULL AND {NIGHTS_EXPERIMENT} IS NOT NULL THEN '__MLFLOW_URL__/#/experiments/' || {NIGHTS_EXPERIMENT} || '/runs/' || v.mlflow_run_id || '/artifacts/config.yaml' ELSE '' END AS configuration_link,
  CASE WHEN '__MLFLOW_URL__' = '' OR v.mlflow_run_id IS NULL OR {NIGHTS_EXPERIMENT} IS NULL OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/experiments/' || {NIGHTS_EXPERIMENT} || '/runs/' || v.mlflow_run_id || '?workflowType=machine_learning&startTimeLabel=ALL' END AS run_link,
  n.log AS status_link
FROM (SELECT attempt_id, forecast_date, started_at, finished_at, seconds, status, error_class, error_message, flow_run_id, rowid AS id,
    CASE WHEN COALESCE({LOG_URL}, '') != '' THEN {LOG_URL} WHEN '__PREFECT_URL__' = '' OR NOT {PROD} OR COALESCE(flow_run_id, '') = '' OR COALESCE({RUNNER}, 'Prefect') != 'Prefect' THEN ''
         ELSE '__PREFECT_URL__/runs/flow-run/' || flow_run_id || '?tab=Logs' END AS log,
    status != 'ok' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.forecast_date = night_runs.forecast_date AND m.rowid > night_runs.rowid AND m.status = 'ok') AS repaired,
    CASE WHEN status = 'started' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.rowid > night_runs.rowid) THEN 'interrupted'
         WHEN status = 'started' THEN 'running' ELSE status END AS status_now FROM night_runs WHERE {within('forecast_date')}) n
LEFT JOIN forecasts f ON f.role = 'champion' AND f.target_date = n.forecast_date AND n.status_now = 'ok'
LEFT JOIN data_versions v ON v.forecast_date = n.forecast_date AND n.status_now = 'ok'
LEFT JOIN night_details d ON d.forecast_date = n.forecast_date AND n.status_now = 'ok'
ORDER BY CASE WHEN n.repaired THEN 2 WHEN n.status_now = 'failed' THEN 0 WHEN n.status_now = 'interrupted' THEN 1 ELSE 2 END, n.forecast_date DESC, n.id DESC
"""
# One row per decision, the same records as the runs of the MLflow experiment `decisions`, as known after the last night.
DECISIONS = f"""
WITH records AS (
SELECT r.key AS sequence, {fields(SHOWN)},
  CASE WHEN '__MLFLOW_URL__' != '' AND {PROD} THEN json_extract({state('decision_runs')}, '$."' || json_extract(r.value, '$.decision') || '".run') END AS decision_run,
  CASE WHEN '__MLFLOW_URL__' = '' OR json_extract(r.value, '$.version') IS NULL OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || json_extract({state('registered_model')}, '$')
    || '/versions/' || json_extract(r.value, '$.version') || '?workflowType=machine_learning' END AS candidate_link
FROM json_each({state('decision_records')}) r)
{decision_rows("instr")}
"""


# --- the trial of the day viewed ---------------------------------------------------------------------------------
TRIAL = (f"(SELECT t.value FROM json_each({state('shadow_trials')}) t WHERE json_extract(t.value, '$.from') <= {ASOF} "
         f"AND CASE WHEN json_extract(t.value, '$.running') THEN {LAST_DAY} ELSE json_extract(t.value, '$.to') END >= date($__from / 1000, 'unixepoch') "
         "ORDER BY json_extract(t.value, '$.from') DESC LIMIT 1)")


# Why the section is empty. A table says it in its only row, whose empty columns are hidden; the charts say it in their titles.
NO_TRIAL = (f"CASE WHEN COALESCE(json_extract({state('shadow_flag')}, '$.text'), '') LIKE '%does not use%' THEN 'This system does not use shadow trials' "
            f"WHEN COALESCE(json_array_length({state('shadow_trials')}), 0) = 0 THEN 'No candidate has been on trial yet' ELSE 'No trial in this range' END")
SHADOW_NONE = f"SELECT CASE WHEN {TRIAL} IS NULL THEN ' · ' || {NO_TRIAL} ELSE '' END AS value"


def of_trial(part, names):
    rows = f"CASE WHEN {TRIAL} IS NULL THEN json_array(json_object('{names[0]}', {NO_TRIAL})) ELSE json_extract({TRIAL}, '$.{part}') END"
    columns = fields(names)
    if part == "performance":
        return performance(f"SELECT r.key AS position, {columns} FROM json_each({rows}) r")
    return f"SELECT {columns} FROM json_each({rows}) r ORDER BY r.key" + (" DESC" if part == "nights" else "")


def trial_line(names):
    """By night of the trial, so that 14 nights fill the chart whatever period the page shows. `night` is noon of the day as a
    number: this kind of chart has no time axis, and a tick anywhere on a day then carries the name of that day."""
    return ("SELECT (CAST(strftime('%s', json_extract(r.value, '$.day')) AS INTEGER) + 43200) * 1000 AS night, json_extract(r.value, '$.day') AS day, " + ", ".join(f"json_extract(r.value, '$.{n}') AS {n}" for n in names)
            + f" FROM json_each({TRIAL}, '$.axis') r ORDER BY 1")


SHADOW_TITLE = f"SELECT COALESCE(json_extract({TRIAL}, '$.title'), {NO_TRIAL}) AS value"
# Said in words, because a time range that ends inside a trial changes nothing here, and names the trials that are not shown.
SHADOW_NOTE = f"""
SELECT CASE WHEN {TRIAL} IS NULL THEN '' ELSE 'Always one whole trial, also when the time range covers only a part of it.' END ||
  COALESCE((SELECT CASE WHEN {TRIAL} IS NULL THEN 'Trials' ELSE ' Other trials' END || ', shown when you choose their dates as the time range: ' || group_concat(said, '; ') || '.' FROM (
    SELECT 'v' || json_extract(t.value, '$.version') || ' beside v' || json_extract(t.value, '$.against') || ' (' || json_extract(t.value, '$.from') || ' to ' || json_extract(t.value, '$.to') || ')' AS said
    FROM json_each({state('shadow_trials')}) t WHERE json_extract(t.value, '$.from') != COALESCE(json_extract({TRIAL}, '$.from'), '') ORDER BY json_extract(t.value, '$.from')) others), '') AS value
"""
WHO = of_trial("who", ("what", "candidate", "in service", "differs"))
PROGRESS = of_trial("progress", ("what", "said"))
PERFORMANCE = of_trial("performance", ("measure", "candidate", "in service", "7-day average", "difference", "better"))
TRIAL_DEMAND = trial_line(("real", "candidate", "c_lower", "c_upper", "in_service", "a_lower", "a_upper"))
TRIAL_RUNNING = trial_line(("running",))
TRIAL_NIGHTS = of_trial("nights", ("day", "real", "candidate", "in_service", "error_candidate", "error_in_service", "pinball_candidate", "pinball_in_service", "closer"))


AVAILABILITY = f"""
SELECT CASE WHEN $__to - $__from < 86400000 THEN {ASOF} ELSE 'Forecast quality' END ||
  CASE WHEN NOT EXISTS (SELECT 1 FROM monitoring WHERE {within('date')}) THEN ' · Waiting for actual demand. Forecast scores are unavailable.'
       ELSE CASE WHEN NOT EXISTS (SELECT 1 FROM monitoring WHERE rolling_score IS NOT NULL AND {within('date')})
            THEN ' · Rolling measures need ' || {WINDOW_DAYS} || ' scored nights.' ELSE '' END ||
            CASE WHEN EXISTS (SELECT 1 FROM incident_history WHERE psi_demand IS NOT NULL AND {within('psi_checked_date')}) THEN ''
                 WHEN {ASOF} < COALESCE((SELECT MIN(psi_checked_date) FROM incident_history WHERE psi_demand IS NOT NULL), '9999-12-31')
                 THEN ' · PSI needs ' || COALESCE({policy('psi_window_days')} || ' days of demand.', 'a full window.')
                 ELSE ' · No PSI check on these dates.' END
  END AS value
"""
WINDOW = f"SELECT COALESCE({WINDOW_DAYS} || ' nights', 'nights of a full window') AS value"
PSI_WINDOW = f"SELECT COALESCE({policy('psi_window_days')} || ' days of demand', 'days of demand') AS value"
LIMIT_ABOVE = f"SELECT COALESCE('alert from ' || {policy('upper_misses')} || CASE WHEN {policy('upper_misses')} = {policy('lower_misses')} THEN ' nights, above or below' ELSE ' nights above' END, 'no alert limit above') AS value"
NOTES = {k: f"SELECT COALESCE(json_extract({state('notes')}, '$.{k}'), '') AS value" for k in ("unit", "pinball", "coverage", "psi", "misses", "rule", "check")}
LIMIT_BELOW = f"SELECT COALESCE('alert from ' || {policy('lower_misses')} || ' nights below', 'no alert limit below') AS value"


def spans(rules, level=""):
    """The days on which an alert of these rules was open. A night for day D reviews the day before it, so the last shaded day
    is the day before the last night that still had the alert."""
    names = ", ".join(f"'{r}'" for r in rules)
    return f"""
SELECT {epoch('first_day')} AS time, {epoch('last_day')} + {DAY - 1} AS timeEnd,
  CASE level WHEN 'CRITICAL' THEN 'Critical alert' ELSE 'Warning alert' END || ' open ' || first_day || ' to ' || last_day || ': ' || CASE rule
    WHEN 'upper_misses' THEN CAST(threshold AS INTEGER) || ' or more nights above the range within ' || {WINDOW_DAYS} || ' nights'
    WHEN 'lower_misses' THEN CAST(threshold AS INTEGER) || ' or more nights below the range within ' || {WINDOW_DAYS} || ' nights'
    WHEN 'error_too_high' THEN 'pinball loss over ' || {WINDOW_DAYS} || ' nights above ' || printf('%.2f', threshold)
    WHEN 'coverage_too_low' THEN 'share inside the range over ' || {WINDOW_DAYS} || ' nights below ' || printf('%.1f', threshold * 100) || '%'
    ELSE 'demand of the last ' || COALESCE({policy('psi_window_days')} || ' ', '') || 'days differs from the training data, PSI above ' || printf('%.2f', threshold) END AS text FROM (
  SELECT rule, level, MIN(threshold) AS threshold, date(MIN(forecast_date), '-1 day') AS first_day, date(MAX(forecast_date), '-1 day') AS last_day FROM (
    SELECT rule, first_seen, level, threshold, forecast_date, julianday(forecast_date) - ROW_NUMBER() OVER (PARTITION BY rule, first_seen, level ORDER BY forecast_date) AS island FROM (
      SELECT forecast_date, json_extract(j.value, '$.rule') AS rule, json_extract(j.value, '$.level') AS level, json_extract(j.value, '$.first_seen') AS first_seen, json_extract(j.value, '$.threshold') AS threshold FROM incident_history, json_each(incidents) j) a) b
  GROUP BY rule, first_seen, level, island) c WHERE rule IN ({names}) {"AND level = '" + level + "'" if level else ""} ORDER BY 1
"""


# A line where the version in service changes, and a lighter one for a candidate that was not used.
SWITCHES = f"""
SELECT {epoch("json_extract(r.value, '$.from')")} AS time, 'v' || json_extract(r.value, '$.version') || ' goes into service' || COALESCE(', replaces ' || NULLIF(json_extract(r.value, '$."compared with"'), 'no version'), '')
  || ' (' || json_extract(r.value, '$.why') || ')' AS text
FROM json_each({state('decision_records')}) r WHERE json_extract(r.value, '$.from') IS NOT NULL AND json_extract(r.value, '$.version') IS NOT NULL AND json_extract(r.value, '$."compared with"') NOT IN ('', 'none, first model')
"""
DISCARDS = f"""
SELECT {epoch("json_extract(r.value, '$.on')")} AS time, COALESCE('v' || json_extract(r.value, '$.version'), 'a candidate') || ': ' || json_extract(r.value, '$.outcome') AS text
FROM json_each({state('decision_records')}) r WHERE json_extract(r.value, '$.status') IN ('discarded', 'stopped') AND json_extract(r.value, '$.on') IS NOT NULL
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


def begins(**by):
    """Colours by how a text begins, for texts that go on with a number or a name."""
    return [{"type": "regex", "options": {"pattern": f"^({k}.*)$", "result": {"text": "$1", "color": c}}} for k, c in by.items()]


def timeseries(title, description, sql, x, y, w, h, unit=None, overrides=(), span=129600000, minimum=None, symlog=False, axis=None):
    """spanNulls is a time threshold: a gap longer than 36 hours (a day with no scored night) breaks the line."""
    custom = {"lineWidth": 2, "showPoints": "auto", "spanNulls": span, "fillOpacity": 0, "axisSoftMin": minimum, "axisPlacement": "left", **({"axisLabel": axis} if axis else {})}
    if symlog:  # one extreme day must not flatten the rolling line against its limits
        custom["scaleDistribution"] = {"type": "symlog", "log": 2, "linearThreshold": 1}
    defaults = {"custom": custom, **({"unit": unit} if unit else {})}
    day_axis = {"matcher": {"id": "allMatch", "options": [
        {"id": "byType", "options": "time"}, {"id": "byValue", "options": {"reducer": "range", "op": "lt", "value": DAY * 1000}}]},
        "properties": [{"id": "custom.axisPlacement", "value": "hidden"}]}
    return {"id": next(_id), "type": "timeseries", "title": title, "description": description, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": [target(sql, "time series")],
            "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True}, "tooltip": {"mode": "multi", "sort": "none", "maxWidth": 380, "maxHeight": 420}},
            "fieldConfig": {"defaults": defaults, "overrides": [*overrides, EMPTY_LINES, day_axis]}}


def line(name, color, dash=False, points=False, width=2, hidden_line=False, shown=None):
    """`shown`: the name of the line in words; it may hold a variable."""
    props = [*([{"id": "displayName", "value": shown}] if shown else []), {"id": "color", "value": {"mode": "fixed", "fixedColor": color}}, {"id": "custom.lineWidth", "value": 0 if hidden_line else width}]
    if dash and width == 1 and not points:
        props.append({"id": "custom.showPoints", "value": "never"})
    if dash:
        props.append({"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [8, 6]}})
    if points:
        props += [{"id": "custom.showPoints", "value": "always"}, {"id": "custom.pointSize", "value": 4 if hidden_line else 7}]
    return {"matcher": {"id": "byName", "options": name}, "properties": props}


def table(title, description, sql, y, w, h, overrides=(), x=0):
    return {"id": next(_id), "type": "table", "title": title, "description": description, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": [target(sql)],
            "options": {"showHeader": True, "cellHeight": "sm"},
            "fieldConfig": {"defaults": {"custom": {"align": "auto", "cellOptions": {"type": "auto"}}}, "overrides": list(overrides)}}


def widths(**by):
    return [{"matcher": {"id": "byName", "options": name.replace("_", " ")}, "properties": [{"id": "custom.width", "value": width}]} for name, width in by.items()]


def wraps(*names):
    """Long words go on in the next line, so that nothing is cut off."""
    return [{"matcher": {"id": "byName", "options": n}, "properties": [{"id": "custom.cellOptions", "value": {"type": "auto", "wrapText": True}}, {"id": "custom.wrapText", "value": True}]} for n in names]


def one_sentence():
    """A table with nothing to list says so in one cell: the columns without any value are hidden with it."""
    return {"matcher": {"id": "byValue", "options": {"reducer": "lastNotNull", "op": "eq", "value": None}}, "properties": [{"id": "custom.hidden", "value": True}]}


EMPTY_LINES = {"matcher": {"id": "byValue", "options": {"reducer": "allIsNull", "op": "gte", "value": 1}},
               "properties": [{"id": "custom.hideFrom", "value": {"legend": True, "tooltip": True, "viz": True}}]}  # a limit this store does not have


def by_night(title, description, sql, x, y, w, h, overrides=(), axis=None):
    """A line chart over the nights of a trial."""
    made = timeseries(title, description, sql, x, y, w, h, span=None, overrides=overrides, axis=axis)
    made.update(type="trend")
    made["targets"] = [target(sql, columns=())]
    made["options"]["xField"] = "night"
    if sql == TRIAL_RUNNING:
        # On the line only: as a default it would also stretch the axis of the days back to 1970.
        made["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": "running"}, "properties": [{"id": "custom.axisSoftMin", "value": 0}, {"id": "custom.axisSoftMax", "value": 0}]})
    made["fieldConfig"]["overrides"].append({"matcher": {"id": "byName", "options": "night"}, "properties": [{"id": "unit", "value": "time:D MMM"}, {"id": "custom.axisLabel", "value": ""}]})
    return made


def opens(name, title):
    """The cell opens the address in the hidden column `<name>_link`. The line of the link is on its own, so that the image's
    entrypoint can drop it where the deployment has no such address: the cell is then plain text."""
    return {"matcher": {"id": "byName", "options": name}, "properties": [f"@@LINK:{name}:{title}@@"]}


def hide(name):
    return {"matcher": {"id": "byName", "options": name}, "properties": [{"id": "custom.hidden", "value": True}]}


def annotation(name, sql, color, ids, columns=("time", "timeEnd"), switch=False):
    """`switch`: whether a reader can turn it off at the top of the page."""
    return {"name": name, "enable": True, "hide": not switch, "iconColor": color, "datasource": DS,
            "target": {"refId": "Anno", "queryType": "table", "rawQueryText": " ".join(sql.split()), "queryText": " ".join(sql.split()), "timeColumns": list(columns)},
            "filter": {"exclude": False, "ids": ids}}


RED, ORANGE, BLUE, GRAY, GREEN, PURPLE, TEAL = "red", "orange", "blue", "gray", "green", "purple", "dark-green"
W, PW = "${window}", "${psi_window}"
OPEN, BAD = "rgba(255,152,48,0.18)", "rgba(224,47,68,0.18)"  # faint: the time an alert was open
SHADE = "Shade: an alert about this measure was open, orange for a warning, red for critical; point at the coloured strip below the plot (above it on a single day) for the dates and the limit. A gap in the line is a night without a real number. Blue dashed line: another version went into service. Grey dashed line: a candidate was discarded."
ALERTS_TITLE, SHADOW = "Forecast quality alerts (not job failures)", "Shadow model"
_id = iter(range(1, 100))

panels = [
    row("Now", 0),
    stat("Pipeline", "Status of the most recent nightly attempt.", PIPELINE, 0, 3, y=1, mappings=colors(ok=GREEN, running=BLUE, failed=RED, interrupted=ORANGE)),
    stat("Last run", "Forecast day and duration of the most recent attempt. The last successful run ended at ${real_clock}.", LAST_RUN, 3, 6, y=1),
    stat("Shadow active", "Whether a candidate forecasts beside the version in service without being used: its version, the nights done and planned, and what it is compared with. If not, why not.", CHALLENGER, 9, 5, y=1,
         mappings=begins(yes=PURPLE), size=13),
    stat("Next step", "What happens to the models next. refit: the next day of the fixed calendar. comparison: the first day on which an open alert has enough real numbers for one. A single date: the next scheduled quality check; alert: the first day an alert may start one. trial: the day on which the running trial is decided.", NEXT_REVIEW, 14, 5, y=1, size=14),
    stat("Model changes", "Automatic: checks, trials and changes of the model in service run by themselves. Paused: a person stopped them; forecasts go on.", AUTOMATION, 19, 5, y=1,
         mappings=[*colors(automatic=GREEN), *begins(paused=ORANGE)], size=14),
    row("Days in the time range", 4),
    stat("Environment", "Store shown and the last forecast day in the time range. The champion and open alerts follow that day.", ENVIRONMENT, 0, 12, y=5, size=22),
    stat("Champion (version in service)", "Version serving the forecast on the day shown, and the date it started serving.", CHAMPION, 12, 12, y=5, size=22),
]
panels[-1]["fieldConfig"]["overrides"] = [opens("value", "MLflow")]
panels += [
    table(ALERTS_TITLE, "Open alerts through the selected demand day. The next night checks each day. Measured gives the last check, since the first breach, possibly before it became critical. Action shows the check made that night or the next step for the latest night. Monitor only means the rule cannot start a check. Rule IDs in the configuration are error_too_high (pinball), coverage_too_low (coverage), upper_misses and lower_misses (outside), demand_drift (PSI).", ALERTS, 8, 24, 6, overrides=[
        *wraps("what it measures"), *widths(alert=250, action=150, severity=80, open_since=110, measured=100), {"matcher": {"id": "byName", "options": "value / limit"}, "properties": [{"id": "custom.width", "value": 130}]},
        {"matcher": {"id": "byName", "options": "severity"}, "properties": [
            {"id": "custom.cellOptions", "value": {"type": "color-text"}},
            {"id": "mappings", "value": colors(critical=RED, warning=ORANGE)}]}, one_sentence()]),
    table("Flow runs", "One row per attempt, newest first. Unresolved failures and interruptions come first. Repaired later means a retry succeeded. Day is the forecast date. Dataset gives the data version and its last day. Started, ended and seconds cover the whole night, by the clock of the computer. MLflow Duration covers only writing the record. Open the model version, that night’s config.yaml or the nightly run in MLflow. Status is a link where logs are kept.",
          FLOW_RUNS, 14, 24, 14, overrides=[
              *(hide(f"{n}_link") for n in ("status", "model", "configuration", "run")),
              *widths(day=100, status=250, model=80, dataset=210, commit=90, seconds=90),
              opens("model", "MLflow"), opens("configuration", "MLflow"), opens("run", "MLflow"), opens("status", "Log"),
              {"matcher": {"id": "byName", "options": "seconds"}, "properties": [{"id": "decimals", "value": 1}]},
              {"matcher": {"id": "byName", "options": "status"}, "properties": [
                  {"id": "custom.cellOptions", "value": {"type": "color-text", "wrapText": True}}, {"id": "custom.wrapText", "value": True},
                  {"id": "mappings", "value": begins(failed=RED, interrupted=ORANGE)}]}]),
]
# The trial of a candidate, closed unless a reader opens it: its title already says who, when and how it stands, and a store
# that never had a trial shows this one line and no empty panels.
Y = 28
trial = row(f"{SHADOW}: ${{shadow}}", Y)
trial["collapsed"] = True
trial["panels"] = [
    {"type": "text", "title": "", "transparent": True, "gridPos": {"x": 0, "y": Y + 1, "w": 24, "h": 2}, "options": {"mode": "markdown", "content": "${shadow_note}"}},
    table("Shadow · who", "The candidate and the version in service beside each other. inputs and settings are those each was trained with. learned: one number a row, as forecast = recent average (level_90, only in a model that starts from it) + intercept + sum of number times input, then 'added at' gives the ends of the range; a tree model has none. Scroll for more.", WHO, Y + 3, 24, 13, x=0, overrides=[*widths(what=230, differs=110), *wraps("what", "candidate", "in service"), one_sentence()]),
    table("Shadow · progress and rule", "The full trial that started most recently among those in this range. Nights without a real number are left out of both sides.", PROGRESS, Y + 16, 12, 14, x=0, overrides=[*widths(what=150), *wraps("what", "said"), one_sentence()]),
    table("Shadow · performance on the same nights (${note_unit})", "Both forecast the same nights, only the version in service was used. Range: as shown to readers; narrower is better when as many nights are inside. The decision compares mean pinball loss in ${note_unit}.", PERFORMANCE, Y + 16, 12, 14, x=12, overrides=[*widths(measure=160, candidate=90, in_service=92, difference=95), {"matcher": {"id": "byName", "options": "7-day average"}, "properties": [{"id": "custom.width", "value": 125}]}, *wraps("measure", "better"), one_sentence()]),
    by_night("Shadow · running difference in pinball loss${shadow_none}", "Sum over the nights so far of the loss of the candidate minus the loss of the version in service. Below zero the candidate is ahead.", TRIAL_RUNNING, 12, Y + 30, 12, 12,
             axis="candidate minus in service · above 0 = candidate worse", overrides=[line("running", PURPLE, points=True, shown="cumulative difference (${note_unit})")]),
    by_night("Shadow · demand and both forecasts${shadow_none}", "Real demand of each night of the trial, the middle forecast of both, and their ranges as thin lines. The axis shows every planned night of the trial, whatever the time range.", TRIAL_DEMAND, 0, Y + 30, 12, 12, axis="${note_unit}", overrides=[
        line("real", "text", points=True, shown="real demand"), line("candidate", PURPLE, shown="candidate"), line("c_lower", PURPLE, dash=True, width=1, shown="candidate, low end"), line("c_upper", PURPLE, dash=True, width=1, shown="candidate, high end"),
        line("in_service", BLUE, shown="in service"), line("a_lower", BLUE, dash=True, width=1, shown="in service, low end"), line("a_upper", BLUE, dash=True, width=1, shown="in service, high end")]),
    table("Shadow · nights (${note_unit})", "Every night both are compared on. error: distance of the middle forecast from the real demand.", TRIAL_NIGHTS, Y + 42, 24, 16, overrides=[
        *widths(day=108), *wraps("day"), one_sentence(),
        *({"matcher": {"id": "byName", "options": n}, "properties": [{"id": "displayName", "value": n.replace("_", " ")}, {"id": "decimals", "value": 1}]}
          for n in ("real", "candidate", "in_service", "error_candidate", "error_in_service", "pinball_candidate", "pinball_in_service"))]),
]
KEY = "Blue lines mark a version change, grey lines a discarded candidate. Orange shading means warning, red means critical."
C = Y + 4
panels += [
    trial,
    {"type": "text", "title": "", "transparent": True, "gridPos": {"x": 0, "y": Y + 1, "w": 24, "h": 3},
     "options": {"mode": "markdown", "content": "**${availability}**\n\n" + KEY + " Hover over the bottom strip for details (top on a single day)."}},
    timeseries(f"Average error, last {W} at each date", f"Mean absolute error (MAE) of the middle forecast (the median), in ${{note_unit}}. Each point of the line is the mean over the {W} that end on that date; the dots are single nights. No alert uses it, so it has no limit. The line starts when the first window is full.",
               MAE, 0, C, 8, 8, minimum=0, axis="${note_unit}", overrides=[line("daily", GRAY, points=True, hidden_line=True, shown="one night"), line("rolling", BLUE, shown=f"mean of the last {W}")]),
    timeseries(f"Pinball loss, last {W} at each date", f"Pinball loss scores the middle forecast and both ends of the range. Lower is better. ${{note_pinball}} Each point of the line is the mean over the {W} that end on that date; the dots are single nights. The axis is compressed upwards (equal steps mean doubling), so that one extreme night does not flatten the line. {SHADE}",
               PINBALL, 8, C, 8, 8, symlog=True, axis="${note_unit} · logarithmic scale", overrides=[
                   line("daily", GRAY, points=True, hidden_line=True, shown="one night"), line("rolling", BLUE, shown=f"mean of the last {W}"), line("reference", GRAY, dash=True, width=1),
                   line("warning", ORANGE, dash=True, width=1, shown="warning above"), line("critical", RED, dash=True, width=1, shown="critical above")]),
    timeseries(f"Inside the range, last {W} at each date", f"Share of the {W} that end on each date whose real demand was inside the range. Served is what readers saw, raw is the model before the adjustment; limits apply to raw. ${{note_coverage}} {SHADE}",
               COVERAGE, 16, C, 8, 8, unit="percentunit", overrides=[
                   line("served", BLUE, shown="served range"), line("raw", GRAY, shown="raw range"), line("target", GRAY, dash=True, width=1),
                   line("warning (raw)", ORANGE, dash=True, width=1, shown="warning below (raw)"), line("critical (raw)", RED, dash=True, width=1, shown="critical below (raw)")]),
    timeseries(f"Nights outside the range, in the last {W} at each date", f"How many of the {W} that end on each date had a real demand above or below the served range. Example with 28 nights: the point at 2019-11-06 counts the nights 2019-10-10 to 2019-11-06, so 6 above means six of them. ${{note_misses}} {SHADE} A gap in the line is a night without a real number.",
               MISSES, 0, C + 8, 12, 7, unit="none", minimum=0, overrides=[
                   line("above", PURPLE, points=True, shown=f"nights above the range (last {W})"), line("below", TEAL, dash=True, points=True, shown=f"nights below the range (last {W})"),
                   line("limit above", ORANGE, dash=True, width=1, shown="${limit_above}"), line("limit below", "yellow", dash=True, width=1, shown="${limit_below}")]),
    timeseries(f"Shift of demand (PSI), last {PW} at each date", f"Population stability index: how differently the {PW} that end on each date are spread over the demand bands of the training data. Larger means a bigger shift. ${{note_psi}} {SHADE}",
               PSI, 12, C + 8, 12, 7, span=None, overrides=[
                   line("psi", BLUE, points=True, shown="PSI"), line("warning", ORANGE, dash=True, width=1, shown="warning above"), line("critical", RED, dash=True, width=1, shown="critical above")]),
    timeseries("Night duration (s)", "Real seconds each nightly run took, by the day it forecasts. Red points show failed attempts on the forecast day. Orange: interrupted attempts, drawn at 0 because their end is unknown.",
               NIGHTS, 0, C + 15, 24, 6, unit="suffix: s", minimum=0, span=None, overrides=[
                   line("ok", BLUE, points=True, hidden_line=True), line("failed", RED, points=True, hidden_line=True), line("interrupted", ORANGE, points=True, hidden_line=True)]),
    row("Full history · all dates", C + 21),
    table("Decisions", "All decisions through the latest night, newest first. Dataset is the data known when the decision began. A candidate can have learned only up to an earlier refit day. Started opens the decision run in MLflow. Candidate opens its version. Differences compare candidate pinball loss with the version in service. Negative is better. ${note_rule} The quality check uses earlier nights. ${note_check} A discarded candidate is a normal outcome. The 95% interval uses the same percentage scale. With fewer than 28 nights or no 14 consecutive nights, there are too few observations for an interval and the result is not certain.",
          DECISIONS, C + 22, 24, 26, overrides=[
              hide("started_link"), opens("started", "MLflow"), hide("candidate_link"), opens("candidate", "MLflow"),
              *widths(started=102, candidate=125, why=150, compared_with=135, quality_check=235, shadow_trial=205, outcome=110, in_service=130),
              *wraps("candidate", "compared with", "why", "quality check", "shadow trial", "outcome", "in service", "dataset")]),
]
nested = [p for q in panels for p in q.get("panels", [])]
for i, p in enumerate([*panels, *nested]):
    p["id"] = i + 1
ids = {p["title"]: p["id"] for p in panels}
charts = [ids[t] for t in ids if t.startswith(("Average", "Pinball", "Inside", "Nights outside", "Shift", "Night duration"))]
on = lambda *names: [ids[t] for t in ids if t.startswith(names)]  # noqa: E731

ENV_VAR = {"name": "env", "label": "Store", "type": "datasource", "skipUrlSync": True, "query": "frser-sqlite-datasource", "hide": 2, "includeAll": False, "multi": False,
           "refresh": 1, "regex": "/^Production store$/", "current": {"text": "Production store", "value": "bloodcast-prod"}, "options": []}
QUERY_VAR = lambda name, sql: {"name": name, "type": "query", "hide": 2, "skipUrlSync": True, "datasource": DS, "refresh": 2, "query": " ".join(sql.split()),
                               "current": {}, "options": [], "definition": " ".join(sql.split())}
VARIABLES = {"availability": AVAILABILITY, "real_clock": REAL_CLOCK, "window": WINDOW, "psi_window": PSI_WINDOW, "limit_above": LIMIT_ABOVE, "limit_below": LIMIT_BELOW, "shadow": SHADOW_TITLE, "shadow_none": SHADOW_NONE, "shadow_note": SHADOW_NOTE, **{f"note_{k}": sql for k, sql in NOTES.items()}}
dashboard = {
    "uid": "bloodcast-operations", "title": "Operations · Prod", "tags": ["bloodcast"], "timezone": "utc", "schemaVersion": 39, "version": 1,
    "refresh": "__REFRESH__", "time": {"from": "__TIME_FROM__", "to": "__TIME_TO__"},
    "timepicker": {"quick_ranges": [{"display": "Whole period", "from": "__TIME_FROM__", "to": "__TIME_TO__"},
                                  *({"display": f"Last {n} days" if n > 1 else "Last day", "from": f"__LAST_{n}__", "to": "__TIME_TO__"} for n in (90, 28, 7, 1))]},
    "graphTooltip": 1, "editable": False, "links": ["@@MAINTENANCE@@", "@@WORKBENCH@@"],
    "templating": {"list": [ENV_VAR, *(QUERY_VAR(name, sql) for name, sql in VARIABLES.items())]},
    "annotations": {"list": [
        *(annotation(f"Alert: {name}, {level.lower()}", spans([rule], level), color, on(chart)) for name, rule, chart in (
            ("pinball", "error_too_high", "Pinball"), ("coverage", "coverage_too_low", "Inside"), ("PSI", "demand_drift", "Shift"),
            ("misses above", "upper_misses", "Nights outside"), ("misses below", "lower_misses", "Nights outside"))
          for level, color in (("WARNING", OPEN), ("CRITICAL", BAD))),
        annotation("Blue · version changes", SWITCHES, "rgba(120,120,255,0.8)", charts, columns=("time",), switch=True),
        annotation("Grey · discarded candidates", DISCARDS, "rgba(150,150,150,0.5)", charts, columns=("time",), switch=True),
    ]},
    "panels": panels,
}
# Recorded only by the nightly schedule, which Dev does not have.
SCHEDULE_ONLY = ("Pipeline", "Last run", "Night duration (s)", "Flow runs")


def dev_board():
    board = copy.deepcopy(dashboard)
    board.update(uid="bloodcast-operations-dev", title="Operations · Dev", links=[])  # Prefect runs Production only
    board["time"] = {"from": "2018-01-01T00:00:00.000Z", "to": "2018-12-31T23:59:59.000Z"}  # ops_zenodo_dev2018.yaml, not the Production period
    end = date.fromisoformat(board["time"]["to"][:10])
    for item, days in zip(board["timepicker"]["quick_ranges"], (365, 90, 28, 7, 1), strict=True):
        item.update({"from": f"{end - timedelta(days=days - 1)}T00:00:00.000Z", "to": board["time"]["to"]})
    env = board["templating"]["list"][0]
    env.update(regex="/^Development store$/", current={"text": "Development store", "value": "bloodcast-dev"})
    gaps = [p["gridPos"] for p in board["panels"] if p["title"] in ("Night duration (s)", "Flow runs")]
    board["panels"] = [p for p in board["panels"] if p["title"] not in SCHEDULE_ONLY]
    for tile, (x, w) in zip([p for p in board["panels"] if p["type"] == "stat" and p["gridPos"]["y"] == 1], ((0, 12), (12, 8), (20, 4))):
        tile["gridPos"].update(x=x, w=w)
    for panel in [p for q in board["panels"] for p in (q, *q.get("panels", []))]:
        grid = panel["gridPos"]
        grid["y"] -= sum(g["h"] for g in gaps if g["y"] < grid["y"])
        if panel["title"] == "Decisions" or panel["title"].startswith("Champion"):  # Dev models are not in the Production MLflow
            panel["fieldConfig"]["overrides"] = [o for o in panel["fieldConfig"]["overrides"] if not str(o["properties"][0]).startswith("@@LINK")]
    kept = {p["id"] for p in board["panels"]}
    for note in board["annotations"]["list"]:
        note["filter"]["ids"] = [i for i in note["filter"]["ids"] if i in kept]
    return board


def one_line(sql):
    return " ".join(sql.split())


NAMES = ("AVAILABILITY", "PIPELINE", "LAST_RUN", "REAL_CLOCK", "ENVIRONMENT", "CHAMPION", "CHALLENGER", "NEXT_REVIEW", "AUTOMATION", "ALERTS", "MAE", "PINBALL", "COVERAGE",
         "MISSES", "PSI", "NIGHTS", "FLOW_RUNS", "DECISIONS", "SWITCHES", "DISCARDS", "WINDOW", "PSI_WINDOW", "LIMIT_ABOVE", "LIMIT_BELOW",
         "SHADOW_TITLE", "SHADOW_NONE", "SHADOW_NOTE", "WHO", "PROGRESS", "PERFORMANCE", "TRIAL_DEMAND", "TRIAL_RUNNING", "TRIAL_NIGHTS")
RULES = [([r], level) for r in ("error_too_high", "coverage_too_low", "demand_drift", "upper_misses", "lower_misses") for level in ("WARNING", "CRITICAL")]
TO_POSTGRES = {one_line(globals()[n]): one_line(getattr(postgres, n)) for n in NAMES}
TO_POSTGRES.update({one_line(NOTES[k]): one_line(postgres.NOTES[k]) for k in NOTES})
TO_POSTGRES.update({one_line(spans(r, level)): one_line(postgres.spans(r, level)) for r, level in RULES})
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
                "dash": "custom.lineStyle" in p, "points": p.get("custom.showPoints") == "always", "shown": p.get("displayName")}

    def shades(mappings):
        found = {}
        for m in mappings:
            found.update({k: v["color"] for k, v in m["options"].items()} if m["type"] == "value" else {m["options"]["pattern"]: m["options"]["result"]["color"]} if "color" in m["options"]["result"] else {})
        return found

    panels, everything = [], []
    for q in board["panels"]:
        everything += [(q, None), *((p, q["title"]) for p in q.get("panels", []))]
    for p, section in everything:
        if p["type"] in ("row", "text"):
            continue
        base, over = p["fieldConfig"]["defaults"], p["fieldConfig"]["overrides"]
        values = {o["matcher"]["options"]: q["value"] for o in over for q in o["properties"] if isinstance(q, dict) and q["id"] == "mappings"}
        values.update({"value": base["mappings"]} if base.get("mappings") else {})
        custom = base.get("custom", {})
        panels.append({
            "type": "timeseries" if p["type"] == "trend" else p["type"], "wide": p["type"] == "table" and p["gridPos"]["w"] >= 16,
            "names": {o["matcher"]["options"]: q["value"] for o in over for q in o["properties"] if isinstance(q, dict) and q["id"] == "displayName" and o["matcher"]["id"] == "byName"},
            "decimals": {o["matcher"]["options"]: q["value"] for o in over for q in o["properties"] if isinstance(q, dict) and q["id"] == "decimals" and o["matcher"]["id"] == "byName"}, "title": p["title"], "section": section, "description": p["description"], "sql": p["targets"][0]["queryText"], "postgres": TO_POSTGRES[p["targets"][0]["queryText"]], "unit": base.get("unit"),
            "colors": {n: found for n, ms in values.items() if (found := shades(ms))},
            "hidden": [o["matcher"]["options"] for o in over if {"id": "custom.hidden", "value": True} in o["properties"]],
            "series": {o["matcher"]["options"]: look(o) for o in over if any(q["id"] == "color" for q in o["properties"] if isinstance(q, dict))} if p["type"] in ("timeseries", "trend") else {},
            "gap": (custom.get("spanNulls") or 0) // 1000, "minimum": custom.get("axisSoftMin"), "symlog": "scaleDistribution" in custom})
    names = {p["id"]: p["title"] for p in board["panels"]}
    return {"key": KEY, "panels": panels, "variables": {v["name"]: {"sql": v["query"], "postgres": TO_POSTGRES[v["query"]]} for v in board["templating"]["list"] if v["type"] == "query"},
            "annotations": [{"sql": a["target"]["queryText"], "postgres": TO_POSTGRES[a["target"]["queryText"]], "span": "timeEnd" in a["target"]["timeColumns"], "color": a["iconColor"],
                             "panels": [names[i] for i in a["filter"]["ids"]]} for a in board["annotations"]["list"]]}


if __name__ == "__main__":
    page = Path(__file__).parents[2] / "src/bloodcast/operations_panels.json"
    page.write_text(json.dumps({"prod": page_board(dashboard), "dev": page_board(dev_board())}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    # Each of these sits alone on one line, so the image's entrypoint can drop it when its address is not configured
    # (`"title": "MLflow"`, `"title": "Log"`).
    def link(found):
        return json.dumps({"id": "links", "value": [{"title": found[2], "url": f"${{__data.fields.{found[1]}_link}}", "targetBlank": True}]})

    maintenance = json.dumps({"title": "Maintenance", "type": "link", "icon": "external link", "url": "__PREFECT_URL__/deployments",
                              "tooltip": "Open Prefect Deployments", "targetBlank": True})
    workbench = json.dumps({"title": "Workbench", "type": "link", "icon": "external link", "url": "__MLFLOW_DEV_URL__/#/experiments?workflowType=machine_learning",
                            "tooltip": "Open the MLflow workbench", "targetBlank": True})
    for name, board in (("operations.json", dashboard), ("operations-dev.json", dev_board()), ("operations-postgres.json", postgres_board(dashboard))):
        out = Path(__file__).parent / "dashboards" / name
        text = json.dumps(board, indent=1, ensure_ascii=False)
        text = re.sub(r'"@@LINK:([a-z]+):([A-Za-z]+)@@"', link, text).replace('"@@MAINTENANCE@@"', maintenance).replace('"@@WORKBENCH@@"', workbench)
        out.write_text(text + "\n", encoding="utf-8")
        print(out, len(board["panels"]), "panels")
