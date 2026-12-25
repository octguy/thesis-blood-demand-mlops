"""The table that says aspect by aspect whether the policies with MLOps do better than A: every conclusion of every row, from small made-up
folders. tests/test_fault_study.py makes it from a whole small study."""

import io
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from test_fault_study import digest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import engineer_table as tool  # noqa: E402

faults, nightly, usage = tool.faults, tool.nightly, tool.usage
DAYS = pd.date_range("2018-01-01", periods=60)
BOOT = {"block_days": 3, "sensitivity_block_days": [2, 5], "draws": 200, "seed": 1}
FEW = {"checks": 0, "confirmations": 0, "corrections": 1, "reruns": 1, "reruns_after_confirmation": 0}
KINDS = {"A": "once", "S1": "checked", "S2": "adjusted", "B": "scheduled", "C": "pool"}
NIGHTS = ("2018-01-16", str(DAYS[-1].date()))  # the night after the first fault day, and the last one
WHO = {"A": "weekly", **dict.fromkeys(("S1", "S2", "B", "C"), "system")}


def values(names="ABC"):
    return {"year": 2018, "start": str(DAYS[0].date()), "end": str(DAYS[-1].date()), "quantiles": [0.1, 0.5, 0.9], "bootstrap": BOOT, "agreement_tolerance": 1e-8, "policies": {n: KINDS[n] for n in names},
            "calendar": {"forecast_days": len(DAYS), "missing_dates": [], "scored_days": len(DAYS), "months": 2}}


