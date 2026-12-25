"""Rebound chances and potential assists per player-game (NBA player tracking), for the Board's volume chart.

Source: SportsDataverse's public copy of NBA.com's stats feed on GitHub (CC BY 4.0; credit is shown in the app footer).
stats.nba.com itself blocks cloud servers, so it is never called. The copy is refreshed once a morning and has been
running about a day behind, so a player's newest game can be blank until the next refresh.

data/tracking/reb_chances.csv    game_id, athlete_id, value   (ESPN ids; append-only)
data/tracking/potential_ast.csv  same columns
data/tracking/nba_games.json     NBA game id -> "date|away|home" for the season (used to find a game's file)
data/tracking/state.json         finished NBA games, and each player's last seen passing totals

Rebound chances are published per game. Potential assists are published only as season totals, so a game's number is
today's total minus the last one seen. It is saved only when the player's games went up by exactly one and his assists
went up by exactly what the box score says for that game; otherwise it stays blank. A blank is never filled by a guess.
"""

from __future__ import annotations

import csv
import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from .build import norm_name
from .http import get_json

log = logging.getLogger(__name__)

BASE = "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/main/nba_stats/json"
SEASON = 2027                         # the source names a season by its ending year
EVERY = timedelta(hours=1)            # how often the source is checked
MAX_GAMES = 20                        # game files read per run
GIVE_UP_DAYS = 10                     # stop asking for a game's file after this long
FIELDS = ["game_id", "athlete_id", "value"]
NBA_ABBR = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}   # ESPN -> NBA
FOLDER = "tracking"


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _append(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)


def nba_abbr(espn: str) -> str:
    return NBA_ABBR.get(espn, espn)


def parse_schedule(raw: dict) -> dict[str, str]:
    out = {}
    for day in raw["leagueSchedule"]["gameDates"]:
        for g in day["games"]:
            a, h = g["awayTeam"].get("teamTricode"), g["homeTeam"].get("teamTricode")
            if a and h:
                out[str(g["gameId"])] = f"{g['gameDateEst'][:10]}|{a}|{h}"
    return out


def games_in_box(box: list[dict]) -> dict[str, dict]:
    """ESPN game id -> {key: "date|away|home" in NBA codes, players: {normalized name: athlete id}, date}."""
    out: dict[str, dict] = {}
    for r in box:
        g = out.setdefault(r["game_id"], {"date": r["game_date"], "players": {}})
        home, away = (r["team"], r["opp"]) if r["home_away"] == "home" else (r["opp"], r["team"])
        g["key"] = f"{r['game_date']}|{nba_abbr(away)}|{nba_abbr(home)}"
        if r["played"] == "True":
            g["players"][norm_name(r["player"])] = r["athlete_id"]
    return out


def parse_rebounds(raw: dict, gid: str, players: dict[str, str]) -> list[dict]:
    """Rows for one game; [] when the file has no tracking (a few games come through as all zeros)."""
    b = raw["boxScorePlayerTrack"]
    ps = [p for side in ("homeTeam", "awayTeam") for p in (b.get(side) or {}).get("players") or []]
    vals = {norm_name(f"{p['firstName']} {p['familyName']}"): (p.get("statistics") or {}).get("reboundChancesTotal") for p in ps}
    if not any(vals.values()):
        return []
    return [{"game_id": gid, "athlete_id": aid, "value": int(vals[n])} for n, aid in players.items() if vals.get(n) is not None]


def update_rebounds(folder: Path, box: list[dict], state: dict, today: date, fetch: Callable) -> int:
    games = games_in_box(box)
    done = set(state.get("reb_done", []))
    oldest = (today - timedelta(days=GIVE_UP_DAYS)).isoformat()
    todo = sorted((g["date"], gid) for gid, g in games.items() if gid not in done and g["date"] >= oldest)[:MAX_GAMES]
    if not todo:
        return 0
    index = _json(folder / "nba_games.json", {})
    ids = {v: k for k, v in index.items()}
    if any(games[gid]["key"] not in ids for _, gid in todo) and state.get("schedule") != today.isoformat():
        state["schedule"] = today.isoformat()          # a game we can't place (rescheduled): re-read the schedule, once a day at most
        index = parse_schedule(fetch(f"{BASE}/scheduleleaguev2/{SEASON}.json"))
        (folder / "nba_games.json").write_text(json.dumps(index, indent=0) + "\n", encoding="utf-8")
        ids = {v: k for k, v in index.items()}
    n = 0
    for _, gid in todo:
        nid = ids.get(games[gid]["key"])
        if not nid:
            continue
        try:
            rows = parse_rebounds(fetch(f"{BASE}/boxscoreplayertrackv3/{SEASON}/{nid}.json"), gid, games[gid]["players"])
        except Exception as e:                         # not published yet (404), or a bad file: ask again next time
            log.info("tracking          %s not ready (%s)", nid, type(e).__name__)
            continue
        if rows:
            _append(folder / "reb_chances.csv", rows)
            done.add(gid)
            n += len(rows)
    state["reb_done"] = sorted(done)
    return n


