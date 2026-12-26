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
HARM = {"recovered": 2, "wrong_days": 1, "missing_days": 1, "total_deviation": 5.0}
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
        self.controls = pd.DataFrame([{"policy": n, "fault": f, "check": c, "check_of_A": a, **{k + x: v for k, v in {"injected": 2, **HARM}.items() for x in ("", "_of_A")}, "verdict": faults.SAME}
                                      for n in others for f in faults.FAULTS for _, c, a in faults.SITUATIONS]).set_index(["policy", "fault", "check", "check_of_A"])
        routine = faults.routine_checks(self.s, "weekly")
        self.summary = pd.DataFrame([{"policy": n, "check": WHO[n], "fault": f, "injected": 2, "detected": 2, **HARM, **FEW, "manual_actions": 2, "routine_checks_in_the_year": routine if n == "A" else 0} for n in names for f in (*faults.FAULTS, faults.OUTAGE)]).set_index(["policy", "fault"])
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

    def harm(self, name, fault, **numbers):
        """Set these numbers of summary.csv, and the verdict that change 33 gives them."""
        for k, v in numbers.items():
            self.summary.loc[(name, fault), k] = v
        mine, theirs = (self.summary.loc[(n, fault)].pipe(lambda x: {**x, "wrong_and_missing": x["wrong_days"] + x["missing_days"]}) for n in (name, "A"))
        self.verdicts.loc[(name, fault), "verdict"] = faults.verdict(mine, theirs)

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
            assert ((aspect[1:] if row in (6, 7) else aspect[1:].replace(",", "")) in text) == ((row, name) != (7, "B"))  # B has no alerts and no switch
        assert "huấn luyện lại, B so với S2" in text and ("cảnh báo và đổi mô hình, C so với B" in text) == (name == "C") and text.count("so với A") == 1
        assert ("dùng chung bằng chứng của B ở huấn luyện lại, B so với S2." in text) == (name == "C")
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
    assert five.said(6)["conclusion"] == tool.WORSE
    r = five.said(6, "C")  # C has no evidence of its own, so no number and no verdict of its own
    assert r["conclusion"] == tool.SHARED == "dùng chung bằng chứng của B" and pd.isna(r["against"]) and pd.isna(r["gain"])
    five.refits = pd.DataFrame([{"policy": "B", "verdict": v} for v in (usage.NO_DIFFERENCE, usage.NO_DIFFERENCE, usage.BETTER, None)])
    assert "4 lần huấn luyện lại" in five.said(6)["note"] and "dự báo trùng nhau 2" in five.said(6)["note"]
    assert "cổng" not in five.said(6)["note"]  # a study without the gate says nothing of it
    five.s["refit_gate"] = {"tolerance": 1.5, "window_days": 4}
    assert "không có số ở cột blocked_refits" in five.said(6)["note"]
    five.metrics["blocked_refits"] = 0
    five.metrics.loc["B", "blocked_refits"] = 2
    assert "4 lần huấn luyện lại" in five.said(6)["note"] and "cổng chặn 2 lần" in five.said(6)["note"]
    five.pairs["B", "S2"] = usage.NOT_TOLD_APART  # a pair that the study did compare is read, not made again
    assert five.said(6)["conclusion"] == tool.NOT_ENOUGH


@pytest.mark.parametrize("switches, verdict, wanted, note", [
    (0, usage.NO_DIFFERENCE, tool.SAME, "không cho biết giá trị"), (0, usage.BETTER, tool.SAME, "không cho biết giá trị"), (2, usage.BETTER, tool.BETTER, ""), (2, usage.WORSE, tool.WORSE, ""), (2, usage.NOT_TOLD_APART, tool.NOT_ENOUGH, "")])
