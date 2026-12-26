"""Serve the forecast page with synthetic numbers on a random loopback port for the tour's browser test.

A small API stands in for the real one. POST /change moves the last real number, so the page draws itself again while in use.
"""

import json
import os
import socket
import subprocess
import sys
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

END = date(2018, 12, 31)
changes = 0


def snapshot():
    rows = [{"date": str(END - timedelta(days=n)), "actual": 40 if n == 9 else 70 + n % 5, "forecast": 69.0, "lower": 50.0, "upper": 90.0,
             "served_lower": 43.9, "served_upper": 108.6} for n in range(60, 0, -1)]
    rows[-1]["actual"] += changes
    return {"state": {"run_mode": "demo", "target_series": "platelet_total"}, "monitoring": rows,
            "latest": {"target_date": str(END), "lower": 60, "forecast": 79.4 + changes, "upper": 90, "served_lower": 55.7, "served_upper": 98.2}}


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
        self._send({"/snapshot": snapshot, "/state": lambda: snapshot()["state"]}.get(path, lambda: {"environments": []})())

    def do_POST(self):
        global changes
        changes += 1
        self._send(changes)

    def log_message(self, *_):
        pass


def main():
    api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = {name: value for name, value in os.environ.items() if not name.startswith("BLOODCAST_")}
    env |= {"BLOODCAST_API_URL": f"http://127.0.0.1:{api.server_port}", "DASHBOARD_REFRESH": "1s"}
    if "overlay" in sys.argv:
        env["BLOODCAST_DEMO_OVERLAY"] = "1"
    page = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "src/bloodcast/dashboard.py", "--server.address", "127.0.0.1",
                             "--server.port", str(port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal"], env=env, stdout=subprocess.DEVNULL)
    print(json.dumps({"page": port, "api": api.server_port}), flush=True)
    try:
        sys.stdin.read()  # until the test closes it
    finally:
        page.terminate()
        page.wait()


if __name__ == "__main__":
    main()
