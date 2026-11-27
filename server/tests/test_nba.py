import time
import unittest
from datetime import timedelta

from core.models import LIVE, UPCOMING, FINAL
from core.render import build_frame, frame_hex, gamma_hex
from data.nba_teams import TEAM_BITMAPS, TEAM_COLOURS
from providers.nba import NBAProvider, clean_team_name, clock_seconds, progress_of, to_state


def event(state="in", period=2, clock="5:32", home="Dallas Mavericks", away="Houston Rockets",
          hs="55", as_="60", eid="401", date="2026-10-20T00:30Z"):
    """Shaped like ESPN's scoreboard events (scores are strings)."""
    return {
        "id": eid, "date": date,
        "status": {"period": period, "displayClock": clock,
                   "type": {"state": state, "name": "X", "completed": state == "post"}},
        "competitions": [{"competitors": [
            {"homeAway": "home", "score": hs, "team": {"displayName": home}},
            {"homeAway": "away", "score": as_, "team": {"displayName": away}},
        ]}],
    }


class Data(unittest.TestCase):
    def test_all_thirty_teams_present_under_espn_names(self):
        expected = {
            "Atlanta Hawks", "Boston Celtics", "Brooklyn Nets", "Charlotte Hornets", "Chicago Bulls",
            "Cleveland Cavaliers", "Dallas Mavericks", "Denver Nuggets", "Detroit Pistons",
            "Golden State Warriors", "Houston Rockets", "Indiana Pacers", "LA Clippers",
            "Los Angeles Lakers", "Memphis Grizzlies", "Miami Heat", "Milwaukee Bucks",
            "Minnesota Timberwolves", "New Orleans Pelicans", "New York Knicks",
            "Oklahoma City Thunder", "Orlando Magic", "Philadelphia 76ers", "Phoenix Suns",
            "Portland Trail Blazers", "Sacramento Kings", "San Antonio Spurs", "Toronto Raptors",
            "Utah Jazz", "Washington Wizards",
        }
        self.assertEqual(set(TEAM_BITMAPS), expected)

    def test_no_two_crests_identical(self):
        seen = {}
        for name, bmp in TEAM_BITMAPS.items():
            key = tuple(map(tuple, bmp))
            self.assertNotIn(key, seen, f"{name} duplicates {seen.get(key)}")
            seen[key] = name

    def test_every_crest_complete(self):
        self.assertEqual(set(TEAM_BITMAPS), set(TEAM_COLOURS))
        for name, bmp in TEAM_BITMAPS.items():
            self.assertEqual(len(bmp), 8, name)
            for row in bmp:
                self.assertEqual(len(row), 4, name)
                for px in row:
                    self.assertEqual(len(px), 6, name)
                    int(px, 16)


class Parsing(unittest.TestCase):
    def test_states(self):
        self.assertEqual(to_state(event("pre", 0, "0.0", hs="0", as_="0")).status, UPCOMING)
        self.assertEqual(to_state(event("in")).status, LIVE)
        self.assertEqual(to_state(event("post", 4, "0.0")).status, FINAL)

    def test_scores_and_teams(self):
        g = to_state(event())
        self.assertEqual((g.league, g.home, g.away, g.home_score, g.away_score),
                         ("nba", "Dallas Mavericks", "Houston Rockets", 55, 60))
        self.assertEqual(g.leader, "Houston Rockets")
        self.assertEqual(g.differential, 5)
        self.assertAlmostEqual(g.start_ts, 1792456200.0, delta=3600 * 24 * 365)

    def test_bad_events_are_dropped(self):
        self.assertIsNone(to_state({}))
        self.assertIsNone(to_state({"id": "1", "status": {}, "competitions": []}))
        self.assertIsNone(to_state(event("weird")))
        self.assertIsNone(to_state(event(home="Utah Jazz", away="Utah Jazz")))

    def test_team_name_cleaning(self):
        self.assertEqual(clean_team_name({"displayName": "Los Angeles Lakers"}), "Los Angeles Lakers")
        self.assertEqual(clean_team_name({"displayName": "LA Lakers"}), "Los Angeles Lakers")
        self.assertEqual(clean_team_name({"displayName": "LA Clippers"}), "LA Clippers")
        self.assertEqual(clean_team_name({"displayName": "Philadelphia 76ers"}), "Philadelphia 76ers")
        self.assertEqual(clean_team_name({"displayName": "Seattle SuperSonics"}), "Seattle SuperSonics")  # unknown: passes through
        self.assertIsNone(clean_team_name(None))

    def test_clock_formats(self):
        self.assertEqual(clock_seconds("5:32"), 332)
        self.assertEqual(clock_seconds("12:00"), 720)
        self.assertAlmostEqual(clock_seconds("45.3"), 45.3)
        self.assertEqual(clock_seconds("0.0"), 0)
        self.assertEqual(clock_seconds(""), 0)
        self.assertEqual(clock_seconds("junk"), 0)

    def test_progress(self):
        self.assertAlmostEqual(progress_of(1, "12:00"), 0.0)
        self.assertAlmostEqual(progress_of(1, "6:00"), 0.125)
        self.assertAlmostEqual(progress_of(2, "0.0"), 0.5)       # halftime
        self.assertAlmostEqual(progress_of(3, "12:00"), 0.5)
        self.assertAlmostEqual(progress_of(4, "0.0"), 1.0)
        self.assertEqual(progress_of(5, "3:10"), 1.0)            # overtime holds full
        self.assertEqual(progress_of(2, "99:00"), progress_of(2, "12:00"))  # clamps