def test_alerts_and_switches(world, switches, verdict, wanted, note):
    world.metrics.loc["C", ["alerts", "switches"]], world.pairs["C", "B"] = (3, switches), verdict
    if switches:  # equal forecasts come first, also after a switch
        r = world.said(7, "C")
        assert (r["conclusion"], r["gain"]) == (tool.SAME, 0) and pd.isna(r["gain_low"]) and "đã đổi 2 lần" in r["note"] and "không cho biết" not in r["note"]
        world.shown["C"] = world.forecast(half=5, middle=1.0)
    r = world.said(7, "C")
    assert (r["conclusion"], r["against"]) == (wanted, "B") and note in r["note"] and json.loads(r["C"])["cảnh báo"] == 3
    if not switches:  # the forecasts themselves are asked, whatever comparisons.csv says
        assert r["gain"] == 0 and pd.isna(r["gain_low"])
        world.shown["C"] = world.forecast(half=5, middle=1.0)
        r = world.said(7, "C")
        assert r["conclusion"] == tool.NOT_ENOUGH and "mâu thuẫn" in r["note"]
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
    world.pairs["B", "A"] = usage.BETTER  # equal forecasts come first, whatever comparisons.csv says
    r = world.said(2)
    assert (r["conclusion"], r["gain"]) == (tool.SAME, 0) and pd.isna(r["gain_low"]) and pd.isna(r["gain_high"])
    world.shown["B"].iloc[3] = np.nan
    assert world.said(2)["conclusion"] == tool.NOT_ENOUGH and "không có đủ các ngày" in world.said(2)["note"]


def test_the_part_alone_stands_beside_rows_2_and_3(tmp_path):
    three, five = World(tmp_path / "three"), World(tmp_path / "five", tuple(KINDS))
    for row, fault in ((2, None), (3, "số âm")):
        r = three.said(row, fault=fault)
        assert r["rung_conclusion"] == tool.NOT_ENOUGH and "không có trong thư mục" in r["rung_note"]
    five.shown |= {"S1": five.forecast(5, 2), "S2": five.forecast(6, 5)}
    five.harm("S1", faults.NEGATIVE, wrong_days=0)
    r = five.said(2)
    assert (r["rung"], r["conclusion"]) == ("S2 so với S1", tool.SAME) and r["rung_conclusion"] == five.read().coverage("S2", "S1")[1] != tool.NOT_ENOUGH
    r = five.said(3, fault="số âm")
    assert (r["rung"], r["rung_conclusion"], r["conclusion"]) == ("S1 so với A", tool.BETTER, tool.SAME)
    five.metrics.loc["S2", "coverage_80"] = np.nan  # no direction beside an empty cell, here too
    r = five.said(2)
    assert (r["rung_conclusion"], r["conclusion"]) == (tool.NOT_ENOUGH, tool.SAME) and "coverage_80" in r["rung_note"] and json.loads(r["S2"]) == {}


@pytest.mark.parametrize("row", tool.SITUATIONS)
def test_a_gap_in_the_line_of_b_hides_nothing_of_c(world, row):
    first = next(iter(tool.SITUATIONS[row]))
    world.controls.loc[("C", faults.MISSING, *first), "wrong_days"] = 0
    world.controls["wrong_days"] = world.controls["wrong_days"].astype(float)
    world.controls.loc[("B", faults.MISSING, *first), "wrong_days"] = np.nan
    b, c = (world.said(row, name, "thiếu ngày") for name in "BC")
    assert (b["conclusion"], c["conclusion"]) == (tool.NOT_ENOUGH, tool.BETTER) and json.loads(c["A"])["dự báo sai"] == 1 and json.loads(c["B"]) == {}


# --- 3, 4 and 5: faults -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("verdict, wanted", [(faults.LESS, tool.BETTER), (faults.MORE, tool.WORSE), (faults.MIXED, tool.MIXED), (faults.SAME, tool.SAME), (faults.NOT_ENOUGH, tool.NOT_ENOUGH), (None, tool.NOT_ENOUGH)])
def test_the_outage_follows_the_numbers_and_needs_a_verdict_of_change_33(world, verdict, wanted):
    world.verdicts.loc[[("B", faults.OUTAGE)], "verdict"] = verdict
    assert world.said(5)["conclusion"] == (tool.NOT_ENOUGH if wanted == tool.NOT_ENOUGH else tool.SAME) and world.said(5, "C")["conclusion"] == tool.SAME


