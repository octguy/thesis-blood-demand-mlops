"""Serve one isolated synthetic entry desk on a random loopback port for one browser test."""

import os
import socket
import tempfile
from pathlib import Path

import uvicorn
import yaml
from test_daily import _fake_zenodo

from bloodcast.ops import entry
from bloodcast.ops.store import Store


def main():
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        root = Path(folder)
        # Never inherit a deployment's database or credentials.
        os.environ.pop("BLOODCAST_STORE_URL", None)
        os.environ["BLOODCAST_STORE_DIR"] = folder
        os.environ["BLOODCAST_ENTRY_USERS"] = entry.password_line("lan", os.environ.pop("TEST_PASSWORD"))
        os.environ["OPS_CONFIG"] = str(root / "ops.yaml")
        _fake_zenodo(root / "fake.csv", end="2019-01-01")
        pipe = yaml.safe_load(Path("configs/public/zenodo_daily.yaml").read_text())
        pipe["source"].update(path=str(root / "fake.csv"), start_date="2017-01-01")
        (root / "pipe.yaml").write_text(yaml.safe_dump(pipe))
        ops = {"store_dir": folder, "store_name": "test", "daily_feed": True,
               "pipeline_config": str(root / "pipe.yaml"), "target_series": "platelet_total"}
        (root / "ops.yaml").write_text(yaml.safe_dump(ops))
        store = Store(root / "test.db")
        store.set_state({"ops_start": "2019-01-01", "last_run_day": "2019-01-03", "run_mode": "replay"})
        store.commit()
        store.close()

        from bloodcast.entry_page import app

        sock.bind(("127.0.0.1", 0))
        sock.listen()
        print(sock.getsockname()[1], flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])


if __name__ == "__main__":
    main()
