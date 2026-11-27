import contextlib
import io
import os
import re
import time
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock

from flask import Flask

import devices
from core.models import GameState, TeamStyle, LIVE, UPCOMING
from devices import targets
from devices.ratelimit import SlidingWindow
from devices.store import MIGRATIONS, DeviceStore, TOUCH_EVERY, PRUNE_AFTER, hash_token, clean_fw
from providers.base import Provider
from providers.registry import PROVIDERS

TOKEN = re.compile(r"^[0-9a-f]{64}$")
PUBLIC_ID = re.compile(r"^[a-z2-7]{8}$")


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


class FakeProvider(Provider):
    """A league that needs no network: one live game and one upcoming game."""
    league = "fake"

    def fetch_games(self):
        return [
            GameState("fake", 1, "Home", "Away", LIVE, 50, 43, 0.5, None),
            GameState("fake", 2, "Other", "Rival", UPCOMING, 0, 0, 0.0, time.time() + 3600),
        ]

    def team_style(self, name):
        colour = "ff0000" if name in ("Home", "Away") else "0000ff"
        return TeamStyle([[colour] * 4 for _ in range(8)], "ffffff", "000000", None)


def make_state(db_path, clock=None, per_ip=10, per_hour=300, target="league:fake"):
    return devices.V2State(DeviceStore(db_path, clock or Clock()), target, per_ip, per_hour)


