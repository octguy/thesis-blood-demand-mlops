"""Which facts every MLflow record of the operating system holds, where each stands, and the one rule for run names.

One fact, one place, one name, whatever wrote the record:
- a parameter of the run (FIXED): what never changes and what MLflow can sort by. `day` is the ISO day of the record.
- the metric `version`: the number of the model version, so that lists sort by it as a number.
- a tag (TAGS): what may change later, or what only names something.
MLflow sorts by parameters and metrics, never by tags. A trace has neither, so all of its facts are tags (TRACE).
docs/mlflow-huong-dan.md holds the table; tests/test_run_tags.py fails when a record misses a name or the table does.

The set says who, when and from what: versions, days and hashes. It never holds a number of a hospital, so it is the same
for private data. The policy and the environment are not in it: each has its own MLflow server.
"""

from __future__ import annotations

DAY, VERSION = "day", "version"
FIXED = {
    DAY: "Ngày của bản ghi (YYYY-MM-DD): đêm dự báo cho ngày này, hoặc ngày một quyết định hay một thời gian dùng bắt đầu",
    "data_sha256": "SHA-256 đầy đủ của tệp dữ liệu",
    "config_sha256": "SHA-256 đầy đủ của tệp cấu hình",
    "git_dirty": "Mã nguồn có thay đổi chưa commit hay không",
    "git_head": "Commit đầy đủ của mã đã chạy",
}
TAGS = {
    "run_type": "Loại bản ghi: training, evaluation, monitoring, night, decision, decision step, comparison",
    "series": "Chuỗi số liệu được dự báo",
    "registered_model": "Tên mô hình trong Model Registry",
    "trigger": "Vì sao có bản ghi: initial, schedule, alert, manual",
    "outcome": "Trạng thái hoặc kết quả: in service, on trial, replaced, rejected, passed, failed...",
    "decision_id": "Mã của quyết định; lọc theo mã này thấy trọn câu chuyện của một ứng viên",
    "data_through": "Ngày cuối cùng đã có số liệu vào tối hôm đó",
    "data_id": "Nguồn dữ liệu · 8 ký tự đầu của phiên bản (mã DVC, hoặc SHA-256 của tệp khi không có DVC)",
    "config_id": "Tên tệp cấu hình · 8 ký tự đầu của SHA-256",
    "release": "Bản phát hành: commit · image",
}
TRACE_BASE = {"series", "registered_model", "decision_id", "data_through", "data_id", "config_id", "release", "data_sha256", "config_sha256", "git_head"}
TRACE = {
    "target_date": "Ngày được dự báo (YYYY-MM-DD)",
    "model_version": "Phiên bản mô hình đã dự báo",
    "role": "champion (đang dùng) hoặc challenger (chạy thử, không được dùng)",
    "flow_run_id": "Mã lượt chạy của đêm đó",
    "night_run": "Mã lượt ở thí nghiệm nightly của đêm đó: ở đó có tệp cấu hình đầy đủ",
}
# States of a version, the same words on the version, on its training run and in the store of decisions.
IN_SERVICE, ON_TRIAL, REPLACED, REJECTED = "in service", "on trial", "replaced", "rejected"
JOB = {"mlflow.user": "nightly job", "mlflow.source.name": "bloodcast.flows", "mlflow.source.type": "JOB"}  # not the Linux user of a container
# The names of the experiments, the same on every server: a server holds one system, so its name says nothing about which.
TRAINING = "training"
EXPERIMENTS = {"training": TRAINING, "decisions": "decisions", "nights": "nightly", "evaluations": "evaluations",
               "comparisons": "comparisons", "inference": "inference", "production": "monitoring", "horizons": "horizons"}