def parse_passing(raw: dict) -> dict[str, dict]:
    """NBA player id -> {name, team, gp, ast, pot} (season totals; a traded player's rows are added up)."""
    rs = raw["resultSets"][0]
    ix = {h: i for i, h in enumerate(rs["headers"])}
    out: dict[str, dict] = {}
    for r in rs["rowSet"]:
        p = out.setdefault(str(r[ix["PLAYER_ID"]]), {"name": r[ix["PLAYER_NAME"]], "gp": 0, "ast": 0, "pot": 0})
        p["team"] = r[ix["TEAM_ABBREVIATION"]]
        for k, h in (("gp", "GP"), ("ast", "AST"), ("pot", "POTENTIAL_AST")):
            p[k] += int(r[ix[h]] or 0)
    return out


def played_games(box: list[dict]) -> tuple[dict[str, list], dict[str, dict]]:
    """(athlete id -> his played games in order [(date, game id, assists)], normalized name -> {athlete id: team})."""
    logs, names = defaultdict(list), defaultdict(dict)
    for r in box:
        names[norm_name(r["player"])][r["athlete_id"]] = nba_abbr(r["team"])
        if r["played"] == "True" and r["ast"] not in ("", None):
            logs[r["athlete_id"]].append((r["game_date"], r["game_id"], int(float(r["ast"]))))
    for v in logs.values():
        v.sort()
    return logs, names


def step_assists(totals: dict[str, dict], box: list[dict], seen: dict[str, list]) -> list[dict]:
    """New rows from one read of the totals. `seen` (NBA id -> [gp, ast, pot, last game date]) is updated in place."""
    logs, names = played_games(box)
    rows = []
    for nid, t in totals.items():
        gp, ast, pot, last = seen.get(nid) or [0, 0, 0, ""]
        dg, da, dp = t["gp"] - gp, t["ast"] - ast, t["pot"] - pot
        if dg == 0 and da == 0 and dp == 0:
            continue
        ids = names.get(norm_name(t["name"]), {})
        aid = next(iter(ids)) if len(ids) == 1 else next((a for a, tm in ids.items() if tm == t["team"]), None)
        after = [g for g in logs.get(aid, []) if g[0] > last]
        if dg == 1 and after:
            same = [g for g in after if g[2] == da]
            hit = after[0] if after[0][2] == da else same[0] if len(same) == 1 else None
            if hit and dp >= 0:
                rows.append({"game_id": hit[1], "athlete_id": aid, "value": dp})
            last = (hit or after[0])[0]
        elif dg > 1 and after:                         # two or more games in one step can't be told apart
            last = after[min(dg, len(after)) - 1][0]
        seen[nid] = [t["gp"], t["ast"], t["pot"], last]
    return rows


def run(data_dir: Path, now: datetime | None = None, fetch: Callable | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    fetch = fetch or (lambda url: get_json(url)[0])
    folder = data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    state = _json(folder / "state.json", {})
    try:
        if now - datetime.fromisoformat(state["checked"]) < EVERY:
            return {"status": "not_due"}
    except (KeyError, ValueError, TypeError):
        pass
    box = _read(data_dir / "player_games.csv")
    seen = state.setdefault("passing", {})
    errors = []
    reb = pot = 0
    try:
        reb = update_rebounds(folder, box, state, now.date(), fetch)
    except Exception as e:
        errors.append(f"rebound chances: {type(e).__name__}: {e}"[:300])
    try:
        rows = step_assists(parse_passing(fetch(f"{BASE}/leaguedashptstats/{SEASON}/regular-season_passing_totals.json")), box, seen)
        have = {(r["game_id"], r["athlete_id"]) for r in _read(folder / "potential_ast.csv")}
        rows = [r for r in rows if (r["game_id"], r["athlete_id"]) not in have]
        _append(folder / "potential_ast.csv", rows)
        pot = len(rows)
    except Exception as e:
        errors.append(f"potential assists: {type(e).__name__}: {e}"[:300])
    state["checked"] = now.isoformat(timespec="seconds")
    (folder / "state.json").write_text(json.dumps(state, separators=(",", ":")).replace('],"', '],\n"') + "\n", encoding="utf-8")
    log.info("tracking          %d rebound-chance rows, %d potential-assist rows%s", reb, pot, f"; {errors}" if errors else "")
    return {"status": "failed" if errors else "ok", "reb_rows": reb, "ast_rows": pot, "errors": errors}


def load(data_dir: Path) -> dict[tuple[str, str], dict]:
    """(game id, athlete id) -> {"rc": rebound chances, "pot": potential assists} for the site builder."""
    out: dict[tuple[str, str], dict] = defaultdict(dict)
    for name, key in (("reb_chances", "rc"), ("potential_ast", "pot")):
        for r in _read(data_dir / FOLDER / f"{name}.csv"):
            out[(r["game_id"], r["athlete_id"])][key] = float(r["value"])
    return out
