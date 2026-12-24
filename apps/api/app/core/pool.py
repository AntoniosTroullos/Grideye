"""Parallel requests that stop at a time budget, because a serverless function is cut off without a commit."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, wait


class NotStarted(TimeoutError):
    """The budget ended before this item had its turn."""


def gather(fn: Callable, items: Iterable, *, workers: int, budget: float) -> list[tuple[object | None, Exception | None]]:
    """``(result, error)`` per item, in order. An item without an answer after ``budget`` seconds has a
    ``TimeoutError``: ``NotStarted`` if it still waited for its turn."""
    pool = ThreadPoolExecutor(max_workers=workers)
    futures = [pool.submit(fn, item) for item in items]
    done, _ = wait(futures, timeout=budget)
    # Requests that already run end by their own timeout; the ones that wait are dropped.
    pool.shutdown(wait=False, cancel_futures=True)
    out: list[tuple[object | None, Exception | None]] = []
    for f in futures:
        if f.cancelled():
            out.append((None, NotStarted(f"not asked within the {budget:g} s of this refresh")))
        elif f not in done:
            out.append((None, TimeoutError(f"no answer within the {budget:g} s of this refresh")))
        elif (e := f.exception()) is not None:
            if not isinstance(e, Exception):
                raise e
            out.append((None, e))
        else:
            out.append((f.result(), None))
    return out
