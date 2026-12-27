"""What a night says about itself in MLflow, in plain words: the data it used, why a model was trained, what became of it.

Everything here is written after the night is committed (daily.flush_run_outcomes), except the datasets of a training run and
of the evaluation before the first model, which are inputs of a run that is open then. So nothing here can change a forecast or
a decision, and what MLflow missed is written by a later night. PUBLIC data only: every caller asks `evidence.public` first, and
of hospital data nothing of this is written.

Every number in a text comes from the configuration, the store or the run. Tags and their values are English and short;
descriptions are Vietnamese. No text names a run or a hash. The lists of experiments and of versions show a description as it
is written, so the first line there has no Markdown.
"""

from __future__ import annotations

import json
import os
from contextlib import suppress

import pandas as pd

from ..tracking import (
    COMPARED, FINISHED, ZENODO_SOURCE, _bar, algorithm, in_words, model_name, model_tags, saved_view, write_compared_models,
)
from ..run_tags import COMMON as EACH, HIDDEN, SHORT, common, experiment_name, labelled, release, run_name, source_name, version as shown_version, why  # noqa: F401 - names for the callers
from . import received

DATASET, UNIT, BAGS, LICENCE = "platelet_demand_daily", "bags", "túi", "CC BY 4.0"
SHOWN = SHORT  # characters of a data version in a digest or a tag; the whole value is in the profile of the dataset
NOTE = "mlflow.note.content"
COLUMNS = {"max_temp": "MaxTemp", "min_temp": "MinTemp", "rainy": "rainy"}  # as the file names them
SERIES = {"platelet_total": "D1 + D2", "platelet_emergency": "D1", "platelet_regular": "D2"}
POLICIES = {"once": "A", "checked": "S1", "adjusted": "S2", "scheduled": "B", "pool": "C"}  # the letters of the protocol
ON_VERSIONS = ("status", "role", "trigger", "data_through", "data_id")  # the rest is on the run
SUFFIXES = ("decisions", "evaluations", "nights", "comparisons")


