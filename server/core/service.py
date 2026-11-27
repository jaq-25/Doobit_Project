"""Glue: provider -> cached games -> selected game -> frame -> Poll."""
import hashlib
import time
from dataclasses import dataclass

from core.cache import TTLCache
from core.models import GameState
from core.render import build_frame, frame_hex
from core.schedule import poll_seconds

_cache = TTLCache()


@dataclass(frozen=True)
class Poll:
    state: GameState
    pixels: list      # 8x8 hex strings
    frame: str        # 384-char hex
    brightness: int
    poll: int         # seconds until the device should ask again
    etag: str


def current_state(provider, team=None):
    games = _cache.get_or_set(
        f"games:{provider.league}", provider.fetch_games, provider.cache_ttl
    )
    if not games:
        return None
    return provider.select(games, team)


def build_poll(provider, brightness, team=None):
    state = current_state(provider, team)
    if state is None:
        return None
    pixels = build_frame(
        state,
        provider.team_style(state.home),
        provider.team_style(state.away),
        provider.display_mode,
    )
    frame = frame_hex(pixels)
    # ETag covers what the display shows. Not `poll`, which drifts every
    # second before kick-off and would defeat 304s.
    etag = hashlib.sha1(f"{frame}|{brightness}".encode()).hexdigest()[:12]
    return Poll(state, pixels, frame, brightness, poll_seconds(state, time.time()), etag)
