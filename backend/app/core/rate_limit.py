"""
app/core/rate_limit.py
Per-IP throttling for the sign-in and recovery endpoints, on top of the per-account lockout.
The lockout stops guessing one account's password; this stops one address trying many accounts
or flooding the reset e-mail.

Sliding window kept in memory (one process). With several workers or servers, move the counters to
a shared store such as Redis; the limits and responses stay the same.
"""
from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

# path -> (bucket name, attempts allowed, window in seconds)
LIMITS = {
    "/api/auth/login": ("login", 10, 60),
    "/api/auth/register": ("register", 5, 600),
    "/api/auth/forgot-password": ("forgot", 5, 900),
    "/api/auth/reset-password": ("reset", 10, 900),
}


def limiter_ip(request) -> str:
    """Address used for throttling. X-Forwarded-For can be typed by any client, so it is only used when
    TRUST_PROXY_HEADERS is on, and then the right-most entry (added by our own proxy) is taken."""
    fwd = request.headers.get("x-forwarded-for")
    if settings.trust_proxy_headers and fwd:
        return fwd.split(",")[-1].strip()[:64]
    return request.client.host if request.client else "unknown"


class SlidingWindow:
    def __init__(self):
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: tuple[str, str], limit: int, window: int, now: float | None = None) -> int:
        """Record an attempt. Returns 0 if allowed, else seconds until the next attempt is allowed."""
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(1, math.ceil(q[0] + window - now))
            q.append(now)
            if len(self._hits) > 50_000:                     # keep memory bounded
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    del self._hits[k]
            return 0

    def reset(self):
        with self._lock:
            self._hits.clear()


window = SlidingWindow()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        rule = LIMITS.get(request.url.path) if request.method == "POST" else None
        if rule and settings.rate_limit_enabled:
            bucket, limit, seconds = rule
            wait = window.hit((bucket, limiter_ip(request)), limit, seconds)
            if wait:
                return JSONResponse(
                    {"detail": f"Too many attempts from your network. Try again in {wait} seconds.",
                     "code": "rate_limited", "request_id": getattr(request.state, "request_id", None)},
                    status_code=429, headers={"Retry-After": str(wait)})
        return await call_next(request)
