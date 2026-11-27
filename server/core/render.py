"""Turns a GameState + two TeamStyles into an 8x8 frame of hex colours.

Nothing in here knows about AFL, NBA, or any API. Sports differ only in
which overlay mode they ask for (see OVERLAYS).
"""
from core.models import LIVE

SIZE = 8
CREST_COLS = 4
BLANK = "000000"
TIED = ("00ff00", "000000", None)  # digit, bg, band when the game is tied (green on black)
BAND_ROWS = 3

DIGIT_FONT = {
    "0": ["0110", "1001", "1001", "1001", "1001", "0110"],
    "1": ["0010", "0110", "0010", "0010", "0010", "0111"],
    "2": ["0110", "1001", "0001", "0010", "0100", "1111"],
    "3": ["1110", "0001", "0110", "0001", "0001", "1110"],
    "4": ["0010", "0110", "1010", "1111", "0010", "0010"],
    "5": ["1111", "1000", "1110", "0001", "0001", "1110"],
    "6": ["0110", "1000", "1110", "1001", "1001", "0110"],
    "7": ["1111", "0001", "0010", "0010", "0100", "0100"],
    "8": ["0110", "1001", "0110", "1001", "1001", "0110"],
    "9": ["0110", "1001", "1001", "0111", "0001", "0001"],
}


# ---------- gamma ----------

def _gamma_channel(ch, gamma):
    if ch == 0 or ch == 255:
        return ch
    return int(pow(ch / 255.0, gamma) * 255)


def gamma_hex(hex_str, gamma=0.60):
    """Lift dark colours so they stay visible on WS2812s at low brightness."""
    n = int(hex_str, 16)
    r = _gamma_channel((n >> 16) & 0xFF, gamma)
    g = _gamma_channel((n >> 8) & 0xFF, gamma)
    b = _gamma_channel(n & 0xFF, gamma)
    return f"{r:02x}{g:02x}{b:02x}"


def gamma_frame(pixels):
    """Applied once, to the finished frame (crests, overlay and progress bar alike)."""
    return [[gamma_hex(px) for px in row] for row in pixels]


# ---------- layers ----------

def _blank_frame():
    return [[BLANK] * SIZE for _ in range(SIZE)]


def _draw_crests(pixels, home_style, away_style):
    for r in range(SIZE):
        for c in range(CREST_COLS):
            pixels[r][c] = home_style.bitmap[r][c]
            pixels[r][c + CREST_COLS] = away_style.bitmap[r][c]


def _draw_digit(pixels, digit, col_offset, colour):
    for r, row in enumerate(DIGIT_FONT[digit]):
        for c, val in enumerate(row):
            if val == "1":
                pixels[r][col_offset + c] = colour


def _leader_colours(state, home_style, away_style):
    if state.leader == state.home:
        return home_style.digit, home_style.bg, home_style.band
    if state.leader == state.away:
        return away_style.digit, away_style.bg, away_style.band
    return TIED


def _draw_progress(pixels, progress):
    lit = max(0, min(SIZE, int(progress * SIZE)))
    pixels[SIZE - 1] = ["00ff00"] * lit + [BLANK] * (SIZE - lit)


# ---------- overlay modes (one per scoring style) ----------

def _overlay_diff(pixels, state, home_style, away_style):
    """Two-digit points margin, coloured for the leading team (AFL)."""
    digit, bg, band = _leader_colours(state, home_style, away_style)
    for r in range(SIZE - 1):
        for c in range(SIZE):
            pixels[r][c] = bg
    if band:
        for r in range(BAND_ROWS):
            for c in range(SIZE):
                pixels[r][c] = band
    tens, ones = str(min(state.differential, 99)).zfill(2)
    _draw_digit(pixels, tens, 0, digit)
    _draw_digit(pixels, ones, CREST_COLS, digit)


OVERLAYS = {"diff": _overlay_diff}


# ---------- public ----------

def build_frame(state, home_style, away_style, mode):
    pixels = _blank_frame()
    _draw_crests(pixels, home_style, away_style)
    if state.status == LIVE:
        OVERLAYS[mode](pixels, state, home_style, away_style)
        _draw_progress(pixels, state.progress)
    return gamma_frame(pixels)


def frame_hex(pixels):
    """Row-major, 64 pixels x 6 hex chars = 384 chars."""
    return "".join(px.lower() for row in pixels for px in row)
