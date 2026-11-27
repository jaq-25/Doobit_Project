"""The landing page. Self-contained, and does not assert any wording, so your own text can't break a deploy."""
import re
import unittest

from flask import Blueprint, Flask

from devices import home


class LandingPageTest(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        bp = Blueprint("landing_test", __name__)
        home.install(bp)
        app.register_blueprint(bp)
        self.client = app.test_client()

    def test_page_is_served_with_strict_headers(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        page = r.get_data(as_text=True)
        for needle in ("doobit-landing-v2", "<title>"):
            self.assertIn(needle, page)
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["Cache-Control"], "no-cache")

    def test_nothing_the_csp_would_block(self):
        page = self.client.get("/").get_data(as_text=True)
        page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
        self.assertIsNone(re.search(r"<style|<script(?![^>]*\ssrc=)|\sstyle=|\son[a-z]+=", page, re.I))

    def test_every_local_file_the_page_names_is_served(self):
        page = re.sub(r"<!--.*?-->", "", self.client.get("/").get_data(as_text=True), flags=re.S)
        names = set(re.findall(r'(?:src|href)="(/home/[^"]+)"', page))
        self.assertTrue(names)
        for name in names:
            self.assertEqual(self.client.get(name).status_code, 200, name)

    def test_revalidation_and_head(self):
        etag = self.client.get("/").headers["ETag"]
        self.assertEqual(self.client.get("/", headers={"If-None-Match": etag}).status_code, 304)
        self.assertEqual(self.client.head("/").status_code, 200)

    def test_only_safe_names_are_served(self):
        for path in ("/home/index.html", "/home/../api.py", "/home/%2e%2e/api.py", "/home/.env", "/home/x.py"):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_only_the_installer_may_ask_whether_you_are_signed_in(self):
        flasher = {"Origin": home.FLASHER}
        allowed = self.client.head("/api/me", headers=flasher)
        self.assertEqual(allowed.headers["Access-Control-Allow-Origin"], home.FLASHER)
        for reply in (self.client.get("/api/me", headers=flasher),
                      self.client.head("/api/me", headers={"Origin": "https://example.com"}),
                      self.client.head("/api/canvases", headers=flasher)):
            self.assertNotIn("Access-Control-Allow-Origin", reply.headers)

    def test_other_requests_are_left_alone(self):
        self.assertEqual(self.client.post("/").status_code, 404)
        self.assertEqual(self.client.get("/somewhere").status_code, 404)


if __name__ == "__main__":
    unittest.main()
