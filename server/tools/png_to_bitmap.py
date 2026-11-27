#!/usr/bin/env python3
"""Read 4x8 pixel-art crests from PNGs and print Python data for data/<league>_teams.py.

Each PNG is a 4-column x 8-row grid scaled up (with or without grid lines).
We sample the middle of every cell so lines and anti-aliasing never matter.

  python3 tools/png_to_bitmap.py <folder> [--sheet out.png]

Edit FILE_TO_TEAM below as teams are added.
"""
import argparse
import collections
import os
import sys

from PIL import Image

COLS, ROWS = 4, 8

# png filename (no extension) -> official team name, exactly as the provider emits it
FILE_TO_TEAM = {
    "AH": "Atlanta Hawks",
    "BC": "Boston Celtics",
    "BN": "Brooklyn Nets",
    "CB": "Chicago Bulls",
    "CC": "Cleveland Cavaliers",
    "CH": "Charlotte Hornets",
    "DM": "Dallas Mavericks",
    "DN": "Denver Nuggets",
    "DP": "Detroit Pistons",
    "GSW": "Golden State Warriors",
    "HR": "Houston Rockets",
    "IP": "Indiana Pacers",
    "LAC": "LA Clippers",                 # ESPN's spelling
    "LAL": "Los Angeles Lakers",
    "MB": "Milwaukee Bucks",
    "MG": "Memphis Grizzlies",
    "MH": "Miami Heat",
    "MT": "Minnesota Timberwolves",
    "NOP": "New Orleans Pelicans",
    "NY": "New York Knicks",
    "OKC": "Oklahoma City Thunder",
    "OM": "Orlando Magic",
    "PS": "Phoenix Suns",
    "PSS": "Philadelphia 76ers",
    "PT": "Portland Trail Blazers",
    "SAS": "San Antonio Spurs",
    "SK": "Sacramento Kings",
    "TR": "Toronto Raptors",
    "UJ": "Utah Jazz",
    "WW": "Washington Wizards",
}


def sample_cell(img, col, row):
    """Median colour of the central 40% of one cell."""
    w, h = img.size
    cw, ch = w / COLS, h / ROWS
    x0, x1 = int((col + 0.3) * cw), int((col + 0.7) * cw)
    y0, y1 = int((row + 0.3) * ch), int((row + 0.7) * ch)
    px = [img.getpixel((x, y)) for x in range(x0, max(x1, x0 + 1)) for y in range(y0, max(y1, y0 + 1))]
    return tuple(sorted(p[i] for p in px)[len(px) // 2] for i in range(3))


def read_bitmap(path):
    img = Image.open(path).convert("RGBA")
    flat = Image.new("RGBA", img.size, (0, 0, 0, 255))  # transparent cells become LED-off
    flat.alpha_composite(img)
    rgb = flat.convert("RGB")
    return [["%02x%02x%02x" % sample_cell(rgb, c, r) for c in range(COLS)] for r in range(ROWS)]


def luminance(hex6):
    r, g, b = (int(hex6[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def propose_colours(bitmap):
    """Overlay colours when this team leads: background = most common crest colour,
    digit = most common colour that contrasts with it (else white or black)."""
    counts = collections.Counter(px for row in bitmap for px in row)
    ranked = [c for c, _ in counts.most_common()]
    bg = ranked[0]
    for c in ranked[1:]:
        if contrast(bg, c) >= 3.0:
            return c, bg
    return ("ffffff" if luminance(bg) < 0.4 else "000000"), bg


def contact_sheet(bitmaps, out, scale=24):
    names = list(bitmaps)
    per_row = 5
    pad = 10
    cw, ch = COLS * scale + pad, ROWS * scale + pad + 16
    rows = (len(names) + per_row - 1) // per_row
    sheet = Image.new("RGB", (per_row * cw + pad, rows * ch + pad), (40, 40, 40))
    for i, name in enumerate(names):
        ox, oy = pad + (i % per_row) * cw, pad + (i // per_row) * ch
        for r, row in enumerate(bitmaps[name]):
            for c, hx in enumerate(row):
                colour = tuple(int(hx[k:k + 2], 16) for k in (0, 2, 4))
                for dy in range(scale - 2):
                    for dx in range(scale - 2):
                        sheet.putpixel((ox + c * scale + dx, oy + r * scale + dy), colour)
    sheet.save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--sheet")
    args = ap.parse_args()

    bitmaps = {}
    for fname in sorted(os.listdir(args.folder)):
        stem, ext = os.path.splitext(fname)
        if ext.lower() != ".png" or stem not in FILE_TO_TEAM:
            if ext.lower() == ".png":
                print("skipping %s (not in FILE_TO_TEAM)" % fname, file=sys.stderr)
            continue
        bitmaps[FILE_TO_TEAM[stem]] = read_bitmap(os.path.join(args.folder, fname))

    print("TEAM_BITMAPS = {")
    for name in sorted(bitmaps):
        print('    "%s": [' % name)
        rows = ['        [%s]' % ", ".join('"%s"' % px for px in row) for row in bitmaps[name]]
        print(",\n".join(rows))
        print("    ],")
    print("}\n\nTEAM_COLOURS = {  # (digit, background) when this team leads")
    for name in sorted(bitmaps):
        digit, bg = propose_colours(bitmaps[name])
        print('    "%s": ("%s", "%s"),' % (name, digit, bg))
    print("}")
    if args.sheet:
        contact_sheet({n: bitmaps[n] for n in sorted(bitmaps)}, args.sheet)


if __name__ == "__main__":
    main()
