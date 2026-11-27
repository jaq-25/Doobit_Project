#!/usr/bin/env python3
"""Black-box checks of sign-in, owners and canvases on a RUNNING server (stdlib only).

    python3 tools/check_v3.py http://127.0.0.1:8000
    python3 tools/check_v3.py https://led.thedoobitproject.com

It plays a board AND a browser: enrols a throwaway board, presses "BOOT" (POST
/v2/signin), reads the code off the frame the way a person would, signs in, makes
and shares a canvas, points the board at it, and cleans up after itself.
Same checks locally and through Cloudflare, so a pass locally and a fail through
Cloudflare points at the tunnel (a dropped header, cookie or Origin), not the code.

Footprint per run: 1 board enrolment, 1 sign-in code request, ONE wrong code
(counts towards that client's 5-per-10-minutes budget), 2 short-lived owners.
Leftovers are swept by the server's prune within 30 days.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request

UA = {"User-Agent": "doobit-check/1.0"}
SYMBOL = {"ff0000": "R", "00ff00": "G", "0000ff": "B", "ffff00": "Y", "00ffff": "C", "ff69b4": "P"}
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


class Browser:
    """A cookie jar and an Origin header, by hand: Secure cookies would not be sent over http."""

    def __init__(self, base):
        self.base = base
        self.cookie = None

    def call(self, path, method="GET", body=None, headers=None, origin=True, ctype="application/json"):
        hdrs = {**UA, **(headers or {})}
        if self.cookie:
            hdrs["Cookie"] = f"doobit_session={self.cookie}"
        if origin and "Origin" not in hdrs:
            hdrs["Origin"] = self.base            # what a browser sends from our own page
        data = None
        if method != "GET":
            hdrs["Content-Type"] = ctype
            data = json.dumps(body).encode() if body is not None else b"{}"
        status, rhdrs, raw = raw_call(self.base + path, method, hdrs, data)
        if "set-cookie" in rhdrs:
            m = re.match(r"doobit_session=([0-9a-f]{64})", rhdrs["set-cookie"])
            if m:
                self.cookie = m.group(1)
        return status, rhdrs, parse(raw)


def raw_call(url, method, headers, data=None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:      # urllib raises for 304/401/4xx too
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def parse(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return {}


def device_call(base, path, token, method="GET", extra=None):
    hdrs = {**UA, "X-Doobit-Token": token, "X-Doobit-Fw": "doobit-check", **(extra or {})}
    data = b"" if method == "POST" else None
    status, rhdrs, raw = raw_call(base + path, method, hdrs, data)
    return status, rhdrs, parse(raw)


def read_code(frame):
    """What a person would read: the colour at the top-left pixel of each 2x4 block."""
    symbols = ""
    for block in range(8):
        x, y = 2 * (block % 4), 4 * (block // 4)
        i = (y * 8 + x) * 6
        symbols += SYMBOL.get(frame[i:i + 6], "?")
    return symbols


def blocks_are_solid(frame):
    for block in range(8):
        x0, y0 = 2 * (block % 4), 4 * (block // 4)
        colours = {frame[((y0 + dy) * 8 + x0 + dx) * 6:((y0 + dy) * 8 + x0 + dx) * 6 + 6]
                   for dx in range(2) for dy in range(4)}
        if len(colours) != 1:
            return False
    return True


def run(base):
    # ---- a board enrols and presses BOOT ----
    status, _, body = raw_call_json(base, "/v2/enroll", "POST")
    token = body.get("tok", "")
    if not check("board enrols", status == 201 and len(token) == 64, f"HTTP {status}"):
        return
    board_id = body["id"]

    status, _, _ = device_call(base, "/v2/signin", "0" * 64, "POST")
    check("signin: unknown token -> 401", status == 401, f"HTTP {status}")
    status, hdrs, body = device_call(base, "/v2/signin", token, "POST")
    if status == 429:
        check("signin: board may ask for a code", False, "HTTP 429: too many sign-in requests from this address; wait and re-run")
        return
    check("signin: 202 with ttl 60", status == 202 and body == {"v": 1, "ttl": 60}, f"HTTP {status} {body}")
    check("signin: not cacheable", "no-store" in hdrs.get("cache-control", ""))

    status, hdrs, shown = device_call(base, "/v2/frame", token)
    frame = shown.get("f", "")
    check("the board now shows a frame", status == 200 and re.fullmatch(r"[0-9a-f]{384}", frame) is not None, f"HTTP {status}")
    code = read_code(frame)
    check("the frame is a code: 8 solid 2x4 blocks in R G B Y C M", re.fullmatch(r"[RGBYCP]{8}", code) is not None and blocks_are_solid(frame), code)
    check("code frame: brightness <= 45 and poll >= 5", 0 < shown.get("b", 0) <= 45 and shown.get("poll", 0) >= 5, f"b={shown.get('b')} poll={shown.get('poll')}")
    status, _, _ = device_call(base, "/v2/frame", token, extra={"If-None-Match": hdrs.get("etag", "")})
    check("unchanged code frame -> 304", status == 304, f"HTTP {status}")

    # ---- a browser signs in ----
    me_anon = Browser(base)
    status, _, _ = me_anon.call("/api/me")
    check("api: signed out -> 401", status == 401, f"HTTP {status}")

    wrong = "".join("G" if c != "G" else "B" for c in code)
    status, _, _ = Browser(base).call("/api/signin", "POST", {"code": wrong})
    check("signin: a wrong code -> 401", status == 401, f"HTTP {status}")
    if status == 429:
        return

    me = Browser(base)
    status, _, _ = me.call("/api/signin", "POST", {"code": code}, origin=True, ctype="text/plain")
    check("api: a write that is not JSON -> 415", status == 415, f"HTTP {status}")
    status, _, _ = me.call("/api/signin", "POST", {"code": code}, headers={"Origin": "https://evil.example"})
    check("api: a cross-site Origin -> 403", status == 403, f"HTTP {status}")

    status, _, body = me.call("/api/signin", "POST", {"code": code})
    check("signin: the right code -> 200 and a session cookie", status == 200 and me.cookie is not None and body.get("board") == board_id, f"HTTP {status}")
    status, hdrs, body = me.call("/api/me")
    check("api/me: lists the board just signed in", status == 200 and [b["id"] for b in body.get("boards", [])] == [board_id])
    check("api: answers are not cacheable", "no-store" in hdrs.get("cache-control", ""))
    status, _, after = device_call(base, "/v2/frame", token)
    check("the board has left the code screen", status == 200 and after.get("f") != frame)

    # ---- canvas: paint, show on the board ----
    status, _, body = me.call("/api/canvases", "POST", {"name": "check"})
    cid = body.get("id", "")
    if not check("canvas: create", status == 201 and re.fullmatch(r"[a-z2-7]{10}", cid) is not None, f"HTTP {status}"):
        return
    picture = ("ff0000" * 4 + "0000ff" * 4) * 8
    status, _, body = me.call(f"/api/canvases/{cid}/frame", "PUT", {"f": picture})
    check("canvas: publish a picture", status == 200 and body.get("version") == 2, f"HTTP {status}")
    status, _, body = me.call(f"/api/boards/{board_id}/target", "POST", {"target": f"canvas:{cid}"})
    check("board: point it at the canvas", status == 200, f"HTTP {status}")
    status, hdrs, shown = device_call(base, "/v2/frame", token)
    check("the board now gets the canvas picture", status == 200 and shown.get("f") == picture, f"HTTP {status}")
    check("canvas frame: poll is 5-600 s", 5 <= shown.get("poll", 0) <= 600, f"poll={shown.get('poll')}")
    etag = hdrs.get("etag", "")
    status, _, _ = device_call(base, "/v2/frame", token, extra={"If-None-Match": etag})
    check("canvas frame unchanged -> 304", status == 304, f"HTTP {status}")
    me.call(f"/api/canvases/{cid}/frame", "PUT", {"f": "00ff00" * 64})
    status, _, shown = device_call(base, "/v2/frame", token, extra={"If-None-Match": etag})
    check("an edit reaches the board (200, new picture)", status == 200 and shown.get("f") == "00ff00" * 64, f"HTTP {status}")

    # ---- sharing ----
    status, _, link = me.call(f"/api/canvases/{cid}/invites", "POST", {"role": "viewer", "hours": 1, "uses": 1})
    check("invite: create a one-use viewer link", status == 201 and re.fullmatch(r"[0-9a-f]{32}", link.get("token", "")) is not None, f"HTTP {status}")
    friend = Browser(base)
    status, _, body = friend.call("/api/invites/redeem", "POST", {"token": link.get("token")})
    check("invite: a visitor with no board joins as viewer", status == 200 and body.get("role") == "viewer" and friend.cookie is not None, f"HTTP {status}")
    status, _, body = friend.call(f"/api/canvases/{cid}")
    check("viewer: can open the canvas", status == 200 and body.get("frame") == "00ff00" * 64, f"HTTP {status}")
    status, _, _ = friend.call(f"/api/canvases/{cid}/frame", "PUT", {"f": "ff0000" * 64})
    check("viewer: cannot paint", status == 404, f"HTTP {status}")
    status, _, _ = Browser(base).call("/api/invites/redeem", "POST", {"token": link.get("token")})
    check("invite: a one-use link is spent", status == 404, f"HTTP {status}")
    status, _, listed = me.call(f"/api/canvases/{cid}/members")
    check("owner: sees the member by an opaque label", status == 200 and len(listed.get("members", [])) == 1)
    status, _, _ = me.call(f"/api/canvases/{cid}/members/{listed['members'][0]['id']}", "DELETE")
    check("owner: removes the member", status == 204, f"HTTP {status}")
    status, _, _ = friend.call(f"/api/canvases/{cid}")
    check("removed member loses access at once", status == 404, f"HTTP {status}")

    # ---- the page itself ----
    for path in ("/app/", "/app/app.js", "/app/app.css"):
        status, hdrs, _ = raw_call(base + path, "GET", UA)
        check(f"page: {path} served with a strict CSP", status == 200 and "script-src 'self'" in hdrs.get("content-security-policy", ""), f"HTTP {status}")

    # ---- clean up ----
    status, _, _ = me.call(f"/api/canvases/{cid}", "DELETE")
    check("cleanup: delete the canvas", status == 204, f"HTTP {status}")
    status, _, shown = device_call(base, "/v2/frame", token)
    check("a deleted canvas falls back to the default display", status in (200, 503), f"HTTP {status}")
    status, _, _ = me.call(f"/api/boards/{board_id}/release", "POST")
    check("cleanup: release the board", status == 204, f"HTTP {status}")
    cookie = me.cookie
    status, _, _ = me.call("/api/signout", "POST")
    check("sign out -> 204", status == 204, f"HTTP {status}")
    me.cookie = cookie
    status, _, _ = me.call("/api/me")
    check("a signed-out cookie no longer works", status == 401, f"HTTP {status}")


def raw_call_json(base, path, method):
    return raw_call_wrap(base + path, method, {**UA, "Content-Type": "application/json", "X-Doobit-Fw": "doobit-check"}, b"{}")


def raw_call_wrap(url, method, headers, data):
    status, rhdrs, raw = raw_call(url, method, headers, data)
    return status, rhdrs, parse(raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="e.g. http://127.0.0.1:8000")
    base = ap.parse_args().base.rstrip("/")
    print(f"Checking {base}\n")
    try:
        run(base)
    except urllib.error.URLError as exc:
        print(f"[FAIL] cannot reach {base}: {exc.reason}")
        return 2
    failed = results.count(False)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
