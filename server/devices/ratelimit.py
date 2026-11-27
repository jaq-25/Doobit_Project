"""Tiny in-process sliding-window limiter, used to cap enrolments.

Same single-process assumption as core/cache.py (gunicorn -w 1 --threads N).
Keeping it in memory also means IP addresses never touch the disk. If the app
ever runs several workers, move this into the database or into a Cloudflare
rate-limiting rule (which is also the right first line of defence).
"""
import threading
import time
from collections import deque

MAX_KEYS = 10_000   # sweep expired keys beyond this, so a flood of IPs can't grow it forever


class SlidingWindow:
    def __init__(self, limit, window_seconds, clock=time.monotonic):
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits = {}
        self._lock = threading.Lock()

    def hit(self, key):
        """Record an attempt. Returns 0 if allowed, else seconds until it would be.
        Refused attempts are not recorded, so hammering never extends the wait."""
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            self._drop_expired(hits, now)
            if len(hits) >= self.limit:
                return int(hits[0] + self.window - now) + 1
            hits.append(now)
            if len(self._hits) > MAX_KEYS:
                self._sweep(now)
            return 0

    def wait(self, key):
        """Seconds until `key` may act, WITHOUT recording an attempt (0 = may act now).
        Use with hit() when only some outcomes (say, failures) should count."""
        now = self._clock()
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return 0
            self._drop_expired(hits, now)
            if len(hits) >= self.limit:
                return int(hits[0] + self.window - now) + 1
            return 0

    def _drop_expired(self, hits, now):
        while hits and hits[0] <= now - self.window:
            hits.popleft()

    def _sweep(self, now):
        for key in list(self._hits):
            self._drop_expired(self._hits[key], now)
            if not self._hits[key]:
                del self._hits[key]
