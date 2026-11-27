"""Poll Protocol v2 and the owner website: boards enrol, sign in, and share canvases.
See POLL_PROTOCOL.md and OWNERS_AND_CANVASES.md. app.py only calls init_app(app).

Settings come from the environment, so the same code runs on the Pi and in tests:
  DOOBIT_DB                    database file                           (default ./doobit.db)
  DOOBIT_DEFAULT_TARGET        what a brand-new board shows            (default league:afl)
  DOOBIT_ENROLL_PER_IP_HOUR    enrolments per client per hour          (default 10)
  DOOBIT_ENROLL_PER_HOUR       enrolments in total per hour            (default 300)
  DOOBIT_SIGNIN_PER_IP_HOUR    sign-in code requests per client / hour (default 20)
  DOOBIT_SIGNIN_PER_HOUR       sign-in code requests in total / hour   (default 300)
  DOOBIT_COOKIE_SECURE         1 = session cookie only over HTTPS      (default 1; 0 for plain-http LAN tests)
  DOOBIT_MAX_POLL              longest a v2 board may sleep, seconds   (default 5; see below)

Why DOOBIT_MAX_POLL exists: a board only learns about a change (the owner picked another sport or
canvas) when it next wakes, and it sleeps for whatever its LAST answer said. A finished game asked for
300 s, so switching away from one took up to 5 minutes. v2 boards are therefore never told to sleep
longer than this, whatever the content. 304s are tiny and the upstream feeds are cached, so the cost is
requests, not data. The firmware will not poll faster than 5 s whatever you set. Raise it (say to 15) if
the fleet grows past what the Pi can answer.
"""
import os

from devices import targets
from devices.canvases import Canvases
from devices.owners import Owners
from devices.ratelimit import SlidingWindow
from devices.store import DeviceStore

HOUR = 3600
FALLBACK_TARGET = targets.FALLBACK_TARGET
MAX_POLL_DEFAULT = 5          # seconds; the firmware's own floor is 5
SIGNIN_GAP = 10               # seconds between code requests from one board (the firmware enforces it too)
CODE_FAILS_PER_CLIENT = 5     # wrong codes one client may try per 10 minutes
CODE_FAILS_TOTAL = 30         # wrong codes anyone may try per minute (see OWNERS_AND_CANVASES.md)


def _env_int(name, default):
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


class V2State:
    """Everything the v2 routes and the website share: store, limiters, settings."""

    def __init__(self, store, default_target, per_ip, per_hour,
                 signin_per_ip=20, signin_per_hour=300, cookie_secure=True, max_poll=MAX_POLL_DEFAULT):
        self.store = store
        self.owners = Owners(store)
        self.canvases = Canvases(store)
        self.default_target = default_target
        self.cookie_secure = cookie_secure
        self.max_poll = max_poll
        self._per_ip = SlidingWindow(per_ip, HOUR)
        self._total = SlidingWindow(per_hour, HOUR)
        self._signin_board = SlidingWindow(1, SIGNIN_GAP)
        self._signin_ip = SlidingWindow(signin_per_ip, HOUR)
        self._signin_total = SlidingWindow(signin_per_hour, HOUR)
        self._fail_client = SlidingWindow(CODE_FAILS_PER_CLIENT, 600)
        self._fail_total = SlidingWindow(CODE_FAILS_TOTAL, 60)
        self._redeem = SlidingWindow(30, HOUR)

    @property
    def fallback_target(self):
        """What a board shows when its canvas is gone: the default, if that is a league."""
        return self.default_target if self.default_target.startswith("league:") else FALLBACK_TARGET

    @property
    def no_data_retry(self):
        """How long a board waits after a 503 'no data': short, so it notices a target change quickly."""
        return min(30, max(10, 2 * self.max_poll))

    def enrol_wait(self, client):
        """0 if this client may enrol now, else seconds to wait."""
        return self._per_ip.hit(client) or self._total.hit("*")

    def signin_wait(self, board_id, client):
        """0 if this board may ask for a code now, else seconds to wait."""
        return self._signin_board.hit(board_id) or self._signin_ip.hit(client) or self._signin_total.hit("*")

    def code_try_wait(self, client):
        """0 if this client may try a code now. Only WRONG tries use up the budget."""
        return self._fail_client.wait(client) or self._fail_total.wait("*")

    def code_failed(self, client):
        self._fail_client.hit(client)
        self._fail_total.hit("*")

    def redeem_wait(self, client):
        return self._redeem.hit(client)

    @classmethod
    def from_env(cls):
        target = os.environ.get("DOOBIT_DEFAULT_TARGET", FALLBACK_TARGET)
        if not targets.is_valid(target) or target.startswith("canvas:"):
            print(f"devices: DOOBIT_DEFAULT_TARGET {target!r} is not valid; using {FALLBACK_TARGET}")
            target = FALLBACK_TARGET
        return cls(
            DeviceStore(os.environ.get("DOOBIT_DB", "doobit.db")),
            target,
            _env_int("DOOBIT_ENROLL_PER_IP_HOUR", 10),
            _env_int("DOOBIT_ENROLL_PER_HOUR", 300),
            _env_int("DOOBIT_SIGNIN_PER_IP_HOUR", 20),
            _env_int("DOOBIT_SIGNIN_PER_HOUR", 300),
            os.environ.get("DOOBIT_COOKIE_SECURE", "1") != "0",
            _env_int("DOOBIT_MAX_POLL", MAX_POLL_DEFAULT),
        )


def init_app(app, state=None):
    from devices.api import bp as api_bp
    from devices.routes import bp as v2_bp
    from devices.web import bp as web_bp

    app.extensions["doobit_v2"] = state or V2State.from_env()
    app.register_blueprint(v2_bp, url_prefix="/v2")
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(web_bp, url_prefix="/app")