class World:
    """Tables that can be changed before they are written. By default B and C are equal to A in everything."""

    def __init__(self, tmp, names=("A", "B", "C")):
        self.policy, self.fault, self.names, self.s, others = tmp / "policy", tmp / "fault", names, values(names), [n for n in names if n != "A"]
        self.y = pd.Series(50.0 + np.arange(len(DAYS)) % 7, DAYS)
        self.shown = {n: self.forecast(half=5) for n in names}
        self.pairs = {("C", "A"): usage.NO_DIFFERENCE, ("B", "A"): usage.NO_DIFFERENCE, ("C", "B"): usage.NO_DIFFERENCE}
        self.metrics = pd.DataFrame([{"policy": n, "pinball": 4.0, "mae": 12.0, "coverage_80": 0.8, "mean_width": 30.0, "alerts": 0, "comparisons": 0, "proposals": 0, "switches": 0, "rejections": 0,
                                      "fits_in_the_year": 0, "confirmations": 0, "reruns_of_real_days": 0, "evening_seconds": 90.0, "first_fit_seconds": 6.0, "warm_up_seconds": 4.0, "fit_seconds_in_the_year": 50.0, "night_seconds": 80.0,
                                      "evenings_timed": len(DAYS), "attempts_without_a_time": 0} for n in names]).set_index("policy")
        self.script = pd.DataFrame([{"setup_seconds": 10.0, "nights": len(DAYS), "night_seconds": 90.0}])
        self.verdicts = pd.DataFrame([{"policy": n, "against": "A, weekly check", "fault": f, **{k + x: 2 for k in faults.NUMBERS for x in ("", "_of_A")}, "verdict": faults.SAME} for n in others for f in (*faults.FAULTS, faults.OUTAGE)]).set_index(["policy", "fault"])
        self.controls = pd.DataFrame([{"policy": n, "fault": f, "check": c, "check_of_A": a, **{k + x: 1 for k in ("wrong_days", "missing_days") for x in ("", "_of_A")}, "verdict": faults.LESS}
                                      for n in others for f in faults.FAULTS for _, c, a in faults.SITUATIONS]).set_index(["policy", "fault", "check", "check_of_A"])
        routine = faults.routine_checks(self.s, "weekly")
        self.summary = pd.DataFrame([{"policy": n, "check": WHO[n], "fault": f, "injected": 2, "detected": 2, **FEW, "manual_actions": 2, "routine_checks_in_the_year": routine if n == "A" else 0} for n in names for f in faults.FAULTS]).set_index(["policy", "fault"])
        self.refits = pd.DataFrame([{"policy": "B", "verdict": usage.WORSE}, {"policy": "B", "verdict": None}])
        self.restored = pd.DataFrame([{"policy": n, "night": night, "problem": None, "largest_difference": 0.0} for n in names for night in NIGHTS]).set_index(["policy", "night"])
        self.machines = {}
        self.nights = pd.DataFrame([{"policy": n, "date": str(d.date()), "run_problem": None} for n in names for d in DAYS])
        self.without = []

    def forecast(self, half, misses=0, middle=0.0):
        """The range is `half` to both sides; on every day that `misses` divides, the demand lies above it."""
        low, high = self.y + middle - half, self.y + middle + half
        if misses:
            low, high = (x.where(np.arange(len(DAYS)) % misses != 0, x - 2.0 * half) for x in (low, high))
        return pd.DataFrame({"served_lower": low, "served_median": self.y + middle, "served_upper": high})

    def work(self, name, **actions):
        """One line per kind of fault, with the sum of its parts."""
        for k, v in actions.items():
            self.summary.loc[name, k] = v
        self.summary.loc[name, "manual_actions"] = self.summary.loc[name, list(FEW)].sum(axis=1).to_numpy()

    def read(self) -> "tool.Studies":
        for folder in (self.policy, self.fault):
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
        daily = pd.concat([f.assign(**{raw: f[served] for raw, served in zip(nightly.policy.RAW, nightly.policy.SERVED)}, y_true=self.y, policy=n) for n, f in self.shown.items()]).rename_axis("date").reset_index()
        gains = {usage.BETTER: (1.0, 0.5, 1.5), usage.WORSE: (-1.0, -1.5, -0.5), usage.NOT_TOLD_APART: (0.1, -0.5, 0.5), usage.NO_DIFFERENCE: (0.0, 0.0, 0.0)}
        rows = [{"policy": a, "against": b, **{k + x: v for x in ("", "_block2", "_block5") for k, v in zip(("gain", "gain_low", "gain_high"), gains.get(said, said)) if k != "gain" or not x}, "verdict": said if said in gains else usage.BETTER} for (a, b), said in self.pairs.items()]
        for name, t in {"daily_scores": daily, "comparisons": pd.DataFrame(rows), "metrics": self.metrics.reset_index(), "refits": self.refits}.items():
            t.to_csv(self.policy / f"{name}.csv", index=False)
        for name, t in {"verdicts": self.verdicts.reset_index(), "controls": self.controls.reset_index(), "summary": self.summary.reset_index(), "script_time": self.script, "restored": self.restored.reset_index(), "nights": self.nights}.items():
            t.to_csv(self.fault / f"{name}.csv", index=False)
        (self.fault / "study.yaml").write_text(yaml.safe_dump({"commit": "c", "values": self.s}, sort_keys=False))
        for folder, machine in self.machines.items():
            (getattr(self, folder) / nightly.LIBRARIES).write_text(json.dumps({"machine": machine, "packages": {}}))
        for name in self.without:
            next(d / name for d in (self.policy, self.fault) if (d / name).exists()).unlink()
        return tool.trial_of(self.policy, self.fault)

    def table(self) -> pd.DataFrame:
        return tool.aspects(self.read())

    def said(self, row, policy="B", fault=None) -> pd.Series:
        t = tool.aspects(self.read(), (row,))
        t = t[(t["policy"] == policy) & (t["fault"].isna() if fault is None else t["fault"].eq(fault))]
        return t.iloc[0]


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_every_row_is_there_for_b_and_c_and_in_the_sentence(world):
    t = world.table()
    for name in "BC":
        mine = t[t["policy"] == name]
        assert mine["row"].tolist() == [1, 2, *[3] * 5, *["4a"] * 5, *["4b"] * 5, 5, 6, 7, 8, 9] and mine["condition"].notna().all() and mine["part"].notna().all()
        assert mine.loc[mine["row"] == 3, "fault"].tolist() == list(tool.FAULT_NAMES.values()) and "khi có người sửa ngay trong tối" in mine.loc[mine["row"] == 3, "condition"].iloc[0]
        text = tool.sentence(t, name, "A", trial=False)
        assert text.startswith(f"{name} so với A: tốt hơn ở ") and text.index("kém hơn hoặc tốn hơn ở") < text.index("mỗi chỉ số một hướng ở") < text.index("không khác ở") < text.index("chưa đủ bằng chứng ở")
        for row, (aspect, *_) in tool.ROWS.items():
            assert (aspect[1:].replace(",", "") in text) == ((row, name) != (7, "B"))  # B has no alerts and no switch
        assert text.count("(thiếu ngày, trùng ngày, số âm, gõ thừa một số 0, ghi 0 thay ô trống") == 3 and "MLOps tốt hơn" not in text
    with pytest.raises(ValueError, match="Not a conclusion"):
        tool.sentence(t.assign(conclusion="hay"), "B", "A", trial=False)


