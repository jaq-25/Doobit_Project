"""Team crest discovery: accepts the plausible crest layouts, ignores colour tables."""
import types, unittest
from devices import teams

ROWS = [["ff0000", "00ff00", "0000ff", "ffffff"]] * 8


class Teams(unittest.TestCase):
    def test_layouts(self):
        flat = ["ff0000"] * 32
        self.assertEqual(len(teams.crest_of(ROWS)), 192)
        self.assertEqual(len(teams.crest_of(flat)), 192)
        self.assertEqual(len(teams.crest_of(["#ff0000"] * 32)), 192)
        self.assertEqual(len(teams.crest_of([0xff0000] * 32)), 192)
        self.assertEqual(len(teams.crest_of([(255, 0, 0)] * 32)), 192)
        self.assertEqual(len(teams.crest_of("ff0000" * 32)), 192)
    def test_wrong_size_and_junk(self):
        self.assertIsNone(teams.crest_of(["ff0000"] * 31))
        self.assertIsNone(teams.crest_of("nope"))
        self.assertIsNone(teams.crest_of(None))
    def test_module_scan_ignores_colour_table(self):
        m = types.ModuleType("m")
        m.TEAM_COLOURS = {"Boston Celtics": ("00ff00", "000000")}
        m.CRESTS = {"Boston Celtics": ROWS, "Miami Heat": ROWS}
        out = teams.teams_in(m)
        self.assertEqual([t["name"] for t in out], ["Boston Celtics", "Miami Heat"])
        self.assertEqual(len(out[0]["crest"]), 192)
    def test_real_layout_team_bitmaps(self):
        m = types.ModuleType("m")
        m.TEAM_BITMAPS = {"Atlanta Hawks": [["c5142d", "c5142d", "c5142d", "c5142d"]] * 8, "LA Clippers": [["ffffff", None, "", "000000"]] * 8}
        m.TEAM_COLOURS = {"Atlanta Hawks": ("ffffff", "000000")}
        out = teams.teams_in(m)
        self.assertEqual([x["name"] for x in out], ["Atlanta Hawks", "LA Clippers"])
        self.assertTrue(out[1]["crest"].startswith("ffffff000000000000000000"))
    def test_missing_module_gives_empty_list(self):
        self.assertEqual(teams.for_league("nope_league"), [])

if __name__ == "__main__":
    unittest.main()
