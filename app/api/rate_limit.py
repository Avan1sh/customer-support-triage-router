"""Per-visitor limits for the public endpoints that cost an LLM call.

Counts are kept in memory, so they are per server process. Behind a reverse proxy,
set CLIENT_IP_HEADER (or FORWARDED_ALLOW_IPS for Uvicorn), or every visitor shares
the proxy's address.
"""
import time
from collections import deque

from fastapi import HTTPException, Request

from app.config import CLIENT_IP_HEADER


def visitor_address(request: Request) -> str:
    if CLIENT_IP_HEADER and (address := request.headers.get(CLIENT_IP_HEADER)):
        return address
    return request.client.host if request.client else ""


class RateLimit:
    """A FastAPI dependency: allows `limit` requests per visitor per `window_s`."""

    def __init__(self, limit: int, window_s: int) -> None:
        self.limit = limit
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = {}

    async def __call__(self, request: Request) -> None:  # async: no thread races
        now = time.monotonic()
        if len(self._hits) > 10_000:  # forget visitors whose window has passed
            self._hits = {
                visitor: hits
                for visitor, hits in self._hits.items()
                if hits[-1] > now - self.window_s
            }
        visitor = visitor_address(request)
        hits = self._hits.setdefault(visitor, deque())
        while hits and hits[0] <= now - self.window_s:
            hits.popleft()
        if len(hits) >= self.limit:
            retry_after = int(hits[0] + self.window_s - now) + 1
            raise HTTPException(
                status_code=429,
                detail="Too many messages. Please wait a few minutes and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)

    def reset(self) -> None:
        self._hits.clear()


chat_limit = RateLimit(limit=30, window_s=10 * 60)
ticket_limit = RateLimit(limit=10, window_s=10 * 60)
