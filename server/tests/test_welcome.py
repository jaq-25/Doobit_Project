"""Welcome picture for unclaimed boards, and the retired /afl/* endpoints."""
import time, unittest
from flask import Blueprint, Flask, jsonify, make_response, request
from devices import retire, sleep, welcome
from devices.store import DeviceStore, hash_token

BASE = {"power": 1, "sleep_on": 0, "sleep_start": 1365, "sleep_end": 465, "tz": None, "tz_offset": 0,
        "brightness": None, "target": "league:afl"}
NOW = 1_800_000_000


class Picture(unittest.TestCase):
    def test_frame_is_a_valid_poll_frame(self):
        self.assertEqual(len(welcome.FRAME), 384)
        self.assertRegex(welcome.FRAME, r"^[0-9a-f]{384}$")

    def test_shape_matches_the_artwork(self):
        px = [welcome.FRAME[i * 6:(i + 1) * 6] for i in range(64)]
        def at(x, y): return px[y * 8 + x]
        self.assertEqual([at(x, 0) for x in range(8)], ["000000"] * 4 + ["8c00ff"] * 4)
        self.assertEqual([at(x, 3) for x in range(8)], ["ffffff"] * 6 + ["000000", "8c00ff"])
        self.assertEqual([at(7, y) for y in range(8)], ["8c00ff"] * 8)
        self.assertEqual(at(3, 1), "ffffff"); self.assertEqual(at(4, 1), "8c00ff")
        self.assertEqual(at(4, 6), "8c00ff"); self.assertEqual(at(3, 5), "ffffff")

    def test_colours_are_only_purple_white_and_off(self):
        self.assertEqual({welcome.FRAME[i:i + 6] for i in range(0, 384, 6)}, {"000000", "8c00ff", "ffffff"})


class Plan(unittest.TestCase):
    def test_unclaimed_without_a_code_gets_the_picture(self):
        self.assertTrue(sleep.frame_plan(dict(BASE, owner_id=None, code_live=0), NOW).get("logo"))

    def test_a_live_code_beats_the_picture(self):
        self.assertIsNone(sleep.frame_plan(dict(BASE, owner_id=None, code_live=1), NOW))

    def test_owned_boards_are_untouched(self):
        self.assertIsNone(sleep.frame_plan(dict(BASE, owner_id=7, code_live=0), NOW))

    def test_settings_without_owner_info_are_untouched(self):
        self.assertIsNone(sleep.frame_plan(dict(BASE), NOW))


class Hooks(unittest.TestCase):
    def setUp(self):
        self.settings = dict(BASE, owner_id=None, code_live=0)
        outer = self
        class FakeStore:
            def frame_settings(self, token):
                return dict(outer.settings)
        self.route_status = 200
        bp = Blueprint("t", __name__)
        @bp.get("/v2/frame")
        def frame():
            if outer.route_status != 200:
                r = make_response(jsonify(error=getattr(outer, "error", "no data")), outer.route_status); r.headers["Retry-After"] = "10"; return r
            r = make_response(jsonify(v=1, b=30, poll=5, f="ab" * 192)); r.headers["ETag"] = '"raw"'; r.headers["X-Doobit-Poll"] = "5"
            return r
        @bp.get("/afl/matchup")
        def old(): return "old board data"
        @bp.get("/afl/other")
        def old2(): return "x"
        @bp.get("/aflx")
        def not_old(): return "kept"
        @bp.get("/v1/afl/frame")
        def v1(): return "v1 frame"
        retire.install(bp)
        sleep.install(bp, lambda: FakeStore(), lambda: "league:afl")
        app = Flask(__name__); app.register_blueprint(bp); self.c = app.test_client()

    def get(self, inm=None):
        h = {"X-Doobit-Token": "t"}
        if inm: h["If-None-Match"] = inm
        return self.c.get("/v2/frame", headers=h)

    def test_unclaimed_board_sees_the_picture_then_304(self):
        r = self.get(); j = r.get_json()
        self.assertEqual((r.status_code, j["f"], j["b"], j["v"]), (200, welcome.FRAME, welcome.BRIGHTNESS, 1))
        self.assertEqual(self.get(r.headers["ETag"]).status_code, 304)

    def test_picture_shows_even_when_the_default_feed_has_no_data(self):
        self.route_status = 503
        r = self.get(); self.assertEqual((r.status_code, r.get_json()["f"]), (200, welcome.FRAME))

    def test_a_real_failure_is_still_reported(self):
        self.route_status = 503; self.error = "database unavailable"
        r = self.get(); self.assertEqual(r.status_code, 503)

    def test_a_target_set_by_hand_is_respected(self):
        self.settings["target"] = "league:nba"
        self.assertEqual(self.get().get_json()["f"], "ab" * 192)

    def test_claiming_the_board_brings_back_the_normal_frame(self):
        r = self.get(); self.settings["owner_id"] = 5
        r2 = self.get(r.headers["ETag"]); self.assertEqual((r2.status_code, r2.get_json()["f"]), (200, "ab" * 192))

    def test_code_frame_is_not_replaced(self):
        self.settings["code_live"] = 1
        self.assertEqual(self.get().get_json()["f"], "ab" * 192)

    def test_power_off_still_blanks_an_unclaimed_board(self):
        self.settings["power"] = 0
        self.assertEqual(self.get().get_json()["f"], "0" * 384)

    def test_legacy_afl_family_is_gone(self):
        for path in ("/afl/matchup", "/afl/other", "/afl"):
            r = self.c.get(path); self.assertEqual(r.status_code, 410, path)
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            self.assertEqual(r.get_json()["error"], "gone")

    def test_neighbours_of_the_legacy_path_stay_up(self):
        self.assertEqual(self.c.get("/aflx").status_code, 200)
        self.assertEqual(self.c.get("/v1/afl/frame").status_code, 200)


class RealStore(unittest.TestCase):
    def test_frame_settings_reports_owner_and_live_code(self):
        import tempfile, os
        t = [1000]
        with tempfile.TemporaryDirectory() as d:
            st = DeviceStore(os.path.join(d, "x.db"), clock=lambda: t[0])
            _pid, tok = st.create("league:afl")
            s = st.frame_settings(tok)
            self.assertIsNone(s["owner_id"]); self.assertEqual(s["code_live"], 0)
            st.db().execute("INSERT INTO signin_codes (device_hash, code, expires_at) VALUES (?, ?, ?)",
                            (hash_token(tok), "RGBYCPRG", 1100))
            self.assertEqual(st.frame_settings(tok)["code_live"], 1)
            t[0] = 1100
            self.assertEqual(st.frame_settings(tok)["code_live"], 0)


if __name__ == "__main__":
    unittest.main()
