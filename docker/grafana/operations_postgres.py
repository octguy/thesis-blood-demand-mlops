"""The queries of generate_operations.py for a store in PostgreSQL. The same names, columns and rows.

SQLite reads a JSON number as a number and `MAX(a, NULL)` as NULL; PostgreSQL gives text and the other value, so every
number is cast and every GREATEST guards its NULL. tests/test_postgres_store.py runs both sets on the same store and
compares the rows. No SQL comments in a query: the dashboard stores it on one line.
"""

DAY = 86400


def state(key):
    return f"(SELECT value FROM state WHERE key = '{key}')"


def text(expression, *path):
    return f"(({expression})::jsonb #>> '{{{','.join(path)}}}')"


def num(expression, *path):
    return f"{text(expression, *path)}::float8"


def true(expression, *path):
    return f"COALESCE({text(expression, *path)} IN ('true', '1'), false)"


def each(expression):
    """The items of a JSON array; none when it is missing."""
    return (f"jsonb_array_elements(CASE WHEN jsonb_typeof(({expression})::jsonb) = 'array' "
            f"THEN ({expression})::jsonb ELSE '[]'::jsonb END)")


def policy(key):
    return num(state("policy"), key)


def th(key):
    return num(state("rule_thresholds"), key)


def fixed(expression, digits):
    return f"to_char({expression}, 'FM99999990.{'0' * digits}')"


def epoch(column):
    return f"EXTRACT(EPOCH FROM ({column})::date)::bigint"


def later(day, days):
    return f"(({day})::date + ({days})::int)::text"


WINDOW_DAYS = (f"COALESCE({policy('window_days')}, (SELECT COUNT(*) FROM monitoring WHERE date <= "
               "(SELECT MIN(date) FROM monitoring WHERE rolling_score IS NOT NULL)))")
ASOF = "to_char(to_timestamp($__to / 1000) AT TIME ZONE 'UTC', 'YYYY-MM-DD')"
ENV = "'${env}'::text"
PROD = f"{ENV} = 'bloodcast-prod'"
PAUSED = f"({state('automation_paused')} IS NOT NULL AND {state('automation_paused')} != 'null')"
CHALLENGER_VERSION = text(state("challenger"))
LAST_DAY = text(state("last_run_day"))
LAST_TRAIN = text(state("last_train"))


def within(column):
    return f"{epoch(column)} BETWEEN $__from / 1000 AND $__to / 1000"


PIPELINE = f"""
SELECT CASE
  WHEN (SELECT status FROM night_runs ORDER BY rowid DESC LIMIT 1) = 'failed' THEN 'failed'
  WHEN {true(state('replay_completed'))} THEN 'finished'
  WHEN {state('schedule')} IS NULL OR {state('last_run_at')} IS NULL THEN 'unknown'
  WHEN EXTRACT(EPOCH FROM now()) - EXTRACT(EPOCH FROM {text(state('last_run_at'))}::timestamptz)
       > CASE WHEN {num(state('schedule'), 'every_seconds')} IS NULL THEN 93600
              ELSE GREATEST(900, 3 * {num(state('schedule'), 'every_seconds')}) END THEN 'late'
  ELSE 'on time' END AS value
"""
LAST_RUN = f"SELECT EXTRACT(EPOCH FROM {text(state('last_run_at'))}::timestamptz)::bigint * 1000 AS value"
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
SELECT CASE WHEN {CHALLENGER_VERSION} IS NULL THEN '—' ELSE
  'v' || {CHALLENGER_VERSION} || ' · day ' || COUNT(s.value) || '/' || {text(state('shadow_days'))}
  || COALESCE(' · ' || {fixed("COALESCE(AVG((s.value ->> 1)::float8), 0)", 3)} || ' / ' || {fixed("COALESCE(AVG((s.value ->> 0)::float8), 0)", 3)}, '')
  END AS value
