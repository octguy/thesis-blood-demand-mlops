"""Mẫu cấu hình dữ liệu thật (configs/templates/) phải "thay vào" được profile công khai (tài liệu 17)."""

import yaml

from bloodcast.profiles import check

PUB_LOG, PUB_OPS = (
    "configs/public/zenodo_daily.yaml",
    "configs/public/ops_zenodo_daily.yaml",
)


def _copy(tmp_path, template, name, **changes):
    cfg = yaml.safe_load(open(f"configs/templates/{template}", encoding="utf-8"))
    cfg.update(changes)
    p = tmp_path / name
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return str(p)


def test_templates_drop_in(tmp_path):
    log = _copy(tmp_path, "real_log.example.yaml", "hospital_log.yaml")
    errors, notes = check(PUB_LOG, log)
    assert errors == []
    assert any(
        "chưa có file dữ liệu" in n for n in notes
    )  # sổ thật chưa chép: chỉ là ghi chú
    ops = _copy(
        tmp_path, "real_ops.example.yaml", "hospital_ops.yaml", pipeline_config=log
    )
    assert check(PUB_OPS, ops)[0] == []


def test_check_rejects_drift_and_leaks(tmp_path):
    log = _copy(
        tmp_path,
        "real_log.example.yaml",
        "hospital_log.yaml",
        output_dir="reports/real",
        models=[{"name": "naive"}],
    )
    errors, _ = check(PUB_LOG, log)
    assert any("'models'" in e for e in errors)  # model khác → không so được
    assert any("output_dir" in e for e in errors)  # ghi ra reports/ → lộ dữ liệu
    leak = _copy(
        tmp_path,
        "real_log.example.yaml",
        "real_log.yaml",
        source={"name": "zenodo_platelet", "path": "x.csv"},
    )
    errors, _ = check(PUB_LOG, leak)
    assert any("'hospital'" in e for e in errors) and any(
        "nguồn công khai" in e for e in errors
    )
    ops = _copy(
        tmp_path,
        "real_ops.example.yaml",
        "hospital_ops.yaml",
        pipeline_config=log,
        quantile=0.8,
        store_dir="data/ops",
    )
    errors, _ = check(PUB_OPS, ops)
    assert any("'quantile'" in e for e in errors) and any(
        "store_dir" in e for e in errors
    )
    assert any(
        e.startswith(f"{log}: ") for e in errors
    )  # lỗi của cấu hình pipeline đi kèm


def test_dev_config_differs_only_in_years_and_names():
    """Bản dev (chọn thông số trên 2018) phải giống bản chính ở mọi thông số của vòng lặp."""
    from bloodcast.profiles import _diff

    load = lambda p: yaml.safe_load(open(p, encoding="utf-8"))  # noqa: E731
    diff = _diff(load(PUB_OPS), load("configs/public/ops_zenodo_dev2018.yaml"), set())
    assert set(diff) == {
        "display.data_source",
        "initial_validation.start",
        "initial_validation.end",
        "simulation.start",
        "simulation.end",
        "source_nrows",
        "tracking_role",
        "mlflow_tracking_uri",
        "store_name",
        "output_dir",
    }, diff


def test_dev_demo_loads_only_public_rows_through_2018(monkeypatch):
    import pytest

    from bloodcast import sources
    from bloodcast.ops.daily import load_context

    class ObservedSource(Exception):
        pass

    def inspect(cfg):
        assert cfg["name"] == "zenodo_platelet"
        assert cfg["start_date"] == "2016-01-01"
        assert cfg["nrows"] == 1096
        raise ObservedSource

    monkeypatch.setattr(sources, "load", inspect)
    with pytest.raises(ObservedSource):
        load_context("configs/public/ops_zenodo_dev2018.yaml")
