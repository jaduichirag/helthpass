"""Small in-memory rate limiter for the auth endpoints.

Per-process: fine for a single instance (Render free/starter). With several
instances, move this to Redis so the limits are shared.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

# (max requests, window seconds)
PER_IP = (30, 60)
PER_IDENTIFIER = (10, 15 * 60)
GLOBAL_PER_IP = (600, 60)

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _allow(key: str, limit: int, window: int) -> bool:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def client_ip(request: Request | None) -> str:
    if request is None:
        return "-"
    # Render's proxy appends the real client address as the LAST entry; earlier
    # entries can be set by the client, so they are not trusted.
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else "-"


def check(request: Request | None, action: str, identifier: str | None = None,
          per_ip: tuple[int, int] = PER_IP, per_id: tuple[int, int] = PER_IDENTIFIER) -> None:
    """Raise 429 when the caller's IP or the targeted account is over its limit."""
    ok = _allow(f"ip:{action}:{client_ip(request)}", *per_ip)
    if ok and identifier:
        ok = _allow(f"id:{action}:{identifier.strip().lower()}", *per_id)
    if not ok:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many attempts. Please wait a few minutes and try again.")


def reset() -> None:
    with _lock:
        _hits.clear()


def allow_global(request: Request) -> bool:
    """Coarse per-IP ceiling for the whole API, against scraping and floods."""
    return _allow(f"global:{client_ip(request)}", *GLOBAL_PER_IP)
