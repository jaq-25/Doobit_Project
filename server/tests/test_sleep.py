"""Sleep schedule, power, league brightness: window maths, store settings, and the /v2/frame hooks."""
import json, os, sqlite3, tempfile, unittest
from datetime import datetime, timezone
from flask import Blueprint, Flask, jsonify, make_response, request
from devices import sleep
from devices.store import MIGRATIONS, DeviceStore

def ts(h, m=0):   # epoch for 2026-11-05 h:m UTC
    return datetime(2026, 11, 5, h, m, tzinfo=timezone.utc).timestamp()

BASE = {"power": 1, "sleep_on": 1, "sleep_start": 1365, "sleep_end": 465, "tz": None, "tz_offset": 0,
        "brightness": None, "target": "league:afl"}

class Windows(unittest.TestCase):
    def test_overnight(self):
        for h, m, want in ((22, 44, False), (22, 45, True), (23, 59, True), (0, 0, True), (7, 44, True), (7, 45, False), (12, 0, False)):
            self.assertEqual(sleep.is_asleep(BASE, ts(h, m)), want, (h, m))
    def test_same_day_window(self):
        s = dict(BASE, sleep_start=60, sleep_end=120)
        self.assertTrue(sleep.is_asleep(s, ts(1, 30))); self.assertFalse(sleep.is_asleep(s, ts(2, 0)))
    def test_equal_times_and_off(self):
        self.assertFalse(sleep.is_asleep(dict(BASE, sleep_start=5, sleep_end=5), ts(5)))
        self.assertFalse(sleep.is_asleep(dict(BASE, sleep_on=0), ts(23)))
    def test_power_off_beats_everything(self):
        self.assertTrue(sleep.is_asleep(dict(BASE, power=0, sleep_on=0), ts(12)))
    def test_timezone_and_offset(self):
        s = dict(BASE, tz="Australia/Sydney")          # UTC+11 in November
        self.assertTrue(sleep.is_asleep(s, ts(12)))     # 23:00 local
        self.assertFalse(sleep.is_asleep(s, ts(3)))     # 14:00 local
        o = dict(BASE, tz_offset=660)
        self.assertTrue(sleep.is_asleep(o, ts(12)))
        bad = dict(BASE, tz="Not/AZone", tz_offset=660)   # unknown zone falls back to the offset
        self.assertTrue(sleep.is_asleep(bad, ts(12)))
    def test_valid_tz(self):
        self.assertTrue(sleep.valid_tz("Australia/Sydney")); self.assertFalse(sleep.valid_tz("a b;")); self.assertFalse(sleep.valid_tz(5))

class Plan(unittest.TestCase):
    def test_none_when_nothing_to_do(self):
        self.assertIsNone(sleep.frame_plan(BASE, ts(12)))
    def test_brightness_only_for_leagues(self):
        self.assertEqual(sleep.frame_plan(dict(BASE, brightness=99), ts(12)), {"asleep": False, "b": 45})
        self.assertIsNone(sleep.frame_plan(dict(BASE, brightness=20, target="canvas:x"), ts(12)))
    def test_rewrite_sleep_and_304(self):
        plan = {"asleep": True, "b": None}
        st, et, out = sleep.rewrite(plan, {"v": 1, "b": 20, "poll": 5, "f": "ab" * 192}, '"x"', None)
        self.assertEqual((st, out["sl"], out["f"], out["b"]), (200, 1, "0" * 384, 20))
        self.assertEqual(sleep.rewrite(plan, {"v": 1}, '"y"', et)[0], 304)
    def test_rewrite_brightness(self):
        plan = {"asleep": False, "b": 12}
        st, et, out = sleep.rewrite(plan, {"v": 1, "b": 30, "f": "a" * 384}, '"x"', None)
        self.assertEqual((out["b"], "sl" in out), (12, False))
        self.assertEqual(sleep.rewrite(plan, {}, '"x"', et)[0], 304)
        self.assertNotEqual(sleep.rewrite(plan, {}, '"z"', et)[0], 304)   # raw frame changed -> resend
    def test_failed_reply_while_asleep(self):
        st, et, out = sleep.rewrite({"asleep": True, "b": None}, None, None, None)
        self.assertEqual((st, out["sl"]), (200, 1))

class StoreSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.db")
        self.store = DeviceStore(self.path)
        self.pid, self.token = self.store.create("league:afl")
    def tearDown(self):
        self.store.close(); self.tmp.cleanup()
    def _claim(self):
        oid = self.store.db().execute("INSERT INTO owners (public_id, created_at) VALUES ('aaaaaaaa', 1)").lastrowid
        self.store.db().execute("UPDATE devices SET owner_id = ? WHERE public_id = ?", (oid, self.pid))
        return oid
    def test_defaults_set_whitelist_release(self):
        oid = self._claim()
        d = self.store.settings_for_boards(oid)[self.pid]
        self.assertEqual((d["power"], d["sleep_on"], d["sleep_start"], d["sleep_end"]), (1, 0, 1365, 465))
        self.assertTrue(self.store.set_board_settings(oid, self.pid, {"power": 0, "sleep_on": 1, "sleep_start": 60, "token_hash": "x", "owner_id": 9}))
        d = self.store.settings_for_boards(oid)[self.pid]
        self.assertEqual((d["power"], d["sleep_on"], d["sleep_start"]), (0, 1, 60))
        self.assertEqual(self.store.board_of(oid, self.pid).owner_id, oid)       # whitelist held
        self.assertFalse(self.store.set_board_settings(oid + 1, self.pid, {"power": 1}))   # not yours
        self.assertEqual(self.store.frame_settings(self.token)["power"], 0)
        self.assertIsNone(self.store.frame_settings("zz"))
        self.store.release_board(oid, self.pid, "league:afl")
        d = self.store.frame_settings(self.token)
        self.assertEqual((d["power"], d["sleep_on"], d["brightness"]), (1, 0, None))
    def test_upgrade_from_schema_3(self):
        p = os.path.join(self.tmp.name, "old.db")
        c = sqlite3.connect(p)
        for n in range(3):
            for st in MIGRATIONS[n]: c.execute(st)
            c.execute(f"PRAGMA user_version = {n + 1}")
        c.execute("INSERT INTO devices (token_hash, public_id, target, created_at, last_seen) VALUES ('h','pub','league:afl',1,1)")
        c.commit(); c.close()
        s = DeviceStore(p)
        row = s.db().execute("SELECT power, sleep_on, sleep_start, sleep_end FROM devices").fetchone()
        self.assertEqual(tuple(row), (1, 0, 1365, 465)); s.close()

class Hooks(unittest.TestCase):
    """A fake /v2/frame route behind the real hooks."""
    def setUp(self):
        self.settings = dict(BASE, sleep_on=0)
        outer = self
        class FakeStore:
            def frame_settings(self, token):
                return None if token == "bad" else dict(outer.settings)
        bp = Blueprint("t", __name__)
        @bp.get("/v2/frame")
        def frame():
            raw = '"raw1"'
            if request.headers.get("If-None-Match") == raw:
                r = make_response("", 304)
            else:
                r = make_response(jsonify(v=1, b=30, poll=5, f="ab" * 192))
            r.headers["ETag"] = raw; r.headers["X-Doobit-Poll"] = "5"
            return r
        sleep.install(bp, lambda: FakeStore())
        app = Flask(__name__); app.register_blueprint(bp); self.c = app.test_client()
    def get(self, inm=None, tok="ok"):
        h = {"X-Doobit-Token": tok}
        if inm: h["If-None-Match"] = inm
        return self.c.get("/v2/frame", headers=h)
    def test_untouched_when_awake(self):
        r = self.get(); self.assertEqual((r.get_json()["b"], r.headers["ETag"]), (30, '"raw1"'))
        self.assertEqual(self.get('"raw1"').status_code, 304)
    def test_power_off_blanks_then_304_then_wakes(self):
        self.settings["power"] = 0
        r = self.get(); j = r.get_json()
        self.assertEqual((j["sl"], j["f"], r.headers["X-Doobit-Poll"]), (1, "0" * 384, "5"))
        r2 = self.get(r.headers["ETag"]); self.assertEqual(r2.status_code, 304); self.assertEqual(r2.headers["X-Doobit-Poll"], "5")
        self.settings["power"] = 1
        r3 = self.get(r.headers["ETag"]); self.assertEqual(r3.status_code, 200); self.assertNotIn("sl", r3.get_json())
    def test_brightness_override(self):
        self.settings["brightness"] = 9
        r = self.get(); self.assertEqual(r.get_json()["b"], 9)
        self.assertEqual(self.get(r.headers["ETag"]).status_code, 304)
    def test_unknown_token_untouched(self):
        self.assertEqual(self.get(tok="bad").get_json()["b"], 30)
    def test_db_error_fails_open(self):
        class Boom:
            def frame_settings(self, t): raise RuntimeError("db")
        bp = Blueprint("t2", __name__)
        @bp.get("/v2/frame")
        def f(): return jsonify(b=30)
        sleep.install(bp, lambda: Boom())
        app = Flask(__name__); app.register_blueprint(bp)
        self.assertEqual(app.test_client().get("/v2/frame").get_json()["b"], 30)

if __name__ == "__main__":
    unittest.main()
