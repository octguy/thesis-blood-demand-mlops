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
from ..run_tags import (  # noqa: F401 - names for the callers
    DAY, HIDDEN, IN_SERVICE, JOB, ON_TRIAL, REJECTED, REPLACED, SHORT, TRACE_BASE, UNKNOWN, common, experiment_name, labelled, release, run_name, source_name,
    version as shown_version, why,
    rule_words,
)
from ..reliability import said, whole_bags
from . import received

DATASET, UNIT, BAGS, LICENCE = "platelet_demand_daily", "bags", "túi", "CC BY 4.0"
SHOWN = SHORT  # characters of a data version in a digest or a tag; the whole value is in the profile of the dataset
NOTE = "mlflow.note.content"
COLUMNS = {"max_temp": "MaxTemp", "min_temp": "MinTemp", "rainy": "rainy"}  # as the file names them
SERIES = {"platelet_total": "D1 + D2", "platelet_emergency": "D1", "platelet_regular": "D2"}
POLICIES = {"once": "A", "checked": "S1", "adjusted": "S2", "scheduled": "B", "pool": "C"}  # the letters of the protocol
ON_VERSIONS = ("outcome", "trigger", "data_id")  # the rest is on the run
# Only on the version, so that the list of versions says which one served on a day. The last day it learned from has a name of its
# own: a decision names the same data with a later day, up to which the candidates were compared.
OF_SERVICE = ("model_kind", "in_service", "learned_through")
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
    found = {"commit": commit, "dirty": now.get("git_dirty", "unknown"), "config": now.get("config_sha256"), "sha256": now.get("data_sha256"),
             "version": (ctx.data_version or {}).get("dvc_md5") or now.get("data_sha256"), "image": os.environ.get("BLOODCAST_IMAGE_ID")}
    if rows := ctx.store.query("SELECT git_head, config_sha256 FROM forecasts WHERE target_date = ? AND role = 'champion'", (day,)):
        found["config"] = rows[0]["config_sha256"]
        if rows[0]["git_head"] != commit:
            image = [r.get("image_id") for r in ctx.store.get_state().get("releases", []) if r.get("commit") == rows[0]["git_head"]]
            found |= {"commit": rows[0]["git_head"], "dirty": "unknown", "image": image[-1] if image else None}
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


def labels(ctx, run_type: str, day, *, trigger="", outcome="", decision="") -> dict[str, str]:
    """The tags of run_tags.py for one run about the night of `day`, and who made it. Identities only, so also for private data."""
    made = _made_with(ctx, day)
    commit = made["commit"] or ""
    return {**JOB, "config_file": "to be written", **({"mlflow.source.git.commit": commit} if commit else {}), **common(
        run_type=run_type, series=ctx.target, registered_model=ctx.registry.name, trigger=trigger, outcome=outcome, decision_id=decision,
        data_through=known_through(ctx, day), data_id=labelled(source_name(ctx.pcfg["source"]), made["version"]),
        config_id=labelled(config_name(ctx, made["config"]) or "configuration", made["config"]), release=release(made["commit"], made["image"]))}


def fixed(ctx, day) -> dict[str, str]:
    """The parameters every run has (run_tags.FIXED), as of the night that made it."""
    made = _made_with(ctx, day)
    return {DAY: str(day), "data_sha256": str(made["sha256"] or UNKNOWN), "config_sha256": str(made["config"] or UNKNOWN),
            "git_head": made["commit"] or UNKNOWN, "git_dirty": made["dirty"]}


def on_trace(ctx, day, version: str, role: str, decision: str) -> dict[str, str]:
    """All facts of one forecast, on its trace. `night_run` follows when the night has its run (ops/daily.py)."""
    facts = {**labels(ctx, "", day, decision=decision), **fixed(ctx, day)}
    return {**{k: facts[k] for k in TRACE_BASE},
            "target_date": str(day), "model_version": version, "role": role, "flow_run_id": ctx.flow_run_id or "none"}