class Selection(unittest.TestCase):
    def test_priority_matches_afl(self):
        p = NBAProvider()
        final = to_state(event("post", 4, "0.0", eid="1"))
        soon = to_state(event("pre", 0, "0.0", eid="2", date="2026-10-21T00:00Z"))
        later = to_state(event("pre", 0, "0.0", eid="3", date="2026-10-25T00:00Z"))
        live = to_state(event("in", eid="4"))
        self.assertIs(p.select([final, later, soon, live]), live)
        self.assertIs(p.select([final, later, soon]), soon)
        self.assertIs(p.select([final]), final)
        self.assertIsNone(p.select([]))


class Frames(unittest.TestCase):
    def frame(self, g):
        p = NBAProvider()
        return build_frame(g, p.team_style(g.home), p.team_style(g.away), p.display_mode)

    def test_live_frame_shape_and_progress_bar(self):
        pix = self.frame(to_state(event("in", 3, "6:00", hs="80", as_="70")))  # progress 0.625 -> 5 lit
        self.assertEqual(len(frame_hex(pix)), 384)
        self.assertEqual(pix[7], ["00ff00"] * 5 + ["000000"] * 3)

    def test_overlay_uses_leaders_colours(self):
        home_leads = self.frame(to_state(event("in", 2, "5:00", hs="60", as_="50")))
        digit, bg = TEAM_COLOURS["Dallas Mavericks"]
        self.assertEqual(home_leads[6][7], gamma_hex(bg))

    def test_upcoming_and_final_show_crests_only(self):
        for ev in (event("pre", 0, "0.0", hs="0", as_="0"), event("post", 4, "0.0")):
            pix = self.frame(to_state(ev))
            self.assertEqual(pix[0][0], gamma_hex(TEAM_BITMAPS["Dallas Mavericks"][0][0]))

    def test_team_without_a_crest_yet_is_blank_not_a_crash(self):
        pix = self.frame(to_state(event("pre", 0, "0.0", home="Seattle SuperSonics", hs="0", as_="0")))
        self.assertEqual(pix[0][0], "000000")


class FakeESPN:
    """Stands in for requests.get. `days` maps a YYYYMMDD string (or None for 'today') to events;
    a date RANGE gets HTTP 400, like the real ESPN does right now."""
    def __init__(self, days, fail_on=()):
        self.days, self.fail_on, self.asked, self.kwargs = days, set(fail_on), [], []

    def __call__(self, url, params=None, **kw):
        import requests
        key = (params or {}).get("dates")
        self.asked.append(key)
        self.kwargs.append(kw)
        outer = self

        class R:
            def raise_for_status(self):
                if key and "-" in key:
                    raise requests.HTTPError("400 range")
                if key in outer.fail_on:
                    raise requests.ConnectionError("boom")
            def json(self):
                return {"events": outer.days.get(key, [])}
        return R()


def patched(fake):
    import providers.nba as nba

    class Ctx:
        def __enter__(self):
            self.orig = nba.requests.get
            nba.requests.get = fake
        def __exit__(self, *a):
            nba.requests.get = self.orig
    return Ctx()


