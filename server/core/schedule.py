"""How long a device should wait before asking again.

The server decides, not the firmware, so a quiet league costs almost nothing
and a live game stays snappy. Tune the constants here.
"""
from core.models import LIVE, FINAL

LIVE_POLL = 15
FINAL_POLL = 300
UPCOMING_MIN = 30
UPCOMING_MAX = 300


def poll_seconds(state, now):
    if state.status == LIVE:
        return LIVE_POLL
    if state.status == FINAL:
        return FINAL_POLL
    return _upcoming_poll(state, now)


def _upcoming_poll(state, now):
    """Poll more often as kick-off approaches (a quarter of the time left)."""
    if state.start_ts is None:
        return UPCOMING_MAX
    secs_left = state.start_ts - now
    return int(max(UPCOMING_MIN, min(UPCOMING_MAX, secs_left / 4)))
