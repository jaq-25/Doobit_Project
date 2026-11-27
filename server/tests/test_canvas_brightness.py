"""Per-canvas brightness: stored, clamped to 45, used by the poll; schema upgrade is safe."""
import os, sqlite3, tempfile, unittest
from devices.canvases import MAX_BRIGHTNESS, Canvases
from devices.store import MIGRATIONS, DeviceStore

RED, GREEN = "ff0000" * 64, "00ff00" * 64


class BrightnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = DeviceStore(os.path.join(self.tmp.name, "t.db"))
        self.c = Canvases(self.store)
        self.owner = self._owner("aaaaaaaa"); self.other = self._owner("bbbbbbbb")
        self.cid = self.c.create(self.owner, "T")

    def tearDown(self):
        self.store.close(); self.tmp.cleanup()

    def _owner(self, label):
        return self.store.db().execute("INSERT INTO owners (public_id, created_at) VALUES (?, ?)", (label, self.store.now())).lastrowid

    def _b(self):
        return self.store.db().execute("SELECT brightness FROM canvases WHERE id = ?", (self.cid,)).fetchone()[0]

    def test_new_canvas_uses_server_default(self):
        self.assertIsNone(self._b())

    def test_cap_and_floor(self):
        for sent, kept in ((99, MAX_BRIGHTNESS), (45, 45), (0, 1), (-5, 1), (30, 30)):
            self.c.publish(self.cid, self.owner, RED, sent)
            self.assertEqual(self._b(), kept)

    def test_rejects_non_integers(self):
        for bad in ("30", 3.5, True, []):
            with self.assertRaises(ValueError):
                self.c.publish(self.cid, self.owner, RED, bad)

    def test_missing_b_keeps_old(self):
        self.c.publish(self.cid, self.owner, RED, 33); self.c.publish(self.cid, self.owner, GREEN)
        self.assertEqual(self._b(), 33)

    def test_stranger_cannot_change_it(self):
        self.assertIsNone(self.c.publish(self.cid, self.other, RED, 40)); self.assertIsNone(self._b())

    def test_poll_uses_canvas_value_else_default(self):
        self.c.publish(self.cid, self.owner, RED)
        self.assertEqual(self.c.poll_for(self.cid, self.owner, 15).brightness, 15)
        self.c.publish(self.cid, self.owner, RED, 30)
        self.assertEqual(self.c.poll_for(self.cid, self.owner, 15).brightness, 30)

    def test_upgrade_from_schema_2_keeps_canvases(self):
        path = os.path.join(self.tmp.name, "old.db")
        old = sqlite3.connect(path, isolation_level=None)
        for n in range(2):
            for st in MIGRATIONS[n]:
                old.execute(st)
            old.execute(f"PRAGMA user_version = {n + 1}")
        old.execute("INSERT INTO owners (public_id, created_at) VALUES ('aaaaaaaa', 1)")
        old.execute("INSERT INTO canvases VALUES ('abcdefghij', 1, 'Old', ?, 1, 1, 1)", (RED,)); old.close()
        s = DeviceStore(path)
        try:
            row = s.db().execute("SELECT frame, brightness FROM canvases").fetchone()
            self.assertEqual((row["frame"], row["brightness"]), (RED, None))
            self.assertEqual(s.db().execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS))
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()


class LiveCountTests(unittest.TestCase):
    def test_counts_only_boards_polling_that_canvas_recently(self):
        now = [1000.0]
        with tempfile.TemporaryDirectory() as tmp:
            s = DeviceStore(os.path.join(tmp, "t.db"), clock=lambda: now[0])
            try:
                _, mine = s.create("canvas:abcdefghij"); _, theirs = s.create("canvas:abcdefghij"); _, other = s.create("league:afl")
                for tok in (mine, theirs, other):
                    s.touch(s.authenticate(tok))
                self.assertEqual(s.live_count_for_canvas("abcdefghij"), 2)      # mine + partner's, not the AFL board
                now[0] += 20; s.touch(s.authenticate(mine))
                now[0] += 20                                                    # partner's last poll is now 40 s old
                self.assertEqual(s.live_count_for_canvas("abcdefghij"), 1)
                self.assertEqual(s.live_count_for_canvas("zzzzzzzzzz"), 0)
            finally:
                s.close()
