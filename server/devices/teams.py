"""Team list with each team's 4x8 crest, for the website's "show all teams" grid.

The crests live in data/<league>_teams.py (written by tools/png_to_bitmap.py). That module's layout was not
available when this was written, so it is read defensively: any dict of {team name: crest} whose crest holds
32 colours (4 columns x 8 rows, row by row; hex strings, ints or (r, g, b) tuples, flat or nested) is accepted.
If nothing matches, the list is empty and the page says so instead of failing.
"""
import importlib
import re

HEX = re.compile(r"#?([0-9a-fA-F]{6})")
_cache = {}


def _colour(v):
    if v is None or v == "":                   # an empty pixel
        return "000000"
    if isinstance(v, str):
        m = HEX.fullmatch(v.strip())
        return m.group(1).lower() if m else None
    if isinstance(v, bool):
        return None
    if isinstance(v, int) and 0 <= v <= 0xFFFFFF:
        return "%06x" % v
    if isinstance(v, (tuple, list)) and len(v) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in v):
        return "%02x%02x%02x" % tuple(v)
    return None


def _flatten(v):
    c = _colour(v)
    if c is not None:
        return [c]
    if isinstance(v, str):                     # one long hex string of 6-digit colours
        s = v.strip().replace("#", "").replace(" ", "")
        if len(s) % 6 == 0 and re.fullmatch(r"[0-9a-fA-F]*", s):
            return [s[i:i + 6].lower() for i in range(0, len(s), 6)]
        return None
    if isinstance(v, (list, tuple)):
        out = []
        for item in v:
            part = _flatten(item)
            if part is None:
                return None
            out.extend(part)
        return out
    return None


def crest_of(value):
    """32 colours as one 192-char hex string, or None."""
    flat = _flatten(value)
    return "".join(flat) if flat is not None and len(flat) == 32 else None


def _scan(obj):
    found = {}
    for team, value in obj.items():
        crest = crest_of(value) if isinstance(team, str) else None
        if crest:
            found[team] = crest
    return found


def teams_in(module):
    named = getattr(module, "TEAM_BITMAPS", None)       # the real layout: {"Atlanta Hawks": 8 rows x 4 hex colours}
    if isinstance(named, dict):
        found = _scan(named)
        if found:
            return [{"name": t, "crest": c} for t, c in sorted(found.items())]
    best = {}
    for name in dir(module):
        obj = getattr(module, name)
        if not isinstance(obj, dict) or name.startswith("__"):
            continue
        found = {}
        for team, value in obj.items():
            crest = crest_of(value) if isinstance(team, str) else None
            if crest:
                found[team] = crest
        if len(found) > len(best):
            best = found
    return [{"name": t, "crest": c} for t, c in sorted(best.items())]


def for_league(league):
    if league not in _cache:
        try:
            _cache[league] = teams_in(importlib.import_module(f"data.{league}_teams"))
        except Exception:
            _cache[league] = []
    return _cache[league]
