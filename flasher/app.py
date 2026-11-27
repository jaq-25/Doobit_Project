"""Doobit firmware installer: a small Flask site that flashes a Doobit from the browser.

The user plugs the board into a computer, clicks one button, and Chrome/Edge writes the firmware
over USB (Web Serial, via ESP Web Tools). This server only has to hand out three things:

    /                          the instructions page (Jinja2)
    /manifest/<id>.json        tells ESP Web Tools which file to write, and where
    /firmware/<file>.bin       the file (only files listed in the catalogue)

There is no database, no login and no user data. Everything the site serves comes from
``firmware/catalog.json`` (see catalog.py) and the vendored copy of ESP Web Tools.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from catalog import Firmware, load_catalog, manifest_for

HERE = Path(__file__).resolve().parent

# The header links out to the designer (a plain link: navigation is not covered by the policy below).
# Chrome and Edge on a computer are the only browsers with Web Serial. No inline script or style
# from us, nothing from other sites: this page writes code to people's hardware, so the set of
# places code can come from is deliberately tiny. ('unsafe-inline' for styles is only because the
# ESP Web Tools dialog is built with Lit, which falls back to <style> tags.)
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src https://led.thedoobitproject.com 'self'",
    "manifest-src 'self'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
])

PERMISSIONS_POLICY = "serial=(self), camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def create_app(firmware_dir: str | os.PathLike | None = None) -> Flask:
    app = Flask(__name__, static_folder=str(HERE / "static"), template_folder=str(HERE / "templates"))
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # behind cloudflared only
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600
    app.config["MAX_CONTENT_LENGTH"] = 1024  # we never accept uploads
    app.json.sort_keys = False
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    fw_dir = Path(firmware_dir or os.environ.get("DOOBIT_FIRMWARE_DIR") or HERE / "firmware").resolve()
    app.config["FIRMWARE_DIR"] = fw_dir
    app.config["SOURCE_URL"] = os.environ.get("DOOBIT_SOURCE_URL", "https://github.com/jaq-25/Doobit_Project")
    app.config["APP_URL"] = os.environ.get("DOOBIT_APP_URL", "https://led.thedoobitproject.com/app/")  # the designer
    app.config["SETUP_AP_NAME"] = "Doobit-Setup"       # V2 firmware: "Doobit-Setup-XXXX"; its password is a colour code on the LEDs

    firmware, problems = load_catalog(fw_dir)
    for problem in problems:
        app.logger.error("firmware catalogue: %s", problem)
    if not firmware:
        app.logger.error("firmware catalogue: nothing to offer (see messages above)")
    app.config["FIRMWARE"] = firmware
    app.config["FIRMWARE_BY_ID"] = {fw.id: fw for fw in firmware}
    app.config["FIRMWARE_BY_FILE"] = {fw.file: fw for fw in firmware}
    app.config["CATALOG_PROBLEMS"] = len(problems)

    # ------------------------------------------------------------------ pages
    @app.get("/")
    def index():
        return render_template("index.html", firmware=app.config["FIRMWARE"])

    # ------------------------------------------------------- flasher plumbing
    @app.get("/manifest/<fw_id>.json")
    def manifest(fw_id: str):
        fw: Firmware | None = app.config["FIRMWARE_BY_ID"].get(fw_id)
        if fw is None:
            abort(404)
        return jsonify(manifest_for(fw))

    @app.get("/firmware/<name>")
    def firmware_file(name: str):
        # Only names that appear in the catalogue: no path building from user input at all.
        if name not in app.config["FIRMWARE_BY_FILE"]:
            abort(404)
        return send_from_directory(app.config["FIRMWARE_DIR"], name, mimetype="application/octet-stream")

    @app.get("/healthz")
    def healthz():
        fw = app.config["FIRMWARE"]
        ok = bool(fw) and app.config["CATALOG_PROBLEMS"] == 0
        body = {
            "ok": ok,
            "firmware": [{"id": f.id, "version": f.version} for f in fw],
            "catalogue_problems": app.config["CATALOG_PROBLEMS"],
        }
        return jsonify(body), (200 if ok else 503)

    # --------------------------------------------------------------- plumbing
    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    @app.errorhandler(405)
    def method_not_allowed(_error):
        return render_template("404.html"), 405

    @app.after_request
    def add_headers(response):
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["Permissions-Policy"] = PERMISSIONS_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=15552000"
        # Pages, manifests and the health check must always be fresh: a new release should appear
        # the moment it is deployed. Static files and the (versioned) firmware may be cached.
        if request.endpoint in ("index", "manifest", "healthz") or response.status_code >= 400:
            response.headers["Cache-Control"] = "no-cache"
        return response

    return app


app = create_app()

if __name__ == "__main__":  # local preview: python app.py
    logging.basicConfig(level=logging.INFO)
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8001")), debug=False)
