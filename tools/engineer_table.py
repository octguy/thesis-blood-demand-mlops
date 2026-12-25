#!/usr/bin/env python3
"""Say aspect by aspect whether the policies with MLOps do better than A (docs/giao-thuc-do-tin-cay.md, part II).

    .venv/bin/python tools/engineer_table.py --policy-study DIR --fault-study DIR --output NEW_DIR
    .venv/bin/python tools/engineer_table.py ... --recommended S1     # the method review recommends this rung: it gets a sentence too
    .venv/bin/python tools/engineer_table.py ... --unsealed-trial     # folders that are not finished studies of this commit

Reads one finished policy study and the main fault study made from it, and writes nothing into them. Both must be whole, sealed and
of this commit, data and settings, as tools/run_fault_study.py asks. With --unsealed-trial nothing of that is checked: a
file that is missing makes its rows "chưa đủ bằng chứng", and every output says "bản thử".

Output, all from the same rows:
- aspects.csv: one line per aspect and policy other than A. Rows 3, 4a and 4b have one line per kind of fault. The columns with
  the name of a policy are JSON objects of named numbers. "–": the policy does not have the part. `gain` is above 0 when the policy does better than what stands in `against`.
- traceability.csv: three questions, yes or no, with the evidence. No evidence is a no.
- sentences.csv: the summary of B, of C and of the recommended rung, which names every aspect that is not "–".
- aspects.md: the same three as text, for the report and for a note in MLflow. Its main table has A, B and C; a second one has
  only the conclusions, of S1 and S2 too.

No bootstrap of its own. Verdicts about pinball are those of comparisons.csv; where that file lacks a pair,
`nightly.comparison` makes it from the stored forecasts. Coverage is compared by `basis.nearer`. Rows 3, 4a and 4b
hold recovered faults, wrong forecasts, missing forecasts and total deviation against each other one by one (docs/giao-thuc-2019-v2.md, change 59),
from summary.csv and controls.csv; where change 33 has no verdict they have none either. Row 5 is the verdict of change 33 itself.
"Clearly" also asks that the gain itself lies on the side of its interval (`basis.clearly`; docs/giao-thuc-phuong-phap.md, change 2).

What row 8 counts, in two numbers that are never added up (docs/giao-thuc-2019-v2.md, change 18):
- with right data: summary.csv `routine_checks_in_the_year` (A: its weekly check; B and C: 0), and metrics.csv
  `confirmations` and `reruns_of_real_days`;
- caused by the faults alone: summary.csv `manual_actions` over the five data faults with the main check. That is checks +
  confirmations + corrections + reruns + reruns after a confirmation (change 56). `checks` there are looks because the system stopped, so 0 for A, whose looks are the
  routine ones; `confirmations` there are only days the run without faults did not ask about. The outage is no data fault and is left out.
What row 9 counts: for A script_time.csv `setup_seconds` (its one training) + `night_seconds`. For B and C metrics.csv
`evening_seconds` + `first_fit_seconds` + `warm_up_seconds`. Evenings hold the refits of the year, so `fit_seconds_in_the_year` is
not added (protocol, change 38), nor `night_seconds`, which are the same nights again. If a night or an attempt has no time, the sum is a
lower bound. Then the only possible verdict is that B or C costs more, if its known part alone is above the whole time of A.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_fault_study as faults  # first: it sets the thread limits and the path to src

import pandas as pd
import run_basis_study as basis
import usage_tables as usage

from bloodcast.policy import beyond_rounding

nightly, study = faults.nightly, faults.study

BETTER, WORSE, DEARER, MIXED, SAME, NOT_ENOUGH = "tốt hơn", "kém hơn", "tốn hơn", "mỗi chỉ số một hướng", "không khác", "chưa đủ bằng chứng"
OF_PINBALL = {usage.BETTER: BETTER, usage.WORSE: WORSE, usage.NOT_TOLD_APART: NOT_ENOUGH, usage.NO_DIFFERENCE: SAME}
OF_FAULT = {faults.LESS: BETTER, faults.MORE: WORSE, faults.MIXED: MIXED, faults.SAME: SAME, faults.NOT_ENOUGH: NOT_ENOUGH}
NO_PART = "–"  # the policy does not have this part of MLOps, so nothing was tried
SHARED = "dùng chung bằng chứng của B"  # row 6 of C: the pair is B and S2, so C has no evidence of its own
IN_THE_SENTENCE = (("tốt hơn", (BETTER,)), ("kém hơn hoặc tốn hơn", (WORSE, DEARER)), (MIXED, (MIXED,)), (SAME, (SAME,)), (NOT_ENOUGH, (NOT_ENOUGH,)), (SHARED, (SHARED,)))
FAULT_NAMES = dict(zip(faults.FAULTS, ("thiếu ngày", "trùng ngày", "số âm", "gõ thừa một số 0", "ghi 0 thay ô trống")))
TRIAL, FINAL = "bản thử", "chính thức"
YES, NO = "có", "không"
CHECKED, ADJUSTED = "checked", "adjusted"  # the kinds of S1 and S2 (bloodcast.ops.policies)
S_NAMES = {CHECKED: "S1", ADJUSTED: "S2"}
# Row -> how B and C are answered and the check of A, in controls.csv. The first decides; the others are only shown beside it.
SITUATIONS = {"4a": {(faults.NEXT_MONDAY, nightly.MAIN_CHECK): "trả lời sáng thứ Hai kế tiếp", (faults.NEXT_MORNING, nightly.MAIN_CHECK): "trả lời sáng hôm sau"},
              "4b": {(faults.SYSTEM, faults.EVENING): "người của A kiểm tra mỗi tối"}}
PER_FAULT = (3, *SITUATIONS)
PAIRS = {6: ("B", "S2"), 7: ("C", "B")}  # these rows are not about the difference from A, and their name says so
# Row -> aspect, the condition under which its conclusion is true, the part of MLOps it comes from.
ROWS = {
    1: ("Độ chính xác", "một năm, một bệnh viện, dữ liệu đúng", "mọi phần làm đổi dự báo: chỉnh khoảng, huấn luyện lại; ở C thêm đổi mô hình"),
    2: ("Khoảng dự báo", "một năm, dữ liệu đúng, so với mức 80%; quy tắc khó kết luận khi chính A đã gần 80%", "chỉnh khoảng mỗi đêm; phép so với A gồm cả huấn luyện lại"),
    3: ("Dữ liệu sai", "khi có người sửa ngay trong tối", "kiểm tra dữ liệu mỗi đêm"),
    "4a": ("Dữ liệu sai, khi người của B và C trả lời muộn", "khi người của B và C xử lý vào sáng thứ Hai kế tiếp, cùng lịch với người của A", "kiểm tra dữ liệu mỗi đêm"),
    "4b": ("Dữ liệu sai, khi người của A kiểm tra mỗi tối", "khi người của A kiểm tra mỗi tối, trước khi có dự báo; người của B và C sửa ngay trong tối", "kiểm tra dữ liệu mỗi đêm"),
    5: ("Hệ thống ngừng giữa đêm", "lượt chạy tối hôm sau vẫn diễn ra đúng lịch", "ghi trọn từng đêm và chạy bù"),
    6: ("Huấn luyện lại, B so với S2", "một năm, dữ liệu đúng; so B với S2, không so với A", "huấn luyện lại theo lịch"),
    7: ("Cảnh báo và đổi mô hình, C so với B", "một năm, dữ liệu đúng; so C với B, không so với A", "cảnh báo, so mô hình, chạy thử song song, đổi mô hình"),
    8: ("Công của người", "khi người của A kiểm tra mỗi tuần một lần", "kiểm tra tự động thay cho kiểm tra định kỳ"),
    9: ("Thời gian máy", "chỉ là thời gian máy của năm không có lỗi, một lần đo", "toàn bộ hệ thống chạy hằng đêm"),
}
# Kind of policy -> a test that brings the model before the one in use back under that very policy. There is none: tests/test_controls.py
# does it in the loop without a policy, and `controls.rollback` needs a promotion and a gate that the policies do not record.
ROLLBACK_TESTS: dict[str, str] = {}


class Missing(Exception):
    """A number that a rule needs is not in the folders."""


class Studies:
    """The two folders, by table. `s`: the values of the study."""

    def __init__(self, policy: Path, fault: Path, s: dict, commit: str):
        self.policy, self.fault, self.s, self.commit, self.kept = policy, fault, s, commit, {}
        self.a, self.b, self.c = nightly.policies_of(s)
        self.kinds = s["policies"]
        self.others = [name for name in self.kinds if name != self.a]

    def table(self, name: str, folder: Path | None = None) -> pd.DataFrame:
        path = (folder or self.policy) / f"{name}.csv"
        if path not in self.kept:
            if not path.is_file():
                raise Missing(f"thiếu tệp {path.name}")
            self.kept[path] = pd.read_csv(path, low_memory=False)
        return self.kept[path]

    def one(self, name: str, folder: Path | None = None, **keys) -> pd.Series:
        """The only row with these keys."""
        t = self.table(name, folder)
        if lacking := keys.keys() - set(t):
            raise Missing(f"{name}.csv không có cột {', '.join(sorted(lacking))}")
        if keys:
            t = t[(t[list(keys)] == pd.Series(keys)).all(axis=1)]
        if len(t) != 1:
            raise Missing(f"{name}.csv có {len(t)} dòng{' cho ' if keys else ''}{', '.join(map(str, keys.values()))}, cần đúng một")
        return t.iloc[0]

    def of_kind(self, kind: str) -> str:
        """The name of a rung between A and B, if the study ran it."""
        if name := next((n for n, k in self.kinds.items() if k == kind), None):
            return name
        raise Missing(f"phép so này không có trong thư mục: nghiên cứu không chạy {S_NAMES[kind]}")

    def served(self, name: str) -> pd.DataFrame:
        """What the user saw on every scored day, in the form the study scores."""
        t = self.table("daily_scores")
        t = t[t["policy"] == name].assign(date=lambda x: pd.to_datetime(x["date"])).set_index("date")
        f = nightly.views(t, self.s["quantiles"])["served"]
        if not f.index.equals(nightly.expected_days(self.s)[1]) or f.isna().any(axis=None):
            raise Missing(f"daily_scores.csv không có đủ các ngày được chấm của {name}")
        return f

    @functools.cache  # asked for by several rows, and a bootstrap takes seconds
    def pinball(self, name: str, reference: str) -> tuple[dict, str]:
        """The comparison of the study and what the table says about it."""
        pairs = self.table("comparisons")
        if ((pairs["policy"] == name) & (pairs["against"] == reference)).any():
            c = self.one("comparisons", policy=name, against=reference).to_dict()
        else:
            c = nightly.comparison({n: self.served(n) for n in (name, reference)}, name, reference, self.s)
        if c["verdict"] not in OF_PINBALL:
            raise Missing(f"comparisons.csv không có kết luận cho {name} so với {reference}")
        said = OF_PINBALL[c["verdict"]]
        numbers(c, "gain", "gain_low", "gain_high")
        return c, NOT_ENOUGH if (said == BETTER and basis.clearly(c) != 1) or (said == WORSE and basis.clearly(c) != -1) else said

    @functools.cache
    def coverage(self, name: str, reference: str) -> tuple[dict, str]:
        """How much nearer the share of days inside the range is to its level, by the signed comparison of change 54, and what
        that says together with the pinball of the same range."""
        q = self.s["quantiles"]
        mine, theirs = self.served(name), self.served(reference)
        if usage.same_forecast(theirs[q], mine[q]):  # first of all: equal forecasts have no difference to estimate
            return {"gain": 0.0}, SAME
        inside, reference_inside = (f["y_true"].between(f[q[0]], f[q[-1]]).astype(float) for f in (mine, theirs))
        level = q[-1] - q[0]
        c, (_, pinball) = basis.nearer(reference_inside, inside, (level, level), self.s["bootstrap"]), self.pinball(name, reference)
        return c, {1: MIXED if pinball == WORSE else BETTER, -1: MIXED if pinball == BETTER else WORSE, 0: NOT_ENOUGH}[basis.clearly(c)]


def numbers(row, *columns) -> list[float]:
    """These cells, each a real number. An empty one is never taken as 0."""
    found = [pd.to_numeric(row.get(c), errors="coerce") for c in columns]
    if wrong := [c for c, v in zip(columns, found) if pd.isna(v)]:
        raise Missing(f"không có số ở cột {', '.join(wrong)}")
    return [float(v) for v in found]


def other_blocks(c: dict, s: dict) -> str:
    """The block lengths beside the main one that do not say the same."""
    if other := [str(b) for b in s["bootstrap"]["sensitivity_block_days"] if basis.clearly(c, f"_block{b}") != basis.clearly(c)]:
        return f"khối {' và '.join(other)} ngày cho kết luận khác khối {s['bootstrap']['block_days']} ngày"
    return ""


def gain(c: dict, unit: float = 1) -> dict:
    return {k: c[k] * unit for k in ("gain", "gain_low", "gain_high")}


def said(notes) -> str:
    return "; ".join(filter(None, notes))


# --- the rows ---------------------------------------------------------------------------------------------------------
# Each gives the numbers of every policy by itself, so that they are also shown where the rule has no answer, and
# `judge`: what the rule says about one policy.
def of_metrics(f: Studies, name: str, **columns) -> dict:
    row = f.one("metrics", policy=name)
    return dict(zip(columns, numbers(row, *columns.values())))


SAME_DAYS = "dự báo người dùng thấy trùng nhau ở mọi ngày được chấm"  # a day without a real demand has no score, so it cannot make a policy better or worse


def row_1(f: Studies, name: str, _) -> dict:
    c, conclusion = f.pinball(name, f.a)
    return {"against": f.a, "conclusion": conclusion, **gain(c), "note": other_blocks(c, f.s)}


def row_2(f: Studies, name: str, _) -> dict:
    c, conclusion = f.coverage(name, f.a)
    if conclusion == SAME:
        return {"against": f.a, "conclusion": SAME, **c, "note": SAME_DAYS}
    pinball = f.pinball(name, f.a)[1]
    return {"against": f.a, "conclusion": conclusion, **gain(c, 100), "note": said([f"pinball trên khoảng này: {pinball}", other_blocks(c, f.s)])}


HARMS = {"recovered": "khôi phục", "wrong_days": "dự báo sai", "missing_days": "dự báo thiếu", "total_deviation": "tổng độ lệch (túi)"}


def of_change_33(f: Studies, name: str, fault: str) -> str:
    row = f.one("verdicts", f.fault, policy=name, against=f"{f.a}, {nightly.MAIN_CHECK} check", fault=fault)
    return OF_FAULT.get(row["verdict"], NOT_ENOUGH)


def harm(stored: str, mine: list[float], theirs: list[float]) -> str:
    """Both lists: injections, then HARMS. Better only if nothing got worse (change 59). `stored`: the verdict of change 33, which
    has none where an injection is missing."""
    if stored == NOT_ENOUGH or mine[0] != theirs[0] or not mine[0]:
        return NOT_ENOUGH
    return by_count([-mine[1], *mine[2:]], [-theirs[1], *theirs[2:]], WORSE)  # more recovered is less harm


def harm_of(f: Studies, name: str, fault: str) -> list[float]:
    return numbers(f.one("summary", f.fault, policy=name, check=faults.main_check(f.s, name), fault=fault), "injected", *HARMS)


def row_3(f: Studies, name: str, fault: str) -> dict:
    return {"against": f.a, "conclusion": harm(of_change_33(f, name, fault), harm_of(f, name, fault), harm_of(f, f.a, fault))}


def answered(f: Studies, name: str, fault: str, situation: tuple[str, str]) -> tuple[str, list[float], list[float]]:
    """The verdict of change 33 in this situation, and the numbers of the policy and of A."""
    row = f.one("controls", f.fault, policy=name, fault=fault, check=situation[0], **{f"check_of_{f.a}": situation[1]})
    return OF_FAULT.get(row["verdict"], NOT_ENOUGH), numbers(row, "injected", *HARMS), beside_it(f, row)


def beside_it(f: Studies, row) -> list[float]:
    return numbers(row, *(f"{n}_of_{f.a}" for n in ("injected", *HARMS)))


def of_a_in(f: Studies, fault: str, situation: tuple[str, str]) -> list[float]:
    """The numbers of A in this situation stand in the line of every policy. A gap in one line hides nothing of the others."""
    for name in (others := sorted(f.others, key=lambda n: n != f.b)):
        try:
            return beside_it(f, f.one("controls", f.fault, policy=name, fault=fault, check=situation[0], **{f"check_of_{f.a}": situation[1]}))
        except Missing:
            if name == others[-1]:
                raise


def row_4(row: str):
    def judge(f: Studies, name: str, fault: str) -> dict:
        """The first situation decides, whatever row 3 says. One beside it that is not there takes nothing away."""
        first, *beside = SITUATIONS[row]
        notes = []
        for situation in beside:
            try:
                stored, mine, theirs = answered(f, name, fault, situation)
                notes.append(f"nếu {SITUATIONS[row][situation]}: {harm(stored, mine, theirs)} ({', '.join(f'{k} {number(v)}' for k, v in zip(HARMS.values(), mine[1:]))})")
            except Missing as why:
                notes.append(f"nếu {SITUATIONS[row][situation]}: {NOT_ENOUGH} ({why})")
        return {"against": f.a, "conclusion": harm(*answered(f, name, fault, first)), "note": said(notes)}
    return judge


def row_5(f: Studies, name: str, _) -> dict:
    return row_3(f, name, faults.OUTAGE)  # an outage leaves days without a forecast: here above all they must not be hidden in a sum


def refits_beside(f: Studies) -> str:
    t = f.table("refits")
    t = t[t["policy"] == f.b]
    count = t["verdict"].value_counts()
    gate = f"; cổng chặn {number(numbers(f.one('metrics', policy=f.b), 'blocked_refits')[0])} lần, khi đó bản cũ vẫn được dùng" if f.s.get("refit_gate") else ""
    return (f"refits.csv, {len(t)} lần huấn luyện lại của {f.b}, bản mới so với bản cũ: tốt hơn rõ ràng {count.get(usage.BETTER, 0)}, kém hơn rõ ràng {count.get(usage.WORSE, 0)}, "
            f"chưa phân biệt được {count.get(usage.NOT_TOLD_APART, 0)}, dự báo trùng nhau {count.get(usage.NO_DIFFERENCE, 0)}, quá ngắn để so {int(t['verdict'].isna().sum())}{gate}")


def without_part(name: str) -> dict:
    return {"against": None, "conclusion": NO_PART, "note": f"{name} không có phần này"}


def row_6(f: Studies, name: str, _) -> dict:
    if f.kinds[name] in (CHECKED, ADJUSTED):
        return without_part(name)
    if name == f.c:
        return {"against": None, "conclusion": SHARED, "note": f"{f.c} huấn luyện lại theo cùng lịch; số và kết luận ở ô của {f.b}"}
    try:
        beside = refits_beside(f)
    except Missing as why:
        beside = str(why)
    try:
        reference = f.of_kind(ADJUSTED)
        c, conclusion = f.pinball(f.b, reference)
        of_reference = f"pinball của {reference}: {number(of_metrics(f, reference, x='pinball')['x'])}"
    except Missing as why:
        return {"against": S_NAMES[ADJUSTED], "conclusion": NOT_ENOUGH, "note": said([str(why), beside])}
    return {"against": reference, "conclusion": conclusion, **gain(c), "note": said([of_reference, other_blocks(c, f.s), beside])}


def row_7(f: Studies, name: str, _) -> dict:
    if name != f.c:
        return without_part(name)
    switches, = numbers(f.one("metrics", policy=name), "switches")
    q = f.s["quantiles"]
    if usage.same_forecast(f.served(f.b)[q], f.served(name)[q]):  # first of all, and the forecasts themselves, not what a table says of them
        why = f"dù mô hình đã đổi {number(switches)} lần" if switches else "vì không có lần đổi mô hình nào: năm này không cho biết giá trị của phần này"
        return {"against": f.b, "conclusion": SAME, "gain": 0.0, "note": f"{SAME_DAYS}, {why}"}
    if not switches:
        return {"against": f.b, "conclusion": NOT_ENOUGH, "note": f"bằng chứng tự mâu thuẫn: không lần đổi nào mà dự báo của {f.c} khác {f.b}"}
    c, conclusion = f.pinball(name, f.b)
    return {"against": f.b, "conclusion": conclusion, **gain(c), "note": other_blocks(c, f.s)}


ACTIONS = ("checks", "confirmations", "corrections", "reruns", "reruns_after_confirmation")


def work(f: Studies, name: str) -> dict:
    """Actions of a person in the year with right data, and those that the data faults of the study caused (see the top of this file)."""
    check, once = faults.main_check(f.s, name), name == f.a
    confirmed, reruns = numbers(f.one("metrics", policy=name), "confirmations", "reruns_of_real_days")
    rows = [f.one("summary", f.fault, policy=name, check=check, fault=fault) for fault in faults.FAULTS]
    routine = {numbers(r, "routine_checks_in_the_year")[0] for r in rows}
    if routine != {float(faults.routine_checks(f.s, check))}:
        raise Missing(f"summary.csv ghi số lần kiểm tra định kỳ của {name} không đúng với lịch")
    caused = 0.0
    for r in rows:
        if "reruns_after_confirmation" not in r and r["confirmations"] == 0:  # a study from before change 56: nothing was confirmed, so no night ran again for it
            r = pd.concat([r, pd.Series({"reruns_after_confirmation": 0})])
        total, checks, *others = numbers(r, "manual_actions", *ACTIONS)
        if total != checks + sum(others) or (once and checks):
            raise Missing(f"summary.csv: số thao tác của {name} không bằng tổng các phần, hoặc đếm lần kiểm tra định kỳ hai lần")
        caused += total
    return {"khi dữ liệu đúng": routine.pop() + confirmed + reruns, f"riêng do {int(sum(numbers(r, 'injected')[0] for r in rows))} lỗi gây ra": caused}


def by_count(mine: list[float], theirs: list[float], more_is: str = DEARER) -> str:
    """Better: nothing higher and something lower. The mirror image: `more_is`. A tie in one of them alone is no second direction."""
    less, more = ([beyond_rounding(sign * (b - a), a, b) for a, b in zip(mine, theirs)] for sign in (1, -1))
    return MIXED if any(less) and any(more) else BETTER if any(less) else more_is if any(more) else SAME


def row_8(f: Studies, name: str, _) -> dict:
    if NOT_ENOUGH in {of_change_33(f, name, fault) for fault in faults.FAULTS}:
        raise Missing("không đủ các lần đưa lỗi")
    tried = {n: [numbers(f.one("summary", f.fault, policy=n, check=faults.main_check(f.s, n), fault=fault), "injected", "detected") for fault in faults.FAULTS] for n in (name, f.a)}
    if any(x != y or not x for (x, _), (y, _) in zip(tried[name], tried[f.a])):
        raise Missing(f"{name} và {f.a} không nhận cùng số lỗi ở từng loại, hoặc có loại không đưa vào được lần nào")
    mine, theirs = work(f, name), work(f, f.a)
    # A fault that nobody notices costs no action, so it must stand beside the count.
    unseen = ", ".join(f"{n} {int(sum(x - seen for x, seen in rows))}" for n, rows in tried.items())
    return {"against": f.a, "conclusion": by_count(list(mine.values()), list(theirs.values())), "note": f"lỗi không ai nhận ra thì không tốn thao tác nào: {unseen}"}


def machine(f: Studies, name: str) -> tuple[float, str]:
    """The seconds that were measured, and what has no time, if anything: then they are a lower bound."""
    if name == f.a:
        row, counts, parts = f.one("script_time", f.fault), ("nights",), ("setup_seconds", "night_seconds")
    else:
        row, counts, parts = f.one("metrics", policy=name), ("evenings_timed", "attempts_without_a_time"), ("evening_seconds", "first_fit_seconds", "warm_up_seconds")
    found = {c: pd.to_numeric(row.get(c), errors="coerce") for c in (*counts, *parts)}
    if blank := [c for c, v in found.items() if pd.isna(v)]:  # its seconds are not known, and the others stay known
        if set(parts) <= set(blank):
            raise Missing(f"không có số ở cột {', '.join(blank)}")
        return sum(float(found[c]) for c in parts if c not in blank), f"không có số ở cột {', '.join(blank)}"
    nights, cut, seconds = found[counts[0]], found.get("attempts_without_a_time", 0), [float(found[c]) for c in parts]
    lost = f.s["calendar"]["forecast_days"] - nights
    if lost < 0:
        raise Missing(f"có thời gian của nhiều đêm hơn số đêm trong năm của {name}")
    return sum(seconds), f"{int(lost)} đêm và {int(cut)} lượt chạy không có thời gian" if lost or cut else ""


def other_machines(f: Studies) -> str:
    """The seconds of A come from the fault study and those of the others from the policy study, and each may have moved."""
    kept = [nightly.machines(json.loads(path.read_text(encoding="utf-8"))) for folder in (f.policy, f.fault) if (path := folder / nightly.LIBRARIES).is_file()]
    every = [m for ms in kept for m in ms]
    seen = [m for i, m in enumerate(every) if m not in every[:i]]
    if len(kept) < 2 or not all(kept) or len(seen) < 2:
        return ""
    return f"hai nghiên cứu được đo trên {len(seen)} máy khác nhau: " + " và ".join(f"{m['cpu']}, {m['cores']} nhân, {m['architecture']}" for m in seen)


def row_9(f: Studies, name: str, _) -> dict:
    (mine, gap), (theirs, gap_of_a) = machine(f, name), machine(f, f.a)
    if gap or gap_of_a:
        # What has no time only adds seconds: a policy whose known part is already more than all of A costs more, whatever is missing.
        surely = not gap_of_a and beyond_rounding(mine - theirs, mine, theirs)
        judged = {"conclusion": DEARER if surely else NOT_ENOUGH, "note": said([f"{n}: {x}, nên số giây là mức thấp nhất" if x else "" for n, x in ((name, gap), (f.a, gap_of_a))])}
    else:
        judged = {"conclusion": by_count([mine], [theirs]), "gain": theirs - mine, "note": ""}
    return {"against": f.a, **judged, "note": said([judged["note"], other_machines(f)])}


def shown(f: Studies, row: int, name: str, fault: str | None) -> dict:
    """The numbers of one policy in one row."""
    if row in (1, 6):
        return of_metrics(f, name, pinball="pinball", MAE="mae") | (of_metrics(f, name, **{"số lần huấn luyện lại": "fits_in_the_year"}) if row == 6 and name != f.c else {})
    if row == 2:
        return {"độ phủ (%)": 100 * of_metrics(f, name, x="coverage_80")["x"], **of_metrics(f, name, pinball="pinball", **{"độ rộng (túi)": "mean_width"})}
    if row in (5, *PER_FAULT):
        if row in (3, 5):
            found = harm_of(f, name, faults.OUTAGE if row == 5 else fault)
        else:
            first = next(iter(SITUATIONS[row]))
            found = of_a_in(f, fault, first) if name == f.a else answered(f, name, fault, first)[1]
        return dict(zip(("số lần đưa vào", *HARMS.values()), found))
    if row == 7:
        return of_metrics(f, name, **{"cảnh báo": "alerts", "so mô hình": "comparisons", "đề xuất": "proposals", "đổi": "switches", "từ chối": "rejections"})
    if row == 8:
        return work(f, name)
    seconds, gap = machine(f, name)
    return {f"giây, ít nhất ({gap})" if gap else "giây": seconds}


JUDGES = {1: row_1, 2: row_2, 3: row_3, **{row: row_4(row) for row in SITUATIONS}, 5: row_5, 6: row_6, 7: row_7, 8: row_8, 9: row_9}


def rung(f: Studies, row: int, fault: str | None, lacking: dict) -> dict:
    """Beside rows 2 and 3: the part alone, by the rule of the same row. `lacking`: the policies with an empty cell, and why."""
    kind, below = (ADJUSTED, CHECKED) if row == 2 else (CHECKED, None)
    label = "S2 so với S1" if row == 2 else f"S1 so với {f.a}"
    try:
        name = f.of_kind(kind)
        reference = f.of_kind(below) if row == 2 else f.a
        if gaps := [lacking[n] for n in (name, reference) if n in lacking]:
            raise Missing(said(dict.fromkeys(gaps)))
        return {"rung": label, "rung_conclusion": f.coverage(name, reference)[1] if row == 2 else row_3(f, name, fault)["conclusion"], "rung_note": ""}
    except Missing as why:
        return {"rung": label, "rung_conclusion": NOT_ENOUGH, "rung_note": str(why)}


def aspects(f: Studies, only=tuple(ROWS)) -> pd.DataFrame:
    """Every row for every policy but A. A row whose numbers are not there stays, and says what is missing."""
    rows = []
    for row, (aspect, condition, part) in ((n, ROWS[n]) for n in only):
        for fault in faults.FAULTS if row in PER_FAULT else [faults.OUTAGE if row == 5 else None]:
            cells, lacking = {}, {}
            for name in f.kinds:
                try:
                    cells[name] = shown(f, row, name, fault)
                except Missing as why:
                    cells[name] = {}
                    lacking[name] = str(why)
            for name in f.others:
                try:
                    judged = JUDGES[row](f, name, fault)
                except Missing as why:
                    judged = {"against": PAIRS[row][1] if row in PAIRS else f.a, "conclusion": NOT_ENOUGH, "note": str(why)}
                if judged["conclusion"] in (BETTER, WORSE, DEARER, MIXED) and {name, judged["against"]} & lacking.keys():  # no direction beside an empty cell
                    judged["conclusion"] = NOT_ENOUGH
                about = [] if judged["conclusion"] in (NO_PART, SHARED) else [lacking[n] for n in dict.fromkeys((f.a, f.b, name)) if n in lacking]  # B too: C is held against it
                judged["note"] = said(dict.fromkeys([*filter(None, [judged.get("note")]), *(x for x in about if x not in (judged.get("note") or ""))]))
                rows.append({"row": row, "aspect": aspect, "fault": FAULT_NAMES.get(fault), "policy": name, **{k: json.dumps(v, ensure_ascii=False) for k, v in cells.items()},
                             **dict.fromkeys(("against", "conclusion", "gain", "gain_low", "gain_high")), "condition": condition, "part": part,
                             **dict.fromkeys(("rung", "rung_conclusion", "rung_note")), **(rung(f, row, fault, lacking) if row in (2, 3) else {}), **judged})
    return pd.DataFrame(rows)


# --- yes or no --------------------------------------------------------------------------------------------------------
QUESTIONS = ("Từ một dự báo bất kỳ, có tìm được đúng dữ liệu, mã nguồn và mô hình không?", "Làm lại đêm đó có ra cùng con số không?", "Quay về mô hình trước có làm được không?")
A_KEEPS_NOTHING = ("tập lệnh của A chỉ ghi dự báo và một mô hình, không lưu phiên bản dữ liệu hay mã nguồn. Các dòng của A trong nights.csv và restored.csv là của vòng lặp mà nghiên cứu "
                   "cho A đi qua (thay đổi 7), không phải của quy trình A")


def passes(test: str) -> bool:
    """Run the test: that it exists does not say that it passes."""
    return not subprocess.run([sys.executable, "-m", "pytest", "-q", test], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")}, capture_output=True).returncode


def found_again(f: Studies, name: str) -> tuple[bool, str, str]:
    """Every night of the year, not only the restored one: its run in the log of the fault study, and its data, commit, recipe
    and model in what the policy study kept."""
    evidence = "nights.csv (run_problem); tools/run_fault_study.py::lost_origin trên mọi đêm; tests/test_fault_study.py::test_a_night_whose_origin_is_lost_is_not_made_again"
    days, log = nightly.expected_days(f.s)[0], f.table("nights", f.fault)
    log = log[log["policy"] == name]
    if problem := nightly.not_complete(log, nightly.expected(date=days)):
        raise Missing(f"nights.csv không đủ các đêm ({problem})")
    home = f.policy / "runs" / name
    if not (home / "ops.yaml").is_file() or not (home / "mlflow.db").is_file():
        raise Missing(f"thiếu kho của {name} trong runs/")
    lost = {str(d.date()) for d in days if faults.lost_origin(home, d, f.commit)} | set(log.loc[log["run_problem"].notna(), "date"])
    return not lost, evidence, f"{len(days) - len(lost)} trên {len(days)} đêm tìm được đủ" + (f"; thiếu từ {min(lost)}" if lost else "")


def made_again(f: Studies, name: str) -> tuple[bool, str, str]:
    """Yes only if both nights of change 56 give the same numbers again."""
    evidence = "restored.csv; tests/test_fault_study.py::test_a_night_whose_origin_is_lost_is_not_made_again"
    same, notes = True, []
    for night in faults.nights_to_restore(f.s, faults.fault_days(f.s, faults.main_day())[0]):
        try:
            row = f.one("restored", f.fault, policy=name, night=str(night.date()))
            if pd.isna(row["problem"]):
                apart, = numbers(row, "largest_difference")
        except Missing as why:
            same, about = False, f"không có bằng chứng ({why})"
        else:
            good = pd.isna(row["problem"]) and apart <= f.s["agreement_tolerance"]
            same, about = same and good, row["problem"] if pd.notna(row["problem"]) else f"lệch lớn nhất {apart:g}"
        notes.append(f"đêm {night.date()}: {about}")
    return same, evidence, said([*notes, f"chỉ thử hai đêm này trong {f.s['calendar']['forecast_days']} đêm"])


def rolled_back(f: Studies, name: str) -> tuple[bool, str, str]:
    kind = f.kinds[name]
    if not (test := ROLLBACK_TESTS.get(kind)):
        return False, "", f"không có phép thử nào cho chính sách này. tests/test_controls.py chỉ thử vòng lặp không theo chính sách của {name}"
    return passes(test), test, "đã chạy phép thử khi tạo bảng"


def traceability(f: Studies, recommended: str | None = None) -> pd.DataFrame:
    rows = []
    for question, ask in zip(QUESTIONS, (found_again, made_again, rolled_back)):
        for name in filter(None, (f.a, recommended, f.b, f.c)):
            if name == f.a:
                yes, evidence, note = False, "tools/run_fault_study.py::traditional_night", "A chỉ có một mô hình cả năm, không có mô hình trước" if ask is rolled_back else A_KEEPS_NOTHING
            else:
                try:
                    yes, evidence, note = ask(f, name)
                except Missing as why:
                    yes, evidence, note = False, "", f"không có bằng chứng: {why}"
            rows.append({"question": question, "policy": name, "answer": YES if yes else NO, "evidence": evidence, "note": note})
    return pd.DataFrame(rows)


# --- in words ---------------------------------------------------------------------------------------------------------
def named(rows: pd.DataFrame) -> str:
    """The aspects of these rows, faults of one row together, with the condition that must always stand beside it."""
    out = []
    for row, group in rows.groupby("row", sort=False):
        aspect, condition, _ = ROWS[row]
        extra = [", ".join(group["fault"].dropna())] if row in PER_FAULT else []
        out.append(aspect[0].lower() + (aspect[1:] if row in PAIRS else aspect[1:].replace(",", "")) + (f" ({'; '.join([*extra, *([condition] if row in (3, 8) else [])])})" if row in (*PER_FAULT, 8) else ""))
    return ", ".join(out) or "không khía cạnh nào"


def sentence(table: pd.DataFrame, name: str, a: str, trial: bool) -> str:
    mine = table[(table["policy"] == name) & (table["conclusion"] != NO_PART)]
    if unknown := set(mine["conclusion"]) - {x for _, xs in IN_THE_SENTENCE for x in xs}:
        raise ValueError(f"Not a conclusion of the table: {unknown}")
    return (f"[{TRIAL}] " if trial else "") + f"{name} so với {a}: " + "; ".join(f"{words} ở {named(mine[mine['conclusion'].isin(which)])}" for words, which in IN_THE_SENTENCE if words != SHARED or SHARED in set(mine["conclusion"])) + "."


def number(v: float, digits: int = 3) -> str:
    """As it is written in Vietnamese; whole numbers without decimals."""
    text = f"{v:.0f}" if float(v).is_integer() else f"{v:.{digits}f}"
    return text.replace("-", "−").replace(".", ",")


def as_text(table: pd.DataFrame, trace: pd.DataFrame, sentences: pd.DataFrame, f: Studies, trial: bool, origin: str) -> str:
    """Markdown. One line per aspect, B and C side by side; then the conclusions of every rung."""
    line = lambda cells: "| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |"  # noqa: E731
    main = (f.a, f.b, f.c)
    title = f"MLOps so với cách làm đơn giản, năm {f.s['year']}" + (f" ({TRIAL})" if trial else "")
    out = [f"# {title}", "", *([f"**{TRIAL.capitalize()}:** thư mục không được kiểm tra là đã xong, không dùng làm kết quả.", ""] if trial else []), *sentences["sentence"].map(lambda x: f"- {x}"), "", "## Từng khía cạnh", "",
           line(["Hàng", "Khía cạnh", *main, f"{f.b} so với {f.a}", f"{f.c} so với {f.a}", "Điều kiện", "Phần tạo ra"]), line(["---"] * 9)]
    notes = []
    for (row, fault), pair in table[table["policy"].isin(main)].groupby(["row", "fault"], sort=False, dropna=False):
        first, name = pair.iloc[0], f"Hàng {row}" + (f", {fault}" if pd.notna(fault) else "")
        cells = ["; ".join(f"{k} {number(v)}" for k, v in json.loads(first[label]).items()) or "không có số" for label in main]
        verdicts = []
        for _, r in pair.iterrows():
            away = "" if r["against"] == f.a or pd.isna(r["against"]) else f" ({r['policy']} so với {r['against']})"
            amount = "" if pd.isna(r["gain"]) else f" {number(r['gain'])}" + ("" if pd.isna(r["gain_low"]) else f" [{number(r['gain_low'])}; {number(r['gain_high'])}]")
            verdicts.append(f"**{r['conclusion']}**{away}{amount}")
        out.append(line([row, first["aspect"] + (f": {fault}" if pd.notna(fault) else ""), *cells, *verdicts, first["condition"], first["part"]]))
        said_ = {r["policy"]: r["note"] for _, r in pair.iterrows() if r["note"]}
        if len(said_) == len(pair) and len(set(said_.values())) == 1:
            said_ = {" và ".join(said_): next(iter(said_.values()))}
        notes += [f"- {name}, {who}: {text}." for who, text in said_.items()]
        if pd.notna(first["rung"]):
            notes.append(f"- {name}, riêng phần này, {first['rung']}: {first['rung_conclusion']}{'; ' + first['rung_note'] if first['rung_note'] else ''}.")
    boot = f.s["bootstrap"]
    out += ["", f"Chênh lệch: số dương là chính sách làm tốt hơn bên được so. Trong ngoặc vuông là khoảng tin cậy 95% (bootstrap theo cặp, khối {boot['block_days']} ngày). Hàng 2 tính bằng điểm phần trăm gần mức 80% hơn; hàng 9 bằng giây.",
            "", "## Kết luận của từng bậc", "", line(["Hàng", "Khía cạnh", *f.others]), line(["---"] * (2 + len(f.others))),
            *(line([row, ROWS[row][0] + (f": {fault}" if pd.notna(fault) else ""), *each.set_index("policy")["conclusion"].loc[f.others]]) for (row, fault), each in table.groupby(["row", "fault"], sort=False, dropna=False)),
            "", f"So với {f.a}, trừ hàng 6 và 7: tên hàng ghi cặp được so. “{NO_PART}”: chính sách không có phần này. Số và ghi chú của từng ô nằm trong aspects.csv.",
            *([] if len(f.others) > 2 else ["Nghiên cứu này không chạy S1 và S2."]),
            "", "## Ghi chú của từng hàng", "", *notes, "", "## Truy vết", "", line(["Câu hỏi", "Chính sách", "Trả lời", "Bằng chứng", "Ghi chú"]), line(["---"] * 5),
            *(line([r["question"], r["policy"], f"**{r['answer']}**", r["evidence"] or "không có", r["note"]]) for _, r in trace.iterrows()), "", origin, ""]
    return "\n".join(out)


# --- the two folders ----------------------------------------------------------------------------------------------------
def finished(policy: Path, fault: Path) -> Studies:
    """Two finished studies of this commit that belong together, or nothing. The same questions as in tools/run_fault_study.py."""
    known = faults.known_study(policy)
    s = known["values"]
    commit, version = nightly.check_commit(nightly.read(nightly.CONFIG), s["year"]), study.data_version()
    faults.same_origin(known, commit, version)
    nightly.check_seal(policy, s["year"])
    nightly.refuse_other_libraries(policy)
    nightly.refuse_incomplete(policy, nightly.incomplete_tables(policy, s))
    if not (fault / "study.yaml").is_file():
        raise SystemExit(f"{fault} is not a finished fault study")
    of_faults, day = nightly.read(fault / "study.yaml"), faults.main_day()
    wanted = {"commit": commit, **version, "values": s, "fault_day_of_month": day}
    if wrong := [k for k, v in wanted.items() if nightly.in_order(of_faults.get(k)) != nightly.in_order(v)]:
        raise SystemExit(f"{fault} is not the main fault study of this commit, data and settings (different: {', '.join(wrong)})")
    if of_faults["policy_study"]["content_sha256"] != faults.content_hash(policy):
        raise SystemExit(f"{fault} was made from another policy study than {policy}")
    nightly.check_seal(fault, s["year"])
    nightly.refuse_other_libraries(fault)
    nightly.refuse_incomplete(fault, faults.incomplete_tables(fault, policy, s, day, {"commit": commit, **version}))
    return Studies(policy, fault, s, commit)


def trial_of(policy: Path, fault: Path) -> Studies:
    """Folders of any commit. A policy folder without its study.yaml is read with the values of the fault study."""
    known = next((nightly.read(folder / "study.yaml") for folder in (policy, fault) if (folder / "study.yaml").is_file()), None)
    if known is None:
        raise SystemExit("Neither folder has a study.yaml, so nobody can say which settings they were made with")
    if nightly.locked(known["values"]["year"]):
        raise SystemExit(f"{known['values']['year']} has a locked protocol: its results are read only from finished studies")
    return Studies(policy, fault, known["values"], known.get("policy_study", known)["commit"])


def make(f: Studies, trial: bool, recommended: str | None = None) -> dict[str, str]:
    """File name -> content. `recommended`: a rung between A and B that gets a sentence of its own."""
    if recommended and f.kinds.get(recommended) not in S_NAMES:
        raise SystemExit(f"The study did not run {recommended}, so nothing can be said about it")
    table, trace = aspects(f), traceability(f, recommended)
    sentences = pd.DataFrame([{"policy": name, "sentence": sentence(table, name, f.a, trial)} for name in filter(None, (recommended, f.b, f.c))])
    seals = "; ".join(f"{what} `{folder.name}`" + ("" if trial else f", seal.json {nightly.seal_digest(folder)}") for what, folder in (("nghiên cứu chính sách", f.policy), ("nghiên cứu lỗi", f.fault)))
    origin = f"Nguồn ({TRIAL if trial else FINAL}): {seals}; commit của nghiên cứu {f.commit}. Tạo bởi tools/engineer_table.py, không sửa tay."
    csv = {name: t.assign(status=TRIAL if trial else FINAL).to_csv(index=False) for name, t in (("aspects.csv", table), ("traceability.csv", trace), ("sentences.csv", sentences))}
    return {**csv, "aspects.md": as_text(table, trace, sentences, f, trial, origin)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--policy-study", type=Path, required=True, help="finished output of tools/run_policy_study.py")
    ap.add_argument("--fault-study", type=Path, required=True, help="finished output of tools/run_fault_study.py on the main day")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--unsealed-trial", action="store_true", help="read folders that are not finished studies of this commit; every output says so")
    ap.add_argument("--recommended", choices=list(S_NAMES.values()), help="the rung that the method review recommends, if it is one of these")
    args = ap.parse_args()
    policy, fault, out = (p.resolve() for p in (args.policy_study, args.fault_study, args.output))
    if any(out.is_relative_to(d) or d.is_relative_to(out) for d in (policy, fault)):
        raise SystemExit("The output needs a folder of its own, outside the two studies")
    f = trial_of(policy, fault) if args.unsealed_trial else finished(policy, fault)
    files = make(f, args.unsealed_trial, args.recommended)
    if not args.unsealed_trial:  # reading changed nothing
        for folder in (policy, fault):
            nightly.check_seal(folder, f.s["year"])
    for name, text in files.items():
        nightly.write(out / name, text)
    print(files["aspects.md"])


if __name__ == "__main__":
    main()
