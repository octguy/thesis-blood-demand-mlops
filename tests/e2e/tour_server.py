"""Serve the forecast page on a random loopback port for the browser tests: tour_server.py [overlay] [warning] [store=OPS.db]

A small API with synthetic numbers stands in for the real one. POST /change moves the last real number, so the page draws itself
again while in use. With store=, the real API reads that operations store instead (a copy: never the one in use).
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

END = date(2018, 12, 31)
changes = 0


def snapshot():
    rows = [{"date": str(END - timedelta(days=n)), "actual": 40 if n == 9 else 70 + n % 5, "forecast": 71.0 + n % 5, "lower": 50.0, "upper": 90.0,
             "served_lower": 43.9, "served_upper": 108.6} for n in range(400, 0, -1)]
    rows[-1]["actual"] += changes
    missing = next(row for row in rows if row["date"] == "2018-03-01")
    rows.remove(missing)
    del missing["actual"]
    state = {"run_mode": "demo", "target_series": "platelet_total", "replay_completed": True, "last_run_day": str(END),
             "active_alerts": [["error_too_high", "CRITICAL"]] if "warning" in sys.argv else []}
    return {"state": state, "monitoring": rows, "unscored": [missing],
            "latest": {"target_date": str(END), "lower": 60, "forecast": 79.4 + changes, "upper": 90, "served_lower": 55.7, "served_upper": 98.2}}


def recording():
    snap = snapshot()
    rows = [*sorted([*snap["monitoring"], *snap["unscored"]], key=lambda row: row["date"]), {**snap["latest"], "date": str(END)}]
    short = {"date": "d", "forecast": "f", "lower": "lo", "upper": "hi", "served_lower": "slo", "served_upper": "shi", "actual": "a"}
    made = [{short[name]: value for name, value in row.items() if name in short} for row in rows]
    return {"meta": {"run_mode": "demo", "target_series": "platelet_total"}, "alerts": [], "forecasts": made,
            "monitoring": [row for row in made if row["d"] not in ("2018-03-01", str(END))]}


class Api(BaseHTTPRequestHandler):
    def _send(self, body):
        body = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        self._send({"/snapshot": snapshot, "/replay/bundle": recording, "/state": lambda: snapshot()["state"]}.get(path, lambda: {"environments": []})())

    def do_POST(self):
        global changes
        changes += 1
        self._send(changes)

    def log_message(self, *_):
        pass


def free_port():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def main():
    env = {name: value for name, value in os.environ.items() if not name.startswith("BLOODCAST_")}
    store = next((arg.removeprefix("store=") for arg in sys.argv if arg.startswith("store=")), None)
    real = None
    if store:
        api_port = free_port()
        real = subprocess.Popen([sys.executable, "-m", "uvicorn", "bloodcast.api:app", "--port", str(api_port), "--log-level", "warning"],
                                env=env | {"BLOODCAST_DB": store, "BLOODCAST_DEMO_OVERLAY": "1"}, stdout=subprocess.DEVNULL)
        for _ in range(300):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{api_port}/state").close()
                break
            except OSError:
                time.sleep(0.1)
    else:
        api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
        api_port = api.server_port
        threading.Thread(target=api.serve_forever, daemon=True).start()
    port = free_port()
    env |= {"BLOODCAST_API_URL": f"http://127.0.0.1:{api_port}", "DASHBOARD_REFRESH": "1s"}
    if "overlay" in sys.argv:
        env["BLOODCAST_DEMO_OVERLAY"] = "1"
    page = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "src/bloodcast/dashboard.py", "--server.address", "127.0.0.1",
                             "--server.port", str(port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal"], env=env, stdout=subprocess.DEVNULL)
    print(json.dumps({"page": port, "api": api_port}), flush=True)
    try:
        sys.stdin.read()  # until the test closes it
    finally:
        page.terminate()
        page.wait()
        if real:
            real.terminate()
            real.wait()


if __name__ == "__main__":
    main()
