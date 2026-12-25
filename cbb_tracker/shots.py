"""Field goal and free throw attempts for college players, beside the points-only box scores (Board volume chart).

data/cbb/shots.csv   game_id, athlete_id, fga, fta   one row per player who played; append-only

New games are written by boxscores.run as it reads them. catch_up() fills recent games that are in player_games.csv but
not here (games processed before this file existed, or a run that died in between). Earlier games were loaded once from
SportsDataverse's ESPN box scores (hoopR-mbb-data, CC BY 4.0), which use the same ESPN ids.
"""

from __future__ import annotations

import csv
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

FIELDS = ["game_id", "athlete_id", "fga", "fta"]
MAX_PER_RUN = 10
LOOKBACK = 14


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append(data_dir: Path, rows: list[dict]) -> int:
    rows = [r for r in rows if str(r.get("played")) == "True" and r.get("fga") not in (None, "")]
    if rows:
        path = data_dir / "shots.csv"
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            for r in rows:
                w.writerow({**r, "fga": int(float(r["fga"])), "fta": int(float(r["fta"] or 0))})
    return len(rows)


def catch_up(data_dir: Path, today: date, summary_rows: Callable[[str], list[dict]]) -> int:
    since = (today - timedelta(days=LOOKBACK)).isoformat()
    have = {r["game_id"] for r in _read(data_dir / "shots.csv")}
    todo = sorted({r["game_id"] for r in _read(data_dir / "player_games.csv") if r["game_date"] >= since} - have, reverse=True)
    n = 0
    for gid in todo[:MAX_PER_RUN]:
        try:
            n += append(data_dir, summary_rows(gid))
        except Exception as e:
            log.warning("cbb shots %s failed: %s", gid, e)
    return n


def load(data_dir: Path) -> dict[tuple[str, str], dict]:
    return {(r["game_id"], r["athlete_id"]): {"fga": float(r["fga"]), "fta": float(r["fta"])} for r in _read(data_dir / "shots.csv")}
