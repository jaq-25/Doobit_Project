"""What a board with no owner shows: the Doobit "sign in" picture (an arrow going into a bracket).

It replaces the old default (a live AFL game) for boards nobody has claimed yet, hinting that the board can be
signed into on the website and customised. While a board is showing its one-time sign-in code, the code wins.
"""
ROWS = (
    "....PPPP",
    "...WP..P",
    "....W..P",
    "WWWWWW.P",
    "....W..P",
    "...W...P",
    "....P..P",
    "....PPPP",
)
COLOURS = {".": "000000", "P": "8c00ff", "W": "ffffff"}   # off, purple, white
FRAME = "".join(COLOURS[c] for row in ROWS for c in row)  # 384 hex chars, row-major like every poll frame
BRIGHTNESS = 15
POLL = 10
