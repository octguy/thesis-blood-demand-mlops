"""One-off jobs run synchronously. There is no deployment, flow run or artifact page."""

import logging
from concurrent.futures import Future
from functools import wraps
from time import sleep
from types import SimpleNamespace

NO_CACHE = None
runtime = SimpleNamespace(flow_run=SimpleNamespace(id=None), deployment=SimpleNamespace(id=None))
Completed = SimpleNamespace


def get_run_logger():
    return logging.getLogger("bloodcast.night")


def create_markdown_artifact(**kwargs):
    pass


def flow(*, name):
    return lambda fn: fn


def task(*, cache_policy, retries=0, retry_delay_seconds=0, retry_condition_fn=None):
    def decorate(fn):
        if not retries:
            return fn

        @wraps(fn)
        def run(*args, **kwargs):
            for attempt in range(retries + 1):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:
                    failed = Future()  # Like a Prefect state, result() raises the original exception.
                    failed.set_exception(exc)
                    if attempt == retries or not retry_condition_fn(fn, None, failed):
                        raise
                    get_run_logger().warning("%s failed (%s), retrying in %s seconds", fn.__name__, exc, retry_delay_seconds)
                    sleep(retry_delay_seconds)

        return run
    return decorate
