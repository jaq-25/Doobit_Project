"""JSON API behind the owner website (devices/web/app.js). Cookie-authenticated.

    POST   /api/signin                       {"code":"RGBYCPRG"}          -> sets the session cookie
    POST   /api/signout
    GET    /api/me                           boards, canvases, leagues
    POST   /api/boards/<id>/target           {"target":"league:nba" | "canvas:<id>"}
    GET    /api/teams/<league>               {teams:[{name, crest}]} for the 'show all teams' grid
    POST   /api/boards/<id>/settings         {"power","sleep_on","start","end","brightness","tz","tz_offset"} all optional
    POST   /api/boards/<id>/release          give a board up
    POST   /api/canvases                     {"name":"..."}
    GET    /api/canvases/<cid>
    GET    /api/canvases/<cid>/online                                    any role: boards polling it now
    PUT    /api/canvases/<cid>/frame         {"f":"<384 hex>","b":1-45}   editor/owner; "b" optional, clamped to 45
    DELETE /api/canvases/<cid>                                            owner
    POST   /api/canvases/<cid>/invites       {"role","hours"|"forever","uses"} owner; the link secret is shown once
    GET    /api/canvases/<cid>/invites                                    owner
    DELETE /api/canvases/<cid>/invites/<id>                               owner
    GET    /api/canvases/<cid>/members                                    owner
    DELETE /api/canvases/<cid>/members/<id|me>                            owner removes anyone; anyone leaves with "me"
    POST   /api/invites/redeem               {"token":"<32 hex>"}         joins a canvas

Writes need Content-Type: application/json (a cross-site form cannot send that) and,
when the browser sends an Origin, it must be this site. The cookie is also SameSite=Strict.
"""
import sqlite3
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, jsonify, make_response, request

from devices import codes, enroll_limit, retire, sleep, targets, teams as team_data
from devices.canvases import clean_brightness as canvases_clean_brightness
from devices.owners import LimitReached
from devices.routes import _client, _retry_later
from providers.registry import PROVIDERS

bp = Blueprint("api", __name__)

COOKIE = "doobit_session"
MAX_BODY = 4096
TARGET_MAX = 80


def _state():
    return current_app.extensions["doobit_v2"]


def _fail(message, status):
    return make_response(jsonify(error=message), status)


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _session_owner():
    token = request.cookies.get(COOKIE, "")
    return _state().owners.owner_for_session(token) if token else None


def _need_owner():
    owner = _session_owner()
    if owner is None:
        abort(_fail("not signed in", 401))
    return owner


def _set_cookie(resp, token):
    resp.set_cookie(COOKIE, token, max_age=30 * 86400, httponly=True, samesite="Strict",
                    secure=_state().cookie_secure, path="/")


def _int_in(value, low, high, default):
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"must be a whole number from {low} to {high}")
    return value


@bp.before_request
def guard():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if (request.content_length or 0) > MAX_BODY:
        return _fail("body too large", 413)
    if request.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        return _fail("send application/json", 415)
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc != request.host:
        return _fail("cross-site request refused", 403)
    return None


@bp.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.errorhandler(sqlite3.Error)
def storage_unavailable(exc):
    current_app.logger.error("api storage error: %s", exc)
    return _retry_later("storage unavailable", 503)


@bp.errorhandler(LimitReached)
def limit_reached(exc):
    return _fail(str(exc), 409)


# ---------- sign in / out ----------

@bp.post("/signin")
def signin():
    state = _state()
    client = _client()
    wait = state.code_try_wait(client)
    if wait:
        return _retry_later("too many wrong codes, try again later", 429, wait)

    code = codes.normalise(_body().get("code"))
    if code is None:
        state.code_failed(client)
        return _fail("a code is 8 colours: R G B Y C M", 400)

    current = _session_owner()
    result = state.owners.complete_signin(code, current)
    if result is None:
        state.code_failed(client)
        return _fail("that code is not showing on any board (they last 60 seconds)", 401)

    resp = make_response(jsonify(ok=True, board=result.board_id))
    if result.owner_id != current:
        old = request.cookies.get(COOKIE, "")
        _set_cookie(resp, state.owners.start_session(result.owner_id))
        state.owners.end_session(old)
    return resp


