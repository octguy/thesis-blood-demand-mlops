"""The questions of the workbench MLflow: which decision a trial belongs to, what a decision asked and answered, and the saved
views that show it (docs/mlflow-plan.md, D22). tools/organize_mlflow.py writes what this module finds.

A trial belongs to a decision by its own tags (step, test, round, model) and, where one test served several decisions, by the
value it changed. Nothing is guessed: a trial that fits no single decision is named with its reason, or stops the tool."""

import json
import re

PARENT = "mlflow.parentRunId"
QUESTION, ANSWER, TOPIC, UNLINKED = "question", "answer", "topic", "not_linked"
TREES, MISSING = "extra trees", "extra missing_day"


def vn_number(text: str) -> str:
    """5.0 as 5 and 0.5 as 0,5. What is no number stays as it is."""
    if re.fullmatch(r"-?\d+(\.\d+)?", text):
        text = re.sub(r"\.0+$", "", text)
        return (f"{int(text):,}".replace(",", ".") if text.isdigit() and int(text) >= 10_000 else text.replace(".", ",")).replace("-", "−")
    return text


def key_of(page: str, run) -> tuple[str, str]:
    """(step, test or round; model) of a run, as its study named them."""
    t = run.data.tags
    name = "cadence" if page == "cadence" else t.get("test") or t.get("step") or t.get("round")
    model = t.get("model") or run.data.params.get("model") or ""
    return name or "final", "" if page in ("cadence", "thresholds") else model


def decisions_by_key(page: str, accepted: list) -> dict[tuple[str, str], object]:
    found = {}
    for run in accepted:
        name, model = key_of(page, run)
        if page == "basis" and "test" in run.data.tags:
            model = ""  # the test itself names the model
        if (name, model) in found:
            raise SystemExit(f"Refused: two accepted decisions answer the same question: {found[name, model].info.run_name!r} and {run.info.run_name!r}")
        found[name, model] = run
    return found


def parent_of(page: str, run, known: dict, reasons: dict):
    """The accepted decision of a trial, or why it has none."""
    name, model = key_of(page, run)
    if page == "basis":
        if name == TREES:  # "MODEL · PARAMETER=VALUE, ... · YEAR"
            _, setting, year = run.info.run_name.split(" · ")
            parameter = setting.split("=", 1)[0]
            name = f"extra {model}_{parameter}" + (f"_{year}" if parameter == "random_state" else "")
        elif name == MISSING:
            settings = {p: str(run.data.params.get(p)) for p in ("median_of", "score_days")}
            changed = [p for p, v in settings.items() if (d := known.get((f"extra missing_day_{p}", ""))) and d.data.params.get("chosen") != v]
            name = "extra missing_day_fill" if not changed else f"extra missing_day_{changed[0]}" if len(changed) == 1 else name
        elif "test" not in run.data.tags:  # the predictors selected again: one question, not one for every round
            name = "final"
        model = ""
    if page == "predictors" and name == "0":  # the start of the first round
        name = "1"
    if found := known.get((name, model)) or known.get((name, "")):
        return found, ""
    if reason := (reasons.get(page) or {}).get(name):
        return None, reason
    raise SystemExit(f"Refused: the trial {run.info.run_name!r} ({run.info.run_id}) fits no decision of {page!r}, and mlflow_pages.yaml gives no reason")


def value_of(chosen: str, words: dict, own: dict | None = None) -> str:
    """A chosen value in plain words."""
    named = {str(k): v for k, v in {**words["values"], **words["groups"], **(own or {})}.items()}
    if chosen in named:
        return named[chosen]
    if chosen.startswith("["):
        return ", ".join(map(vn_number, map(str, json.loads(chosen))))
    if "=" in chosen:
        return chosen.replace("=", " = ")
    return vn_number(chosen)


