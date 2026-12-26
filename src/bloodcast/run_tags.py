"""The one tag set of every MLflow run, experiment and trace of the operating system, and the one rule for run names.

Every list in MLflow can then be sorted and filtered by the same names, whatever wrote the record. `common` is the only
place that builds the set; docs/mlflow-huong-dan.md holds the table of it, and tests/test_run_tags.py fails when a run
type, an experiment or a trace misses a name, or when the table does.

The set says who, when and from what: versions, days and hashes. It never holds a number of a hospital, so it is the same
for private data. The policy and the environment are not in it: each has its own MLflow server, which says so once, in the
descriptions of the experiments and of the registered model.
"""

from __future__ import annotations

COMMON = {
    "run_type": "Loại bản ghi: training, evaluation, gate, shadow, monitoring, night, decision, comparison, inference, replay, backtest",
    "series": "Chuỗi số liệu được dự báo",
    "registered_model": "Tên mô hình trong Model Registry",
    "model_version": "Phiên bản mô hình mà bản ghi nói tới",
    "trigger": "Vì sao có bản ghi: initial, schedule, alert, manual",
    "outcome": "Kết quả: đang dùng, bị loại, đạt, không đạt...",
    "decision_date": "Ngày mô phỏng (YYYY-MM-DD): đêm dự báo cho ngày này",
    "decision_id": "Mã của quyết định; lọc theo mã này thấy trọn câu chuyện của một ứng viên",
    "data_through": "Ngày cuối cùng đã có số liệu vào tối hôm đó",
    "data_id": "Nguồn dữ liệu · 8 ký tự đầu của phiên bản (mã DVC, hoặc SHA-256 của tệp khi không có DVC)",
    "data_sha256": "SHA-256 đầy đủ của tệp dữ liệu",
    "config_id": "Tên tệp cấu hình · 8 ký tự đầu của SHA-256",
    "config_sha256": "SHA-256 đầy đủ của tệp cấu hình",
    "config_file": "Tệp cấu hình đọc được, ở tab Artifacts của lượt chạy",
    "git_commit": "Commit đầy đủ của mã đã chạy",
    "release": "Bản phát hành: commit · image",
}
INFERENCE = {
    "role": "champion (đang dùng) hoặc challenger (chạy thử)",
    "flow_run_id": "Mã lượt chạy của đêm đó",
}
# The names of the experiments, the same on every server: a server holds one system, so its name says nothing about which.
TRAINING = "training"
EXPERIMENTS = {"training": TRAINING, "decisions": "decisions", "nights": "nightly", "evaluations": "evaluations",
               "comparisons": "comparisons", "inference": "inference", "production": "monitoring"}
# What an alert is called wherever people read it: (English, for names, tags and tables; Vietnamese, for sentences). The code
# of the rule stands only beside its definition.
RULES = {
    "upper_misses": ("demand often above the range", "nhu cầu hay vượt mức cao"),
    "lower_misses": ("demand often below the range", "nhu cầu hay thấp hơn mức thấp"),
    "error_too_high": ("forecast error too high", "sai số dự báo cao bất thường"),
    "coverage_too_low": ("too few nights inside the range", "quá ít ngày nằm trong khoảng dự báo"),
    "demand_drift": ("demand has shifted", "nhu cầu đã khác dữ liệu học"),
}
HIDDEN = "mlflow.bloodcast."  # MLflow's pages do not list a tag that begins with "mlflow.": for keys that only the code needs
NONE = "none"  # the name has no meaning for this record
UNKNOWN = "not recorded"  # it has one, and nobody stored it
SHORT = 8


def common(*, run_type, series, registered_model, model_version, trigger, outcome, decision_date, decision_id,
           data_through, data_id, data_sha256, config_id, config_sha256, config_file, git_commit, release) -> dict[str, str]:
    """Every argument is required: a caller must say that something is unknown (None) or has no meaning ("")."""
    given = locals()
    return {name: UNKNOWN if given[name] is None else str(given[name]) or NONE for name in COMMON}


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


def run_name(day, run_type: str, number, outcome) -> str:
    """Simulated day · run type · version · outcome or trigger, in every list."""
    return " · ".join(filter(None, (str(day), run_type, version(number), str(outcome or ""))))


def why(reason: str) -> str:
    """The stored reason in words: `alert:upper_misses` -> `alert: upper_misses`."""
    kind, _, rule = str(reason or "").partition(":")
    kind = {"calendar": "schedule", "initial": "first model"}.get(kind, kind)
    return f"{kind}: {rule_words(rule)}" if rule else kind


def rule_words(rules: str, language: int = 0) -> str:
    return ", ".join(RULES[r][language] if r in RULES else r for r in rules.split(","))
