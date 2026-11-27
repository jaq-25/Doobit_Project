"""The one-time sign-in code: what it is, and how the server draws it on the board.

The board draws nothing itself. After POST /v2/signin the server answers
/v2/frame with this picture for CODE_TTL seconds, so the code format can change
without reflashing a single board.

Layout (matches POLL_PROTOCOL.md): 8 symbols, 4 blocks across x 2 down, each
block 2 pixels wide x 4 tall, read left to right then top to bottom.

The sixth colour is PINK (letter P). It used to be magenta (letter M): a code typed
with an M, or drawn from a code stored before the change, is still understood as pink.
The firmware's Wi-Fi setup password uses the same 8 colours in the same layout.
"""
import hashlib
import re
import secrets

from devices.targets import SimplePoll

SYMBOLS = "RGBYCP"                  # red green blue yellow cyan pink
LENGTH = 8                          # 6**8 = 1.68 million codes (~20.7 bits)
CODE_TTL = 60                       # seconds a code stays valid
CODE_POLL = 5                       # boards poll no faster than this anyway
CODE_BRIGHTNESS = 30                # readable, and under the firmware's ceiling of 45
CODE_RE = re.compile(r"^[RGBYCP]{8}$")
PINK = "ff69b4"                     # light, so it is not mistaken for red or purple (firmware PORTAL_PALETTE matches)
LEGACY = {"M": "P"}                 # a code stored before the change (magenta M) still draws, as pink


class _Colours(dict):
    """Six colours. Looking up the old letter M gives pink, but M is not one of the entries,
    so iterating or reversing the table sees exactly six colours."""

    def __missing__(self, key):
        if key in LEGACY:
            return self[LEGACY[key]]
        raise KeyError(key)


HEX = _Colours({"R": "ff0000", "G": "00ff00", "B": "0000ff", "Y": "ffff00", "C": "00ffff", "P": PINK})


def new_code():
    return "".join(secrets.choice(SYMBOLS) for _ in range(LENGTH))


def normalise(text):
    """What the website sent -> a clean code, or None if it is not shaped like one."""
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"[\s-]", "", text).upper().replace("M", "P")   # old magenta M = pink P
    return cleaned if CODE_RE.fullmatch(cleaned) else None


def render(code):
    """384 hex chars: the 8x8 picture of the code."""
    pixels = []
    for y in range(8):
        for x in range(8):
            block = (y // 4) * 4 + x // 2
            symbol = LEGACY.get(code[block], code[block])
            pixels.append(HEX[symbol])
    return "".join(pixels)


def poll_for(code):
    frame = render(code)
    etag = hashlib.sha1(f"code|{frame}|{CODE_BRIGHTNESS}".encode()).hexdigest()[:12]
    return SimplePoll(frame, CODE_BRIGHTNESS, CODE_POLL, etag)
