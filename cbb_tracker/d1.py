"""Team box scores for the rest of Division I, so a team's shooting, rebounding and so on can be ranked nationally.

team_games.csv covers games with a Power 4 team. This module adds every other finished Division I game, from the same free ESPN feeds
(scoreboard, then one game summary each). No odds requests.

data/cbb/d1_games.csv    one row per team per game, keyed by ESPN team id (abbreviations repeat across Division I)
data/cbb/d1_teams.json   {ESPN team id: {abbr, name, loc}} for every team seen on those scoreboards
data/cbb/d1_state.json   {"days": [fully collected days], "tries": {game id: failed attempts}}

A day is closed once every game on it is saved or given up on, so a missed run catches up by itself.
"""

from __future__ import annotations

import csv
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from nba_tracker.http import get_json

from . import boxscores, espn, teamstats

log = logging.getLogger(__name__)
MAX_PER_RUN = 150         # a busy Saturday has about 110 of these; the rest waits for the next run
MAX_DAYS = 4              # older scoreboard days looked at per run when catching up
MAX_TRIES = 3
FIELDS = ["game_id", "game_date", "start_utc", "team_id", "team", "opp", "home_away", "pts", "min", "fgm", "fga", "fg3m", "fg3a", "fta", "oreb", "dreb", "tov"]


def run(data_dir: Path, today: date, get_day: Callable[[date], list[dict]], fetch: Callable | None = None, budget: int = MAX_PER_RUN, max_days: int = MAX_DAYS) -> dict:
    fetch = fetch or (lambda gid: get_json(f"{espn.SITE}/summary", {"event": gid})[0])
    path, state_path = data_dir / "d1_games.csv", data_dir / "d1_state.json"
    state = teamstats._load(state_path, {})
    days, tries = set(state.get("days", [])), dict(state.get("tries", {}))
    have = teamstats._game_ids(path)
    yday = today - timedelta(days=1)
    open_days = [d for i in range((yday - boxscores.SEASON_START).days) if (d := boxscores.SEASON_START + timedelta(days=i)).isoformat() not in days][:max_days] + [yday, today]
    rows, new, left = [], 0, 0
    names = teamstats._load(data_dir / "d1_teams.json", {})
    for d in open_days:
        every = get_day(d)
        for g in every:
            for s in ("home", "away"):
                t = g.get(s) or {}
                if t.get("team_id"):
                    names[str(t["team_id"])] = {"abbr": t.get("abbr"), "name": t.get("name"), "loc": t.get("loc")}
        games = [g for g in every if not g.get("p4")]
        todo = [g for g in games if g.get("completed") and g["game_id"] not in have and tries.get(g["game_id"], 0) < MAX_TRIES]
        batch = todo[:max(0, budget - new)]

        def one(g):
            try:
                return teamstats.team_rows(fetch(g["game_id"]), {**g, "game_date": g.get("game_date") or g.get("date")})
            except Exception as e:
                log.warning("d1 game %s failed: %s", g["game_id"], e)
                return []
        with ThreadPoolExecutor(4) as ex:
            for g, rs in zip(batch, ex.map(one, batch)):
                new += 1
                if rs:
                    rows += rs
                    have.add(g["game_id"])
                else:
                    tries[g["game_id"]] = tries.get(g["game_id"], 0) + 1
        waiting = sum(1 for g in todo if g["game_id"] not in have and tries.get(g["game_id"], 0) < MAX_TRIES)
        left += waiting
        unfinished = any(not g.get("completed") for g in games) and d >= today - timedelta(days=boxscores.SETTLE_DAYS)
        if d < today and not waiting and not unfinished:
            days.add(d.isoformat())
    teamstats._append(path, FIELDS, rows)
    (data_dir / "d1_teams.json").write_text(json.dumps(dict(sorted(names.items())), indent=0), encoding="utf-8")
    state_path.write_text(json.dumps({"days": sorted(days), "tries": tries}, indent=0), encoding="utf-8")
    return {"new_games": len(rows) // 2, "queued": left}
