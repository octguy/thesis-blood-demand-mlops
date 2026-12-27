"""The queries of generate_operations.py for a store in PostgreSQL. The same names, columns and rows.

SQLite reads a JSON number as a number and `MAX(a, NULL)` as NULL; PostgreSQL gives text and the other value, so every
number is cast and every GREATEST guards its NULL. tests/test_postgres_store.py runs both sets on the same store and
compares the rows. No SQL comments in a query: the dashboard stores it on one line.
"""
import importlib.util
from pathlib import Path


DAY = 86400


def daily_chart(sql, values, limits=""):
    """Centre a single day and extend only limits to its edges, even before the actual arrives."""
    single = "$__to - $__from < 86400000"
    if not limits:
        return f"""
SELECT CASE WHEN {single} THEN $__from / 1000 + 43200 ELSE time END AS time, {', '.join(values)}
FROM (SELECT 1) anchor LEFT JOIN ({sql}) points ON true WHERE time IS NOT NULL OR {single} ORDER BY 1
"""
    readings = ", ".join(f"CASE WHEN offset_s = 0 THEN {v} END AS {v}" for v in values)
    return f"""
SELECT CASE WHEN {single} THEN $__from / 1000 + 43200 + offset_s ELSE time END AS time, {readings}, {limits}
FROM (SELECT -43200 AS offset_s UNION ALL SELECT 0 UNION ALL SELECT 43199) edges
LEFT JOIN ({sql}) points ON true WHERE (time IS NOT NULL AND offset_s = 0) OR {single} ORDER BY 1
"""


