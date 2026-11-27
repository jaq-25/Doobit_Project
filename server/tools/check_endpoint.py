#!/usr/bin/env python3
"""Black-box checks of a RUNNING Doobit server (stdlib only, no installs).

    python3 tools/check_endpoint.py http://127.0.0.1:8001
    python3 tools/check_endpoint.py https://led.thedoobitproject.com

Same checks both times, so a pass locally and a fail through Cloudflare tells
you the problem is in the tunnel/proxy layer, not your code.
"""
import argparse
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "doobit-check/1.0"}
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def fetch(base, path, headers=None):
    req = urllib.request.Request(base + path, headers={**UA, **(headers or {})})
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            status, hdrs, body = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:      # urllib raises for 304/404/503 too
        status, hdrs, body = e.code, e.headers, e.read()
    ms = (time.perf_counter() - start) * 1000
    return status, {k.lower(): v for k, v in hdrs.items()}, body, ms


def parse(body):
    try:
        return json.loads(body)
    except ValueError:
        return {}


def check_state_and_cache(base, league, max_ms):
    times = []
    for _ in range(11):
        status, _, body, ms = fetch(base, f"/v1/{league}/state")
        times.append(ms)
    game = parse(body)
    ok = check("state: 200 with a selected game", status == 200 and "home" in game, f"HTTP {status}")
    if ok:
        print(f"       {game['home']} {game['home_score']} v {game['away']} "
              f"{game['away_score']} [{game['status']}]")
    repeat = statistics.median(times[1:])
    check(f"cache: repeat requests are fast (median < {max_ms:.0f} ms)",
          repeat < max_ms, f"first {times[0]:.0f} ms, median of next 10 {repeat:.0f} ms")


def check_frame(base, league):
    path = f"/v1/{league}/frame"
    status, hdrs, body, _ = fetch(base, path)
    data = parse(body)
    check("frame: HTTP 200", status == 200, f"HTTP {status}")
    check("frame: has v, b, poll, f", set(data) >= {"v", "b", "poll", "f"})
    check("frame: v == 1", data.get("v") == 1)
    check("frame: f is 384 lowercase hex chars",
          bool(re.fullmatch(r"[0-9a-f]{384}", str(data.get("f", "")))))
    poll = data.get("poll")
    check("frame: poll is 5-600 s", isinstance(poll, int) and 5 <= poll <= 600, f"poll={poll}")
    check("frame: X-Doobit-Poll header equals body poll", hdrs.get("x-doobit-poll") == str(poll))
    etag = hdrs.get("etag")
    check("frame: ETag header present", bool(etag), str(etag))

    status, hdrs, body, _ = fetch(base, path, {"If-None-Match": etag or ""})
    check("conditional GET: 304 with empty body", status == 304 and body == b"", f"HTTP {status}, {len(body)} bytes")
    check("conditional GET: 304 still carries X-Doobit-Poll", "x-doobit-poll" in hdrs)


def check_errors_and_legacy(base, league):
    status, _, _, _ = fetch(base, "/v1/not-a-league/frame")
    check("unknown league: 404", status == 404, f"HTTP {status}")

    status, _, body, _ = fetch(base, "/v1/leagues")
    check(f"leagues: lists {league}", status == 200 and league in parse(body))

    status, _, _, _ = fetch(base, "/afl/matchup")
    check("legacy /afl/matchup: retired (410 Gone)", status == 410, f"HTTP {status}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base", help="e.g. http://127.0.0.1:8001")
    ap.add_argument("--league", default="afl")
    ap.add_argument("--max-ms", type=float, default=300,
                    help="repeat-request latency ceiling for the cache check")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    print(f"Checking {base}\n")
    try:
        check_state_and_cache(base, args.league, args.max_ms)
        check_frame(base, args.league)
        check_errors_and_legacy(base, args.league)
    except urllib.error.URLError as exc:
        print(f"[FAIL] cannot reach {base}: {exc.reason}")
        return 2

    failed = results.count(False)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