# What an alert is called wherever people read it: (English, for names, tags and tables; Vietnamese, for sentences). The code
# of the rule stands only beside its definition.
RULES = {
    "upper_misses": ("demand often above the range", "nhu cầu hay vượt mức cao"),
    "lower_misses": ("demand often below the range", "nhu cầu hay thấp hơn mức thấp"),
    "error_too_high": ("forecast error too high", "sai số dự báo cao bất thường"),
    "coverage_too_low": ("too few nights inside the range", "quá ít ngày nằm trong khoảng dự báo"),
    "demand_drift": ("demand has shifted", "nhu cầu đã khác dữ liệu học"),
    # What can change and start an update (ops/change.py): a feature, or a group of them that the errors still depend on.
    "level_90": ("90-day average", "trung bình 90 ngày"),
    "dev_roll_mean_7": ("7-day average", "trung bình 7 ngày"),
    "dev_lag_1": ("demand of the day before", "nhu cầu hôm trước"),
    "dev_lag_2": ("demand 2 days before", "nhu cầu 2 ngày trước"),
    "dev_lag_3": ("demand 3 days before", "nhu cầu 3 ngày trước"),
    "exog_max_temp": ("highest temperature", "nhiệt độ cao nhất"),
    "exog_min_temp": ("lowest temperature", "nhiệt độ thấp nhất"),
    "exog_rainy": ("rain", "mưa"),
    "weekday": ("day of the week", "thứ trong tuần"),
    "recent_demand": ("recent demand", "nhu cầu gần đây"),
    "weather": ("weather", "thời tiết"),
    "level": ("overall level of demand", "mức nhu cầu chung"),
    "level_up": ("demand above the forecasts", "nhu cầu cao hơn dự báo"),
    "level_down": ("demand below the forecasts", "nhu cầu thấp hơn dự báo"),
    "error_rise": ("error has risen, no single cause", "sai số tăng, chưa rõ do đâu"),
    **{en: (en.capitalize(), vi) for en, vi in zip(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
                                                  ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"))},
}
HIDDEN = "mlflow.bloodcast."  # MLflow's pages do not list a tag that begins with "mlflow.": for keys that only the code needs
NONE = "none"  # the name has no meaning for this record
UNKNOWN = "not recorded"  # it has one, and nobody stored it
SHORT = 8


def common(*, run_type, series, registered_model, trigger, outcome, decision_id, data_through, data_id, config_id, release) -> dict[str, str]:
    """Every argument is required: a caller must say that something is unknown (None) or has no meaning ("")."""
    given = locals()
    return {name: UNKNOWN if given[name] is None else str(given[name]) or NONE for name in TAGS}


def experiment_name(ops: dict, part: str) -> str:
    """Where the records of one kind go. A study that runs several systems on one server gives `experiment` another name, and
    the others then begin with it."""
    given = ops.get("production_experiment") if part == "production" else ((ops.get("mlflow_experiments") or {}).get(part) or {}).get("name")
    base = ops.get("experiment", TRAINING)
    return given or (base if part == "training" else EXPERIMENTS[part] if base == TRAINING else f"{base}-{part}")


def labelled(name, digest) -> str | None:
    """`name · first characters of the hash`: readable, and still exact enough to tell two apart."""
    return f"{name} · {digest[:SHORT]}" if name and digest else None


def source_name(source: dict) -> str:
    return "Zenodo 14651033" if source.get("name") == "zenodo_platelet" else str(source.get("name", "data"))


def release(commit, image) -> str | None:
    if not commit or commit == "unknown":
        return None
    return f"{commit[:SHORT]} · {'image ' + image.removeprefix('sha256:')[:SHORT] if image else 'no image'}"


def version(number) -> str:
    return f"v{number}" if str(number or "").isdigit() else str(number or "no version")


def run_name(day, number, outcome) -> str:
    """Day · version · outcome or trigger, in every list. The experiment already says what kind of record it is."""
    return " · ".join(filter(None, (str(day), version(number), str(outcome or ""))))


def why(reason: str) -> str:
    """The stored reason in words: `alert:upper_misses` -> `alert: upper_misses`."""
    kind, _, rule = str(reason or "").partition(":")
    kind = {"calendar": "schedule", "initial": "first model"}.get(kind, kind)
    return f"{kind}: {rule_words(rule)}" if rule else kind


def rule_words(rules: str, language: int = 0) -> str:
    return ", ".join(RULES[r][language] if r in RULES else r for r in rules.split(","))
