"""Enrolment limits: 3 per IP per hour (successes only), loopback exempt, and the 100-board unclaimed cap (trimmed after enrolment, not inside create())."""
import os, tempfile, unittest
from flask import Blueprint, Flask, jsonify
from devices import enroll_limit as el
from devices.store import UNCLAIMED_CAP, DeviceStore


class Clock:
    def __init__(self): self.t = 1_000_000.0
    def __call__(self): return self.t


class Limiter(unittest.TestCase):
    def test_window_slides(self):
        c = Clock(); lim = el.EnrollLimiter(clock=c)
        for _ in range(3):
            self.assertEqual(lim.retry_after("1.1.1.1"), 0); lim.record("1.1.1.1"); c.t += 10
        self.assertGreater(lim.retry_after("1.1.1.1"), 0)
        self.assertEqual(lim.retry_after("2.2.2.2"), 0)
        c.t += 3600 - 30 + 1                                  # the first enrolment ages out
        self.assertEqual(lim.retry_after("1.1.1.1"), 0)
    def test_client_ip(self):
        self.assertEqual(el.client_ip("203.0.113.9", "9.9.9.9"), "203.0.113.9")     # header ignored off-box
        self.assertEqual(el.client_ip("127.0.0.1", "198.51.100.7"), "198.51.100.7")
        self.assertIsNone(el.client_ip("127.0.0.1", None))                          # local checks are exempt
        self.assertIsNone(el.client_ip("127.0.0.1", "not an ip"))


class Hooks(unittest.TestCase):
    def setUp(self):
        self.code = 201
        bp = Blueprint("e", __name__)
        @bp.post("/v2/enroll")
        def enroll():
            return jsonify(ok=True), self.code
        self.lim = el.install(bp)
        app = Flask(__name__); app.register_blueprint(bp); self.c = app.test_client()
    def post(self, ip=None):
        h = {"CF-Connecting-IP": ip} if ip else {}
        return self.c.post("/v2/enroll", headers=h)        # test client connects from 127.0.0.1
    def test_fourth_from_same_ip_is_refused(self):
        for _ in range(3): self.assertEqual(self.post("198.51.100.7").status_code, 201)
        r = self.post("198.51.100.7")
        self.assertEqual(r.status_code, 429); self.assertGreater(int(r.headers["Retry-After"]), 0)
        self.assertEqual(self.post("198.51.100.8").status_code, 201)
    def test_failures_do_not_count_and_local_is_exempt(self):
        self.code = 400
        for _ in range(6): self.assertEqual(self.post("198.51.100.7").status_code, 400)
        self.code = 201
        for _ in range(8): self.assertEqual(self.post().status_code, 201)     # no header = local = exempt
        self.assertEqual(self.post("198.51.100.7").status_code, 201)
    def test_trim_runs_after_success_and_never_breaks_it(self):
        calls = []
        class S:
            def trim_unclaimed(self_): calls.append(1)
        class Boom:
            def trim_unclaimed(self_): raise RuntimeError("db")
        for store, want in ((S(), 201), (Boom(), 201)):
            bp = Blueprint("t%d" % len(calls), __name__)
            @bp.post("/v2/enroll")
            def enroll(): return jsonify(ok=True), 201
            el.install(bp, get_store=lambda store=store: store)
            app = Flask(__name__); app.register_blueprint(bp)
            self.assertEqual(app.test_client().post("/v2/enroll").status_code, want)
        self.assertEqual(calls, [1])
    def test_other_routes_untouched(self):
        self.assertEqual(self.c.get("/v2/enroll").status_code, 405)


class Cap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = [1000]
        self.s = DeviceStore(os.path.join(self.tmp.name, "t.db"), clock=lambda: self.t[0])
    def tearDown(self):
        self.s.close(); self.tmp.cleanup()
    def count(self, where="owner_id IS NULL"):
        return self.s.db().execute(f"SELECT COUNT(*) FROM devices WHERE {where}").fetchone()[0]
    def test_cap_evicts_the_longest_silent_unclaimed_board(self):
        self.assertEqual(UNCLAIMED_CAP, 100)
        oid = self.s.db().execute("INSERT INTO owners (public_id, created_at) VALUES ('aaaaaaaa', 1)").lastrowid
        mine, _ = self.s.create("league:afl"); self.s.db().execute("UPDATE devices SET owner_id = ? WHERE public_id = ?", (oid, mine))
        first = None
        for i in range(UNCLAIMED_CAP):
            self.t[0] += 1; pid, _ = self.s.create("league:afl"); first = first or pid
        self.assertEqual(self.count(), UNCLAIMED_CAP)
        self.assertEqual(self.count(), UNCLAIMED_CAP)                                   # create() itself never trims
        self.t[0] += 1; newest, _ = self.s.create("league:afl")
        self.assertEqual(self.count(), UNCLAIMED_CAP + 1)
        self.assertEqual(self.s.trim_unclaimed(), 1)
        self.assertEqual(self.count(), UNCLAIMED_CAP)                                   # back to 100
        ids = {r[0] for r in self.s.db().execute("SELECT public_id FROM devices")}
        self.assertNotIn(first, ids); self.assertIn(newest, ids); self.assertIn(mine, ids)   # oldest went, claimed stays
        self.assertEqual(self.count("owner_id IS NOT NULL"), 1)
    def test_claimed_boards_never_count_toward_the_cap(self):
        oid = self.s.db().execute("INSERT INTO owners (public_id, created_at) VALUES ('bbbbbbbb', 1)").lastrowid
        for _ in range(UNCLAIMED_CAP + 5):
            pid, _ = self.s.create("league:afl"); self.s.db().execute("UPDATE devices SET owner_id = ? WHERE public_id = ?", (oid, pid))
        self.assertEqual(self.count("owner_id IS NOT NULL"), UNCLAIMED_CAP + 5)

if __name__ == "__main__":
    unittest.main()