ABOUT = {  # one line an experiment: what one entry is. When the model changes is said once, on the registered model.
    "training": "Mỗi lượt là một lần huấn luyện một phiên bản.",
    "evaluations": "Mỗi lượt là một lần kiểm tra ứng viên trên những ngày đã qua.",
    "decisions": "Mỗi lượt là một quyết định về mô hình, từ lúc kiểm tra ứng viên đến khi dùng hoặc loại.",
    "nights": "Mỗi lượt là một đêm: dữ liệu và phiên bản đã dùng, dự báo đã đưa ra.",
    "comparisons": "Mỗi lượt là một mô hình trong một lần so sánh do cảnh báo.",
    "inference": "Mỗi trace là một dự báo.",
    "horizons": "Mỗi lượt là một lần huấn luyện mô hình dự báo tổng nhiều ngày tới.",
    "production": "Mỗi lượt là điểm từng ngày của một phiên bản trong một thời gian dùng.",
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
    """What one entry of each experiment is, and the columns of its list. What is there already stays."""
    client, ops = ctx.registry.client, ctx.ops
    hide_empty_default(client)
    model = client.get_registered_model(ctx.registry.name)
    if "Hệ thống:" not in (model.description or "") and not model.tags:  # a public model gets a whole card (model_card)
        client.update_registered_model(ctx.registry.name, description=f"Dự báo nhu cầu của ngày mai. `@champion` là bản đang dùng.\n\n{system(ops)}")
    for part, about in ABOUT.items():
        experiment = client.get_experiment_by_name(experiment_name(ops, part))
        if experiment is None:
            continue
        # Which columns to show: names only, so also for private data.
        columns = {k: v for k, v in page(ops, part).items() if k.startswith("mlflow.") and k != NOTE} if part == "training" or part in SUFFIXES else {}
        complete(client, experiment, {NOTE: about, "series": ctx.target, "registered_model": ctx.registry.name, **columns})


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


def inputs(ctx, md5, context):
    """Use the night’s DVC snapshot where available, otherwise the public source file."""
    if md5 and len(md5) == 32:
        return earlier_dataset(ctx, md5, context)
    return [dataset(ctx, ctx.data, data_version(ctx), context)] if not ctx.data_version else []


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
    served = "served_" if ops.get("calibration") else ""
    fields, widths = {
        "training": ("params.day metrics.version tags.outcome tags.trigger params.model_kind metrics.nights_served metrics.nights_with_real_number "
                     "metrics.live_pinball metrics.live_mae metrics.live_coverage_80 metrics.trial_nights_with_real_number metrics.trial_pinball", {"model_kind": 140, "nights_with_real_number": 190, "live_coverage_80": 130}),
        "decisions": ("params.day metrics.version tags.outcome tags.in_service tags.trigger params.model_kind params.compared_with metrics.check_difference_pct metrics.trial_difference_pct "
                      "metrics.trial_nights_with_real_number metrics.nights_served", {"outcome": 110, "trigger": 150, "model_kind": 140, "check_difference_pct": 160, "trial_difference_pct": 150, "in_service": 190}),
        "evaluations": ("params.day metrics.version tags.outcome params.model_kind metrics.pinball metrics.champion_pinball metrics.days params.evaluation_start", {"model_kind": 140, "champion_pinball": 140, "evaluation_start": 130}),
        "nights": (f"params.day metrics.version metrics.champion_forecast metrics.champion_{served}lower metrics.champion_{served}upper tags.data_problem",
                   {f"champion_{served}{side}": 172 for side in ("lower", "upper")} | {"champion_forecast": 135, "data_problem": 95}),
        "comparisons": ("params.day metrics.version params.model_kind tags.outcome metrics.better_than_in_use metrics.pinball params.first_day params.last_day", {"model_kind": 140, "outcome": 110, "better_than_in_use": 150}),
    }[part]
    given = (ops.get("mlflow_experiments") or {}).get(part) or {}
    return {NOTE: given.get("description") or ABOUT[part],
            **saved_view("overview", "Overview", fields, widths={f.split(".")[1]: 90 for f in fields.split()} | widths, order="params.`day`", ascending=False,
                         search_filter="attributes.status != 'FAILED' AND tags.run_type = 'decision'" if part == "decisions" else FINISHED)}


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
    if tuned := policy.get("finetune"):
        text = f"cập nhật mỗi {policy['cadence_days']} ngày: " + ", ".join(f"{model_name(algorithm((policy.get('models') or {k: ops['model']})[k]['kind'], k))} được tinh chỉnh (giữ các cây cũ, thêm {n} cây cho mỗi mức, học từ những ngày mới)" for k, n in tuned.items())
        if set(tuned) != set(policy.get("models") or tuned):
            text += ", các mô hình khác học lại từ đầu"
    if gate := policy.get("refit_gate"):
        text += f" (giữ bản trước nếu hai bản dự báo {gate['window_days']} ngày gần nhất khác nhau trung bình quá {number(gate['tolerance'])} {BAGS})"
    if policy.get("life_cycle"):
        n = policy["life_cycle"]["periods"]
        text += f" (bản mới chỉ được dùng nếu dự báo tốt hơn trên {n} ngày mà cả hai bản chưa học)"
        if policy["kind"] == "pool":
            text += (f"; khi nhiều ngày vượt mức cao, sai số cao hoặc sai số còn phụ thuộc vào một nhóm đặc trưng thì cập nhật trước, qua cùng điều kiện đó; nếu cập nhật không đủ thì mới so "
                     f"{in_words(len(policy['models']))} mô hình, chạy song song {n} ngày rồi mới thay nếu tốt hơn")
    elif policy["kind"] == "pool":
        margin = f" ít nhất {policy['margin_percent']:g}%" if policy["margin_percent"] else ""
        text += (f"; khi {monitoring['rules']['upper_misses']} trong {monitoring['window_days']} ngày vượt mức cao thì so {in_words(len(policy['models']))} mô hình, "
                 + (f"chạy song song {policy['shadow_days']} ngày rồi mới thay nếu tốt hơn{margin}" if policy["shadow_days"] else "và thay ngay nếu có mô hình tốt hơn"))
    else:
        text += ", bản mới được dùng ngay"
    return text


def chosen_because(ops: dict) -> str:
    """Why the model in use is this one. The workbench tells the same story (configs/public/mlflow_pages.yaml, `production`)."""
    bench = os.environ.get("BLOODCAST_MLFLOW_DEV_URL", "").strip().rstrip("/")
    where = [f"Bảng so sánh: [Thử nghiệm, trang models]({bench}/#/experiments?workflowType=machine_learning)"] if bench.startswith(("http://", "https://")) else []
    where.append("lập luận: [docs/so-can-cu.md](https://github.com/octguy/thesis-blood-demand-mlops/blob/main/docs/so-can-cu.md)")
    kind = algorithm(ops["model"]["kind"], ops["model"].get("name"))
    if (ops.get("policy") or {}).get("starting_model"):
        auto = ops["policy"]["starting_model"] == "auto"
        why_ = f"{model_name(kind)} là mô hình khởi đầu, " + (f"do hệ thống tự chọn: sai số thấp nhất trong {in_words(len(ops['policy']['models']))} mô hình trên {ops['policy']['starting_days']} ngày trước ngày vận hành đầu tiên"
                                                              if auto else "do người vận hành ghi trong cấu hình")
    elif (ops.get("policy") or {}).get("kind") == "pool":
        why_ = (f"{model_name(kind)} là mô hình khởi đầu, vì có sai số thấp nhất khi so trên năm 2018, dù chưa phân biệt được với phần lớn các mô hình còn lại. "
                f"Vì vậy cả {in_words(len(ops['policy']['models']))} loại được giữ để so khi có cảnh báo, và bản đang dùng có thể là một loại khác. Trên năm 2019, một năm đã xem trước, "
                "cách này sai ít hơn thiết kế trước (chỉ dùng Ridge), nhưng chưa phân biệt được với các cách vận hành đơn giản hơn; báo cáo của nghiên cứu khuyên dùng một cách đơn giản hơn")
    else:
        why_ = f"{model_name(kind)} là mô hình khởi đầu trong cấu hình của hệ thống này. Bảy loại mô hình và trung bình 7 ngày đã được so trên năm 2018"
    text = "; ".join(where)
    return f"{why_}. {text[0].upper()}{text[1:]}"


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
    return {"calendar": "schedule", "schedule": "schedule", "alert": "alert", "initial": "initial", "change": "feature change"}.get(kind, "manual")


def _why(ops: dict, reason: str) -> str:
    policy = ops.get("policy")
    every = policy.get("cadence_days") if policy else ops["retraining"].get("schedule_days")
    return {
        "initial": "Bản đầu tiên", "schedule": f"{'Cập nhật' if (policy or {}).get('finetune') else 'Huấn luyện lại'} theo lịch {every} ngày", "manual": "Người vận hành đề xuất",
        "feature change": f"Cập nhật vì {rule_words(reason.partition(':')[2], 1)}" + ("" if reason.endswith("error_rise") else " thay đổi"),
        "alert": "Được đề xuất sau cảnh báo" + (
            f": {ops['monitoring']['rules']['upper_misses']} trong {ops['monitoring']['window_days']} ngày vượt mức cao" if reason == "alert:upper_misses" else ""),
    }[trigger(reason)]


def _training(ctx, version: str) -> dict:
    """The `train` event of a version; empty for one of a night that was lost."""
    found = ctx.store.query("SELECT date, details FROM model_events WHERE event = 'train' AND model_version = ? ORDER BY rowid LIMIT 1", (version,))
    return {"date": found[0]["date"], **json.loads(found[0]["details"])} if found else {}


def _results(ctx, status: str, promoted: bool, live: dict, refit: bool) -> str:
    """`refit`: it took the place of another version during a shadow, whose days so far count for the model."""
    n, loss, needed = int(live.get("nights_with_real_number", 0)), live.get("live_pinball"), ctx.store.get_state().get("shadow_days")
    served = int(live.get("nights_served", n))
    other = live.get("trial_champion_pinball") if not served and not promoted else None
    if other is None:
        if not n:
            return f"Đã dùng {served} đêm, chưa có đêm nào có số thật." if served else "Chưa có ngày nào chấm được trong thời gian dùng." if promoted else ""
        said = [f"pinball {number(loss)}"] if loss is not None else []
        if "live_mae" in live:
            said.append(f"MAE {number(live['live_mae'])} {BAGS}")
        if (inside := live.get(coverage_key(ctx))) is not None:
            said.append(f"{100 * inside:.0f}% số ngày nằm trong khoảng")
        return f"Kết quả trong thời gian dùng: {served} đêm, {n} đêm đã có số thật; {', '.join(said)}."
    n, loss = int(live["trial_nights_with_real_number"]), live["trial_pinball"]
    both = " (tính cả những ngày của bản trước, cùng mô hình)" if refit and status != REPLACED else ""
    text = f"Kết quả khi chạy song song, {n} đêm đã có số thật{both}: pinball {number(loss)}, bản đang dùng {number(other)}."
    return text + {ON_TRIAL: f" Cần đủ {needed} đêm mới quyết định.", REJECTED: " Không được đưa vào dùng.",
                   REPLACED: " Được thay bằng bản cập nhật theo lịch của cùng mô hình."}.get(status, "")


def _too_far(d: dict) -> str:
    return f"trong {d['window_days']} ngày trước đó, dự báo của nó khác bản trước trung bình {number(d['distance'])} {BAGS}, quá mức cho phép {number(d['tolerance'])}"


def _reach(params: dict) -> str:
    window = str(params.get("train_window", ""))
    return f"{window.split()[2]} ngày gần nhất" if window.startswith("the last ") else "toàn bộ lịch sử đủ điều kiện"


def describe_version(ctx, version: str, run_id: str, status: str, live: dict, decision: dict) -> dict[str, str]:
    """Write what became of a version, on its model version. Returns the tags for its run.

    `status`: in service | on trial | replaced | rejected. `live`: its metrics of the days in use or in shadow. `decision`: the last
    event that promoted or rejected it, with its details."""
    from . import explained, registry  # it uses the words of this module

    client, name = ctx.registry.client, ctx.registry.name
    stored, params, trained = client.get_model_version(name, version), _params(client, run_id), _training(ctx, version)
    reason = trained.get("reason") or params.get("reason") or {"first model": "initial"}.get(params.get("why"), params.get("why", ""))
    blocked, switched = decision.get("event") == "refit_blocked", decision.get("event") == "promote"
    refused = blocked or decision.get("event") == "refit_invalid"
    promoted = switched or (bool(trained) and not refused and "challenger" not in trained.get("role", "challenger"))
    replaced = None if refused else decision.get("replaced") if switched and decision.get("replaced") else trained.get("replaced")
    tags = {"outcome": status, "trigger": trigger(reason), "data_through": params["train_end"],
            "data_id": labelled(source_name(ctx.pcfg["source"]), params.get("data_dvc_md5") or params.get("data_sha256")) or "not recorded"}
    whole = "Tính cả các bản trước, mô hình đã học dữ liệu" if trained.get("update") == "fine-tuned" else "Học dữ liệu"
    text = f"{_why(ctx.ops, reason)}. {whole} từ {params['train_start']} đến {params['train_end']} ({params['n_train']} ngày)."
    if "history_days" in params and trained.get("update") != "fine-tuned":
        text += (f" Học từ đầu trên {_reach(params)} trước {params['fit_as_of']}. "
                 f"Nguồn từ {params['source_start']} đến {params['source_end']} có {params['n_source']} dòng. "
                 f"Trong {params['history_days']} ngày lịch, loại {params['excluded_features']} ngày thiếu đầu vào "
                 f"và {params['excluded_labels']} ngày còn lại thiếu nhãn dùng được.")
    if trained.get("update") == "fine-tuned":
        text += (f" Tinh chỉnh từ bản {trained['continues']}: giữ các cây cũ, thêm {trained['trees_added']} cây cho mỗi mức, chỉ học từ {trained['new_days']} ngày mới."
                 if trained.get("continues") else f" Đã được tinh chỉnh: mỗi lần giữ các cây cũ và thêm {trained['trees_added']} cây cho mỗi mức, học từ những ngày mới.")
    if trained.get("because"):
        text += " Học lại từ đầu thay vì tinh chỉnh, vì " + ("một ngày đã học được sửa số." if "corrected" in trained["because"] else "cách này dự báo đúng hơn trong lần kiểm tra." if "better" in trained["because"] else "những ngày mới không đủ để thêm hết các cây.")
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
        text += f" Không được dùng: {_too_far(decision)}. Bản {decision['kept']} được giữ đến lần cập nhật sau."
    elif refused:
        text += " Không được dùng, vì dự báo đầu tiên của nó không hợp lệ."
    text = "\n\n".join(filter(None, [text, _results(ctx, status, promoted, live, bool(replaced) and not promoted)]))
    runs = ctx.store.get_state().get("runs", {})
    beside = str(replaced or decision.get("kept") or trained.get("replaced") or str(params.get("compared_with") or params.get("champion_version") or "").removeprefix("v"))
    known, old = (runs.get(v, {}).get("learned") for v in (str(version), beside))
    formula = f"{known['anchor']} + intercept + tổng (hệ số × đầu vào)" if known and known.get("anchor") else "intercept + tổng (hệ số × đầu vào)"
    numbers = registry.in_words(known, old, vietnamese=True, before_is=f"bản đang dùng v{beside}" if not (replaced and not promoted) else f"bản chạy thử v{beside}")
    learned = f"\n\nĐã học: {numbers}. Dự báo = {formula}, {'mỗi mức một đường riêng' if known.get('lines') else 'rồi cộng phân vị sai số cũ'}." if known else ""
    on_run = {**tags, NOTE: explained.noted(ctx, text + learned, params.get("config_sha256"), trained.get("date") or params.get(DAY) or params.get("as_of")), **({"replaces": shown_version(replaced)} if replaced else {})}
    if "outcome" not in stored.tags:  # the first time
        on_run |= model_tags(algorithm(params["model_kind"], trained.get("model")))
        describe_model(ctx)
        complete(client, client.get_experiment_by_name(ctx.ops["experiment"]), page(ctx.ops, "training"))
        hide_empty_default(client)
    if stored.description != text + learned:
        client.update_model_version(name, version, description=text + learned)
    tag_service(ctx, version, algorithm(params["model_kind"], trained.get("model")), params["train_end"], stored)
    # `outcome` comes last: as long as it is missing, all of this is written again.
    for key in reversed(ON_VERSIONS):
        if stored.tags.get(key) != tags[key]:
            client.set_model_version_tag(name, version, key, tags[key])
    for key in {"status", "role", "data_through"} & stored.tags.keys():  # their names until 27/12/2026
        client.delete_model_version_tag(name, version, key)
    return on_run


def tag_service(ctx, version: str, kind: str, learned: str, stored=None) -> None:
    """What the list of versions needs to answer "which model served on that day": its kind and its days. Dates only."""
    from .lineage import service_periods

    client, name = ctx.registry.client, ctx.registry.name
    stored = stored or client.get_model_version(name, version)
    days = [f"{p['from']} – {'now' if p['current'] else p['to']}" for p in service_periods(ctx.store) if p["version"] == str(version)]
    for key, value in zip(OF_SERVICE, (model_name(kind), ", ".join(days) or "never", learned), strict=True):
        if stored.tags.get(key) != value:
            client.set_model_version_tag(name, version, key, value)


def tag_private(ctx, version: str, run_id: str, status: str) -> None:
    client, params, trained = ctx.registry.client, _params(ctx.registry.client, run_id), _training(ctx, version)
    if "model_kind" in params and "train_end" in params:
        tag_service(ctx, version, algorithm(params["model_kind"], trained.get("model")), params["train_end"])
    client.set_model_version_tag(ctx.registry.name, version, "outcome", status)


# --- the nights and the decisions -----------------------------------------------------------------------------------
def rounded(f):
    """Whole bags in the list, the unrounded forecast in forecast.json."""
    result = {}
    for prefix in ("", "served_"):
        low, high = f.get(prefix + "lower"), f.get(prefix + "upper")
        if low is not None:
            result[prefix + "lower"], result["forecast"], result[prefix + "upper"] = whole_bags(f["forecast"], low, high)
    return result


def night(ctx, row: dict, recipe: dict) -> tuple[dict, list]:
    """Tags and dataset of the run of one night. `row`: its line in data_versions."""
    from urllib.parse import quote

    day, name, lines = pd.Timestamp(row["forecast_date"]), quote(ctx.registry.name, safe=""), []
    problem = recipe["observed_day_missing"] or any(json.loads(row[f"{k}_days"]) for k in ("late", "changed", "removed"))
    traces = {r["role"]: r["trace_id"] for r in ctx.store.query("SELECT role, trace_id FROM forecasts WHERE target_date = ?", (row["forecast_date"],))}
    place = ctx.registry.client.get_experiment_by_name(experiment_name(ctx.ops, "inference")) if any(traces.values()) else None
    for role, model in recipe["models"].items():
        f, number_ = recipe["forecasts"][role], model["version"]
        low, high = (f["served_lower"], f["served_upper"]) if f.get("served_lower") is not None else (f["lower"], f["upper"])
        link = f", [trace của dự báo](#/experiments/{place.experiment_id}/traces/{traces[role]})" if place is not None and traces.get(role) else ""
        lines.append(f"- {'Đang dùng' if role == 'champion' else 'Chạy thử, không được dùng'}: [bản {number_}](#/models/{name}/versions/{number_}), "
                     f"{said(f['forecast'], low, high, ctx.scorer.unit)}{link}")
    tags = {"data_problem": "yes" if problem else "none",
            NOTE: f"**Dự báo cho ngày {day.date()}.** Dữ liệu đến {known_through(ctx, day)}.\n\n" + "\n".join(lines)
            + "\n\nGiờ ghi ở lượt này là lúc ghi hồ sơ, không phải thời gian chạy của cả đêm. Làm lại đêm này: [tools/restore_night.py](https://github.com/octguy/thesis-blood-demand-mlops/blob/main/tools/restore_night.py)."}
    last = min(pd.Timestamp(row["last_data_date"]), day - pd.Timedelta(days=1))
    return tags, earlier_dataset(ctx, row["dvc_md5"], "inference", last=None if last == pd.Timestamp(row["last_data_date"]) else last)


OPENED = {"update_refused": "bản cập nhật của mô hình đang dùng không dự báo tốt hơn", "still_wrong": "bản cập nhật đã dùng mà vẫn sai", "cannot_judge": "mô hình đang dùng còn quá mới để thử cập nhật"}


def _decision_text(ctx, event: str, d: dict, version: str, old: str, new: str) -> str:
    policy, window = ctx.ops["policy"], ctx.ops["monitoring"]["window_days"]
    old_name, new_name = model_name(old), model_name(new)
    if event == "refit_invalid":
        return f"**Không dùng bản {version} ({new_name}).** Dự báo đầu tiên của bản vừa huấn luyện không hợp lệ, nên bản trước được giữ lại."
    if event == "refit_blocked":
        return f"**Không dùng bản {version} ({new_name}).** Bản mới bị giữ lại: {_too_far(d)}. Bản {d['kept']} được giữ đến lần cập nhật sau."
    if event in ("promote", "reject"):
        title = f"**Thay {old_name} bằng {new_name}.**" if event == "promote" else f"**Giữ {old_name}, không dùng {new_name}.**"
        if "challenger_pinball" not in d:
            return f"{title} Chính sách này không có thời gian chạy song song."
        margin = f" Chỉ thay nếu tốt hơn ít nhất {d['margin_percent']:g}%." if d["margin_percent"] else ""
        return (f"{title} Sau {d['shadow_days']} ngày chạy song song, {new_name} có pinball {number(d['challenger_pinball'])}, "
                f"mô hình đang dùng {number(d['champion_pinball'])}.{margin}")
    title = {"comparison": f"**So {in_words(len(d['scores']))} mô hình.**",
             "proposal": f"**Bắt đầu chạy song song {new_name}.**" if policy["shadow_days"] else f"**Đề xuất thay ngay bằng {new_name}.**"}[event]
    better = event == "proposal" or d["decision"].startswith("propose")
    then = ("Không mô hình nào tốt hơn, nên giữ mô hình đang dùng." if not better else f"Vì vậy {new_name} được đề xuất." if event == "comparison"
            else f"Sau {policy['shadow_days']} ngày mới quyết định có thay hay không." if policy["shadow_days"] else "")
    opened = (f"Lý do: {rule_words(','.join(d['signals']), 1)}; {OPENED[d['opened_by']]}." if "opened_by" in d
              else f"Cảnh báo mở ngày {d['alert_since']}: {d['misses']:g} trong {window} ngày vượt mức cao.")
    return (f"{title} {opened}\n\n"
            f"Trên {d['first_day']} – {d['last_day']}, {new_name} có pinball {number(d['scores'][new])}, mô hình đang dùng ({old_name}) {number(d['scores'][old])}. {then}").rstrip()


def decision(ctx, row: dict, d: dict) -> tuple[str, dict, dict, list]:
    """(run name, tags, metrics, dataset) of one committed decision. `d`: its details, from which what is said here is taken out."""
    event, day, policy = row["event"], pd.Timestamp(row["date"]), ctx.ops["policy"]
    scores, old = d.get("scores", {}), d.get("active_model") or d["model"]
    others = {m: v for m, v in scores.items() if m != old}
    # The first of the lowest, as the policy takes it; what it proposed stands in `decision`.
    new = d["decision"].removeprefix("propose ") if event == "comparison" and d["decision"].startswith("propose ") else (
        min(others, key=others.get) if event == "comparison" and others else d["model"])
    outcome = {
        "comparison": f"{model_name(new)} proposed" if d["decision"].startswith("propose") else "no better model",
        "proposal": "shadow started" if policy.get("shadow_days") else "switch proposed",
        "promote": "model replaced", "reject": "model kept", "refit_invalid": "version not used", "refit_blocked": "version not used"}[event]
    reason = _training(ctx, row["model_version"]).get("reason", "") if event in ("refit_invalid", "refit_blocked") else "alert"
    tags = {"decision_type": event, "trigger": trigger(reason), "outcome": outcome, "model_in_use": model_name(old), "candidate": model_name(new),
            NOTE: _decision_text(ctx, event, d, row["model_version"], old, new)}
    metrics = {}
    if new in scores and old in scores:
        metrics = {"pinball_in_use": scores[old], "pinball_candidate": scores[new]}
    elif "challenger_pinball" in d:
        metrics = {"pinball_in_use": d["champion_pinball"], "pinball_candidate": d["challenger_pinball"]}
    first, last = d.get("first_day") or d.get("shadow_start"), d.get("last_day") or str((day - pd.Timedelta(days=1)).date())
    inputs = earlier_dataset(ctx, d.get("data_dvc_md5"), "evaluation", first, last) if first else []
    for field in ("model", "active_model", "decision", "scores", "champion_pinball", "challenger_pinball"):
        d.pop(field, None)
    new, old = model_name(new), model_name(old)
    name = {"comparison": f"compare {len(scores)} models", "proposal": f"propose {new}", "promote": f"switch to {new}",
            "reject": f"keep {old}", "refit_invalid": f"refuse a refit of {new}", "refit_blocked": f"block a refit of {new}"}[event]
    return run_name(row["date"], row["model_version"], name), tags, metrics, inputs


def compared_models(ctx, experiment_id: str, key: str, row: dict, d: dict, decision: str = "") -> None:
    """One run per model of a comparison that an alert opened, and a chart view of its own. `d`: the details of its event. `key`:
    names the event."""
    client, scores, old = ctx.registry.client, d["scores"], d["active_model"]
    chosen = d["decision"].removeprefix("propose ") if d["decision"].startswith("propose ") else None
    inputs = earlier_dataset(ctx, d.get("data_dvc_md5"), "evaluation", d["first_day"], d["last_day"])
    outcome = lambda model: IN_SERVICE if model == old else "proposed" if model == chosen else "not chosen"  # noqa: E731
    write_compared_models(client, experiment_id, {
        model: ({"version": int(row["model_version"]), "pinball": loss, "better_than_in_use": scores[old] - loss},
                labels(ctx, "comparison", row["date"], trigger="alert", decision=decision, outcome=outcome(model)))
        for model, loss in scores.items()
    }, tags={HIDDEN + "policy_event": key}, name=lambda model, own: run_name(row["date"], row["model_version"], f"{model_name(model)} · {own['outcome']}"),
        params={**fixed(ctx, row["date"]), "first_day": d["first_day"], "last_day": d["last_day"], "evaluated_days": ctx.ops["policy"]["comparison_days"]}, datasets=inputs)
    day = pd.Timestamp(row["date"])
    for tag, value in saved_view(
        f"compare-{row['date']}", f"{COMPARED} {day:%d/%m/%Y}", "params.day metrics.version params.model_kind tags.outcome metrics.better_than_in_use metrics.pinball", order="pinball",
        search_filter=f"tags.`{HIDDEN}policy_event` = '{key}'",
        sections=(("Mô hình nào tốt hơn mô hình đang dùng?", (
            _bar("better_than_in_use", "Tốt hơn mô hình đang dùng (pinball)"),
            _bar("pinball", f"Pinball, {ctx.ops['policy']['comparison_days']} ngày"))),),
    ).items():
        client.set_experiment_tag(experiment_id, tag, value)