class TempDb(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.db")
        self.addCleanup(self.dir.cleanup)

    def raw(self, sql, *args):
        """Run SQL against the test database from outside the store."""
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(sql, args).fetchall()
            conn.commit()
        return rows


class Store(TempDb):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.store = DeviceStore(self.path, self.clock)
        self.addCleanup(self.store.close)

    def test_create_returns_id_and_token_and_stores_only_the_hash(self):
        public_id, token = self.store.create("league:afl", "2.0.0")
        self.assertRegex(public_id, PUBLIC_ID)
        self.assertRegex(token, TOKEN)
        raw = self.raw("SELECT * FROM devices")
        self.assertEqual(len(raw), 1)
        self.assertNotIn(token, str(raw))
        self.assertIn(hash_token(token), raw[0])

    def test_authenticate(self):
        public_id, token = self.store.create("league:afl")
        device = self.store.authenticate(token)
        self.assertEqual(device.public_id, public_id)
        self.assertEqual(device.target, "league:afl")
        self.assertIsNone(device.owner_id)

    def test_authenticate_rejects_bad_tokens(self):
        _, token = self.store.create("league:afl")
        wrong = ("0" if token[0] != "0" else "1") + token[1:]
        for bad in (None, "", "abc", token.upper(), token + "0", wrong, "g" * 64):
            self.assertIsNone(self.store.authenticate(bad), repr(bad))

    def test_revoked_looks_like_unknown(self):
        public_id, token = self.store.create("league:afl")
        self.assertTrue(self.store.revoke(public_id))
        self.assertIsNone(self.store.authenticate(token))
        self.assertFalse(self.store.revoke(public_id))

    def test_tokens_and_ids_are_unique(self):
        made = [self.store.create("league:afl") for _ in range(200)]
        self.assertEqual(len({i for i, _ in made}), 200)
        self.assertEqual(len({t for _, t in made}), 200)

    def test_touch_is_throttled(self):
        _, token = self.store.create("league:afl")
        device = self.store.authenticate(token)
        self.clock.now += TOUCH_EVERY - 1
        self.store.touch(device)
        self.assertEqual(self.store.authenticate(token).last_seen, device.last_seen)
        self.clock.now += 2
        self.store.touch(device)
        self.assertGreater(self.store.authenticate(token).last_seen, device.last_seen)

    def test_touch_records_a_changed_firmware_straight_away(self):
        _, token = self.store.create("league:afl", "2.0.0")
        device = self.store.authenticate(token)
        self.store.touch(device, "2.1.0")
        self.assertEqual(self.store.authenticate(token).fw, "2.1.0")
        self.store.touch(self.store.authenticate(token), None)   # no header keeps the old value
        self.assertEqual(self.store.authenticate(token).fw, "2.1.0")

    def test_clean_fw(self):
        self.assertEqual(clean_fw("2.0.0"), "2.0.0")
        for bad in (None, "", "x" * 17, "2.0 0", "<script>", "a/b"):
            self.assertIsNone(clean_fw(bad), repr(bad))

    def test_prune_only_removes_silent_unclaimed_devices(self):
        _, old_token = self.store.create("league:afl")
        _, claimed_token = self.store.create("league:afl")
        self.raw("UPDATE devices SET owner_id = 1 WHERE token_hash = ?", hash_token(claimed_token))
        self.clock.now += PRUNE_AFTER - 10
        _, fresh_token = self.store.create("league:afl")
        self.clock.now += 20      # the first two are now just past the cutoff
        self.assertEqual(self.store.prune(), 1)
        self.assertIsNone(self.store.authenticate(old_token))
        self.assertIsNotNone(self.store.authenticate(claimed_token))
        self.assertIsNotNone(self.store.authenticate(fresh_token))

    def test_admin_helpers(self):
        public_id, token = self.store.create("league:afl")
        self.assertEqual(self.store.count(), 1)
        self.assertEqual(self.store.recent()[0].public_id, public_id)
        self.assertTrue(self.store.set_target(public_id, "league:nba"))
        self.assertEqual(self.store.authenticate(token).target, "league:nba")
        self.assertFalse(self.store.set_target("nope0000", "league:nba"))

    def test_backup_is_a_usable_copy(self):
        _, token = self.store.create("league:afl")
        copy = os.path.join(self.dir.name, "copy.db")
        self.store.backup(copy)
        restored = DeviceStore(copy)
        self.addCleanup(restored.close)
        self.assertIsNotNone(restored.authenticate(token))


class Migrations(TempDb):
    def test_applies_once_and_reopens_cleanly(self):
        first = DeviceStore(self.path)
        first.count()
        first.close()
        second = DeviceStore(self.path)
        self.addCleanup(second.close)
        self.assertEqual(second.count(), 0)
        self.assertEqual(self.raw("PRAGMA user_version")[0][0], len(MIGRATIONS))

    def test_threads_starting_together_do_not_clash(self):
        store, errors = DeviceStore(self.path), []

        def work():
            try:
                for _ in range(20):
                    store.create("league:afl")
            except Exception as exc:     # noqa: BLE001 - the test reports whatever happened
                errors.append(exc)
            finally:
                store.close()

        threads = [threading.Thread(target=work) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.addCleanup(store.close)
        self.assertEqual(store.count(), 120)

    def test_two_stores_migrating_the_same_file(self):
        first, second = DeviceStore(self.path), DeviceStore(self.path)
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        first.count()
        second.count()
        self.assertNotEqual(first.create("league:afl")[0], second.create("league:afl")[0])


class Limiter(unittest.TestCase):
    def test_window(self):
        clock = Clock(100.0)
        limiter = SlidingWindow(3, 60, clock)
        self.assertEqual([limiter.hit("a") for _ in range(3)], [0, 0, 0])
        wait = limiter.hit("a")
        self.assertTrue(1 <= wait <= 61, wait)
        self.assertEqual(limiter.hit("b"), 0)         # another key is independent
        clock.now += 61
        self.assertEqual(limiter.hit("a"), 0)         # the window has passed

    def test_refused_attempts_do_not_extend_the_wait(self):
        clock = Clock(0.0)
        limiter = SlidingWindow(1, 60, clock)
        limiter.hit("a")
        for _ in range(50):
            clock.now += 1
            limiter.hit("a")
        clock.now = 61
        self.assertEqual(limiter.hit("a"), 0)


class Targets(unittest.TestCase):
    def test_validation(self):
        self.assertTrue(targets.is_valid("league:afl"))
        self.assertTrue(targets.is_valid("league:nba:Dallas Mavericks"))
        for bad in ("", "league", "league:", "league:nope", "canvas:abc", "x:afl", "canvas:"):
            self.assertFalse(targets.is_valid(bad), bad)

    def test_unknown_kind_has_nothing_to_show(self):
        self.assertIsNone(targets.resolve("future:kind", 15))
        self.assertIsNone(targets.resolve("league:nope", 15))

    def test_a_canvas_with_no_context_falls_back_to_the_league_not_to_nothing(self):
        with mock.patch.dict(PROVIDERS, {"fake": FakeProvider()}):
            ctx = targets.Context(fallback="league:fake")
            poll = targets.resolve("canvas:aaaaaaaaaa", 15, ctx)
        self.assertIsNotNone(poll)
        self.assertRegex(poll.frame, r"^[0-9a-f]{384}$")


class Routes(TempDb):
    """The real app, pointed at a temporary database and a league that needs no network."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(PROVIDERS, {"fake": FakeProvider()})
        patcher.start()
        self.addCleanup(patcher.stop)
        import app as app_module
        self.app = app_module.app
        self.install(make_state(self.path))

    def install(self, state):
        self.app.extensions["doobit_v2"] = state
        self.addCleanup(state.store.close)
        self.client = self.app.test_client()

    def enrol(self, **headers):
        return self.client.post("/v2/enroll", json={}, headers=headers)

    def frame(self, token, **headers):
        return self.client.get("/v2/frame", headers={"X-Doobit-Token": token, **headers})

    # ----- enrol -----

    def test_enrol_returns_a_token_once(self):
        resp = self.enrol(**{"X-Doobit-Fw": "2.0.0"})
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["v"], 1)
        self.assertRegex(body["id"], PUBLIC_ID)
        self.assertRegex(body["tok"], TOKEN)
        self.assertEqual(set(body), {"v", "id", "tok"})

    def test_enrol_is_post_only_and_never_cached(self):
        self.assertEqual(self.client.get("/v2/enroll").status_code, 405)
        resp = self.enrol()
        self.assertEqual(resp.headers["Cache-Control"], "no-store")

    def test_enrol_ignores_the_body_and_rejects_huge_ones(self):
        self.assertEqual(self.client.post("/v2/enroll", data="x" * 2000).status_code, 413)
        self.assertEqual(self.client.post("/v2/enroll").status_code, 201)

    def test_new_boards_get_the_default_target(self):
        self.enrol()
        self.assertEqual(self.app.extensions["doobit_v2"].store.recent()[0].target, "league:fake")

    def test_per_client_limit_returns_429_with_retry_after(self):
        self.install(make_state(self.path, per_ip=2))
        self.assertEqual(self.enrol().status_code, 201)
        self.assertEqual(self.enrol().status_code, 201)
        resp = self.enrol()
        self.assertEqual(resp.status_code, 429)
        self.assertGreaterEqual(int(resp.headers["Retry-After"]), 1)

    def test_limit_uses_the_cloudflare_address_so_clients_are_separate(self):
        self.install(make_state(self.path, per_ip=1))
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "203.0.113.1"}).status_code, 201)
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "203.0.113.2"}).status_code, 201)
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "203.0.113.1"}).status_code, 429)

    def test_ipv6_clients_are_grouped_by_64(self):
        self.install(make_state(self.path, per_ip=1))
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "2001:db8:1:2::1"}).status_code, 201)
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "2001:db8:1:2:ffff::9"}).status_code, 429)
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "2001:db8:1:3::1"}).status_code, 201)

    def test_total_limit_applies_across_clients(self):
        self.install(make_state(self.path, per_hour=2))
        for n in (1, 2):
            self.assertEqual(self.enrol(**{"CF-Connecting-IP": f"203.0.113.{n}"}).status_code, 201)
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "203.0.113.9"}).status_code, 429)

    def test_a_garbage_client_address_does_not_break_enrolment(self):
        self.assertEqual(self.enrol(**{"CF-Connecting-IP": "not-an-ip"}).status_code, 201)

    # ----- frame -----

    def test_frame_needs_a_valid_token(self):
        for token in ("", "nonsense", "0" * 64):
            resp = self.frame(token)
            self.assertEqual(resp.status_code, 401, token)
            self.assertEqual(resp.get_json(), {"error": "unauthorised"})
        self.assertEqual(self.client.get("/v2/frame").status_code, 401)

    def test_token_in_the_query_string_is_not_accepted(self):
        token = self.enrol().get_json()["tok"]
        self.assertEqual(self.client.get(f"/v2/frame?tok={token}").status_code, 401)

    def test_enrol_then_frame_end_to_end(self):
        token = self.enrol().get_json()["tok"]
        resp = self.frame(token, **{"X-Doobit-Fw": "2.0.0"})
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(set(body), {"v", "b", "poll", "f"})
        self.assertEqual(body["v"], 1)
        self.assertRegex(body["f"], r"^[0-9a-f]{384}$")
        self.assertEqual(body["b"], 15)
        self.assertEqual(resp.headers["X-Doobit-Poll"], str(body["poll"]))
        self.assertEqual(resp.headers["Cache-Control"], "no-store")
        self.assertTrue(resp.headers["ETag"])

    def test_conditional_get_gives_304_that_still_carries_the_interval(self):
        token = self.enrol().get_json()["tok"]
        first = self.frame(token)
        again = self.frame(token, **{"If-None-Match": first.headers["ETag"]})
        self.assertEqual(again.status_code, 304)
        self.assertEqual(again.data, b"")
        self.assertIn("X-Doobit-Poll", again.headers)

    def test_a_304_is_never_given_to_an_unauthenticated_caller(self):
        token = self.enrol().get_json()["tok"]
        etag = self.frame(token).headers["ETag"]
        self.assertEqual(self.frame("0" * 64, **{"If-None-Match": etag}).status_code, 401)

    def test_revoked_device_gets_401(self):
        body = self.enrol().get_json()
        self.app.extensions["doobit_v2"].store.revoke(body["id"])
        self.assertEqual(self.frame(body["tok"]).status_code, 401)

    def test_target_with_nothing_to_show_gives_503_with_retry_after(self):
        body = self.enrol().get_json()
        self.app.extensions["doobit_v2"].store.set_target(body["id"], "future:kind")
        resp = self.frame(body["tok"])
        self.assertEqual(resp.status_code, 503)
        self.assertIn("Retry-After", resp.headers)

    def test_changing_the_target_changes_what_the_board_gets(self):
        body = self.enrol().get_json()
        store = self.app.extensions["doobit_v2"].store
        live = self.frame(body["tok"]).get_json()
        self.assertTrue(store.set_target(body["id"], "league:fake:Other"))
        upcoming = self.frame(body["tok"]).get_json()
        self.assertNotEqual(upcoming["f"], live["f"])

    def test_a_board_is_never_told_to_sleep_longer_than_the_cap(self):
        """A board sleeps for what its last answer said, so a long poll delays noticing a target switch."""
        body = self.enrol().get_json()
        state = self.app.extensions["doobit_v2"]
        state.store.set_target(body["id"], "league:fake:Other")     # a game an hour away: 300 s uncapped
        resp = self.frame(body["tok"])
        self.assertLessEqual(resp.get_json()["poll"], state.max_poll)
        self.assertEqual(resp.headers["X-Doobit-Poll"], str(resp.get_json()["poll"]))

    def test_the_cap_applies_to_a_304_too(self):
        body = self.enrol().get_json()
        state = self.app.extensions["doobit_v2"]
        state.store.set_target(body["id"], "league:fake:Other")
        first = self.frame(body["tok"])
        again = self.frame(body["tok"], **{"If-None-Match": first.headers["ETag"]})
        self.assertEqual(again.status_code, 304)
        self.assertLessEqual(int(again.headers["X-Doobit-Poll"]), state.max_poll)

    def test_a_larger_cap_lets_slow_content_poll_slower(self):
        body = self.enrol().get_json()
        state = self.app.extensions["doobit_v2"]
        state.max_poll = 600
        state.store.set_target(body["id"], "league:fake:Other")
        self.assertGreater(self.frame(body["tok"]).get_json()["poll"], 5)

    def test_no_data_retry_is_short_so_a_switch_is_noticed(self):
        body = self.enrol().get_json()
        state = self.app.extensions["doobit_v2"]
        state.store.set_target(body["id"], "future:kind")
        retry = int(self.frame(body["tok"]).headers["Retry-After"])
        self.assertLessEqual(retry, 10)

    # ----- trouble -----

    def test_a_database_failure_is_503_not_401_or_500(self):
        token = self.enrol().get_json()["tok"]
        store = self.app.extensions["doobit_v2"].store
        with mock.patch.object(store, "authenticate", side_effect=sqlite3.OperationalError("disk I/O error")), \
                self.assertLogs(self.app.logger, level="ERROR") as logs:
            resp = self.frame(token)
        self.assertIn("disk I/O error", logs.output[0])
        self.assertEqual(resp.status_code, 503)
        self.assertIn("Retry-After", resp.headers)

    def test_an_unusable_database_path_breaks_v2_but_not_v1(self):
        self.install(make_state("/nonexistent-dir/x.db"))
        with self.assertLogs(self.app.logger, level="ERROR"):
            self.assertEqual(self.enrol().status_code, 503)
        self.assertEqual(self.client.get("/v1/leagues").status_code, 200)

    def test_v1_routes_still_work_and_are_untouched(self):
        self.assertEqual(self.client.get("/v1/leagues").get_json(), sorted(PROVIDERS))
        self.assertEqual(self.client.get("/v1/fake/frame").status_code, 200)


class WiringIsolated(TempDb):
    def test_init_app_registers_only_its_own_prefixes(self):
        mini = Flask(__name__)
        devices.init_app(mini, make_state(self.path))
        rules = sorted(r.rule for r in mini.url_map.iter_rules() if r.endpoint != "static")
        self.assertTrue(all(r.startswith(("/v2/", "/api/", "/app/")) or r == "/app/" for r in rules), rules)
        self.assertEqual([r for r in rules if r.startswith("/v2/")], ["/v2/enroll", "/v2/frame", "/v2/signin"])

    def test_default_target_from_env_is_validated(self):
        with mock.patch.dict(os.environ, {"DOOBIT_DEFAULT_TARGET": "league:nope", "DOOBIT_DB": self.path}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(devices.V2State.from_env().default_target, "league:afl")
        self.assertIn("not valid", out.getvalue())
        with mock.patch.dict(os.environ, {"DOOBIT_DEFAULT_TARGET": "league:nba", "DOOBIT_DB": self.path}):
            self.assertEqual(devices.V2State.from_env().default_target, "league:nba")

    def test_numeric_settings_fall_back_when_garbage(self):
        with mock.patch.dict(os.environ, {"DOOBIT_ENROLL_PER_IP_HOUR": "lots", "DOOBIT_DB": self.path}):
            state = devices.V2State.from_env()
        self.assertEqual(state._per_ip.limit, 10)


if __name__ == "__main__":
    unittest.main()
