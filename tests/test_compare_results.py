import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from compare_results import compare

TABLE = "model,pinball,run_id\nridge,3.91827,abc\nlasso,0.0000012,def\n"


@pytest.mark.parametrize(("new", "wrong"), [
    (TABLE, 0), (TABLE.replace("abc", "xyz"), 0), (TABLE.replace("3.91827", "3.918270001"), 0), (TABLE.replace("0.0000012", "0.0000012005"), 0), (TABLE.replace("0.0000012", "0.0000011"), 1),
    (TABLE.replace("3.91827", "3.9183"), 1), (TABLE.replace("lasso", "ridge"), 1), (TABLE + "xgboost,4,ghi\n", 3), (TABLE.replace("3.91827", ""), 1)])
def test_a_table(tmp_path, new, wrong):
    (tmp_path / "a.csv").write_text(TABLE)
    (tmp_path / "b.csv").write_text(new)
    assert len(compare(tmp_path / "a.csv", tmp_path / "b.csv", 1e-6)[2]) == wrong


def test_a_decision(tmp_path):
    (tmp_path / "a.yaml").write_text("commit: a1\nchosen: {shadow_days: 28, runs: [x]}\n")
    (tmp_path / "b.yaml").write_text("commit: b2\nchosen: {shadow_days: 21, runs: [y]}\n")
    assert compare(tmp_path / "a.yaml", tmp_path / "b.yaml", 1e-6)[2] == [(".chosen.shadow_days", 28, 21)]