# --- 1, 6 and 7: pinball ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("verdict, wanted", [(usage.BETTER, tool.BETTER), (usage.WORSE, tool.WORSE), (usage.NOT_TOLD_APART, tool.NOT_ENOUGH), (usage.NO_DIFFERENCE, tool.SAME),
                                             ((-0.1, 0.2, 0.9), tool.NOT_ENOUGH)])  # the last: "clearly better", and its own gain says otherwise
def test_accuracy(world, verdict, wanted):
    world.pairs["B", "A"] = verdict
    r = world.said(1)
    assert r["conclusion"] == wanted and world.said(1, "C")["conclusion"] == tool.SAME and json.loads(r["A"]) == {"pinball": 4.0, "MAE": 12.0}


def test_another_block_length_that_says_something_else_is_named(world):
    f = world.read()
    c = {"gain": -1.0, "gain_low": -2.0, "gain_high": -0.5, "gain_low_block2": -2.0, "gain_high_block2": 0.1, "gain_low_block5": -2.0, "gain_high_block5": -0.1}
    assert tool.other_blocks(c, f.s) == "khối 2 ngày cho kết luận khác khối 3 ngày"


def test_the_refits_need_the_policy_that_lacks_only_them(tmp_path, world):
    r = world.said(6)
    assert (r["conclusion"], r["against"]) == (tool.NOT_ENOUGH, "S2") and "phép so này không có trong thư mục" in r["note"] and "kém hơn rõ ràng 1" in r["note"] and "quá ngắn để so 1" in r["note"]
    five = World(tmp_path / "five", tuple(KINDS))
    assert five.said(6)["conclusion"] == tool.SAME  # comparisons.csv has no such pair: it is made from the forecasts
    five.shown["S2"] = five.forecast(half=5, middle=3.0)
    r = five.said(6)
    assert (r["conclusion"], r["against"]) == (tool.BETTER, "S2") and r["gain"] > 0 and "S2: 4" in r["note"]
    five.shown["B"], five.shown["S2"] = five.shown["S2"], five.shown["B"]
    assert five.said(6)["conclusion"] == tool.WORSE and "đo trên B" in five.said(6, "C")["note"]
    five.pairs["B", "S2"] = usage.NOT_TOLD_APART  # a pair that the study did compare is read, not made again
    assert five.said(6)["conclusion"] == tool.NOT_ENOUGH


@pytest.mark.parametrize("switches, verdict, wanted, note", [
    (0, usage.NO_DIFFERENCE, tool.SAME, "không cho biết giá trị"), (0, usage.BETTER, tool.NOT_ENOUGH, "mâu thuẫn"), (2, usage.BETTER, tool.BETTER, ""), (2, usage.WORSE, tool.WORSE, ""), (2, usage.NOT_TOLD_APART, tool.NOT_ENOUGH, "")])
def test_alerts_and_switches(world, switches, verdict, wanted, note):
    world.metrics.loc["C", ["alerts", "switches"]], world.pairs["C", "B"] = (3, switches), verdict
    r = world.said(7, "C")
    assert (r["conclusion"], r["against"]) == (wanted, "B") and note in r["note"] and json.loads(r["C"])["cảnh báo"] == 3
    b = world.said(7)
    assert b["conclusion"] == tool.NO_PART == "–" and "không có phần này" in b["note"] and pd.isna(b["against"])


