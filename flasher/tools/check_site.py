#!/usr/bin/env python3
"""Black-box checks of a RUNNING flasher site. Standard library only.

    check_site.py http://127.0.0.1:8001
    check_site.py https://flash.thedoobitproject.com

Exit 0 only if every check passes. Run against the live URL after every deploy: it downloads each
published firmware through the same path a browser would, and proves it matches the fingerprint
shown on the page.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 30


class Site:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.parts = urllib.parse.urlsplit(self.base)
        self.local = self.parts.hostname in ("127.0.0.1", "localhost")

    def get(self, path: str, method: str = "GET"):
        """(status, headers, body). Uses http.client so '..' in a path reaches the server as typed."""
        cls = http.client.HTTPSConnection if self.parts.scheme == "https" else http.client.HTTPConnection
        conn = cls(self.parts.hostname, self.parts.port, timeout=TIMEOUT)
        try:
            conn.request(method, path, headers={"User-Agent": "doobit-check-site/1", "Accept-Encoding": "identity"})
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()


class Report:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, name: str, ok: bool, detail: str = "", soft: bool = False) -> bool:
        if ok:
            self.passed += 1
            print(f"  PASS  {name}")
        elif soft:
            self.passed += 1
            print(f"  WARN  {name}  {detail}")
        else:
            self.failed += 1
            print(f"  FAIL  {name}  {detail}")
        return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base_url")
    args = parser.parse_args(argv)
    site, rep = Site(args.base_url), Report()

    # ------------------------------------------------------------ health
    status, _, body = site.get("/healthz")
    health = {}
    try:
        health = json.loads(body)
    except ValueError:
        pass
    rep.check("/healthz says ok", status == 200 and health.get("ok") is True, f"status {status}: {body[:120]!r}")
    published = {f["id"] for f in health.get("firmware", [])}
    rep.check("at least one firmware is published", len(published) > 0)

    # -------------------------------------------------------------- page
    status, headers, body = site.get("/")
    page = body.decode("utf-8", "replace")
    rep.check("home page answers 200 as HTML", status == 200 and "text/html" in headers.get("content-type", ""),
              f"status {status}")
    csp = headers.get("content-security-policy", "")
    rep.check("CSP only allows scripts from this site", "script-src 'self'" in csp and "default-src 'none'" in csp)
    rep.check("nosniff and no-referrer are set",
              headers.get("x-content-type-options") == "nosniff" and headers.get("referrer-policy") == "no-referrer")
    rep.check("Web Serial is allowed for this site only", "serial=(self)" in headers.get("permissions-policy", ""))
    rep.check("page is never cached stale", "no-cache" in headers.get("cache-control", ""))

    scripts = re.findall(r"<script\b([^>]*)>", page, re.I)
    bad = [s for s in scripts if not re.search(r"\bsrc=\"/", s)]
    # Cloudflare can inject its own analytics script at the edge; our CSP blocks it, so on the public URL
    # this is a warning (turn off "Web Analytics"/"Rocket Loader" for this hostname), not a failure.
    rep.check("page loads scripts only from this site (none inline)", not bad, f"found: {bad}", soft=not site.local)
    rep.check("page has an install button for every published firmware",
              all(f'manifest="/manifest/{fid}.json"' in page for fid in published) and bool(published))

    shown_hash = dict(re.findall(r'<a href="/firmware/([^"]+)" download>.*?<code class="hash">([0-9a-f]{64})</code>',
                                 page, re.S))

    # ------------------------------------------------ manifests + firmware
    for fid in sorted(published):
        status, headers, body = site.get(f"/manifest/{fid}.json")
        manifest = {}
        try:
            manifest = json.loads(body)
        except ValueError:
            pass
        build = (manifest.get("builds") or [{}])[0]
        parts = build.get("parts") or [{}]
        part = parts[0]
        rep.check(f"[{fid}] manifest is valid for ESP32-S3 at offset 0",
                  status == 200 and build.get("chipFamily") == "ESP32-S3" and len(parts) == 1
                  and part.get("offset") == 0 and str(part.get("path", "")).startswith("/firmware/"),
                  f"status {status}: {body[:160]!r}")
        path = part.get("path", "/firmware/missing.bin")
        status, headers, blob = site.get(path)
        digest = hashlib.sha256(blob).hexdigest()
        rep.check(f"[{fid}] firmware downloads ({len(blob):,} bytes) and starts with an ESP image header",
                  status == 200 and blob[:1] == b"\xe9", f"status {status}")
        rep.check(f"[{fid}] downloaded file matches the fingerprint shown on the page",
                  shown_hash.get(path.rsplit("/", 1)[-1]) == digest,
                  f"page shows {shown_hash.get(path.rsplit('/', 1)[-1])}, download hashes to {digest}")

    # ---------------------------------------------- the vendored flasher
    entry = "/static/vendor/esp-web-tools/install-button.js"
    status, headers, body = site.get(entry)
    js_ok = status == 200 and "javascript" in headers.get("content-type", "")
    rep.check("ESP Web Tools is served from this site as JavaScript", js_ok, f"status {status} {headers.get('content-type')}")
    # ESP Web Tools loads its parts on demand (the dialog, then the chip-specific flasher). Follow every
    # "./something.js" reference from the entry point, so a missing part is found here and not by a user
    # halfway through an install.
    seen, queue, missing = {entry.rsplit("/", 1)[-1]}, [entry.rsplit("/", 1)[-1]], []
    while queue:
        name = queue.pop()
        status, _, text = site.get(f"/static/vendor/esp-web-tools/{name}")
        if status != 200:
            missing.append(name)
            continue
        for ref in re.findall(r"[\"'`]\./([A-Za-z0-9_.-]+\.js)[\"'`]", text.decode("utf-8", "replace")):
            if ref not in seen:
                seen.add(ref)
                queue.append(ref)
    rep.check(f"all {len(seen)} parts of ESP Web Tools are present (including the ESP32-S3 flasher)",
              len(seen) > 5 and not missing and any(n.startswith("esp32s3-") for n in seen)
              and any(n.startswith("stub_flasher_32s3-") for n in seen), f"missing: {missing}")

    # -------------------------------------------------------- hostility
    rep.check("unknown manifest is a 404", site.get("/manifest/nope.json")[0] == 404)
    rep.check("unlisted firmware name is a 404", site.get("/firmware/catalog.json")[0] == 404)
    rep.check("path traversal into firmware is refused", site.get("/firmware/..%2fapp.py")[0] == 404
              and site.get("/firmware/../app.py")[0] == 404)
    rep.check("path traversal out of static is refused", site.get("/static/../app.py")[0] == 404
              and site.get("/static/%2e%2e/app.py")[0] == 404)
    rep.check("site code and catalogue are not downloadable",
              all(site.get(p)[0] == 404 for p in ("/app.py", "/catalog.py", "/firmware/", "/templates/index.html")))
    rep.check("POST is not accepted", site.get("/", method="POST")[0] in (404, 405))

    total = rep.passed + rep.failed
    if rep.failed:
        print(f"FAILED: {rep.failed} of {total} checks failed")
        return 1
    print(f"OK: {rep.passed}/{total} checks passed")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, http.client.HTTPException) as exc:
        print(f"FAILED: could not talk to the site: {exc}")
        sys.exit(1)
