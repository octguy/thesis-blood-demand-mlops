"""Turn one backup of a finished replay into a bundle that anyone can check without this project's servers.

    python tools/make_bundle.py --backup backup.tar --config configs/public/ops_zenodo_prod2019.yaml --out DIR < secrets

`./demo seal` runs this inside the Production image, without a network, after it has put logs/, images/ and
source.git in DIR. Everything here comes from the backup, which is one moment in time: the export, the MLflow store,
the Prefect history, the verification and the comparison. The backup itself is private and stays outside the bundle.
Standard input: values that must not appear in any file, one per line.

Exit status: 0 every step passed, 1 the bundle is marked KHÔNG ĐỦ BẰNG CHỨNG, 2 refused and nothing was made.
"""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import mlflow
import yaml
from reproduce_run import local_artifacts

from bloodcast.ops.store import BackupError, export_zip, restore_backup, sqlite_snapshot, verify_backup
from bloodcast.privacy import is_private

TOOLS = Path(__file__).resolve().parent
OVERRIDES = ("MLFLOW_TRACKING_URI", "MLFLOW_REGISTRY_URI", "MLFLOW_RUN_ID", "BLOODCAST_STORE_DIR", "BLOODCAST_STORE_URL")
ENOUGH, NOT_ENOUGH = "ĐỦ BẰNG CHỨNG", "KHÔNG ĐỦ BẰNG CHỨNG"
FLOW_RUN = ("id", "name", "state_type", "state_name", "expected_start_time", "start_time", "end_time", "parameters")
LOG = ("timestamp", "level", "name", "flow_run_id", "task_run_id", "message")
README = """# Gói bằng chứng: {model}, {start} đến {end}

Trạng thái: {status}

Bản phát hành: commit `{commit}`, image `{image}`.
Bản sao lưu gốc (riêng tư, không kèm theo): SHA-256 `{backup}`.

## Kết quả từng bước

{steps}

## Nội dung

| Tệp | Là gì |
|---|---|
| `export.zip` | kho vận hành; kiểm chứng và so sánh cùng đọc tệp này |
| `mlflow/` | MLflow Production: `mlflow.db` và artifacts |
| `prefect/` | các lượt chạy và nhật ký của Prefect, dạng JSON |
| `logs/` | nhật ký và trạng thái container |
| `configs/`, `data/` | cấu hình và dữ liệu nguồn |
| `environment.json`, `wheel/`, `images/` | môi trường, gói cài đặt và image đã dùng |
| `source.git` | mã nguồn của đúng commit đã chạy: `git clone source.git` |
| `runs.json` | các lượt MLflow thuộc về `export.zip` này |
| `verify.txt`, `verify.json`, `evaluation/` | kết quả kiểm chứng và so sánh |

Cách kiểm tra lại: `sha256sum -c SHA256SUMS`, rồi làm theo `docs/tai-lap.md` trong mã nguồn.

Dữ liệu: Zenodo, https://doi.org/10.5281/zenodo.14651033, giấy phép CC BY 4.0. Tệp CSV giữ nguyên như bản gốc.
"""


class Steps:
    """Runs every step, remembers which failed, and goes on: a bundle without enough evidence still shows what it has."""

    def __init__(self):
        self.results = []

    @contextlib.contextmanager
    def __call__(self, name):
        try:
            yield
            problem = None
        except Exception as exc:  # noqa: BLE001 - reported below and in the README
            problem = str(exc) or type(exc).__name__
        self.results.append((name, problem))
        print(f"{'LỖI' if problem else 'ĐẠT'}  {name}" + (f": {problem}" if problem else ""), flush=True)

    @property
    def passed(self):
        return all(problem is None for _, problem in self.results)


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(db, sql):
    with contextlib.closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql)]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def keep(path, out, folder):
    """Copy a configuration or data file, at its own relative path so that it also fits into a clone."""
    path = Path(path)
    inside = path if not path.is_absolute() else Path(folder, path.name)
    (out / inside).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, out / inside)


def copy_inputs(args, ops, pipeline, out):
    for path in (args.config, ops["pipeline_config"], pipeline["features"].get("holidays_file")):
        if path:
            keep(path, out, "configs")
    keep(pipeline["source"]["path"], out, "data")
    wheels = sorted(args.wheels.glob("bloodcast-*.whl"))
    need(len(wheels) == 1, f"cần đúng một tệp wheel trong {args.wheels}, có {len(wheels)}")
    (out / "wheel").mkdir()
    shutil.copy(wheels[0], out / "wheel")


