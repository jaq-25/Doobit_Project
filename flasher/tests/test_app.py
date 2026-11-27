import tempfile
import unittest
from pathlib import Path

import catalog
from app import create_app
from tests.fixtures import make_merged_image


class AppTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def publish(self, *ids):
        entries = []
        for i, fw_id in enumerate(ids):
            data = make_merged_image(seed=i + 1)
            name = f"doobit-{fw_id}-1.0.0.bin"
            (self.dir / name).write_bytes(data)
            entries.append(catalog.Firmware(fw_id, fw_id.upper(), f"The {fw_id} league", "1.0.0", name,
                                            catalog.sha256_of(data), len(data), "2026-10-26"))
        catalog.save_catalog(self.dir, entries)
        return entries

    def client(self):
        return create_app(self.dir).test_client()


class PageTests(AppTestCase):
    def test_home_lists_every_sport_with_its_own_install_button(self):
        self.publish("afl", "nba")
        html = self.client().get("/").get_data(as_text=True)
        self.assertIn('manifest="/manifest/afl.json"', html)
        self.assertIn('manifest="/manifest/nba.json"', html)
        self.assertIn("Install AFL on my Doobit", html)
        self.assertIn("Install NBA on my Doobit", html)

    def test_home_walks_through_v2_wifi_setup_and_sign_in(self):
        self.publish("afl")
        html = self.client().get("/").get_data(as_text=True)
        self.assertIn("Doobit-Setup-", html)          # V2: per-board name, password is a colour code on the LEDs
        self.assertIn("192.168.4.1", html)
        self.assertIn("8 coloured blocks", html)
        self.assertIn("BOOT", html)
        self.assertNotIn("doobit123", html)           # the old fixed password is gone
        self.assertIn('href="https://led.thedoobitproject.com/app/"', html)

    def test_home_shows_fingerprints(self):
        (entry,) = self.publish("afl")
        html = self.client().get("/").get_data(as_text=True)
        self.assertIn(entry.sha256, html)

    def test_home_without_firmware_says_so_and_has_no_buttons(self):
        resp = self.client().get("/")
        html = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("No firmware is available", html)
        self.assertNotIn("<esp-web-install-button", html)

    def test_page_has_no_inline_script_and_no_remote_script(self):
        self.publish("afl")
        html = self.client().get("/").get_data(as_text=True)
        import re
        for tag in re.findall(r"<script\b[^>]*>", html):
            self.assertRegex(tag, r'src="/static/')

    def test_text_from_the_catalogue_is_escaped(self):
        data = make_merged_image()
        (self.dir / "doobit-xss-1.0.0.bin").write_bytes(data)
        catalog.save_catalog(self.dir, [catalog.Firmware(
            "xss", "<script>alert(1)</script>", "<img src=x onerror=alert(2)>", "1.0.0",
            "doobit-xss-1.0.0.bin", catalog.sha256_of(data), len(data), "2026-10-26")])
        html = self.client().get("/").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("<img src=x", html)

    def test_404_page_is_friendly(self):
        resp = self.client().get("/nope")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("doesn't exist", resp.get_data(as_text=True))