def rule_names(column):
    """What an alert is called (bloodcast.run_tags.RULES), as an expression over the code of its rule."""
    spec = importlib.util.spec_from_file_location("run_tags", Path(__file__).parents[2] / "src/bloodcast/run_tags.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return f"CASE {column} " + " ".join(f"WHEN '{code}' THEN '{words}'" for code, (words, _) in module.RULES.items()) + f" ELSE {column} END"


def fields(names):
    return ", ".join("r.value ->> '{0}' AS \"{0}\"".format(n) for n in names)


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


LIVE = f"COALESCE({text(state('run_mode'))}, 'replay') = 'live'"
FIRST_DAY, RAN_AT = text(state("ops_start")), text(state("last_run_at"))


def clock(value, form="YYYY-MM-DD HH24:MI"):
    return f"to_char(({value})::timestamptz AT TIME ZONE 'UTC', '{form}')"


PIPELINE = f"""
SELECT COALESCE((SELECT CASE WHEN status = 'started' THEN 'running' ELSE status END FROM night_runs ORDER BY rowid DESC LIMIT 1),
                CASE WHEN {LAST_DAY} IS NULL THEN 'no night yet' ELSE 'ok' END) AS value
"""
LAST_RUN = f"""
SELECT COALESCE((SELECT 'night of ' || forecast_date || CASE WHEN seconds IS NULL THEN ' · ' || CASE WHEN status = 'started' THEN 'running' ELSE status END
       ELSE ' · ' || {fixed('seconds', 1)} || ' s' END FROM night_runs ORDER BY rowid DESC LIMIT 1),
       'night of ' || {LAST_DAY}, 'no night yet') AS value
"""
REAL_CLOCK = f"SELECT COALESCE({clock(RAN_AT)} || ' UTC', 'not recorded') AS value"
ENVIRONMENT = f"""
SELECT CASE {ENV} WHEN 'bloodcast-prod' THEN 'Prod' WHEN 'bloodcast-dev' THEN 'Dev' ELSE {ENV} END || ' · ' ||
  COALESCE((SELECT MAX(target_date) FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF}), '—') AS value
"""
CHAMPION = f"""
SELECT 'v' || f.model_version || ' since ' || COALESCE(
  (SELECT MAX(date) FROM model_events WHERE event IN ('promote', 'rollback') AND model_version = f.model_version AND date <= {ASOF}),
  (SELECT MIN(target_date) FROM forecasts WHERE role = 'champion' AND model_version = f.model_version))
  || COALESCE((SELECT CASE WHEN details::jsonb ->> 'reason' = 'calendar' THEN ' · scheduled refit, needs no trial' ELSE '' END
    FROM model_events WHERE event = 'train' AND model_version = f.model_version ORDER BY rowid DESC LIMIT 1), '')
  AS value, CASE WHEN '__MLFLOW_URL__' = '' OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || {text(state('registered_model'))}
  || '/versions/' || f.model_version || '?workflowType=machine_learning' END AS value_link
FROM (SELECT (SELECT model_version FROM forecasts WHERE role = 'champion' AND target_date <= {ASOF} ORDER BY target_date DESC LIMIT 1) AS model_version) f
"""
CHALLENGER = f"SELECT COALESCE({text(state('shadow_flag'), 'text')}, 'not recorded') AS value"
KIND = text(state("policy"), "kind")
TRIGGER_RULES = (f"CASE WHEN jsonb_typeof((({state('policy')})::jsonb -> 'trigger_rules')) = 'array' "
                 f"THEN ({state('policy')})::jsonb -> 'trigger_rules' "
                 f"WHEN {KIND} = 'pool' THEN '[\"upper_misses\"]'::jsonb ELSE '[]'::jsonb END")
LAST_COMPARISON = text(state("last_comparison"))


def numbers_since(day):
    return f"(SELECT COUNT(*) FROM actuals WHERE series = {text(state('target_series'))} AND date >= {day})"


def whole(key):
    return f"({policy(key)})::int"


NEXT_REFIT = later(LAST_DAY, f"1 + ({whole('cadence_days')} - (({LAST_DAY})::date - ({FIRST_DAY})::date + 1) % {whole('cadence_days')}) % {whole('cadence_days')}")
# GREATEST ignores a NULL where MAX of SQLite gives NULL, so what may be missing is added once more, times zero.
ENOUGH_DAYS = f"({whole('comparison_days')} - {numbers_since(FIRST_DAY)})"
SINCE_LAST = f"(CASE WHEN {LAST_COMPARISON} IS NULL THEN 1 ELSE {whole('recheck_days')} - {numbers_since(LAST_COMPARISON)} END)"
NEXT_COMPARISON = later(LAST_DAY, f"GREATEST(1, {ENOUGH_DAYS}, {SINCE_LAST}) + 0 * ({ENOUGH_DAYS} + {SINCE_LAST})")
# GREATEST ignores a NULL, so a trial of unknown length is asked for first.
SHADOW_NIGHTS = text(state("shadow_days"))
TRIAL_ENDS = (f"CASE WHEN {SHADOW_NIGHTS} IS NULL OR {LAST_DAY} IS NULL THEN '' ELSE COALESCE((GREATEST(({LAST_DAY})::date, COALESCE({text(state('shadow_start'))}, {LAST_DAY})::date) + "
              f"GREATEST(1, ({SHADOW_NIGHTS})::numeric::int - (SELECT COUNT(*) FROM {each(state('shadow_scores'))})::int))::text || ' · ', '') END || 'trial of v' || {CHALLENGER_VERSION} || ' ends'")
NEXT_REVIEW = f"""
WITH p AS (
  SELECT {LAST_TRAIN} AS trained, {LAST_DAY} AS day,
         {policy('schedule_days')} AS schedule_days, {policy('min_days_between')} AS gap,
         (SELECT COUNT(*) FROM jsonb_array_elements({TRIGGER_RULES})) AS triggers, {true(state('policy'), 'retry_while_open')} AS retry,
         (SELECT COUNT(*) FROM {each(state('incidents'))} AS i(value), jsonb_array_elements({TRIGGER_RULES}) AS t(value)
           WHERE i.value ->> 'rule' = t.value #>> '{{}}') AS open_triggers
), d AS (
  SELECT p.*, CASE WHEN schedule_days IS NOT NULL AND day IS NOT NULL AND trained IS NOT NULL
                   THEN GREATEST({later('day', 1)}, {later('trained', 'schedule_days')}) END AS scheduled,
              CASE WHEN triggers > 0 AND day IS NOT NULL AND trained IS NOT NULL
                   THEN GREATEST({later('day', 1)}, {later('trained', 'COALESCE(gap, 0)')}) END AS eligible FROM p
)
SELECT CASE
  WHEN {PAUSED} THEN 'paused'
  WHEN {KIND} IN ('once', 'checked', 'adjusted') THEN 'none: this setup keeps its first model'
  WHEN {KIND} IN ('scheduled', 'pool') THEN COALESCE('refit ' || {NEXT_REFIT}, 'not known before the first night') || CASE
    WHEN {KIND} = 'scheduled' OR day IS NULL THEN ''
    WHEN {CHALLENGER_VERSION} IS NOT NULL THEN ' · ' || {TRIAL_ENDS}
    WHEN open_triggers > 0 THEN ' · comparison ' || {NEXT_COMPARISON}
    ELSE ' · models are compared only after ' || {policy('upper_misses')} || ' of ' || {policy('window_days')} || ' nights above the range, from ' || {NEXT_COMPARISON} || ' on' END
  WHEN {CHALLENGER_VERSION} IS NOT NULL THEN {TRIAL_ENDS}
  WHEN retry AND open_triggers > 0 AND eligible IS NOT NULL THEN LEAST(eligible, scheduled) || ' · retry'
  WHEN scheduled IS NOT NULL THEN scheduled || COALESCE(' · alert: ' || eligible, '')
  WHEN eligible IS NOT NULL THEN 'alert: ' || eligible
  ELSE '—' END AS value FROM d
"""
AUTOMATION = f"""
SELECT CASE WHEN NOT {PAUSED} THEN CASE WHEN {KIND} IN ('once', 'checked', 'adjusted') THEN 'not used here' ELSE 'automatic' END
  ELSE 'paused · ' || {text(state('automation_paused'), 'operator')} || ' · since ' || {text(state('automation_paused'), 'since')} END AS value
"""
VALUE, LIMIT = "(i.value ->> 'value')::float8", "(i.value ->> 'threshold')::float8"
ALERTS = f"""
WITH h AS (
  SELECT incidents, forecast_date, forecast_date = (SELECT MAX(forecast_date) FROM incident_history) AS newest FROM incident_history
  WHERE forecast_date = (SELECT MAX(forecast_date) FROM incident_history WHERE forecast_date <= {later(ASOF, 1)})), active AS (
SELECT {rule_names("(i.value ->> 'rule')")} AS alert,
  CASE
    WHEN i.value ->> 'rule' = 'coverage_too_low' THEN {fixed(f"{VALUE} * 100", 1)} || '% < ' || {fixed(f"{LIMIT} * 100", 1)} || '%'
    WHEN i.value ->> 'rule' IN ('upper_misses', 'lower_misses') THEN trunc({VALUE}) || ' >= ' || trunc({LIMIT})
    ELSE {fixed(VALUE, 3)} || ' > ' || {fixed(LIMIT, 3)} END AS "value / limit",
  CASE
    WHEN NOT EXISTS (SELECT 1 FROM jsonb_array_elements({TRIGGER_RULES}) AS t(value) WHERE t.value #>> '{{}}' = i.value ->> 'rule') THEN 'Monitor only'
    WHEN NOT h.newest THEN COALESCE((SELECT CASE event WHEN 'comparison' THEN 'Compared models' WHEN 'gate_pass' THEN 'Check passed'
         WHEN 'gate_fail' THEN 'Check failed' END FROM model_events WHERE date = h.forecast_date AND
         (event = 'comparison' OR (event IN ('gate_pass', 'gate_fail') AND details::jsonb ->> 'reason' LIKE 'alert:%' || (i.value ->> 'rule') || '%')) ORDER BY rowid LIMIT 1), 'No new check')
    WHEN {PAUSED} THEN 'Blocked: paused'
    WHEN {CHALLENGER_VERSION} IS NOT NULL THEN 'Blocked: shadow'
    WHEN {KIND} = 'pool' THEN 'Compare models ' || {NEXT_COMPARISON}
    WHEN {true(state('policy'), 'retry_while_open')} AND {LAST_TRAIN} IS NOT NULL
      THEN 'Retrain ' || GREATEST({later(LAST_DAY, 1)}, {later(LAST_TRAIN, f"COALESCE({policy('min_days_between')}, 0)")})
    WHEN {policy('schedule_days')} IS NOT NULL
      THEN 'Retrain ' || GREATEST({later(LAST_DAY, 1)}, {later(LAST_TRAIN, policy('schedule_days'))})
    ELSE 'Monitor only' END AS action,
  CASE i.value ->> 'level' WHEN 'CRITICAL' THEN 'critical' ELSE 'warning' END AS severity,
  i.value ->> 'first_seen' AS "open since",
  i.value ->> 'last_checked' AS measured,
  COALESCE({text(state('notes'), 'rules')}::jsonb ->> (i.value ->> 'rule'), 'Details unavailable') AS "what it measures"
FROM h, LATERAL {each('h.incidents')} AS i(value)
)
SELECT * FROM active
UNION ALL
SELECT CASE WHEN EXISTS (SELECT 1 FROM h) THEN 'No alert is open' ELSE 'Nothing recorded' END,
       NULL, NULL, NULL, NULL, NULL, NULL
WHERE NOT EXISTS (SELECT 1 FROM active)
ORDER BY severity, "open since"
"""
MAE = f"""
WITH r AS (SELECT date, abs_error, ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time, CASE WHEN COUNT(*) = n.n THEN AVG(b.abs_error) END AS rolling, a.abs_error AS daily
FROM n, r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn
WHERE {within('a.date')} GROUP BY a.rn, a.date, a.abs_error, n.n ORDER BY a.date
"""
PINBALL = f"""
SELECT {epoch('date')} AS time, rolling_score AS rolling, score AS daily
FROM monitoring WHERE {within('date')} ORDER BY date
"""
COVERAGE = f"""
SELECT {epoch('date')} AS time, COALESCE(served_rolling_coverage, rolling_coverage) AS served, rolling_coverage AS raw
FROM monitoring WHERE {within('date')} ORDER BY date
"""
MISSES = f"""
WITH r AS (
  SELECT date, (actual > COALESCE(served_upper, upper))::int AS above, (actual < COALESCE(served_lower, lower))::int AS below,
         ROW_NUMBER() OVER (ORDER BY date) AS rn FROM monitoring
), n AS (SELECT {WINDOW_DAYS} AS n)
SELECT {epoch('a.date')} AS time,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.above) END AS above,
  CASE WHEN COUNT(*) = n.n THEN SUM(b.below) END AS below
FROM n, r a JOIN r b ON b.rn BETWEEN a.rn - (SELECT n FROM n) + 1 AND a.rn
WHERE {within('a.date')} GROUP BY a.rn, a.date, n.n ORDER BY a.date
"""
PSI = f"""
SELECT DISTINCT ON (psi_checked_date) {epoch('psi_checked_date')} AS time, psi_demand AS psi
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


MAE = daily_chart(MAE, ("rolling", "daily"))
PINBALL = daily_chart(PINBALL, ("rolling", "daily"), f"""
  {num(state('reference_score'))} AS reference,
  {num(state('reference_score'))} * CASE WHEN {th('score_ratio_warning')} < {th('score_ratio_critical')}
    THEN {th('score_ratio_warning')} END AS warning,
  {num(state('reference_score'))} * COALESCE({th('score_ratio_critical')}, {th('score_ratio_warning')}) AS critical""")
COVERAGE = daily_chart(COVERAGE, ("served", "raw"), f"""
  {num(state('nominal_coverage'))} AS target,
  {num(state('reference_coverage'))} - CASE WHEN {th('coverage_drop')} < {th('coverage_drop_critical')}
    THEN {th('coverage_drop')} END AS "warning (raw)",
  {num(state('reference_coverage'))} - COALESCE({th('coverage_drop_critical')}, {th('coverage_drop')}) AS "critical (raw)" """)
MISSES = daily_chart(MISSES, ("above", "below"), f"""
  {policy('upper_misses')} AS "limit above", NULLIF({policy('lower_misses')}, {policy('upper_misses')}) AS "limit below" """)
PSI = daily_chart(PSI, ("psi",), f"""
  {policy('psi_warning')} AS warning, {policy('psi_critical')} AS critical""")
NIGHTS = daily_chart(NIGHTS, ("ok", "failed", "interrupted"))


NIGHTS_EXPERIMENT = text(state("nights_experiment"))


def later_column(name):
    """A column of night_runs that a store of an older version does not have yet: the name then means the NULL outside."""
    return f"(SELECT (SELECT {name} FROM night_runs x WHERE x.rowid = night_runs.rowid) FROM (SELECT NULL::text AS {name}) absent)"


LOG_URL, RUNNER = later_column("log_url"), later_column("runner")
FLOW_RUNS = f"""
SELECT n.forecast_date AS day, CASE WHEN n.repaired THEN 'repaired later · ' ELSE '' END || n.status_now || COALESCE(' · ' || n.error_class || COALESCE(': ' || n.error_message, ''), '') AS status, COALESCE('v' || f.model_version, 'none') AS model,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(substr(COALESCE(v.dvc_md5, d.data_seen_sha256), 1, 8) || COALESCE(' · to ' || CASE WHEN v.last_data_date IS NOT NULL
    THEN LEAST(v.last_data_date, {later('n.forecast_date', -1)}) ELSE (SELECT MAX(o.observed_date) FROM night_details o WHERE o.forecast_date <= n.forecast_date AND o.observed_value IS NOT NULL) END, ''), 'not recorded') END AS dataset,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(COALESCE((SELECT (c.value ->> 'name') || ' · ' FROM {each(state('configurations'))} AS c(value)
    WHERE c.value ->> 'sha256' = f.config_sha256 LIMIT 1), '') || substr(f.config_sha256, 1, 8), 'not recorded') END AS configuration,
  CASE WHEN f.target_date IS NULL THEN 'no forecast' ELSE COALESCE(substr(f.git_head, 1, 7), 'not recorded') END AS "commit", n.seconds,
  CASE WHEN v.mlflow_run_id IS NOT NULL THEN 'night …' || right(v.mlflow_run_id, 8) ELSE 'attempt …' || right(n.attempt_id, 8) END
    AS run, CASE WHEN {LIVE} THEN {clock('n.started_at', 'YYYY-MM-DD ')} ELSE '' END || {clock('n.started_at', 'HH24:MI:SS')} || COALESCE(' – ' || {clock('n.finished_at', 'HH24:MI:SS')}, ', end not recorded') AS "started – ended (UTC)",
  CASE WHEN '__MLFLOW_URL__' = '' OR f.model_version IS NULL OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || {text(state('registered_model'))} || '/versions/' || f.model_version || '?workflowType=machine_learning' END AS model_link,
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


def decision_rows(position):
    """Keep recorded intervals intact. Short trials already give their night count before the explanation."""
    cut = position + """("shadow trial", ' nights · ')"""
    return f"""
SELECT started, COALESCE(NULLIF(candidate, ''), 'none') AS candidate, why,
  COALESCE(NULLIF("compared with", ''), CASE WHEN why = 'first model' THEN 'none, first model' ELSE 'none' END) AS "compared with",
  replace("quality check", ' nights are too few for an interval: not certain', ' nights, not certain') AS "quality check",
  CASE WHEN "shadow trial" LIKE '% nights · % nights are too few for an interval: %'
    THEN substr("shadow trial", 1, {cut} - 1) || ' nights · ' || substr("shadow trial", {position}("shadow trial", 'are too few for an interval: ') + length('are too few for an interval: '))
    ELSE "shadow trial" END AS "shadow trial", outcome, COALESCE(NULLIF("in service", ''), 'not applicable') AS "in service", dataset,
  candidate_link, COALESCE('__MLFLOW_URL__/#/runs/' || decision_run || '?workflowType=machine_learning&startTimeLabel=ALL', '') AS started_link
FROM records ORDER BY sequence
"""


SHOWN = ("started", "candidate", "why", "compared with", "quality check", "shadow trial", "outcome", "in service", "dataset")
DECISIONS = f"""
WITH records AS (
SELECT r.key AS sequence, {fields(SHOWN)},
  CASE WHEN '__MLFLOW_URL__' != '' AND {PROD} THEN ({state('decision_runs')})::jsonb -> (r.value ->> 'decision') ->> 'run' END AS decision_run,
  CASE WHEN '__MLFLOW_URL__' = '' OR r.value ->> 'version' IS NULL OR NOT {PROD} THEN '' ELSE '__MLFLOW_URL__/#/models/' || {text(state('registered_model'))}
    || '/versions/' || (r.value ->> 'version') || '?workflowType=machine_learning' END AS candidate_link
FROM {each(state('decision_records'))} WITH ORDINALITY AS r(value, key))
{decision_rows("strpos")}
"""
TRIAL = (f"(SELECT t.value FROM {each(state('shadow_trials'))} AS t(value) WHERE t.value ->> 'from' <= {ASOF} "
         f"AND CASE WHEN (t.value ->> 'running')::boolean THEN {LAST_DAY} ELSE t.value ->> 'to' END >= {ASOF.replace('$__to', '$__from')} "
         "ORDER BY t.value ->> 'from' DESC LIMIT 1)")
NO_TRIAL = (f"CASE WHEN COALESCE({text(state('shadow_flag'), 'text')}, '') LIKE '%does not use%' THEN 'This system does not use shadow trials' "
            f"WHEN NOT EXISTS (SELECT 1 FROM {each(state('shadow_trials'))}) THEN 'No candidate has been on trial yet' ELSE 'No trial in this range' END")
SHADOW_NONE = f"SELECT CASE WHEN {TRIAL} IS NULL THEN ' · ' || {NO_TRIAL} ELSE '' END AS value"
NUMBERS = ("real", "error_candidate", "error_in_service", "pinball_candidate", "pinball_in_service")


def performance(sql):
    """Old stores ranked width even when the ranges covered different numbers of nights."""
    return f"""
SELECT measure, candidate, "in service", "7-day average", difference,
  CASE WHEN measure LIKE 'average width%' AND MAX(CASE WHEN measure = 'nights inside the range' THEN difference END) OVER () != '0'
       THEN 'not comparable' ELSE better END AS better
FROM ({sql}) scores ORDER BY position
"""


def of_trial(part, names):
    value = lambda n: f"(r.value ->> '{n}')" + ("::float8" if part == "nights" and n in (*NUMBERS, "candidate", "in_service") else "")  # noqa: E731
    columns = ", ".join(f'{value(n)} AS "{n}"' for n in names)
    rows = each(f"CASE WHEN {TRIAL} IS NULL THEN jsonb_build_array(jsonb_build_object('{names[0]}', {NO_TRIAL})) ELSE {TRIAL} -> '{part}' END")
    if part == "performance":
        return performance(f"SELECT r.key AS position, {columns} FROM {rows} WITH ORDINALITY AS r(value, key)")
    return f"SELECT {columns} FROM {rows} WITH ORDINALITY AS r(value, key) ORDER BY r.key" + (" DESC" if part == "nights" else "")


def trial_line(names):
    """By night of the trial: `night` is noon of the day as a number, as in SQLite."""
    rows = each(f"{TRIAL} -> 'axis'")
    return "SELECT (EXTRACT(EPOCH FROM (r.value ->> 'day')::timestamp) + 43200)::float8 * 1000 AS night, r.value ->> 'day' AS day, " + ", ".join(f"(r.value ->> '{n}')::float8 AS {n}" for n in names) + f" FROM {rows} WITH ORDINALITY AS r(value, key) ORDER BY 1"


SHADOW_TITLE = f"SELECT COALESCE({TRIAL} ->> 'title', {NO_TRIAL}) AS value"
SHADOW_NOTE = f"""
SELECT CASE WHEN {TRIAL} IS NULL THEN '' ELSE 'Always one whole trial, also when the time range covers only a part of it.' END ||
  COALESCE((SELECT CASE WHEN {TRIAL} IS NULL THEN 'Trials' ELSE ' Other trials' END || ', shown when you choose their dates as the time range: ' || string_agg('v' || (t.value ->> 'version') || ' beside v' || (t.value ->> 'against') || ' (' || (t.value ->> 'from') || ' to ' || (t.value ->> 'to') || ')', '; ' ORDER BY t.value ->> 'from') || '.'
    FROM {each(state('shadow_trials'))} AS t(value) WHERE t.value ->> 'from' != COALESCE({TRIAL} ->> 'from', '')), '') AS value
"""
WHO = of_trial("who", ("what", "candidate", "in service", "differs"))
PROGRESS = of_trial("progress", ("what", "said"))
PERFORMANCE = of_trial("performance", ("measure", "candidate", "in service", "7-day average", "difference", "better"))
TRIAL_DEMAND = trial_line(("real", "candidate", "c_lower", "c_upper", "in_service", "a_lower", "a_upper"))
TRIAL_RUNNING = trial_line(("running",))
TRIAL_NIGHTS = of_trial("nights", ("day", "real", "candidate", "in_service", "error_candidate", "error_in_service", "pinball_candidate", "pinball_in_service", "closer"))


def spans(rules, level=""):
    """The days on which an alert of these rules was open. A night for day D reviews the day before it, so the last shaded day
    is the day before the last night that still had the alert."""
    names = ", ".join(f"'{r}'" for r in rules)
    return f"""
SELECT {epoch('first_day')} AS time, {epoch('last_day')} + {DAY - 1} AS "timeEnd",
  CASE level WHEN 'CRITICAL' THEN 'Critical alert' ELSE 'Warning alert' END || ' open ' || first_day || ' to ' || last_day || ': ' || CASE rule
    WHEN 'upper_misses' THEN trunc(threshold) || ' or more nights above the range within ' || {WINDOW_DAYS} || ' nights'
    WHEN 'lower_misses' THEN trunc(threshold) || ' or more nights below the range within ' || {WINDOW_DAYS} || ' nights'
    WHEN 'error_too_high' THEN 'pinball loss over ' || {WINDOW_DAYS} || ' nights above ' || {fixed('threshold', 2)}
    WHEN 'coverage_too_low' THEN 'share inside the range over ' || {WINDOW_DAYS} || ' nights below ' || {fixed('threshold * 100', 1)} || '%'
    ELSE 'demand of the last ' || COALESCE({policy('psi_window_days')} || ' ', '') || 'days differs from the training data, PSI above ' || {fixed('threshold', 2)} END AS text FROM (
  SELECT rule, level, MIN(threshold) AS threshold, {later('MIN(forecast_date)', -1)} AS first_day, {later('MAX(forecast_date)', -1)} AS last_day FROM (
    SELECT rule, first_seen, level, threshold, forecast_date, forecast_date::date - (ROW_NUMBER() OVER (PARTITION BY rule, first_seen, level ORDER BY forecast_date))::int AS island FROM (
      SELECT forecast_date, j.value ->> 'rule' AS rule, j.value ->> 'level' AS level, j.value ->> 'first_seen' AS first_seen, (j.value ->> 'threshold')::float8 AS threshold FROM incident_history, LATERAL {each('incidents')} AS j(value)) a) b
  GROUP BY rule, first_seen, level, island) c WHERE rule IN ({names}) {"AND level = '" + level + "'" if level else ""} ORDER BY 1
"""


SWITCHES = f"""
SELECT {epoch("(r.value ->> 'from')")} AS time, 'v' || (r.value ->> 'version') || ' goes into service' || COALESCE(', replaces ' || NULLIF(r.value ->> 'compared with', 'no version'), '')
  || ' (' || (r.value ->> 'why') || ')' AS text
FROM {each(state('decision_records'))} AS r(value) WHERE r.value ->> 'from' IS NOT NULL AND r.value ->> 'version' IS NOT NULL AND r.value ->> 'compared with' NOT IN ('', 'none, first model')
"""
DISCARDS = f"""
SELECT {epoch("(r.value ->> 'on')")} AS time, COALESCE('v' || (r.value ->> 'version'), 'a candidate') || ': ' || (r.value ->> 'outcome') AS text
FROM {each(state('decision_records'))} AS r(value) WHERE r.value ->> 'status' IN ('discarded', 'stopped') AND r.value ->> 'on' IS NOT NULL
"""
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
NOTES = {k: f"SELECT COALESCE({text(state('notes'), k)}, '') AS value" for k in ("unit", "pinball", "coverage", "psi", "misses", "rule", "check")}
LIMIT_BELOW = f"SELECT COALESCE('alert from ' || {policy('lower_misses')} || ' nights below', 'no alert limit below') AS value"
