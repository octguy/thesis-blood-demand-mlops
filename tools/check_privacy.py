"""Chặn commit dữ liệu bệnh viện, model, secret và kết quả riêng tư.

Chạy trong CI (--tracked: mọi file git đang theo dõi) và trong pre-commit hook (--staged: file sắp commit).
Lớp bảo vệ thứ hai, sau .gitignore: .gitignore bị bỏ qua khi ai đó dùng `git add -f`.
"""

from __future__ import annotations

import fnmatch
import subprocess
import sys

# (mẫu, lý do). So khớp trên đường dẫn POSIX tương đối với gốc repo.
FORBIDDEN = [
    ("data/*", "dữ liệu (bệnh viện hoặc công khai) không commit"),
    ("models/*", "model đã train lưu trong MLflow, không commit"),
    ("mlruns/*", "kho MLflow cục bộ"),
    ("mlartifacts/*", "kho MLflow cục bộ"),
    ("*private_reports*", "kết quả từ dữ liệu bệnh viện"),
    ("configs/hospital*", "cấu hình chứa thông tin bệnh viện"),
    ("*.env", "file secret"),
    (".env*", "file secret"),
    ("*.settings", "filled-in server settings (hold a password)"),
    (".dvc/config.local", "secret file"),
    ("*.pem", "private key"),
    ("*.key", "private key"),
    ("*.tfvars", "Terraform variables (cloud account details)"),
    ("*.tfstate", "Terraform state (may hold secrets)"),
    ("*.tfstate.*", "Terraform state (may hold secrets)"),
    ("*.tfplan", "Terraform plan (may hold secrets)"),
    ("*.db", "cơ sở dữ liệu cục bộ (MLflow, kho vận hành)"),
    ("*.sqlite*", "cơ sở dữ liệu cục bộ"),
    ("*.xlsx", "bảng tính: dữ liệu bệnh viện đến ở dạng này"),
    ("*.xls", "bảng tính: dữ liệu bệnh viện đến ở dạng này"),
    ("*.heic", "ảnh điện thoại (có thể là ảnh sổ bệnh viện)"),
]
ALLOWED = [
    "data/README.md",
    "data/*.dvc",
    "data/**/*.dvc",
    "*/.gitkeep",
    ".env.example",
]
# Ảnh chỉ được nằm ở các thư mục hình minh họa của tài liệu.
IMAGE_EXT = ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.tif", "*.tiff")
IMAGE_DIRS = ("docs/figures/*", "slides/*", "report/*")


def _files(mode: str) -> list[str]:
    cmd = (
        ["git", "ls-files"]
        if mode == "--tracked"
        else ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    )
    return [
        f
        for f in subprocess.run(
            cmd, capture_output=True, text=True, check=True
        ).stdout.splitlines()
        if f
    ]


def violations(paths: list[str]) -> list[tuple[str, str]]:
    out = []
    for p in paths:
        low = p.lower()
        if any(fnmatch.fnmatch(low, a.lower()) for a in ALLOWED):
            continue
        hit = next((why for pat, why in FORBIDDEN if fnmatch.fnmatch(low, pat)), None)
        if (
            hit is None
            and any(fnmatch.fnmatch(low, e) for e in IMAGE_EXT)
            and not any(fnmatch.fnmatch(low, d) for d in IMAGE_DIRS)
        ):
            hit = "ảnh nằm ngoài docs/figures, slides, report"
        if hit:
            out.append((p, hit))
    return out


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--tracked"
    if mode not in ("--tracked", "--staged"):
        print("Dùng: check_privacy.py [--tracked | --staged]")
        return 2
    bad = violations(_files(mode))
    for p, why in bad:
        print(f"CHẶN  {p}  ({why})")
    if bad:
        print(f"\n{len(bad)} file không được commit. Gỡ ra: git rm --cached <file>")
        return 1
    print("check_privacy: không có file bị cấm.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
