"""Test: kết quả từ dữ liệu bệnh viện không được ghi vào thư mục commit lên git."""

import subprocess

import pytest
import yaml

from bloodcast import pipeline, sources
from bloodcast.ops import simulate
from bloodcast.ops.daily import load_context
from bloodcast.privacy import PRIVATE_REPORTS, ROOT, PrivacyError, check_output_dir

HOSPITAL = {"name": "hospital_daily", "path": "data/raw/x.csv"}
ZENODO = {"name": "zenodo_platelet", "path": str(ROOT / "data/external/x.csv")}
FORBIDDEN = ROOT / "reports" / "_privacy_test"


def _write(path, cfg):
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return str(path)


def _pipeline_config(source, output_dir):
    return {
        "source": source,
        "output_dir": str(output_dir),
        "experiment": "t",
        "features": {},
        "models": [],
        "series": [],
    }


@pytest.fixture
def no_reading(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("đã đọc dữ liệu trước khi kiểm tra quyền riêng tư")

    monkeypatch.setattr(sources, "load", fail)


@pytest.mark.parametrize(
    "name, source", [("a.yaml", HOSPITAL), ("hospital_x.yaml", ZENODO)]
)
def test_pipeline_run_refuses_reports_for_hospital(tmp_path, no_reading, name, source):
    with pytest.raises(PrivacyError):
        pipeline.run(_write(tmp_path / name, _pipeline_config(source, FORBIDDEN)))
    assert not FORBIDDEN.exists()  # chưa tạo gì trong reports/


def test_ops_run_refuses_reports_for_hospital(tmp_path, no_reading):
    inner = _write(
        tmp_path / "p.yaml", _pipeline_config(HOSPITAL, PRIVATE_REPORTS / "x")
    )
    ops = _write(
        tmp_path / "ops.yaml",
        {
            "pipeline_config": inner,
            "output_dir": str(FORBIDDEN),
            "simulation": {"start": "2019-01-01", "end": "2019-01-02"},
        },
    )
    with pytest.raises(PrivacyError):
        simulate.run(ops)
    assert not FORBIDDEN.exists()


def test_nightly_store_cannot_bypass_private_directory(
    tmp_path, no_reading, monkeypatch
):
    inner = _write(tmp_path / "pipe.yaml", _pipeline_config(HOSPITAL, PRIVATE_REPORTS))
    cfg = _write(
        tmp_path / "ops.yaml",
        {
            "pipeline_config": inner,
            "quantiles": [0.1, 0.5, 0.9],
            "store_dir": str(PRIVATE_REPORTS),
            "store_name": "test",
        },
    )
    monkeypatch.setenv("BLOODCAST_STORE_DIR", str(FORBIDDEN))
    with pytest.raises(PrivacyError):
        load_context(cfg)


@pytest.mark.parametrize(
    "out",
    [
        "reports/x",
        "docs/x",
        "data/private_reports/../../reports/x",
        "data/private_reports_old/x",
    ],
)
def test_only_private_reports_is_allowed(out):
    with pytest.raises(PrivacyError):
        check_output_dir(ROOT / out, HOSPITAL)


def test_public_source_reading_hospital_folder_is_private():
    with pytest.raises(PrivacyError):
        check_output_dir(
            ROOT / "reports/x",
            {"name": "zenodo_platelet", "path": str(ROOT / "data/raw/x.csv")},
        )


def test_allowed_cases():
    check_output_dir(PRIVATE_REPORTS / "run1", HOSPITAL, "configs/hospital_a.yaml")
    check_output_dir(
        ROOT / "reports/public-zenodo-daily", ZENODO, "configs/public/zenodo_daily.yaml"
    )


@pytest.mark.parametrize(
    "path",
    [
        "data/private_reports/a/predictions.csv",
        "data/private_reports/.gitkeep",
        "configs/hospital.yaml",
        "configs/hospital_x.yaml",
    ],
)
def test_git_ignores_hospital_paths(path):
    assert (
        subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT
        ).returncode
        == 0
    )