# --- 2: the range -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("of_a, of_b, pinball, wanted", [
    (2, 5, usage.NOT_TOLD_APART, tool.BETTER), (2, 5, usage.BETTER, tool.BETTER), (2, 5, usage.WORSE, tool.MIXED),  # 50% inside against 80%
    (5, 2, usage.NOT_TOLD_APART, tool.WORSE), (5, 2, usage.WORSE, tool.WORSE), (5, 2, usage.BETTER, tool.MIXED), (5, 5, usage.WORSE, tool.NOT_ENOUGH)])
def test_the_range(world, of_a, of_b, pinball, wanted):
    world.shown |= {"A": world.forecast(5, of_a), "B": world.forecast(6, of_b)}
    world.pairs["B", "A"] = pinball
    assert world.said(2)["conclusion"] == wanted


def test_equal_ranges_are_no_difference_and_a_lost_day_is_no_comparison(world):
    assert world.said(2)["conclusion"] == tool.SAME
    world.shown["B"].iloc[3] = np.nan
    assert world.said(2)["conclusion"] == tool.NOT_ENOUGH and "không có đủ các ngày" in world.said(2)["note"]


def test_the_part_alone_stands_beside_rows_2_and_3(tmp_path):
    three, five = World(tmp_path / "three"), World(tmp_path / "five", tuple(KINDS))
    for row, fault in ((2, None), (3, "số âm")):
        r = three.said(row, fault=fault)
        assert r["rung_conclusion"] == tool.NOT_ENOUGH and "không có trong thư mục" in r["rung_note"]
    five.shown |= {"S1": five.forecast(5, 2), "S2": five.forecast(6, 5)}
    five.verdicts.loc[("S1", faults.NEGATIVE), "verdict"] = faults.LESS
    r = five.said(2)
    assert (r["rung"], r["conclusion"]) == ("S2 so với S1", tool.SAME) and r["rung_conclusion"] == five.read().coverage("S2", "S1")[1] != tool.NOT_ENOUGH
    r = five.said(3, fault="số âm")
    assert (r["rung"], r["rung_conclusion"], r["conclusion"]) == ("S1 so với A", tool.BETTER, tool.SAME)


# --- 3, 4 and 5: faults -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("verdict, wanted", [(faults.LESS, tool.BETTER), (faults.MORE, tool.WORSE), (faults.MIXED, tool.MIXED), (faults.SAME, tool.SAME), (faults.NOT_ENOUGH, tool.NOT_ENOUGH), (None, tool.NOT_ENOUGH)])
def test_faults_and_the_outage(world, verdict, wanted):
    world.verdicts.loc[[("B", faults.ZERO), ("B", faults.OUTAGE)], "verdict"] = verdict
    assert world.said(3, fault="ghi 0 thay ô trống")["conclusion"] == world.said(5)["conclusion"] == wanted
    assert world.said(3, fault="số âm")["conclusion"] == world.said(5, "C")["conclusion"] == tool.SAME


def test_a_fault_that_is_not_there_keeps_its_row(world):
    world.verdicts = world.verdicts.drop(("B", faults.TWICE))
    r = world.said(3, fault="trùng ngày")
    assert r["conclusion"] == tool.NOT_ENOUGH and "0 dòng" in r["note"] and json.loads(r["B"]) == {}
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH and world.said(8, "C")["conclusion"] != tool.NOT_ENOUGH  # 60 faults cannot be counted from 48


@pytest.mark.parametrize("row", list(tool.SITUATIONS))
def test_late_answers_and_the_evening_check_take_the_verdict_as_it_stands(world, row):
    first, *beside = tool.SITUATIONS[row]
    where = lambda situation: ("B", faults.MISSING, *situation)  # noqa: E731
    for of_row_3 in (faults.SAME, faults.LESS):  # whatever row 3 says
        world.verdicts.loc[("B", faults.MISSING), "verdict"] = of_row_3
        for verdict, wanted in ((faults.LESS, tool.BETTER), (faults.MORE, tool.WORSE), (faults.MIXED, tool.MIXED), (faults.SAME, tool.SAME), (faults.NOT_ENOUGH, tool.NOT_ENOUGH)):
            world.controls.loc[where(first), "verdict"] = verdict
            assert world.said(row, fault="thiếu ngày")["conclusion"] == wanted
    for situation in beside:  # the next morning is shown and decides nothing
        world.controls.loc[where(situation), "verdict"] = faults.MORE
        r = world.said(row, fault="thiếu ngày")
        assert r["conclusion"] == tool.NOT_ENOUGH and r["note"] == f"nếu {tool.SITUATIONS[row][situation]}: {tool.WORSE}"
    assert set(json.loads(r["B"] if beside else world.said(row, fault="thiếu ngày")["B"]).values()) == {2.0}
    world.controls = world.controls.drop(where(first))
    assert world.said(row, fault="thiếu ngày")["conclusion"] == tool.NOT_ENOUGH
    world.without = ["controls.csv"]
    assert "thiếu tệp controls.csv" in world.said(row, fault="thiếu ngày")["note"]


