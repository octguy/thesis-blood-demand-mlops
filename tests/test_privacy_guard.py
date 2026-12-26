import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_privacy", Path(__file__).parents[1] / "tools" / "check_privacy.py"
)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


def test_blocks_hospital_and_secret_paths():
    bad = [
        p
        for p, _ in cp.violations(
            [
                "data/raw/tong ket mau.xlsx",
                "data/private_reports/x.md",
                "configs/hospital.yaml",
                "configs/hospital_monthly.yaml",
                ".env",
                "prod.env",
                "mlflow.db",
                "mlruns/1/meta.yaml",
                "models/m.pkl",
                "notes/scan.xlsx",
                "photos/page1.jpg",
                "IMG_0001.HEIC",
            ]
        )
    ]
    assert len(bad) == 12


def test_blocks_cloud_credentials_and_state():
    bad = [
        ".dvc/config.local",
        "infra/ecs/replay.settings",
        "infra/ecs/terraform.tfvars",
        "infra/ecs/terraform.tfstate",
        "infra/ecs/terraform.tfstate.backup",
        "infra/ecs/demo.tfplan",
        "infra/ecs/id.pem",
        "server.key",
    ]
    assert [p for p, _ in cp.violations(bad)] == bad
    assert (
        cp.violations(
            [
                "infra/ecs/main.tf",
                "infra/ecs/.terraform.lock.hcl",
                "infra/ecs/replay.settings.example",
                "infra/ecs/terraform.tfvars.example",
                ".dvc/config",
            ]
        )
        == []
    )


def test_allows_normal_repo_files():
    assert (
        cp.violations(
            [
                "src/bloodcast/api.py",
                "data/README.md",
                "data/raw/.gitkeep",
                "models/.gitkeep",
                "configs/zenodo.yaml",
                "docs/figures/zenodo_backtest_2019.png",
                "reports/zenodo-platelet/metrics.csv",
                ".env.example",
            ]
        )
        == []
    )


def test_current_repo_is_clean():
    assert cp.violations(cp._files("--tracked")) == []
