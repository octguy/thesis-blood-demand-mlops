"""Bounded in-process benchmark of the forecast page's real GET, using only temporary synthetic SQLite stores."""

import asyncio
import json
import math
import os
import platform
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import fastapi
import httpx

from bloodcast import api
from bloodcast.ops.store import SNAPSHOT_DAYS, Store

TARGET = date(2020, 1, 1)
REQUESTS = 32
REPEATS = 3


def seed(path, days):
    expected = []
    with closing(Store(path)) as store, store.write():
        for offset in range(days, -1, -1):
            day = (TARGET - timedelta(days=offset)).isoformat()
            value = 30 + offset % 7
            forecast = dict(model_version="v1", forecast=value, lower=value - 5, upper=value + 5)
            store.insert("forecasts", dict(target_date=day, series="synthetic", role="champion", **forecast))
            if offset:
                store.insert("actuals", dict(date=day, series="synthetic", y=value + 1))
                store.insert("monitoring", dict(date=day, actual=value + 1, abs_error=1, covered=1, **forecast))
                expected.append((day, value, value + 1))
    return expected[-SNAPSHOT_DAYS:]


async def measure(days, readers, count):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "synthetic.db"
        expected = seed(path, days)
        # The API normally gives the PostgreSQL URL precedence over BLOODCAST_DB.
        with patch.dict(os.environ, BLOODCAST_STORE_URL="", BLOODCAST_DB=str(path)), patch.dict(
            api._SNAPSHOT_CACHE, clear=True
        ):
            transport = httpx.ASGITransport(app=api.app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://local", trust_env=False) as client:
                async def read():
                    start = perf_counter()
                    try:
                        async with asyncio.timeout(10):
                            response = await client.get("/snapshot", params={"env": "prod", "days": SNAPSHOT_DAYS})
                            response.raise_for_status()
                            body = response.json()
                        ms = (perf_counter() - start) * 1000
                        latest = body["latest"]
                        if (response.status_code == 200 and body["env"] == "prod"
                                and body["n_forecasts"] == days + 1 and body["n_scored"] == days
                                and latest["target_date"] == TARGET.isoformat() and latest["forecast"] == 30
                                and [(r["date"], r["forecast"], r["actual"]) for r in body["monitoring"]] == expected):
                            return ms
                    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
                        pass
                    return None

                first = await read()
                samples = []

                async def reader():
                    for _ in range(count // readers):
                        samples.append(await read())

                start = perf_counter()
                await asyncio.gather(*(reader() for _ in range(readers)))
                elapsed = perf_counter() - start

    ok = sorted(ms for ms in samples if ms is not None)
    return dict(days=days, readers=readers, first_ms=first, attempts=len(samples), errors=len(samples) - len(ok),
                median_ms=median(ok) if ok else None, p95_ms=ok[math.ceil(0.95 * len(ok)) - 1] if ok else None,
                ok_per_s=len(ok) / elapsed)


async def main():
    print(json.dumps(dict(utc=datetime.now(UTC).isoformat(), system=platform.system(), arch=platform.machine(),
                          python=platform.python_version(), sqlite=sqlite3.sqlite_version, fastapi=fastapi.__version__,
                          httpx=httpx.__version__, cpus=os.cpu_count(), window=SNAPSHOT_DAYS)))
    cases = [(days, readers) for days in (30, 732, 3650) for readers in (1, 4)]
    failed = False
    for repeat in range(REPEATS):
        for days, readers in cases[repeat * 2:] + cases[:repeat * 2]:
            result = await measure(days, readers, REQUESTS)
            failed |= result["errors"] > 0 or result["first_ms"] is None
            print(json.dumps(dict(repeat=repeat + 1, load1=os.getloadavg()[0], **result)), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
