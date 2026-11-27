import unittest
from unittest import mock

from core import cache as cache_mod
from core.cache import TTLCache


class FailureBackoff(unittest.TestCase):
    """Boards now poll every ~5 s, so a feed that is down must not be hit on every poll."""

    def setUp(self):
        self.calls = 0
        self.now = 1000.0
        patch = mock.patch.object(cache_mod.time, "monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)

    def broken(self):
        self.calls += 1
        raise OSError("upstream down")

    def test_a_failed_first_fetch_is_not_retried_straight_away(self):
        c = TTLCache()
        for _ in range(10):
            self.assertIsNone(c.get_or_set("k", self.broken, lambda v: 30))
        self.assertEqual(self.calls, 1)

    def test_it_tries_again_after_the_backoff(self):
        c = TTLCache()
        c.get_or_set("k", self.broken, lambda v: 30)
        self.now += cache_mod.FAIL_BACKOFF + 0.1
        c.get_or_set("k", self.broken, lambda v: 30)
        self.assertEqual(self.calls, 2)

    def test_a_recovered_feed_is_served_and_cached(self):
        c = TTLCache()
        c.get_or_set("k", self.broken, lambda v: 30)
        self.now += cache_mod.FAIL_BACKOFF + 0.1
        self.assertEqual(c.get_or_set("k", lambda: "ok", lambda v: 30), "ok")
        self.assertEqual(c.get_or_set("k", self.broken, lambda v: 30), "ok")   # still fresh, no refetch

    def test_stale_value_still_wins_over_the_backoff(self):
        c = TTLCache()
        c.get_or_set("k", lambda: "old", lambda v: 1)
        self.now += 10
        self.assertEqual(c.get_or_set("k", self.broken, lambda v: 30), "old")


if __name__ == "__main__":
    unittest.main()
