"""When, where and why a compared model is wrong: computed from the forecasts.csv and refits.csv that a trial keeps, and
nothing else. No model is fitted and no existing number is changed (docs/mlflow-plan.md, D22). tools/organize_mlflow.py
writes what this module finds into the workbench MLflow.

A day belongs to a group by what was known before it: its weekday, the holiday calendar, or how high its forecast is beside
the forecasts of the 90 days before. Never by the demand of that day: of the days with a high demand, any model looks too low."""

import hashlib
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml
from mlflow.entities import Metric

VERSION = 1  # of what is written; MLflow cannot take a metric back, so another version needs other names
FORECASTS, REFITS = "forecasts.csv", "refits.csv"
REPORT, WORST, LEARNED = "model_report.png", "worst_20_days.csv", "learned_by_refit.csv"
YARDSTICK = "ma7"
WINDOW = 28  # days of the moving average, and the least number of earlier forecasts that a high one is held against
BEFORE = 90  # days before, as for the usual level of the demand
SHARE = 0.2  # the highest and the lowest fifth
GROUPS = {"weekdays": "Thứ Hai đến thứ Sáu", "weekend": "Thứ Bảy, Chủ Nhật", "holiday": "Ngày lễ", "high_forecast": "Dự báo cao", "low_forecast": "Dự báo thấp"}
LEVELS = (0.1, 0.5, 0.9)
DAILY, ERROR_28, COVERAGE_28 = "daily_abs_error", "mae_28d", "coverage_28d"
ADDED = {DAILY, ERROR_28, COVERAGE_28, *(f"{what}_{g}" for g in GROUPS for what in ("mae", "coverage", "days")), *(f"below_q{round(100 * a)}" for a in LEVELS)}
COLORS = {"quantile_regression": "#257de0", "lasso": "#f47230", "ridge": "#00b894", "elasticnet": "#f2a600", "hist_gbdt": "#ee7fac", "lightgbm": "#008a17", "xgboost": "#6a4ce2", YARDSTICK: "#666666"}
PREDICTORS = {"dev_lag_1": "Nhu cầu hôm qua", "dev_lag_2": "Nhu cầu 2 ngày trước", "dev_lag_3": "Nhu cầu 3 ngày trước", "dev_lag_7": "Nhu cầu 7 ngày trước", "dev_lag_14": "Nhu cầu 14 ngày trước", "dev_lag_28": "Nhu cầu 28 ngày trước",
              "dev_roll_mean_7": "Trung bình 7 ngày", "exog_max_temp": "Nhiệt độ cao nhất", "exog_min_temp": "Nhiệt độ thấp nhất", "exog_rainy": "Có mưa", "holiday": "Ngày lễ", "holiday_x_weekday": "Ngày lễ vào ngày làm việc",
              "week_before_holiday": "Tuần trước lễ", "week_after_holiday": "Tuần sau lễ", "weekday_Monday": "Thứ Hai", "weekday_Tuesday": "Thứ Ba", "weekday_Wednesday": "Thứ Tư", "weekday_Thursday": "Thứ Năm",
              "weekday_Friday": "Thứ Sáu", "weekday_Saturday": "Thứ Bảy", "weekday_Sunday": "Chủ Nhật"}


def vn(number: float, digits: int = 1) -> str:
    return f"{number:.{digits}f}".replace(".", ",").replace("-", "−")