def number(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def policy_of(ops: dict) -> str:
    return POLICIES[ops["policy"]["kind"]] if ops.get("policy") else "retraining"


def coverage_key(ctx) -> str:
    return f"live_coverage_{round(100 * (ctx.quantiles[-1] - ctx.quantiles[0]))}"


# --- the tags that every record has ---------------------------------------------------------------------------------
def _made_with(ctx, day) -> dict:
    """Commit, configuration and data of the night for `day`: from its stored rows when it is over, else those of now."""
    now, day = ctx.identity or {}, str(day)
    commit = now.get("git_head")
    found = {"commit": commit, "dirty": now.get("git_dirty") == "true", "config": now.get("config_sha256"), "sha256": now.get("data_sha256"),
             "version": (ctx.data_version or {}).get("dvc_md5") or now.get("data_sha256"), "image": os.environ.get("BLOODCAST_IMAGE_ID")}
    if rows := ctx.store.query("SELECT git_head, config_sha256 FROM forecasts WHERE target_date = ? AND role = 'champion'", (day,)):
        found["config"] = rows[0]["config_sha256"]
        if rows[0]["git_head"] != commit:
            image = [r.get("image_id") for r in ctx.store.get_state().get("releases", []) if r.get("commit") == rows[0]["git_head"]]
            found |= {"commit": rows[0]["git_head"], "dirty": False, "image": image[-1] if image else None}
    if rows := ctx.store.query("SELECT dvc_md5, file_sha256 FROM data_versions WHERE forecast_date = ?", (day,)):
        found |= {"sha256": rows[0]["file_sha256"], "version": rows[0]["dvc_md5"]}
    return found


def known_through(ctx, day) -> str | None:
    """The last day that had a number on the evening before `day`."""
    if ctx.source_rows is None:
        return None
    known = ctx.source_rows.index[ctx.source_rows.index < pd.Timestamp(day)]
    return str(known[-1].date()) if len(known) else None


def config_name(ctx, digest) -> str | None:
    if digest == (ctx.identity or {}).get("config_sha256"):
        return ctx.config_file
    return next((c["name"] for c in ctx.store.get_state().get("configurations", []) if c["sha256"] == digest), None)


def labels(ctx, run_type: str, day, *, version="", trigger="", outcome="", decision="") -> dict[str, str]:
    """The tag set of run_tags.py for one record about the night of `day`. Identities only, so also for private data."""
    made = _made_with(ctx, day)
    return common(
        run_type=run_type, series=ctx.target, registered_model=ctx.registry.name,
        model_version=version, trigger=trigger, outcome=outcome, decision_date=day, decision_id=decision, data_through=known_through(ctx, day),
        data_id=labelled(source_name(ctx.pcfg["source"]), made["version"]), data_sha256=made["sha256"],
        config_id=labelled(config_name(ctx, made["config"]) or "configuration", made["config"]), config_sha256=made["config"], config_file="see its runs" if run_type in ("inference", "alias") else "to be written",
        git_commit=f"{made['commit']}-dirty" if made["commit"] and made["dirty"] else made["commit"], release=release(made["commit"], made["image"]))


ABOUT = {
    "training": "Mỗi lượt là một lần huấn luyện một phiên bản. Vì sao huấn luyện và số phận của nó nằm ở decisions.",
    "evaluations": "Mỗi lượt là một lần kiểm tra trên những ngày đã qua, trước khi một mô hình được dùng. Thuộc về một lượt ở decisions.",
    "decisions": "Mỗi lượt là một quyết định trọn vẹn về một ứng viên. Các bước nằm ở evaluations và training, cùng decision_id.",
    "nights": "Mỗi lượt là một đêm: dữ liệu và phiên bản đã dùng. Từng dự báo nằm ở inference.",
    "comparisons": "Mỗi lượt là một mô hình trong một lần so sánh do cảnh báo. Kết luận nằm ở decisions.",
    "inference": "Không có lượt chạy, chỉ có trace: mỗi trace là một dự báo đã đưa ra. Mở tab Traces. Phiên bản đã dùng nằm ở training.",
    "production": "Mỗi lượt là một lần kiểm tra, một kết quả chạy thử, hoặc điểm từng ngày của một phiên bản. Kết luận nằm ở decisions.",
}


def system(ops: dict, when: bool = True) -> str:
    """Which system this server holds, said once here and not in the name or the tags of every run. `when`: also when its model
    changes, unless the text around it says so already."""
    role = "Production" if ops.get("tracking_role") == "production" else "Development"
    period = ops.get("simulation") or {}
    mode = (f" Lịch sử gồm từng đêm từ {period['start']} đến {period['end']}. Ngày trong tên và thẻ là ngày được dự báo; "
            "giờ MLflow ghi (cột Created) là lúc bản ghi được viết.") if (
        period.get("end") and os.environ.get("OPS_MODE") != "live") else ""
    return f"Hệ thống: {role}, chuỗi {ops['target_series']}.{f' Khi nào đổi mô hình: {changes_when(ops)}.' if when else ''}{mode}"


def label_experiments(ctx) -> None:
    """The same names and a description on the experiments. What changes from run to run says `see runs`; what is there
    already stays."""
    client, ops = ctx.registry.client, ctx.ops
    hide_empty_default(client)
    model = client.get_registered_model(ctx.registry.name)
    if "Hệ thống:" not in (model.description or "") and not model.tags:  # a public model gets a whole card (model_card)
        client.update_registered_model(ctx.registry.name, description=f"Dự báo nhu cầu của ngày mai. `@champion` là bản đang dùng.\n\n{system(ops)}")
    kinds = {
        experiment_name(ops, part): (part, kind) for part, kind in (
            ("training", "training"), ("evaluations", "evaluation"), ("decisions", "decision"), ("nights", "night"), ("comparisons", "comparison"),
            ("inference", "inference"), ("production", "gate, shadow, monitoring"))}
    period = ops.get("simulation") or {}
    for name, (part, kind) in kinds.items():
        experiment = client.get_experiment_by_name(name)
        if experiment is not None and (part == "training" or part in SUFFIXES):  # which columns to show: names only, so also for private data
            complete(client, experiment, {k: v for k, v in page(ops, part).items() if k.startswith("mlflow.") and k != NOTE})
        if experiment is not None and "release" not in experiment.tags:
            complete(client, experiment, {NOTE: f"{ABOUT[part]}\n\n{system(ops)}", **dict.fromkeys(common(**dict.fromkeys(EACH, "")), "see runs"), **{
                "run_type": kind, "series": ctx.target, "registered_model": ctx.registry.name,
                "decision_date": f"{period.get('start', '')} → {period.get('end', '')}" if period else "see runs"}})


# --- the data -------------------------------------------------------------------------------------------------------
def data_version(ctx) -> dict:
    """The version of the data this night uses: its DVC hash, or the hash of the file where nobody keeps versions."""
    return {"dvc_md5": ctx.data_version["dvc_md5"]} if ctx.data_version else {"sha256": ctx.identity["data_sha256"]}


def short(version: dict | None) -> str:
    return next(iter(version.values()))[:SHOWN] if version else "unknown"


def dataset(ctx, data, version: dict, context: str, first=None, last=None):
    """The days `first` to `last` of one version of the daily table, as an MLflow input.

    MLflow keeps one input per name and digest, so two parts of one file would become one. The digest is the version alone
    for the whole file, and `version_first_last` for a part."""
    import mlflow
    from mlflow.entities import Dataset, DatasetInput, InputTag

    units = data.demand.pivot(index="date", columns="series", values="y")
    table = pd.DataFrame({"demand": units[ctx.target], "D1": units.get("platelet_emergency"), "D2": units.get("platelet_regular")})
    table = table.join(data.exog.reindex(columns=list(COLUMNS)).rename(columns=COLUMNS), how="outer").sort_index().astype(float)
    whole = (table.index[0], table.index[-1])
    first, last = (pd.Timestamp(day if day is not None else end) for day, end in zip((first, last), whole))
    part = table.loc[first:last].rename_axis("date").reset_index()
    digest = short(version) if (first, last) == whole else f"{short(version)}_{first.date()}_{last.date()}"
    made = mlflow.data.from_pandas(part, source=ZENODO_SOURCE, name=DATASET, targets="demand", digest=digest).to_dict()
    made["profile"] = json.dumps({
        "num_rows": len(part), "first_day": str(first.date()), "last_day": str(last.date()),
        "days_without_demand": (last - first).days + 1 - int(part["demand"].notna().sum()), "unit": UNIT, **version})
    return DatasetInput(Dataset(**made), [InputTag("mlflow.data.context", context)])


def earlier_dataset(ctx, md5: str | None, context: str, first=None, last=None) -> list:
    """The dataset of a committed night, whose data may be older than what is loaded now. Empty if nobody has that version
    any more: a record that can never be made must not hold up the ones after it."""
    if md5 is None:
        return []
    if ctx.data_version and ctx.data_version["dvc_md5"] == md5:
        data = ctx.data
    else:
        kept = received._cached(received.folder(ctx.store.path) / ".dvc" / "cache", md5)
        if not kept.is_file():
            return []
        data = received.read(ctx.pcfg["source"], kept.read_bytes())
    return [dataset(ctx, data, {"dvc_md5": md5}, context, first, last)]


# --- the experiments ------------------------------------------------------------------------------------------------
def check(ops: dict) -> None:
    """`mlflow_experiments` may name and describe the experiments: {training|decisions|...: {name, description}}. The name
    of the training experiment is `experiment`."""
    for part, given in (ops.get("mlflow_experiments") or {}).items():
        if part not in ("training", *SUFFIXES) or not set(given) <= ({"description"} if part == "training" else {"name", "description"}):
            raise ValueError(f"mlflow_experiments.{part}: expected name and description of one of {', '.join(SUFFIXES)}, or a description of training")


def page(ops: dict, part: str) -> dict[str, str]:
    """Tags of a new experiment: what a run of it is, and the table view "Overview"."""
    policy, monitoring = ops.get("policy") or {}, ops["monitoring"]
    served = "served_" if ops.get("calibration") else ""
    stage, note, fields, widths = {
        "training": (
            "training", "Mỗi lượt là một lần huấn luyện cho hệ thống đang chạy.\n\nXem `trigger` để biết vì sao huấn luyện, "
            "`status` để biết bản đó đang ở đâu.",
            "tags.status tags.role tags.trigger tags.algorithm metrics.live_pinball metrics.live_mae metrics.live_coverage_80 "
            "metrics.live_days tags.data_through", {"status": 75, "role": 85, "trigger": 75, "algorithm": 140, "live_mae": 80, "live_coverage_80": 130, "data_through": 120}),
        "decisions": (
            "decision", "Mỗi lượt là một quyết định trọn vẹn: kiểm tra ứng viên, chạy thử song song, dùng hoặc loại.\n\n"
            "Các bước của nó nằm trong thí nghiệm huấn luyện và kiểm tra; lọc theo `decision_id` để thấy tất cả. "
            "Chênh lệch là ứng viên so với bản đang dùng, số âm là tốt hơn.",
            "tags.decision_date tags.model_version tags.outcome tags.trigger metrics.check_difference_pct metrics.trial_difference_pct "
            "metrics.trial_nights metrics.service_nights tags.in_service params.compared_with",
            {"decision_date": 110, "outcome": 210, "check_difference_pct": 160, "trial_difference_pct": 150, "in_service": 190}),
        "evaluations": (
            "validation", "Mỗi lượt là một lần kiểm tra trên những ngày đã qua, trước khi một mô hình được dùng.",
            "tags.algorithm metrics.pinball metrics.days params.evaluation_start", {"algorithm": 145, "evaluation_start": 130}),
        "nights": (
            "nightly forecast", "Mỗi lượt là một đêm: dữ liệu đã nhận, bản mô hình đã dùng và dự báo đã đưa ra.",
            f"tags.model_version tags.data_problem metrics.champion_forecast metrics.champion_{served}lower metrics.champion_{served}upper",
            {f"champion_{served}{side}": 172 for side in ("lower", "upper")} | {"champion_forecast": 135, "model_version": 105, "data_problem": 95}),
        "comparisons": (
            "model comparison",
            f"So sánh các mô hình khi có cảnh báo.\n\nKhi có {monitoring['rules'].get('upper_misses')} trong {monitoring['window_days']} ngày vượt mức cao, "
            f"{in_words(len(policy.get('models', ())))} mô hình được chấm trên đúng {policy.get('comparison_days')} ngày gần nhất. Mỗi lần so có một "
            f"khung nhìn riêng mang ngày của nó.\n\n`better_than_in_use` = pinball thấp hơn mô hình đang dùng; số âm là kém hơn. "
            f"{policy.get('comparison_days')} ngày là ngắn, và kết quả sát nhau không chứng minh mô hình nào thắng"
            + (", nên mô hình được đề xuất chỉ chạy thử song song, chưa được thay." if policy.get("shadow_days") else "."),
            "tags.comparison tags.decision metrics.better_than_in_use metrics.pinball params.first_day params.last_day", {"better_than_in_use": 150}),
    }[part]
    given = (ops.get("mlflow_experiments") or {}).get(part) or {}
    return {NOTE: given.get("description") or f"{note}\n\n{system(ops)}", "stage": stage, "target": ops["target_series"],
            **saved_view("overview", "Overview", fields, widths={f.split(".")[1]: 90 for f in fields.split()} | widths,
                         **({"order": "tags.`decision_date`", "ascending": False, "search_filter": f"{FINISHED} AND tags.run_type = 'decision'"} if part == "decisions" else {}))}


def complete(client, experiment, wanted: dict) -> None:
    """Add what an experiment lacks. What somebody wrote there stays."""
    for key, value in wanted.items():
        if key not in experiment.tags:
            client.set_experiment_tag(experiment.experiment_id, key, value)


def hide_empty_default(client) -> None:
    """MLflow makes an experiment "Default" by itself. One that never held a run is put in the bin, from which it can be
    restored; one with any run, deleted ones included, stays. Only tidiness, so a refusal is not tried again."""
    from mlflow.entities import ViewType
    from mlflow.exceptions import MlflowException

    with suppress(MlflowException):
        default = client.get_experiment("0")
        if default.name == "Default" and default.lifecycle_stage == "active" and not client.search_runs(["0"], run_view_type=ViewType.ALL, max_results=1):
            client.delete_experiment("0")


# --- the registered model -------------------------------------------------------------------------------------------
def changes_when(ops: dict) -> str:
    """When the model in use changes, as the configuration has it."""
    policy, monitoring = ops.get("policy"), ops["monitoring"]
    asks = "mỗi đêm hệ thống xem dữ liệu trước và dừng lại để hỏi người nếu thiếu số hoặc có số bất thường"
    interval = f"khoảng dự báo được chỉnh mỗi đêm theo sai số của {ops['calibration']['window_days']} ngày gần nhất" if ops.get("calibration") else ""
    if policy is None:
        old = ops["retraining"]
        when = [f"mỗi {old['schedule_days']} ngày"] * (old.get("schedule_days") is not None) + ["khi có cảnh báo"] * bool(old.get("trigger_rules"))
        return (f"huấn luyện lại {' hoặc '.join(when)}; " if when else "") + (
            f"vòng kiểm tra cho phép pinball trung bình cao hơn bản đang dùng tối đa {100 * old['gate']['tolerance']:g} %. "
            f"Bản mới còn phải chạy song song {old['shadow_days']} ngày không kém bản đang dùng rồi mới thay")
    if policy["kind"] == "once":
        return "không bao giờ, bản đầu tiên được dùng mãi"
    if policy["kind"] in ("checked", "adjusted"):
        return "; ".join(filter(None, ["không bao giờ, bản đầu tiên được dùng mãi", asks, interval]))
    text = f"huấn luyện lại mỗi {policy['cadence_days']} ngày"
    if gate := policy.get("refit_gate"):
        text += f" (giữ bản trước nếu hai bản dự báo {gate['window_days']} ngày gần nhất khác nhau trung bình quá {number(gate['tolerance'])} {BAGS})"
    if policy["kind"] == "pool":
        margin = f" ít nhất {policy['margin_percent']:g}%" if policy["margin_percent"] else ""
        text += (f"; khi {monitoring['rules']['upper_misses']} trong {monitoring['window_days']} ngày vượt mức cao thì so {in_words(len(policy['models']))} mô hình, "
                 + (f"chạy song song {policy['shadow_days']} ngày rồi mới thay nếu tốt hơn{margin}" if policy["shadow_days"] else "và thay ngay nếu có mô hình tốt hơn"))
    else:
        text += ", bản mới được dùng ngay"
    return text


def chosen_because(ops: dict) -> str:
    """Why the model in use is this one. The workbench tells the same story (configs/public/mlflow_pages.yaml, `production`)."""
    bench = os.environ.get("BLOODCAST_MLFLOW_DEV_URL", "").strip().rstrip("/")
    place = "Thử nghiệm, trang models"
    if bench.startswith(("http://", "https://")):
        place = f"[{place}]({bench}/#/experiments?workflowType=machine_learning)"
    kind = algorithm(ops["model"]["kind"], ops["model"].get("name"))
    if (ops.get("policy") or {}).get("kind") == "pool":
        why_ = (f"{model_name(kind)} là mô hình khởi đầu, vì có sai số thấp nhất khi so trên năm 2018, dù chưa phân biệt được với phần lớn các mô hình còn lại. "
                f"Vì vậy cả {in_words(len(ops['policy']['models']))} loại được giữ để so khi có cảnh báo, và bản đang dùng có thể là một loại khác. Trên năm 2019, một năm đã xem trước, "
                "cách này sai ít hơn thiết kế trước (chỉ dùng Ridge), nhưng chưa phân biệt được với các cách vận hành đơn giản hơn; báo cáo ngày 26/12/2026 khuyên dùng một cách đơn giản hơn")
    else:
        why_ = f"{model_name(kind)} là mô hình khởi đầu trong cấu hình của hệ thống này. Bảy loại mô hình và trung bình 7 ngày đã được so trên năm 2018"
    return f"{why_}. Bảng so sánh: {place}; lập luận: `docs/so-can-cu.md`"


def model_card(ops: dict, source: dict) -> str:
    low, _, high = ops["quantiles"]
    challenger = " `@challenger` là bản đang chạy thử song song." if policy_of(ops) in ("C", "retraining") else ""
    since = f" từ {pd.Timestamp(source['start_date']).year}" if source.get("start_date") else ""
    return f"""**Dự báo nhu cầu tiểu cầu của ngày mai** (trước một ngày) cho một bệnh viện: số giữa, mức thấp và mức cao.

- **Dùng để:** tham khảo khi lập kế hoạch cho ngày hôm sau.
- **Không dùng để:** quyết định số túi cần đặt; dự báo cho bệnh viện khác khi chưa huấn luyện lại.
- **Học từ:** nhu cầu thật mỗi ngày{since}, Zenodo 14651033, {LICENCE}. Nhu cầu = {SERIES[ops['target_series']]}.
- **Thay đổi khi nào:** {changes_when(ops)}.
- **Vì sao mô hình này:** {chosen_because(ops)}.
- **Giới hạn:** một bệnh viện; mục tiêu {100 * (high - low):.0f}% số ngày nằm trong khoảng là mức mong muốn, không phải cam kết.

`@champion` là bản đang dùng.{challenger}

{system(ops, when=False)}"""


def describe_model(ctx) -> None:
    client, name = ctx.registry.client, ctx.registry.name
    model, card = client.get_registered_model(name), model_card(ctx.ops, ctx.pcfg["source"])
    if model.description != card:
        client.update_registered_model(name, description=card)
    for key, value in {
        "target": f"platelet demand ({SERIES[ctx.target]})", "unit": UNIT, "horizon": "1 day",
        "quantiles": ", ".join(f"{q:g}" for q in ctx.quantiles), "policy": policy_of(ctx.ops), "data_licence": LICENCE,
    }.items():
        if model.tags.get(key) != value:
            client.set_registered_model_tag(name, key, value)


# --- the versions ---------------------------------------------------------------------------------------------------
_learned: dict[str, dict] = {}  # run id -> parameters, which never change


def _params(client, run_id: str) -> dict:
    if run_id not in _learned:
        _learned[run_id] = client.get_run(run_id).data.params
    return _learned[run_id]


def trigger(reason: str) -> str:
    kind = reason.partition(":")[0]
    return {"calendar": "schedule", "schedule": "schedule", "alert": "alert", "initial": "initial"}.get(kind, "manual")


def _why(ops: dict, reason: str) -> str:
    policy = ops.get("policy")
    every = policy.get("cadence_days") if policy else ops["retraining"].get("schedule_days")
    return {
        "initial": "Bản đầu tiên", "schedule": f"Huấn luyện lại theo lịch {every} ngày", "manual": "Người vận hành đề xuất",
        "alert": "Được đề xuất sau cảnh báo" + (
            f": {ops['monitoring']['rules']['upper_misses']} trong {ops['monitoring']['window_days']} ngày vượt mức cao" if reason == "alert:upper_misses" else ""),
    }[trigger(reason)]


def _training(ctx, version: str) -> dict:
    """The `train` event of a version; empty for one of a night that was lost."""
    found = ctx.store.query("SELECT date, details FROM model_events WHERE event = 'train' AND model_version = ? ORDER BY rowid LIMIT 1", (version,))
    return {"date": found[0]["date"], **json.loads(found[0]["details"])} if found else {}


def _results(ctx, status: str, promoted: bool, live: dict, refit: bool) -> str:
    """`refit`: it took the place of another version during a shadow, whose days so far count for the model."""
    n, loss, needed = int(live.get("live_days", 0)), live.get("live_pinball"), ctx.store.get_state().get("shadow_days")
    other = live.get("live_pinball_of_model_in_use")
    if other is None:
        if not n:
            return "Chưa có ngày nào chấm được trong thời gian dùng." if promoted else ""
        said = [f"pinball {number(loss)}"] if loss is not None else []
        if "live_mae" in live:
            said.append(f"MAE {number(live['live_mae'])} {BAGS}")
        if (inside := live.get(coverage_key(ctx))) is not None:
            said.append(f"{100 * inside:.0f}% số ngày nằm trong khoảng")
        return f"Kết quả trong thời gian dùng, {n} ngày đã có số thật: {', '.join(said)}."
    both = " (tính cả những ngày của bản trước, cùng mô hình)" if refit and status != "replaced" else ""
    text = f"Kết quả khi chạy song song, {n} ngày{both}: pinball {number(loss)}, bản đang dùng {number(other)}."
    return text + {"shadow": f" Cần đủ {needed} ngày mới quyết định.", "rejected": " Không được đưa vào dùng.",
                   "replaced": " Được thay bằng bản huấn luyện lại của cùng mô hình."}.get(status, "")


def _too_far(d: dict) -> str:
    return f"trong {d['window_days']} ngày trước đó, dự báo của nó khác bản trước trung bình {number(d['distance'])} {BAGS}, quá mức cho phép {number(d['tolerance'])}"


def describe_version(ctx, version: str, run_id: str, status: str, live: dict, decision: dict) -> dict[str, str]:
    """Write what became of a version, on its model version. Returns the tags for its run.

    `status`: in use | shadow | replaced | rejected. `live`: its metrics of the days in use or in shadow. `decision`: the last
    event that promoted or rejected it, with its details."""
    from . import explained, registry  # it uses the words of this module

    client, name = ctx.registry.client, ctx.registry.name
    stored, params, trained = client.get_model_version(name, version), _params(client, run_id), _training(ctx, version)
    reason = trained.get("reason") or params.get("reason", "")
    blocked, switched = decision.get("event") == "refit_blocked", decision.get("event") == "promote"
    refused = blocked or decision.get("event") == "refit_invalid"
    promoted = switched or (bool(trained) and not refused and "challenger" not in trained.get("role", "challenger"))
    replaced = None if refused else decision.get("replaced") if switched and decision.get("replaced") else trained.get("replaced")
    tags = {"status": status, "role": "champion" if promoted else "challenger", "trigger": trigger(reason), "data_through": params["train_end"],
            "data_id": labelled(source_name(ctx.pcfg["source"]), params.get("data_dvc_md5") or params.get("data_sha256")) or "not recorded"}
    text = f"{_why(ctx.ops, reason)}. Học dữ liệu từ {params['train_start']} đến {params['train_end']} ({params['n_train']} ngày)."
    if params.get("evaluation"):
        text += (" Ngày kiểm tra có thể trùng với ngày học của bản này. Mỗi đợt kiểm tra dùng một mô hình riêng, "
                 "chỉ học từ dữ liệu trước đợt đó. Bản này được huấn luyện sau khi kiểm tra.")
    if params.get("evaluation") == "quality_gate":
        text += f" Vòng kiểm tra cho phép pinball trung bình cao hơn bản đang dùng tối đa {100 * ctx.ops['retraining']['gate']['tolerance']:g} %."
    if switched and replaced:
        text += f" Thay bản {replaced} từ ngày {decision['date']}."
    elif replaced:
        text += f" Thay bản {'' if promoted else 'chạy thử '}{replaced}."
    if not trained:
        text += " Đêm huấn luyện bản này bị dừng giữa chừng, nên bản này không bao giờ được dùng."
    elif blocked:
        text += f" Không được dùng: {_too_far(decision)}. Bản {decision['kept']} được giữ đến lần huấn luyện lại sau."
    elif refused:
        text += " Không được dùng, vì dự báo đầu tiên của nó không hợp lệ."
    text = "\n\n".join(filter(None, [text, _results(ctx, status, promoted, live, bool(replaced) and not promoted)]))
    runs = ctx.store.get_state().get("runs", {})
    known, old = (runs.get(str(v), {}).get("learned") for v in (version, replaced or decision.get("kept") or trained.get("replaced") or params.get("champion_version")))
    formula = f"{known['anchor']} + intercept + tổng (hệ số × đầu vào)" if known and known.get("anchor") else "intercept + tổng (hệ số × đầu vào)"
    learned = f"\n\nĐã học: {registry.in_words(known, old, vietnamese=True)}. Dự báo = {formula}, {'mỗi mức một đường riêng' if known.get('lines') else 'rồi cộng phân vị sai số cũ'}." if known else ""
    on_run = {**tags, NOTE: explained.noted(ctx, text + learned, params.get("config_sha256"), trained.get("date") or params.get("as_of")), **({"replaces_version": replaced} if replaced else {})}
    if "status" not in stored.tags:  # the first time
        model = algorithm(params["model_kind"], trained.get("model"))
        on_run |= {"stage": "training", **model_tags(model)}
        describe_model(ctx)
        complete(client, client.get_experiment_by_name(ctx.ops["experiment"]), page(ctx.ops, "training"))
        hide_empty_default(client)
    if stored.description != text + learned:
        client.update_model_version(name, version, description=text + learned)
    # `status` comes last: as long as it is missing, all of this is written again.
    for key in reversed(ON_VERSIONS):
        if stored.tags.get(key) != tags[key]:
            client.set_model_version_tag(name, version, key, tags[key])
    return on_run


# --- the nights and the decisions -----------------------------------------------------------------------------------
def night(ctx, row: dict, recipe: dict) -> tuple[dict, list]:
    """Tags and dataset of the run of one night. `row`: its line in data_versions."""
    day = pd.Timestamp(row["forecast_date"])
    problem = recipe["observed_day_missing"] or any(json.loads(row[f"{k}_days"]) for k in ("late", "changed", "removed"))
    tags = {"stage": "nightly forecast", "model_version": recipe["models"]["champion"]["version"],
            "month": f"{day:%Y-%m}", "data_problem": "yes" if problem else "none",
            NOTE: f"**Đêm trước ngày {day.date()}.** Dữ liệu đến {row['last_data_date']}. Để làm lại đêm này, chạy `tools/restore_night.py` với mã của lượt này."}
    last = min(pd.Timestamp(row["last_data_date"]), day - pd.Timedelta(days=1))
    return tags, earlier_dataset(ctx, row["dvc_md5"], "inference", last=None if last == pd.Timestamp(row["last_data_date"]) else last)


def _decision_text(ctx, event: str, d: dict, version: str, old: str, new: str) -> str:
    policy, window = ctx.ops["policy"], ctx.ops["monitoring"]["window_days"]
    if event == "refit_invalid":
        return f"**Không dùng bản {version} ({new}).** Dự báo đầu tiên của bản vừa huấn luyện không hợp lệ, nên bản trước được giữ lại."
    if event == "refit_blocked":
        return f"**Không dùng bản {version} ({new}).** Bản vừa huấn luyện bị giữ lại: {_too_far(d)}. Bản {d['kept']} được giữ đến lần huấn luyện lại sau."
    if event in ("promote", "reject"):
        title = f"**Thay {old} bằng {new}.**" if event == "promote" else f"**Giữ {old}, không dùng {new}.**"
        if "challenger_pinball" not in d:
            return f"{title} Chính sách này không có thời gian chạy song song."
        margin = f" Chỉ thay nếu tốt hơn ít nhất {d['margin_percent']:g}%." if d["margin_percent"] else ""
        return (f"{title} Sau {d['shadow_days']} ngày chạy song song, {new} có pinball {number(d['challenger_pinball'])}, "
                f"mô hình đang dùng {number(d['champion_pinball'])}.{margin}")
    title = {"comparison": f"**So {in_words(len(d['scores']))} mô hình.**",
             "proposal": f"**Bắt đầu chạy song song {new}.**" if policy["shadow_days"] else f"**Đề xuất thay ngay bằng {new}.**"}[event]
    better = event == "proposal" or d["decision"].startswith("propose")
    then = ("Không mô hình nào tốt hơn, nên giữ mô hình đang dùng." if not better else f"Vì vậy {new} được đề xuất." if event == "comparison"
            else f"Sau {policy['shadow_days']} ngày mới quyết định có thay hay không." if policy["shadow_days"] else "")
    return (f"{title} Cảnh báo mở ngày {d['alert_since']}: {d['misses']:g} trong {window} ngày vượt mức cao.\n\n"
            f"Trên {d['first_day']} – {d['last_day']}, {new} có pinball {number(d['scores'][new])}, mô hình đang dùng ({old}) {number(d['scores'][old])}. {then}").rstrip()


def decision(ctx, row: dict, d: dict) -> tuple[str, dict, dict, list]:
    """(run name, tags, metrics, dataset) of one committed decision. `d`: its details, from which what is said here is taken out."""
    event, day, policy = row["event"], pd.Timestamp(row["date"]), ctx.ops["policy"]
    scores, old = d.get("scores", {}), d.get("active_model") or d["model"]
    others = {m: v for m, v in scores.items() if m != old}
    # The first of the lowest, as the policy takes it; what it proposed stands in `decision`.
    new = d["decision"].removeprefix("propose ") if event == "comparison" and d["decision"].startswith("propose ") else (
        min(others, key=others.get) if event == "comparison" and others else d["model"])
    outcome = {
        "comparison": f"{new} proposed" if d["decision"].startswith("propose") else "no better model",
        "proposal": "shadow started" if policy.get("shadow_days") else "switch proposed",
        "promote": "model replaced", "reject": "model kept", "refit_invalid": "version not used", "refit_blocked": "version not used"}[event]
    reason = _training(ctx, row["model_version"]).get("reason", "") if event in ("refit_invalid", "refit_blocked") else "alert"
    tags = {"stage": "decision", "decision_type": event, "trigger": trigger(reason), "outcome": outcome, "model_in_use": old, "candidate": new,
            NOTE: _decision_text(ctx, event, d, row["model_version"], old, new)}
    metrics = {}
    if new in scores and old in scores:
        metrics = {"pinball_in_use": scores[old], "pinball_candidate": scores[new]}
    elif "challenger_pinball" in d:
        metrics = {"pinball_in_use": d["champion_pinball"], "pinball_candidate": d["challenger_pinball"]}
    first, last = d.get("first_day") or d.get("shadow_start"), d.get("last_day") or str((day - pd.Timedelta(days=1)).date())
    inputs = earlier_dataset(ctx, d.get("data_dvc_md5"), "evaluation", first, last) if first else []
    for said in ("model", "active_model", "decision", "scores", "champion_pinball", "challenger_pinball"):
        d.pop(said, None)
    name = {"comparison": f"compare {len(scores)} models", "proposal": f"propose {new}", "promote": f"switch to {new}",
            "reject": f"keep {old}", "refit_invalid": f"refuse a refit of {new}", "refit_blocked": f"block a refit of {new}"}[event]
    return f"{row['date']} · {event} · {shown_version(row['model_version'])} · {name}", tags, metrics, inputs


def compared_models(ctx, experiment_id: str, key: str, row: dict, d: dict, tags: dict, inputs: list, decision: str = "") -> None:
    """One run per model of a comparison that an alert opened, and a chart view of its own. `key`: names the decision."""
    client, scores, old = ctx.registry.client, d["scores"], d["active_model"]
    better = d["decision"].startswith("propose")
    write_compared_models(client, experiment_id, {
        model: ({"pinball": loss, "better_than_in_use": scores[old] - loss},
                {"decision": "in use" if model == old else "proposed" if better and model == tags["candidate"] else "not chosen",
                 "stage": "model comparison",
                 **labels(ctx, "comparison", row["date"], trigger="alert", decision=decision,
                          outcome="in use" if model == old else "proposed" if better and model == tags["candidate"] else "not chosen")})
        for model, loss in scores.items()
    }, tags={"comparison": row["date"], HIDDEN + "policy_event": key}, name=lambda model, own: f"{row['date']} · comparison · {model_name(model)} · {own['outcome']}",
        params={"first_day": d["first_day"], "last_day": d["last_day"], "evaluated_days": ctx.ops["policy"]["comparison_days"]}, datasets=inputs)
    day = pd.Timestamp(row["date"])
    for tag, value in saved_view(
        f"compare-{row['date']}", f"{COMPARED} {day:%d/%m/%Y}", "tags.decision metrics.better_than_in_use metrics.pinball", order="pinball",
        search_filter=f"tags.`{HIDDEN}policy_event` = '{key}'",
        sections=(("Mô hình nào tốt hơn mô hình đang dùng?", (
            _bar("better_than_in_use", "Tốt hơn mô hình đang dùng (pinball)"),
            _bar("pinball", f"Pinball, {ctx.ops['policy']['comparison_days']} ngày"))),),
    ).items():
        client.set_experiment_tag(experiment_id, tag, value)
