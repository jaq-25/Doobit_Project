"""The public landing page at / and its files under /home/.

The page is plain files in devices/home/, read on every request, so editing text or adding a photo
needs no restart. Served by a request hook on the API blueprint (the same pattern as retire.py),
so the route table is untouched.
"""
import os
import re

from flask import Response, request

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "home")
TYPES = {"css": "text/css", "js": "text/javascript", "svg": "image/svg+xml", "png": "image/png",
         "jpg": "image/jpeg", "webp": "image/webp"}
# Only simple file names: no folders, no "..", no hidden files.
ASSET_RE = re.compile(r"/home/([a-z0-9][a-z0-9_-]{0,63}\.(css|js|svg|png|jpg|webp))")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


FLASHER = "https://flash.thedoobitproject.com"


def _send(name, mimetype):
    try:
        with open(os.path.join(FOLDER, name), "rb") as handle:
            body = handle.read()
    except OSError:
        return Response("not found", 404, mimetype="text/plain")
    response = Response(body, mimetype=mimetype)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-cache"      # revalidate, so edits show on refresh
    response.add_etag()
    return response.make_conditional(request)


def install(bp, *_args, **_kwargs):
    # The installer site may learn only whether you are signed in: HEAD has a status and no body.
    @bp.after_app_request
    def _signed_in_status(response):
        if (request.method == "HEAD" and request.path == "/api/me"
                and request.headers.get("Origin") == FLASHER):
            response.headers["Access-Control-Allow-Origin"] = FLASHER
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.vary.add("Origin")
        return response

    @bp.before_app_request
    def _home():
        if request.method not in ("GET", "HEAD"):
            return None
        if request.path == "/":
            return _send("index.html", "text/html")
        found = ASSET_RE.fullmatch(request.path)
        if found:
            return _send(found.group(1), TYPES[found.group(2)])
        return None