# --- the rungs between A and B ------------------------------------------------------------------------------------------
def test_every_rung_is_judged_and_the_main_table_keeps_a_b_and_c(tmp_path):
    five = World(tmp_path, tuple(KINDS))
    five.verdicts.loc[("S1", faults.NEGATIVE), "verdict"] = faults.LESS
    f = five.read()
    files = tool.make(f, trial=True)
    t = pd.read_csv(io.StringIO(files["aspects.csv"]))
    assert t.groupby("policy").size().to_dict() == dict.fromkeys(("S1", "S2", "B", "C"), 22) and {*KINDS} <= set(t)
    said = t.set_index(["policy", "row"])["conclusion"]
    dashes = {(p, str(r)) for (p, r), c in said.items() if c == tool.NO_PART}
    assert dashes == {("S1", "6"), ("S2", "6"), ("S1", "7"), ("S2", "7"), ("B", "7")}
    head = [x for x in files["aspects.md"].splitlines() if x.startswith("| Hàng")]
    assert head == ["| Hàng | Khía cạnh | A | B | C | B so với A | C so với A | Điều kiện | Phần tạo ra |", "| Hàng | Khía cạnh | S1 | S2 | B | C |"]
    assert f"| 3 | Dữ liệu sai: số âm | {tool.BETTER} | {tool.SAME} | {tool.SAME} | {tool.SAME} |" in files["aspects.md"] and "| 7 | Cảnh báo và đổi mô hình | – | – | – | không khác |" in files["aspects.md"]


def test_only_a_recommended_rung_gets_a_sentence_of_its_own(tmp_path, world):
    f = World(tmp_path / "five", tuple(KINDS)).read()
    for recommended, names in ((None, ["B", "C"]), ("S1", ["S1", "B", "C"])):
        files = tool.make(f, trial=True, recommended=recommended)
        rows = files["sentences.csv"].splitlines()[1:]
        assert [r.split(",")[0] for r in rows] == names
        assert all(("huấn luyện lại" in r) == (not r.startswith("S1")) for r in rows)  # S1 lacks the part, so the sentence is silent about it
    assert "S1" in files["traceability.csv"]
    with pytest.raises(SystemExit, match="did not run S2"):
        tool.make(world.read(), trial=True, recommended="S2")


# --- 8 and 9: counts ----------------------------------------------------------------------------------------------------
def test_the_work_of_a_person(world):
    routine = faults.routine_checks(world.s, "weekly")
    r = world.said(8)
    assert json.loads(r["A"]) == {"khi dữ liệu đúng": routine, "riêng do 10 lỗi gây ra": 10} and json.loads(r["B"]) == {"khi dữ liệu đúng": 0, "riêng do 10 lỗi gây ra": 10}
    assert r["conclusion"] == tool.MIXED  # fewer with right data, equally many for the faults
    world.work("B", corrections=0)
    assert world.said(8)["conclusion"] == tool.BETTER
    world.work("B", corrections=1, checks=1)
    assert world.said(8)["conclusion"] == tool.MIXED  # 15 against 10 for the faults, however many routine checks A has
    world.metrics.loc["B", "reruns_of_real_days"] = routine + 1
    assert world.said(8)["conclusion"] == tool.DEARER
    world.work("B", checks=0)
    world.metrics.loc["B", ["confirmations", "reruns_of_real_days"]] = [routine - 1, 1]
    assert world.said(8)["conclusion"] == tool.SAME
    world.work("B", checks=1)
    assert world.said(8)["conclusion"] == tool.MIXED  # equal without faults and more with them is not "both"