class Files:
    """The files of the runs. A server hands them out; for a copy of its database they lie in a copy of its artifact folder."""

    def __init__(self, client, uri: str, folder: Path | None):
        self.client, self.uri, self.folder, self.kept = client, uri, folder, {}

    def place(self, run) -> Path | None:
        address = run.info.artifact_uri
        if self.uri.startswith("sqlite:///") and address.startswith("mlflow-artifacts:/"):
            if self.folder is None:
                raise SystemExit("Refused: the files of the runs are not in the database. Give the copy of the artifact folder with --artifacts")
            return self.folder / address.removeprefix("mlflow-artifacts:/").lstrip("/")
        return None

    def read(self, run, name: str) -> bytes:
        key = (run.info.run_id, name)
        if key not in self.kept:
            try:
                path = place / name if (place := self.place(run)) else Path(self.client.download_artifacts(run.info.run_id, name))
                self.kept[key] = path.read_bytes()
            except Exception as error:  # every artifact store has its own error for a missing file
                raise SystemExit(f"Refused: the run {run.info.run_name!r} ({run.info.run_id}) has no readable {name} ({type(error).__name__})") from error
        return self.kept[key]

    def write(self, run, path: Path) -> None:
        if place := self.place(run):
            place.mkdir(parents=True, exist_ok=True)
            (place / path.name).write_bytes(path.read_bytes())
        else:
            self.client.log_artifact(run.info.run_id, str(path))


def forecasts_of(content: bytes) -> pd.DataFrame:
    f = pd.read_csv(io.BytesIO(content), index_col="date", parse_dates=["date"], float_precision="round_trip")
    f.columns = [float(c) if c != "y_true" else c for c in f.columns]
    if [*f.columns] != [*LEVELS, "y_true"] or f.isna().any().any() or not f.index.equals(pd.date_range(f.index[0], f.index[-1])):
        raise ValueError("not three forecasts and the demand of every day")
    return f


def holidays_of(path: Path) -> set:
    return {d for h in yaml.safe_load(path.read_text(encoding="utf-8"))["holidays"] for d in pd.date_range(h["start"], h["end"])}