def prefect_history(db, out):
    names = {r["id"]: r["name"] for r in rows(db, "SELECT id, name FROM flow")}
    runs = rows(db, f"SELECT flow_id, {', '.join(FLOW_RUN)} FROM flow_run WHERE state_type != 'SCHEDULED' ORDER BY start_time")
    write_json(out / "prefect/flow_runs.json", [{"flow": names.get(r.pop("flow_id")), **r} for r in runs])
    write_json(out / "prefect/logs.json", rows(db, f"SELECT {', '.join(LOG)} FROM log ORDER BY timestamp"))


def mlflow_runs(db, out):
    runs = rows(db, "SELECT r.run_uuid AS run_id, r.name, r.status, e.name AS experiment FROM runs r JOIN experiments e"
                    " ON e.experiment_id = r.experiment_id WHERE r.lifecycle_stage = 'active' ORDER BY r.start_time")
    write_json(out / "runs.json", {"export_sha256": sha256(out / "export.zip"), "runs": runs})


def environment(state, out):
    run_id = state["runs"][str(state["initial_version"])]["run_id"]
    (location,) = rows(out / "mlflow/mlflow.db", f"SELECT artifact_uri FROM runs WHERE run_uuid = '{run_id}'")
    shutil.copy(local_artifacts(location["artifact_uri"], out / "mlflow/artifacts") / "environment.json", out)
    # The first version was trained on the first recorded host; a later kernel or Docker changes only the later records.
    first = (state.get("releases") or [state["release"]])[0]
    need(sha256(out / "environment.json") == first["environment_sha256"],
         "environment.json khác môi trường ghi trong bản phát hành")


def host_changes(state):
    """When the environment around the same image changed during the run: said in the README, not hidden."""
    releases = state.get("releases") or []
    return [new.get("at") for old, new in zip(releases, releases[1:], strict=False)
            if old.get("environment_sha256") != new.get("environment_sha256")]