class Fetch(unittest.TestCase):
    def setUp(self):
        import providers.nba as nba
        self.today = nba._game_day()
        self.ymd = lambda n: (self.today + timedelta(days=n)).strftime("%Y%m%d")

    def test_in_season_costs_two_requests_and_never_uses_a_range(self):
        fake = FakeESPN({None: [event(eid="1", state="in"), event(eid="1")],      # duplicate id
                         self.ymd(-1): [event("post", 4, "0.0", eid="2")]})
        with patched(fake):
            games = NBAProvider().fetch_games()
        self.assertEqual(sorted(g.game_id for g in games), [1, 2])
        self.assertEqual(fake.asked, [None, self.ymd(-1)])
        self.assertFalse(any("-" in (d or "") for d in fake.asked))

    def test_sends_no_custom_headers(self):
        """ESPN 403s a made-up User-Agent (real-world finding), so we must not send one."""
        fake = FakeESPN({None: [event("in", eid="1")]})
        with patched(fake):
            NBAProvider().fetch_games()
        self.assertTrue(all("headers" not in kw for kw in fake.kwargs))

    def test_walks_back_for_a_final_and_forward_for_the_next_game(self):
        fake = FakeESPN({self.ymd(-3): [event("post", 4, "0.0", eid="5")],
                         self.ymd(4): [event("pre", 0, "0.0", eid="6")]})
        with patched(fake):
            games = NBAProvider().fetch_games()
        self.assertEqual(sorted(g.status for g in games), ["final", "upcoming"])
        self.assertEqual(fake.asked, [None, self.ymd(-1), self.ymd(-2), self.ymd(-3)]
                         + [self.ymd(n) for n in (1, 2, 3, 4)])

    def test_stops_after_the_window_when_nothing_exists(self):
        fake = FakeESPN({})
        with patched(fake):
            self.assertEqual(NBAProvider().fetch_games(), [])
        self.assertEqual(len(fake.asked), 1 + 1 + 2 + 14)   # today, yesterday, 2 more back, 14 ahead

    def test_todays_failure_raises_so_the_stale_cache_is_served(self):
        import requests
        with patched(FakeESPN({}, fail_on=[None])):
            with self.assertRaises(requests.RequestException):
                NBAProvider().fetch_games()

    def test_a_failing_extra_day_keeps_what_we_have(self):
        fake = FakeESPN({None: [event(eid="1", state="pre", date="2026-10-30T00:00Z")]}, fail_on=[self.ymd(-1)])
        with patched(fake):
            games = NBAProvider().fetch_games()
        self.assertEqual([g.game_id for g in games], [1])

    def test_cache_ttl(self):
        p = NBAProvider()
        soon = to_state(event("pre", 0, "0.0", eid="1"))
        object.__setattr__(soon, "start_ts", time.time() + 3600)
        far = to_state(event("pre", 0, "0.0", eid="2"))
        object.__setattr__(far, "start_ts", time.time() + 5 * 86400)
        live = to_state(event("in", eid="3"))
        self.assertEqual(p.cache_ttl([live, far]), 15)
        self.assertEqual(p.cache_ttl([soon]), 60)
        self.assertEqual(p.cache_ttl([far]), 300)
        self.assertEqual(p.cache_ttl([]), 300)


class Routes(unittest.TestCase):
    def test_nba_route_end_to_end(self):
        import core.service as service
        import app as app_module
        service._cache = service.TTLCache()
        orig = NBAProvider.fetch_games
        NBAProvider.fetch_games = lambda self: [to_state(event("in", 2, "5:00"))]
        try:
            c = app_module.app.test_client()
            r = c.get("/v1/nba/frame")
            self.assertEqual(r.status_code, 200)
            body = r.get_json()
            self.assertEqual((body["poll"], len(body["f"])), (15, 384))
            self.assertEqual(c.get("/v1/leagues").get_json(), ["afl", "nba"])
            self.assertEqual(c.get("/v1/nba/frame", headers={"If-None-Match": r.headers["ETag"]}).status_code, 304)
            self.assertEqual(c.get("/v1/nba/state").get_json()["home"], "Dallas Mavericks")
        finally:
            NBAProvider.fetch_games = orig


if __name__ == "__main__":
    unittest.main()
