"""Team box scores for finished Power 4 games, summed from ESPN's player box scores.

data/cbb/team_games.csv   one row per team per finished game (append-only)
data/cbb/team_state.json  {"done": [game ids], "tries": {game id: failed attempts}}

Why a second file: player_games.csv stays points-only, so nothing there is reset. The counting stats (shots, free
throws, rebounds, turnovers) come from the same ESPN game-summary call; this module fetches it again for each finished
game in games.json that has no team row yet. That is also the one-off backfill: up to MAX_PER_RUN games per run.

Caveat: team totals are the sum of players, so ESPN's separate "team turnovers" line is not included and turnovers can
read slightly low. Minutes are summed too (200 = a 40-minute game with no overtime), which lets pace be put per 40.
"""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path
from typing import Any, Callable

from nba_tracker.boxscores import parse_summary as _nba_parse_summary
from nba_tracker.http import get_json

from . import espn

log = logging.getLogger(__name__)

MAX_PER_RUN = 40          # summaries fetched per run (the 15-minute schedule works through the backlog in a few hours)
MAX_TRIES = 3             # a game ESPN keeps failing on is given up on rather than retried forever
SUM = ["pts", "min", "fgm", "fga", "fg3m", "fg3a", "fta", "oreb", "dreb", "reb", "ast", "stl", "blk", "tov"]
FIELDS = ["game_id", "game_date", "start_utc", "team_id", "team", "opp", "home_away", *SUM, "players"]


def _load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def game_dict(gid: str, g: dict) -> dict:
    """Rebuild the scoreboard-style game row the parser needs from a games.json entry."""
    return {"game_id": gid, "game_date": g.get("date"), "start_utc": g.get("start"),
            "home": {"team_id": g.get("home_id"), "abbr": g.get("home")},
            "away": {"team_id": g.get("away_id"), "abbr": g.get("away")}}


def team_rows(summary: dict, game: dict) -> list[dict]:
    """One row per team: counting stats summed over the players who played. [] when ESPN gave no shot data."""
    teams: dict[str, dict] = {}
    for r in _nba_parse_summary(summary, game):
        if r.get("played") is not True:
            continue
        t = teams.setdefault(str(r["team_id"]), {"game_id": r["game_id"], "game_date": r.get("game_date"),
                                                 "start_utc": r.get("start_utc"), "team_id": r["team_id"], "team": r["team"],
                                                 "opp": r["opp"], "home_away": r["home_away"], "players": 0,
                                                 **{k: 0.0 for k in SUM}, "_seen": set()})
        t["players"] += 1
        for k in SUM:
            v = r.get(k)
            if v is not None:
                t[k] += float(v)
                t["_seen"].add(k)
    out = []
    for t in teams.values():
        seen = t.pop("_seen")
        if not {"fga", "fta", "tov", "oreb", "min"} <= seen:       # a stat ESPN never sent would silently read as 0
            continue
        out.append({k: (int(v) if isinstance(v, float) and v == int(v) else v) for k, v in t.items()})
    return out if len(out) == 2 else []


def run(data_dir: Path, fetch: Callable | None = None, budget: int = MAX_PER_RUN) -> dict:
    fetch = fetch or (lambda gid: get_json(f"{espn.SITE}/summary", {"event": gid})[0])
    state_path, csv_path = data_dir / "team_state.json", data_dir / "team_games.csv"
    state = _load(state_path, {})
    done, tries = set(state.get("done", [])), dict(state.get("tries", {}))
    games = _load(data_dir / "games.json", {})
    todo = sorted((gid for gid, g in games.items() if g.get("final") and gid not in done and tries.get(gid, 0) < MAX_TRIES),
                  key=lambda gid: str(games[gid].get("start")))
    rows, ok, bad, errors = [], [], [], []
    for gid in todo[:budget]:
        try:
            tr = team_rows(fetch(gid), game_dict(gid, games[gid]))
        except Exception as e:
            errors.append(f"{gid}: {type(e).__name__}: {e}"[:200])
            tries[gid] = tries.get(gid, 0) + 1
            continue
        if not tr:
            tries[gid] = tries.get(gid, 0) + 1
            bad.append(gid)
            continue
        rows.extend(tr)
        ok.append(gid)
    if rows:
        new = not csv_path.exists()
        with csv_path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(rows)
    if ok or tries != state.get("tries", {}):
        state_path.write_text(json.dumps({"done": sorted(done | set(ok)), "tries": tries}, indent=0), encoding="utf-8")
    log.info("cbb team stats    %d new games, %d unparsed, %d still queued", len(ok), len(bad), max(0, len(todo) - budget))
    return {"new_games": len(ok), "unparsed": bad[:10], "queued": len(todo), "errors": errors[:5]}
