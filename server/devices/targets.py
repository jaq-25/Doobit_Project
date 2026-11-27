"""What a device shows is its `target`, a string kept on the server.

    league:afl                      a league's featured game
    league:nba:Dallas Mavericks     one team's game
    canvas:<id>                     a shared 8x8 design (devices/canvases.py)

To add a kind, write a resolver (arg, brightness, ctx) -> poll-or-None and a
validator (arg) -> bool, then list both in KINDS. Nothing else changes.
`ctx` is the per-request Context below; league resolvers ignore it.
"""
import hashlib
import re
from dataclasses import dataclass
from typing import Any, Optional

from core.service import build_poll
from providers.registry import get_provider

CANVAS_POLL = 10                       # seconds: a partner's edit appears within about this long
CANVAS_ID_RE = re.compile(r"^[a-z2-7]{10}$")
FALLBACK_TARGET = "league:afl"


@dataclass(frozen=True)
class SimplePoll:
    """The four things /v2/frame needs. core.service.Poll has these too."""
    frame: str
    brightness: int
    poll: int
    etag: str


@dataclass
class Context:
    """Per-request extras for resolvers that need the database."""
    device: Any = None                 # devices.store.Device
    canvases: Any = None               # devices.canvases.Canvases
    fallback: str = FALLBACK_TARGET    # shown when a canvas is gone or no longer shared


def _league_resolve(arg, brightness, ctx=None):
    league, _, team = arg.partition(":")
    provider = get_provider(league)
    if provider is None:
        return None
    return build_poll(provider, brightness, team or None)


def _league_valid(arg):
    return get_provider(arg.partition(":")[0]) is not None


def _canvas_resolve(arg, brightness, ctx=None):
    """The canvas, if this device's OWNER still has access to it; otherwise the
    fallback league, so a board never goes dark just because a share ended."""
    if ctx is not None and ctx.device is not None and ctx.canvases is not None:
        poll = ctx.canvases.poll_for(arg, ctx.device.owner_id, brightness)
        if poll is not None:
            return poll
    fallback = (ctx.fallback if ctx is not None else FALLBACK_TARGET)
    kind, _, rest = fallback.partition(":")
    if kind != "league":
        rest = FALLBACK_TARGET.partition(":")[2]
    return _league_resolve(rest, brightness)


def _canvas_valid(arg):
    return CANVAS_ID_RE.fullmatch(arg) is not None


KINDS = {
    "league": (_league_resolve, _league_valid),
    "canvas": (_canvas_resolve, _canvas_valid),
}


def frame_etag(frame, brightness):
    return hashlib.sha1(f"{frame}|{brightness}".encode()).hexdigest()[:12]


def resolve(target, brightness, ctx=None):
    """The poll for this target, or None (unknown kind, or nothing to show)."""
    kind, _, arg = target.partition(":")
    entry = KINDS.get(kind)
    if entry is None:
        return None
    return entry[0](arg, brightness, ctx)


def is_valid(target):
    kind, _, arg = target.partition(":")
    entry = KINDS.get(kind)
    return entry is not None and entry[1](arg)
