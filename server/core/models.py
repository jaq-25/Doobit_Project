"""Provider-neutral data types. Every sport is normalised into these."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

UPCOMING = "upcoming"
LIVE = "live"
FINAL = "final"


@dataclass(frozen=True)
class TeamStyle:
    """How a team looks on the 8x8 matrix."""
    bitmap: list   # 8 rows x 4 hex colours (left or right half of the board)
    digit: str     # score-overlay digit colour when this team leads
    bg: str        # score-overlay background colour when this team leads
    band: Optional[str] = None  # optional accent across the top 3 rows when this team leads


@dataclass(frozen=True)
class GameState:
    """One game, in the same shape for AFL, NBA, or anything else."""
    league: str
    game_id: Optional[int]
    home: str
    away: str
    status: str            # UPCOMING | LIVE | FINAL
    home_score: int
    away_score: int
    progress: float        # 0.0 - 1.0 through the game
    start_ts: Optional[float]  # unix seconds

    @property
    def differential(self) -> int:
        return abs(self.home_score - self.away_score)

    @property
    def leader(self) -> Optional[str]:
        if self.home_score > self.away_score:
            return self.home
        if self.away_score > self.home_score:
            return self.away
        return None