DOMINANCE = [
    ({"wrong_days": 0}, tool.BETTER), ({"missing_days": 0, "total_deviation": 1.0}, tool.BETTER), ({"recovered": 2}, tool.SAME), ({"total_deviation": 6.0}, tool.WORSE), ({"recovered": 1}, tool.WORSE),
    ({"wrong_days": 0, "missing_days": 2, "total_deviation": 0.0}, tool.MIXED),  # as many bad days as A, only missing instead of wrong: change 33 says less harm
    ({"wrong_days": 0, "recovered": 1}, tool.MIXED)]


@pytest.mark.parametrize("numbers, wanted", DOMINANCE)
@pytest.mark.parametrize("row", [3, 5, *tool.SITUATIONS])
def test_a_missing_forecast_is_a_harm_too(world, row, numbers, wanted):
    if row in (3, 5):
        world.harm("B", faults.MISSING if row == 3 else faults.OUTAGE, **numbers)
    else:
        for k, v in numbers.items():
            world.controls.loc[("B", faults.MISSING, *next(iter(tool.SITUATIONS[row]))), k] = v
    kind = None if row == 5 else "thiếu ngày"
    r = world.said(row, fault=kind)
    assert r["conclusion"] == wanted and world.said(row, "C", kind)["conclusion"] == tool.SAME
    names = {"recovered": "khôi phục", "wrong_days": "dự báo sai", "missing_days": "dự báo thiếu", "total_deviation": "tổng độ lệch (túi)"}
    assert json.loads(r["B"]) == {"số lần đưa vào": 2, **{names[k]: v for k, v in {**HARM, **numbers}.items()}} and json.loads(r["A"]) == {"số lần đưa vào": 2, **{names[k]: v for k, v in HARM.items()}}


@pytest.mark.parametrize("blank", ["verdict", "wrong_days", "missing_days", "total_deviation", "recovered", "injected", "injected_of_A"])
@pytest.mark.parametrize("row", [3, *tool.SITUATIONS])
def test_a_number_of_the_faults_that_is_not_there_gives_no_verdict(world, row, blank):
    table, key = (world.controls, ("B", faults.MISSING, *next(iter(tool.SITUATIONS[row])))) if row != 3 else (world.verdicts, ("B", faults.MISSING)) if blank == "verdict" else (world.summary, ("A" if blank.endswith("_of_A") else "B", faults.MISSING))
    column = blank.removesuffix("_of_A") if row == 3 else blank
    table["verdict" if "verdict" in table else "check"] = table["verdict" if "verdict" in table else "check"].astype(object)
    better = {"wrong_days": 0} if blank != "wrong_days" else {"missing_days": 0}
    world.harm("B", faults.MISSING, **better) if row == 3 else [world.controls.__setitem__(k, world.controls[k].where(world.controls.index != key, v)) for k, v in better.items()]
    assert world.said(row, fault="thiếu ngày")["conclusion"] == tool.BETTER
    for value in (np.nan, 0 if blank.startswith("injected") else np.nan):  # no injection that could be made, or not as many as A had
        table.loc[[key], column] = value
        assert world.said(row, fault="thiếu ngày")["conclusion"] == tool.NOT_ENOUGH


def test_a_fault_that_is_not_there_keeps_its_row(world):
    world.verdicts = world.verdicts.drop(("B", faults.TWICE))
    r = world.said(3, fault="trùng ngày")
    assert r["conclusion"] == tool.NOT_ENOUGH and "0 dòng" in r["note"]
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH and world.said(8, "C")["conclusion"] != tool.NOT_ENOUGH  # 60 faults cannot be counted from 48


