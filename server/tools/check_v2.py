#!/usr/bin/env python3
"""Black-box checks of the v2 device endpoints on a RUNNING server (stdlib only).

    python3 tools/check_v2.py http://127.0.0.1:8000
    python3 tools/check_v2.py https://led.thedoobitproject.com

Same checks both times, so a pass locally and a fail through Cloudflare points at
the tunnel/proxy layer (for example a header being dropped), not at the code.

Each run enrols ONE throwaway device. It counts towards the enrolment limit and is
deleted automatically after 30 idle days. The 429 limit is deliberately NOT tested
here: tripping it would lock real boards out of enrolling for an hour.
"""
import argparse
import json
import re
import secrets
import sys
import urllib.error
import urllib.request

UA = {"User-Agent": "doobit-check/1.0"}
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def call(base, path, method="GET", headers=None, body=None):
    req = urllib.request.Request(base + path, data=body, method=method, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            status, hdrs, data = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:      # urllib raises for 304/401/405/503 too
        status, hdrs, data = e.code, e.headers, e.read()
    return status, {k.lower(): v for k, v in hdrs.items()}, data


def parse(data):
    try:
        return json.loads(data)
    except ValueError:
        return {}


def enrol(base):
    headers = {"Content-Type": "application/json", "X-Doobit-Fw": "doobit-check"}
    status, hdrs, data = call(base, "/v2/enroll", "POST", headers, b"{}")
    body = parse(data)
    check("enrol: HTTP 201", status == 201, f"HTTP {status}")
    check("enrol: body is exactly v, id, tok", set(body) == {"v", "id", "tok"} and body.get("v") == 1)
    check("enrol: id is 8 chars of a-z2-7", bool(re.fullmatch(r"[a-z2-7]{8}", str(body.get("id", "")))))
    check("enrol: tok is 64 lowercase hex", bool(re.fullmatch(r"[0-9a-f]{64}", str(body.get("tok", "")))))
    check("enrol: response is not cacheable", "no-store" in hdrs.get("cache-control", ""))
    return body.get("tok", "")


def check_auth(base, token):
    status, _, _ = call(base, "/v2/enroll")
    check("enrol: GET is refused (405)", status == 405, f"HTTP {status}")

    status, _, _ = call(base, "/v2/frame")
    check("frame: no token -> 401", status == 401, f"HTTP {status}")

    status, _, _ = call(base, "/v2/frame", headers={"X-Doobit-Token": "not-a-token"})
    check("frame: malformed token -> 401", status == 401, f"HTTP {status}")

    status, _, _ = call(base, "/v2/frame", headers={"X-Doobit-Token": secrets.token_hex(32)})
    check("frame: well-formed but unknown token -> 401", status == 401, f"HTTP {status}")

    status, _, _ = call(base, f"/v2/frame?tok={token}")
    check("frame: a token in the URL is not accepted", status == 401, f"HTTP {status}")


def check_frame(base, token):
    headers = {"X-Doobit-Token": token, "X-Doobit-Fw": "doobit-check"}
    status, hdrs, data = call(base, "/v2/frame", headers=headers)
    if status == 503:
        check("frame: 503 'no data' carries Retry-After", "retry-after" in hdrs,
              "the board's league has nothing to show right now; shape checks skipped")
        return
    body = parse(data)
    check("frame: valid token -> 200", status == 200, f"HTTP {status}")
    check("frame: has v, b, poll, f", set(body) >= {"v", "b", "poll", "f"})
    check("frame: v == 1", body.get("v") == 1)
    check("frame: f is 384 lowercase hex chars", bool(re.fullmatch(r"[0-9a-f]{384}", str(body.get("f", "")))))
    poll = body.get("poll")
    check("frame: poll is 5-600 s", isinstance(poll, int) and 5 <= poll <= 600, f"poll={poll}")
    check("frame: X-Doobit-Poll header equals body poll", hdrs.get("x-doobit-poll") == str(poll))
    check("frame: response is not cacheable", "no-store" in hdrs.get("cache-control", ""))
    etag = hdrs.get("etag")
    check("frame: ETag header present", bool(etag), str(etag))

    status, hdrs, data = call(base, "/v2/frame", headers={**headers, "If-None-Match": etag or ""})
    check("conditional GET: 304 with empty body", status == 304 and data == b"", f"HTTP {status}, {len(data)} bytes")
    check("conditional GET: 304 still carries X-Doobit-Poll", "x-doobit-poll" in hdrs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="e.g. http://127.0.0.1:8000")
    base = ap.parse_args().base.rstrip("/")

    print(f"Checking {base}\n")
    try:
        token = enrol(base)
        check_auth(base, token)
        check_frame(base, token)
    except urllib.error.URLError as exc:
        print(f"[FAIL] cannot reach {base}: {exc.reason}")
        return 2

    failed = results.count(False)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
