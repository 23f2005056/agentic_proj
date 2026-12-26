"""Limit repeated wrong access codes, per client address.

The counts are kept in this process's memory: they need the single worker that is
deployed, and a restart clears them. They slow guessing from one address. Guessing
from many addresses is stopped only by a long, random access code.
"""

from __future__ import annotations

import ipaddress
import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from fastapi import Request

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60
MAX_CLIENTS = 10_000  # bounds the memory; the client that failed longest ago is dropped


class AttemptLimiter:
    """Refuse a client that failed ``MAX_FAILURES`` times within the window.

    Used only from the event loop, so it needs no lock.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()

    def retry_after(self, client: str) -> int | None:
        """Seconds until this client may try again, or None if it may try now."""
        failures = self._failures.get(client)
        if failures is None or len(failures) < MAX_FAILURES:
            return None
        remaining = failures[0] + WINDOW_SECONDS - self._clock()
        return math.ceil(remaining) if remaining > 0 else None

    def record_failure(self, client: str) -> None:
        # Only the latest failures matter, so the oldest falls out by itself.
        self._failures.setdefault(client, deque(maxlen=MAX_FAILURES)).append(self._clock())
        self._failures.move_to_end(client)
        if len(self._failures) > MAX_CLIENTS:
            self._failures.popitem(last=False)


def client_key(request: Request, *, behind_render: bool) -> str:
    """The client's address, or for IPv6 its /64 network (one subscriber).

    On Render every request arrives through its edge, which sets CF-Connecting-IP
    and refuses a request that brings its own. X-Forwarded-For is never read: it
    keeps whatever the client sent. ``request.client`` is not used there either,
    because Render sets FORWARDED_ALLOW_IPS=*, which lets uvicorn fill it from that
    header. Without exactly one valid address, requests share one count.

    Anywhere else, no header is believed and the connection's own address counts.
    """
    if behind_render:
        values = request.headers.getlist("CF-Connecting-IP")
        text = values[0].strip() if len(values) == 1 else ""
    else:
        text = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((int(address), 64), strict=False))
    return str(address)