FROM (SELECT 1) one LEFT JOIN LATERAL {each(state('shadow_scores'))} AS s(value) ON true
"""
NEXT_REVIEW = f"""
WITH p AS (
  SELECT {LAST_TRAIN} AS trained, {LAST_DAY} AS day,
         {policy('schedule_days')} AS schedule_days, {policy('min_days_between')} AS gap,
         (SELECT COUNT(*) FROM {each(text(state('policy'), 'trigger_rules'))}) AS triggers, {true(state('policy'), 'retry_while_open')} AS retry,
         (SELECT COUNT(*) FROM {each(state('incidents'))} AS i(value), {each(text(state('policy'), 'trigger_rules'))} AS t(value)
           WHERE i.value ->> 'rule' = t.value #>> '{{}}') AS open_triggers
), d AS (
  SELECT p.*, CASE WHEN schedule_days IS NOT NULL AND day IS NOT NULL AND trained IS NOT NULL
                   THEN GREATEST({later('day', 1)}, {later('trained', 'schedule_days')}) END AS scheduled,
              CASE WHEN triggers > 0 AND day IS NOT NULL AND trained IS NOT NULL
                   THEN GREATEST({later('day', 1)}, {later('trained', 'COALESCE(gap, 0)')}) END AS eligible FROM p
)
SELECT CASE
  WHEN {PAUSED} THEN 'paused'
  WHEN {CHALLENGER_VERSION} IS NOT NULL THEN 'shadow'
  WHEN retry AND open_triggers > 0 AND eligible IS NOT NULL THEN LEAST(eligible, scheduled) || ' · retry'
  WHEN scheduled IS NOT NULL THEN scheduled || COALESCE(' · alert: ' || eligible, '')
  WHEN eligible IS NOT NULL THEN 'alert: ' || eligible
  ELSE '—' END AS value FROM d
"""
AUTOMATION = f"""
SELECT CASE WHEN NOT {PAUSED} THEN 'on'
  ELSE 'paused · ' || {text(state('automation_paused'), 'operator')} || ' · since ' || {text(state('automation_paused'), 'since')} END AS value
"""
VALUE, LIMIT = "(i.value ->> 'value')::float8", "(i.value ->> 'threshold')::float8"
ALERTS = f"""
WITH h AS (
  SELECT incidents, forecast_date = (SELECT MAX(forecast_date) FROM incident_history) AS newest FROM incident_history
  WHERE forecast_date = (SELECT MAX(forecast_date) FROM incident_history WHERE forecast_date <= {ASOF})), active AS (
SELECT i.value ->> 'rule' AS rule,
  CASE
    WHEN i.value ->> 'rule' = 'coverage_too_low' THEN {fixed(f"{VALUE} * 100", 1)} || '% < ' || {fixed(f"{LIMIT} * 100", 1)} || '%'
    WHEN i.value ->> 'rule' IN ('upper_misses', 'lower_misses') THEN trunc({VALUE}) || ' >= ' || trunc({LIMIT})
    ELSE {fixed(VALUE, 3)} || ' > ' || {fixed(LIMIT, 3)} END AS "value / limit",
  CASE
    WHEN NOT h.newest THEN '—'
    WHEN NOT EXISTS (SELECT 1 FROM {each(text(state('policy'), 'trigger_rules'))} AS t(value) WHERE t.value #>> '{{}}' = i.value ->> 'rule') THEN 'Monitor only'
    WHEN {PAUSED} THEN 'Blocked: paused'
    WHEN {CHALLENGER_VERSION} IS NOT NULL THEN 'Blocked: shadow'
    WHEN {true(state('policy'), 'retry_while_open')} AND {LAST_TRAIN} IS NOT NULL
      THEN 'Retrain ' || GREATEST({later(LAST_DAY, 1)}, {later(LAST_TRAIN, f"COALESCE({policy('min_days_between')}, 0)")})
    WHEN {policy('schedule_days')} IS NOT NULL
      THEN 'Retrain ' || GREATEST({later(LAST_DAY, 1)}, {later(LAST_TRAIN, policy('schedule_days'))})
    ELSE 'Monitor only' END AS action,
  CASE i.value ->> 'level' WHEN 'CRITICAL' THEN 'critical' ELSE 'warning' END AS severity,
  i.value ->> 'first_seen' AS since,
  i.value ->> 'last_checked' AS measured
FROM h, LATERAL {each('h.incidents')} AS i(value)
)
SELECT * FROM active
UNION ALL
SELECT CASE WHEN EXISTS (SELECT 1 FROM h) THEN 'None open' ELSE 'Nothing recorded' END,
       NULL, NULL, NULL, NULL, NULL
WHERE NOT EXISTS (SELECT 1 FROM active)
ORDER BY severity, since
"""
MAE = f"""
WITH r AS (SELECT date, abs_error, ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time, CASE WHEN COUNT(*) = n.n THEN AVG(b.abs_error) END AS rolling, a.abs_error AS daily
FROM n, r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn
WHERE {within('a.date')} GROUP BY a.rn, a.date, a.abs_error, n.n ORDER BY a.date
"""
PINBALL = f"""
SELECT {epoch('date')} AS time, rolling_score AS rolling, score AS daily,
  {num(state('reference_score'))} AS reference,
  {num(state('reference_score'))} * CASE WHEN {th('score_ratio_warning')} < {th('score_ratio_critical')}
    THEN {th('score_ratio_warning')} END AS warning,
  {num(state('reference_score'))} * COALESCE({th('score_ratio_critical')}, {th('score_ratio_warning')}) AS critical
FROM monitoring WHERE {within('date')} ORDER BY date
"""
COVERAGE = f"""
SELECT {epoch('date')} AS time, served_rolling_coverage AS served, rolling_coverage AS raw,
  {num(state('nominal_coverage'))} AS target,
  {num(state('reference_coverage'))} - {th('coverage_drop')} AS "warning (raw)",
  {num(state('reference_coverage'))} - {th('coverage_drop_critical')} AS "critical (raw)"
FROM monitoring WHERE {within('date')} ORDER BY date
"""
MISSES = f"""
WITH r AS (
  SELECT date, (actual > COALESCE(served_upper, upper))::int AS above, (actual < COALESCE(served_lower, lower))::int AS below,
         ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring
), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.above) END AS above,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.below) END AS below,
  {policy('upper_misses')} AS "limit above", {policy('lower_misses')} AS "limit below"
FROM n, r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn
WHERE {within('a.date')} GROUP BY a.rn, a.date, n.n ORDER BY a.date
"""
PSI = f"""
SELECT DISTINCT ON (psi_checked_date) {epoch('psi_checked_date')} AS time, psi_demand AS psi,
  {policy('psi_warning')} AS warning, {policy('psi_critical')} AS critical
FROM incident_history WHERE psi_demand IS NOT NULL AND psi_checked_date IS NOT NULL AND {within('psi_checked_date')}
ORDER BY psi_checked_date, forecast_date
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
FLOW_RUNS = f"""
SELECT n.date, n.status, n.seconds, n.error, CASE WHEN n.link != '' THEN 'logs' END AS prefect, substr(n.flow_run_id, 1, 8) AS run,
  substr(f.git_head, 1, 7) AS "commit", substr(f.config_sha256, 1, 8) AS config,
  (SELECT substr(r.value ->> 'data_sha256', 1, 8) FROM {each(state('releases'))} AS r(value)
    WHERE r.value ->> 'at' <= f.issued_at ORDER BY r.value ->> 'at' DESC LIMIT 1) AS data, n.link FROM (
  SELECT forecast_date AS date, status_now AS status, seconds, COALESCE(error_class || ': ' || error_message, error_class, '') AS error,
    CASE WHEN '__PREFECT_URL__' = '' OR NOT {PROD} OR flow_run_id IS NULL OR flow_run_id = '' THEN ''
         ELSE '__PREFECT_URL__/runs/flow-run/' || flow_run_id || '?tab=Logs' END AS link, rowid AS id, forecast_date, flow_run_id
  FROM (SELECT night_runs.*,
          CASE WHEN status = 'started' AND EXISTS (SELECT 1 FROM night_runs m WHERE m.rowid > night_runs.rowid) THEN 'interrupted'
               WHEN status = 'started' THEN 'running' ELSE status END AS status_now FROM night_runs) attempts
  WHERE {within('forecast_date')}) n
LEFT JOIN (SELECT DISTINCT target_date, git_head, config_sha256, issued_at, flow_run_id FROM forecasts WHERE role = 'champion') f
  ON f.target_date = n.forecast_date AND n.status = 'ok' AND f.flow_run_id IS NOT DISTINCT FROM n.flow_run_id
ORDER BY CASE n.status WHEN 'failed' THEN 0 WHEN 'interrupted' THEN 1 ELSE 2 END, n.forecast_date DESC, n.id DESC
"""


def detail(key, row="e"):
    return f"({row}.details::jsonb ->> '{key}')"


LINK = (f"CASE WHEN v.version IS NULL OR '__MLFLOW_URL__' = '' OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || {text(state('registered_model'))} "
        "|| '/versions/' || v.version || '?workflowType=machine_learning' END")
CANDIDATE = f"COALESCE({detail('candidate_pinball')}, {detail('challenger_pinball')})::float8"
DECISIONS = f"""
SELECT date, event, version, CASE WHEN link != '' THEN 'open' END AS mlflow, delta, candidate, champion, days, operator, trigger, link FROM (
SELECT e.date AS date, e.rowid AS id,
  CASE e.event WHEN 'gate_pass' THEN 'Gate pass' WHEN 'gate_fail' THEN 'Gate fail' WHEN 'promote' THEN 'Promote' WHEN 'reject' THEN 'Reject'
    WHEN 'rollback' THEN 'Rollback' WHEN 'pause' THEN 'Pause' WHEN 'resume' THEN 'Resume' WHEN 'shadow_abort' THEN 'Shadow abort' ELSE e.event END AS event,
  CASE WHEN v.version IS NULL THEN '—' ELSE 'v' || v.version || COALESCE(' ← v' || {detail('replaced')}, '') END AS version,
  CASE WHEN {detail('champion_pinball')}::float8 > 0 THEN {CANDIDATE} / {detail('champion_pinball')}::float8 - 1 END AS delta,
  {CANDIDATE} AS candidate,
  {detail('champion_pinball')}::float8 AS champion,
  COALESCE({detail('gate_days')}, {detail('shadow_days')})::float8 AS days,
  COALESCE({detail('operator')}, '') AS operator,
  CASE WHEN e.event IN ('rollback', 'pause', 'resume') THEN 'manual' || COALESCE(' · ' || {detail('reason')}, '')
       WHEN r.reason LIKE 'alert:%' THEN CASE WHEN {detail('retry')} = 'true' THEN 'retry · ' ELSE '' END || substr(r.reason, 7)
       WHEN r.reason LIKE 'initial%' THEN 'initial'
       ELSE COALESCE(r.reason, '') END AS trigger,
  {LINK} AS link
FROM model_events e
LEFT JOIN (SELECT g.rowid AS id,
    CASE WHEN g.event = 'gate_pass' THEN (SELECT t.model_version FROM model_events t WHERE t.event = 'train' AND t.date = g.date AND t.rowid > g.rowid ORDER BY t.rowid LIMIT 1)
         WHEN g.event IN ('gate_fail') THEN NULL
         WHEN g.model_version ~ '^[0-9]' THEN g.model_version END AS version FROM model_events g) v ON v.id = e.rowid
LEFT JOIN (SELECT p.rowid AS id, COALESCE({detail('reason', 'p')},
    (SELECT {detail('reason', 't')} FROM model_events t WHERE t.event = 'train' AND t.model_version = p.model_version AND t.rowid < p.rowid ORDER BY t.rowid DESC LIMIT 1)) AS reason
  FROM model_events p) r ON r.id = e.rowid
WHERE e.event NOT IN ('train', 'value_confirmed') AND e.date <= {ASOF}) decisions
ORDER BY date DESC, id DESC
"""


def spans(rules):
    names = ", ".join(f"'{r}'" for r in rules)
    return f"""
SELECT {epoch('first_seen')} AS time, {epoch('last_seen')} + {DAY} AS "timeEnd", rule AS text, rule AS tags FROM (
  SELECT j.value ->> 'rule' AS rule, j.value ->> 'first_seen' AS first_seen, MAX(forecast_date) AS last_seen
  FROM incident_history, LATERAL {each('incidents')} AS j(value) GROUP BY 1, 2) seen WHERE rule IN ({names})
"""


MARKS = f"""
SELECT {epoch('e.date')} AS time, CASE event WHEN 'promote' THEN 'Promote v' || model_version || ' ← v' || {detail('replaced')}
  WHEN 'reject' THEN 'Reject v' || model_version WHEN 'gate_fail' THEN 'Gate fail' ELSE 'Rollback to v' || model_version END AS text,
  'decision' AS tags FROM model_events e
WHERE event IN ('promote', 'reject', 'gate_fail', 'rollback') AND NOT (event = 'promote' AND {detail('replaced')} IS NULL)
"""
WINDOW = f"SELECT COALESCE(', ' || {WINDOW_DAYS} || 'd', '') AS value"
PSI_WINDOW = (f"SELECT COALESCE(', ' || {policy('psi_window_days')} || 'd', '') || "
              f"CASE WHEN {policy('psi_warning')} IS NULL THEN ' (limits not recorded)' ELSE '' END AS value")