class FlasherPlumbingTests(AppTestCase):
    def test_manifest_points_at_the_firmware_route(self):
        (entry,) = self.publish("afl")
        resp = self.client().get("/manifest/afl.json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["builds"][0]["parts"][0]["path"], f"/firmware/{entry.file}")

    def test_unknown_manifest_is_404(self):
        self.publish("afl")
        self.assertEqual(self.client().get("/manifest/nba.json").status_code, 404)

    def test_firmware_download_is_byte_exact(self):
        (entry,) = self.publish("afl")
        resp = self.client().get(f"/firmware/{entry.file}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(catalog.sha256_of(resp.data), entry.sha256)
        self.assertEqual(resp.mimetype, "application/octet-stream")

    def test_only_catalogued_files_are_served(self):
        self.publish("afl")
        (self.dir / "secret.bin").write_bytes(b"x")
        c = self.client()
        for path in ("/firmware/secret.bin", "/firmware/catalog.json", "/firmware/..%2fapp.py",
                     "/firmware/../app.py", "/firmware/", "/firmware/%2e%2e/catalog.py"):
            with self.subTest(path=path):
                self.assertEqual(c.get(path).status_code, 404)

    def test_a_tampered_file_is_neither_offered_nor_served(self):
        (entry,) = self.publish("afl")
        (self.dir / entry.file).write_bytes(b"\xe9" + b"\x00" * 100000)
        c = self.client()
        self.assertEqual(c.get(f"/firmware/{entry.file}").status_code, 404)
        self.assertEqual(c.get("/manifest/afl.json").status_code, 404)
        self.assertNotIn("<esp-web-install-button", c.get("/").get_data(as_text=True))

    def test_post_is_refused(self):
        self.publish("afl")
        self.assertIn(self.client().post("/").status_code, (404, 405))


class HealthTests(AppTestCase):
    def test_healthy(self):
        self.publish("afl", "nba")
        resp = self.client().get("/healthz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([f["id"] for f in resp.get_json()["firmware"]], ["afl", "nba"])

    def test_empty_catalogue_is_unhealthy(self):
        self.assertEqual(self.client().get("/healthz").status_code, 503)

    def test_one_broken_firmware_is_unhealthy_but_the_good_one_is_still_offered(self):
        good, bad = self.publish("afl", "nba")
        (self.dir / bad.file).write_bytes(b"corrupt")
        c = self.client()
        self.assertEqual(c.get("/healthz").status_code, 503)
        html = c.get("/").get_data(as_text=True)
        self.assertIn('manifest="/manifest/afl.json"', html)
        self.assertNotIn('manifest="/manifest/nba.json"', html)


class HeaderTests(AppTestCase):
    def test_header_links_to_the_designer_and_marks_flash_as_current(self):
        self.publish("afl")
        html = self.client().get("/").get_data(as_text=True)
        self.assertIn('class="topbar"', html)
        self.assertIn('href="https://led.thedoobitproject.com/app/"', html)
        self.assertIn('aria-current="page"', html)

    def test_designer_link_can_be_changed_by_environment(self):
        import os
        os.environ["DOOBIT_APP_URL"] = "https://example.test/app/"
        self.addCleanup(os.environ.pop, "DOOBIT_APP_URL", None)
        self.publish("afl")
        self.assertIn('href="https://example.test/app/"', self.client().get("/").get_data(as_text=True))

    def test_security_headers_on_every_response(self):
        self.publish("afl")
        c = self.client()
        for path in ("/", "/healthz", "/manifest/afl.json", "/nope", "/static/css/site.css"):
            with self.subTest(path=path):
                h = c.get(path).headers
                self.assertIn("script-src 'self'", h["Content-Security-Policy"])
                self.assertEqual(h["X-Content-Type-Options"], "nosniff")
                self.assertIn("serial=(self)", h["Permissions-Policy"])
                self.assertEqual(h["X-Frame-Options"], "DENY")

    def test_pages_are_not_cached_but_firmware_may_be(self):
        (entry,) = self.publish("afl")
        c = self.client()
        self.assertIn("no-cache", c.get("/").headers["Cache-Control"])
        self.assertIn("no-cache", c.get("/manifest/afl.json").headers["Cache-Control"])
        self.assertIn("max-age", c.get(f"/firmware/{entry.file}").headers["Cache-Control"])

    def test_hsts_only_over_https(self):
        self.publish("afl")
        c = self.client()
        self.assertNotIn("Strict-Transport-Security", c.get("/").headers)
        self.assertIn("Strict-Transport-Security",
                      c.get("/", headers={"X-Forwarded-Proto": "https"}).headers)

    def test_vendored_flasher_is_served_as_javascript(self):
        resp = self.client().get("/static/vendor/esp-web-tools/install-button.js")
        self.addCleanup(resp.close)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("javascript", resp.headers["Content-Type"])


if __name__ == "__main__":
    unittest.main()
