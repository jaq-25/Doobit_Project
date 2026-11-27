"""AFL via the Squiggle API. All Squiggle quirks live in this file."""
from datetime import datetime

import requests

from core.models import GameState, TeamStyle, LIVE, UPCOMING, FINAL
from data.afl_teams import TEAM_BITMAPS, TEAM_COLOURS, TEAM_NAME_MAPPING, TEAM_OVERLAY_BAND
from providers.base import Provider

URL = "https://api.squiggle.com.au/?q=games;year={year}"
HEADERS = {"User-Agent": "AFL LED Matrix / jackrosemax73@gmail.com"}
BLANK_BITMAP = [["000000"] * 4 for _ in range(8)]
_NAMES_LONGEST_FIRST = sorted(TEAM_NAME_MAPPING, key=len, reverse=True)


def safe_int(val, default=0):
    """Squiggle fields are occasionally null/empty."""
    try:
        return int(val or default)
    except (ValueError, TypeError):
        return default


def clean_team_name(name):
    if not name:
        return None
    lowered = str(name).lower().strip()
    for key in _NAMES_LONGEST_FIRST:
        if key in lowered:
            return TEAM_NAME_MAPPING[key]
    return name


def classify(g):
    """Squiggle pre-fills scores with 0 before kick-off, so scores alone say
    nothing. A game has started once `complete` > 0 or `timestr` is set."""
    complete = safe_int(g.get("complete"))
    started = complete > 0 or bool(str(g.get("timestr") or "").strip())
    if complete == 100:
        return FINAL
    if not started:
        return UPCOMING
    if g.get("hscore") is None or g.get("ascore") is None:
        return None
    return LIVE


def _start_ts(g):
    try:
        return float(g.get("unixtime"))
    except (ValueError, TypeError):
        return None


def to_state(g):
    home = clean_team_name(g.get("hteam") or g.get("home"))
    away = clean_team_name(g.get("ateam") or g.get("away"))
    status = classify(g)
    if not home or not away or home == away or status is None:
        return None
    return GameState(
        league="afl",
        game_id=g.get("id"),
        home=home,
        away=away,
        status=status,
        home_score=safe_int(g.get("hscore")),
        away_score=safe_int(g.get("ascore")),
        progress=safe_int(g.get("complete")) / 100.0,
        start_ts=_start_ts(g),
    )


class AFLProvider(Provider):
    league = "afl"
    display_mode = "diff"

    def fetch_games(self):
        url = URL.format(year=datetime.now().year)
        r = requests.get(url, headers=HEADERS, timeout=8)
        r.raise_for_status()
        states = (to_state(g) for g in r.json().get("games", []))
        return [s for s in states if s is not None]

    def team_style(self, name):
        digit, bg = TEAM_COLOURS.get(name, ("ffffff", "000000"))
        return TeamStyle(TEAM_BITMAPS.get(name, BLANK_BITMAP), digit, bg, TEAM_OVERLAY_BAND.get(name))
