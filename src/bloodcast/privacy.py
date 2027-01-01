"""Chặn việc ghi kết quả từ dữ liệu bệnh viện vào thư mục được commit lên git.

Báo cáo của pipeline chứa giá trị thật theo ngày (`y_true` trong predictions.csv, `actual` trong
monitoring.csv), nên kết quả từ dữ liệu bệnh viện chỉ được ghi vào `data/private_reports/` (git bỏ qua).

Mặc định là RIÊNG TƯ: chỉ các nguồn trong PUBLIC_SOURCES được ghi ra ngoài thư mục đó. Loader mới
(ví dụ loader dữ liệu bệnh viện) tự động bị chặn cho đến khi có người chủ động thêm vào danh sách.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PRIVATE_REPORTS = ROOT / "data" / "private_reports"
HOSPITAL_RAW = ROOT / "data" / "raw"  # nơi đặt dữ liệu gốc của bệnh viện (xem README)
PUBLIC_SOURCES = {"zenodo_platelet", "malaysia_donations", "public_totals"}


class PrivacyError(Exception):
    pass


def is_private(source_cfg: dict, *config_paths: str) -> bool:
    """Riêng tư nếu: nguồn không có trong danh sách công khai, file nằm trong data/raw,
    hoặc tên file cấu hình bắt đầu bằng 'hospital'."""
    return (
        source_cfg.get("name") not in PUBLIC_SOURCES
        or Path(source_cfg.get("path", "")).resolve().is_relative_to(HOSPITAL_RAW)
        or any(Path(p).name.lower().startswith("hospital") for p in config_paths)
    )


def check_output_dir(
    output_dir: str | Path, source_cfg: dict, *config_paths: str
) -> None:
    """Gọi TRƯỚC khi đọc dữ liệu hoặc tạo thư mục."""
    if is_private(source_cfg, *config_paths) and not Path(
        output_dir
    ).resolve().is_relative_to(PRIVATE_REPORTS):
        raise PrivacyError(
            f"Dữ liệu riêng tư (nguồn '{source_cfg.get('name')}') chỉ được ghi vào "
            f"data/private_reports/, không được ghi vào '{output_dir}'"
        )


def check_store_url(url: str, source_cfg: dict, *config_paths: str) -> None:
    """Private runs keep their operational store in a file on this machine, never in a database server."""
    if url and is_private(source_cfg, *config_paths):
        raise PrivacyError("Private inputs require a local SQLite store; unset BLOODCAST_STORE_URL")


def check_tracking_uri(uri: str, source_cfg: dict, *config_paths: str) -> None:
    """Private runs may only go to an MLflow store on this machine."""
    if is_private(source_cfg, *config_paths) and urlsplit(uri).scheme not in ("", "file", "sqlite"):
        raise PrivacyError("Private inputs require a local MLflow store")