def test_no_action_is_counted_twice(world):
    world.summary.loc[("A", faults.ZERO), ["checks", "manual_actions"]] = [1, 3]  # a routine check of A that is counted as an action too
    assert "hai lần" in world.said(8)["note"] and world.said(8)["conclusion"] == tool.NOT_ENOUGH
    world.work("A", checks=0)
    world.summary.loc[("B", faults.ZERO), "manual_actions"] = 7
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH
    world.work("B", confirmations=1, reruns_after_confirmation=1)
    assert json.loads(world.said(8)["B"])["riêng do 10 lỗi gây ra"] == 20 and "không được nghiên cứu đếm" not in world.said(8)["note"]
    world.summary = world.summary.drop(columns="reruns_after_confirmation")  # a study from before change 56
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH and "reruns_after_confirmation" in world.said(8)["note"]
    world.summary["confirmations"] = 0
    world.summary["manual_actions"] = 2
    assert json.loads(world.said(8)["B"])["riêng do 10 lỗi gây ra"] == 10
    world.summary.loc["B", "detected"] = 1
    assert "B 5, A 0" in world.said(8)["note"]  # what nobody noticed costs nothing, and that is said


def test_the_time_of_the_machine(world):
    assert world.said(9)["conclusion"] == tool.SAME and json.loads(world.said(9)["B"]) == {"giây": 100.0}  # without the fits and nights that are in the evenings
    world.metrics.loc["B", "evening_seconds"] = 80.0
    assert world.said(9)["conclusion"] == tool.BETTER and world.said(9)["gain"] == 10
    world.metrics.loc["B", "attempts_without_a_time"] = 1  # some seconds are not known
    assert world.said(9)["conclusion"] == tool.NOT_ENOUGH
    world.metrics.loc["B", "evening_seconds"] = 200.0
    assert world.said(9)["conclusion"] == tool.DEARER and "mức thấp nhất" in world.said(9)["note"]
    here, there = ({"cpu": cpu, "cores": 4, "architecture": "x"} for cpu in ("one", "other"))
    for machines, named in (({"policy": here}, False), ({"policy": here, "fault": here}, False), ({"policy": here, "fault": there}, True)):
        world.machines = machines
        assert ("one, 4 nhân, x và other, 4 nhân, x" in world.said(9)["note"]) == named
    world.metrics.loc["B", "evenings_timed"] = 59
    assert world.said(9)["conclusion"] == tool.NOT_ENOUGH


# --- what is missing, and yes or no -------------------------------------------------------------------------------------
@pytest.mark.parametrize("file, rows", [("metrics.csv", {7, 8, 9}), ("comparisons.csv", {1, 2, 7}), ("daily_scores.csv", {2}), ("verdicts.csv", {3, 5, 8}), ("summary.csv", {8}), ("script_time.csv", {9})])
def test_a_missing_file_is_named_and_loses_no_row(world, file, rows):
    world.without = [file]
    t = world.table()
    assert len(t) == 44
    lost = t[t["row"].isin(rows) & ~((t["row"] == 7) & (t["policy"] == "B"))]
    assert set(lost["conclusion"]) == {tool.NOT_ENOUGH} and lost["note"].str.contains(f"thiếu tệp {file}", regex=False).all()


def test_an_empty_number_is_not_0(world):
    world.metrics.loc["B", "confirmations"] = np.nan
    assert "không có số ở cột confirmations" in world.said(8)["note"]


def answers(f):
    return tool.traceability(f).set_index(["question", "policy"])["answer"].unstack().loc[list(tool.QUESTIONS), list("ABC")].to_numpy().tolist()


