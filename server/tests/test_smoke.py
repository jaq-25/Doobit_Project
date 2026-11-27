import time
import unittest

from core.models import GameState, LIVE, UPCOMING, FINAL
from core.render import build_frame, frame_hex, gamma_hex
from core.schedule import poll_seconds, LIVE_POLL, FINAL_POLL, UPCOMING_MIN, UPCOMING_MAX
from data.afl_teams import TEAM_BITMAPS, TEAM_COLOURS, TEAM_NAME_MAPPING
from providers.afl import AFLProvider, classify, clean_team_name, to_state


def game(status, home="Carlton", away="Geelong Cats", hs=0, as_=0, progress=0.0, start=None):
    return GameState("afl", 1, home, away, status, hs, as_, progress, start)


class DataIntegrity(unittest.TestCase):
    def test_every_team_complete(self):
        self.assertEqual(len(TEAM_BITMAPS), 18)
        self.assertEqual(set(TEAM_BITMAPS), set(TEAM_COLOURS))
        self.assertTrue(set(TEAM_NAME_MAPPING.values()) <= set(TEAM_BITMAPS))
        for name, bmp in TEAM_BITMAPS.items():
            self.assertEqual(len(bmp), 8, name)
            for row in bmp:
                self.assertEqual(len(row), 4, name)
                for px in row:
                    int(px, 16)
                    self.assertEqual(len(px), 6, name)


class Names(unittest.TestCase):
    def test_longest_match_wins(self):
        self.assertEqual(clean_team_name("North Melbourne"), "North Melbourne Kangaroos")
        self.assertEqual(clean_team_name("Melbourne"), "Melbourne Demons")
        self.assertEqual(clean_team_name("Greater Western Sydney"), "GWS Giants")
        self.assertEqual(clean_team_name("Sydney"), "Sydney Swans")


class Classify(unittest.TestCase):
    def test_statuses(self):
        self.assertEqual(classify({"complete": 0, "hscore": 0, "ascore": 0}), UPCOMING)
        self.assertEqual(classify({"complete": 0, "timestr": "Q1 0:30", "hscore": 1, "ascore": 0}), LIVE)
        self.assertEqual(classify({"complete": 50, "hscore": 40, "ascore": 30}), LIVE)
        self.assertEqual(classify({"complete": 100, "hscore": 90, "ascore": 80}), FINAL)
        self.assertIsNone(classify({"complete": 50, "hscore": None, "ascore": 30}))

    def test_to_state_rejects_bad_teams(self):
        self.assertIsNone(to_state({"hteam": "Carlton", "ateam": "Carlton", "complete": 0}))
        self.assertIsNone(to_state({"hteam": "", "ateam": "Carlton", "complete": 0}))


class Selection(unittest.TestCase):
    def setUp(self):
        self.p = AFLProvider()
        self.final_old = game(FINAL, "Carlton", "Essendon", start=100)
        self.final_new = game(FINAL, "Richmond Tigers", "Essendon", start=200)
        self.soon = game(UPCOMING, "Sydney Swans", "Essendon", start=2000)
        self.later = game(UPCOMING, "Carlton", "Geelong Cats", start=3000)
        self.live = game(LIVE, "GWS Giants", "Essendon", hs=10, as_=5, progress=0.3)

    def test_priority(self):
        everything = [self.final_old, self.final_new, self.later, self.soon, self.live]
        self.assertIs(self.p.select(everything), self.live)
        self.assertIs(self.p.select([self.final_old, self.later, self.soon]), self.soon)
        self.assertIs(self.p.select([self.final_old, self.final_new]), self.final_new)
        self.assertIsNone(self.p.select([]))

    def test_team_filter(self):
        everything = [self.final_old, self.later, self.soon, self.live]
        self.assertIs(self.p.select(everything, "Carlton"), self.later)
        self.assertIsNone(self.p.select(everything, "Fremantle Dockers"))

    def test_cache_ttl(self):
        self.assertEqual(self.p.cache_ttl([self.live]), 15)
        self.assertEqual(self.p.cache_ttl([self.soon]), 60)


