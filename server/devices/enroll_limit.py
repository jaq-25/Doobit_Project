"""Per-IP limit on board enrolment (POST /v2/enroll): at most LIMIT new boards per IP per WINDOW seconds.

Only successful enrolments count, so a bad request costs nothing. The client IP is the connecting address, or
Cloudflare's CF-Connecting-IP when the connection comes from the local tunnel. A direct local connection with no
such header (the deploy script's own checks) is exempt. Counters live in memory (single gunicorn worker) and
reset on restart; the hard cap on unclaimed boards (store.trim_unclaimed, run after each enrolment) is the backstop.
"""
import ipaddress
import time
from collections import deque

from flask import g, jsonify, request

LIMIT = 3
WINDOW = 3600
LOOPBACK = ("127.0.0.1", "::1")
MAX_TRACKED = 5000


def client_ip(remote_addr, cf_header):
    """The address to count, or None for an exempt local caller."""
    if remote_addr in LOOPBACK:
        try:
            return str(ipaddress.ip_address((cf_header or "").strip()))
        except ValueError:
            return None
    return remote_addr or None


class EnrollLimiter:
    def __init__(self, limit=LIMIT, window=WINDOW, clock=time.time):
        self.limit, self.window, self.clock = limit, window, clock
        self.seen = {}

    def _recent(self, ip, now):
        q = self.seen.get(ip)
        if q is None:
            return None
        while q and now - q[0] >= self.window:
            q.popleft()
        if not q:
            del self.seen[ip]
            return None
        return q

    def retry_after(self, ip):
        """0 if this IP may enrol now, else seconds until it may."""
        now = self.clock()
        q = self._recent(ip, now)
        if q is None or len(q) < self.limit:
            return 0
        return max(1, int(q[0] + self.window - now) + 1)

    def record(self, ip):
        now = self.clock()
        if len(self.seen) > MAX_TRACKED:
            for key in list(self.seen):
                self._recent(key, now)
        self.seen.setdefault(ip, deque()).append(now)


def install(bp, limiter=None, get_store=None):
    lim = limiter or EnrollLimiter()

    def _is_enroll():
        return request.method == "POST" and request.path.endswith("/v2/enroll")

    @bp.before_app_request
    def _enroll_before():
        if not _is_enroll():
            return None
        ip = client_ip(request.remote_addr, request.headers.get("CF-Connecting-IP"))
        g.enroll_ip = ip
        wait = lim.retry_after(ip) if ip else 0
        if wait:
            resp = jsonify(error="too many boards registered from this network, try again later")
            resp.status_code = 429
            resp.headers["Retry-After"] = str(wait)
            return resp
        return None

    @bp.after_app_request
    def _enroll_after(resp):
        ip = getattr(g, "enroll_ip", None)
        if resp.status_code in (200, 201) and _is_enroll():
            if ip:
                lim.record(ip)
            if get_store is not None:
                try:
                    get_store().trim_unclaimed()      # hard cap on unclaimed boards
                except Exception:
                    pass                              # housekeeping must never fail an enrolment
        return resp

    return lim