def run_tool(name, *arguments):
    env = {k: v for k, v in os.environ.items() if k not in OVERRIDES}
    return subprocess.run([sys.executable, str(TOOLS / name), *map(str, arguments)], env=env, text=True, check=False,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def restores(copy, state, ops, out, work):
    """Restore the backup into empty folders and use each part once."""
    parts = {p.name: work / "restored" / p.name for p in copy.iterdir() if p.is_dir()}
    for folder in parts.values():
        folder.mkdir(parents=True)
    restore_backup(copy, parts)
    store = parts["ops"] / f"{ops['store_name']}.db"
    need(export_zip(store) == (out / "export.zip").read_bytes(), "kho khôi phục cho ra export.zip khác")
    client = mlflow.MlflowClient(f"sqlite:///{parts['mlflow'] / 'mlflow.db'}")
    version = client.get_model_version(state["registered_model"], str(state["initial_version"]))
    model = client.get_logged_model(version.source.removeprefix("models:/"))
    mlflow.pyfunc.load_model(str(local_artifacts(model.artifact_location, parts["mlflow"] / "artifacts")))
    # A process that died after the commit leaves a good night whose Prefect run is not COMPLETED: look for the run itself.
    known = {r["id"] for r in rows(parts["prefect"] / "prefect/prefect.db", "SELECT r.id FROM flow_run r JOIN flow f"
                                   " ON f.id = r.flow_id WHERE f.name = 'nightly' AND r.state_type != 'SCHEDULED'")}
    lost = [r["forecast_date"] for r in rows(store, "SELECT forecast_date, flow_run_id FROM night_runs WHERE status = 'ok'"
                                                    " ORDER BY forecast_date") if r["flow_run_id"] not in known]
    need(not lost, f"Prefect không có lượt nightly của {len(lost)} đêm, đầu tiên là {(lost or [''])[0]}")


def leaks(out, secrets):
    """Files that hold a secret value, also inside zip files. Images are built before any setting exists."""
    found = []
    for path in sorted(p for p in out.rglob("*") if p.is_file() and p.parent.name != "images"):
        content = [path.read_bytes()]
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                content += [z.read(n) for n in z.namelist()]
        if any(s in c for s in secrets for c in content):
            found.append(str(path.relative_to(out)))
    return found


def make(args, secrets, work):
    ops = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    pipeline = yaml.safe_load(Path(ops["pipeline_config"]).read_text(encoding="utf-8"))
    if is_private(pipeline["source"], str(args.config), ops["pipeline_config"]):
        raise BackupError("only a history of public data can be bundled")
    copy = work / "copy"
    with tarfile.open(args.backup) as archive:
        archive.extractall(copy, filter="data")
    verify_backup(copy)
    store = copy / "ops" / f"{ops['store_name']}.db"
    if not store.is_file():
        raise BackupError(f"the backup has no {store.name}")

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "export.zip").write_bytes(export_zip(store))
    with zipfile.ZipFile(out / "export.zip") as z:
        state = json.loads(z.read("state.json"))
    sqlite_snapshot(copy / "mlflow/mlflow.db", out / "mlflow/mlflow.db")
    shutil.copytree(copy / "mlflow/artifacts", out / "mlflow/artifacts")
    source, tracking = pipeline["source"]["path"], f"sqlite:///{out.resolve() / 'mlflow/mlflow.db'}"

    step = Steps()
    if (out / "missing.txt").is_file():  # ./demo seal --incomplete: already known not to be enough
        with step("Lịch sử đủ để niêm phong"):
            need(False, "; ".join((out / "missing.txt").read_text(encoding="utf-8").splitlines()) or "xem missing.txt")
    with step("Đủ nhật ký, image và mã nguồn"):
        absent = [n for n in ("logs", "images", "source.git") if not (out / n).exists()]
        need(not absent, f"thiếu {', '.join(absent)}")
        image = (state.get("release") or {}).get("image_id")
        need(not image or image in (out / "images/images.txt").read_text(), "image trong gói khác image của bản phát hành")
        subprocess.run(["git", "clone", "-q", "--bare", str(out / "source.git"), str(work / "source.git")], check=True)
    with step("Chép cấu hình, dữ liệu và gói cài đặt"):
        copy_inputs(args, ops, pipeline, out)
    with step("Xuất lịch sử Prefect"):
        # Prefect uses WAL: even reading its database leaves files beside it, and the test restore below checks this folder.
        prefect_history(shutil.copyfile(copy / "prefect/prefect/prefect.db", work / "prefect.db"), out)
    with step("Nối các lượt MLflow với export.zip"):
        mlflow_runs(out / "mlflow/mlflow.db", out)
    with step("Môi trường đúng với bản phát hành"):
        environment(state, out)
    with step("Kiểm chứng độc lập: COMPLETE"):
        done = run_tool("verify_production.py", "--export", out / "export.zip", "--source", source, "--config", args.config,
                        "--mlflow-uri", tracking, "--git-dir", work / "source.git", "--refit", "--report-json", out / "verify.json")
        (out / "verify.txt").write_text(done.stdout, encoding="utf-8")
        need(done.returncode == 0, (done.stdout.strip().splitlines() or ["không có kết quả"])[-1])
    if step.results[-1][1] is None:  # nobody sees a comparison of a history that did not pass
        with step("So sánh với mô hình cơ sở"):
            done = run_tool("evaluate_production.py", "--export", out / "export.zip", "--verified", out / "verify.json",
                            "--config", args.config, "--source", source, "--out", out / "evaluation")
            need(done.returncode == 0, (done.stdout.strip().splitlines() or ["không có kết quả"])[-1])
    with step("Khôi phục thử kho, MLflow và Prefect"):
        restores(copy, state, ops, out, work)
    with step("Không tệp nào chứa giá trị thiết lập bí mật"):
        found = leaks(out, secrets)
        need(not found, f"có trong {', '.join(found)}")

    release = state.get("release") or {}
    (out / "README.md").write_text(README.format(
        model=state["registered_model"], start=state["ops_start"], end=state["last_run_day"],
        status=ENOUGH if step.passed else NOT_ENOUGH, commit=release.get("commit"), image=release.get("image_id"),
        backup=sha256(args.backup), steps="\n".join(f"- {'LỖI' if p else 'Đạt'}: {n}" + (f" ({p})" if p else "")
                                                    for n, p in step.results)
        + "".join(f"\n- Ghi nhận: môi trường máy chủ (nhân hệ điều hành hoặc Docker) đổi lúc {at}, image không đổi"
                  for at in host_changes(state))), encoding="utf-8")
    files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p != out / "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(f"{sha256(out / n)}  {n}\n" for n in files), encoding="utf-8")
    print(f"{ENOUGH if step.passed else NOT_ENOUGH}: {len(files)} tệp trong {out}")
    return 0 if step.passed else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backup", required=True, type=Path, help="tar written by `./demo backup`")
    ap.add_argument("--config", required=True, type=Path, help="operations YAML used by the run")
    ap.add_argument("--out", required=True, type=Path, help="the bundle folder")
    ap.add_argument("--wheels", type=Path, default=Path("/app/dist"), help="folder with the installed wheel")
    args = ap.parse_args()
    secrets = [line.encode() for line in sys.stdin.read().splitlines() if len(line) >= 8]
    try:
        with tempfile.TemporaryDirectory(prefix="bundle-") as work:
            return make(args, secrets, Path(work))
    except (BackupError, OSError, tarfile.TarError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
