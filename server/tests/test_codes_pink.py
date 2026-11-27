"""Sign-in code colours: pink replaced magenta; old M codes still work."""
import unittest

from devices import codes


class PinkCode(unittest.TestCase):
    def test_alphabet_has_pink_and_no_magenta(self):
        self.assertEqual(codes.SYMBOLS, "RGBYCP")
        self.assertNotIn("M", codes.SYMBOLS)

    def test_new_codes_use_only_the_six_colours(self):
        for _ in range(200):
            code = codes.new_code()
            self.assertEqual(len(code), 8)
            self.assertTrue(set(code) <= set("RGBYCP"))

    def test_layout_is_4_across_2_down_blocks_2_wide_4_tall(self):
        code = "RGBYCPRG"
        frame = codes.render(code)
        self.assertEqual(len(frame), 384)
        px = [frame[i * 6:(i + 1) * 6] for i in range(64)]
        for y in range(8):
            for x in range(8):
                want = codes.HEX[code[(y // 4) * 4 + x // 2]]
                self.assertEqual(px[y * 8 + x], want)

    def test_pink_is_not_magenta_and_matches_the_firmware(self):
        self.assertEqual(codes.HEX["P"], "ff69b4")
        self.assertNotEqual(codes.HEX["P"], "ff00ff")
        self.assertEqual(len(set(codes.HEX[s] for s in codes.SYMBOLS)), 6)

    def test_an_old_magenta_code_is_read_as_pink(self):
        self.assertEqual(codes.normalise("RGBYCMRG"), "RGBYCPRG")
        self.assertEqual(codes.normalise("rgby-cprg"), "RGBYCPRG")

    def test_old_stored_code_still_draws(self):
        self.assertEqual(codes.render("MMMMMMMM"), codes.render("PPPPPPPP"))

    def test_the_colour_table_has_six_entries_and_the_old_letter_still_looks_up(self):
        self.assertEqual(sorted(codes.HEX), sorted("RGBYCP"))
        self.assertEqual(len({v: k for k, v in codes.HEX.items()}), 6)
        self.assertEqual(codes.HEX["M"], codes.HEX["P"])

    def test_junk_is_refused(self):
        for bad in (None, 5, "", "RGBYCPR", "RGBYCPRGB", "RGBYCPRX", "RGBYCPR1"):
            self.assertIsNone(codes.normalise(bad))


if __name__ == "__main__":
    unittest.main()