def test_traceability_needs_evidence(world, monkeypatch):
    no = [tool.NO] * 3
    f = world.read()
    assert answers(f) == [no, [tool.NO, tool.YES, tool.YES], no]  # no store, so no night can be traced; A keeps nothing, whatever restored.csv says
    for name in "BC":
        (f.policy / "runs" / name).mkdir(parents=True)
        for file in ("ops.yaml", "mlflow.db"):
            (f.policy / "runs" / name / file).write_text("")
    lost = {}
    monkeypatch.setattr(faults, "lost_origin", lambda home, night, commit: lost.get((home.name, str(night.date())), ""))
    assert answers(f)[0] == [tool.NO, tool.YES, tool.YES]
    lost["C", "2018-02-03"] = "DVC does not have the data"
    assert answers(f)[0] == [tool.NO, tool.YES, tool.NO]
    nights = f.table("nights", f.fault)
    f.kept[f.fault / "nights.csv"] = nights.assign(run_problem=nights["run_problem"].astype(object).mask((nights["policy"] == "B") & (nights["date"] == "2018-02-04"), "no recipe"))
    assert answers(f)[0] == no
    kept = world.restored.copy()
    for night in NIGHTS:  # yes only if both nights give the same numbers
        world.restored = kept.astype({"problem": object})
        world.restored.loc[("B", night), "largest_difference"], world.restored.loc[("C", night), "problem"] = 1e-3, "no recipe"
        assert answers(world.read())[1] == no
    world.restored = kept.drop(index=[("C", NIGHTS[1])])
    assert answers(world.read())[1] == [tool.NO, tool.YES, tool.NO]
    t = tool.traceability(world.read())
    notes = t[t["question"] == tool.QUESTIONS[1]].set_index("policy")["note"]
    assert all(f"đêm {night}" in notes[name] for night in NIGHTS for name in "BC") and "không có bằng chứng" in notes["C"]
    world.without = ["restored.csv"]
    assert answers(world.read())[1] == no


def test_a_model_is_brought_back_only_if_a_test_of_that_policy_passes(world, monkeypatch):
    ran = {}
    monkeypatch.setattr(tool, "ROLLBACK_TESTS", {"scheduled": "tests/x.py::good", "pool": "tests/x.py::bad"})
    monkeypatch.setattr(tool, "passes", lambda test: ran.setdefault(test, test.endswith("good")))
    assert answers(world.read())[2] == [tool.NO, tool.YES, tool.NO] and len(ran) == 2


def test_only_a_test_that_exists_and_passes_is_evidence(tmp_path):
    (tmp_path / "test_x.py").write_text("def test_good():\n    pass\n\n\ndef test_bad():\n    assert False\n")
    assert [tool.passes(f"{tmp_path / 'test_x.py'}::{name}") for name in ("test_good", "test_bad", "test_that_is_not_there")] == [True, False, False]


# --- the files ----------------------------------------------------------------------------------------------------------
def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["engineer_table.py", *map(str, args)])
    tool.main()


def test_a_trial_says_so_everywhere_and_the_folders_stay_as_they_were(world, monkeypatch, tmp_path, capsys):
    world.read()
    before, args = (digest(world.policy), digest(world.fault)), ("--policy-study", world.policy, "--fault-study", world.fault)
    command(monkeypatch, *args, "--output", tmp_path / "out", "--unsealed-trial")
    files = {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "out").iterdir()}
    assert set(files) == {"aspects.csv", "traceability.csv", "sentences.csv", "aspects.md"} and files["aspects.md"] in capsys.readouterr().out
    for name in ("aspects.csv", "traceability.csv", "sentences.csv"):
        assert set(pd.read_csv(tmp_path / "out" / name)["status"]) == {"bản thử"}
    assert "(bản thử)" in files["aspects.md"].splitlines()[0] and files["aspects.md"].count("[bản thử]") == 2
    lines = [x for x in files["aspects.md"].splitlines() if x.startswith("|")]
    assert {x.count(" | ") for x in lines[:24]} == {8} and len(lines) == 24 + 24 + 11 and "không chạy S1 và S2" in files["aspects.md"]
    assert before == (digest(world.policy), digest(world.fault))
    with pytest.raises(SystemExit, match="not a finished policy study"):  # without the option
        command(monkeypatch, *args, "--output", tmp_path / "out2")
    with pytest.raises(SystemExit, match="outside the two studies"):
        command(monkeypatch, *args, "--output", world.policy / "out", "--unsealed-trial")
    monkeypatch.setattr(nightly, "locked", lambda year: True)
    with pytest.raises(SystemExit, match="only from finished studies"):
        command(monkeypatch, *args, "--output", tmp_path / "out2", "--unsealed-trial")
    assert not (tmp_path / "out2").exists()