def errors(f: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({"error": (f[0.5] - f["y_true"]).abs(), "inside": f["y_true"].between(f[0.1], f[0.9]).astype(float)})


def groups_of(f: pd.DataFrame, holidays: set) -> dict[str, pd.Series]:
    """The days of every group. The first 28 days have too few forecasts before them to call one high or low."""
    before = f[0.5].shift(1).rolling(BEFORE, min_periods=WINDOW)
    weekday = pd.Series(f.index.dayofweek < 5, f.index)
    return {"weekdays": weekday, "weekend": ~weekday, "holiday": pd.Series(f.index.isin(holidays), f.index), "high_forecast": f[0.5] >= before.quantile(1 - SHARE), "low_forecast": f[0.5] <= before.quantile(SHARE)}


@dataclass
class Evidence:
    """All that is added to one run. `mark` says from which files it was made."""
    mark: str
    model: str
    title: str
    color: str
    f: pd.DataFrame
    yard: pd.DataFrame
    learned: pd.DataFrame | None
    holidays: set
    end: int  # when the run ended: the time of the numbers that belong to no single day

    def values(self) -> dict[str, float]:
        """The numbers that are one for the whole run."""
        e, found = errors(self.f), {}
        for name, days in groups_of(self.f, self.holidays).items():
            found[f"days_{name}"] = float(days.sum())
            if days.any():
                found |= {f"mae_{name}": e["error"][days].mean(), f"coverage_{name}": e["inside"][days].mean()}
        return found | {f"below_q{round(100 * a)}": (self.f["y_true"] <= self.f[a]).mean() for a in LEVELS}

    def series(self) -> dict[str, pd.Series]:
        e = errors(self.f)
        return {DAILY: e["error"], ERROR_28: e["error"].rolling(WINDOW).mean().dropna(), COVERAGE_28: e["inside"].rolling(WINDOW).mean().dropna()}

    def metrics(self) -> list[Metric]:
        """The step is the number of the day and the time is its date, so a chart over the time shows the year."""
        number = {d: i for i, d in enumerate(self.f.index, 1)}
        return [Metric(k, float(v), self.end, 0) for k, v in self.values().items()] + \
            [Metric(k, float(v), int(d.timestamp() * 1000), number[d]) for k, s in self.series().items() for d, v in s.items()]

    def last(self) -> dict[str, float]:
        """What MLflow shows as the value of each metric afterwards."""
        return {**self.values(), **{k: s.iloc[-1] for k, s in self.series().items() if len(s)}}

    def note(self) -> str:
        """The model beside the yardstick. The first line is plain text: lists show Markdown as it is written."""
        mine, yard, days = errors(self.f), errors(self.yard), groups_of(self.f, self.holidays)["holiday"]
        per = lambda column, g=slice(None), factor=1, unit=" túi": [vn(factor * x[column][g].mean()) + unit for x in (mine, yard)]
        lines = [["Sai số trung bình (MAE)", *per("error")], ["Ngày nằm trong khoảng dự báo", *per("inside", factor=100, unit="%")]]
        if days.any():
            lines.append([f"MAE của {int(days.sum())} ngày lễ", *per("error", days)])
        table = "\n".join("| " + " | ".join(r) + " |" for r in (["", "Mô hình này", "Mốc so"], ["---"] * 3, *lines))
        few = f" {int(days.sum())} ngày lễ là quá ít để xếp hạng các mô hình." if days.any() else ""
        return (f"{self.title}. Chấm trên {len(self.f)} ngày, từ {self.f.index[0]:%d/%m/%Y} đến {self.f.index[-1]:%d/%m/%Y}.\n\n{table}\n\nMốc so: trung bình 7 ngày + sai số quá khứ.{few} Dự báo cao và thấp là 20% cao nhất và thấp nhất so với dự báo của {BEFORE} ngày trước đó.\n\n"
                f"Mục Artifacts: `{REPORT}` (sai khi nào, ở nhóm ngày nào, dựa vào gì), `{WORST}`" + (f", `{LEARNED}` (biến nào nặng, qua từng lần học)" if self.learned is not None else "") + ".")

    def files(self) -> list[str]:
        return [REPORT, WORST] + ([LEARNED] if self.learned is not None else [])

    def write(self, folder: Path) -> list[Path]:
        e = self.f[0.5] - self.f["y_true"]
        worst = pd.DataFrame({"actual": self.f["y_true"], "lower": self.f[0.1], "forecast": self.f[0.5], "upper": self.f[0.9], "error": e})
        worst.loc[e.abs().sort_values(ascending=False, kind="stable").index[:20]].round(1).to_csv(folder / WORST)
        if self.learned is not None:
            self.learned.to_csv(folder / LEARNED)
        self.draw(folder / REPORT)
        return [folder / n for n in self.files()]

    def draw(self, path: Path) -> None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        mine, yard, groups, is_yard = self.series()[ERROR_28], errors(self.yard)["error"], groups_of(self.f, self.holidays), self.model == YARDSTICK
        gray, soft = "#8a8a8a", "#c9c9c9"
        with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 9.5, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c2c2c2", "xtick.color": "#555", "ytick.color": "#555", "axes.labelcolor": "#555", "text.color": "#222"}):
            fig, ((a, b), (c, d)) = plt.subplots(2, 2, figsize=(14.5, 8.4))
            title = lambda ax, text: ax.set_title(text, loc="left", weight="bold")
            a.plot(mine.index, mine, color=self.color, lw=2, label=self.title.split(",")[0])
            if not is_yard:
                a.plot(yard.index, yard.rolling(WINDOW).mean(), color=gray, lw=1.6, label="Mốc: trung bình 7 ngày + sai số quá khứ")
            a.legend(frameon=False, loc="lower left")
            a.set_ylim(0)
            a.grid(axis="y", color="#eee")
            title(a, "Sai khi nào? (MAE của 28 ngày gần nhất, túi)")

            e, rows = errors(self.f)["error"], [(GROUPS[g], int(days.sum()), days) for g, days in groups.items() if days.any()]
            for i, (_, _, days) in enumerate(rows):
                for shift, value, color in ((-.19, e[days].mean(), self.color), (.19, yard[days].mean(), soft))[:1 if is_yard else 2]:
                    b.barh(i + shift, value, .34, color=color)
                    b.text(value + .2, i + shift, vn(value), va="center")
            b.set_yticks(range(len(rows)), [f"{name} · {n} ngày" for name, n, _ in rows])
            b.invert_yaxis()
            b.xaxis.set_visible(False)
            title(b, "Sai ở nhóm ngày nào? (MAE, túi" + (")" if is_yard else "; xám: mốc so)"))

            got = [self.values()[f"below_q{round(100 * x)}"] for x in LEVELS]
            c.plot([0, 1], [0, 1], color="#c2c2c2", lw=1)
            c.plot(LEVELS, got, "o-", color=self.color, lw=2, ms=8)
            for x, y in zip(LEVELS, got):
                c.annotate(f"{vn(100 * y)}%", (x, y), xytext=(8, -13), textcoords="offset points")
            c.set(xlim=(0, 1), ylim=(0, 1), xlabel="Mức dự báo", ylabel="Tỷ lệ ngày thật không vượt mức đó")
            title(c, "Ba mức dự báo có đúng tỷ lệ không? (đường xám: đúng)")

            if self.learned is None:
                d.axis("off")
                d.text(0, .9, "Mốc so, không học trọng số nào." if is_yard else "Mô hình này không lưu độ nặng của từng biến.", color="#555")
            else:
                last = self.learned.iloc[-1]
                top = last.abs().sort_values(ascending=False, kind="stable").index[:8]
                span = self.learned[top]
                d.barh(range(len(top)), last[top], .5, color=self.color)
                d.hlines(range(len(top)), span.min(), span.max(), color="#222", lw=1.4)
                d.axvline(0, color="#c2c2c2", lw=1)
                d.set_yticks(range(len(top)), [PREDICTORS.get(t, t) for t in top])
                d.invert_yaxis()
                title(d, "Dự báo giữa dựa vào gì?" + (f" (vạch đen: qua {len(self.learned)} lần học)" if len(self.learned) > 1 else ""))
                d.set_xlabel({"lightgbm": "Số lần dùng biến để chia nhánh", "xgboost": "Độ quan trọng của biến"}.get(self.model, "Hệ số trên biến đã chuẩn hóa"))
            fig.tight_layout(pad=1.6)
            fig.savefig(path, dpi=100, metadata={"Software": None})
            plt.close(fig)


def learned_of(content: bytes) -> pd.DataFrame | None:
    """The weights of the middle forecast after every fit, or nothing if the model keeps none."""
    refits = pd.read_csv(io.BytesIO(content))
    found = [x.get("coefficients") or x.get("0.5") for x in map(json.loads, refits["learned"])]
    if not all(isinstance(x, dict) and "offset" not in x for x in found):
        return None
    return pd.DataFrame(found, index=pd.Index(refits["fitted_on"], name="fitted_on")).astype(float)


def evidence_of(files: Files, run, yardstick, model: str, title: str, holidays_file: Path) -> Evidence:
    """Of one run, after its stored MAE and coverage were found again from its forecasts."""
    contents = [files.read(run, FORECASTS), files.read(run, REFITS), files.read(yardstick, FORECASTS), holidays_file.read_bytes()]
    try:
        f, yard = forecasts_of(contents[0]), forecasts_of(contents[2])
    except ValueError as error:
        raise SystemExit(f"Refused: {FORECASTS} of {run.info.run_name!r} or of the yardstick is {error}") from error
    if not f.index.equals(yard.index) or not (f["y_true"] == yard["y_true"]).all():
        raise SystemExit(f"Refused: {run.info.run_name!r} and the yardstick are not scored on the same days")
    again = errors(f).mean()
    for name, value in (("mae", again["error"]), ("coverage_80", again["inside"])):
        if not math.isclose(run.data.metrics.get(name, math.nan), value, rel_tol=1e-9):
            raise SystemExit(f"Refused: the forecasts of {run.info.run_name!r} give {name} {value}, and the run says {run.data.metrics.get(name)}")
    mark = f"{VERSION}:{hashlib.sha256(b''.join(hashlib.sha256(c).digest() for c in contents)).hexdigest()}"
    return Evidence(mark, model, title, COLORS[model], f, yard, learned_of(contents[1]), holidays_of(holidays_file), run.info.end_time)
