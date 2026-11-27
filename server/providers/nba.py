"""NBA via ESPN's public scoreboard JSON. All ESPN quirks live in this file.

The endpoint is unofficial (no key, no uptime promise), so everything that
touches its shape is in to_state(); if ESPN changes, only this file needs fixing.
"""
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from core.models import GameState, TeamStyle, LIVE, UPCOMING, FINAL
from data.nba_teams import TEAM_BITMAPS, TEAM_COLOURS, TEAM_NICKNAMES
from providers.base import Provider, IDLE_TTL, LIVE_TTL

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
DAYS_BACK = 3        # how far back to look for the most recent final
DAYS_AHEAD = 14      # how far ahead to look for the next game (offseason)
GAME_DAY_TZ = ZoneInfo("America/New_York")   # ESPN groups games by US Eastern date
SOON = 12 * 3600     # a game starting within this long keeps the normal refresh rate
QUIET_TTL = 300      # nothing live or soon (offseason): check ESPN every five minutes
# No custom User-Agent on purpose: ESPN's firewall answers 403 to a made-up one (seen on the Pi,
# 2026-10-25) but serves the default python-requests one. Do not add headers here without testing from the Pi.
BLANK_BITMAP = [["000000"] * 4 for _ in range(8)]

PERIOD_SECONDS = 12 * 60
REGULATION_PERIODS = 4

_STATE_MAP = {"pre": UPCOMING, "in": LIVE, "post": FINAL}


def safe_int(val, default=0):
    try:
        return int(val or default)
    except (ValueError, TypeError):
        return default


def clean_team_name(team):
    """`team` is ESPN's team object. Prefer the full displayName."""
    if not team:
        return None
    display = (team.get("displayName") or "").strip()
    if display in TEAM_BITMAPS:
        return display
    lowered = display.lower()
    for key, full in TEAM_NICKNAMES.items():
        if lowered.endswith(key):
            return full
    return display or None


def clock_seconds(display_clock):
    """ESPN sends '5:32' normally and '45.3' (seconds) in the last minute."""
    text = str(display_clock or "").strip()
    try:
        if ":" in text:
            minutes, seconds = text.split(":", 1)
            return int(minutes) * 60 + float(seconds)
        return float(text)
    except ValueError:
        return 0.0


def progress_of(period, display_clock):
    """0..1 through regulation. Overtime holds the bar full."""
    period = max(period, 1)
    if period > REGULATION_PERIODS:
        return 1.0
    left = min(max(clock_seconds(display_clock), 0.0), PERIOD_SECONDS)
    elapsed = (period - 1) * PERIOD_SECONDS + (PERIOD_SECONDS - left)
    return min(elapsed / (REGULATION_PERIODS * PERIOD_SECONDS), 1.0)


def _start_ts(event):
    try:
        text = str(event.get("date")).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, TypeError):
        return None


def to_state(event):
    try:
        comp = event["competitions"][0]
        sides = {c["homeAway"]: c for c in comp["competitors"]}
        home = clean_team_name(sides["home"].get("team"))
        away = clean_team_name(sides["away"].get("team"))
        status = event["status"]
        state = _STATE_MAP.get(status["type"]["state"])
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    if not home or not away or home == away or state is None:
        return None

    if state == UPCOMING:
        progress = 0.0
    elif state == FINAL:
        progress = 1.0
    else:
        progress = progress_of(safe_int(status.get("period")), status.get("displayClock"))

    return GameState(
        league="nba",
        game_id=safe_int(event.get("id"), None) if event.get("id") else None,
        home=home,
        away=away,
        status=state,
        home_score=safe_int(sides["home"].get("score")),
        away_score=safe_int(sides["away"].get("score")),
        progress=progress,
        start_ts=_start_ts(event),
    )


def _game_day(now=None):
    """Today's date on ESPN's calendar (US Eastern)."""
    return (now or datetime.now(GAME_DAY_TZ)).astimezone(GAME_DAY_TZ).date()


class NBAProvider(Provider):
    league = "nba"
    display_mode = "diff"

    def _events(self, day=None):
        """One day of ESPN events. day=None asks for ESPN's own idea of today.
        (ESPN rejects date *ranges* at the moment, so we ask for single days.)"""
        params = {"dates": day.strftime("%Y%m%d")} if day else {}
        r = requests.get(URL, params=params, timeout=8)
        r.raise_for_status()
        return r.json().get("events", [])

    def fetch_games(self):
        """Today plus yesterday always; then walk further out only if we still lack
        a recent final or a next game. In season that is 2-3 requests per refresh."""
        seen, games = set(), []

        def add(events):
            for event in events:
                state = to_state(event)
                if state is None or (state.game_id is not None and state.game_id in seen):
                    continue
                seen.add(state.game_id)
                games.append(state)

        today = _game_day()
        add(self._events(None))           # a failure here is a real failure: serve stale cache
        problem = None
        try:
            add(self._events(today - timedelta(days=1)))
            for back in range(2, DAYS_BACK + 1):
                if any(g.status == FINAL for g in games):
                    break
                add(self._events(today - timedelta(days=back)))
            for ahead in range(1, DAYS_AHEAD + 1):
                if any(g.status in (LIVE, UPCOMING) for g in games):
                    break
                add(self._events(today + timedelta(days=ahead)))
        except requests.RequestException as exc:   # extra days are best-effort
            problem = exc
        if not games and problem is not None:
            raise problem
        return games

    def cache_ttl(self, games):
        if any(g.status == LIVE for g in games):
            return LIVE_TTL
        now = time.time()
        if any(g.status == UPCOMING and g.start_ts and g.start_ts - now < SOON for g in games):
            return IDLE_TTL
        return QUIET_TTL

    def team_style(self, name):
        digit, bg = TEAM_COLOURS.get(name, ("ffffff", "000000"))
        return TeamStyle(TEAM_BITMAPS.get(name, BLANK_BITMAP), digit, bg)
