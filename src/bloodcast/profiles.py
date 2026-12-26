"""Kiểm tra một cấu hình dữ liệu THẬT có "thay vào" được profile công khai không (tài liệu 17).

    python -m bloodcast.profiles check configs/public/zenodo_daily.yaml configs/hospital_log.yaml
    python -m bloodcast.profiles check configs/public/ops_zenodo_daily.yaml configs/hospital_ops.yaml

Hai điều được kiểm tra:
1. **Cùng một hệ thống**: mọi khối ngoài danh sách được phép khác (nguồn dữ liệu, khoảng thời gian, nơi ghi
   kết quả...) phải giống hệt profile công khai. Nhờ vậy kết quả trên sổ thật so được với kết quả công khai,
   và "chuyển sang dữ liệu thật" chỉ là đổi cấu hình rồi train lại, không sửa code.
2. **Riêng tư**: cấu hình thật phải tên `configs/hospital*.yaml`, dùng nguồn không công khai, và ghi mọi thứ
   (báo cáo, kho vận hành, MLflow) vào data/private_reports/.

Chỉ đọc hai file cấu hình (và kiểm tra file dữ liệu / lịch lễ có tồn tại), không đọc dữ liệu.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from .privacy import PRIVATE_REPORTS, PUBLIC_SOURCES, ROOT

# Khối được phép khác giữa profile công khai và profile thật. Khóa lồng nhau viết "cha.con".
# Biến ngoại sinh (thời tiết...) đi theo nguồn dữ liệu: Zenodo có thời tiết, sổ bệnh viện thì không.
PIPELINE_MAY_DIFFER = {
    "experiment",
    "source",
    "validation",
    "series",
    "features.holidays_file",
    "features.exogenous",
    "features.same_day_exogenous",
    "backtest.test_start",
    "output_dir",
    "mlflow_tracking_uri",
}
OPS_MAY_DIFFER = {
    "pipeline_config",
    "target_series",
    "display",
    "initial_validation",
    "simulation",
    "experiment",
    "mlflow_experiments",
    "registered_model",
    "store_dir",
    "store_name",
    "output_dir",
    "mlflow_tracking_uri",
}


def _load(path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _diff(a, b, may_differ: set, prefix: str = "") -> list[str]:
    """Các khóa (dạng "cha.con") có giá trị khác nhau, trừ khóa được phép khác."""
    out = []
    for k in sorted(set(a) | set(b), key=str):
        key = f"{prefix}{k}"
        if key in may_differ:
            continue
        va, vb = a.get(k), b.get(k)
        if isinstance(va, dict) and isinstance(vb, dict):
            out += _diff(va, vb, may_differ, f"{key}.")
        elif va != vb:
            out.append(key)
    return out


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def _private_dir(value: str | None) -> bool:
    return value is not None and _resolve(value).resolve().is_relative_to(
        PRIVATE_REPORTS
    )


def _sqlite_private(uri: str | None) -> bool:
    """MLflow của dữ liệu thật: chỉ chấp nhận sqlite trong data/private_reports/ (MLflow server ngoài là việc khác)."""
    return (
        bool(uri)
        and uri.startswith("sqlite:///")
        and _private_dir(uri.removeprefix("sqlite:///"))
    )


def check_pipeline(
    public: dict, real: dict, real_path: str
) -> tuple[list[str], list[str]]:
    errors, notes = [], []
    for key in _diff(public, real, PIPELINE_MAY_DIFFER):
        errors.append(
            f"'{key}' khác profile công khai (chỉ được khác: {', '.join(sorted(PIPELINE_MAY_DIFFER))})"
        )
    if not Path(real_path).name.lower().startswith("hospital"):
        errors.append(
            f"tên file phải bắt đầu bằng 'hospital' (git bỏ qua configs/hospital*.yaml), không phải {Path(real_path).name}"
        )

    src = real.get("source", {})
    if src.get("name") in PUBLIC_SOURCES:
        errors.append(
            f"nguồn '{src.get('name')}' là nguồn công khai; dữ liệu thật phải dùng hospital_log"
        )
    if not _private_dir(real.get("output_dir")):
        errors.append(
            f"output_dir '{real.get('output_dir')}' phải nằm trong data/private_reports/"
        )
    if not _sqlite_private(real.get("mlflow_tracking_uri")):
        errors.append(
            f"mlflow_tracking_uri '{real.get('mlflow_tracking_uri')}' phải là sqlite trong data/private_reports/"
        )

    if src.get("path") and not _resolve(src["path"]).exists():
        notes.append(f"chưa có file dữ liệu {src['path']}")
    hol = real.get("features", {}).get("holidays_file")
    if hol and not _resolve(hol).exists():
        notes.append(f"chưa có lịch lễ {hol}")
    if public.get("series") != real.get("series"):
        notes.append(
            f"chuỗi khác profile công khai: {public.get('series')} → {real.get('series')}"
        )
    return errors, notes


def check_ops(public: dict, real: dict, real_path: str) -> tuple[list[str], list[str]]:
    errors, notes = [], []
    for key in _diff(public, real, OPS_MAY_DIFFER):
        errors.append(
            f"'{key}' khác profile công khai (chỉ được khác: {', '.join(sorted(OPS_MAY_DIFFER))})"
        )
    if not Path(real_path).name.lower().startswith("hospital"):
        errors.append(
            f"tên file phải bắt đầu bằng 'hospital', không phải {Path(real_path).name}"
        )

    for key in ("store_dir", "output_dir"):
        if not _private_dir(real.get(key)):
            errors.append(
                f"{key} '{real.get(key)}' phải nằm trong data/private_reports/"
            )
    if not _sqlite_private(real.get("mlflow_tracking_uri")):
        errors.append(
            f"mlflow_tracking_uri '{real.get('mlflow_tracking_uri')}' phải là sqlite trong data/private_reports/"
        )

    # Cấu hình pipeline mà hai bên trỏ tới cũng phải là một cặp hợp lệ
    pub_p, real_p = (
        _resolve(public["pipeline_config"]),
        _resolve(real.get("pipeline_config", "")),
    )
    if not real_p.is_file():
        errors.append(f"pipeline_config '{real.get('pipeline_config')}' không tồn tại")
    else:
        e, n = check_pipeline(_load(pub_p), _load(real_p), str(real_p))
        errors += [f"{real.get('pipeline_config')}: {x}" for x in e]
        notes += [f"{real.get('pipeline_config')}: {x}" for x in n]
    return errors, notes


def check(public_path: str, real_path: str) -> tuple[list[str], list[str]]:
    """(lỗi, ghi chú). Không có lỗi = cấu hình thật thay vào được; ghi chú là việc còn phải làm trước khi chạy."""
    public, real = _load(public_path), _load(real_path)
    if ("pipeline_config" in public) != ("pipeline_config" in real):
        return [
            f"{public_path} và {real_path} không cùng loại (một cái là cấu hình vận hành, một cái không)"
        ], []
    return (check_ops if "pipeline_config" in public else check_pipeline)(
        public, real, real_path
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="so cấu hình thật với profile công khai")
    c.add_argument("public")
    c.add_argument("real")
    args = ap.parse_args(argv)
    errors, notes = check(args.public, args.real)
    for n in notes:
        print(f"[chú ý] {n}")
    for e in errors:
        print(f"[LỖI] {e}")
    print(
        "OK: thay vào được (train lại trên dữ liệu thật)."
        if not errors
        else f"{len(errors)} lỗi."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
