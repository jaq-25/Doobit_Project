"""The contract every sport implements.

To add a league: subclass Provider, fill in three things, register it.
  1. fetch_games()  -> list[GameState]   (talk to the API, normalise)
  2. team_style()   -> TeamStyle         (crest + overlay colours)
  3. display_mode   -> key into core.render.OVERLAYS
"""
from abc import ABC, abstractmethod

from core.models import LIVE, UPCOMING, FINAL

LIVE_TTL = 15
IDLE_TTL = 60
_INF = float("inf")


class Provider(ABC):
    league = ""
    display_mode = "diff"

    @abstractmethod
    def fetch_games(self):
        """Return a list of GameState. Raise on failure (stale cache is served)."""

    @abstractmethod
    def team_style(self, name):
        """Return a TeamStyle for a team name this provider produced."""

    def cache_ttl(self, games):
        """Seconds the upstream result may be reused."""
        if any(g.status == LIVE for g in games):
            return LIVE_TTL
        return IDLE_TTL

    def select(self, games, team=None):
        """Live first, else next upcoming, else most recent final."""
        pool = [g for g in games if team is None or team in (g.home, g.away)]

        live = [g for g in pool if g.status == LIVE]
        if live:
            return live[0]

        upcoming = [g for g in pool if g.status == UPCOMING]
        if upcoming:
            return min(upcoming, key=lambda g: g.start_ts or _INF)

        final = [g for g in pool if g.status == FINAL]
        if final:
            return max(final, key=lambda g: g.start_ts or 0)
        return None
