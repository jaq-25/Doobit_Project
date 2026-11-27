"""Per-board power, sleep schedule and league-brightness, enforced on the v2 poll.

The firmware already blanks its display when a frame reply carries "sl":1.  This module sits
in front of the /v2/frame route as blueprint-level request hooks: it never touches the route's
own code, and it fails open (a DB error means the board gets the normal reply).
"""
import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone

from flask import g, request

from devices import welcome

MAX_B = 45
BLANK = "0" * 384
TZ_RE = re.compile(r"[A-Za-z0-9_+\-/]{1,64}")


def valid_tz(value):
    return isinstance(value, str) and TZ_RE.fullmatch(value) is not None


def local_minutes(s, now):
    """Minutes since local midnight for this board's owner. now = epoch seconds."""
    utc = datetime.fromtimestamp(now, timezone.utc)
    tz = s.get("tz")
    if tz and valid_tz(tz):
        try:
            from zoneinfo import ZoneInfo
            loc = utc.astimezone(ZoneInfo(tz))
            return loc.hour * 60 + loc.minute
        except Exception:
            pass
    off = s.get("tz_offset")
    if isinstance(off, int) and -840 <= off <= 840:
        utc = utc + timedelta(minutes=off)
    return utc.hour * 60 + utc.minute


def is_asleep(s, now):
    if not s.get("power", 1):
        return True
    if not s.get("sleep_on"):
        return False
    a, b = s.get("sleep_start", 1365), s.get("sleep_end", 465)
    if a == b:
        return False
    m = local_minutes(s, now)
    return a <= m < b if a < b else (m >= a or m < b)


def frame_plan(s, now):
    """None = leave the reply alone. Else {'asleep': bool, 'b': int|None}."""
    asleep = is_asleep(s, now)
    # A board nobody owns shows the welcome picture, unless it is showing its sign-in code.
    # (only on the server's default target: a target someone set by hand on an unclaimed board is respected)
    logo = ("owner_id" in s and s["owner_id"] is None and not s.get("code_live")
            and (s.get("fallback") is None or s.get("target") == s.get("fallback")))
    b = s.get("brightness")
    if not (isinstance(b, int) and s.get("target", "").startswith("league:")):
        b = None
    else:
        b = max(1, min(MAX_B, b))
    if not asleep and b is None and not logo:
        return None
    plan = {"asleep": asleep, "b": b}
    if logo and not asleep:
        plan["logo"] = True
    return plan


def _etag(plan, raw):
    if plan["asleep"]:
        return '"sleep"'
    if plan.get("logo"):
        return '"welcome"'
    return '"' + hashlib.sha1(f"{raw}|{plan['b']}".encode()).hexdigest()[:16] + '"'


def _matches(inm, etag):
    if not inm:
        return False
    return inm.strip() == "*" or etag in [p.strip().removeprefix("W/") for p in inm.split(",")]


def rewrite(plan, body, raw_etag, inm):
    """body: the route's decoded 200 JSON (dict) or None for a failed reply.
    Returns (status, etag, out). status 304 -> out is None."""
    etag = _etag(plan, raw_etag or json.dumps(body, sort_keys=True))
    if _matches(inm, etag):
        return 304, etag, None
    if plan.get("logo"):
        poll = body.get("poll") if isinstance(body, dict) else None
        poll = poll if isinstance(poll, int) and 1 <= poll <= 600 else welcome.POLL
        return 200, etag, {"v": 1, "b": welcome.BRIGHTNESS, "poll": poll, "f": welcome.FRAME}
    out = dict(body) if isinstance(body, dict) else {"v": 1, "poll": 30}
    if plan["asleep"]:
        out["sl"] = 1
        out["f"] = BLANK
        out.setdefault("b", 1)
    if plan["b"] is not None and not plan["asleep"]:
        out["b"] = plan["b"]
    return 200, etag, out


def install(bp, get_store, get_fallback=None):
    @bp.before_app_request
    def _sleep_before():
        if not request.path.endswith("/v2/frame"):
            return
        try:
            s = get_store().frame_settings(request.headers.get("X-Doobit-Token", ""))
            if s and get_fallback:
                s["fallback"] = get_fallback()
            plan = frame_plan(s, time.time()) if s else None
        except Exception:
            return
        if plan is None:
            return
        g.sleep_plan = plan
        g.sleep_inm = request.headers.get("If-None-Match")
        request.environ.pop("HTTP_IF_NONE_MATCH", None)   # we answer 304 ourselves, against our own ETag

    @bp.after_app_request
    def _sleep_after(resp):
        plan = getattr(g, "sleep_plan", None)
        if plan is None or resp.direct_passthrough:
            return resp
        body = None
        if resp.status_code == 200:
            try:
                body = json.loads(resp.get_data())
            except Exception:
                return resp
        elif plan.get("logo") and resp.status_code == 503 and b"no data" in resp.get_data().lower():
            pass                           # the default feed has nothing to show: the welcome picture does not need it
        elif not plan["asleep"]:
            return resp                    # a real error while awake is the route's to report
        status, etag, out = rewrite(plan, body, resp.headers.get("ETag"), getattr(g, "sleep_inm", None))
        poll = resp.headers.get("X-Doobit-Poll")
        if status == 304:
            resp.set_data(b"")
            resp.status_code = 304
            resp.headers.pop("Content-Type", None)
        else:
            resp.status_code = 200
            resp.set_data(json.dumps(out, separators=(",", ":")))
            resp.headers["Content-Type"] = "application/json"
        resp.headers["ETag"] = etag
        if poll:
            resp.headers["X-Doobit-Poll"] = poll
        return resp
