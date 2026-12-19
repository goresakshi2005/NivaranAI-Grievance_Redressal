"""Simple limits against flooding (OWASP LLM10, unbounded consumption). Kept in memory: there is one API process, and
a restart forgetting the counts is harmless."""
from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import HTTPException

_hits: dict[str, deque[float]] = {}
_lock = threading.Lock()


def allow(key: str, limit: int, seconds: int, now: float | None = None) -> bool:
    """True, and counted, if `key` has made fewer than `limit` calls in the last `seconds`. A limit of 0 allows all."""
    if limit <= 0:
        return True
    now = time.monotonic() if now is None else now
    with _lock:
        hits = _hits.setdefault(key, deque())
        while hits and now - hits[0] >= seconds:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


def check(key: str, limit: int, seconds: int) -> None:
    if not allow(key, limit, seconds):
        raise HTTPException(429, "too many requests, please wait a little", headers={"Retry-After": str(seconds)})


def reset() -> None:
    with _lock:
        _hits.clear()
