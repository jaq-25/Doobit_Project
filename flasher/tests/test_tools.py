import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import catalog
from tests.fixtures import make_merged_image
from tools import ingress_add, manage_firmware

ROOT = Path(__file__).resolve().parent.parent


def run_tool(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = manage_firmware.main(list(argv))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, out.getvalue(), err.getvalue()


class ManageFirmwareTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.fw = self.work / "firmware"
        self.fw.mkdir()

    def bin(self, name="sketch.ino.merged.bin", **kw):
        path = self.work / name
        path.write_bytes(make_merged_image(**kw))
        return str(path)

    def add(self, fw_id="afl", version="1.0.0", **kw):
        return run_tool("--firmware-dir", str(self.fw), "add", self.bin(**kw), "--id", fw_id,
                        "--label", fw_id.upper(), "--description", "d", "--version", version)

    def test_add_publishes_and_verifies(self):
        code, out, _ = self.add()
        self.assertEqual(code, 0, out)
        usable, problems = catalog.load_catalog(self.fw)
        self.assertEqual((len(usable), problems), (1, []))
        self.assertEqual(usable[0].file, "doobit-afl-1.0.0.bin")
        self.assertEqual(run_tool("--firmware-dir", str(self.fw), "check")[0], 0)

    def test_add_refuses_wrong_chip_and_app_only(self):
        for kw in ({"chip_id": 5}, {"partition_table": False}):
            with self.subTest(kw=kw):
                code, _, err = self.add(**kw)
                self.assertEqual(code, 1)
                self.assertIn("cannot be published", err)
        self.assertFalse((self.fw / "catalog.json").exists())

    def test_new_version_replaces_old_file(self):
        self.add(version="1.0.0", seed=1)
        self.add(version="1.1.0", seed=2)
        self.assertEqual(sorted(p.name for p in self.fw.glob("*.bin")), ["doobit-afl-1.1.0.bin"])
        self.assertEqual(len(catalog.load_catalog(self.fw)[0]), 1)

    def test_same_version_different_contents_needs_force(self):
        self.add(version="1.0.0", seed=1)
        code, _, err = self.add(version="1.0.0", seed=2)
        self.assertEqual(code, 1)
        self.assertIn("different contents", err)

    def test_two_sports_keep_publish_order_and_remove_works(self):
        self.add("afl", seed=1)
        self.add("nba", seed=2)
        self.assertEqual([f.id for f in catalog.load_catalog(self.fw)[0]], ["afl", "nba"])
        self.assertEqual(run_tool("--firmware-dir", str(self.fw), "remove", "nba")[0], 0)
        self.assertEqual([f.id for f in catalog.load_catalog(self.fw)[0]], ["afl"])
        self.assertEqual([p.name for p in self.fw.glob("*.bin")], ["doobit-afl-1.0.0.bin"])

    def test_check_fails_on_empty_and_on_corruption(self):
        self.assertEqual(run_tool("--firmware-dir", str(self.fw), "check")[0], 1)
        self.add()
        (self.fw / "doobit-afl-1.0.0.bin").write_bytes(b"corrupt")
        self.assertEqual(run_tool("--firmware-dir", str(self.fw), "check")[0], 1)

    def test_bad_id_is_refused(self):
        code, _, err = self.add("../evil")
        self.assertEqual(code, 1)


CONFIG = """\
tunnel: 1234abcd-0000-0000-0000-000000000000
credentials-file: /etc/cloudflared/1234abcd-0000-0000-0000-000000000000.json

ingress:
  - hostname: led.thedoobitproject.com
    service: http://127.0.0.1:8000
  - service: http_status:404
"""


class IngressTests(unittest.TestCase):
    def test_rule_goes_above_the_catch_all(self):
        new = ingress_add.add_ingress(CONFIG, "flash.thedoobitproject.com", "http://127.0.0.1:8001")
        expected = CONFIG.replace(
            "  - service: http_status:404",
            "  - hostname: flash.thedoobitproject.com\n"
            "    service: http://127.0.0.1:8001\n"
            "  - service: http_status:404")
        self.assertEqual(new, expected)

    def test_existing_rules_and_comments_survive(self):
        text = CONFIG.replace("ingress:", "# keep me\ningress:")
        new = ingress_add.add_ingress(text, "flash.thedoobitproject.com", "http://127.0.0.1:8001")
        self.assertIn("# keep me", new)
        self.assertEqual(new.count("http_status:404"), 1)

    def test_already_present_is_a_no_op(self):
        once = ingress_add.add_ingress(CONFIG, "flash.thedoobitproject.com", "http://127.0.0.1:8001")
        self.assertIsNone(ingress_add.add_ingress(once, "flash.thedoobitproject.com", "http://127.0.0.1:8001"))

    def test_refuses_what_it_cannot_edit_safely(self):
        for text in ("tunnel: x\n", "ingress:\n  - hostname: a.b.com\n    service: http://127.0.0.1:1\n"):
            with self.subTest(text=text):
                with self.assertRaises(ingress_add.CannotEdit):
                    ingress_add.add_ingress(text, "flash.thedoobitproject.com", "http://127.0.0.1:8001")

    def test_rejects_hostile_arguments(self):
        for host, svc in (("bad host", "http://127.0.0.1:8001"), ("a.b.com\n- service: x", "http://127.0.0.1:8001"),
                          ("flash.thedoobitproject.com", "http://evil.example:80"),
                          ("flash.thedoobitproject.com", "http://127.0.0.1:8001\n  originRequest: {}")):
            with self.subTest(host=host, svc=svc):
                with self.assertRaises(ingress_add.CannotEdit):
                    ingress_add.add_ingress(CONFIG, host, svc)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, out = Path(tmp, "config.yml"), Path(tmp, "new.yml")
            cfg.write_text(CONFIG)
            run = lambda: subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "ingress_add.py"), str(cfg),
                                          "flash.thedoobitproject.com", "http://127.0.0.1:8001", "--out", str(out)],
                                         capture_output=True, text=True)
            self.assertEqual(run().returncode, 0)
            cfg.write_text(out.read_text())
            self.assertEqual(run().returncode, 3)
            cfg.write_text("nothing useful")
            self.assertEqual(run().returncode, 2)


if __name__ == "__main__":
    unittest.main()