def asked(page: str, run, words: dict, page_answer: str, repeated: str) -> dict[str, str]:
    """Question, answer and topic of an accepted decision. The answer is read from its own `chosen`."""
    name, model = key_of(page, run)
    known = words["questions"][page]
    entry, topic = known.get(name), known["topic"]
    if page == "predictors" and name != "final":
        entry = known["round"]
    if entry is None and page == "basis":
        short = name.removeprefix("extra ").removeprefix("grid_edge_")
        model = next((m for m in sorted(words["models"], key=len, reverse=True) if short == m or short.startswith(f"{m}_")), "")
        entry, topic = words["per_model"].get("grid_edge" if name.startswith("grid_edge_") else short.removeprefix(f"{model}_")), words["per_model"]["topic"]
    if entry is None:
        raise SystemExit(f"Refused: the decision {run.info.run_name!r} has no question in mlflow_pages.yaml")
    capital = lambda s: s[:1].upper() + s[1:]
    chosen = str(run.data.params.get("chosen"))
    if entry["answer"] == "page":
        answer = page_answer
    elif entry["answer"] == "repeated":
        answer = repeated
    elif "from_note" in entry:
        if not (said := re.search(entry["from_note"], run.data.tags.get("mlflow.note.content", ""))):
            raise SystemExit(f"Refused: the answer of {run.info.run_name!r} is not worded as expected")
        answer = entry["answer"].format(*said.groups())
    else:
        value = value_of(chosen, words, entry.get("values"))
        answer = value if chosen in ("none", "stop") else entry["answer"].format(value=value)
    if verdict := page == "basis" and "from_note" not in entry and run.data.tags.get("verdict"):
        answer = f"{answer} ({words['verdicts'][verdict]})"
    return {QUESTION: capital(entry["question"].format(model=capital(words["models"].get(model, model)), round=name)), ANSWER: answer if "=" in chosen else capital(answer), TOPIC: entry.get("topic", topic)}


# --- saved views ----------------------------------------------------------------------------------------------------
WIDTHS = {QUESTION: 400, ANSWER: 400, "Description": 420, TOPIC: 170, "settings": 260}


def bar(metric: str) -> dict:
    return {"type": "BAR", "metricKey": metric}


def line(metric: str) -> dict:
    """Over the dates of the values, not over their numbers."""
    return {"type": "LINE", "metricKey": metric, "selectedMetricKeys": [metric], "xAxisKey": "time", "selectedXAxisMetricKey": "", "xAxisScaleType": "linear", "scaleType": "linear",
            "lineSmoothness": 0, "range": {}, "useGlobalXaxisKey": False, "useGlobalLineSmoothing": False, "selectedYAxisMetricKey": "", "yAxisKey": "metric", "yAxisExpressions": []}


def scatter(x: str, y: str) -> dict:
    return {"type": "SCATTER", "xaxis": {"key": x, "type": "METRIC"}, "yaxis": {"key": y, "type": "METRIC"}}


def parallel(params: list[str], metrics: list[str]) -> dict:
    return {"type": "PARALLEL", "selectedParams": params, "selectedMetrics": metrics, "showAllRuns": False}


def saved_view(key: str, label: str, columns: str, where: str, by: str, ascending: bool, sections: list[tuple[str, list[dict]]] = ()) -> dict[str, str]:
    """The experiment tag that MLflow reads as a shared view: a table and, if there are sections, charts."""
    names = [f"{kind}.`{name}`" for kind, name in (c.split(".", 1) for c in columns.split())]
    state = {
        "selectedColumns": names, "columnOrder": names, "columnWidths": {n: next((w for k, w in WIDTHS.items() if f"`{k}`" in n), max(110, len(n.split("`")[1]) * 8 + 24)) for n in names},
        "searchFilter": where, "runsHiddenMode": "SHOW_ALL", "orderByKey": by, "orderByAsc": ascending, "autoRefreshEnabled": False}
    if sections:
        state |= {
            "isAccordionReordered": True,
            "compareRunSections": [{"uuid": f"{key}-s{i}", "name": name, "display": True, "isReordered": True, "deleted": False, "isGenerated": False, "columns": 2, "cardHeight": 380} for i, (name, _) in enumerate(sections)],
            "compareRunCharts": [{**chart, "uuid": f"{key}-c{i}-{j}", "metricSectionId": f"{key}-s{i}", "runsCountToCompare": 100 if chart["type"] == "PARALLEL" else 20, "deleted": False, "isGenerated": False}
                                 for i, (_, charts) in enumerate(sections) for j, chart in enumerate(charts)]}
    return {f"mlflow.sharedViewState.{key}": json.dumps({"name": label, "createdAt": 0, "state": json.dumps(state)})}