def test_the_next_morning_stands_beside_the_monday_and_decides_nothing(world):
    monday, morning = (("B", faults.MISSING, *x) for x in tool.SITUATIONS["4a"])
    world.controls.loc[monday, "wrong_days"], world.controls.loc[morning, "missing_days"] = 0, 3
    r = world.said("4a", fault="thiếu ngày")
    assert r["conclusion"] == tool.BETTER and r["note"] == "nếu trả lời sáng hôm sau: kém hơn (khôi phục 2, dự báo sai 1, dự báo thiếu 3, tổng độ lệch (túi) 5)"
    world.controls = world.controls.drop(morning)
    r = world.said("4a", fault="thiếu ngày")
    assert r["conclusion"] == tool.BETTER and json.loads(r["B"])["dự báo sai"] == 0 and "nếu trả lời sáng hôm sau: chưa đủ bằng chứng (controls.csv có 0 dòng" in r["note"]
    world.controls = world.controls.drop(monday)
    assert world.said("4a", fault="thiếu ngày")["conclusion"] == tool.NOT_ENOUGH
    world.without = ["controls.csv"]
    assert "thiếu tệp controls.csv" in world.said("4b", fault="thiếu ngày")["note"]


# --- the rungs between A and B ------------------------------------------------------------------------------------------
def test_every_rung_is_judged_and_the_main_table_keeps_a_b_and_c(tmp_path):
    five = World(tmp_path, tuple(KINDS))
    five.harm("S1", faults.NEGATIVE, wrong_days=0)
    f = five.read()
    files = tool.make(f, trial=True)
    t = pd.read_csv(io.StringIO(files["aspects.csv"]))
    assert t.groupby("policy").size().to_dict() == dict.fromkeys(("S1", "S2", "B", "C"), 22) and {*KINDS} <= set(t)
    said = t.set_index(["policy", "row"])["conclusion"]
    dashes = {(p, str(r)) for (p, r), c in said.items() if c == tool.NO_PART}
    assert dashes == {("S1", "6"), ("S2", "6"), ("S1", "7"), ("S2", "7"), ("B", "7")}
    head = [x for x in files["aspects.md"].splitlines() if x.startswith("| Hàng")]
    assert head == ["| Hàng | Khía cạnh | A | B | C | B so với A | C so với A | Điều kiện | Phần tạo ra |", "| Hàng | Khía cạnh | S1 | S2 | B | C |"]
    assert f"| 3 | Dữ liệu sai: số âm | {tool.BETTER} | {tool.SAME} | {tool.SAME} | {tool.SAME} |" in files["aspects.md"] and "| 7 | Cảnh báo và đổi mô hình, C so với B | – | – | – | không khác |" in files["aspects.md"]
    assert "| 6 | Huấn luyện lại, B so với S2 | – | – | không khác | dùng chung bằng chứng của B |" in files["aspects.md"]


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
    assert r["conclusion"] == tool.BETTER  # fewer with right data, equally many for the faults: nothing is higher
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
    assert world.said(8)["conclusion"] == tool.DEARER  # equal with right data and more for the faults


