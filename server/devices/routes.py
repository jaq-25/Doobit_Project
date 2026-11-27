"""v2 routes. Sport and canvas logic live behind devices/targets.py.

    POST /v2/enroll   new board -> {"v":1,"id":"k7f2m9qx","tok":"<64 hex>"}   (token shown once)
    GET  /v2/frame    same body and ETag/304 behaviour as /v1/<league>/frame,
                      but the board is identified by X-Doobit-Token
    POST /v2/signin   board asks for a one-time code; the server then draws it on the
                      board as ordinary frames for CODE_TTL seconds (202)
"""
import ipaddress
import sqlite3

from flask import Blueprint, current_app, jsonify, make_response, request

from devices import codes, targets
from devices.store import clean_fw

bp = Blueprint("v2", __name__)

TOKEN_HEADER = "X-Doobit-Token"
FW_HEADER = "X-Doobit-Fw"
MAX_ENROL_BODY = 1024
NO_DATA_RETRY = 30


def _state():
    return current_app.extensions["doobit_v2"]


def _retry_later(message, status, seconds=NO_DATA_RETRY):
    resp = make_response(jsonify(error=message), status)
    resp.headers["Retry-After"] = str(seconds)
    return resp


def _client():
    """Who is calling, for rate limiting only (never stored).

    cloudflared connects from 127.0.0.1 and Cloudflare puts the real address in
    CF-Connecting-IP. Gunicorn listens on 127.0.0.1 only, so only the tunnel can
    set it; if the port is ever exposed directly, stop trusting that header.
    IPv6 callers are grouped by /64 so rotating addresses inside one network
    does not dodge the limit."""
    raw = request.headers.get("CF-Connecting-IP") or request.remote_addr or ""
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return "unknown"
    if ip.version == 6:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


@bp.errorhandler(sqlite3.Error)
def storage_unavailable(exc):
    """A database problem must not look like a bad token: boards keep their
    picture and retry, and the v1 routes carry on serving."""
    current_app.logger.error("v2 storage error: %s", exc)
    return _retry_later("storage unavailable", 503)


@bp.post("/enroll")
def enroll():
    if (request.content_length or 0) > MAX_ENROL_BODY:
        return jsonify(error="body too large"), 413

    state = _state()
    wait = state.enrol_wait(_client())
    if wait:
        return _retry_later("too many enrolments", 429, wait)

    public_id, token = state.store.create(
        state.default_target, clean_fw(request.headers.get(FW_HEADER))
    )
    state.store.maybe_prune()
    return jsonify(v=1, id=public_id, tok=token), 201


@bp.get("/frame")
def frame():
    state = _state()
    device = state.store.authenticate(request.headers.get(TOKEN_HEADER, ""))
    if device is None:
        return jsonify(error="unauthorised"), 401
    state.store.touch(device, clean_fw(request.headers.get(FW_HEADER)))

    brightness = current_app.config.get("BRIGHTNESS", 15)
    code = state.owners.active_code(device)
    if code is not None:
        poll = codes.poll_for(code)       # someone is signing in: show the code instead
    else:
        ctx = targets.Context(device, state.canvases, state.fallback_target)
        poll = targets.resolve(device.target, brightness, ctx)
    if poll is None:
        return _retry_later("no data", 503, state.no_data_retry)

    # A board sleeps for what this answer says, so a long value would delay noticing a switch
    # of target by that long. Cap it (the ETag ignores `poll`, so 304s are unaffected).
    seconds = min(poll.poll, state.max_poll)
    resp = make_response(jsonify(v=1, b=poll.brightness, poll=seconds, f=poll.frame))
    resp.headers["X-Doobit-Poll"] = str(seconds)  # survives a 304
    resp.set_etag(poll.etag)
    return resp.make_conditional(request)


@bp.post("/signin")
def signin():
    """The owner held BOOT. Draw a one-time code on this board for CODE_TTL seconds."""
    if (request.content_length or 0) > MAX_ENROL_BODY:
        return jsonify(error="body too large"), 413
    state = _state()
    device = state.store.authenticate(request.headers.get(TOKEN_HEADER, ""))
    if device is None:
        return jsonify(error="unauthorised"), 401
    wait = state.signin_wait(device.public_id, _client())
    if wait:
        return _retry_later("too many sign-in requests", 429, wait)
    state.owners.start_code(device)
    state.store.maybe_prune()
    return jsonify(v=1, ttl=codes.CODE_TTL), 202