class Render(unittest.TestCase):
    def setUp(self):
        self.p = AFLProvider()

    def frame(self, g):
        return build_frame(g, self.p.team_style(g.home), self.p.team_style(g.away), "diff")

    def test_shape(self):
        pix = self.frame(game(UPCOMING))
        self.assertEqual(len(pix), 8)
        self.assertTrue(all(len(r) == 8 for r in pix))
        self.assertEqual(len(frame_hex(pix)), 384)

    def test_live_overlay(self):
        pix = self.frame(game(LIVE, "Carlton", "Geelong Cats", hs=60, as_=45, progress=0.5))
        self.assertEqual(pix[7], ["00ff00"] * 4 + ["000000"] * 4)   # progress bar (gamma leaves 00/ff alone)
        digit, bg = TEAM_COLOURS["Carlton"]
        # prod gamma-corrects the WHOLE frame, overlay included
        self.assertEqual(pix[6][7], gamma_hex(bg))       # background in the leader's colours
        self.assertEqual(pix[0][2], gamma_hex(digit))    # '1' of "15": top row is "0010"
        self.assertEqual(pix[0][1], gamma_hex(bg))

    def test_tied_game_is_green_on_black(self):
        pix = self.frame(game(LIVE, hs=30, as_=30, progress=0.1))
        self.assertEqual(pix[6][0], "000000")
        self.assertEqual(pix[0][0], "000000")            # margin "00": top row of '0' is 0110
        self.assertEqual(pix[0][1], "00ff00")            # ...so column 1 is a lit digit pixel

    def test_leader_colours_follow_the_leader(self):
        home_leads = self.frame(game(LIVE, "Fremantle Dockers", "Carlton", hs=50, as_=40, progress=0.2))
        away_leads = self.frame(game(LIVE, "Fremantle Dockers", "Carlton", hs=40, as_=50, progress=0.2))
        self.assertEqual(home_leads[6][0], "000000")                          # Fremantle: purple on black
        self.assertEqual(away_leads[6][0], gamma_hex(TEAM_COLOURS["Carlton"][1]))

    def test_brisbane_band_when_leading(self):
        pix = self.frame(game(LIVE, "Brisbane Lions", "Carlton", hs=50, as_=45, progress=0.2))  # margin "05"
        # '0' is 0110/1001/1001 in rows 0-2, so these four pixels are unlit = band showing through
        for r, c in ((0, 0), (0, 3), (1, 1), (2, 2)):
            self.assertEqual(pix[r][c], gamma_hex("005eb8"), (r, c))
        self.assertEqual(pix[3][1], gamma_hex("800040"))           # unlit pixel below the band: normal background
        self.assertEqual(pix[0][1], gamma_hex("e6b85c"))           # digit pixels still drawn over the band

    def test_no_band_when_brisbane_trails(self):
        pix = self.frame(game(LIVE, "Brisbane Lions", "Carlton", hs=45, as_=50, progress=0.2))
        self.assertEqual(pix[0][0], gamma_hex("081e2b"))

    def test_prod_colour_overrides(self):
        self.assertEqual(TEAM_COLOURS["Fremantle Dockers"], ("8C00FF", "000000"))
        self.assertEqual(TEAM_COLOURS["Geelong Cats"], ("00386F", "E1E1E1"))
        self.assertEqual(TEAM_COLOURS["GWS Giants"], ("ff7700", "202830"))

    def test_big_margin_clamped(self):
        pix = self.frame(game(LIVE, hs=300, as_=1, progress=0.1))
        self.assertEqual(len(pix), 8)


class Schedule(unittest.TestCase):
    def test_intervals(self):
        now = time.time()
        self.assertEqual(poll_seconds(game(LIVE), now), LIVE_POLL)
        self.assertEqual(poll_seconds(game(FINAL), now), FINAL_POLL)
        self.assertEqual(poll_seconds(game(UPCOMING, start=now + 86400), now), UPCOMING_MAX)
        self.assertEqual(poll_seconds(game(UPCOMING, start=now + 240), now), 60)
        self.assertEqual(poll_seconds(game(UPCOMING, start=now - 10), now), UPCOMING_MIN)
        self.assertEqual(poll_seconds(game(UPCOMING, start=None), now), UPCOMING_MAX)


class Routes(unittest.TestCase):
    def setUp(self):
        import core.service as service
        import app as app_module
        service._cache = service.TTLCache()
        self.games = [game(LIVE, "Carlton", "Geelong Cats", hs=60, as_=45, progress=0.5)]
        self.calls = 0

        def fake_fetch(_self):
            self.calls += 1
            return self.games

        self._orig = AFLProvider.fetch_games
        AFLProvider.fetch_games = fake_fetch
        self.client = app_module.app.test_client()

    def tearDown(self):
        AFLProvider.fetch_games = self._orig

    def test_frame_payload_and_304(self):
        r = self.client.get("/v1/afl/frame")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(set(body), {"v", "b", "poll", "f"})
        self.assertEqual(len(body["f"]), 384)
        self.assertEqual(body["poll"], 15)
        self.assertEqual(body["b"], 15)                         # prod brightness
        etag = r.headers["ETag"]

        r2 = self.client.get("/v1/afl/frame", headers={"If-None-Match": etag})
        self.assertEqual(r2.status_code, 304)
        self.assertEqual(r2.headers["X-Doobit-Poll"], "15")
        self.assertEqual(r2.data, b"")

    def test_no_store_on_every_route(self):
        for path in ("/v1/afl/frame", "/v1/afl/state", "/v1/leagues", "/afl/matchup"):
            r = self.client.get(path)
            self.assertEqual(r.headers.get("Cache-Control"), "no-store", path)
        etag = self.client.get("/v1/afl/frame").headers["ETag"]
        r304 = self.client.get("/v1/afl/frame", headers={"If-None-Match": etag})
        self.assertEqual((r304.status_code, r304.headers.get("Cache-Control")), (304, "no-store"))

    def test_upstream_cached_across_devices(self):
        for _ in range(5):
            self.client.get("/v1/afl/frame")
        self.assertEqual(self.calls, 1)

    def test_etag_changes_with_score(self):
        e1 = self.client.get("/v1/afl/frame").headers["ETag"]
        import core.service as service
        service._cache = service.TTLCache()
        self.games[:] = [game(LIVE, "Carlton", "Geelong Cats", hs=70, as_=45, progress=0.5)]
        e2 = self.client.get("/v1/afl/frame").headers["ETag"]
        self.assertNotEqual(e1, e2)

    def test_unknown_league_404_and_no_data_503(self):
        self.assertEqual(self.client.get("/v1/xyz/frame").status_code, 404)
        self.games[:] = []
        import core.service as service
        service._cache = service.TTLCache()
        r = self.client.get("/v1/afl/frame")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.headers["Retry-After"], "30")

    def test_legacy_route_shape(self):
        r = self.client.get("/afl/matchup")
        self.assertEqual(r.status_code, 410)        # retired: boards use /v1 and /v2 now
        self.assertEqual(r.get_json()["error"], "gone")



if __name__ == "__main__":
    unittest.main()
