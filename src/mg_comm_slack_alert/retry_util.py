"""Shared bounded-retry helper — mirrors UiPath's RetryScope(NumberOfRetries,
RetryInterval): call `fn`, and on any exception sleep `interval` seconds and
try again, up to `attempts` total attempts. Re-raises the last exception if
every attempt fails.
"""
from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


def retry(fn: Callable[[], T], attempts: int, interval: float) -> T:
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - mirrors RetryScope's blanket-Exception retry
            last_exc = exc
            if attempt < attempts:
                time.sleep(interval)
    assert last_exc is not None
    raise last_exc
