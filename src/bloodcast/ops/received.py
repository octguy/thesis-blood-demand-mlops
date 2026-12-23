"""The data a night received: bring in the new day, notice changes to past days, keep each version with DVC.

Each store has its own folder next to it, `<store_name>-data/`:
- `received.csv`    the data file as it stood that night (written here when the configuration has `daily_feed: true`)
- `.dvc/cache/`     every version of that file, by its DVC hash
- `nights/`         one recipe per night: which data, model and calibration made its forecast (tools/restore_night.py)
The folder is a DVC repository of its own, without a remote: `dvc push` of the project cannot reach it, and nothing in
it leaves this machine. It lies in the store's folder, so private data stays under data/private_reports/.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import yaml

from .. import sources
from ..pipeline import _file_sha256


def folder(store_path: str | Path) -> Path:
    store_path = Path(store_path)
    return store_path.parent / f"{store_path.stem}-data"


# --- 1. Ingest ------------------------------------------------------------------------------------------------------


def receive(source: dict, target: Path, before) -> None:
    """Write the upstream file as it could be read on the evening before `before`: header and rows of earlier days."""
    if source["name"] != "zenodo_platelet":
        raise ValueError("daily_feed needs a source with one line per day (zenodo_platelet)")
    days = sources.load(source).exog.index  # one entry per line, in file order
    count = int((days < pd.Timestamp(before)).sum())
    if not count:
        raise ValueError(f"The source has no day before {pd.Timestamp(before).date()}")
    lines = Path(source["path"]).read_bytes().splitlines(keepends=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    partial.write_bytes(b"".join(lines[: 1 + count]))
    partial.replace(target)


# --- 2. What changed since the last night ---------------------------------------------------------------------------


def day_digests(data: sources.SourceData) -> dict[str, str]:
    """SHA-256 of everything the loader read for each day, all series and outside variables included."""
    table = data.demand.pivot(index="date", columns="series", values="y")
    if not data.exog.empty:
        table = table.join(data.exog, how="outer")
    names = [str(c) for c in table.columns]
    return {
        str(day.date()): hashlib.sha256(repr([*zip(names, map(float, values))]).encode()).hexdigest()
        for day, *values in table.sort_index().itertuples(name=None)
    }


def changes(store, digests: dict[str, str], expected=None) -> dict[str, list[str]] | None:
    """Days that are new, late, changed or removed. Late: not received before, although an earlier night should have
    had it, so it is older than a day already received or than `expected`, the day this night waits for.
    None when the store has no record of what it received before."""
    known = {r["date"]: r["sha256"] for r in store.query("SELECT date, sha256 FROM received_days")}
    if not known:
        return None
    due = max(known) if expected is None else max(max(known), str(pd.Timestamp(expected).date()))
    return {
        "new": [d for d in digests if d not in known and d >= due],
        "late": [d for d in digests if d not in known and d < due],
        "changed": [d for d in digests if d in known and digests[d] != known[d]],
        "removed": sorted(set(known) - set(digests)),
    }


def remember(store, digests: dict[str, str], found: dict | None) -> None:
    """Inside the transaction that used the data."""
    write = digests if found is None else {d: digests[d] for k in ("new", "late", "changed") for d in found[k]}
    for day, sha in write.items():
        store.insert("received_days", {"date": day, "sha256": sha}, replace=True)
    for day in (found or {}).get("removed", []):
        store.conn.execute("DELETE FROM received_days WHERE date = ?", (day,))


# --- 3. DVC versions ------------------------------------------------------------------------------------------------


def _dvc(cwd: Path, *args: str) -> None:
    # Only the settings in this folder count: a remote set up for the user or the machine must not apply here.
    alone = str(cwd / ".dvc" / "tmp" / "no-config")
    env = {**os.environ, "DVC_NO_ANALYTICS": "1", "DVC_GLOBAL_CONFIG_DIR": alone, "DVC_SYSTEM_CONFIG_DIR": alone,
           "DVC_SITE_CACHE_DIR": str(cwd / ".dvc" / "tmp" / "site"),
           "LOGNAME": os.environ.get("LOGNAME") or "bloodcast"}  # DVC asks who runs it; a container user may have no name
    done = subprocess.run([sys.executable, "-m", "dvc", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if done.returncode:
        said = [line for line in done.stderr.splitlines() if line.strip() and "dvc.org/support" not in line]
        raise RuntimeError(f"dvc {args[0]} failed: {' '.join(said)[-500:]}")


def _repository(home: Path, cache: Path | None = None) -> None:
    (home / ".dvc").mkdir(parents=True, exist_ok=True)
    config = "[core]\n    no_scm = True\n    analytics = false\n"
    if cache:
        config += f"[cache]\n    dir = {cache.resolve()}\n"
    if not (home / ".dvc" / "config").exists():
        (home / ".dvc" / "config").write_text(config, encoding="utf-8")


def _cached(home: Path, md5: str) -> Path:
    return home / ".dvc" / "cache" / "files" / "md5" / md5[:2] / md5[2:]


def add_version(home: Path, path: str | Path, sha256: str) -> dict:
    """Store the file a night is about to use as a DVC version. The same content is the same version."""
    path, home = Path(path), Path(home)
    _repository(home)
    (home / ".gitignore").write_text("*\n", encoding="utf-8")  # the project's rules let *.dvc files through
    kept = home / f"received{path.suffix}"
    if path.resolve() != kept.resolve():
        shutil.copyfile(path, kept)
    if _file_sha256(kept) != sha256:
        raise RuntimeError("The data file changed while the night was reading it. Run the night again.")
    pointer = home / f"{kept.name}.dvc"
    out = yaml.safe_load(pointer.read_text(encoding="utf-8"))["outs"][0] if pointer.exists() else {}
    if hashlib.md5(kept.read_bytes()).hexdigest() != out.get("md5") or not _cached(home, out["md5"]).exists():
        _dvc(home, "add", kept.name)
        out = yaml.safe_load(pointer.read_text(encoding="utf-8"))["outs"][0]
    return {"dvc_md5": out["md5"], "size": out["size"], "sha256": sha256, "file": kept.name}


def restore_version(home: Path, version: dict, target: Path) -> Path:
    """Bring one version back with `dvc checkout`, in a folder of its own, and check its SHA-256."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        _repository(work, cache=Path(home) / ".dvc" / "cache")
        out = {"md5": version["dvc_md5"], "size": version["size"], "hash": "md5", "path": version["file"]}
        (work / f"{version['file']}.dvc").write_text(yaml.safe_dump({"outs": [out]}), encoding="utf-8")
        _dvc(work, "checkout")
        if (found := _file_sha256(work / version["file"])) != version["sha256"]:
            raise RuntimeError(f"The restored file has SHA-256 {found}, the night recorded {version['sha256']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / version["file"], target)
    return target


# --- 4. Recipes -----------------------------------------------------------------------------------------------------


def recipe_text(recipe: dict) -> str:
    return json.dumps(recipe, sort_keys=True, ensure_ascii=False, default=str)


def recipe_path(home: Path, digest: str) -> Path:
    return Path(home) / "nights" / f"{digest}.json"


def write_recipe(home: Path, text: str) -> str:
    digest = hashlib.sha256(text.encode()).hexdigest()
    path = recipe_path(home, digest)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return digest


def read_recipe(home: Path, digest: str) -> dict:
    text = recipe_path(home, digest).read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise RuntimeError(f"The recipe {digest[:12]} was edited after the night")
    return json.loads(text)