@bp.post("/signout")
def signout():
    _state().owners.end_session(request.cookies.get(COOKIE, ""))
    resp = make_response("", 204)
    resp.delete_cookie(COOKIE, path="/", samesite="Strict", secure=_state().cookie_secure, httponly=True)
    return resp


@bp.get("/me")
def me():
    state = _state()
    owner = _need_owner()
    settings = state.store.settings_for_boards(owner)
    boards = [
        {"id": d.public_id, "target": d.target, "fw": d.fw, "last_seen": d.last_seen,
         **settings.get(d.public_id, {})}
        for d in state.store.boards_of(owner)
    ]
    canvases = state.canvases.list_for(owner)
    online = {c["id"]: state.store.live_count_for_canvas(c["id"]) for c in canvases}
    return jsonify(boards=boards, canvases=canvases, leagues=sorted(PROVIDERS), online=online)


# ---------- boards ----------

def _valid_target(target):
    return (isinstance(target, str) and 0 < len(target) <= TARGET_MAX
            and target.isprintable() and targets.is_valid(target))


@bp.post("/boards/<board_id>/target")
def board_target(board_id):
    state = _state()
    owner = _need_owner()
    target = _body().get("target")
    if not _valid_target(target):
        return _fail("that is not a valid target", 400)
    if target.startswith("canvas:") and state.canvases.role(target[7:], owner) is None:
        return _fail("you do not have access to that canvas", 403)
    if not state.store.set_board_target(owner, board_id, target):
        return _fail("no such board", 404)
    return jsonify(ok=True, target=target)


@bp.post("/boards/<board_id>/settings")
def board_settings(board_id):
    """{"power":bool,"sleep_on":bool,"start":0-1439,"end":0-1439,"brightness":1-45,"tz":str,"tz_offset":int}; all optional."""
    state = _state()
    owner = _need_owner()
    body = _body()
    ch = {}
    try:
        for key in ("power", "sleep_on"):
            if key in body:
                if not isinstance(body[key], bool):
                    raise ValueError(f"{key} must be true or false")
                ch[key] = int(body[key])
        for key, col in (("start", "sleep_start"), ("end", "sleep_end")):
            if key in body:
                ch[col] = _int_in(body[key], 0, 1439, 0)
        if "brightness" in body:
            ch["brightness"] = canvases_clean_brightness(body["brightness"])
        if "tz" in body:
            if not sleep.valid_tz(body["tz"]):
                raise ValueError("that is not a valid timezone")
            ch["tz"] = body["tz"]
        if "tz_offset" in body:
            ch["tz_offset"] = _int_in(body["tz_offset"], -840, 840, 0)
    except ValueError as exc:
        return _fail(str(exc), 400)
    if not state.store.set_board_settings(owner, board_id, ch):
        return _fail("no such board", 404)
    return make_response("", 204)


@bp.get("/teams/<league>")
def team_list(league):
    """Teams of a league with their 4x8 crest (192 hex = 32 colours, row by row) for the website's team grid."""
    _need_owner()
    if league not in PROVIDERS:
        return _fail("no such league", 404)
    return jsonify(league=league, teams=team_data.for_league(league))


@bp.post("/boards/<board_id>/release")
def board_release(board_id):
    state = _state()
    owner = _need_owner()
    if not state.store.release_board(owner, board_id, state.fallback_target):
        return _fail("no such board", 404)
    return make_response("", 204)


# ---------- canvases ----------

@bp.post("/canvases")
def canvas_create():
    state = _state()
    owner = _need_owner()
    try:
        cid = state.canvases.create(owner, _body().get("name"))
    except ValueError as exc:
        return _fail(str(exc), 400)
    return jsonify(id=cid), 201


