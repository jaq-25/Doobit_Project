"""Serves the owner website (devices/web/*) at /app/. Three static files, nothing else.

The page runs no inline script and loads nothing from other sites, so the CSP
below can be strict: a stray script injected through a canvas name would not run.
"""
import os

from flask import Blueprint, abort, redirect, send_from_directory

bp = Blueprint("web", __name__)
FILES = {"index.html", "app.js", "app.css"}
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


@bp.get("/")
def index():
    return send_from_directory(FOLDER, "index.html")


@bp.get("/<name>")
def asset(name):
    if name not in FILES:
        abort(404)
    return send_from_directory(FOLDER, name)


@bp.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-cache"      # revalidate, so a deploy shows at once
    return response