def test_the_work_is_counted_over_the_same_faults_of_each_kind(world):
    assert world.said(8)["conclusion"] == tool.BETTER
    world.summary.loc[[("B", faults.ZERO), ("B", faults.TWICE)], "injected"] = [1, 3]  # as many in all, and other faults
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH and "không nhận cùng số lỗi ở từng loại" in world.said(8)["note"]
    world.summary["injected"] = 2
    world.summary.loc[[(n, faults.ZERO) for n in "ABC"], "injected"] = 0  # no day of the year could have it
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH
    world.summary["injected"] = 2
    world.summary["detected"] = world.summary["detected"].astype(float)
    world.summary.loc[("B", faults.ZERO), "detected"] = np.nan
    assert world.said(8)["conclusion"] == tool.NOT_ENOUGH and "detected" in world.said(8)["note"]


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
    for seconds, wanted in ((80.0, tool.NOT_ENOUGH), (200.0, tool.DEARER)):  # the known part alone is more than A takes: more seconds cannot change that
        world.metrics.loc["B", "evening_seconds"] = seconds
        r = world.said(9)
        assert r["conclusion"] == wanted and pd.isna(r["gain"]) and "mức thấp nhất" in r["note"]
        assert json.loads(r["B"]) == {"giây, ít nhất (0 đêm và 1 lượt chạy không có thời gian)": seconds + 10}
    here, there = ({"cpu": cpu, "cores": 4, "architecture": "x"} for cpu in ("one", "other"))
    for machines, named in (({"policy": here}, False), ({"policy": here, "fault": here}, False), ({"policy": here, "fault": there}, True)):
        world.machines = machines
        assert ("one, 4 nhân, x và other, 4 nhân, x" in world.said(9)["note"]) == named
    policy, fault = world.read().policy, world.read().fault
    for folder, moved in ((policy, {"machine": here}), (fault, {"machine": here, "machines": [here, there]})):  # one of them went on elsewhere
        (folder / nightly.LIBRARIES).write_text(json.dumps(moved))
    assert "2 máy khác nhau" in tool.other_machines(tool.trial_of(policy, fault))
    world.metrics.loc["B", ["evenings_timed", "attempts_without_a_time"]] = [57, 0]
    assert world.said(9)["conclusion"] == tool.DEARER and json.loads(world.said(9)["B"]) == {"giây, ít nhất (3 đêm và 0 lượt chạy không có thời gian)": 210}
    assert world.said(9, "C")["conclusion"] == tool.SAME
    world.metrics.loc["B", "warm_up_seconds"] = np.nan  # a blank part is not known either, and the rest still is
    r = world.said(9)
    assert r["conclusion"] == tool.DEARER and "warm_up_seconds" in r["note"] and list(json.loads(r["B"]).values()) == [206]
    world.metrics.loc["B", "evening_seconds"] = 50.0
    assert world.said(9)["conclusion"] == tool.NOT_ENOUGH
    world.script["nights"] = 58
    assert world.said(9, "C")["conclusion"] == tool.NOT_ENOUGH and "A: 2 đêm" in world.said(9, "C")["note"]
    assert world.said(9)["conclusion"] == tool.NOT_ENOUGH  # nothing is sure where the time of A itself is a lower bound
    script = world.script
    for rows in (0, 2):  # an empty table, or one too many
        world.script = pd.concat([script, script]).iloc[:rows]
        assert world.said(9, "C")["conclusion"] == tool.NOT_ENOUGH and f"script_time.csv có {rows} dòng" in world.said(9, "C")["note"]


# --- what is missing, and yes or no -------------------------------------------------------------------------------------
@pytest.mark.parametrize("file, rows", [("metrics.csv", {7, 8, 9}), ("comparisons.csv", {1}), ("daily_scores.csv", {2, 7}), ("verdicts.csv", {3, 5, 8}), ("summary.csv", {3, 5, 8}), ("script_time.csv", {9})])
def test_a_missing_file_is_named_and_loses_no_row(world, file, rows):
    world.without = [file]
    t = world.table()
    assert len(t) == 44
    lost = t[t["row"].isin(rows) & ~((t["row"] == 7) & (t["policy"] == "B"))]
    assert set(lost["conclusion"]) == {tool.NOT_ENOUGH} and lost["note"].str.contains(f"thiếu tệp {file}", regex=False).all()


def test_a_direction_does_not_stand_beside_an_empty_cell_or_a_blank_verdict(world):
    world.pairs["B", "A"] = usage.BETTER
    assert world.said(1)["conclusion"] == tool.BETTER
    world.metrics.loc["B", "pinball"] = np.nan
    r = world.said(1)
    assert r["conclusion"] == tool.NOT_ENOUGH and json.loads(r["B"]) == {} and "pinball" in r["note"]
    world.metrics.loc["B", "pinball"] = 4.0
    world.shown |= {"A": world.forecast(5, 2), "B": world.forecast(6, 5)}
    f = world.read()
    f.kept[f.policy / "comparisons.csv"] = f.table("comparisons").assign(verdict=None)
    for row in (1, 2):  # the range is nearer to 80%, and nobody knows what the pinball says
        t = tool.aspects(f, (row,)).set_index("policy").loc["B"]
        assert t["conclusion"] == tool.NOT_ENOUGH and "không có kết luận cho B so với A" in t["note"]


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
