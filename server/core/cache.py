"""In-process TTL cache with stale-on-error.

One upstream fetch serves every device. If the upstream fails, the last good
value keeps being served instead of blanking everyone's display.

Run gunicorn with ONE worker and several threads so all requests share this
cache:  gunicorn -w 1 --threads 4 app:app
"""
import threading
import time

FAIL_BACKOFF = 5   # seconds to leave a feed alone after a failed fetch with nothing cached


class TTLCache:
    def __init__(self):
        self._items = {}
        self._failed = {}
        self._locks = {}
        self._guard = threading.Lock()

    def _key_lock(self, key):
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def get_or_set(self, key, fetch, ttl_for):
        """Return a fresh cached value, else call fetch(); ttl_for(value) -> seconds."""
        with self._key_lock(key):
            hit = self._items.get(key)
            if hit and hit[1] > time.monotonic():
                return hit[0]
            if not hit and self._failed.get(key, 0) > time.monotonic():
                return None          # the feed just failed and we have nothing older: do not retry yet
            try:
                value = fetch()
            except Exception as exc:
                print(f"cache[{key}]: fetch failed: {exc}")
                if not hit:
                    self._failed[key] = time.monotonic() + FAIL_BACKOFF
                return hit[0] if hit else None
            self._failed.pop(key, None)
            self._items[key] = (value, time.monotonic() + ttl_for(value))
            return value
