#!/usr/bin/env python3
"""Proves the refactor changed nothing visible.

Loads your OLD app.py and the NEW modules side by side, then:
  1. compares the team data tables (catches typos from the move)
  2. renders every ordered pair of AFL teams in several game situations
     through both code paths and compares all 64 pixels

    python3 tools/parity_check.py /path/to/old/app.py

Needs the same packages the old app needs (flask, requests).
"""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as new_app                                   # noqa: E402
from core.models import GameState, LIVE, UPCOMING, FINAL  # noqa: E402
from core.render import build_frame                     # noqa: E402
from data import afl_teams as new_data                  # noqa: E402
from providers.afl import AFLProvider                   # noqa: E402

# (status, home_score, away_score, progress)
SCENARIOS = [
    (UPCOMING, 0, 0, 0.0),
    (FINAL, 91, 78, 1.0),
    (LIVE, 50, 43, 0.0),     # home leads by 7, start of game
    (LIVE, 40, 63, 0.55),    # away leads by 23
    (LIVE, 30, 30, 0.30),    # tied
    (LIVE, 200, 20, 0.99),   # margin over 99 (clamped)
    (LIVE, 5, 4, 0.125),     # single-digit margin (leading zero)
]


def load_old(path):
    spec = importlib.util.spec_from_file_location("old_app", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def old_state(home, away, status, hs, as_, progress):
    return {
        "game_id": 1, "home_team": home, "away_team": away,
        "is_live": status == LIVE, "is_finished": status == FINAL,
        "progress": progress, "home_score": hs, "away_score": as_,
        "differential": abs(hs - as_),
        "leading_team": home if hs > as_ else away if as_ > hs else None,
    }


def norm(pixels):
    return [[px.lower() for px in row] for row in pixels]   # "00FF00" == "00ff00"


def check_data(old):
    ok = True
    for name in ("TEAM_BITMAPS", "TEAM_NAME_MAPPING", "TEAM_COLOURS"):
        same = getattr(old, name) == getattr(new_data, name)
        print(f"[{'PASS' if same else 'FAIL'}] data table identical: {name}")
        ok = ok and same
    return ok


def check_render(old):
    provider = AFLProvider()
    holder = {}
    old.load_cache = lambda path: None
    old.write_cache = lambda path, state: None
    old.fetch_state = lambda: holder["state"]
    client = old.app.test_client()

    teams = sorted(new_data.TEAM_BITMAPS)
    total, bad = 0, []
    for home in teams:
        for away in teams:
            if home == away:
                continue
            for status, hs, as_, progress in SCENARIOS:
                holder["state"] = old_state(home, away, status, hs, as_, progress)
                old_json = client.get("/afl/matchup").get_json()

                game = GameState("afl", 1, home, away, status, hs, as_, progress, None)
                pixels = build_frame(game, provider.team_style(home),
                                     provider.team_style(away), provider.display_mode)
                total += 1
                same = (norm(old_json["pixels"]) == norm(pixels)
                        and old_json["brightness"] == new_app.BRIGHTNESS)
                if not same:
                    bad.append((home, away, status, hs, as_))

    print(f"[{'PASS' if not bad else 'FAIL'}] rendering identical in {total - len(bad)}/{total} cases")
    for case in bad[:5]:
        print("       mismatch:", case)
    return not bad


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    old = load_old(sys.argv[1])
    ok = check_data(old)
    ok = check_render(old) and ok
    print("\nPARITY OK" if ok else "\nPARITY BROKEN")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
