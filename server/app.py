"""Routes only. Sport logic lives in providers/, drawing in core/render.py.

Run on the Pi:  gunicorn -w 1 --threads 4 -b 127.0.0.1:8000 app:app
"""
from dataclasses import asdict

from flask import Flask, jsonify, make_response, redirect, request

import devices
from core.service import build_poll, current_state
from providers.registry import PROVIDERS, get_provider

app = Flask(__name__)
BRIGHTNESS = 15  # matches prod; becomes per-device config later
NO_DATA_RETRY = 30
NO_STORE_PREFIXES = ("/afl/", "/v1/", "/v2/", "/api/")
app.config["BRIGHTNESS"] = BRIGHTNESS
devices.init_app(app)  # /v2/* (boards), /api/* and /app/ (owner website)


@app.after_request
def no_store(response):
    """Same as prod's old hook: never let Cloudflare or a proxy keep a stale frame.
    Devices still revalidate with If-None-Match, so 304s keep working."""
    if request.path.startswith(NO_STORE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"
    return response


def _no_data():
    resp = make_response(jsonify(error="no data"), 503)
    resp.headers["Retry-After"] = str(NO_DATA_RETRY)
    return resp


@app.route("/")
def home():
    return redirect("/app/")


@app.route("/v1/<league>/frame")
def frame(league):
    """Compact poll for devices. See POLL_PROTOCOL.md."""
    provider = get_provider(league)
    if provider is None:
        return jsonify(error="unknown league"), 404

    poll = build_poll(provider, BRIGHTNESS, request.args.get("team"))
    if poll is None:
        return _no_data()

    resp = make_response(jsonify(v=1, b=poll.brightness, poll=poll.poll, f=poll.frame))
    resp.headers["X-Doobit-Poll"] = str(poll.poll)  # survives a 304
    resp.set_etag(poll.etag)
    return resp.make_conditional(request)


@app.route("/v1/<league>/state")
def state(league):
    """Human/debug view of the selected game. Devices never call this."""
    provider = get_provider(league)
    if provider is None:
        return jsonify(error="unknown league"), 404
    game = current_state(provider, request.args.get("team"))
    return jsonify(asdict(game)) if game else _no_data()


@app.route("/v1/leagues")
def leagues():
    return jsonify(sorted(PROVIDERS))


@app.route("/afl/matchup")
def legacy_matchup():
    """Old format, kept so the deployed firmware keeps working."""
    poll = build_poll(PROVIDERS["afl"], BRIGHTNESS)
    if poll is None:
        return _no_data()
    return jsonify(brightness=poll.brightness, pixels=poll.pixels)


if __name__ == "__main__":
    app.run(debug=True)