@bp.get("/canvases/<cid>")
def canvas_get(cid):
    canvas = _state().canvases.get(cid, _need_owner())
    return jsonify(canvas) if canvas else _fail("no such canvas", 404)


@bp.get("/canvases/<cid>/online")
def canvas_online(cid):
    count = _state().canvases.online_count(cid, _need_owner())
    return jsonify(online=count) if count is not None else _fail("no such canvas", 404)


@bp.put("/canvases/<cid>/frame")
def canvas_publish(cid):
    state = _state()
    owner = _need_owner()
    try:
        body = _body()
        version = state.canvases.publish(cid, owner, body.get("f"), body.get("b"))
    except ValueError as exc:
        return _fail(str(exc), 400)
    if version is None:
        # Viewers and strangers get the same answer, so ids cannot be probed.
        return _fail("no such canvas, or you cannot edit it", 404)
    return jsonify(ok=True, version=version)


@bp.delete("/canvases/<cid>")
def canvas_delete(cid):
    if not _state().canvases.delete(cid, _need_owner()):
        return _fail("no such canvas, or it is not yours", 404)
    return make_response("", 204)


# ---------- invites ----------

@bp.post("/canvases/<cid>/invites")
def invite_create(cid):
    state = _state()
    owner = _need_owner()
    body = _body()
    try:
        hours = 876000 if body.get("forever") is True else _int_in(body.get("hours"), 1, 720, 168)   # forever = 100 years
        uses = _int_in(body.get("uses"), 1, 50, 1)
        invite = state.canvases.create_invite(cid, owner, body.get("role"), hours, uses)
    except ValueError as exc:
        return _fail(str(exc), 400)
    if invite is None:
        return _fail("no such canvas, or it is not yours", 404)
    return jsonify(invite), 201


@bp.get("/canvases/<cid>/invites")
def invite_list(cid):
    items = _state().canvases.invites(cid, _need_owner())
    return jsonify(invites=items) if items is not None else _fail("no such canvas, or it is not yours", 404)


@bp.delete("/canvases/<cid>/invites/<invite_id>")
def invite_revoke(cid, invite_id):
    if not _state().canvases.revoke_invite(cid, _need_owner(), invite_id):
        return _fail("no such invite", 404)
    return make_response("", 204)


@bp.post("/invites/redeem")
def invite_redeem():
    state = _state()
    client = _client()
    wait = state.redeem_wait(client)
    if wait:
        return _retry_later("too many attempts", 429, wait)

    token = _body().get("token")
    current = _session_owner()
    owner = current if current is not None else state.owners.create_owner()
    try:
        joined = state.canvases.redeem(token, owner)
    except LimitReached:
        joined = False
    if not joined:
        if current is None:
            state.owners.delete_owner(owner)
        if joined is False:
            return _fail("this canvas is full", 409)
        return _fail("this link is not valid any more", 404)

    cid, role = joined
    resp = make_response(jsonify(canvas=cid, role=role))
    if current is None:
        _set_cookie(resp, state.owners.start_session(owner))
    return resp


# ---------- members ----------

@bp.get("/canvases/<cid>/members")
def member_list(cid):
    items = _state().canvases.members(cid, _need_owner())
    return jsonify(members=items) if items is not None else _fail("no such canvas, or it is not yours", 404)


@bp.delete("/canvases/<cid>/members/<member>")
def member_remove(cid, member):
    if not _state().canvases.remove_member(cid, _need_owner(), member):
        return _fail("no such member", 404)
    return make_response("", 204)


# The legacy /afl/* endpoints (old firmware) are retired: they answer 410 Gone.
retire.install(bp)
from . import home
home.install(bp)
# Sleep / power / league brightness are applied to /v2/frame replies by hooks on this blueprint.
# The same hook shows the welcome picture on boards nobody has claimed (instead of a live game).
sleep.install(bp, lambda: _state().store, lambda: _state().fallback_target)
# Enrolment: 3 new boards per IP per hour; store.py caps unclaimed boards at 100.
enroll_limit.install(bp, get_store=lambda: _state().store)
